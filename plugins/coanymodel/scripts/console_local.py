"""Short-lived, loopback-only editor for CoAnyModel."""
import http.server
import fcntl
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import time
import webbrowser
import subprocess

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import server as worker
import catalog
import routing as rt
from routing import check,Problem
import tempfile


def save(path,data):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    check(not path.parent.is_symlink(),"配置目录不能使用符号链接")
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as f:
        f.write(data+"\n")
    os.replace(f.name,path)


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
        m["base_url"]=models[m["alias"]]["base_url"]
    data.update(language=language(),stages=rt.STAGES,roles=list(worker.ROLES),today=rt.usage(),week=rt.usage(7),
                revision=revision(),inbox=str(rt.ROOT/"inbox"))
    return data


def local_page():
    html=(HERE/"console.html").read_text()
    html=html.replace("/* autosync */",(HERE/"sync.js").read_text())
    return html.replace("/* transport */",(HERE/"editor.js").read_text()).replace("/* locale */",(HERE/"locale.js").read_text())


def action(d):
    # Serialize the revision check and replacement across sidebar and browser processes.
    if d.get("op")=="discover":
        return _action(d)
    rt.ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd=os.open(rt.ROOT/"settings.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"rb") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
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
    check(d.get("revision")==revision(),"设置已在其他窗口更改")
    if op=="discover":
        base=d["base_url"].strip().rstrip("/")
        k=d.get("key","").strip()
        if d.get("editing"):
            existing=models.get(d["editing"])
            check(existing and base==existing["base_url"].rstrip("/"),"地址已变更，请重新添加模型")
            if not k:
                k=worker.key(existing)
        return {"models":catalog.discover(base,k)}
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
        if not editing and len(models)==1 and policy["mode"]=="manual":
            routes={role:alias for role in worker.ROLES}
    elif op=="remove":
        alias=d["alias"]
        check(alias in models,"找不到别名")
        check("external:"+alias not in policy["rules"].values(),"请先解除该模型的固定分工并保存")
        dropped=models.pop(alias)
        routes={r:v for r,v in routes.items() if v!=alias}
    else:
        raise Problem("未知操作")
    doc=dict(models=models,routes=routes,policy=policy)
    worker.validate(doc)
    if op=="preview":
        return worker.plan(models,routes,policy,d["step"])
    raw=json.dumps(doc,ensure_ascii=False,indent=2)
    check(len(raw.encode())<131072,"配置过大")
    if op=="model":
        check(not (rt.ROOT/"inbox").is_symlink(),"收件目录不能使用符号链接")
        folder=rt.ROOT/"inbox"/alias
        check(not folder.is_symlink(),"收件目录不能使用符号链接")
        folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    if op=="model" and k:
        save(rt.ROOT/"keys"/m["key_file"],k)
    save(worker.CONFIG,raw)
    if op=="remove" or (op=="model" and editing and k):
        old=dropped.get("key_file")
        if old and old.startswith("k_") and len(old)==22 and not any(v.get("key_file")==old for v in models.values()):
            (rt.ROOT/"keys"/old).unlink(missing_ok=True)
    return snapshot()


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
            check(0<n<=131072,"请求长度不正确")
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
        if sys.platform=='darwin':
            subprocess.run(['/usr/bin/open',url],check=True,timeout=6,stdout=subprocess.DEVNULL)
        elif not webbrowser.open(url,new=2):
            if srv.manage:
                raise SystemExit(1)
            print("请在本机浏览器打开此临时地址，请勿分享",url)
        try:
            while not srv.stop and time.monotonic()-srv.last<900:
                srv.handle_request()
        except KeyboardInterrupt:
            pass
