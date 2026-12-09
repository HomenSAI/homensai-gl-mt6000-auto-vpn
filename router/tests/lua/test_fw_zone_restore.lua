-- a12-63 F2: fw_zone_restore.lua (Python twin: tests/test_fw_zone_restore.py). The pure cases are the shared file tests/fw_zone_restore_cases.json;
-- the passes run on a fake router.
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
local BASE=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'
pcall(require('canon').configure,{runtime=BASE})
local canon=require('canon')
local F=require('fw_zone_restore')
local count=0
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function ok(v,msg) if not v then error(msg or 'expected true',2) end end
local function test(name,fn)
  local good,err=pcall(fn)
  if not good then error('FAIL '..name..': '..tostring(err),0) end
  count=count+1
end
local function readfile(path) local f=io.open(path,'rb');if not f then return nil end;local t=f:read('*a');f:close();return t end
local CASES=canon.decode(readfile(here..'/../fw_zone_restore_cases.json')).cases
local FULL=CASES[1].text
local DIR=BASE..'/fwzone-lua-'..tostring(os.time())..'-'..tostring(math.random(100000,999999))
os.execute('mkdir -p '..DIR)
local logs={}
local env={run={clock=function() return 100 end,wall=function() return 1700000000 end}}
local function fresh()
  local n=tostring(math.random(100000,999999))
  F.STATE_PATH=DIR..'/state'..n..'.json';F.NOTICES_PATH=DIR..'/notices'..n..'.json'
  logs={}
end
-- log goes through takeover_journal/durable: collect via a package.loaded stub of durable.log when present
local real_durable=package.loaded['durable']
local stub_log=setmetatable({log=function(line) logs[#logs+1]=line end},{__index=real_durable})
package.loaded['durable']=stub_log

local function fake(text,allowed,apply_ok)
  local s={text=text,calls={},backups={},sig={1,#text},want={}}
  s.allowed=function() return allowed end
  s.pending=false
  s.pending_delta=function() return s.pending end
  s.firewall_sig=function() return {s.sig[1],s.sig[2]} end
  s.read_firewall=function() return s.text end
  s.backup=function(t) s.calls[#s.calls+1]='backup';s.backups[#s.backups+1]=t;return '/etc/homensai-vpn/firewall-before-zone-restore-1.bak' end
  s.apply=function(ops)
    s.calls[#s.calls+1]='apply'
    if apply_ok==false then s.calls[#s.calls+1]='revert';return false end
    s.ops=ops;return true
  end
  s.commit=function()
    s.calls[#s.calls+1]='commit'
    for t in pairs(F.decide(s.text,s.want).plans) do s.text=s.text..string.format("\nconfig zone '%s'\n\toption name '%s'\n",t,t) end
    s.sig={s.sig[1]+1,#s.text};return true
  end
  s.reload=function() s.calls[#s.calls+1]='reload';return true end
  return s
end
local function nreload(s) local n=0;for _,c in ipairs(s.calls) do if c=='reload' then n=n+1 end end;return n end
local function has_log(prefix,needle)
  for _,l in ipairs(logs) do if string.sub(l,1,#prefix)==prefix and (needle==nil or string.find(l,needle,1,true)) then return true end end
  return false
end

test('shared pure cases',function()
  for i,c in ipairs(CASES) do
    local tunnels={};for j,t in ipairs(c.tunnels) do tunnels[j]=t end
    local d=F.decide(c.text,tunnels)
    eq(canon.encode(canon.array(d.missing)),canon.encode(c.expect.missing),c.name..' missing')
    eq(canon.encode(canon.array(d.no_template)),canon.encode(c.expect.no_template),c.name..' no_template')
    local n=0;for t,v in pairs(d.plans) do
      n=n+1
      local want=c.expect.plans[t]
      ok(want~=nil,c.name..' plan '..t)
      eq(v[1],want.template,c.name..' template')
      eq(#v[2],#want.ops,c.name..' ops')
      for k,op in ipairs(v[2]) do
        eq(op[1],want.ops[k][1],c.name..' op '..k);eq(op[2],want.ops[k][2],c.name..' path '..k);eq(op[3],want.ops[k][3],c.name..' value '..k)
      end
    end
    local want_n=0;for _ in pairs(c.expect.plans) do want_n=want_n+1 end
    eq(n,want_n,c.name..' plans')
  end
end)
test('uci_missing is the detection for the status',function()
  eq(#F.uci_missing({'wgclient1','wgclient2'},fake(FULL,false)),1)
  eq(#F.uci_missing({'wgclient1'},fake(FULL,false)),0)
  local un=fake('',false);un.read_firewall=function() return nil end
  eq(#F.uci_missing({'wgclient2'},un),0,'unknown is not missing')
end)
test('forbidden: the code only',function()
  fresh()
  local s=fake(FULL,false);s.want={'wgclient2'}
  eq(F.tick(env,s,nil,{'wgclient1','wgclient2'}),'REPORTED')
  eq(#s.calls,0,'nothing written')
  ok(has_log('FW3-TUNNEL-ZONE-MISSING','wgclient2'),'logged')
  local items=canon.decode(readfile(F.NOTICES_PATH)).items
  eq(#items,1);eq(items[1].code,'FW3-TUNNEL-ZONE-MISSING');eq(items[1].interface,'wgclient2')
end)
test('allowed: zone recreated, backup first, one reload',function()
  fresh()
  local s=fake(FULL,true);s.want={'wgclient2'}
  eq(F.tick(env,s,function() return false end,{'wgclient1','wgclient2'}),'RESTORED')
  eq(table.concat(s.calls,','),'backup,apply,commit,reload')
  eq(s.backups[1],FULL)
  for _,op in ipairs(s.ops) do
    ok(string.find(op[2],'^firewall%.wgclient2') or string.find(op[2],'^firewall%.lan2wgclient2') or string.find(op[2],'^firewall%.guest2wgclient2'),'only the new zone: '..op[2])
  end
  ok(has_log('FW3-TUNNEL-ZONE-RESTORED','wgclient1'),'restored log names the template')
  local items=canon.decode(readfile(F.NOTICES_PATH)).items
  eq(items[1].code,'FW3-TUNNEL-ZONE-MISSING');eq(items[2].code,'FW3-TUNNEL-ZONE-RESTORED')
  env.run.clock=function() return 100+F.RECHECK_EVERY+1 end
  eq(F.tick(env,s,nil,{'wgclient1','wgclient2'}),'OK');eq(nreload(s),1)
  env.run.clock=function() return 100 end
end)
test('no template, busy, refused uci: nothing more is written',function()
  fresh()
  local s=fake(CASES[4].text,true);s.want={'wgclient2'}
  eq(F.tick(env,s,nil,{'wgclient2'}),'REPORTED');eq(#s.calls,0)
  fresh()
  s=fake(FULL,true);s.want={'wgclient2'}
  eq(F.tick(env,s,function() return true end,{'wgclient2'}),'BUSY');eq(#s.calls,0)
  fresh()
  s=fake(FULL,true,false);s.want={'wgclient2'}
  eq(F.tick(env,s,function() return false end,{'wgclient2'}),'FAILED')
  eq(table.concat(s.calls,','),'backup,apply,revert')
  env.run.clock=function() return 100+F.RECHECK_EVERY+1 end
  eq(F.tick(env,s,function() return false end,{'wgclient2'}),'LIMIT','one try per MIN_BETWEEN s')
  env.run.clock=function() return 100 end
end)
test('a foreign pending uci change is never published or reverted',function()
  fresh()
  local s=fake(FULL,true);s.want={'wgclient2'};s.pending=true
  eq(F.tick(env,s,function() return false end,{'wgclient2'}),'REPORTED');eq(#s.calls,0)
end)
test('the template network option is not copied',function()
  local text=string.gsub(FULL,"	list network 'wgclient1'","	option network 'wgclient1'")
  local ops=F.decide(text,{'wgclient2'}).plans.wgclient2[2]
  local n=0
  for _,op in ipairs(ops) do if op[2]=='firewall.wgclient2.network' then n=n+1;eq(op[1],'add_list') end end
  eq(n,1)
end)
test('a12-103: own VPN mode is quiet, then GL settles',function()
  fresh()
  local s=fake(FULL,true);s.want={'wgclient2'};s.mode={'restoring',1700000000-100}
  s.own_mode=function() return s.mode[1],s.mode[2] end
  eq(F.tick(env,s,function() return false end,{'wgclient2'}),'OWN')
  env.run.clock=function() return 105 end
  eq(F.tick(env,s,function() return false end,{'wgclient2'}),'SKIP')
  s.mode={'off',nil}
  env.run.clock=function() return 150 end
  eq(F.tick(env,s,function() return false end,{'wgclient2'}),'SETTLING')
  eq(#s.calls,0,'nothing written');eq(#logs,0,'nothing said');eq(readfile(F.NOTICES_PATH),nil)
  s.text=s.text.."\nconfig zone 'wgclient2'\n\toption name 'wgclient2'\n";s.sig={2,#s.text}
  env.run.clock=function() return 170 end
  eq(F.tick(env,s,function() return false end,{'wgclient2'}),'OK');eq(readfile(F.NOTICES_PATH),nil)
  env.run.clock=function() return 100 end
end)
test('a12-103: still missing after the settle is said',function()
  fresh()
  local s=fake(FULL,false);s.want={'wgclient2'};s.mode={'off',1700000000-30}
  s.own_mode=function() return s.mode[1],s.mode[2] end
  eq(F.tick(env,s,nil,{'wgclient2'}),'SETTLING')
  env.run.wall=function() return 1700000000+F.OWN_SETTLE end
  env.run.clock=function() return 100+F.OWN_RECHECK end
  eq(F.tick(env,s,nil,{'wgclient2'}),'REPORTED')
  local items=canon.decode(readfile(F.NOTICES_PATH)).items
  eq(#items,1);eq(items[1].code,'FW3-TUNNEL-ZONE-MISSING')
  fresh()
  s.mode={'unknown',nil}
  eq(F.tick(env,s,nil,{'wgclient2'}),'REPORTED','Nano fix103 X2: a damaged mode file never keeps it quiet')
  fresh()
  s.mode={'enabling',nil}
  eq(F.tick(env,s,nil,{'wgclient2'}),'OWN')
  env.run.wall=function() return 1700000000 end
  env.run.clock=function() return 100 end
end)
test('a12-103: own_mode of the router reads the truth table',function()
  local old=F.OWN_MODE_FILE
  F.OWN_MODE_FILE=DIR..'/mode'..tostring(math.random(100000,999999))..'.json'
  local m=F.system.own_mode();eq(m,'off')
  local f=io.open(F.OWN_MODE_FILE,'wb');f:write('{"mode":"restoring"}');f:close()
  m=F.system.own_mode();eq(m,'restoring')
  f=io.open(F.OWN_MODE_FILE,'wb');f:write('{');f:close()
  m=F.system.own_mode();eq(m,'unknown')
  os.remove(F.OWN_MODE_FILE)
  m=F.system.own_mode();eq(m,'off')
  F.OWN_MODE_FILE=old
end)
test('a12-106: quiet until GL clients of the copy are up',function()
  fresh()
  local s=fake(FULL,false);s.want={'wgclient2'};s.mode={'off',1700000000-100}
  s.own_mode=function() return s.mode[1],s.mode[2] end
  s.waiting=true;s.own_clients_waiting=function() return s.waiting end
  eq(F.tick(env,s,nil,{'wgclient2'}),'SETTLING')
  env.run.wall=function() return 1700000000+F.OWN_SETTLE_MAX-100-1 end
  env.run.clock=function() return 100+F.OWN_RECHECK end
  eq(F.tick(env,s,nil,{'wgclient2'}),'SETTLING');eq(readfile(F.NOTICES_PATH),nil)
  env.run.wall=function() return 1700000000+F.OWN_SETTLE_MAX-100 end
  env.run.clock=function() return 100+2*F.OWN_RECHECK end
  eq(F.tick(env,s,nil,{'wgclient2'}),'REPORTED')
  fresh()
  env.run.wall=function() return 1700000000 end
  env.run.clock=function() return 100 end
  s.waiting=false
  eq(F.tick(env,s,nil,{'wgclient2'}),'REPORTED')
  eq(F.OWN_SETTLE_MAX,300)
end)
test('a12-106: clients of the copy on the router',function()
  local old={F.OWN_COPY,F.OWN_WATCH,F.SYS_NET}
  local d=DIR..'/own'..tostring(math.random(100000,999999))
  os.execute('mkdir -p '..d..'/net/wgclient2 '..d..'/net/ovpnclient3')
  F.OWN_COPY=d..'/gl-backup.prev.json';F.OWN_WATCH=d..'/gl-lan-watch.json';F.SYS_NET=d..'/net'
  local function put(p,t) local f=io.open(p,'wb');f:write(t);f:close() end
  local c=F.copy_clients({up={'wgclient2','bad'},lan={'ovpnclient3','wgclient2'}})
  eq(#c,2);eq(c[1],'ovpnclient3');eq(c[2],'wgclient2')
  eq(F.system.own_clients_waiting(),true)
  put(F.OWN_COPY,'{"up":["wgclient2"],"lan":["ovpnclient3"]}')
  eq(F.system.own_clients_waiting(),true)
  put(d..'/net/wgclient2/flags','0x1091\n');put(d..'/net/ovpnclient3/flags','0x1090\n')
  eq(F.system.own_clients_waiting(),true)
  put(d..'/net/ovpnclient3/flags','0x1091\n')
  eq(F.system.own_clients_waiting(),false)
  put(F.OWN_WATCH,'{}')
  eq(F.system.own_clients_waiting(),true)
  os.remove(F.OWN_WATCH)
  put(F.OWN_COPY,'{"up":[],"lan":[]}')
  eq(F.system.own_clients_waiting(),false)
  F.OWN_COPY,F.OWN_WATCH,F.SYS_NET=old[1],old[2],old[3]
end)
print('test_fw_zone_restore.lua: '..count..' tests OK')
