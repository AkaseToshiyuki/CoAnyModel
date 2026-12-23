"""OS-specific launch, file and locking primitives used by the local plugin."""
import errno
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

WINDOWS=os.name=="nt"
if WINDOWS:
    import msvcrt
    import win_acl
else:
    import fcntl


def linked(path):
    try:
        info=path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info,"st_file_attributes",0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def check_path(path):
    if linked(path) or linked(path.parent):
        raise OSError("Unsafe link or reparse point")
    if WINDOWS and (":" in path.name or path.name.split(".")[0].upper() in
                    {"CON","PRN","AUX","NUL",*("COM%d"%i for i in range(1,10)),*("LPT%d"%i for i in range(1,10))}):
        raise OSError("Reserved file name")


def private_directory(path):
    check_path(path)
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    if WINDOWS:
        win_acl.protect(path)


def open_file(path, writable=False, private=False):
    check_path(path)
    flags=os.O_RDWR|os.O_CREAT if writable else os.O_RDONLY
    flags|=getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0)|getattr(os,"O_BINARY",0)
    f=os.fdopen(os.open(path,flags,0o600),"r+b" if writable else "rb",buffering=0)
    try:
        st=os.fstat(f.fileno())
        check_path(path)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:
            raise OSError("Expected an ordinary file")
        if WINDOWS:
            # Compare two handles. Path stat and fstat can use different file IDs on Windows.
            with open(path,"rb",buffering=0) as other:
                if not os.path.sameopenfile(f.fileno(),other.fileno()):
                    raise OSError("File changed during open")
            win_acl.verify(f,private)
        elif not os.path.samestat(st,path.stat()):
            raise OSError("File changed during open")
        if not WINDOWS and st.st_uid!=os.getuid():
            raise OSError("Unexpected owner")
        return f
    except Exception:
        f.close()
        raise


def lock(f,block=True):
    if not WINDOWS:
        return fcntl.flock(f,fcntl.LOCK_EX if block else fcntl.LOCK_EX|fcntl.LOCK_NB)
    # Keep the locked byte beyond the 48-byte alias. Other processes can read the alias.
    f.seek(128)
    try:
        msvcrt.locking(f.fileno(),msvcrt.LK_LOCK if block else msvcrt.LK_NBLCK,1)
    except OSError as exc:
        if not block and exc.errno in (errno.EACCES,errno.EAGAIN,errno.EDEADLK):
            raise BlockingIOError() from exc
        raise
    finally:
        f.seek(0)


def dpapi(data,protect):
    """Windows DPAPI, current user scope, no UI."""
    import ctypes as c
    from ctypes import wintypes as win
    class Blob(c.Structure):
        _fields_=[("size",win.DWORD),("data",c.c_void_p)]
    crypt=c.WinDLL("crypt32",use_last_error=True)
    func=crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    func.argtypes=[c.POINTER(Blob),c.c_void_p,c.c_void_p,c.c_void_p,c.c_void_p,win.DWORD,c.POINTER(Blob)]
    func.restype=win.BOOL
    buf=c.create_string_buffer(data)
    src=Blob(len(data),c.addressof(buf))
    out=Blob()
    if not func(c.byref(src),None,None,None,None,1,c.byref(out)):
        raise c.WinError(c.get_last_error())
    try:
        return c.string_at(out.data,out.size)
    finally:
        free=c.WinDLL("kernel32").LocalFree
        free.argtypes=[c.c_void_p]
        free.restype=c.c_void_p
        free(out.data)


PREFIX=b"CoAnyModel-DPAPI-v1\0"


def save(path,text):
    private_directory(path.parent)
    check_path(path)
    data=(text+"\n").encode("utf-8")
    if WINDOWS and path.parent.name=="keys":
        data=PREFIX+dpapi(data,True)
    with tempfile.NamedTemporaryFile(mode="wb",dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        try:
            f.write(data)
            f.close()
            if WINDOWS:
                win_acl.protect(tmp)
            os.replace(tmp,path)
        finally:
            f.close()
            tmp.unlink(missing_ok=True)


def child_env(desktop=False):
    names={"SYSTEMROOT","WINDIR","TEMP","TMP","USERPROFILE","APPDATA","LOCALAPPDATA",
           "HOMEDRIVE","HOMEPATH","PROGRAMDATA","PROGRAMFILES","PROGRAMFILES(X86)","COMSPEC"}
    if desktop:
        names.update(("DISPLAY","XAUTHORITY","WAYLAND_DISPLAY","DBUS_SESSION_BUS_ADDRESS",
                      "XDG_RUNTIME_DIR","XDG_CURRENT_DESKTOP","XDG_DATA_DIRS","LANG","LC_ALL"))
    env={k:v for k,v in os.environ.items() if k.upper() in names}
    env["PATH"]=os.environ.get("PATH",os.defpath) if WINDOWS else "/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin"
    if desktop:
        env["HOME"]=str(Path.home())
    return env


def launch(url):
    if WINDOWS:
        os.startfile(url)
        return True
    if sys.platform=="darwin":
        subprocess.run(["/usr/bin/open",url],check=True,timeout=6,stdout=subprocess.DEVNULL)
        return True
    if not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        return False
    # Some browser launchers wait until their new window closes.
    subprocess.Popen(["xdg-open",url],stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    return True
