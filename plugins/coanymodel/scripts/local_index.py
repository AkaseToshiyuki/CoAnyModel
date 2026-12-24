"""Find small line ranges in repetitive, explicitly named inbox files.

Only numeric offsets leave this module. The source remains untrusted and is
read through normal local tools when the user has requested that analysis.
"""
from collections import Counter, defaultdict
import stat
from pathlib import Path
import re

import routing as rt

FULL = re.compile(r"通读|逐行|逐条|全量|全文|所有记录|完整审查|跨文件|跨模块|"
                  r"read (?:all|every)|full (?:audit|review)|every (?:row|line)",re.I)


def _shape(line):
    # Keep field names, punctuation, operators and event types. Collapse IDs,
    # changing numbers and routine values. No user-supplied regular expressions.
    line=re.sub(r"\d+", "#", line)
    line=re.sub(r"(?<==)[A-Za-z_-]+(?=[-#])", "@", line)
    return line.strip()


def _ranges(points):
    runs=[]
    for i in sorted(points):
        if runs and i==runs[-1][1]+1:
            runs[-1][1]=i
        else:
            runs.append([i,i])
    return runs


def candidates(text,suffix,prompt):
    """Return a bounded, non-exhaustive index, or nothing if it would be noisy."""
    if FULL.search(prompt) or len(text)>115000:
        return []
    rows=text.splitlines()
    if not 40<=len(rows)<=15000 or max(map(len,rows))>2048:
        return []
    patch=suffix in (".patch",".diff")
    if patch:
        starts=[i for i,s in enumerate(rows) if s.startswith("--- ") and i+1<len(rows)
                and rows[i+1].startswith("+++ ")]
        if len(starts)<12 or starts[0]!=0:
            return []
    else:
        starts=list(range(len(rows)))
    groups=defaultdict(list)
    for i,j in zip(starts,starts[1:]+[len(rows)]):
        sig=tuple(_shape(row) for row in rows[i:j])
        groups[sig].append((i,j))
    cutoff=max(5,len(starts)*.03)
    # For repetitive prose, retain frequent words and mask variable slots.
    # Avoid treating arbitrary paragraphs of similar length as one template.
    if not patch and suffix in (".txt",".md") and len(groups)>8:
        words=re.compile(r"[a-zA-Z]+")
        counts=Counter(w for row in rows for w in set(words.findall(row)))
        stable={w for w,n in counts.items() if n>=len(rows)*.65}
        if len(stable)>=6:
            groups.clear()
            for i,row in enumerate(rows):
                sig=words.sub(lambda m:m[0] if m[0] in stable else "@",_shape(row))
                groups[sig].append((i,i+1))
    common=[g for g in groups.values() if len(g)>=cutoff]
    if not common or sum(map(len,common))<.88*len(starts):
        return []
    # Keep uncommon templates and the edges of repeated event types.
    points=set()
    for group in groups.values():
        if len(group)>=cutoff:
            selected=group[:1] if patch else [group[0],group[-1]]
        else:
            selected=group
        for i,j in selected:
            points.update(range(i+1,j+1))
        if len(points)>32:
            return []
    runs=_ranges(points)
    cost=sum(len(rows[i-1])+1 for i in points)
    if len(groups)<2 or len(runs)>14 or cost>min(2400,len(text)//8):
        return []
    return runs


def local_hint(prompt,cwd,p,models,routes):
    if not isinstance(prompt,str) or not 0<len(prompt)<=2048 or not isinstance(cwd,str) or not cwd:
        return ""
    if re.search(r"不要读|禁止读|不要打开|仅预演|不读取|do not (?:read|open)|preview only",prompt,re.I):
        return ""
    names=list(dict.fromkeys(rt.INBOX_NAME.findall(prompt)))
    if len(names)!=1 or FULL.search(prompt):
        return ""
    stage=rt.economy_stage(prompt)
    exact=rt.exact_lookup(rt.INBOX_NAME.sub(" ",prompt))
    # Sampling before a deterministic grep forces a second tool call to
    # establish uniqueness. Let the host do that single exact search.
    if exact and re.search(r"唯一一条|精确匹配|唯一命中|only matching|exact match",prompt,re.I):
        return ""
    if stage not in ("summarize","logs","analysis","research") and not exact:
        return ""
    # Only inspect the file when it is in the current working directory AND
    # that directory is a configured inbox. Never search other directories.
    folder=Path(cwd)
    alias=folder.name
    if alias not in models or folder!=rt.ROOT/"inbox"/alias:
        return ""
    if stage and (routes.get(rt.STAGES[stage][1])!=alias or p["rules"][stage]!="auto"):
        return ""
    name=names[0]
    try:
        if rt.platform.linked(folder.parent) or rt.platform.linked(folder) or rt.platform.linked(folder/name):
            return ""
        st=(folder/name).lstat()
        if not stat.S_ISREG(st.st_mode) or not 4096<=st.st_size<=115000 or st.st_nlink!=1:
            return ""
        from server import material
        blocks=[]
        material(alias,[name],blocks)
        runs=candidates(blocks[0]["text"],Path(name).suffix.lower(),prompt)
    except (rt.Problem,OSError,ValueError):
        return ""
    if not runs:
        return ""
    span=";".join((str(a) if a==b else f"{a},{b}")+"p" for a,b in runs)
    locations=", ".join(str(a) if a==b else f"{a}-{b}" for a,b in runs)
    where=("lines "+locations if rt.platform.WINDOWS else "sed -n '"+span+"'")
    return ("Local only. Repeated structure: inspect rare patterns and samples in one read ("+where+
            ") of the named file. This is a partial index. Check further only as needed. No delegation.")
