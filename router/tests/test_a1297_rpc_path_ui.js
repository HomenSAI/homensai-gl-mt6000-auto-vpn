// a12-97 (review private/fix-a1270/CRITIC-96-B.ru.md), on the SHIPPED page in a vm:
//  B-01 every page read takes the admin/ubus fallback - also the LuCI load() and the boot (legacy statusRpc / inventoryCall): an owner signed
//       in only through LuCI behind the GL nginx (/ubus/ answers the GL login page) gets the page at once, not «first run» / RPC-PATH-CLOSED;
//  B-02 a call of the same batch that went to the OLD path is repeated on the new one; 'closed' only when admin/ubus itself fails that way;
//  B-03 a JSON-RPC error of rpcd (-32002 / -32000) is not a closed path;
//  B-04 a write is repeated only when its reply was an HTML page (it never reached rpcd); an ambiguous failure of a write is not repeated;
//  B-08 «Вернуть управление GL» while the module lock is busy says «модуль занят, повтор n/5» (switch, toast, window), never a silent wait.
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {load,strip,ROOT}=require('./approved_page');
const {makeDoc}=require('./mini_dom');
const ERRDB=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb.txt'),'utf8');
const ACL=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/share/rpcd/acl.d/luci-app-homensai-vpn.json'),'utf8'));
const ADMIN='/cgi-bin/luci/admin/ubus';
const flush=()=>new Promise(r=>setTimeout(r,30));
const HTML=m=>{throw new Error('RPC call to homensai-vpn/'+m+' failed with error SyntaxError: Unexpected token \'<\', "<!DOCTYPE "... is not valid JSON');};
const NOREPLY=m=>{throw new Error('No related RPC reply');};
const JSONRPC=m=>{throw new Error('RPC call to homensai-vpn/'+m+' failed with error -32002: Access denied');};

/* a page whose router answers through `route(method, base, real)`: real() is the fixture answer */
function page(route,opts){
  let base='/ubus';const sent=[];let P=null;
  const real={};
  const wrap=m=>args=>{sent.push([m,base]);return route(m,base,()=>real[m](args));};
  const answers={};
  for(const m of ['inventory','status','ownvpn_status','ownvpn','telegram_test','history','advisor'])answers[m]=wrap(m);
  P=load(Object.assign({answers},opts||{}));
  real.inventory=()=>P.inventory;real.status=()=>P.status;real.ownvpn_status=()=>({mode:'off',settings:{}});real.ownvpn=()=>({done:true,code:'VPN-OWN-163'});
  real.telegram_test=()=>({accepted:true,code:'TELEGRAM-TEST-DELIVERED'});real.history=()=>({});real.advisor=()=>({});
  P.c.L.url=x=>'/cgi-bin/luci/'+x;
  P.c.L.Session={setLocalData(){}};
  P.c.rpc.getBaseURL=()=>base;
  P.c.rpc.setBaseURL=u=>{base=u;};
  P.T.ERRDB(ERRDB);
  return Object.assign(P,{base:()=>base,sent});
}
/* the page booted into the mini DOM with what load() returned */
async function boot(P,data){
  const doc=makeDoc(),c=P.c;c.document=doc;c.history={replaceState(){}};
  const root=doc.createElement('div');doc.root.appendChild(root);
  c.HVX.boot(root,data);await flush();
  return root;
}

(async()=>{
  // ---------- B-05 contract: the page's read list is the ACL «read» list ----------
  {
    const P=page((m,b,real)=>real());
    assert.deepStrictEqual(Object.keys(P.T.RPC_READS).sort(),ACL['luci-app-homensai-vpn'].read.ubus['homensai-vpn'].slice().sort(),'RPC_READS = the ACL read methods');
  }
  // ---------- B-01: LuCI load() + boot when /ubus/ answers the GL login page ----------
  for(const lang of ['ru','en']){
    const P=page((m,b,real)=>b===ADMIN?real():HTML(m),{lang});
    const data=await P.view.load();
    assert(data[0]&&!data[0].error&&Array.isArray(data[0].profiles),lang+' B-01: load() read the settings through admin/ubus');
    assert(data[1]&&!data[1].rpc_error,lang+' B-01: load() read the status through admin/ubus');
    assert.equal(P.base(),ADMIN);assert.equal(P.T.rpcPath().state,'switched');
    for(const m of ['inventory','status']){
      const s=P.sent.filter(x=>x[0]===m);
      // the first read meets the closed /ubus/ and is repeated on admin/ubus; a read that leaves after the move goes there at once
      const ok=s.length===2&&s[0][1]==='/ubus'&&s[1][1]===ADMIN||s.length===1&&s[0][1]===ADMIN&&m!=='inventory';
      assert(ok,lang+' B-01: '+m+' at most once on /ubus/, then on admin/ubus: '+JSON.stringify(s));
    }
    const root=await boot(P,data);
    const h=root.innerHTML;
    assert(!/data-first-run-wait/.test(h)&&!/data-rpc-path/.test(h),lang+' B-01: no «first run» and no RPC-PATH-CLOSED after boot');
    // the poll / refresh after the boot go straight to admin/ubus
    const before=P.sent.length;await P.T.refreshNow();
    assert(P.sent.slice(before).filter(x=>x[0]==='status').every(x=>x[1]===ADMIN),lang+' B-01: later reads use admin/ubus');
  }
  // ---------- B-01: no path answers JSON: load() and boot say RPC-PATH-CLOSED (code + numeric code + decoding) ----------
  {
    const P=page((m)=>HTML(m));
    P.c.setTimeout=fn=>setTimeout(fn,0);  // loadInventory's own two repeats (250 / 500 ms)
    const data=await P.view.load();
    assert(data[0].error==='RPC-INVENTORY-UNAVAILABLE','B-01: no settings could be read');
    assert.equal(P.T.rpcPath().state,'closed','B-01: closed only after admin/ubus failed too');
    assert.equal(data[1].rpc_error,'RPC-PATH-CLOSED','B-01: the status of load() carries RPC-PATH-CLOSED');
    P.T.HV.inv={error:'RPC-INVENTORY-UNAVAILABLE',settings:{},profiles:[],servers:[]};
    assert(/VPN-RPC-040 \(005-006-040\) RPC-PATH-CLOSED — /.test(strip(P.T.noticesHTML())),'B-01: the notice is code + numeric code + decoding');
  }
  // ---------- B-02: calls of one batch sent to the old path while another call moved the page ----------
  {
    const P=page((m,b,real)=>b===ADMIN?real():HTML(m));
    const a=P.T.rpcCall('ownvpn_status')(),b=P.T.rpcCall('inventory')(),c=P.T.rpcCall('status')();  // one frame: all three leave on /ubus/
    const r=await Promise.all([a,b,c]);
    assert(r.every(x=>x&&typeof x==='object'),'B-02: every call of the batch got its answer on admin/ubus');
    assert.equal(P.T.rpcPath().state,'switched','B-02: never «closed» because a sibling call had already moved the page');
    assert.deepStrictEqual(P.sent.filter(x=>x[1]==='/ubus').map(x=>x[0]).sort(),['inventory','ownvpn_status','status']);
    assert.deepStrictEqual(P.sent.filter(x=>x[1]===ADMIN).map(x=>x[0]).sort(),['inventory','ownvpn_status','status']);
  }
  // ---------- a13-157 (owner 27.12, port 80): LuCI's batch keeps the path of its own probe whatever rpc.setBaseURL says ----------
  for(const reload of [true,false]){
    const P=page((m,b,real)=>real()),c=P.c,inner=c.rpc.declare,store={},went=[];let loads=0;
    c.rpc.declare=spec=>{const f=inner(spec);return (...a)=>{const to=spec.nobatch?c.rpc.getBaseURL():'/ubus/';went.push([spec.method,to]);
      return to===ADMIN?f(...a):Promise.reject(new Error('No related RPC reply'));};};
    c.L.require=n=>Promise.resolve(n==='session'?{setLocalData:(k,v)=>{store[k]=v;},getLocalData:k=>store[k]===undefined?null:store[k]}:null);
    c.performance={now:()=>reload?900:60000};
    c.window.location.reload=()=>{loads++;};
    assert.equal((await P.T.rpcCall('ownvpn_status')()).mode,'off','157: the repeat goes by itself to admin/ubus');
    await Promise.all([P.T.rpcCall('status')(),P.T.rpcCall('inventory')()]);
    await flush();
    assert.deepStrictEqual(went.map(x=>x[1]),['/ubus/',ADMIN,ADMIN,ADMIN],'157: one failed call, later ones never in the batch');
    assert.equal(P.T.rpcPath().state,'switched','157: never RPC-PATH-CLOSED');
    assert.equal(store.rpcBaseURL,ADMIN,'157: LuCI finds the path after a reload');
    assert.equal(loads,reload?1:0,'157: opened anew once right after opening, never under the owner\'s hands');
    c.rpc.setBaseURL('/ubus/');await P.T.rpcCall('status')().catch(()=>{});await flush();
    assert.equal(loads,reload?1:0,'157: never a second reload');
  }
  // ---------- B-03: a JSON-RPC error of rpcd is not a closed path ----------
  {
    const P=page((m)=>JSONRPC(m));
    await assert.rejects(P.T.rpcCall('status')());
    await assert.rejects(P.T.rpcCall('status')());
    assert.equal(P.base(),'/ubus','B-03: the path is not moved by -32002');
    assert.equal(P.T.rpcPath().state,'auto','B-03: never RPC-PATH-CLOSED for a JSON-RPC error');
    assert.equal(P.sent.length,2,'B-03: not repeated');
    P.T.HV.inv={error:'RPC-INVENTORY-UNAVAILABLE',settings:{},profiles:[],servers:[]};
    assert(/data-first-run-wait/.test(P.T.noticesHTML())&&!/data-rpc-path/.test(P.T.noticesHTML()),'B-03: «first run» stays');
    // on admin/ubus already: a JSON-RPC error there does not close it either
    const Q=page((m,b)=>b===ADMIN?JSONRPC(m):HTML(m));
    await assert.rejects(Q.T.rpcCall('status')());
    assert.equal(Q.base(),ADMIN);assert.equal(Q.T.rpcPath().state,'switched','B-03: admin/ubus answered (with an error): not closed');
  }
  // ---------- B-04: writes are repeated only after an HTML reply ----------
  {
    const P=page((m,b,real)=>b===ADMIN?real():NOREPLY(m));
    await assert.rejects(P.T.rpcCall('telegram_test')(),'B-04: an ambiguous failure of a write rejects like a lost answer');
    assert.deepStrictEqual(P.sent.filter(x=>x[0]==='telegram_test').map(x=>x[1]),['/ubus'],'B-04: the write is NOT repeated');
    assert.equal(P.base(),ADMIN,'B-04: the path is moved for the next calls');
    const ok=await P.T.rpcCall('telegram_test')();
    assert(ok&&ok.accepted===true,'B-04: the next press goes to admin/ubus');
    // a read with the same ambiguous failure is repeated
    const R=page((m,b,real)=>b===ADMIN?real():NOREPLY(m));
    assert((await R.T.rpcCall('ownvpn_status')()).mode==='off','B-04: a read is repeated');
    // a write whose reply was an HTML page never reached rpcd: repeated once
    const H=page((m,b,real)=>b===ADMIN?real():HTML(m));
    const w=await H.T.rpcCall('ownvpn',['action','version'])('restore',0);
    assert(w&&w.done===true,'B-04: an HTML reply of a write is repeated on admin/ubus');
    assert.deepStrictEqual(H.sent.filter(x=>x[0]==='ownvpn').map(x=>x[1]),['/ubus',ADMIN]);
  }
  // ---------- B-08: «Вернуть управление GL» while the module lock is busy ----------
  for(const lang of ['ru','en']){
    let n=0;const lines=[],bands=[];
    const P=page((m,b,real)=>m==='ownvpn'?(++n>=4?{code:'VPN-OWN-163',done:true}:{code:'VPN-OWN-048',done:false}):m==='ownvpn_status'?{mode:'on',settings:{}}:real(),{lang});
    P.c.setTimeout=fn=>setTimeout(fn,0);
    P.T.ovReturnAsk({action:'restore',progress:(line,k)=>{lines.push([k,line]);bands.push(P.T.B.ovset());}});
    const ask=P.modals[P.modals.length-1];
    (ask.buttons||[]).filter(b=>typeof b.fn==='function')[0].fn(null);
    for(let i=0;i<20;i++)await flush();
    assert.deepStrictEqual(lines.map(x=>x[0]),[1,2,3],lang+' B-08: each repeat is reported');
    const re=lang==='ru'?/^Модуль занят, повтор (\d)\/5 — VPN-OWN-048 \(005-015-048\) — /:/^The module is busy, repeat (\d)\/5 - VPN-OWN-048 \(005-015-048\) — /;
    assert(lines.every(x=>re.test(x[1])),lang+' B-08: «модуль занят, повтор n/5» + code + numeric code + decoding: '+lines.map(x=>x[1]).join(' | '));
    assert(bands.every((h,i)=>h.includes('data-ov-busy')&&strip(h).includes(lang==='ru'?'повтор '+(i+1)+'/5':'repeat '+(i+1)+'/5')),lang+' B-08: the switch shows the repeat');
    assert(P.toasts.filter(x=>re.test(x)).length===3,lang+' B-08: a toast per repeat');
    assert(!P.T.OVT.retry,lang+' B-08: the repeat counter is cleared after the answer');
  }
  console.log('test_a1297_rpc_path_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
