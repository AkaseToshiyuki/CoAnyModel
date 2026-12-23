"""Prompt-time routing hints. Never store the prompt or send it to an API."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from server import config
import quota


def context(after=False):
    try:
        models,_,p=config()
    except Exception:
        return "CoAnyModel configuration error. Do not delegate."
    pins=[k+"="+v for k,v in p["rules"].items() if v.startswith("external:")]
    if not models or (p["mode"]=="manual" and not pins):
        return ""
    keep=",".join(k for k,v in p["rules"].items() if v=="codex")
    msg="CoAnyModel "+p["mode"]+". Codex only: "+(keep or "none")+". Required: "+(", ".join(pins) or "none")+". "
    if p["mode"]=="economy" and p["daily_limit"]!=0:
        msg+=("For batches or "+str(p["threshold"])+" characters or more, use worker_route once BEFORE reading, "
              "intent=auto, omit alias, bulk for batches. If external, call worker_analyze once with normal approval. "
              "For staged inputs pass filenames only. Never analyze in parallel or reopen the source. "
              "Use literal_matches and verify only disputed details. Report errors without resending. Wait for the tool result without polling. ")
    msg+="Keep private data local. Respect local-only requests. Report blocked pins."
    if after:
        msg=""
    if p["warn_at"]:
        try:
            state=quota.current(p["warn_at"],refresh=True)
            if state["near"]:
                event=json.load(sys.stdin.buffer)
                ref=quota.prepare(event,state)
                if ref and not (after and quota.read(quota.path_for(ref)).get("ready")):
                    msg+=(" Codex usage near limit. FIRST call worker_handoff with ref "+ref+
                          " to save a concise local goal, ordered plan, testable acceptance criteria and progress. "
                          "Exclude secrets and raw inputs. Tell user how to continue via the returned launcher. "
                          "Update at milestones. Do not automatically transmit the checkpoint.")
        except Exception:
            pass  # A missing quota signal must not prevent normal routing.
    return msg


if __name__=="__main__":
    after=sys.argv[1:]==["--after"]
    msg=context(after)
    print(json.dumps({"hookSpecificOutput":{"hookEventName":"PostToolUse" if after else "UserPromptSubmit","additionalContext":msg}} if msg else {}))
