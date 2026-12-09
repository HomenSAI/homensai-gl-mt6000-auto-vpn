-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-110 (test method #3, the differential twin run): the Lua side of ov_stateful110.py. The Python run recorded every controller call
-- of a random scenario (decide / after / start_pending / resolve_pending / prune, the tick's event reset and the power cut); this driver
-- replays the SAME inputs on the Lua twin with ITS OWN state chain (the state is never copied from Python, only the model, the probes,
-- the facts and the actions the Python run fed in) and prints every output, so the first call where the twins differ is found.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_stateful110.lua <dir of the module's lua files> <calls.json>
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
local st,outs={},{}
local function put(x) outs[#outs+1]=json.encode(x) end  -- encoded at once: later calls change the state tables in place
for _,c in ipairs(case.calls) do
  local a=c.args or {}
  if c.fn=='decide' then
    local act
    act,st=Ctl.decide(a[1],st,a[3],a[4],a[5],a[6],a[7])
    put({act,st})
  elseif c.fn=='decide_lanes' then  -- a12-110 stage 2 (ov_lane110.py): the pair AND a lane
    local act
    act,st=Ctl.decide_lanes(a[1],st,a[3],a[4],a[5],a[6],a[7],a[8])
    put({act,st})
  elseif c.fn=='after' then
    st=Ctl.after(st,a[2],a[3],a[4],a[5],a[6])
    put(st)
  elseif c.fn=='start_pending' then
    st=Ctl.start_pending(st,a[2],a[3],a[4])
    put(st)
  elseif c.fn=='resolve_pending' then
    local x
    st,x=Ctl.resolve_pending(st,a[2],a[3],a[4],a[5],a[6])
    put({st,x==nil and json.null or x})
  elseif c.fn=='prune' then
    st=Ctl.prune(st,a[2],a[3])
    put(st)
  elseif c.fn=='test_cands' then  -- a12-110: the continuous test's candidates on THIS twin's state
    put(Ctl.test_cands(a[1],st,a[3],a[4],a[5]) or json.null)
  elseif c.fn=='warm_note' then  -- a12-110: a test answer
    st=Ctl.warm_note(st,a[2],a[3],a[4],a[5])
    put(st)
  elseif c.fn=='clear_ev' then
    st.ev={}
  elseif c.fn=='powercut' then
    -- the walk memory of THIS twin's state goes to flash and comes back on the new boot (the executor's host memory is the Python run's)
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
