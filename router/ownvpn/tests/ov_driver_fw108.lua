-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-108 fw: the Lua side of test_ov_fw108.py (owner 29.11 20:02 / 20:13: the router firmware upgrade): the pure check ov_gate.fw_compat
-- and the App's record / code / notice / gate / status of the firmware compatibility check. Nothing is executed but `sha256sum` of the
-- fake root's vpn-client script. One JSON case on stdin -> one JSON result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fw108.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local E=require('ov_exec')
local G=require('ov_gate')
local NULL=json.null
local out={said={},lines={}}
local function arr(t) if type(t)~='table' or next(t)==nil then return {} end;return t end
local function denull(t)  -- the case's JSON null -> nil (a missing fact)
  if type(t)~='table' then return t end
  local o={}
  for k,v in pairs(t) do if v~=NULL then o[k]=denull(v) end end
  return o
end
local op=case.op
if op=='compat' then
  out.got={}
  for i,c in ipairs(case.cases) do
    local allow=G.effective_allow(denull(c.extra))
    local seen=c.seen~=NULL and denull(c.seen) or nil
    local r=G.fw_compat(denull(c.facts),allow,seen,c.used==true)
    out.got[i]={state=r.state,code=r.code,why=arr(r.why),changed=arr(r.changed),relevant=r.relevant}
  end
  out.shipped=G.SHIPPED_ALLOW
elseif op=='app' then
  E.MOUNTS=case.mounts
  local A=dofile(dir..'/ov_main.lua')
  local function mk()
    local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
    app.root=case.root
    app.ctx.run=function(_,argv)
      if argv[1]=='sha256sum' then
        local p=io.popen("sha256sum '"..argv[2].."'");local s=p:read('*a');p:close();return 0,s,''
      end
      return 0,'',''
    end
    return app
  end
  out.steps={}
  for _,st in ipairs(case.steps) do
    for name,text in pairs(st.files or {}) do
      if text==NULL then os.remove(case.root..name)
      else local f=io.open(case.root..name,'wb');f:write(text);f:close() end
    end
    for name,text in pairs(st.conf or {}) do
      if text==NULL then os.remove(case.conf..'/'..name)
      else local f=io.open(case.conf..'/'..name,'wb');f:write(text);f:close() end
    end
    out.lines={}
    local app=mk()
    local res={}
    if st.call=='gate' then
      local g=app:gate(false)
      res.code=g.code;res.first=g.reasons[1] or NULL
    elseif st.call=='rpc' then
      local r=json.decode(app:rpc('ownvpn',json.encode({action='fwcheck',version=0})))
      res.code=r.code;res.done=r.done;res.banner=NULL
      if type(r.status)=='table' and type(r.status.fwcompat)=='table' then res.banner=r.status.fwcompat.banner end
    else
      res.code=app:cmd_fwcheck(st.by)
    end
    local s=E.read_json(case.conf..'/fw-compat.json')
    res.state=type(s)=='table' and s.state or NULL
    res.t=type(s)=='table' and s.t or NULL
    res.why=type(s)=='table' and arr(s.why) or {}
    res.changed=type(s)=='table' and arr(s.changed) or {}
    res.prev=(type(s)=='table' and type(s.prev)=='table') and (s.prev.firmware or NULL) or NULL
    local v=app:fw_view()
    res.banner=NULL
    if type(v)=='table' then res.banner=v.banner end  -- false stays false (never `x and false or y`)
    res.said={}
    for _,line in ipairs(out.lines) do local w=string.match(line,'^(%S+)');if w then res.said[#res.said+1]=w end end
    res.lines=out.lines
    local n=E.read_json(case.ram..'/notices.json')
    res.kinds={}
    for _,it in ipairs(type(n)=='table' and n.items or {}) do res.kinds[#res.kinds+1]=it.kind..':'..tostring(it.reason) end
    res.upgrade=E.read_json(case.conf..'/fw-upgrade.json')~=nil
    res.upgrade_prev=E.read_json(case.conf..'/fw-upgrade.prev.json')~=nil
    out.steps[#out.steps+1]=res
  end
  out.lines=nil
end
out.lines=nil
out.said=nil
io.write(json.encode(out),'\n')
