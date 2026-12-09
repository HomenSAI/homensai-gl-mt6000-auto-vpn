-- a12-71 (owner 23.11.2026: first ALL servers of the protocol, then the other protocol): the shared cases of server_pick.first_next,
-- server_health.fresh_fail and server_pick.warm_job. Python twin: tests/test_server_walk_cases.py over the same server_walk_cases.json.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local S=require('server_pick')
local H=require('server_health')
local NULL=canon.null
local TID=5841

local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local CASES=canon.decode(read_file(t.here..'/../server_walk_cases.json'))
local function plain(v) if v==nil or v==NULL then return nil end;return canon.is_float(v) and canon.number(v) or v end

local function health_text(ops)
  local st=H.load(nil)
  for _,o in ipairs(ops) do
    if o.op=='fail' then st=H.fail(st,TID,'wireguard',o.profile,'WG-SERVER-SILENT',o.t)
    else st=H.ok(st,TID,'wireguard',o.profile,o.t) end
  end
  return H.encode(st)
end
local function make_io(case,files,ops)
  files['/run/ntp-synced']='1'
  files['/etc/vpn_profiles.d/profile5841']=CASES.profiles
  if #ops>0 then files['/etc/hv/server-health.json']=health_text(ops) end
  local probes,rc={},{}
  if case.fail_peers~=nil then for _,p in ipairs(case.fail_peers) do rc[p]=1 end end
  local wan=(case.wan==nil or case.wan==true)
  local io_={runtime='/run',persist='/etc/hv',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end,
    wan=function() if wan then return 'eth1' end;return nil end,
    exec=function(argv)
      if argv[1]=='uci' then
        if argv[5]=='route_policy' then return 0,CASES.uci_route_policy end
        if argv[5]=='wireguard' then return 0,CASES.uci_wireguard end
        return 0,''
      end
      if argv[4]=='wg_probe' then probes[#probes+1]=argv[5]..':'..argv[#argv];return rc[argv[5]] or 0,'' end
      return 1,''
    end}
  return io_,probes
end

t.test('first_next: the next candidate of the failed carrying channel (shared cases)',function()
  for _,c in ipairs(CASES.first_next) do
    local files={['/run/'..S.RESULT]=canon.encode(c.published)}
    if c.state~=NULL then files['/run/'..S.STATE]=canon.encode(c.state) end
    local io_=make_io(c,files,c.ops)
    local got=S.first_next(io_,c.interface,canon.number(c.now),canon.number(c.fresh),plain(c.order) or 'fastest')
    local e=c.expect
    t.eq(got.known,e.known,c.name);t.eq(got.refusal,plain(e.refusal),c.name);t.eq(got.candidates,e.candidates,c.name)
    t.eq(got.hand and got.hand.to or nil,plain(e.to),c.name)
    if got.hand then t.eq(got.hand.tunnel_id,TID,c.name);t.eq(got.hand.interface,c.interface,c.name);t.eq(got.hand.from,'10004_2002',c.name) end
  end
end)

t.test('walk (a12-71, owner 23.11.2026): six and more servers in a row, no LIMIT / EXHAUSTED; the end = no candidate left (shared cases)',function()
  for _,c in ipairs(CASES.walk) do
    local files={['/run/'..S.RESULT]=canon.encode(c.published),['/run/'..S.STATE]=canon.encode(c.state==NULL and canon.object() or c.state)}
    local io_=make_io(c,files,{})
    local seq,got={},nil
    for _=1,30 do
      got=S.first_next(io_,c.interface,canon.number(c.now),300)
      t.eq(got.refusal,nil,c.name)
      if got.hand==nil then break end
      seq[#seq+1]=got.hand.to;S.reject(io_,TID,got.hand.to,canon.number(c.now),false)
    end
    t.truthy(#seq>=6,c.name);t.eq(table.concat(seq,','),table.concat(c.expect.sequence,','),c.name)
    t.truthy(got.known and got.candidates==0,c.name)
    local st=canon.decode(files['/run/'..S.STATE])
    t.eq(st.exhausted==nil and NULL or canon.encode(st.exhausted),c.expect.exhausted==NULL and NULL or canon.encode(c.expect.exhausted),c.name)
    local free={};if st.nocount~=nil then for k in pairs(st.nocount) do free[#free+1]=k end end;table.sort(free)
    t.eq(table.concat(free,','),table.concat(c.expect.nocount,','),c.name)
  end
end)

t.test('reject count: the better-server change keeps its stop, a failed server never exhausts (shared cases)',function()
  for _,c in ipairs(CASES.reject_count) do
    local files={}
    local io_={runtime='/run',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end}
    local got={}
    for _,x in ipairs(c.steps) do got[#got+1]=tostring(S.reject(io_,c.tunnel,x.profile,canon.number(c.now),x.count)) end
    local want={};for _,v in ipairs(c.expect.newly) do want[#want+1]=tostring(v) end
    t.eq(table.concat(got,','),table.concat(want,','),c.name)
    local st=canon.decode(files['/run/'..S.STATE])
    t.eq(canon.number(st.exhausted['5841']),canon.number(c.expect.exhausted['5841']),c.name)
  end
end)

t.test('failed_server (a12-71): the last round says the current server is not known alive (shared cases)',function()
  for _,c in ipairs(CASES.failed_server) do
    local files={['/run/'..S.RESULT]=canon.encode(c.published)}
    t.eq(S.failed_server({runtime='/run',read=function(p) return files[p] end},c.interface,canon.number(c.now)),c.expect,c.name)
  end
  t.eq(S.failed_server({runtime='/run',read=function() return nil end},'wgclient1',100),false)
  t.eq(S.FAILED_ROUND_SLACK,120)
end)

t.test('warm_note (a12-71, Nano M3): the health file is written only under the supervisor lock',function()
  for _,obtained in ipairs({true,false}) do
    local files={};local io_=make_io({},files,{});local entered=0
    io_.lock=function(fn) if not obtained then error('CONTROL-LOCK-TIMEOUT',0) end;entered=entered+1;return fn() end
    S.warm_note(io_,{tunnel_id=TID,protocol='wireguard',interface='wgclient1'},'10004_2000','ok',100)
    t.eq(entered,obtained and 1 or 0)
    t.eq(H.read(io_).servers[TID..':10004_2000']~=nil,obtained)
  end
end)

t.test('fresh_fail: the failure younger than the window without a success after it (shared cases)',function()
  for _,c in ipairs(CASES.fresh_fail) do
    local io_=make_io(c,{},c.ops)
    t.eq(H.fresh_fail(io_,TID,'10004_2000',canon.number(c.at),canon.number(c.fresh)),c.expect,c.name)
  end
end)

t.test('warm_job: the background check of the candidates (shared cases)',function()
  for _,c in ipairs(CASES.warm_job) do
    local files={}
    files['/run/'..S.RESULT]='{"time":'..c.published_time..',"tunnels":[{"tunnel_id":5841,"protocol":"wireguard","interface":"wgclient1","current":"10004_2002","candidates":['
      ..'{"profile":"10004_2002","alive":true,"latency_ms":10},{"profile":"10004_2000","alive":true,"latency_ms":20},{"profile":"10004_2003","alive":true,"latency_ms":30},{"profile":"10004_2004","alive":true,"latency_ms":40}]}],'
      ..'"accounts":[{"account":"wireguard:10004","used":'..c.accounts.used..',"limit":'..c.accounts.limit..'}]}'
    local io_,probes=make_io(c,files,c.ops)
    local out=S.job(io_,c.request,canon.number(c.now))
    local e=c.expect
    t.eq(plain(out.skip),plain(e.skip),c.name)
    t.eq(table.concat(probes,','),table.concat(e.probes,','),c.name)
    local servers=H.read(io_).servers
    for profile,at in pairs(e.recorded) do t.eq(servers[TID..':'..profile].last_ok,canon.number(at),c.name) end
    for _,profile in ipairs(e.absent) do t.eq(servers[TID..':'..profile],nil,c.name) end
    for _,profile in ipairs(e.fresh_fail) do t.truthy(H.fresh_fail(io_,TID,profile,canon.number(c.now),300),c.name) end
  end
end)

t.run()
