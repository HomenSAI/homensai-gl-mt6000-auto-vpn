-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the inputs of ov_cases_g2.json (stage G part 2: OpenVPN model, profile import, order, routes, MBB plan) on the
-- Lua twin and prints the answers as JSON (test_ov_g2.py compares them with the Python reference).
-- usage: lua5.1 ov_driver_g2.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local P=require('ov_ovprof')
local O=require('ov_ovpn')
local I=require('ov_import')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function nul(v) if v==nil then return json.null end;return v end
local function three(a,b,c) return {nul(a),nul(b),nul(c)} end
local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local rc=json.decode(raw)
local cases=strip(rc)
local RUN='/var/run/homensai-ov'
local out={profiles={},order={},pick={},live={},imports={},switch={}}
for i,c in ipairs(rc.profiles) do out.profiles[i]=three(P.parse_profile(strip(c.text))) end
local function prof_of(i) return (P.parse_profile(cases.profiles[i].text)) end
local entry=P.describe(prof_of(3),'v1','ovo1')
local entry_ta=P.describe(prof_of(1),'v2','ovo2','ovpnclient1','ovpnclient:40354_2034','pair')
out.entry=entry;out.entry_ta=entry_ta
local USER,PASS='example-user','fake-pa"ss\\word'
out.secrets={{nul((P.secrets_of('v2',{ca='x'},USER,PASS))),nul(select(2,P.secrets_of('v2',{ca='x'},USER,PASS)))},
  {nul((P.secrets_of('v2',{ca='x'},USER,'bad\nword'))),nul(select(2,P.secrets_of('v2',{ca='x'},USER,'bad\nword')))},
  {nul((P.secrets_of('v2',{},USER,PASS))),nul(select(2,P.secrets_of('v2',{},USER,PASS)))}}
out.files={P.files(entry_ta,RUN..'/ovo2/'),P.files(entry,RUN..'/ovo1')}
out.spec={nul(P.spec(entry_ta,0,'ovo2',RUN..'/ovo2')),nul(P.spec(entry,1,'ovo3',RUN..'/ovo3',65536)),
  nul(P.spec(entry,9,'ovo3',RUN)),nul(P.spec(entry,true,'ovo3',RUN))}
local a,e=O.argv(P.spec(entry_ta,0,'ovo2',RUN..'/ovo2'),RUN..'/ovo2')
out.argv_of_spec={nul(a),nul(e)}
for i,o in ipairs(rc.order) do out.order[i]=P.order(cases.four,strip(o.cur)) end
for i,p in ipairs(cases.pick) do out.pick[i]=three(P.pick(cases.four,p.cur,p.st,p.now)) end
out.free_dev={P.free_dev({}),P.free_dev({'ovo1'}),P.free_dev({'ovo1','ovo2','ovo4'}),P.free_dev(nil)}
out.route={nul(P.route_steps('ovo2',5201)),nul(P.route_steps('ovw1',5201)),nul(P.route_steps('ovo2',0))}
out.kill={P.killswitch_steps(5201,'ovo2'),P.killswitch_steps(5201,nil)}
out.probe={nul(P.probe_steps('ovo3')),nul(P.probe_steps('ovo100'))}
for i,c in ipairs(rc.live) do
  local x=c.input
  out.live[i]=three(P.live(strip(x[1]),strip(x[2]),strip(x[3])))
end
for i,c in ipairs(cases.imports) do
  local m,s=I.import_gl(c.texts)
  out.imports[i]={m,s}
end
local entries={ta=entry_ta,multi=entry}
for i,s in ipairs(rc.switch) do
  out.switch[i]=nul(P.switch_plan(entries[s.entry],strip(s.old),s.idx,s.new,s.table,RUN))
end
io.write(json.encode(out))
