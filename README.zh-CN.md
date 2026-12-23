# CoAnyModel 0.3.7

在 Windows、Linux 和 macOS 上通过 Codex 插件调用 OpenAI Chat Completions 兼容模型。Codex 负责规划、验证、改文件和运行命令。外部模型处理指定文本，可生成审查意见、测试、补丁或摘要。无需 DSH。插件不会替换 Codex 原生子代理或修改主模型。

**简体中文** · [English](README.md)　｜　[MITNC-1.0](LICENSE)

![CoAnyModel 深色分工控制台，使用模拟模型](docs/zh.png)

## 快速安装

准备 Codex CLI、支持本机插件的客户端和 Python 3.9 或更新版本。[下载 ZIP](https://github.com/AkaseToshiyuki/CoAnyModel/archive/refs/heads/main.zip) 并解压，或用 Git 克隆仓库。在项目目录运行对应命令。

| 系统 | 安装或升级 | 打开模型控制台 |
| --- | --- | --- |
| Windows（PowerShell） | `.\Install.cmd` | `.\Console.cmd` |
| Linux | `sh install.sh` | `sh console.sh` |
| macOS | `bash Install.command` | `bash Console.command` |

安装器会注册本地插件市场，将五个外发工具的审批模式设为 `prompt`。macOS 请保留安装目录。Windows 和 Linux 会将插件复制到当前用户的本地数据目录。Linux 无图形桌面时，在终端运行控制台并在同一台机器上打开临时回环地址。使用 Git 升级时先运行 `git pull --ff-only`，再执行安装命令。

## 检测与调节模型

1. 点击右上角 **中文 / English** 切换语言。首次使用跟随浏览器语言，选择后在本机保存。
2. 在「模型与角色」选择「管理模型与密钥」，在本机控制台点击「添加模型」。选择供应商或输入 API Base URL，再填 Key。地址应包含所需的版本路径，例如 `http://127.0.0.1:8000/v1`，无需附加 `/chat/completions`。本机免鉴权服务可留空密钥。
3. 控制台自动请求 `GET /models`，列出模型 ID、名称、上下文长度、最大输出和可用的思考档位。检测不发起推理。只显示后端提供的信息，缺项可手动填写模型 ID 和上下文长度。已保存的模型可在「编辑」中重新检测。手动模式下首次添加会分配给全部角色。
   当模型发现临时失败时，可手动填写 ID 并保存未验证的模型。认证被拒时请先修正密钥。另一个窗口修改分配规则时，模型编辑器会保留当前输入并重新应用独立更改。同一个字段存在冲突时，由用户决定是否覆盖。

4. 在模型卡片上调整思考强度和最大并发。选「模型默认」时不发送额外思考参数。未声明档位的兼容服务可能不接受手动指定的强度。接口报告的最大输出、单次输出上限和上下文长度分别显示。插件不会根据字符数精确推算 Token。
5. 在「分配规则」中设置全局并发。全局和单个别名均可设 1–32，同一本机用户的多个会话共享限制。单个模型留空沿用全局上限。批量工具会为超额任务排队。单项工具在没有空位时立即返回忙碌。

## 打开设置

- 在桌面端的插件目录里确认 CoAnyModel 已启用。插件声明了全局侧边栏与对话侧面板两个入口。macOS 可直接运行「在 Codex 中打开.command」。客户端未刷新时，先保存工作并重新启动应用。是否显示固定入口受客户端与工作区控制。
- 应用内可调整模式、角色、分工与上限，预演并查看调用记录。点击「管理模型与密钥」会打开本机浏览器。首次添加时直接显示表单，打开状态显示在按钮下方。密钥只在本机页面输入，返回应用后自动同步。
- 也可运行上表中的控制台命令，或新建本地对话说「打开 CoAnyModel 设置」。独立控制台无需 Hook。为保留已有配置，沿用旧版 ~/.config/codex-model-workers/ 数据目录。
- 入口遵循 [OpenAI Plugin Extensions](https://developers.openai.com/plugins/build/extensions) 及 [Global Entrypoint](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md#global-entrypoint) 规范。侧边栏使用本地 MCP Apps 资源，不需要外部模型或模型密钥。

若侧边栏无法显示，保存工作后完全退出并重开桌面应用，或通过上表命令 直接进入本机控制台。控制台空闲 15 分钟后关闭。终端用户也可以通过 configure.py 配置模型。

卸载时执行 `codex plugin remove coanymodel@coanymodel-local` 和 `codex plugin marketplace remove coanymodel-local`。本机配置和密钥会保留。

## 设置分工

进入「分配规则」选择模式，再为 11 个阶段分别设置跟随模式、固定 Codex 或固定外部模型。选择立即生效，数字输入停顿后自动保存。模型信息有效时自动保存，检测出多个模型时需先选定一个。切换回页面时同步设置，页面可见时每 6 秒检查更新。两个窗口同时修改同一字段时保留先写入的值并提示冲突。

- 手动分配为初始默认。跟随模式的阶段只有本轮明确指定才派发。固定规则在两种模式下都优先。
- 智能节流由 Codex 识别阶段、任务量和授权范围，插件使用规则做本地决策。普通任务默认达到 4000 字符才考虑外派，批量任务可直接外派。短任务、复杂判断默认留给 Codex。没有可用的角色模型时，未固定的自动任务可由 Codex 处理。
- 需求与架构、验证与验收、结论与交付默认固定 Codex。选择外部处理时，涉及本地操作的部分仍由 Codex 执行，外部模型只提供分析或草稿。
- 固定外部阶段缺少可用模型、授权冲突、审批被拒或调用失败时，报告阻塞，不自动换模型。插件按提交的阶段与材料范围校验，不能强制接管绕开插件的原生回答。模型对任务阶段、工作量和敏感性的识别有误判可能。
- 预演只使用元数据。实际外发必须带回模型别名、模型 ID、完整目标地址。插件在发送和追问前重新检查当前规则。角色默认模型用于智能分配。访问范围 restricted 禁止外发，staged 只适用于放行文件与简短指令，shareable 适用于已获准发送的文本。收件目录按别名隔离，模型换供应商时不要复用含旧材料的目录。
- 全局默认最多并行 4 项。每日上限留空时不限次数，填写正整数可启用跨会话的本机每日上限，填 0 暂停。旧配置已保存的限额可清空。取消、失败、超时及追问都可能计入。次数上限不能代替供应商账单上限。

## 授权与自动触发

1. 在 Codex 的 Hooks 设置中检查并信任 CoAnyModel 的 UserPromptSubmit 和 PostToolUse。前者提示自动分工，后者在执行命令、修改文件或调用指定工具后检查额度。未启用时仍可直接指定插件。无模型或手动模式无固定外部规则时不追加提示。
2. 在当前对话权限中选择「帮我批准」。安装脚本只为此插件的 worker_batch、worker_spawn、worker_analyze、worker_followup、coanymodel_direct 配置 prompt，审批人由当前 Codex 会话决定。没有打开交互审批的会话无法触发自动审查。工具审批针对外发动作，不会为模型答案背书。主代理仍需复核结果。
3. 用 ChatGPT 账号登录时，符合条件的自动安全审查不占套餐额度。任务拆分、工具上下文、结果处理和验证仍会产生用量。第三方模型独立计费。参见 [自动审查](https://learn.chatgpt.com/docs/sandboxing/auto-review)、[用量说明](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan) 和 [Hook 信任机制](https://learn.chatgpt.com/docs/hooks)。

## 节流与额度接续

智能节流先按元数据分工。大文件请放在对应模型的收件目录中，指明文件名并授权外发。插件会在发送时的文件快照中匹配模型用反引号标注的原文片段，返回第一个命中的行号。命中仅代表文字相符。Codex 应只核对疑点，避免等待期间重做分析。默认优先为自动分配的常规任务降低思考强度，可在「节流与限制」关闭。明确指定外发、复杂任务和不支持低强度的模型保留原设置。自动分工仅在模型已启用较高强度、且支持 low 时降档。预演会展示预计超时和思考强度。该参数不能保证服务端的实际生成时间。

### 并行处理与超时

先用一次 `worker_route` 预演。对相互独立且允许外发的任务，用一次 `worker_batch` 提交最多 16 项，每项携带原步骤、任务和预演返回的完整收件地址。审批覆盖本次提交的全部任务。插件在本机冻结输入，派发前重新核对目标、规则、密钥和每日上限。任何一项在预检时被拒都会取消本次提交。已进入队列后各项独立结算，结果按提交顺序返回。

| 等待阶段 | 默认设置 |
|---|---|
| 等并发空位 | 批量任务 120 秒，可用 queue_seconds 指定 1–600 秒。排队超时或排队中取消不会外发，也不计调用 |
| 建立连接 | 最多 15 秒，计入单次请求总预算 |
| 智能节流自动请求 | 按实际消息总字符数计算，少于 16000 为 180 秒，16000–47999 为 300 秒，48000 起为 420 秒 |
| 首次工具返回 | 单项分析、批量工具默认最多等待 30 秒。批量可通过 seconds 调为 0–175 秒，0 立即返回 ID |
| 合并等待 | 仅把 queued 和 running 的 ID 交给 worker_wait，设置 wait_all=true、seconds=175。等待结束仍未完成可用同一 ID 继续等待 |

在本机模型编辑器填写「请求超时（秒）」即可覆盖自动预算，范围为 1–600 秒。清空后恢复默认。显式请求、复杂任务与直连默认 120 秒。工具等待结束不会取消推理。请求本身超时后停止本地连接，远端可能继续处理或计费，插件不会自动重发。并行程度还受上游服务限制。使用完结果后调用 worker_close 释放会话。

更新后，已加载的进程可能保留旧版工具。0.3.7 起，检测到版本目录已移除或脚本被替换时，停止新的外发并提示重新加载。首次从更早版本升级后，建议保存工作、完全退出并重启 Codex，核对两个 Hook 的信任状态。

## 任务流程保护

在「分配规则 → 任务流程保护」调整两个独立的**剩余百分比**，修改后自动保存。默认 5 小时剩余 ≤5% 或周额度剩余 ≤2% 时触发。0 表示仅在耗尽时触发，100 表示始终触发该窗口。通过「保护模式」关闭自动接管。插件通过 [Codex App Server](https://learn.chatgpt.com/docs/app-server) 读取账号实际提供的窗口。启用保护后请求间最多复用 30 秒的缓存，已知窗口可保留至其重置时间。未报告的窗口无法触发保护。

提前规划独立使用**已用百分比**，默认 90%，0 表示关闭提前规划。在智能节流模式下，提前预警会提醒 Codex 把简短任务目标、计划、验收标准和进度保存在用户主目录的 `.config/codex-model-workers/.handoffs/`，按项目和会话隔离。若想提前准备，请将预警值设在接管之前。

外部调用暂停、每日上限用尽、缺少可用密钥、没有并发空位或无法暂存输入时，不拦截本轮提问。预检只检查本机状态，无法保证服务商在线或密钥仍有效。

触发保护后，[UserPromptSubmit](https://learn.chatgpt.com/docs/hooks) 拦截新的原生提问，尝试打开面板。当前工具调用或已经开始的推理不会因此撤销。保护期间新提交的文本在 `.config/codex-model-workers/.drafts/` 中临时保存为本机用户私有的明文草稿。有效期 10 分钟，过期文件在下次检查草稿时清理。未选择发送前不会外发。

1. 在「保护对话」核对接收模型和提示中的草稿编号，点击「载入草稿」。若有同会话计划，可检查、修改并勾选附上。
2. 点击「发送给外部模型」，后续直接使用面板输入框。插件将本页对话发给所选接口，回答显示在面板。它不会把其他聊天、附件、工作区文件自动发给模型。面板关闭或刷新后不保留对话历史。
3. 主机可能要求确认外发工具。保护对话仍遵循每日上限、暂停和并发设置。若面板无法打开，可使用独立本机控制台中的同一入口。额度恢复后，新的原生提问恢复正常路由。

面板提供外部模型对话，不自动执行模型返回的命令。需要读文件、应用补丁或执行测试时，可手动启动接续终端。

| 系统 | 接续命令 |
| --- | --- |
| macOS | `bash Continue.command` |
| Linux | `sh continue.sh` |
| Windows | `.\Continue.cmd` |

无已保存计划时执行 `python3 plugins/coanymodel/scripts/resume_external.py --project 项目目录`，Windows 可用 `py -3`。检查目标模型和计划后确认，按回车继续或输入新要求。可用 `/clear` 清理当前对话、`/status` 查看额度、`/quit` 退出。恢复额度后重新打开 Codex，按需提供已核实的进度。不会自动改动主模型或同步外部聊天记录。

接续终端使用独立的 Chat Completions 会话。由所选模型处理规划、代码、审查和验收建议，继续遵守本机每日上限与并发设置。它没有 Codex 原生工具和沙箱。读取项目文件、应用 Git 补丁、执行命令及回传结果前分别由终端用户确认。只批准理解且信任的命令。接续依赖可用的外部模型和网络，无法保证硬限额之后原聊天继续响应。

## 使用

- 单项分析可说「用 CoAnyModel 的 ds 找出下面函数的三个边界条件，只返回失败输入和预期行为」。
- 并行可说「用 CoAnyModel 分别让 reviewer 看逻辑、tester 列出最小回归测试。仅发送下面的代码片段，每份最多 400 字。由 Codex 本地验证」。
- 大文件先在本机准备脱敏文本。例如使用 `mkdir -p ~/.config/codex-model-workers/inbox/local1`，将 build.log 放入其中。输入「用 CoAnyModel 的 local1 直接分析已放行的 build.log，使用 inputs，不要把全文读入主会话。只回传最早三个错误的行号、短引文和判断」。请核实该别名当前对应的模型和域名，尤其在重新分配角色或更换供应商之后。
- 插件只按文件名读取所选别名收件目录中的指定 UTF-8 文件。限 txt、log、md、diff、patch、csv、tsv，最多 8 个，不接受子目录、符号链接、硬链接。单文件不超过 480000 字节。提示词、材料的 JSON 编码和历史合计上限 120000 字符。模型的实际上下文限制可能更小。文件内容会发送至选定供应商。没有自动脱敏。移出收件目录即可停止后续读取，已发出的材料无法靠移除文件撤回。
- 不希望将未发表结果、原始实验记录或个人信息交给云服务时，保留在本机或只用你已核实的本机模型。外部输出视作建议，核对原始证据后再采用。

## 配置

配置位于用户主目录的 `.config/codex-model-workers/models.json`，密钥单独存放在同目录的 `keys/` 下。Windows 使用当前用户的 DPAPI 加密新密钥，并限制文件访问权限。旧版 Windows 明文密钥请重新输入以加密保存。macOS 和 Linux 下使用权限为 0600 的明文文件。可手动改用 key_env 指定环境变量名，移除 key_file 并确保启动 MCP 服务时继承了该变量。不要在配置中直接填密钥。模型别名和 URL 必须在本机配置，工具参数不接受任意 API 地址。

```json
{
  "models": {
    "local1": {"base_url":"http://127.0.0.1:8000/v1","model":"your-served-name"},
    "ds": {"base_url":"https://api.deepseek.com","model":"your-model-id","key_file":"ds","timeout":120,"max_tokens":2048}
  },
  "routes":{"analyst":"local1","reviewer":"ds","coder":"ds","tester":"local1"}
}
```

示例中的 model 请替换为服务实际 ID。固定规则优先于本次指定的 alias。每次只发给一个目标，失败时不自动重试或切换供应商。远程地址必须为 HTTPS，回环地址可使用 HTTP。仅支持 Bearer 鉴权或本机免密，无系统代理转发，不跟随重定向。默认用 max_tokens，需要时将 token_field 设为 max_completion_tokens。请求超时可按模型设置，详见「并行处理与超时」。配置变化在下次调用读取。

## 10 个任务工具和 4 个界面工具

| 工具 | 行为 |
|---|---|
| dashboard | 打开 CoAnyModel 分工界面 |
| coanymodel_preview | 本地预演分工 |
| coanymodel_save | 保存规则、角色和限额 |
| coanymodel_setup | 打开独立本机设置页 |
| worker_route | 批量预演 1 至 16 个阶段，只传元数据 |
| worker_handoff | 在本机保存预警会话的任务计划、进度和验收标准 |
| worker_usage | 查看最近 1 至 30 天的调用统计 |
| worker_models | 离线列出别名、目标主机、角色和密钥配置情况，不验证额度 |
| worker_analyze | 单项分析，等至多 30 秒。仍在运行时返回 ID |
| worker_batch | 并行派发独立任务，返回排队时间、请求预算和结果 |
| worker_spawn | 异步派发，遵循全局和模型并发上限 |
| worker_wait | 等待任一 ID 或翻页。wait_all=true 可等待全部。seconds 默认 120，最大 175。默认每项返回 1600 字符，offset 使用上页 next_offset，翻页不重复推理 |
| worker_followup | 沿用同一模型和对话，重新提交历史，会再次计费 |
| worker_list | 列出当前进程的任务 ID 和状态 |
| worker_cancel | 停止本地请求，远端可能继续处理或收费 |
| worker_close | 丢弃本进程里的已结束任务和历史 |

最多保留 32 个会话，每个只保留最新结果供分页，单份最多 60000 字符。truncated 表示上游长度限制或本地截断，next_offset 只表示是否还有已保留的下一页。任务保存在 MCP 进程内存中，重启后消失。Codex 和外部供应商仍可能按各自设置保存请求或结果。本机 activity.sqlite3 仅保留最近 100 次外部调用的明细，包括会话 ID、来源、模型别名、阶段、时间、状态、错误类别、字符数和供应商报告的 Token 数。打开「调用记录」可查看本机会话标题和短 ID，点击可展开完整 ID。标题取自本地会话索引，不写入调用库。旧记录或客户端没有提供 ID 时显示「未记录会话」。面板与接续终端优先关联原会话，否则生成独立 ID。任务原文、回答和密钥均不写入调用库。为保持每日上限和统计准确，超出 100 条的部分只按日期、别名和阶段汇总，保留 30 天。升级后请完全退出并重启 Codex，使旧会话加载新版插件。usage 是供应商报告的单次调用量，无法据此计算 Codex 节省百分比。

## 验证与参考

三平台测试覆盖安装、密钥保护、并行调用、追问、限额与自动保存。测试使用临时用户目录和回环模拟服务。带 `--codex` 的测试还会启动 Codex App Server。Windows 可以将命令中的 `python3` 换为 `py -3`。

```sh
python3 -B tests/test_economy.py
python3 -B tests/test_platform.py
python3 -B tests/test_workers.py
python3 -B tests/test_workers.py --codex
```

参考 [OpenAI 插件打包规范](https://developers.openai.com/plugins/build/plugins)、[本地 stdio 服务](https://developers.openai.com/plugins/deploy/desktop-only)、[子代理配置](https://learn.chatgpt.com/docs/agent-configuration/subagents) 和 [Chat Completions 接口](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create/)。本插件使用官方保留的兼容目录 .codex-plugin/plugin.json、.mcp.json 与 skills/，通过 .agents/plugins/marketplace.json 在本机分发，未提交公共目录。

派发、等待和追问的设计受 [DSH Subagent Bridge](https://github.com/limbo1996/dsh-subagent-bridge) 启发。实现独立编写，无 DSH 或第三方 Python 包依赖。其他项目对照和适用场景见 [分工建议](ROUTING.md)。


## 许可证

本项目按 [MITNC-1.0](LICENSE) 公开源码，采用 [the-shop/mitnc](https://github.com/the-shop/mitnc) 的许可证模板。许可证包含针对 Anthropic 的限制。SPDX 自定义标识为 `LicenseRef-MITNC-1.0`。
