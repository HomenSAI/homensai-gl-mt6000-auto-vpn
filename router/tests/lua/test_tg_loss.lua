-- a12-111 rc2 (owner 01.12.2026 «ТОЛЬКО когда исчезает интернет»): telegram_what = loss - the Lua side of telegram.lua (the twin of
-- tests/test_tg_netloss.py): the net-loss notice text, the notices passed over with their ledger, the interactive ones that always go, the
-- notices of deliver that run silently, the periodic reports that stay silent. Run from router/tests/lua.
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
local canon=require('canon')
pcall(canon.configure,{runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'})
local T=require('telegram')
local NULL=canon.null
local function readfile(path) local f=io.open(path,'rb');if not f then return nil end;local t=f:read('*a');f:close();return t end
local CASES=canon.decode(readfile(here..'/../tg_netloss_cases.json'))
local FILES
for _,c in ipairs(CASES.cases) do if c.name=='episode-full' then FILES=c.files end end
local NOW=1800003600
local passed=0
local function test(name,fn)
  local ok,err=pcall(fn)
  if not ok then io.stderr:write('FAIL '..name..': '..tostring(err)..'\n');os.exit(1) end
  passed=passed+1
end
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function has(s,x) if not string.find(s,x,1,true) then error('missing ['..x..'] in ['..s..']',2) end end
local function hasnt(s,x) if string.find(s,x,1,true) then error('unexpected ['..x..'] in ['..s..']',2) end end

local CONFIG_ALL={telegram_token='123456:SECRET-token_x',telegram_chat='12345'}
local CONFIG_LOSS={telegram_token='123456:SECRET-token_x',telegram_chat='12345',telegram_what='loss'}
local FACTS={mode='own',test=false,internet=true,lines=1}
local function ring(items)
  local o={}
  for i,x in ipairs(items) do
    o[#o+1]=string.format('{"t":%d,"n":%d,"kind":"%s","key":"%s","reason":"%s"%s}',NOW-100+i,i,x[1],x[2],x[3] or '',x[4] or '')
  end
  return '{"v":1,"n":'..#items..',"items":['..table.concat(o,',')..']}'
end
local function env(items,lang)
  local e={sent={},ring=ring(items)}
  local d={runtime='/run/homensai-vpn',persist='/persist',ownvpn_path='ring'}
  function d.ownvpn_read() return e.ring end
  function d.read(p) local v=FILES[p];if v==NULL then return nil end;return v end
  function d.write() end
  function d.remove() end
  function d.is_link() return false end
  function d.lock(fn) return true,fn() end
  function d.language() return lang end
  function d.clock() return 5000 end
  function d.send(config,text) e.sent[#e.sent+1]=text end
  e.d=d
  return e
end
local ORDINARY={{'all-dead','OWN-ALL-DEAD','c0'},{'enabled','OWN-ENABLED',''}}

test('net-loss text: code line first, header, steps, final channel, both languages',function()
  local e=env({{'net-loss','OWN-NET-BACK','16'}},'ru')
  local st=T.ownvpn_notice(e.d,CONFIG_ALL,{},NOW,FACTS)
  eq(#e.sent,1)
  local t=e.sent[1]
  eq(string.match(t,'^[^\n]*'),'OWN-NET-BACK','the code line (the bare key without the error table) first')
  has(t,'🌐 Интернет пропадал — №')
  has(t,'Причина: не отвечал ни один сервер канала')
  has(t,'+00:04 смена сервера')
  has(t,'Итог: канал работает через OVPN es45 ES (OpenVPN)')
  has(t,'Короткие провалы с прошлого сообщения: 4')
  eq(st.ownvpn_told,string.format('%d:%d',NOW-99,1))
  local b=env({{'net-loss','OWN-NET-BACK','16'}},nil)
  T.ownvpn_notice(b.d,CONFIG_ALL,{},NOW,FACTS)
  has(b.sent[1],'🌐 Internet was lost — No. ');has(b.sent[1],'\n\n');has(b.sent[1],'🌐 Интернет пропадал — №')
end)

test('all mode: an ordinary notice is sent as before',function()
  local e=env(ORDINARY,'en')
  T.ownvpn_notice(e.d,CONFIG_ALL,{},NOW,FACTS)
  eq(#e.sent,1);has(e.sent[1],'OWN-ALL-DEAD')
end)

test('loss mode: ordinary notices are passed over and the ledger advances (no burst later)',function()
  local e=env(ORDINARY,'en')
  local st=T.ownvpn_notice(e.d,CONFIG_LOSS,{},NOW,FACTS)
  eq(#e.sent,0)
  eq(st.ownvpn_told,string.format('%d:%d',NOW-98,2),'both items consumed')
  local again=T.ownvpn_notice(e.d,CONFIG_ALL,st,NOW,FACTS)
  eq(#e.sent,0,'switching back to all sends nothing of the silent time')
end)

test('loss mode: net-loss goes, the ordinary ones before it are consumed',function()
  local e=env({ORDINARY[1],{'net-loss','OWN-NET-BACK','16'},ORDINARY[2]},'ru')
  local st=T.ownvpn_notice(e.d,CONFIG_LOSS,{},NOW,FACTS)
  eq(#e.sent,1);has(e.sent[1],'🌐 Интернет пропадал')
  eq(st.ownvpn_told,string.format('%d:%d',NOW-98,2))
  T.ownvpn_notice(e.d,CONFIG_LOSS,st,NOW,FACTS)
  eq(#e.sent,1,'the later ordinary one is passed over, nothing more is sent')
end)

test('loss mode: the PIN reset code and the stick question always go',function()
  local e=env({{'pin-reset','OWN-USB-PIN-RESET-SENT','',',"rc":"ABCD-EFGH"'}},'en')
  T.ownvpn_notice(e.d,CONFIG_LOSS,{},NOW,FACTS)
  eq(#e.sent,1);has(e.sent[1],'ABCD-EFGH')
  local q=env({{'usb-ask','OWN-USB-TRUST-ASK','',',"stick":"Kingston 32G"'}},'en')
  T.ownvpn_notice(q.d,CONFIG_LOSS,{},NOW,FACTS)
  eq(#q.sent,1);has(q.sent[1],'Kingston 32G')
  local a=env({{'usb-answer','OWN-USB-TRUST-ASK','accept'}},'en')
  T.ownvpn_notice(a.d,CONFIG_LOSS,{},NOW,FACTS)
  eq(#a.sent,1)
end)

test('a fold goes as one message with every episode',function()
  local e=env({{'net-loss','OWN-NET-FOLDED','15-17'}},'ru')
  T.ownvpn_notice(e.d,CONFIG_LOSS,{},NOW,FACTS)
  eq(#e.sent,1)
  has(e.sent[1],'3 пропаж интернета за час — сводка')
  local _,n=string.gsub(e.sent[1],'🌐 Интернет пропадал — №','')
  eq(n,3)
end)

test('a damaged or missing netloss.json: the message still goes with «нет данных»',function()
  local e=env({{'net-loss','OWN-NET-BACK','16'}},'ru')
  local saved=FILES['/var/run/homensai-ov/netloss.json']
  FILES['/var/run/homensai-ov/netloss.json']='{broken'
  T.ownvpn_notice(e.d,CONFIG_LOSS,{},NOW,FACTS)
  FILES['/var/run/homensai-ov/netloss.json']=saved
  eq(#e.sent,1);has(e.sent[1],'нет данных')
end)

test('an old net-loss notice is not dropped for its age',function()
  local e=env({{'net-loss','OWN-NET-BACK','16'}},'en')
  T.ownvpn_notice(e.d,CONFIG_ALL,{},NOW+50000,FACTS)
  eq(#e.sent,1)
end)

test('deliver in loss mode: the notices run silently, the schedule advances, nothing is sent',function()
  local e=env({ORDINARY[1]},'en')
  local d=e.d
  d.config=function() return {telegram_enabled='1',telegram_token='123456789:'..string.rep('A',35),telegram_chat='12345',telegram_what='loss'} end
  d.sha256=function() return 'fp' end
  d.wall=function() return NOW end
  d.sleep=function() end
  d.allow=function() return true end
  d.uuid=function() return 'u' end
  local called,sent_in_notice={}, {}
  local names={'vendor_notice','writer_notice','boot_notice','boot_carry_notice','lane_audit_notice','wg_endpoint_notice','lane_country_notice',
    'dead_server_notice','account_notice','ext_notice','boot_online_notice','outside_notice'}
  local real={}
  for _,n in ipairs(names) do
    real[n]=T[n]
    T[n]=function(dd,config,...)
      local args,state={...},nil
      for i,v in ipairs(args) do if type(v)=='table' and type(args[i+1])=='number' then state=v end end
      called[#called+1]=n
      pcall(dd.send,config,'MUTED '..n)  -- a notice tries to send: the silent round swallows it
      return state
    end
  end
  local realfacts=T.mode_facts
  T.mode_facts=function() return {mode='gl',test=false,auto=nil,internet=true} end
  local public,state,sent=T.deliver(d,canon.object({}),canon.object({}),NOW)
  if os.getenv('DBG') then io.stderr:write(canon.encode(public)..'\n') end
  T.mode_facts=realfacts
  for _,n in ipairs(names) do T[n]=real[n] end
  eq(sent,false)
  for _,s in ipairs(e.sent) do hasnt(s,'MUTED') end
  eq(#called,#names,'every notice of the all branch runs in the silent round too: '..table.concat(called,','))
  eq(#e.sent,0,'the ordinary module notice is passed over, nothing is sent')
  assert(state.sent~=nil and canon.number(state.sent)>=NOW,'the interval schedule advanced')
  assert(state.period_keys~=nil and state.period_keys.interval~=nil,'the period key advanced')
end)

-- a12-112 (owner 02.12.2026 13:35): the five levels of telegram_what (twin of tests/test_tg_levels.py)
local SAMPLE={always={'pin-set','OWN-USB-PIN-SET','set'},loss={'net-loss','OWN-NET-BACK','16'},error={'all-dead','OWN-ALL-DEAD','c0'},
  rel={'power-cut','OWN-TRANS-POWERCUT',''},normal={'provider','OWN-PROVIDER-FAILOVER',''},detail={'quality','OWN-QUALITY-DEGRADED','ovw1'}}
local EXPECT={loss={always=true,loss=true},errors={always=true,error=true},reliability={always=true,loss=true,error=true,rel=true},
  normal={always=true,loss=true,error=true,rel=true,normal=true},all={always=true,loss=true,error=true,rel=true,normal=true,detail=true}}
test('levels: the default is all, unknown values are all',function()
  eq(T.telegram_what({}),'all');eq(T.telegram_what(nil),'all');eq(T.telegram_what({telegram_what='Errors'}),'all')
  for _,l in ipairs({'loss','errors','reliability','normal','all'}) do eq(T.telegram_what({telegram_what=l}),l) end
  eq(T.TELEGRAM_WHAT[1],'all')
end)
test('levels: each class of the module notices is sent or passed over, the ledger advances',function()
  for _,l in ipairs({'loss','errors','reliability','normal','all'}) do
    for cls,item in pairs(SAMPLE) do
      local e=env({item},'ru')
      local st=T.ownvpn_notice(e.d,{telegram_token='123456:SECRET-token_x',telegram_chat='12345',telegram_what=l},{},NOW,FACTS)
      eq(#e.sent,EXPECT[l][cls] and 1 or 0,l..' '..cls)
      eq(st.ownvpn_told,string.format('%d:1',NOW-99),'ledger '..l..' '..cls)
    end
  end
end)
test('levels: classes of special kinds',function()
  eq(T.tg_class('fw-upgrade','failed-space'),'error');eq(T.tg_class('fw-upgrade','keep'),'normal');eq(T.tg_class('nope'),'detail')
  eq(T.tg_item_class({kind='summary',items={{kind='quality'},{kind='all-dead'},{kind='boot'}}}),'error')
  eq(T.tg_item_class({kind='summary',items={}}),'detail')
  eq(T.tg_report_quiet('reliability',{kind='interval'}),true);eq(T.tg_report_quiet('reliability',{kind='daily'}),false)
  eq(T.tg_report_quiet('errors',{kind='daily'}),true);eq(T.tg_report_quiet('normal',{kind='interval'}),false)
end)

-- a12-112 (owner 02.12.2026 14:02): the test message speaks the page language (appearance_language of the config snapshot)
test('the test message in the page language, its code line in the same language',function()
  for _,c in ipairs({{'ru','HomenSAI Auto VPN: проверка доставки.'},{'en','HomenSAI Auto VPN: delivery test.'},{'',"HomenSAI Auto VPN: delivery test."}}) do
    local got={}
    local d={runtime='/run/x',lock=function(fn) return true,fn() end,wall=function() return NOW end,write=function() end,
      read=function() return nil end,size=function() return nil end,is_link=function() return false end,
      config=function() return {telegram_token='123456:SECRET-token_x',telegram_chat='12345',appearance_language=c[1]} end,
      send=function(_,text) got[#got+1]=text end}
    local reply=T.send_test(d)
    eq(reply.delivered,true,c[1]);eq(#got,1,c[1])
    has(got[1],c[2])
    has(got[1],'TELEGRAM-TEST-DELIVERED')
  end
end)

-- a12-112 (owner 02.12.2026): «Найти мой чат» (twin of test_tg_levels.FindChat)
test('find chat: the newest private chat of a person, masked like the inventory',function()
  local body=canon.decode('{"ok":true,"result":[{"update_id":10,"message":{"chat":{"id":123456789,"type":"private","first_name":"Old"},"from":{"is_bot":false}}},'..
    '{"update_id":12,"message":{"chat":{"id":-1001234567,"type":"supergroup"},"from":{"is_bot":false}}},'..
    '{"update_id":13,"message":{"chat":{"id":222222222,"type":"private","first_name":"Bot"},"from":{"is_bot":true}}},'..
    '{"update_id":11,"message":{"chat":{"id":123456789,"type":"private","first_name":"Serhii"},"from":{"is_bot":false}}},'..
    '{"update_id":14,"message":{"chat":{"id":true,"type":"private"}}},"junk",{"update_id":15}]}')
  local r=T.find_chat_in(body)
  eq(r.found,true);eq(r.chat,'123456789');eq(r.masked,'12\226\128\16689');eq(r.name,'Serhii')
  eq(T.find_chat_in(canon.decode('{"ok":true,"result":[]}')).found,false)
  eq(T.find_chat_in(canon.decode('{"ok":false}')).found,false)
  eq(T.find_chat_in(nil).found,false)
  eq(T.find_chat_in(canon.decode('{"ok":true,"result":[{"update_id":1,"message":{"chat":{"id":987654321,"type":"private","first_name":"<b>x</b>"}}}]}')).name,'')
  local d={config=function() return {telegram_token=''} end}
  eq(T.find_chat(d).code,'TELEGRAM-TOKEN-REQUIRED')
  -- critic B4 T-1: two distinct private chats -> never picked
  local two=T.find_chat_in(canon.decode('{"ok":true,"result":[{"update_id":1,"message":{"chat":{"id":123456789,"type":"private","first_name":"A"}}},'..
    '{"update_id":2,"message":{"chat":{"id":555555555,"type":"private","first_name":"A"}}}]}'))
  eq(two.found,false);eq(two.multiple,2);eq(two.chat,nil)
  eq(T.find_chat_in(canon.decode('{"ok":true,"result":[{"update_id":1,"message":{"chat":{"id":123456789,"type":"private"}}},'..
    '{"update_id":2,"message":{"chat":{"id":123456789,"type":"private"}}}]}')).chat,'123456789')
  -- critic B4 T-3: the rate limiter gets the time (setup.allow needs now; without it it failed open)
  local seen={}
  local d2={allow=function(k,i,now) seen={k,i,now};return false end,wall=function() return 1234.5 end,config=function() return {telegram_token=''} end}
  eq(T.find_chat(d2).code,'RPC-RATE-LIMIT');eq(seen[1],'telegram_find_chat');eq(seen[2],5);eq(seen[3],1234.5)
end)

print('tg_loss lua: '..passed..' groups OK')
print('tests OK')
