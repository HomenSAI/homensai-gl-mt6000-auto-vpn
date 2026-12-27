// a12-96 (review REVIEW-96-O2-UI): the page and its RPC path, on the SHIPPED page in a vm.
//  O2-01: behind the GL nginx /ubus/ answers 302 -> the GL login page (HTML 200) without the GL panel cookie; LuCI's probe took it for a
//         working path. A call that fails THAT way (no JSON-RPC reply / a parse error) moves the page once to LuCI's admin/ubus and is
//         repeated; when no path answers JSON the page says RPC-PATH-CLOSED (code + numeric code + decoding), never «first run»;
//         any other failure never moves the path.
//  O2-11: «module busy» (VPN-OWN-048) at «Give control back to GL» is asked again (up to 5 times every 2 s), then said as «busy, repeat»,
//         never as «control did not go back».
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {load,strip,ROOT}=require('./approved_page');
const ERRDB=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb.txt'),'utf8');
const ADMIN='/cgi-bin/luci/admin/ubus';
const flush=()=>new Promise(r=>setTimeout(r,30));

function page(answer){
  let base='/ubus',stored=null;
  const p=load({answers:{inventory:()=>answer(base)}});
  p.c.L.url=x=>'/cgi-bin/luci/'+x;
  p.c.L.require=n=>n==='session'?Promise.resolve({setLocalData:(k,v)=>{stored=[k,v];}}):Promise.reject(new Error(n));  // a13-157: as LuCI gives it (L.Session does not exist)
  p.c.rpc.getBaseURL=()=>base;
  p.c.rpc.setBaseURL=u=>{base=u;};
  p.T.ERRDB(ERRDB);
  return {p,base:()=>base,stored:()=>stored};
}
const HTML_REPLY=()=>{throw new Error('RPC call to homensai-vpn/inventory failed with error SyntaxError: Unexpected token < in JSON at position 0');};

(async()=>{
  // (1) /ubus/ gives the GL login page, admin/ubus answers: the call is repeated there, the path stays switched
  {
    const x=page(b=>b===ADMIN?{profiles:[],servers:[],settings:{}}:HTML_REPLY());
    const r=await x.p.T.rpcCall('inventory')();
    assert.deepStrictEqual(r,{profiles:[],servers:[],settings:{}});
    assert.equal(x.base(),ADMIN);
    assert.deepStrictEqual(x.stored(),['rpcBaseURL',ADMIN]);
    assert.equal(x.p.T.rpcPath().state,'switched');
    const calls=x.p.calls.filter(c=>c.method==='inventory').length;
    assert.equal(calls,2,'one failed call on /ubus/, one repeated on admin/ubus');
  }
  // (2) no path answers JSON: RPC-PATH-CLOSED with its numeric code and decoding instead of the «first run» text
  {
    const x=page(()=>HTML_REPLY());
    await assert.rejects(x.p.T.rpcCall('inventory')());
    await assert.rejects(x.p.T.rpcCall('inventory')());
    assert.equal(x.p.T.rpcPath().state,'closed');
    x.p.T.HV.inv={error:'RPC-INVENTORY-UNAVAILABLE',settings:{},profiles:[],servers:[]};
    for(const lang of ['ru','en']){
      x.p.T.setLocale(lang);
      const h=x.p.T.noticesHTML();
      assert.ok(/data-rpc-path/.test(h)&&/VPN-RPC-040 \(005-006-040\) RPC-PATH-CLOSED — /.test(strip(h)),h);
      assert.ok(!/data-first-run-wait/.test(h),'never «first run» when the RPC path is closed');
    }
  }
  // (3) another failure (the router does not answer at all) never moves the path; the «first run» text stays for it
  {
    const x=page(()=>{throw new Error('XHR request timed out');});
    await assert.rejects(x.p.T.rpcCall('inventory')());
    assert.equal(x.base(),'/ubus');
    assert.equal(x.p.T.rpcPath().state,'auto');
    x.p.T.HV.inv={error:'RPC-INVENTORY-UNAVAILABLE',settings:{},profiles:[],servers:[]};
    assert.ok(/data-first-run-wait/.test(x.p.T.noticesHTML()));
  }
  // (4) O2-11: VPN-OWN-048 at the return to GL - asked again, then «busy, repeat», never «control did not go back»
  for(const okAt of [3,99]){
    let n=0;
    const p=load({answers:{ownvpn:()=>{n++;return n>=okAt?{code:'VPN-OWN-163',done:true}:{code:'VPN-OWN-048',done:false};},
      ownvpn_status:()=>({mode:'on',settings:{}})}});
    p.c.setTimeout=fn=>setTimeout(fn,0);
    p.T.ERRDB(ERRDB);
    p.T.ovReturnAsk({action:'restore'});
    const ask=p.modals[p.modals.length-1];
    const btn=(ask.buttons||[]).filter(b=>typeof b.fn==='function')[0];
    assert.ok(btn,'the return question has its button');
    btn.fn(null);
    for(let i=0;i<20;i++)await flush();
    const titles=p.modals.map(m=>m.title||'');
    if(okAt===3){
      assert.equal(n,3,'asked again after two «busy» answers');
      assert.ok(!titles.some(x=>/занят/.test(x)),titles.join(' | '));  // (what follows the accepted return is the poll's business)
    }else{
      assert.equal(n,6,'the first press + 5 repeats');
      assert.ok(titles.some(x=>/Модуль занят: повторите/.test(x)),titles.join(' | '));
      assert.ok(!titles.some(x=>/не вернулось/.test(x)),titles.join(' | '));
    }
  }
  console.log('test_a1296_rpc_path_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
