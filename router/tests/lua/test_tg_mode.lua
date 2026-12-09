-- a12-103 (owner 28.11.2026 «Telegram по режиму»): the Lua twin of tg_mode gives the same facts, mode lines and framed texts as the Python
-- reference for the shared cases router/tests/tg_mode_cases.json (written by gen_tg_mode_cases.py); plus the telegram.lua gates and the
-- «Свой VPN» wording of wg_endpoint_fix. Python runner: tests/test_tg_mode.py (LuaTwin).
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
local BASE=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'
pcall(require('canon').configure,{runtime=BASE})
local canon=require('canon')
local T=require('tg_mode')
local NULL=canon.null
local count=0
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function ok(v,msg) if not v then error(msg or 'expected true',2) end end
local function test(name,fn)
  local good,err=pcall(fn)
  if not good then error('FAIL '..name..': '..tostring(err),0) end
  count=count+1
end
local function readfile(path) local f=io.open(path,'rb');if not f then return nil end;local t=f:read('*a');f:close();return t end
local CASES=canon.decode(readfile(here..'/../tg_mode_cases.json'))
local function nn(v) if v==NULL then return nil end;return v end

local FACTS={}
test('gather + mode class + mode line',function()
  for _,g in ipairs(CASES.gather) do
    local files=g.files
    local got=T.gather(function(p) return files[p] end,nn(g.status),nn(g.up))
    FACTS[g.name]=got
    for _,k in ipairs(T.KEYS) do
      local want=nn(g.facts[k])
      if k=='gl' and want~=nil then
        ok(type(got.gl)=='table',g.name..' gl')
        eq(table.concat(got.gl,','),table.concat(want,','),g.name..' gl')
      elseif k=='speed' and want~=nil then  -- a12-112: the last known speed (strings)
        ok(type(got.speed)=='table',g.name..' speed')
        for _,x in ipairs({'down','up','at'}) do eq(got.speed[x],nn(want[x]),g.name..' speed '..x) end
      else
        eq(got[k],want,g.name..' '..k)
      end
    end
    eq(T.mode_class(got),nn(g.class),g.name..' class')
    eq(T.mode_line(got,'ru'),g.line.ru,g.name..' ru')
    eq(T.mode_line(got,'en'),g.line.en,g.name..' en')
  end
end)

test('frame',function()
  for _,c in ipairs(CASES.frame) do
    eq(T.frame(CASES.texts[c.text],FACTS[c.facts],c.report),c.out,c.facts..' '..c.text..' '..tostring(c.report))
  end
end)

test('never raises',function()
  eq(T.gather(function() error('x') end,canon.object({profiles=7}),'x').mode,'gl')
  eq(T.frame(nil,{}),nil)
  eq(T.frame('a','not facts'),'a\nMode: unknown')
  eq(T.mode_line(nil,'ru'),'Режим: неизвестно')
end)

test('telegram gates',function()
  local tg=require('telegram')
  ok(tg.gl_only(FACTS['gl-auto-off']));ok(not tg.auto_advice(FACTS['gl-auto-off']));ok(tg.auto_advice(FACTS['gl-missing-file']))
  for _,n in ipairs({'own-wg','enabling','hold','damaged-mode'}) do ok(not tg.gl_only(FACTS[n]),n);ok(not tg.auto_advice(FACTS[n]),n) end
  ok(tg.gl_only(nil),'unknown facts suppress nothing')
  local framed=tg.mode_framed({},'VPN-X-1 (001-001-001) X — t\nbody',FACTS['own-wg'])
  eq(framed,'VPN-X-1 (001-001-001) X — t\n'..T.mode_line(FACTS['own-wg'],'en')..'\nbody')
end)

test('wg_endpoint notice follows the mode',function()
  local tg=require('telegram')
  local wef=require('wg_endpoint_fix')
  local orig_p,orig_m=wef.pending_notice,wef.mark_sent
  local function run(name,item)
    local sent,marked={},{}
    wef.pending_notice=function() return 1,item end
    wef.mark_sent=function(i) marked[#marked+1]=i;return true end
    local d={runtime=BASE,language=function() return 'ru' end,lock=function(fn) fn() end,send=function(_,text) sent[#sent+1]=text end}
    local state=tg.wg_endpoint_notice(d,{},canon.object(),100,FACTS[name])
    return state,sent,marked
  end
  local okr,err=pcall(function()
    local _,sent,marked=run('hold',{code='FW3-TUNNEL-ZONE-MISSING',interface='wgclient2'})
    eq(#sent,0);eq(#marked,1)
    _,sent,marked=run('restoring',{code='WG-ENDPOINT-CORRECTED',name='a',old='b',new='c'})
    eq(#sent,0);eq(#marked,0)
    _,sent=run('own-wg',{code='FW3-TUNNEL-ZONE-MISSING',interface='wgclient2'})
    eq(#sent,1);ok(string.find(sent[1],'Сейчас VPN ведёт «Свой VPN»',1,true));ok(not string.find(sent[1],'Auto',1,true))
    _,sent=run('gl-auto-off',{code='FW3-TUNNEL-ZONE-MISSING',interface='wgclient2'})
    ok(not string.find(sent[1],'Auto',1,true));ok(string.find(sent[1],'Пересоздайте линию в GL',1,true))
    _,sent=run('own-wg',{code='WG-ENDPOINT-ROLLBACK',interface='wgclient1'})
    ok(string.find(sent[1],'важно после возврата на GL',1,true))
  end)
  wef.pending_notice,wef.mark_sent=orig_p,orig_m
  if not okr then error(err,0) end
end)

-- review X1: the ring shifted between pending_notice and mark_sent (another process appends and trims it)
test('mark_sent finds the notice by its identity',function()
  local wef=require('wg_endpoint_fix')
  local orig=wef.NOTICES_PATH
  wef.NOTICES_PATH=BASE..'/tgmode-ring-'..tostring(os.time())..'-'..tostring(math.random(100000,999999))..'.json'
  local function entry(n) return canon.object({code='WG-ENDPOINT-CORRECTED',key='k'..n,at=1000+n,name='n'..n}) end
  local function ring(a,b)
    local items={};for i=a,b do items[#items+1]=entry(i) end
    local f=assert(io.open(wef.NOTICES_PATH,'wb'));f:write(canon.encode(canon.object({v=1,items=canon.array(items)})));f:close()
  end
  local function sent()
    local d=canon.decode(readfile(wef.NOTICES_PATH));local out={}
    for _,x in ipairs(d.items) do if x.sent==true then out[#out+1]=x.key end end
    return table.concat(out,',')
  end
  local okr,err=pcall(function()
    ring(0,7)
    local index,item=wef.pending_notice()
    eq(index,1);eq(item.key,'k0')
    ring(2,9)
    eq(wef.mark_sent(index,item),false,'the gone notice is a no-op');eq(sent(),'')
    ring(1,8)
    eq(wef.mark_sent(2,entry(1)),true);eq(sent(),'k1')
    ring(0,1)
    eq(wef.mark_sent(2),true,'the index form');eq(sent(),'k1')
  end)
  os.remove(wef.NOTICES_PATH);wef.NOTICES_PATH=orig
  if not okr then error(err,0) end
end)

-- the same wording as the Python twin
test('wg_endpoint_fix twin texts',function()
  local wef=require('wg_endpoint_fix')
  eq(wef.OWN_TEXT['FW3-TUNNEL-ZONE-MISSING'][2]:sub(1,40),('В настройках брандмауэра GL нет зоны для туннеля'):sub(1,40))
end)

print('tg_mode lua: '..count..' tests OK')
