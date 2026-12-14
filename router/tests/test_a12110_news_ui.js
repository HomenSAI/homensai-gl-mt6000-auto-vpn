// a12-110 news (owner 30.11.2026 «Макет подходит», private/fix-a1270/news-ticker): the page side of the news line and the update check.
//  - the line under the header: no items / setting off = no line; desktop = the running text (a run-time class, no inline style), the kind pill,
//    «Обновить до …», «1 / N», ❚❚ ☰ ✕; ❚❚ / prefers-reduced-motion = one item without the run; phone width = ‹ › ☰ ✕ and the text under them
//  - ✕ remembered per id in localStorage (an «ВАЖНО» item only until the next open), the panel «Новости и обновления» with «проверено HH:MM
//    через VPN», the source and «Проверить сейчас» (RPC ownvpn news_check by owner), the page asks for ONE fetch when the module says due
//  - the window «Обновление»: version, SHA-256, signature state, the risk text; the link only after «Я понимаю риски»; nothing installs
//  - the settings rows news / news_channel (RPC ownvpn set:news / set:news_channel), RU / EN; the router's text is always escaped
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
const ST=news=>({mode:'off',code:'VPN-OWN-001',full_control:FC,settings:{hold_gl:true,bridge:'on',news:1,news_channel:0},news});
const T0=Math.floor(Date.parse('2026-11-30T11:40:00')/1000);
const ITEMS=[
  {id:'a110-ready',kind:'ready',date:'2026-11-30T14:10:00Z',version:'2.1.0-alpha12-110',channel:'alpha',text:{ru:'Версия -110 готова',en:'Version -110 is ready'},link:'https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/releases/tag/v2.1.0-alpha12-110',until:'','for':''},
  {id:'a111-work',kind:'work',date:'2026-11-30T11:45:00Z',version:'',channel:'alpha',text:{ru:'-111: доверие к флешке <script>x</script>',en:'-111: stick trust'},link:'',until:'','for':''},
  {id:'sec-388',kind:'important',date:'2026-11-28T09:00:00Z',version:'',channel:'',text:{ru:'Переустановите пакет',en:'Reinstall the package'},link:'https://evil.example/x',until:'','for':''}];
const UPD={version:'2.1.0-alpha12-110',channel:'alpha',tag:'v2.1.0-alpha12-110',date:'2026-11-30',link:ITEMS[0].link,sha256:'ab'.repeat(32),sig:'',text:ITEMS[0].text};
const VIEW=over=>Object.assign({on:true,channel:1,items:ITEMS,update:UPD,installed:'2.1.0-alpha12-109',t:T0,via:'own',why:null,'try':T0,due:false,running:false,wait:0,src:'github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/news',n:4},over||{});
async function page(lang,opts){
  opts=opts||{};
  const p=load({lang,storage:opts.storage,answers:{ownvpn_status:()=>ST(opts.brief===undefined?{on:true,n:4,due:false}:opts.brief),
    ownvpn_view:args=>args[0]==='news_get'?{done:true,code:null,why:null,news:opts.view||VIEW()}:{},
    ownvpn:args=>args[0]==='news_check'?{done:true,code:null,why:null,wait:0,news:opts.view||VIEW()}:{}}});
  if(opts.mq)p.c.matchMedia=q=>({matches:opts.mq(q)});
  p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();
  p.T.B['news.line']();await flush();p.T.snap();
  return p;
}
const el=n=>({getAttribute:k=>k==='data-n'?n:null,checked:false});
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    {  // the desktop line as the mock
      const p=await page(lang),T=p.T,h=T.B['news.line']();
      assert(p.calls.some(c=>c.method==='ownvpn_state'&&c.args[0]==='news'),lang+' the news are read through ownvpn_state part news (a13-137: the one read method)');
      assert(h.includes('data-news-mode="run"')&&/class="hvn-run hvn-d\d+"/.test(h),lang+' the text runs (the duration is a class: no inline style)');
      assert(!/style="/.test(h),lang+' no inline style (CSP)');
      assert(h.includes(ru?'>ГОТОВО<':'>READY<')&&h.includes(ru?'Обновить до -110':'Update to -110'),lang+' the ready pill and the update button');
      assert(h.includes('1 / 3'),lang+' the counter');
      assert(h.includes('data-n="pause"')&&h.includes('data-n="panel"')&&h.includes('data-n="close"'),lang+' ❚❚ ☰ ✕');
      assert(h.includes(ru?'>В РАБОТЕ<':'>IN PROGRESS<')&&h.includes(ru?'>ВАЖНО<':'>IMPORTANT<'),lang+' the other kinds in the run');
      if(ru)assert(h.includes('&lt;script&gt;')&&!h.includes('<script>'),'the router text is escaped');
      assert(h.indexOf('hvn-pill ok')<h.indexOf('hvn-lane')&&h.indexOf('hvn-act')>h.indexOf('hvn-lane')&&h.indexOf('data-news-count')>h.indexOf('hvn-act'),lang+' the order of the mock: pill, text, action, counter, tools');
      // ❚❚: no run, one item, ▶
      T.newsAct(el('pause'));let s=T.B['news.line']();
      assert(s.includes('data-news-mode="still"')&&!s.includes('hvn-run')&&s.includes('hvn-one')&&s.includes('▶')&&s.includes('aria-pressed="true"'),lang+' paused');
      T.newsAct(el('pause'));
      // ☰ the panel
      T.newsAct(el('panel'));s=T.B['news.line']();
      assert(s.includes('data-news-panel')&&s.includes(ru?'Новости и обновления':'News and updates'),lang+' the panel');
      const hm=String(new Date(T0*1000).getHours()).padStart(2,'0')+':'+String(new Date(T0*1000).getMinutes()).padStart(2,'0');
      assert(s.includes((ru?'проверено ':'checked ')+hm+(ru?' через VPN':' through the VPN')),lang+' when and how it was checked');
      assert(s.includes('github.com/HomenSAI/homensai-gl-mt6000-auto-vpn/news'),lang+' the source');
      assert(s.includes('data-news-id="sec-388"')&&!s.includes('evil.example'),lang+' a foreign link is never shown (the page checks again)');
      assert(s.includes(ru?'Проверить сейчас':'Check now'),lang+' «Проверить сейчас»');
      T.newsAct(el('check'));await flush();
      assert(p.calls.some(c=>c.method==='ownvpn'&&c.args[0]==='news_check'&&c.args[1]==='owner'),lang+' the owner check: ownvpn news_check by owner');
      assert(p.toasts.length>0,lang+' the check answers');
      T.newsAct(el('panel'));
      // ✕ the ready item: remembered by id; the important one only for this open
      T.newsAct(el('close'));
      assert.deepEqual(JSON.parse(p.stored['homensai-vpn-news-hidden']),['a110-ready'],lang+' ✕ remembered in localStorage by id');
      assert.deepEqual(T.newsItems().map(x=>x.id),['a111-work','sec-388']);
      T.NEWS.i=1;T.newsAct(el('close'));
      assert.deepEqual(JSON.parse(p.stored['homensai-vpn-news-hidden']),['a110-ready'],lang+' an important item is not stored');
      assert.deepEqual(T.newsItems().map(x=>x.id),['a111-work'],lang+' but hidden until the next open');
      const q=await page(lang,{storage:{'homensai-vpn-news-hidden':'["a110-ready"]'}});
      assert.deepEqual(q.T.newsItems().map(x=>x.id),['a111-work','sec-388'],lang+' the next open: the important item is back, the hidden one stays hidden');
      const bad=await page(lang,{storage:{'homensai-vpn-news-hidden':'{not json'}});
      assert.equal(bad.T.newsItems().length,3,lang+' a broken stored list is ignored');
    }
    {  // the update window: never installs, the link only after the risk checkbox
      const p=await page(lang),T=p.T;
      T.newsAct(el('upd'));
      const m=p.modals[p.modals.length-1];
      assert(m&&m.title.includes(ru?'Обновление':'Update'),lang+' the window «Обновление»');
      assert(m.body.includes('2.1.0-alpha12-110')&&m.body.includes('ab'.repeat(32)),lang+' version and SHA-256');
      assert(m.body.includes('data-upd-sig="none"')&&m.body.includes(ru?'отсутствует':'missing'),lang+' the signature state');
      assert(m.body.includes('data-upd-risk')&&m.body.includes(ru?'Я понимаю риски':'I understand the risks'),lang+' the risk text and checkbox');
      assert(/data-news-link[^>]*aria-disabled="true"/.test(m.body)&&!/data-news-link[^>]*href=/.test(m.body),lang+' the link is closed before the checkbox');
      assert(!/install|установить сейчас/i.test(m.body.replace(/installing|installed|Установлена|установк|install /gi,'')),lang+' no install action');
      assert.equal(m.buttons.length,1,lang+' only «Закрыть»');
      T.NEWS.ack=true;const h2=T.newsUpdateHTML(UPD);
      assert(new RegExp('data-news-link[^>]*href="'+UPD.link.replace(/[.?]/g,'\\$&')).test(h2),lang+' the link after «Я понимаю риски»');
      const sig=T.newsUpdateHTML(Object.assign({},UPD,{sig:'abc='}));
      assert(sig.includes('data-upd-sig="unverified"'),lang+' a present signature is still not verified');
      T.NEWS.ack=false;
    }
    {  // reduced motion and the phone
      const r=await page(lang,{mq:q=>q.includes('reduce')});
      const hr=r.T.B['news.line']();
      assert(hr.includes('data-news-mode="still"')&&!hr.includes('hvn-run'),lang+' prefers-reduced-motion: no run');
      const ph=await page(lang,{mq:q=>q.includes('max-width')});
      const h=ph.T.B['news.line']();
      assert(h.includes('data-news-mode="phone"')&&h.includes('data-n="prev"')&&h.includes('data-n="next"')&&h.includes('data-n="close"'),lang+' phone: ‹ › ✕');
      assert(!h.includes('data-n="pause"')&&!h.includes('hvn-run'),lang+' phone: no run');
      ph.T.newsAct(el('next'));assert(ph.T.B['news.line']().includes('2 / 3'),lang+' › goes to the next item');
      ph.T.newsAct(el('prev'));ph.T.newsAct(el('prev'));assert(ph.T.B['news.line']().includes('3 / 3'),lang+' ‹ wraps round');
      // a12-110 integ: ☰ on the phone too - the panel «Новости и обновления» and «Проверить сейчас» are reachable at phone width
      assert(h.includes('data-n="panel"')&&h.includes('aria-expanded="false"'),lang+' phone: ☰ present');
      ph.T.newsAct(el('panel'));const hp=ph.T.B['news.line']();
      assert(hp.includes('data-news-mode="phone"')&&hp.includes('data-news-panel')&&hp.includes('data-n="check"'),lang+' phone: ☰ opens the panel with «Проверить сейчас»');
      assert(hp.includes('data-n="panel"')&&hp.includes('aria-expanded="true"'),lang+' phone: ☰ shows the panel is open');
      const before=ph.calls.filter(c=>c.method==='ownvpn'&&c.args[0]==='news_check'&&c.args[1]==='owner').length;
      ph.T.newsAct(el('check'));await flush();
      assert.equal(ph.calls.filter(c=>c.method==='ownvpn'&&c.args[0]==='news_check'&&c.args[1]==='owner').length,before+1,lang+' phone: «Проверить сейчас» asks the module');
      ph.T.newsAct(el('panel'));assert(!ph.T.B['news.line']().includes('data-news-panel'),lang+' phone: ☰ closes the panel');
    }
    {  // no items / off / due
      const e=await page(lang,{view:VIEW({items:{},update:null})});
      assert.equal(e.T.B['news.line'](),'',lang+' no items = no line (the Lua twin\'s {} is an empty list)');
      const o=await page(lang,{brief:{on:false,n:0,due:false}});
      assert.equal(o.T.B['news.line'](),'',lang+' the setting off = no line');
      assert(!o.calls.some(c=>c.method==='ownvpn_view'),lang+' off: nothing is read');
      const d=await page(lang,{brief:{on:true,n:0,due:true}});
      d.T.B['news.line']();await flush();d.T.B['news.line']();await flush();
      assert.equal(d.calls.filter(c=>c.method==='ownvpn'&&c.args[0]==='news_check'&&c.args[1]==='page').length,1,lang+' due: ONE fetch asked per page open');
    }
    {  // the settings rows
      const p=await page(lang),T=p.T,row=T.setRow('news'),ch=T.setRow('news_channel');
      assert(row&&row.ctl==='toggle'&&row.def===true&&row.save.action==='set:news',lang+' news: on by default');
      assert.deepEqual(T.setCall(row,false),['ownvpn',['action','version'],['set:news',0]],lang+' switched off through set:news 0');
      assert(ch&&ch.ctl==='select'&&ch.def==='0'&&ch.save.action==='set:news_channel',lang+' the channel: stable only by default');
      assert.deepEqual(ch.opts.map(o=>o[0]),['0','1']);
      assert(T.setValid(ch,'1')&&!T.setValid(ch,'2'),lang+' only 0 / 1');
      assert(row.help[0].includes('только через VPN')&&!/[А-Яа-яЁё]/.test(row.help[1]),lang+' the help text RU / EN');
      assert(T.setRowHTML(ch).includes('<option value="0" selected'),lang+' stable only is shown as saved');
    }
  }
  console.log('test_a12110_news_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
