// a13-126 (owner 05.12): «Серверы и линии» shows the lanes as tiles - green in use on top, red not in use, grey off at the bottom; every tile has
// «Переключить» / «Выключить» / «Настроить»; «Настроить» opens the lane's servers in place with adding. No browser, no router.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {ROOT,app,CSS}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/ovservers'+number+'.js'),'utf8');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const plain=x=>JSON.parse(JSON.stringify(x));
const flush=()=>new Promise(r=>setTimeout(r,10));
assert(fs.readFileSync(CSS,'utf8').includes('.hvx .svp .ltiles{'),'tile styles shipped');
function fixture(){
  const S=(id,st,ping,x)=>Object.assign({id,proto:'wg',name:'n-'+id,host:'198.51.100.'+id.slice(1),host_name:null,port:51820,transport:'udp',country:'de',account:'i1',psk:false,origin:'gl',enabled:true,usable:true,code:null,leaving:null,state:st,pause_left:null,n:1,lines:[],carries:[],reserves:[],answers:1,failures:0,first_answer_s:.3,ping_ms:ping,ping_ago:60},x||{});
  const lane=(line,name,order,enabled,tun,server,servers)=>({line,role:'lane',set:name.toLowerCase(),name,enabled,order,active:tun,primary:null,end:'block',off:'pair',fallback:null,other_protocol:false,members:[{tunnel:tun,proto:'wg',dev:'ovw'+order,server,countries:['de'],servers,other:[],walk:[]}]});
  return {done:true,code:null,api:1,rev:7,mode:'on',limits:{servers_per_wg:32,servers_total:256,ops:200,name:64},
    order:{wg:{mode:'fastest',mode_own:false,pin:null,ids:['s1','s2','s3','s4','s5']},ovpn:{mode:'list',mode_own:true,pin:null,ids:[]}},
    accounts:[{id:'i1',provider:'fixture',servers:5}],profiles:[],
    servers:[S('s1','carrier',20,{carries:['c1']}),S('s2','dead',null),S('s3','carrier',30,{carries:['c3']}),S('s4','alive',40),S('s5','off',null,{enabled:false})],
    lines:[{line:'c1',role:'pair',set:null,name:null,enabled:true,order:0,active:'t1',primary:'t1',end:'block',off:'pair',fallback:null,other_protocol:false,members:[{tunnel:'t1',proto:'wg',dev:'ovw1',server:'s1',countries:null,servers:['s1','s2','s3','s4','s5'],other:[],walk:[]}]},
      lane('c2','Grey',1,false,'t2',null,['s4']),lane('c4','Red',2,true,'t4','s2',['s2']),lane('c3','Green',3,true,'t3','s3',['s3','s4','s5','s2'])],
    removed:[],last_edit:null,unsupported:['devices','dns_rework']};
}
function mod(lang,hooks){
  const log=[],toasts=[],dlgs=[];
  const ctx={t:(ru,en)=>lang==='ru'?ru:en,esc,fmtTime:()=>'12:00',toast:x=>toasts.push(x),later:f=>setTimeout(f,0),dlg:o=>{dlgs.push(o);return o;},
    rpcCall:(method,params)=>(...args)=>{const q={method};(params||[]).forEach((k,i)=>{q[k]=args[i];});log.push(plain(q));return Promise.resolve((q.action==='servers_get'||q.part==='servers')?fixture():{done:true});}};
  const box={baseclass:{extend:o=>o},setTimeout,Promise};vm.createContext(box);
  const api=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',box).create(Object.assign(ctx,{ownStatus:()=>ctx.rpcCall('ownvpn_status',[])()}));
  return {T:api._t,log,toasts,dlgs,open:()=>api.open(null,hooks||{})};
}
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru',m=mod(lang);await m.open();let h=m.T.html();
    const tiles=[...h.matchAll(/data-ltile="([a-z0-9]+)" data-lst="([gnr])"/g)].map(x=>x[1]+':'+x[2]);
    assert.deepStrictEqual(tiles,['c3:g','c4:r','c2:n'],lang+' green on top, red, grey at the bottom: '+tiles);
    assert(!/data-ltile="c1"/.test(h),lang+' the pair is not a lane tile');
    const tile=id=>h.slice(h.indexOf('data-ltile="'+id+'"'),h.indexOf('</div></div>',h.indexOf('data-ltile="'+id+'"')));
    assert(/data-sv="tsw"/.test(tile('c3'))&&/data-sv="ttg"/.test(tile('c3'))&&/data-sv="topen"/.test(tile('c3')),lang+' green tile: switch, off, set up');
    assert(tile('c3').includes('198.51.100.3'),lang+' the IP of the carrying server on the tile');
    assert(tile('c4').includes('VPN-OWN-073')&&!/data-sv="tsw"/.test(tile('c4')),lang+' red tile: the code, no switch');
    assert(tile('c2').includes(ru?'Включить':'Switch on'),lang+' grey tile: switch on');
    assert(!/data-lpanel/.test(h),lang+' closed by default');
    // «Настроить»: the servers of the lane in place, carrying first, switched off last, adding preselected into the lane
    m.T.run('topen',{l:'c3'});h=m.T.html();
    const pan=h.slice(h.indexOf('data-lpanel="c3"'));
    const rows=[...pan.slice(0,pan.indexOf('</table>')).matchAll(/<tr data-id="([a-z0-9]+)"/g)].map(x=>x[1]);
    assert.deepStrictEqual(rows,['s3','s4','s2','s5'],lang+' carrying first, answering, bad, off last: '+rows);
    assert(/data-sv="tadd" data-l="c3" data-p="wg"/.test(pan)&&/data-sv="upload"/.test(pan)&&/data-sv="gl"/.test(pan),lang+' add, load, from GL in the card');
    m.T.run('tadd',{l:'c3',p:'wg'});const d=m.dlgs[m.dlgs.length-1];
    assert(/value="t3" checked/.test(d.body)&&!/value="t1" checked/.test(d.body),lang+' a new server goes into this lane');
    m.T.run('topen',{l:'c3'});assert(!/data-lpanel/.test(m.T.html()),lang+' closes again');
    // «Выключить» stages the lane switch; «Переключить» asks to move to the next live server of the lane on the lane's tunnel
    m.T.run('ttg',{l:'c3'});assert.strictEqual(m.T.state().E['lane:c3'].v,false,lang+' off is a draft');
    m.T.run('ttg',{l:'c3'});assert(!m.T.state().E['lane:c3'],lang+' back');
    const n0=m.dlgs.length;m.T.run('tsw',{l:'c3'});const g=m.dlgs[n0];
    assert(g&&g.body.includes('s4'),lang+' switch: the next live server s4');
    g.buttons[1].fn({say:()=>{},all:()=>[]});await flush();
    const sn=m.log.filter(x=>x.action==='server_now').pop();assert(sn&&sn.tunnel==='t3'&&sn.server==='s4',lang+' server_now on the lane tunnel: '+JSON.stringify(sn));
    m.T.run('tsw',{l:'c4'});assert(m.toasts.length,lang+' red lane: nothing to switch, says so');
    if(!ru)assert(!/[А-Яа-яЁё]/.test(h.slice(h.indexOf('data-ltiles'),h.indexOf('</section>',h.indexOf('data-ltiles')))),'EN tiles have no Russian');
    // a13-128 (Nano a127full X1): a lane that rides the pair's carrier (status lanes[].follow) is GREEN «rides the pair», no VPN-OWN-073, no «Switch»
    const f=mod(lang,{status:()=>({lanes:[{set:'red',follow:{via:'t1',dev:'ovw1'}}]})});await f.open();const fh=f.T.html();
    const ft=[...fh.matchAll(/data-ltile="([a-z0-9]+)" data-lst="([gnr])"/g)].map(x=>x[1]+':'+x[2]);
    assert.deepStrictEqual(ft,['c4:g','c3:g','c2:n'],lang+' the following lane is green: '+ft);
    const ftile=fh.slice(fh.indexOf('data-ltile="c4"'),fh.indexOf('</div></div>',fh.indexOf('data-ltile="c4"')));
    assert(/data-lfollow="t1"/.test(ftile)&&!ftile.includes('VPN-OWN-073')&&!/data-sv="tsw"/.test(ftile)&&/data-sv="ttg"/.test(ftile)&&/data-sv="topen"/.test(ftile),lang+' follow tile: the pair tunnel, no 073, no switch, off + set up stay');
    assert(ftile.includes(ru?'едет за парой':'rides the pair'),lang+' follow tile says it');
    // Nano a128 X1: the pair's carrier it rides is failing -> NOT green (the flag alone does not mean «works»)
    const fd=mod(lang,{status:()=>({lanes:[{set:'red',follow:{via:'t1',dev:'ovw1'}}],tunnels:[{tunnel:'t1',fails:2}]})});await fd.open();
    const fdt=[...fd.T.html().matchAll(/data-ltile="([a-z0-9]+)" data-lst="([gnr])"/g)].map(x=>x[1]+':'+x[2]);
    assert(fdt.includes('c4:r'),lang+' the carrier is failing: the following lane is not green: '+fdt);
  }
  console.log('PASS: a13-126 lane tiles');
})().catch(e=>{console.error(e);process.exit(1);});
