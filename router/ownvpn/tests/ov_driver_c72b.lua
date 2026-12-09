-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-72c: the Lua side of the executor-level tests of test_ov_c72.py (B0/B1/B4 gate facts, B3 resolver, B5/B7 kernel read and the
-- firewall feature detection, B6 the stdin file). One JSON case on stdin -> one JSON result on stdout (the shapes of the Python side).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_c72b.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local NULL=json.null
local function nn(v) if v==NULL then return nil end return v end
local E=require('ov_exec')
local out={}

-- a scripted ctx: case.rules = [{argv0, has:[words], stdin_has:[substrings], rc, out, err}], first match wins, default rc 0
local function fake_ctx(rules,calls)
  local function has_all(argv,words)
    for _,w in ipairs(words or {}) do
      local found=false
      for _,a in ipairs(argv) do if a==w then found=true;break end end
      if not found then return false end
    end
    return true
  end
  local ctx={}
  ctx.run=function(_,argv,stdin)
    calls[#calls+1]=argv
    for _,r in ipairs(rules or {}) do
      local ok=argv[1]==r.argv0 and has_all(argv,r.has)
      if ok and r.stdin_has then
        if stdin==nil then ok=false else for _,sub in ipairs(r.stdin_has) do if not string.find(stdin,sub,1,true) then ok=false end end end
      end
      if ok then return r.rc,nn(r.out) or '',nn(r.err) or '' end
    end
    return 0,'',''
  end
  ctx.sleep=function() end
  ctx.clock=function() return ctx.now or 0 end
  ctx.log=function() end
  ctx.boot_id=function() return 'boot-1' end
  ctx.native_resolve=function(_,name) return case.native or {} end
  return ctx
end

if case.cmd=='run' then
  local ctx=E.ctx(case.conf,case.ram,{})
  local rc,o,e=ctx:run(case.argv,case.stdin)
  out.rc=rc;out.out=o;out.err=e
  local left={}
  local p=io.popen("ls -A '"..case.ram.."' 2>/dev/null")
  for l in p:lines() do left[#left+1]=l end
  p:close()
  out.left=left
elseif case.cmd=='detect' then
  local calls={}
  local r=E.detect_fw(fake_ctx(case.rules,calls))
  out.fw=r.fw==nil and NULL or r.fw;out.why=r.why
  out.calls=calls
elseif case.cmd=='resolve' then
  local calls={}
  local ctx=fake_ctx(case.rules,calls)
  out.ips={}
  local f=E.resolver(ctx,case.budget)
  for i,t in ipairs(case.steps) do
    ctx.now=t.now
    out.ips[i]=f(t.name) or NULL
  end
  out.n_calls=#calls
elseif case.cmd=='read_kernel' then
  local calls={}
  local ctx=fake_ctx(case.rules,calls)
  ctx.fw=case.fw
  local r=E.read_kernel(ctx,{channels={},servers={}},{}, {nft_texts={},peers={}})
  out.code=r.code
  out.nft_present=NULL;out.ipt_hooked=NULL
  if r.observed then
    out.nft_present=r.observed.nft_present
    if r.observed.ipt_hooked~=nil then out.ipt_hooked=r.observed.ipt_hooked end
  end
  out.calls=calls
else
  local A=dofile(dir..'/ov_main.lua')
  local said={}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=string.match(tostring(l),'(VPN%-OWN%-%d+)') end)
  local calls={}
  app.ctx.run=fake_ctx(case.rules,calls).run
  app.ctx.sleep=function() end
  app.ctx.boot_id=function() return 'boot-1' end
  app.wan_mtu_read=function() end
  if case.root then app.root=case.root end
  if case.cmd=='status' then
    local lines={}
    app.out=function(l) lines[#lines+1]=l end
    app:cmd_status()
    local st=json.decode(lines[#lines])
    out.fw=st.fw==nil and NULL or st.fw
    local n=0
    for _,a in ipairs(calls) do if a[1]=='nft' and a[2]=='-c' then n=n+1 end end
    out.nft_checks=n
    if case.then_facts then
      app:gate_facts()
      local n2=0
      for _,a in ipairs(calls) do if a[1]=='nft' and a[2]=='-c' then n2=n2+1 end end
      out.nft_checks_after_facts=n2
    end
  elseif case.cmd=='facts' then
    local f=app:gate_facts()
    out.auto_on=f.auto_on==nil and NULL or f.auto_on
    out.setting=f.setting==nil and NULL or f.setting
    out.mark=f.mark
    if f.tools.fw==false then out.fw=NULL else out.fw=f.tools.fw end
    out.unread=f.unread
    out.said=said
    local n=0
    for _,a in ipairs(calls) do if a[1]=='nft' and a[2]=='-c' then n=n+1 end end
    out.nft_checks=n
    if case.again then
      app:gate_facts()
      local n2=0
      for _,a in ipairs(calls) do if a[1]=='nft' and a[2]=='-c' then n2=n2+1 end end
      out.nft_checks_after_second=n2
    end
  end
end
print(json.encode(out))
