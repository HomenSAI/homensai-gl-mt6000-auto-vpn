// a12-107 (owner 29.11 11:29 «проверь все страницы — таблицы особенно на ширину»): the stops table of «Настройки › Остановки» never
// sticks out of its card. Before: the rule column was nowrap and «По умолчанию» / «Код» had min-widths of 340 / 260 px, so at 1920 px
// the page was 4127 px wide and the «Код» column was cut by the window. Checked here on the sources AND the shipped stylesheet / module:
//   - fixed table layout at 100 % of the card, every cell wraps, codes / keys may break, no forced nowrap or min-width on its columns
//   - below 900 px every rule is a stacked card with the column name before each value (data-l), never a sideways scroll
//   - every column and text stays (5 headers, 5 cells with their labels); an object default (lane_return) is shown, never «[object Object]»
//   - the page-level guard: no table of the page is display:block + nowrap without its own scroll container (the transitions / module
//     tables keep their cards or their own scroll box)
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert'),vm=require('vm');
const ROOT=path.resolve(__dirname,'../..');
const UI=f=>fs.readFileSync(path.join(ROOT,'router/ui',f),'utf8').replace(/\r\n/g,'\n');  // a12-107: a CRLF checkout (core.autocrlf on Windows) must not break the regexes
const BUILD=fs.readFileSync(path.join(ROOT,'router/build_sidebar_ui.py'),'utf8');
const MODULE=BUILD.match(/UI_MODULE='(dashboard\d+)'/)[1],SHEET=BUILD.match(/STYLESHEET='(ui\d+\.css)'/)[1];
const VIEW=path.join(ROOT,'router/files/www/luci-static/resources/view/homensai-vpn');
const SHIPPED_CSS=fs.readFileSync(path.join(VIEW,SHEET),'utf8'),SHIPPED_JS=fs.readFileSync(path.join(VIEW,MODULE+'.js'),'utf8');
const strip=c=>c.replace(/\/\*[^]*?\*\//g,'');

for(const [where,raw] of [['router/ui/shell.css',UI('shell.css')],['shipped '+SHEET,SHIPPED_CSS]]){
  const css=strip(raw);
  assert(/\.stoptab\{[^}]*table-layout:fixed[^}]*width:100%[^}]*max-width:100%/.test(css),where+': the stops table is fixed-layout at 100 % of its card');
  assert(/\.stoptab th,\.hvx \.stoptab td\{[^}]*white-space:normal[^}]*overflow-wrap:anywhere/.test(css),where+': every stops cell wraps');
  assert(/\.stoptab th:nth-child\(4\)\{width:118px\}/.test(css),where+': the «Вкл» column keeps room for the switch');
  assert(/\.stoptab th:nth-child\(5\)\{width:24%\}/.test(css)&&/\.stoptab th:nth-child\(2\)\{width:15%\}/.test(css),where+': the default and code columns have a share, not a min-width');
  assert(/\.stoptab td\.mono[^{]*\{[^}]*word-break:break-word/.test(css),where+': a code / key may break');
  assert(!/\.stoptab td:first-child\{white-space:nowrap\}/.test(css),where+': the long rule text is never forced into one line');
  assert(!/\.stoptab td:nth-child\(2\)\{min-width:340px\}/.test(css)&&!/\.stoptab td:last-child\{min-width:260px\}/.test(css),where+': no min-width pushes the table out of its card');
  // narrow: stacked rows with the column names
  const narrow=css.split('@media (max-width:899px)').slice(1).join('');
  assert(/\.shtab\.stoptab\{display:block;overflow:visible/.test(narrow),where+': below 900 px the stops table is not a sideways scroll');
  assert(/\.stoptab thead\{position:absolute/.test(narrow)&&/\.stoptab tbody,\.hvx \.stoptab tr,\.hvx \.stoptab td\{display:block/.test(narrow),where+': below 900 px every rule is a stacked card');
  assert(/\.stoptab td\[data-l\]:not\(:first-child\)::before\{content:attr\(data-l\)/.test(narrow),where+': below 900 px each value is labelled by its column');
  // the other tables of the page keep their guards (wrap / own scroll / cards)
  assert(/\.shtab td\{[^}]*overflow-wrap:anywhere/.test(css),where+': the page tables wrap long words');
  assert(/\.shtab\.shcards td::before\{content:attr\(data-l\)/.test(css),where+': the transitions table is stacked on a phone');
  assert(/\.ov-ovpn\{display:block;overflow-x:auto\}/.test(css),where+': the OpenVPN table of the module window scrolls inside itself on a phone');
  // no silent cut: chips and folded-section summaries wrap; the module window tables scroll in their own box with a visible edge shadow
  assert(/\.hvx \.chip\{max-width:100%;white-space:normal;overflow-wrap:anywhere\}/.test(css),where+': a chip wraps inside its card');
  assert(/details\.sec>summary \.t span\{white-space:normal;overflow:visible;text-overflow:clip/.test(css),where+': a folded-section summary is never cut by «…»');
  assert(/\.devline\{white-space:normal;overflow:visible;text-overflow:clip/.test(css),where+': a developer line is never cut by «…»');
  assert(/\.modal table\.table\{display:block;max-width:100%;overflow-x:auto\}/.test(narrow),where+': below 900 px a module-window table scrolls inside itself');
  assert(/\.hvx \.scrollx\{background:linear-gradient[^}]*local[^}]*radial-gradient[^}]*scroll/.test(css),where+': an own scroll box shows a shadow where more content is');
  assert(/@media \(max-width:899px\)\{\.hvx \.modal table\.table\{background:linear-gradient[^}]*local/.test(css),where+': a window table gets the shadow only below 900 px, where it scrolls');
  assert(!/\.modal table\.table\{background/.test(css.replace(/@media \(max-width:899px\)\{\.hvx \.modal table\.table\{background/g,'')),where+': on a desktop the window table has no painted background over its cells');
}

// every column and text stays: 5 headers, 5 labelled cells, in the source and the shipped module
for(const [where,js] of [['router/ui/shell.js',UI('shell.js')],['shipped '+MODULE+'.js',SHIPPED_JS]]){
  for(const [ru,en] of [['Правило: что делает','Rule: what it does'],['По умолчанию','Default'],['Сейчас','Now'],['Вкл','On'],['Код','Code']]){
    assert(js.includes("<th>'+t('"+ru+"','"+en+"')+'</th>"),where+': the header «'+ru+'» stays');
    assert(js.includes("data-l=\"'+esc(t('"+ru+"','"+en+"'))+'\""),where+': the cell «'+ru+'» carries its label for the stacked view');
  }
  assert(js.includes('<table class="shtab stoptab">'),where+': the stops table keeps its classes');
}

// an object default (lane_return {stable,normal,fast}) is shown as its values, never «[object Object]»
{
  const src=UI('shell.js');
  const fn=name=>src.match(new RegExp('function '+name+'\\([^)]*\\)\\{.*?\\n'))[0];
  const box={t:(ru)=>ru};vm.createContext(box);vm.runInContext(fn('stopUnit')+fn('stopVal')+';this.v=stopVal;',box);
  assert.equal(box.v({stable:900,normal:300,fast:120},'time','s'),'stable 900 · normal 300 · fast 120 с');
  assert.equal(box.v([30,60],'time','s'),'30 · 60 с');assert.equal(box.v(10,'handshake'),'10 с');assert.equal(box.v(null),'—');assert.equal(box.v(true),'да');
  const STOPS=UI('stops_data.js');const sb={};vm.createContext(sb);vm.runInContext(STOPS+';this.R=OV_STOPS;',sb);
  for(const r of sb.R)assert(!/\[object Object\]/.test(box.v(r[3],r[2],r[10])),'stop '+r[0]+': its default is readable');
}
console.log('test_a12107_table_width_ui: OK');
