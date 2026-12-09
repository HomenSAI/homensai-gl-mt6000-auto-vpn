-- alpha12-8 fast boot: ONE Telegram message per power-cut boot (telegram.boot_carry_notice + boot_cause kinds).
-- Python twin: tests/test_boot_carry_notice.py (same texts and cases). Run from the router directory: lua tests/lua/test_boot_carry_notice.lua
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
local telegram=require('telegram')
local canon=require('canon')
pcall(canon.configure,{runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'})
local bc=require('boot_cause')

local RUN,PERSIST='/run/homensai-vpn','/persist'
local CONFIG={telegram_token='123456:SECRET-token_x',telegram_chat='12345'}
-- a12-55 E1: every Telegram notice carries its code line (errdb.code_line; the bare code without the table) - twin of the product
local function code_line(code,lang)
  local ok,out=pcall(function() return require('errdb').code_line(code,lang) end)
  if ok and type(out)=='string' and out~='' then return out end
  return code
end
local EN=table.concat({'HomenSAI Auto VPN: internet is back after a power cut',
  'Code: '..code_line('TELEGRAM-BOOT-CARRY','en'),
  'Time from power-on to internet through a VPN: 12 s',
  'Carrier channel (primary): Frankfurt-1',
  'A later return to the primary channel is not reported. This notice is sent once per boot.'},'\n')
local RU=table.concat({'HomenSAI Auto VPN: интернет восстановлен после отключения питания',
  'Код: '..code_line('TELEGRAM-BOOT-CARRY','ru'),
  'Время от включения питания до интернета через VPN: 12 с',
  'Канал-носитель (основной): Frankfurt-1',
  'Последующий возврат на основной канал не сообщается. Это уведомление отправляется один раз за загрузку.'},'\n')

local passed=0
local function test(name,fn)
  local ok,err=pcall(fn)
  if not ok then io.stderr:write('FAIL '..name..': '..tostring(err)..'\n');os.exit(1) end
  passed=passed+1
end
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end

local function new_env(lang)
  local env={files={},sent={},failures={},lang=lang or 'en'}
  local d={runtime=RUN,persist=PERSIST}
  function d.read(p) return env.files[p] end
  function d.write(p,t) env.files[p]=t end
  function d.remove(p) env.files[p]=nil end
  function d.is_link() return false end
  function d.lock(fn,dir) return true,fn() end
  function d.language() if env.lang=='none' then return nil end;return env.lang end
  function d.send(config,text)
    local f=table.remove(env.failures,1)
    if f then error(f,0) end
    env.sent[#env.sent+1]=text
  end
  env.d=d
  return env
end
-- over: raw JSON text per key; false removes the key
local function marker_json(over)
  local m={profile='"p1"',name='"Frankfurt-1"',primary='true',uptime_proven='12.4',boot_id='"boot-0001"'}
  for k,v in pairs(over or {}) do m[k]=v end
  local parts={}
  for _,k in ipairs({'profile','name','primary','uptime_proven','boot_id'}) do
    if m[k]~=false then parts[#parts+1]='"'..k..'":'..m[k] end
  end
  return '{'..table.concat(parts,',')..'}'
end
local function set_marker(env,over) env.files[RUN..'/boot-carry.json']=marker_json(over) end
local function set_kind(env,kind) env.files[RUN..'/boot-kind.json']='{"kind":"'..kind..'"}' end
local function notice(env,state,now) return telegram.boot_carry_notice(env.d,CONFIG,state,now or 100) end
local function ready(lang) local env=new_env(lang);set_kind(env,'power-cut');set_marker(env);return env end

test('once per boot, lost memory, new boot',function()
  local env=ready()
  local state=notice(env,canon.object())
  eq(#env.sent,1);eq(env.sent[1],EN);eq(state.boot_carry_id,'boot-0001');eq(state.last_code,'TELEGRAM-DELIVERED')
  eq(notice(env,state,101),state);eq(#env.sent,1)
  notice(env,canon.object(),102);eq(#env.sent,1)            -- stale in-memory state, the ledger knows
  eq(telegram.load_state(env.d).boot_carry_id,'boot-0001')
  set_marker(env,{boot_id='"boot-0002"'})
  state=notice(env,state,103)
  eq(#env.sent,2);eq(state.boot_carry_id,'boot-0002')
end)

test('texts: en, ru, both, not primary, rounding',function()
  local env=ready('en');notice(env,canon.object());eq(env.sent[1],EN);eq(string.find(env.sent[1],'SECRET',1,true),nil)
  env=ready('ru');notice(env,canon.object());eq(env.sent[1],RU)
  env=ready('none');notice(env,canon.object());eq(env.sent[1],EN..'\n\n'..RU)
  env=ready('en');set_marker(env,{primary='false',uptime_proven='12.5'});notice(env,canon.object())
  assert(string.find(env.sent[1],'Carrier channel (not the primary): Frankfurt-1',1,true))
  assert(string.find(env.sent[1],'13 s',1,true))
end)

test('carrier by the server display standard (owner 12.11.2026)',function()
  local env=ready('ru');set_marker(env,{profile='"openvpn:40354_2034"',name='"openvpn:40354_2034"'});notice(env,canon.object())
  assert(string.find(env.sent[1],'Канал-носитель (основной): OpenVPN (40354_2034)\n',1,true),'no server block: protocol and GL id')
  env=ready('none');set_marker(env,{profile='"openvpn:40354_2034"',name='"openvpn:40354_2034"'})
  env.files[RUN..'/server-pick.json']='{"tunnels":[{"protocol":"openvpn","current":"40354_2034","candidates":[{"profile":"40354_2034",'..
    '"endpoint":"de-fra.prod.surfshark.com","endpoint_ip":"185.12.34.56","endpoint_more":0,"country":"de","city":"fra","place":"host"}]}]}'
  notice(env,canon.object())
  assert(string.find(env.sent[1],'Канал-носитель (основной): OpenVPN · Германия, Франкфурт · 185.12.34.56 (40354_2034) · de-fra.prod.surfshark.com\n',1,true),env.sent[1])
  assert(string.find(env.sent[1],'Carrier channel (primary): OpenVPN · Germany, Frankfurt · 185.12.34.56 (40354_2034) · de-fra.prod.surfshark.com\n',1,true),env.sent[1])
end)

test('missing marker is not yet',function()
  local env=ready();env.files[RUN..'/boot-carry.json']=nil
  eq(telegram.boot_carry_marker(env.d),nil)
  local state=canon.object()
  eq(notice(env,state),state);eq(#env.sent,0)
end)

test('corrupt marker is not yet',function()
  local raws={'','{not json','[]','null','"x"','{"profile":"p1"}',
    marker_json({primary='"yes"'}),marker_json({primary='1'}),marker_json({uptime_proven='true'}),marker_json({uptime_proven='-1'}),
    marker_json({uptime_proven='90000'}),marker_json({uptime_proven='"12"'}),marker_json({uptime_proven='NaN'}),
    marker_json({boot_id='"bad id!"'}),marker_json({boot_id='""'}),marker_json({boot_id='"'..string.rep('x',65)..'"'}),
    marker_json({name='""'}),marker_json({name='"   "'}),marker_json({name='5'}),
    marker_json({profile='null'}),marker_json({profile='true'}),marker_json({profile='1.5'}),
    marker_json({uptime_proven=false}),marker_json({boot_id=false})}
  for i,raw in ipairs(raws) do
    local env=ready();env.files[RUN..'/boot-carry.json']=raw
    eq(telegram.boot_carry_marker(env.d),nil,'case '..i)
    local state=canon.object()
    eq(notice(env,state),state,'case '..i);eq(#env.sent,0,'case '..i)
  end
end)

test('name is cleaned and capped',function()
  local env=ready();set_marker(env,{name='"A\\nB'..string.rep('x',100)..'"'})
  eq(telegram.boot_carry_marker(env.d).name,(('A B'..string.rep('x',100)):sub(1,64)))
  local good=telegram.boot_carry_marker(ready().d)
  eq(good.name,'Frankfurt-1');eq(good.primary,true);eq(good.uptime,12.4);eq(good.boot_id,'boot-0001')
end)

test('reboot and other causes send nothing',function()
  for _,kind in ipairs({'reboot','crash','unknown'}) do
    local env=ready();set_kind(env,kind)
    local state=canon.object()
    eq(notice(env,state),state,kind);eq(#env.sent,0,kind)
  end
  local env=ready();env.files[RUN..'/boot-kind.json']=nil
  notice(env,canon.object());eq(#env.sent,0)
  env.files[RUN..'/boot-kind.json']='{bad'
  notice(env,canon.object());eq(#env.sent,0)
end)

test('send failure then retry: vpn wait',function()
  local env=ready();env.failures={telegram.vpn_wait()}
  local state=notice(env,canon.object(),100)
  eq(#env.sent,0);eq(state.last_code,'TELEGRAM-VPN-WAIT');eq(state.retry_after,60)
  eq(state.boot_carry_id,nil);eq(state.known_failures,nil);eq(state.unknown_deliveries,nil);eq(canon.number(state.attempt),100)
  eq(env.files[PERSIST..'/telegram-state.json'],nil)
  state=notice(env,state,160)
  eq(#env.sent,1);eq(state.boot_carry_id,'boot-0001')
  notice(env,state,200);notice(env,canon.object(),300);eq(#env.sent,1)
end)

test('send failure then retry: rejection and uncertain',function()
  local env=ready();env.failures={telegram.rejection(429,10)}
  local state=notice(env,canon.object(),100)
  eq(state.last_code,'TELEGRAM-RATE-LIMIT');eq(state.known_failures,1);eq(state.retry_after,300);eq(state.boot_carry_id,nil)
  state=notice(env,state,500);eq(#env.sent,1);eq(state.boot_carry_id,'boot-0001')
  env=ready();env.failures={'boom'}
  state=notice(env,canon.object(),100)
  eq(state.last_code,'TELEGRAM-DELIVERY-UNKNOWN');eq(state.unknown_deliveries,1);eq(state.boot_carry_id,nil)
  state=notice(env,state,500);eq(#env.sent,1)
end)

test('deliver gating: disabled, not configured, wired',function()
  local keep={}
  for _,k in ipairs({'prepare','vendor_notice','writer_notice','boot_notice','outside_notice','boot_carry_notice'}) do keep[k]=telegram[k] end
  local ok,err=pcall(function()
    local calls=0
    telegram.prepare=function(c,s,n) return {},s,canon.object() end
    telegram.vendor_notice=function(d,c,status,state) return state end
    telegram.writer_notice=function(d,c,status,state) return state end
    telegram.boot_notice=function(d,c,state) return state end
    telegram.outside_notice=function(d,c,state) return state end
    telegram.boot_carry_notice=function(d,c,state) calls=calls+1;return state end
    local function run(cfg)
      local env=ready();env.d.config=function() return cfg end
      env.d.sha256=function() return string.rep('a',64) end
      return (telegram.deliver(env.d,canon.object(),canon.object(),1000))
    end
    local public=run({telegram_enabled='0'})
    eq(public.enabled,false);eq(calls,0)
    public=run({telegram_enabled='1',telegram_token='bad',telegram_chat='12345'})
    eq(public.code,'TELEGRAM-CONFIG');eq(calls,0)
    run({telegram_enabled='1',telegram_token='123:abc',telegram_chat='12345'})
    eq(calls,1)
  end)
  for k,v in pairs(keep) do telegram[k]=v end
  if not ok then error(err,0) end
end)

test('boot_cause kinds',function()
  for _,verdict in ipairs({'none','crash','unknown'}) do
    eq(bc.boot_kind(verdict,'planned-reboot'),'reboot');eq(bc.boot_kind(verdict,'reboot'),'reboot')
  end
  eq(bc.boot_kind('none',nil),'power-cut');eq(bc.boot_kind('none','garbage'),'power-cut')
  eq(bc.boot_kind('crash',nil),'crash');eq(bc.boot_kind('unknown',nil),'unknown')
  local files={}
  local opts={reader=function(p) return files[p] end,write=function(p,t) files[p]=t end}
  eq(bc.record_kind(RUN,'none',nil,opts),'power-cut')
  eq(bc.record_kind(RUN,'none','reboot',opts),'power-cut')        -- the first start of the boot wins
  eq(bc.read_kind(RUN,opts.reader),'power-cut')
  eq(bc.record_kind(RUN,'none',nil,{}),'power-cut' ~= nil and nil or nil)
end)

test('boot_cause read_kind rejects garbage',function()
  for _,raw in ipairs({'{bad','[]','{"kind":"x"}','{"kind":5}',''}) do
    eq(bc.read_kind(RUN,function() return raw end),nil,raw)
  end
  eq(bc.read_kind(RUN,function() return nil end),nil)
end)

test('state ledger accepts only a sane boot_carry_id',function()
  assert(telegram.valid(canon.object({boot_carry_id='boot-0001'})))
  for _,bad in ipairs({5,'bad id','',string.rep('x',65)}) do
    assert(not telegram.valid(canon.object({boot_carry_id=bad})),tostring(bad))
  end
end)

print('test_boot_carry_notice.lua: '..passed..' tests OK')
