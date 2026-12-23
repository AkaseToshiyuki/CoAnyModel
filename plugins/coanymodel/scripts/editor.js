// Included only in the loopback editor.
const token=location.hash.slice(1);
history.replaceState(null,'','/');
const bases=['https://api.deepseek.com','https://dashscope.aliyuncs.com/compatible-mode/v1',
  'https://api.moonshot.cn/v1','https://openrouter.ai/api/v1','http://127.0.0.1:8000/v1',''];
let editing,list=[],tick,epoch=0,generated='',saving=false;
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
    if(dirty)return say('请先保存设置');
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
  const desc=[];
  if(m.display_name && m.display_name!==id)desc.push(m.display_name);
  if(m.context_length)desc.push('上下文 '+m.context_length.toLocaleString());
  if(m.max_output_tokens)desc.push('最大输出 '+m.max_output_tokens.toLocaleString());
  if(m.efforts?.length===0)desc.push('接口未开放思考强度');
  $('metadata').textContent=desc.join('  ·  ');
  if(reset)$('context').value=m.context_length??'';
  const max=Math.min(65536,m.max_output_tokens||65536,(m.context_length||2147483647)-1);
  $('tokens').max=Math.max(1,max);
  if(reset && !editing && (!$('tokens').dataset.changed || Number($('tokens').value)>max))
    $('tokens').value=Math.min(max,2048);
  const level=editing?.model===id?editing.reasoning_effort:$('effort').value;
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
  epoch++;clearTimeout(tick);list=[];
  $('detect').disabled=false;
  $('choices').hidden=true;$('manualId').hidden=false;
  $('err').textContent='';
}
function schedule(){
  const wasPicked=$('manualId').hidden && !editing;
  invalidate();
  if(wasPicked)$('model').value='';
  updateModel();
  const local=['localhost','127.0.0.1','[::1]'].includes(host());
  if(!host() || (!local && !$('key').value.trim() && !editing)){
    detected('填写地址和密钥后自动检测');
    return;
  }
  detected('准备检测…');
  tick=setTimeout(discover,800);
}
async function discover(){
  clearTimeout(tick);
  const request=++epoch;
  $('detect').disabled=true;
  detected('正在读取模型列表…');
  try{
    const out=await post('discover',{base_url:base(),key:$('key').value,editing:editing?.alias});
    if(request!==epoch)return;
    list=out.models;
    const current=$('model').value.trim();
    const selected=current?list.find(m=>m.model===current):list[0];
    const choices=list.map(m=>[m.model,m.display_name && m.display_name!==m.model?
      m.display_name+'  ·  '+m.model:m.model]);
    options('picked',[...choices,['','手动填写模型 ID']],selected?.model||'');
    $('choices').hidden=false;$('manualId').hidden=!!selected;
    if(selected)$('model').value=selected.model;
    updateModel(!!selected);
    if(selected && editing && selected.model===editing.model && !selected.context_length)
      $('context').value=editing.context_length??'';
    detected('已发现 '+list.length+' 个模型'+(current&&!selected?'，当前 ID 未列出':''));
  }catch(e){
    if(request===epoch)detected(e.message+'，可手动填写',true);
  }finally{
    if(request===epoch)$('detect').disabled=false;
  }
}
function openEditor(m){
  if(dirty)return say('请先保存设置');
  editing=m;generated='';$('modelForm').reset();invalidate();
  $('title').textContent=m?'编辑模型':'添加模型';
  $('provider').disabled=$('base').readOnly=$('alias').readOnly=!!m;
  $('base').value=m?.base_url||'';
  const idx=bases.indexOf(base());
  $('provider').selectedIndex=idx<0?5:idx;
  $('key').placeholder=m?'留空沿用原密钥':'本机免鉴权可留空';
  $('alias').value=m?.alias||'';$('model').value=m?.model||'';
  delete $('tokens').dataset.changed;
  $('tokens').value=m?.max_tokens||2048;$('field').value=m?.token_field||'max_tokens';
  $('modelLimit').value=m?.max_parallel??'';
  updateModel();
  $('effort').value=m?.reasoning_effort||'auto';
  detected(m?'点重新检测更新模型信息':'填写地址和密钥后自动检测');
  $('modal').showModal();
}
function bindControls(){
  document.querySelectorAll('.add').forEach(b=>b.onclick=()=>openEditor());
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
  $('model').oninput=()=>updateModel();
  $('modal').onclose=()=>{invalidate();$('key').value='';editing=null};
  $('cancel').onclick=()=>$('modal').close();
  $('modelForm').onsubmit=async e=>{
    e.preventDefault();
    if(saving)return;
    saving=true;
    const m=metadata();
    const payload={alias:$('alias').value,editing:editing?.alias,model:$('model').value.trim(),
      base_url:base(),key:$('key').value,max_tokens:Number($('tokens').value),token_field:$('field').value,
      context_length:$('context').value?Number($('context').value):null,display_name:m.display_name,
      max_output_tokens:m.max_output_tokens,efforts:m.efforts,default_effort:m.default_effort,
      reasoning_effort:$('effort').value,max_parallel:$('modelLimit').value?Number($('modelLimit').value):null};
    try{
      const d=await post('model',payload);
      $('modal').close();render(d);say('模型已保存');
    }catch(err){$('err').textContent=err.message}
    finally{saving=false}
  };
  $('exit').onclick=async()=>{
    if(dirty&&!confirm(tr('放弃更改并退出？')))return;
    await post('exit');dirty=false;document.body.replaceChildren(el('h2','控制台已关闭'));
  };
  window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue=''}};
}

function openModels(){
  document.querySelectorAll('nav button')[1].click();
  if(!data.models.length)openEditor();
  requestAnimationFrame(()=>post('ready').catch(()=>{}));
}
