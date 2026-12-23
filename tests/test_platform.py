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
            out=subprocess.check_output(cmd,shell=True,cwd=home,env=env,timeout=12)
            self.assertIn(b"CoAnyModel economy",out)
            if os.name=="nt":
                out=subprocess.check_output(["powershell.exe","-NoProfile","-NonInteractive","-Command",cmd],cwd=home,env=env,timeout=15)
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
