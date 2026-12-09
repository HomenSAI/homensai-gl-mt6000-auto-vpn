-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 nanohigh: the Lua side of test_ov_nanohigh111.py (the App steps; the pure calls go through ov_driver_srv.lua). One JSON case on
-- stdin -> one JSON answer on stdout; the stubs are those of the py side.
--   guard   {conf, ram, model, observed, fw}: App:flash_ro_guard -> {got, n (rearms)}                                        (H07)
--   idle    {conf, ram}: App:flash_ro_idle with mode enabling, one release round -> {order}                                    (H07)
--   nospace {conf, ram}: App:heartbeat on a full tmpfs / another error, App:tick_nospace twice -> {hb_full, hb_other, said}  (H13)
--   enable  {conf, ram, case, model}: App:cmd_enable, every WireGuard member silent, gl-off fails / the daemon dead          (H17)
--   w600    {dir}: ov_ovrun.write600 written / a write failing / a close failing -> {ok, text, full, close}                   (H38)
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_nanohigh111.lua <dir of the module's lua files>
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
local function nul(v) if v==nil then return json.null end;return v end
local E=require('ov_exec')
local codes=require('ov_codes')
local function C(k) return codes.code(k) end

if case.op=='w600' then
  local R=require('ov_ovrun')
  local p=case.dir..'/auth'
  local ok=R.write600(p,'user\npass\n')
  local f=io.open(p,'rb');local text=f:read('*a');f:close()
  local real=io.open
  io.open=function(path,mode)
    if path==case.dir..'/full' then return {write=function() return nil,'No space left on device' end,close=function() return true end} end
    if path==case.dir..'/close' then return {write=function(self) return self end,close=function() return nil,'No space left on device' end} end
    return real(path,mode)
  end
  local full=R.write600(case.dir..'/full','x')
  local close=R.write600(case.dir..'/close','x')
  io.open=real
  print(json.encode({ok=ok,text=text,full=full,close=close}))
  return
end

local A=dofile(dir..'/ov_main.lua')

if case.op=='guard' then
  local a=A.new(case.conf,case.ram,function() end)
  a:save_model(case.model)
  local n=0
  a.kernel=function() return {observed=case.observed} end
  a.fw_backend=function() return case.fw end
  a.killswitch_rearm=function() n=n+1;return true end
  print(json.encode({got=nul(a:flash_ro_guard()),n=n}))
  return
end

if case.op=='idle' then
  local a=A.new(case.conf,case.ram,function() end)
  E.write_json(a:p('mode.json'),{mode='enabling'},false)
  local order={}
  a.heartbeat=function() end
  a.lock=function() order[#order+1]='lock';return true end
  a.unlock=function() order[#order+1]='unlock' end
  a.flash_ro_release=function(_,by) order[#order+1]='release:'..by end
  a.flash_ro_guard=function() order[#order+1]='guard' end
  a.ctx.sleep=function() order[#order+1]='sleep';error('stop-here',0) end
  pcall(a.flash_ro_idle,a)
  print(json.encode({order=order}))
  return
end

if case.op=='nospace' then
  local lines={}
  local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  local real=E.write_json
  E.write_json=function() error('write failed: No space left on device',0) end
  local hb_full=pcall(a.heartbeat,a,true)
  E.write_json=function() error('/x/heartbeat.json: Permission denied',0) end
  local hb_other=pcall(a.heartbeat,a,true)
  E.write_json=real
  a:tick_nospace();a:tick_nospace()
  local said={}
  for _,l in ipairs(lines) do said[#said+1]=string.match(l,'^(%S+)') end
  print(json.encode({hb_full=hb_full,hb_other=hb_other,said=said}))
  return
end

if case.op=='enable' then
  local c=case.case
  local restores={}
  local a=A.new(case.conf,case.ram,function() end)
  a.confirm_daemon=true
  local clk=1000.0
  a.ctx.clock=function() return clk end
  a.ctx.boot_id=function() return 'b1' end
  a.ctx.sleep=function(_,s) clk=clk+s end
  a.mode_allowed=function() return {ok=true} end
  a.gate=function() return {ok=true,reasons={}} end
  a.model=function(self) return E.read_json(self:p('model.json')) end
  a.gl_backup_read=function() return nil end
  a.gl_backup=function() return {} end
  a.gl_backup_write=function() return true end
  local nop=function() end
  a.records_stale,a.gl_before_write,a.boot_notes,a.wan_mtu_read,a.walk_clear=nop,nop,nop,nop,nop
  a.gl_backup_retire=nop
  a.stale_devs_drop=function() return {} end
  a.lanes_sync=nop
  a.dns_ensure=nop
  a.want=function() return {links={},peers={},routes={},rules={},owned={},lanes={}} end
  a.enable_claim=function(self) self:set_mode('enabling');return nil end
  a.converge=function(_,m,desired,kind,fail_closed,async_devs,hs)
    if kind~='boot-pair' then return {phase='COMMITTED',waited={}} end
    local ch,t
    for _,x in ipairs(m.channels) do if x.role=='pair' then ch=x;break end end
    for _,x in ipairs(m.tunnels) do if x.id==ch.active then t=x end end
    return {phase='ROLLED-BACK',waited={{t.dev,hs,false}}}
  end
  a.gl_ovpn_read=function() return nil end
  a.gl_cool_write=nop
  a.full=function(_,b) return b end
  a.restore=function(self,reason) restores[#restores+1]=reason;self:set_mode('off');return C('OWN-RESTORED') end
  a.daemon_start=function(self) self:restore('enable-daemon-dead');return false,C('OWN-DAEMON-DEAD') end
  a.locked=true  -- main() holds the module lock for the enable
  a.lock=function(self) self.locked=true;return true end
  a.unlock=function(self) self.locked=false end
  local P=require('ov_plan')
  E.apply=function() return {phase=c=='gl-off-fails' and 'ROLLED-BACK' or 'COMMITTED',code=C('OWN-JOURNAL-ROLLED-BACK')} end
  P.gl_off_steps=function() return {steps={}} end
  P.gl_full=function() return false end
  P.gl_taken=function() return {} end
  a:save_model(case.model)
  local code=a:cmd_enable()
  local m=E.read_json(a:p('model.json'))
  local active
  for _,x in ipairs(m.channels) do if x.role=='pair' then active=x.active end end
  print(json.encode({code=code,mode=a:mode(),restores=restores,active=active}))
  return
end
error('unknown op '..tostring(case.op))
