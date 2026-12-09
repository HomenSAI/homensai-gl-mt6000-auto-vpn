// R6 «Вернуть как было»: the optional module restore<N>.js (router/ui/restore.js) and its tiny hook in the main page.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const ROOT=path.resolve(__dirname,'../..');
const menu=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json'),'utf8'));
const page=menu['admin/services/homensai-vpn'].action.path.split('/').pop();
const number=page.replace('dashboard','');
const main=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn/'+page+'.js'),'utf8');
const lazy=path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn');
const moduleSource=fs.readFileSync(path.join(lazy,'restore'+number+'.js'),'utf8');
const app=JSON.parse(fs.readFileSync(path.join(ROOT,'VERSION.json'),'utf8')).application;

// ---------- the hook in the main page ----------
assert(main.includes("var RST={n:'homensai-vpn.restore"+number+"',p:0};"),'hook names this release\'s module');
assert(main.includes('data-act="restore"')&&main.includes('restore:restoreOpen'),'button and action are wired');
assert(main.includes("'PREINSTALL-RESTORE-LOAD-FAILED'"),'a module that does not load is told with its code');
assert(!/\["PREINSTALL-RESTORE-READY"/.test(main),'no eager catalogue rows in the main page (they come with the Help module)');
assert(Buffer.byteLength(main)<=2000000,/* owner 18.11.2026: size bans lifted - only a runaway ceiling */ 'main page size bound: '+Buffer.byteLength(main));
assert(app.ui_lazy_modules.indexOf('homensai-vpn/restore'+number+'.js')>=0,'restore module declared in VERSION.json');
assert(!/new Function|\beval\(/.test(moduleSource)&&!/style="/.test(moduleSource),'module: no eval, no style attribute');
console.log('PASS: main page hook, button, size bound ('+Buffer.byteLength(main)+' B), module declared');

// ---------- the module ----------
function load(replies){
  const calls=[],modals=[],toasts=[],fails=[];let reloaded=0;
  const ctx={t:(ru,en)=>en,esc:s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])),
    codeOk:c=>typeof c==='string'&&/^[A-Z][A-Z0-9_-]{0,95}$/.test(c),
    rpcCall:(method,params)=>(...args)=>{calls.push([method,params||[],args]);const r=replies[method];return r instanceof Error?Promise.reject(r):Promise.resolve(r);},
    modal:o=>{modals.push(o);return {querySelector:()=>null};},toast:m=>toasts.push(m),failModal:(title,code,extra)=>fails.push({title,code,extra}),reload:()=>{reloaded++;}};
  const sandbox={baseclass:{extend:o=>o},window:{},setInterval:(fn)=>{sandbox.tick=fn;return 1;},clearInterval:()=>{},Date};
  vm.createContext(sandbox);
  const factory=vm.runInContext('(function(){'+moduleSource.replace(/^'use strict';\n'require baseclass';\n/m,'')+'})()',sandbox);
  const api=factory.create(ctx);
  return {api,calls,modals,toasts,fails,sandbox,reloaded:()=>reloaded};
}
const flush=()=>new Promise(r=>setImmediate(r));
const SHA='ab'.repeat(32);
const READY={available:true,code:'PREINSTALL-RESTORE-READY',file:'backup-20261107-101500.tar.gz',sha256:SHA,saved:'2026-11-07 10:15:00',size:48213,checksum:'sha256',count:2,running:false,last:{code:'PREINSTALL-RESTORE-FAILED',time:1762500000,file:'x'}};
(async()=>{
  { // ready: the confirmation names the copy and the three consequences; confirm sends the exact file
    const m=load({restore_info:READY,restore_apply:{started:true,code:'PREINSTALL-RESTORE-STARTED',file:READY.file,reboot_after:8}});
    await m.api.open();await flush();
    assert.strictEqual(JSON.stringify(m.calls[0]),'["restore_info",[],[]]');
    const o=m.modals[0];assert(o&&o.title==='Restore as it was?','confirmation dialog');
    for(const words of ['backup-20261107-101500.tar.gz','2026-11-07 10:15:00','47 KiB','SHA-256 checksum matches','ALL current router settings','Auto will be stopped','does not start by itself','page reloads by itself','stays installed','Last attempt: PREINSTALL-RESTORE-FAILED'])
      assert(o.body.includes(words),'confirmation says: '+words);
    assert.strictEqual(JSON.stringify(o.buttons.map(b=>b.t)),'["Cancel","Restore as it was"]');assert.strictEqual(o.buttons[1].cls,'danger');
    assert.strictEqual(m.calls.length,1,'nothing is sent before the confirmation');
    o.buttons[1].fn();await flush();await flush();
    // alpha12-25: the shown checksum binds the exact copy; reconcile only after an unresolved earlier restore was shown
    assert.strictEqual(JSON.stringify(m.calls[1]),JSON.stringify(['restore_apply',['confirm','file','sha256','reconcile'],[true,READY.file,SHA,false]]));
    assert.deepStrictEqual(m.toasts,['Restore started']);
    const wait=m.modals[1];assert(wait&&/reloads by itself/.test(wait.body)&&wait.body.includes(READY.file),'waiting dialog');
    for(let i=0;i<90;i++)m.sandbox.tick();
    assert.strictEqual(m.reloaded(),1,'the page reloads after the countdown');
  }
  { // copy without a sidecar
    const m=load({restore_info:Object.assign({},READY,{checksum:'gzip'})});await m.api.open();await flush();
    assert(m.modals[0].body.includes('copy without a .sha256 file'));
  }
  { // honest refusals of restore_info, with the reason
    for(const [reply,code,words] of [[{available:false,code:'PREINSTALL-RESTORE-NO-COPY',running:false,last:null},'PREINSTALL-RESTORE-NO-COPY','encrypted copy on your computer'],
                                     [{available:false,code:'PREINSTALL-RESTORE-COPY-DAMAGED',file:READY.file,reason:'checksum',running:false},'PREINSTALL-RESTORE-COPY-DAMAGED','checksum mismatch'],
                                     [{available:false,code:'PREINSTALL-RESTORE-NO-SYSUPGRADE',file:READY.file},'PREINSTALL-RESTORE-NO-SYSUPGRADE','no sysupgrade'],
                                     [Object.assign({},READY,{running:true}),'PREINSTALL-RESTORE-ALREADY-RUNNING','already running'],
                                     [{available:false,code:'<b>'},'PREINSTALL-RESTORE-FAILED','did not run']]){
      const m=load({restore_info:reply});await m.api.open();await flush();
      assert.strictEqual(m.modals.length,0,'no confirmation for '+code);
      assert.strictEqual(m.fails[0].code,code);assert(m.fails[0].extra.includes(words),code+': '+m.fails[0].extra);
    }
    const m=load({restore_info:new Error('lost')});await m.api.open();await flush();
    assert.strictEqual(m.fails[0].code,'PREINSTALL-RESTORE-FAILED');
  }
  { // refusals of restore_apply are shown with their code; nothing reloads
    for(const code of ['PREINSTALL-RESTORE-COPY-CHANGED','PREINSTALL-RESTORE-MAINTENANCE','PREINSTALL-RESTORE-WRITER-PENDING','PREINSTALL-RESTORE-STOP-FAILED']){
      const m=load({restore_info:READY,restore_apply:{started:false,code}});await m.api.open();await flush();
      m.modals[0].buttons[1].fn();await flush();await flush();
      assert.strictEqual(m.fails[0].code,code);assert.strictEqual(m.reloaded(),0);assert.strictEqual(m.toasts.length,0);
    }
    const m=load({restore_info:READY,restore_apply:new Error('timeout')});await m.api.open();await flush();
    m.modals[0].buttons[1].fn();await flush();await flush();
    // a lost answer is UNKNOWN (the restore may be running): neutral text, no failure code; the reboot wait follows
    assert.strictEqual(m.fails.length,0,'transport failure is not reported as a refusal');
    const w=m.modals[1];assert(w&&/No answer from the router; the restore may be running\. Wait 2-3 minutes/.test(w.body)&&/reloads by itself/.test(w.body),'neutral text and reboot wait');
    assert(!/did not run|not replaced/.test(w.body));
    for(let i=0;i<90;i++)m.sandbox.tick();assert.strictEqual(m.reloaded(),1,'the page reloads after the wait');
  }
  { // alpha12-25: an unresolved earlier restore is shown truthfully; the button confirms it (reconcile:true)
    const m=load({restore_info:Object.assign({},READY,{reconcile:true,previous:{phase:'FAILED_POSSIBLY_PARTIAL',file:READY.file}}),
                  restore_apply:{started:true,code:'PREINSTALL-RESTORE-STARTED',file:READY.file,reboot_after:8}});
    await m.api.open();await flush();
    const o=m.modals[0];
    assert(o.body.includes('An earlier restore is unresolved: settings may be partly replaced'),o.body);
    assert.strictEqual(o.buttons[1].t,'Confirm and restore as it was');
    o.buttons[1].fn();await flush();await flush();
    assert.strictEqual(JSON.stringify(m.calls[1][2]),JSON.stringify([true,READY.file,SHA,true]));
    const u=load({restore_info:Object.assign({},READY,{reconcile:true,previous:{phase:'UNREADABLE'}})});await u.api.open();await flush();
    assert(u.modals[0].body.includes('the restore record is unreadable'));
    const g=load({restore_info:Object.assign({},READY,{reconcile:true,previous:{phase:'LEGACY'}})});await g.api.open();await flush();
    assert(g.modals[0].body.includes('previous program version did not finish'));
  }
  { // alpha12-25: every new refusal has its own truthful text; an unknown code never claims "not replaced"
    for(const [code,words] of [['PREINSTALL-RESTORE-RECONCILE-REQUIRED','earlier restore is unresolved'],['PREINSTALL-RESTORE-POSSIBLY-PARTIAL','partly replaced'],
                               ['PREINSTALL-RESTORE-REBOOT-FAILED','reboot failed'],['PREINSTALL-RESTORE-REBOOT-REQUIRED','wait for the router reboot'],
                               ['PREINSTALL-RESTORE-SOMETHING-NEW','result is unknown']]){
      const m=load({restore_info:READY,restore_apply:{started:false,code}});await m.api.open();await flush();
      m.modals[0].buttons[1].fn();await flush();await flush();
      assert.strictEqual(m.fails[0].code,code);assert(m.fails[0].extra.includes(words),code+': '+m.fails[0].extra);
      if(code!=='PREINSTALL-RESTORE-FAILED')assert(!/not replaced/.test(m.fails[0].extra),code);
    }
    const r=load({restore_info:Object.assign({},READY,{available:false,code:'PREINSTALL-RESTORE-COPY-DAMAGED',reason:'protected'})});await r.api.open();await flush();
    assert(r.fails[0].extra.includes('protected path'));
  }
  console.log('PASS: restore module: confirmation names the copy and the consequences, sends the exact file, waits and reloads; refusals keep their codes');
  // ---------- catalogue and Help ----------
  const help=fs.readFileSync(path.join(lazy,'help'+number+'.js'),'utf8');
  assert(help.includes('"restore-as-it-was"')||help.includes("'restore-as-it-was'"),'Help topic');
  for(const code of ['READY','NO-COPY','COPY-DAMAGED','COPY-CHANGED','NO-SYSUPGRADE','FIELDS','ALREADY-RUNNING','MAINTENANCE','WRITER-PENDING','STOP-FAILED','STARTED','REBOOTING','FAILED','LOAD-FAILED',
                     'POSSIBLY-PARTIAL','REBOOT-FAILED','REBOOT-REQUIRED','RECONCILE-REQUIRED','RECONCILED'])
    assert(help.includes('"PREINSTALL-RESTORE-'+code+'"'),'catalogue row PREINSTALL-RESTORE-'+code);
  console.log('PASS: Help topic restore-as-it-was and every PREINSTALL-RESTORE-* row are in the Help module');
})().catch(e=>{console.error(e);process.exit(1);});
