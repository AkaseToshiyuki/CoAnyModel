let rpcId=0;
const pending=new Map();
let firstLoad=true, supplyInitial;
const initialData=new Promise(resolve=>{supplyInitial=resolve});
function send(msg){window.parent.postMessage({jsonrpc:'2.0',...msg},'*')}
function request(method,params){
  return new Promise((resolve,reject)=>{
    const id=++rpcId;
    const timer=setTimeout(()=>{pending.delete(id);reject(Error('连接超时，请重新打开 CoAnyModel'))},45000);
    pending.set(id,{resolve,reject,timer});send({id,method,params});
  });
}
window.addEventListener('message',e=>{
  const m=e.data;
  if(e.source!==window.parent||!m||m.jsonrpc!=='2.0')return;
  if(m.method==='ui/resource-teardown'){send({id:m.id,result:{}});return}
  if(m.method==='ui/notifications/tool-result'){
    const result=m.params?.structuredContent;
    if(result?.stages && result.policy && Array.isArray(result.models))supplyInitial(result);
    return;
  }
  if(m.method)return;
  const h=pending.get(m.id);if(!h)return;
  pending.delete(m.id);clearTimeout(h.timer);
  if(m.error)h.reject(Error(m.error.message));else h.resolve(m.result);
});
const ready=request('ui/initialize',{appInfo:{name:'CoAnyModel',version:'0.3.3'},appCapabilities:{},protocolVersion:'2026-01-26'})
  .then(()=>send({method:'ui/notifications/initialized',params:{}}));
async function post(op,extra={}){
  await ready;
  if(op==='read' && firstLoad){
    firstLoad=false;
    const snapshot=await Promise.race([initialData,new Promise(resolve=>setTimeout(()=>resolve(null),750))]);
    if(snapshot)return snapshot;
  }
  const name={read:'dashboard',preview:'coanymodel_preview',policy:'coanymodel_save',language:'coanymodel_save',open:'coanymodel_setup'}[op];
  const args=op==='language'?extra:(op==='preview'||op==='policy')?{revision:data.revision,...extra}:{};
  const r=await request('tools/call',{name,arguments:args});
  if(r.isError)throw Error(r.content?.[0]?.text||'本次操作未完成');
  if(op==='open')return r.structuredContent||{state:'unconfirmed'};
  if(!r.structuredContent)throw Error('未收到设置，请刷新或在本机控制台打开');
  return r.structuredContent;
}

function localActions() {}
function bindControls(){
  const buttons=[...document.querySelectorAll('.add')];
  const labels=buttons.map(b=>{
    const note=el('p');
    note.className='launch-status';note.hidden=true;note.setAttribute('role','status');
    (b.closest('.row')||b).after(note);
    return note;
  });
  function message(text,warning=false){
    for(const note of labels){
      note.hidden=!text;
      note.classList.toggle('warn-text',warning);
      note.textContent=text;
    }
  }
  let watching=false,refreshing=false;
  async function refresh(manual=false){
    if(refreshing||(!manual&&!watching))return;
    if(dirty)return message('请先保存设置',true);
    refreshing=true;
    try{
      const old=data.revision;
      const fresh=await post('read');
      if(dirty||data.revision!==old)return;
      if(manual||fresh.revision!==old){
        render(fresh);message('');watching=false;
        if(fresh.revision!==old)say('已同步模型设置');
      }
    }catch(e){if(manual)say(e.message)}
    finally{refreshing=false}
  }
  buttons.forEach(b=>b.onclick=async()=>{
    if(dirty)return message('请先保存设置',true);
    buttons.forEach(x=>x.disabled=true);
    message('正在打开本机浏览器…');
    try{
      const result=await post('open');
      watching=true;
      if(result.state==='ready')message('浏览器已打开模型设置。保存后请刷新。');
      else message('未收到浏览器确认。请检查浏览器，或运行 Console.command。',true);
    }catch(e){message(e.message||'无法打开浏览器。请运行 Console.command。',true)}
    finally{buttons.forEach(x=>x.disabled=false)}
  });
  $('exit').onclick=()=>refresh(true);
  window.addEventListener('focus',()=>refresh());
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
}
