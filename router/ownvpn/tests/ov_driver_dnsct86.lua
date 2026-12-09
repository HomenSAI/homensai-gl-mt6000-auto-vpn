-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-86: the Lua side of test_ov_dnsct85.py Fallback (the original-port DNS deny is optional: an nft without the ct match).
-- One JSON case on stdin -> one JSON result on stdout (the shapes of the Python side).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_dnsct86.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local NULL=json.null
local function nn(v) if v==NULL then return nil end return v end
local E=require('ov_exec')
local out={}

-- a scripted run: case.rules = [{argv0, has:[words], stdin_has:[substrings], rc, out, err}], first match wins, default rc 0
local function fake_run(rules,calls)
  local function has_all(argv,words)
    for _,w in ipairs(words or {}) do
      local found=false
      for _,a in ipairs(argv) do if a==w then found=true;break end end
      if not found then return false end
    end
    return true
  end
  return function(_,argv,stdin)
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
end
local function checks(calls)
  local n=0
  for _,a in ipairs(calls) do if a[1]=='nft' and a[2]=='-c' then n=n+1 end end
  return n
end

if case.cmd=='converge' then  -- a12-89 F88-05: App:converge of case.desired over an empty kernel; nft -f refuses by case.rules
  local A=dofile(dir..'/ov_main.lua')
  local said={}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=string.match(tostring(l),'(VPN%-OWN%-%d+)') end)
  local calls,loads={},{}
  local run=fake_run(case.rules,calls)
  app.ctx.run=function(c,argv,stdin)
    if argv[1]=='nft' and argv[2]=='-f' then loads[#loads+1]=stdin~=nil and string.find(stdin,'ct original',1,true)~=nil end
    return run(c,argv,stdin)
  end
  app.ctx.sleep=function() end
  app.ctx.boot_id=function() return 'boot-1' end
  app.wan_mtu_read=function() end
  app.kernel=function() return {observed={links={},peers={},routes={},blackholes={},rules={},nft_present=false}} end
  local res=app:converge(case.model,case.desired,'killswitch')
  out.phase=res and res.phase or NULL
  out.loads=loads
  out.noct=app:fw_noct()
  local s={}
  for _,c in ipairs(said) do if c then s[#s+1]=c end end
  out.said=s
  local rec=E.read_json(app:r(A.App.FW_FILE))
  out.rec_ct=NULL
  if type(rec)=='table' and rec.ct~=nil then out.rec_ct=rec.ct end
  local st=E.read_json(app:r('state.json'))
  out.state_noct=type(st)=='table' and type(st.desired)=='table' and st.desired.noct==true
  print(json.encode(out))
  return
end
if case.cmd=='detect_ct' then
  local calls={}
  local r=E.detect_ct({run=fake_run(case.rules,calls)})
  out.ct=r.ct;out.why=r.why;out.checks=checks(calls)
else  -- 'process': one App process (fw_backend, fw_noct, status), the RAM dir kept between the calls of a test
  local A=dofile(dir..'/ov_main.lua')
  local said={}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=string.match(tostring(l),'(VPN%-OWN%-%d+)') end)
  local calls={}
  app.ctx.run=fake_run(case.rules,calls)
  app.ctx.sleep=function() end
  app.ctx.boot_id=function() return 'boot-1' end
  app.wan_mtu_read=function() end
  if case.times then  -- a12-86 Nano n86dnsct X1: the clock of every fw_noct call of this process -> the nft -c count after each
    out.after={}
    for i,t in ipairs(case.times) do
      app.ctx.clock=function() return t end
      app:fw_noct()
      out.after[i]=checks(calls)
    end
  end
  out.fw=app:fw_backend() or NULL
  out.noct=app:fw_noct()
  out.checks=checks(calls)
  local s={}
  for _,c in ipairs(said) do if c then s[#s+1]=c end end
  out.said=s
  local rec=E.read_json(app:r(A.App.FW_FILE))
  out.rec_ct=NULL
  if type(rec)=='table' and rec.ct~=nil then out.rec_ct=rec.ct end
  if case.status then
    local lines={}
    app.out=function(l) lines[#lines+1]=l end
    app:cmd_status()
    out.dns_ct=json.decode(lines[#lines]).dns_ct
  end
end
print(json.encode(out))
