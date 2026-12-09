-- a12-70/-71: telegram.ext_notice - ONE message per active finding of status.external_causes, at most once a day per pattern
-- (stamps in RAM ext-notified.json, only after a confirmed send); the text starts with code + numeric code + decoding.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local T=require('telegram')
local CASES=canon.decode((function() local f=assert(io.open(t.here..'/../ext_provider_cases.json','rb'));local s=f:read('*a');f:close();return s end)())

local function fake(active)
  local d={runtime='/run',files={},sent={}}
  d.status={external_causes=canon.object({mode='inf',active=canon.array(active)})}
  d.read=function(p) return d.files[p] end
  d.write=function(p,x) d.files[p]=x;return true end
  d.lock=function(fn) fn() end
  d.send=function(config,text) d.sent[#d.sent+1]=text end
  d.language=function() return 'ru' end
  return d
end

t.test('once a day per pattern, code + numeric + decoding',function()
  local f=CASES.detect[1].findings[1]
  local d=fake({f})
  local state=T.ext_notice(d,{},canon.object(),5000)
  t.eq(#d.sent,1);t.eq(state.last_code,'TELEGRAM-DELIVERED')
  t.truthy(string.find(d.sent[1],'VPN-EXT-001 (005-016-001) PROVIDER-LOGIN-RATE-LIMIT — ',1,true)==1,d.sent[1])
  T.ext_notice(d,{},canon.object(),5000+3600);t.eq(#d.sent,1,'not again within a day')
  T.ext_notice(d,{},canon.object(),5000+86400);t.eq(#d.sent,2,'again after a day')
end)
t.test('nothing active, nothing sent; a failed send leaves no stamp',function()
  local d=fake({});T.ext_notice(d,{},canon.object(),1);t.eq(#d.sent,0)
  d=fake({CASES.detect[6].findings[1]})
  d.send=function() error({code='TELEGRAM-DELIVERY-UNKNOWN',retry=true},0) end
  local state=T.ext_notice(d,{},canon.object(),11)
  t.eq(d.files['/run/'..T.EXT_MARK],nil);t.truthy(state.attempt~=nil)
end)

t.test('Nano a17bf2d4 #2: stamps read only under the lock; a stamp written by another runner before the lock blocks a duplicate',function()
  local f=CASES.detect[1].findings[1]
  local d=fake({f});local inside,outside=false,0
  local read=d.read
  d.read=function(p) if not inside then outside=outside+1 end;return read(p) end
  d.lock=function(fn) inside=true;fn();inside=false end
  T.ext_notice(d,{},canon.object(),5000);t.eq(outside,0,'no read outside the lock');t.eq(#d.sent,1)
  local d2=fake({f})
  d2.lock=function(fn) d2.files['/run/'..T.EXT_MARK]=canon.encode(canon.object({[f.pattern]=6000}));fn() end
  local state=T.ext_notice(d2,{},canon.object(),6000);t.eq(#d2.sent,0,'duplicate blocked');t.eq(state.last_code,nil)
end)

t.run()
