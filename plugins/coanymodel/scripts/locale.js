// Keep field values and selections in place when switching the interface language.
const en={
'DeepSeek 1214 预设':'DeepSeek 1214 preset',
'独立任务':'Standalone task','只发本次任务与所选文件，不带对话历史。':'Send only this task and the selected files, without chat history.',
'选择文件（最多 8 个 UTF-8 文本文件）':'Select up to 8 UTF-8 text files','清空文件':'Clear files',
'请选择最多 8 个不同的 UTF-8 文本文件，合计不超过 480 KB。':'Select up to 8 distinct UTF-8 text files, 480 KB total.',
'任务和文件内容过长，请缩小范围。':'Shorten the task or use smaller files.',
'接收模型已变更，请重新选择文件。':'Recipient changed. Select the files again.',
'请点击发送按钮确认文件。':'Click Send to confirm the files.',

'更高强度':'Intensive','关闭插件':'Disable plugin','已关闭':'Disabled','退出本地控制台':'Exit local console',
'Codex 与后端并行处理':'Codex and an external model work in parallel',
'默认每个阶段都独立完成两份分析，由 Codex 对照汇总。此模式会增加用量。':'Both models work independently at each stage. Codex compares the results and synthesizes the answer. This uses more tokens.',
'Codex 与后端独立处理，最后由 Codex 汇总':'Both models work independently. Codex combines their findings.',
'Codex + 默认角色':'Codex + default','仅 Codex':'Codex only','精确筛查':'Exact lookup',
'精确筛查，优先本地处理':'Use a local filter for exact matches',
'仅分流已暂存的大型分析任务':'Only large analysis tasks with staged inputs qualify',
'仅分流大文件分析，精确筛查留在本地':'Analyze large files externally. Keep exact lookups local.',
'仅考虑专用收件目录中的文件，批量任务也需达到阈值。':'Only inbox files qualify. The threshold also applies to batches.',
'输入量达到节流阈值':'Input meets the economy threshold',
'最大节约':'Maximum savings','停用 Codex 插件和外部调用':'Disable the plugin and external calls',
'Codex 规划分配，后端执行与起草':'Codex plans and assigns. External models do the work.',
'已关闭时请用独立控制台重新启用插件。切换后请重启 Codex。':'Use the standalone console to re-enable the plugin. Restart Codex after switching.',
'独立分配规则，短任务和复杂任务均可外派。':'Separate rules apply. Short and complex tasks can be delegated.',
'最大节约，优先外部处理':'Maximum savings favors external processing',
'CoAnyModel 已关闭':'CoAnyModel is off',
'插件已关闭。请从独立控制台重新启用并重启 Codex。':'Plugin disabled. Re-enable it in the standalone console and restart Codex.',
'无法同步 Codex 插件开关，请在插件设置中检查。':'Could not sync the switch. Check your Codex plugin settings.',
'关闭后 Codex 无法使用本插件。可通过独立控制台重新启用，切换后请重启 Codex。':'Codex will lose access to this plugin. Re-enable it in the standalone console. Restart Codex after switching.',
'预计超时上限':'Estimated timeout',
'CoAnyModel 已更新，请重启 Codex。':'CoAnyModel updated. Restart Codex.',
'普通任务达到阈值时考虑外派，批量任务不限长度。':'The threshold applies to standard tasks. Batches may be shorter.',
'派单时自动选择':'Selected at dispatch','后端暂不可用，本轮在本地处理':'Provider temporarily unavailable. Keeping this task local.','按阶段选择':'By stage','请求档位':'Requested effort','其中推理':'Reasoning',
'智能节流默认按任务选档。摘要优先低档，跨文件分析和归因优先中档，竞态与深度审查优先高档。以模型设置为上限。':'Economy adapts to the task. Summaries prefer low, cross-file analysis and diagnosis prefer medium, race conditions and deep reviews prefer high. The model setting caps the effort.',
'请求超时（秒）':'Request timeout (seconds)','自动':'Automatic',
'留空时自动分工按输入长度等待 180、300 或 420 秒。':'Leave blank for 180, 300 or 420 seconds based on input size for automatic tasks.',
'外部调用已暂停':'External calls paused','已达到每日上限':'Daily limit reached',
'没有可用的模型或密钥':'No model with usable credentials','本轮保留在 Codex':'This turn stays in Codex',
'此模型已在另一窗口修改。使用本窗口的设置覆盖吗？':'This model changed in another window. Replace its settings with this edit?',
'模型已移除或地址已改变，请重新打开。':'Model removed or endpoint changed. Reopen the editor.',
'已保留本次输入，请确认冲突后重试。':'Your edits are retained. Resolve the conflict and try again.',
'模型列表不可用，已手动保存，尚未验证。':'Saved manually. Model discovery is unavailable, so the model is unverified.',
'任务流程保护':'Task flow protection','保护模式':'Protection mode','自动接管':'Automatic handoff',
'5 小时剩余 ≤ %':'5h remaining ≤ %','周额度剩余 ≤ %':'Weekly remaining ≤ %','剩余':'Remaining',
'提前规划已用阈值（%，0 关闭）':'Plan ahead at % used (0 disables)','触发保护时':'On activation',
'打开保护对话':'Open protected chat','只提示':'Notify only','保护对话':'Protected chat',
'任一窗口达到阈值时拦截新提问，暂存本机草稿。确认后由外部模型直接回答。':'At either threshold, new prompts are held as local drafts. Review and send them to the selected model.',
'新建对话':'New chat','保护中 · 外部模型':'Protection active · External model','外部模型直连':'Direct model chat',
'接收模型':'Recipient','消息和本页对话历史将发给所选模型。不会自动上传其他聊天、工作区文件或附件。':'Your message and this panel conversation go to the selected model. Other chats, workspace files and attachments stay local.',
'本机草稿（10 分钟有效）':'Local drafts (10 minutes)','载入草稿':'Load draft','附上以下计划和验收标准':'Include this plan and acceptance criteria',
'输入任务，按 Ctrl / ⌘ + Enter 发送':'Enter a task. Press Ctrl / ⌘ + Enter to send.','发送给外部模型':'Send to model',
'清空当前面板对话并载入草稿？':'Clear the panel conversation and load this draft?',
'切换模型将清空当前对话，继续吗？':'Switch models and clear the conversation?',
'模型已变更，请新建对话':'Model changed. Start a new chat.','等待外部模型…':'Waiting for model…',
'你':'You','已完成':'Completed','请手动移除草稿':'Please remove the draft manually.',
'保存接续计划后':'After saving the handoff','打开接续终端':'Open terminal','仅保存计划':'Save only',
'额度接续':'Quota handoff','已用额度预警（%，0 关闭）':'Usage warning (%, 0 disables)',
'暂无额度数据':'Usage unavailable','预警已关闭':'Warning disabled',
'自动分工的思考强度':'Automatic routing effort','智能选择（常规任务优先低档）':'Adaptive (prefer low for routine work)','按模型设置':'Use model setting',
'任一窗口达到阈值时，提醒 Codex 保存计划与验收标准。运行 Continue 启动外部接续。':'When either window reaches the threshold, Codex is asked to save a plan and acceptance criteria. Run Continue to resume externally.',
'不限次数':'Unlimited',
'自动保存':'Autosave','已自动保存':'Saved','正在保存…':'Saving…','请检查设置':'Check settings',
'未保存，请检查设置':'Unsaved. Check settings.','已同步':'Synced','同步失败':'Sync failed',
'设置冲突，已加载最新值':'Conflict. Latest settings loaded.','请选择模型':'Choose a model',
'放弃未保存的输入？':'Discard unsaved input?','关闭窗口':'Close',
'CoAnyModel · 分工控制台':'CoAnyModel · Dashboard','关闭服务':'Stop server','刷新':'Refresh',
'任务分工':'Task routing','保存设置':'Save settings','分配规则':'Routing','模型与角色':'Models & roles','调用记录':'Usage',
'工作模式':'Mode','手动规定':'Manual','未指定的任务留给 Codex':'Keep unassigned tasks in Codex',
'智能节流':'Economy','优先外派长文本和批量任务':'Delegate long inputs and batch work',
'按阶段指定执行者':'Routing by stage','恢复推荐规则':'Reset rules','工作阶段':'Stage','默认角色':'Role',
'接入第一个模型':'Connect your first model','输入 API 地址和密钥，自动获取模型列表。':'Enter an API base URL and key to discover models.',
'＋ 添加模型':'+ Add model','管理模型与密钥 ↗':'Manage models & keys ↗','分工预演':'Routing preview',
'阶段':'Stage','工作量':'Workload','普通':'Standard','短任务':'Short','批量':'Batch','复杂判断':'Complex',
'输入字符数':'Input characters','材料范围':'Data access','允许外发':'Shareable','专用收件目录':'Inbox only',
'禁止外发':'Restricted','按当前设置预演':'Preview uses current settings','节流与限制':'Limits',
'每日上限（0 暂停）':'Daily calls (0 pauses)','全局最大并发':'Global concurrency',
'智能节流的字符阈值':'Economy threshold in characters','外部模型':'External models',
'每个模型的并发数同时受全局上限约束。':'The global concurrency limit applies to all models combined.',
'尚未添加模型。':'No models yet.','角色默认模型':'Default models by role','按模型放行文件':'Model inboxes',
'把 UTF-8 文本放入':'Place UTF-8 files under','下对应的模型别名目录。':'in the folder named after the model alias.',
'外部 API 用量':'External API usage','最近 100 次调用':'Last 100 calls','暂无调用记录':'No calls recorded',
'会话与时间':'Session and time','未记录会话':'Session unavailable','模型与阶段':'Model and stage',
'状态':'Status','耗时':'Duration','进行中':'In progress','失败':'Failed','已取消':'Cancelled','接续终端':'Terminal',
'域名解析失败':'DNS lookup failed','TLS 连接失败':'TLS error','连接中断':'Disconnected','连接被拒绝':'Connection refused',
'网络连接失败':'Network error','请求超时':'Timeout','无正文':'Empty reply','输出被截断':'Output truncated','启动失败':'Launch failed',
'进程退出':'Worker exited','请重启 Codex':'Restart Codex','响应异常':'Invalid response','模型':'Model','成功 / 调用':'Success / calls',
'已报告 Token':'Reported tokens','平均耗时':'Avg. time','Token 合计仅含接口返回的用量。':'Totals include only tokens reported by the API.',
'添加模型':'Add model','供应商':'Provider','Qwen 北京':'Qwen Beijing','Kimi 国内':'Kimi China','本机 vLLM':'Local vLLM',
'自定义':'Custom','别名':'Alias','自动生成，可修改':'Generated automatically','本机免鉴权可留空':'Optional for local servers',
'重新检测':'Detect again','可用模型':'Available models','模型 ID':'Model ID','可手动填写':'Enter an ID manually',
'上下文长度':'Context window','未返回，可填写':'Unknown, enter manually','输出上限（Token）':'Output limit (tokens)',
'思考强度':'Reasoning effort','最大并发':'Max concurrency','跟随全局':'Use global limit','输出参数':'Output parameter',
'密钥保存在当前用户的本机配置中。':'Keys are stored locally in your user profile.',
'取消':'Cancel','保存模型':'Save model','分析':'Analyst','编写':'Coder','审查':'Reviewer','测试':'Tester',
'关闭':'Off','最低':'Minimal','低':'Low','中':'Medium','高':'High','极高':'Extra high','最高':'Max',
'模型默认':'Model default','检查密钥':'Check API key','尚未保存':'Unsaved','等待配置':'No models',
'暂停此阶段':'Stage paused','无法预演':'Preview unavailable','今日调用':'Calls today','今日完成':'Completed today',
'未报告用量':'Missing usage','跟随模式':'Use mode','固定 Codex':'Codex only','不指定':'Unassigned','设置已保存':'Settings saved',
'需求与架构':'Planning & architecture','文献与证据提取':'Research & evidence','日志与错误定位':'Log analysis',
'长文与代码库梳理':'Summaries & codebase review','数据与一般分析':'Data analysis','代码审查':'Code review',
'代码与补丁草稿':'Code & patch drafts','测试设计':'Test design','写作与翻译':'Writing & translation',
'验证与验收':'Verification','结论与交付':'Final delivery','固定由 Codex 完成':'Assigned to Codex',
'固定外部分工与本轮限制冲突，需调整规则或范围':'The assigned model conflicts with this task’s access level.',
'本轮仅限 Codex':'Codex only for this task','材料未获外发授权':'Data sharing is restricted',
'指定别名与固定规则冲突':'The alias conflicts with the assigned model.',
'自动分配只能使用已配置的角色模型':'Automatic routing uses the role’s configured model.',
'用户固定分工':'Assigned by rule','本次明确指定外部处理':'Explicitly delegated',
'手动模式，未指定外部处理':'Manual mode with no external assignment',
'短任务或复杂判断保留给 Codex':'Short or complex tasks stay in Codex',
'输入量低于节流阈值':'Input below the economy threshold','批量任务或输入量达到节流阈值':'Batch work or input at the economy threshold',
'未配置对应模型':'No model assigned','已暂停外部调用':'External calls paused',
'编辑':'Edit','移除':'Remove','请先保存设置':'Save your changes first','接口未开放思考强度':'Effort selection unavailable',
'填写地址和密钥后自动检测':'Enter your URL and key for automatic discovery','准备检测…':'Preparing…',
'正在读取模型列表…':'Loading models…','手动填写模型 ID':'Enter a model ID manually','编辑模型':'Edit model',
'留空沿用原密钥':'Leave blank to keep the saved key','点重新检测更新模型信息':'Use Detect again to refresh model details',
'模型已保存':'Model saved','放弃更改并退出？':'Discard changes and exit?','控制台已关闭':'Console closed',
'控制台已过期，请重新打开':'Session expired. Reopen the console.',
'连接超时，请重新打开 CoAnyModel':'Connection timed out. Reopen CoAnyModel.',
'本次操作未完成':'Action failed','未收到设置，请刷新或在本机控制台打开':'Refresh or open the local console.',
'正在打开本机浏览器…':'Opening the local editor in your browser…',
'浏览器已打开模型设置，更改将自动同步。':'Model settings opened in your browser. Changes sync automatically.',
'未收到浏览器确认。请检查浏览器，或运行 console.py。':'No response from the browser yet. Check your tabs or run console.py.',
'无法打开浏览器。请运行 console.py。':'Could not open the browser. Run console.py.',
'已同步模型设置':'Model settings updated',
'设置已在其他窗口更改':'Settings changed in another window.','地址已变更，请重新添加模型':'Add a new model for a different URL.',
'别名已存在':'Alias already exists','密钥长度超限':'API key too long','密钥格式不正确':'Invalid API key',
'远程模型需要 API Key':'Remote models require an API key','请先解除该模型的固定分工并保存':'Remove this model from fixed rules and save first.',
'请检查本机设置文件和输入格式':'Check your settings and input.','请检查 API Key 和访问权限':'Check your API key and permissions',
'模型列表过大':'Model list too large','无法连接模型接口，请检查地址或网络':'Cannot connect to the API',
'无法解析模型列表':'Invalid model list','接口未返回模型列表':'No model list returned','未找到可用模型':'No models found',
'请选择模型支持的思考强度':'Select a supported reasoning effort','输出上限超过模型限制':'Output exceeds the model limit',
'输出上限需小于上下文长度':'Output must be shorter than the context window','请填写 API Key':'Enter an API key',
'密钥格式无效':'Invalid API key','模型名称无效':'Invalid model name','思考档位无效':'Invalid reasoning effort',
'请检查 CoAnyModel 本机设置并刷新。':'Check CoAnyModel settings and refresh.'
};
let lang='zh',initialized=false;
const source=new WeakMap();
function tr(s){
  if(lang==='zh'||!/[\u4e00-\u9fff]/.test(s))return s;
  const key=s.trim();
  if(Object.hasOwn(en,key))return s.replace(key,en[key]);
  if(key.endsWith('，可手动填写'))return tr(key.slice(0,-6))+'. Enter the ID manually.';
  return s.replace(/^已发现 (\d+) 个模型/,(_,n)=>n+(n==='1'?' model found':' models found'))
    .replace(/^(\d+) 个模型$/,(_,n)=>n+(n==='1'?' model':' models'))
    .replace('，当前 ID 未列出',' · current ID missing')
    .replace('模型列表请求失败（','Discovery failed (').replace('）',')')
    .replace(/^固定外部 · /,'External · ').replace(/^外部模型 · /,'External · ')
    .replace(/^(关闭|最低|低|中|高|极高|最高) · (\w+)$/,(_,k)=>en[k])
    .replace(/^默认 · (.+)$/,(_,k)=>'Default · '+(en[k]||k))
    .replaceAll('上下文 ','Context ').replaceAll('未返回','unknown').replaceAll('输出上限 ','Output limit ')
    .replaceAll('最大输出 ','Max output ').replaceAll('检查密钥','Check key').replaceAll('接口未开放思考强度','Effort unavailable');
}
function translate(node){
  if(node.nodeType===Node.TEXT_NODE){
    const original=source.get(node)??node.data;
    if(!/[\u4e00-\u9fff]/.test(original))return;
    source.set(node,original);
    const text=tr(original);
    if(node.data!==text)node.data=text;
    return;
  }
  if(node.nodeType!==Node.ELEMENT_NODE || node.matches('script,style,#language,#picked,#inbox,#dialogue,#singleResult,#attachmentInfo,#chatModel,.entry strong'))return;
  for(const attr of ['placeholder','aria-label']){
    if(!node.hasAttribute(attr))continue;
    const label=node.getAttributeNode(attr);
    const value=source.get(label)??label.value;
    if(!source.has(label)||label.value!==tr(value)&&label.value!==value&&/[\u4e00-\u9fff]/.test(label.value))source.set(label,label.value);
    const next=tr(source.get(label));
    if(label.value!==next)label.value=next;
  }
  for(const c of node.childNodes)translate(c);
}
function setLanguage(value){
  lang=value;
  document.documentElement.lang=lang==='en'?'en':'zh-CN';
  $('language').textContent=lang==='en'?'中文':'English';
  translate(document.documentElement);
}
function initLanguage(value){
  if(initialized)return;
  initialized=true;
  setLanguage(value||(/^zh/i.test(navigator.language)?'zh':'en'));
  const observer=new MutationObserver(changes=>{
    for(const c of changes){
      if(c.target.closest?.('script,style,#language,#picked,#inbox,#dialogue,#singleResult,#attachmentInfo,#chatModel,.entry strong'))continue;
      if(c.type==='attributes')translate(c.target);
      else for(const n of c.addedNodes)translate(n);
    }
  });
  observer.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['placeholder','aria-label']});
  $('language').onclick=async()=>{
    const button=$('language');button.disabled=true;
    setLanguage(lang==='en'?'zh':'en');
    try{await post('language',{language:lang})}
    catch(e){say(e.message)}
    finally{button.disabled=false}
  };
}
