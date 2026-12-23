"""App-only sidebar surface. Credentials stay in the separate localhost editor."""
import base64
import os
from pathlib import Path
import subprocess
import platform_io as platform
import sys
import time
import threading
import routing as rt
import open_panel
import protection

HERE=Path(__file__).resolve().parent
# A new card can be served by an older MCP process in an existing thread.
# Keep the advertised URI stable across releases, including same-version hotfixes.
URI="ui://coanymodel/console-v3.html"
RESOURCE_URIS=frozenset({URI} | {
    "ui://coanymodel/console-v"+suffix+".html"
    for suffix in ("032","033","034","034b","035","036","036b")
})
MIME="text/html;profile=mcp-app"
ICON={"mimeType":"image/svg+xml","src":"data:image/svg+xml;base64,"+
      base64.b64encode((HERE.parent/"assets/icon.svg").read_bytes()).decode()}
RESOURCE={"uri":URI,"name":"CoAnyModel","mimeType":MIME,"title":"CoAnyModel"}
COMMON={"type":"object","additionalProperties":False}
META={"ui":{"visibility":["app"]}}
FORM={"revision":{"type":"string"},"routes":{"type":"object"},"policy":{"type":"object"}}
LOCK=threading.Lock()
last_launch=0
last_editor=None


def launch_editor(timeout=7):
    """Wait for a browser-side acknowledgement without sharing the editor URL."""
    global last_launch,last_editor
    if last_editor and last_editor.poll() is None and time.monotonic()-last_launch<10:
        return "ready"
    proc=subprocess.Popen([sys.executable,"-I","-B",str(HERE/"console_local.py"),"--manage"],
        env=platform.child_env(desktop=True),
        cwd=HERE,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,start_new_session=not platform.WINDOWS,
        creationflags=subprocess.CREATE_NO_WINDOW if platform.WINDOWS else 0)
    result=[]
    def read_ack():
        with proc.stdout as pipe:
            result.append(pipe.read(1))
    waiter=threading.Thread(target=read_ack,daemon=True)
    waiter.start()
    waiter.join(timeout)
    if waiter.is_alive():
        return "unconfirmed"
    rt.check(result==[b"1"],"无法打开浏览器。请运行 console.py。")
    last_editor=proc
    last_launch=time.monotonic()
    return "ready"


def definition(name,title,desc,props,meta,read=True):
    return dict(name=name,title=title,description=desc,
                inputSchema={**COMMON,"properties":props,"required":list(props)},
                annotations={"openWorldHint":False,"readOnlyHint":read,"destructiveHint":False,
                             "idempotentHint":read},_meta=meta)


TOOLS=[
    {**definition("dashboard","CoAnyModel","Open CoAnyModel assignment rules, models and usage.",{},
        {"ui":{"visibility":["app"],"resourceUri":URI},
         "openai/ui":{"entrypoints":[{"type":"global"},{"type":"thread"}]}}),"icons":[ICON]},
    definition("coanymodel_preview","预演分工","Preview an assignment offline.",
               {**FORM,"step":{"type":"object"}},META),
    definition("coanymodel_save","保存分工","Save role assignments, mode and request limits locally.",
               FORM,META,False),
    definition("coanymodel_setup","打开 CoAnyModel 设置","Open the local CoAnyModel settings window on explicit user request. No model calls or key arguments.",{},{},False)
]
TOOLS.extend([
    definition("coanymodel_draft","本机草稿","Load or discard a local protected draft.",
               {"key":{"type":"string","pattern":"^[0-9a-f]{32}$"},"discard":{"type":"boolean"}},META,False),
    definition("coanymodel_direct","任务流程保护","Send this panel conversation to the chosen external model.",
               {"alias":{"type":"string"},"destination":{"type":"string"},"revision":{"type":"string"},
                "messages":{"type":"array","minItems":1,"maxItems":101,"items":{"type":"string"}}},META,False)
])
TOOLS[-1]["annotations"]["openWorldHint"]=True
INDEX={t["name"]:t for t in TOOLS}
INDEX["coanymodel_direct"]["inputSchema"]["properties"]["origin"]={"type":"string","pattern":"^[a-zA-Z0-9_-]{0,80}$"}
INDEX["coanymodel_direct"]["inputSchema"]["properties"]["chat"]={"type":"string","pattern":"^[a-f0-9]{32}$"}
for name in ("coanymodel_save","coanymodel_preview"):
    INDEX[name]["inputSchema"]["properties"]={**INDEX[name]["inputSchema"]["properties"],
                                              "tuning":{"type":"object"}}


SAVE_SCHEMA=INDEX["coanymodel_save"]["inputSchema"]
SAVE_SCHEMA["properties"]["language"]={"type":"string","enum":["zh","en"]}
SAVE_SCHEMA["required"]=[]


def resource():
    html=(HERE/"console.html").read_text(encoding="utf-8")
    before,local=html.split("<!-- local -->")
    _,after=local.split("<!-- /local -->")
    html=(before+after).replace("/* transport */",(HERE/"bridge.js").read_text(encoding="utf-8"))
    html=html.replace("＋ 添加模型","管理模型与密钥 ↗").replace('<button id="exit">关闭服务</button>',"")
    html=html.replace("/* protection */",(HERE/"protection.js").read_text(encoding="utf-8"))
    html=html.replace("/* autosync */",(HERE/"sync.js").read_text(encoding="utf-8"))
    html=html.replace("/* locale */",(HERE/"locale.js").read_text(encoding="utf-8"))
    return {**RESOURCE,"text":html,"_meta":{"ui":{"prefersBorder":False,
            "csp":{"connectDomains":[],"resourceDomains":[]}}}}


def call(name,args):
    import console_local as local
    try:
        schema=INDEX[name]["inputSchema"]
        rt.check(isinstance(args,dict) and set(schema["required"])<=set(args)<=set(schema["properties"]),
                 "Invalid panel arguments")
        if name in ("coanymodel_direct","coanymodel_draft"):
            op="direct" if name=="coanymodel_direct" else "draft"
            result=local.direct_action(op,args)
            return {"content":[{"type":"text","text":"CoAnyModel"}],"structuredContent":result}
        with LOCK:
            if name=="coanymodel_save":
                if set(args)=={"language"}:
                    result=local.action({"op":"language",**args})
                    return {"content":[{"type":"text","text":"CoAnyModel"}],"structuredContent":result}
                rt.check(set(FORM)<=set(args) and "language" not in args,"Invalid settings")
            if name=="coanymodel_setup":
                state=launch_editor()
                summary=("浏览器已打开模型设置，更改将自动同步。" if state=="ready" else
                         "未收到浏览器确认。请检查浏览器，或运行 console.py。")
                return {"content":[{"type":"text","text":summary}],"structuredContent":{"state":state}}
            op={"dashboard":"read","coanymodel_save":"policy","coanymodel_preview":"preview"}[name]
            if op=="preview":
                open_panel.received()
            result=local.action({"op":op,**args})
            if op!="preview":
                for m in result["models"]:
                    m.pop("base_url",None)
                    m.pop("credential_revision",None)
                result.pop("config",None)
            return {"content":[{"type":"text","text":"CoAnyModel"}],"structuredContent":result}
    except rt.Problem as err:
        return {"isError":True,"content":[{"type":"text","text":str(err)}]}
    except Exception:
        return {"isError":True,"content":[{"type":"text","text":"请检查 CoAnyModel 本机设置并刷新。"}]}
