-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-73: the Lua side of test_ov_n73.py (OpenVPN without the management interface). One JSON case on stdin -> one JSON
-- answer on stdout: the pure cases (caps, run check, argv, auth file text, log verdicts, backoff), the executor over FakeIO,
-- caps() over scripted answers, the import with a binary that cannot run; op 'proc' = the real ProcNM over a fake openvpn.
-- usage: lua5.1 ov_driver_n73.lua <router/ownvpn>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local N=require('ov_ovnm')
local R=require('ov_ovrun')
local I=require('ov_import')
local codes=require('ov_codes')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function nul(v) if v==nil then return json.null end;return v end
local case=strip(json.decode(io.read('*a')))

if case.op=='app' then  -- a12-73: the status with a lane carried by OpenVPN, the RPC mark for the Python fallback
  local A=dofile(arg[1]..'/../files/usr/lib/homensai-ov/lua/ov_main.lua')
  local lines={}
  local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  app.root=case.root
  app.ctx.run=function() return 1,'','' end
  local ok,err=pcall(function() app:cmd_status() end)
  local st=ok and json.decode(lines[#lines]) or nil
  local ans=app:rpc('ownvpn','{"action":"enable"}')
  local f=io.open(case.ram..'/rpc-lua.json','rb')
  local mark=f and json.decode(f:read('*a')) or nil
  if f then f:close() end
  print(json.encode({ok=ok,err=nul(not ok and tostring(err) or nil),lanes=st and st.lanes or json.null,
    channels=st and st.channels or json.null,rpc=json.decode(ans),mark=nul(mark)}))
  return
end

if case.op=='proc' then
  local p=R.ProcNM(case.entry,0,'ovo1',case.run_dir,case.secret)
  local t0=R.now()
  local err=p:start()
  local took=R.now()-t0
  local mode,authtext,cmd
  if err==nil then
    local f=io.popen("stat -c %a '"..case.run_dir.."/auth'")
    mode=(f:read('*a') or ''):gsub('%s+$','');f:close()
    local g=io.open(case.run_dir..'/auth','rb');authtext=g:read('*a');g:close()
    -- a12-85 (release CI a1284, a loaded runner): right after the spawn the cmdline may still be the parent's or empty (execve) - a
    -- bounded poll (<= 5 s) until the fake openvpn script itself runs, then the same checks (see py exec_cmdline)
    local until_=R.now()+5
    repeat
      local h=io.open('/proc/'..p.pid..'/cmdline','rb')
      cmd=h and h:read('*a') or '';if h then h:close() end
      if string.find(cmd,'/openvpn\0',1,true) or R.now()>=until_ then break end
      R.sleep(0.02)
    until false
  end
  local st,v
  local stop=R.now()+5
  while R.now()<stop do
    st,v=p:poll_connected()
    if st~='pending' then break end
    R.sleep(0.1)
  end
  local exited,waited=p:stop()
  local gone=io.open(case.run_dir..'/out.log','rb')==nil
  print(json.encode({err=nul(err),took=took,auth_mode=nul(mode),auth=nul(authtext),cmd=cmd or '',state=st,
    code=nul(v and v.code),why=nul(v and v.why),exited=exited,waited=waited,gone=gone}))
  return
end

local out={caps_of={},run_check={},option_of={},probe_argv={},auth_text={},logs={},backoff={},tunnels={},caps={},imports={}}
for i,c in ipairs(case.caps_in) do out.caps_of[i]=N.caps_of(c[1],c[2]) end
for i,c in ipairs(case.run_in) do local a,b=N.run_check(c[1],c[2]);out.run_check[i]={a,nul(b)} end
local GL411=case.caps_in[1][2]
for i,x in ipairs({GL411,'Options error: Unrecognized option or missing or extra parameter(s) in [CMD-LINE]:1: data-ciphers (2.4.7)\n',
  'no option here','[CMD-LINE]:12: tls-crypt-v2 (2.5)'}) do out.option_of[i]=N.option_of(x) end
local sp=N.probe_spec()
local function with(t,k,v) local o={};for a,b in pairs(t) do o[a]=b end;o[k]=v;return o end
out.argv=N.argv(with(sp,'dev','ovo3'),'/var/run/homensai-ov/ovpn/ovo3/')
local _,bad=N.argv(with(sp,'host','x'),'/var/run/homensai-ov/ovpn/ovo3')
out.argv_bad=bad
out.probe_argv={N.probe_argv('nomgmt','/var/run/homensai-ov/ovpn/probe'),N.probe_argv('mgmt','/var/run/homensai-ov/ovpn/probe')}
local long=string.rep('x',257)
for i,c in ipairs({{'user1','pass word'},{'a\nb','p'},{'u',''},{nil,'p'},{'u',long}}) do
  local a,b=N.auth_text(c[1],c[2]);out.auth_text[i]={nul(a),nul(b)}
end
local gone={}
for _,g in ipairs(case.gone) do gone[g]=true end
for name,lines in pairs(case.logs) do
  local s=N.session('10.31.0.2',1231)
  local res={}
  for i,ln in ipairs(lines) do
    if case.stop_after[name]==i-1 then s=N.stopping(s) end
    local v
    s,v=N.line(s,ln)
    res[i]=nul(v)
  end
  if gone[name] then local v;s,v=N.gone(s);res[#lines+1]=nul(v) end
  out.logs[name]=res
end
for i,n in ipairs({0,1,2,3,6,7,99}) do out.backoff[i]=N.backoff_wait(n) end

for i,c in ipairs(case.tunnels) do
  local io_=R.FakeIO(c.script)
  local t=R.Tunnel(case.entry,case.table,nil,case.run,case.target,nil,io_,{stops={rules={ovpn_login_gap=false,ovpn_unclean_pause=false}}})  -- a12-82 (see py)
  local res={}
  for j,op in ipairs(c.ops) do
    if op[1]=='switch' then res[j]=t:switch(op[2],false)
    elseif op[1]=='begin' then res[j]=t:begin(op[2],op[3])
    elseif op[1]=='poll' then res[j]=nul(t:poll(op[2]))
    elseif op[1]=='preset_errs' then t.errs={op[2],op[3]};res[j]=json.null
    elseif op[1]=='errs' then res[j]={t.errs[1],nul(t.errs[2])} end
  end
  out.tunnels[i]={out=res,trace=io_.trace,held=(t.st or {}).held,bad=nul(t.bad)}
end

for name,answers in pairs(case.caps_runs) do
  local calls,k={},0
  local c=R.caps(function(argv)
    calls[#calls+1]=argv[#argv]=='--version' and argv[2]=='--management' and #argv==5
    k=k+1
    local a=answers[k]
    if a then return a[1],a[2] end
    return 1,''
  end,'/var/run/homensai-ov/ovpn/probe')
  c.launch=nul(c.launch);c.version=nul(c.version)
  out.caps[name]={caps=c,calls=calls}
end

local function C(key) return codes.code(key) end
for i,unrun in ipairs({false,'options:data-ciphers'}) do
  local m,s=I.import_gl(case.import_in,unrun and {ovpn_unrunnable=unrun} or nil)
  local ov,ch,notes,sec={},{},{},{}
  for j,e in ipairs(m.openvpn) do ov[j]={id=nul(e.id),kind=nul(e.kind),code=nul(e.code),reason=nul(e.reason)} end
  for j,c in ipairs(m.channels) do ch[j]=c.members end
  for _,n in ipairs(m.notes) do
    if n.code==C('OWN-OVPN-UNRUNNABLE') or n.code==C('OWN-OVPN-DEFERRED') then notes[#notes+1]=n end
  end
  for k2 in pairs(s) do if k2:sub(1,5)=='ovpn:' then sec[#sec+1]=k2 end end
  table.sort(sec)
  out.imports[i]={openvpn=ov,channels=ch,notes=notes,secrets=sec}
end
io.write(json.encode(out))
