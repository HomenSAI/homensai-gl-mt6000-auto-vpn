-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-82: replays the scenarios of test_ov_logins.py (the OpenVPN login rules of the account) on the Lua twin: the real ov_ovrun Tunnel
-- over the scripted FakeIO + the pure helpers; prints the answers as JSON (the test compares them with Python).
-- usage: lua5.1 ov_driver_logins.lua <lua lib dir>   (the case JSON on stdin)
package.path=arg[1]..'/?.lua;'..package.path
local json=require('cjson')
local O=require('ov_ovpn')
local N=require('ov_ovnm')
local P=require('ov_ovprof')
local R=require('ov_ovrun')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function nul(v) if v==nil then return json.null end;return v end
local case=strip(json.decode(io.read('*a')))
local out={scens={},pure={}}

local names={}
for k in pairs(case.scens) do names[#names+1]=k end
table.sort(names)
for _,name in ipairs(names) do
  local sc=case.scens[name]
  local io_=R.FakeIO(sc.script)
  local logs={}
  local t=R.Tunnel(case.entries[tostring(sc.n)],case.table,nil,case.run,case.target,function(c,f) logs[#logs+1]={c,f} end,io_,sc.cfg)
  local res={}
  for j,op in ipairs(sc.ops) do
    local k=op[1]
    if k=='connect' then res[j]=t:connect(op[2],op[3])
    elseif k=='switch' then res[j]=t:switch(op[2])
    elseif k=='leave' then res[j]=t:switch(op[2],true,false)
    elseif k=='restart' then res[j]=t:restart(op[2])
    elseif k=='check' then local v,cd=t:check(op[2]);res[j]={v,nul(cd)}
    elseif k=='wan_restored' then t:wan_restored(op[2]);res[j]=json.null
    elseif k=='adopt' then local ok,why=t:adopt(op[2],op[3]);res[j]={ok,nul(why)}
    elseif k=='st' then t.st=op[2];res[j]=json.null  -- a12-103: the member's state before the scenario (test_ov_fix103)
    elseif k=='set' then
      io_.s[op[2]]=op[3]
      if io_.n[op[2]]~=nil then io_.n[op[2]]=0 end
      res[j]=json.null
    end
  end
  local procs={}
  for d in pairs(t.procs) do procs[#procs+1]=d end
  table.sort(procs)
  out.scens[name]={out=res,trace=io_.trace,st=t.st,dev=nul(t.dev),idx=nul(t.idx),procs=procs,logs=logs}
end

-- the pure helpers (see pure_py)
local st,stand={},{}
for _,t in ipairs(case.stand) do
  local ok,code,at=O.may_try(st,'10.8.0.'..(math.floor(t)%7+1),t,nil,{ev={}})
  stand[#stand+1]={ok,nul(code),nul(at)}
  if ok then st=O.started(st,t) end
end
local p=out.pure
p.stand=stand
p.adopt={}
for i,a in ipairs(case.adopt_in) do local idx,why=P.adopt_match(case.entry3,a[1],a[2],a[3]);p.adopt[i]={nul(idx),nul(why)} end
p.events={}
for i,x in ipairs(case.events) do p.events[i]=O.reached(O.parse(x)) end
p.lines={}
for i,x in ipairs(case.lines) do p.lines[i]=N.reached(x) end
p.marks={}
for i,m in ipairs(case.marks) do p.marks[i]=O.marks_load(m[1],m[2],m[3]) end
p.file=O.logins_file({1,2},'b1',9,{last=2,unclean='x'})
local e1b={}
for k,v in pairs(case.entry1) do e1b[k]=v end
e1b.servers={case.entry1.servers[1],{host='10.8.0.1',port=443,proto='tcp'}}
p.single={P.single_host(case.entry1),P.single_host(case.entry2),P.single_host(e1b)}
p.unclean_wait={O.unclean_wait(nil),O.unclean_wait({unclean_pause=200}),O.unclean_wait({unclean_pause=0}),
  O.unclean_wait({stops={rules={ovpn_login_gap=false}}}),O.unclean_wait({stops={rules={ovpn_unclean_pause=false}}})}
p.unstarted={nul(O.unstarted(O.started(O.started({},10),200),200).last),nul(O.unstarted(O.started({},10),10).last)}
-- a12-94: openvpn log lines -> the code that ended the session (see ended_py)
p.ended={}
for i,c in ipairs(case.end_cases) do
  local sess,vs=N.session('10.8.0.2',1194),{}
  for _,ln in ipairs(c[1]) do local v;sess,v=N.line(sess,ln);if v then vs[#vs+1]=v end end
  if c[2] then local v;sess,v=N.gone(sess);if v then vs[#vs+1]=v end end
  p.ended[i]=nul(R.ended_code(vs))
end
p.ended_bad={nul(R.ended_code(nil)),nul(R.ended_code({1,'x',{decide=true}})),nul(R.ended_code({{code='VPN-OWN-114',decide=true}}))}
-- a12-108: P.adopt_keep (see keep_py)
p.adopt_keep={}
for i,c in ipairs(case.keep_in or {}) do  -- other callers of this driver send no keep_in
  local run,idx=P.adopt_keep(c[1],c[2])
  p.adopt_keep[i]={nul(idx),(run~=nil and run~=c[1]) and run.servers[#run.servers] or json.null}
end
io.write(json.encode(out))
