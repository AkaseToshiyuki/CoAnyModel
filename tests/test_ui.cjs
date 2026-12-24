// Offline regression checks using the same handlers as the desktop and loopback UI.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {webcrypto}=require('node:crypto');
function load(name,env){
  const js=fs.readFileSync(path.join(__dirname,'../plugins/coanymodel/scripts',name),'utf8');
  vm.runInNewContext(js,env,{filename:name});
}
function deferred(){
  let resolve;
  const promise=new Promise(done=>{resolve=done});
  return {promise,resolve};
}
const noop=()=>{};
function view(){
  const elements=new Map();
  const $=id=>{
    if(!elements.has(id))elements.set(id,{value:'',options:[],classList:{toggle:noop},replaceChildren:noop,
      append:noop,focus:noop,scrollIntoView:noop,click:noop});
    return elements.get(id);
  };
  return {$,el:()=>({append:noop,scrollIntoView:noop}),crypto:webcrypto,dirty:false,
          status:noop,confirm:()=>true,tr:x=>x,say:msg=>{throw Error(msg)},options:noop,
          document:{querySelectorAll:()=>[]},clearTimeout,setTimeout};
}

async function testCard(){
  const env=view(),sent=[],events={};
  const parent={postMessage:m=>sent.push(m)};
  env.window={parent,addEventListener:(k,f)=>events[k]=f};
  const receive=data=>events.message({source:parent,data:{jsonrpc:'2.0',...data}});
  load('bridge.js',env);
  const read=env.post('read');
  const init=sent.shift();
  assert.equal(init.method,'ui/initialize');
  receive({id:init.id,result:{}});
  receive({method:'ui/notifications/tool-result',params:{structuredContent:{needs_reload:true}}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(sent.shift().method,'ui/notifications/initialized');
  const refresh=sent.shift();
  assert.equal(refresh.params.name,'dashboard');
  receive({id:refresh.id,result:{structuredContent:{models:[]}}});
  assert.deepEqual((await read).models,[]);
  assert.equal(sent.length,0);
}

async function testMerge(){
  const env=view();
  const initial={models:[],policy:{parallel:4,threshold:4000},routes:{}};
  const latest={...initial,policy:{parallel:4,threshold:9000}};
  const writes=[];
  let current=5;
  Object.assign(env,{data:initial,dirty:true,render:d=>{env.data=d;env.dirty=false},
    settings:()=>({policy:{parallel:current,threshold:4000},routes:{},tuning:{}}),
    post:async(op,args)=>{
      if(op==='read')return latest;
      writes.push({...args.policy});
      if(writes.length===1)throw Error('设置已在其他窗口更改');
      if(writes.length===2){current=6;env.change({type:'input'})}
      latest.policy=args.policy;
      return latest;
    }});
  load('sync.js',env);
  assert.equal(await env.flushSettings(),true);
  assert.deepEqual(writes[2],{parallel:6,threshold:9000});
}

async function testProtection(){
  const env=view(),{$}=env;
  let sent=0,discarded=0,switched=0;
  const loading=deferred(),saving=deferred();
  Object.assign(env,{data:{models:[{alias:'a',destination:'api',credentials:'configured'}],
    routes:{analyst:'a'},policy:{auto_open:0,mode:'manual'},drafts:[{key:'B'}],quota:{active:true}},
    syncView:noop,flushSettings:()=>saving.promise,post:async(op,args)=>{
      if(op==='draft'&&args.discard){discarded++;return {}}
      if(op==='draft')return loading.promise;
      sent++;return {text:'answer',model:'fake'};
    }});
  load('protection.js',env);
  $('guardTab').click=()=>switched++;
  $('pending').value='B';$('chatModel').value='a';$('compose').value='A';
  env.protectionView(env.data);
  assert.equal(switched,0);
  const loadDraft=$('loadDraft').onclick();
  await $('directSend').onclick();
  assert.equal(sent,0);
  loading.resolve({text:'B',plan:''});await loadDraft;
  assert.equal($('compose').value,'B');assert.equal(discarded,0);
  env.dirty=true;
  const first=$('directSend').onclick(),second=$('directSend').onclick();
  saving.resolve(true);await Promise.all([first,second]);
  assert.equal(sent,1);assert.equal(discarded,1);
}
async function testStandalone(){
  const env=view(),{$}=env,calls=[];
  Object.assign(env,{lang:'en',TextDecoder,data:{
    models:[{alias:'a',destination:'api',credentials:'configured'}],
    routes:{analyst:'a'},policy:{auto_open:0,mode:'economy'},drafts:[],quota:{}},
    syncView:noop,post:async(op,args)=>{
      calls.push({op,args});
      return {model:'sample',text:'answer'};
    }});
  load('protection.js',env);
  $('chatModel').value='a';
  $('compose').value='private';
  await $('directSend').onclick();
  $('compose').value='draft';
  $('singleTask').checked=true;
  $('singleTask').onchange();
  assert.equal($('compose').value,'');
  $('compose').value='isolated';
  $('attachments').accept='.csv';
  $('attachments').files=[{name:'input.csv',size:4,arrayBuffer:async()=>Buffer.from('x\n42')}];
  $('attachments').onchange();
  await $('directSend').onclick();
  assert.equal(calls[1].args.messages.length,1);
  assert(!calls[1].args.messages[0].includes('private'));
  assert(calls[1].args.messages[0].includes('input.csv'));
  assert.notEqual(calls[0].args.chat,calls[1].args.chat);
  $('singleTask').checked=false;
  $('singleTask').onchange();
  assert.equal($('compose').value,'draft');
}
(async()=>{await testCard();await testMerge();await testProtection();await testStandalone()})().catch(e=>{console.error(e);process.exitCode=1});
