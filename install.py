"""Install an OS-specific local marketplace without changing the checkout."""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
PLUGIN="plugins/coanymodel"
sys.path.insert(0,str(ROOT/PLUGIN/"scripts"))
import platform_io


def stage(target):
    target=target.resolve()
    if target==ROOT or ROOT.is_relative_to(target):
        raise ValueError("Choose a separate staging folder")
    for name in (PLUGIN,".agents"):
        shutil.copytree(ROOT/name,target/name,dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".DS_Store","__pycache__","*.pyc"))
    python=sys.executable
    for rel in (".mcp.json","hooks/hooks.json"):
        path=target/PLUGIN/rel
        data=json.loads(path.read_text(encoding="utf-8"))
        if rel==".mcp.json":
            server=data["mcpServers"]["coanymodel"]
            server.update(command=python,args=["-X","utf8","-I","-B","./scripts/server.py"])
        else:
            h=data["hooks"]["UserPromptSubmit"][0]["hooks"][0]
            if os.name=="nt":
                exe=python.replace("'","''")
                script=("& '"+exe+"' -X utf8 -I -B (Join-Path "
                        "([Environment]::GetEnvironmentVariable('PLUGIN_ROOT')) 'scripts/hook.py')")
                command='powershell.exe -NoProfile -NonInteractive -Command "'+script+'"'
                h.update(commandWindows=command,command=command)
            else:
                h["command"]=shlex.quote(python)+' -X utf8 -I -B "$PLUGIN_ROOT/scripts/hook.py"'
            after=data["hooks"]["PostToolUse"][0]["hooks"][0]
            if os.name=="nt":
                command=command[:-1]+' --after"'
                after.update(commandWindows=command,command=command)
            else:
                after["command"]=h["command"]+" --after"
        path.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return target


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--stage",type=Path,help="Only prepare a marketplace at this location")
    args=ap.parse_args()
    if args.stage:
        stage(args.stage)
        return
    cli=shutil.which("codex")
    if not cli and sys.platform=="darwin":
        cli="/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
    if not cli or not Path(cli).is_file():
        raise SystemExit("Install Codex CLI and add codex to PATH.")
    home=Path.home()
    if sys.platform=="darwin":
        data=home/"Library"/"Application Support"
    elif os.name=="nt":
        data=Path(os.getenv("LOCALAPPDATA",home/"AppData"/"Local"))
    else:
        data=Path(os.getenv("XDG_DATA_HOME",home/".local"/"share"))
    platform_io.private_directory(home/".config"/"codex-model-workers")
    target=stage(data/"CoAnyModel"/"marketplace")
    for args in (["marketplace","add",str(target)],["add","coanymodel@coanymodel-local"]):
        subprocess.run([cli,"plugin",*args],check=True,timeout=90)
    subprocess.run([sys.executable,"-X","utf8","-I","-B",str(ROOT/"install_policy.py"),cli],check=True,timeout=50)
    subprocess.run([cli,"plugin","list","-m","coanymodel-local"],check=True,timeout=45)
    print("Run console.py to add a model. Review the UserPromptSubmit hook in Codex to enable routing.")


if __name__=="__main__":
    main()
