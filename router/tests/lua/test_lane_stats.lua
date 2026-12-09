-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- test_lane_stats.lua: every shared case of lane_stats_cases.json, exact (canon.encode of the answer equals the
-- encoded expectation), plus junk that must never raise. Exit 0 only when all pass.
local here=arg and arg[0] and string.match(arg[0],'^(.*)/[^/]*$') or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..package.path
local canon=require('canon')
local ls=require('lane_stats')
local NULL=canon.null

local function read(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local cases=canon.decode(read(here..'/../lane_stats_cases.json'))

local failed,count=0,0
for _,c in ipairs(cases.stats) do
  count=count+1
  local ok,got=pcall(ls.stats,c.view,c.history,c.now)
  local want=canon.encode(c.expect)
  if not ok then
    failed=failed+1;print('FAIL '..tostring(c.name)..': '..tostring(got))
  else
    local text=canon.encode(got)
    if text~=want then failed=failed+1;print('FAIL '..tostring(c.name));print('  got  '..text);print('  want '..want) end
  end
end
if count<12 then failed=failed+1;print('FAIL: fewer than 12 shared cases') end

local junk={NULL,0,-1,'x',true,canon.array({}),canon.object({}),canon.float(1.5),canon.object({lanes=5,events=5}),
  canon.object({lanes=canon.array({NULL,canon.object({lane_id=1,protocols=canon.array({canon.object({position=1,
    servers=canon.array({NULL,canon.object({profile_id=5}),canon.object({profile_id='a',current=true})})})})})})}),
  canon.object({detail_days=1,events=canon.array({canon.object({time=1/0}),canon.object({time=0/0}),
    canon.object({time=5,latency=canon.array({})}),canon.object({time=5,codes=canon.array({canon.array({})})})})}),
  {lanes={{lane_id=1,protocols={{position=1,state={},servers={{profile_id='a',country={}}}}}}},
   events={{time=1,source='a',counted_metrics={'committed','rollbacks'},state='BLOCKED'}}}}
local nows={NULL,'x',0,1000,1/0,0/0,1e30}
for _,view in ipairs(junk) do
  for _,history in ipairs(junk) do
    for _,now in ipairs(nows) do
      local ok,err=pcall(ls.stats,view,history,now)
      if not ok then failed=failed+1;print('FAIL junk raised: '..tostring(err)) end
    end
  end
end

if failed>0 then print(failed..' failure(s)');os.exit(1) end
print('test_lane_stats.lua: '..count..' tests OK')
os.exit(0)
