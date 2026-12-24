"""Use Codex's config API to request approval only for the external tools."""
import json
import subprocess
import sys
import threading


name = "coanymodel@coanymodel-local"
calls = ["worker_batch","worker_analyze","worker_spawn","worker_followup","coanymodel_direct"]
proc = subprocess.Popen([sys.argv[1],"app-server"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf-8")


def rpc(method, params, i):
    msg = {"method":method,"params":params}
    if i:
        msg["id"]=i
    print(json.dumps(msg),file=proc.stdin,flush=True)
    if i:
        for line in proc.stdout:
            x=json.loads(line)
            if x.get("id")==i:
                if x.get("error"):
                    raise RuntimeError(str(x["error"])[:250])
                return x["result"]
        raise RuntimeError("Codex app-server closed unexpectedly")


def settings(i):
    cfg=rpc("config/read",{"excludeOrigins":True},i)["config"]
    return cfg.get("plugins",{}).get(name,{}).get("mcp_servers",{}).get("coanymodel",{}).get("tools",{})


timer=threading.Timer(35,proc.kill)
timer.daemon=True
timer.start()
try:
    rpc("initialize",{"clientInfo":{"name":"coanymodel-installer","version":"0.3.10"}},1)
    rpc("initialized",{},0)
    existing = settings(2)
    path = "plugins."+name+".mcp_servers.coanymodel.tools."
    edits=[dict(keyPath=path+t+".approval_mode",value="prompt",mergeStrategy="upsert")
           for t in calls if existing.get(t,{}).get("approval_mode")!="prompt"]
    if edits:
        rpc("config/batchWrite",{"edits":edits},3)
    actual=settings(4)
    if not all(actual.get(t,{}).get("approval_mode")=="prompt" for t in calls):
        raise RuntimeError("Approval settings could not be verified")
    print("已核对 5 个外发工具的审批设置。未修改全局审批人。")
finally:
    timer.cancel()
    proc.terminate()
    proc.wait(timeout=8)
