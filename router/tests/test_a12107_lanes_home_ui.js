// a12-107 (owner 29.11 12:42 + 12:55): the lanes card of «Главная» on the SHIPPED page, with the 8-lane fixture of the preview
// (qa/ui-preview/fixture-own.js ?sc=lanes8: 5 carry, 1 switching, 1 all dead, 1 off):
//   - ONE card under the pair cards; its view switch «Таблица» / «Плитки» / «Карта» in the top-right corner (the card head), default «Плитки»
//   - every view renders all 8 lanes, working first (by latency), problems and the switched-off lane at the bottom; the summary bar above all
//   - the choice is remembered per browser (localStorage, through the try/catch store); a broken storage falls back to «Плитки»
//   - RU / EN labels; codes «VPN-OWN-NNN (005-015-NNN) — decoding»; 0-1 lanes = one short line instead of the views
//   - «Выключить» / «Включить» = the existing write (ownvpn_view servers_get -> ownvpn edit op lane) after a confirmation; «Переключить…» = a link
//   - the CSS has no rule that widens the page (min-width 0, wrapping, the phone table / tree rules, no fixed widths over 390 px)
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,ROOT,CSS}=require('./approved_page');
const strip=h=>String(h).replace(/<[^>]*>/g,'').replace(/&nbsp;|&#39;|&quot;|&amp;/g,' ').replace(/\s+/g,' ');
const flush=()=>new Promise(r=>setTimeout(r,30));

function fixture(){
  const c={location:{search:'?sc=lanes8'},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,JSON};
  c.window=c;vm.createContext(c);
  vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
  assert.strictEqual(c.HV_SCN,'lanes8','the fixture knows the scenario lanes8');
  return JSON.parse(JSON.stringify(c.fixtureOwn()));
}
const F=fixture();
assert.strictEqual(F.lanes.length,8,'the fixture has 8 lanes');
const ORDER=['Работа (Польша)','YouTube','Игры','Стриминг США','Банк','Торренты','Украина','Резерв Нидерланды'];
function page(lang,storage,mutate){
  const P=load({lang,storage:storage||{}});
  const s=JSON.parse(JSON.stringify(F));if(mutate)mutate(s);
  P.T.ovTake(s);P.T.HV.page='home';
  return P;
}
function names(html){return [...html.matchAll(/data-lh-lane="([^"]+)"/g)].map(m=>m[1]);}
const ids=html=>names(html).filter((x,i,a)=>a.indexOf(x)===i);
const byName={};F.lanes.forEach(l=>{byName[l.name]=l.channel;});
const WANT=ORDER.map(n=>byName[n]);

(async()=>{
  // ---------- the source wiring ----------
  const shell=fs.readFileSync(path.join(ROOT,'router/ui/shell.js'),'utf8');
  assert((shell.match(/data-b="sh\.lanes"/g)||[]).length===2,'both views (Ф-5, Ф-1) carry the lanes card');
  assert(/data-b="sh\.pair"><\/div>'\+\(S0\(\)\.src==='gl'\?'<div data-b="manual"><\/div>':''\)\+'<div data-b="sh\.work"><\/div><div data-b="sh\.lanes">/.test(shell),'the card stands right under the pair cards (a13-137: after «Работающие линии»)');
  assert(shell.includes('data-b="sh.events'),'the home page keeps the events');
  for(const keep of ['sh.day','sh.trans','sh.lines','sh.state','sh.bandr'])assert(shell.includes('data-b="'+keep+'"'),'the home page keeps '+keep);
  const build=fs.readFileSync(path.join(ROOT,'router/build_sidebar_ui.py'),'utf8');
  assert(/'lanes_home\.js'/.test(build)&&/lanes_home\.css/.test(build),'the generator ships the card and its stylesheet');

  for(const lang of ['ru','en']){
    const ru=lang==='ru',W=(a,b)=>ru?a:b;
    // ---------- default «Плитки», the switch in the card head ----------
    const P=page(lang);
    const snap=P.T.infoSnap();
    assert.strictEqual(snap.src,'own',lang+' own VPN snapshot');
    assert.deepStrictEqual([...snap.lanes.list.map(l=>l.id)],WANT,lang+' the order: working by latency, then switching, dead, off');
    assert.deepStrictEqual(JSON.parse(JSON.stringify(snap.lanes.cnt)),{ok:5,sw:1,dead:1,none:0,off:1},lang+' the counts');
    const home=P.T.pages.home();
    assert(home.indexOf('data-b="sh.pair"')<home.indexOf('data-b="sh.lanes"')&&home.indexOf('data-b="sh.lanes"')<home.indexOf('data-b="sh.day"'),lang+' under the pair, above the day / transitions');
    const card=P.T.B['sh.lanes']();
    assert(/data-lh-view="tiles"/.test(card),lang+' default view = tiles');
    const head=card.match(/<div class="lhhead">([\s\S]*?)<div class="lhsum">/)[1];
    assert(/data-lh-switch/.test(head),lang+' the switch is in the card head (top-right: .lhhead space-between, the switch last)');
    assert(head.lastIndexOf('data-lh-switch')>head.indexOf('class="lbl"'),lang+' the switch comes after the title (right side)');
    for(const [v,r,e] of [['table','Таблица','Table'],['tiles','Плитки','Tiles'],['map','Карта','Map']])
      assert(new RegExp('data-act="lhview" data-v="'+v+'" aria-pressed="'+(v==='tiles')+'">'+W(r,e)+'<').test(head),lang+' switch button '+v);
    // the summary bar above
    const sum=strip(card.match(/data-lh-sum>([\s\S]*?)<\/div>/)[1]);
    assert.strictEqual(sum.trim(),W('8 линий: 5 несут · 1 переключается · 1 блокировка · 1 выключена','8 lanes: 5 carry · 1 switching · 1 blocked · 1 off'),lang+' the summary line');
    assert((card.match(/<i class="lhs-(ok|sw|dead|off)" data-pct=/g)||[]).length===4,lang+' the share bar has a segment per present state');
    // codes with the numeric code and decoding
    const txt=strip(card);
    assert(/VPN-OWN-073 \(005-015-073\) — /.test(txt),lang+' the dead lane shows its code with the decoding');
    assert(/VPN-OWN-012 \(005-015-012\) — /.test(txt),lang+' the switching lane shows its last event code');
    assert(/VPN-OWN-191 \(005-015-191\) — /.test(txt),lang+' the off lane says why');
    assert(txt.includes(W('рабочих 0 из 4','working 0 of 4')),lang+' all servers of the Ukraine lane are dead');
    assert(txt.includes(W('без сбоев','no failure for')),lang+' time without a failure');
    assert(txt.includes(W('перебор ','trying for ')),lang+' the walk time of the switching lane');

    // ---------- every view: all 8 lanes, the same order, the summary bar ----------
    for(const v of ['table','tiles','map']){
      const Q=page(lang,{'homensai-vpn-lanes-view':v});
      const h=Q.T.B['sh.lanes']();
      assert(new RegExp('data-lh-view="'+v+'"').test(h)&&new RegExp('data-lh-view-body="'+v+'"').test(h),lang+' '+v+': remembered choice applied');
      assert.deepStrictEqual(ids(h),WANT,lang+' '+v+': all 8 lanes, working first');
      assert(h.indexOf('data-lh-sum')<h.indexOf('data-lh-view-body'),lang+' '+v+': the summary bar is above the view');
      assert(/data-act="lhonoff" data-l="c8" data-on="1">/.test(h),lang+' '+v+': the off lane offers «Включить»');
      assert(/data-act="lhonoff" data-l="c4" data-on="0">/.test(h)&&/data-act="lhgo" data-l="c4"/.test(h),lang+' '+v+': a working lane offers «Переключить…» / «Выключить»');
      for(const n of ORDER)assert(h.includes(n),lang+' '+v+': lane name '+n);
      if(v==='table'){
        assert(/data-lh-pair/.test(h)&&h.indexOf('data-lh-pair')<h.indexOf('data-lh-lane'),lang+' table: the main pair row is pinned first');
        assert(strip(h).includes(W('Работают · 5','Working · 5'))&&strip(h).includes(W('Проблемы и выключенные · 3 — всегда внизу','Problems and switched off · 3 — always at the bottom')),lang+' table: the two groups');
        assert((h.match(/class="lhcl st-/g)||[]).length===3,lang+' table: a code line under every problem row');
        assert((h.match(/<td[^>]* data-l="/g)||[]).length===9*6,lang+' table: every cell carries its label for the phone cards');
      }
      if(v==='map'){
        assert(/class="lhrt"/.test(h)&&/data-lh-pair/.test(h),lang+' map: the router and the main pair');
        const right=h.slice(h.indexOf('lhcol lhrr'));
        assert(right.indexOf('data-lh-lane="c5"')>0&&right.indexOf('data-lh-lane="c8"')>right.indexOf('data-lh-lane="c6"'),lang+' map: the problems at the bottom of the right column');
      }
    }
    // ---------- switching the view: stored, painted ----------
    const S={};const R=page(lang,S);
    R.T.LH.setView('map');assert.strictEqual(R.stored['homensai-vpn-lanes-view'],'map',lang+' the choice is stored');
    assert.strictEqual(R.T.LH.view(),'map',lang+' and read back');
    R.T.LH.setView('nonsense');assert.strictEqual(R.T.LH.view(),'map',lang+' an unknown view is refused');
    const bad=page(lang,{'homensai-vpn-lanes-view':'<x>'});assert.strictEqual(bad.T.LH.view(),'tiles',lang+' a damaged value falls back to tiles');

    // ---------- 0 / 1 / 2 lanes ----------
    const z=page(lang,{},s=>{s.lanes=[];});
    const zc=z.T.B['sh.lanes']();
    assert(/data-lh-none/.test(zc)&&!/data-lh-switch/.test(zc)&&strip(zc).includes(W('Линий нет — весь трафик идёт по основной паре.','No lanes — all traffic goes through the main pair.')),lang+' 0 lanes: one line, no views');
    assert(/data-act="lhgo"/.test(zc),lang+' 0 lanes: the link to «Серверы и линии»');
    const one=page(lang,{},s=>{s.lanes=s.lanes.slice(0,1);}).T.B['sh.lanes']();
    assert(/data-lh-few="1"/.test(one)&&!/data-lh-switch/.test(one),lang+' 1 lane: the short line');
    const two=page(lang,{},s=>{s.lanes=s.lanes.slice(0,2);}).T.B['sh.lanes']();
    assert(/data-lh-switch/.test(two)&&ids(two).length===2,lang+' 2 lanes: the card with its views');
    // GL mode: no own lanes card (the GL lanes stay in «Линии»)
    const gl=page(lang,{},s=>{s.mode='off';});
    assert.strictEqual(gl.T.infoSnap().src,'gl',lang+' GL leads');assert.strictEqual(gl.T.B['sh.lanes'](),'',lang+' no own lanes card with GL');

    // a13-128 (Nano a127full X1): a lane with status lanes[].follow rides the pair's carrier - it works (st ok), never «dead»
    {const fp=page(lang,{},s=>{s.lanes=s.lanes.map((l,i)=>i===0?Object.assign({},l,{follow:{via:'t1',dev:'ovw1'}}):l);});
      const fl=fp.T.infoSnap().lanes.list,x=fl.filter(l=>l.follow)[0];
      assert(x&&x.st==='ok'&&x.follow.via==='t1'&&x.code===null,lang+' following lane: ok, no code: '+JSON.stringify(x&&{st:x.st,code:x.code}));
      assert(x.server===W('через туннель пары','through the pair tunnel'),lang+' following lane: says through the pair tunnel');
      // Nano a128 X1: the pair's carrier it rides is failing -> not «ok»
      const fq=page(lang,{},s=>{s.lanes=s.lanes.map((l,i)=>i===0?Object.assign({},l,{follow:{via:'t1',dev:'ovw1'}}):l);s.tunnels=(s.tunnels||[]).filter(z=>z.tunnel!=='t1').concat([{tunnel:'t1',fails:3}]);});
      const y=fq.T.infoSnap().lanes.list.filter(l=>l.follow)[0];
      assert(y&&y.st!=='ok',lang+' following lane on a failing carrier is not ok: '+(y&&y.st));}

    // ---------- «Выключить»: confirmation, then servers_get -> edit op lane (the existing write) ----------
    const answers={ownvpn_view:()=>({rev:17,lines:[]}),ownvpn:()=>({done:true,code:'VPN-OWN-191'})};
    const A=load({lang,answers});A.T.ovTake(JSON.parse(JSON.stringify(F)));
    A.T.LH.onOff('c4',false);
    assert.strictEqual(A.modals.length,1,lang+' a confirmation first');
    assert.strictEqual(A.methods().filter(m=>m.indexOf('ownvpn')===0).length,0,lang+' nothing written before the confirmation');
    assert(strip(A.modals[0].body).includes(W('её адреса пойдут через основную пару','its addresses go through the main pair')),lang+' the confirmation says what happens');
    A.modals[0].buttons[1].fn();await flush();await flush();
    const ed=A.calls.filter(c=>c.method==='ownvpn')[0];
    assert(A.calls.some(c=>c.method==='ownvpn_state'&&c.args[0]==='servers'),lang+' the revision is read');
    assert(ed&&ed.args[0]==='edit'&&ed.args[1]===17&&JSON.stringify(ed.args[3])===JSON.stringify([{op:'lane',line:'c4',on:false}]),lang+' the existing edit write with op lane');
    assert(A.toasts.some(m=>/VPN-OWN-191 \(005-015-191\)/.test(m)),lang+' the answer code is shown');
    // a13-126 (walk -125: «нет ответа роутера»): a lost answer of the edit reads the state again - the lane already off = done, no failure;
    // still not as wanted = the same request (same rid) once more
    for(const applied of [true,false]){
      let reads=0;const lost={ownvpn_view:()=>{reads++;return {rev:17,lines:[{line:'c4',enabled:!(applied||reads>2)}]};},ownvpn:()=>Promise.reject(new Error('timeout'))};
      const Lz=load({lang,answers:lost});Lz.T.ovTake(JSON.parse(JSON.stringify(F)));Lz.T.LH.state.lostMs=20;Lz.T.LH.onOff('c4',false);Lz.modals[0].buttons[1].fn();
      for(let i=0;i<60&&Lz.modals.length<2&&!Lz.toasts.length;i++)await new Promise(r=>setTimeout(r,100));
      const eds=Lz.calls.filter(c=>c.method==='ownvpn');
      if(applied){assert.strictEqual(eds.length,1,lang+' applied: not sent again');assert.strictEqual(Lz.modals.length,1,lang+' applied: no failure window');assert(Lz.toasts.length,lang+' applied: says done');}
      else{assert(eds.length===2&&eds[0].args[2]===eds[1].args[2],lang+' not applied: the same request once more');}
    }
  }

  // ---------- the CSS: no page-level overflow rules ----------
  const css=fs.readFileSync(path.join(ROOT,'router/ui/lanes_home.css'),'utf8'),shipped=fs.readFileSync(CSS,'utf8');
  assert(shipped.includes('.hvx .lhtiles{'),'the shipped stylesheet carries the card CSS');
  assert(/\.hvx \.lhtiles\{display:grid;grid-template-columns:repeat\(auto-fill,minmax\(220px,1fr\)\)/.test(css),'tiles: as many columns as fit (one per row at 390 px)');
  assert(/@container \(max-width:760px\)\{\s*\.hvx \.lhmap\{display:block/.test(css),'map: a vertical tree in a narrow card / phone');
  assert(/@container \(max-width:900px\)\{[\s\S]*\.hvx \.lhtab td\[data-l\]::before\{content:attr\(data-l\)/.test(css),'table: «field: value» cards on a phone');
  assert(/\.hvx \.lhcard\{container-type:inline-size;min-width:0\}/.test(css),'the card never widens its track');
  assert(/\.hvx \.lhsrv\{overflow-wrap:anywhere\}/.test(css),'long server names wrap');
  assert(!/style="/.test(fs.readFileSync(path.join(ROOT,'router/ui/lanes_home.js'),'utf8')),'no inline style attributes (CSP): widths through data-pct');
  for(const m of css.matchAll(/(?:^|[;{])\s*(?:min-)?width:(\d+)px/g))assert(Number(m[1])<=233,'no fixed width over 233 px ('+m[0]+')');
  console.log('test_a12107_lanes_home_ui: OK');
})().catch(e=>{console.error(e);process.exit(1);});
