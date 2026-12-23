"""Offline routing and a cross-process daily limit. No prompt or result is logged."""
import datetime
from functools import lru_cache
import json
import re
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


class Busy(Problem):
    """No HTTP request or usage reservation has been made yet."""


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
        if active>=total:
            raise Busy("Concurrency limit reached")
        if same>=per_model:
            raise Busy("Model concurrency limit reached")
        slot = opened(free or str(active)+".slot")
        try:
            platform.lock(slot,False)
            slot.write(alias.encode().ljust(48))
            slot.flush()
            return slot
        except Exception:
            slot.close()
            raise


def session_id(value):
    return value if isinstance(value,str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",value) else ""


def _prepare(db):
    # Keep the original nine columns usable by already-running clients.
    db.execute("""CREATE TABLE IF NOT EXISTS calls(
        day TEXT, alias TEXT, stage TEXT, started REAL, chars INTEGER,
        status TEXT, elapsed_ms INTEGER, tokens INTEGER, answer_chars INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS details(
        id INTEGER PRIMARY KEY, session TEXT, source TEXT, error TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS totals(
        day TEXT, alias TEXT, stage TEXT, n INTEGER, completed INTEGER, tokens INTEGER,
        reported INTEGER, sent INTEGER, received INTEGER, elapsed INTEGER, finished INTEGER,
        PRIMARY KEY(day, alias, stage))""")
    _trim(db)


def _trim(db):
    # Retain only anonymous counters for evicted calls. This also migrates old databases.
    cutoff=db.execute("SELECT rowid FROM calls ORDER BY rowid DESC LIMIT 1 OFFSET 99").fetchone()
    if not cutoff:
        return
    db.execute("""INSERT INTO totals
        SELECT day,alias,stage,count(*),sum(status='completed'),coalesce(sum(tokens),0),
               count(tokens),sum(chars),coalesce(sum(answer_chars),0),coalesce(sum(elapsed_ms),0),
               count(elapsed_ms) FROM calls WHERE rowid<? GROUP BY day,alias,stage
        ON CONFLICT(day,alias,stage) DO UPDATE SET
            n=n+excluded.n,completed=completed+excluded.completed,tokens=tokens+excluded.tokens,
            reported=reported+excluded.reported,sent=sent+excluded.sent,received=received+excluded.received,
            elapsed=elapsed+excluded.elapsed,finished=finished+excluded.finished""",cutoff)
    db.execute("DELETE FROM details WHERE id<?",cutoff)
    db.execute("DELETE FROM calls WHERE rowid<?",cutoff)
    db.execute("DELETE FROM totals WHERE day < date(?, '-29 day')",(today(),))


def _connect():
    check(not platform.linked(DB),"Invalid activity file")
    db=sqlite3.connect(str(DB),timeout=4)
    try:
        if not platform.WINDOWS:
            os.chmod(DB,0o600)
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='totals'").fetchone():
            db.execute("BEGIN IMMEDIATE")
            _prepare(db)
            db.commit()
        return db
    except Exception:
        db.close()
        raise


def reserve(alias,stage,chars,limit,session="",source="codex"):
    platform.private_directory(ROOT)
    with closing(_connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        day=today()
        if limit is not None:
            n=db.execute("""SELECT (SELECT count(*) FROM calls WHERE day=?)
                + coalesce((SELECT sum(n) FROM totals WHERE day=?),0)""",(day,day)).fetchone()[0]
            check(n<limit,"Daily external call limit reached")
        started=time.time()
        cur=db.execute("INSERT INTO calls VALUES(?,?,?,?,?,'started',NULL,NULL,NULL)",
                       (day,alias,stage,started,chars))
        db.execute("INSERT INTO details VALUES(?,?,?,NULL)",(cur.lastrowid,session_id(session),source))
        _trim(db)
        db.commit()
        return cur.lastrowid,day,alias,stage,started


def error_code(message):
    # Never persist free-form provider messages, stderr or credentials.
    if re.match(r"API HTTP [1-5][0-9]{2}\b",message):
        return message[4:12]
    for prefix,label in (("API timeout","timeout"),("Time limit","timeout"),
                         ("Cannot reach","network"),("Worker exited","exit"),
                         ("No final text","empty"),("Could not start","launch"),
                         ("Plugin updated","reload")):
        if message.startswith(prefix):
            return label
    return "invalid"


def finish(row,job):
    ident,day,alias,stage,started=row
    u=job.get("usage",{})
    tokens=u.get("total_tokens")
    if tokens is None and "prompt_tokens" in u and "completion_tokens" in u:
        tokens=u["prompt_tokens"]+u["completion_tokens"]
    if type(tokens) is not int or not 0<=tokens<10**12:
        tokens=None
    elapsed=round((time.time()-started)*1000)
    size=len(job.get("text",""))
    with closing(_connect()) as db:
        cur=db.execute("UPDATE calls SET status=?, elapsed_ms=?,tokens=?,answer_chars=? WHERE rowid=?",
                       (job["status"],elapsed,tokens,size,ident))
        if not cur.rowcount:
            # A long-running call may finish after 100 newer requests.
            db.execute("""UPDATE totals SET completed=completed+?,tokens=tokens+?,reported=reported+?,
                       received=received+?,elapsed=elapsed+?,finished=finished+1
                       WHERE day=? AND alias=? AND stage=?""",
                       (job["status"]=="completed",tokens or 0,tokens is not None,size,elapsed,day,alias,stage))
        elif job["status"]=="failed":
            db.execute("UPDATE details SET error=? WHERE id=?",(error_code(job.get("error","")),ident))
        db.commit()


@lru_cache(maxsize=1)
def _titles(index,stamp,ids):
    # Cache only the requested titles and invalidate on index or session changes.
    titles={}
    with index.open(encoding="utf-8") as stream:
        for line in stream:
            try:
                item=json.loads(line)
                if item["id"] in ids and isinstance(item.get("thread_name"),str):
                    titles[item["id"]]=item["thread_name"][:96]
            except (ValueError,KeyError,TypeError):
                continue
    return titles


def recent():
    if not DB.exists():
        return []
    with closing(_connect()) as db:
        db.row_factory=sqlite3.Row
        rows=[dict(r) for r in db.execute("""SELECT started,alias,stage,status,elapsed_ms,tokens,
            session,source,error FROM calls LEFT JOIN details ON calls.rowid=details.id
            ORDER BY calls.rowid DESC LIMIT 100""")]
    # Resolve local titles only for sessions in this list. Never open conversation transcripts.
    ids={r["session"] for r in rows if r["session"]}
    if ids:
        index=Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")/"session_index.jsonl"
        titles={}
        try:
            st=index.stat()
            titles=_titles(index,(st.st_ino,st.st_size,st.st_mtime_ns),frozenset(ids))
        except (OSError,UnicodeError):
            pass
        for r in rows:
            if r["session"] in titles:
                r["title"]=titles[r["session"]]
    return rows


def usage(days=1):
    check(type(days) is int and 1<=days<=30,"Use 1 to 30 days")
    out=dict(days=days,calls=0,completed=0,reported_tokens=0,without_usage=0,breakdown=[])
    if not DB.exists():
        return out
    with closing(_connect()) as db:
        db.row_factory=sqlite3.Row
        sql="""WITH combined AS (
            SELECT * FROM totals WHERE day>=?
            UNION ALL
            SELECT day,alias,stage,1,status='completed',coalesce(tokens,0),tokens IS NOT NULL,
                   chars,coalesce(answer_chars,0),coalesce(elapsed_ms,0),elapsed_ms IS NOT NULL
            FROM calls WHERE day>=?)
            SELECT alias,stage,sum(n) calls,sum(completed) completed,sum(tokens) reported_tokens,
                   sum(n-reported) without_usage,sum(sent) sent_chars,sum(received) answer_chars,
                   round(1.0*sum(elapsed)/sum(finished)) avg_ms FROM combined GROUP BY alias,stage"""
        start=(datetime.date.today()-datetime.timedelta(days=days-1)).isoformat()
        for r in db.execute(sql,(start,start)):
            out["breakdown"].append(dict(r))
            for k in ("calls","completed","reported_tokens","without_usage"):
                out[k]+=r[k]
    return out
