"""Interactive setup with model discovery and manual entry."""
import getpass
import json
import os
from pathlib import Path
import runpy
import sys

core = runpy.run_path(str(Path(__file__).parent / "plugins/coanymodel/scripts/server.py"))
root = core["ROOT"]
sites = {
    "1": ("DeepSeek", "https://api.deepseek.com"),
    "2": ("Qwen 百炼北京通用域名", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
    "3": ("Kimi 国内站", "https://api.moonshot.cn/v1"),
    "4": ("OpenRouter", "https://openrouter.ai/api/v1"),
    "5": ("本机 vLLM", "http://127.0.0.1:8000/v1"),
    "6": ("其他兼容接口", ""),
}


save=core["platform"].save


def main():
    os.umask(0o077)
    models, routes, policy = core["config"]()
    print("CoAnyModel · 添加模型（仅本机配置）")
    print("当前模型", ", ".join(models) or "无")
    print("当前分工", routes or "无")
    for n,(name,base) in sites.items():
        print(n,name,base)
    choice = input("选择编号 > ").strip()
    if choice not in sites:
        raise SystemExit("编号无效")
    default = sites[choice][1]
    base = input("API Base URL，回车使用上面的地址 > ").strip() or default
    u = core["endpoint"](base)
    alias = input("模型别名，如 ds 或 local1 > ").strip()
    if not core["NAME"].fullmatch(alias):
        raise SystemExit("别名须以小写字母开头，只允许小写字母、数字、下划线和短横线，最长 48 位。")
    if alias in models and input("覆盖此别名和密钥？输入 YES 确认 > ") != "YES":
        return
    settings = dict(base_url=base)
    print("请求将发送到",base,"，请核对地址。API Key 将以当前用户可读的明文文件保存。")
    token = getpass.getpass("API Key（本机无鉴权可留空，不回显）> ").strip()
    if token:
        if not token.isascii() or not token.isprintable() or " " in token or len(token)>8192:
            raise SystemExit("密钥格式无效")
        settings["key_file"] = alias
    elif u.hostname not in ("127.0.0.1","::1","localhost"):
        raise SystemExit("远程模型需要密钥")
    catalog=core["catalog"]
    try:
        entries=catalog.discover(base,token)
    except core["Problem"] as exc:
        entries=[]
        print(exc)
    for i,entry in enumerate(entries,1):
        print(i,entry["model"],entry.get("display_name",""),"上下文",entry.get("context_length","—"),
              "最大输出",entry.get("max_output_tokens","—"))
    model=input("输入编号或模型 ID > ").strip()
    if model.isdecimal() and len(model)<6 and 1<=int(model)<=len(entries):
        settings.update(entries[int(model)-1])
    else:
        settings.update(next((m for m in entries if m["model"]==model),{"model":model}))
    initial=catalog.new_defaults(u.hostname,settings)
    previous=models.get(alias)
    if previous and previous["model"]==settings["model"] and previous["base_url"].rstrip("/")==base.rstrip("/"):
        initial={k:previous[k] for k in ("max_tokens","timeout","token_field","max_parallel","reasoning_effort","context_length") if k in previous}
    elif "max_parallel" in initial:
        print("DeepSeek 1214 预设 · 上下文",initial["context_length"],"输出上限",initial["max_tokens"])
    settings.update(initial)
    levels=catalog.supported(u.hostname,settings)
    if levels:
        default_level=settings.get("reasoning_effort","auto")
        level=input("思考强度，回车保留 "+default_level+" (auto, "+", ".join(levels)+") > ").strip()
        if level=="auto":
            settings.pop("reasoning_effort",None)
        elif level:
            settings["reasoning_effort"]=level
    cap=input("最大并发 1–32，回车保留 "+str(settings.get("max_parallel","全局"))+"，输入 auto 跟随全局 > ").strip()
    if cap=="auto":
        settings.pop("max_parallel",None)
    elif cap:
        if not cap.isdecimal() or len(cap)>2:
            raise SystemExit("并发数无效")
        settings["max_parallel"]=int(cap)
    roles = list(core["ROLES"])
    print("角色",", ".join(roles))
    default_roles = " ".join(roles) if not models else ""
    selected = input("分配角色，空格分隔，回车" + ("分配全部" if not models else "保留原分工") + " > ").strip()
    chosen = (selected or default_roles).split()
    if not set(chosen)<=set(roles):
        raise SystemExit("角色名称无效，未保存")
    models[alias] = settings
    routes.update({role:alias for role in chosen})
    doc=dict(models=models,routes=routes,policy=policy)
    core["validate"](doc)
    if policy["daily_limit"] is None:
        doc["policy"]={k:v for k,v in policy.items() if k!="daily_limit"}
    raw=json.dumps(doc,indent=2,ensure_ascii=False)
    if len(raw.encode())>=131072:
        raise SystemExit("配置过大")
    if token:
        save(root/"keys"/alias,token)
    save(core["CONFIG"],raw)
    print("已保存",core["CONFIG"],"。未发起推理。可再次运行以添加其他模型。")


if __name__=="__main__":
    try:
        if not sys.stdin.isatty():
            raise SystemExit("请在交互式终端运行，避免暴露密钥。")
        main()
    except (KeyboardInterrupt,EOFError):
        raise SystemExit("已取消")
    except core["Problem"] as e:
        raise SystemExit(str(e))
