-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- CR-01 parity driver (tests/test_uplink_parity.py): the real Monitor:sample_wan of monitor.lua on WAN interface rows.
-- arg[1] = a JSON file: [{"names":[...], "rows":{"wan":{...}}, "raw":{"wan":"text"}}, ...]; a name in neither map
-- makes the ubus status command fail. Prints the uplink_observation states as one JSON array.
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/?.lua;'..package.path
local canon=require('canon')
canon.configure({runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or '/tmp'})
local monitor=require('monitor')

local f=assert(io.open(arg[1],'rb'));local cases=canon.decode(f:read('*a'));f:close()
local out=canon.array()
for _,case in ipairs(cases) do
  local rows=case.rows or {};local raw=case.raw or {}
  local runner={
    command=function(name,logical)
      if name~='iface_status' then return nil,'COMMAND-FAILED' end
      if raw[logical]~=nil then return raw[logical] end
      if rows[logical]~=nil then return canon.encode(rows[logical]) end
      return nil,'COMMAND-FAILED'
    end,
    sysfs=function() return nil end}
  local self=setmetatable({runner=runner,accounting={}},monitor.Monitor)
  local data={wan_interfaces=canon.plain(case.names)}
  self:sample_wan(data,1761825600,90)
  out[#out+1]=data.uplink_observation.state
end
io.write(canon.encode(out),'\n')
