"""HomenS.AI Auto VPN page: the owner-approved mockups (03.11.2026) built as the real LuCI view.

Views: «Простой» (mockup A: Home + Settings), «Пульт» (mockup D: Channels/Auto/Servers/Log/System) and the first-run
wizard (mockup C, wizard only), all in the owner-chosen style F1 «Золотая сетка» (04.11.2026). Sources:
  router/ui/mockup/*.css  the approved styles, copied verbatim: core.css (shared base of A/C/D), fib-base.css + f1.css (the F1
                          layer for every view and the wizard), d-f1.css (console parts); scoped to .hvx here (the page lives inside LuCI)
  router/ui/app.css       additions the mockups did not need (LuCI host, view switch, help content)
  router/ui/*.js          markup, wording and wiring (core, actions, settings, views) and the module bridge
Logic (freshness, health, traffic channel, Auto/manual/monitor models, journal, error catalogue, help topics) is not
copied: it is extracted from the legacy pipeline (legacy_page_build.py, executed in memory) by ui_extract.py, so the
display truth stays the same tested code. Outputs: view/homensai-vpn/<UI_MODULE>.js and its stylesheet, the optional
help/codes/training module help<N>.js, the server module pick<N>.js, the Experiment page exp<N>.js, «Вернуть как было»
restore<N>.js and «Добавить VPN-канал» vpnadd<N>.js; the menu and the LuCI controller name the page.
"""
from pathlib import Path
import json
import re
import sys

UI_MODULE='dashboard375'
STYLESHEET='ui341.css'
LEGACY_STYLESHEET='ui341.css'  # the in-memory legacy pipeline names the same file (scripts/bump-version.py renames both)
HERE=Path(__file__).resolve().parent
VIEW=HERE/'files/www/luci-static/resources/view/homensai-vpn'
LAZY=HERE/'files/www/luci-static/resources/homensai-vpn'
UI=HERE/'ui'
REFERENCE=HERE.parent/'qa/legacy-page'
sys.path.insert(0,str(HERE))
from ui_extract import closure, statements, referenced, squeeze_indent, strip_comments  # noqa: E402

# a12-82 (owner 26.11, decision 26): info.js = the ONE information module, settings_table.js = the ONE settings data table, shell.js = the pages
UI_FILES=('core.js','actions.js','error_db.js','settings.js','ext_causes.js','advisor.js','views.js','info.js','settings_table.js','stops_data.js','shell.js','news.js','stick.js','shadow.js','neuro.js','lanes_home.js','indicators.js','stats24.js','exp_hook.js','restore_hook.js')
# Names the page provides itself at module level (the legacy versions navigated the old menu).
BRIDGED=('showErrorCode','pageKeyNow','activeTab','openHelpTopic')
EXTRA_ROOTS=('TERMS_FULL_EN','TERMS_FULL_RU','TERMS_POINTS','TERMS_CHECKS','TERMS_VERSION','RECOVERY_PRESETS','TG_PRESETS','ERROR_ROWS',
             'lazyHelpContext','loadLazyHelp','statusCall','loadInventory','uiStatusFailure','uiNewestStatus',
             # error-code coverage of the shipped page is tested on these (router/tests/test_error_coverage_ui.js)
             'ERROR_GROUP_OF','errorFamilyOf','findErrorCodes')
SCOPE='.hvx'


def legacy():
    outputs={}
    text=(HERE/'legacy_page_build.py').read_text(encoding='utf8')
    namespace={'__file__':str(HERE/'legacy_page_build.py'),'__name__':'legacy_page_build','LEGACY_UI_MODULE':UI_MODULE,
               'LEGACY_CSS':LEGACY_STYLESHEET,'OUTPUTS':outputs}
    exec(compile(text,str(HERE/'legacy_page_build.py'),'exec'),namespace)
    return outputs


def _split_rules(css):
    """Top-level CSS blocks as (prelude, body) with nested blocks kept as text."""
    out=[];i=0;n=len(css)
    while i<n:
        j=css.find('{',i)
        if j<0:break
        prelude=css[i:j].strip();depth=0;k=j
        while k<n:
            if css[k]=='{':depth+=1
            elif css[k]=='}':
                depth-=1
                if depth==0:break
            k+=1
        out.append((prelude,css[j+1:k]));i=k+1
    return out


def _scope_selector(sel,prefix):
    sel=sel.strip()
    if sel.startswith(':root'):return prefix+sel[len(':root'):]
    if sel in ('html','body'):return prefix
    if sel=='*':return prefix+' *'
    if sel.startswith(':'):return prefix+' '+sel
    return prefix+' '+sel


def scope_css(css,prefix):
    css=re.sub(r'/\*.*?\*/','',css,flags=re.S)
    parts=[]
    for prelude,body in _split_rules(css):
        if prelude.startswith('@keyframes'):parts.append(prelude+'{'+body+'}');continue
        if prelude.startswith(('@media','@container','@supports')):
            inner=scope_css(body,prefix)
            if inner.strip():parts.append(prelude+'{'+inner+'}')
            continue
        selectors=[s for s in prelude.split(',') if s.strip()]
        if any(s.strip().startswith('.mock') for s in selectors):continue  # the mockup banner is not part of the product
        scoped=','.join(dict.fromkeys(_scope_selector(s,prefix) for s in selectors))
        parts.append(scoped+'{'+body.strip()+'}')
    return '\n'.join(parts)


def stylesheet():
    core=scope_css((UI/'mockup/core.css').read_text(encoding='utf8'),SCOPE)
    # body{...} of the mockup is the page root here; the root keeps the page background and type.
    # F1 «Золотая сетка» replaces the per-view variant styles of mockups A/C/D: one layer for the simple view, the console
    # view and the wizard (fib-base.css + f1.css), plus the console-only parts (d-f1.css).
    base=scope_css((UI/'mockup/fib-base.css').read_text(encoding='utf8')+'\n'+(UI/'mockup/f1.css').read_text(encoding='utf8'),SCOPE)
    # d-f1.css: the console parts (status strip, tabs, tab pages) apply to the console only; its tail (fields, lists, links,
    # table scrolling, remaining off-scale values: 44 px targets) is shared by every view, because settings and the wizard
    # carry the same fields in the simple view.
    dtext=(UI/'mockup/d-f1.css').read_text(encoding='utf8');cut=dtext.index('/* lists inside cards')
    d=scope_css(dtext[:cut],SCOPE+'.v-console')+'\n'+scope_css(dtext[cut:],SCOPE)
    head='/* HomenS.AI Auto VPN page stylesheet (generated by router/build_sidebar_ui.py from router/ui; HomenS.AI Style 1.14.3) */\n'
    # a12-82: the approved views Ф-5 / Ф-1 (ui/shell.css, scoped like app.css); IBM Plex from the style files the package carries
    fonts=''.join('@font-face{font-family:"IBM Plex Sans";font-style:normal;font-weight:%s;font-display:swap;src:url(style/fonts/ibm-plex/IBMPlexSans-%s.woff2) format("woff2")}\n'%(w,n) for w,n in (('400','Regular'),('500 600','SemiBold'),('700','Bold')))
    fonts+='@font-face{font-family:"IBM Plex Mono";font-style:normal;font-weight:400;font-display:swap;src:url(style/fonts/ibm-plex/IBMPlexMono-Regular.woff2) format("woff2")}\n'
    return (head+fonts+'\n'.join([core,base,d,(UI/'app.css').read_text(encoding='utf8'),(UI/'experiment.css').read_text(encoding='utf8'),(UI/'ovservers.css').read_text(encoding='utf8'),(UI/'shell.css').read_text(encoding='utf8'),(UI/'neuro.css').read_text(encoding='utf8'),(UI/'lanes_home.css').read_text(encoding='utf8'),(UI/'indicators.css').read_text(encoding='utf8'),(UI/'stats24.css').read_text(encoding='utf8')])).rstrip('\r\n')+'\n'


def file_doc_out(text):
    """The leading block comment of a router/ui file documents the file for maintainers; the shipped page leaves it out
    (alpha11 size bound). Every other comment stays."""
    return re.sub(r'\A\s*/\*(?!@).*?\*/[ \t]*\r?\n?','',text,count=1,flags=re.S)


def page(legacy_page):
    ui_src='\n'.join(file_doc_out((UI/name).read_text(encoding='utf8')) for name in UI_FILES)
    # the Experiment page (alpha11) is an optional module named after this page, like help<N>.js
    assert ui_src.count('__LAZY_EXP_MODULE__')==1
    ui_src=ui_src.replace('__LAZY_EXP_MODULE__','homensai-vpn.exp'+UI_MODULE.removeprefix('dashboard'))
    # R6 (alpha12): «Вернуть как было» is a fourth optional module restore<N>.js (main page size bound; hook ui/restore_hook.js)
    assert ui_src.count('__LAZY_RESTORE_MODULE__')==1
    ui_src=ui_src.replace('__LAZY_RESTORE_MODULE__','homensai-vpn.restore'+UI_MODULE.removeprefix('dashboard'))
    # R18: «Добавить VPN-канал» is a fifth optional module vpnadd<N>.js (hook in ui/restore_hook.js)
    assert ui_src.count('__LAZY_VPNADD_MODULE__')==1
    ui_src=ui_src.replace('__LAZY_VPNADD_MODULE__','homensai-vpn.vpnadd'+UI_MODULE.removeprefix('dashboard'))
    # Lanes, mode 1 step 1 (09.11.2026): the read-only «Полосы» view is a sixth optional module lanes<N>.js (hook in ui/views.js)
    assert ui_src.count('__LAZY_LANES_MODULE__')==1
    ui_src=ui_src.replace('__LAZY_LANES_MODULE__','homensai-vpn.lanes'+UI_MODULE.removeprefix('dashboard'))
    # Server display standard (09.11.2026): the server lists and the channel server line are a seventh optional module srv<N>.js
    assert ui_src.count('__LAZY_SRV_MODULE__')==1
    ui_src=ui_src.replace('__LAZY_SRV_MODULE__','homensai-vpn.srv'+UI_MODULE.removeprefix('dashboard'))
    # own VPN module, stage Б part 4: «Полное управление VPN» is an eighth optional module ownvpn<N>.js (hook ui/restore_hook.js OVM)
    assert ui_src.count('__LAZY_OWNVPN_MODULE__')==1
    ui_src=ui_src.replace('__LAZY_OWNVPN_MODULE__','homensai-vpn.ownvpn'+UI_MODULE.removeprefix('dashboard'))
    # owner 25.11.2026: «Серверы и линии» is a ninth optional module ovservers<N>.js (hook ui/restore_hook.js OSM)
    assert ui_src.count('__LAZY_OVSERVERS_MODULE__')==1
    ui_src=ui_src.replace('__LAZY_OVSERVERS_MODULE__','homensai-vpn.ovservers'+UI_MODULE.removeprefix('dashboard'))
    marker='return view.extend({'
    ui_stmts=statements(ui_src+'\n'+marker,len(ui_src)+1)
    own={name for _s,_e,names in ui_stmts for name in names}
    legacy_stmts=statements(legacy_page,legacy_page.rindex(marker))
    legacy_names={name for _s,_e,names in legacy_stmts for name in names}
    used=referenced(ui_src,0,len(ui_src))
    clash=sorted(own&legacy_names&used)
    roots=sorted(((used&legacy_names)-own-set(BRIDGED))|set(EXTRA_ROOTS))
    logic,names=closure(legacy_page,roots,exclude=BRIDGED)
    shadowed=sorted(own&names)
    if shadowed:
        # A page name hiding a legacy name the logic needs would silently change behaviour inside the page.
        needed=sorted(set(shadowed)&used)
        if needed:raise ValueError('UI-NAME-SHADOWS-LOGIC: '+', '.join(needed))
    agent=(HERE/'files/usr/lib/homensai-vpn/agent.py').read_text(encoding='utf8')
    version=re.search(r"^VERSION = '([^']+)'",agent,re.M).group(1)
    style=re.search(r"HV_STYLE_VERSION='([^']+)'",(HERE/'attribution_panel.inc.js').read_text(encoding='utf8')).group(1)
    bridge=file_doc_out((UI/'bridge.js').read_text(encoding='utf8'))
    for key,value in (('__UI_AGENT__',version),('__HV_STYLE__',style),('__HV_STYLESHEET__',STYLESHEET),('__UI_PACKAGE__',package_version()),('__UI_MODULE__',UI_MODULE),
                      ('__OV_TITLES__',ov_titles()),('__XS_FOLDED__',str(xs_folded()))):
        assert bridge.count(key)==1,key;bridge=bridge.replace(key,value)
    assert bridge.count('/*@UI@*/')==1
    bridge=bridge.replace('/*@UI@*/',ui_src)
    head=("// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/\n'use strict';\n'require view';\n'require rpc';\n'require poll';\n"
          "'require ui';\n'require baseclass';\n'require request';\n"
          "/* Display logic extracted from the legacy pipeline (router/legacy_page_build.py) by router/ui_extract.py. */\n")
    source=head+logic+'\n/* The approved page (router/ui). */\n'+bridge
    source=squeeze_indent(re.sub(r'(?m)^[ \t]+$','',source))
    # alpha11 size bound: the shipped page carries code only (the comments stay in router/ui and the legacy pipeline);
    # the first line (attribution) stays.
    first,rest=source.split('\n',1)
    return first+'\n'+strip_comments(rest),{'roots':len(roots),'logic':len(logic.encode('utf8')),'clash':clash}


def package_version():
    """The FULL package version this page is built with (VERSION.json application.package_version, e.g. 2.1.0-alpha12-82): the header and the
    footer show it (owner 26.11 (6)); scripts/bump-version.py rebuilds the page after a new revision."""
    v=json.loads((HERE.parent/'VERSION.json').read_text(encoding='utf-8-sig'))['application']['package_version']
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+-[0-9A-Za-z.]+-[0-9]{1,4}',v):raise ValueError('UI-PACKAGE-VERSION')
    return v


def ov_titles():
    """{code: [numeric code, class, title RU, title EN]} of every own VPN code (from the generated ui/ownvpn_data.js): the main page shows
    every code with its numeric code and its decoding (owner 26.11 (4))."""
    text=(UI/'ownvpn_data.js').read_text(encoding='utf8')
    m=re.search(r'^var OV_CODES=(\{.*\});\s*$',text,re.M)
    rows=json.loads(m.group(1))
    return json.dumps({k:v[:4] for k,v in sorted(rows.items())},ensure_ascii=False,separators=(',',':'))


def xs_folded():
    """How many experimental settings are folded as not used (experiment_methods.json, a12-82 exp-collapse: shown != used, or rejected)."""
    d=json.loads((HERE/'files/usr/lib/homensai-vpn/experiment_methods.json').read_text(encoding='utf8'))['experimental_settings']
    return sum(1 for m in d['methods'] if m.get('shown')!='used' or m.get('status')=='rejected')


def experiment_module():
    """The Experiment page (alpha11): router/ui/experiment.js as an optional LuCI module (create(ctx) -> {mount}), with its section
    «Экспериментальные настройки» (router/ui/experimental.js) and that section's data: the key experimental_settings of the one
    catalogue router/files/usr/lib/homensai-vpn/experiment_methods.json (scripts/build-experiments.py validates it)."""
    import json
    src=(UI/'experiment.js').read_text(encoding='utf8')+'\n'+(UI/'experimental.js').read_text(encoding='utf8')
    data=json.loads((HERE/'files/usr/lib/homensai-vpn/experiment_methods.json').read_text(encoding='utf8'))['experimental_settings']
    return ("// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/\n'use strict';\n'require baseclass';\n"
            "return baseclass.extend({create:function(ctx){\nvar XS_DATA="+json.dumps(data,ensure_ascii=False,separators=(',',':'))+";\n"+
            squeeze_indent(src.replace('\r\n','\n'))+"\nreturn expCreate(ctx);\n}});\n")


def restore_module():
    """«Вернуть как было» (R6, alpha12): router/ui/restore.js as an optional LuCI module (create(ctx) -> {open}), loaded by the
    button in Settings -> System and diagnostics only (ui/restore_hook.js restoreOpen)."""
    # a12-18: the printable report (ui/report.js) lives here too, with incidentHTML of incident_panel.inc.js (one source)
    src=(file_doc_out((UI/'restore.js').read_text(encoding='utf8'))+'\n'+file_doc_out((UI/'report.js').read_text(encoding='utf8'))+'\n'+
         (HERE/'incident_panel.inc.js').read_text(encoding='utf8'))
    return ("// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/\n'use strict';\n'require baseclass';\n"
            "return baseclass.extend({create:function(ctx){\n"+squeeze_indent(src.replace('\r\n','\n'))+"\nreturn rstCreate(ctx);\n}});\n")


def vpnadd_module():
    """«Добавить VPN-канал» (R18, owner 08.11.2026): router/ui/vpnadd.js as an optional LuCI module (create(ctx) -> {open}),
    loaded by the button in Settings -> System and diagnostics only (ui/restore_hook.js vpnAddOpen)."""
    src=file_doc_out((UI/'vpnadd.js').read_text(encoding='utf8'))
    # one RU/EN text source for the recommendation block (router/vpn_reco.json): the page, the docs and the tests read the same file
    src=src.replace('__VPN_RECO__',json.dumps(json.loads((HERE/'vpn_reco.json').read_text(encoding='utf8')),ensure_ascii=False,separators=(',',':')))
    return ("// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/\n'use strict';\n'require baseclass';\n"
            "return baseclass.extend({create:function(ctx){\n"+squeeze_indent(src.replace('\r\n','\n'))+"\nreturn vadCreate(ctx);\n}});\n")


def places_source():
    """The server line (ui/srvline.js) with the country and city names of the one text source places.json (server display
    standard, 09.11.2026): SRV_PLACES={c:{iso:[en,ru]},y:{city:[iso,en,ru]}}; the aliases stay on the router."""
    import json
    data=json.loads((HERE/'files/usr/lib/homensai-vpn/places.json').read_text(encoding='utf8'))
    places={'c':data['countries'],'y':data['cities']}
    return ('var SRV_PLACES='+json.dumps(places,ensure_ascii=False,separators=(',',':'),sort_keys=True)+';\n'+
            file_doc_out((UI/'srvline.js').read_text(encoding='utf8')))


def servers_module():
    """Server lists and the channel server line (server display standard, docs/architecture/SERVER-DISPLAY-2026-11-09.ru.md):
    router/ui/servers.js + srvline.js + the names of places.json as an optional LuCI module (create(ctx) -> {servers, meta,
    line}), loaded by the main page on first use (ui/core.js srvMod). Read only."""
    src=places_source()+'\n'+file_doc_out((UI/'servers.js').read_text(encoding='utf8'))
    return ("// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/\n'use strict';\n'require baseclass';\n"
            "return baseclass.extend({create:function(ctx){\n"+squeeze_indent(src.replace('\r\n','\n'))+"\nreturn srvCreate(ctx);\n}});\n")


def lanes_module():
    """«Полосы» (lanes, mode 1 step 1, docs/architecture/LANES-GL-2026-11-09.ru.md): router/ui/lanes.js as an optional LuCI module
    (create(ctx) -> {open, html}), loaded by the button in «Пульт» -> Servers only (ui/views.js, action lanes). Read only. Servers
    are shown by the standard line (ui/srvline.js, the same source as srv<N>.js)."""
    src=places_source()+'\n'+file_doc_out((UI/'lanes.js').read_text(encoding='utf8'))+'\n'+file_doc_out((UI/'lanewiz.js').read_text(encoding='utf8'))
    return ("// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/\n'use strict';\n'require baseclass';\n"
            "return baseclass.extend({create:function(ctx){\n"+squeeze_indent(src.replace('\r\n','\n'))+"\nreturn lnCreate(ctx);\n}});\n")


def ownvpn_module():
    """«Полное управление VPN» (own VPN module, stage Б part 4, private/ownvpn/ARCHITECTURE §9 Ф4): router/ui/ownvpn.js with its
    generated data ownvpn_data.js (router/ownvpn/ui_build.py) as an optional LuCI module (create(ctx) -> {open, html, ...}),
    loaded by the button in Settings -> System and diagnostics only (ui/views.js action ownvpn). The mode is OFF by default;
    the checkbox is never ticked for the owner."""
    src=(UI/'ownvpn_data.js').read_text(encoding='utf8')+'\n'+file_doc_out((UI/'ownvpn.js').read_text(encoding='utf8'))
    return ("// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/\n'use strict';\n'require baseclass';\n"
            "return baseclass.extend({create:function(ctx){\n"+squeeze_indent(src.replace('\r\n','\n'))+"\nreturn ovCreate(ctx);\n}});\n")


def ovservers_module():
    """«Наш VPN → Серверы и линии» (owner 25.11.2026, private/ownvpn/ui-servers-mockup): router/ui/ovservers.js with the country names of
    places.json as an optional LuCI module (create(ctx) -> {open, ...}), loaded by the button in Settings next to «Режим VPN» only."""
    import json
    data=json.loads((HERE/'files/usr/lib/homensai-vpn/places.json').read_text(encoding='utf8'))
    src='var SRV_PLACES='+json.dumps({'c':data['countries']},ensure_ascii=False,separators=(',',':'),sort_keys=True)+';\n'+file_doc_out((UI/'ovservers.js').read_text(encoding='utf8'))
    return ("// HomenS.AI VPN · © 2026 Serhii Khomenko · https://homensai.com/\n'use strict';\n'require baseclass';\n"
            "return baseclass.extend({create:function(ctx){\n"+squeeze_indent(src.replace('\r\n','\n'))+"\nreturn svCreate(ctx);\n}});\n")


def main():
    out=legacy()
    source,info=page(out['legacy_page'])
    (VIEW/(UI_MODULE+'.js')).write_text(source,encoding='utf8',newline='\n')
    (VIEW/STYLESHEET).write_text(stylesheet(),encoding='utf8',newline='\n')
    LAZY.mkdir(parents=True,exist_ok=True)
    number=UI_MODULE.removeprefix('dashboard')
    (LAZY/('help'+number+'.js')).write_text(out['help'],encoding='utf8',newline='\n')
    (LAZY/('pick'+number+'.js')).write_text(out['pick'],encoding='utf8',newline='\n')
    (LAZY/('exp'+number+'.js')).write_text(experiment_module(),encoding='utf8',newline='\n')
    (LAZY/('restore'+number+'.js')).write_text(restore_module(),encoding='utf8',newline='\n')
    (LAZY/('vpnadd'+number+'.js')).write_text(vpnadd_module(),encoding='utf8',newline='\n')
    (LAZY/('lanes'+number+'.js')).write_text(lanes_module(),encoding='utf8',newline='\n')
    (LAZY/('srv'+number+'.js')).write_text(servers_module(),encoding='utf8',newline='\n')
    (LAZY/('ownvpn'+number+'.js')).write_text(ownvpn_module(),encoding='utf8',newline='\n')
    (LAZY/('ovservers'+number+'.js')).write_text(ovservers_module(),encoding='utf8',newline='\n')
    (HERE/'files/usr/lib/lua/luci/controller/homensai_vpn.lua').write_text(out['controller'],encoding='utf8',newline='\n')
    (HERE/'files/usr/share/luci/menu.d/luci-app-homensai-vpn.json').write_text(out['menu'],encoding='utf8',newline='\n')
    # The legacy page the logic is extracted from: a test reference only (never packaged). Legacy-logic tests read it
    # through router/tests/legacy_reference.js; the original UI itself is preserved by tag ui-original-2.1.0-alpha6.
    REFERENCE.mkdir(parents=True,exist_ok=True)
    (REFERENCE/'dashboard.js').write_text(out['legacy_page'],encoding='utf8',newline='\n')
    (REFERENCE/'ui.css').write_text(out['legacy_css'],encoding='utf8',newline='\n')
    print('Generated %s.js (%d bytes, %d logic roots, %d logic bytes) and %s' % (UI_MODULE,len(source.encode('utf8')),info['roots'],info['logic'],STYLESHEET))


if __name__=='__main__':
    main()
