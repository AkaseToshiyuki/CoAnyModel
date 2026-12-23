// Both the Codex panel and the independent localhost editor call the same backend.
let transcript=[],recipient='',inFlight=false,draftKey='',lastActive=false,lastDraft='';
const newChatId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
let chat=newChatId(),originSession='';
const picker=$('chatModel'),box=$('compose');
function resetChat(){
  transcript=[];recipient='';draftKey='';chat=newChatId();originSession='';
  $('dialogue').replaceChildren();box.value='';$('chatStatus').textContent='';
  $('savedPlan').value='';$('planBox').hidden=true;$('includePlan').checked=false;
}
function appendMessage(label,text){
  const line=el('article');line.append(el('small',label),el('div',text));
  $('dialogue').append(line);line.scrollIntoView({block:'nearest'});
}
function syncOptions(id,rows,selected){
  const select=typeof id==='string'?$(id):id;
  if(rows.length===select.options.length&&rows.every(([value,text],i)=>
      select.options[i].value===value&&select.options[i].text===text)){
    if(selected&&select.value!==selected)select.value=selected;
    return;
  }
  options(select,rows,selected);
}
function protectionView(d){
  const active=!!d.quota?.active;
  const choices=d.models.filter(m=>m.credentials==='configured');
  const alias=picker.value||d.routes.analyst;
  if(!inFlight){
    const selected=choices.find(m=>m.alias===alias)||choices[0];
    syncOptions(picker,choices.map(m=>[m.alias,m.alias+' · '+m.model+' · '+m.host]),selected?.alias||'');
  }
  $('directSend').disabled=inFlight||!picker.value||!!d.quota?.unavailable||d.policy.daily_limit===0;
  $('protectionState').textContent=d.quota?.unavailable||(active?'保护中 · 外部模型':'外部模型直连');
  $('guardTab').classList.toggle('activeGuard',active);
  const drafts=d.drafts||[],mostRecent=drafts[0]?.key||'';
  const selected=drafts.find(x=>x.key===$('pending').value)?.key||mostRecent;
  syncOptions('pending',drafts.map(x=>[x.key,x.key.slice(0,8)+' · '+new Date(x.created*1000).toLocaleString()]),selected);
  $('draftBox').hidden=!drafts.length;
  if(d.policy.auto_open&&d.policy.mode!=='off'&&(active&&!lastActive||mostRecent&&lastDraft!==mostRecent)&&!inFlight&&!dirty&&!$('modal')?.open){
    $('guardTab').click();
  }
  lastActive=active;lastDraft=mostRecent;
}
function lockChat(busy){
  inFlight=busy;
  for(const control of [picker,box,$('directSend'),$('newChat'),$('pending'),$('loadDraft'),$('removeDraft'),$('includePlan')])
    control.disabled=busy;
  if(!busy)protectionView(data);
}
$('loadDraft').onclick=async()=>{
  const key=$('pending').value;
  if(!key||inFlight)return;
  if((transcript.length||box.value)&&!confirm(tr('清空当前面板对话并载入草稿？')))return;
  lockChat(true);
  try{
    const draft=await post('draft',{key,discard:false});
    resetChat();draftKey=key;originSession=draft.session||'';box.value=draft.text;
    $('savedPlan').value=draft.plan;$('planBox').hidden=!draft.plan;box.focus();
  }catch(e){say(e.message)}finally{lockChat(false)}
};
$('removeDraft').onclick=async()=>{
  const key=$('pending').value;
  if(!key||inFlight)return;
  lockChat(true);
  try{
    await post('draft',{key,discard:true});
    if(key===draftKey)resetChat();
    await syncView();
  }catch(e){say(e.message)}finally{lockChat(false)}
};
picker.onchange=()=>{
  if(transcript.length||draftKey){
    if(!confirm(tr('切换模型将清空当前对话，继续吗？'))){
      picker.value=data.models.find(m=>m.destination===recipient)?.alias||picker.dataset.previous||'';
      return;
    }
    resetChat();
  }
};
picker.onfocus=()=>{picker.dataset.previous=picker.value};
$('newChat').onclick=()=>{if(!inFlight)resetChat()};
$('directSend').onclick=async()=>{
  if(inFlight||!box.value.trim())return;
  lockChat(true);
  try{
    if(dirty&&!await flushSettings())return;
    const m=data.models.find(m=>m.alias===picker.value);
    if(!m||!m.destination||recipient&&m.destination!==recipient)return say('模型已变更，请新建对话');
    const text=box.value.trim();
    const prompt=(!transcript.length&&$('includePlan').checked?$('savedPlan').value+'\n\n':'')+text;
    const messages=[...transcript,prompt];
    $('chatStatus').textContent='等待外部模型…';
    const r=await post('direct',{chat,origin:originSession,alias:m.alias,revision:data.revision,destination:m.destination,messages});
    transcript=[...messages,r.text];recipient=m.destination;
    appendMessage(tr('你'),prompt);appendMessage(r.model,r.text);
    box.value='';$('planBox').hidden=true;
    $('chatStatus').textContent=r.usage?.total_tokens?r.usage.total_tokens+' Tokens':'已完成';
    if(draftKey){
      const key=draftKey;draftKey='';
      try{await post('draft',{key,discard:true})}catch{say('请手动移除草稿')}
    }
  }catch(e){$('chatStatus').textContent=e.message}
  finally{
    lockChat(false);
    box.focus();syncView();
  }
};
box.onkeydown=e=>{if(e.key==='Enter'&&(e.metaKey||e.ctrlKey)&&!e.isComposing){e.preventDefault();$('directSend').click()}};
