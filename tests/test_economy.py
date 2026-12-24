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
import local_facts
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

    def test_adaptive_ceilings(self):
        models,r,p=server.config()
        model=models["sample"]
        for stage,task,level in [("review","Review component","low"),("review","Cross-file review","medium"),
                                 ("summarize","总结死锁会议记录","low"),("logs","诊断故障根因","medium"),
                                 ("review","深度审查竞态","high")]:
            step=dict(stage=stage,_target=economy.effort_target(stage,task))
            self.assertEqual(economy.settings(model,p,step)["reasoning_effort"],level)
            for current in ("low","minimal","auto","none"):
                other=dict(model,reasoning_effort=current)
                self.assertEqual(economy.settings(other,p,step)["reasoning_effort"],current)
            self.assertEqual(economy.settings(model,dict(p,quick=0),step)["reasoning_effort"],"high")
        self.assertEqual(economy.settings(dict(model,reasoning_effort="medium"),p,step)["reasoning_effort"],"medium")
        self.assertEqual(economy.settings(dict(model,efforts=["none","low","high"]),p,
                         dict(stage="review",_target="medium"))["reasoning_effort"],"low")

    def test_prefix_and_anchor(self):
        alias="sample"
        quota.io.save(rt.ROOT/"inbox"/alias/"public.txt","M012 verified line\n"+"x"*18500)
        m,r,p=server.config()
        step=dict(access="staged",stage="summarize",chars=4500,intent="auto",inputs=["public.txt"],
                  recipient=rt.target(alias,m[alias]))
        a,b=[server.prepare(dict(step,task=task),session=session) for task,session in
             [("总结第一个方案","sessionA"),("总结第二个方案","sessionB")]]
        self.assertEqual(a["_messages"][0],b["_messages"][0])
        x,y=[j["_messages"][1]["content"] for j in (a,b)]
        self.assertEqual(x.rsplit("User request:",1)[0],y.rsplit("User request:",1)[0])
        self.assertTrue(x.endswith("总结第一个方案"))
        self.assertNotIn("sessionA",x)
        self.assertNotIn("sessionB",y)
        self.assertEqual(a["_step"]["_target"],"low")
        hits=economy.evidence("answer M012",a["_sources"],True)
        economy.contextualize(hits,a["_sources"],rows_only=True)
        self.assertEqual(hits[0]["context"],"1 M012 verified line")
        self.assertEqual(len(economy.evidence("`verified` M012",a["_sources"],True)),1)
        self.assertEqual(economy.evidence("answer M012",a["_sources"]),[])
        self.assertEqual(economy.evidence("M012",[dict(name="x",text="M0129")],True),[])
        self.assertNotIn("verified",json.dumps(economy.recovery(a["_sources"],"summarize")))

    def test_missing_size_hint(self):
        m,r,p=server.config()
        root=rt.ROOT/"inbox"/"sample"
        quota.io.save(root/"large.txt","x"*24000)
        quota.io.save(root/"small.txt","tiny")
        job=dict(stage="summarize",task="总结全文",access="staged",
                 recipient=rt.target("sample",m["sample"]),inputs=["large.txt"])
        self.assertEqual(server.prepare(job)["_step"]["chars"],len((root/"large.txt").read_text()))
        with patch.object(server,"read_blocks",side_effect=AssertionError):
            for bad in (dict(inputs=["small.txt"]),dict(inputs=["../large.txt"]),
                    dict(chars=1),dict(access="restricted"),dict(recipient="changed"),
                    dict(inputs=["missing.txt"]),dict(task="仅限本地，总结全文")):
                with self.assertRaises(rt.Problem):
                    server.prepare(dict(job,**bad))

    def test_failure_cooldown(self):
        m,r,p=server.config()
        step=dict(stage="logs",access="staged",chars=28000)
        def finish(status,err):
            row=rt.reserve("sample","logs",1,None)
            rt.finish(row,dict(status=status,error=err))
        self.assertFalse(rt.cooling("sample"))
        self.assertFalse(rt.DB.exists())
        finish("failed","API HTTP 400.")
        self.assertFalse(rt.cooling("sample"))
        finish("failed","API HTTP 502.")
        self.assertEqual(server.plan(m,r,p,step)["route"],"codex")
        self.assertFalse(rt.cooling("other"))
        self.assertEqual(server.plan(m,r,p,dict(step,intent="external"))["route"],"external")
        self.assertEqual(server.plan(m,r,dict(p,rules=dict(p["rules"],logs="external:sample")),step)["route"],"external")
        now=time.time()
        with patch.object(rt.time,"time",return_value=now+46):
            self.assertFalse(rt.cooling("sample"))
        finish("failed","Time limit reached.")
        with patch.object(rt.time,"time",return_value=now+47):
            self.assertTrue(rt.cooling("sample"))
        finish("failed","API HTTP 429.")
        with patch.object(rt.time,"time",return_value=now+100):
            self.assertTrue(rt.cooling("sample"))
        finish("completed","")
        self.assertFalse(rt.cooling("sample"))

    def test_named_native_relays(self):
        m,r,p=server.config()
        def hint(prompt,policy=p):
            return hook.routing_message(prompt,policy,m,r)
        for prefix in ["允许开启3个Sample子代理","请使用三名 ABC 子智能体","Launch 3 sample subagents"]:
            h=hint(prefix+"，分别完成题目 PRIVATE")
            self.assertIn("up to 3 native",h)
            self.assertIn("alias=sample",h)
            self.assertIn("one_shot=true",h)
            self.assertNotIn("PRIVATE",h)
        self.assertIn("alias=sample",hint("开启3个sample子代理",dict(p,mode="manual")))
        self.assertIn("inline text only",hint("开启3个sample子代理，禁止读取文件"))
        for s in ["不要开启3个sample子代理","例如，开启3个sample子代理","允许开启3个sample子代理吗？",
                  "使用3个sample子代理，仅限本地","仅预演，开启2个sample子代理"]:
            self.assertNotIn("spawn_agent",hint(s))
        self.assertIn("No dispatch",hint("使用17个sample子代理"))
        self.assertIn("No dispatch",hint("使用2个unknown子代理"))
        for opt in (dict(mode="off"),dict(daily_limit=0)):
            self.assertEqual(hint("使用3个sample子代理",dict(p,**opt)),"")
        self.assertFalse(rt.DB.exists())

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

    def test_enabled_effort_and_observability(self):
        m=server.config()[0]["sample"]
        for mode in ("economy","maximum","intensive"):
            p=rt.policy(dict(mode=mode,quick=2),{"sample":m})
            for stage in rt.STAGES:
                step=dict(stage=stage,intent="auto")
                target="low" if mode!="intensive" and stage in ("logs","writing","summarize","research") else "high"
                self.assertEqual(economy.settings(m,p,step)["reasoning_effort"],target)
                for choices in (["none","high"],["none","medium","high"],["none","low","high"]):
                    x=economy.settings(dict(m,efforts=choices),dict(p,quick=1),step)
                    self.assertNotEqual(x["reasoning_effort"],"none")
                self.assertEqual(economy.settings(m,p,dict(step,workload="complex"))["reasoning_effort"],"high")
        row=rt.reserve("sample","logs",100,None)
        rt.finish(row,dict(status="completed",requested_effort="low",usage=dict(total_tokens=13,reasoning_tokens=0)))
        self.assertEqual(rt.recent()[0]["requested_effort"],"low")
        self.assertEqual(rt.recent()[0]["reasoning_tokens"],0)
        self.assertEqual(rt.usage()["reported_tokens"],13)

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

    def test_local_facts_tables(self):
        sample='code,amount\r\n"abc,xyz",3.6\r\nx,-1.4\r\nx,\r\nx,2\r\n'
        result=local_facts.reduce_text(sample,".csv",'统计 "amount" 总和 平均值')
        self.assertEqual(str(result["sum"]),"4.2")
        self.assertEqual(result["empty_or_null"],1)
        self.assertEqual(str(result["mean_rounded"]),"1.4000000000")
        tsv='id\tvalue\n1\t1\n01\t2\n1\t3\n1\t3\n'
        d=local_facts.reduce_text(tsv,".tsv",'统计 “id” 重复')
        self.assertEqual((d["distinct_text"],d["duplicate_keys"],d["extra_rows"]),(2,1,2))
        data='\n'.join(json.dumps(dict(ms=i)) for i in range(1,101))
        d=local_facts.reduce_text(data,".jsonl",'P95 "ms"')
        self.assertEqual([d["nearest_rank_p"+str(k)] for k in (50,95,99)],[50,95,99])
        d=local_facts.reduce_text('{"status":200}\n{"status":502}',".ndjson",'count "status"')
        self.assertEqual([d["http_2xx"],d["http_5xx"]],[1,1])

    def test_facts_guard_and_ordinary_directory(self):
        m,r,p=server.config()
        def run(req):
            return hook.routing_message(req,p,m,r,str(self.home))
        quota.io.save(self.home/"file.csv","col\n1\n2\n")
        task='统计 file.csv "col" 总和'
        self.assertIn("sum=3",run(task))
        self.assertIn("sum=3",run("统计 file.csv 的 col 列总和"))
        self.assertEqual(run("举例说明如何"+task),"")
        self.assertEqual(run("统计 file.csv 的行数"),"")
        self.assertIn("sum=3",run("本地速算 "+task))
        with patch.object(server,"read_blocks",side_effect=AssertionError):
            for req in ("本地速算 不要读取 "+task, "本地速算 预览 "+task,
                        '本地速算 统计 ../file.csv "col" 总和',"本地速算 more.tsv "+task):
                self.assertNotIn("sum=",run(req))
            self.assertFalse(hook.routing_message("本地速算 "+task,dict(p,mode="off"),m,r,str(self.home)))
        for bad in ("col,col\n1,2","col\n5,6","col\nnot_numeric",'col\n"1','col\n1e3000'):
            quota.io.save(self.home/"file.csv",bad)
            self.assertNotIn("sum=",run("本地速算 "+task))
        for bad in ('{"ms":NaN}','{"ms":1,"ms":2}','{"ms":0}\n{}','{"ms":[]}'):
            quota.io.save(self.home/"data.jsonl",bad)
            self.assertNotIn("sum=",run('local stats sum "ms" data.jsonl'))
        self.assertFalse(rt.DB.exists())

    def test_facts_inbox_coverage(self):
        m,r,p=server.config()
        folder=rt.ROOT/"inbox"/"sample"
        def run(req):
            return hook.routing_message(req,p,m,r,str(folder))
        path=folder/"ci.xml"
        xml='<testsuites><testsuite tests="111"><testcase/><testcase><skipped/></testcase>'+\
            '<testcase><failure>SECRET</failure></testcase></testsuite></testsuites>'
        quota.io.save(path,xml)
        req="统计 ci.xml 的 JUnit 测试用例"
        result=run(req)
        self.assertIn("tests=3 passed=1 failure=1 error=0 skipped=1",result)
        self.assertNotIn("SECRET",result)
        self.assertNotIn("ci.xml",result)
        for s in ('<!DOCTYPE testsuites>'+xml,xml[:-3],xml.replace("skipped","unknown")):
            quota.io.save(path,s)
            self.assertEqual(run(req),"")
        quota.io.save(folder/"event.log","PRIVATE\naabb\nAa\na")
        result=run('统计 event.log "a" 的出现次数')
        self.assertIn("literal_nonoverlap=4 matching_lines=3 first_line=2 last_line=4",result)
        self.assertNotIn("PRIVATE",result)
        with self.assertRaises(rt.Problem):
            server.material("sample",["ci.xml"],[])
        if os.name!="nt":
            (folder/"alias.log").symlink_to(folder/"event.log")
            self.assertFalse(run('统计 alias.log "a" 次数'))
            os.link(folder/"event.log",folder/"second.log")
            self.assertFalse(run('统计 event.log "a" 次数'))

    def test_all_modes_preplan(self):
        m,r,_=server.config()
        r.update(reviewer="sample",coder="sample",tester="sample")
        folder=rt.ROOT/"inbox"/"sample"
        quota.io.save(folder/"memo.txt","SECRET"*8)
        for mode in ("maximum","intensive","manual","economy"):
            p=rt.policy(dict(mode=mode,rules={"writing":"external:sample"}),m)
            msg=hook.routing_message("翻译 memo.txt",p,m,r,str(folder))
            self.assertIn("stage=writing",msg)
            self.assertIn("recipient=",msg)
            self.assertNotIn("SECRET",msg)
            self.assertIn("Keep normal approval",msg)
            self.assertIn("seconds=0" if mode=="intensive" else "worker_analyze",msg)
            self.assertNotIn("recipient=",hook.routing_message("不要外发 翻译 memo.txt",p,m,r))
            self.assertNotIn("recipient=",hook.routing_message("翻译并审查 memo.txt",p,m,r))
        self.assertFalse(rt.named_stage("设计测试后重构"))
        self.assertEqual(rt.named_stage("生成补丁 memo.txt"),"code")
        self.assertEqual(rt.named_stage("提炼要点 memo.txt"),"summarize")
        self.assertEqual(rt.named_stage("核对结果 memo.txt"),"verify")
        self.assertFalse(rt.DB.exists())

    def test_new_connection_defaults(self):
        from catalog import new_defaults, output_limit
        m,r,p=server.validate({"models":{}})
        self.assertEqual((p["mode"],p["quick"],p["threshold"],p["parallel"],p["daily_limit"]),
                         ("economy",1,4000,4,None))
        for mode in ("off","manual","intensive","maximum"):
            self.assertEqual(rt.policy({"mode":mode},m)["mode"],mode)
        def setup(model,**opts):
            return new_defaults("localhost",dict(model=model,**opts))
        for name in ("DeepSeek-Flash","DeepSeek1214","DeepSeek-V4.1-Flash-1214","provider/DeepSeek-1214"):
            self.assertEqual(setup(name),dict(reasoning_effort="high",max_tokens=32768,
                                              max_parallel=4,context_length=481280))
        for name in ("other","DeepSeek-Flash-X","deepseek-chat","not-deepseek1214"):
            self.assertEqual(setup(name),dict(max_tokens=32768))
        self.assertEqual(setup("DeepSeek-Flash",context_length=8192,max_output_tokens=1024,
                               efforts=["none","medium"]),dict(context_length=8192,max_tokens=1024,
                               max_parallel=4,reasoning_effort="medium"))
        self.assertNotIn("reasoning_effort",setup("DeepSeek-Flash",efforts=[]))
        self.assertEqual(output_limit({"max_tokens":64000}),64000)
        self.assertEqual(output_limit({"context_length":16384}),16383)
        self.assertEqual(output_limit({"max_output_tokens":2048}),2048)

    def test_direct_economy_hint(self):
        m,r,p=server.config()
        folder=rt.ROOT/"inbox"/"sample"
        quota.io.save(folder/"plan.txt","data"*5000)
        msg=hook.routing_message("总结 plan.txt",p,m,r,str(folder))
        for part in ("tools.mcp__coanymodel__worker_analyze","one_shot=true","Keep normal approval",
                     "yield_time_ms","Wait only if pending","Never resend","recipient="):
            self.assertIn(part,msg)
        for part in ("plan.txt","worker_route","SKILL.md","data"*40):
            self.assertNotIn(part,msg)
        for mode in ("manual","maximum","intensive","off"):
            plan=hook.routing_message("总结 plan.txt",dict(p,mode=mode),m,r,str(folder))
            self.assertNotIn("yield_time_ms",plan)
        self.assertFalse(rt.DB.exists())

    def test_unique_log_fields(self):
        m,r,p=server.config()
        folder=rt.ROOT/"inbox"/"sample"
        req="events.log 提取唯一一条包含 state=timeout 的记录，原样返回 seq、node、status。"
        row="seq=0041 node=zone-8 state=timeout status=504 secret=PRIVATE"
        def answer(body,task=req):
            quota.io.save(folder/"events.log",body)
            return hook.routing_message(task,p,m,r,str(folder))
        result=answer("header\n"+row+"\n")
        self.assertIn("seq=0041 node=zone-8 status=504",result)
        self.assertNotIn("PRIVATE",result)
        self.assertNotIn("state=",result)
        self.assertIn("status=504",answer(row,"Find the only matching line with state=timeout, return status. events.log"))
        for body in (row+"\n"+row, row+" status=500",row.replace("zone-8","PRIVATE"),
                     row.replace("state=","mystate="),row.replace("504","504!"),"no match"):
            self.assertNotIn("seq=",answer(body))
        with patch.object(server,"read_blocks",side_effect=AssertionError):
            for task in (req.replace("status","secret"),"不要读 "+req,"仅预演 "+req,
                         req.replace("包含","不包含"),"../"+req,req+" second.log",
                         req.replace("state=timeout","state=timeout region=eu")):
                self.assertNotIn("seq=",hook.routing_message(task,p,m,r,str(folder)))
            self.assertNotIn("seq=",hook.routing_message(req,p,m,r,str(self.home)))
        self.assertFalse(rt.DB.exists())

    def test_duplicate_review_sites_and_total_budget(self):
        text=("function first(){\nif (busy) return;\npost(a);\n}\n"+"// gap\n"*20+
              "function second(){\nif (busy) return;\npost(b);\n}\n")
        blocks=[dict(name="a.js",text=text)]
        hits=economy.evidence("See `if (busy) return;` and `post(b);`",blocks)
        economy.contextualize(hits,blocks,review=True)
        self.assertTrue(hits[0]["ambiguous"])
        contexts='\n'.join(h.get("context","") for h in hits)
        for piece in ("post(a);","post(b);","2 if (busy)","26 if (busy)"):
            self.assertEqual(contexts.count(piece),1)
        for sources in ([dict(name="a.js",text=text*2)],blocks+[dict(name="b.js",text=text)]):
            hits=economy.evidence("`if (busy) return;`",sources)
            economy.contextualize(hits,sources,review=True)
            self.assertTrue(hits[0]["ambiguous"])
            self.assertNotIn("context",hits[0])
        parts=["anchor_%s"%k for k in range(6)]
        sources=[dict(name="b.js",text="\n".join(k+"\n"+("if (ok) return;"+'x'*100+"\n")*20 for k in parts))]
        hits=economy.evidence(" ".join("`"+k+"`" for k in parts),sources)
        economy.contextualize(hits,sources,review=True)
        self.assertEqual(len(hits),6)
        self.assertLessEqual(sum(len(h["context"]) for h in hits),3200)

    def test_review_edges(self):
        text=("function launch(x){\n  if (await ready()) return;\n"+"// comment\n"*5+
              "  queued=true;\n}\n"+"\n"*32+"launch(job);\nif (!ok) return;")
        blocks=[dict(name="a.txt",text=text)]
        hits=economy.evidence("See `await ready()`",blocks)
        economy.contextualize(hits,blocks,review=True)
        context=hits[0]["context"]
        self.assertIn("queued=true",context)
        self.assertIn("launch(job);",context)
        self.assertIn("if (!ok)",context)
        self.assertLessEqual(len(context),550)

    def test_callee_guard(self):
        lines=["async function loadForm(){","  if (!await save()) return;","  open();","}"]
        lines+=["// padding"]*40+["button.onclick=()=>loadForm();"]
        self.assertIn(1,economy.review_lines(lines,len(lines)-1))
        lines.insert(0,"function loadForm() {}")
        self.assertNotIn(2,economy.review_lines(lines,len(lines)-1))

    def test_ambiguous_across_files(self):
        blocks=[dict(name=k,text="same anchor") for k in ("a.txt","b.txt")]
        hits=economy.evidence("See `same anchor`",blocks)
        economy.contextualize(hits,blocks)
        self.assertTrue(hits[0]["ambiguous"])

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
