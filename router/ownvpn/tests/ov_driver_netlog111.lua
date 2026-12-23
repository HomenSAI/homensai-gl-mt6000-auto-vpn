-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 stick week: the Lua side of test_ov_netlog111.py (OV_MAIN_LIB=1): the pure ov_netlog cases and the App's recorder (episodes,
-- the Telegram notice 'net-loss', the files, the kernel lines, the boot facts).
--   lua5.1 ov_driver_netlog111.lua <lua dir>   stdin: {op=..., ...} -> one JSON answer
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local NL=require('ov_netlog')
local case=json.decode(io.read('*a'))
local function nn(v) if v==json.null then return nil end;return v end
local function deep(v)  -- json.null -> nil inside tables (the twins' None)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={};for k,x in pairs(v) do o[k]=deep(x) end;return o
end
local function snap(t) return json.decode(json.encode(t)) end
local function fields(fs)  -- [[name, value|null], ...] -> Lua pairs (null = nil)
  local o={}
  for i,p in ipairs(fs or {}) do o[i]={p[1],nn(p[2])} end
  return o
end
local out
if case.op=='unit' then
  local s=NL.new()
  local r={}
  for _,st in ipairs(case.steps) do
    if st.op=='step' then r[#r+1]=snap(NL.step(s,st.now,st.wall,deep(st.obs),deep(st.cfg)))
    elseif st.op=='feed' then r[#r+1]=NL.feed(s,st.now,st.code,fields(st.fields))
    elseif st.op=='tell' then local x=NL.tell(s,st.now,st.cap);r[#r+1]=x==nil and json.null or x
    elseif st.op=='clean' then s=NL.clean(deep(st.x));r[#r+1]=snap(s)
    elseif st.op=='state' then r[#r+1]=snap(s)
    elseif st.op=='view' then r[#r+1]=snap(NL.view(s,deep(st.obs)))
    elseif st.op=='boot_open' then r[#r+1]=NL.boot_open(s,deep(st.prev),st.stop,st.boot)
    else error('step '..tostring(st.op)) end
  end
  out={r=r,s=snap(s)}
elseif case.op=='pure' then
  local r={}
  for _,c in ipairs(case.items) do
    local a=c.a or {}
    if c.f=='klog_kind' then local x=NL.klog_kind(nn(a[1]));r[#r+1]=x==nil and json.null or x
    elseif c.f=='status_view' then local x=NL.status_view(deep(a[1]),deep(a[2]),nn(a[3]),nn(a[4]),nn(a[5]));r[#r+1]=x==nil and json.null or x  -- integ -111
    elseif c.f=='klog_line' then r[#r+1]=NL.klog_line(nn(a[1]))
    elseif c.f=='syslog_pick' then r[#r+1]=NL.syslog_pick(nn(a[1]))
    elseif c.f=='cause' then local cl,cd=NL.cause(deep(a[1]));r[#r+1]={cl,cd==nil and json.null or cd}
    elseif c.f=='hist_add' then r[#r+1]=NL.hist_add(deep(a[1]),deep(a[2]),a[3],nn(a[4]))
    elseif c.f=='hist_clean' then r[#r+1]=NL.hist_clean(deep(a[1]))
    elseif c.f=='secs' then r[#r+1]=NL.secs(nn(a[1]))
    elseif c.f=='min_s' then r[#r+1]=NL.min_s(nn(a[1]))
    elseif c.f=='day_key' then local x=NL.day_key(nn(a[1]));r[#r+1]=x==nil and json.null or x
    elseif c.f=='klog_take' then
      local s=NL.new();local o={}
      for _,t in ipairs(a[1]) do local x=NL.klog_take(s,t[1],t[2]);o[#o+1]=x==nil and json.null or x end
      r[#r+1]=o
    elseif c.f=='syslog_take' then
      local s=NL.new();local o={}
      for _,t in ipairs(a[1]) do o[#o+1]=NL.syslog_take(s,t) end
      r[#r+1]=o
    elseif c.f=='dns_parse' then local ok,why=NL.dns_parse(nn(a[1]));r[#r+1]={ok==nil and json.null or ok,why==nil and json.null or why}
    elseif c.f=='dns_steps' then
      local s=NL.new();local o={}
      for _,t in ipairs(a[1]) do local x=NL.dns_step(s,t[1],nn(t[2]),nn(t[3]));o[#o+1]={x==nil and json.null or x,NL.dns_due(s,t[1]+15),NL.dns_due(s,t[1]+60)} end
      r[#r+1]=o
    elseif c.f=='offload' then
      local s=NL.new();local o={}
      for _,t in ipairs(a[1]) do local v=NL.offload_view(nn(t[1]),nn(t[2]),nn(t[3]));local x=NL.offload_change(s,v);o[#o+1]={v,x==nil and json.null or x} end
      r[#r+1]=o
    elseif c.f=='syslog_win' then r[#r+1]=NL.syslog_win(NL.clean(deep(a[1])),nn(a[2]),a[3],nn(a[4])) or json.null
    elseif c.f=='syslog_in' then r[#r+1]=NL.syslog_pick(a[1],nn(a[2]))
    elseif c.f=='dns_name' then r[#r+1]=NL.dns_name(a[1],a[2])
    elseif c.f=='fields' then
      local ep=deep(a[1])
      r[#r+1]={NL.lost_fields(ep,deep(a[2]),a[3]),NL.back_fields(ep,nn(a[4])),NL.blip_fields(ep),NL.day_fields('2026-12-02','c0',{864000,413,3,300,7})}
    else error('pure '..tostring(c.f)) end
  end
  out={r=r}
else
  local A=dofile(arg[1]..'/ov_main.lua')
  local said={}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
  local now,wall,mode=0,case.wall or 1800000000,'on'
  app.ctx.clock=function() return now end
  app.ctx.wall=function() return wall end
  app.ctx.boot_id=function() return case.boot end
  app.clock_synced=function() return true end
  app.mode=function() return mode end
  local ran={}
  app.ctx.run=function(_,argv) ran[#ran+1]=argv[1];if argv[1]=='logread' then return 0,case.syslog or '','' end;return 127,'','' end
  app.root=case.root
  if case.op=='app' then
    app.daemon=true
    if case.boot_start then app:bt_start() end
    for _,t in ipairs(case.ticks) do
      now=t.now
      wall=t.wall or (case.wall+t.now)
      if t.mode then mode=t.mode end
      if t.dnsfile then local f=io.open(case.ram..'/dnsprobe.out','wb');f:write(t.dnsfile);f:close() end
      if t.gate_off then app.gate_off={t.gate_off[1]==json.null and false or t.gate_off[1],t.gate_off[2]==json.null and false or t.gate_off[2]};app:nl_offload() end
      if t.klog then app:nl_klog({klog=t.klog,route=true,carrier=true,ct=100}) end
      if t.say then app:say(t.say[1],fields(t.say[2])) end
      if t.probes then app:nl_observe(case.model,deep(t.probes),{},nn(t.wan),now,true) end
      app:nl_loop(now)
    end
    local core=app:core_build(now)
    out={said=said,ran=ran,core_net=core.net or json.null}
  else
    error('unknown op '..tostring(case.op))
  end
end
print(json.encode(out))
