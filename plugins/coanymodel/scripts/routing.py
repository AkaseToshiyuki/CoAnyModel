"""Offline routing and a cross-process daily limit. No prompt or result is logged."""
import datetime
from functools import lru_cache
import json
import re
import platform_io as platform
import os
from pathlib import Path
import sqlite3
import stat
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
MAX_RULES={s:("codex" if s=="plan" else "auto") for s in STAGES}
DEFAULT = dict(mode="economy", rules=DEFAULT_RULES, daily_limit=None, threshold=4000, parallel=4, quick=1, warn_at=90, auto_open=1,
               protection=1, protect5=5, protect7=2)
LEVELS = ("small","standard","bulk","complex","exact")
ACCESS = ("restricted","staged","shareable")


class Problem(Exception):
    pass


class Busy(Problem):
    """No HTTP request or usage reservation has been made yet."""


def check(value,message):
    if not value:
        raise Problem(message)


def rules_for(policy):
    if policy["mode"]=="intensive":
        return policy["parallel_rules"]
    return policy.get("max_rules",MAX_RULES) if policy["mode"]=="maximum" else policy["rules"]


def policy(doc, models):
    check(isinstance(doc,dict) and set(doc)<=set(DEFAULT)|{"max_rules","parallel_rules"},"Invalid policy")
    p = {**DEFAULT,**doc}
    check(p["mode"] in ("off","manual","economy","maximum","intensive"),"Invalid mode")
    parallel_default=dict.fromkeys(STAGES,"auto")
    p.setdefault("parallel_rules",{})
    for key,default in (("rules",DEFAULT_RULES),("max_rules",MAX_RULES),("parallel_rules",parallel_default)):
        if key=="max_rules" and key not in p:
            continue
        rules=p[key]
        check(isinstance(rules,dict) and set(rules)<=set(STAGES),"Invalid stage")
        check(all(isinstance(r,str) and (r in ("codex","auto") or
              (r.startswith("external:") and r[9:] in models)) for r in rules.values()),
              "Unknown or unavailable rule target. Check the model alias.")
        p[key]={**default,**rules}
    # Maximum has its own editable rules. Inherit custom pins on first use.
    if "max_rules" not in p:
        p["max_rules"]={s:(MAX_RULES[s] if r==DEFAULT_RULES[s] else r) for s,r in p["rules"].items()}
    p["max_rules"]["plan"]="codex"
    limit=p["daily_limit"]
    check(limit is None or type(limit) is int and 0<=limit<=9007199254740991,"Invalid daily_limit")
    for k,a,b in (("threshold",100,120000),("parallel",1,32),("warn_at",0,100),("quick",0,2),("auto_open",0,1),
                  ("protection",0,1),("protect5",0,100),("protect7",0,100)):
        check(type(p[k]) is int and a<=p[k]<=b,"Invalid "+k)
    return p


def target(alias,m):
    return alias+" | "+m["model"]+" | "+m["base_url"].rstrip("/")+"/chat/completions"


def exact_lookup(prompt):
    """Cheap positive hints on short instructions only. Mixed requests need per-step classification."""
    if not isinstance(prompt,str) or not prompt:
        return False
    prompt=prompt[:1800]+" "+prompt[-240:] if len(prompt)>2048 else prompt
    if re.search(r"通读|深度审查|完整审查|深入分析|解释|根因|原因|为什么|归纳|综述|综合分析|修复|重构|架构|提出建议|设计方案|风险评估|"
                 r"root cause|explain|diagnos|synthesi|summari[sz]|redesign|refactor|recommend",prompt,re.I):
        return False
    return bool(re.search(
        r"(?:筛查|筛选|查找|找出|过滤|统计|提取).{0,24}(?:日志|补丁|报错|行号|重复|条数|数量|错误码)|"
        r"(?:简单|小型|微小|单行|一行|小).{0,4}(?:改动|补丁|修改)|"
        r"\b(?:tiny|small|simple|one.line) (?:patch|edit|change|diff)\b|"
        r"(?:日志筛查|精确查找|去重|仅计数|简单筛查|唯一一条|精确匹配)|"
        r"(?:统计|计数|筛出|过滤|查找|匹配|提取|列出|找出|定位|搜索|仅返回|只返回).{0,48}"
        r"(?:行号|命中|条数|次数|出现|唯一|指定|字段|文件名|路径|错误码|行数|匹配行|ID\b|编号|列名|重复项)|"
        r"(?:只|仅)(?:给出?|需|要|列出|输出).{0,16}(?:文件名|行号|路径|编号|计数|字段值)|"
        r"\b(?:grep|rg -[in]|awk|wc -l|jq -r)\b|"
        r"\b(?:count|extract|find|list|match|return only)\b.{0,64}\b(?:occurrences?|lines?|filenames?|"
        r"fields?|ids?|duplicates?|records?|rows?|unique|only|matching|exact)\b",prompt,re.I))


# Only tasks with a likely short answer and avoidable source reading qualify.
# Unknown work, long inline prompts and bulk labels alone never qualify.
ECONOMY_TASKS=(
    ("review", r"代码审查|审查|审阅|审计|\breview\b|\baudit\b"),
    ("logs", r"故障归因|根因|诊断|排查|日志分析|root cause|diagnos"),
    ("research",r"证据提取|提取证据|文献综述|extract evidence|literature review"),
    ("summarize",r"摘要|总结|概括|梳理|归纳|综述|提炼要点|会议纪要整理|整理会议纪要|summari[sz]|synthesi|extract key points|distill findings"),
    ("analysis",r"趋势分析|综合分析|比较差异|对比分析|差异分析|分析趋势|提取共性|对照分析|analy[sz]e trends|compare findings|compare differences"),
    ("tests",r"测试设计|设计测试|测试缺口|测试方案|补充测试用例|test gaps|design tests|test plan|generate test cases"),
)


INBOX_NAME=re.compile(r"(?<![\w./\\-])[\w-][\w.-]{0,174}\.(?:diff|patch|txt|log|md|csv|tsv)(?![\w.])",re.I)


def focused_review(prompt):
    """A bounded behaviour check is usually cheaper as a local code search."""
    if re.search(r"通读|逐行|全量|全面|完整审查|跨模块|跨文件|根因|找出.{0,12}(?:缺陷|漏洞|问题)|"
                 r"full (?:review|audit)|cross[- ](?:file|module)|read (?:all|every)|find (?:bugs|defects)",
                 prompt,re.I):
        return False
    check_requested=re.search(r"核实|核对|确认|查证|验证|\b(?:verify|confirm|check)\b",prompt,re.I)
    behaviour=re.search(r"是否|如何|何时|在哪|哪些|有没有|会不会|"
                        r"\b(?:whether|if|how|when|where|which)\b",prompt,re.I)
    return bool(check_requested and behaviour)


def economy_stage(prompt):
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>2048:
        return None
    if re.search(r"禁止读取|不要读|不要打开|不读取|仅预演|do not (?:read|open)|preview only|"
                 r"禁止外发|不要外发|不外发|仅限本地|仅用本地|本地处理|不要分流|不分流|仅用.{0,5}codex|"
                 r"local.only|do not (?:share|send|delegate)|codex only|全文翻译|逐行翻译|重写全文",prompt,re.I):
        return None
    prompt=INBOX_NAME.sub(" ",prompt)
    if exact_lookup(prompt):
        return None
    for stage,pattern in ECONOMY_TASKS:
        if re.search(pattern,prompt,re.I):
            if stage=="review" and focused_review(prompt):
                return None
            return stage
    return None


def economy_hint(prompt,p,models,routes):
    """Return only stage and a conservative UTF-8 length bound. No file reads."""
    stage=economy_stage(prompt)
    if not stage or p["rules"][stage]!="auto":
        return None
    return staged_hint(prompt,stage,routes.get(STAGES[stage][1]),models,p["threshold"])


def staged_hint(prompt,stage,alias,models,threshold):
    if alias not in models:
        return None
    names=list(dict.fromkeys(INBOX_NAME.findall(prompt)))
    if not 1<=len(names)<=8:
        return None
    folder=ROOT/"inbox"/alias
    size=0
    try:
        if platform.linked(folder.parent) or platform.linked(folder):
            return None
        for name in names:
            path=folder/name
            info=path.lstat()
            if (platform.linked(path) or not stat.S_ISREG(info.st_mode) or info.st_nlink!=1
                    or not platform.WINDOWS and info.st_uid!=os.getuid()):
                return None
            size+=info.st_size
    except OSError:
        return None
    # Even four-byte code points and optional BOMs must clear the threshold.
    minimum=(size-3*len(names)+3)//4
    if minimum>=threshold and size<=115000:
        return stage,minimum
    return None


# Fixed stage cues. A mixed request falls back to a single metadata batch.
EXTRA_TASKS=(
    ("plan",r"制定计划|架构设计|需求分析|design architecture|make a plan"),
    ("code",r"编写代码|实现功能|生成补丁|修复|重构|write code|refactor|generate a patch"),
    ("writing",r"翻译|润色|改写|translate|proofread|rewrite"),
    ("verify",r"验收|验证结果|核对结果|acceptance check|verify results"),
    ("final",r"最终报告|最终结论|交付文档|final report|final answer"),
)


def named_stage(prompt):
    if not isinstance(prompt,str) or len(prompt)>2048:
        return None
    body=INBOX_NAME.sub(" ",prompt)
    stages={s for s,pattern in ECONOMY_TASKS+EXTRA_TASKS if re.search(pattern,body,re.I)}
    return next(iter(stages)) if len(stages)==1 else None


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
    parallel=p["mode"]=="intensive"
    role = STAGES[stage][1]
    rule = rules_for(p)[stage]
    pinned = rule.startswith("external:")
    alias = a.get("alias")
    check(alias is None or isinstance(alias,str),"Invalid model alias")
    def result(action,reason,**extra):
        return dict(stage=stage,route=action,rule=rule,reason=reason,**extra)
    if p["mode"]=="off":
        return result("codex","CoAnyModel 已关闭")
    if rule=="codex":
        return result("codex","固定由 Codex 完成")
    if access=="restricted" or intent=="codex":
        if pinned and not parallel:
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
        if parallel:
            reason="Codex 与后端独立处理，最后由 Codex 汇总"
        elif p["mode"]=="maximum":
            reason="最大节约，优先外部处理"
        else:
            if level=="exact":
                return result("codex","精确筛查，优先本地处理")
            if level in ("small","complex"):
                return result("codex","短任务或复杂判断保留给 Codex")
            if access!="staged" or stage not in {key for key,_ in ECONOMY_TASKS}:
                return result("codex","仅分流已暂存的大型分析任务")
            if size<p["threshold"]:
                return result("codex","输入量低于节流阈值")
            reason = "输入量达到节流阈值"
    alias = alias or routes.get(role)
    strict = not parallel and (pinned or intent=="external")
    if not alias or alias not in models:
        return result("blocked" if strict else "codex","未配置对应模型")
    if p["daily_limit"]==0:
        return result("blocked" if strict else "codex","已暂停外部调用")
    if parallel:
        return result("parallel","Codex 与后端独立处理，最后由 Codex 汇总",
                      alias=alias,recipient=target(alias,models[alias]),role=role)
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
    db.execute("DELETE FROM effort_log WHERE id<?",cutoff)
    db.execute("DELETE FROM details WHERE id<?",cutoff)
    db.execute("DELETE FROM calls WHERE rowid<?",cutoff)
    db.execute("DELETE FROM totals WHERE day < date(?, '-29 day')",(today(),))


def _connect():
    check(not platform.linked(DB),"Invalid activity file")
    db=sqlite3.connect(str(DB),timeout=4)
    try:
        if not platform.WINDOWS:
            os.chmod(DB,0o600)
        # Keep the original calls and details layouts for running older clients.
        db.execute("""CREATE TABLE IF NOT EXISTS effort_log(
            id INTEGER PRIMARY KEY, requested_effort TEXT, reasoning_tokens INTEGER)""")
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
                         ("DNS lookup","dns"),("TLS connection","tls"),("Connection closed","disconnect"),
                         ("Connection refused","refused"),("Cannot reach","network"),("Worker exited","exit"),
                         ("No final text","empty"),("Output truncated","truncated"),("Could not start","launch"),
                         ("Plugin updated","reload")):
        if message.startswith(prefix):
            return label
    return "invalid"


def cooling(alias):
    """Short per-alias circuit using only the last completed transport events."""
    if not DB.exists():
        return False
    check(not platform.linked(DB),"Invalid activity file")
    with closing(sqlite3.connect(str(DB),timeout=.15)) as db:
        try:
            rows=db.execute("""SELECT error, started+elapsed_ms/1000.0 AS ended
                FROM calls LEFT JOIN details ON calls.rowid=details.id
                WHERE alias=? AND status IN ('completed','failed') AND elapsed_ms IS NOT NULL
                ORDER BY ended DESC,calls.rowid DESC LIMIT 3""",(alias,)).fetchall()
        except sqlite3.OperationalError:
            return False  # Older clients may not have a details table yet.
    now=time.time()
    n=0
    for error,end in rows:
        if (not error or not 0<=now-end<180 or
                not (error in ("timeout","dns","tls","disconnect","refused","network","HTTP 429","HTTP 408")
                     or error.startswith("HTTP 5"))):
            break
        n+=1
    return bool(n and now-rows[0][1]<(45,90,180)[n-1])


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
        else:
            effort=job.get("requested_effort")
            reasoning=u.get("reasoning_tokens")
            if effort in ("auto","none","minimal","low","medium","high","xhigh","max"):
                db.execute("INSERT OR REPLACE INTO effort_log VALUES(?,?,?)",
                           (ident,effort,reasoning if type(reasoning) is int and 0<=reasoning<10**12 else None))
            if job["status"]=="failed":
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
            session,source,error,requested_effort,reasoning_tokens
            FROM calls LEFT JOIN details ON calls.rowid=details.id
            LEFT JOIN effort_log ON calls.rowid=effort_log.id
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
