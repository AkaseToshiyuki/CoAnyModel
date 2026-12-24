# CoAnyModel 0.3.10

**English** · [简体中文](README.zh-CN.md)　|　[MITNC-1.0](LICENSE)

CoAnyModel is a Codex plugin for Windows, Linux and macOS for delegating text tasks to OpenAI-compatible Chat Completions APIs. Assign a model to a workflow stage or use local rules to route large staged inputs. Codex keeps control of files, commands, verification and delivery. The plugin uses MCP tools and works independently of DSH.

![CoAnyModel routing dashboard with a simulated model](docs/en.png)

## New installation defaults

Economy starts with adaptive effort, a 4,000-character threshold, four concurrent requests and no daily cap. The 32,768-token output budget may include reasoning tokens.

The editor and setup script recognize `DeepSeek-V4.1-Flash-1214`, `DeepSeek-1214`, `DeepSeek1214` and the gateway ID `DeepSeek-Flash`. New connections use a High ceiling, four concurrent requests and automatic timeouts. Economy selects Low, Medium or High within the levels supported by the endpoint. If no context length is reported, the preset suggests 481,280 from the tested deployment. Adjust it to your server’s capacity. Upgrades preserve saved modes and model settings.

## Named external subagents

Enable the UserPromptSubmit hook and configure a model alias. For an alias called `deepseek`, try this prompt.

> Launch 3 DeepSeek subagents. Give each one of the three approved public inputs. Send only its own assignment and summarize the results in the parent thread.

The hook asks the host to create up to three native Codex children. Each child makes one approved call to the selected external model and reports its result or failure. Inspect assignments, calls and replies in the host’s subagent view when available. The host controls labels and rendering. For more work, specify the child and authorize the new input. One-shot external calls do not keep remote conversation history.

[Native agents inherit the parent provider](https://developers.openai.com/codex/subagents/). Each child consumes Codex tokens. On hosts without native agents, `worker_batch` can submit parallel tasks as one tool operation. Economy uses direct tools by default. Use a configured alias or exact model ID and request 1–16 agents. Host limits, stage rules, approvals, concurrency and daily limits still apply.

## Call history

Usage shows the last 100 external calls, newest first. Expand a local title or short ID to see the full session ID. Older calls and hosts without an ID show “Session unavailable”. Protected chats and terminal continuations use the originating session when available or a separate ID. Titles are resolved from the local session index. The database stores call metadata and error categories without prompts, answers, keys or titles. Older details are replaced with 30-day aggregates by date, alias and stage to preserve daily limits and totals. Restart Codex after upgrading to reload the plugin in existing chats.

## Install

Install the Codex CLI and Python 3.9+ and use a Codex client with local plugin support. [Download the ZIP](https://github.com/AkaseToshiyuki/CoAnyModel/archive/refs/heads/main.zip) or clone the repository. Run the commands from the extracted folder.

| System | Install or update | Open the model editor |
| --- | --- | --- |
| Windows (PowerShell) | `.\Install.cmd` | `.\Console.cmd` |
| Linux | `sh install.sh` | `sh console.sh` |
| macOS | `bash Install.command` | `bash Console.command` |

Keep the macOS folder in place. Windows and Linux stage the plugin in the user's local data directory. The installer registers the local marketplace and sets approval mode to `prompt` for five outbound tools. On headless Linux, run the editor in a terminal and open the temporary loopback URL on the same host.

Open **CoAnyModel** in the Codex sidebar. If the panel does not load, save your work and fully quit and reopen the desktop app. The language button in the top right switches between English and Chinese. Both views remember your choice locally.

## Connect a model

1. Choose **Models & roles → Manage models & keys**. The first model form opens automatically in your browser. For additional models, choose **Add model**. Check the status under the button in Codex.
2. Choose DeepSeek, Qwen, Kimi, OpenRouter, local vLLM or a custom base URL. Include the version path when needed, for example `http://127.0.0.1:8000/v1`. Enter the API key. Unauthenticated loopback endpoints can leave it blank.
3. The editor requests `GET /models` from that base URL. Select a model or enter its ID manually. It reads the name, context window, output limit and reasoning levels when available. You can fill in missing context lengths or refresh existing entries with **Edit → Detect again**. Discovery sends no inference request.
4. Choose a model when multiple results are returned. Valid edits save automatically. Return to the sidebar to assign roles. The first model is assigned to all four roles. Mode, stage rules and approval determine whether a request is sent.

**Reasoning effort** uses the provider setting unless a preset or user choice applies. Manual choices use `reasoning_effort` on compatible servers, the [DeepSeek thinking controls](https://api-docs.deepseek.com/guides/thinking_mode/) or [OpenRouter reasoning](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens). For endpoints that omit capability data, check support before setting a level. A provider can reject or ignore unsupported values.

**Concurrency** is shared across local sessions for the same OS user. Set a global limit from 1 to 32 on the Routing tab, then optionally set a second limit per alias. The default is four total. Excess batch items wait for capacity. Single requests report busy immediately. Leave the daily cap empty for unlimited calls (the default). Set a positive number to enforce a cap. Clear an existing cap to remove it. Zero pauses inference. The editor distinguishes provider output capacity from the per-request output cap, which defaults to 32,768 tokens or less when the provider declares a smaller output or context limit.

The sidebar syncs settings on focus and checks for changes every six seconds while visible. If two windows update the same field concurrently, the first write wins and the other window shows a conflict.

## Use it in Codex

- **Disable plugin** in the header disables the local plugin in Codex, blocks new model requests, and stops routing and quota hooks. Already submitted requests may continue. Restart Codex to unload the tools, skill, hooks and sidebar. To restore access, run `Console.command`, `Console.cmd` or `sh console.sh` from the package, choose another mode and restart Codex.
- **Manual** keeps unassigned tasks in Codex unless you explicitly delegate. Fixed assignments still apply.
- **Maximum savings** has independent stage rules. By default Codex plans, assigns tasks and maintains conversation context. The other ten stages favor configured external roles, including short tasks, complex analysis, verification advice and final drafts. Review these rules when switching. Data restrictions and outbound approvals still apply. Only local tools can edit files and run commands.
- **Economy** uses local keywords, metadata and a bounded index of repeated lines. It never calls a model to classify the request. Without explicit assignments it skips exact lookups, small changes, inline inputs and uncertain tasks. The same threshold applies to batches.
- **Intensive** defaults to both models working independently on the same authorized task across all 11 stages. Parallel jobs return immediately so Codex can continue, compare findings and synthesize one answer. Local actions run once. This uses more tokens. Separate rules let you choose a partner or keep individual stages in Codex. If a partner is unavailable, Codex continues locally and reports the gap.
- Review and trust the plugin’s optional **UserPromptSubmit** and **PostToolUse** hooks in Codex to provide routing hints automatically. You can also ask for CoAnyModel directly. This plugin cannot enforce routing outside its own tools or replace native Codex subagents.

Try a local preview first.

> Use CoAnyModel to preview log analysis and verification for 12,000 shareable characters. Do not run inference.

For a real request, replace `local1` with your alias. Your provider may charge for inference.

> Ask CoAnyModel’s local1 to propose three edge cases for this public function. Return only inputs and expected outputs. I will supply the function below.

## Economy and quota handoff

- **Automatic local statistics in chat**. Try `Count distinct values in the order_id column of orders.tsv` or `Count JUnit tests in suite.xml`. In Economy without external pins the hook can read one explicitly named flat UTF-8 file of up to 480,000 bytes in the current working directory. Quote the field name or identify one column. Quote a literal for log matches. The statistics contain only fixed labels and numeric values. Native chat still consumes usage.
- **Exact log lookup**. In the analyst’s configured inbox, try `In events.log find the only matching line with state=timeout, return seq, node, status.` The hook returns only requested numeric fields, HTTP status codes or node names like zone-8. Duplicate matches, repeated fields and unsupported values require a local check.
- **Adaptive effort** uses local rules on short instructions. Summaries prefer Low, cross-file analysis and root cause diagnosis prefer Medium, and race conditions, deadlocks and deep reviews prefer High. The model setting caps the level. Provider defaults, manually disabled reasoning, explicit assignments and Intensive mode retain their settings. Automatic selection never disables reasoning. By stage lowers only summaries, logs, research and writing. Use model setting keeps the selected level.
- **Prefix reuse** places staged data in its original order before the variable instruction. Requests with the same model, effort and role may benefit from the provider’s prefix cache. The plugin returns compact evidence from the submitted snapshot, including matching record IDs.
- **Failure handling** avoids automatic retries. Timeouts, network errors and HTTP 408, 429 or 5xx pause automatic Economy dispatch for that alias for 45, 90 or 180 seconds based on the last consecutive failures in three minutes. Success clears the pause. A failed job may include partial line ranges for a targeted local check. Explicit assignments and pins still follow their existing rules.
- Tables accept up to 50,000 data rows. Blank lines are skipped. Empty strings and JSON nulls are excluded from calculations. Distinct counts use text. Decimals support up to 18 integer and 12 fractional digits. Means round to 10 decimal places. P50, P95 and P99 use nearest rank. JUnit counts testcase elements, and literal matches are non-overlapping. Check grouped and filtered requests separately.
- For **standalone tasks**, select Standalone task in Protected chat. Confirm the model, choose shareable files and click Send to model. Only the current task and selected files are sent, without previous messages or drafts. Encoded task and files must fit 119,700 characters. Provider charges may apply. This is a direct user action independent of automatic stage routing.
- Manual pins, Maximum savings and Intensive now support local preplanning for named inbox tasks. Batch remaining route checks together. Intensive retains independent work on both sides. Exact duplicate automatic one-shot reports outside parallel mode reject the whole batch before dispatch. Waiting for up to two one-shot jobs returns 3,200 characters per job by default.

The Economy hook looks for reviews, diagnostics, evidence extraction, summaries, synthesis and test design. Name files in the assigned role’s inbox with a short request such as “Review changes.diff for concurrency issues”. The initial size check uses metadata, with a conservative lower bound of one character per four UTF-8 bytes and a combined ceiling of 115,000 bytes. Dispatch rechecks the task and character count from the snapshot. Preview uses the supplied metadata alone. Exact lookups stay local. Some requests receive only a list of candidate line numbers. Quota warnings and fixed assignments operate separately. Cache behavior, approvals, waits and verification can affect usage. Per-turn savings cannot be guaranteed.

When the working directory is the configured inbox and the request names one file (4,096–115,000 bytes), Economy can scan it locally for repeated patterns. It groups similar log lines, prose and repeated patch sections. A small index of outliers and representative line numbers helps Codex inspect the file in one local read. This index contains no source text, is never saved and is only a sample. A targeted review asking how or whether a specific behaviour occurs stays local. A full review bypasses sampling. No external request or approval is needed for the index.

For eligible work the prompt hook plans locally and provides the configured recipient. An authorized one-shot task can go straight to `worker_analyze` with normal approval. The server rejects a changed recipient and checks permissions, limits and actual file lengths again. The hook itself never calls a model. In Economy without external pins, the hook supplies the tool binding, arguments and wait guidance together. Compatible hosts can skip separate tool discovery and skill reads. Waiting longer for the tool does not change the API timeout. Large reviews request evidence for both trigger and effect. Repeated quotes remain marked ambiguous, with up to three candidate sites in one file. Check outstanding gaps together.

Route large files by inbox filename before loading them into Codex. The worker can return the first matching line for short backtick quotes in the submitted snapshot. Check disputed details and tests independently. Exact text matches do not establish a conclusion. The preview uses metadata only. The actual task determines adaptive effort at dispatch. Requested effort and provider-reported reasoning tokens are shown in usage. Reasoning tokens are included in the completion total.

### Parallel work and timeouts

If the hook has not supplied exact recipients, plan with `worker_route`. Submit up to 16 independent, authorized tasks through one `worker_batch` call. Keep each exact recipient and step. Approval covers the submitted batch. The plugin snapshots the material and rechecks routing, credentials, recipient and daily limits at dispatch. Preflight failure rejects the entire batch. Once admitted, items can finish independently. Results follow input order.

- Queued items wait up to 120 seconds for capacity. Set `queue_seconds` from 1 to 600. Cancellation or expiry before dispatch consumes no call.
- Automatic Intensive, Maximum savings and routine Economy requests use 180 seconds for fewer than 16,000 message characters, 300 seconds from 16,000 and 420 seconds from 48,000. Other requests default to 120 seconds. Connection setup uses up to 15 seconds of this budget. Override the request budget per model in the editor (1–600 seconds). Clear it to restore automatic selection.
- `worker_analyze` and `worker_batch` support `one_shot=true` for standalone reports. Parallel jobs return immediately. Other one-shot calls wait up to 540 seconds and return when complete. Reusable jobs default to 30 seconds. Override either with `seconds` from 0 to 540. Pass only pending IDs to `worker_wait` with `wait_all=true` and `seconds=175`. Continue with the same IDs while pending. An expired wait leaves work running. A request timeout closes the local connection but the provider may continue processing. There are no automatic retries. One-shot calls discard input history and free the slot after full delivery. Up to 32 paged results stay in the process cache. Only reusable jobs require `worker_close`.

After upgrading from older versions, fully restart Codex to load the new tools and check hook trust. From 0.3.7, processes detecting changed plugin files stop new dispatches and request a restart. The editor merges independent model changes, asks about conflicts and permits manual entry after temporary discovery failures. Authentication failures still require a corrected key.

## Task flow protection

Under **Routing → Task flow protection**, independently set the remaining 5-hour and weekly percentages. Defaults are 5% and 2%. Either threshold is inclusive. Zero triggers at exhaustion, and 100 triggers whenever that window is reported. Turn off protection to disable interception. Hooks use the [Codex App Server](https://learn.chatgpt.com/docs/app-server) with a 30-second cache while protection is enabled. Each window expires on reset or 120 seconds after its last successful reading, even during a partial refresh. A window never reported cannot trigger protection.

The separate planning warning defaults to 90% used. It asks Codex to save the goal, plan, progress and acceptance criteria in per-project, per-session private plain-text files under `~/.config/codex-model-workers/.handoffs/`. Set this warning to zero to disable planning.

When active, [UserPromptSubmit](https://learn.chatgpt.com/docs/hooks) blocks a new native prompt and requests the protected chat panel. It cannot undo inference in progress. New text is a private plain-text draft under `~/.config/codex-model-workers/.drafts/`, valid for ten minutes. Expired files are removed when drafts are next checked.

When local checks find no usable credentials, a paused or exhausted daily limit, no available slot or a draft write failure, the prompt stays in Codex. These checks do not contact the provider.

In **Protected chat**, check the recipient and draft ID, load the draft, optionally review and attach the matching plan, then send. Further messages go directly to the external provider with the current panel history. Replies appear in the panel. It sends no other chats or workspace attachments. Refreshing clears panel history. Normal native routing resumes when the threshold clears. If the sidebar is unavailable, use the same tab in the standalone local editor. For local file operations, use the separate terminal.

To start the terminal, run `bash Continue.command` on macOS, `sh continue.sh` on Linux or `.\Continue.cmd` on Windows. If the quota expired before a plan was saved, use `python3 plugins/coanymodel/scripts/resume_external.py --project PATH`. Review the destination and plan before sharing. Press Enter to continue, or enter a task. Use `/clear` to reset chat history, `/status` to inspect quota and `/quit` to leave.

The standalone Chat Completions session uses the selected provider for planning, coding, review and acceptance checks. It respects the local daily cap and concurrency limits. It has no native Codex sandbox or automatic reviewer. Inspect each file read, patch, unsandboxed command and result before approving it. Only run commands you understand. Availability depends on your provider. After reset, return to Codex manually. The plugin does not change your primary model or transfer chat history.

## Data and limits

Keys are stored under `~/.config/codex-model-workers/keys/` in your home directory. Windows protects new keys with per-user DPAPI and file permissions. Re-enter legacy Windows keys to encrypt them. macOS and Linux use owner-only plain text files (0600). The local editor binds to loopback and closes after 15 idle minutes. Use HTTPS for remote services. Do not paste keys into chat. Only send materials you may share with the selected provider.

For long inputs, stage UTF-8 text files in `~/.config/codex-model-workers/inbox/<alias>/` and ask Codex to send named files via `inputs`. The plugin supports up to eight files, 480,000 bytes each, within a total 120,000-character conversation limit. The provider's token window also applies. The plugin does not tokenize or automatically split requests.

Usage records contain local call metadata and reported token counts. External token totals cannot measure Codex quota savings. Review external suggestions and verify changes locally.

## Update, test and remove

For a Git checkout, run `git pull --ff-only` and rerun the installer for your system. Reopen the client to pick up the new MCP service.

The test suites use a mock loopback provider and temporary home directories. The last also exercises the Codex app server.

```sh
python3 -B tests/test_economy.py
python3 -B tests/test_platform.py
python3 -B tests/test_workers.py
python3 -B tests/test_workers.py --codex
```

To uninstall, run `codex plugin remove coanymodel@coanymodel-local` and `codex plugin marketplace remove coanymodel-local`. Local settings and keys remain in the configuration directory.

## Credits and license

The dispatch, wait and follow-up workflow was inspired by [DSH Subagent Bridge](https://github.com/limbo1996/dsh-subagent-bridge). The runtime uses the Python standard library.

Source available under [MITNC-1.0](LICENSE), based on [the-shop/mitnc](https://github.com/the-shop/mitnc). This license includes restrictions concerning Anthropic. Its custom SPDX identifier is `LicenseRef-MITNC-1.0`.
