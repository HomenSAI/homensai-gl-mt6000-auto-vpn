// a12-108 fw (owner 29.11 20:13 «a module that at boot after a firmware update checks whether our program is compatible with the new
// firmware; if not - an error is shown and we cannot work on it»): the SHIPPED page.
//  - status.fwcompat of the module with banner:true -> a red bar (role=alert) with VPN-OWN-466 + numeric code + decoding on top of EVERY
//    page (Главная, Настройки, Серверы, Журнал, Помощь), the board / firmware facts in words, what to do, «Проверить снова» and the Help link;
//  - no bar for a compatible firmware, for an incompatible one that is not relevant (a board the module is not for, never used), or with no
//    record at all (an older module);
//  - «Проверить снова» sends RPC ownvpn fwcheck and takes the returned status: a compatible answer ends the bar (toast), a refusal opens
//    the failure window with the code;
//  - the Help topic own-firmware-upgrade is in the category «Свой VPN», in the shipped help module and in the generated docs (RU / EN),
//    every code written first as code + numeric code + decoding.
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {load,strip,ROOT}=require('./approved_page');
const rd=p=>fs.readFileSync(path.join(ROOT,p),'utf8').replace(/\r\n/g,'\n');
const flush=()=>new Promise(r=>setTimeout(r,30));
const FW={state:'incompatible',code:'VPN-OWN-466',why:['firmware'],changed:['firmware'],relevant:true,banner:true,by:'boot',t:1764440000,
  facts:{board:'glinet,mt3000-snand',firmware:'4.13.0',build:'1300',kernel:'5.4.230',init_sha256:'a'.repeat(64)},
  prev:{board:'glinet,mt3000-snand',firmware:'4.11.0',build:'1147',kernel:'5.4.211',init_sha256:'b'.repeat(64)}};
const click=(p,act)=>{p.T.HV.root={contains:()=>true};p.T.onClick({target:{closest:()=>({dataset:{act},tagName:'BUTTON',getAttribute(){return null;},setAttribute(){}})},preventDefault(){},stopPropagation(){}});p.T.HV.root=null;};

function withFw(p,fw){const s=p.T.ovSt()||{};s.fwcompat=fw;p.T.ovTake(s);p.T.snap();}

(async()=>{
  for(const lang of ['ru','en']){
    const p=load({lang});
    withFw(p,FW);
    const bar=p.T.B['sh.nodata']();
    assert(bar.includes('role="alert"')&&bar.includes('data-fw-banner="firmware"')&&bar.includes('note bad warnbar'),lang+': a red alert bar');
    assert(/VPN-OWN-466/.test(bar)&&/005-015-466/.test(bar),lang+': the code with its numeric code');
    const txt=strip(bar);
    assert(txt.includes('glinet,mt3000-snand')&&txt.includes('4.13.0')&&txt.includes('4.11.0'),lang+': the board, the firmware and the previous one');
    assert(txt.includes(lang==='ru'?'эта версия прошивки GL не в списке':'this GL firmware version is not in the list'),lang+': why in words');
    assert(txt.includes(lang==='ru'?'Проверить снова':'Check again')&&bar.includes('data-act="fwcheck"'),lang+': the re-check button');
    assert(bar.includes('data-h="own-firmware-upgrade"'),lang+': the Help link');
    assert(txt.includes(lang==='ru'?'VPN ведёт GL своими настройками и своим Kill Switch':'GL runs VPN with its own settings and its own Kill Switch'),lang+': the state in words');
    // every page carries it first
    for(const page of ['home','settings','servers','log','help']){
      const html=p.T.pages[page]();
      assert(html.indexOf('data-b="sh.nodata"')>=0&&html.indexOf('data-b="sh.nodata"')<300,lang+': '+page+' starts with the bar binding');
    }
  }
  {
    const p=load({});
    withFw(p,Object.assign({},FW,{banner:false,relevant:false,why:['board']}));
    assert(!p.T.B['sh.nodata']().includes('data-fw-banner'),'not relevant: no bar');
    withFw(p,Object.assign({},FW,{state:'changed-ok',code:'VPN-OWN-465',why:[],banner:false}));
    assert(!p.T.B['sh.nodata']().includes('data-fw-banner'),'compatible: no bar');
    withFw(p,undefined);
    assert(!p.T.B['sh.nodata']().includes('data-fw-banner'),'no record: no bar');
    withFw(p,[]);
    assert(!p.T.B['sh.nodata']().includes('data-fw-banner'),'a damaged record: no crash, no bar');
  }
  {
    // «Проверить снова»: compatible now -> the bar ends
    let st=null;
    const p=load({answers:{ownvpn:()=>({done:true,code:'VPN-OWN-465',status:st})}});
    withFw(p,FW);
    st=Object.assign({},p.T.ovSt(),{fwcompat:Object.assign({},FW,{state:'changed-ok',code:'VPN-OWN-465',why:[],banner:false})});
    click(p,'fwcheck');await flush();
    const c=p.calls.filter(x=>x.method==='ownvpn');
    assert.strictEqual(c.length,1);assert.deepStrictEqual(c[0].args,['fwcheck',0]);
    assert(!p.T.B['sh.nodata']().includes('data-fw-banner'),'the bar ends after a compatible re-check');
    assert(p.toasts.length===1,'a toast says it');
  }
  {
    // still incompatible -> the failure window with the code, the bar stays
    const p=load({answers:{ownvpn:()=>({done:false,code:'VPN-OWN-466',status:null})}});
    withFw(p,FW);
    click(p,'fwcheck');await flush();
    assert(p.modals.length===1&&JSON.stringify(p.modals[0]).includes('VPN-OWN-466'),'the refusal window names VPN-OWN-466');
    assert(p.T.B['sh.nodata']().includes('data-fw-banner'),'the bar stays');
  }
  // ---------- Help ----------
  const SRC=rd('router/help_panel.inc.js'),PAGE=rd('router/ui/help_page.js');
  const menu=JSON.parse(rd('router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json'));
  const MOD=menu['admin/services/homensai-vpn'].action.path.split('/').pop().replace(/^dashboard/,'');
  const BUILT=rd('router/files/www/luci-static/resources/homensai-vpn/help'+MOD+'.js');
  const DOC_RU=rd('docs/BUILTIN-HELP.ru.md'),DOC_EN=rd('docs/BUILTIN-HELP.en.md');
  const id='own-firmware-upgrade';
  assert(PAGE.includes("'"+id+"':'own'"),'in the category «Свой VPN»');
  assert(BUILT.includes(id),'in the shipped help module');
  assert(DOC_RU.includes('<a id="'+id+'"></a>')&&DOC_EN.includes('<a id="'+id+'"></a>'),'in the generated docs');
  const a=SRC.indexOf("HELP_TOPICS.push({id:'"+id+"'"),b=SRC.indexOf('\n  ]});',a),body=SRC.slice(a,b);
  const seen=new Set(),bad=[];
  for(const m of body.matchAll(/VPN-OWN-(\d{3})(?!\d)( \(005-015-(\d{3})\))?/g)){if(seen.has(m[1]))continue;seen.add(m[1]);if(!m[2]||m[3]!==m[1])bad.push(m[1]);}
  assert.deepStrictEqual(bad,[],'first mention without the numeric code: '+bad.join(','));
  for(const c of ['465','466','467','468','469','480'])assert(seen.has(c),'the topic names VPN-OWN-'+c);
  assert(/Keep settings/.test(body)&&/Сохранить настройки/.test(body),'before / after: keep settings, RU and EN');
  assert(/hs-recover\.sh --mode package/.test(body),'the way back from the USB stick');
  console.log('test_a12108_fw_ui: OK');
})().catch(e=>{console.error(e);process.exit(1);});
