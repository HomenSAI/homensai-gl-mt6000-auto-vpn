-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 rc4: the Lua side of test_ov_dnswd111.py (OV_MAIN_LIB=1): the pure ov_dnswd cases and the App's DNS watchdog.
--   lua5.1 ov_driver_dnswd111.lua <lua dir>   stdin: {op=..., ...} -> one JSON answer
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local DW=require('ov_dnswd')
local case=json.decode(io.read('*a'))
local function nn(v) if v==json.null then return nil end;return v end
local function deep(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={};for k,x in pairs(v) do o[k]=deep(x) end;return o
end
local function res_in(r)  -- the Python None of a result = the Lua 'none'
  local o={};for k,v in pairs(r or {}) do if v==json.null then o[k]='none' else o[k]=v end end;return o
end
local function res_out(r)
  local o={};for k,v in pairs(r or {}) do if v=='none' then o[k]=json.null else o[k]=v end end;return o
end
local function snap(t) return json.decode(json.encode(t)) end
local out
if case.op=='pure' then
  local r={}
  for _,c in ipairs(case.items) do
    local a=c.a or {}
    if c.f=='nat_ports' then r[#r+1]=DW.nat_ports(nn(a[1]))
    elseif c.f=='judge' then local x=DW.judge(nn(a[1]),nn(a[2]));r[#r+1]=x==nil and json.null or x
    elseif c.f=='parse' then local p=DW.parse(nn(a[1]));p.res=res_out(p.res);r[#r+1]=p
    elseif c.f=='targets' then r[#r+1]=DW.targets(deep(a[1]),nn(a[2]),deep(a[3]))
    elseif c.f=='dhcp_ports' then r[#r+1]=DW.dhcp_ports(nn(a[1]))
    elseif c.f=='ask_cmd' then r[#r+1]=DW.ask_cmd(a[1],a[2])
    elseif c.f=='probe_argv' then r[#r+1]=DW.probe_argv(deep(a[1]),nn(a[2]),a[3])
    elseif c.f=='ext_name' then r[#r+1]=DW.ext_name(a[1],a[2])
    elseif c.f=='clean' then r[#r+1]=DW.clean(deep(a[1]))
    elseif c.f=='own_cmdline' then r[#r+1]=DW.own_cmdline((string.gsub(a[1],'|','\0')),a[2])  -- rc5: | stands for NUL
    else error('pure '..tostring(c.f)) end
  end
  out={r=r}
elseif case.op=='argv' then  -- rc4b HIGH-1: the REAL ov_exec.argv_problem on every watchdog command (see py)
  local X=require('ov_exec')
  local tg=DW.targets({2153,4153},5358,{5357})
  local r={}
  for _,argv in ipairs({DW.probe_argv(tg,nil,'/var/run/homensai-ov/dnswd.out'),DW.probe_argv(tg,DW.ext_name(1234.5,4321),'/var/run/homensai-ov/dnswd.out'),
      {'sh','-c','/etc/init.d/dnsmasq restart >/dev/null 2>&1 &'},{'kill','-9','4242'}}) do
    local pr=X.argv_problem(argv)
    r[#r+1]=pr==nil and 'ok' or (pr.why..' '..tostring(pr.i)..' '..tostring(pr.at))
  end
  out={r=r}
elseif case.op=='pid' then  -- rc5 (critic A2 LOW-2): the real App:pid_alive on a real /proc (see py)
  local A=dofile(arg[1]..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function() end)
  out={pid=app:pid_alive() or json.null}
elseif case.op=='restart' then  -- rc5: the order of dnswd_restart (see py restart_py)
  local A=dofile(arg[1]..'/ov_main.lua')
  local said,ran={},{}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
  app.pid_alive=function() return nn(case.pid) end
  app.ctx.run=function(_,argv) ran[#ran+1]=table.concat(argv,' ');return 0,'','' end
  app:dnswd_restart(case.ids,1)
  out={said=said,ran=ran}
elseif case.op=='unit' then
  local s=DW.new();local r={}
  for _,st in ipairs(case.steps) do
    local x=DW.step(s,st.now,res_in(st.res),st.healthy)
    r[#r+1]={restart=x.restart or json.null,ev=x.ev,due=DW.due(s,st.now+30)}
  end
  out={r=r,s=snap(s)}
elseif case.op=='app' then
  local A=dofile(arg[1]..'/ov_main.lua')
  local said={}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
  local now,wall,mode=0,case.wall,'on'
  app.ctx.clock=function() return now end
  app.ctx.wall=function() return wall end
  app.ctx.boot_id=function() return case.boot end
  app.clock_synced=function() return true end
  app.mode=function() return mode end
  local ran={}
  local alive=nn(case.own_pid)
  app.pid_alive=function() return alive end
  if nn(case.own_conf)~=nil then local f=io.open(case.ram..'/dnsmasq.conf','wb');f:write(case.own_conf);f:close() end
  app.ctx.run=function(_,argv)
    if argv[1]=='sh' and string.find(argv[3] or '','dnsmasq restart',1,true) then ran[#ran+1]='restart';return 0,'','' end
    if argv[1]=='sh' then  -- rc4b: the round's text is argv[4]
      if #argv~=4 then ran[#ran+1]='sh-other';return 127,'','' end  -- not the watchdog round (nl_dns; see py)
      local body=argv[4]
      ran[#ran+1]='sh'..(string.find(body,'@q gl',1,true) and '+gl' or '')..(string.find(body,'@q own',1,true) and '+own' or '')
      return 127,'',''
    end
    if argv[1]=='kill' then alive=nil end
    if argv[1]=='dnsmasq' then alive='4242' end
    ran[#ran+1]=argv[1]=='dnsmasq' and 'dnsmasq-start' or table.concat(argv,' ')
    if argv[1]=='kill' or argv[1]=='dnsmasq' then return 0,'','' end
    return 127,'',''
  end
  app.daemon=true
  if case.pre_ensure then app:dns_ensure(case.model) end
  for _,t in ipairs(case.ticks) do
    now=t.now;wall=case.wall+t.now
    if t.dwfile then local f=io.open(case.ram..'/dnswd.out','wb');f:write(t.dwfile);f:close() end
    if t.tmp then local f=io.open(case.ram..'/dnswd.out.tmp','wb');f:write('@lan 1.2.3.4\n');f:close() end
    if t.restore then require('ov_exec').write_json(case.ram..'/restore-op.json',{t=t.now},false) end
    if t.probes then app:nl_observe(case.model,deep(t.probes),{},nn(t.wan),now,true) end
    app:nl_loop(now)
    if t.ensure then app:dns_ensure(case.model) end
  end
  local nt=require('ov_exec').read_json(case.ram..'/notices.json')
  local kinds={}
  for _,x in ipairs(type(nt)=='table' and nt.items or {}) do kinds[#kinds+1]=x.kind..':'..x.code end
  out={said=said,ran=ran,kinds=kinds}
else error('unknown op '..tostring(case.op)) end
print(json.encode(out))
