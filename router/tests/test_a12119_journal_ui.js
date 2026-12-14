// a12-119 (owner 03.12): the journal says the RESULT in the line itself - the OpenVPN host probe (VPN-OWN-664: checked N, alive, dead, refused)
// and the provider's auto-pool (VPN-OWN-684: added, removed, servers left) - not only under «★ для разработчиков». RU / EN.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
function fixture(sc){
  const c={location:{search:'?sc='+sc},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,console};
  c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
  return JSON.parse(JSON.stringify(c.fixtureOwn()));
}
const F=fixture('own');
(async()=>{
  // owner 03.12: «Загрузка по секундам» and «Журнал решений: уровни и ускорение» are diagnostics of the retired Auto / GL product - with «Свой VPN»
  // they are not shown (the guard S0().src==='own' stands right before every card that holds them)
  const sh=fs.readFileSync(path.join(ROOT,'router/ui/shell.js'),'utf8');
  for(const needle of ["more('dBoot'","more('dDec'"]){
    let at=-1,n=0;
    while((at=sh.indexOf(needle,at+1))>=0){n++;assert(sh.slice(Math.max(0,at-260),at).includes("S0().src==='own'?''"),'the card '+needle+' is guarded in the own mode (position '+at+')');}
    assert(n>=1,needle+' exists');
  }
  assert(sh.includes("localStorage.setItem('hs.jfperiod'")&&sh.includes("localStorage.getItem('hs.jfperiod')"),'the chosen period of the full journal is remembered (guarded by try)');
  // a13-120: journal_get is a READ action: only the read RPC ownvpn_view answers it (the write RPC ownvpn refuses it with VPN-OWN-331 «action» - found
  // live on the MT6000 after the -119 install); the Reset (trans_reset) and the order (edit) are WRITE actions of ownvpn
  // a13-137: the read RPC is ownvpn_state part journal with the stable cursor `before` (O7/C15)
  assert(/rpcCall\('ownvpn_state',\['part','period','before','limit'\]\)\('journal'/.test(sh),'the full journal asks the read RPC ownvpn_state (part journal, cursor)');
  assert(!/rpcCall\('ownvpn',\[[^\]]*\]\)\('journal_get'/.test(sh),'the write RPC is never asked for the journal');
  assert(/rpcCall\('ownvpn',\['action'\]\)\('trans_reset'\)/.test(sh)&&/rpcCall\('ownvpn',\['action','base','rid','ops'\]\)\('edit'/.test(sh),'the writes go through ownvpn');
  assert(sh.includes('data-jf-short'),'the full journal warns when it does not cover the period');
  for(const lang of ['ru','en']){
    const W=(ru,en)=>lang==='ru'?ru:en;
    const P=load({lang});const s=JSON.parse(JSON.stringify(F));
    const clock=Number(s.clock)||0;
    s.events=(s.events||[]).concat([[clock-30,'VPN-OWN-684','reason=+8_-5 added=8 dead=3 gone=1 unused=1 total=43 areas=x'],
              [clock-20,'VPN-OWN-684','reason=+9_-2 added=9 dead=2 gone=0 unused=0 total=40 areas=tcp:DE/berlin=7'],
              [clock-10,'VPN-OWN-664','n=15 alive=14 dead=1 refused=0 other=0 why=bg ms=6030']]);
    P.T.ovTake(s);P.T.HV.page='home';P.T.snap();
    const ev=P.T.B['sh.events']?P.T.B['sh.events']():'';
    const live=typeof P.T.B['sh.stats24']==='function'?'':'';
    // owner 03.12: «Сбросить» in the transitions section (own mode only) and the link to the full journal
    const tr=P.T.B['sh.trans']();
    assert(tr.includes('data-act="transreset"')&&tr.includes(W('Сбросить','Reset')),lang+' the transitions section has the button «Сбросить»');
    {const at=sh.indexOf('data-act="jfull-open"');assert(at>0&&sh.slice(Math.max(0,at-200),at).includes("S0().src==='own'?"),'the link «Открыть полный журнал» is shown in the own mode only');}
    assert(ev.includes(W('проверено 15: живых 14, не отвечают 1','checked 15: alive 14, dead 1')),lang+' the probe says its result: '+ev.slice(0,300));
    assert(ev.includes(W('добавлено 9, убрано 2 (не отвечали 2), осталось серверов: 40','added 9, removed 2 (dead 2), servers left: 40')),lang+' the auto-pool says added / removed / left');
    assert(ev.includes(W('добавлено 8, убрано 5 (не отвечали 3, пропали 1, лишних 1), осталось серверов: 43','added 8, removed 5 (dead 3, gone 1, unused 1), servers left: 43')),lang+' the removed ones are told by reason');
  }
  console.log('test_a12119_journal_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
