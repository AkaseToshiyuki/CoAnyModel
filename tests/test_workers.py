"""Offline integration tests. Add --codex to exercise the Codex app-server."""
from pathlib import Path
import http.server
import json
import os
import signal
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from codex_home import CodexHome

BASE = Path(__file__).resolve().parents[1]
SERVER = BASE / "plugins/coanymodel/scripts/server.py"
sys.path.insert(0,str(SERVER.parent))
import catalog
import routing
CODEX = "--codex" in sys.argv
if CODEX:
    sys.argv.remove("--codex")
SECRET = "test-secret-for-loopback-ONLY"


class Mock(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.paths.append(self.path)
        if self.path=="/redirect/models":
            self.send_response(302)
            self.send_header("Location","/v1/models")
            self.end_headers()
            return
        ok=self.path=="/v1/models" and self.headers.get("Authorization")=="Bearer "+SECRET
        self.send_response(200 if ok else 401)
        self.end_headers()
        models=[{"id":"fast","context_window":1048576,"max_output_tokens":393216,
                 "name":"Flash","effort":{"supported_levels":["low","high","max"],"default_level":"high"}},
                {"id":"local","max_model_len":480000},{"id":"plain"},{"id":SECRET},
                {"id":"provider/model","context_length":65536,"top_provider":{"max_completion_tokens":2048}},
                {"id":"plain"},{"id":"invalid","context_length":True,"max_output_tokens":-1}]
        self.wfile.write(json.dumps({"data":models}).encode() if ok else SECRET.encode())

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.received.append(data)
        task = data["messages"][-1]["content"]
        if task.startswith("parallel"):
            self.server.barrier.wait(timeout=6)
        if task.startswith("delay"):
            time.sleep(.35)
        if task.startswith("slow"):
            time.sleep(3)
        status = 200
        if self.path != "/v1/chat/completions" or self.headers.get("Authorization") != "Bearer " + SECRET:
            status = 401
        if task == "rate":
            status = 429
        if task.endswith("User request:\nReview offline transport"):
            status=502
        if task == "redirect":
            status = 307
        text = data["model"] + " " + task
        result = {"model": data["model"], "choices": [{
            "message": {"content":text, "reasoning_content":"NEVER_RETURN"},
            "finish_reason":"length" if task=="limit" else "stop"}],
            "usage":{"prompt_tokens":12, "completion_tokens":8, "total_tokens":20,
                     "completion_tokens_details":{"reasoning_tokens":5}}}
        self.send_response(status)
        if status == 307:
            self.send_header("Location","/other")
        try:
            self.end_headers()
            self.wfile.write((json.dumps(result) if status == 200 else SECRET).encode())
        except (BrokenPipeError, ConnectionResetError):
            pass


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = CodexHome()
        home = Path(cls.tmp.name)
        ch = home / ".codex"
        ch.mkdir()
        env = dict(os.environ,HOME=str(home),USERPROFILE=str(home),CODEX_HOME=str(ch),GIT_ALLOW_PROTOCOL="file",PYTHONUTF8="1")
        cls.http = http.server.ThreadingHTTPServer(("127.0.0.1",0),Mock)
        cls.http.received = []
        cls.http.paths = []
        cls.http.barrier = threading.Barrier(2)
        threading.Thread(target=cls.http.serve_forever,daemon=True).start()
        url = "http://127.0.0.1:%d/v1" % cls.http.server_port
        cfg = home / ".config/codex-model-workers"
        routing.platform.private_directory(cfg)
        routing.platform.private_directory(cfg/"keys")
        secret = cfg / "keys/demo"
        secret.write_text(SECRET)
        secret.chmod(0o600)
        cls.path = cfg / "models.json"
        models = {name:dict(model="mock-"+name,base_url=url,key_file="demo")
                  for name in ("a","b","short")}
        models["short"]["timeout"] = 1
        models["b"]["token_field"] = "max_completion_tokens"
        cls.path.write_text(json.dumps(dict(models=models,routes={"reviewer":"a","tester":"b"})))
        cls.path.chmod(0o600)
        with routing.platform.open_file(cls.path,private=True):
            pass
        if CODEX:
            stage=home/"test marketplace"
            subprocess.run([sys.executable,"-I","-B",str(BASE/"install.py"),"--stage",str(stage)],env=env,cwd=home,check=True)
            for args in (["marketplace","add",str(stage)],["add","coanymodel@coanymodel-local"]):
                subprocess.run([shutil.which("codex"),"plugin",*args],cwd=home,env=env,check=True,
                               stdout=subprocess.DEVNULL,timeout=15)
            cmd = [shutil.which("codex"),"app-server"]
        else:
            cmd = [sys.executable,"-I","-B",str(SERVER)]
        cls.proc = subprocess.Popen(cmd,cwd=home,env=env,stdout=subprocess.PIPE,
                                    stdin=subprocess.PIPE,text=True,encoding='utf-8')
        cls.seq = 0
        cls.addClassCleanup(cls.cleanup)
        init = {"clientInfo":{"name":"offline-test","version":"1.0"},"capabilities":{}}
        if CODEX:
            init["capabilities"]["experimentalApi"] = True
        else:
            init["protocolVersion"] = "2025-06-18"
        cls.rpc("initialize",init)
        cls.rpc("initialized" if CODEX else "notifications/initialized",{},True)
        if CODEX:
            cls.tid = cls.rpc("thread/start",{"cwd":str(home),"ephemeral":True})["thread"]["id"]
            d = cls.rpc("mcpServerStatus/list",{"threadId":cls.tid})
            target = next(x for x in d["data"] if x["name"]=="coanymodel")
            assert target["pluginId"]=="coanymodel@coanymodel-local", target
            assert len(target["tools"])==18, target.get("toolsError")
            cls.entry=target["tools"]["dashboard"]

        else:
            entries=cls.rpc("tools/list",{})["tools"]
            assert len(entries)==18
            cls.entry=next(t for t in entries if t["name"]=="dashboard")
        assert Path(cls.tool("models")["config"]).resolve() == cls.path.resolve(), "Expected isolated HOME"

    @classmethod
    def rpc(cls,method,params,notify=False):
        cls.seq += 1
        r = dict(method=method,params=params,jsonrpc="2.0")
        if not notify:
            r["id"] = cls.seq
        print(json.dumps(r),file=cls.proc.stdin,flush=True)
        if notify:
            return
        for line in cls.proc.stdout:
            msg = json.loads(line)
            if msg.get("id")==cls.seq:
                assert "error" not in msg,msg
                return msg["result"]
        raise RuntimeError("RPC server stopped")

    @classmethod
    def tool(cls,name,fail=False,**args):
        if name in ("spawn","analyze"):
            role = args.pop("role","analyst")
            args.setdefault("stage",{"analyst":"analysis","reviewer":"review","tester":"tests","coder":"code"}[role])
            args.setdefault("access","shareable")
            args.setdefault("intent","external")
            if "recipient" not in args:
                step = {k:v for k,v in args.items() if k in ("stage","access","intent","alias","chars","workload")}
                args["recipient"] = cls.tool("route",steps=[step])[0].get("recipient","no")
        if name=="followup":
            args.setdefault("access","shareable")
            args.setdefault("recipient",cls.tool("wait",ids=[args["id"]])[0]["recipient"])
        if CODEX:
            r = cls.rpc("mcpServer/tool/call",dict(threadId=cls.tid, server="coanymodel",
                                                   tool="worker_"+name, arguments=args))
        else:
            r = cls.rpc("tools/call",dict(name="worker_"+name,arguments=args))
        s = r["content"][0]["text"]
        assert SECRET not in s and "NEVER_RETURN" not in s
        assert bool(r.get("isError")) == fail, s
        return s if fail else json.loads(s)

    @classmethod
    def cleanup(cls):
        cls.proc.stdin.close()
        try:
            cls.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            cls.proc.terminate()
            cls.proc.wait(timeout=5)
        cls.proc.stdout.close()
        cls.http.shutdown()
        cls.http.server_close()
        cls.tmp.cleanup()

    def done(self,i):
        return self.tool("wait",ids=[i],seconds=10)[0]

    def test_01_inventory(self):
        self.assertEqual(len(self.tool("models")["models"]),3)
        self.assertEqual(self.http.received,[])

    def test_02_parallel_history(self):
        a,b = [self.tool("spawn",role=r,task="parallel "+r)["id"] for r in ("reviewer","tester")]
        for i,model in [(a,"a"),(b,"b")]:
            result = self.done(i)
            self.assertEqual(result["status"],"completed",result)
            self.assertEqual(result["reported_model"],"mock-"+model)
            self.assertEqual(result["usage"]["total_tokens"],20)
        self.assertTrue(any("max_completion_tokens" in x for x in self.http.received))
        self.tool("followup",id=a,task="追问")
        self.assertEqual(self.done(a)["text"],"mock-a 追问")
        history = self.http.received[-1]["messages"]
        self.assertEqual(len(history),4)
        self.assertNotIn("tester",json.dumps(history))
        for i in [a,b]:
            self.tool("close",id=i)
        self.assertEqual(self.tool("list"),[])

    def test_03_errors_redirect_no_retries(self):
        n = len(self.http.received)
        for task,code in [("redirect",307),("rate",429)]:
            i = self.tool("spawn",task=task,alias="a")["id"]
            self.assertIn(str(code),self.done(i)["error"])
        self.assertEqual(len(self.http.received),n+2)

    def test_04_cancel_timeout(self):
        i = self.tool("spawn",task="slow",alias="a")["id"]
        self.assertEqual(self.tool("wait",ids=[i],seconds=0)[0]["status"],"running")
        self.tool("cancel",id=i)
        self.assertEqual(self.done(i)["status"],"cancelled")
        j = self.tool("spawn",task="slow",alias="short")["id"]
        self.assertEqual(self.done(j)["status"],"failed")

    def test_05_guardrails(self):
        self.tool("spawn",alias="missing",task="x",fail=True)
        self.tool("spawn",alias="a",task="x",base_url="http://example.com",fail=True)
        self.tool("spawn",role="coder",task="x",fail=True)
        self.tool("wait",ids=["unknown"],fail=True)
        if os.name=="nt":
            subprocess.run(["icacls",str(self.path),"/grant","*S-1-1-0:R"],check=True)
        else:
            self.path.chmod(0o644)
        try:
            self.tool("models",fail=True)
        finally:
            if os.name=="nt":
                subprocess.run(["icacls",str(self.path),"/remove:g","*S-1-1-0"],check=True)
            else:
                self.path.chmod(0o600)

    def test_06_truncation(self):
        i = self.tool("spawn",task="limit",alias="b")["id"]
        self.assertTrue(self.done(i)["truncated"])

    def test_07_inbox_isolation_and_paging(self):
        folder = self.path.parent/"inbox"/"a"
        folder.mkdir(parents=True)
        (folder/"x.log").write_text("a"*4800+"tail_marker")
        if os.name=="nt":
            os.link(folder/"x.log",folder/"link.txt")
        else:
            (folder/"link.txt").symlink_to(folder/"x.log")
        for alias,filename in [("a","../x.log"),("a","link.txt"),("b","x.log"),("a",".env")]:
            self.tool("spawn",alias=alias,inputs=[filename],task="read",fail=True)
        (folder/"link.txt").unlink()
        i = self.tool("spawn",alias="a",task="read",inputs=["x.log"])["id"]
        page = self.done(i)
        self.assertEqual(page["next_offset"],1600)
        self.assertEqual(len(page["text"]),1600)
        self.assertNotIn("tail_marker",page["text"])
        n = len(self.http.received)
        other = self.tool("wait",ids=[i],offset=page["next_offset"],limit=5000)[0]
        self.assertIn("tail_marker",other["text"])
        self.assertIsNone(other["next_offset"])
        self.assertEqual(len(self.http.received),n)


    def test_08_one_call(self):
        n = len(self.http.received)
        a = self.tool("analyze",task="short analysis",role="tester",alias="a")
        self.assertEqual(a["status"],"completed")
        self.assertEqual(a["reported_model"],"mock-a")
        self.assertEqual(len(self.http.received),n+1)


    def set_policy(self,**values):
        data = json.loads(self.path.read_text())
        data["policy"] = values
        self.path.write_text(json.dumps(data))

    def test_09_rules_and_classification(self):
        self.set_policy(mode="economy",rules={"logs":"external:a","analysis":"codex"})
        n = len(self.http.received)
        cases = [("logs","restricted","bulk","blocked"),("logs","shareable","small","external"),
                 ("review","staged","bulk","external"),("review","shareable","complex","codex"),
                 ("analysis","shareable","bulk","codex"),("tests","shareable","small","codex"),
                 ("review","shareable","standard","codex"),("code","shareable","bulk","codex")]
        steps=[dict(stage=s,access=x,workload=l,chars=4200) for s,x,l,v in cases]
        self.assertEqual([r["route"] for r in self.tool("route",steps=steps)],[v for _,_,_,v in cases])
        self.tool("spawn",stage="analysis",task="x",alias="a",fail=True)
        self.tool("analyze",stage="logs",task="x",alias="b",fail=True)
        self.tool("spawn",stage="logs",task="x",recipient="old",fail=True)
        self.tool("spawn",stage="logs",task="x",access="restricted",fail=True)
        self.tool("spawn",stage="logs",task="x",access="staged",fail=True)
        self.assertEqual(len(self.http.received),n)
        a=self.tool("analyze",stage="logs",intent="auto",task="pinned")
        self.assertEqual(a["alias"],"a")
        self.set_policy(rules={"logs":"codex"})
        self.tool("followup",id=a["id"],task="again",fail=True)
        self.assertEqual(len(self.http.received),n+1)

    def test_10_modes_caps_and_usage(self):
        self.set_policy(mode="manual",rules={"review":"external:b"})
        self.tool("analyze",task="x",stage="tests",intent="auto",fail=True)
        a=self.tool("analyze",stage="review",intent="auto",task="pinned")
        self.assertEqual(a["reported_model"],"mock-b")
        self.set_policy(mode="economy",threshold=2500)
        folder=self.path.parent/"inbox"/"b"
        folder.mkdir(parents=True,exist_ok=True)
        (folder/"boundary.txt").write_text("a"*2500)
        b=self.tool("analyze",stage="tests",intent="auto",access="staged",inputs=["boundary.txt"],
                    chars=2500,task="Design tests")
        self.assertEqual(b["alias"],"b")
        n = self.tool("usage")["calls"]
        self.assertGreaterEqual(n,2)
        self.assertGreaterEqual(self.tool("usage")["reported_tokens"],40)
        self.set_policy(mode="economy",daily_limit=n)
        self.tool("analyze",stage="tests",task="limited",fail=True)
        self.assertEqual(self.tool("usage")["calls"],n)
        self.set_policy(daily_limit=0)
        self.tool("analyze",stage="review",task="paused",fail=True)
        self.set_policy()

    def test_11_hook_prompt_privacy(self):
        script=SERVER.parent/"hook.py"
        def run():
            return subprocess.check_output([sys.executable,"-I","-B",str(script)],
                env=dict(os.environ,HOME=self.tmp.name,USERPROFILE=self.tmp.name),input=b'{"prompt":"SECRET_CANARY"}').decode()
        self.set_policy()
        self.assertEqual(json.loads(run()),{})
        self.set_policy(mode="economy",rules={"tests":"external:b"})
        msg=run()
        self.assertIn("tests=external:b",msg)
        self.assertIn("intent=auto",msg)
        self.assertIn("4000 characters",msg)
        self.assertNotIn("SECRET_CANARY",msg)
        self.assertNotIn(SECRET,msg)
        self.set_policy()


    def test_12_dashboard(self):
        entry=self.entry
        self.assertEqual(entry["title"],"CoAnyModel")
        meta=entry["_meta"]
        self.assertEqual([x["type"] for x in meta["openai/ui"]["entrypoints"]],["global","thread"])
        uri=meta["ui"]["resourceUri"]
        self.assertEqual(uri,"ui://coanymodel/console-v4.html")
        if CODEX:
            result=self.rpc("mcpServer/resource/read",dict(server="coanymodel",uri=uri,threadId=self.tid))
            out=self.rpc("mcpServer/tool/call",dict(threadId=self.tid,server="coanymodel",tool="dashboard",arguments={}))
        else:
            result=self.rpc("resources/read",dict(uri=uri))
            out=self.rpc("tools/call",dict(name="dashboard",arguments={}))
        resource=result["contents"][0]
        self.assertEqual(resource["mimeType"],"text/html;profile=mcp-app")
        self.assertIn("ui/initialize",resource["text"])
        self.assertNotIn('id="key"',resource["text"])
        self.assertNotIn(SECRET,json.dumps(out))
        self.assertEqual(len(out["structuredContent"]["models"]),3)
        rows=out["structuredContent"]["recent"]
        if rows and CODEX:
            self.assertTrue(all(r["session"]==self.tid for r in rows))
        self.assertTrue(all(r["source"]=="codex" for r in rows))


    def test_dashboard_legacy_addresses(self):
        for suffix in ("3","032","033","034","034b","035","036","036b"):
            uri="ui://coanymodel/console-v"+suffix+".html"
            if CODEX:
                r=self.rpc("mcpServer/resource/read",dict(server="coanymodel",uri=uri,threadId=self.tid))
            else:
                r=self.rpc("resources/read",dict(uri=uri))
            self.assertEqual(r["contents"][0]["uri"],uri)
            self.assertIn("ui/initialize",r["contents"][0]["text"])

    def test_13_sidebar_fallback(self):
        import runpy
        script=runpy.run_path(str(SERVER.parent/"open_panel.py"))
        entry=script["launch"]
        folder=Path(self.tmp.name)/"markers"
        entry.__globals__["WAIT_DIR"]=folder
        self.assertFalse(entry(lambda url:False,0.1))
        self.assertFalse(entry(lambda url:True,0.01))
        def receive(url):
            self.assertTrue(url.endswith("/app/dashboard"))
            script["received"]()
            return True
        self.assertTrue(entry(receive,0.2))
        self.assertEqual(list(folder.iterdir()),[])


    def test_14_discovery(self):
        base="http://127.0.0.1:%d"%self.http.server_port
        rows=catalog.discover(base+"/v1/",SECRET)
        self.assertEqual(len(rows),5)
        self.assertNotIn(SECRET,json.dumps(rows))
        self.assertEqual(rows[0]["display_name"],"Flash")
        self.assertEqual(rows[0]["context_length"],1048576)
        self.assertEqual(rows[1]["context_length"],480000)
        self.assertEqual(rows[2],{"model":"plain"})
        self.assertEqual(rows[3]["max_output_tokens"],2048)
        self.assertEqual(rows[4],{"model":"invalid"})
        for path in ("/redirect","/v1"):
            with self.assertRaises(routing.Problem) as caught:
                catalog.discover(base+path,"wrong")
            self.assertNotIn(SECRET,str(caught.exception))
        self.assertEqual(self.http.paths,["/v1/models","/redirect/models","/v1/models"])

    def test_15_effort(self):
        self.assertEqual(catalog.thinking({},"api.deepseek.com"),{})
        high={"reasoning_effort":"high"}
        self.assertEqual(catalog.thinking(high,"openrouter.ai"),{"reasoning":{"effort":"high"}})
        self.assertEqual(catalog.thinking({"reasoning_effort":"none"},"api.deepseek.com"),
                         {"thinking":{"type":"disabled"}})
        choice=catalog.metadata({"reasoning":{"supported_efforts":["low","high"],"mandatory":True}},
                                "openrouter.ai")
        self.assertEqual(choice["efforts"],["low","high"])
        orig=self.path.read_text()
        try:
            doc=json.loads(orig)
            doc["models"]["a"].update(high,context_length=64000,max_parallel=2)
            self.path.write_text(json.dumps(doc))
            self.tool("analyze",alias="a",task="reason")
            self.assertEqual(self.http.received[-1]["reasoning_effort"],"high")
            self.assertEqual(self.http.received[-1]["max_tokens"],32768)
            self.tool("analyze",alias="b",task="default")
            self.assertEqual(self.http.received[-1]["max_completion_tokens"],32768)
            self.assertNotIn("reasoning_effort",self.http.received[-1])
            for invalid in ({"max_parallel":0},{"max_parallel":33},{"reasoning_effort":"bad"},
                            {"efforts":["low"]},{"max_output_tokens":512,"max_tokens":513}):
                invalid_doc=json.loads(self.path.read_text())
                invalid_doc["models"]["a"].update(invalid)
                self.path.write_text(json.dumps(invalid_doc))
                self.tool("models",fail=True)
                self.path.write_text(json.dumps(doc))
        finally:
            self.path.write_text(orig)

    def test_16_shared_slots(self):
        orig=self.path.read_text()
        old=routing.ROOT
        try:
            routing.ROOT=self.path.parent
            doc=json.loads(orig)
            doc["models"]["a"]["max_parallel"]=1
            doc["policy"]={"parallel":2}
            self.path.write_text(json.dumps(doc))
            before=self.tool("usage")["calls"]
            with routing.claim_slot("a",2,1):
                self.assertIn("Model concurrency",self.tool("spawn",alias="a",task="busy",fail=True))
                with routing.claim_slot("b",2,2):
                    self.assertIn("Concurrency limit",self.tool("spawn",alias="b",task="busy",fail=True))
                self.assertEqual(self.tool("usage")["calls"],before)
                self.assertEqual(self.tool("analyze",alias="b",task="ok")["status"],"completed")
            self.assertEqual(self.tool("analyze",alias="a",task="ok")["status"],"completed")
        finally:
            routing.ROOT=old
            self.path.write_text(orig)

    def test_17_panel_settings(self):
        def panel(name,**args):
            if CODEX:
                return self.rpc("mcpServer/tool/call",dict(threadId=self.tid,server="coanymodel",tool=name,arguments=args))
            return self.rpc("tools/call",dict(name=name,arguments=args))
        orig=self.path.read_text()
        try:
            panel("coanymodel_save",language="en")
            d=panel("dashboard")["structuredContent"]
            self.assertEqual(d["language"],"en")
            self.assertNotIn("base_url",d["models"][0])
            form={k:d[k] for k in ("revision","policy","routes")}
            bad=panel("coanymodel_save",**form,tuning={"a":{"key_file":"secret"}})
            self.assertTrue(bad["isError"])
            out=panel("coanymodel_save",**form,tuning={"a":{"max_parallel":2,"reasoning_effort":"low"}})
            self.assertEqual(out["structuredContent"]["models"][0]["reasoning_effort"],"low")
            self.assertNotIn(SECRET,json.dumps(out))
        finally:
            self.path.write_text(orig)


    def test_18_editor_ack(self):
        import panel
        from unittest.mock import patch
        def child(code):
            return subprocess.Popen([sys.executable,"-c",code],stdout=subprocess.PIPE)
        with child("import time;print(1,flush=True);time.sleep(.25)") as ok:
            with patch.object(panel.subprocess,"Popen",return_value=ok) as start:
                self.assertEqual(panel.launch_editor(),"ready")
                self.assertEqual(panel.launch_editor(),"ready")
                self.assertEqual(start.call_count,1)
        with child("import time;time.sleep(.1)") as late:
            with patch.object(panel.subprocess,"Popen",return_value=late):
                self.assertEqual(panel.launch_editor(.01),"unconfirmed")
        with child("raise SystemExit(1)") as failed:
            with patch.object(panel.subprocess,"Popen",return_value=failed):
                self.assertTrue(panel.call("coanymodel_setup",{})["isError"])
        html=panel.resource()["text"]
        self.assertIn("launch-status",html)
        self.assertNotIn("bottom:22px",html)
        self.assertNotIn("X-Local",html)


    def test_19_autosave_and_stale_window(self):
        import panel
        html=panel.resource()["text"]
        for target in ('id="save"','id="reload"','id="exit"','id="modelForm"'):
            self.assertNotIn(target,html)
        for fn in ("flushSettings","mergeSettings","syncView"):
            self.assertIn(fn,html)
        def call(name,**args):
            if CODEX:
                return self.rpc("mcpServer/tool/call",dict(threadId=self.tid,server="coanymodel",tool=name,arguments=args))
            return self.rpc("tools/call",dict(name=name,arguments=args))
        orig=self.path.read_text()
        try:
            old=call("dashboard")["structuredContent"]
            form={k:old[k] for k in ("revision","policy","routes")}
            form["policy"]["threshold"]=6578
            first=call("coanymodel_save",**form)
            self.assertEqual(first["structuredContent"]["policy"]["threshold"],6578)
            form["policy"]["threshold"]=4892
            self.assertTrue(call("coanymodel_save",**form)["isError"])
            self.assertEqual(call("dashboard")["structuredContent"]["policy"]["threshold"],6578)
        finally:
            self.path.write_text(orig)

    def test_20_unlimited_daily_calls(self):
        self.set_policy(mode="economy")
        self.assertIsNone(self.tool("models")["policy"]["daily_limit"])
        orig=routing.ROOT,routing.DB
        try:
            with tempfile.TemporaryDirectory() as tmp:
                routing.ROOT=Path(tmp)
                routing.DB=Path(tmp)/"limit.sqlite3"
                for i in range(33):
                    routing.reserve("a","logs",4,None)
                self.assertEqual(routing.usage()["calls"],33)
                for limit in (30,0):
                    with self.assertRaises(routing.Problem):
                        routing.reserve("a","logs",4,limit)
                routing.reserve("a","logs",4,34)
        finally:
            routing.ROOT,routing.DB=orig
            self.set_policy()

    def test_21_automatic_staged_analysis(self):
        folder=self.path.parent/"inbox"/"b"
        folder.mkdir(parents=True,exist_ok=True)
        sample=folder/"fixture.diff"
        sample.write_text("first line\ncheck_marker\n"+"z"*2156,encoding="utf-8")
        orig=self.path.read_text()
        try:
            doc=json.loads(orig)
            doc["models"]["b"]["reasoning_effort"]="high"
            doc["policy"]={"mode":"economy","threshold":2000}
            self.path.write_text(json.dumps(doc))
            step=dict(stage="tests",workload="bulk",chars=2180,intent="auto",access="staged",alias="b")
            plan=self.tool("route",steps=[step])[0]
            self.assertEqual(plan["route"],"external")
            n=len(self.http.received)
            result=self.tool("analyze",inputs=[sample.name],task="Design tests for `check_marker`",
                             recipient=plan["recipient"],**step)
            self.assertEqual(result["status"],"completed")
            self.assertEqual(result["literal_matches"][0]["line"],2)
            self.assertGreater(len(result["text"]),2156)
            self.assertIsNone(result["next_offset"])
            self.assertEqual(self.http.received[-1]["reasoning_effort"],"low")
            self.assertEqual(result["requested_effort"],"low")
            self.assertEqual(result["usage"]["reasoning_tokens"],5)
            self.assertEqual(result["usage"]["total_tokens"],20)
            self.assertEqual(len(self.http.received),n+1)
            self.assertEqual(self.tool("route",steps=[dict(step,alias="a")])[0]["route"],"blocked")
            self.assertEqual(self.tool("models")["policy"]["quick"],1)
        finally:
            self.path.write_text(orig)

    def batch_items(self,tasks,alias="a"):
        step=dict(stage="review",access="shareable",intent="external",alias=alias)
        dest=self.tool("route",steps=[step])[0]["recipient"]
        return [dict(step,task=t,recipient=dest) for t in tasks]

    def test_23_batch_parallel_barrier_and_validation(self):
        items=self.batch_items(["parallel first","parallel second"])
        n=len(self.http.received)
        self.tool("batch",tasks=[items[0],dict(items[1],recipient="wrong")],fail=True)
        self.tool("batch",tasks=[items[0],dict(items[1],access="restricted")],fail=True)
        self.assertEqual(len(self.http.received),n)
        results=self.tool("batch",tasks=items)
        self.assertEqual([j.get("text") for j in results],["mock-a parallel first","mock-a parallel second"])
        self.assertEqual(len(self.http.received),n+2)
        for j in results:
            self.assertIn("queue_ms",j)
            self.assertIn("elapsed_ms",j)
            self.tool("close",id=j["id"])

    def test_24_queue_cancel_and_drain(self):
        self.set_policy(parallel=1)
        try:
            n=self.tool("usage")["calls"]
            jobs=self.tool("batch",tasks=self.batch_items(["delay A","delay B","skip"]),seconds=0)
            self.assertEqual(jobs[-1]["status"],"queued")
            self.assertEqual(self.tool("cancel",id=jobs[-1]["id"])["status"],"cancelled")
            rows=self.tool("wait",wait_all=True,ids=[j["id"] for j in jobs],seconds=15)
            self.assertEqual([r["status"] for r in rows],["completed","completed","cancelled"])
            self.assertGreater(rows[1]["queue_ms"],300)
            self.assertEqual(self.tool("usage")["calls"],n+2)
            for r in rows:self.tool("close",id=r["id"])
        finally:
            self.set_policy()

    def test_25_queue_expiry_and_network_timeout(self):
        self.set_policy(parallel=1)
        try:
            n=len(self.http.received)
            jobs=self.tool("batch",tasks=self.batch_items(["slow A","skip"]),queue_seconds=1)
            self.assertEqual(jobs[0]["status"],"completed")
            self.assertIn("Queue timeout",jobs[1]["error"])
            self.assertEqual(len(self.http.received),n+1)
            for j in jobs:self.tool("close",id=j["id"])
            rows=self.tool("batch",tasks=self.batch_items(["slow B"],"short"))
            self.assertEqual(rows[0]["status"],"failed")
            self.assertEqual(rows[0]["timeout_s"],1)
            self.assertEqual(len(self.http.received),n+2)
            self.tool("close",id=rows[0]["id"])
        finally:
            self.set_policy()

    def test_26_queue_daily_cap(self):
        n=self.tool("usage")["calls"]
        self.set_policy(parallel=1,daily_limit=n+1)
        try:
            items=self.batch_items(["delay A","skip"])
            jobs=self.tool("batch",tasks=items)
            self.assertEqual([j["status"] for j in jobs],["completed","failed"])
            self.assertEqual(self.tool("usage")["calls"],n+1)
            for j in jobs:self.tool("close",id=j["id"])
        finally:
            self.set_policy()

    def test_27_batch_shared_slot_and_recheck(self):
        orig=self.path.read_text()
        old=routing.ROOT
        try:
            routing.ROOT=self.path.parent
            self.set_policy(parallel=1)
            items=self.batch_items(["never dispatch"])
            n=self.tool("usage")["calls"]
            with routing.claim_slot("other",1,1):
                [job]=self.tool("batch",tasks=items,seconds=0)
                self.assertEqual(job["status"],"queued")
                self.set_policy(daily_limit=0)
            self.assertEqual(self.done(job["id"])["status"],"failed")
            self.assertEqual(self.tool("usage")["calls"],n)
            self.tool("close",id=job["id"])
        finally:
            routing.ROOT=old
            self.path.write_text(orig)

    def test_28_preview_budgets(self):
        self.set_policy(mode="economy")
        try:
            steps=[dict(stage="review",access="staged",chars=size) for size in (4000,20000,50000)]
            self.assertEqual([r["timeout_s"] for r in self.tool("route",steps=steps)],[180,300,420])
        finally:
            self.set_policy()

    def test_22_direct_panel(self):
        def call(name,**args):
            if CODEX:
                return self.rpc("mcpServer/tool/call",dict(threadId=self.tid,server="coanymodel",tool=name,arguments=args))
            return self.rpc("tools/call",dict(name=name,arguments=args))
        d=call("dashboard")["structuredContent"]
        m=next(x for x in d["models"] if x["alias"]=="a")
        params=dict(chat="a"*32,alias="a",revision=d["revision"],destination=m["destination"],messages=["hello","first","second"])
        n=len(self.http.received)
        for change in [dict(alias="b"),dict(revision="obsolete"),dict(messages=["invalid","even"])]:
            self.assertTrue(call("coanymodel_direct",**dict(params,**change))["isError"])
        self.assertEqual(len(self.http.received),n)
        result=call("coanymodel_direct",**params)
        self.assertFalse(result.get("isError"),result)
        self.assertEqual(result["structuredContent"]["text"],"mock-a second")
        row=call("dashboard")["structuredContent"]["recent"][0]
        self.assertEqual((row["session"],row["source"]),("a"*32,"panel"))
        self.assertNotIn("a"*32,json.dumps(self.http.received[-1]))
        self.assertEqual(len(self.http.received),n+1)
        self.assertEqual([r["role"] for r in self.http.received[-1]["messages"]],["system","user","assistant","user"])
        self.assertNotIn(SECRET,json.dumps(result))


    def test_28b_duplicate_automatic_report(self):
        self.set_policy(mode="maximum")
        try:
            item=dict(self.batch_items(["identical"])[0],intent="auto")
            item.pop("alias")
            n=len(self.http.received)
            self.tool("batch",tasks=[item,item],one_shot=True,fail=True)
            self.assertEqual(len(self.http.received),n)
        finally:
            self.set_policy()

    def test_29_one_shot_batch(self):
        items=self.batch_items(["parallel left","parallel right"])
        n=len(self.http.received)
        result=self.tool("batch",tasks=items,one_shot=True)
        self.assertEqual([j["text"] for j in result],["mock-a "+i["task"] for i in items])
        self.assertTrue(all(j["released"] for j in result))
        self.assertFalse({j["id"] for j in result}&{j["id"] for j in self.tool("list")})
        self.assertEqual(len(self.http.received),n+2)

    def test_30_one_shot_paging(self):
        n=len(self.http.received)
        j=self.tool("analyze",task="x"*3500,one_shot=True,alias="a")
        self.assertEqual(j["next_offset"],3200)
        self.assertNotIn("released",j)
        self.tool("followup",id=j["id"],recipient=j["recipient"],task="extra",fail=True)
        skip=self.tool("wait",ids=[j["id"]],offset=3501)[0]
        self.assertNotIn("released",skip)
        page=self.tool("wait",ids=[j["id"]],offset=3200)[0]
        self.assertTrue(page["released"])
        self.assertEqual(j["text"]+page["text"],"mock-a "+"x"*3500)
        self.assertNotIn(j["id"],[r["id"] for r in self.tool("list")])
        self.assertEqual(page,self.tool("wait",ids=[j["id"]],offset=3200)[0])
        self.assertEqual(len(self.http.received),n+1)

    def test_31_one_shot_pending_and_failure(self):
        n=len(self.http.received)
        jobs=self.tool("batch",tasks=self.batch_items(["delay wait","rate"]),one_shot=True,seconds=0)
        self.assertTrue(all(j["status"]=="queued" for j in jobs))
        rows=self.tool("wait",ids=[j["id"] for j in jobs],wait_all=True,seconds=10)
        self.assertEqual([r["status"] for r in rows],["completed","failed"])
        self.assertTrue(all(r["released"] for r in rows))
        self.assertEqual(len(self.http.received),n+2)

    def test_32_manual_staged_evidence(self):
        folder=self.path.parent/"inbox"/"a"
        folder.mkdir(parents=True,exist_ok=True)
        (folder/"lines.txt").write_text("first\nmanual_marker",encoding="utf-8")
        j=self.tool("analyze",task="Find `manual_marker`",alias="a",inputs=["lines.txt"],
                    access="staged",intent="external",one_shot=True)
        self.assertEqual(j["literal_matches"][0]["line"],2)

    def test_33_cancel_queued_one_shot(self):
        self.set_policy(parallel=1)
        try:
            n=len(self.http.received)
            jobs=self.tool("batch",tasks=self.batch_items(["delay wait","skip"]),one_shot=True,seconds=0)
            self.tool("cancel",id=jobs[1]["id"])
            rows=self.tool("wait",ids=[j["id"] for j in jobs],wait_all=True,seconds=10)
            self.assertEqual([r["status"] for r in rows],["completed","cancelled"])
            self.assertTrue(all(r["released"] for r in rows))
            self.assertEqual(len(self.http.received),n+1)
        finally:
            self.set_policy()


    def test_35_intensive_and_economy_guard(self):
        self.set_policy(mode="intensive")
        try:
            step=dict(stage="review",access="shareable",intent="auto",workload="small")
            plan=self.tool("route",steps=[step])[0]
            self.assertEqual(plan["route"],"parallel")
            req=dict(step,recipient=plan["recipient"],task="delay independent review")
            for jobs in (lambda:self.tool("batch",tasks=[req],one_shot=True),
                         lambda:[self.tool("analyze",one_shot=True,**req)]):
                job=jobs()[0]
                self.assertTrue(job["parallel"])
                self.assertIn(job["status"],("queued","running"))
                result=self.tool("wait",ids=[job["id"]],seconds=10,wait_all=True)[0]
                self.assertTrue(result["released"])
                self.assertEqual(result["status"],"completed")
                self.assertIn("independently",self.http.received[-1]["messages"][0]["content"])
            self.set_policy(mode="economy")
            n=len(self.http.received)
            folder=self.path.parent/"inbox"/"a"
            folder.mkdir(parents=True,exist_ok=True)
            (folder/"small.diff").write_text("a"*99)
            (folder/"large.diff").write_text("a"*48980)
            step.update(access="staged",workload="bulk",chars=48980)
            for name,task in (("small.diff","Review this code"),("large.diff","仅给文件名和行号"),
                               ("large.diff","count matching lines"),("large.diff","unclear task")):
                self.tool("analyze",**step,inputs=[name],task=task,fail=True)
            self.assertEqual(len(self.http.received),n)
        finally:
            self.set_policy()

    def test_34_maximum_dispatch_and_off_drain(self):
        self.set_policy(mode="maximum",parallel=1)
        try:
            steps=[dict(stage="review",access="shareable",intent="auto",chars=10,workload=k)
                   for k in ("small","complex")]
            plans=self.tool("route",steps=steps)
            self.assertEqual([p["route"] for p in plans],["external","external"])
            jobs=self.tool("batch",tasks=[dict(s,task=s["workload"],recipient=p["recipient"])
                for s,p in zip(steps,plans)],one_shot=True)
            self.assertTrue(all(j["released"] and j["status"]=="completed" for j in jobs))
            n=len(self.http.received)
            jobs=self.tool("batch",tasks=self.batch_items(["delay dispatch","do not send"]),seconds=0)
            for _ in range(150):
                if len(self.http.received)>n:break
                time.sleep(.01)
            self.assertEqual(len(self.http.received),n+1)
            # Replace atomically so background dispatch always sees a valid policy.
            temp=self.path.with_suffix(".tmp")
            doc=json.loads(self.path.read_text())
            doc["policy"]["mode"]="off"
            routing.platform.save(temp,json.dumps(doc))
            temp.replace(self.path)
            time.sleep(.85)
            self.assertEqual(len(self.http.received),n+1)
            self.tool("models",fail=True)
            self.set_policy()
            results=self.tool("wait",ids=[j["id"] for j in jobs],wait_all=True,seconds=5)
            self.assertEqual([j["status"] for j in results],["completed","failed"])
            for j in results:self.tool("close",id=j["id"])
        finally:
            self.set_policy()

    def test_36_preplanned_single_call(self):
        folder=self.path.parent/"inbox"/"a"
        folder.mkdir(parents=True,exist_ok=True)
        (folder/"changes.txt").write_text("start\nspecial anchor\nend\n"+"x"*20000)
        self.set_policy(mode="economy")
        try:
            n=len(self.http.received)
            raw=subprocess.check_output([sys.executable,"-I","-B",str(SERVER.parent/"hook.py")],
                    env=dict(os.environ,HOME=self.tmp.name,USERPROFILE=self.tmp.name),
                    input=b'{"prompt":"Review changes.txt"}')
            msg=json.loads(raw)["hookSpecificOutput"]["additionalContext"]
            self.assertNotIn("worker_route",msg)
            self.assertNotIn(SECRET,msg)
            self.assertIn("worker_analyze",msg)
            target=json.JSONDecoder().raw_decode(msg.split("recipient=",1)[1])[0]
            args=dict(task="Review the `special anchor`",recipient=target,inputs=["changes.txt"],
                      access="staged",stage="review",intent="auto",chars=5000,one_shot=True)
            self.tool("analyze",**dict(args,recipient=target+"-changed"),fail=True)
            self.assertEqual(len(self.http.received),n)
            result=self.tool("analyze",**args)
            self.assertEqual(result["status"],"completed")
            self.assertIn("1 start",result["literal_matches"][0]["context"])
            self.assertEqual(len(self.http.received),n+1)
            self.assertNotIn("recipient",result)
            body=self.http.received[-1]["messages"][-1]["content"]
            instructions=self.http.received[-1]["messages"][0]["content"]
            self.assertIn("Trace the observable harm",instructions)
            self.assertIn("two short exact code substrings",instructions)
            self.assertNotIn("Give one distinctive",instructions)
            self.assertEqual(body.count("special anchor"),2)
            self.assertTrue(body.endswith("User request:\n"+args["task"]))
            # Reproduce host omission of optional chars after tool approval.
            del args["chars"]
            confirmed=self.tool("analyze",**args)
            self.assertEqual(confirmed["status"],"completed")
            self.assertEqual(len(self.http.received),n+2)
            self.assertEqual(body,self.http.received[-1]["messages"][-1]["content"])
        finally:
            self.set_policy()

    def test_37_no_resend_and_cooldown(self):
        folder=self.path.parent/"inbox"/"a"
        folder.mkdir(parents=True,exist_ok=True)
        (folder/"offline.txt").write_text("--- start.py\n"+"public line\n"*1800)
        self.set_policy(mode="economy")
        try:
            n=len(self.http.received)
            step=dict(stage="review",intent="auto",access="staged",chars=4800)
            target=self.tool("route",steps=[step])[0]["recipient"]
            args=dict(step,task="Review offline transport",inputs=["offline.txt"],one_shot=True,recipient=target)
            failure=self.tool("analyze",**args)
            self.assertEqual(failure["status"],"failed")
            self.assertEqual(failure["fallback"]["inputs"][0]["sample"],[[1,1]])
            self.assertTrue(failure["released"])
            self.assertEqual(self.tool("route",steps=[step])[0]["route"],"codex")
            self.tool("analyze",fail=True,**args)
            self.assertEqual(len(self.http.received),n+1)
            self.assertEqual(self.tool("analyze",**dict(args,intent="external",task="Review again"))["status"],"completed")
            self.assertEqual(self.tool("route",steps=[step])[0]["route"],"external")
        finally:
            self.set_policy()

if __name__=="__main__":
    if hasattr(signal,"alarm"):signal.alarm(100)
    unittest.main(verbosity=2)
