-- a12-108 tg: the Lua twin of tg_own gives the same notice / report lines and the same waits / timeline decisions as the Python reference
-- for the shared cases router/tests/tg_own_cases.json (written by gen_tg_own_cases.py). Python runner: tests/test_tg_own.py (LuaTwin).
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
local BASE=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'
pcall(require('canon').configure,{runtime=BASE})
local canon=require('canon')
local O=require('tg_own')
local errdb=require('errdb')
local NULL=canon.null
local count=0
local function readfile(path) local f=io.open(path,'rb');if not f then return nil end;local t=f:read('*a');f:close();return t end
local CASES=canon.decode(readfile(here..'/../tg_own_cases.json'))
local ERRDB=here..'/../../files/www/luci-static/resources/homensai-vpn/errdb.txt'
local CODES=readfile(here..'/../../files/usr/lib/homensai-ov/lua/ov_codes.lua')
local PLACES=readfile(here..'/../../files/usr/lib/homensai-vpn/places.json')
local function line(key,lang) return errdb.code_line(key,lang,ERRDB) end
local function reader(files)
  return function(p)
    if p==O.CODES_LUA then return CODES end
    if p==O.PLACES then return PLACES end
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
  local a,b=table.concat(got,'\n'),table.concat(want,'\n')
  if a~=b then
    local ga,wa={},{}
    for i=1,math.max(#got,#want) do if got[i]~=want[i] then error(what..' line '..i..': expected ['..tostring(want[i])..'] got ['..tostring(got[i])..']',0) end end
    error(what..' differs',0)
  end
end
local LAYS={'compact','lamps','timeline'}

test('notice lines',function()
  for _,c in ipairs(CASES.notice) do
    for _,lay in ipairs(LAYS) do for _,lang in ipairs({'ru','en'}) do
      same(O.notice_lines(reader(c.files),plain(c.d),lang,lay,line,c.key,{'EXTRA '..lang}),c.out[lay..':'..lang],c.name..' '..lay..':'..lang)
    end end
  end
end)

test('report lines',function()
  for _,c in ipairs(CASES.report) do
    for _,lay in ipairs(LAYS) do for _,lang in ipairs({'ru','en'}) do
      same(O.report_lines(reader(c.files),plain(c.d),lang,lay,line,c.minutes),c.out[lay..':'..lang],c.name..' '..lay..':'..lang)
    end end
  end
end)

test('waits and timeline',function()
  for _,c in ipairs(CASES.waits) do
    local d=plain(c.d)
    if O.waits(reader(c.files),d,c.item)~=c.waits then error(c.name..' waits',0) end
    if O.timeline_item(c.item,d)~=c.timeline then error(c.name..' timeline',0) end
  end
end)

test('telegram.ownvpn_timeline_text (the notice text with the mode line last)',function()
  local tg=require('telegram')
  local facts=plain(CASES.facts)
  for _,c in ipairs(CASES.texts) do
    local item=plain(c.item)
    for _,lay in ipairs(LAYS) do for _,lang in ipairs({'ru','en','None'}) do
      local got=tg.ownvpn_timeline_text({read=reader(CASES.notice[1].files)},item,lang~='None' and lang or nil,plain(CASES.notice[1].d),lay,facts)
      local want=c.out[lay..':'..lang]
      if got~=want then
        local gl,wl={},{}
        for l in string.gmatch(got..'\n','([^\n]*)\n') do gl[#gl+1]=l end
        for l in string.gmatch(want..'\n','([^\n]*)\n') do wl[#wl+1]=l end
        same(gl,wl,c.name..' '..lay..':'..lang)
      end
    end end
  end
end)

test('telegram.format_report: the «Own VPN» section replaces the GL channels',function()
  local tg=require('telegram')
  local status=canon.object({profiles={canon.object({name='de1681',protocol='openvpn',interface='ovpnclient1',role='target',code='PROFILE-INACTIVE'})}})
  local items={servers=true}
  local own=tg.format_report(status,60,1800000000,items,'ru',{'✅ Пара · WG de1538 DE','x'})
  assert(string.find(own,'«Свой VPN»:\n✅ Пара · WG de1538 DE\nx',1,true),own)
  assert(not string.find(own,'Currently connected servers',1,true))
  local gl=tg.format_report(status,60,1800000000,items,'ru')
  assert(string.find(gl,'Reserve channel · de1681',1,true),gl)
end)

test('never raises',function()
  local r=O.report_lines(function() error('x') end,{now=1,up=1,boot='b'},'ru','compact',line,60)
  assert(#r>=1)
  local n=O.notice_lines(function() error('x') end,{now=1,up=1,boot='b'},'en','lamps',line,nil,{'E'})
  assert(n[#n]=='E')
  assert(O.layout_of('xyz')=='compact' and O.layout_of('timeline')=='timeline')
end)

print('tg_own lua: '..count..' groups OK')
print('tests OK')  -- a12-108: the plain-suite runner (test_lua_fast_policy) expects this line
