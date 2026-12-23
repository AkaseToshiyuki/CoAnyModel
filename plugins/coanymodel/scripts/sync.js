// Shared by the app iframe and the loopback editor. Writes use optimistic revisions.
let saveTimer,writing=null,reading=false,changes=0;
function syncStatus(text,warn=false){
  $('dirty').textContent=text;
  $('dirty').classList.toggle('warn-text',warn);
}
function validSettings(){
  return [...document.querySelectorAll('#daily_limit,#parallel,#threshold,#protect5,#protect7,#warn_at,#modelrows input')].every(x=>x.validity.valid);
}
function change(event){
  changes++;dirty=true;status();clearTimeout(saveTimer);
  if(!validSettings()){syncStatus('请检查设置',true);return}
  syncStatus('正在保存…');
  if(event?.type==='input')saveTimer=setTimeout(flushSettings,400);
  else flushSettings();
}
function baseline(d){
  const tuning=Object.create(null);
  for(const m of d.models)tuning[m.alias]={reasoning_effort:m.reasoning_effort,max_parallel:m.max_parallel??null};
  return {policy:d.policy,routes:d.routes,tuning};
}
// Rebase only fields edited here. A simultaneous edit of the same field wins in the other window.
function mergeSettings(old,wanted,fresh,before=baseline(old)){
  const out=baseline(fresh);
  function apply(a,b,c){
    for(const k of new Set([...Object.keys(a),...Object.keys(b)])){
      if(typeof a[k]==='object'&&a[k]!==null){
        if(!c[k]){
          if(JSON.stringify(a[k])!==JSON.stringify(b[k]))return false;
        }else if(!apply(a[k],b[k],c[k]))return false;
      }else if(a[k]!==b[k]){
        if(c[k]!==a[k]&&c[k]!==b[k])return false;
        if(b[k]===undefined)delete c[k];else c[k]=b[k];
      }
    }
    return true;
  }
  for(const m of old.models){
    const next=fresh.models.find(x=>x.alias===m.alias);
    if(!next||next.host!==m.host||next.model!==m.model)return null;
  }
  return apply(before,wanted,out)?out:null;
}
// An edit can arrive while the merged version is being saved. Compare only
// subsequent edits with the last submitted form, never repost a stale form.
let rebase=null;
async function writeSettings(){
  while(dirty){
    if(!validSettings()){syncStatus('请检查设置',true);return false}
    let stamp=changes,submitted=settings(),fresh;
    try{
      try{
        if(!rebase)fresh=await post('policy',submitted);
      }catch(e){
        if(e.message!=='设置已在其他窗口更改')throw e;
      }
      if(!fresh){
        const latest=await post('read');
        if(!validSettings()){syncStatus('请检查设置',true);return false}
        stamp=changes;
        submitted=settings();
        const merged=mergeSettings(data,submitted,JSON.parse(JSON.stringify(latest)),rebase||baseline(data));
        if(!merged){
          rebase=null;render(latest);syncStatus('设置冲突，已加载最新值',true);return false;
        }
        fresh=await post('policy',{...merged,revision:latest.revision});
        if(stamp!==changes){rebase=submitted;continue}
        rebase=null;render(fresh);
      }else{
        data=fresh;
        if(stamp!==changes)continue;
        dirty=false;
        activity(fresh);quotaView(fresh);protectionView(fresh);preview();
      }
      syncStatus('已自动保存');
    }catch(e){
      if(stamp!==changes)continue;
      syncStatus('未保存，请检查设置',true);say(e.message);return false;
    }
  }
  return true;
}
async function flushSettings(){
  clearTimeout(saveTimer);
  if(!dirty)return true;
  if(!writing)writing=writeSettings().finally(()=>{writing=null});
  return writing;
}
async function syncView(){
  if(!data||(!$('exit')&&data.policy.mode==='off')||reading||dirty||writing||document.hidden||$('modal')?.open)return;
  const old=data;
  reading=true;
  try{
    const fresh=await post('read');
    if(dirty||writing||data!==old||$('modal')?.open)return;
    quotaView(fresh);protectionView(fresh);
    if(fresh.language && fresh.language!==lang && !$('language').disabled)setLanguage(fresh.language);
    if(fresh.revision!==data.revision){
      render(fresh);syncStatus('已同步');
      window.dispatchEvent(new Event('models-synced'));
    }else if(JSON.stringify(fresh.today)!==JSON.stringify(data.today)||JSON.stringify(fresh.recent)!==JSON.stringify(data.recent)){
      data.today=fresh.today;data.recent=fresh.recent;activity(fresh);preview();
    }
  }catch(e){syncStatus('同步失败',true)}
  finally{reading=false}
}
function bindSync(){
  window.addEventListener('focus',syncView);
  document.addEventListener('visibilitychange',()=>document.hidden?flushSettings():syncView());
  window.addEventListener('pagehide',flushSettings);
  document.addEventListener('focusout',()=>{if(dirty&&validSettings())flushSettings()});
  setInterval(syncView,6000);
}
