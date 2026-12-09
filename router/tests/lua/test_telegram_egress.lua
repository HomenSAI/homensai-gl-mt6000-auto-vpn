-- Owner decision 10.11.2026 (Telegram egress, part a): a Telegram message goes ONLY through a working VPN tunnel. With no
-- carrying tunnel nothing is run (no curl, so no lookup and no connection); the message waits with TELEGRAM-VPN-WAIT
-- (retryable, no failure counter, the report stays queued) and is sent once a tunnel is up. With a tunnel both curl calls
-- (the lookup and the message) carry --interface <dev> and a pinned --resolve; the system resolver is never used.
-- Python twin: tests/test_telegram_egress.py. Shared cases: tests/telegram_egress_cases.json. Fake curl only, no network.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local tg=require('telegram')

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../telegram_egress_cases.json'))
local NULL=canon.null
local function none(v) return (v==nil or v==NULL) and 'none' or v end

t.test('shared cases: which tunnel carries the message',function()
  for _,case in ipairs(CASES.pick) do
    local role=none(case.role);if role=='none' then role=nil end
    local carrier=tg.pick_carrier(case.profiles,role,function(logical)
      for _,p in ipairs(case.profiles) do
        if p.interface==logical then return case.bindings[logical] or {code='VPN-001'} end
      end
      return {code='VPN-001'}
    end)
    t.eq(carrier and carrier.device or 'none',case.expect,case.name)
  end
end)

t.test('shared cases: a lookup result must be a public unicast address',function()
  for _,case in ipairs(CASES.ipv4) do t.eq(tg.public_ipv4(case.ip),case.expect,case.ip) end
end)

t.test('shared cases: the dns.google answer',function()
  for _,case in ipairs(CASES.doh) do t.eq(none(tg.doh_address(case.body)),case.expect,case.name) end
end)

------------------------------------------------------------------------------------------------------
-- the sender with a fake curl
------------------------------------------------------------------------------------------------------
local TOKEN,CHAT='123456:SYNTHETICtokenNOTREAL','-100123'
local T0=1794040000
local ANSWER='{"Status":0,"Answer":[{"type":1,"data":"149.154.167.220"}]}'
local function fake()
  local d={runtime='/run/hv',persist='/etc/hv',files={},curl_calls={},os_calls=0,mode='ok',up=false,sent_ok=0}
  d.read=function(path) return d.files[path] end
  d.size=function(path) return d.files[path] and #d.files[path] or nil end
  d.is_link=function() return false end
  d.write=function(path,text) d.files[path]=text end
  d.write_private=function(path,text) d.files[path]=text end
  d.remove=function(path) d.files[path]=nil end
  d.lock=function(fn) return fn() end
  d.sleep=function() end
  d.sha256=function() return string.rep('ab',32) end
  d.wall=function() return T0 end
  d.cfg={telegram_enabled='1',telegram_chat=CHAT,telegram_token=TOKEN,telegram_schedule='interval',telegram_interval='60',telegram_weekly='0',telegram_monthly='0'}
  d.config=function() local out={};for k,v in pairs(d.cfg) do out[k]=v end;return out end
  -- the carrying tunnel exists only while d.up
  d.carrier=function() if d.up then return {device='wgclient1',mark=4096} end;return nil end
  d.exec_curl=function(argv,output)
    d.curl_calls[#d.curl_calls+1]=argv
    local function option(name) for i,a in ipairs(argv) do if a==name then return argv[i+1] end end end
    d.files[output]='200'
    if string.find(argv[#argv],'dns.google',1,true) then
      d.files[option('-o')]=ANSWER;return 0
    end
    d.files[option('-o')]='{"ok":true,"result":{}}';d.sent_ok=d.sent_ok+1;return 0
  end
  d.send=function(config,text) return tg.send_message(d,config,text) end
  return d
end
local function has(text,part) return string.find(text,part,1,true)~=nil end

t.test('(i) no carrying tunnel: not one process runs, the message waits with TELEGRAM-VPN-WAIT',function()
  local d=fake()
  local err=t.raises(tg.send_message,d,d.config(),'hello')
  t.eq(err.code,'TELEGRAM-VPN-WAIT');t.eq(tg.is_delivery_error(err),true)
  t.eq(err.uncertain,false);t.eq(err.wait,true);t.eq(err.retry_after,tg.WAIT_RETRY)
  t.eq(#d.curl_calls,0,'no curl: no lookup, no connection');t.eq(next(d.files),nil,'no file written')
  -- a carrier that fails or returns rubbish is the same wait
  d.carrier=function() error('route table unreadable',0) end
  t.eq(t.raises(tg.send_message,d,d.config(),'hello').code,'TELEGRAM-VPN-WAIT')
  d.carrier=function() return 'wgclient1' end
  t.eq(t.raises(tg.send_message,d,d.config(),'hello').code,'TELEGRAM-VPN-WAIT')
  t.eq(#d.curl_calls,0)
  -- a bad config is still a config error (decided before any tunnel question)
  t.eq(t.raises(tg.send_message,d,{telegram_token='bad',telegram_chat=CHAT},'x').code,'TELEGRAM-CONFIG')
end)

t.test('(i) a delivery round without a tunnel: queued, no curl, no failure counted, the wait backoff',function()
  local d=fake()
  local saved=canon.object({sent=canon.float(T0-4000)})
  local public,state,sent=tg.deliver(d,canon.object({}),saved,T0)
  t.eq(sent,false);t.eq(public.code,'TELEGRAM-VPN-WAIT')
  t.eq(#d.curl_calls,0)
  t.eq(state.last_code,'TELEGRAM-VPN-WAIT');t.eq(canon.number(state.retry_after),tg.WAIT_RETRY)
  t.eq(state.known_failures,nil,'not a failed delivery');t.eq(state.unknown_deliveries,nil)
  t.eq(state.uncertain==nil or next(state.uncertain)==nil,true,'nothing is uncertain')
  t.eq(state.period_keys,nil,'the report is not marked as sent: it stays queued')
  -- the backoff holds the item without touching the network
  local public2,_,sent2=tg.deliver(d,canon.object({}),state,T0+10)
  t.eq(sent2,false);t.eq(public2.code,'TELEGRAM-VPN-WAIT');t.truthy(public2.retry_in>0);t.eq(#d.curl_calls,0)
end)

t.test('(i) the notices wait too: VENDOR-BUSY, WRITER, boot-resume and outside changes send nothing without a tunnel',function()
  local d=fake()
  local status=canon.object({native_failover=canon.object({state='BLOCKED',reason='VENDOR-BUSY-WORKERS',time=canon.float(T0),busy_seconds=700})})
  local state=tg.vendor_notice(d,d.config(),status,canon.object(),T0)
  t.eq(state.last_code,'TELEGRAM-VPN-WAIT');t.eq(state.known_failures,nil);t.eq(#d.curl_calls,0)
  t.eq(d.files[d.runtime..'/'..tg.NOTICE_FILE],nil,'not marked as told: it waits')
  -- the tunnel comes up: told, and marked
  d.up=true
  state=tg.vendor_notice(d,d.config(),status,canon.object(),T0+60)
  t.eq(state.last_code,'TELEGRAM-DELIVERED');t.eq(d.sent_ok,1)
  t.truthy(d.files[d.runtime..'/'..tg.NOTICE_FILE]~=nil)
end)

t.test('(ii) with a tunnel: both curl calls are bound to the device and pinned to the tunnel-resolved address',function()
  local d=fake();d.up=true
  tg.send_message(d,d.config(),'hello')
  t.eq(#d.curl_calls,2,'one lookup, one message')
  local lookup,message=d.curl_calls[1],d.curl_calls[2]
  local function joined(argv) return table.concat(argv,' ') end
  -- the lookup: DNS over HTTPS to the pinned dns.google address, through the tunnel device
  t.truthy(has(joined(lookup),'--interface wgclient1 --resolve dns.google:443:8.8.8.8'),joined(lookup))
  t.eq(lookup[#lookup],'https://dns.google/resolve?name=api.telegram.org&type=A')
  -- the message: the address the tunnel answered, not the system resolver's
  t.truthy(has(joined(message),'--interface wgclient1 --resolve api.telegram.org:443:149.154.167.220'),joined(message))
  t.truthy(has(joined(message),'--proto =https'));t.truthy(has(joined(message),'--max-redirs 0'));t.truthy(has(joined(message),'-K '))
  t.eq(has(joined(message),'SYNTHETIC'),false,'the token is only in the 0600 config file')
  -- every curl call is pinned (--resolve) and device-bound: none can fall back to the system resolver or to WAN
  for _,argv in ipairs(d.curl_calls) do
    t.truthy(has(joined(argv),'--interface wgclient1'),'bound');t.truthy(has(joined(argv),'--resolve '),'pinned')
  end
  t.eq(next(d.files),nil,'config, payload, body and code files removed')
end)

t.test('(ii) a lookup that fails, answers badly or names a local address sends nothing: TELEGRAM-DNS, no message curl',function()
  for _,answer in ipairs({'{"Status":3}','<html>','{"Status":0,"Answer":[{"type":1,"data":"192.168.1.1"}]}'}) do
    local d=fake();d.up=true
    local exec=d.exec_curl
    d.exec_curl=function(argv,output)
      if string.find(argv[#argv],'dns.google',1,true) then
        d.curl_calls[#d.curl_calls+1]=argv;d.files[output]='200'
        for i,a in ipairs(argv) do if a=='-o' then d.files[argv[i+1]]=answer end end
        return 0
      end
      return exec(argv,output)
    end
    local err=t.raises(tg.send_message,d,d.config(),'hello')
    t.eq(err.code,'TELEGRAM-DNS',answer);t.eq(err.uncertain,false);t.eq(d.sent_ok,0);t.eq(#d.curl_calls,1,'the message curl never ran')
  end
  local d=fake();d.up=true
  d.exec_curl=function(argv,output) d.curl_calls[#d.curl_calls+1]=argv;d.files[output]='000';return 28 end
  t.eq(t.raises(tg.send_message,d,d.config(),'hello').code,'TELEGRAM-DNS')
end)

t.test('(iii) a held report is sent once the tunnel is up (no duplicate, state confirmed)',function()
  local d=fake()
  local saved=canon.object({sent=canon.float(T0-4000)})
  local _,state,sent=tg.deliver(d,canon.object({}),saved,T0)
  t.eq(sent,false);t.eq(#d.curl_calls,0)
  -- still no tunnel when the backoff is over: still waiting
  _,state,sent=tg.deliver(d,canon.object({}),state,T0+tg.WAIT_RETRY+1)
  t.eq(sent,false);t.eq(#d.curl_calls,0);t.eq(state.known_failures,nil)
  -- the tunnel comes up
  d.up=true
  local public,state2,sent2=tg.deliver(d,canon.object({}),state,T0+2*tg.WAIT_RETRY+2)
  t.eq(sent2,true);t.eq(d.sent_ok,1,'exactly one message');t.eq(state2.last_code,'TELEGRAM-DELIVERED')
  t.truthy(state2.period_keys~=nil and state2.period_keys.interval~=nil,'the report is marked as sent')
  t.truthy(public.code==nil or public.code=='TELEGRAM-DELIVERED')
  -- and it is not sent again in the next round
  local _,_,sent3=tg.deliver(d,canon.object({}),state2,T0+2*tg.WAIT_RETRY+3)
  t.eq(sent3,false);t.eq(d.sent_ok,1)
end)

t.test('the telegram_test rpc waits too: not delivered, not uncertain',function()
  local d=fake()
  d.lock=function(fn) return true,fn() end
  local reply=tg.send_test(d)
  t.eq(reply.delivered,false);t.eq(reply.code,'TELEGRAM-VPN-WAIT');t.eq(reply.uncertain,false);t.eq(#d.curl_calls,0)
end)

t.test('the real d.carrier: only a verified route binding carries, the kernel role is only the preference',function()
  local bindings={wg1={device='wgclient1',mark=4096},wg2={device='wgclient2',mark=8192}}
  local d=tg.router({io={},runtime='/run/hv',persist='/etc/hv',send=function() end})
  local files={}
  d.read=function(path) return files[path] end
  d.status=nil
  local probe=require('probe')
  local real=probe.route_binding
  probe.route_binding=function(_,logical) return bindings[logical] or {code='VPN-001'} end
  local ok,err=pcall(function()
    files['/run/hv/status.json']=canon.encode(canon.object({profiles=canon.array({
      canon.object({id='a',interface='wg1',role='source'}),canon.object({id='b',interface='wg2',role='target'})})}))
    t.eq(d.carrier().device,'wgclient1','no pair state: the order of the profiles')
    local data=canon.object({selected_policy=canon.object({role='target'})})
    files['/etc/hv/pair-auto-state.json']=canon.encode(canon.object({data=data,sha256='x'}))
    t.eq(d.carrier().device,'wgclient2','the kernel role is preferred')
    bindings.wg2=nil
    t.eq(d.carrier().device,'wgclient1','its binding is gone: the other tunnel')
    bindings.wg1=nil
    t.eq(d.carrier(),nil,'no valid binding: no carrier')
    files['/run/hv/status.json']='{broken'
    t.eq(d.carrier(),nil,'an unreadable status: no carrier')
    d.status=canon.object({profiles=canon.array({canon.object({id='a',interface='wg1',role='source'})})})
    bindings.wg1={device='wgclient1',mark=4096}
    t.eq(d.carrier().device,'wgclient1','the status of this round wins over the file')
  end)
  probe.route_binding=real
  if not ok then error(err,0) end
end)

t.run()
