-- a12-70: telegram.account_notice - ONE message per ACCOUNT-SESSION-LIMIT-SUSPECTED (marker = its 'since' in RAM); the text has
-- the code with its numeric code and decoding (server_pick.account_text, shared cases in server_pick_a1270_cases.json).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local T=require('telegram')

local function fake(limit)
  local d={runtime='/run',files={},sent={}}
  d.status={server_pick={account_limit=limit,accounts={{account='nordvpn',wireguard=2,openvpn=3,sessions=5,other=3,used=8,limit=10}}}}
  d.read=function(p) return d.files[p] end
  d.write=function(p,x) d.files[p]=x;return true end
  d.lock=function(fn) fn() end
  d.send=function(config,text) d.sent[#d.sent+1]=text end
  d.language=function() return 'ru' end
  return d
end

t.test('one message per suspicion',function()
  local d=fake({code='ACCOUNT-SESSION-LIMIT-SUSPECTED',since=2300,['until']=4100,hosts={'187.13.7.227','187.13.7.92'}})
  local state=T.account_notice(d,{},canon.object(),5000)
  t.eq(#d.sent,1);t.eq(state.last_code,'TELEGRAM-DELIVERED')
  t.truthy(string.find(d.sent[1],'ACCOUNT-SESSION-LIMIT-SUSPECTED',1,true),d.sent[1])
  t.truthy(string.find(d.sent[1],'187.13.7.227, 187.13.7.92',1,true),d.sent[1])
  t.truthy(string.find(d.sent[1],'Наших сессий аккаунта nordvpn: 5',1,true),d.sent[1])
  T.account_notice(d,{},canon.object(),5001);t.eq(#d.sent,1,'the same suspicion is not sent again')
  d.status.server_pick.account_limit.since=9000
  T.account_notice(d,{},canon.object(),9001);t.eq(#d.sent,2,'a new suspicion is sent')
end)
t.test('no suspicion, nothing sent; a failed send is retried later',function()
  local d=fake(nil)
  T.account_notice(d,{},canon.object(),1);t.eq(#d.sent,0)
  d=fake({code='ACCOUNT-SESSION-LIMIT-SUSPECTED',since=10,['until']=20,hosts={}})
  d.send=function() error({code='TELEGRAM-DELIVERY-UNKNOWN',retry=true},0) end
  local state=T.account_notice(d,{},canon.object(),11)
  t.eq(d.files['/run/'..T.ACCOUNT_MARK],nil,'no marker without a confirmed send');t.truthy(state.attempt~=nil)
end)

t.run()
