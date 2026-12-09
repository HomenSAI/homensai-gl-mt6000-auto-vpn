// a12-40 X4: a settings save the owner did not change sends the saved plan_source/plan_target ids (source of router/ui/settings.js).
'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const src=fs.readFileSync('router/ui/settings.js','utf8');
const cut=(from,to)=>{const a=src.indexOf(from),b=src.indexOf(to,a);assert(a>=0&&b>a,from);return src.slice(a,b);};
function sandbox(settings,profiles,choices){
  const c={HV:{inv:{settings,profiles}},onboardingPairChannels:()=>choices};
  vm.createContext(c);
  vm.runInContext(cut('function pairChoices','function draftFromInventory'),c);
  return c;
}
const P=(id,iface)=>({id,vendor_tunnel_id:'openvpn:'+iface});
// the tunnel anchor resolves to the current member 40354_2034, the saved plan id is the earlier member 40354_2029
const cur=P('40354_2034','ovpnclient1'),old=P('40354_2029','ovpnclient1'),src1=P('wg_1','wgclient1');
const s={plan_source:'wg_1',plan_source_tunnel:'openvpn:wgclient1',plan_target:'40354_2029',plan_target_tunnel:'openvpn:ovpnclient1'};
{
  const c=sandbox(s,[cur,old,src1],[cur,src1]);
  assert.equal(vm.runInContext("currentPairId('target')",c),'40354_2034');
  assert.equal(vm.runInContext("pairIdForSave('target','40354_2034')",c),'40354_2029','unchanged pair keeps the saved id');
  assert.equal(vm.runInContext("pairIdForSave('target','other')",c),'other','a pair the owner changed is sent as chosen');
}
{ // the saved profile vanished or sits on another tunnel: the chosen id stays
  const c=sandbox(s,[cur,src1],[cur,src1]);
  assert.equal(vm.runInContext("pairIdForSave('target','40354_2034')",c),'40354_2034');
  const c2=sandbox(s,[cur,P('40354_2029','ovpnclient9'),src1],[cur,src1]);
  assert.equal(vm.runInContext("pairIdForSave('target','40354_2034')",c2),'40354_2034');
}
assert(src.includes("pairIdForSave('source',d.pairP)")&&src.includes("pairIdForSave('source',pP)"),'both save paths use it');
console.log('ok');
