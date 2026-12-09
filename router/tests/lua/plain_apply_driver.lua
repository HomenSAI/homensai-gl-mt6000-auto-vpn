-- R31: runs ONE call of the Lua executor twin (lua/plain_lane_apply.lua) for tests/test_plain_lane_apply.py. Every io call
-- goes as one JSON line to stdout and its answer comes back as one JSON line on stdin, so the Lua twin acts on the SAME
-- emulated router (tests/plain_router_emu.py) as the Python twin. A power cut answer ({"cut":true}) aborts the call
-- exactly where the Python twin's PowerCut would. First stdin line: {"fn": name, "args": [...]}.
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/?.lua;'..package.path
local canon=require('canon')
local X=require('plain_lane_apply')
local NULL=canon.null

local function send(t) io.write(canon.encode(t),'\n');io.flush() end
local function ask(t)
  send(t)
  local line=io.read('*l')
  if not line then error({cut=true},0) end
  local r=canon.decode(line)
  if r.cut==true then error({cut=true},0) end
  return r
end
local bridge={}
function bridge.exec(argv) return ask(canon.object({op='exec',argv=canon.array(argv)})).rc end
function bridge.read(path) local v=ask(canon.object({op='read',path=path})).text;if v==NULL then return nil end;return v end
function bridge.write(path,text) return ask(canon.object({op='write',path=path,text=text})).ok==true end
function bridge.snapshot() local r=ask(canon.object({op='snapshot'}));return r.snap,r.r4,r.r6,r.o4,r.o6 end
function bridge.now() return ask(canon.object({op='now'})).now end
function bridge.masks() return ask(canon.object({op='masks'})).masks end
function bridge.pbr() local v=ask(canon.object({op='pbr'})).pbr;if v==NULL then return nil end;return v end
function bridge.texts() return ask(canon.object({op='texts'})).texts end
function bridge.lock() return ask(canon.object({op='lock'})).ok==true end
function bridge.unlock() ask(canon.object({op='unlock'})) end

local cmd=canon.decode(io.read('*l'))
local a=cmd.args
local function v(x) if x==NULL then return nil end;return x end
local ok,res=pcall(function()
  if cmd.fn=='add' then return X.add(bridge,a[1],a[2],a[3])
  elseif cmd.fn=='remove' then return X.remove(bridge,a[1],a[2],a[3],v(a[4]))
  elseif cmd.fn=='resume' then return X.resume(bridge,a[1],a[2])
  elseif cmd.fn=='boot' then return X.boot(bridge,a[1],a[2])
  elseif cmd.fn=='tick' then return X.tick(bridge,a[1],a[2],a[3],v(a[4]))
  elseif cmd.fn=='ctx_from' then return X.ctx_from(a[1])
  elseif cmd.fn=='monitor_pass' then return X.monitor_pass(bridge,a[1],a[2])
  elseif cmd.fn=='preview' then return X.preview(a[1],a[2],a[3],a[4])
  elseif cmd.fn=='marker' then local x,y,z=X._marker(v(a[1]));return canon.array({x,y,z}) end
  error('unknown fn '..tostring(cmd.fn),0)
end)
if ok then send(canon.object({result=res==nil and NULL or res}))
elseif type(res)=='table' and res.cut==true then send(canon.object({cut=true}))
else send(canon.object({error=type(res)=='table' and canon.encode(res) or tostring(res)})) end
