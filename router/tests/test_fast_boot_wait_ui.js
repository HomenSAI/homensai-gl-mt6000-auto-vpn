// a12-9 (owner decision 5, 11.11.2026): after a power-on with no working VPN the router waits for a VPN and the LAN has no
// internet, never the WAN. While status.fast_boot.state is 'waiting-vpn', no channel works and Auto is not running yet (and not
// stopped by the owner), the main light says "Waiting for the VPN" (yellow) with the reason, instead of a red "no internet".
// Otherwise (no field, 'carrying', a channel works, Auto on, owner Stop) the page is unchanged.
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const bad=r=>{r.code='VPN-003';r.https_success=0;r.dns_ok=false;if(r.ping)r.ping.state='fail';};
function view(lang,scn,fb,mutate){
  const p=load({lang,scn,mutate:({status})=>{if(fb!==undefined)status.fast_boot=fb;if(mutate)mutate(status);}});p.T.snap();
  return {o:p.T.overall(),ai:p.T.autoIndicator()};
}
const WAIT={state:'waiting-vpn',since:12,boot_id:'b1',carrier:null,uptime:42.5};
let n=0;
for(const lang of ['ru','en']){
  const ru=lang==='ru';
  // the boot window: Auto requested but not running yet (STARTING), both channels down
  const starting=s=>{s.auto_control.pair_phase='STARTING';s.auto_control.requested_at=s.time+1;s.profiles.forEach(bad);};
  let v=view(lang,'ok',WAIT,starting);
  assert.equal(v.o.key,'waiting-vpn',lang+': waiting line expected, got '+v.o.key+' '+v.o.title);
  assert.equal(v.o.lamp,'y',lang+': yellow while waiting');
  assert.equal(v.o.title,ru?'Ждём VPN':'Waiting for the VPN');
  assert.equal(v.o.sub,ru?'Интернет только через VPN; пробуем все каналы':'Internet only through the VPN; trying every channel');
  assert(!/WAN/.test(v.o.sub),lang+': never offers the WAN');n++;
  // not shown: no field, carrying, corrupt state
  for(const fb of [undefined,null,{state:'carrying',since:30,boot_id:'b1',carrier:'wg_a'},{state:'other'}]){
    v=view(lang,'ok',fb,starting);assert.notEqual(v.o.key,'waiting-vpn',lang+': no waiting line for '+JSON.stringify(fb));n++;
  }
  // not shown while a channel works
  v=view(lang,'ok',WAIT,s=>{s.auto_control.pair_phase='STARTING';s.auto_control.requested_at=s.time+1;bad(s.profiles[1]);});
  assert.notEqual(v.o.key,'waiting-vpn',lang+': a working channel hides the waiting line');n++;
  // not shown while Auto runs: the normal two-channel words (both failed = no internet through the VPN)
  v=view(lang,'ok',WAIT,s=>s.profiles.forEach(bad));
  assert.equal(v.ai.key,'on',lang+': Auto on in this scene');
  assert.notEqual(v.o.key,'waiting-vpn',lang+': Auto on hides the waiting line');n++;
  // the owner's Stop (requested off, STOPPED): no waiting line, the normal words
  v=view(lang,'off',WAIT,s=>s.profiles.forEach(bad));
  assert.notEqual(v.o.key,'waiting-vpn',lang+': the owner Stop hides the waiting line');n++;
  // RPC error: no fresh data wins
  v=view(lang,'ok',WAIT,s=>{starting(s);s.rpc_error='timeout';});
  assert.notEqual(v.o.key,'waiting-vpn',lang+': no fresh data wins');n++;
}
console.log('PASS: the "waiting for the VPN" reason after power-on: '+n+' checks, RU and EN');
