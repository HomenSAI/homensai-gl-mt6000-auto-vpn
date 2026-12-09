// a12-107 usb (owner 29.11 11:45 «писать на флешку - хорошая идея»): the page side of the logs on a USB stick.
//  - the row «Журналы на USB-флешку» (one place: the settings table, section 1): auto / off / stick only, saved by RPC ownvpn set:usb_logs
//  - under the select: «Журналы: USB-флешка (свободно N МБ)» / «внутренняя память» (+ the code of a lost / full stick) / «только RAM»
//  - the window «Свой VPN» shows the same place; the Help topic own-usb-logs is in the category «Свой VPN» and the settings context
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {load,ROOT,strip}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
const CAR={channels:[{channel:'c1',role:'pair',tunnel:'t1',kind:'wg',server:'s1'}],tunnels:[{tunnel:'t1',dev:'wg0',server:'s1',fails:0}]};
const ST=over=>Object.assign({mode:'on',code:'VPN-OWN-051',full_control:FC,settings:{hold_gl:true,bridge:'on',usb_logs:1,stops:{master:'on',rules:{}}}},CAR,over||{});
async function page(lang,status){
  const p=load({lang,answers:{ownvpn_status:()=>status}});
  p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();return p;
}
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    {
      const p=await page(lang,ST({logs:{setting:1,target:'usb',free_mb:900,dir:'HomenSAI/GL-MT3000',fs:'vfat',code:'VPN-OWN-396'}}));
      const T=p.T,row=T.setRow('usb_logs');
      assert(row&&row.sec===1&&row.ctl==='select'&&row.save.kind==='ownvpn'&&row.save.action==='set:usb_logs',lang+' the one row of the setting');
      assert.deepEqual(row.opts.map(o=>o[0]),['0','1','2'],lang+' off / auto / stick only');assert.equal(row.def,'0',lang+' off by default (owner 29.11 13:58)');
      assert(row.help[0].includes('VPN-OWN-397')&&row.help[1].includes('FAT32')&&!/[А-Яа-яЁё]/.test(row.help[1]),lang+' the help text RU / EN');
      const h=T.setRowHTML(row);
      assert(h.includes('<option value="1" selected'),lang+' the saved value is selected');
      assert(h.includes(ru?'Журналы: USB-флешка (свободно 900 МБ)':'Logs: USB stick (free 900 MB)'),lang+' the stick and its free room');
      assert.deepEqual(T.setCall(row,'2'),['ownvpn',['action','version'],['set:usb_logs',2]],lang+' saved through RPC ownvpn set:usb_logs');
      assert(T.setValid(row,'0')&&T.setValid(row,'2')&&!T.setValid(row,'3'),lang+' only the three values');
    }
    {
      const p=await page(lang,ST({settings:{hold_gl:true,bridge:'on',usb_logs:2},logs:{setting:2,target:'ram',code:'VPN-OWN-399'}}));
      const h=p.T.setRowHTML(p.T.setRow('usb_logs'));
      assert(h.includes('<option value="2" selected'),lang+' stick only selected');
      assert(h.includes('VPN-OWN-399')&&h.includes(ru?'только RAM':'RAM only'),lang+' stick only without a stick');
    }
    {
      const p=await page(lang,ST({logs:{setting:1,target:'internal',code:'VPN-OWN-397',why:'write'}}));
      const h=p.T.setRowHTML(p.T.setRow('usb_logs'));
      assert((ru?/Журналы: внутренняя память — флешка пропала \(\s*VPN-OWN-397 \(\s*005-015-397\s*\) — /:/Logs: internal memory - the stick is gone \(\s*VPN-OWN-397 \(\s*005-015-397\s*\) — /).test(strip(h)),lang+' the stick lost (a12-110: the code with its numeric code and decoding)');
      const q=await page(lang,ST({logs:undefined}));
      assert(q.T.setRowHTML(q.T.setRow('usb_logs')).includes(ru?'Журналы: внутренняя память':'Logs: internal memory'),lang+' an older module without logs');
    }
    {  // a12-109 the stick watchdog: the lamp of the logs line (green / yellow / red / grey) + the last check
      const lamp=async logs=>{const p=await page(lang,ST({logs}));return p.T.setRowHTML(p.T.setRow('usb_logs'));};
      let h=await lamp({setting:1,target:'usb',free_mb:900,seen:12,pwr:'on'});
      assert(h.includes('data-usb-lamp="g"')&&h.includes(ru?'проверена 12 с назад, автосон отключён':'checked 12 s ago, autosuspend off'),lang+' green: checked');
      h=await lamp({setting:1,target:'usb',free_mb:900,seen:3,pwr:'set',fixed:40});
      assert(h.includes('data-usb-lamp="y"')&&h.includes('VPN-OWN-493'),lang+' yellow: the watchdog switched the autosuspend off');
      h=await lamp({setting:1,target:'usb',free_mb:900,seen:120});
      assert(h.includes('data-usb-lamp="r"')&&h.includes(ru?'флешка не отвечает 120 с':'the stick does not answer for 120 s'),lang+' red: silent > 90 s');
      h=await lamp({setting:1,target:'internal',code:'VPN-OWN-494',why:'write'});
      assert(h.includes('data-usb-lamp="r"')&&(ru?/сторож: флешка перестала отвечать \(\s*VPN-OWN-494 \(\s*005-015-494\s*\) — /:/watchdog: the stick stopped answering \(\s*VPN-OWN-494 \(\s*005-015-494\s*\) — /).test(strip(h)),lang+' red: lost by the watchdog');
      h=await lamp({setting:1,target:'internal',why:'none'});
      assert(h.includes('data-usb-lamp="n"'),lang+' grey: no stick');
    }
  }
  // ---------- owner 29.11 13:02: the wizard step «Надёжность» (own branch), the same explanation in the row and Help ----------
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    const p=load({scn:'first',lang,answers:{ownvpn_status:()=>ST({logs:{setting:1,target:'usb',free_mb:512,dir:'HomenSAI/GL-MT3000',fs:'exfat'}}),ownvpn:()=>({done:true,code:'VPN-OWN-150'})}});
    p.T.OVS.t=0;p.T.B.ovcard();await flush();
    p.T.HV.wiz=true;p.T.HV.wmode='own';p.T.HV.step=3;p.T.snap();
    let w=p.T.wizard();
    assert(w.includes(ru?'Надёжность':'Reliability')&&w.includes('data-wiz-usb')&&(w.match(/data-act="wusb"/g)||[]).length===3,lang+' the step with three choices');
    assert(w.includes(ru?'изнашивается':'wears')&&w.includes(ru?'обрыв питания':'power cut')&&w.includes(ru?'можно вынуть в любой момент':'pulled out at any moment'),lang+' why: wear, power cuts, pull any time');
    assert(w.includes('FAT32')&&w.includes('exFAT')&&w.includes('ext4')&&w.includes('NTFS')&&w.includes(ru?'20 МБ':'20 MB'),lang+' the formats and the room');
    assert(w.includes(ru?'Журналы: USB-флешка (свободно 512 МБ)':'Logs: USB stick (free 512 MB)'),lang+' the live status line');
    assert(w.includes('data-h="own-usb-logs"'),lang+' a link to the Help topic');
    assert(w.includes('&lt;')&&!/homensai\/<router|homensai\/<имя/.test(w),lang+' critic L-7: «<router name>» escaped');
    assert(!/GL \+ Авто|GL \+ Auto|Всегда интернет|Always internet/.test(w),lang+' no «GL + Авто», no «always internet»');
    assert(!w.includes(ru?'Значения по умолчанию можно оставить':'You can keep the defaults'),lang+' the one defaults sentence stays in its step');
    p.T.HV.wusb='2';p.T.HV.step=4;w=p.T.wizard();
    assert(w.includes('data-wiz-usb-sum')&&w.includes(ru?'только флешка':'stick only'),lang+' the summary names the choice');
    p.T.HV.root={contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){},removeAttribute(){},setAttribute(){},getAttribute:()=>null,classList:{add(){},remove(){},toggle(){},contains:()=>false},style:{},innerHTML:'',className:''};
    p.T.onClick({target:{closest:()=>({dataset:{act:'wownsave'},getAttribute:()=>null})},preventDefault(){}});
    for(let i=0;i<20&&!p.calls.some(c=>c.method==='ownvpn'&&c.args[0]==='set:usb_logs');i++)await flush();
    const s=p.calls.find(c=>c.method==='ownvpn'&&c.args[0]==='set:usb_logs');
    assert(s&&s.args[1]===2,lang+' the choice saved in the module (set:usb_logs 2)');
    const q=await page(lang,ST());
    const row=q.T.setRow('usb_logs');
    assert(row.topic==='own-usb-logs'&&row.help[0].startsWith('Зачем:')&&row.help[1].startsWith('Why:'),lang+' the row explains why and links Help');
    assert(q.T.setRowHTML(row).includes('data-row-topic="own-usb-logs"'),lang+' «?» opens the full Help');
    const h2=await page(lang,ST({logs:{setting:1,target:'internal',code:'VPN-OWN-404'}}));
    assert((ru?/USB-порт сбрасывает флешку \(\s*VPN-OWN-404 \(\s*005-015-404\s*\) — /:/the USB port resets the stick \(\s*VPN-OWN-404 \(\s*005-015-404\s*\) — /).test(strip(h2.T.setRowHTML(h2.T.setRow('usb_logs')))),lang+' the reason of a left stick');
  }
  const HSRC=fs.readFileSync(path.join(ROOT,'router/help_panel.inc.js'),'utf8'),SS=fs.readFileSync(path.join(ROOT,'router/ui/help_search.js'),'utf8');
  for(const c of ['396','397','398','399','400','401','402','403','404','405','406','407','408','409'])assert(HSRC.includes(c+' -')&&HSRC.includes(c+' —'),'Help names code '+c+' RU and EN');
  assert(/How to check/.test(HSRC)&&/Как проверить/.test(HSRC)&&/pulled out or fails/.test(HSRC),'Help: how to check, the pull, the failures');
  assert(/where=hung/.test(HSRC)&&/separate small process/.test(HSRC)&&/отдельному маленькому процессу/.test(HSRC),'Help: the writer process and the hung stick (405 where=hung)');
  assert(SS.includes("['ovusb',")&&SS.includes("'флешка'"),'Help search: the control and the words «флешка» / usb');
  // ---------- a12-108: «Подготовить флешку» (two partitions HSKIT + HSDATA, the typed word) ----------
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    const DISKS=[{name:'sda',size_mb:15000,parts:['sda1'],labels:['HSLOGS'],id:'SanDisk Ultra Fit 4C53'}];
    const p=await page(lang,ST({logs:{setting:1,target:'usb',free_mb:900,dir:'HomenSAI/GL-MT3000',disks:DISKS}}));
    const h=p.T.setRowHTML(p.T.setRow('usb_logs'));
    assert(h.includes('data-act="usbprep"'),lang+' the button while a USB disk is seen');
    const q=await page(lang,ST({logs:{setting:0,target:'internal',disks:DISKS}}));
    assert(!q.T.setRowHTML(q.T.setRow('usb_logs')).includes('data-act="usbprep"'),lang+' no button while the stick is off');
    const ms=[];p.T.HV.testModal=o=>{ms.push(o);return {};};
    p.T.HV.root=p.T.HV.root||{contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){},removeAttribute(){},setAttribute(){}};
    p.T.onClick({target:{closest:()=>({dataset:{act:'usbprep'},getAttribute:()=>null})},preventDefault(){}});
    const m=ms[0];
    assert(m&&m.body.includes('data-usbprep-word')&&m.body.includes('HSKIT')&&m.body.includes('HSDATA')&&m.body.includes(ru?'будет стёрто':'will be erased')&&m.body.includes('value="sda"'),lang+' the modal: the warning, the disk, the word');
    const bg={querySelector:s=>s.includes('usbprepdev')?{value:'sda',getAttribute:n=>({'data-size':'15000','data-disk':'SanDisk Ultra Fit 4C53'})[n]}:s.includes('usbprep-word')?{value:' ERASE '}:null};
    m.buttons.find(x=>x.cls==='danger').fn(bg);
    for(let i=0;i<20&&!p.calls.some(c=>c.method==='ownvpn'&&c.args[0]==='usb_prepare');i++)await flush();
    const c=p.calls.find(c=>c.method==='ownvpn'&&c.args[0]==='usb_prepare');
    assert(c&&c.args[2]==='sda'&&c.args[3]==='ERASE'&&c.params.includes('name')&&c.params.includes('text'),lang+' RPC ownvpn usb_prepare name=sda text=ERASE');
    // critic 108 H-2: the disk the owner saw is bound to the request (its size and identity, checked again by the writer before the MBR)
    assert(c.args[4]===15000&&c.args[5]==='SanDisk Ultra Fit 4C53'&&c.params.includes('size')&&c.params.includes('disk')&&m.body.includes('SanDisk Ultra Fit 4C53'),lang+' RPC usb_prepare size + disk');
  }
  // ---------- a12-108: «Проверить аварийный комплект» (the installed program, --check) ----------
  for(const lang of ['ru','en']){
    const p=await page(lang,ST({logs:{setting:1,target:'usb',free_mb:900,dir:'HomenSAI/GL-MT3000',kit:'/tmp/mountd/disk1_part1',kitgen:3}}));
    const h=p.T.setRowHTML(p.T.setRow('usb_logs'));
    assert(h.includes('data-act="usbkit"')&&h.includes('data-kitgen'),lang+' the kit button and its generation');
    const q=await page(lang,ST({logs:{setting:1,target:'usb',free_mb:900}}));
    assert(!q.T.setRowHTML(q.T.setRow('usb_logs')).includes('data-act="usbkit"'),lang+' no kit button without HSKIT');
  }
  assert(/recovery kit \(on HSKIT/.test(HSRC)&&/Аварийный комплект \(на HSKIT/.test(HSRC)&&HSRC.includes('442 -'),'Help: the kit and its codes');
  assert(/Prepare the stick/.test(HSRC)&&/Подготовить флешку/.test(HSRC)&&HSRC.includes('436 -')&&HSRC.includes('462 —'),'Help: two partitions and the codes 436, 437, 461, 462');
  const SRC=fs.readFileSync(path.join(ROOT,'router/ui/ownvpn.js'),'utf8');
  assert(SRC.includes("row('Журналы','Logs'")&&SRC.includes("t('USB-флешка','USB stick')"),'the window «Свой VPN» shows where the logs go');
  const PAGE=fs.readFileSync(path.join(ROOT,'router/ui/help_page.js'),'utf8'),HELP=fs.readFileSync(path.join(ROOT,'router/help_panel.inc.js'),'utf8');
  assert(PAGE.includes("'own-usb-logs':'own'")&&/settings:\[\[[^\]]*'own-usb-logs'/.test(PAGE),'Help: the topic is in «Свой VPN» and on the settings page');
  assert(HELP.includes("id:'own-usb-logs'")&&HELP.includes('VPN-OWN-396…409'),'Help: the topic names the codes');
  // ---------- a12-108 (e): «Запись состояния каждую секунду (для отладки)» + the line «Запись состояния: идёт (N МБ, с HH:MM)» ----------
  for(const lang of ['ru','en']){
    const ru=lang==='ru',since=Math.floor(new Date(2027,0,15,9,5).getTime()/1000);
    const p=await page(lang,ST({settings:{hold_gl:true,bridge:'on',usb_logs:1,usb_state:1},logs:{setting:1,target:'usb',free_mb:900,rec:{mb:12,since}}}));
    const row=p.T.setRow('usb_state');
    assert(row&&row.sec===1&&row.ctl==='toggle'&&row.def===true&&row.save.action==='set:usb_state'&&row.topic==='own-usb-logs',lang+' the row of the recorder');
    assert(row.help[0].includes('512 МБ')&&row.help[1].includes('512 MB')/* integ -111 stick week: 1.5 GB, 512 MB free (was 500 MB) */&&!/[А-Яа-яЁё]/.test(row.help[1]),lang+' the recorder help RU / EN');
    const h=p.T.setRowHTML(row);
    assert(h.includes(' checked')&&h.includes(ru?'Запись состояния: идёт (12 МБ, с 09:05)':'State recording: running (12 MB, since 09:05)'),lang+' running, N MB, since HH:MM');
    assert.deepEqual(p.T.setCall(row,false),['ownvpn',['action','version'],['set:usb_state',0]],lang+' switched off through RPC ownvpn set:usb_state 0');
    const q=await page(lang,ST({settings:{hold_gl:true,bridge:'on',usb_logs:1,usb_state:0},logs:{setting:1,target:'usb',free_mb:900}}));
    const hq=q.T.setRowHTML(q.T.setRow('usb_state'));
    assert(!hq.includes(' checked')&&hq.includes(ru?'Запись состояния: выключена':'State recording: off'),lang+' off');
    const r=await page(lang,ST({logs:{setting:1,target:'internal',code:'VPN-OWN-397'}}));
    assert(r.T.setRowHTML(r.T.setRow('usb_state')).includes(ru?'не идёт — флешки нет':'not running - no stick'),lang+' never without the stick');
  }
  assert(HSRC.includes('days/<YYYY-MM-DD>/state-1s/<HH>.jsonl')&&HSRC.includes('~30-60')&&HSRC.includes('~30–60'),'Help: the recorder, where and how much a power cut loses');
  assert(HSRC.includes('mirror/history')&&HSRC.includes('429'),'Help: the settings mirror and its code');
  const DATA=fs.readFileSync(path.join(ROOT,'router/ui/ownvpn_data.js'),'utf8');
  assert(/"usb_logs":\[0,2\]/.test(DATA)&&/"usb_state":\[0,1\]/.test(DATA),'OV_BOUNDS carries the module bounds of usb_logs / usb_state');
  console.log('test_a12107_usb_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
