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
const ready=request('ui/initialize',{appInfo:{name:'CoAnyModel',version:'0.3.2'},appCapabilities:{},protocolVersion:'2026-01-26'})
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
  if(op==='open')return {};
  if(!r.structuredContent)throw Error('未收到设置，请刷新或在本机控制台打开');
  return r.structuredContent;
}

function localActions() {}
function bindControls(){
  document.querySelectorAll('.add').forEach(b=>b.onclick=async()=>{
    if(dirty)return say('请先保存设置');
    try{await post('open');say('在浏览器保存后，点右上角刷新')}
    catch(e){say(e.message)}
  });
  $('exit').onclick=async()=>{
    if(dirty)return say('请先保存设置');
    try{render(await post('read'))}catch(e){say(e.message)}
  };
}
