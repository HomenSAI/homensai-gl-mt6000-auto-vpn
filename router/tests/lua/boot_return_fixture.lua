-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Driver of tests/test_boot_return.py (a12-54, U1): the Lua twin boot_return.lua on the shared cases.
-- Usage: lua5.1 boot_return_fixture.lua cases   (stdin: tests/boot_return_cases.json; stdout: JSON {"field":[...],"estimate":[...]})
--        lua5.1 boot_return_fixture.lua note    (stdin: JSON [{"state":..,"uptime":..}, ...]; one boot, in-memory files; stdout: JSON {"recorded":[...],"durations":[...],"writes":N})
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/?.lua;'..package.path
local canon=require('canon')
canon.configure({runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or '/tmp'})
local B=require('boot_return')
local input=canon.decode(io.stdin:read('*a'))
if arg[1]=='cases' then
  local fields,estimates=canon.array({}),canon.array({})
  for _,c in ipairs(input.field) do
    local f=B.field(c.uptime,c.native,c.fast_boot,c.auto,c.durations)
    if f==nil then f=canon.null end
    fields[#fields+1]=f
  end
  for _,c in ipairs(input.estimate) do estimates[#estimates+1]=B.estimate(c.durations) end
  io.write(canon.encode(canon.object({field=fields,estimate=estimates})))
elseif arg[1]=='note' then
  local files,writes={},0
  local fake={
    read_json=function(path,default) local v=files[path];if v==nil then return default end;return canon.decode(v) end,
    write_ram=function(path,value) files[path]=canon.encode(value) end,
    write_json=function(path,value) writes=writes+1;files[path]=canon.encode(value) end}
  local recorded=canon.array({})
  for _,c in ipairs(input) do recorded[#recorded+1]=B.note(fake,'/run','/etc',c.state,c.uptime,c.auto) end
  local stored=files['/etc/'..B.FILE]
  io.write(canon.encode(canon.object({recorded=recorded,durations=stored and canon.decode(stored).durations or canon.array({}),writes=writes})))
end
