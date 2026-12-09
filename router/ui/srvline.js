/* Server display standard (owner 09.11.2026, line form 12.11.2026, docs/architecture/SERVER-DISPLAY-2026-11-09.ru.md): one line
   per VPN server everywhere — "OpenVPN · Германия, Франкфурт · 185.12.34.56 (40354_2034)" = protocol · country, city · real IP
   (GL internal id); on the page the GL id small and grey, the provider host name after it where space allows. Built into the
   optional modules srv<N>.js and lanes<N>.js together with the names of router/files/usr/lib/homensai-vpn/places.json (the one
   text source of country and city names; build_sidebar_ui.py embeds it as SRV_PLACES). text(c,proto,host) is byte-equal to
   server_place.py text() / lua/server_place.lua M.text() (tests/test_server_display_ui.js replays the shared cases). */
function srvLine(t,esc,P){
  var ru=t(1,0)===1,i=ru?1:0;
  var W=ru?{rdap:'по реестру',more:'и ещё ',no_ip:'IP не получен',no_country:'страна не определена'}:{rdap:'by registry',more:'and ',no_ip:'IP not resolved',no_country:'country unknown'};
  var PR={openvpn:'OpenVPN',wireguard:'WireGuard'};
  function v4(s){return typeof s==='string'&&/^(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])(\.(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])){3}$/.test(s)?s:null;}
  function v6(s){if(typeof s!=='string')return null;var l=s.toLowerCase();return /^[0-9a-f:]{2,39}$/.test(l)&&l.split(':').length>=3&&l.indexOf(':::')<0?l:null;}
  function sv(v){return typeof v==='string'&&v!==''?v:null;}
  function parts(c,proto){
    c=c&&typeof c==='object'?c:{};
    var ip=v4(c.endpoint_ip)||v6(c.endpoint_ip),m=c.endpoint_more,src=c.place,cc=c.country,ok=/^[a-z]{2}$/.test(cc||'')&&['host','provider','rdap'].indexOf(src)>=0;
    var more=ip&&typeof m==='number'&&m%1===0&&m>=0&&m<=64?m:0,city=ok&&/^[a-z]{3}$/.test(c.city||'')?c.city:null;
    var name=sv(c.endpoint),loc=sv(c.location),gid=sv(c.profile),place=null,addr=null;
    if(!ip&&name&&(v4(name)||v6(name))){ip=v4(name)||v6(name);more=0;}  // an older block: the endpoint is the address
    if(ok&&P.c[cc])place=P.c[cc][i]+(src==='rdap'?' ('+W.rdap+')':city&&P.y[city]?', '+P.y[city][i+1]:'');
    else if(name||ip)place=loc||W.no_country;  // GL's own text, else unknown
    else if(loc)place=loc;
    if(ip)addr=ip+(more?' '+W.more+more+(ru?'':' more'):'');else if(name)addr=W.no_ip;
    return {proto:PR[proto]||null,place:place,addr:addr,gid:gid,host:name&&name!==ip?name:null};
  }
  function text(c,proto,host){
    var p=parts(c,proto),out=[];
    if(p.proto)out.push(p.proto);if(p.place)out.push(p.place);
    if(p.addr)out.push(p.addr+(p.gid?' ('+p.gid+')':''));
    else if(p.gid){if(out.length)out[out.length-1]+=' ('+p.gid+')';else out.push(p.gid);}
    if(host&&p.host)out.push(p.host);
    return out.length?out.join(' · '):'?';
  }
  function html(c,proto){
    var p=parts(c,proto),out=[];
    if(p.proto)out.push(esc(p.proto));if(p.place)out.push('<b>'+esc(p.place)+'</b>');
    if(p.addr)out.push('<span class="mono">'+esc(p.addr)+'</span>');
    var id=p.gid?' <span class="tiny mute mono" title="'+esc(t('внутренний номер GL, для диагностики','GL internal id, for diagnostics'))+'">('+esc(p.gid)+')</span>':'';
    return out.join(' · ')+id+(p.host?' <span class="tiny mute">'+esc(p.host)+'</span>':'');
  }
  return {text:text,html:html,rdap:function(c){c=c||{};return c.place==='rdap'&&/^[a-z]{2}$/.test(c.country||'');}};
}
