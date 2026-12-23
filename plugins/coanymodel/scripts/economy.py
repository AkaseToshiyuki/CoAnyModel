"""Compact automatic delegation and local checks on the exact submitted snapshot."""
import re
import catalog

GUIDANCE = (" Keep the answer concise. Cite each finding with a short distinctive verbatim "
            "source fragment in backticks. Never guess missing lines or test outcomes.")


REPORT = (" Answer the exact request in a single short report. For each conclusion give a unique, "
          "verbatim code or source fragment (12-90 characters) in backticks. Include the triggering "
          "conditions. Check each claim against the supplied material, including any guard before a "
          "side effect. Omit introductions and the input text. State uncertainty explicitly.")


def settings(model, policy, step, chars=None):
    m=model.copy()
    complex_task=step.get("workload")=="complex"
    if step.get("intent","auto")=="auto" and (policy["mode"] in ("maximum","intensive") or
            (policy["mode"]=="economy" and not complex_task)):
        size=step.get("chars",0) if chars is None else chars
        m.setdefault("timeout",420 if size>=48000 else 300 if size>=16000 else 180)
        # Only downgrade an explicitly enabled effort. Never enable reasoning or raise it.
        if policy["mode"]!="intensive" and not complex_task and policy["quick"] and m.get("reasoning_effort") in ("medium","high","xhigh","max"):
            if "low" in catalog.supported(catalog.endpoint(m["base_url"]).hostname,m):
                m["reasoning_effort"]="low"
    return m


def evidence(answer,blocks):
    """Find literal anchors in the submitted files, without reopening or quoting entire files."""
    if not blocks:
        return []
    hits=[]
    lines=[(b["name"],b["text"].splitlines()) for b in blocks]
    for fragment in dict.fromkeys(re.findall(r'`([^`\r\n]{6,110})`',answer[:2000])[:16]):
        match=None
        for name,rows in lines:
            for i,row in enumerate(rows,1):
                if fragment in row:
                    match={"file":name,"line":i,"literal":fragment}
                    break
            if match:
                hits.append(match)
                break
        if len(hits)==6:
            break
    return hits

def contextualize(hits,blocks):
    """Attach small, unique line windows from the same snapshot. Never reread files."""
    if not hits:
        return
    rows={b["name"]:b["text"].splitlines() for b in blocks}
    remaining=1100
    covered=set()
    for hit in hits:
        name=hit["file"]
        i=hit["line"]-1
        lines=rows[name]
        literal=hit["literal"]
        if sum(line.count(literal) for line in lines)!=1:
            hit["ambiguous"]=True
            continue
        if remaining<80:
            continue
        context=[]
        for j in range(max(0,i-1),min(len(lines),i+2)):
            line=lines[j].strip()
            if not line or len(line)>180 or (name,j) in covered:
                continue
            piece=f"{j+1} {line}"
            if len(piece)>remaining or (j==i and line==literal):
                continue
            covered.add((name,j))
            remaining-=len(piece)
            context.append(piece)
        if context:
            hit["context"]="\n".join(context)
