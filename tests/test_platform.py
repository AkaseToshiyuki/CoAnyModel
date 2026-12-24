"""Smoke tests for installation paths, per-user storage, locks and hook startup."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from codex_home import CodexHome

ROOT=Path(__file__).resolve().parents[1]
PLUGIN=Path("plugins/coanymodel")
sys.path.insert(0,str(ROOT/PLUGIN/"scripts"))
import platform_io
import server


class PlatformTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node.js required for UI tests")
    def test_ui_races(self):
        subprocess.run([shutil.which("node"),str(ROOT/"tests/test_ui.cjs")],check=True,timeout=15)

    def test_card_survives_upgrade(self):
        # A host may reuse an old process after replacing the plugin files.
        # The HTML must still initialize, but stale writes must stay blocked.
        import io
        from unittest.mock import patch
        uri=server.panel.URI
        calls=[("resources/read",{"uri":uri}),
               ("resources/read",{"uri":"ui://coanymodel/console-v3.html"}),
               ("tools/call",{"name":"dashboard"}),
               ("tools/call",{"name":"coanymodel_save","arguments":{"language":"en"}})]
        stream=io.BytesIO(b"".join((json.dumps(dict(id=i,method=m,params=p))+"\n").encode()
                                    for i,(m,p) in enumerate(calls)))
        expected=server.panel.resource()["text"]
        with patch.object(server,"STOPPING",False), patch.object(server,"disabled",return_value=False), \
             patch.object(server,"outdated",return_value=True), patch.object(server,"reply") as reply, \
             patch.object(sys,"stdin",buffer=stream):
            server.serve()
        results=[call.args[1] for call in reply.call_args_list]
        for result in results[:2]:
            self.assertEqual(result["contents"][0]["text"],expected)
        self.assertIn("ui/notifications/initialized",expected)
        self.assertTrue(results[2]["structuredContent"]["needs_reload"])
        self.assertTrue(results[3]["isError"])

    def test_editor_wait_does_not_block_card(self):
        import threading
        from unittest.mock import patch
        opened=threading.Event()
        release=threading.Event()
        finished=threading.Event()
        def launch():
            opened.set()
            release.wait(5)
            return "unconfirmed"
        def requests():
            yield b'{"id":1,"method":"tools/call","params":{"name":"coanymodel_setup"}}'
            self.assertTrue(opened.wait(3))
            yield b'{"id":2,"method":"tools/call","params":{"name":"dashboard"}}'
        def reply(i,result):
            if i==1:
                finished.set()
            else:
                self.assertFalse(finished.is_set())
                self.assertIn("structuredContent",result)
        with patch.object(server,"STOPPING",False), patch.object(server,"disabled",return_value=False), \
             patch.object(server.panel,"launch_editor",launch), patch.object(server,"reply",reply), \
             patch("console_local.action",return_value={"models":[]}), patch.object(sys,"stdin",buffer=requests()):
            try:
                server.serve()
            finally:
                release.set()
                self.assertTrue(finished.wait(3))

    def test_storage(self):
        with tempfile.TemporaryDirectory() as tmp:
            secret=Path(tmp)/"keys"/"mock"
            platform_io.save(secret,"sample-token")
            with platform_io.open_file(secret,private=True):
                pass
            self.assertEqual(server.private_read(secret,8192),"sample-token")
            if os.name=="nt":
                self.assertNotIn(b"sample-token",secret.read_bytes())
                with self.assertRaises(OSError):
                    platform_io.check_path(secret.with_name("con.txt"))
            else:
                self.assertEqual(secret.stat().st_mode&0o777,0o600)
            extra=secret.with_name("extra")
            os.link(secret,extra)
            with self.assertRaises(server.Problem):
                server.private_read(secret,8192)

    @unittest.skipUnless(shutil.which("codex"),"Codex CLI required")
    def test_install(self):
        with CodexHome() as tmp:
            home=Path(tmp)/"Installer Test"
            home.mkdir()
            data=home/"Data"
            codex=home/".codex"
            codex.mkdir()
            env=dict(os.environ,HOME=str(home),USERPROFILE=str(home),CODEX_HOME=str(codex),GIT_ALLOW_PROTOCOL="file",
                     LOCALAPPDATA=str(data),XDG_DATA_HOME=str(data))
            cmd=["cmd.exe","/d","/c","Install.cmd"] if os.name=="nt" else ["sh","install.sh"]
            subprocess.run(cmd,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,timeout=90,check=True)
            if sys.platform=="darwin":
                data=home/"Library"/"Application Support"
            self.assertTrue((data/"CoAnyModel"/"marketplace"/PLUGIN/".mcp.json").is_file())
            self.assertIn("coanymodel@coanymodel-local",(codex/"config.toml").read_text(encoding="utf-8"))

            # Exercise the actual sidebar save and standalone restore against this
            # temporary Codex home only. No model credentials or API calls needed.
            code="""
import json,os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import console_local as local,panel,server
for mode in ('off','maximum'):
    snap=local.snapshot()
    args=dict(revision=snap['revision'],routes=snap['routes'],policy=dict(snap['policy'],mode=mode))
    if mode=='off':
        out=panel.call('coanymodel_save',args)
        assert out['structuredContent']['policy']['mode']=='off'
    else:
        assert local.action(dict(op='policy',**args))['policy']['mode']==mode
    assert server.disabled()==(mode=='off')
    raw=(Path(os.environ['CODEX_HOME'])/'config.toml').read_text(encoding='utf-8')
    section=raw.split('[plugins."coanymodel@coanymodel-local"]',1)[1].split('[',1)[0]
    assert ('enabled = '+str(mode!='off').lower()) in section
"""
            subprocess.run([sys.executable,"-B","-I","-c",code,str(ROOT/PLUGIN/"scripts")],
                           cwd=home,env=env,check=True,timeout=40)

    def test_launchers(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)/"Test 用户"
            market=home/"local plugins"
            env=dict(os.environ,HOME=str(home),USERPROFILE=str(home),CODEX_HOME=str(home/".codex"))
            subprocess.run([sys.executable,"-X","utf8","-I","-B",str(ROOT/"install.py"),
                            "--stage",str(market)],env=env,check=True)
            folder=market/PLUGIN
            env["PLUGIN_ROOT"]=str(folder)
            cfg=home/".config"/"codex-model-workers"
            config={"models":{"sample":{"base_url":"http://127.0.0.1:1234/v1","model":"模拟"}},
                    "routes":{"analyst":"sample"},"policy":{"mode":"economy"}}
            platform_io.save(cfg/"models.json",json.dumps(config,ensure_ascii=False))
            hook=json.loads((folder/"hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]["UserPromptSubmit"][0]["hooks"][0]
            cmd=hook["commandWindows" if os.name=="nt" else "command"]
            platform_io.save(cfg/"inbox"/"sample"/"events.log","x"*20000)
            event=json.dumps({"prompt":"diagnose events.log"}).encode()
            out=subprocess.check_output(cmd,shell=True,cwd=home,env=env,timeout=12,input=event)
            self.assertIn(b"CoAnyModel economy",out)
            if os.name=="nt":
                out=subprocess.check_output(["powershell.exe","-NoProfile","-NonInteractive","-Command",cmd],cwd=home,env=env,timeout=15,input=event)
                self.assertIn(b"CoAnyModel economy",out)
            mcp=json.loads((folder/".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["coanymodel"]
            self.assertTrue(all(mcp["tools"][k]["approval_mode"]=="prompt" for k in ("worker_spawn","worker_analyze","worker_followup","worker_batch")))
            query={"id":1,"jsonrpc":"2.0","method":"tools/call","params":{"name":"worker_models","arguments":{}}}
            out=subprocess.check_output([mcp["command"],*mcp["args"]],input=(json.dumps(query)+"\n").encode(),
                                        cwd=folder,env=env,timeout=12)
            inventory=json.loads(json.loads(out)["result"]["content"][0]["text"])
            self.assertEqual(inventory["models"][0]["model"],"模拟")
            self.assertIsNone(inventory["policy"]["daily_limit"])


if __name__=="__main__":
    unittest.main(verbosity=2)
