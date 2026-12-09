-- a12-13 CR-01-T1 (after the CR-01 review fix): transaction.pair_event_fields on a restore with restore_before_verified=false
-- must not take kernel_before_verified (Lua `a and b or c` trap); Python native_switch.pair_event_fields is the reference.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local T=require('transaction')
local pair=require('pair')
local count=0
local orig=pair.policy
pair.policy={metadata=function() return {source_rule='A',destination_role='target',primary_order={'A','B'},session_order={'A','B'}} end,
             role=function(context,order) return (order and order[1]=='A') and 'source' or 'target' end}
local function fields(value,opts) return T.pair_event_fields(value,opts) end
local base={source='wireguard:a',target='openvpn:b',before={'A','B'},after={'B','A'},restore_before_order={'B','A'},
            restored_order={'A','B'},vendor_profiles={}}
local function copy(extra) local v={} for k,x in pairs(base) do v[k]=x end for k,x in pairs(extra) do v[k]=x end return v end
local function test(name,fn) local ok,err=pcall(fn); if not ok then pair.policy=orig;error('FAIL '..name..': '..tostring(err),0) end count=count+1;print('ok   '..name) end
test('restore not verified gives no from_role even with a verified kernel before',function()
  local r=fields(copy({restore_before_verified=false,kernel_before_verified=true}),{restoring=true,completed=true})
  assert(r.from_role==nil,'from_role must be absent, got '..tostring(r.from_role))
end)
test('restore verified gives from_role',function()
  local r=fields(copy({restore_before_verified=true,kernel_before_verified=false}),{restoring=true,completed=true})
  assert(r.from_role=='target','from_role target expected, got '..tostring(r.from_role))
end)
test('a forward switch uses kernel_before_verified',function()
  local r=fields(copy({kernel_before_verified=true,restore_before_verified=false}),{completed=true})
  assert(r.from_role=='source','from_role source expected, got '..tostring(r.from_role))
end)
pair.policy=orig
print('test_pair_event_restore_verified.lua: '..count..' tests OK')
