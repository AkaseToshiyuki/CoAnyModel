"""App-only sidebar surface. Credentials stay in the separate localhost editor."""
import base64
import os
from pathlib import Path
import subprocess
import sys
import time
import threading
import routing as rt
import open_panel

HERE=Path(__file__).resolve().parent
URI="ui://coanymodel/console-v032.html"
MIME="text/html;profile=mcp-app"
ICON={"mimeType":"image/svg+xml","src":"data:image/svg+xml;base64,"+
      base64.b64encode((HERE.parent/"assets/icon.svg").read_bytes()).decode()}
RESOURCE={"uri":URI,"name":"CoAnyModel","mimeType":MIME,"title":"CoAnyModel"}
COMMON={"type":"object","additionalProperties":False}
META={"ui":{"visibility":["app"]}}
FORM={"revision":{"type":"string"},"routes":{"type":"object"},"policy":{"type":"object"}}
LOCK=threading.Lock()
last_launch=0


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
INDEX={t["name"]:t for t in TOOLS}
for name in ("coanymodel_save","coanymodel_preview"):
    INDEX[name]["inputSchema"]["properties"]={**INDEX[name]["inputSchema"]["properties"],
                                              "tuning":{"type":"object"}}


SAVE_SCHEMA=INDEX["coanymodel_save"]["inputSchema"]
SAVE_SCHEMA["properties"]["language"]={"type":"string","enum":["zh","en"]}
SAVE_SCHEMA["required"]=[]


def resource():
    html=(HERE/"console.html").read_text()
    before,local=html.split("<!-- local -->")
    _,after=local.split("<!-- /local -->")
    html=(before+after).replace("/* transport */",(HERE/"bridge.js").read_text())
    html=html.replace("＋ 添加模型","管理模型与密钥 ↗").replace("关闭服务","刷新")
    html=html.replace("/* locale */",(HERE/"locale.js").read_text())
    return {**RESOURCE,"text":html,"_meta":{"ui":{"prefersBorder":False,
            "csp":{"connectDomains":[],"resourceDomains":[]}}}}


def call(name,args):
    global last_launch
    import console_local as local
    try:
        schema=INDEX[name]["inputSchema"]
        rt.check(isinstance(args,dict) and set(schema["required"])<=set(args)<=set(schema["properties"]),
                 "Invalid panel arguments")
        with LOCK:
            if name=="coanymodel_save":
                if set(args)=={"language"}:
                    result=local.action({"op":"language",**args})
                    return {"content":[{"type":"text","text":"CoAnyModel"}],"structuredContent":result}
                rt.check(set(FORM)<=set(args) and "language" not in args,"Invalid settings")
            if name=="coanymodel_setup":
                if time.monotonic()-last_launch>2 or not last_launch:
                    subprocess.Popen([sys.executable,"-I","-B",str(HERE/"console_local.py")],
                        env={"PATH":"/usr/bin:/bin:/usr/sbin:/sbin","HOME":str(Path.home())},
                        cwd=HERE,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,start_new_session=True)
                    last_launch=time.monotonic()
                return {"content":[{"type":"text","text":"已请求在本机浏览器打开 CoAnyModel 控制台。"}]}
            op={"dashboard":"read","coanymodel_save":"policy","coanymodel_preview":"preview"}[name]
            if op=="preview":
                open_panel.received()
            result=local.action({"op":op,**args})
            if op!="preview":
                for m in result["models"]:
                    m.pop("base_url",None)
                result.pop("config",None)
            return {"content":[{"type":"text","text":"CoAnyModel"}],"structuredContent":result}
    except rt.Problem as err:
        return {"isError":True,"content":[{"type":"text","text":str(err)}]}
    except Exception:
        return {"isError":True,"content":[{"type":"text","text":"请检查 CoAnyModel 本机设置并刷新。"}]}
