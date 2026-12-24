"""Synchronize an explicit mode transition with the installed Codex plugin."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading

import platform_io as platform

PLUGIN="coanymodel@coanymodel-local"


def toggle(enabled):
    home=Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
    if not (home/"config.toml").is_file():
        return  # Standalone console without a Codex installation.
    cli=shutil.which("codex")
    if not cli and sys.platform=="darwin":
        cli="/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
    if not cli:
        raise OSError("Codex CLI unavailable")
    with subprocess.Popen([cli,"app-server"],cwd=home,stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if platform.WINDOWS else 0) as proc:
        timer=threading.Timer(12,proc.kill)
        timer.daemon=True
        timer.start()
        try:
            def rpc(method,params,seq=None):
                msg=dict(method=method,params=params)
                if seq:
                    msg["id"]=seq
                proc.stdin.write((json.dumps(msg)+"\n").encode())
                proc.stdin.flush()
                if seq:
                    for line in proc.stdout:
                        reply=json.loads(line)
                        if reply.get("id")==seq:
                            if "error" in reply:
                                raise RuntimeError("Codex rejected the plugin change")
                            return reply["result"]
                    raise OSError("Codex did not respond")

            def installed(seq):
                config=rpc("config/read",{"excludeOrigins":True},seq)["config"]
                return (config.get("plugins") or {}).get(PLUGIN)

            rpc("initialize",{"clientInfo":{"name":"coanymodel-settings","version":"0.3.10"}},1)
            rpc("initialized",{})
            entry=installed(2)
            if entry is None or entry.get("enabled") is enabled:
                return
            rpc("config/value/write",dict(keyPath='plugins."'+PLUGIN+'".enabled',
                                         value=enabled,mergeStrategy="upsert"),3)
            if (installed(4) or {}).get("enabled") is not enabled:
                raise RuntimeError("Codex did not apply the change")
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
