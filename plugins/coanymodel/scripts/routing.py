"""Offline routing and a cross-process daily limit. No prompt or result is logged."""
import datetime
import platform_io as platform
import os
from pathlib import Path
import sqlite3
from contextlib import closing
import time

ROOT = Path.home() / ".config" / "codex-model-workers"
DB = ROOT / "activity.sqlite3"
STAGES = {
    "plan": ("需求与架构","analyst"),
    "research": ("文献与证据提取","analyst"),
    "logs": ("日志与错误定位","analyst"),
    "summarize": ("长文与代码库梳理","analyst"),
    "analysis": ("数据与一般分析","analyst"),
    "review": ("代码审查","reviewer"),
    "code": ("代码与补丁草稿","coder"),
    "tests": ("测试设计","tester"),
    "writing": ("写作与翻译","analyst"),
    "verify": ("验证与验收","reviewer"),
    "final": ("结论与交付","analyst")
}
DEFAULT_RULES = {s:("codex" if s in ("plan","verify","final") else "auto") for s in STAGES}
DEFAULT = dict(mode="manual", rules=DEFAULT_RULES, daily_limit=None, threshold=4000, parallel=4, quick=1, warn_at=90, auto_open=1,
               protection=1, protect5=5, protect7=2)
LEVELS = ("small","standard","bulk","complex")
ACCESS = ("restricted","staged","shareable")


class Problem(Exception):
    pass


def check(value,message):
    if not value:
        raise Problem(message)


def policy(doc, models):
    check(isinstance(doc,dict) and set(doc)<=set(DEFAULT),"Invalid policy")
    p = {**DEFAULT,**doc}
    check(p["mode"] in ("manual","economy"),"Invalid mode")
    rules = p["rules"]
    check(isinstance(rules,dict) and set(rules)<=set(STAGES),"Invalid stage")
    check(all(isinstance(r,str) and (r in ("codex","auto") or
          (r.startswith("external:") and r[9:] in models)) for r in rules.values()),
          "Unknown or unavailable rule target. Check the model alias.")
    p["rules"] = {**DEFAULT_RULES,**rules}
    limit=p["daily_limit"]
    check(limit is None or type(limit) is int and 0<=limit<=9007199254740991,"Invalid daily_limit")
    for k,a,b in (("threshold",100,120000),("parallel",1,32),("warn_at",0,100),("quick",0,1),("auto_open",0,1),
                  ("protection",0,1),("protect5",0,100),("protect7",0,100)):
        check(type(p[k]) is int and a<=p[k]<=b,"Invalid "+k)
    return p


def target(alias,m):
    return alias+" | "+m["model"]+" | "+m["base_url"].rstrip("/")+"/chat/completions"


def decide(models,routes,p,a):
    """Called both when planning and immediately before any outbound request."""
    stage = a.get("stage")
    level = a.get("workload","standard")
    size = a.get("chars",0)
    access = a.get("access","restricted")
    intent = a.get("intent","auto")
    check(stage in STAGES and level in LEVELS and access in ACCESS
          and intent in ("auto","codex","external"),"Unknown stage, workload, access or intent")
    check(type(size) is int and 0<=size<=100000000,"Invalid character estimate")
    role = STAGES[stage][1]
    rule = p["rules"][stage]
    pinned = rule.startswith("external:")
    alias = a.get("alias")
    check(alias is None or isinstance(alias,str),"Invalid model alias")
    def result(action,reason,**extra):
        return dict(stage=stage,route=action,rule=rule,reason=reason,**extra)
    if rule=="codex":
        return result("codex","固定由 Codex 完成")
    if access=="restricted" or intent=="codex":
        if pinned:
            return result("blocked","固定外部分工与本轮限制冲突，需调整规则或范围")
        return result("codex","本轮仅限 Codex" if intent=="codex" else "材料未获外发授权")
    if pinned and alias and alias!=rule[9:]:
        return result("blocked","指定别名与固定规则冲突")
    if alias and not pinned and intent!="external" and alias!=routes.get(role):
        return result("blocked","自动分配只能使用已配置的角色模型")
    if pinned:
        alias = rule[9:]
        reason = "用户固定分工"
    elif intent=="external":
        reason = "本次明确指定外部处理"
    else:
        if p["mode"]=="manual":
            return result("codex","手动模式，未指定外部处理")
        if level in ("small","complex"):
            return result("codex","短任务或复杂判断保留给 Codex")
        if level!="bulk" and size<p["threshold"]:
            return result("codex","输入量低于节流阈值")
        reason = "批量任务或输入量达到节流阈值"
    alias = alias or routes.get(role)
    strict = pinned or intent=="external"
    if not alias or alias not in models:
        return result("blocked" if strict else "codex","未配置对应模型")
    if p["daily_limit"]==0:
        return result("blocked" if strict else "codex","已暂停外部调用")
    return result("external",reason,alias=alias,recipient=target(alias,models[alias]),role=role)


def today():
    return datetime.date.today().isoformat()


def claim_slot(alias, total, per_model):
    """Count held slots under one admission lock. Closing or exiting releases a slot."""
    folder = ROOT/"slots"
    platform.private_directory(folder)
    check(not platform.linked(folder), "Invalid slots directory")
    def opened(name):
        return platform.open_file(folder/name,writable=True)
    with opened("gate") as gate:
        platform.lock(gate)
        active = same = 0
        free = None
        for path in folder.glob("*.slot"):
            with opened(path.name) as f:
                try:
                    platform.lock(f,False)
                    free = path.name
                except BlockingIOError:
                    active += 1
                    same += f.read(49).rstrip()==alias.encode()
        check(active<total, "Concurrency limit reached")
        check(same<per_model, "Model concurrency limit reached")
        slot = opened(free or str(active)+".slot")
        try:
            platform.lock(slot,False)
            slot.write(alias.encode().ljust(48))
            slot.flush()
            return slot
        except Exception:
            slot.close()
            raise


def reserve(alias,stage,chars,limit):
    platform.private_directory(ROOT)
    check(not platform.linked(DB),"Invalid activity file")
    with closing(sqlite3.connect(str(DB),timeout=4)) as db:
        if not platform.WINDOWS:
            os.chmod(DB,0o600)
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS calls(
            day TEXT, alias TEXT, stage TEXT, started REAL, chars INTEGER,
            status TEXT, elapsed_ms INTEGER, tokens INTEGER, answer_chars INTEGER)""")
        day = today()
        if limit is not None:
            n = db.execute("SELECT count(*) FROM calls WHERE day=?",(day,)).fetchone()[0]
            check(n<limit,"Daily external call limit reached")
        db.execute("DELETE FROM calls WHERE day < date(?, '-30 day')",(day,))
        cur = db.execute("INSERT INTO calls VALUES(?,?,?,?,?,'started',NULL,NULL,NULL)",
                         (day,alias,stage,time.time(),chars))
        db.commit()
        return cur.lastrowid


def finish(row,job):
    u = job.get("usage",{})
    tokens = u.get("total_tokens")
    if tokens is None and "prompt_tokens" in u and "completion_tokens" in u:
        tokens = u["prompt_tokens"]+u["completion_tokens"]
    if type(tokens) is not int or not 0<=tokens<10**12:
        tokens = None
    with closing(sqlite3.connect(str(DB),timeout=4)) as db:
        db.execute("UPDATE calls SET status=?, elapsed_ms=round((?-started)*1000),tokens=?,answer_chars=? WHERE rowid=?",
                   (job["status"],time.time(),tokens,len(job.get("text","")),row))
        db.commit()


def usage(days=1):
    check(type(days) is int and 1<=days<=30,"Use 1 to 30 days")
    out = dict(days=days, calls=0, completed=0, reported_tokens=0, without_usage=0, breakdown=[])
    if not DB.exists():
        return out
    check(not platform.linked(DB),"Invalid activity file")
    with closing(sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True,timeout=4)) as db:
        db.row_factory = sqlite3.Row
        sql = """SELECT alias,stage,count(*) calls, sum(status='completed') completed,
                 coalesce(sum(tokens),0) reported_tokens, sum(tokens is null) without_usage,
                 sum(chars) sent_chars, sum(answer_chars) answer_chars,
                 round(avg(elapsed_ms)) avg_ms FROM calls WHERE day>=? GROUP BY alias,stage"""
        start = (datetime.date.today()-datetime.timedelta(days=days-1)).isoformat()
        for r in db.execute(sql,(start,)):
            out["breakdown"].append(dict(r))
            for k in ("calls","completed","reported_tokens","without_usage"):
                out[k] += r[k]
    return out
