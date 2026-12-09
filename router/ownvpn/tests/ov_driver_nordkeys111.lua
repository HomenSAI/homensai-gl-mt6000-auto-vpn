-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 nordkeys: the Lua side of test_ov_nordkeys111.py. One JSON case on stdin -> one JSON answer on stdout.
--   unit {steps}: ov_nordkeys steps (see py unit_py) -> [answer ...]
--   e2e  {texts, opts, api}: import -> the keyless records -> the NordVPN list answers -> judge / apply_key / join (see py e2e_py)
-- usage: lua5.1 ov_driver_nordkeys111.lua <dir of the module's lua files>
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
local function nul(v) if v==nil then return json.null end;return v end
local NK=require('ov_nordkeys')

if case.op=='unit' then
  local out={}
  for _,s in ipairs(case.steps) do
    local r
    if s.op=='on' then r=NK.on(s.v)
    elseif s.op=='name' then r=NK.name_of(s.sec)
    elseif s.op=='city' then r=NK.city_of(s.sec)
    elseif s.op=='keepalive' then r=NK.keepalive_of(s.sec)
    elseif s.op=='record' then local a,b=NK.record(s.sec,s.group,s.iid,s.en);r={nul(a),nul(b)}
    elseif s.op=='wanted' then r=NK.wanted(s.items,s.en)
    elseif s.op=='hook' then
      local notes={}
      local a=NK.hook(s.sec,s.group,s.iid,s.opts,function(k,src) notes[#notes+1]={k,src} end)
      r={nul(a),notes}
    end
    out[#out+1]=nul(r)
  end
  print(json.encode(out))
  return
end

if case.op=='e2e' then
  local I=require('ov_import')
  local P=require('ov_proof')
  local model=I.import_gl(case.texts,case.opts)
  local out={wait0={}}
  for _,w in ipairs(model.wait or {}) do
    for _,k in ipairs(w.keyless or {}) do out.wait0[#out.wait0+1]=k.name end
  end
  local items=NK.wanted(P.wanted(model),case.opts.nord_keys)
  local lst={}
  for _,txt in ipairs(case.api) do
    local l=P.parse_list(txt)
    for h,r in pairs(l or {}) do lst[h]=r end
  end
  local asked,refused={},{}
  for _,it in ipairs(items) do
    if it.k=='key' then
      asked[#asked+1]=it.name
      local r=P.judge(lst[it.name],it.name,nil)
      if r.ok then model=P.apply_key(model,it.iface,it.name,r.station,r.pub)
      else model=P.refuse_key(model,it.iface,it.name,r.reason);refused[#refused+1]={it.name,r.reason} end
    end
  end
  model=P.join(model)
  out.asked=asked;out.refused=refused
  out.servers={}
  for _,s in ipairs(model.servers) do
    out.servers[#out.servers+1]={name=s.name,host=s.host,port=s.port,usable=s.usable,identity=s.identity,pub=s.pub,
      country=s.country,city=s.city,keepalive=s.keepalive,provider=s.provider,source=s.source}
  end
  out.tunnels={}
  for _,t in ipairs(model.tunnels) do out.tunnels[#out.tunnels+1]={id=t.id,servers=t.servers,other=t.other or {}} end
  out.codes={}
  for _,n in ipairs(model.notes or {}) do out.codes[#out.codes+1]=n.code..' '..n.source end
  out.wait=model.wait and #model.wait or 0
  local b=P.api_base('https://api.nordvpn.com/v1/servers')
  out.argv=P.fetch_argv('ovw1',P.servers_url(b,225),b,'104.16.0.1')
  print(json.encode(out))
  return
end
