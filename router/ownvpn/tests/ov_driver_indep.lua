-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- -73 indep: the Lua side of test_ov_indep.py.
--   lua5.1 ov_driver_indep.lua <router/ownvpn> <ov_cases_indep.json>   replays the 'fns' (pure ov_import / ov_plan calls) -> JSON answers
--   OV_MAIN_LIB=1 lua5.1 ov_driver_indep.lua <lua dir> -               one App step on stdin {conf, ram, root, uci, op} -> {code, said}
--     op: import | refresh | sync (gl_sync forced) - GL's uci is answered by the case, GL's files are read under the test root.
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function nul(v) if v==nil then return json.null end;return v end

if arg[2]=='-' then
  local dir=arg[1]
  package.path=dir..'/?.lua;'..package.path
  local case=strip(json.decode(io.read('*a')))
  local A=dofile(dir..'/ov_main.lua')
  local function run(_,args)
    if args[1]=='uci' and args[2]=='-q' and args[3]=='show' then
      local t=case.uci[args[4]]
      if type(t)=='string' then return 0,t end
      return 1,''
    end
    -- a12-73 merge: the import probes the router's openvpn; answer like GL 4.11 openvpn 2.6.12 (no management interface)
    if type(args[1])=='string' and args[1]:match('openvpn$') then
      for _,a in ipairs(args) do
        if a=='--management' then return 1,'Options error: Unrecognized option or missing or extra parameter(s) in [CMD-LINE]:1: management (2.6.12)' end
      end
      for _,a in ipairs(args) do if a=='--version' then return 0,'OpenVPN 2.6.12 fake-linux-gnu [SSL (OpenSSL)]' end end
    end
    return 1,''  -- no resolver needed: the fixture keeps IPv4 literals
  end
  local lines={}
  local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  app.root=case.root
  app.ctx.clock=function() return 0 end
  app.ctx.run=run
  if case.op=='ovaction' then  -- F79-5: a controller rotation is counted and survives the next tick
    local O=require('ov_ovpn')
    local t={st={}}
    function t:switch(now) self.st=O.started(self.st,now);return {pending=true,gen=1} end
    t.restart=t.switch
    app.ov={v1=t};app.ovjob={};app.say=function() end
    app:ovpn_action({['do']='server',tunnel='v1',code='VPN-OWN-012'},{},1000,{})
    app:ovpn_action({['do']='restart',tunnel='v1',code='VPN-OWN-065'},{},1100,{})
    app:ovlogins_in(t,1200)
    local app2=A.new(case.conf,case.ram,function() end)
    local t2={st={}}
    app2:ovlogins_in(t2,1200)
    print(json.encode({#t.st.logins,#t2.st.logins}))
    return
  end
  if case.op=='ovwait' then  -- a12-96: a login wait is said once per wait, not every tick (see test_ov_pace WaitSaidOnce)
    local R={{wait=true,code='VPN-OWN-243',retry_at=500},{wait=true,code='VPN-OWN-243',retry_at=500},{wait=true,code='VPN-OWN-243',retry_at=500},
             {wait=true,code='VPN-OWN-243',retry_at=600},{pending=true,gen=1},{wait=true,code='VPN-OWN-243',retry_at=600}}
    local i,said=0,{}
    local t={st={}}
    function t:switch() i=i+1;return R[i] end
    t.restart=t.switch
    app.ov={v1=t};app.ovjob={}
    app.say=function(_,code,f) local d={};for _,kv in ipairs(f) do d[kv[1]]=kv[2] end;said[#said+1]={code,tostring(d.live),d.retry_at or json.null} end
    for k=1,#R do app:ovpn_action({['do']='restart',tunnel='v1',code='VPN-OWN-065'},{},1000+k,{}) end
    print(json.encode(said))
    return
  end
  if case.op=='ovleave' then  -- merge a12-81: the owner's leave (blame=false) is counted like every rotation (see test_ov_pace leave_twin)
    local O=require('ov_ovpn')
    local t={st={},blames={}}
    function t:switch(now,wait,blame) self.blames[#self.blames+1]=(blame~=false);self.st=O.started(self.st,now);return {pending=true,gen=1} end
    function t:restart() error('a leave is never a restart') end
    app.ov={v1=t};app.ovjob={};app.say=function() end
    app:ovpn_action({['do']='server',tunnel='v1',code='VPN-OWN-012',leave=true},{},1000,{})
    app:ovpn_action({['do']='server',tunnel='v1',code='VPN-OWN-012'},{},1100,{})
    app:ovlogins_in(t,1200)
    local app2=A.new(case.conf,case.ram,function() end)
    local t2={st={}}
    app2:ovlogins_in(t2,1200)
    print(json.encode({#t.st.logins,#t2.st.logins,t.blames}))
    return
  end
  if case.op=='ovscen' then  -- a12-80 (test_ov_ovacct.py): members, daemon restarts and reboots over the scripted executor I/O
    local R=require('ov_ovrun')
    local starts,ios,boot,ap,out={},{},nil,nil,{}
    local said={}
    local want={}  -- a12-108: case said = the codes whose lines a step reports (see py make_app)
    for _,c in ipairs(case.said or {}) do want[c]=true end
    for _,s in ipairs(case.steps) do
      said={}
      if ap==nil or s.restart or (s.boot or boot)~=boot then
        boot=s.boot or boot
        ios={}
        local b=boot
        ap=A.new(case.conf,case.ram,function() end)
        ap.ctx.boot_id=function() return b end
        ap.ctx.secrets={}
        for t,u in pairs(case.users) do ap.ctx.secrets['ovpn:'..t]={user=u,tid=t} end
        ap.wan_up=function() return true end
        ap.ovpn_caps=function() return {launch='nomgmt'} end
        ap.say=function(_,c,f)
          if want[c] then
            local l={}
            for i,x in ipairs(f or {}) do l[i]={x[1],x[2]} end
            said[#said+1]={c,l}
          end
        end
        ap.settings.ovpn=ap.settings.ovpn or {}
        for k,v in pairs(case.ovpn or {}) do ap.settings.ovpn[k]=v end  -- a12-82: the product's own settings (see py make_app)
        if s.adopt then ap.ovadopt={};for k,v in pairs(s.adopt) do ap.ovadopt[k]=v end end  -- a12-82 (see py run_py)
        local io0=s.io0 or {}
        R.RealIO=function(secret)
          local tid=secret.tid
          local sc0={}
          for k,v in pairs(io0[tid] or {}) do sc0[k]=v end
          local io_=R.FakeIO(sc0)
          local real=io_.start
          io_.start=function(...)
            if io_.s.boom then error('boom',0) end
            starts[tid]=(starts[tid] or 0)+1
            return real(...)
          end
          ios[tid]=io_
          return io_
        end
      end
      for tid,sc in pairs(s.io or {}) do
        if ios[tid] then
          ios[tid].s=sc
          for k in pairs(ios[tid].n) do ios[tid].n[k]=0 end
        end
      end
      local before={}
      for t,n in pairs(starts) do before[t]=n end
      local res
      local ok,err=pcall(function()
        if s.act then ap:ovpn_action({['do']=s.act,tunnel=s.tid,code='VPN-OWN-012'},s.st or {},s.now,{},s.model or case.model)  -- onesession
        elseif s.next then res=ap:ovpn_next(s.now)
        else ap:ovpn_probe(s.model or case.model,s.now) end
      end)
      if not ok and err~='boom' then error(err,0) end
      for _,io_ in pairs(ios) do io_.s={} end
      local row={new={},err=json.null,next=nul(res),['until']={},code={}}
      if not ok then row.err='boom' end
      for t,n in pairs(starts) do if n~=(before[t] or 0) then row.new[t]=n-(before[t] or 0) end end
      for t,x in pairs(ap.ov) do local acc=x.st.account;if acc and acc['until'] then row['until'][t]=acc['until'] end end
      for t,c in pairs(ap.ovcheck) do if c.code then row.code[t]=c.code end end
      if #said>0 then row.said=said end
      if case.sess then  -- a12-111 onesession (see py run_py)
        local l={}
        for t,x in pairs(ap.ov) do if x.dev~=nil or x.job~=nil then l[#l+1]=t end end
        table.sort(l)
        row.sess=l
      end
      out[#out+1]=row
    end
    print(json.encode(out))
    return
  end
  if case.op=='ovlogins' then  -- Fable a1279 H3: the account's login list over two members and a daemon restart
    local O=require('ov_ovpn')
    local out={}
    for _,s in ipairs(case.steps) do
      local a=s.restart and A.new(case.conf,case.ram,function() end) or app
      app=a
      local t={st=s.st or {}}
      app:ovlogins_in(t,s.now)
      if s.login then t.st=O.started(t.st,s.now) end
      app:ovlogins_out(t,s.now)
      local ok,code=O.may_try(t.st,'hx',s.now,{},{ev={}})
      out[#out+1]={#t.st.logins,ok,code or json.null}
    end
    print(json.encode(out))
    return
  end
  if case.op=='lanes' then  -- -73 indep: lanes_read follows GL's list while it has entries, else the module's copy
    local r=app:lanes_read(case.model)
    local out={}
    for k,x in pairs(r) do out[k]={domains=x.domains,nets=x.nets,error=nul(x.error)} end
    print(json.encode(out))
    return
  end
  local code
  if case.op=='refresh' then code=app:cmd_refresh()
  elseif case.op=='sync' then code=app:gl_sync(true)
  else code=app:cmd_import() end
  print(json.encode({code=nul(code),said=lines}))
  return
end

package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local I=require('ov_import')
local P=require('ov_plan')
local Mo=require('ov_model')
local FN={
  ['model.lane_devs']=function(m) return Mo.lane_devs(m) end,
  ['import.store_stale']=function(m) return I.store_stale(m) end,
  ['import.gl']=function(t,o) local m,s=I.import_gl(t,o);return {m,s} end,
  ['import.list_paths']=function(t) return I.ovpn_list_paths(t) end,
  ['import.lane_paths']=function(t) return I.lane_list_paths(t) end,
  ['import.wg_list_paths']=function(t) return I.wg_list_paths(t) end,
  ['import.own_lists']=function(m,l,c) local r=I.own_lists(m,l,c);return {m,r} end,
  ['import.compare']=function(a,b,o,g) return I.compare(a,b,o,g) end,
  ['import.merge_new']=function(a,s,b,f) local m,sec,added=I.merge_new(a,s,b,f);return {m,sec,added} end,
  ['import.known_names']=function(m) return I.known_names(m) end,
  ['import.diff_key']=function(d) return I.diff_key(d) end,
  ['import.diff_any']=function(d) return I.diff_any(d) end,
  ['plan.rules_on']=function(s) return P.rules_on(s) end,
  ['plan.rules_text']=function(n,v) return P.rules_text(n,v) end,
  ['plan.gl_backup']=function(a,b,c,d,e,f,g,h,l) return P.gl_backup(a,b,c,d,e,f,g,h,l) end,
  ['plan.rules_via']=function(s) return P.rules_via(s) end,
  ['plan.rules_on_script']=function(n,v) return P.rules_on_script(n,v) end,
  ['plan.gl_off_steps']=function(b,a) return P.gl_off_steps(b,a) end,
  ['plan.gl_restore_steps']=function(b,o,i,f) return P.gl_restore_steps(b,o,i,f) end,
  ['plan.gl_taken']=function(b) return P.gl_taken(b) end,
  ['plan.gl_drift']=function(b,f) return P.gl_drift(b,f) end,
  ['plan.gl_take_state']=function(b,f) return P.gl_take_state(b,f) end,
  ['plan.gl_diff']=function(b,f) return P.gl_diff(b,f) end,
  ['plan.gl_heal_steps']=function(d) return P.gl_heal_steps(d) end,
  ['plan.netrule_sec']=function(n) return P.netrule_sec(n) end,  -- Nano a73-netrules X1
  ['plan.gl_ovpn_returns']=function(x) return P.gl_ovpn_returns(x) end,  -- a12-73 stand
  ['plan.rules_lan']=function(s) return P.rules_lan(s) end,  -- F80-1 / F80-2
  ['plan.gl_carriers']=function(b) return P.gl_carriers(b) end,
  ['plan.gl_path_step']=function(b,o,f) return P.gl_path_step(b,o,f) end,
  ['plan.gl_path_read']=function(x) return P.gl_path_read(x) end,
  ['plan.gl_client_tables']=function(s) return P.gl_client_tables(s) end,
  ['plan.gl_rules_left']=function(x,t) return P.gl_rules_left(x,t) end,
  ['plan.gl_heal_cmd']=function(i,b,f) local a,s=P.gl_heal_cmd(i,b,f);return {a,nul(s)} end,
}
local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local cases=json.decode(raw).fns
local out={}
for i,c in ipairs(cases) do
  local n=#c.args  -- counted BEFORE the nulls are stripped (a trailing null is an argument)
  local args=strip(c.args)
  local fn=FN[c.fn] or error('unknown fn '..tostring(c.fn))
  out[i]={fn=c.fn,out=nul(fn(unpack(args,1,n)))}
end
print(json.encode(out))
