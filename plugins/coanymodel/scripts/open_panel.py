"""Launch the Codex sidebar with a local fallback. No desktop log access."""
from pathlib import Path
import os
import secrets
import subprocess
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parent))
import platform_io as platform

WAIT_DIR=(Path.home()/"Library"/"Caches" if sys.platform=="darwin" else Path.home()/".cache")/"CoAnyModel"/"opens"
URL="codex://plugins/coanymodel@coanymodel-local/app/dashboard"


def received():
    """Acknowledge only short-lived empty markers, without storing user data."""
    try:
        if not WAIT_DIR.is_dir() or WAIT_DIR.is_symlink():
            return
        for item in WAIT_DIR.glob("waiting-*.tmp"):
            if (not item.is_symlink() and item.is_file() and
                    time.time()-item.stat().st_mtime<60 and item.stat().st_size==0):
                item.unlink(missing_ok=True)
    except OSError:
        pass


def launch(open_url,seconds=12):
    marker=WAIT_DIR/("waiting-"+secrets.token_hex(16)+".tmp")
    try:
        WAIT_DIR.mkdir(mode=0o700,parents=True,exist_ok=True)
        if WAIT_DIR.is_symlink():
            return False
        marker.touch(mode=0o600,exist_ok=False)
        if not open_url(URL):
            return False
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            if not marker.exists():
                return True
            time.sleep(0.2)
        return not marker.exists()
    except OSError:
        return False
    finally:
        if not WAIT_DIR.is_symlink():
            marker.unlink(missing_ok=True)


if __name__=="__main__":
    os.umask(0o077)
    print("正在打开 CoAnyModel。若 12 秒内没有收到面板响应，将打开本机控制台。",flush=True)
    if not launch(platform.launch):
        print("没有收到侧边栏面板的响应。将打开本机设置。保存工作后可按 ⌘Q 完全退出并重开桌面应用。",flush=True)
        os.execv(sys.executable,[sys.executable,"-I","-B",str(Path(__file__).with_name("console_local.py"))])
