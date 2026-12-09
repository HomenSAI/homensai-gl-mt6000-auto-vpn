-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 OpenVPN pre-auth probe, part D (tests only): the Lua side of ov_probe111.py. Like ov_driver_stateful110.lua (the same calls, ITS
-- OWN state chain), plus the probe paths: decide also prints the controller's ovprobe_req (the list the controller appends to IN PLACE in
-- facts), and 'pick' replays the executor's walk choice (ov_ovprof.pick with the probe facts: a fresh-dead host is skipped without a login).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_probe111.lua <dir of the module's lua files> <calls.json>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
json.encode_sparse_array(true)
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local f=io.open(arg[2]);local case=strip(json.decode(f:read('*a')));f:close()
local Ctl=require('ov_ctl')
local Pe=require('ov_persist')
local Pf=require('ov_ovprof')
local st,outs={},{}
local function put(x) outs[#outs+1]=json.encode(x) end  -- encoded at once: later calls change the state tables in place
local function nn(x) if x==nil then return json.null end return x end
for _,c in ipairs(case.calls) do
  local a=c.args or {}
  if c.fn=='decide' then
    local act
    local facts=a[7] or {}
    if type(facts.ovprobe_req)~='table' then facts.ovprobe_req=nil end
    act,st=Ctl.decide(a[1],st,a[3],a[4],a[5],a[6],facts)
    local req=facts.ovprobe_req
    if type(req)~='table' or #req==0 then req=json.null end
    put({act,st,req})
  elseif c.fn=='after' then
    st=Ctl.after(st,a[2],a[3],a[4],a[5],a[6])
    put(st)
  elseif c.fn=='start_pending' then
    st=Ctl.start_pending(st,a[2],a[3],a[4])
    put(st)
  elseif c.fn=='resolve_pending' then
    local x
    st,x=Ctl.resolve_pending(st,a[2],a[3],a[4],a[5],a[6])
    put({st,nn(x)})
  elseif c.fn=='prune' then
    st=Ctl.prune(st,a[2],a[3])
    put(st)
  elseif c.fn=='test_cands' then
    put(Ctl.test_cands(a[1],st,a[3],a[4],a[5]) or json.null)
  elseif c.fn=='warm_note' then
    st=Ctl.warm_note(st,a[2],a[3],a[4],a[5])
    put(st)
  elseif c.fn=='pick' then  -- the executor's walk with the probe facts: the Python inputs, the Lua answer
    local i,code,why=Pf.pick(a[1] or {},a[2],a[3] or {},a[4],a[5],a[6])
    if type(why)~='table' or #why==0 then why=json.null end
    put({nn(i),nn(code),why})
  elseif c.fn=='clear_ev' then
    st.ev={}
  elseif c.fn=='powercut' then
    local snap=Pe.snapshot(st,(c.saved or {}).hosts or {})
    local saved=Pe.file(snap,c.old_boot,c.old_now,nil,false,Pe.used(st,c.old_now))
    saved=strip(json.decode(json.encode(saved)))
    local rest=Pe.restore(saved,c.boot,c.now,nil,false,c.cfg)
    st=(rest and rest.ctl) or {}
  else
    error('unknown call '..tostring(c.fn))
  end
end
print('['..table.concat(outs,',')..']')
