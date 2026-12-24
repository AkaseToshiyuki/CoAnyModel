"""Short-lived, loopback-only editor for CoAnyModel."""
import hashlib
import http.server
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import server as worker
import catalog
import protection
import routing as rt
from routing import check,Problem
import platform_io as platform
from platform_io import save


def revision():
    if not worker.CONFIG.exists():
        return "empty"
    st=worker.CONFIG.stat()
    return str(st.st_mtime_ns)+"-"+str(st.st_ino)


LANG = rt.ROOT/"language"


def language():
    return worker.private_read(LANG,16) if LANG.exists() else ""


def snapshot():
    models,routes,policy=worker.config()
    data=worker.inventory()
    for m in data["models"]:
        # Only compare generated key file IDs, never hash or return a secret.
        model=models[m["alias"]]
        m["credential_revision"]=hashlib.sha256((model.get("key_file") or model.get("key_env") or "").encode()).hexdigest()
        m["base_url"]=model["base_url"]
        m["destination"]=protection.destination(m["alias"],models[m["alias"]])
    usage=rt.usage()
    state=protection.state(policy,refresh=False,async_refresh=bool(models))
    state["unavailable"]=protection.unavailable(models,policy,usage) if models else "没有可用的模型或密钥"
    if state["unavailable"]:
        state["active"]=False
    data.update(profile1214=catalog.PROFILE_1214,defaultOutput=catalog.DEFAULT_OUTPUT,
                language=language(),quota=state,drafts=protection.drafts(),stages=rt.STAGES,
                roles=list(worker.ROLES),today=usage,recent=rt.recent(),
                revision=revision(),inbox=str(rt.ROOT/"inbox"))
    return data


def local_page():
    html=(HERE/"console.html").read_text(encoding="utf-8")
    html=html.replace("/* protection */",(HERE/"protection.js").read_text(encoding="utf-8"))
    html=html.replace("/* autosync */",(HERE/"sync.js").read_text(encoding="utf-8"))
    return html.replace("/* transport */",(HERE/"editor.js").read_text(encoding="utf-8")).replace("/* locale */",(HERE/"locale.js").read_text(encoding="utf-8"))


def action(d):
    check(not worker.outdated(),worker.RELOAD)
    # Serialize the revision check and replacement across sidebar and browser processes.
    if d.get("op")=="discover":
        return _action(d)
    if not rt.ROOT.exists():
        platform.private_directory(rt.ROOT)
    with platform.open_file(rt.ROOT/"settings.lock",writable=True) as lock:
        platform.lock(lock)
        return _action(d)


def _action(d):
    op=d.get("op")
    if op=="language":
        check(d.get("language") in ("en","zh"),"Invalid language")
        save(LANG,d["language"])
        return {"language":d["language"]}
    if op=="read":
        return snapshot()
    models,routes,policy=worker.config()
    previous=policy["mode"]
    if op=="discover":
        check(previous!="off","CoAnyModel 已关闭")
        base=d["base_url"].strip().rstrip("/")
        k=d.get("key","").strip()
        if d.get("editing"):
            existing=models.get(d["editing"])
            check(existing and base==existing["base_url"].rstrip("/"),"地址已变更，请重新添加模型")
            if not k:
                k=worker.key(existing)
        return {"models":catalog.discover(base,k)}
    check(d.get("revision")==revision(),"设置已在其他窗口更改")
    if op in ("policy","preview"):
        for alias,patch in d.get("tuning",{}).items():
            check(alias in models and isinstance(patch,dict)
                  and set(patch)<={"reasoning_effort","max_parallel"}, "无效的模型设置")
            for field,value in patch.items():
                if value is None or (field=="reasoning_effort" and value=="auto"):
                    models[alias].pop(field,None)
                else:
                    models[alias][field]=value
        policy=rt.policy(d["policy"],models)
        routes=d["routes"]
    elif op=="model":
        alias=d.get("alias","")
        check(worker.NAME.fullmatch(alias),"别名须以小写字母开头，最多 48 位字母、数字、下划线、短横线")
        editing=d.get("editing")
        if editing:
            check(editing==alias and alias in models,"未找到原模型")
            dropped=models[alias]
        else:
            check(alias not in models,"别名已存在")
        base=d["base_url"].strip().rstrip("/")
        dest=worker.endpoint(base)
        check(len(d.get("key",""))<=8192,"密钥长度超限")
        k=d.get("key","").strip()
        m=dict(model=d["model"].strip(),base_url=base,max_tokens=d["max_tokens"],token_field=d["token_field"])
        if editing:
            check(base==dropped["base_url"].rstrip("/"),"地址已变更，请重新添加模型")
            for field in ("timeout","key_file","key_env"):
                if field in dropped:
                    m[field]=dropped[field]
        if "timeout" in d:
            if d["timeout"] is None:
                m.pop("timeout",None)
            else:
                m["timeout"]=d["timeout"]
        for field in catalog.FIELDS | {"max_parallel","reasoning_effort"}:
            if d.get(field) is not None and d[field]!="auto":
                m[field]=d[field]
        if k:
            m.pop("key_env",None)
            check(k.isascii() and k.isprintable() and " " not in k,"密钥格式不正确")
            m["key_file"]="k_"+secrets.token_hex(10)
        elif not editing:
            check(dest.hostname in ("localhost","127.0.0.1","::1"),"远程模型需要 API Key")
        models[alias]=m
        if not editing and len(models)==1 and not routes:
            routes={role:alias for role in worker.ROLES}
    elif op=="remove":
        alias=d["alias"]
        check(alias in models,"找不到别名")
        check(all("external:"+alias not in policy[k].values() for k in ("rules","max_rules","parallel_rules")),"请先解除该模型的固定分工并保存")
        dropped=models.pop(alias)
        routes={r:v for r,v in routes.items() if v!=alias}
    else:
        raise Problem("未知操作")
    doc=dict(models=models,routes=routes,policy=policy)
    worker.validate(doc)
    if op=="preview":
        return worker.plan(models,routes,policy,d["step"])
    if policy["daily_limit"] is None:
        doc["policy"]={k:v for k,v in policy.items() if k!="daily_limit"}
    raw=json.dumps(doc,ensure_ascii=False,indent=2)
    check(len(raw.encode())<131072,"配置过大")
    if op=="model":
        check(not platform.linked(rt.ROOT/"inbox"),"收件目录不能使用符号链接")
        folder=rt.ROOT/"inbox"/alias
        check(not platform.linked(folder),"收件目录不能使用符号链接")
        platform.private_directory(folder)
    if op=="model" and k:
        save(rt.ROOT/"keys"/m["key_file"],k)
    save(worker.CONFIG,raw)
    if op=="policy" and (previous=="off")!=(policy["mode"]=="off"):
        import activation
        try:
            activation.toggle(policy["mode"]!="off")
        except (OSError,ValueError,RuntimeError):
            if previous=="off":
                doc["policy"]["mode"]="off"
                save(worker.CONFIG,json.dumps(doc,ensure_ascii=False,indent=2))
            raise Problem("无法同步 Codex 插件开关，请在插件设置中检查。")
    if op=="remove" or (op=="model" and editing and k):
        old=dropped.get("key_file")
        if old and old.startswith("k_") and len(old)==22 and not any(v.get("key_file")==old for v in models.values()):
            (rt.ROOT/"keys"/old).unlink(missing_ok=True)
    return snapshot()


def direct_action(op,d):
    if op=="direct":
        return protection.dispatch(d)
    if d.get("discard") is True:
        protection.path_for(d["key"]).unlink(missing_ok=True)
        return {"discarded":True}
    return protection.context(d["key"])


class Local(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self,status,data,kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type",kind+"; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; connect-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path!="/" or self.headers.get("Host")!=self.server.host:
            self.send(404,b"{}")
            return
        self.send(200,local_page().encode(),"text/html")

    def do_POST(self):
        if (self.path!="/local" or self.headers.get("Host")!=self.server.host
            or self.headers.get("Origin")!="http://"+self.server.host
            or not secrets.compare_digest(self.headers.get("X-Local","").encode(),self.server.ticket.encode())):
            self.send(403,b"{}")
            return
        try:
            n=int(self.headers["Content-Length"])
            check(0<n<=524288,"请求长度不正确")
            d=json.loads(self.rfile.read(n))
            if d.get("op")!="read":
                self.server.last=time.monotonic()
            if d.get("op")=="ready":
                with self.server.lock:
                    if self.server.manage and not self.server.confirmed:
                        self.server.confirmed=True
                        try:
                            os.write(sys.stdout.fileno(),b"1")
                        except OSError:
                            pass  # The browser can finish loading after the panel timeout.
                out={}
            elif d.get("op")=="exit":
                self.server.stop=True
                out={}
            elif d.get("op") in ("direct","draft"):
                out=direct_action(d["op"],d)
            elif d.get("op")=="discover":
                out=action(d)
            else:
                with self.server.lock:
                    out=action(d)
                    if self.server.manage and d.get("op")=="read":
                        out["manage"]=True
            self.send(200,json.dumps(out).encode())
        except Problem as exc:
            self.send(400,json.dumps({"error":str(exc)}).encode())
        except Exception:
            self.send(400,json.dumps({"error":"请检查本机设置文件和输入格式"}).encode())


def create():
    srv=http.server.ThreadingHTTPServer(("127.0.0.1",0),Local)
    srv.host="127.0.0.1:"+str(srv.server_port)
    srv.ticket=secrets.token_urlsafe(32)
    srv.lock=threading.Lock()
    srv.timeout=0.5
    srv.last=time.monotonic()
    srv.stop=False
    srv.manage=False
    srv.confirmed=False
    return srv


if __name__=="__main__":
    os.umask(0o077)
    with create() as srv:
        url="http://"+srv.host+"/#"+srv.ticket
        srv.manage=sys.argv[1:]==["--manage"]
        if not srv.manage:
            print("CoAnyModel 本机控制台已启动。空闲 15 分钟或按 Ctrl+C 后退出。")
        try:
            opened=platform.launch(url)
        except (OSError,RuntimeError):
            opened=False
        if not opened:
            if srv.manage or not sys.stdout.isatty():
                raise SystemExit("No desktop browser. Run console.py in a local terminal.")
            print("Local editor / 本机设置",url)
        try:
            while not srv.stop and time.monotonic()-srv.last<900:
                srv.handle_request()
        except KeyboardInterrupt:
            pass
