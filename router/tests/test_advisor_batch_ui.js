// Item 159 F-13 (VM OpenWrt 24.10.8 without KVM): LuCI joins the RPC calls of one animation frame into one HTTP batch
// with one 20 s timeout (luci.js requestQueue / flushRequestQueue). The advisor (agent.py, 14-23 s on the slow VM) went in
// the same batch as status, so the whole batch timed out ("XHR request timed out") and the page never got a status.
// The page now declares the advisor call with nobatch (supported by rpc.declare in LuCI 21.02 to 24.10): it is always
// its own request, every other call keeps batching. Here a stub of LuCI's queue with a slow advisor proves status
// answers at once while the advisor is still running.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const page=fs.readFileSync('router/files/www/luci-static/resources/view/homensai-vpn/dashboard212.js','utf8');
const m=page.match(/function rpcCall\(method,params\)\{[^\n]*\n[^\n]*\n/);
assert(m,'rpcCall is in the built page');
assert(m[0].includes("nobatch:method==='advisor'"),'the advisor is declared nobatch');
// LuCI-like transport: batched calls of one frame share one request that ends when its slowest member ends
const sent=[];let frame=[];
const slow={advisor:20000,status:50};
function flush(){const batch=frame;frame=[];const t=Math.max(...batch.map(b=>slow[b.method]||10));sent.push({methods:batch.map(b=>b.method),t});
  batch.forEach(b=>b.done(t));}
const c={rpcBridgeLost:x=>x,rpc:{declare:spec=>function(){return new Promise(resolve=>{
  const call={method:spec.method,done:t=>resolve({method:spec.method,t})};
  if(spec.nobatch){sent.push({methods:[spec.method],t:slow[spec.method]||10});resolve({method:spec.method,t:slow[spec.method]});}
  else frame.push(call);});}}};
vm.createContext(c);vm.runInContext(m[0],c);
const answers=[];
c.rpcCall('advisor')().then(r=>answers.push(r));c.rpcCall('status')().then(r=>answers.push(r));c.rpcCall('inventory')().then(r=>answers.push(r));
flush();
setImmediate(()=>{
  assert.deepStrictEqual(sent.map(s=>s.methods),[['advisor'],['status','inventory']],'advisor alone, the rest batched');
  const status=answers.find(a=>a.method==='status');
  assert(status.t<20000,'status is not held by the slow advisor: '+status.t+' ms');
  assert(Buffer.byteLength(page)<=2000000,/* owner 18.11.2026: size bans lifted - only a runaway ceiling */ 'main page size bound: '+Buffer.byteLength(page));
  console.log('test_advisor_batch_ui OK');
});
