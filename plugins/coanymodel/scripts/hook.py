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
            ("For any batch extraction or analysis (including logs, tables, reviews and summaries), "
             "or source text of at least "+str(p["threshold"])+" characters, even when the user does not name this plugin, "
             "call CoAnyModel worker_route before doing the work. Use intent=auto, workload=bulk for batches, "
             "and access=shareable only for public or explicitly authorized inputs, restricted if uncertain. "
             "If routed external, use worker_analyze with that recipient subject to normal approvals. "
             "Keep trivial unpinned tasks local. " if p["mode"]=="economy" and p["daily_limit"]!=0 else "")+
            "Only authorized material may leave. Respect opt-outs. Report blocked fixed stages, never silently reroute.")

if __name__=="__main__":
    msg=context()
    print(json.dumps({"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":msg}} if msg else {}))
