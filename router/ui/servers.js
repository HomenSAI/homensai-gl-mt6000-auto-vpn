/* Servers of a channel and the channel's server line (owner standard 09.11.2026): the optional module srv<N>.js, loaded by the
   main page on first use (ui/core.js srvMod), so the main page carries only the hook. Every server is shown by srvLine()
   ("WireGuard · Germany, Frankfurt · 185.230.12.34 (10004_2002)", the GL id small and grey, the host after it); a country "by registry" gets one note.
   Reads status.server_pick (server_pick.py / lua/server_pick.lua, place fields of server_place) and nothing else; no RPC here. */
function srvCreate(c){
  var t=c.t,esc=c.esc,L=srvLine(t,esc,SRV_PLACES);
  function tunnelOf(p){var pick=c.V().st.server_pick,iface=p&&p.interface;return pick&&Array.isArray(pick.tunnels)?pick.tunnels.filter(function(x){return x&&x.interface&&x.interface===iface;})[0]:null;}
  function byProfile(tun,id){return (tun.candidates||[]).filter(function(x){return x&&x.profile===id;})[0];}
  /* a12-66 (owner 21.11.2026 «мёртвые серверы … как мы поняли … и коды ошибок»): status.server_health (server_health.py / lua/server_health.lua).
     Every evidence item and recommendation shows its code: database code (numeric code) product code (a link to its Help row) — decoding. */
  function health(){var h=c.V().st.server_health;return h&&Array.isArray(h.tunnels)?h:null;}
  function deadOf(tid){var h=health();return h?h.tunnels.filter(function(x){return x&&x.tunnel_id===tid;})[0]:null;}
  function deadSet(tid){var d=deadOf(tid),o={};(d&&Array.isArray(d.dead)?d.dead:[]).forEach(function(x){if(x&&x.profile)o[x.profile]=true;});return o;}
  function codeA(x){return c.codeOk(x.code)?'<a class="code" href="#" data-act="code" data-code="'+esc(x.code)+'">'+esc(x.code)+'</a>':'<span class="mono">'+esc(x.code)+'</span>';}
  function codeFull(x){return '<span class="mono">'+esc(x.vpn||'')+' ('+esc(x.number||'')+')</span> '+codeA(x)+' — '+esc(t(x.title_ru||'',x.title_en||''));}
  function pickTun(tid){var pick=c.V().st.server_pick;return pick&&Array.isArray(pick.tunnels)?pick.tunnels.filter(function(x){return x&&x.tunnel_id===tid;})[0]:null;}
  function srvText(tun,profile,protocol,endpoint){var s=tun?byProfile(tun,profile):null;return s?L.text(s,protocol,true):profile+(endpoint?' ('+endpoint+')':'');}
  function when(v){return Number.isFinite(v)?c.fmtTime(v):'—';}
  function chanName(tid,iface){var st=c.V().st,p=(Array.isArray(st.profiles)?st.profiles:[]).filter(function(x){return x&&iface&&x.interface===iface;})[0];
    return (p&&p.name?p.name+' · ':'')+t('туннель GL ','GL tunnel ')+tid+(iface?' ('+iface+')':'');}
  function deadItem(row,d){
    var tun=pickTun(row.tunnel_id),adv=d.advice||{},alts=Array.isArray(adv.alternatives)?adv.alternatives:[];
    var ev=(Array.isArray(d.evidence)?d.evidence:[]).map(function(e){return '<li>'+codeFull(e)+'<br><span class="small">'+esc(t(e.say_ru||'',e.say_en||''))+'</span> <span class="tiny mute">'+t('последний раз ','last ')+esc(when(e.last))+'</span></li>';}).join('');
    var al=alts.map(function(a){return '<li>'+esc(srvText(tun,a.profile,row.protocol,a.endpoint))+' <span class="tiny mute">'+(a.why==='worked'?t('работал ','worked ')+esc(when(a.last_ok)):t('отвечает на ping','answers ping')+(Number.isFinite(a.latency_ms)?' '+a.latency_ms+' '+t('мс','ms'):'')+t(', рукопожатием не проверен',', not checked by a handshake'))+(a.same_country?'':' · '+t('другая страна','another country'))+'</span></li>';}).join('');
    return '<div class="deadsrv"><p><span class="chip bad">'+t('не проходит проверку','failing checks')+'</span> <b>'+esc(srvText(tun,d.profile,row.protocol,d.endpoint))+'</b></p>'+
      '<p class="small">'+codeFull(d)+'</p>'+
      '<p class="tiny mute">'+t('Неудач подряд: ','Failures in a row: ')+esc(d.fails)+' · '+t('не проходит проверку с ','failing since ')+esc(when(d.since))+' · '+t('последний раз работал: ','last worked: ')+esc(when(d.last_ok))+'</p>'+
      '<p class="small"><b>'+t('Как мы это поняли','How we know')+'</b></p><ul class="small">'+(ev||'<li>—</li>')+'</ul>'+
      '<p class="small"><b>'+t('Рекомендация','Recommendation')+'</b>: '+codeFull(adv)+'</p><p class="small">'+esc(t(adv.say_ru||'',adv.say_en||''))+'</p>'+(al?'<ul class="small">'+al+'</ul>':'')+
      (adv.hidden_other_countries>0?'<p class="tiny mute">'+t('Работающих серверов других стран: ','Working servers of other countries: ')+esc(adv.hidden_other_countries)+t(' — не предлагаем: другие страны в настройках этого канала не разрешены.',' — not offered: other countries are not allowed in the settings of this channel.')+'</p>':'')+'</div>';
  }
  /* «Мёртвые серверы»: every channel (pair and lanes), read only; deleting a server stays the owner action in the GL panel */
  function dead(){
    var h=health();
    if(!h)return '<p class="small mute">'+t('Данных о здоровье серверов от роутера пока нет.','No server health data from the router yet.')+'</p>';
    var head='<p class="tiny mute">'+t('Не проходит проверку — сервер не прошёл проверку ','Failing checks: the server failed its check ')+esc(h.k)+t(' раз(а) подряд; причина не установлена, это не доказательство, что сервер мёртв (настройка «Каналы» → «Считать, что сервер не проходит проверку»). Один успех возвращает его в строй. Auto ничего не удаляет из GL — только советует.',' times in a row; the cause is not established, this does not prove the server is dead (setting «Channels» → «Mark a server as failing checks»). One success brings it back. Auto never deletes anything from GL — it only recommends.')+'</p>';
    if(!h.dead_count)return '<p class="small"><span class="chip ok">'+t('серверов, не проходящих проверку, нет','no servers failing checks')+'</span></p>'+head;
    return h.tunnels.map(function(row){return '<section class="deadch"><h3>'+esc(chanName(row.tunnel_id,row.interface))+' · '+(row.protocol==='openvpn'?'OpenVPN':'WireGuard')+' · <span class="chip bad">'+t('не проходят проверку: ','failing checks: ')+esc((row.dead||[]).length)+'</span></h3>'+(row.dead||[]).map(function(d){return deadItem(row,d);}).join('')+'</section>';}).join('')+head;
  }
  function servers(role){
    var p=c.roleProfile(role),pick=c.V().st.server_pick,tun=tunnelOf(p);
    if(!tun)return '<p class="small mute">'+t('Данных о серверах от роутера пока нет.','No server data from the router yet.')+'</p>';
    var list=tun.candidates||[],reg=false,gone=deadSet(tun.tunnel_id);
    var rows=list.map(function(s){var ms=s.alive===true&&Number.isFinite(s.latency_ms)?s.latency_ms+' '+t('мс','ms'):s.alive===false?t('нет ответа','no answer'):t('не измерен','not measured');
      if(L.rdap(s))reg=true;
      return '<tr><td><i class="lamp '+(s.alive===true?'g':s.alive===false?'r':'n')+'"></i></td><td>'+L.html(s,tun.protocol)+(s.endpoint_live?' <span class="tiny mute">'+t('адрес соединения','connected address')+'</span>':'')+'</td><td class="num">'+esc(ms)+'</td><td>'+(s.profile===tun.current?'<span class="chip ok">'+t('текущий','current')+'</span> ':'')+(s.profile===tun.best?'<span class="chip acc">'+t('лучший','best')+'</span>':'')+(gone[s.profile]?' <span class="chip bad">'+t('не проходит проверку','failing checks')+'</span>':'')+'</td></tr>';}).join('');
    var ch=tun.last_change,side=function(id,loc){var s=byProfile(tun,id);return s?L.text(s,tun.protocol):loc||id||'?';};
    return '<table class="tbl"><thead><tr><th></th><th>'+t('Сервер','Server')+'</th><th class="num">'+t('Пинг','Ping')+'</th><th></th></tr></thead><tbody>'+rows+'</tbody></table>'+
      (reg?'<p class="tiny mute">'+t('«По реестру» — страна, где IP-адрес зарегистрирован в официальном реестре; сам сервер может стоять в другой стране.','"By registry" is the country where the IP address is registered in the official registry; the server itself may stand in another country.')+'</p>':'')+
      (ch&&Number.isFinite(ch.time)?'<p class="tiny mute">'+t('Последняя смена: ','Last change: ')+esc(side(ch.from,ch.from_location)+' → '+side(ch.to,ch.to_location))+', '+esc(ch.from_ms)+' → '+esc(ch.to_ms)+' '+t('мс','ms')+' · '+c.fmtTime(ch.time)+'</p>':'')+
      (pick.enabled?'':'<p class="tiny mute">'+t('Пинг серверов меряется, только когда подбор включён.','Server ping is measured only while the pick is on.')+'</p>')+
      (c.codeOk(tun.code)?'<p class="tiny"><a class="code" href="#" data-act="code" data-code="'+esc(tun.code)+'">'+esc(tun.code)+'</a></p>':'');
  }
  /* the channel card line: the standard line of the current server with its host name (the live kernel peer is its address when known) */
  function meta(role){
    var p=c.roleProfile(role);if(!p)return '';
    var proto=p.protocol==='wireguard'?'WireGuard':p.protocol==='openvpn'?'OpenVPN':t('протокол: нет данных','protocol: no data');
    var tun=tunnelOf(p),cur=tun&&byProfile(tun,tun.current);
    if(cur)return esc(L.text(cur,p.protocol,true));
    var ep='',cn='';try{ep=c.endpointText(p,c.V().now)||'';}catch(e){}try{cn=c.countryName(p)||'';}catch(e){}
    return esc([proto,ep?ep.replace(/^(Server|Сервер): /,''):t('сервер: нет данных','server: no data'),cn||t('страна: нет данных','country: no data')].join(' · '));
  }
  return {servers:servers,meta:meta,line:L,dead:dead};
}
