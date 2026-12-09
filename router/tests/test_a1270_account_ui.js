// a12-70 (owner 22.11.2026: the VPN account is shared with the owner's other devices; every behaviour follows a user setting):
// Settings → Channels carries «Лимит подключений аккаунта» (account_sessions_limit 1..50, default 10), «Занято другими
// устройствами» (account_sessions_other 0..50, default 0) and the AUTH_FAILED threshold (server_auth_fails 1..10, default 3),
// each saved at once through setup_response as a number; «Servers» shows «Подключения аккаунта: занято N из M» from
// status.server_pick.accounts with ours and the other devices separately, ACCOUNT-SESSION-BUDGET-FULL at the limit and
// ACCOUNT-SESSION-LIMIT-SUSPECTED while status.server_pick.account_limit is published, each with the database code, the
// numeric code and the RU/EN decoding; the Help topic «account-sessions» explains both settings.
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {load,ROOT,app}=require('./approved_page');
const errdb=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb.txt'),'utf8');
const flush=()=>new Promise(r=>setTimeout(r,30));
const ACC=(sessions,other,limit)=>({account:'nordvpn',wireguard:sessions-1,openvpn:1,sessions,other,used:sessions+other,limit});
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    const p=load({lang});
    p.c.fetch=()=>Promise.resolve({ok:true,text:()=>Promise.resolve(errdb)});
    // settings: three selects with the defaults of the router
    const set=p.T.settingsA();
    for(const [k,label,def] of [['accLim',ru?'Лимит подключений аккаунта':'Account connection limit',10],['accOther',ru?'Занято другими устройствами':'Used by other devices',0],
                                ['authK',ru?'Исключать сервер после отказов во входе подряд (AUTH_FAILED)':'Exclude a server after sign-in refusals in a row (AUTH_FAILED)',3]]){
      assert(set.includes('data-set="'+k+'"')&&set.includes(label),lang+' setting '+k+' present');
      assert(new RegExp('id="s-'+k+'"[^>]*>(?:(?!</select>).)*<option value="'+def+'" selected>').test(set),lang+' default of '+k+' is '+def);
    }
    assert(set.includes(ru?'Роутер их не видит — укажите сами':'The router cannot see them - set the number yourself'),lang+' help text of the other devices');
    assert(set.includes('data-b="acct"'),lang+' the widget sits under the settings too');
    // widget: no data
    p.status.server_pick={time:1,enabled:true,tunnels:[]};p.T.snap();
    let h=p.T.B.acct();
    assert(h.includes(ru?'наших — нет данных от роутера':'ours - no data from the router yet'),lang+' no data');
    // widget: the stand (5 ours + 3 other of 10)
    p.status.server_pick={time:1,enabled:true,tunnels:[],accounts:[ACC(5,3,10)]};p.T.snap();
    h=p.T.B.acct();
    assert(h.includes(ru?'занято 8 из 10':'used 8 of 10')&&h.includes('chip ok'),lang+' used 8 of 10 '+h);
    assert(h.includes((ru?'наши: ':'ours: ')+'5 (WireGuard 4, OpenVPN 1)')&&h.includes((ru?'другие устройства: ':'other devices: ')+'3'),lang+' ours and other separately');
    assert(!h.includes('ACCOUNT-SESSION'),lang+' no code below the limit');
    // one free: near (warn)
    p.status.server_pick.accounts=[ACC(6,3,10)];p.T.snap();h=p.T.B.acct();
    assert(h.includes('chip warn')&&h.includes(ru?'Свободно одно подключение':'One connection free'),lang+' near the limit');
    // full: ACCOUNT-SESSION-BUDGET-FULL with code + numeric + decoding
    p.status.server_pick.accounts=[ACC(7,3,10)];p.T.snap();h=p.T.B.acct();
    assert(h.includes('chip bad')&&h.includes(ru?'занято 10 из 10':'used 10 of 10'),lang+' full');
    await flush();p.T.snap();h=p.T.B.acct();
    assert(h.includes('data-code="ACCOUNT-SESSION-BUDGET-FULL"')&&h.includes(ru?'У аккаунта VPN нет свободной сессии':'The VPN account has no free session'),lang+' budget code + decoding');
    assert(h.includes('VPN-SRV-069')&&h.includes('005-010-069'),lang+' database + numeric code of 069 '+h);
    // the account suspicion while published
    p.status.server_pick.accounts=[ACC(5,3,10)];p.status.server_pick.account_limit={code:'ACCOUNT-SESSION-LIMIT-SUSPECTED',since:1,until:2,hosts:['203.0.113.12','<b>x']};
    p.T.snap();h=p.T.B.acct();
    assert(h.includes('data-code="ACCOUNT-SESSION-LIMIT-SUSPECTED"')&&h.includes(ru?'Вход ограничен аккаунтом или частотой входов (лимит сессий или ограничение частоты)':'Login limited by the account or the login rate (session limit or rate limit)'),lang+' suspicion code + decoding');
    assert(h.includes('VPN-SRV-066')&&h.includes('005-010-066'),lang+' database + numeric code of 066');
    assert(h.includes('203.0.113.12')&&!h.includes('<b>x'),lang+' hosts shown, escaped');
    // «Servers» tab carries the card with its Help link
    assert(p.T.tabs.srv().includes('data-b="acct"')&&p.T.tabs.srv().includes('data-h="account-sessions"'),lang+' «Servers» card');
  }
  // saved at once as numbers through setup_response (account_sessions_limit / account_sessions_other / server_auth_fails)
  for(const [k,opt,v] of [['accLim','account_sessions_limit','12'],['accOther','account_sessions_other','3'],['authK','server_auth_fails','4']]){
    const p=load({lang:'en'});p.T.snap();p.T.HV.root={contains:()=>true};
    p.T.onInput({target:{dataset:{set:k},type:'select-one',value:v,matches:()=>false},type:'change'});p.T.HV.root=null;
    await flush();
    const call=p.calls.find(c=>c.method==='setup_response');
    assert(call,k+': setup_response called');assert.strictEqual(JSON.stringify(call.params),JSON.stringify(['metric',opt]));assert.strictEqual(call.args[1],Number(v));
    assert.strictEqual(p.settings[opt],Number(v),k+': the inventory copy follows the saved value');
  }
  // a refused save restores the saved value (not a stale draft)
  {const p=load({lang:'en',answers:{setup_response:()=>({saved:false,code:'RESPONSE-METRIC-INVALID'})}});p.settings.account_sessions_other=3;p.T.snap();p.T.HV.root={contains:()=>true};
    p.T.onInput({target:{dataset:{set:'accOther'},type:'select-one',value:'9',matches:()=>false},type:'change'});p.T.HV.root=null;await flush();
    assert.strictEqual(p.T.HV.draft.accOther,3,'refused: the draft goes back to the saved 3');}
  // the write path and the Help topic
  const py=fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-vpn/setup_config.py'),'utf8'),lua=fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-vpn/lua/setup.lua'),'utf8');
  for(const k of ['account_sessions_limit','account_sessions_other','server_auth_fails'])assert(py.includes(k)&&lua.includes(k),'write path knows '+k);
  const help=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/help'+app.ui_module.replace('dashboard','')+'.js'),'utf8');
  assert(help.includes("id:'account-sessions'")&&help.includes('Лимит подключений аккаунта')&&help.includes('Used by other devices'),'Help topic account-sessions in the module');
  console.log('PASS: account connections widget (ours / other / limit, BUDGET-FULL and LIMIT-SUSPECTED with database + numeric code + RU/EN), three settings saved at once, Help topic');
})().catch(e=>{console.error(e);process.exitCode=1;});
