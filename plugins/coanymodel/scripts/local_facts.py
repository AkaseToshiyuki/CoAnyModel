"""Bounded local reductions. Outputs have fixed keys and type-checked values."""
import csv
from collections import Counter
from decimal import Decimal, localcontext
import io
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import routing as rt

NAME = re.compile(rt.INBOX_NAME.pattern.replace("csv|tsv","csv|tsv|jsonl|ndjson|xml"),re.I)
EXPLICIT = re.compile(r"^\s*(?:本地速算|local stats)(?=[\s:：])",re.I)
METRIC = re.compile(r"统计|计数|合计|总计|总和|均值|平均|最大值|最小值|重复|去重|分位|缺失|"
                    r"\b(?:count|total|sum|mean|average|duplicates?|unique|missing|p50|p95|p99)\b",re.I)
NO_READ = re.compile(r"不要读|禁止读|不读取|不要打开|仅预演|禁止打开|预览|不要访问|不访问|"
                  r"别读|不能读|不得读|无需读|不许读|不打开|禁止访问|"
                     r"do not (?:read|open|access)|don.t (?:read|open|access)|preview only",re.I)
SKIP = re.compile(r"分组|筛选后|过滤后|按天|按月|示例|样例代码|怎么写|编写|写脚本|举例|假设|假如|仅讨论|"
                  r"group by|where\b|excluding|example|hypothetical|write (?:a |the )?(?:script|program)|how (?:to|can)",re.I)
QUOTED = re.compile(r'`([^`\r\n]{1,80})`|"([^"\r\n]{1,80})"|“([^”\r\n]{1,80})”')
NUMBER = re.compile(r"[+-]?[0-9]{1,18}(?:\.[0-9]{1,12})?")
MAX_BYTES=480000


def numeric(values):
    if not values or not all(NUMBER.fullmatch(x) for x in values):
        return {}
    with localcontext() as ctx:
        ctx.prec=40
        vals=sorted(map(Decimal,values))
        n=len(vals)
        total=sum(vals)
        out=dict(sum=total,min=vals[0],max=vals[-1],mean_rounded=round(total/n,10))
        for k in (50,95,99):
            out["nearest_rank_p"+str(k)]=vals[(n*k-1)//100]
        return out


def invalid_number(_):
    raise ValueError


def pairs(items):
    row=dict(items)
    if len(row)!=len(items):
        raise ValueError
    return row


def table(text,ext,key,prompt):
    if ext in (".csv",".tsv"):
        reader=csv.reader(io.StringIO(text,newline=""),delimiter="," if ext==".csv" else "\t",strict=True)
        head=next(reader)
        if not head or len(head)>256 or len(set(head))!=len(head) or key not in head:
            return {}
        index=head.index(key)
        def rows():
            for row in reader:
                if not row:
                    continue
                if len(row)!=len(head):
                    raise ValueError
                yield row[index]
    else:
        def rows():
            for line in text.split("\n"):
                if not line.strip():
                    continue
                obj=json.loads(line,object_pairs_hook=pairs,parse_float=str,
                               parse_constant=invalid_number)
                if not isinstance(obj,dict) or key not in obj:
                    raise ValueError
                value=obj[key]
                if value is None:
                    yield ""
                elif type(value) in (int,str):
                    yield str(value)
                else:
                    raise ValueError
    values=[]
    missing=0
    for x in rows():
        if len(values)+missing>=50000:
            return {}
        if x=="":
            missing+=1
        else:
            values.append(x)
    n=len(values)
    if not n and not missing:
        return {}
    out=dict(rows=n+missing,empty_or_null=missing,nonempty=n)
    if re.search(r"重复|去重|唯一|不同值|unique|distinct|duplicate",prompt,re.I):
        counts=Counter(values)
        out.update(distinct_text=len(counts),duplicate_keys=sum(v>1 for v in counts.values()),
                   extra_rows=n-len(counts))
    if key.lower() in ("status","status_code","http_status") and n and all(
            re.fullmatch("[1-5][0-9]{2}",x) for x in values):
        for k in "12345":
            out["http_"+k+"xx"]=sum(v.startswith(k) for v in values)
    elif re.search(r"总和|总计|合计|求和|平均|均值|最大|最小|分位|中位|\b(?:sum|mean|min|max|average|p50|p95|p99)\b",prompt,re.I):
        stats=numeric(values)
        if not stats:
            return {}
        if not re.search(r"分位|nearest.rank|\bp(?:50|95|99)\b",prompt,re.I):
            stats={k:v for k,v in stats.items() if not k.startswith("nearest_rank")}
        out.update(stats)
    return out


def junit(text):
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        return {}
    root=ET.fromstring(text)
    if root.tag not in ("testsuites","testsuite") or any("}" in node.tag for node in root.iter()):
        return {}
    out=dict(tests=0,passed=0,failure=0,error=0,skipped=0)
    for node in root.iter("testcase"):
        states={child.tag for child in node if child.tag in ("failure","error","skipped")}
        if len(states)>1 or any(c.tag not in ("failure","error","skipped","system-out","system-err","properties")
                                for c in node):
            return {}
        out["tests"]+=1
        out[next(iter(states),"passed")]+=1
    return out if out["tests"] else {}


TABLES=(".csv",".tsv",".jsonl",".ndjson")


def selection(ext,prompt):
    if ext==".xml":
        return "testcase" if re.search("junit|测试用例|测试报告",prompt,re.I) else None
    if ext not in TABLES and re.search("忽略大小写|正则|regex|ignore case|case.insensitive",prompt,re.I):
        return None
    body=NAME.sub(" ",prompt)
    terms=[next(x for x in m.groups() if x is not None) for m in QUOTED.finditer(body)]
    if ext in TABLES and not terms:
        terms=re.findall(r"(?<![\w.-])([a-zA-Z_][a-zA-Z_0-9]{0,79})\s*(?:列|字段|column\b|field\b)",body,re.I)
    return terms[0] if len(terms)==1 and terms[0].strip() else None


def reduce_text(text,ext,prompt):
    term=selection(ext,prompt)
    if not term:
        return {}
    if ext==".xml":
        return junit(text)
    if ext in TABLES:
        return table(text,ext,term,prompt)
    return literal(text,term)


def literal(text,term):
    hits=[i for i,line in enumerate(io.StringIO(text,newline=None),1) if term in line]
    out=dict(literal_nonoverlap=text.count(term),matching_lines=len(hits))
    if hits:
        out.update(first_line=hits[0],last_line=hits[-1])
    return out


# A unique logfmt record can answer a narrow projection without returning
# the line, arbitrary values or surrounding records as hook instructions.
LOG_SELECT = re.compile(
    r"(?:唯一一条|唯一命中|精确匹配|only matching|unique (?:line|record))"
    r"(?:\s|包含|含有|日志|记录|的|with|containing|for|line|record|[“\x22`]){0,24}(?<![a-zA-Z0-9_.-])([a-zA-Z_][\w.-]{0,31}=[a-zA-Z0-9_.:-]{1,64})(?![\w.:-])"
    r"(?:\s|[”\x22`，,]|日志|记录|的|原样|仅|只|line|record){0,16}(?:返回|列出|输出|return|show)\s*"
    r"([a-zA-Z_]+(?:\s*[,、，]\s*[a-zA-Z_]+){0,5})\s*(?:[。.!！]|$)",re.I)
LOG_NUMBER = re.compile(r"[0-9]{1,12}")
LOG_FIELDS = dict.fromkeys(("seq","rev","pid","port","retries","duration_ms","latency_ms","line"),LOG_NUMBER)
LOG_FIELDS.update(status=re.compile("[1-5][0-9]{2}"),node=re.compile("[a-zA-Z]{2,12}-[0-9]{1,6}"))


def log_selection(prompt):
    if not rt.exact_lookup(prompt) or re.search(r"正则|忽略大小写|排除|不包含|不要返回|regex|ignore case|except|without",prompt,re.I):
        return None
    match=LOG_SELECT.search(prompt)
    if not match or prompt.count("=")!=1:
        return None
    fields=re.split(r"\s*[,、，]\s*",match[2])
    if len(set(fields))!=len(fields) or not all(k in LOG_FIELDS for k in fields):
        return None
    return match[1],fields


def project_log(text,selector):
    term,fields=selector
    hits=[line for line in text.splitlines() if term in line]
    if len(hits)!=1 or len(hits[0])>2048 or any(c in hits[0] for c in ('"',"'","\\")):
        return {}
    parts=hits[0].split()
    if term not in parts:
        return {}
    record={}
    for part in parts:
        if "=" in part:
            k,_,v=part.partition("=")
            if k in record:
                return {}
            record[k]=v
    if not all(LOG_FIELDS[k].fullmatch(record.get(k,"")) for k in fields):
        return {}
    return {k:record[k] for k in fields}


def hint(prompt,cwd,p,models,routes):
    if not isinstance(prompt,str) or not 0<len(prompt)<=2048 or not isinstance(cwd,str) or not cwd:
        return ""
    if NO_READ.search(prompt) or SKIP.search(prompt):
        return ""
    names=list(dict.fromkeys(NAME.findall(prompt)))
    if len(names)!=1 or len(names[0])>180:
        return ""
    folder=Path(cwd)
    if not folder.is_absolute() or ".." in folder.parts:
        return ""
    # Inspect only one explicitly named, flat file in the active directory.
    # Require a scoped metric or a typed inbox projection before opening it.
    ext=Path(names[0]).suffix.lower()
    projection=log_selection(prompt) if ext==".log" and folder.parent==rt.ROOT/"inbox" else None
    if not projection and not (METRIC.search(NAME.sub(" ",prompt)) and selection(ext,prompt)):
        return ""
    if folder.parent==rt.ROOT/"inbox" and (folder.name not in models or routes.get("analyst")!=folder.name):
        return ""
    if any(v.startswith("external:") for v in rt.rules_for(p).values()):
        return ""
    from server import read_blocks
    try:
        blocks=[]
        read_blocks(folder,names,blocks,MAX_BYTES)
        text=blocks[0]["text"]
        result=project_log(text,projection) if projection else reduce_text(text,ext,prompt)
    except (ValueError,OSError,rt.Problem,StopIteration,csv.Error,ET.ParseError,RecursionError,ArithmeticError):
        return ""
    if not result:
        return ""
    data=" ".join(k+"="+str(v) for k,v in result.items())
    if projection:
        return f"Local unique full-file match. Requested fields only: {data}\nAnswer directly if sufficient. No delegation."
    scope=("JUnit testcase" if "tests" in result else "case-sensitive literal" if "matching_lines" in result
           else "named field, excluding empty/null")
    return f"Local full-file stats ({scope}): {data}\nAnswer directly if sufficient. No delegation."
