// a12-66 (private/fix-a1266/SWITCH-FIX.ru.md): the settings page carries «Быстрый переход без ожидания GL» (switch_nowait, default ON)
// next to «Быстрое переключение» (fast_switch), disabled off the MT3000 or with fast_switch off, saved at once by setup_response.
const fs=require('fs'),assert=require('assert');
const menu=JSON.parse(fs.readFileSync('router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json','utf8'));
const page=menu['admin/services/homensai-vpn'].action.path.split('/').pop();
const built=fs.readFileSync('router/files/www/luci-static/resources/view/homensai-vpn/'+page+'.js','utf8');
for(const [name,src] of [['source ui/settings.js',fs.readFileSync('router/ui/settings.js','utf8')],['built page '+page,built]]){
  assert(/nowait:s\.switch_nowait!==false/.test(src),name+': switch_nowait defaults to ON (absent = on)');
  assert(/fast:'fast_switch',nowait:'switch_nowait'/.test(src),name+': the switch writes the option name');
  assert(/fTog\('nowait'/.test(src)&&/!mt3000\|\|!d\.fast\)/.test(src),name+': on the page, disabled off the MT3000 or without fast_switch');
  assert(src.includes('Быстрый переход без ожидания GL')&&src.includes('Fast switch without waiting for GL'),name+': RU/EN labels');
}
assert(/k==='fast'\|\|k==='nowait'\|\|k==='bootMode'/.test(built),'a change is saved at once');
const py=fs.readFileSync('router/files/usr/lib/homensai-vpn/setup_config.py','utf8'),lua=fs.readFileSync('router/files/usr/lib/homensai-vpn/lua/setup.lua','utf8');
assert(py.includes("'switch_nowait'")&&lua.includes("'switch_nowait'")&&lua.includes('switch_nowait=true'),'write path knows switch_nowait');
console.log('PASS: settings switch switch_nowait (default on, needs fast_switch, MT3000)');
