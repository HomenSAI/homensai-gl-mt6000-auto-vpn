-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 item 31 stage D: the Lua side of test_ov_provd111.py. stdin {conf, ram, model, st} -> {cfg, reserve, eff, prov, said}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_provd111.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
local A=dofile(dir..'/ov_main.lua')
if case.op=='trans' then  -- (a) the 203 kinds of the provider level: one feed sequence -> the records
  local T=require('ov_trans')
  local s=T.new()
  s.chans={c1={carrier='t1',taint=false}}
  local out={}
  for _,x in ipairs(case.lines) do
    for _,r in ipairs(T.feed(s,x[1],x[1],x[2],x[3])) do out[#out+1]=r end
  end
  print(json.encode(out))
  return
end
if case.op=='ovlogins' then  -- (c) the per-provider login lists: steps of ovlogins_in / ovlogins_out, the file read back after each
  local E=require('ov_exec')
  local app=nil
  local out={}
  for _,s in ipairs(case.steps) do
    if s.restart or app==nil then
      app=A.new(case.conf,case.ram,function() end)
      app.prov_primary=case.primary
    end
    if not s.restart then
      local t={entry={id='v1',provider=s.prov},st={}}
      app:ovlogins_in(t,s.now)
      local seen={}
      for i,x in ipairs(t.st.logins) do seen[i]=x end
      if s.login then
        local n={}
        for i,x in ipairs(seen) do n[i]=x end
        n[#n+1]=s.now
        t.st.logins=n
      end
      app:ovlogins_out(t,s.now)
      out[#out+1]={seen=seen,file=E.read_json(case.conf..'/ovpn-logins.json') or json.null}
    end
  end
  print(json.encode(out))
  return
end
if case.op=='kinds' then
  local out={}
  for _,x in ipairs(case.calls) do
    local k,r=A.App.notice_kind(x[1],x[2])
    out[#out+1]={k or json.null,r or json.null}
  end
  print(json.encode(out))
  return
end
local Ctl=require('ov_ctl')
local PV=require('ov_prov')
local lines={}
local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
local cfg=a:ctl_cfg()
local full,eff=a:prov_attach(case.model,case.model,case.st)
local s2=Ctl.prune(case.st,100,cfg)
a:flush_ev(s2)
local said={}
for _,l in ipairs(lines) do
  local c=string.match(l,'(VPN%-OWN%-%d+)')
  if c then said[#said+1]=c end
end
table.sort(said)
local pc={}
for _,k in ipairs(PV.KEYS) do pc[k]=cfg[k] end
local function res(m)
  for _,c in ipairs(m.channels) do if c.role=='pair' then return c.reserve end end
  return nil
end
print(json.encode({cfg=pc,reserve=res(full) or json.null,eff=res(eff) or json.null,prov=s2.prov or json.null,said=said}))
