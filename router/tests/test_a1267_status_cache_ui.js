// a12-67 (private/fix-a1266/STATUS-CACHE.ru.md): the rpcd plugin answers 'status' from the monitor's cached snapshot and
// appends server_time (now), served_from, served_age, served_code. The page measures freshness against server_time, so an
// old snapshot is NOT fresh, and the cause names STATUS-SNAPSHOT-OLD with its age; a fresh snapshot behaves as before.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const c={bi:(en)=>en,locale:'en'};vm.createContext(c);
vm.runInContext(fs.readFileSync('router/ui_logic.inc.js','utf8'),c);
const now=1000;
const fresh={time:now-5,version:'v',native_failover:{state:'OBSERVING',time:now-5},server_time:now,served_from:'snapshot',served_age:0,served_code:null};
assert.ok(c.observationFresh(fresh,fresh.server_time),'a fresh snapshot is fresh');
assert.equal(c.dataCause(fresh,now).code,'VENDOR-OBSERVATION-PENDING','a fresh snapshot keeps the old causes');
// the monitor stopped refreshing: the snapshot holds the pass of 400 s ago, the plugin says how old it is
const old={time:now-400,version:'v',native_failover:{state:'OBSERVING',time:now-400},server_time:now,served_from:'snapshot',served_age:400,served_code:'STATUS-SNAPSHOT-OLD'};
assert.ok(!c.observationFresh(old,old.server_time),'an old snapshot never looks fresh: server_time is the reading time');
const cause=c.dataCause(old,now);
assert.equal(cause.code,'STATUS-SNAPSHOT-OLD');assert.ok(/400 s/.test(cause.text),cause.text);
// old monitor data without the snapshot code keeps MONITOR-DATA-STALE; a lost answer keeps STATUS-REQUEST-FAILED
assert.equal(c.dataCause({...old,served_code:null},now).code,'MONITOR-DATA-STALE');
assert.equal(c.dataCause({rpc_error:true},now).code,'STATUS-REQUEST-FAILED');
// the busy answer (no snapshot yet, the last published pass) is an ordinary status object for the page
const busy={time:now-2,version:'v',server_time:now,served_from:'status.json',served_age:null,served_code:'STATUS-SNAPSHOT-BUSY'};
assert.ok(c.observationFresh(busy,busy.server_time));
// built page and code tables carry the new logic and both codes (RU/EN)
const menu=JSON.parse(fs.readFileSync('router/files/usr/share/luci/menu.d/luci-app-homensai-vpn.json','utf8'));
const page=menu['admin/services/homensai-vpn'].action.path.split('/').pop();
const built=fs.readFileSync('router/files/www/luci-static/resources/view/homensai-vpn/'+page+'.js','utf8');
assert.ok(built.includes("status.served_code==='STATUS-SNAPSHOT-OLD'"),'built page '+page+' has the cause');
const rows=fs.readFileSync('router/error_rows_extra.inc.js','utf8');
for(const code of ['STATUS-SNAPSHOT-OLD','STATUS-SNAPSHOT-BUSY']){
  assert.ok(rows.includes("['"+code+"','service'"),code+' row');
  assert.ok(fs.readFileSync('router/files/www/luci-static/resources/homensai-vpn/errdb.txt','utf8').includes(code),code+' in errdb');
}
console.log('PASS: cached status answer on the page (fresh/old/busy, STATUS-SNAPSHOT-OLD cause, codes)');
