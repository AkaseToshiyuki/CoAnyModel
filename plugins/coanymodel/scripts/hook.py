"""Prompt-time routing hints. Only a protected submission may become a temporary local draft."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from server import config, plan
import local_index
import quota
import protection
import routing as rt


def routing_message(prompt,p,models,routes,cwd=None):
    mode=p["mode"]
    rules=rt.rules_for(p)
    pins=[k+"="+v for k,v in rules.items() if v.startswith("external:")]
    keep=",".join(k for k,v in rules.items() if v=="codex")
    msg="CoAnyModel "+mode+". Codex only: "+(keep or "none")+". Required: "+(", ".join(pins) or "none")+". "
    if mode=="off" or (mode=="manual" and not pins):
        return ""
    if p["daily_limit"]==0:
        return "CoAnyModel paused. Report blocked pins." if pins else ""
    if mode=="economy":
        if not pins:
            local=local_index.local_hint(prompt,cwd,p,models,routes)
            if local:
                return local
        hint=rt.economy_hint(prompt,p,models,routes)
        if hint:
            stage,size=hint
            step=dict(stage=stage,chars=size,access="staged",intent="auto")
            decision=plan(models,routes,p,step)
            if decision["route"]=="external":
                alias=decision["alias"]
                if not protection.unavailable({alias:models[alias]},p,check_slots=True):
                    if not pins:
                        msg="CoAnyModel economy. "
                    recipient=json.dumps(decision["recipient"],ensure_ascii=False)
                    if len(recipient)>512 or not decision["recipient"].isprintable():
                        return ""
                    return msg+(f"Local plan: stage={stage}, chars={size}, access=staged, intent=auto, "
                                f"recipient={recipient}. If authorized, call worker_analyze directly once "
                                "with one_shot=true, inputs=named files and the short original task. "
                                "Keep normal approval. No extra routing call, parallel reading, retry or close. "
                                "Use returned evidence. Check only material gaps. Respect local-only requests.")
        if not pins:
            return ""
        msg+=f"Threshold {p['threshold']} characters. Apply explicit pins only via worker_route, intent=auto. "
    elif mode=="intensive":
        msg+=("For EVERY applicable stage including planning, verification and final drafting, run worker_route "
              "with intent=auto. For parallel routes send the SAME authorized task and evidence to the named "
              "recipient via worker_batch(one_shot=true, seconds=0). Keep normal approval. Immediately perform "
              "your own independent work before worker_wait(wait_all=true, seconds=175). Compare both results, "
              "check disagreements and synthesize one final response yourself. Never duplicate side effects. "
              "If unavailable, continue locally and disclose missing coverage. Never resend. ")
    elif mode=="maximum":
        msg+=("Plan, assign and maintain conversation context. Delegate permitted work including short and complex tasks, "
              "review, verification and final drafting. Do not redo the work. Only local tools can execute commands and edits. "
              "Use worker_route once before reading, intent=auto, omit alias. Use one worker_batch for independent tasks "
              "or worker_analyze for one. Keep normal approval. Standalone reports use one_shot=true, omit seconds, skip worker_close. "
              "Pass staged filenames only. Never reread delegated sources. Verify disputed details. "
              "Wait only on pending IDs via worker_wait(wait_all=true, seconds=175). Never resend. ")
    return msg+"Keep private data local. Respect local-only requests."+(" Report blocked pins." if pins else "")


def context(after=False):
    try:
        models,routes,p=config()
    except Exception:
        return "CoAnyModel configuration error. Do not delegate."
    if p["mode"]=="off":
        return ""
    if not models:
        return ""
    try:
        event=json.load(sys.stdin.buffer)
        if not isinstance(event,dict):
            event={}
    except (ValueError,OSError):
        event={}
    state=protection.state(p)
    if p["protection"]:
        if state["active"]:
            try:
                unavailable=protection.unavailable(models,p,check_slots=True)
            except Exception:
                unavailable="无法确认外部模型状态"
            if unavailable:
                return "CoAnyModel 保护暂不可用（"+unavailable+"）。本轮保留在 Codex，不外发。"
            if after:
                return ("Task protection active. Stop further analysis and tool work. Save a brief local checkpoint "
                        "if needed, then direct the user to the CoAnyModel protection panel.")
            key=None
            try:
                key=protection.stage(event)
            except Exception:
                pass
            if not key:
                return "CoAnyModel 无法暂存草稿，本轮保留在 Codex，不外发。"
            if p["auto_open"]:
                protection.open_panel()
            reason="任务流程保护 · "+"/".join(state["triggered"])+" · 已暂停 Codex 推理。"
            reason+=("请在 CoAnyModel 面板载入草稿 "+key[:8]+"，确认后发送。"
                     if key else "请到 CoAnyModel 面板输入消息。")
            return {"decision":"block","reason":reason}
    msg=""
    if not after:
        try:
            msg=routing_message(event.get("prompt"),p,models,routes,event.get("cwd"))
        except (rt.Problem,OSError,ValueError):
            pass  # Routing hints must not interfere with independent quota warnings.
    if p["warn_at"]:
        try:
            if state["near"]:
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
