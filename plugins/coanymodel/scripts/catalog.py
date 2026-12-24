"""Normalize only public model metadata from OpenAI-compatible endpoints."""
import http.client
import json
import re
from urllib.parse import urlsplit
from routing import check, Problem

LEVELS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
FIELDS = {"display_name", "context_length", "max_output_tokens", "efforts", "default_effort"}
MAX_BYTES = 8 * 1024 * 1024


# New connection defaults only. Match the tested gateway ID and exact 1214
# names, never a provider hostname, user alias or arbitrary display name.
DEFAULT_OUTPUT=32768
PROFILE_1214 = dict(
    pattern=r"^(?:[^/]+/)?deepseek(?:[-_]flash|[-_]?(?:(?:v4[.]1[-_])?flash[-_])?1214)$",
    context_length=481280, max_parallel=4,
    effort_order=["high","medium","low"])


def output_limit(model):
    if "max_tokens" in model:
        return model["max_tokens"]
    return min(DEFAULT_OUTPUT,model.get("max_output_tokens",DEFAULT_OUTPUT),
               model.get("context_length",DEFAULT_OUTPUT+1)-1)


def new_defaults(host, model):
    profile=PROFILE_1214 if re.fullmatch(PROFILE_1214["pattern"],model["model"],re.I) else {}
    context=model.get("context_length",profile.get("context_length"))
    result=dict(max_tokens=output_limit(model))
    if profile:
        levels=supported(host,model)
        result.update(max_parallel=profile["max_parallel"],context_length=context)
        for effort in profile["effort_order"]:
            if effort in levels:
                result["reasoning_effort"]=effort
                break
    return result


def endpoint(base):
    check(isinstance(base, str) and 0 < len(base) < 2048
          and not re.search(r"[\s\\?#@]", base), "Invalid base_url")
    try:
        u = urlsplit(base)
        host, port = u.hostname, u.port
    except ValueError:
        raise Problem("Invalid base_url")
    check(host and port != 0 and (u.scheme == "https" or
          (u.scheme == "http" and host in ("127.0.0.1", "::1", "localhost"))),
          "Use HTTPS, or HTTP on loopback only")
    check(not u.path.rstrip("/").endswith("/chat/completions"), "Use the API base URL only")
    return u


def clean(s):
    return isinstance(s, str) and 0 < len(s) <= 256 and s.isprintable() and bool(s.strip())


def valid_size(n):
    return type(n) is int and 1 <= n <= 2**31-1


def supported(host, m):
    if "efforts" in m:
        return m["efforts"]
    if host == "api.deepseek.com":
        return ["none", "low", "high", "max"]
    if host == "openrouter.ai":
        return list(LEVELS)
    return list(LEVELS[:-1])


def validate(m, host):
    if "display_name" in m:
        check(clean(m["display_name"]), "模型名称无效")
    for k in ("context_length", "max_output_tokens"):
        check(k not in m or valid_size(m[k]), "Token 长度无效")
    if "efforts" in m:
        a = m["efforts"]
        check(isinstance(a,list) and len(a)<=len(LEVELS) and all(x in LEVELS for x in a),
              "思考档位无效")
    check(m.get("default_effort","auto") in ("auto", *LEVELS), "默认档位无效")
    effort = m.get("reasoning_effort","auto")
    check(effort=="auto" or effort in supported(host,m), "请选择模型支持的思考强度")
    check(1 <= output_limit(m) <= m.get("max_output_tokens",2**31-1), "输出上限超过模型限制")
    check(output_limit(m) < m.get("context_length",2**31-1), "输出上限需小于上下文长度")


def thinking(m, host):
    level = m.get("reasoning_effort", "auto")
    if level == "auto":
        return {}
    if host == "openrouter.ai":
        return {"reasoning":{"effort":level}}
    if host == "api.deepseek.com":
        if level == "none":
            return {"thinking":{"type":"disabled"}}
        return {"thinking":{"type":"enabled"}, "reasoning_effort":level}
    return {"reasoning_effort":level}


def obj(value):
    return value if isinstance(value,dict) else {}


def metadata(row, host):
    result = {}
    name = row.get("name") or row.get("display_name")
    if clean(name):
        result["display_name"] = name.strip()
    for out, keys in (
        ("context_length", ("context_window","context_length","max_model_len","max_context_length",
                            "max_context_window","max_sequence_length","max_position_embeddings")),
        ("max_output_tokens", ("max_output_tokens","max_completion_tokens","output_token_limit"))
    ):
        for source in (row, obj(row.get("top_provider")), obj(row.get("capabilities")),
                       obj(row.get("limits")), obj(row.get("metadata"))):
            n = next((source.get(k) for k in keys if valid_size(source.get(k))), None)
            if n:
                result[out] = n
                break
    effort, reason = obj(row.get("effort")), obj(row.get("reasoning"))
    levels = effort.get("supported_levels", reason.get("supported_efforts", row.get("reasoning_efforts")))
    params = row.get("supported_parameters")
    if isinstance(levels,list):
        choices = [v for v in LEVELS if v in levels]
        if (host in ("api.deepseek.com","openrouter.ai") and "none" not in choices):
            choices.insert(0,"none")
        result["efforts"] = choices
    elif host == "openrouter.ai" and "supported_efforts" in reason and levels is None:
        result["efforts"] = list(LEVELS)
    elif (host == "openrouter.ai" and "supported_efforts" not in reason) or (
            isinstance(params,list) and not any(k in params for k in ("reasoning","reasoning_effort","thinking"))):
        result["efforts"] = []
    if reason.get("mandatory") is True:
        result["efforts"] = [v for v in supported(host,result) if v!="none"]
    default = effort.get("default_level") or reason.get("default_effort")
    if default in LEVELS:
        result["default_effort"] = default
    return result


def discover(base, token):
    url = endpoint(base)
    check(isinstance(token,str) and len(token)<=8192 and
          (not token or (token.isascii() and token.isprintable() and " " not in token)), "密钥格式无效")
    check(token or url.hostname in ("127.0.0.1","localhost","::1"), "请填写 API Key")
    headers = {"Accept":"application/json"}
    if token:
        headers["Authorization"] = "Bearer "+token
    cls = http.client.HTTPSConnection if url.scheme=="https" else http.client.HTTPConnection
    conn = cls(url.hostname,url.port,timeout=10)
    try:
        conn.request("GET",url.path.rstrip("/")+"/models",headers=headers)
        res = conn.getresponse()
        check(res.status not in (401,403), "请检查 API Key 和访问权限")
        check(res.status==200, "模型列表请求失败（HTTP %d）" % res.status)
        raw = res.read(MAX_BYTES+1)
        check(len(raw)<=MAX_BYTES, "模型列表过大")
        doc = json.loads(raw)
    except (OSError,http.client.HTTPException):
        raise Problem("无法连接模型接口，请检查地址或网络")
    except (ValueError,RecursionError):
        raise Problem("无法解析模型列表")
    finally:
        conn.close()
    rows = doc if isinstance(doc,list) else obj(doc).get("data",obj(doc).get("models"))
    check(isinstance(rows,list),"接口未返回模型列表")
    models = {}
    for item in rows:
        row = {"id":item} if isinstance(item,str) else obj(item)
        ident = row.get("id") or row.get("model") or row.get("name")
        if not clean(ident):
            continue
        ident = ident.strip()
        meta = metadata(row,url.hostname)
        if token and (token in ident or token in meta.get("display_name","")):
            continue
        models[ident] = dict(model=ident,**meta)
        if len(models)>=4096:
            break
    check(models,"未找到可用模型")
    return list(models.values())
