-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-107 guest: the Lua side of test_ov_guest107.py (App): GL's network / firewall files read by the App, the path of every LAN-side
-- network, the late guest network, the owner's choice (cmd_setting / rpc / reload), the routing kill switch and the blind return. Nothing is
-- executed: ctx:run is recorded and answers rc 1 (like run_py). One JSON case on stdin -> one JSON result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_guest107.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local E=require('ov_exec')
local NULL=json.null
local A=dofile(dir..'/ov_main.lua')
local said,runs,res={},{},{}
local app=A.new(case.conf,case.ram,function(line) local w=string.match(line,'^(%S+)');said[#said+1]=w or '' end)
A.App.NET_FILES={case.files[1],case.files[2]}
app.ctx.clock=function() return 5000.0 end
app.ctx.sleep=function() end
app.ctx.run=function(_,argv) runs[#runs+1]=table.concat(argv,' ');return 1,'','' end
app.fw_backend=function() return 'nft' end
app.fw_noct=function() return false end
app.ovpn_addr=function() return {} end
app.lanes_read=function() return {} end
local model=E.strip(case.model)
local function tail(list,n,prefix)
  local o={}
  for i=n+1,#list do if string.sub(list[i],1,#prefix)==prefix then o[#o+1]=list[i] end end
  return o
end
for i,c in ipairs(case.calls) do
  local op=c[1]
  local r
  if op=='files' then
    for k=1,2 do
      local text=c[k+1]
      if text==NULL or text==nil then os.remove(case.files[k])
      else local f=assert(io.open(case.files[k],'wb'));f:write(text);f:close() end
    end
    r=true
  elseif op=='plan' then r=app:net_plan()
  elseif op=='note' then
    local n=#said
    app:nets_note()
    r={};for k=n+1,#said do r[#r+1]=said[k] end
  elseif op=='want' then
    local d=app:want(model)
    local rules={}
    for _,x in ipairs(d.rules) do if x.iif then rules[#rules+1]={x.prio,x.iif,x.suppress or -1} end end
    r={carry=d.carry or {},direct=d.direct or {},rules=rules}
  elseif op=='setting' then r=app:cmd_setting(c[2],c[3])
  elseif op=='rpc' then
    local a=json.decode(app:rpc('ownvpn',json.encode(c[2])))
    r={a.done,a.code}
  elseif op=='reload' then r=app:settings_reload()
  elseif op=='settings' then r=E.read_json(case.conf..'/settings.json')
  elseif op=='killswitch' then
    local n=#runs
    app:killswitch_routes(model)
    r=tail(runs,n,'ip rule add')
  elseif op=='commit' then app:commit_state(E.strip(c[2]));r=true
  elseif op=='remove' then
    local n=#runs
    app:remove_ours(model)
    r=tail(runs,n,'ip rule del')
  end
  res[i]=r
end
io.write(json.encode({res=res,said=said}),'\n')
