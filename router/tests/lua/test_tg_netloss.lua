-- a12-111 rc2: the Lua twin of tg_own.netloss_lines gives the same lines as the Python reference for the shared cases
-- router/tests/tg_netloss_cases.json (written by gen_tg_netloss_cases.py). Python runner: tests/test_tg_netloss.py (LuaTwin).
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
local BASE=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'
pcall(require('canon').configure,{runtime=BASE})
local canon=require('canon')
local O=require('tg_own')
local NULL=canon.null
local count=0
local function readfile(path) local f=io.open(path,'rb');if not f then return nil end;local t=f:read('*a');f:close();return t end
local CASES=canon.decode(readfile(here..'/../tg_netloss_cases.json'))
-- the stub of errdb.code_line of the generator
local KEYS={}
for code,v in pairs(CASES.codes) do KEYS[v[1]]={code,v} end
local function line(key,lang)
  local x=KEYS[key]
  if not x then return key end
  local n=string.sub(x[1],-3)
  return 'VPN-OWN-'..n..' (005-015-'..n..') '..key..' — '..(lang=='ru' and x[2][3] or x[2][2])
end
local function reader(files)
  return function(p)
    local v=files[p]
    if v==NULL then return nil end
    return v
  end
end
local function nn(v) if v==NULL then return nil end;return v end
local function plain(d) local o={};for k,v in pairs(d) do o[k]=nn(v) end;return o end
local function test(name,fn)
  local good,err=pcall(fn)
  if not good then error('FAIL '..name..': '..tostring(err),0) end
  count=count+1
end
local function same(got,want,what)
  for i=1,math.max(#got,#want) do
    if got[i]~=want[i] then error(what..' line '..i..': expected ['..tostring(want[i])..'] got ['..tostring(got[i])..']',0) end
  end
end

test('netloss lines (all cases, both languages)',function()
  for _,c in ipairs(CASES.cases) do
    for _,lang in ipairs({'ru','en'}) do
      local got=O.netloss_lines(reader(c.files),plain(c.d),lang,nn(c.reason),line,c.key,nn(c.fit))
      same(got,c.out[lang],c.name..' '..lang)
    end
  end
end)

test('never raises',function()
  local r=O.netloss_lines(function() error('x') end,{now=1,tz=0},'ru','5',line,'OWN-NET-BACK')
  assert(#r>=2 and r[#r]:find('нет данных',1,true))
  local e=O.netloss_lines(function() return nil end,{now=1,tz=0},'en','5',function() error('boom') end,'OWN-NET-BACK')
  assert(#e>=1)
end)

print('tg_netloss lua: '..count..' groups OK')
print('tests OK')
