-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-102: the Lua side of test_ov_enable102.py. One JSON case on stdin -> one JSON answer on stdout; the stubs are those of run_py.
--   enable {conf, ram, case, model}: App:cmd_enable with every WireGuard member silent (or one live) -> the OpenVPN try after the hand-off
--   kick   {conf, ram, kicks, model}: App:cmd_server of the owner -> the WireGuard handshake kick of a member that does not carry
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_enable102.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local P=require('ov_plan')
local O=require('ov_ovpn')
local codes=require('ov_codes')
local function C(k) return codes.code(k) end
local function nul(v) if v==nil then return json.null end;return v end
local function fields(line)
  local out={}
  local first=true
  for part in string.gmatch(line,'%S+') do
    if first then first=false
    else
      local k,v=string.match(part,'^([^=]+)=(.*)$')
      if k then out[k]=v end
    end
  end
  return out
end
local function head(line) return string.match(line,'^(%S+)') end

if case.op=='enable' then
  local c=case.case
  local lines,kinds,order,restores,seen={},{},{},{},{}
  local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  for k,v in pairs(c.settings or {}) do a.settings[k]=v end
  if c.confirm==nil then a.confirm_daemon=true else a.confirm_daemon=c.confirm end
  local clk,nsleep=1000.0,0
  local logins={}
  a.ctx.clock=function() return clk end
  a.ctx.boot_id=function() return 'b1' end
  local function login()
    logins[#logins+1]=clk
    E.write_json(a:p('ovpn-logins.json'),O.logins_file(logins,'b1',clk,{}),false)
  end
  a.ctx.sleep=function(_,s)
    nsleep=nsleep+1
    clk=clk+s
    if nsleep==1 then
      local en=E.read_json(a:r('enable.json'))
      seen[#seen+1]={en.code,nul(en.ovpn),en.wait,en.hosts,a:mode()}
    end
    for _,act in ipairs((c.ev or {})[tostring(nsleep)] or {}) do
      if act=='login' then login()
      elseif act=='egress' then
        E.write_json(a:r('egress.json'),{v=1,up=clk,devs={{dev='ovo1',tunnel='v1',role='pair',ok=clk}}},false)
      elseif act=='off' then
        a:set_mode('restoring')
        E.write_json(a:r('enable.json'),{code=C('OWN-ENABLE-CANCELLED'),t=1},false)
      elseif act=='returned' then
        a:set_mode('restoring')
      end
    end
  end
  a.mode_allowed=function() return {ok=true} end
  a.gate=function() return {ok=true,reasons={}} end
  a.model=function(self) return E.read_json(self:p('model.json')) end
  a.gl_backup_read=function() return nil end
  a.gl_backup=function() return {} end
  a.gl_backup_write=function() return true end
  local nop=function() end
  a.records_stale,a.gl_before_write,a.boot_notes,a.wan_mtu_read,a.walk_clear=nop,nop,nop,nop,nop
  a.gl_backup_retire=function() order[#order+1]='retire' end
  a.stale_devs_drop=function() return {} end
  a.lanes_sync=nop
  a.dns_ensure=nop
  a.want=function(_,m)
    local pair
    for _,x in ipairs(m.channels) do if x.role=='pair' then pair=x.active end end
    return {links={},peers={},routes={},rules={},owned={},lanes={},pair=pair}
  end
  a.enable_claim=function(self) self:set_mode('enabling');return nil end
  a.converge=function(_,m,desired,kind,fail_closed,async_devs,hs)
    kinds[#kinds+1]={kind,fail_closed~=false,nul(desired.pair)}
    if kind~='boot-pair' then return {phase='COMMITTED',waited={}} end
    clk=clk+12
    local ch,t
    for _,x in ipairs(m.channels) do if x.role=='pair' then ch=x;break end end
    for _,x in ipairs(m.tunnels) do if x.id==ch.active then t=x end end
    for _,s in ipairs(c.live or {}) do if s==t.active then return {phase='COMMITTED',waited={{t.dev,3,true}}} end end
    return {phase='ROLLED-BACK',waited={{t.dev,hs,false}}}
  end
  a.gl_ovpn_read=function() order[#order+1]='gl_ovpn_read';return nil end
  a.gl_cool_write=function() order[#order+1]='gl_cool_write' end
  a.full=function(_,b) return b end
  a.daemon_start=function(self)
    order[#order+1]='daemon_start:'..self:mode()
    if c.start_login then login() end
    return true,nil
  end
  a.lock=function() order[#order+1]='lock';return true end
  a.unlock=function() order[#order+1]='unlock' end
  a.restore=function(self,reason) restores[#restores+1]=reason;self:set_mode('off');return C('OWN-RESTORED') end
  E.apply=function() order[#order+1]='gl-off:'..a:mode();return {phase='COMMITTED'} end
  P.gl_off_steps=function() return {steps={}} end
  P.gl_full=function() return false end
  P.gl_taken=function() return {} end
  a:save_model(case.model)
  local code=a:cmd_enable()
  local m=E.read_json(a:p('model.json'))
  local active
  for _,x in ipairs(m.channels) do if x.role=='pair' then active=x.active end end
  local said={}
  for _,l in ipairs(lines) do
    local h=head(l)
    if h==C('OWN-ENABLE-OVPN') or h==C('OWN-ENABLE-ABORTED') or h==C('OWN-ENABLED') then said[#said+1]={h,fields(l)} end
  end
  local nov=0
  for _ in pairs(a.ov or {}) do nov=nov+1 end
  print(json.encode({code=code,kinds=kinds,order=order,restores=restores,seen=seen,mode=a:mode(),active=active,said=said,ov=nov,clock=clk}))
  return
end

if case.op=='kick' then
  local out={}
  for i,k in ipairs(case.kicks) do
    local lines,runs={},{}
    local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
    a:set_mode('on')
    a:save_model(case.model)
    a.want=function() return {} end
    a.converge=function() return {phase=k[3],waited={},code=C('OWN-PLAN-READY')} end
    a.proof_outcome=function() end
    a.ctx.run=function(_,argv) runs[#runs+1]=argv;return 0,'','' end
    a:cmd_server(k[1],k[2])
    local kicks,sh={},{}
    for _,l in ipairs(lines) do if head(l)==C('OWN-WG-KICK') then kicks[#kicks+1]=fields(l) end end
    for _,r in ipairs(runs) do if r[1]=='sh' and r[2]=='-c' then sh[#sh+1]=r end end
    out[i]={kicks=kicks,runs=sh}
  end
  print(json.encode(out))
  return
end
error('unknown op '..tostring(case.op))
