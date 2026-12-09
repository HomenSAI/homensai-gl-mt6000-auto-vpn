-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-82: the Lua side of test_ov_a82m.py (Fable review of -81: A81-06 the file contract between the twins). One JSON case on stdin ->
-- one JSON answer on stdout.   OV_MAIN_LIB=1 lua5.1 ov_driver_a82m.lua <lua dir>
--   rewrite {path}: the file as the Lua twin writes what it read (E.read_json -> E.write_json)
--   same {a,b}: the Lua twin reads both files alike (deep equality of what E.read_json gives)
--   backup {path, sections, links, up, hotplug, rtp, rules, via, init, lan}: P.gl_backup(...) written by the Lua writer
--   plan {path}: the copy read by the Lua twin -> {ok, off, restore} (the steps as text lines, see test_ov_a82m.lines)
--   emergency {init}: the return steps of P.gl_backup_emergency (A81-08)
--   hold_plan {b, observed, keep} / hold_cmd {devs, targets} / hold_devs {b, e}: (14) the pure parts of the held block
--   app {conf, ram, root, calls}: App methods of the Lua twin in order (A81-08..10) -> {results, said}
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local E=require('ov_exec')
local P=require('ov_plan')
local NULL=json.null

local function deep_eq(a,b)
  if type(a)~=type(b) then return false end
  if type(a)~='table' then return a==b end
  for k,v in pairs(a) do if not deep_eq(v,b[k]) then return false end end
  for k in pairs(b) do if a[k]==nil then return false end end
  return true
end
local function arg_of(v) if v==NULL then return nil end;return v end
local function lines(plan)
  local out={}
  for _,s in ipairs(plan.steps or {}) do
    out[#out+1]=table.concat({s.kind or '',table.concat(s.argv or {},' '),s.wait or '',table.concat(s.ifaces or {},','),
      table.concat(s.any_of or {},',')},'|')
  end
  return out
end

local out
if case.op=='rewrite' then
  E.write_json(case.path,E.read_json(case.path),false)
  out={ok=true}
elseif case.op=='same' then
  out={same=deep_eq(E.read_json(case.a),E.read_json(case.b))}
elseif case.op=='backup' then
  E.write_json(case.path,P.gl_backup(case.sections,case.links,case.up,arg_of(case.hotplug),arg_of(case.rtp),arg_of(case.rules),
    arg_of(case.via),arg_of(case.init),arg_of(case.lan)),false)
  out={ok=true}
elseif case.op=='plan' then
  local b=E.read_json(case.path)
  local ok=P.gl_backup_ok(b)
  out={ok=ok,off=ok and lines(P.gl_off_steps(b)) or {},restore=ok and lines(P.gl_restore_steps(b,{},false)) or {}}
elseif case.op=='emergency' then
  out={restore=lines(P.gl_restore_steps(P.gl_backup_emergency(case.init),{},true))}
elseif case.op=='hold_plan' then  -- (14): the return plan with and without our kept kill switch
  local b,o,k=E.strip(case.b),E.strip(case.observed),E.strip(case.keep)
  out={held=lines(P.gl_restore_steps(b,o,false,nil,k)),full=lines(P.gl_restore_steps(b,o,false,nil))}
elseif case.op=='hold_cmd' then
  out={argv=P.gl_hold_cmd(case.devs,case.targets) or {}}
elseif case.op=='hold_budget' then  -- Nano n82mode X3
  out={budget=P.gl_hold_budget(case.devs,case.targets)}
elseif case.op=='hold_devs' then
  out={copy=P.gl_hold_devs(E.strip(case.b)),emergency=P.gl_hold_devs(E.strip(case.e),{'wgclient1','lan'})}
elseif case.op=='app' then
  -- A81-08 (and later items): one App of the Lua twin on case.conf / case.ram / case.root, ctx.run answers rc 1 for everything
  local A=dofile(dir..'/ov_main.lua')
  local said={}
  local hold=''
  local uci=nil  -- a12-83 R82-03: what `uci -q show network` prints (nil = rc 1)
  local function mk()  -- a94: 'reinit' = the next process of the page (a new App on the same files)
    local a=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
    a.root=case.root
    a.ctx.clock=function() return 5000.25 end
    a.ctx.run=function(_,argv)
      if argv[1]=='sh' and argv[2]=='-c' and string.find(argv[3] or '','ping -c 1',1,true) then
        if hold~='' then return 0,hold,'' end
      end
      if uci~=nil and argv[1]=='uci' and argv[2]=='-q' and argv[3]=='show' and argv[4]=='network' and argv[5]==nil then return 0,uci,'' end
      return 1,'',''
    end
    a.ctx.sleep=function() end
    a.ctx.wall=function() return 1000000.0 end
    return a
  end
  local app=mk()
  local function pack(...)  -- a94: all the results of a call (nil = null)
    local n=select('#',...)
    local t={}
    for i=1,n do local v=select(i,...);if v==nil then v=NULL end;t[i]=v end
    return t
  end
  local r={}
  for _,call in ipairs(case.calls) do
    local m=call[1]
    if m=='gl_backup_write' then r[#r+1]={app:gl_backup_write(E.strip(call[2]))}  -- a JSON null of the case is no key in Lua
    elseif m=='gl_backup_read' then r[#r+1]={app:gl_backup_read(call[2]) or NULL}
    elseif m=='restore' then r[#r+1]={app:restore(call[2])}
    elseif m=='restore_check' then local c,sp=app:restore_check();r[#r+1]={c,sp}
    elseif m=='unknown_mode' then r[#r+1]={app:unknown_mode(call[2])}
    elseif m=='mode' then r[#r+1]={app:mode()}
    elseif m=='hold_answer' then hold=call[2];r[#r+1]={true}  -- (14)
    elseif m=='hold_check' then r[#r+1]={app:hold_check(call[2])}
    elseif m=='uci_answer' then uci=call[2];r[#r+1]={true}  -- a12-83 R82-03
    elseif m=='hold_keep' then  -- a12-83 R82-02/03 (see test_ov_a82m.run_py)
      local keep=app:hold_keep(E.read_json(app:p('gl-backup.json')),call[2])
      r[#r+1]={keep==nil and 'none' or (keep.deny53==true and 'keep-deny53' or 'keep')}
    elseif m=='hold_begin' then  -- Nano n83core X1 (see test_ov_a82m.run_py)
      app:hold_begin(E.strip(call[2]),'test',{})
      r[#r+1]={(E.read_json(app:p(app.HOLD_FILE)) or {}).devs or NULL}
    elseif m=='hold_release' then r[#r+1]={app:cmd_hold_release()}
    elseif m=='hold_view' then r[#r+1]={app:hold_view() or NULL}
    elseif m=='recover' then r[#r+1]={app:cmd_recover(call[2])}
    elseif m=='boot' then r[#r+1]={app:cmd_boot()}
    elseif m=='setting' then r[#r+1]={app:cmd_setting(call[2],call[3])}
    elseif m=='reload' then r[#r+1]={app:settings_reload()}  -- E82-03
    elseif m=='get' then local v=app.settings[call[2]];if v==nil then v=NULL end;r[#r+1]={v}
    elseif m=='fake_ov' then app.ov=app.ov or {};app.ov.x={cfg={login_pace=6}};r[#r+1]={true}
    elseif m=='ovcfg' then r[#r+1]={app.ov.x.cfg}
    elseif m=='flag' then local h=io.open(app:r(app.RELOAD_FLAG),'rb');if h then h:close() end;r[#r+1]={h~=nil}
    elseif m=='put_settings' then
      local f=io.open(case.conf..'/settings.json','wb');f:write(json.encode(call[2]));f:close()
      E.write_json(app:r(app.RELOAD_FLAG),{t=1},false)
      r[#r+1]={true}
    elseif m=='set_mode' then app:set_mode(call[2]);r[#r+1]={true}
    elseif m=='rpc' then
      local a=json.decode(app:rpc('ownvpn',json.encode(call[2])))
      r[#r+1]={a.done,a.code,a.applies}
    elseif m=='hold_release_cli' then r[#r+1]={app:cmd_hold_release()}  -- E82-04
    elseif m=='auto_claimed' then r[#r+1]={app:auto_claimed()}
    elseif m=='enable_claim' then r[#r+1]={app:enable_claim(call[2]) or NULL}
    elseif m=='enable' then r[#r+1]={app:cmd_enable() or NULL}
    elseif m=='reinit' then app=mk();r[#r+1]={true}  -- a94 (see test_ov_a82m.run_py)
    elseif m=='product' then app:product_apply(true);r[#r+1]={true}
    elseif m=='rpcfull' then r[#r+1]={json.decode(app:rpc(call[2],json.encode(call[3])))}
    elseif m=='call' then
      local args={}
      for i=3,#call do local a=call[i];if a=='$op' then a=app.op_id end;args[#args+1]=a end
      r[#r+1]=pack(app[call[2]](app,unpack(args)))
    elseif m=='daemon' then app.daemon=true;r[#r+1]={true}
    elseif m=='filej' then
      local f=call[2]
      local v
      if string.sub(f,1,4)=='ram:' then v=E.read_json(app:r(string.sub(f,5))) else v=E.read_json(app:p(f)) end
      if v==nil then v=NULL end
      r[#r+1]={v}
    elseif m=='break_status' then app.cmd_status=function() error('status boom',0) end;r[#r+1]={true}
    elseif m=='rpcraw' then r[#r+1]={json.decode(app:rpc(call[2],call[3]))}  -- a95 B-10 (see test_ov_a82m.run_py)
    elseif m=='stub_restore' then  -- a95 F94-01 (see test_ov_a82m.run_py)
      local code,mode=call[2],call[3]
      app.restore=function(self) self:set_mode(mode);return code end
      r[#r+1]={true}
    elseif m=='break_off_finish' then app.off_finish=function() error('OSError: no space',0) end;r[#r+1]={true}  -- a95 F94-07
    elseif m=='inject' then  -- A81-09: the product's file lands right after the module wrote 'enabling'
      local sm,path,value=app.set_mode,case.root..call[2],call[3]
      app.set_mode=function(self,mode)
        sm(self,mode)
        if mode=='enabling' and not io.open(path,'rb') then
          os.execute("mkdir -p '"..string.match(path,'^(.*)/[^/]*$').."'")
          local f=io.open(path,'wb');f:write(json.encode(value));f:close()
        end
      end
      r[#r+1]={true}
    else error('unknown call '..tostring(m)) end
  end
  out={results=r,said=said}
else
  error('unknown op '..tostring(case.op))
end
print(json.encode(out))
