"""Only reads local policy. Does not read the prompt, call a model or save anything."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from server import config

def context():
    try:
        models,_,p = config()
    except Exception:
        return "CoAnyModel configuration error. Do not delegate through this plugin."
    pins = [k+"="+v for k,v in p["rules"].items() if v.startswith("external:")]
    if not models or (p["mode"]=="manual" and not pins):
        return ""
    fixed = ", ".join(pins)
    keep = ",".join(k for k,v in p["rules"].items() if v=="codex")
    return ("CoAnyModel "+p["mode"]+". Codex only: "+(keep or "none")+". Required via CoAnyModel: "+
            (fixed or "none")+". Before matching stages use the delegate skill and worker_route. "+
            ("For bulk or long reading, plan before loading material. " if p["mode"]=="economy" else "")+
            "Only authorized material may leave. Respect opt-outs. Report blocked fixed stages, never silently reroute.")

if __name__=="__main__":
    msg=context()
    print(json.dumps({"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":msg}} if msg else {}))
