"""Prompt-time routing hints. Only a protected submission may become a temporary local draft."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from server import config
import quota
import protection


def context(after=False):
    try:
        models,_,p=config()
    except Exception:
        return "CoAnyModel configuration error. Do not delegate."
    pins=[k+"="+v for k,v in p["rules"].items() if v.startswith("external:")]
    if not models:
        return ""
    state=protection.state(p)
    if p["protection"]:
        if state["active"]:
            if after:
                return ("Task protection active. Stop further analysis and tool work. Save a brief local checkpoint "
                        "if needed, then direct the user to the CoAnyModel protection panel.")
            key=None
            try:
                event=json.load(sys.stdin.buffer)
                key=protection.stage(event)
            except Exception:
                pass
            if p["auto_open"]:
                protection.open_panel()
            reason="任务流程保护 · "+"/".join(state["triggered"])+" · 已暂停 Codex 推理。"
            reason+=("请在 CoAnyModel 面板载入草稿 "+key[:8]+"，确认后发送。"
                     if key else "请到 CoAnyModel 面板输入消息。")
            return {"decision":"block","reason":reason}
    if p["mode"]=="manual" and not pins:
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
            if state["near"]:
                event=json.load(sys.stdin.buffer)
                ref=quota.prepare(event,state)
                if ref and not (after and quota.read(quota.path_for(ref)).get("ready")):
                    msg+=(" Codex usage near limit. FIRST call worker_handoff with ref "+ref+
                          " to save a concise local goal, ordered plan, testable acceptance criteria and progress. "
                          "Exclude secrets and raw inputs. Tell the user about the protected chat panel. "
                          "Update at milestones. Do not automatically transmit the checkpoint.")
        except Exception:
            pass  # A missing quota signal must not prevent normal routing.
    return msg


if __name__=="__main__":
    after=sys.argv[1:]==["--after"]
    msg=context(after)
    print(json.dumps(msg if isinstance(msg,dict) else {"hookSpecificOutput":{"hookEventName":"PostToolUse" if after else "UserPromptSubmit","additionalContext":msg}} if msg else {}))
