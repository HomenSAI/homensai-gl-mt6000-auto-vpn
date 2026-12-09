-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the inputs of ov_cases_f3.json on the Lua twins of the stage Ф3 pure parts (lanes) and prints the answers as
-- JSON (test_ov_f3.py compares them with the Python reference). usage: lua5.1 ov_driver_f3.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local Ctl=require('ov_ctl')
local D=require('ov_dns')
local I=require('ov_import')
local K=require('ov_kernel')
local L=require('ov_lanes')
local Mo=require('ov_model')
local P=require('ov_plan')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function unhex(h) return (string.gsub(h,'%x%x',function(c) return string.char(tonumber(c,16)) end)) end
local function hex(s)
  if s==nil then return nil end
  return (string.gsub(s,'.',function(c) return string.format('%02x',string.byte(c)) end))
end
local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local cases=strip(json.decode(raw))
local out={ctl={},lists={},ranges={},lane_cfgs={},matches={},selects={},plans={},kernel={},meta_text={}}

for i,s in ipairs(cases.ctl) do
  local model=s.model=='shared' and cases.shared_model or cases.lane_model
  local st,trail={},{}
  for k,t in ipairs(s.ticks) do
    local probes,now,wan,ok=t[1],t[2],t[3],t[4]
    local act,la
    act,st=Ctl.decide(model,st,probes,now,s.cfg,wan)
    if act['do']=='server' or act['do']=='restart' or act['do']=='switch' then
      local applied
      if act.optional and act['do']~='switch' then st=Ctl.start_pending(st,act,now,s.cfg);applied=true
      else st=Ctl.after(st,act,ok,now,s.cfg);applied=ok end
      if applied and act['do']=='server' then model=Mo.apply_server(model,act.tunnel,act.server)
      elseif applied and act['do']=='switch' then model=Mo.switch_member(model,act.channel,act.tunnel) end
    elseif act['do']=='none' and wan~=false then
      la,st=Ctl.decide_lanes(model,st,probes,now,s.cfg,s.lcfg,wan)
      if la['do']=='server' or la['do']=='restart' then
        local applied
        if la.async then st=Ctl.start_pending(st,la,now,s.cfg);applied=true
        else st=Ctl.after(st,la,ok,now,s.cfg);applied=ok end
        if applied and la['do']=='server' then model=Mo.apply_server(model,la.tunnel,la.server) end
      end
    end
    st=Ctl.prune(st,now,s.cfg)
    local active={}
    for _,x in ipairs(model.tunnels) do active[x.id]=x.active end
    trail[k]={act=act,lane=la,st=st,active=active}
  end
  out.ctl[i]=trail
end
for i,c in ipairs(cases.lists) do out.lists[i]=L.parse_list(c.input) end
for i,c in ipairs(cases.ranges) do out.ranges[i]=L.range_text(c.input[1],c.input[2]) end
local nets=L.parse_list(cases.lists[3].input).nets
local timeouts={}
for i,x in ipairs({{30,300,300},{3600,300,300},{0,0,0},{nil,5,5},{100000,300,300},{true,60,1},{60,-1,'x'}}) do
  timeouts[i]=L.element_timeout(x[1],x[2],x[3])
end
out.fill={nets=L.nets_fill_text('video',nets),empty=L.nets_fill_text('video',{}),
  addr=L.addr_fill_text('video',{{'203.0.113.20',330},{'192.168.1.1',30},{'bad',1},{'203.0.113.20',5},{'198.51.100.9',99999}}),
  addr_none=L.addr_fill_text('video',{{'10.1.1.1',3}}),timeouts=timeouts,
  sports={L.lane_sport('0x00020000'),L.lane_sport('0x00080000'),L.lane_sport('bad') or json.null,json.null}}
for i,c in ipairs(cases.lane_cfgs) do
  out.lane_cfgs[i]=L.lane_cfg(c.input[1],c.input[2],{probe_targets={'9.9.9.9'},dns_servers={'9.9.9.9'},return_after=600})
end
for i,m in ipairs(cases.matches) do out.matches[i]={m[1] or json.null,L.match_lane(m[1],cases.match_lanes) or json.null} end
local pk={}
for k,h in pairs(cases.packets) do pk[k]=unhex(h) end
local parse,answers={},{}
for k,v in pairs(pk) do
  if string.sub(k,1,2)=='q_' then parse[k]=L.parse_query(v) or json.null end
  if string.sub(k,1,2)=='a_' then answers[k]=L.answers(v) or json.null end
end
out.dns_out={parse=parse,answers=answers,with_id=hex(L.with_id(pk.a_two,255)),servfail=hex(L.error_reply(pk.q_a,2)),
  refused=hex(L.error_reply(pk.q_aaaa,5)),error_bad=L.error_reply(pk.q_short,2) or json.null}
out.resolver=L.resolver_conf({{set='video',domains={'example.com'},servers={'198.51.100.53'},sport=5362},
  {set='empty',domains={},servers={'1.1.1.1'},sport=5363},{set='bad name',domains={'x.test'},servers={},sport=5364}},5357,300,300)
local m=cases.lane_model
for i,c in ipairs(cases.selects) do out.selects[i]=Mo.select_server(m,c.input[1],c.input[2]) end
out.applied_other=Mo.apply_server(m,'t3','s7')
out.applied_bad=Mo.apply_server(m,'t1','s7')
out.desired_lane=Mo.desired(m,nil,{dns=5358,lane_dns={'video'}})
for i,p in ipairs(cases.plans) do out.plans[i]=P.build(p.desired,p.observed,p.fail_closed==true) end
for i,k in ipairs(cases.kernel) do out.kernel[i]=K.observe(k.raw,m,{},k.hint) end
for i,c in ipairs(cases.meta_text) do out.meta_text[i]=K.nft_meta_text(c.input) or json.null end
out.dns={text=D.servers_text(m,{'198.51.100.53'},{'video.example.com','example.com',7},5357),
  text_no_port=D.servers_text(m,{'198.51.100.53'},{'example.com'},nil),
  text_none=D.servers_text(m,{'198.51.100.53'},{},5357)}
out.imported=I.import_gl(cases.import_text,{})
print(json.encode(out))
