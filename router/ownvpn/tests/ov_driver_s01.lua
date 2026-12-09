-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-97 S-01: the Lua side of test_ov_s01.py. One JSON case on stdin -> one JSON answer on stdout.
--   app    {conf, ram, model, steps}: App:wan_mtu_read / wan_devs_read / wan_note / want per step (see py app_py) -> [answers]
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_s01.lua <dir of the module's lua files>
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
local A=dofile(dir..'/ov_main.lua')
local function deep(v) if type(v)~='table' then return v end;local o={};for k,x in pairs(v) do o[k]=deep(x) end;return o end

if case.op=='app' then
  local lines={}
  local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  app.lanes_read=function() return {} end
  app.ovpn_addr=function() return {} end
  app.fw_backend=function() return 'nft' end
  app.fw_noct=function() return false end
  local out={}
  for i,st in ipairs(case.steps) do
    local r=st.run or {}
    local seen={}
    app.ctx.run=function(_,argv)
      seen[#seen+1]=table.concat(argv,' ')
      if argv[1]=='ip' and argv[2]=='-j' and argv[4]=='route' then return 0,json.encode(r.route or {}),'' end
      if argv[1]=='ip' and argv[2]=='-j' and argv[3]=='link' then return 0,json.encode({{ifname=argv[#argv],mtu=1500}}),'' end
      if argv[1]=='ubus' then
        if r.dump~=nil then return 0,json.encode(r.dump),'' end
        return 4,'','Not found'
      end
      if argv[1]=='uci' then
        if r.uci~=nil then return 0,r.uci,'' end
        return 1,'',''
      end
      return 1,'',''
    end
    app.settings.local_ifaces=st['local']
    app.settings.direct_ifaces=st.direct
    lines={}
    if st.op=='mtu' then app:wan_mtu_read() elseif st.op=='devs' then app:wan_devs_read() end
    app:wan_note()
    local w=app:want(deep(case.model))
    local said={}
    for _,l in ipairs(lines) do if string.find(tostring(l),'VPN-OWN-357',1,true) then said[#said+1]=l end end
    local wan={}
    for j,x in ipairs(app.wan_devs) do wan[j]=x end
    out[i]={wan=wan,['local']=w['local'],direct=w.direct or {},cmds=seen,said=said}
  end
  print((json.encode(out):gsub('{}','[]')))
  return
end

error('op '..tostring(case.op))
