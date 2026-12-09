// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/
'use strict';
'require baseclass';
return baseclass.extend({create:function(ctx){
function rstCreate(c){
var t=c.t,esc=c.esc,reload=c.reload||function(){window.location.reload();};
var WHY={
'PREINSTALL-RESTORE-NO-COPY':['На роутере нет копии настроек до установки. Используйте зашифрованную копию на компьютере (Помощь, раздел 12).','There is no settings copy from before the installation on the router. Use the encrypted copy on your computer (Help, section 12).'],
'PREINSTALL-RESTORE-COPY-DAMAGED':['Копия на роутере не прошла проверку и не будет восстановлена. Используйте зашифрованную копию на компьютере.','The router copy failed the check and will not be restored. Use the encrypted copy on your computer.'],
'PREINSTALL-RESTORE-NO-SYSUPGRADE':['На роутере нет sysupgrade, восстановить копию нельзя.','The router has no sysupgrade; the copy cannot be restored.'],
'PREINSTALL-RESTORE-COPY-CHANGED':['Копия изменилась после подтверждения. Откройте окно снова.','The copy changed after you confirmed. Open the window again.'],
'PREINSTALL-RESTORE-ALREADY-RUNNING':['Восстановление уже идёт; роутер скоро перезагрузится.','A restore is already running; the router reboots soon.'],
'PREINSTALL-RESTORE-MAINTENANCE':['Идёт установка или обновление пакета. Дождитесь окончания.','A package installation or upgrade is running. Wait until it ends.'],
'PREINSTALL-RESTORE-WRITER-PENDING':['Записана незавершённая программа записи политики. Подождите минуту или перезагрузите роутер.','An unfinished policy writer is recorded. Wait a minute or reboot the router.'],
'PREINSTALL-RESTORE-STOP-FAILED':['Auto не удалось остановить. Нажмите «Стоп», затем повторите.','Auto could not be stopped. Press Stop, then try again.'],
'PREINSTALL-RESTORE-FAILED':['Восстановление не выполнено; настройки не заменены.','The restore did not run; the settings were not replaced.'],
'PREINSTALL-RESTORE-RECONCILE-REQUIRED':['Предыдущее восстановление не завершено: настройки могли замениться частично или перезагрузка не замечена. Откройте окно снова и подтвердите повторное восстановление.','An earlier restore is unresolved: settings may be partly replaced or its reboot was not seen. Open the window again and confirm the repeated restore.'],
'PREINSTALL-RESTORE-POSSIBLY-PARTIAL':['sysupgrade начал запись и завершился ошибкой: настройки могли замениться частично. Ничего не повторялось автоматически.','sysupgrade began writing and failed: settings may be partly replaced. Nothing was repeated automatically.'],
'PREINSTALL-RESTORE-REBOOT-FAILED':['Настройки восстановлены, но перезагрузка не удалась. Перезагрузите роутер сами.','The settings were restored, but the reboot failed. Reboot the router yourself.'],
// a12-108 UI audit: the refusals restore_info / restore_apply give before any copy is read (restore_point.py refusal)
'PREINSTALL-RESTORE-OWN-MODE-ON':['Сейчас VPN ведёт «Свой VPN». Сначала верните управление GL (переключатель «GL + Авто»), затем откройте это окно снова.','The own VPN module leads the VPN now. Give control back to GL first (the «GL + Auto» switch), then open this window again.'],
'PREINSTALL-RESTORE-FIELDS':['Окно отправило неполный запрос; ничего не изменено. Перезагрузите страницу и откройте окно снова.','The window sent an incomplete request; nothing changed. Reload the page and open the window again.'],
'PREINSTALL-RESTORE-REBOOT-REQUIRED':['Восстановленные настройки ждут перезагрузки роутера. Перезагрузите его.','The restored settings wait for the router reboot. Reboot it.']};
var UNKNOWN=['Результат неизвестен: откройте окно снова и прочитайте последнюю попытку в журнале.','The result is unknown: open the window again and read the last attempt in the journal.'];
var PHASE={APPLYING:['запись настроек могла начаться','writing the settings may have begun'],FAILED_POSSIBLY_PARTIAL:['настройки могли замениться частично','settings may be partly replaced'],
APPLIED:['настройки записаны, перезагрузки не было','settings written, no reboot yet'],REBOOT_REQUESTED:['перезагрузка запрошена, но не замечена','reboot requested but not seen'],
APPLIED_REBOOT_FAILED:['настройки записаны, перезагрузка не удалась','settings written, the reboot failed'],UNREADABLE:['запись о восстановлении не читается','the restore record is unreadable'],
LEGACY:['восстановление прежней версии программы не завершилось и не оставило записи этапа','a restore of the previous program version did not finish and left no phase record']};
var REASON={checksum:['контрольная сумма не совпадает','checksum mismatch'],sidecar:['файл .sha256 не читается','the .sha256 file is unreadable'],gzip:['архив повреждён (gzip)','broken archive (gzip)'],
archive:['в архиве нет etc/config/','no etc/config/ in the archive'],size:['пустой или слишком большой файл','empty or too big file'],unreadable:['файл не читается','unreadable file'],
member:['недопустимый элемент архива (путь, ссылка, тип или повтор)','an archive member is not allowed (path, link, type or duplicate)'],protected:['архив пишет в защищённый путь','the archive writes a protected path']};
function code(r){return r&&c.codeOk(r.code)?r.code:'PREINSTALL-RESTORE-FAILED';}
function why(k){var w=WHY[k]||UNKNOWN;return t(w[0],w[1]);}
function size(b){return typeof b!=='number'?'?':b>=1048576?(b/1048576).toFixed(1)+' '+t('МиБ','MiB'):Math.max(1,Math.round(b/1024))+' '+t('КиБ','KiB');}
function lastLine(l){if(!l||!c.codeOk(l.code))return '';var d=typeof l.time==='number'?new Date(l.time*1000).toLocaleString():'';
return '<p class="small mute" data-rst-last>'+t('Последняя попытка: ','Last attempt: ')+esc(l.code)+(d?' · '+esc(d):'')+'</p>';}
function refuse(title,k,r){var extra=r&&REASON[r.reason]?t(REASON[r.reason][0],REASON[r.reason][1]):'';
c.failModal(title,k,why(k)+(extra?' ('+extra+')':''));}
function waitReboot(file,unknown){
var left=90,timer=0,box=c.modal({title:t('Роутер возвращает настройки','The router is restoring its settings'),
body:(unknown?'<p data-rst-unknown>'+esc(t('Нет ответа от роутера; восстановление могло начаться. Подождите 2-3 минуты и перезагрузите страницу.','No answer from the router; the restore may be running. Wait 2-3 minutes and reload the page.'))+'</p>':'')+'<p role="status" data-rst-wait>'+esc(t('Auto остановлен. Роутер ещё раз проверяет копию '+file+', восстанавливает её и перезагружается. Страница перезагрузится сама через ','Auto is stopped. The router checks the copy '+file+' once more, restores it and reboots. The page reloads by itself in '))+'<b data-rst-left>90</b> '+t('с.','s.')+'</p>',
buttons:[{t:t('Перезагрузить страницу сейчас','Reload the page now'),fn:function(){reload();}}]});
timer=setInterval(function(){left--;var b=box&&box.querySelector?box.querySelector('[data-rst-left]'):null;if(b)b.textContent=String(Math.max(0,left));
if(left<=0){clearInterval(timer);reload();}},1000);
return box;}
function apply(file,sha,reconcile){
return c.rpcCall('restore_apply',['confirm','file','sha256','reconcile'])(true,file,sha,reconcile===true).then(function(r){
if(r&&r.started===true){c.toast(t('Восстановление запущено','Restore started'));return waitReboot(file);}
refuse(t('Не восстановлено','Not restored'),code(r),r);},function(){return waitReboot(file,true);});}
function show(r){
r=r||{};
if(r.running)return refuse(t('Вернуть как было','Restore as it was'),'PREINSTALL-RESTORE-ALREADY-RUNNING');
if(r.available!==true||typeof r.file!=='string')return refuse(t('Вернуть как было недоступно','Restore as it was is not available'),code(r),r);
var prev=r.reconcile===true?(PHASE[(r.previous||{}).phase]||PHASE.UNREADABLE):null;
var check=r.checksum==='sha256'?t('контрольная сумма SHA-256 совпадает, архив цел','SHA-256 checksum matches, archive whole'):t('архив цел (копия без файла .sha256)','archive whole (copy without a .sha256 file)');
c.modal({title:t('Вернуть как было?','Restore as it was?'),
body:'<p data-rst-copy>'+esc(t('Будет восстановлена копия настроек роутера, сохранённая перед установкой: ','The router settings copy saved before the installation will be restored: '))+'<b>'+esc(r.file)+'</b> ('+esc(r.saved||'?')+', '+esc(size(r.size))+'; '+esc(check)+').</p>'+
'<ul data-rst-warn><li>'+esc(t('ВСЕ текущие настройки роутера (сеть, Wi-Fi, VPN, пароли) заменятся этой копией; изменения после неё пропадут.','ALL current router settings (network, Wi-Fi, VPN, passwords) are replaced by this copy; changes made after it are lost.'))+'</li>'+
'<li>'+esc(t('Auto будет остановлен и после перезагрузки сам не запустится.','Auto will be stopped and does not start by itself after the reboot.'))+'</li>'+
'<li>'+esc(t('Роутер перезагрузится, страница перезагрузится сама примерно через 1-3 минуты; адрес роутера может стать прежним.','The router reboots; the page reloads by itself in about 1-3 minutes; the router address may return to the old one.'))+'</li>'+
'<li>'+esc(t('Сама программа останется установленной.','The program itself stays installed.'))+'</li></ul>'+
(prev?'<p class="warn" data-rst-reconcile>'+esc(t('Предыдущее восстановление не завершено: ','An earlier restore is unresolved: ')+t(prev[0],prev[1])+'. '+t('Нажимая кнопку, вы подтверждаете, что знаете это, и восстанавливаете эту проверенную копию ещё раз. Если не хватает только перезагрузки, сначала перезагрузите роутер.','By pressing the button you confirm that you know this and restore this checked copy again. If only the reboot is missing, reboot the router first.'))+'</p>':'')+lastLine(r.last),
buttons:[{t:t('Отмена','Cancel'),cls:'ghost'},{t:prev?t('Подтвердить и вернуть как было','Confirm and restore as it was'):t('Вернуть как было','Restore as it was'),cls:'danger',fn:function(){apply(r.file,r.sha256,!!prev);}}]});}
function open(){
return c.rpcCall('restore_info')().then(show,function(){refuse(t('Не удалось проверить копию','Could not check the copy'),'PREINSTALL-RESTORE-FAILED');});}
/* Decision log (Settings -> probe panel): moved here from the main page in 159 (main page size bound) */
function decisions(){
var m=c.modal({title:t('Журнал решений','Decision log'),body:'<p class="small mute">'+t('Загрузка…','Loading…')+'</p>',wide:true});
c.rpcCall('statistics',['kind','after','until'])('probe',0,0).then(function(r){
var rows=Array.isArray(r&&r.events)?r.events.slice(-30).reverse():[],mb=m.querySelector('.mb');if(!mb)return;
if(!rows.length){mb.innerHTML='<p class="mute">'+t('Решений пока нет.','No decisions yet.')+'</p>';return;}
mb.innerHTML='<div class="scrollx" tabindex="0" role="region" aria-label="'+t('Таблица (прокручивается вбок)','Table (scrolls sideways)')+'"><table class="tbl"><tr><th>'+t('Время','Time')+'</th><th>'+t('Уровень','Level')+'</th><th>'+t('Решение','Decision')+'</th><th>'+t('Почему','Why')+'</th></tr>'+rows.map(function(x){var d=c.probeDecision(x)||['',''];return '<tr><td>'+c.fmtTime(x.time,true)+'</td><td>'+esc(x.level!=null?x.level:'—')+'</td><td>'+esc(d[0])+'</td><td>'+esc(d[1])+(c.codeOk(x.code)?' · <a class="code" href="#" data-act="code" data-code="'+esc(x.code)+'">'+esc(x.code)+'</a>':'')+'</td></tr>';}).join('')+'</table></div>';
}).catch(function(){var mb=m.querySelector('.mb');if(mb)mb.innerHTML=c.codeNotice('STATISTICS-REPLY');});
}
return {open:open,show:show,apply:apply,decisions:decisions,report:function(rows){return rptReport(c,rows);}};
}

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

/* Allowlisted evidence; safe printable HTML generated locally in the browser. */
function incidentText(value){
// a12-111 (Nano UI review U6): redact the WHOLE value first, cut afterwards (a PEM block cut before its END line stayed visible); a PEM
// without its END is cut to the end; key names with a prefix (access_token=, client_secret=), auth / api_key / passphrase, Bearer
return String(value==null?'unknown':value)
.replace(/-----BEGIN[\s\S]*?(?:-----END[^-]*-----|$)/g,'[REDACTED]')
.replace(/\b\d{6,12}:[A-Za-z0-9_-]{20,}\b/g,'[REDACTED]')
.replace(/\b(?:ghp_|github_pat_)[A-Za-z0-9_]+/g,'[REDACTED]')
.replace(/\bBearer\s+[A-Za-z0-9._~+\/=-]+/gi,'Bearer [REDACTED]')
.replace(/https?:\/\/[^\s]+/g,'[URL REDACTED]')
.replace(/[A-Za-z0-9_]*(?:token|password|passwd|passphrase|secret|authorization|auth|api[_-]?key|private[_ -]?key)\s*[:=]\s*[^\s,;]+/gi,'[REDACTED]')
.slice(0,1000);
}
function incidentFields(row){
return {attempt:incidentText(row.id),source:incidentText(row.source),target:incidentText(row.target),
outcome:incidentText(row.outcome),codes:(row.codes||[]).slice(0,32).map(incidentText),
phases:(row.phases||[]).slice(0,64).map(function(p){return incidentText(p.state)+' @ '+(Number.isFinite(p.time)&&p.time>=0&&p.time<=253402300799?new Date(p.time*1000).toISOString():'unknown');}),
scope:'Retained controller evidence; gaps and missing client/DNS evidence remain unknown. This is not measured LAN outage duration.'};
}
function incidentHTML(rows){
function esc(v){return incidentText(v).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>HomenSAI incident report</title><style>body{font:16px sans-serif;max-width:900px;margin:2rem auto;padding:1rem}section{break-inside:avoid;border:1px solid #aaa;padding:1rem;margin:1rem 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}@media print{body{margin:0}}</style></head><body><h1>HomenSAI incident report</h1><p>Print this document and choose Save as PDF. No external resources or scripts.</p>'+rows.slice(0,100).map(function(row){var f=incidentFields(row);return '<section><h2>Attempt '+esc(f.attempt)+'</h2><p>'+esc(f.source)+' → '+esc(f.target)+' · '+esc(f.outcome)+'</p><pre>'+esc(f.codes.join(' | '))+'\n'+esc(f.phases.join('\n'))+'</pre><p>'+esc(f.scope)+'</p></section>';}).join('')+'</body></html>';
}
function downloadIncidentReport(rows){
var url=URL.createObjectURL(new Blob([incidentHTML(rows)],{type:'text/html;charset=utf-8'}));
var link=document.createElement('a');link.href=url;link.download='homensai-incidents.html';link.click();setTimeout(function(){URL.revokeObjectURL(url);},1000);
}
function showIncident(row,status,inventory){
var f=incidentFields(row);ui.showModal(bi('Incident evidence','Подтверждения инцидента'),[
E('p',{},(status&&typeof recoveryChannelText==='function'?recoveryChannelText(row,'source',status.profiles||[],inventory):f.source)+' → '+(status&&typeof recoveryChannelText==='function'?recoveryChannelText(row,'target',status.profiles||[],inventory):f.target)+' · '+(typeof recoveryOutcomeText==='function'?recoveryOutcomeText(row):f.outcome)),E('p',{},f.codes.join(' · ')||bi('No reason recorded','Причина не записана')),
E('ol',{},f.phases.map(function(phase){return E('li',{},phase);})),E('p',{},f.scope),
E('button',{'type':'button','class':'cbi-button','click':function(){downloadIncidentReport([row]);}},bi('Download printable report','Скачать отчёт для печати')),
E('button',{'type':'button','class':'cbi-button','click':function(){ui.hideModal();}},bi('Close','Закрыть'))
]);
}

return rstCreate(ctx);
}});
