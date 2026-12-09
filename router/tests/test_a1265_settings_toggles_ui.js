// a12-65 (owner 21.11.2026): the settings page carries the two switches of fix C next to lane_server_repair:
// lanes_rebind (default ON) and net_freeze_reboot (default OFF, with the 70 s reboot warning), saved at once by setup_response.
const fs=require('fs'),assert=require('assert');
const menu=JSON.parse(fs.readFileSync('router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json','utf8'));
const page=menu['admin/services/homensai-vpn'].action.path.split('/').pop();
const built=fs.readFileSync('router/files/www/luci-static/resources/view/homensai-vpn/'+page+'.js','utf8');
for(const [name,src] of [['source ui/settings.js',fs.readFileSync('router/ui/settings.js','utf8')],['built page '+page,built]]){
  assert(/lrebind:s\.lanes_rebind!==false/.test(src),name+': lanes_rebind defaults to ON (absent = on)');
  assert(/nfreeze:s\.net_freeze_reboot===true/.test(src),name+': net_freeze_reboot defaults to OFF (only true is on)');
  assert(/lrebind:'lanes_rebind',nfreeze:'net_freeze_reboot'/.test(src),name+': the switches write the option names');
  assert(/fTog\('lrebind'/.test(src)&&/fTog\('nfreeze'/.test(src),name+': both switches are on the page');
  assert(src.includes('Перепривязывать полосу при смене номера правила GL')&&src.includes('Перезагрузка при зависании роутера'),name+': RU labels');
  assert(src.includes('Re-bind a lane when GL renumbers its rule')&&src.includes('Reboot when the router freezes'),name+': EN labels');
  assert(/about 70 s after a kernel freeze/.test(src)&&/примерно через 70 с после зависания ядра/.test(src),name+': the reboot warning in both languages');
  assert(/'fwzone','lsrep','lrebind','nfreeze'\]/.test(src),name+': both belong to the Channels section');
}
// a12-108: saved at once on the settings page (saveOrWiz -> saveImmediate); inside the GL wizard only by its final save
assert(/k==='lrebind'\|\|k==='nfreeze'\)\{d\[k\]=v;if\(e\.type==='change'\)saveOrWiz/.test(built),'a change is saved at once');
assert(/function saveOrWiz\(k,v\)\{if\(HV\.wiz\)\{HV\.wizPend=HV\.wizPend\|\|\{\};HV\.wizPend\[k\]=v;return Promise\.resolve\(true\);\}return saveImmediate\(k,v\);\}/.test(built),'the wizard keeps them for its final save');
// the write path accepts exactly these keys
const py=fs.readFileSync('router/files/usr/lib/homensai-vpn/setup_config.py','utf8'),lua=fs.readFileSync('router/files/usr/lib/homensai-vpn/lua/setup.lua','utf8');
for(const k of ['lanes_rebind','net_freeze_reboot']){assert(py.includes("'"+k+"'")&&lua.includes("'"+k+"'")&&lua.includes(k+'=true'),'write path knows '+k);}
console.log('PASS: settings switches lanes_rebind (default on) and net_freeze_reboot (default off, 70 s warning)');
