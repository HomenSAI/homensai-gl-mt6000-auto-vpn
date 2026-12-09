// a12-83 (owner 26.11.2026: «половина информации потерялась … полос, серверов вообще их нету»): the KEY items of the -81 page inventory
// (private/fix-a1270/UI-INVENTORY-82.ru.md, 484 rows) are present on the -83 page, each reachable in at most two clicks (menu item / settings
// sub-page / one folded block or window button) - in both modes and both views. A lost item makes this test fail. No browser, no router.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
const FIX=fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8');
const flush=()=>new Promise(r=>setTimeout(r,30));
async function own(view){
  const box={location:{search:'?sc=own'},URLSearchParams,Date,Math,document:{createElement:()=>({append(){},setAttribute(){}}),createTextNode:()=>({})},window:{}};
  box.window=box;vm.createContext(box);vm.runInContext(FIX,box);
  const p=load({lang:'ru',query:'&sc=own',answers:{ownvpn_status:()=>box.fixtureOwn()}});p.T.OVS.t=0;p.T.B.ovcard();await flush();if(view)p.T.HV.view=view;p.T.snap();return p;
}
function pages(p){const T=p.T;return {home:T.pages.home(),servers:T.pages.servers(),settings:T.pages.settings(),log:T.pages.log(),help:T.pages.help(),hdr:T.shellHeader(),foot:T.footerHTML(),
  live:['sh.state','sh.bandr','sh.pair','sh.events','sh.day','sh.trans','sh.lines','sh.hlamps'].map(b=>T.B[b]()).join('')};}
const need=(where,html,items,tag)=>{for(const [name,re] of items)assert(re.test(html),tag+': «'+name+'» on '+where);};
(async()=>{
for(const view of ['f5','f1']){
  // ---------- «Свой VPN» ----------
  const p=await own(view),P=pages(p),tag='own/'+view;
  need('every page',P.hdr+P.foot,[['меню из 5',/data-p="home"[\s\S]*data-p="servers"[\s\S]*data-p="settings"[\s\S]*data-p="log"[\s\S]*data-p="help"/],['версия пакета',/data-pkg/],['дизайн',/data-design/],['язык',/data-act="setlang"/],['тема',/data-act="theme"/]],tag);
  need('Главная',P.home+P.live,[['полоса состояния',/data-b="sh.state"/],['переключатель режима',/data-act="ovmode" data-v="own"[\s\S]*data-act="ovmode" data-v="gl"/],['лампа Интернет',/data-hl="net"/],['лампа Свой VPN',/data-hl="own"/],
    ['карточка несущего',/data-card="carrier"/],['карточка резерва',/data-card="reserve"/],['события и фильтры',/data-act="filter" data-f="all"[\s\S]*data-f="switch"[\s\S]*data-f="problem"[\s\S]*data-f="mine"/],['За 24 часа',/За 24 часа/],['Переходы',/Переходы/],['Линии и держать страну',/data-hold=/]],tag);
  need('Серверы и линии',P.servers,[['страница макета внутри настроек',/data-svhost="srv"/],['подвкладки',/data-act="sset" data-v="rules"/]],tag);
  need('Настройки',P.settings,[['Режим и мост',/data-sset="mode"/],['Остановки',/data-sset="stops"[\s\S]*data-stops/],['Журнал модуля',/data-sset="journal"/],['Система',/data-sset="system"/],['Telegram',/id="sec-tg"/],
    ['сети через VPN',/data-row="net_lan"[\s\S]*data-row="net_guest"[\s\S]*data-row="net_vpns"/],['держать блокировку до VPN GL',/data-row="hold_gl"/],['мост и его настройки',/data-row="bridge"[\s\S]*data-row="bridge_back"[\s\S]*data-row="bridge_budget"[\s\S]*data-row="bridge_stable"/],
    ['сначала серверы своего протокола',/data-row="server_first"/],['неудач до отказа / мигающий / новый перебор',/data-row="fails_needed"[\s\S]*data-row="flap_replace"[\s\S]*data-row="walk_fresh"/],['возврат на основной',/data-row="return_primary"/],
    ['входы OpenVPN',/data-row="ovpn_gap"[\s\S]*data-row="ovpn_per10"[\s\S]*data-row="ovpn_pause"/],['Что свой VPN забрал у GL',/data-open="fold-gl"/],['окно «Свой VPN» (все значения модуля)',/data-act="ownvpn"/],
    ['вернуть как было',/data-act="restore"/],['добавить VPN-канал',/data-act="vpnadd"|data-vpnadd-own/],['язык/тема/вид/версия',/data-row="lang"[\s\S]*data-row="theme"[\s\S]*data-row="view"[\s\S]*data-row="version"/],
    ['история',/id="sec-history"/],['система и диагностика',/id="sec-system"/],['о программе',/id="sec-about"/],['экспертные: автоподстройка, детектор, тест скорости',/data-open="fold-expert"[\s\S]*id="sec-adv"[\s\S]*id="sec-xdet"[\s\S]*id="sec-speed"/],
    ['настройки Auto (свёрнуто при «Свой VPN»)',/data-open="fold-auto"[\s\S]*data-b="adv.card"[\s\S]*id="sec-pair"[\s\S]*id="sec-rules"[\s\S]*id="sec-load"/],['экспериментальные (свёрнуто)',/data-open="fold-exp"/]],tag);
  need('Журнал',P.log,[['события',/data-b="sh.events.d"/],['отчёт для печати',/data-act="incident"/]],tag);  // a13-119 (owner 03.12): «загрузка по секундам» and «журнал решений» are not shown with «Свой VPN»
  need('Помощь',P.help,[['помощь и поиск',/data-act="helpall"/],['обучение',/data-act="learn"/],['мастер первого запуска',/data-act="rewiz"/]],tag);
  // ---------- «GL + Авто» ----------
  const g=load({lang:'ru'});g.T.HV.view=view;g.T.snap();const G=pages(g),gt='gl/'+view;
  need('Главная',G.home+G.live,[['переключатель Auto',/data-auto-switch/],['лампа Auto',/data-hl="auto"/],['карточки Основной/Резерв',/data-card="primary"[\s\S]*data-card="reserve"/],['ручное переключение',/data-act="switch"/],['обратная связь переключения',/data-b="manual"/]],gt);
  need('Серверы и линии',G.servers,[['«Серверы ведёт GL»',/Серверы ведёт GL/],['тест сбоя',/data-act="fault"/],['копия модуля',/data-svhost="srv"/]],gt);
  need('Настройки',G.settings,[['Режим и Auto',/data-sset="auto"/],['Auto сейчас',/data-b="autochip"[\s\S]*data-b="autoplain"/],['автоподстройка',/data-b="adv.card"/],['каналы',/id="sec-pair"/],['как быстро переключать',/id="sec-rules"/],['нагрузка',/id="sec-load"/]],gt);
  need('Журнал',G.log,[['график отклика 6 ч',/aLat/],['время переключений',/aSw/],['время восстановления',/aRec/],['трафик за месяц',/aTr/],['многополосный режим',/data-act="lanes"/],['живой журнал',/dLive/]],gt);
}
console.log('PASS: the key items of the -81 inventory are on the -83 page (own VPN and GL + Auto, Ф-5 and Ф-1), at most two clicks away');
})().catch(e=>{console.error(e);process.exit(1);});
