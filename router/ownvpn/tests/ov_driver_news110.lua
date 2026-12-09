-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-110 news: the Lua side of test_ov_news110.py (OV_MAIN_LIB=1). One JSON case on stdin -> one JSON answer on stdout.
--   unit {steps: [{f, n, a}]}: ov_news.<f>(a[1..n]) ({hex=..} = the raw bytes, {['nil']=true} = nil) -> [answer ...] (several values = a list)
--   app  {conf, ram, root, steps}: the App's news functions with a fake ctx.run -> {res: [{r, calls}], said}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_news110.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local NS=require('ov_news')
local case=json.decode(io.read('*a'))
local function unhex(h) return (string.gsub(h,'%x%x',function(x) return string.char(tonumber(x,16)) end)) end
local function arg_of(a)
  if a==json.null then return nil end
  if type(a)=='table' and a.hex~=nil then return unhex(a.hex) end
  if type(a)=='table' and a['nil']==true then return nil end
  return a
end
local function pack(...)
  local n=select('#',...)
  local t={...}
  if n==1 then if t[1]==nil then return json.null end;return t[1] end
  local o={}
  for i=1,n do if t[i]==nil then o[i]=json.null else o[i]=t[i] end end
  return o
end
local out
if case.op=='unit' then
  local r={}
  for _,s in ipairs(case.steps) do
    local a={}
    for i=1,s.n do a[i]=arg_of(s.a[i]) end
    r[#r+1]=pack(NS[s.f](unpack(a,1,s.n)))
  end
  out={r=r}
else
  local A=dofile(dir..'/ov_main.lua')
  local said={}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
  app.root=case.root
  local now,wall=0,0
  app.ctx.clock=function() return now end
  app.ctx.wall=function() return wall end
  local resp,calls={},{}
  local function kind(argv)
    if argv[1]=='curl' then
      local u=argv[#argv]
      if u==NS.DOH_URL then return 'doh' elseif u==NS.NEWS_URL then return 'news' elseif u==NS.LATEST_URL then return 'latest' end
      return 'curl?'
    end
    if argv[1]=='uci' then return 'uci' end
    if argv[1]=='ubus' then return 'ubus:'..tostring(argv[3]) end
    return 'other'
  end
  app.ctx.run=function(_,argv,stdin,max,timeout)
    local c={}
    for i,x in ipairs(argv) do c[i]=x end
    calls[#calls+1]=c
    local r=resp[kind(argv)]
    if type(r)~='table' then return 1,'','' end
    local o=unhex(r[2])
    if max and #o>max+1 then o=string.sub(o,1,max+1) end
    return r[1],o,''
  end
  local res={}
  local function reinit()
    app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
    app.root=case.root
    app.ctx.clock=function() return now end
    app.ctx.wall=function() return wall end
    app.ctx.run=function(_,argv,stdin,max,timeout)
      local c={}
      for i,x in ipairs(argv) do c[i]=x end
      calls[#calls+1]=c
      local r=resp[kind(argv)]
      if type(r)~='table' then return 1,'','' end
      local o=unhex(r[2])
      if max and #o>max+1 then o=string.sub(o,1,max+1) end
      return r[1],o,''
    end
  end
  for _,st in ipairs(case.steps) do
    now=st.now;wall=st.wall or 1800000000
    resp=type(st.resp)=='table' and st.resp or {}
    calls={}
    if st.egress~=nil then
      if st.egress==json.null or st.egress==false then os.remove(case.ram..'/egress.json')
      else
        local f=io.open(case.ram..'/egress.json','wb')
        f:write(json.encode({v=1,up=st.egress,devs={{dev='ovw0',tunnel='t1',role='pair',ok=st.egress}}}));f:close()
      end
    end
    if st.proc~=nil then app.news_proc=(st.proc==true) end  -- critic -110 M-6: the fetch process mode (see the py harness)
    if st.claimdir~=nil then
      os.execute("mkdir -p '"..case.ram.."/news-run'")
      local f=io.open(case.ram..'/news-run/t.json','wb');f:write(json.encode({t=st.claimdir}));f:close()
    end
    if st.ring~=nil then  -- the Telegram ring before the step: full (the hour spent) / broken (cannot be written) / ok
      local path=case.ram..'/notices.json'
      os.execute("rm -rf '"..path.."'")
      if st.ring=='full' then
        local t=os.time()
        local f=io.open(path,'wb');f:write(json.encode({v=1,n=6,last={a=1},items={},ah={t,t,t,t,t,t}}));f:close()
      elseif st.ring=='broken' then os.execute("mkdir -p '"..path.."'") end
    end
    local r
    if st.op=='fetch' then r=app:cmd_news_fetch(st.by)
    elseif st.op=='check' then r=app:news_check(st.by)
    elseif st.op=='view' then r=app:news_view()
    elseif st.op=='brief' then r=app:news_brief()
    elseif st.op=='tick' then r=app:news_tick()
    elseif st.op=='setting' then r=app:cmd_setting(st.action,st.value)
    elseif st.op=='reinit' then reinit();r=true
    elseif st.op=='rpc' then r=json.decode(app:rpc(st.method,json.encode(st.req)))
    else error('step '..tostring(st.op)) end
    if r==nil then r=json.null end
    res[#res+1]={r=r,calls=calls}
  end
  out={res=res,said=said}
end
print(json.encode(out))
