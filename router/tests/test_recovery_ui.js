const fs=require('fs'),vm=require('vm'),assert=require('assert');
class Node{constructor(tag,attrs={},children=[]){this.tag=tag;this.attrs=attrs;this.value=attrs.value||'';this.checked=false;this.addEventListener=(event,fn)=>{const before=this.attrs[event];this.attrs[event]=(...args)=>{if(before)before(...args);fn(...args);};};this.children=[];this.appendChild=child=>this.children.push(child);(Array.isArray(children)?children:[children]).forEach(this.appendChild);this.setAttribute=(k,v)=>this.attrs[k]=v;this.getAttribute=k=>this.attrs[k];}}
Node.prototype.addEventListener=function(event,fn){this.attrs[event]=fn;};
function walk(n){return n instanceof Node?[n,...n.children.flatMap(walk)]:[];}
let modal,calls=[],reloads=0;
const context={RECOVERY_PRESETS:JSON.parse(fs.readFileSync('router/files/usr/lib/homensai-vpn/recovery_presets.json','utf8')),E:(...args)=>new Node(...args),bi:en=>en,locale:'en',ui:{showModal:(_,children)=>modal=new Node('modal',{},children),hideModal:()=>modal=null,addNotification:()=>{}},window:{location:{reload:()=>reloads++}},rpc:{declare:spec=>(...args)=>{calls.push({spec,args});return Promise.resolve(spec.method==='priority_preview'?{accepted:true,revision:'a'.repeat(64),rows:[{profile:'b',name:'B',protocol:'wireguard',channel:'Reserve',enabled:true},{profile:'a',name:'A',protocol:'openvpn',channel:'Main',enabled:true}]}:{saved:true});}}};
context.setTimeout=function(){return 0;};vm.createContext(context);vm.runInContext(fs.readFileSync('router/fool_guard.inc.js','utf8'),context);vm.runInContext(fs.readFileSync('router/recovery_panel.inc.js','utf8'),context);vm.runInContext(fs.readFileSync('router/speed_panel.inc.js','utf8'),context);
const field=label=>walk(modal).find(n=>n.attrs['aria-label']===label);
async function click(label){const button=walk(modal).find(n=>n.tag==='button'&&n.children.includes(label));assert(button,label);await button.attrs.click({currentTarget:button,target:button});}
(async()=>{
 context.recoveryWizard({settings:{}});field('Recovery preset').value='stability';field('Recovery preset').attrs.change();assert.equal(field('Recovery preset').value,'stability');assert.equal(field('Consecutive failures before switching (3–10)').value,5);field('Consecutive failures before switching (3–10)').attrs.input();assert.equal(field('Recovery preset').value,'');assert.equal(calls.length,0);await click('Cancel');assert.equal(calls.length,0);
 context.recoveryWizard({settings:{}});field('Consecutive failures before switching (3–10)').value='2';await click('Next');assert.equal(calls.length,0);assert(field('Return policy'));
 field('Consecutive failures before switching (3–10)').value='4';await click('Next');await click('Save recovery settings');assert.equal(calls[0].spec.method,'setup_recovery');assert.equal(calls[0].args[0],4);assert.equal(calls[0].args[4],'hold_reserve');/* a12-38 default */assert.deepEqual(calls[0].spec.params.slice(-4),['rescue_stable','interval','failure_model','priority_member']);assert.equal(calls[0].args[9],10,'rescue_stable default 10 s');assert.equal(calls[0].args[11],'hmm','failure_model default hmm');assert.equal(calls[0].args[6],120,'primary_stable default 120 s');
 await context.reviewPriorities(['b','a']);assert.equal(calls[1].spec.method,'priority_preview');await click('Apply priorities');assert.equal(calls[2].spec.method,'priority_apply');assert.equal(calls[2].args[1],'a'.repeat(64));assert.equal(reloads,2);
 const now=Date.now()/1000;let selected;context.reviewPriorities=ids=>selected=ids;context.prioritySelections={a:true,b:true};
 const result=id=>({id,time:now,name:id,protocol:'openvpn',download:{mbps:id==='a'?100:50},upload:{mbps:20}});
 const panel=context.speedPanel({profiles:[{id:'a',name:'A',interface:'wg0',code:null},{id:'b',name:'B',interface:'wg1',code:null}],speed_tests:{results:[result('b'),result('a')]}},{settings:{}},'latest',()=>{});
 const button=walk(panel).find(n=>n.tag==='button'&&n.children.includes('Review recommended priorities'));await button.attrs.click();assert.deepEqual(Array.from(selected),['a','b']);
 console.log('PASS: recovery validation/review, exact save RPC, priority review/apply and measured rank order');
})().catch(error=>{console.error(error);process.exitCode=1;});

// A25/A35: saved values equal to a reviewed preset reopen as that preset; edited values reopen as Custom.
{
  const saved={recovery_failures:5,recovery_successes:3,recovery_cooldown:300,recovery_min_dwell:300,recovery_return_policy:'healthy_primary',recovery_primary_successes:5,recovery_primary_stable:300,recovery_rescue_stable:20};
  context.recoveryWizard({settings:saved});assert.equal(field('Recovery preset').value,'stability');
  context.recoveryWizard({settings:{...saved,recovery_failures:6}});assert.equal(field('Recovery preset').value,'');
  console.log('PASS: persisted preset recognised on reopen; edited values show Custom');
}

// a12-40: a preset that changes the priority channel names it in the note (it used to print "undefined").
{
  const noteText=()=>walk(modal).filter(n=>n.attrs['class']==='hv-preset-note').map(n=>n.children.join('')).join('|');
  context.recoveryWizard({settings:{recovery_priority_member:'reserve'}});
  field('Recovery preset').value='stability';field('Recovery preset').attrs.change();
  assert.equal(field('Recovery preset').value,'stability');
  // re-render of step 0 carries the note; walk all nodes for it
  const note=noteText();
  assert(/priority channel/.test(note),'the note names the priority channel: '+note);
  assert(!/undefined/.test(note),'no "undefined" in the note: '+note);
  console.log('PASS: preset note names priority channel, no undefined');
}
