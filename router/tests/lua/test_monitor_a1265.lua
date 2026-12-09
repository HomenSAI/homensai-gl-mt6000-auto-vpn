-- a12-65 F1 / F7: the monitor parts Monitor:lane_identity_pass (uci through the private delta, settings updated, flash only on change,
-- a failed step reverts and stays NOT-FOUND) and Monitor:net_freeze_step (default off touches nothing). Python twin: test_lane_identity.Agent.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local monitor=require('monitor')
local L=require('lane_identity')
local NULL=canon.null
local function read_file(p) local f=assert(io.open(p,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../lane_identity_cases.json'))
local MEM='{"schema":1,"lanes":{"7749":{"signature":"a1b2c3d4","vias":"ovpnclient2,wgclient1","kind":"targets"}},"remapped":[]}'

local function view() for _,c in ipairs(CASES.resolve) do if c.name:find('^remembered signature') then return canon.decode(canon.encode(c.view)) end end end
local stored={lanes_auto='7749',lanes_character='7749:stable'}
local function fake(rc)
  local files,calls,logs={},{},{}
  files['/etc/hv/'..L.FILE]=MEM
  local runner={wall=function() return CASES.now end,read_file=function(p) return files[p] end,
    write_atomic=function(p,text) files[p]=text;return true end,log=function(line) logs[#logs+1]=line end,
    exec=function(argv)
      if argv[1]=='uci' and argv[5]=='get' then local k=argv[6]:match('([^.]+)$');return stored[k] and 0 or 1,(stored[k] or '')..'\n' end
      calls[#calls+1]=argv;if argv[1]=='uci' and argv[5]~='revert' then return rc,'' end;return 0,'' end}
  local m=setmetatable({runner=runner,persist='/etc/hv',runtime='/run/hv'},{__index=monitor.Monitor})
  return m,files,calls,logs
end
local function settings()
  return canon.decode('{"lanes":true,"lanes_auto":"7749","lanes_character":"7749:stable","lanes_config":[{"lane_id":7749,"purpose":"Украина"}]}')
end

t.test('identity pass: the remap is written through the private delta and the pass settings follow',function()
  local m,files,calls,logs=fake(0)
  local s=settings();local v=view()
  local found=m:lane_identity_pass(v,s)
  local ops={};for _,a in ipairs(calls) do if a[1]=='uci' then ops[#ops+1]=a[5];t.eq(a[4],'/run/hv/lane-rebind','private delta') end end
  t.eq(table.concat(ops,','),'set,set,rename,commit')
  t.eq(s.lanes_auto,'676');t.eq(s.lanes_character,'676:stable');t.eq(s.lanes_config[1].lane_id,676)
  t.eq(#found,1);t.eq(found[1].code,'LANE-AUTO-REMAPPED')
  t.eq(canon.encode(v.identity),'{"deferred":[],"missing":[],"rebind":true,"remaps":[{"from":"7749","to":"676"}]}')
  local kept=canon.decode(files['/etc/hv/'..L.FILE]);t.truthy(kept.lanes['676'],'remembered under the new id')
  t.truthy(logs[1]:find('^LANE%-AUTO%-REMAPPED: lane 7749 %-> 676'))
  local before=files['/etc/hv/'..L.FILE];files['/etc/hv/'..L.FILE]=nil
  m:lane_identity_pass(view(),s);t.eq(files['/etc/hv/'..L.FILE],nil,'nothing changed: no flash write')
  t.truthy(before)
end)

t.test('identity pass: a failed uci step reverts the private delta and the lane stays NOT-FOUND',function()
  local m,files,calls=fake(1)
  local s=settings();local v=view()
  local found=m:lane_identity_pass(v,s)
  t.eq(calls[#calls][5],'revert');t.eq(s.lanes_auto,'7749')
  t.eq(found[1].code,'LANE-AUTO-NOT-FOUND');t.eq(v.identity.missing[1],'7749')
end)

t.test('identity pass: Nano X1 - a busy control lock defers the remap (no uci, no NOT-FOUND), the next pass writes it',function()
  local m,files,calls=fake(0)
  local held=true
  m.runner.try_lock=function(dir,fn) t.eq(dir,'/run/hv');if held then return false end;return true,fn() end
  local s=settings();local v=view()
  local found=m:lane_identity_pass(v,s)
  t.eq(#calls,0,'no command while the lock is busy');t.eq(#found,0);t.eq(s.lanes_auto,'7749')
  t.eq(canon.encode(v.identity.deferred),'["7749"]');t.eq(#v.identity.missing,0)
  held=false
  found=m:lane_identity_pass(view(),s)
  t.eq(s.lanes_auto,'676');t.eq(found[1].code,'LANE-AUTO-REMAPPED')
end)

t.test('identity pass: Nano round 2 X1 - an owner save meanwhile defers the remap, nothing written',function()
  local m,files,calls=fake(0)
  stored={lanes_auto='8065',lanes_character='8065:fast'}
  local s=settings();local v=view()
  local found=m:lane_identity_pass(v,s)
  stored={lanes_auto='7749',lanes_character='7749:stable'}
  local uci=0;for _,a in ipairs(calls) do if a[1]=='uci' then uci=uci+1 end end
  t.eq(uci,0);t.eq(#found,0);t.eq(s.lanes_auto,'7749');t.eq(canon.encode(v.identity.deferred),'["7749"]')
end)

t.test('net_freeze: default off reads and writes nothing',function()
  local m=fake(0)
  t.eq(m:net_freeze_step({}),nil);t.eq(m:net_freeze_step({net_freeze_reboot=false}),nil)
end)

t.test('a12-66 (Nano -65 p4 X1): originals not kept -> no /proc write, status not cached; next pass arms; off restores',function()
  local nf=require('net_freeze')
  local saved_files=nf.FILES
  local files={};for _,k in ipairs(nf.KEYS) do files[k]=os.tmpname() end
  local function put(k,v) local f=assert(io.open(files[k],'wb'));f:write(v..'\n');f:close() end
  local function get(k) return (read_file(files[k]):gsub('%s+$','')) end
  put('panic','0');put('timeout','120');put('reboot','0')
  local ok,err=pcall(function()
    nf.FILES=files
    local m,store=fake(0)
    local fail=true
    m.runner.write_ram=function(p,text) if fail then error('ro',0) end;store[p]=text;return true end
    local s=m:net_freeze_step({net_freeze_reboot=true})
    t.eq(s.write_failed,true);t.eq({get('panic'),get('timeout'),get('reboot')},{'0','120','0'});t.eq(m.net_freeze_status,nil)
    fail=false
    s=m:net_freeze_step({net_freeze_reboot=true})
    t.eq(s.write_failed,nil);t.eq(get('panic'),nf.PANIC)
    t.truthy(store['/run/hv/'..monitor.NET_FREEZE_SAVED]~=nil,'originals kept')
    t.eq(m:net_freeze_step({net_freeze_reboot=false}),nil)
    t.eq({get('panic'),get('timeout'),get('reboot')},{'0','120','0'},'off: originals back')
  end)
  nf.FILES=saved_files
  for _,p in pairs(files) do os.remove(p) end
  if not ok then error(err,0) end
end)
t.run()
