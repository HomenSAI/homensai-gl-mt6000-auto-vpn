-- a12-19 free route behaviour: the Lua twin replays tests/lane_free_cases.json (generated from the Python twin).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local F=require('lane_free')
local D=require('lane_dispatch')
local A=require('lane_apply')
local NULL=canon.null
local function read_file(p) local f=assert(io.open(p,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../lane_free_cases.json'))
local NOW=1762700000
local NL=string.char(10)
local function same(a,e,name) local x,y=canon.encode(a==nil and NULL or a),canon.encode(e);if x~=y then error(name..NL..'  got    '..x..NL..'  expect '..y,0) end end
local function plain(v) if v==NULL then return nil end;return v end

t.test('decide: the free route path (shared)',function()
  for _,c in ipairs(CASES.decide) do
    local d,m=D.decide(c.view,c.settings,c.ctx,NOW,plain(c.memory),7001)
    same(d,c.expect,c.name);same(m,c.expect_memory,c.name..' memory')
  end
end)
t.test('decide_all: level 2 decision only (shared)',function()
  for _,c in ipairs(CASES.all) do local d=D.decide_all(c.view,c.settings,c.ctx,NOW,nil);same(d,c.expect,c.name) end
end)
t.test('request row and journal context (shared)',function()
  for i,c in ipairs(CASES.request) do same(A.request(c.decision,NOW+1),c.expect,'request '..i) end
  for _,c in ipairs(CASES.context) do same(A.journal_context(c.rec,7001,c.now),c.expect,c.name) end
end)
t.test('settings, pool, verdict, argv, texts (shared)',function()
  for i,c in ipairs(CASES.settings) do same(canon.object(F.free_settings(plain(c.settings),c.lane)),c.expect,'settings '..i) end
  for i,c in ipairs(CASES.pool) do
    local p=F.pool_of(plain(c.lanes),c.lane)
    same(canon.object({wireguard=canon.array(p.wireguard),openvpn=canon.array(p.openvpn)}),c.expect,'pool '..i)
  end
  for _,c in ipairs(CASES.verdict) do same(canon.object(F.check_verdict(plain(c.text))),c.expect,c.name) end
  for i,c in ipairs(CASES.argv) do local a=F.check_argv(plain(c.url),plain(c.device));same(a and canon.array(a) or nil,c.expect,'argv '..i) end
  for i,c in ipairs(CASES.texts) do
    local chk=plain(c.check);local ln=plain(c.line)
    t.eq(F.log_line(c.lane,c.change,ln,chk),c.log,'log '..i)
    t.eq(F.telegram_text(c.lane,c.purpose,c.change,ln,'ru'),c.ru,'ru '..i);t.eq(F.telegram_text(c.lane,c.purpose,c.change,ln,'en'),c.en,'en '..i)
    t.eq(F.telegram_text(c.lane,c.purpose,c.change,ln,nil),c.both,'both '..i)
  end
end)
t.test('after_apply worlds (shared)',function()
  for _,w in ipairs(CASES.after) do
    local calls=canon.array({})
    local io_={runtime='/run',read=function(p) return plain(w.files[p]) end,exec=function(argv,seconds)
      calls[#calls+1]=canon.array(argv);if w.exec==NULL then error('no curl') end;return 0,w.exec end}
    local rec,line=F.after_apply(io_,w.done,w.row,w.verify)
    same(canon.object({rec=rec,line=line==nil and NULL or line,argv=calls}),w.expect,w.name)
  end
end)
t.test('name_purposes: the wizard name in the lanes view (shared)',function()
  for i,c in ipairs(CASES.purposes) do
    local v=plain(c.view)
    if type(v)=='table' then v=canon.decode(canon.encode(v)) end
    same(F.name_purposes(v,c.settings) or NULL,c.expect,'purposes '..i)
  end
end)
t.test('Telegram: one message per lane country change (telegram.lane_country_notice)',function()
  package.path=t.here..'/stubs/?.lua;'..package.path
  local telegram=require('telegram')
  local sent={}
  local d={runtime='/run/homensai-vpn',persist='/persist',files={}}
  function d.read(p) return d.files[p] end
  function d.write(p,x) d.files[p]=x end
  function d.remove(p) d.files[p]=nil end
  function d.is_link() return false end
  function d.lock(fn) return true,fn() end
  function d.language() return 'en' end
  function d.send(config,text) sent[#sent+1]=text end
  local change=canon.object({from='DE',to='PL'})
  d.status=canon.object({lanes=canon.object({apply=canon.object({phase='DONE',lane_id=7001,time=NOW,country_change=change,server_line='WireGuard · Poland · 185.12.34.66 (10_6)'})})})
  local s=telegram.lane_country_notice(d,canon.object(),canon.object(),1)
  t.eq(#sent,1)
  t.eq(sent[1],'HomenSAI Auto VPN: lane 7001: the exit country changed DE → PL (own server unavailable)'..NL..'Server: WireGuard · Poland · 185.12.34.66 (10_6)'..NL..'Code LANE-COUNTRY-CHANGED.')
  telegram.lane_country_notice(d,canon.object(),s,2);t.eq(#sent,1,'once')
  t.truthy(telegram.valid(s),'ledger valid')
  d.status=canon.object({lanes=canon.object({apply=canon.object({phase='ROLLED-BACK',lane_id=7001,time=NOW,country_change=change})})})
  telegram.lane_country_notice(d,canon.object(),canon.object(),3);t.eq(#sent,1,'not DONE: nothing')
end)
t.run()
