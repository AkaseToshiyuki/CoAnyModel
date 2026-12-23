"""Offline quota, handoff, evidence and standalone continuation checks."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SCRIPTS=Path(__file__).resolve().parents[1]/"plugins/coanymodel/scripts"
sys.path.insert(0,str(SCRIPTS))
import economy
import hook
import local_index
import quota
import resume_external as resume
import routing as rt
import server


class EconomyTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        cfg=self.home/".config"/"codex-model-workers"
        for mod,k,val in [(rt,"ROOT",cfg),(rt,"DB",cfg/"activity.sqlite3"),
                          (server,"ROOT",cfg),(server,"CONFIG",cfg/"models.json")]:
            override=patch.object(mod,k,val)
            override.start()
            self.addCleanup(override.stop)
        self.doc=dict(models={"sample":dict(model="abc",base_url="http://127.0.0.1:1/v1",reasoning_effort="high")},
                      routes={"analyst":"sample"},policy={"mode":"economy"})
        quota.io.save(server.CONFIG,json.dumps(self.doc))
        self.now=int(time.time())
        self.event={"cwd":str(self.home),"session_id":"fixture","prompt":"PRIVATE_INPUT_DO_NOT_STORE"}
        self.env=dict(os.environ,HOME=str(self.home),USERPROFILE=str(self.home),CODEX_HOME=str(self.home/".codex"))

    def test_recent_calls_cap_and_late_finish(self):
        first=rt.reserve("a","review",100,None,"first")
        for n in range(101):
            row=rt.reserve("a","review",10,102,"thread-"+str(n))
            rt.finish(row,dict(status="completed",usage={"total_tokens":5},text="ok"))
        rt.finish(first,dict(status="completed",usage={"total_tokens":13}))
        self.assertEqual([r["session"] for r in rt.recent()],["thread-"+str(i) for i in range(100,0,-1)])
        self.assertEqual(rt.usage()["calls"],102)
        self.assertEqual(rt.usage()["completed"],102)
        self.assertEqual(rt.usage()["reported_tokens"],518)
        self.assertEqual(rt.usage()["without_usage"],0)
        with self.assertRaises(rt.Problem):
            rt.reserve("a","review",10,102)
        db=rt.sqlite3.connect(str(rt.DB))
        try:
            for table in ("calls","details"):
                self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0],100)
        finally:
            db.close()

    def test_history_migration_and_title(self):
        db=rt.sqlite3.connect(str(rt.DB))
        try:
            db.execute("CREATE TABLE calls(day, alias, stage, started, chars, status, elapsed_ms, tokens, answer_chars)")
            db.executemany("INSERT INTO calls VALUES(?, 'a','logs',?,1,'completed',15,7,5)",
                           [(rt.today(),i) for i in range(120)])
            db.commit()
        finally:
            db.close()
        self.assertEqual(len(rt.recent()),100)
        self.assertIsNone(rt.recent()[0]["session"])
        self.assertEqual(rt.usage()["reported_tokens"],840)
        row=rt.reserve("a","logs",12,None,"fixture")
        rt.finish(row,dict(status="failed",error="API HTTP 429. SECRET"))
        (self.home/"session_index.jsonl").write_text('{"id":"fixture","thread_name":"Test title"}\n',encoding="utf-8")
        with patch.dict(os.environ,CODEX_HOME=str(self.home)):
            latest=rt.recent()[0]
        self.assertEqual(latest["title"],"Test title")
        self.assertEqual(latest["error"],"HTTP 429")
        self.assertEqual(rt.usage()["calls"],121)
        self.assertNotIn(b"SECRET",rt.DB.read_bytes())
        self.assertNotIn(b"Test title",rt.DB.read_bytes())

    def test_missing_script(self):
        with patch.object(server,"__file__",str(self.home/"removed"/"server.py")):
            with self.assertRaisesRegex(rt.Problem,"Restart Codex"):
                server.start({})
        self.assertFalse(rt.DB.exists())

    def test_both_windows(self):
        for minutes,expected in [(300,"5h"),(10080,"7d")]:
            window=dict(windowDurationMins=minutes,usedPercent=90,resetsAt=self.now+600)
            payload=dict(rateLimitsByLimitId={"codex":dict(primary=None,secondary=window)})
            with patch.object(quota,"probe",return_value=payload) as probe:
                state=quota.current(90,True)
                self.assertEqual(state["windows"][0]["window"],expected)
                self.assertTrue(state["near"])
                self.assertFalse(quota.current(91,True)["near"])
                self.assertFalse(quota.current(0,True)["near"])
                self.assertEqual(probe.call_count,1)
            self.assertEqual(quota.normalize(payload,self.now+600),[])
            (rt.ROOT/".quota.json").unlink()
        self.assertEqual(quota.normalize({"rateLimits":{"primary":None}},self.now),[])
        with patch.object(quota,"probe",side_effect=OSError):
            self.assertFalse(quota.current(90,True)["near"])

    def test_hook_and_local_plan(self):
        payload={"at":self.now,"windows":[dict(window="5h",used=92,reset=self.now+60)]}
        quota.io.save(rt.ROOT/".quota.json",json.dumps(payload))
        def run(*args):
            raw=subprocess.check_output([sys.executable,"-B","-I",str(SCRIPTS/"hook.py"),*args],
                    input=json.dumps(self.event).encode(),env=self.env,cwd=self.home)
            self.assertNotIn(self.event["prompt"].encode(),raw)
            return json.loads(raw).get("hookSpecificOutput",{})
        ref=quota.checkpoint_id(self.event)
        self.assertIn(ref,run()["additionalContext"])
        self.assertIn(ref,run("--after")["additionalContext"])
        self.assertNotEqual(ref,quota.checkpoint_id(dict(self.event,session_id="other")))
        path=quota.path_for(ref)
        self.assertNotIn(self.event["prompt"],path.read_text(encoding="utf-8"))
        if os.name!="nt":
            self.assertEqual(path.stat().st_mode&0o777,0o600)
        fields=dict(ref=ref,goal="目标",plan="review",acceptance="tests pass",progress="pending")
        with patch.object(quota,"open_terminal",return_value=True,create=True) as launch:
            result=server.call("worker_handoff",fields)
            self.assertTrue(result["saved"])
            self.assertFalse(result["terminal_requested"])
            server.call("worker_handoff",fields)
            launch.assert_not_called()
            self.assertEqual(quota.read(path)["acceptance"],"tests pass")
            self.assertEqual(run("--after"),{})
            with self.assertRaises(rt.Problem):
                server.call("worker_handoff",dict(fields,ref="../escape"))
        self.assertEqual(list(resume.latest().values())[0]["goal"],"目标")
        payload["windows"][0]["reset"]=self.now-1
        quota.io.save(rt.ROOT/".quota.json",json.dumps(payload))
        self.assertFalse(quota.current(90)["near"])

    def test_matching_role_and_effort(self):
        models,routes,p=server.config()
        step=dict(stage="logs",access="staged",workload="bulk",chars=20000,intent="auto",alias="sample")
        self.assertEqual(rt.decide(models,routes,p,step)["route"],"external")
        self.assertEqual(rt.decide(models,routes,p,dict(step,alias="other"))["route"],"blocked")
        model=models["sample"]
        self.assertEqual(economy.settings(model,p,step)["reasoning_effort"],"low")
        self.assertEqual(economy.settings(model,dict(p,quick=0),step)["reasoning_effort"],"high")
        self.assertEqual(economy.settings(dict(model,efforts=["high"]),p,step)["reasoning_effort"],"high")
        self.assertEqual(economy.settings(model,p,dict(step,intent="external")),model)
        self.assertEqual(model["reasoning_effort"],"high")

    def test_literal_evidence(self):
        rows=economy.evidence("See `os.fstat(fd)` and `invented`",[dict(name="sample.diff",text="a\nb = os.fstat(fd)")])
        self.assertEqual(rows,[dict(file="sample.diff",line=2,literal="os.fstat(fd)")])

    def test_user_control(self):
        marker=self.home/"sample.txt"
        marker.write_text("public",encoding="utf-8")
        with patch.object(resume,"approved",return_value=False):
            self.assertIsNone(resume.action('{"read":"sample.txt"}',self.home))
            self.assertIsNone(resume.action('{"run":["not-executed"]}',self.home))
        with patch.object(resume,"approved",return_value=True):
            self.assertEqual(resume.action('{"read":"sample.txt"}',self.home),"public")
            with self.assertRaises(rt.Problem):
                resume.action('{"read":"../outside.txt"}',self.home)
            self.assertIn("exit 0",resume.action(json.dumps({"run":[sys.executable,"-V"]}),self.home))


    def test_external_session_without_codex(self):
        import http.server
        import threading
        calls=[]
        class API(http.server.BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                replies=[json.dumps({"read":"fixture.txt"}),"ACCEPTED"]
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"model":"abc","choices":[{
                    "message":{"content":replies[len(calls)-1]},"finish_reason":"stop"}]}).encode())
        (self.home/"fixture.txt").write_text("test-output-42",encoding="utf-8")
        ref=quota.prepare(self.event,{"near":True,"windows":[]})
        server.call("worker_handoff",dict(ref=ref,goal="Check fixture",plan="Inspect",
                    acceptance="Confirm 42",progress="new"))
        with http.server.ThreadingHTTPServer(("127.0.0.1",0),API) as httpd:
            self.doc["models"]["sample"]["base_url"]="http://127.0.0.1:%d/v1"%httpd.server_port
            self.doc["policy"]["daily_limit"]=2
            quota.io.save(server.CONFIG,json.dumps(self.doc))
            threading.Thread(target=httpd.serve_forever,daemon=True).start()
            try:
                args=[sys.executable,"-I","-X","utf8","-B",str(SCRIPTS/"resume_external.py"),"--ref",ref]
                out=subprocess.check_output(args,cwd=self.home,input=b"y\nnext\ny\ny\n/quit\n",
                    env=dict(self.env,PATH=""),timeout=15)
                self.assertIn(b"ACCEPTED",out)
                self.assertEqual(len(calls),2)
                self.assertIn("Confirm 42",str(calls[0]))
                self.assertNotIn("test-output-42",str(calls[0]))
                self.assertIn("test-output-42",str(calls[1]))
                self.assertNotIn(self.event["prompt"],str(calls))
                self.assertNotIn(str(self.home),str(calls))
                self.assertEqual(rt.usage()["completed"],2)
                with self.assertRaises(rt.Problem):
                    resume.request("sample",rt.target("sample",self.doc["models"]["sample"]),[])
            finally:
                httpd.shutdown()


    def test_timeout_budgets_and_stale_worker(self):
        models,_,policy=server.config()
        model=models["sample"]
        step=dict(intent="auto",workload="bulk",chars=99999)
        for chars,seconds in [(100,180),(15999,180),(16000,300),(47999,300),(48000,420)]:
            self.assertEqual(economy.settings(model,policy,step,chars)["timeout"],seconds)
            self.assertEqual(economy.settings(dict(model,timeout=7),policy,step,chars)["timeout"],7)
        with patch.object(server,"LOADED",()):
            self.assertTrue(server.inventory()["needs_reload"])
            with self.assertRaisesRegex(rt.Problem,"Restart Codex"):
                server.worker_script()

    def test_guards_skip_unusable_models(self):
        self.doc["policy"].update(auto_open=0,warn_at=0)
        quota.io.save(rt.ROOT/".quota.json",json.dumps({"at":self.now,"windows":[
            dict(window="7d",used=98,reset=self.now+600)]}))
        rt.reserve("sample","review",5,None)
        for limit in [0,1,None]:
            self.doc["policy"]["daily_limit"]=limit
            if limit is None:
                self.doc["models"]["sample"]["key_file"]="absent"
            quota.io.save(server.CONFIG,json.dumps(self.doc))
            raw=subprocess.check_output([sys.executable,"-I","-B",str(SCRIPTS/"hook.py")],
                  input=json.dumps(self.event).encode(),env=self.env,timeout=6)
            self.assertNotIn("decision",json.loads(raw))
            self.assertNotIn("worker_route",raw.decode())
            self.assertFalse((rt.ROOT/".drafts").exists())

    def test_remaining_thresholds(self):
        import protection
        p=server.config()[2]
        def simulate(policy,**used):
            rows=[dict(window=k,used=v,reset=self.now+1800) for k,v in used.items()]
            quota.io.save(rt.ROOT/".quota.json",json.dumps(dict(at=self.now,windows=rows)))
            return protection.state(policy,refresh=False)
        self.assertEqual(simulate(p,**{"5h":95,"7d":97})["triggered"],["5h"])
        self.assertEqual(simulate(p,**{"5h":94,"7d":98})["triggered"],["7d"])
        self.assertEqual(simulate(p,**{"5h":95,"7d":98})["triggered"],["5h","7d"])
        self.assertFalse(simulate(p,**{"5h":94.99,"7d":97.99})["active"])
        self.assertFalse(simulate(p)["active"])
        self.assertFalse(simulate(dict(p,protection=0),**{"7d":100})["active"])
        self.assertTrue(simulate(dict(p,protect5=21,warn_at=0),**{"5h":79})["active"])
        self.assertTrue(simulate(dict(p,protect7=10),**{"7d":90})["active"])
        self.assertFalse(simulate(dict(p,protect7=0),**{"7d":99})["active"])
        self.assertFalse(simulate(p,**{"7d":1})["active"])
        for bad in (-1,101,None,False,0.8):
            with self.assertRaises(rt.Problem):
                rt.policy({"protect5":bad},{})

    def test_window_expiry_and_partial_refresh(self):
        import protection
        p=server.config()[2]
        rows=[dict(window="5h",used=99,reset=self.now-1),dict(window="7d",used=99,reset=self.now+600)]
        quota.io.save(rt.ROOT/".quota.json",json.dumps(dict(at=self.now-60,windows=rows)))
        with patch.object(quota,"probe",side_effect=OSError):
            self.assertEqual(protection.state(p)["triggered"],["7d"])
        with patch.object(quota,"probe",return_value={"rateLimits":{"primary":{
                "windowDurationMins":10080,"usedPercent":0,"resetsAt":self.now+86400}}}):
            self.assertFalse(protection.state(p)["active"])

    def test_guarded_prompt(self):
        import protection
        self.doc["policy"].update(auto_open=0,warn_at=0)
        quota.io.save(server.CONFIG,json.dumps(self.doc))
        quota.io.save(rt.ROOT/".quota.json",json.dumps({"at":self.now,"windows":[
            dict(window="7d",used=98,reset=self.now+600)]}))
        raw=subprocess.check_output([sys.executable,"-I","-B",str(SCRIPTS/"hook.py")],
              input=json.dumps(self.event).encode(),env=self.env,timeout=6)
        self.assertEqual(json.loads(raw)["decision"],"block")
        self.assertNotIn(self.event["prompt"].encode(),raw)
        self.assertEqual(rt.usage()["calls"],0)
        [draft]=protection.drafts()
        self.assertEqual(protection.context(draft["key"])["text"],self.event["prompt"])
        path=protection.path_for(draft["key"])
        if os.name!="nt":
            self.assertEqual(path.stat().st_mode&0o777,0o600)
        os.utime(path,(self.now-601,self.now-601))
        self.assertFalse(protection.drafts())
        self.assertFalse(path.exists())
        with self.assertRaises(rt.Problem):
            protection.context("../foo")


    def test_age_per_window(self):
        path=rt.ROOT/".quota.json"
        rows=[dict(window="5h",used=12,reset=self.now-1),dict(window="7d",used=99,reset=self.now+500)]
        quota.io.save(path,json.dumps(dict(at=self.now-60,windows=rows)))
        self.assertEqual(quota.current(90)["windows"],rows[1:])
        with patch.object(quota,"probe",return_value={"rateLimits":{"primary":{
                "windowDurationMins":300,"usedPercent":1,"resetsAt":self.now+3600}}}):
            self.assertTrue(quota.current(90,True,True)["near"])
            with patch.object(quota.time,"time",return_value=self.now+70):
                self.assertFalse(quota.current(90,True,True)["near"])
        quota.io.save(path,json.dumps(dict(at=self.now-3600,windows=rows)))
        with patch.object(quota,"probe",side_effect=OSError):
            self.assertFalse(quota.current(90,True,True)["near"])

    def test_manual_warning(self):
        self.doc["policy"].update(mode="manual",warn_at=90,auto_open=0)
        quota.io.save(server.CONFIG,json.dumps(self.doc))
        quota.io.save(rt.ROOT/".quota.json",json.dumps(dict(at=self.now,windows=[
            dict(window="5h",used=92,reset=self.now+600)])))
        raw=subprocess.check_output([sys.executable,"-I","-B",str(SCRIPTS/"hook.py")],
               input=json.dumps(self.event).encode(),env=self.env,timeout=6)
        self.assertIn(b"worker_handoff",raw)
        self.assertNotIn(b"worker_route",raw)

    def test_truncated_direct_stats(self):
        reply=dict(text="partial",truncated=True,usage={"total_tokens":42})
        alias="sample"
        dest=rt.target(alias,server.config()[0][alias])
        out=subprocess.CompletedProcess([],0,stdout=json.dumps(reply).encode())
        with patch.object(resume.subprocess,"run",return_value=out):
            with self.assertRaisesRegex(rt.Problem,"truncated"):
                resume.request(alias,dest,[dict(role="user",content="test")])
        self.assertEqual(rt.usage()["completed"],0)
        self.assertEqual(rt.usage()["reported_tokens"],42)
        self.assertEqual(rt.recent()[0]["error"],"truncated")

    def test_wait_options(self):
        self.assertEqual(server.wait_options({}),(False,30))
        self.assertEqual(server.wait_options({"one_shot":True}),(True,540))
        for a in ({"one_shot":1},{"seconds":True},{"seconds":541},{"seconds":-1}):
            with self.assertRaises(rt.Problem):
                server.wait_options(a)


    def test_four_modes_and_pins(self):
        models=server.config()[0];routes={role:"sample" for role in server.ROLES}
        for mode in ("off","manual","economy","maximum"):
            policy=rt.policy(dict(mode=mode),models)
            def route(stage,**kwargs):
                return rt.decide(models,routes,policy,dict(stage=stage,access="shareable",**kwargs))["route"]
            self.assertEqual(route("plan",workload="bulk"),"codex")
            for stage in rt.STAGES.keys()-{"plan"}:
                for level in ("small","complex","standard"):
                    self.assertEqual(route(stage,workload=level,chars=1),"external" if mode=="maximum" else "codex")
                self.assertEqual(route(stage,intent="codex"),"codex")
            self.assertEqual(route("logs",workload="bulk"),"external" if mode=="maximum" else "codex")
            self.assertEqual(route("logs",intent="external"),"codex" if mode=="off" else "external")
            self.assertEqual(rt.decide(models,routes,policy,dict(stage="review",access="restricted"))["route"],"codex")
        policy=rt.policy(dict(mode="maximum",rules={"review":"codex"}),models)
        self.assertEqual(route("review"),"codex")
        policy=rt.policy(dict(mode="off",rules={"review":"external:sample"}),models)
        self.assertEqual(route("review"),"codex")
        model=dict(models["sample"],efforts=["low","high"])
        effective=economy.settings(model,dict(policy,mode="maximum"),dict(workload="complex",chars=50000))
        self.assertEqual((effective["reasoning_effort"],effective["timeout"]),("high",420))

    def test_maximum_and_economy_hints(self):
        quota.io.save(rt.ROOT/"inbox"/"sample"/"events.log","x"*20000)
        self.event["prompt"]="诊断 events.log"
        for mode in ("maximum","economy"):
            self.doc["policy"].update(mode=mode,protection=0,warn_at=0)
            quota.io.save(server.CONFIG,json.dumps(self.doc))
            raw=subprocess.check_output([sys.executable,"-I","-B",str(SCRIPTS/"hook.py")],
                    input=json.dumps(self.event).encode(),env=self.env,timeout=6)
            msg=json.loads(raw)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("one_shot=true",msg)
            self.assertIn("Keep normal approval",msg)
            if mode=="maximum":
                self.assertIn("Codex only: plan.",msg)
                self.assertIn("final drafting",msg)
                self.assertNotIn("4000",msg)
            else:
                self.assertIn("stage=logs, chars=5000",msg)

    def test_local_gate(self):
        self.doc["policy"].update(protection=0,warn_at=0)
        self.doc["routes"]["reviewer"]="sample"
        quota.io.save(server.CONFIG,json.dumps(self.doc))
        folder=rt.ROOT/"inbox"/"sample"
        quota.io.save(folder/"events.log","x"*61003)
        quota.io.save(folder/"changed.diff","x"*48980)
        quota.io.save(folder/"tiny.log","x"*300)
        def hook(prompt):
            raw=subprocess.check_output([sys.executable,"-I","-B",str(SCRIPTS/"hook.py")],
                    input=json.dumps(dict(self.event,prompt=prompt)).encode(),env=self.env,timeout=6)
            return json.loads(raw)
        quota.io.save(folder/"review.diff","x"*48980)
        for prompt in ["", "分析一下", "review.diff", "review a simple patch changed.diff", "审查这个小补丁 changed.diff", "诊断 tiny.log", "诊断 missing.log", "总结 " + "x"*60000,
                       "仅限本地，分析根因 events.log", "从 events.log 提取唯一一条 DROPPED 的事件",
                       "审查 changed.diff 仅给文件名、整数、原结果和新结果",
                       "count matching lines in events.log", "review changed.diff and return only matching filenames",
                       "筛查 events.log 的错误码", "找出重复项 events.log", "检查一下 events.log",
                       "diagnose ../events.log", "查找日志 events.log", "诊断 events.log 并诊断 missing.log"]:
            self.assertEqual(hook(prompt),{},prompt[:60])
        msg=hook("请审查 changed.diff 中的跨模块并发问题 PRIVATE")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("stage=review",msg)
        self.assertNotIn("PRIVATE",msg)
        self.assertNotIn("changed.diff",msg)
        self.assertFalse(rt.DB.exists())
        self.doc["policy"]["parallel"]=1
        quota.io.save(server.CONFIG,json.dumps(self.doc))
        with rt.claim_slot("sample",1,1):
            self.assertEqual(hook("审查 changed.diff"),{})
        self.doc["policy"]["mode"]="intensive"
        quota.io.save(server.CONFIG,json.dumps(self.doc))
        msg=hook("a")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("seconds=0",msg)
        self.assertIn("Compare both",msg)
        self.assertNotIn("Never reread",msg)

    def test_index_repetitive_and_private(self):
        folder=rt.ROOT/"inbox"/"sample"
        lines=[f"t={i} route=PUBLIC job=77 result=ok ptr=DEMO_CANARY" for i in range(210)]
        lines[132]="t=132 event=restart value=PRIVATE_CANARY"
        quota.io.save(folder/"example.log","\n".join(lines))
        m,r,p=server.config()
        msg=hook.routing_message("诊断 example.log",p,m,r,str(folder))
        self.assertIn("133",msg)
        self.assertNotIn("CANARY",msg)
        self.assertNotIn("worker_",msg)
        self.assertNotIn("example.log",msg)
        for prompt in ("诊断 example.log 禁止读取","诊断 example.log 仅预演"):
            with patch.object(server,"material",side_effect=AssertionError):
                self.assertEqual(hook.routing_message(prompt,p,m,r,str(folder)),"")
        with patch.object(server,"material",side_effect=AssertionError):
            self.assertFalse(local_index.local_hint("诊断 example.log",str(self.home),p,m,r))
            self.assertFalse(local_index.local_hint("诊断 ../example.log",str(folder),p,m,r))
            self.assertFalse(local_index.local_hint("通读并诊断 example.log",str(folder),p,m,r))
            self.assertFalse(local_index.local_hint("诊断 example.log and more.log",str(folder),p,m,r))
        self.assertFalse(rt.DB.exists())

    def test_index_outlier_shapes(self):
        rows=["--- a/mod%d.py\n+++ b/mod%d.py\n-a < 9\n+a < 8"%(i,i) for i in range(55)]
        rows[10]=rows[10].replace("+a <","+a <=")
        self.assertEqual(local_index.candidates("\n".join(rows),".diff","review"),[[1,4],[41,44]])
        self.assertEqual(local_index.candidates("\n".join(rows),".diff","full review"),[])
        self.assertEqual(local_index.candidates("hello\n"*800,".log","log"),[])
        self.assertEqual(local_index.candidates(("z"*3000+"\n")*50,".log","log"),[])
        prose=[f"{i} group{chr(65+i%15)} sales reps closed the month with updated volume of {i}." for i in range(100)]
        prose[52]="A pending invoice needs attention."
        self.assertIn([53,53],local_index.candidates("\n".join(prose),".txt","summary"))

    def test_unique_context_budget(self):
        text="repeat abc\nrepeat abc\nstart\nunique match\nend"
        blocks=[dict(name="in.txt",text=text)]
        hits=economy.evidence("See `repeat abc` and `unique match`",blocks)
        economy.contextualize(hits,blocks)
        self.assertTrue(hits[0]["ambiguous"])
        self.assertNotIn("context",hits[0])
        self.assertEqual(hits[1]["context"],"3 start\n5 end")
        self.assertLessEqual(sum(len(h.get("context","")) for h in hits),1100)

    def test_focused_review(self):
        for request in ("审查缓存模块，确认何时失效", "核对这个补丁是否重用会话，审查结果要有证据",
                        "Review this module and verify how it retries",
                        "Review the client, check whether it caches requests"):
            self.assertIsNone(rt.economy_stage(request),request)
        for request in ("审查日志序列化", "通读所有模块，审查并核实是否存在资源泄漏",
                        "Review the cross-file impact and verify when the feature activates",
                        "Full review of the queue. Confirm whether errors are retried."):
            self.assertEqual(rt.economy_stage(request),"review",request)
        self.assertEqual(rt.economy_stage("诊断故障根因并确认何时发生"),"logs")

    def test_policy_matrix(self):
        models=server.config()[0]
        roles=dict.fromkeys(server.ROLES,"sample")
        for mode in ("off","manual","economy","maximum","intensive"):
            p=rt.policy({"mode":mode},models)
            for stage in rt.STAGES:
                for level in rt.LEVELS:
                    for access in rt.ACCESS:
                        for size in (0,3999,4000,60000):
                            step=dict(stage=stage,workload=level,access=access,chars=size)
                            expected="codex"
                            if access!="restricted":
                                if mode=="intensive":
                                    expected="parallel"
                                if mode=="maximum" and stage!="plan":
                                    expected="external"
                                if (mode=="economy" and stage in ("review","research","logs","analysis","summarize","tests")
                                        and level in ("standard","bulk") and access=="staged" and size>=4000):
                                    expected="external"
                            self.assertEqual(rt.decide(models,roles,p,step)["route"],expected,(p["mode"],step))
                            for routes,policy in (({},p),(roles,dict(p,daily_limit=0))):
                                self.assertEqual(rt.decide(models,routes,policy,step)["route"],"codex")
        p=rt.policy({"mode":"intensive","rules":{"review":"codex"},"parallel_rules":{"plan":"codex","logs":"external:sample"}},models)
        self.assertEqual(rt.decide(models,roles,p,dict(stage="plan",access="staged"))["route"],"codex")
        self.assertEqual(rt.decide(models,{},p,dict(stage="logs",access="staged"))["route"],"parallel")
        self.assertEqual(rt.decide(models,roles,p,dict(stage="review",access="staged"))["route"],"parallel")

    def test_off_no_tools_or_hooks(self):
        self.doc["policy"].update(mode="off",rules={"review":"external:sample"})
        quota.io.save(server.CONFIG,json.dumps(self.doc))
        for name in server.SPECS:
            with self.assertRaisesRegex(rt.Problem,"已关闭"):
                server.call(name,{})
        with self.assertRaisesRegex(rt.Problem,"已关闭"):
            resume.request("sample","",[])
        for suffix in ([],["--after"]):
            raw=subprocess.check_output([sys.executable,"-I","-B",str(SCRIPTS/"hook.py"),*suffix],
                    input=json.dumps(self.event).encode(),env=self.env,timeout=6)
            self.assertEqual(json.loads(raw),{})
        events=[dict(jsonrpc="2.0",id=i,method=m,params=args) for i,(m,args) in enumerate([
            ("tools/list",{}),("resources/list",{}),("tools/call",{"name":"dashboard"}),
            ("tools/call",{"name":"worker_models"})])]
        raw=subprocess.check_output([sys.executable,"-I","-B",str(SCRIPTS/"server.py")],
            input=b"".join(json.dumps(e).encode()+b"\n" for e in events),env=self.env,timeout=6)
        results=[json.loads(line)["result"] for line in raw.splitlines()]
        self.assertEqual(results[:2],[{"tools":[]},{"resources":[]}])
        self.assertTrue(all(r["isError"] for r in results[2:]))
        self.assertEqual(rt.usage()["calls"],0)

if __name__=="__main__":
    unittest.main(verbosity=2)
