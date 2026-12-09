-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 mt6000fit: the Lua side of test_ov_mt6000fit111.py (OV_MAIN_LIB=1). One JSON case on stdin -> one JSON answer on stdout.
--   import {texts, resolved}: ov_import.import_gl -> {model, secrets: [names]}
--   unit   {steps: [{m, f, a}]}: <module m>.<f>(a...) ({['nil']=true} = nil) -> [answer ...] (several values = a list)
--   app    {conf, ram, root, steps}: the App with a fake ctx.run (curl answers by kind) -> {res: [{r, calls}], said}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_mt6000fit111.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local function arg_of(a) if a==json.null or (type(a)=='table' and a['nil']==true) then return nil end;return a end
local function pack(...)
  local n=select('#',...)
  local t={...}
  if n==1 then if t[1]==nil then return json.null end;return t[1] end
  local o={}
  for i=1,n do if t[i]==nil then o[i]=json.null else o[i]=t[i] end end
  return o
end
local out
if case.op=='import' then
  local I=require('ov_import')
  local m,sec=I.import_gl(case.texts,{resolved=type(case.resolved)=='table' and case.resolved or nil,nord_keys=case.nord_keys or 0})  -- nordpool: F1 tests keep F3 off (see py imp)
  local names={}
  for k in pairs(sec) do names[#names+1]=k end
  table.sort(names)
  out={model=m,secrets=names}
elseif case.op=='unit' then
  local r={}
  for _,s in ipairs(case.steps) do
    local mod=require(s.m)
    local a={}
    for i=1,s.n do a[i]=arg_of(s.a[i]) end
    r[#r+1]=pack(mod[s.f](unpack(a,1,s.n)))
  end
  out={r=r}
else
  local A=dofile(dir..'/ov_main.lua')
  local said={}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
  app.root=case.root
  local now=0
  app.ctx.clock=function() return now end
  app.ctx.wall=function() return 1800000000 end
  local resp,calls={},{}
  local function kind(argv)
    if argv[1]~='curl' then return 'other' end
    local u=argv[#argv]
    local n=string.match(u,'dns%.google/resolve%?name=([^&]+)')
    if n then return 'doh:'..n end
    if string.find(u,'/countries$') then return 'countries' end
    local c=string.match(u,'filters%[country_city_id%]=(%d+)')
    if c then return 'city:'..c end
    c=string.match(u,'filters%[country_id%]=(%d+)')
    if c then return 'country:'..c end
    return 'curl?'
  end
  app.ctx.run=function(_,argv,stdin,max,timeout)
    local c={}
    for i,x in ipairs(argv) do c[i]=x end
    calls[#calls+1]=c
    local r=resp[kind(argv)]
    if type(r)~='table' then return 1,'','' end
    return r[1],r[2],''
  end
  local res={}
  for _,st in ipairs(case.steps) do
    now=st.now
    resp=type(st.resp)=='table' and st.resp or {}
    calls={}
    if st.egress~=nil then
      if st.egress==json.null or st.egress==false then os.remove(case.ram..'/egress.json')
      else
        local f=io.open(case.ram..'/egress.json','wb')
        f:write(json.encode({v=1,up=st.egress,devs={{dev='ovo1',tunnel='v1',role='pair',ok=st.egress}}}));f:close()
      end
    end
    local r
    if st.op=='prove' then r=app:cmd_prove(st.bg==true)
    elseif st.op=='tick' then r=app:proof_tick()
    elseif st.op=='sfe' then r=app:sfe_fact()
    else error('step '..tostring(st.op)) end
    if r==nil then r=json.null end
    res[#res+1]={r=r,calls=calls}
  end
  out={res=res,said=said}
end
print(json.encode(out))
