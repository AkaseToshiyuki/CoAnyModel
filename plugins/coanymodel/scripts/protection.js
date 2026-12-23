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
  if((active&&!lastActive||mostRecent&&lastDraft!==mostRecent)&&!inFlight&&!dirty&&!$('modal')?.open){
    $('guardTab').click();
  }
  lastActive=active;lastDraft=mostRecent;
}
$('loadDraft').onclick=async()=>{
  const key=$('pending').value;
  if(!key||inFlight)return;
  if((transcript.length||box.value)&&!confirm(tr('清空当前面板对话并载入草稿？')))return;
  try{
    const draft=await post('draft',{key,discard:false});
    resetChat();draftKey=key;originSession=draft.session||'';box.value=draft.text;
    $('savedPlan').value=draft.plan;$('planBox').hidden=!draft.plan;box.focus();
  }catch(e){say(e.message)}
};
$('removeDraft').onclick=async()=>{
  const key=$('pending').value;
  if(!key||inFlight)return;
  try{
    await post('draft',{key,discard:true});
    if(key===draftKey)resetChat();
    await syncView();
  }catch(e){say(e.message)}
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
  if(inFlight||!box.value.trim()||dirty&&!await flushSettings())return;
  const m=data.models.find(m=>m.alias===picker.value);
  if(!m||!m.destination||recipient&&m.destination!==recipient)return say('模型已变更，请新建对话');
  const text=box.value.trim();
  const prompt=(!transcript.length&&$('includePlan').checked?$('savedPlan').value+'\n\n':'')+text;
  const messages=[...transcript,prompt];
  inFlight=true;picker.disabled=box.disabled=$('directSend').disabled=$('newChat').disabled=true;
  $('chatStatus').textContent='等待外部模型…';
  try{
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
    inFlight=false;picker.disabled=box.disabled=$('newChat').disabled=false;
    protectionView(data);
    box.focus();syncView();
  }
};
box.onkeydown=e=>{if(e.key==='Enter'&&(e.metaKey||e.ctrlKey)&&!e.isComposing){e.preventDefault();$('directSend').click()}};
