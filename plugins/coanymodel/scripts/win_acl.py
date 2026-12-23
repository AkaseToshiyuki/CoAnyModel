"""Windows per-user ACLs. No shell, stored SID or third-party dependency."""
import ctypes as c
from ctypes import wintypes as w
from functools import lru_cache

adv=c.WinDLL("advapi32",use_last_error=True)
kernel=c.WinDLL("kernel32",use_last_error=True)
ptr=c.c_void_p
byref=c.byref


def api(lib,name,returns,*args):
    fn=getattr(lib,name)
    fn.argtypes=args
    fn.restype=returns
    return fn


def require(ok):
    if not ok:
        raise c.WinError(c.get_last_error())


free=api(kernel,"LocalFree",ptr,ptr)
close=api(kernel,"CloseHandle",w.BOOL,w.HANDLE)
open_token=api(adv,"OpenProcessToken",w.BOOL,w.HANDLE,w.DWORD,ptr)
get_token=api(adv,"GetTokenInformation",w.BOOL,w.HANDLE,c.c_int,ptr,w.DWORD,ptr)
sid_string=api(adv,"ConvertSidToStringSidW",w.BOOL,ptr,ptr)
from_sddl=api(adv,"ConvertStringSecurityDescriptorToSecurityDescriptorW",w.BOOL,w.LPCWSTR,w.DWORD,ptr,ptr)
set_security=api(adv,"SetFileSecurityW",w.BOOL,w.LPCWSTR,w.DWORD,ptr)
get_security=api(adv,"GetSecurityInfo",w.DWORD,w.HANDLE,c.c_int,w.DWORD,ptr,ptr,ptr,ptr,ptr)
get_ace=api(adv,"GetAce",w.BOOL,ptr,w.DWORD,ptr)


def sid_text(sid):
    result=ptr()
    require(sid_string(sid,byref(result)))
    try:
        return c.wstring_at(result)
    finally:
        free(result)


@lru_cache(maxsize=2)
def token_sid(info=1):
    # TokenUser (1) and TokenOwner (4) both start with a SID pointer.
    token=w.HANDLE()
    require(open_token(w.HANDLE(-1),8,byref(token)))
    try:
        size=w.DWORD()
        get_token(token,info,None,0,byref(size))
        data=c.create_string_buffer(size.value)
        require(get_token(token,info,data,size,byref(size)))
        return sid_text(ptr.from_buffer(data))
    finally:
        close(token)


def protect(path):
    descriptor=ptr()
    flags="OICI" if path.is_dir() else ""
    require(from_sddl("D:P(A;"+flags+";FA;;;"+token_sid()+")",1,byref(descriptor),None))
    try:
        require(set_security(str(path),0x80000004,descriptor))
    finally:
        free(descriptor)


def verify(stream,private):
    import msvcrt
    owner,dacl,descriptor=ptr(),ptr(),ptr()
    error=get_security(msvcrt.get_osfhandle(stream.fileno()),1,5,byref(owner),None,byref(dacl),None,byref(descriptor))
    if error:
        raise c.WinError(error)
    try:
        # Elevated Windows sessions may create files owned by Administrators.
        owner_sid=sid_text(owner) if owner.value else None
        if owner_sid!=token_sid() and not (owner_sid=="S-1-5-32-544" and owner_sid==token_sid(4)):
            raise PermissionError("Unexpected file owner")
        if not private:
            return
        if not dacl.value:
            raise PermissionError("Unprotected file")
        allowed={token_sid(),"S-1-5-18","S-1-5-32-544"}
        count=c.c_ushort.from_address(dacl.value+4).value
        for i in range(count):
            ace=ptr()
            require(get_ace(dacl,i,byref(ace)))
            kind=c.c_ubyte.from_address(ace.value).value
            flags=c.c_ubyte.from_address(ace.value+1).value
            if kind==1 or flags & 8:
                continue
            if kind!=0 or sid_text(ace.value+8) not in allowed:
                raise PermissionError("Unexpected file permissions")
    finally:
        free(descriptor)
