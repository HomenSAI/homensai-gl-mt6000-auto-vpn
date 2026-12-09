/* «Архитектура полос» / "Lane architecture" wizard and «Многополосный режим» / "Multi-lane mode" statistics (owner spec
   12.11.2026, private/architecture-lanes-20261109/LANES-FREE-ROUTE-20261112.ru.md). Part of the optional module lanes<N>.js
   (router/build_sidebar_ui.py): the main page carries only the hooks (invitation slot, the Lanes and statistics buttons).
   Every step of the wizard has a «metro» diagram in the approved style (APPROVED-metro-design.html: numbered stations, the
   stepper under the diagram, ▶ / ■, a click on a station or a chip = that step and pause; reduced motion = the final step at
   once) and a short text. RU/EN as a whole (t(ru,en)), names from GL escaped. Writes only through setup_lanes (one lane per
   call: purpose, character, free route 0/1/2 + check address, priority); free route levels 1/2 are only stored in this
   version, enabling Auto for a lane is not here (default: only show). Statistics read lane_stats {} (lane_stats.py).
   Use: var W=lwCreate(c,SL,{rule,name,proto,tr}); W.wizard(a) / W.stats(a) / W.invite(a,node). */
function lwCreate(c,SL,K){
  /* a12-108 UI audit: a code = code + numeric code + decoding (the page's codeFull); the bare link only when the page gives none */
  function lcf(k){return (c.codeFull&&c.codeFull(k))||'<a class="code" href="#" data-act="code" data-code="'+esc(k)+'">'+esc(k)+'</a>';}
  var t=c.t,esc=c.esc,tr=K.tr;
  var CH=[['stable','Стабильный','Stable','банк, госуслуги: держит свою страну','bank, state services: keeps its country'],
    ['normal','Обычный','Normal','обычные сайты','ordinary sites'],['fast','Быстрый','Fast','видео, игры: быстрее важнее страны','video, games: speed over the country']];
  var FR=[['По правилам','By the rules','серверы цепочки полосы, та же страна','the servers of the lane chain, the same country'],
    ['Любая страна','Any country','любой сервер того же протокола из всех профилей GL (только сервер внутри туннеля)','any server of the same protocol from all GL profiles (only the server inside the tunnel)'],
    ['Любой туннель','Any tunnel','если оба протокола полосы мертвы — временно через рабочий туннель другой полосы (фильтр правила не меняется)','if both protocols of the lane are dead — temporarily through a working tunnel of another lane (the rule filter never changes)']];
  var LAMP={g:'var(--ok,#22a34a)',y:'#e3a50b',r:'var(--bad,#d23b3b)',n:'var(--muted,#8a95a1)'};
  var KEY='homensai-vpn-lanes-invite';
  function store(k,v){try{if(v===undefined)return window.localStorage.getItem(k);window.localStorage.setItem(k,v);}catch(e){}return null;}
  function lanesOf(a){var L=((a&&a.st)||{}).lanes;return L&&Array.isArray(L.lanes)?L:null;}
  function cfgOf(a,id){var s=((a&&a.inv)||{}).settings||{},list=Array.isArray(s.lanes_config)?s.lanes_config:[],x=list.filter(function(r){return r&&r.lane_id===id;})[0]||{};
    var ch='normal';String(s.lanes_character||'').split(' ').forEach(function(w){var p=w.split(':');if(+p[0]===id&&CH.some(function(c){return c[0]===p[1];}))ch=p[1];});
    return {purpose:typeof x.purpose==='string'?x.purpose:'',character:ch,free_route:[0,1,2].indexOf(x.free_route)>=0?x.free_route:0,check_url:typeof x.check_url==='string'?x.check_url:'',priority:Number.isInteger(x.priority)?x.priority:5,confirm:false};}
  function glUrl(){var a=typeof document!=='undefined'&&document.querySelector&&document.querySelector('a[data-act=glvpn]');
    if(a&&a.href&&!/#$/.test(a.href))return a.href;try{var u=new URL(window.location.href);return /^(localhost|127\.0\.0\.1|\[::1\])$/.test(u.hostname)?'':u.origin+'/#/vpndashboard';}catch(e){return '';}}
  function fsOf(a,id){var L=lanesOf(a);return L&&Array.isArray(L.audit)?L.audit.filter(function(f){return f&&f.lane===id;}):[];}
  function finding(f){var red=f.severity==='red';
    return '<div class="lw-f '+(red?'lw-red':'lw-yel')+'" role="note"><b>'+(red?t('Красный','Red'):t('Жёлтый','Yellow'))+'</b> · <a class="code" href="#" data-act="code" data-code="'+esc(f.code)+'">'+esc(f.code)+'</a><br>'+
      esc(t(f.detail_ru,f.detail_en))+'<br><span class="small">'+esc(t('Как устранить: ','How to fix: ')+t(f.fix_ru,f.fix_en))+'</span></div>';}

  /* ---------------- the metro diagram ----------------
     d={line:[[ru,en,sub]...] main stations, branch:{from:i,st:[[ru,en,sub]...],bad:bool,label:[ru,en]}|null,
        steps:[[station ('m3' | 'b1'), lamp g|y|r, ru, en]...]} -> an SVG + stepper; one player per diagram. */
  var CSS='.lw-m{display:grid;gap:8px;margin:8px 0}.lw-m svg{width:100%;height:auto;display:block}.lw-m text{font-family:inherit}'+
    '.lw-st{cursor:pointer}.lw-st:focus-visible,.lw-sp li:focus-visible,.lw-pp button:focus-visible{outline:2px solid var(--accent,#0b63c8);outline-offset:2px}'+
    '.lw-hd{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.lw-now{font-size:13px;font-weight:600;border-radius:999px;padding:2px 12px;background:var(--pill,#f1f4f8)}'+
    '.lw-pp{display:inline-flex;gap:4px;margin-left:auto}.lw-pp button{width:30px;height:30px;border-radius:8px;border:1px solid var(--line,#e3e7ec);background:var(--card,#fff);color:var(--fg,#17202b);cursor:pointer}'+
    '.lw-pp button[aria-pressed=true]{background:var(--accent,#0b63c8);color:#fff}'+
    '.lw-sp{display:flex;flex-wrap:wrap;gap:6px;margin:0;padding:0;list-style:none}.lw-sp li{font-size:12px;border:1px solid var(--line,#e3e7ec);border-radius:999px;padding:2px 10px;cursor:pointer}'+
    '.lw-sp li.lw-on,.lw-now.lw-g,.lw-now.lw-y,.lw-now.lw-r{color:#fff;border-color:transparent}.lw-g{background:#22a34a}.lw-y{background:#e3a50b}.lw-r{background:#d23b3b}'+
    '.lw-f{border-radius:8px;padding:8px 10px;margin:6px 0;border:1px solid}.lw-red{border-color:#d23b3b;background:rgba(210,59,59,.10)}.lw-yel{border-color:#e3a50b;background:rgba(227,165,11,.12)}'+
    '.lw-nav{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}.lw-steps{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px}.lw-steps span{font-size:12px;border-radius:999px;padding:2px 10px;border:1px solid var(--line,#e3e7ec)}'+
    '.lw-steps span.lw-cur{background:var(--accent,#0b63c8);color:#fff;border-color:transparent}.lw-lane{border:1px solid var(--line,#e3e7ec);border-radius:12px;padding:10px 12px;margin:8px 0}'+
    '.lw-inv{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.lw-tbl td,.lw-tbl th{padding:3px 8px;text-align:left}'+
    '@media (prefers-reduced-motion:reduce){.lw-m *{transition:none!important}}';
  function install(){if(typeof document==='undefined'||!document.getElementById||document.getElementById('lw-css'))return;var s=document.createElement('style');s.id='lw-css';s.appendChild(document.createTextNode(CSS));(document.head||document.body).appendChild(s);}
  var X0=40,W=700,YM=46,YB=112;
  function pos(d,id){var b=id.charAt(0)==='b',i=+id.slice(1),n=d.line.length,dx=n>1?W/(n-1):0;
    if(!b)return {x:X0+i*dx,y:YM};var bs=d.branch,bn=bs.st.length,x0=X0+bs.from*dx,step=bn>0?Math.max(60,(X0+W-x0)/(bn+0.001)):60;return {x:Math.min(X0+W,x0+(i+0.6)*step),y:YB};}
  function tx(x,y,s,a){return '<text x="'+Math.round(x)+'" y="'+Math.round(y)+'" font-size="'+((a&&a.fs)||11)+'" text-anchor="middle" fill="'+((a&&a.fill)||'var(--muted,#5b6672)')+'"'+(a&&a.b?' font-weight="700"':'')+'>'+esc(s)+'</text>';}
  function svg(d,k){
    var h='<svg viewBox="0 0 780 '+(d.branch?170:100)+'" role="img" aria-label="'+esc(tr(d.title))+'">',i,p,q,n=d.line.length;
    h+='<line x1="'+X0+'" y1="'+YM+'" x2="'+(X0+(n>1?W:0))+'" y2="'+YM+'" stroke="var(--pri,#0b63c8)" stroke-width="8" stroke-linecap="round"/>';
    if(d.branch){var b=d.branch,o=pos(d,'m'+b.from),e=pos(d,'b'+(b.st.length-1));
      h+='<path d="M'+Math.round(o.x)+' '+YM+' C'+Math.round(o.x+30)+' '+YM+' '+Math.round(o.x+10)+' '+YB+' '+Math.round(o.x+50)+' '+YB+' H'+Math.round(e.x)+'" fill="none" stroke="'+(b.bad?'#d23b3b':'var(--res,#d98a0b)')+'" stroke-width="'+(b.bad?4:8)+'"'+(b.bad?' stroke-dasharray="8 6"':'')+' stroke-linecap="round"/>';
      if(b.label)h+=tx(e.x-40,YB+34,tr(b.label),{fill:b.bad?'#d23b3b':'var(--muted,#5b6672)'});}
    var all=d.line.map(function(s,i){return ['m'+i,s];}).concat(d.branch?d.branch.st.map(function(s,i){return ['b'+i,s];}):[]);
    var idx={};d.steps.forEach(function(s,j){if(idx[s[0]]===undefined)idx[s[0]]=j;});
    all.forEach(function(a){p=pos(d,a[0]);var j=idx[a[0]],on=j!==undefined&&j<=k,cur=j!==undefined&&d.steps[k][0]===a[0],col=cur?LAMP[d.steps[k][1]]:on?'var(--fg,#17202b)':'var(--card,#fff)';
      h+='<g class="lw-st" role="button" tabindex="0" data-lw-st="'+(j===undefined?-1:j)+'" aria-label="'+esc(tr(a[1]))+'"><circle cx="'+Math.round(p.x)+'" cy="'+p.y+'" r="'+(cur?13:11)+'" fill="'+col+'" stroke="var(--fg,#17202b)" stroke-width="3"'+(a[1][3]?' stroke-dasharray="4 3"':'')+'/>'+
        (j!==undefined?tx(p.x,p.y+4,String(j+1),{fill:on?'var(--card,#fff)':'var(--fg,#17202b)',b:1}):'')+'</g>'+tx(p.x,p.y+(a[0].charAt(0)==='b'?32:-20),tr(a[1]),{fill:a[1][3]?'#d23b3b':'var(--fg,#17202b)',fs:11})+(a[1][2]?tx(p.x,p.y+(a[0].charAt(0)==='b'?45:30),a[1][2],{fs:10}):'');});
    q=pos(d,d.steps[k][0]);h+='<circle class="lw-dot" r="7" cx="'+Math.round(q.x)+'" cy="'+q.y+'" fill="'+LAMP[d.steps[k][1]]+'" stroke="#fff" stroke-width="2.5"/>';
    return h+'</svg>';}
  function metro(d,k,playing){
    var s=d.steps[k],lc='lw-'+s[1];
    return '<div class="lw-m" data-lw-m><div class="lw-hd"><b>'+esc(tr(d.title))+'</b><span class="lw-now '+lc+'">'+esc((k+1)+' · '+t(s[2],s[3]))+'</span>'+
      '<span class="lw-pp"><button type="button" data-lw-play aria-label="'+esc(t('Старт','Start'))+'" aria-pressed="'+(playing?'true':'false')+'">▶</button><button type="button" data-lw-stop aria-label="'+esc(t('Стоп','Stop'))+'" aria-pressed="'+(playing?'false':'true')+'">■</button></span></div>'+
      svg(d,k)+'<ol class="lw-sp">'+d.steps.map(function(x,j){return '<li tabindex="0" data-lw-st="'+j+'"'+(j===k?' class="lw-on lw-'+x[1]+'"':'')+'>'+esc((j+1)+' · '+t(x[2],x[3]))+'</li>';}).join('')+'</ol></div>';}
  function reduced(){try{return !!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches);}catch(e){return false;}}
  /* one player for the diagram of the open step: ▶ runs the steps (1.6 s each, a pause at the end), ■ or a click stops */
  function player(host,d){
    var st={k:reduced()?d.steps.length-1:0,on:!reduced()},timer=null;
    function paint(){var m=host.querySelector('[data-lw-m]');if(!m)return stop();m.outerHTML=metro(d,st.k,st.on);}
    function stop(){if(timer){clearInterval(timer);timer=null;}}
    function run(){stop();if(!st.on)return;timer=setInterval(function(){if(!host.isConnected){stop();return;}st.k=(st.k+1)%d.steps.length;paint();},1600);}
    host.innerHTML=metro(d,st.k,st.on);run();
    return {click:function(el){var a;
      if(el.closest('[data-lw-play]')){if(reduced()){st.k=d.steps.length-1;st.on=false;}else st.on=true;paint();run();return true;}
      if(el.closest('[data-lw-stop]')){st.on=false;stop();paint();return true;}
      if((a=el.closest('[data-lw-st]'))&&+a.getAttribute('data-lw-st')>=0){st.k=+a.getAttribute('data-lw-st');st.on=false;stop();paint();return true;}
      return false;},stop:stop};}

  /* ---------------- the diagrams of the steps ---------------- */
  function words(l){return K.rule(l);}
  function ladder(l){var ps=(l.protocols||[]).slice().sort(function(a,b){return a.position-b.position;});return {p1:ps[0]||null,p2:ps.filter(function(p){return ps[0]&&p.protocol!==ps[0].protocol;})[0]||null};}
  function country(s){return s&&typeof s.country==='string'&&/^[a-z]{2}$/i.test(s.country)?s.country.toUpperCase():'?';}
  function dLine(l){var L=ladder(l),p1=L.p1,s1=p1&&(p1.servers||[]).filter(function(s){return s.current;})[0]||(p1&&(p1.servers||[])[0]);
    var d={title:['Полоса как линия метро','The lane as a metro line'],line:[['Устройства / адреса','Devices / addresses',words(l)],['Правило GL','GL rule',''],
      ['Протокол 1','Protocol 1',p1?K.proto(p1.protocol).replace(/<[^>]*>/g,''):''],['Серверы','Servers',p1?String((p1.servers||[]).length):'0'],['Выход','Exit',country(s1)]],
      branch:{from:2,st:[[L.p2?'Протокол 2':'Нет протокола 2',L.p2?'Protocol 2':'No protocol 2',L.p2?K.proto(L.p2.protocol).replace(/<[^>]*>/g,''):'',!L.p2]],bad:!L.p2,label:L.p2?null:['пунктир: запасного протокола нет','dashed: no spare protocol']},
      steps:[['m0','g','Трафик устройств входит в полосу','Device traffic enters the lane'],['m1','g','Правило GL выбирает туннель','The GL rule picks the tunnel'],['m2','g','Туннель протокола 1','The protocol 1 tunnel'],
        ['m3','g','Один из серверов цепочки','One server of the chain'],['m4','g','Выход в интернет в стране сервера','Exit to the internet in the server country'],['b0',L.p2?'y':'r',L.p2?'При отказе — протокол 2':'При отказе — блок «без VPN»',L.p2?'On a failure — protocol 2':'On a failure — the «no VPN» block']]};
    return d;}
  function dFail(){return {title:['Отказ сервера, протокола, всего','Failure of a server, a protocol, everything'],
    line:[['Сервер 1','Server 1',''],['Сервер 2','Server 2',''],['Протокол 2','Protocol 2',''],['Блок «без VPN»','«No VPN» block','']],branch:null,
    steps:[['m0','g','Сервер 1 работает','Server 1 works'],['m0','r','Сервер 1 отказал','Server 1 failed'],['m1','y','Следующий сервер цепочки','The next server of the chain'],['m1','r','Весь протокол 1 отказал','All of protocol 1 failed'],
      ['m2','y','Переход на протокол 2','Moving to protocol 2'],['m3','r','Упали оба: трафик полосы заблокирован, мимо VPN — никогда','Both failed: the lane traffic is blocked, never around the VPN'],['m0','g','Цепочка снова здорова — возврат','The chain is healthy again — back']]};}
  function dChains(a,l){var L=ladder(l),fs=fsOf(a,l.lane_id),miss=fs.filter(function(f){return f.severity==='red';})[0],s1=((L.p1||{}).servers||[]).slice(0,4),s2=((L.p2||{}).servers||[]).slice(0,4);
    var line=s1.length?s1.map(function(s,i){return [t('Сервер ','Server ')+(i+1),'Server '+(i+1),country(s)];}):[['Нет серверов','No servers','']];
    var br=s2.length?s2.map(function(s,i){return [t('Сервер ','Server ')+(i+1),'Server '+(i+1),country(s)];}):[];
    if(miss&&miss.country)br.push(['Нет '+miss.country,'No '+miss.country,'',true]);if(!br.length)br.push(['Нет протокола 2','No protocol 2','',true]);
    var steps=line.map(function(x,i){return ['m'+i,'g','Протокол 1, '+x[0]+(x[2]?' · '+x[2]:''),'Protocol 1, '+x[1]+(x[2]?' · '+x[2]:'')];});
    br.forEach(function(x,i){steps.push(['b'+i,x[3]?'r':'y',(x[3]?'Здесь нет нужной страны: выход уйдёт в другую':'Протокол 2, '+x[0]+(x[2]?' · '+x[2]:'')),(x[3]?'The country is missing here: the exit moves to another one':'Protocol 2, '+x[1]+(x[2]?' · '+x[2]:''))]);});
    return {title:['Цепочки серверов по протоколам','Server chains per protocol'],line:line,branch:{from:0,st:br,bad:!!miss||!s2.length,label:miss?['пунктир красный: здесь нет '+(miss.country||'страны'),'red dashed: '+(miss.country||'the country')+' is missing here']:null},steps:steps};}
  function dFree(level){
    var line=[['Свой сервер','Own server',''],['Цепочка','Chain',''],['Протокол 2','Protocol 2',''],['Любая страна','Any country',level>=1?'DE → NL':'—',level<1],['Чужой туннель','Another tunnel',level>=2?t('заём','borrow'):'—',level<2]];
    var steps=[['m0','g','Свой сервер','Own server'],['m1','y','Серверы цепочки (уровень 0)','Chain servers (level 0)'],['m2','y','Свой протокол 2','Own protocol 2']];
    if(level>=1)steps.push(['m3','y','Любая страна: выход сменился DE → NL','Any country: the exit changed DE → NL']);
    if(level>=2)steps.push(['m4','y','Временно через туннель другой полосы','Temporarily through another lane\'s tunnel']);
    steps.push([level>=1?'m3':'m2',level>=1?'g':'r',level>=1?'Работает; возврат «по правилам», когда своя цепочка здорова':'Дальше не идём: полоса ждёт (блок «без VPN»)',level>=1?'Works; back «by the rules» when the own chain is healthy':'No further: the lane waits («no VPN» block)']);
    return {title:['Свободный маршрут: уровень '+level,'Free route: level '+level],line:line,branch:null,steps:steps};}
  function dQueue(rows){var line=rows.slice(0,5).map(function(r,i){return [r.name,r.name,t('приоритет ','priority ')+r.priority];});if(!line.length)line=[['—','—','']];
    var steps=line.map(function(x,i){return ['m'+i,'y',(i+1)+'-я в очереди: '+x[0],'#'+(i+1)+' in the queue: '+x[1]];});
    steps.push(['m0','r','Упали все полосы = это интернет: ничего не перебираем, ждём','All lanes down = it is the internet: nothing is tried, we wait']);
    return {title:['Диспетчер: очередь применений','Dispatcher: the apply queue'],line:line,branch:null,steps:steps};}

  /* ---------------- the wizard ---------------- */
  var W={k:1,lanes:[],draft:{},a:null,host:null,pl:null};
  var TITLES=[['Туннели и правила','Tunnels and rules'],['Цель и характер','Purpose and character'],['Цепочки серверов','Server chains'],['Свободный маршрут','Free route'],['Очередь и итог','Queue and summary']];
  function laneName(l){var d=W.draft[l.lane_id];return d&&d.purpose?esc(d.purpose):K.name(l);}
  function step1(){return '<p>'+t('Роутер нашёл туннели GL с правилами маршрута. Туннели с одинаковым правилом — одна полоса; лестница собрана сама: протокол 1 → протокол 2. Изменить состав полос можно в панели GL (правила маршрута).','The router found GL tunnels with routing rules. Tunnels with the same rule form one lane; the ladder is built by itself: protocol 1 → protocol 2. The lanes themselves are changed in the GL panel (routing rules).')+'</p>'+
    W.lanes.map(function(l){var L=ladder(l);return '<div class="lw-lane"><b>'+laneName(l)+'</b> · '+t('полоса','lane')+' '+esc(String(l.lane_id))+'<br>'+t('Правило: ','Rule: ')+words(l)+'<br>'+t('Лестница: ','Ladder: ')+(L.p1?K.proto(L.p1.protocol)+' ('+t('туннель','tunnel')+' '+esc(String(L.p1.tunnel_id))+')':'—')+' → '+(L.p2?K.proto(L.p2.protocol)+' ('+t('туннель','tunnel')+' '+esc(String(L.p2.tunnel_id))+')':'<b>'+t('нет второго протокола','no second protocol')+'</b>')+'</div>';}).join('');}
  function step2(){return '<p>'+t('Цель — как вы называете полосу («Банк», «Видео»). Характер решает, что важнее при отказе: страна или скорость.','The purpose is your name for the lane ("Bank", "Video"). The character decides what matters on a failure: the country or the speed.')+'</p>'+
    W.lanes.map(function(l){var d=W.draft[l.lane_id];return '<div class="lw-lane"><b>'+K.name(l)+'</b> · '+esc(String(l.lane_id))+'<div class="f"><label>'+t('Цель','Purpose')+' <input type="text" maxlength="40" data-lw-f="purpose" data-lw-id="'+l.lane_id+'" value="'+esc(d.purpose)+'"></label></div>'+
      '<div class="f" role="radiogroup">'+CH.map(function(c){return '<label><input type="radio" name="lw-ch-'+l.lane_id+'" data-lw-f="character" data-lw-id="'+l.lane_id+'" value="'+c[0]+'"'+(d.character===c[0]?' checked':'')+'> <b>'+t(c[1],c[2])+'</b> <span class="small mute">'+t(c[3],c[4])+'</span></label>';}).join('<br>')+'</div></div>';}).join('');}
  function step3(){var gl=glUrl();return '<p>'+t('Серверы каждой полосы по протоколам. Чтобы при отказе протокола не менялась страна, добавьте серверы нужной страны в оба протокола.','The servers of each lane per protocol. So that a protocol failure does not change the country, add servers of the needed country to both protocols.')+'</p>'+
    W.lanes.map(function(l){var L=ladder(l),fs=fsOf(W.a,l.lane_id);return '<div class="lw-lane"><b>'+laneName(l)+'</b>'+[L.p1,L.p2].filter(Boolean).map(function(p){return '<div class="small">'+K.proto(p.protocol)+': '+((p.servers||[]).map(function(s){return SL.html(s,p.protocol);}).join('<br>')||'—')+'</div>';}).join('')+
      (fs.length?fs.map(finding).join(''):'<p class="small">'+t('Лестница полная: страна есть в обоих протоколах, запас серверов есть.','The ladder is complete: the country is on both protocols, there are spare servers.')+'</p>')+'</div>';}).join('')+
    '<p class="lw-nav">'+(gl?'<a class="btn sm" href="'+esc(gl)+'" target="_blank" rel="noopener noreferrer">'+t('Панель GL.iNet → VPN-клиент ↗','GL.iNet panel → VPN client ↗')+'</a>':'<span class="small">'+t('Откройте панель GL.iNet → VPN → VPN-клиент','Open the GL.iNet panel → VPN → VPN client')+'</span>')+' <button type="button" class="btn sm" data-lw-recheck>'+t('Проверить снова','Check again')+'</button></p>';}
  function step4(){return '<p>'+t('Что делать, если вся цепочка полосы отказала. Уровни 1 и 2 в этой версии только сохраняются, маршрутизация по ним придёт в следующей. Мимо VPN — никогда, фильтр правила GL не меняется.','What to do when the whole chain of the lane failed. Levels 1 and 2 are only stored in this version, routing by them comes in the next one. Never around the VPN, the GL rule filter never changes.')+'</p>'+
    W.lanes.map(function(l){var d=W.draft[l.lane_id],stable=d.character==='stable',closed=stable&&!d.confirm;
      return '<div class="lw-lane"><b>'+laneName(l)+'</b>'+(stable?'<div class="lw-f lw-yel">'+t('«Стабильная» полоса: сайты банка могут заблокировать вход из другой страны. Свободный маршрут закрыт.','A Stable lane: bank sites may block a login from another country. Free route is closed.')+'<br><label><input type="checkbox" data-lw-f="confirm" data-lw-id="'+l.lane_id+'"'+(d.confirm?' checked':'')+'> '+t('Понимаю и всё равно хочу открыть','I understand and want to open it anyway')+'</label></div>':'')+
        FR.map(function(f,i){return '<label><input type="radio" name="lw-fr-'+l.lane_id+'" data-lw-f="free_route" data-lw-id="'+l.lane_id+'" value="'+i+'"'+(d.free_route===i?' checked':'')+(closed&&i>0?' disabled':'')+'> <b>'+i+' · '+t(f[0],f[1])+'</b> <span class="small mute">'+t(f[2],f[3])+'</span></label>';}).join('<br>')+
        '<div class="f"><label>'+t('Проверочный адрес (необязательно)','Check address (optional)')+' <input type="url" maxlength="200" placeholder="https://" data-lw-f="check_url" data-lw-id="'+l.lane_id+'" value="'+esc(d.check_url)+'"></label></div></div>';}).join('');}
  function queue(){return W.lanes.map(function(l){var d=W.draft[l.lane_id];return {id:l.lane_id,name:d.purpose||K.name(l).replace(/<[^>]*>/g,''),priority:d.priority};}).sort(function(a,b){return a.priority-b.priority||a.id-b.id;});}
  function step5(){return '<p>'+t('Диспетчер применяет изменения полос по одному, с общим лимитом переключений; меньший номер — раньше в очереди. Включение Auto для полосы — отдельно для каждой полосы, по умолчанию только показ.','The dispatcher applies lane changes one at a time, with a shared switch limit; a lower number is earlier in the queue. Enabling Auto is separate for each lane, by default only show.')+'</p>'+
    '<table class="tbl lw-tbl"><tr><th>'+t('Полоса','Lane')+'</th><th>'+t('Характер','Character')+'</th><th>'+t('Свободный маршрут','Free route')+'</th><th>'+t('Приоритет','Priority')+'</th></tr>'+
    W.lanes.map(function(l){var d=W.draft[l.lane_id],c=CH.filter(function(x){return x[0]===d.character;})[0];return '<tr><td>'+laneName(l)+'</td><td>'+t(c[1],c[2])+'</td><td>'+d.free_route+' · '+t(FR[d.free_route][0],FR[d.free_route][1])+(d.check_url?'<br><span class="small mono">'+esc(d.check_url)+'</span>':'')+'</td><td><select data-lw-f="priority" data-lw-id="'+l.lane_id+'">'+[0,1,2,3,4,5,6,7,8,9].map(function(n){return '<option value="'+n+'"'+(n===d.priority?' selected':'')+'>'+n+'</option>';}).join('')+'</select></td></tr>';}).join('')+'</table>';}
  function diagram(){var l=W.lanes[0];if(W.k===1)return dLine(l);if(W.k===2)return dFail();if(W.k===3)return dChains(W.a,l);if(W.k===4)return dFree(W.draft[l.lane_id].free_route);return dQueue(queue());}
  function paint(){
    if(!W.host)return;if(W.pl)W.pl.stop();
    var body=[step1,step2,step3,step4,step5][W.k-1]();
    W.host.innerHTML='<div class="lw-steps">'+TITLES.map(function(x,i){return '<span'+(i+1===W.k?' class="lw-cur"':'')+'>'+(i+1)+' · '+esc(tr(x))+'</span>';}).join('')+'</div><div data-lw-dia></div>'+body+
      '<div class="lw-nav">'+(W.k>1?'<button type="button" class="btn sm" data-lw-go="-1">'+t('Назад','Back')+'</button>':'')+(W.k<5?'<button type="button" class="btn sm acc" data-lw-go="1">'+t('Далее','Next')+'</button>':'<button type="button" class="btn sm acc" data-lw-save>'+t('Сохранить настройки полос','Save the lane settings')+'</button>')+'</div><p class="small" role="status" data-lw-msg></p>';
    W.pl=player(W.host.querySelector('[data-lw-dia]'),diagram());}
  function msg(h){var m=W.host&&W.host.querySelector('[data-lw-msg]');if(m)m.innerHTML=h;}
  function save(){
    var ids=W.lanes.map(function(l){return l.lane_id;}),call=c.rpcCall('setup_lanes',['lane_id','purpose','character','free_route','check_url','priority','confirm_stable']),done=0;
    msg(esc(t('Сохраняю…','Saving…')));
    // O8 (settings audit 16.11.2026): several lanes are saved by ONE call (setup_batch): all lanes or none
    if(ids.length>1&&ids.length<=12){var parts=ids.map(function(id){var d=W.draft[id];return {method:'setup_lanes',args:{lane_id:id,purpose:d.purpose,character:d.character,free_route:d.free_route,check_url:d.check_url,priority:d.priority,confirm_stable:d.confirm===true}};});
      c.rpcCall('setup_batch',['parts'])(parts).then(function(r){if(r&&r.saved===true){done=ids.length;next();}else msg('<span class="lw-f lw-red">'+lcf((r&&r.code)||'SETUP-SAVE-FAILED')+'</span>');},
        function(){msg(lcf('SETUP-SAVE-UNCONFIRMED'));});}
    function next(){if(done>=ids.length){if(c.reloadInventory)c.reloadInventory();msg(esc(t('Сохранено. Уровни свободного маршрута 1/2 пока только записаны; Auto для полос включается отдельно.','Saved. Free route levels 1/2 are only stored for now; Auto for lanes is enabled separately.')));if(c.toast)c.toast(t('Настройки полос сохранены','Lane settings saved'));return;}
      var id=ids[done],d=W.draft[id];
      call(id,d.purpose,d.character,d.free_route,d.check_url,d.priority,d.confirm===true).then(function(r){
        if(r&&r.saved===true){done++;next();}else{if(done&&c.reloadInventory)c.reloadInventory();msg('<span class="lw-f lw-red">'+(done?esc(t('Сохранено полос: ','Lanes saved: ')+done+t(' из ',' of ')+ids.length+'. '):'')+esc(t('Полоса ','Lane ')+id+': ')+lcf((r&&r.code)||'SETUP-SAVE-FAILED')+'</span>');}
      },function(){msg(lcf('SETUP-SAVE-UNCONFIRMED'));});}
    if(!(ids.length>1&&ids.length<=12))next();}
  function onClick(e){var el=e.target,g;if(!el||!el.closest)return;
    if(W.pl&&el.closest('[data-lw-dia]')&&W.pl.click(el))return;
    if((g=el.closest('[data-lw-go]'))){W.k=Math.max(1,Math.min(5,W.k+(+g.getAttribute('data-lw-go'))));paint();return;}
    if(el.closest('[data-lw-save]')){save();return;}
    if(el.closest('[data-lw-recheck]')){msg(esc(t('Перечитываю настройки роутера…','Re-reading the router settings…')));c.autoStatus().then(function(st){if(st&&st.lanes){W.a={st:st,inv:W.a.inv};W.lanes=st.lanes.lanes||W.lanes;}paint();},function(){msg(esc(t('Роутер не ответил.','The router did not answer.')));});}}
  function onInput(e){var el=e.target,f=el&&el.getAttribute&&el.getAttribute('data-lw-f');if(!f)return;var d=W.draft[+el.getAttribute('data-lw-id')];if(!d)return;
    if(f==='purpose'||f==='check_url')d[f]=String(el.value).slice(0,f==='purpose'?40:200);else if(f==='character'){d.character=el.value;if(d.character!=='stable')d.confirm=false;}
    else if(f==='free_route')d.free_route=+el.value;else if(f==='priority')d.priority=+el.value;else if(f==='confirm'){d.confirm=!!el.checked;if(!d.confirm&&d.character==='stable')d.free_route=0;}
    if(e.type==='change'&&f!=='purpose'&&f!=='check_url')paint();}
  function wizard(a){
    install();var L=lanesOf(a);W.a=a;W.k=1;W.lanes=L?L.lanes.filter(function(l){return l&&Number.isInteger(l.lane_id);}):[];W.draft={};
    W.lanes.forEach(function(l){W.draft[l.lane_id]=cfgOf(a,l.lane_id);});
    if(!W.lanes.length){c.modal({title:t('Архитектура полос','Lane architecture'),body:'<p>'+t('Данных о полосах ещё нет: роутер читает туннели GL при проверке серверов.','No lane data yet: the router reads the GL tunnels at its server check.')+'</p>'});return;}
    var m=c.modal({title:t('Архитектура полос','Lane architecture'),wide:true,body:'<div data-lw-host></div>'});
    W.host=m&&m.querySelector?m.querySelector('[data-lw-host]'):null;
    if(W.host){W.host.addEventListener('click',onClick);W.host.addEventListener('change',onInput);W.host.addEventListener('input',onInput);
      W.host.addEventListener('keydown',function(e){if((e.key==='Enter'||e.key===' ')&&e.target.closest&&e.target.closest('[data-lw-st]')){e.preventDefault();onClick(e);}});}
    paint();return W;}

  /* ---------------- the invitation (main page slot data-lwi) ---------------- */
  function invite(a,node){var L=lanesOf(a),inv=L&&L.invite;
    if(!node)return '';if(!inv||store(KEY)===inv.signature){if(node.innerHTML)node.innerHTML='';return '';}
    var h='<div class="card lw-inv" role="note"><b>'+t('Настроить полосы','Set up the lanes')+'</b><span class="small">'+t('На роутере '+inv.lanes+' полос(ы) из туннелей GL с разными правилами.','The router has '+inv.lanes+' lanes from GL tunnels with different rules.')+'</span>'+
      '<button type="button" class="btn sm acc" data-act="lanes" data-v="w">'+t('Открыть мастер','Open the wizard')+'</button><button type="button" class="btn sm" data-lw-later>'+t('Позже','Later')+'</button></div>';
    if(node.getAttribute('data-lwi-sig')!==inv.signature||!node.innerHTML){node.innerHTML=h;node.setAttribute('data-lwi-sig',inv.signature);
      if(!node.getAttribute('data-lwi-on')){node.setAttribute('data-lwi-on','1');node.addEventListener('click',function(e){if(e.target.closest&&e.target.closest('[data-lw-later]')){store(KEY,node.getAttribute('data-lwi-sig'));node.innerHTML='';}});}}
    return h;}

  /* ---------------- «Многополосный режим» (statistics) ---------------- */
  var REASON={server:['сервер','server'],protocol:['протокол','protocol'],country:['страна','country'],other:['другое','other']};
  function fmt(s){return typeof c.fmtTime==='function'?c.fmtTime(s,true):new Date(s*1000).toISOString().slice(0,16).replace('T',' ');}
  function lineOf(card,id){var out=null;(card.ladder||[]).forEach(function(p){(p.servers||[]).forEach(function(s){if(s.profile_id===id||s.profile===id)out=SL.text(s,p.protocol);});});return out||id||'—';}
  function statsHTML(a,r){
    var L=lanesOf(a)||{},view={},cfg=function(id){return cfgOf(a,id);};(L.lanes||[]).forEach(function(l){view[l.lane_id]=l;});
    var sum=(r&&Array.isArray(r.summary))?r.summary:[],cards=(r&&r.lanes)||{},audit=Array.isArray(r&&r.audit)?r.audit:[];
    if(!sum.length)return '<p>'+t('Данных о полосах ещё нет.','No lane data yet.')+'</p>';
    var h='<p class="small mute">'+t('Окно: ','Window: ')+(r.window&&r.window.days?r.window.days+' '+t('дн.','days'):t('вся сохранённая история','the whole kept history'))+' · '+t('событий','events')+': '+(r.events||0)+(r.events_truncated?' · '+t('история укорочена','history truncated'):'')+'</p>';
    h+='<div class="scrollx" tabindex="0" role="region" aria-label="'+t('Таблица (прокручивается вбок)','Table (scrolls sideways)')+'"><table class="tbl lw-tbl"><tr><th></th><th>'+t('Полоса','Lane')+'</th><th>'+t('Текущий выход','Current exit')+'</th><th>'+t('Последнее событие','Last event')+'</th><th>'+t('Переключений','Switches')+'</th><th>'+t('Без VPN, мин','Without VPN, min')+'</th></tr>'+
      sum.map(function(s){var card=cards[String(s.lane_id)]||{},nm=cfg(s.lane_id).purpose||(view[s.lane_id]?K.name(view[s.lane_id]).replace(/<[^>]*>/g,''):String(s.lane_id));
        return '<tr><td><i class="lamp '+(({g:1,y:1,r:1})[s.lamp]?s.lamp:'n')+'"></i></td><td>'+esc(nm)+'</td><td>'+esc(s.current?lineOf(card,s.current):'—')+'</td><td>'+(s.last_event_time?esc(fmt(s.last_event_time)):'—')+'</td><td class="num">'+(s.switches||0)+'</td><td class="num">'+(s.minutes_without_vpn||0)+'</td></tr>';}).join('')+'</table></div>';
    var q=(L.dispatches||[]).filter(function(d){return d&&d.lane_id!=null;});
    if(q.length)h+='<p class="small">'+t('Очередь диспетчера: ','Dispatcher queue: ')+q.map(function(d){return esc(String(d.lane_id))+(d.queued?' ('+esc(d.queued)+')':'');}).join(' → ')+'</p>';
    sum.forEach(function(s){var card=cards[String(s.lane_id)]||{},cf=cfg(s.lane_id),l=view[s.lane_id],sw=card.switches||{},lat=card.latency||{},fs=audit.filter(function(f){return f&&f.lane===s.lane_id;});
      var c1=CH.filter(function(x){return x[0]===(card.character||cf.character);})[0]||CH[1];
      h+='<section class="lw-lane"><h3>'+esc(cf.purpose||(l?K.name(l).replace(/<[^>]*>/g,''):String(s.lane_id)))+' <span class="small mute">· '+t('полоса','lane')+' '+esc(String(s.lane_id))+'</span></h3>'+
        '<p class="small">'+t('Характер','Character')+': <b>'+t(c1[1],c1[2])+'</b> · '+t('правило','rule')+': '+(l?words(l):'—')+' · '+t('свободный маршрут','free route')+': '+cf.free_route+' · '+t(FR[cf.free_route][0],FR[cf.free_route][1])+'</p>'+
        '<p class="small">'+t('Лестница','Ladder')+': '+(card.ladder||[]).map(function(p){return K.proto(p.protocol)+' ('+(p.servers||[]).length+')';}).join(' → ')+'</p>'+
        '<p class="small">'+t('Переключений','Switches')+': '+(sw.count||0)+' ('+Object.keys(REASON).map(function(k){return t(REASON[k][0],REASON[k][1])+' '+((sw.by_reason||{})[k]||0);}).join(', ')+') · '+
          t('время на резерве','time on the reserve')+': '+Math.round((card.reserve_s||0)/60)+' '+t('мин','min')+' · '+t('без VPN','without VPN')+': '+(card.minutes_without_vpn||0)+' '+t('мин','min')+' · '+
          t('задержка p50/p95','latency p50/p95')+': '+(lat.count?lat.p50_ms+' / '+lat.p95_ms+' '+t('мс','ms'):'—')+'</p>'+
        (Object.keys(card.failures||{}).length?'<p class="small">'+t('Сбои по видам','Failures by kind')+': '+Object.keys(card.failures).sort().map(function(k){return esc(k)+' '+card.failures[k];}).join(', ')+'</p>':'')+
        fs.map(finding).join('')+(K.borrow?K.borrow(L.borrow,s.lane_id):'')+(L.apply&&L.apply.lane_id===s.lane_id&&L.apply.country_change&&L.apply.phase==='DONE'?
          '<p class="small">'+t('Последняя смена страны выхода: ','Last exit country change: ')+'<b>'+esc((L.apply.country_change.from||'?')+' → '+(L.apply.country_change.to||'?'))+'</b>'+(L.apply.server_line?' · '+esc(L.apply.server_line):'')+
          (L.apply.check&&L.apply.check.state==='blocked'?' · <a class="code" href="#" data-act="code" data-code="LANE-CHECK-BLOCKED">LANE-CHECK-BLOCKED</a>':L.apply.check&&L.apply.check.state==='ok'?' · '+t('проверочный адрес открылся','the check address opened'):'')+'</p>':'')+
        ((sw.last||[]).length?'<div class="scrollx" tabindex="0" role="region" aria-label="'+t('Таблица (прокручивается вбок)','Table (scrolls sideways)')+'"><table class="tbl lw-tbl"><tr><th>'+t('Когда','When')+'</th><th>'+t('Откуда → куда','From → to')+'</th><th>'+t('Причина','Reason')+'</th></tr>'+sw.last.slice().reverse().map(function(x){
          return '<tr><td>'+esc(fmt(x.time))+'</td><td>'+esc(lineOf(card,x.from))+' → '+esc(lineOf(card,x.to))+(x.from_country&&x.to_country&&x.from_country!==x.to_country?' <b>'+esc(x.from_country+' → '+x.to_country)+'</b>':'')+'</td><td>'+esc(tr(REASON[x.reason]||REASON.other))+'</td></tr>';}).join('')+'</table></div>':'<p class="small mute">'+t('Переключений этой полосы в истории нет.','No switches of this lane in the history.')+'</p>')+'</section>';});
    return h;}
  function stats(a){install();
    var m=c.modal({title:t('Многополосный режим','Multi-lane mode'),wide:true,body:'<p class="small mute">'+t('Загрузка…','Loading…')+'</p>'}),mb=m&&m.querySelector?m.querySelector('.mb'):null;
    return c.rpcCall('lane_stats')().then(function(r){if(mb)mb.innerHTML=statsHTML(a,r);return r;},function(){if(mb)mb.innerHTML='<p>'+t('Роутер не ответил.','The router did not answer.')+'</p>';});}
  return {wizard:wizard,stats:stats,statsHTML:statsHTML,invite:invite,diagrams:{line:dLine,fail:dFail,chains:dChains,free:dFree,queue:dQueue},metro:metro,draft:function(){return W.draft;},state:W};
}
