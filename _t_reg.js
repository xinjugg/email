// 回归：确认隐私改动没有破坏接码/重取等原有功能
const fs = require('fs');
const html = fs.readFileSync('E:/DSHWork/email-code-monitor/web/email_monitor.html', 'utf8');
const js = html.match(/<script>([\s\S]*)<\/script>/)[1];

const elements = {};
function mkEl(id) {
  const L = {};
  return {
    id, value:'', textContent:'', innerHTML:'', className:'', style:{},
    disabled:false, checked:false, files:[], scrollTop:0, scrollHeight:0, childNodes:[],
    classList:{ add(){}, remove(){}, toggle(){}, contains(){return false;} },
    appendChild(n){this.childNodes.push(n);},
    removeChild(n){this.childNodes=this.childNodes.filter(x=>x!==n);},
    addEventListener(ev,fn){ (L[ev]=L[ev]||[]).push(fn); },
    click(){ if(typeof this.onclick==='function') this.onclick(); },
    focus(){}, getAttribute(){return null;}, closest(){return null;},
    _fire(ev,arg){ (L[ev]||[]).forEach(f=>f(arg||{})); }
  };
}
const defaults = { interval:'0.1', startAt:'1', workers:'2', timeout:'0', reqTimeout:'20', maxErr:'0' };
global.document = {
  getElementById(id){
    if(!elements[id]){ const el=mkEl(id); if(defaults[id]!==undefined) el.value=defaults[id]; elements[id]=el; }
    return elements[id];
  },
  createElement:t=>mkEl(t), addEventListener(){}, querySelector(){return null;},
  body:{appendChild(){},removeChild(){}}, title:'', execCommand(){return true;}
};
global.window = { addEventListener(){}, AudioContext:null, webkitAudioContext:null, location:{href:'http://x/'} };
const store = {};
global.localStorage = { getItem:k=>(k in store?store[k]:null), setItem:(k,v)=>{store[k]=String(v);}, removeItem:k=>{delete store[k];}, key:i=>Object.keys(store)[i]??null, get length(){return Object.keys(store).length;} };
global.Blob = class {};
global.URL = { createObjectURL:()=>'b', revokeObjectURL(){} };
global.navigator = { clipboard:{ writeText: async()=>{} } };
global.FileReader = class { readAsText(){} };
global.setInterval = () => 0;

const server = { calls:{} };
global.fetch = async (url) => {
  const oid = url.split('orderId=')[1];
  server.calls[oid] = (server.calls[oid]||0)+1;
  const n = server.calls[oid];
  const p = server.plan && server.plan[oid];
  const r = typeof p === 'function' ? p(n) : (p || {k:'wait'});
  let body;
  if (r.k==='code') body = {code:200,msg:'ok',data:{code:r.v,title:null,content:null,receiveTimestamp:'1796350040863'}};
  else if (r.k==='invalid') body = {code:403,msg:'no longer valid',data:null};
  else body = {code:401,msg:'Waiting to receive verification code',data:null};
  return { ok:true, status:200, text: async()=>JSON.stringify(body) };
};
server.plan = {};

const factory = new Function('document','window','localStorage','fetch','Blob','URL','navigator','FileReader','setInterval',
  js + '\n;return {state, startRun, stopRun, doParse, setMode, sleep, isDone, isInvalid, isWaiting, extractCode, doRefetch, render};');
const api = factory(document, window, global.localStorage, global.fetch, Blob, URL, navigator, FileReader, ()=>0);

let P=0,F=0;
function ck(n,g,w){ const ok=JSON.stringify(g)===JSON.stringify(w); if(ok){P++;console.log('  ✅ '+n);} else {F++;console.log('  ❌ '+n+'\n     得到 '+JSON.stringify(g)+' 期望 '+JSON.stringify(w));} }
function reset(ids){
  api.state.runToken++; api.state.running=false;
  api.state.refetchReq=null; api.state.refetchBusy.clear();
  api.doParse(ids.map(o=>`${o.toLowerCase()}@x.com----https://x/1?orderId=${o}`).join('\n'));
  server.calls={}; server.plan={};
}

(async()=>{
  console.log('=== 1. 判定函数 ===');
  ck('403 失效', api.isInvalid({code:403,msg:'x',data:null}), true);
  ck('401 等待', api.isWaiting({code:401,msg:'Waiting',data:null}), true);
  ck('200+码 收到', api.isWaiting({code:200,msg:'ok',data:{code:'123456'}}), false);
  ck('取码', api.extractCode({code:200,msg:'ok',data:{code:'654321'}}), '654321');

  console.log('\n=== 2. 串行正常收码 ===');
  reset(['T1','T2','T3']);
  api.setMode('seq');
  server.plan = { T1:{k:'code',v:'111111'}, T2:{k:'code',v:'222222'}, T3:{k:'code',v:'333333'} };
  await api.startRun(); await api.sleep(400);
  ck('全部收到', api.state.accounts.map(a=>a.status), ['received','received','received']);
  ck('码正确', api.state.accounts.map(a=>a.code), ['111111','222222','333333']);

  console.log('\n=== 3. 跳过 ===');
  reset(['K1','K2','K3']);
  api.setMode('seq');
  server.plan = { K1:{k:'wait'}, K2:{k:'code',v:'222222'}, K3:{k:'wait'} };
  api.startRun(); await api.sleep(350);
  api.state.skipRequested = true;
  await api.sleep(600);
  ck('K1 被跳过', api.state.accounts[0].status, 'skipped');
  api.stopRun(); await api.sleep(300);

  console.log('\n=== 4. 暂停后标记待继续 ===');
  reset(['P1','P2']);
  api.setMode('seq');
  server.plan = { P1:{k:'wait'}, P2:{k:'wait'} };
  api.startRun(); await api.sleep(400);
  api.stopRun(); await api.sleep(300);
  ck('当前邮箱 pending', api.state.accounts[0].status, 'pending');
  ck('note 已暂停', api.state.accounts[0].note, '已暂停');

  console.log('\n=== 5. 失效识别 ===');
  reset(['I1']);
  api.setMode('seq');
  server.plan = { I1:{k:'invalid'} };
  await api.startRun(); await api.sleep(300);
  ck('标记 invalid', api.state.accounts[0].status, 'invalid');

  console.log('\n=== 6. 并发模式 ===');
  reset(['C1','C2','C3']);
  api.setMode('con');
  server.plan = { C1:{k:'code',v:'111111'}, C2:{k:'code',v:'222222'}, C3:{k:'code',v:'333333'} };
  await api.startRun(); await api.sleep(400);
  ck('并发全收到', api.state.accounts.map(a=>a.status), ['received','received','received']);

  console.log('\n=== 7. 重取验证码（新码校验）===');
  reset(['R1']);
  api.setMode('con');
  const acc = api.state.accounts[0];
  acc.status='received'; acc.code='111111';
  server.plan = { R1:{k:'code',v:'222222'} };
  api.doRefetch(0);
  for(let i=0;i<100 && acc.code!=='222222'; i++) await api.sleep(50);
  ck('重取成功换新码', acc.code, '222222');
  ck('note 标记重新获取', acc.note, '重新获取');

  console.log('\n=== 8. 表格渲染（含操作列）===');
  reset(['G1']);
  api.state.accounts[0].status='received'; api.state.accounts[0].code='111111';
  api.render();
  const t = document.getElementById('tbody').innerHTML;
  ck('有重取按钮', t.includes('data-refetch'), true);
  ck('8 列（含操作）', (t.match(/<td/g)||[]).length, 8);

  console.log(`\n========== 通过 ${P}，失败 ${F} ==========`);
  process.exit(F?1:0);
})();
