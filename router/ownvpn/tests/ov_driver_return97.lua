-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-97: the Lua side of test_ov_return97.py (the App level: the enable reads GL's OpenVPN hosts before the hand-off and records them
-- after it, a link of ours left from before goes before the bring-up, every OpenVPN step sees the record while its window lasts).
-- One JSON case on stdin -> one JSON result on stdout; the stubs are those of run_py there.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_return97.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local P=require('ov_plan')
local NULL=json.null

local out={order={},said={}}
local said={}
local app=A.new(case.conf,case.ram,function(line) said[#said+1]=line end)
app.root=case.root
app.ctx.clock=function() return case.clock end
app.ctx.boot_id=function() return 'b1' end
app.ctx.run=function(_,argv,stdin)
  if argv[1]=='sh' and argv[2]=='-s' and stdin==P.GL_OVPN_READ then
    out.order[#out.order+1]='read'
    return case.glrc,case.glread,''
  end
  out.order[#out.order+1]='run '..table.concat(argv,' ')
  return 1,'',''
end
if case.op=='enable' then
  app.gate=function() return {ok=true,code='VPN-OWN-050',reasons={}} end
  app.model=function() return json.decode(json.encode(case.model_t or {})) end
  app.bring_up=function() out.order[#out.order+1]='bring_up';return true end
  app.dns_ensure=function() end
  app.wan_mtu_read=function() end
  app.boot_notes=function() end
  app.gl_backup=function() return json.decode(json.encode(case.copy)) end
  E.apply=function(ctx,plan,target,prev,path,kind)
    out.order[#out.order+1]='apply '..kind
    return {phase='COMMITTED',code='VPN-OWN-016',waited={}}
  end
  assert(app:lock(1))
  out.code=app:cmd_enable()
  app:unlock()
  local c=E.read_json(case.ram..'/gl-ovpn-cool.json')
  out.cool=c==nil and NULL or c
else  -- 'cool': the record as every OpenVPN step sees it
  E.write_json(case.ram..'/gl-ovpn-cool.json',case.rec,false)
  out.seen={}
  for i,now in ipairs(case.nows) do
    local t={st={glcool={at=1,hosts={'stale'},any=true}}}
    app:ovlogins_in(t,now)
    out.seen[i]=t.st.glcool or NULL
  end
end
for _,line in ipairs(said) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
io.write(json.encode(out),'\n')
