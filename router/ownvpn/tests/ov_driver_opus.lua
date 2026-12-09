-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, Opus review 22.11 (OP-H1, OP-M3..M7, OP-L2..L5): the Lua side of test_ov_opus.py. One JSON case on stdin
-- -> one JSON result on stdout (same shapes as run_py there).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_opus.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local NULL=json.null
local function nn(v) if v==NULL then return nil end return v end
local E=require('ov_exec')
local A=dofile(dir..'/ov_main.lua')

local out={}
local errs={}
io.stderr={write=function(_,s) errs[#errs+1]=s end}  -- the daemon's pcall reports a swallowed error here
local clock={t=nn(case.clock0) or 1000}
local calls={}

-- answers by the first argv words ([word1, word2|null, rc, out], ...); everything else answers 0
local function runner(answers)
  return function(_,argv)
    calls[#calls+1]=table.concat(argv,' ')
    for _,a in ipairs(nn(answers) or {}) do
      if argv[1]==a[1] and (nn(a[2])==nil or argv[#argv]==a[2] or argv[2]==a[2] or argv[3]==a[2]) then
        return a[3],nn(a[4]) or '',''
      end
    end
    return 0,'',''
  end
end

local function write(path,data)
  local f=assert(io.open(path,'wb'));f:write(type(data)=='string' and data or json.encode(data));f:close()
end
local function exists(path) local f=io.open(path,'rb');if f then f:close();return true end;return false end
local function names(d)
  local o={}
  local p=io.popen("ls -A '"..d.."' 2>/dev/null")
  for l in p:lines() do if not l:match('^%.') then o[#o+1]=l end end
  p:close();table.sort(o)
  return o
end

local function new_app(c)
  local said={}
  local app=A.new(c.conf,c.ram,function(l) said[#said+1]=string.match(tostring(l),'(VPN%-OWN%-%d+)') end)
  app.root=''
  app.ctx.run=runner(c.answers)
  app.ctx.sleep=function(_,s) clock.t=clock.t+(s or 0) end
  app.ctx.clock=function() return clock.t end
  app.wan_mtu_read=function() end
  app.dns_stop=function() end
  app.ovpn_down=function() end
  return app,said
end

local function seed(c)
  for name,data in pairs(nn(c.conf_files) or {}) do write(c.conf..'/'..name,data) end
  for name,data in pairs(nn(c.ram_files) or {}) do write(c.ram..'/'..name,data) end
  for _,d in ipairs(nn(c.ram_dirs) or {}) do os.execute("mkdir -p '"..c.ram.."/"..d.."'") end
end

if case.cmd=='route' then
  local ctx={run=runner(case.answers)}
  out.proof=E.gl_route_proof(ctx,case.ifaces,case.any_of,case.final==true,case.late==true) or NULL
elseif case.cmd=='settings' then
  seed(case)
  local app=new_app(case)
  local n=0
  for _ in pairs(app.settings.netwd) do n=n+1 end
  out.keys=n;out.enabled=app.settings.netwd.enabled==true;out.freeze=app.settings.netwd.freeze or NULL
elseif case.cmd=='mode' then
  seed(case)
  local app=new_app(case)
  out.mode=app:mode()
elseif case.cmd=='flow' then
  -- a sequence of App commands on one app: restore / cmd_boot / cmd_early / cmd_recover / guard_lift ...
  seed(case)
  local app,said=new_app(case)
  app.kernel=function() return {observed={}} end
  app.want=function() return {links={},peers={},routes={},rules={},owned={'ovw1'},lanes={}} end
  app.converge=function() return {phase='COMMITTED'} end
  out.steps={}
  for i,st in ipairs(case.steps) do
    if nn(st.advance) then clock.t=clock.t+st.advance end
    if nn(st.answers) then app.ctx.run=runner(st.answers) end
    local ok,r=pcall(app[st.cmd],app,unpack(nn(st.args) or {}))
    out.steps[i]={ok=ok,ret=r==nil and NULL or r,mode=app:mode()}
    if st.cmd=='restore' then
      local j=E.read_json(app.conf..'/gl-journal.json')
      out.steps[i].phase=(type(j)=='table' and type(j.journal)=='table') and j.journal.phase or NULL
    end
  end
  out.said=said
  out.calls=calls
  out.conf=names(case.conf);out.ram=names(case.ram)
elseif case.cmd=='tick_frozen' then
  seed(case)
  local app,said=new_app(case)
  local i=0
  app.mode_allowed=function() return {ok=true} end
  app.gate=function()
    i=i+1
    local g=case.gates[math.min(i,#case.gates)]
    return {ok=g.ok,code=g.reasons[1] or 'VPN-OWN-050',reasons=g.reasons,unread={}}
  end
  app.restore=function(_,why) return case.restore_code end
  -- A81-01 (b): a frozen tick still reads the kernel (the safety self-check runs first): a healthy read; steering = lanes_sync
  app.kernel=function() return {code='VPN-OWN-015',observed={nft_present=true,links={},rules={},blackholes={}},handshakes={}} end
  app.fw_backend=function() return 'nft' end
  app.committed=function() return nil end
  app.want=function() return {} end
  app.settings_changed=function() return false end
  app.lanes_sync=function() error('steering') end
  out.steps={}
  for k,adv in ipairs(case.advances) do
    clock.t=clock.t+adv
    local ok,r=pcall(app.cmd_tick,app)
    local s=ok and (r==nil and NULL or r) or (tostring(r):find('steering') and 'steering' or tostring(r))
    out.steps[k]={ret=s,frozen=app.frozen==true}
  end
  out.said=said
elseif case.cmd=='netwd' then
  seed(case)
  local app,said=new_app(case)
  app.settings.netwd=nn(case.cfg) or {}
  out.steps={}
  for k,smp in ipairs(case.samples) do
    local v=app:netwd_tick(smp)
    out.steps[k]=v and {code=v.code,reboot=v.reboot,reason=v.reason,history=v.history or NULL} or NULL
  end
  out.said=said;out.calls=calls;out.conf=names(case.conf)
  local f=io.open(case.conf..'/netwd.json','rb')
  if f then out.netwd=f:read('*a');f:close() else out.netwd=NULL end
elseif case.cmd=='spawn_fail' then
  seed(case)
  local app,said=new_app(case)
  app.op_id='op1'
  write(case.ram..'/enable-op.json',{id='op1',t=1})
  local orig=os.execute
  os.execute=function(c) if tostring(c):find('</dev/null',1,true) then return 1 end return orig(c) end
  local ok,r=pcall(app.spawn_start,app)
  os.execute=orig
  out.code=r;out.op_left=exists(case.ram..'/enable-op.json');out.said=said
end
out.errs=errs
io.write(json.encode(out),string.char(10))
