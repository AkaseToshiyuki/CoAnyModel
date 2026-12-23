# 如何减少 Codex 的用量

优先转移阅读量大、输出短、容易抽查的任务。输入很短、判断很难或需多次往返的任务，留给主模型。能用本地脚本精确完成的部分优先交给脚本。

| 工作 | 本地处理 | 外部模型 | Codex 复核 |
|---|---|---|---|
| 构建、部署与性能日志 | 去除凭据、时间归并、同类错误去重 | 首个错误、代表性样本、相关行号 | 复现、诊断、修改、回归 |
| 大型代码变更 | 生成分模块 diff 或带行号的源码文本 | 单模块边界、缺失测试、候选补丁 | 跨模块契约、真实运行和合并 |
| 文献综述 | 提取公开文本，保留页码、图号 | 逐篇抽取样本、方法、效应方向和原文位置 | 回查原文、检查矛盾、判断证据能否支持结论 |
| 表格与实验结果 | 统计、缺失值、重复标识、单位转换 | 解释已脱敏的异常摘要，列出待查项 | 核对分母、独立样本及统计口径 |
| 文稿与汇报 | 提取已有文字和图注 | 格式统一、翻译、精简初稿 | 保留限制条件、核对数字和引用 |

智能节流模式下不要把整份数据交给多个模型重复阅读。先用一个模型做单项分析，只有相互独立的部分才并行。大段外部回复、重复轮询、反复纠错都会增加主会话成本。比较时记录同类任务的主会话用量、第三方费用、复核时间和漏报率。相同材料分开测试，先限定结果格式与验收标准。实际用量以账户显示为准，见 [OpenAI 用量说明](https://help.openai.com/en/articles/20001625-understanding-chatgpt-and-codex-shared-usage-limits)。

## 开源方案对照

下列为仓库说明与许可证核对，未在本机安装或执行这些项目。

- [CodebaseAgent-MCP](https://github.com/FI-Mihej/codebase-agent-mcp)（Apache-2.0）把大范围检索和阅读交给兼容模型，适合研究如何避免原文进入主上下文。
- [Local LLM Delegator](https://github.com/tushrv/local-llm-delegator)（MIT）用限定路径、补丁提议和单独确认来管理代码改动。适合后续扩展补丁工作流。
- [MixAgents Broker](https://github.com/Utopia-V/mixagents/blob/main/packages/broker/README.zh-CN.md)（MIT）为各供应商启动独立 Codex App Server，需要兼容 Responses API，适合希望外部执行者拥有完整工具链的情形。
- [Codex Third-Party Subagents](https://github.com/dhy365-creator/codex-third-party-subagents)（MIT）尝试利用特定宿主版本的子角色设置。项目自己列出了版本限制，不能据此推断当前客户端支持跨供应商的原生子代理。

当前插件使用兼容 Chat Completions 的文本调用。需要多步执行、访问仓库工具或生成大型修改时，先评估额外权限和实际总成本。
