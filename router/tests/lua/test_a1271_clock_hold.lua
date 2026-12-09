-- a12-71 (Nano ac50b097 X1): the Lua twin of tests/test_a1271_clock_hold.py (shared cases tests/clock_hold_cases.json):
-- server_pick.clock_hold / clock_holds / rejected, and pair.server_reject before the clock sync (hold only, no rejection).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local S=require('server_pick')
local NULL=canon.null

local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local CASES=canon.decode(read_file(t.here..'/../clock_hold_cases.json'))
local function plain(v) if v==nil or v==NULL then return nil end;return canon.is_float(v) and canon.number(v) or v end
local function fake_io()
  local files={}
  return {runtime='/rt',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end},files
end
local function list(v) local o={};for i=1,#v do o[i]=v[i] end;return o end

t.test('constant',function() t.eq(S.CLOCK_HOLD,plain(CASES.hold));t.eq(S.CLOCK_HOLD<S.CLOCK_GRACE,true) end)
t.test('steps',function()
  local io_,files=fake_io()
  for i,c in ipairs(CASES.steps) do
    local state=canon.decode(files['/rt/'..S.STATE] or '{}')
    local got
    if c.op=='hold' then got=S.clock_hold(io_,plain(c.tunnel),plain(c.profile),plain(c.now))
    elseif c.op=='rejected' then got=list(S.rejected(state,plain(c.tunnel),plain(c.now)))
    else got=(S.exhausted(state,plain(c.tunnel),plain(c.now))==nil) end
    if type(c.expect)=='table' then t.eq(got,list(c.expect),'step '..i) else t.eq(got,c.expect,'step '..i) end
  end
end)
t.test('hold is no evidence',function()
  local io_,files=fake_io()
  S.clock_hold(io_,2066,'wireguard:12_345',1000.0)
  local state=canon.decode(files['/rt/'..S.STATE])
  t.eq(state.rejected,nil);t.eq(next(S.rejections(state,1000.0)),nil)
end)
t.test('unwritable runtime never raises',function()
  local boom=function() error('ro') end
  t.eq(S.clock_hold({runtime='/rt',read=boom,write=boom},2066,'wireguard:12_345',1000.0),false)
end)
t.test('server_reject before the sync holds only',function()
  local P=require('pair')
  local io_,files=fake_io()
  local pending=canon.decode('{"tunnel_id":2066,"change":{"to":"wireguard:12_345"}}')  -- as read from the session file
  P.server_reject(io_,pending,1000.0,{skip=true,event=S.CLOCK_UNSYNCED,note=''})
  local state=canon.decode(files['/rt/'..S.STATE])
  t.eq(list(S.rejected(state,2066,1000.0)),{'wireguard:12_345'});t.eq(state.rejected,nil)
  local io2,files2=fake_io()
  P.server_reject(io2,pending,1000.0,{skip=true,event=S.ACCOUNT_LIMIT});P.server_reject(io2,pending,1000.0,{skip=true})
  t.eq(files2['/rt/'..S.STATE],nil)
end)
t.run()
