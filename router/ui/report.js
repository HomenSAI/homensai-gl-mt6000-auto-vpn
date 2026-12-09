/* «Отчёт для печати» / "Printable report" (Console → Log), moved into the optional module restore<N>.js in a12-18 so the main page
   keeps its size: the main page collects the switch rows (incidentReport in ui/actions.js) and this module builds the same
   allowlisted HTML (incidentHTML of router/incident_panel.inc.js, embedded by build_sidebar_ui.py) plus, since a12-18 (owner
   12.11.2026), the section «Загрузка по секундам / Boot by seconds» from the read-only RPC boot_timeline (the lines of the page
   language, escaped). Nothing is sent anywhere: the file is generated in the browser. */
function rptReport(c,rows){
  var t=c.t,lang=t('ru','en');
  function esc(v){return String(v).replace(/[&<>"']/g,function(x){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x];});}
  function done(lines){
    if(!rows.length&&!lines.length){c.toast(t('Переключений и данных о загрузке для отчёта нет','No switches and no boot data to report'));return;}
    var html=incidentHTML(rows);
    if(lines.length){var sec='<section><h2>'+esc(t('Загрузка по секундам','Boot by seconds'))+'</h2><pre>'+esc(lines.slice(0,80).join('\n'))+'</pre></section>';
      html=html.indexOf('</body>')>=0?html.replace('</body>',sec+'</body>'):html+sec;}
    var url=URL.createObjectURL(new Blob([html],{type:'text/html;charset=utf-8'}));
    var link=document.createElement('a');link.href=url;link.download='homensai-incidents.html';link.click();setTimeout(function(){URL.revokeObjectURL(url);},1000);
    c.toast(t('Отчёт для печати сохранён: homensai-incidents.html','Printable report saved: homensai-incidents.html'));
  }
  return c.rpcCall('boot_timeline')().then(function(r){var l=r&&r.lines&&r.lines[lang];done(Array.isArray(l)?l.filter(function(x){return typeof x==='string';}):[]);},function(){done([]);});
}
