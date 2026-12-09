-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 nordpool: the Lua side of test_ov_nordpool111.py (OV_MAIN_LIB=1). One JSON case on stdin -> one JSON answer on stdout.
--   unit {steps: [{m, f, n, a}]}: <module m>.<f>(a...) -> [answer ...] (several values = a list)
--   app  {conf, ram, root, steps}: the App with a fake ctx.run (curl answers by kind) -> {res: [{r, calls}], said}
--        a step: {op: autopool | tick | status, now, bg, resp {kind: [rc, text]}, egress (true / null), files {name: json}, set {k: v}, wall}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_nordpool111.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local function pack(...)
  local n=select('#',...)
  local t={...}
  if n==1 then if t[1]==nil then return json.null end;return t[1] end
  local o={}
  for i=1,n do if t[i]==nil then o[i]=json.null else o[i]=t[i] end end
  return o
end
local function arg_of(a) if a==json.null then return nil end;return a end
local out
if case.op=='unit' then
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
  local AP=require('ov_autopool')
  local said={}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
  app.root=case.root
  local now,wall=0,1800000000
  app.ctx.clock=function() return now end
  app.ctx.wall=function() return wall end
  local resp,calls={},{}
  local function kind(argv)
    if argv[1]~='curl' then return 'other' end
    local u=argv[#argv]
    local n=string.match(u,'dns%.google/resolve%?name=([^&]+)')
    if n then return 'doh:'..n end
    if string.find(u,'/countries$') then return 'countries' end
    local tech=string.match(u,'identifier%]=([a-z_]+)') or '?'
    local c=string.match(u,'filters%[country_city_id%]=(%d+)')
    if c then return 'city:'..c..':'..tech end
    c=string.match(u,'filters%[country_id%]=(%d+)')
    if c then return 'country:'..c..':'..tech end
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
    if type(st.wall)=='number' then wall=st.wall end  -- autopool-low: a step may move the wall clock (the dead memory on flash)
    resp=type(st.resp)=='table' and st.resp or {}
    calls={}
    if st.egress~=nil then
      if st.egress==json.null or st.egress==false then os.remove(case.ram..'/egress.json')
      else
        local f=io.open(case.ram..'/egress.json','wb')
        f:write(json.encode({v=1,up=now,devs={{dev='ovo1',tunnel='v1',role='pair',ok=now}}}));f:close()
      end
    end
    for name,v in pairs(type(st.files)=='table' and st.files or {}) do
      local f=io.open(case.ram..'/'..name,'wb');f:write(json.encode(v));f:close()
    end
    for k,v in pairs(type(st.set)=='table' and st.set or {}) do app.settings[k]=v end
    local r
    if st.op=='autopool' then r=AP.run(app,st.bg==true)
    elseif st.op=='tick' then app.autopool_next=nil;r=AP.tick(app)
    elseif st.op=='status' then local s={settings={}};AP.status(app,s,nil);r=s
    else error('step '..tostring(st.op)) end
    if r==nil then r=json.null end
    res[#res+1]={r=r,calls=calls}
  end
  out={res=res,said=said}
end
print(json.encode(out))
