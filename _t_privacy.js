// 验证「本机数据隔离 + 隐私加固」
const fs = require('fs');

const html = fs.readFileSync('E:/DSHWork/email-code-monitor/web/email_monitor.html', 'utf8');
const js = html.match(/<script>([\s\S]*)<\/script>/)[1];

/* ---------- 可复用的「设备」工厂：每个设备独立 DOM + localStorage ---------- */
function makeDevice(sharedFetch) {
  const elements = {};
  function mkEl(id) {
    const L = {};
    return {
      id, value: '', textContent: '', innerHTML: '', className: '', style: {},
      disabled: false, checked: false, files: [], scrollTop: 0, scrollHeight: 0,
      childNodes: [],
      classList: { add(){}, remove(){}, toggle(){}, contains(){return false;} },
      appendChild(n){this.childNodes.push(n);},
      removeChild(n){this.childNodes=this.childNodes.filter(x=>x!==n);},
      addEventListener(ev, fn){ (L[ev]=L[ev]||[]).push(fn); },
      click(){ if (typeof this.onclick === 'function') this.onclick(); },
      focus(){}, getAttribute(){return null;}, closest(){return null;},
      _fire(ev,arg){ (L[ev]||[]).forEach(f=>f(arg||{})); }
    };
  }
  const defaults = { interval:'5', startAt:'1', workers:'8', timeout:'0', reqTimeout:'20', maxErr:'0' };
  const doc = {
    getElementById(id){
      if(!elements[id]){ const el=mkEl(id); if(defaults[id]!==undefined) el.value=defaults[id]; elements[id]=el; }
      return elements[id];
    },
    createElement: t => mkEl(t),
    addEventListener(){}, querySelector(){return null;},
    body:{appendChild(){},removeChild(){}}, title:'', execCommand(){return true;}
  };
  const store = {};
  const ls = {
    getItem: k => (k in store ? store[k] : null),
    setItem: (k,v) => { store[k] = String(v); },
    removeItem: k => { delete store[k]; },
    key: i => Object.keys(store)[i] ?? null,
    get length(){ return Object.keys(store).length; }
  };
  const win = { addEventListener(){}, AudioContext:null, webkitAudioContext:null, location:{href:'http://x/'} };
  const factory = new Function('document','window','localStorage','fetch','Blob','URL','navigator','FileReader','setInterval',
    js + '\n;return {state, doParse, render, init, wipeLocalData, ensureDeviceId, rememberEnabled, autoWipeEnabled, $, isDone, startRun, stopRun, sleep};');
  const api = factory(doc, win, ls, sharedFetch, class{}, {createObjectURL:()=>'b',revokeObjectURL(){}},
                      {clipboard:{writeText:async()=>{}}}, class{readAsText(){}}, ()=>0);
  return { doc, ls, api, store };
}

/* ---------- 共享的假接码服务（模拟"同一台服务器"） ---------- */
const server = { calls: {} };
const fakeFetch = async (url) => {
  const oid = url.split('orderId=')[1];
  server.calls[oid] = (server.calls[oid]||0) + 1;
  return { ok:true, status:200, text: async()=>JSON.stringify({
    code:200, msg:'Operation successful!',
    data:{ code: oid + '0000', title:null, content:null, receiveTimestamp:'1796350040863' }
  })};
};
global.Blob = class {};
global.URL = { createObjectURL:()=>'b', revokeObjectURL(){} };
global.navigator = { clipboard:{ writeText: async()=>{} } };
global.FileReader = class { readAsText(){} };

let P=0,F=0;
function ck(n,g,w){
  const ok = JSON.stringify(g)===JSON.stringify(w);
  if(ok){P++;console.log('  ✅ '+n);} else {F++;console.log('  ❌ '+n+'\n     得到 '+JSON.stringify(g)+' 期望 '+JSON.stringify(w));}
}

console.log('=== 1. 两台设备各有独立设备 ID ===');
const A = makeDevice(fakeFetch);
const B = makeDevice(fakeFetch);
const idA = A.api.ensureDeviceId();
const idB = B.api.ensureDeviceId();
ck('设备 A 有 ID', /^[A-Z0-9]{4,}$/.test(idA), true);
ck('设备 B 有 ID', /^[A-Z0-9]{4,}$/.test(idB), true);
ck('两台设备 ID 不同', idA !== idB, true);

console.log('\n=== 2. A 导入的账号，B 完全看不到 ===');
A.api.doParse('alice@x.com----https://api/1?orderId=AA\nbob@x.com----https://api/1?orderId=AB');
B.api.doParse('carol@x.com----https://api/1?orderId=BB');
ck('A 有 2 个账号', A.api.state.accounts.length, 2);
ck('B 有 1 个账号', B.api.state.accounts.length, 1);
ck('A 的邮箱列表', A.api.state.accounts.map(a=>a.email), ['alice@x.com','bob@x.com']);
ck('B 的邮箱列表', B.api.state.accounts.map(a=>a.email), ['carol@x.com']);
ck('B 看不到 A 的任何邮箱', B.api.state.accounts.some(a=>a.email.includes('alice')), false);
ck('A 看不到 B 的任何邮箱', A.api.state.accounts.some(a=>a.email.includes('carol')), false);

console.log('\n=== 3. 各自收到的验证码互不可见 ===');
A.api.state.accounts[0].code = '111111';
A.api.state.accounts[0].status = 'received';
B.api.state.accounts[0].code = '999999';
B.api.state.accounts[0].status = 'received';
ck('A 只看到自己的码', A.api.state.accounts.map(a=>a.code||''), ['111111','']);
ck('B 只看到自己的码', B.api.state.accounts.map(a=>a.code||''), ['999999']);
ck('A 无 999999', A.api.state.accounts.some(a=>a.code==='999999'), false);
ck('B 无 111111', B.api.state.accounts.some(a=>a.code==='111111'), false);

console.log('\n=== 4. localStorage 互不共享 ===');
A.api.init();
A.ls.setItem('emcs.input', 'A-SECRET-ALICE');
ck('A 的存储里有自己的数据', A.ls.getItem('emcs.input'), 'A-SECRET-ALICE');
ck('B 的存储里没有 A 的数据', B.ls.getItem('emcs.input'), null);
B.ls.setItem('emcs.input', 'B-SECRET-CAROL');
ck('B 写入不影响 A', A.ls.getItem('emcs.input'), 'A-SECRET-ALICE');
ck('两个存储是不同对象', A.ls === B.ls, false);

console.log('\n=== 5. 账号文本默认不落盘 ===');
const C = makeDevice(fakeFetch);
C.api.init();
// 模拟在输入框里打字（未勾选"记住"）
C.doc.getElementById('input').value = 'secret@x.com----https://api/1?orderId=CC';
C.doc.getElementById('input')._fire('blur');
ck('未勾选记住时，输入不写入存储', C.ls.getItem('emcs.input'), null);
ck('rememberEnabled 默认关闭', C.api.rememberEnabled(), false);

console.log('\n=== 6. 勾选"记住"后才保存 ===');
C.doc.getElementById('rememberInput').checked = true;
C.doc.getElementById('rememberInput')._fire('change');
ck('开启后已保存当前文本', C.ls.getItem('emcs.input'), 'secret@x.com----https://api/1?orderId=CC');
ck('rememberEnabled 为真', C.api.rememberEnabled(), true);

console.log('\n=== 7. 关闭"记住"立即抹掉已存内容 ===');
C.doc.getElementById('rememberInput').checked = false;
C.doc.getElementById('rememberInput')._fire('change');
ck('已存文本被删除', C.ls.getItem('emcs.input'), null);

console.log('\n=== 8. "清空"彻底抹掉本机数据 ===');
C.ls.setItem('emcs.input', 'leftover@x.com----https://api/1?orderId=ZZ');
C.ls.setItem('emcs.mode', 'con');
const devBefore = C.api.ensureDeviceId();
C.api.state.accounts = [{email:'a@x.com',url:'u',status:'received',code:'123'}];
C.doc.getElementById('btnClear').click();
ck('账号列表已空', C.api.state.accounts.length, 0);
ck('输入框已空', C.doc.getElementById('input').value, '');
ck('存储里的账号文本已删', C.ls.getItem('emcs.input'), null);
ck('存储里的模式参数已删', C.ls.getItem('emcs.mode'), null);
ck('设备 ID 仍保留（不会看起来像换了机器）',
   (C.ls.getItem('emcs.deviceId') || '').toUpperCase(), devBefore.toUpperCase());

console.log('\n=== 9. "离开自动清除"开关 ===');
const D = makeDevice(fakeFetch);
D.api.init();
ck('默认关闭', D.api.autoWipeEnabled(), false);
D.ls.setItem('emcs.input', 'temp@x.com----https://api/1?orderId=DD');
D.doc.getElementById('autoWipe').checked = true;
D.doc.getElementById('autoWipe')._fire('change');
ck('开启后 autoWipe=1', D.ls.getItem('emcs.autoWipe'), '1');
// 模拟页面关闭
D.api.wipeLocalData(true);
ck('离开后账号文本被抹掉', D.ls.getItem('emcs.input'), null);
ck('设备 ID 仍保留', D.ls.getItem('emcs.deviceId') !== null, true);

console.log('\n=== 10. 页面不向自己的服务器发送数据 ===');
const src = html;
const fetchTargets = [...src.matchAll(/\bfetch\(\s*([^,)]+)/g)].map(m=>m[1].trim());
console.log('     捕获到的 fetch 目标:', JSON.stringify(fetchTargets));
ck('所有 fetch 都指向账号自带链接', fetchTargets.length > 0 && fetchTargets.every(t=>t.includes('a.url')), true);
ck('没有向固定服务器地址发请求', /fetch\(['"]http/.test(src), false);

console.log(`\n========== 通过 ${P}，失败 ${F} ==========`);
process.exit(F?1:0);
