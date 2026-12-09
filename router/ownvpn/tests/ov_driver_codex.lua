-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, Codex review 22.11 (H2-H6, M3-M6): the Lua side of test_ov_codex.py. One JSON case on stdin ->
-- one JSON result on stdout. Loads ov_main.lua's App through the test hook OV_MAIN_LIB=1 (no main) and replaces the
-- kernel / executor parts named in case.stubs exactly like the Python side (run_py in test_ov_codex.py).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_codex.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local NULL=json.null
local function nn(v) if v==NULL then return nil end return v end

local out={calls={},applies={}}
if case.cmd=='exit_code' then
  local r={}
  for i,v in ipairs(case.values) do r[i]=E.exit_code(nn(v)) end
  out.code=r
  io.write(json.encode(out),'\n')
  return
end
if case.cmd=='verify' then
  local v=require('ov_proof').verify(case.server,case.text)
  out.code=v.code;out.reason=v.reason or NULL;out.proof_ok=v.ok
  io.write(json.encode(out),'\n')
  return
end

local app=A.new(case.conf,case.ram,function() end)
app.root=nn(case.root) or ''
local st=nn(case.stubs) or {}
if not case.real_run then
  app.ctx.run=function(_,argv)
    out.calls[#out.calls+1]=argv
    for _,x in ipairs(nn(st.run_rc) or {}) do if argv[1]==x[1] then return x[2],nn(x[3]) or '','' end end
    return 0,'',''
  end
end
app.ctx.sleep=function() end
if st.routing~=nil then E.routing_killswitch=function() return st.routing end end
if st.converge~=nil then app.converge=function() out.converged=true;return {phase=st.converge} end end
if st.observed~=nil then
  app.kernel=function()
    if st.observed==false then return {observed=nil,code='VPN-OWN-001'} end
    return {observed=st.observed}
  end
end
if st.want then
  app.want=function() return {links={},peers={},routes={},rules={},owned={'ovw1'},lanes={}} end
end
if st.apply~=nil then
  local i=0
  E.apply=function(ctx,plan,target,prev,path,kind)
    i=i+1
    out.applies[#out.applies+1]=kind
    local r=st.apply[i] or st.apply[#st.apply]
    return {phase=r.phase,code=nn(r.code) or 'VPN-OWN-016',failed=nn(r.failed),waited={}}
  end
end
if st.enable~=nil then
  app.gate=function() return {ok=true,reasons={}} end
  app.bring_up=function() return st.enable.bring_up~=false end
  app.dns_ensure=function() end
  app.wan_mtu_read=function() end
  app.boot_notes=function() end
  app.gl_backup=function() return st.enable.fresh end
end
app.dns_stop=function() end
app.ovpn_down=function() end
for k,v in pairs(nn(case.set) or {}) do app[k]=v end

local ok,r1,r2
if case.cmd=='lines' then
  ok=true
  for i=1,500 do app.ctx:log('VPN-OWN-015',{{'i',i}}) end
  local first=#app.ctx.lines
  app.ctx.lines_max=0
  for i=1,10 do app.ctx:log('VPN-OWN-015',{{'i',i}}) end
  r1=first;r2=#app.ctx.lines
elseif case.cmd=='run_cap' then
  ok=true
  local rc,o=app.ctx:run(case.argv,nil,nn(case.max))
  r1=rc;r2=#o
else
  ok,r1,r2=pcall(app[case.cmd],app,unpack(nn(case.args) or {}))
end
out.ok=ok
out.code=r1==nil and NULL or r1
out.extra=r2==nil and NULL or r2
out.mode=app:mode()
io.write(json.encode(out),'\n')
