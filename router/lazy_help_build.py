"""Split the already-patched page; canonical sources still drive docs and source tests."""
import json
from pathlib import Path
import re
import subprocess

MODULES=('help_panel','learn_scenes','learn_panel','error_rows_db','error_rows_extra','error_table','ai_prompt')


def marked(name,text):
    return '/* HV-LAZY-BEGIN '+name+' */\n'+text+'\n/* HV-LAZY-END '+name+' */'


def once(text,old,new):
    if text.count(old)!=1:raise ValueError('LAZY-BUILD-ANCHOR: '+old[:100])
    return text.replace(old,new,1)


def split(source,ui_module,outputs=None):
    """outputs: when given (the in-memory legacy pipeline), the module text is stored there instead of written."""
    root=Path(__file__).resolve().parents[1]
    parts={}
    for name in MODULES:
        pattern=r'/\* HV-LAZY-BEGIN '+name+r' \*/\n(.*?)\n/\* HV-LAZY-END '+name+r' \*/'
        matches=list(re.finditer(pattern,source,re.S))
        if len(matches)!=1:raise ValueError('LAZY-BUILD-MODULE: '+name)
        parts[name]=matches[0].group(1)
        source=source[:matches[0].start()]+source[matches[0].end():]
    # Terms/setup still use these two small helpers before Help is opened.
    help_source=parts['help_panel']
    helpers=help_source[help_source.index('function richText('):help_source.index('function helpDiagnosticPrompt(')]
    ai=parts['ai_prompt'];navigation=ai[ai.index('// Opens a Help topic from anywhere'):]
    navigation=once(navigation,"  setTimeout(function(){var topic=document.getElementById('help-'+id);if(topic){topic.open=true;try{topic.scrollIntoView({block:'start'});}catch(e){}}},200);", "  LAZY_HELP.pendingTopic=id;return ensureLazyPage('help').then(function(){lazyHelpDeepLink('help');});")
    parts['ai_prompt']=ai[:ai.index('// Opens a Help topic from anywhere')]
    result=subprocess.run(['node',str(root/'qa/export_lazy_titles.js')],cwd=root,capture_output=True,text=True,encoding='utf8',timeout=45)
    if result.returncode:raise ValueError('LAZY-TITLE-EXPORT: '+result.stderr[-800:])
    eager=json.loads(result.stdout)
    # Size (2.1.0): each eager row names its group by index into one list, restored at load; ~5 KB less in the first screen.
    groups=[]
    for row in eager['rows']:
        if row[1] not in groups:groups.append(row[1])
    rows=[[row[0],groups.index(row[1])]+row[2:] for row in eager['rows']]
    manifest=('var ERROR_ROWS=(function(g){return '+json.dumps(rows,ensure_ascii=False,separators=(',',':'))+'.map(function(r){r[1]=g[r[1]];return r;});})('
              +json.dumps(groups,ensure_ascii=False,separators=(',',':'))+');\nvar HELP_TOPICS=['+json.dumps(eager['telegram'],ensure_ascii=False,separators=(',',':'))+'];\n')
    # Root code keeps its title registry and state; long details are adopted atomically on load.
    core=(root/'router/lazy_help.inc.js').read_text(encoding='utf8')
    core=once(core,'__LAZY_HELP_MODULE__','homensai-vpn.help'+ui_module.removeprefix('dashboard'))
    core=manifest+helpers+'\n'+navigation+'\n'+core
    source=once(source,"'require ui';","'require ui';\n'require baseclass';\n'require request';")
    # Before terms_panel executes, so its Help topic is retained as a small eager callback.
    source=once(source,'/* First-run terms.',core+'\n/* First-run terms.')
    source=once(source,"activeTab=key;if(appRoot)appRoot.setAttribute('data-hv-active',key);", "activeTab=key;if(appRoot)appRoot.setAttribute('data-hv-active',key);ensureLazyPage(key,inventory).then(function(){lazyHelpDeepLink(key);});")
    source=once(source,'function showErrorCode(code){',"function showErrorCode(code){\n  if(pageKeyNow()&&pageKeyNow()!=='events')errorReturn={tab:pageKeyNow(),y:window.pageYOffset||0};\n  if(typeof ensureLazyPage==='function'&&!LAZY_HELP.api){LAZY_HELP.pendingCode=code;var lazyLink=document.querySelector('[data-hv-tab=\"events\"]');if(lazyLink)lazyLink.click();return ensureLazyPage('events').then(function(){lazyHelpDeepLink('events');});}")
    # Replace the fixed timer in topic links with the parsed route after asynchronous load.
    source=once(source,"      key=hybridPage(key);placeHybridControls(key);", "      lazyHelpRoute(key);key=hybridPage(key);placeHybridControls(key);if(activeTab==='events'&&key!=='events')hideErrorBack();")
    source=once(source,'    var requestedTab=hybridPage(window.location.hash.slice(1));','    lazyHelpRoute(window.location.hash.slice(1));var requestedTab=hybridPage(window.location.hash.slice(1));')
    # Module factory dependencies are explicit; it cannot see view-local variables by accident.
    bindings=('E','hvCss','bi','locale','richText','helpCommand','READINESS_GUIDES','READINESS_CHECKS','renderReadinessHelp',
              'renderAutoRemedy','AUTO_BLOCKERS','AUTO_REMEDIES','autoRemedyKey','PLAN_BLOCKERS','errorCodeLink','ensureJournalDictionary','spanText')
    imports='\n'.join('var '+name+'=ctx.'+name+';' for name in bindings)
    payload="'use strict';\n'require baseclass';\nreturn baseclass.extend({create:function(ctx){\n"+imports+'\n'
    payload+='\n'.join(parts[name] for name in MODULES)+'\n'
    payload+=(root/'router/ui/catalogue_help.js').read_text(encoding='utf8')+'\n'
    payload+=(root/'router/ui/error_db.js').read_text(encoding='utf8')+'\n'  # a12-32: the error database line of a code card
    # alpha11: the full Help page (layouts A and C, side panel) lives in the optional module, not in the first screen.
    payload+=(root/'router/ui/help_page.js').read_text(encoding='utf8')+'\n'
    # a12-97 (review UI-WALK-96 U-01): the own VPN codes (VPN-OWN-NNN: numeric code, class, title, cause, action RU/EN) - the generated table of
    # ui/ownvpn_data.js - so that a click on any VPN-OWN code of the page opens its card, never «код не найден» (help_page.js hpCodeRow)
    import re as _re
    _ov=_re.search(r'^var OV_CODES=\{.*\};[ \t]*$',(root/'router/ui/ownvpn_data.js').read_text(encoding='utf8'),_re.M)
    if not _ov:raise ValueError('LAZY-OV-CODES: router/ui/ownvpn_data.js has no OV_CODES line')
    payload+=_ov.group(0)+'\n'
    # alpha11: full-text search (index built in the browser at the first search) and the compact version-history index.
    import sys
    if str(root/'router') not in sys.path:sys.path.insert(0,str(root/'router'))
    import help_versions  # noqa: E402
    payload+=help_versions.script(root)+(root/'router/ui/help_search.js').read_text(encoding='utf8')+'\n'
    # a12-111: «База ошибок» - the search of the whole database file errdb-full.txt, fetched only when the route help/errdb is opened
    payload+=(root/'router/ui/errdb_search.js').read_text(encoding='utf8')+'\n'
    payload+="ctx.extraHelpTopics.forEach(function(topic){if(topic.id!=='telegram'&&!HELP_TOPICS.some(function(t){return t.id===topic.id;}))HELP_TOPICS.push(topic);});\n"
    payload+="ctx.installCatalogue({rows:ERROR_ROWS,groups:ERROR_GROUPS,groupOf:ERROR_GROUP_OF,state:ERROR_TABLE_STATE,persist:persistErrorTableState});\nensureJournalDictionary();errorDbSync(ERROR_ROWS);\nreturn {page:HELP_PAGE,codeCatalogueHTML:function(rows,q,p,l){return codeCatalogueResultsHTML(rows,q,p,l);},codeCataloguePanel:function(rows,q,p,l){return codeCataloguePanelHTML(rows,q,p,l);},codeBody:codeCatalogueBodyHTML,renderHelp:renderHelp,renderLearn:renderLearn,renderErrorTable:renderErrorTable,renderSwitchPage:renderSwitchPage,renderCollectionPage:renderCollectionPage,helpTopics:function(){return HELP_TOPICS;},topicNode:function(id){var topic=HELP_TOPICS.filter(function(x){return x.id===id;})[0];if(!topic)return null;var steps=topic.custom?topic.custom():E('ol',{'class':'hv-help-steps'},topic.steps.map(function(step){return E('li',{},[E('p',{},richText(bi(step.t[0],step.t[1]))),step.c?helpCommand(step.c):null].filter(Boolean));}));return E('div',{'class':'hv-help-topic','id':'help-'+topic.id},[E('p',{'class':'hv-help-when'},bi(topic.when[0],topic.when[1])),steps,topic.id!=='diagnose-all'?renderDiagnosticPrompt(topic,false):renderDiagnosticPrompt(topic,true)].filter(Boolean));},topicPrompt:function(id){var topic=HELP_TOPICS.filter(function(x){return x.id===id;})[0];return topic?helpDiagnosticPrompt(topic):null;},generalPrompt:function(){return generalDiagnosticPrompt();},catalogue:function(){return {rows:ERROR_ROWS,groups:ERROR_GROUPS,groupOf:ERROR_GROUP_OF};},advTour:ADV_TOUR,expertFields:EXPERT_FIELDS,expertGroups:EXPERT_GROUPS,expertUI:EXPERT_UI};\n}});\n"
    lazy_dir=root/'router/files/www/luci-static/resources/homensai-vpn';lazy_dir.mkdir(parents=True,exist_ok=True)
    if outputs is not None:outputs['help']=payload
    else:(lazy_dir/('help'+ui_module.removeprefix('dashboard')+'.js')).write_text(payload,encoding='utf8',newline='')
    if len(source.encode('utf8'))>int((len(source.encode('utf8'))+sum(len(text.encode('utf8')) for text in parts.values()))*.70):
        raise ValueError('LAZY-MAIN-SIZE: less than 30 percent reduction')
    return source
