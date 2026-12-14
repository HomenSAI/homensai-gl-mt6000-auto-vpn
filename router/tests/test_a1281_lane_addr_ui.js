// HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
// -81: the window «Адреса для полосы» (ui/ownvpn.js laneOpen): the draft stays in the window until «Сохранить», the check equals the router's
// rules, a refused / conflicting save keeps the draft, everything is escaped, RU/EN; both designs open it by data-act="ownlane".
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load}=require('./approved_page');
const root=path.join(__dirname,'..');
const box={FileReader:function(){this.readAsText=f=>{this.result=f.body;this.onload();};}};
vm.createContext(box);
vm.runInContext(fs.readFileSync(path.join(root,'ui/ownvpn_data.js'),'utf8')+'\n'+fs.readFileSync(path.join(root,'ui/ownvpn.js'),'utf8')+'\nthis.ovCreate=ovCreate;',box);
const esc=v=>String(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const flush=async()=>{for(let i=0;i<4;i++)await new Promise(r=>setImmediate(r));};
const J=x=>JSON.parse(JSON.stringify(x));
function fake(o){const parts={};const b={title:o.title,html:'',querySelector:s=>s==='[data-la-box]'?slot:(parts[s]=parts[s]||{innerHTML:'',disabled:false}),parts,addEventListener:()=>{}};
  const slot={set innerHTML(v){b.html=v;},get innerHTML(){return b.html;}};return b;}
const btn=k=>({target:{closest:s=>s==='[data-la]'?{getAttribute:()=>k}:null}});
const typed=v=>({target:{closest:s=>s==='[data-la-text]'?{value:v}:null}});
const view=(x)=>Object.assign({set:'dst_net7',source:'gl',rev:'gl:1',items:['a.example','<b>x</b>'],domains:2,nets:0,bad_n:0,gl_items:['a.example']},x);
(async()=>{
  for(const lang of ['ru','en']){
    const t=(ru,en)=>lang==='ru'?ru:en;
    let mb=null,calls=[],answer=null,lane=view(),saved=0;
    const ov=box.ovCreate({t,esc,modal:o=>(mb=fake(o)),rpcCall:(m,p)=>(...a)=>{calls.push([m,p,a]);
      if(a[0].startsWith('lane_get:')||a[0].startsWith('lane:'))return Promise.resolve({done:true,code:null,why:null,lane});
      return answer instanceof Error?Promise.reject(answer):Promise.resolve(answer);}});
    // the check: the same verdicts as ov_lanes.check_list (router/ownvpn/tests/test_ov_lane_addr.py)
    const ck=s=>J(ov.laneCheck(s)),why=s=>ck(s).rows.map(r=>r.why||'');
    assert.deepStrictEqual(ck('youtube.com\nYouTube.com.\n*.youtube.com').items,['youtube.com']);
    assert.deepStrictEqual(ck('a.com, b.com;comment x\n# all\n203.0.113.7/24 203.0.113.0/24\r\n8.8.8.8\n8.8.8.8/32').items,['a.com','b.com','203.0.113.0/24','8.8.8.8']);
    assert.deepStrictEqual(why('10.0.0.1\n192.168.8.0/24\n172.16.0.0/12\n224.0.0.1\n127.0.0.1\n100.64.1.1'),Array(6).fill('local'));
    assert.deepStrictEqual(why('0.0.0.0/0\n8.0.0.0/7\n8.0.0.0/8\n1.2.3.4/33\n1.2.3.04\n1.2.3.256\n1.2.3'),['broad','broad','','form','form','form','form']);
    assert.deepStrictEqual(why('localhost\n-a.com\na_b.com\n$(x).com\n<b>.com\nпример.рф\nK.com'),Array(7).fill('form'));
    assert.deepStrictEqual(ck('https://www.youtube.com/watch?v=1#t').items,['www.youtube.com']);
    const many=ck(Array.from({length:514},(_,i)=>'d'+i+'.example').join('\n'));
    assert(many.domains===512&&many.bad===2);
    // open: only reads; the lane's text is escaped
    const w=ov.open({ovLane:'dst_net7'});await flush();
    assert.deepStrictEqual(J(calls),[['ownvpn_state',['part'],['lane:dst_net7']]]);
    assert(mb.title.includes(t('Адреса для полосы','Addresses of the lane')));
    assert(mb.html.includes('&lt;b&gt;x&lt;/b&gt;')&&!mb.html.includes('<b>x</b>'),'escaped');
    assert(mb.html.includes('data-la-source="gl"')&&mb.html.includes(t('Сохранить','Save')));
    // a bad line: Save is blocked, nothing is sent
    w.input(typed('youtube.com\n10.0.0.1\n<img src=x>'));
    assert(mb.parts['[data-la="save"]'].disabled===true&&mb.parts['[data-la-chk]'].innerHTML.includes('&lt;img')&&!mb.parts['[data-la-chk]'].innerHTML.includes('<img'));
    assert.strictEqual(w.click(btn('save')),null);
    assert.strictEqual(calls.length,1,'staged until Save');
    w.click(btn('clean'));assert.strictEqual(w.state().text,'youtube.com');
    // file + GL list only change the draft
    w.change({target:{closest:s=>s==='[data-la-file]'?{files:[{size:20,body:'1.1.1.1\nyoutube.com'}]}:null}});
    assert.deepStrictEqual(ck(w.state().text).items,['youtube.com','1.1.1.1']);
    w.change({target:{closest:s=>s==='[data-la-file]'?{files:[{size:262145,body:'zz.com'}]}:null}});
    assert(!w.state().text.includes('zz.com'));
    w.click(btn('gl'));assert(w.state().text.includes('a.example'));
    w.click(btn('clear'));assert.strictEqual(w.click(btn('save')),null,'an empty list is never sent');
    assert.strictEqual(calls.length,1);
    // conflict: the draft stays, the new state is named, overwriting only by its own button
    w.input(typed('youtube.com'));
    answer={done:false,code:'VPN-OWN-189',why:'revision',bad:{},lane:view({source:'own',rev:'own:2',items:['other.example'],domains:1})};
    w.click(btn('save'));await flush();
    assert.deepStrictEqual(J(calls[1]),['ownvpn',['action','version','rev','list'],['lane_put:dst_net7',0,'gl:1','youtube.com']]);
    assert(mb.html.includes('005-015-189')&&mb.html.includes('data-la="mine"')&&w.state().text==='youtube.com');
    // the draft survives closing the window
    const w2=ov.open({ovLane:'dst_net7'});await flush();
    assert(w2.state().text==='youtube.com'&&mb.html.includes('data-la-answer="draft"'));
    // lost answer: unknown, nothing repeated by itself
    answer=new Error('x');const n=calls.length;w2.click(btn('save'));await flush();
    assert(calls.length===n+1&&mb.html.includes('data-la-answer="unknown"'));
    // saving mine over the conflict uses the new revision
    answer={done:true,code:'VPN-OWN-170',why:null,bad:{},lane:view({source:'own',rev:'own:3',items:['youtube.com'],domains:1})};
    w.click(btn('mine'));await flush();
    assert.deepStrictEqual(J(calls[calls.length-1][2]),['lane_put:dst_net7',0,'own:2','youtube.com']);
    assert(w.state().v.rev==='own:3'&&w.state().dirty===false);
    // back to GL's list: only after the confirmation, with the revision; a foreign list is named and offered
    lane=view({source:'own',rev:'own:9',items:['mine.example'],prev_items:{}});
    const g=ov.open({ovLane:'dst_net7'});await flush();
    const n5=calls.length;assert(mb.html.includes('data-la="togl"')&&!mb.html.includes('data-la="toglyes"')&&!mb.html.includes('data-la="prev"'));
    g.click(btn('toglyes'));assert(calls.length===n5,'never without the question');
    g.click(btn('togl'));assert(mb.html.includes('data-la="toglyes"')&&calls.length===n5);
    g.click(btn('toglno'));assert(!mb.html.includes('data-la="toglyes"'));
    answer={done:false,code:'VPN-OWN-189',why:'revision',bad:{},lane:view()};
    g.click(btn('togl'));g.click(btn('toglyes'));await flush();
    assert.deepStrictEqual(J(calls[n5]),['ownvpn',['action','version','rev','list'],['lane_gl:dst_net7',0,'own:9','']]);
    assert(mb.html.includes('data-la-answer="refused"')&&g.state().text==='mine.example');
    answer={done:true,code:'VPN-OWN-170',why:null,bad:{},lane:view({items:['a.example'],prev_items:['mine.example','<i>']})};
    g.click(btn('togl'));g.click(btn('toglyes'));await flush();
    assert(g.state().v.source==='gl'&&mb.html.includes('data-la="prev"')&&!mb.html.includes('data-la="togl"'));
    g.click(btn('prev'));assert(g.state().text.startsWith('mine.example')&&!mb.html.includes('<i>'));
    g.click(btn('reload'));await flush();
    lane=view({source:'foreign',prev_items:['mine.example']});ov.open({ovLane:'dst_net7'});await flush();
    assert(mb.html.includes('005-015-190')&&mb.html.includes('data-la="prev"')&&mb.html.includes('data-la="togl"'));
    // Lua's empty list {} and a wrong lane name
    lane=view({items:{},gl_items:{},domains:0});const w3=ov.open({ovLane:'dst_net7'});await flush();
    assert(w3.state().text===''&&mb.html.includes('data-la="save" disabled'));
    const m=calls.length;ov.open({ovLane:'x"><b>'});await flush();
    assert(calls.length===m&&!mb.title.includes('<b>'),'a wrong name is never sent');
    // the mode window has the button; both designs call the same function
    assert(ov.html({settings:{},lanes:[{set:'dst_net7',domains:3,nets:1}]}).includes('data-ov-lane="dst_net7"'));
    const ON={mode:'on',code:null,full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null},channels:[],tunnels:[],ovpn:{},
      lanes:[{set:'dst_net7',domains:3,nets:1},{set:'<b>',domains:1,nets:0}]};
    const p=load({lang,answers:{ownvpn_status:()=>ON}});
    p.T.B.ovcard();await new Promise(r=>setTimeout(r,30));
    for(const h of [p.T.B.ovch(),p.T.B.ovhome()])assert(h.includes('data-act="ownlane" data-v="dst_net7"')&&!h.includes('<b>"'),lang+' entry');
    const e=load({lang,answers:{ownvpn_status:()=>Object.assign({},ON,{lanes:{}})}});
    e.T.B.ovcard();await new Promise(r=>setTimeout(r,30));
    assert(!e.T.B.ovhome().includes('ownlane'));
  }
  assert(/ownlane:function\(\)\{lazyOpen\(OVM,[^}]*\{ovLane:a\.dataset\.v\}\)/.test(fs.readFileSync(path.join(root,'ui/views.js'),'utf8')));
  console.log('PASS a12-81 lane addresses window');
})().catch(e=>{console.error(e);process.exit(1);});
