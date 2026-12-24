// Included only in the loopback editor.
const token=location.hash.slice(1);
history.replaceState(null,'','/');
const bases=['https://api.deepseek.com','https://dashscope.aliyuncs.com/compatible-mode/v1',
  'https://api.moonshot.cn/v1','https://openrouter.ai/api/v1','http://127.0.0.1:8000/v1',''];
let unverified=false,editing,list=[],tick,epoch=0,generated='',saving=false;
async function post(op,extra={}){
  const r=await fetch('/local',{method:'POST',headers:{'Content-Type':'application/json','X-Local':token},
    body:JSON.stringify({op,revision:data?.revision,...extra})});
  const obj=await r.json();
  if(!r.ok)throw Error(obj.error||'控制台已过期，请重新打开');
  return obj;
}
function localActions(tools,m){
  const edit=el('button','编辑'),remove=el('button','移除');
  edit.onclick=()=>openEditor(m);
  remove.onclick=async()=>{
    if(!await flushSettings())return;
    if(confirm(lang==='en'?'Remove '+m.alias+' and its saved key?':'移除 '+m.alias+' 及其专用密钥？')){
      try{render(await post('remove',{alias:m.alias}))}catch(e){say(e.message)}
    }
  };
  tools.append(edit,remove);
}
function base(){return $('base').value.trim().replace(/\/+$/,'')}
function host(){try{return new URL(base()).hostname}catch{return ''}}
function metadata(){
  const id=$('model').value.trim();
  return list.find(m=>m.model===id)||(editing?.model===id?editing:{});
}
function updateModel(reset=true){
  const m=metadata(),id=$('model').value.trim();
  const preset=!editing && data.profile1214 && new RegExp(data.profile1214.pattern,'i').test(id)
    ?data.profile1214:null;
  const desc=[];
  if(preset)desc.push(tr('DeepSeek 1214 预设'));
  if(m.display_name && m.display_name!==id)desc.push(m.display_name);
  if(m.context_length)desc.push('上下文 '+m.context_length.toLocaleString());
  if(m.max_output_tokens)desc.push('最大输出 '+m.max_output_tokens.toLocaleString());
  if(m.efforts?.length===0)desc.push('接口未开放思考强度');
  $('metadata').textContent=desc.join('  ·  ');
  if(reset){
    $('context').value=m.context_length??preset?.context_length??'';
    delete $('context').dataset.manual;
  }
  const context=Number($('context').value)||m.context_length;
  const max=Math.min(65536,m.max_output_tokens||65536,(context||2147483647)-1);
  $('tokens').max=Math.max(1,max);
  if(!editing && !$('tokens').dataset.changed)
    $('tokens').value=Math.min(max,data.defaultOutput);
  if(!editing && !$('modelLimit').dataset.changed)
    $('modelLimit').value=preset?.max_parallel??'';
  let level=$('effort').value||editing?.reasoning_effort;
  if(!editing && !$('effort').dataset.changed){
    const allowed=allowedEfforts({...m,host:host()});
    level=preset?.effort_order.find(x=>allowed.includes(x))||'auto';
  }
  efforts($('effort'),{...m,host:host()},level);
  if(!editing && (!$('alias').value || $('alias').value===generated)){
    let name=id.toLowerCase().replace(/[^a-z0-9_-]+/g,'-').replace(/^[^a-z]+/,'').slice(0,42);
    if(!name && id)name='model';
    generated=name;
    for(let i=2;data.models.some(m=>m.alias===generated);i++)generated=name+'-'+i;
    $('alias').value=generated;
  }
}
function detected(msg,error=false){
  $('detected').textContent=msg;
  $('detected').classList.toggle('error',error);
}
function invalidate(){
  epoch++;clearTimeout(tick);clearTimeout(modelTimer);list=[];waiting=false;failedKey=false;unverified=false;
  $('detect').disabled=false;
  $('choices').hidden=true;$('manualId').hidden=false;
  $('err').textContent='';
}
function schedule(){
  const wasPicked=$('manualId').hidden && !editing;
  invalidate();
  if(wasPicked)$('model').value='';
  updateModel(false);
  const local=['localhost','127.0.0.1','[::1]'].includes(host());
  if(!host() || (!local && !$('key').value.trim() && !editing)){
    detected('填写地址和密钥后自动检测');
    return;
  }
  detected('准备检测…');
  waiting=true;tick=setTimeout(discover,800);
}
async function discover(){
  clearTimeout(tick);
  const request=++epoch;waiting=true;failedKey=false;unverified=false;clearTimeout(modelTimer);
  $('detect').disabled=true;
  detected('正在读取模型列表…');
  try{
    const out=await post('discover',{base_url:base(),key:$('key').value,editing:editing?.alias});
    if(request!==epoch)return;
    list=out.models;
    const current=$('model').value.trim();
    const selected=current?list.find(m=>m.model===current):list.length===1?list[0]:null;
    const choices=list.map(m=>[m.model,m.display_name && m.display_name!==m.model?
      m.display_name+'  ·  '+m.model:m.model]);
    options('picked',[...choices,['','手动填写模型 ID']],selected?.model||'');
    if(!current&&!selected){
      const placeholder=new Option('请选择模型','');
      placeholder.disabled=true;$('picked').prepend(placeholder);$('picked').selectedIndex=0;
    }
    $('choices').hidden=false;$('manualId').hidden=!!selected||!current;
    if(selected)$('model').value=selected.model;
    const keepContext=$('context').dataset.manual||
      (editing && selected?.model===editing.model && $('context').value!=='');
    updateModel(!!selected&&!keepContext);
    detected('已发现 '+list.length+' 个模型'+(current&&!selected?'，当前 ID 未列出':''));
  }catch(e){
    if(request===epoch){
      failedKey=!(/HTTP (404|405|408|429|5[0-9]{2})/.test(e.message)||
        ['无法连接模型接口，请检查地址或网络','无法解析模型列表','接口未返回模型列表','未找到可用模型'].includes(e.message));
      unverified=!failedKey;
      if(unverified){$('choices').hidden=true;$('manualId').hidden=false}
      detected(e.message+(failedKey?'':'，可手动填写'),true);
    }
  }finally{
    if(request===epoch){
      waiting=false;$('detect').disabled=false;
      if(formChanged || list.length)queueModel();
    }
  }
}
async function openEditor(m){
  if(!await flushSettings())return;
  if(m)m=data.models.find(x=>x.alias===m.alias);
  formChanged=false;waiting=false;failedKey=false;unverified=false;
  $('modelStatus').textContent='自动保存';
  editing=m;generated='';$('modelForm').reset();invalidate();
  $('title').textContent=m?'编辑模型':'添加模型';
  $('provider').disabled=$('base').readOnly=$('alias').readOnly=!!m;
  $('base').value=m?.base_url||'';
  const idx=bases.indexOf(base());
  $('provider').selectedIndex=idx<0?5:idx;
  $('key').placeholder=m?'留空沿用原密钥':'本机免鉴权可留空';
  $('alias').value=m?.alias||'';$('model').value=m?.model||'';
  for(const field of ['tokens','effort','modelLimit'])delete $(field).dataset.changed;
  delete $('context').dataset.manual;
  $('tokens').value=m?.max_tokens||data.defaultOutput;$('field').value=m?.token_field||'max_tokens';
  $('modelLimit').value=m?.max_parallel??'';
  $('timeout').value=m?.timeout??'';
  updateModel();
  $('effort').value=m?.reasoning_effort||'auto';
  detected(m?'点重新检测更新模型信息':'填写地址和密钥后自动检测');
  $('modal').showModal();
}
let modelTimer,formChanged=false,waiting=false,failedKey=false;
function queueModel(){
  clearTimeout(modelTimer);formChanged=true;
  $('err').textContent='';
  $('modelStatus').textContent='尚未保存';
  if(!waiting&&!failedKey)modelTimer=setTimeout(saveModel,750);
}
async function persistModel(payload){
  try{return await post('model',payload)}
  catch(e){if(e.message!=='设置已在其他窗口更改')throw e}
  const fresh=await post('read'),other=fresh.models.find(m=>m.alias===payload.alias);
  if(editing){
    if(!other||other.base_url!==editing.base_url)throw Error('模型已移除或地址已改变，请重新打开。');
    const fields=['model','context_length','max_tokens','token_field','max_parallel','timeout','reasoning_effort',
      'display_name','efforts','default_effort','max_output_tokens'];
    const same=(a,b)=>JSON.stringify(a??null)===JSON.stringify(b??null);
    const merged={...payload};
    let conflict=!!payload.key && other.credential_revision!==editing.credential_revision;
    for(const k of fields){
      if(same(editing[k],other[k])||same(other[k],payload[k]))continue;
      if(same(editing[k],payload[k]))merged[k]=other[k];
      else conflict=true;
    }
    if(other.model!==editing.model)conflict=true;
    if(conflict&&!confirm(tr('此模型已在另一窗口修改。使用本窗口的设置覆盖吗？')))
      throw Error('已保留本次输入，请确认冲突后重试。');
    if(other.model===editing.model)Object.assign(payload,merged);
  }else if(other)throw Error('别名已存在');
  return post('model',{...payload,revision:fresh.revision});
}
async function saveModel(){
  clearTimeout(modelTimer);
  if(!formChanged)return true;
  if(saving||waiting||failedKey||!$('modal').open||!$('modelForm').checkValidity())return false;
  if(!editing&&!$('key').value.trim()&&!['127.0.0.1','localhost','[::1]'].includes(host()))return false;
  const m=metadata();
  const payload={alias:$('alias').value,editing:editing?.alias,model:$('model').value.trim(),
    base_url:base(),key:$('key').value,timeout:$('timeout').value?Number($('timeout').value):null,max_tokens:Number($('tokens').value),token_field:$('field').value,
    context_length:$('context').value?Number($('context').value):null,display_name:m.display_name,
    max_output_tokens:m.max_output_tokens,efforts:m.efforts,default_effort:m.default_effort,
    reasoning_effort:$('effort').value,max_parallel:$('modelLimit').value?Number($('modelLimit').value):null};
  saving=true;$('modelStatus').textContent='正在保存…';
  $('modelForm').inert=true;
  try{
    const d=await persistModel(payload);
    editing=d.models.find(x=>x.alias===payload.alias);
    $('base').readOnly=$('alias').readOnly=$('provider').disabled=true;
    $('key').value='';$('key').placeholder='留空沿用原密钥';
    $('title').textContent='编辑模型';
    $('modelLimit').value=editing.max_parallel??'';
    $('timeout').value=editing.timeout??'';
    $('tokens').value=editing.max_tokens;
    $('field').value=editing.token_field;
    $('context').value=editing.context_length??'';
    $('effort').value=editing.reasoning_effort||'auto';
    if(unverified)detected('模型列表不可用，已手动保存，尚未验证。');
    formChanged=false;render(d);
    $('modelStatus').textContent='已自动保存';
    return true;
  }catch(e){
    $('err').textContent=e.message;$('modelStatus').textContent='尚未保存';
    return false;
  }finally{saving=false;$('modelForm').inert=false}
}
async function closeEditor(){
  if(saving)return;
  if(formChanged&&!await saveModel()&&!confirm(tr('放弃未保存的输入？')))return;
  formChanged=false;$('modal').close();
}
function bindControls(){
  document.querySelectorAll('.add').forEach(b=>b.onclick=()=>openEditor());
  $('context').oninput=()=>{$('context').dataset.manual='yes';updateModel(false)};
  $('effort').onchange=()=>{$('effort').dataset.changed='yes'};
  $('modelLimit').oninput=()=>{$('modelLimit').dataset.changed='yes'};
  $('tokens').oninput=()=>{$('tokens').dataset.changed='yes'};
  $('provider').onchange=()=>{
    $('base').value=bases[$('provider').selectedIndex];
    $('key').value='';$('model').value='';schedule();
  };
  $('base').oninput=()=>{
    if($('provider').selectedIndex!==5)$('provider').selectedIndex=5;
    $('key').value='';schedule();
  };
  $('key').oninput=schedule;
  $('detect').onclick=discover;
  $('picked').onchange=()=>{
    $('model').value=$('picked').value;
    $('manualId').hidden=!!$('picked').value;
    updateModel();
    if(!$('picked').value)$('model').focus();
  };
  $('model').oninput=()=>updateModel(!$('context').dataset.manual);
  $('modelForm').oninput=queueModel;
  $('modelForm').onchange=queueModel;
  $('modal').oncancel=e=>{e.preventDefault();closeEditor()};
  $('modal').onclose=()=>{invalidate();$('key').value='';editing=null;syncView()};
  $('cancel').onclick=closeEditor;
  $('modelForm').onsubmit=e=>{e.preventDefault();saveModel()};
  $('exit').onclick=async()=>{
    if(!await flushSettings()&&!confirm(tr('放弃更改并退出？')))return;
    await post('exit');dirty=false;document.body.replaceChildren(el('h2','控制台已关闭'));
  };
  window.onbeforeunload=e=>{if(dirty||formChanged){e.preventDefault();e.returnValue=''}};
}

function openModels(){
  document.querySelectorAll('nav button')[1].click();
  if(!data.models.length)openEditor();
  requestAnimationFrame(()=>post('ready').catch(()=>{}));
}
