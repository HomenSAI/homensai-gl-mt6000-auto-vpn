const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
// Every diagnostic code that the router program can emit (Python and Lua sources) must have a row in the error table,
// or belong to a documented family, so a code shown anywhere on the page always opens its explanation.
const menu=JSON.parse(fs.readFileSync('router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json','utf8'));
const page=menu['admin/services/homensai-vpn'].action.path.split('/').pop();
const src=fs.readFileSync('router/files/www/luci-static/resources/view/homensai-vpn/'+page+'.js','utf8');
const prefix=src.slice(0,src.lastIndexOf('return view.extend({'));
const ctx={window:{localStorage:{getItem(){return null},setItem(){}},HomenS:{},location:{search:'',href:'http://x/',hash:''}},document:{createElement:()=>({}),addEventListener(){}},localStorage:{getItem(){return null}},E:()=>({}),URLSearchParams,URL,Intl,console,L:{},rpc:{declare:()=>()=>0},ui:{},poll:{},view:{extend:o=>o}};
vm.createContext(ctx);vm.runInContext(prefix,ctx);
// Eager titles cover notices immediately; the optional module contains the full explanations.
if(ctx.LAZY_HELP_NAME){
 const module=fs.readFileSync('router/files/www/luci-static/resources/'+ctx.LAZY_HELP_NAME.replace(/\./g,'/')+'.js','utf8');
 ctx.baseclass={extend:value=>value};
 vm.runInContext('(function(){'+module+'})()',ctx).create(ctx.lazyHelpContext());
}
const dir='router/files/usr/lib/homensai-vpn';
const rx=/['"]([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)['"]/g;
const skip=c=>/^(SHA-|UTF-|X-|HTTP-)/.test(c);
const missing=new Set();let total=0;
for(const f of fs.readdirSync(dir).filter(n=>/\.(py|lua)$/.test(n))){
  const text=fs.readFileSync(path.join(dir,f),'utf8');let m;
  while((m=rx.exec(text))){const c=m[1];if(skip(c))continue;total++;
    const known=Object.prototype.hasOwnProperty.call(ctx.ERROR_GROUP_OF,c)||!!ctx.errorFamilyOf(c);if(!known)missing.add(c);}
}
assert.deepEqual([...missing].sort(),[],'codes without a row or family: '+[...missing].join(', '));
// a12-65 (D8): a log tag 'CODE: text' (the code, then a colon) is a code too - Python and Lua (lua/) sources; the old
// pattern needed a closing quote and never saw them (WG-SEED:, SUPERVISOR-FORWARD: had no row at all). Review ids in
// comments (F-17:, CR-10:) are not codes.
const tagRx=/['"]([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+):/g;
const reviewId=c=>/^[A-Z]{1,2}-[0-9]+(?:-[0-9]+)?$/.test(c);
const own=c=>Object.prototype.hasOwnProperty.call(ctx.ERROR_GROUP_OF,c);
const tagMissing=new Set();let tags=0;
for(const sub of ['','lua']){
  for(const f of fs.readdirSync(path.join(dir,sub)).filter(n=>/\.(py|lua)$/.test(n))){
    const text=fs.readFileSync(path.join(dir,sub,f),'utf8');let m;
    while((m=tagRx.exec(text))){const c=m[1];if(skip(c)||reviewId(c))continue;tags++;if(!own(c)&&!ctx.errorFamilyOf(c))tagMissing.add(c+' ('+path.join(sub,f)+')');}
  }
}
assert.deepEqual([...tagMissing].sort(),[],'log tags without a row or family: '+[...tagMissing].join(', '));
// A family row is a general sentence, not a decoding: these codes (the marathon 19-21.11.2026 and the a12-65 fixes) must
// have their OWN row; a family no longer counts for them.
const OWN_ROW_REQUIRED=['PAIR-VERIFY-GAP','FLOW-RESET-DONE','FLOW-RESET-NONE','FLOW-RESET-NO-ADDRESS','FLOW-RESET-TIMEOUT','FLOW-RESET-NO-TOOL',
  'FLOW-RESET-SAME-ADDRESS','FLOW-RESET-FAILED','FLOW-RESET-OFF','FLOW-RESET-CARRIED','FLOW-RESET-MOVED','PREP-BOOT-RESTORED',
  'PREP-AUTOSTART-RESTORED','ADVISOR-APPLIED','ADVISOR-BUSY-DOWN','ADVISOR-BUSY-SWITCH','EXPERIMENT-NO-DIFFERENCE','CONFIG-RECOVERY-PENDING',
  'CONFIG-STOP-AUTO-FIRST','WG-SEED-RESTART','WG-SEED-SEEDED','WG-SEED-KICK-FAILED','WG-SEED-CLEAR-FAILED','WG-SEED-RESULT',
  'WG-SEED-REMOVED','WG-SEED-KEPT-STOP','SUPERVISOR-FORWARD-RESUMING','SUPERVISOR-FORWARD-ROLLBACK','SUPERVISOR-FORWARD-RESUMED',
  'GL-KEYPAIR-NUDGE','LUA-AUTO-LOAD-FAILED','BOOT-PREFIX-UNVERIFIED','DIAG-BUNDLE-FAILED','STATE-READ-FAILED'];
const familyOnly=OWN_ROW_REQUIRED.filter(c=>!own(c));
assert.deepEqual(familyOnly,[],'codes that need their own row (a family is not a decoding): '+familyOnly.join(', '));
const rowOf=c=>ctx.ERROR_ROWS.filter(r=>r[0]===c)[0];
for(const c of OWN_ROW_REQUIRED){const r=rowOf(c);assert(r&&r[2]&&r[3]&&r[4]&&r[5]&&/[А-Яа-я]/.test(r[3]+r[5]),'own row with RU/EN decoding: '+c);}
console.log('PASS: '+tags+' log tags covered; '+OWN_ROW_REQUIRED.length+' frequent codes have their own row');
// Rows are complete: names, meanings and, for rows with a fix, both languages; examples come in pairs.
for(const r of ctx.ERROR_ROWS){
  assert(r.length>=6&&r[2]&&r[3]&&r[4]&&r[5],'row incomplete: '+r[0]);
  if(r[6])assert(r[7],'fix without Russian text: '+r[0]);
  if(r[8])assert(r[9],'example without Russian text: '+r[0]);
}
// The linker also recognises one-word states and family prefixes.
for(const word of ['COMMITTED','APPLYING','ARMED','ROLLED-BACK','WAIT-CLIENT','OFFLINE-FIXTURE','OBSERVING','BLOCKED'])assert(ctx.ERROR_GROUP_OF[word],'state/code not linked: '+word);
assert(ctx.errorFamilyOf('CASCADE-PROOF-EXPIRED')&&ctx.errorFamilyOf('MIGRATION-ANYTHING')&&!ctx.errorFamilyOf('DNS-001'));
const familyCount=ctx.ERROR_ROWS.filter(row=>row[0].includes('*')).length;
assert(familyCount>0,'the current catalogue retains documented runtime families');
console.log('PASS: '+total+' emitted code references covered by '+Object.keys(ctx.ERROR_GROUP_OF).length+' rows and '+familyCount+' families; states and notices link');
// Rule: every code of the error table is found by the page linker, alone and inside a sentence (regression: DNS-001 was skipped by a pre-filter).
const notLinked=[];
for(const code of Object.keys(ctx.ERROR_GROUP_OF).filter(c=>!c.includes('*'))){
  for(const text of [code,'Сбой · '+code,'See '+code+'.']){
    const hits=ctx.findErrorCodes(text).map(h=>h.code);
    if(!hits.includes(code))notLinked.push(code+' in "'+text+'"');
  }
}
assert.deepEqual(notLinked.slice(0,10),[],'codes the linker cannot link: '+notLinked.slice(0,10).join('; '));
assert(ctx.findErrorCodes('DNS-001').length===1,'DNS-001 is linked');
console.log('PASS: every error-table code is found by the linker');
