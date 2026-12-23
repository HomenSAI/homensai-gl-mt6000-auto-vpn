-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-149: the Lua side of test_ov_fix149.py (the same stubs as its Python side, nothing of the decisions).
--   OV_MAIN_LIB=1 lua5.1 ov_driver_fix149.lua <lua dir>   stdin {op, conf, ram, ...} -> one JSON answer
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local case=strip(json.decode(io.read('*a')))
local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local ops={}
local function kind(v) if v==nil then return 'missing' elseif v==false then return 'damaged' end;return 'read' end

function ops.read()  -- E.read_json of every path
  local o={}
  for i,p in ipairs(case.paths) do o[i]=kind(E.read_json(p)) end
  return o
end
function ops.boot()  -- a new App on the conf dir, then cmd_boot up to the gate
  local app=A.new(case.conf,case.ram,function() end)
  local back={}
  app.restore=function(_,why) back[#back+1]=why;return 'x' end
  app.flash_sweep=function() end
  app.tlog_boot=function() end
  app.gate=function() error('STOP',0) end
  local ok,err=pcall(app.cmd_boot,app)
  local a=app:mode_allowed()
  return {bad=app.settings_bad==true,allowed=a.ok==true,mode=app:mode(),back=back,stop=not ok and err=='STOP'}
end
function ops.save()  -- one page save: the code and settings.json afterwards
  local app=A.new(case.conf,case.ram,function() end)
  app.glui_run=function() return 'x' end
  local code=app:cmd_setting(case.action,case.value)
  return {code=code}
end
function ops.backup()
  local app=A.new(case.conf,case.ram,function() end)
  local ok,res=pcall(app.copy_backup,app)
  return {ok=ok,none=ok and res==nil}
end
function ops.reload()  -- a daemon started on settings.json; case.steps: '-' = nothing, 'N' = a page save, 'N block' = and the file unreadable, 'open' = back
  local app=A.new(case.conf,case.ram,function() end)
  app.product_apply=function() end
  local f=case.conf..'/settings.json'
  local o={}
  for i,s in ipairs(case.steps) do
    local n=string.match(s,'^%d+')
    if s=='open' then os.execute("rmdir '"..f.."'");os.rename(f..'.x',f)
    elseif n then
      local w=A.new(case.conf,case.ram,function() end)
      w.glui_run=function() return 'x' end
      w:cmd_setting('set:fails_needed',n)
      if string.find(s,'block',1,true) then os.rename(f,f..'.x');os.execute("mkdir '"..f.."'") end  -- saved, unreadable at the next tick
    end
    local ch=app:settings_reload()
    o[i]={ch,app.settings.fails_needed}
  end
  return o
end
-- the copy written step by step (case.seq: ['store',n,k] = store_write of model n with secret k, ['model',n] = save_model alone); the process
-- dies BEFORE its case.cut-th rename / removal (exit 9, like a kill); case.out = the pair a new process sees at the end
function ops.copy()
  local n=0
  local ren,rem,ex=os.rename,os.remove,os.execute
  os.execute=function(c) if c=='sync' then return 0 end;return ex(c) end  -- the tests' disk needs no sync
  local function step() n=n+1;if n==case.cut then os.exit(9) end end
  if case.cut then
    os.rename=function(a,b) step();return ren(a,b) end
    os.remove=function(p) step();return rem(p) end
  end
  local app=A.new(case.conf,case.ram,function() end)
  app.say=function(_,c) return c end
  for _,s in ipairs(case.seq or {}) do
    local m=json.decode(json.encode(case.model))
    m.n=s[2]
    if s[1]=='store' then app:store_write(m,{['key:i1']='K'..s[3]},{},'t') else app:save_model(m) end
  end
  local m=app:model()
  return {n=m~=nil and m.n or json.null,k=app.ctx.secrets['key:i1'] or json.null,mark=E.read_file(case.conf..'/store.writing')~=nil}
end
-- one owner save during which the flash (case.conf) turns read-only at its case.ro-th write; case.save = {what, argument}
function ops.owner()
  local n,on=0,false
  local op,ren,rem,ex=io.open,os.rename,os.remove,os.execute
  os.execute=function(c) if c=='sync' then return 0 end;return ex(c) end
  local function ro(p)
    if not on or case.ro==nil or string.sub(p,1,#case.conf+1)~=case.conf..'/' then return false end
    n=n+1
    return n>=case.ro
  end
  io.open=function(p,m)
    if m~=nil and string.find(m,'[wa+]') and ro(p) then return nil,p..': Read-only file system',30 end
    return op(p,m)
  end
  os.rename=function(a,b) if ro(b) then return nil,b..': Read-only file system',30 end;return ren(a,b) end
  os.remove=function(p) if ro(p) then return nil,p..': Read-only file system',30 end;return rem(p) end
  local app=A.new(case.conf,case.ram,function() end)
  app.glui_run=function() return 'x' end
  app.service_set=function() return 'x' end
  app.extras_set=function() return {} end
  on=true
  local what,arg_=case.save[1],case.save[2]
  local r
  if what=='edit' then
    local a=app:cmd_edit(arg_)
    r={done=a.done,code=a.code}
  else
    local code=what=='confirm' and app:cmd_mode('confirm','1') or app:cmd_setting('set:fails_needed',arg_)
    r={done=code~='VPN-OWN-389',code=code}
  end
  r.turned=case.ro~=nil and n>=case.ro
  r.flag=E.read_file(case.ram..'/settings.changed')~=nil
  return r
end
function ops.look()  -- what a new process sees
  local app=A.new(case.conf,case.ram,function() end)
  local m=app:model()
  local ids={}
  for i,s in ipairs(m and m.servers or {}) do ids[i]=s.id end
  return {fails=app.settings.fails_needed,consent=app.settings.full_control==true,ids=ids,psk=app.ctx.secrets['psk:s3']~=nil}
end
function ops.sweep()  -- the daemon's sweep at uptime case.clocks[i]; -> the number of files left after each
  local app=A.new(case.conf,case.ram,function() end)
  A.App.RPC_DIR=case.conf
  local o={}
  for i,c in ipairs(case.clocks) do
    app.ctx.clock=function() return c[1] end
    if c[3] then local f=io.open(c[3],'w');f:close();os.execute("touch -d '3 days ago' '"..c[3].."'") end
    app:rpc_sweep(c[2])
    local p=io.popen("ls -A '"..case.ram.."' | grep '^.cmd-'")
    local names={}
    for l in p:lines() do names[#names+1]=l end
    p:close()
    o[i]=names
  end
  return o
end
print(json.encode(ops[case.op]()))
