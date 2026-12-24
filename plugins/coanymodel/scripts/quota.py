"""Read Codex's account limits. Persist only window metadata and task checkpoints."""
import hashlib
import sys
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

import platform_io as io
import routing as rt

WINDOWS={300:"5h",10080:"7d"}
TTL=120


def normalize(reply,now):
    buckets=reply.get("rateLimitsByLimitId") or {}
    source=buckets.get("codex") or reply.get("rateLimits") or {}
    if source.get("limitId") not in ("codex",None):
        return []
    out=[]
    for name in ("primary","secondary"):
        row=source.get(name) or {}
        minutes=row.get("windowDurationMins")
        used,reset=row.get("usedPercent"),row.get("resetsAt")
        if (minutes in WINDOWS and type(used) in (int,float) and 0<=used<=100
            and (reset is None or type(reset) in (int,float) and reset>now)):
            out.append(dict(window=WINDOWS[minutes],used=used,reset=reset))
    return out


def probe():
    cli=shutil.which("codex")
    if not cli and sys.platform=="darwin":
        cli="/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
    if not cli:
        raise OSError("Codex CLI unavailable")
    proc=subprocess.Popen([cli,"app-server"],cwd=Path(__file__).resolve().parent,
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if io.WINDOWS else 0)
    watchdog=threading.Timer(2.5,proc.kill)
    watchdog.daemon=True
    watchdog.start()
    try:
        def rpc(method,params,i=None):
            msg=dict(method=method,params=params)
            if i:
                msg["id"]=i
            proc.stdin.write((json.dumps(msg)+"\n").encode())
            proc.stdin.flush()
            if i:
                for line in proc.stdout:
                    data=json.loads(line)
                    if data.get("id")==i:
                        return data.get("result") or {}
                raise OSError("No quota response")
        rpc("initialize",{"clientInfo":{"name":"coanymodel-usage","version":"0.3.10"}},1)
        rpc("initialized",{})
        return rpc("account/rateLimits/read",{},2)
    finally:
        watchdog.cancel()
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=.5)
        proc.stdout.close()
        proc.stdin.close()


def read(path):
    from server import private_read
    return json.loads(private_read(path,65536))


_refresh_lock=threading.Lock()


def background(threshold,monitor):
    """The UI can use cached windows immediately. Hooks still refresh synchronously."""
    if not _refresh_lock.acquire(blocking=False):
        return
    def update():
        try:
            current(threshold,True,monitor)
        finally:
            _refresh_lock.release()
    threading.Thread(target=update,daemon=True).start()


def current(threshold,refresh=False,monitor=False,async_refresh=False):
    now=int(time.time())
    path=rt.ROOT/".quota.json"
    live=[]
    seen={}
    try:
        cache=read(path)
        rows=cache["windows"]
        # Carrying a missing window through a partial refresh must not renew its age.
        seen={r["window"]:cache.get("seen",{}).get(r["window"],cache["at"]) for r in rows}
        live=[r for r in rows if r["window"] in WINDOWS.values() and 0<=r["used"]<=100
              and (r["reset"] is None or r["reset"]>now)
              and 0<=now-seen[r["window"]]<TTL]
        if len(live)!=len(rows) or not 0<=now-cache["at"]<(30 if monitor else TTL):
            rows=None
    except (rt.Problem,OSError,ValueError,KeyError,TypeError,AttributeError):
        rows=None
        live=[]
    if rows is None and async_refresh and (threshold or monitor):
        background(threshold,monitor)
        rows=live
    if rows is None and refresh and (threshold or monitor):
        try:
            rows=normalize(probe(),now)
            present={r["window"] for r in rows}
            seen.update({name:now for name in present})
            rows.extend(r for r in live if r["window"] not in present)
            io.save(path,json.dumps(dict(at=now,windows=rows,
                seen={r["window"]:seen[r["window"]] for r in rows})))
        except (OSError,ValueError,TypeError,AttributeError,subprocess.SubprocessError):
            rows=live
    if rows is None:
        rows=live
    return dict(windows=rows,near=bool(threshold and any(r["used"]>=threshold for r in rows)))


def directory():
    return rt.ROOT/".handoffs"


def checkpoint_id(event):
    cwd=event.get("cwd")
    session=event.get("session_id") or event.get("thread_id")
    if not isinstance(cwd,str) or not Path(cwd).is_absolute() or not isinstance(session,str) or not session:
        return None
    return hashlib.sha256((cwd+"\0"+session).encode()).hexdigest()[:20]


def path_for(ref):
    rt.check(isinstance(ref,str) and re.fullmatch("[a-f0-9]{20}",ref),"Invalid handoff ID")
    return directory()/(ref+".json")


def prepare(event,state):
    ref=checkpoint_id(event)
    if not ref or not state["near"]:
        return None
    io.private_directory(directory())
    path=path_for(ref)
    if not path.exists():
        io.save(path,json.dumps(dict(project=event["cwd"],windows=state["windows"],ready=False,
            session=rt.session_id(event.get("session_id") or event.get("thread_id")))))
    else:
        doc=read(path)
        # A later quota window can need another handoff in the same thread.
        if doc.get("windows")!=state["windows"]:
            doc.update(windows=state["windows"])
            io.save(path,json.dumps(doc,ensure_ascii=False))
    return ref


def save_plan(args):
    path=path_for(args["ref"])
    doc=read(path)
    fields=("goal","plan","acceptance","progress")
    for k in fields:
        value=args[k]
        rt.check(isinstance(value,str) and value.strip() and len(value)<=3000,"Invalid checkpoint field")
        doc[k]=value
    period=[[r["window"],r["reset"]] for r in doc.get("windows",[])]
    first=not doc.get("ready") or doc.get("last_period")!=period
    doc["last_period"]=period
    doc.update(ready=True,updated=int(time.time()))
    raw=json.dumps(doc,ensure_ascii=False)
    rt.check(len(raw.encode())<65536,"Checkpoint too large")
    io.save(path,raw)
    from server import config
    policy=config()[2]
    opened=bool(first and not policy["protection"] and policy["auto_open"] and policy["daily_limit"]!=0
                and current(policy["warn_at"])["near"] and open_terminal(args["ref"]))
    return {"saved":True,"terminal_requested":opened,"ref":args["ref"],"file":str(path),"launcher":str(Path(__file__).with_name("resume_external.py"))}


def open_terminal(ref):
    """Open the review screen. The plan stays local until the user accepts it."""
    here=Path(__file__).resolve().parent
    args=[sys.executable,"-X","utf8","-I","-B",str(here/"resume_external.py"),"--ref",ref]
    options={}
    if sys.platform=="darwin":
        args=["/usr/bin/open","-a","Terminal",str(here/"Continue.command")]
    elif io.WINDOWS:
        options["creationflags"]=subprocess.CREATE_NEW_CONSOLE
    else:
        if not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
            return False
        terminal=shutil.which("x-terminal-emulator") or shutil.which("xterm")
        if not terminal:
            return False
        args=[terminal,"-e",*args]
    if not io.WINDOWS:
        options.update(start_new_session=True,stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        subprocess.Popen(args,cwd=here,**options)
        return True
    except OSError:
        return False
