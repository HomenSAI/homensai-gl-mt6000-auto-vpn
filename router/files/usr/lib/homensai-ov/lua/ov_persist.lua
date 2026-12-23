-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-96: the WALK MEMORY ON FLASH (pure). Python twin: py/ov_persist.py (the reference: read its header - what is
-- kept, the clock across a boot, the cadence, the WAN rules). Shared cases: tests/test_ov_persist96.py + tests/ov_driver_persist96.lua.
--   M.snapshot(st,hosts) M.change(old,new) M.gap(kind,writes,now) M.due(last,kind,writes,now) M.file(snap,boot,now,wall,synced)
--   M.valid(saved) M.restore(saved,boot,now,wall,synced,cfg) M.reage(snap,rec,now,wall,cfg) M.freeze(raw,d) M.withdraw(st,t0,t1)
--   M.keep_episodes(st,now) M.counts(snap,now,cfg)
local M={}
M.FILE='walk-state.json'
M.BAD='walk-state.bad.json'
M.META='walk-meta.json'
M.VERSION=1
M.URGENT_GAP=5
M.SAVE_GAP=60
M.IDLE_GAP=900
M.HOUR_CAP=60
M.CAP_GAP=300
M.FAIL_CAP=180  -- a12-108: writes in the last hour before even a 'fail' change waits CAP_GAP (see py)
M.MAX_AGE=86400
M.EP_KEEP=300
M.WAN_GRACE=10
M.FREEZE_MAX=3600
M.FAILED_MEMORY=1800
-- a12-111 F7: ovdone (the walk-end latch of an OpenVPN member, = the walk_ep it was said in) on flash, moved like walk_ep (see py)
M.TIMES={failed_at='m2',walk_ep='m',ovdone='m',ep_keep='m',blocked='m',cool='m',restarts='m',switch_fail='m',
  strikes='m1',silent='m1',opt='ml',att='l',brh='l0',last_switch='s',dead_since='s',bridge_end='s',
  check={'o',{'t','next'}},bridge={'o',{'since','up'}},ret={'o',{'back'}},
  hold={'mo',{'since','wd','out','away','hw'}},
  ttake='m',tvoid='m1'}  -- a12-112 F3 / H1 (see py)
M.PLAIN={'good','again','run','prob','walk_done'}
local URGENT={failed_at=true,walk_ep=true,bridge=true,walk_done=true,ovdone=true,check=true,strikes=true,hosts=true,prov=true}
local URGENT_GONE={walk_ep=true,bridge=true}
local FAIL={failed_at=true,walk_ep=true,prov=true}  -- a12-111: + prov; a12-108: kind 'fail' (with hosts/<tunnel>/soft): a server newly tried in the episode

local function num(v) return type(v)=='number' and v==v end
local function keys(t) local o={};for k in pairs(t or {}) do o[#o+1]=k end;table.sort(o,function(a,b) return tostring(a)<tostring(b) end);return o end
local function deep(v)
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=deep(x) end
  return o
end
M.deep=deep
local function is_list(t)
  if type(t)~='table' then return false end
  local n=0
  for k in pairs(t) do
    if type(k)~='number' then return false end
    n=n+1
  end
  return n==#t
end
local function empty(v) return v==nil or v=='' or (type(v)=='table' and next(v)==nil) end

local KEYS={}
for _,k in ipairs(keys(M.TIMES)) do KEYS[#KEYS+1]=k end
for _,k in ipairs(M.PLAIN) do KEYS[#KEYS+1]=k end
M.KEYS=KEYS

function M.snapshot(st,hosts)
  st=type(st)=='table' and st or {}
  local ctl={}
  for _,k in ipairs(KEYS) do
    local v=st[k]
    if not empty(v) and (type(v)=='table' or type(v)=='string' or num(v)) then ctl[k]=deep(v) end
  end
  local h={}
  for _,tid in ipairs(keys(type(hosts)=='table' and hosts or {})) do
    local rec,r=hosts[tid],nil
    for _,k in ipairs({'soft','held'}) do
      if type(rec)=='table' and type(rec[k])=='table' and next(rec[k])~=nil then r=r or {};r[k]=deep(rec[k]) end
    end
    if r~=nil and type(tid)=='string' then h[tid]=r end
  end
  local pv=st.prov
  if type(pv)=='table' then
    local part=M.prov_part(pv)
    if next(part)~=nil then ctl.prov=part end
  end
  return {ctl=ctl,hosts=h}
end

-- a12-111 item 31 (G20): the provider state st.prov on flash (see py PROV_KEEP / prov_part / prov_restore)
M.PROV_KEEP={'on','mode','since','ep','said','said566','said573','pa','up','swap','manual'}
M.PROV_TIMES={'since','ep','said','said566','said573'}
function M.prov_part(pv)
  local out={}
  for _,k in ipairs(M.PROV_KEEP) do
    local v=pv[k]
    if not empty(v) and (type(v)=='table' or type(v)=='string' or num(v) or v==true) then out[k]=deep(v) end
  end
  local ret=type(pv.ret)=='table' and pv.ret or {}
  local r={}
  for _,k in ipairs({'after','back'}) do if num(ret[k]) then r[k]=ret[k] end end
  if next(r)~=nil then out.ret=r end
  local rw=type(pv.rst)=='table' and M.snapshot(pv.rst,{}).ctl or {}
  if next(rw)~=nil then out.rwalk=rw end
  if out.on=='primary' then
    local n=0
    for _ in pairs(out) do n=n+1 end
    if n==1 then return {} end
  end
  return out
end

M.PROV_EP={'ep','said','said566','said573'}  -- a12-111 (Nano D4, see py)
function M.prov_walk(p)
  if #p<3 or p[2]~='prov' then return false end
  for _,k in ipairs(M.PROV_EP) do if p[3]==k then return true end end
  return #p>=5 and p[3]=='rst' and (p[4]=='failed_at' or p[4]=='walk_ep' or p[4]=='ovdone')  -- integ -111: = py WALK (+ the latch ovdone)
end
function M.prov_restore(ctl,long_off,now)
  local pv=ctl.prov
  if type(pv)~='table' then return end
  if long_off then
    ctl.prov=nil
    return
  end
  local rw=pv.rwalk
  pv.rwalk=nil
  local was=(pv.on=='primary' or pv.on=='reserve') and pv.on or 'primary'
  pv.boot={was=was,exhausted=(num(pv.said) and pv.said==pv.ep) and true or false}
  for _,k in ipairs({'on','mode','pa','manual'}) do pv[k]=nil end
  if type(rw)=='table' then
    if type(rw.walk_ep)=='table' and next(rw.walk_ep)~=nil then
      rw.ep_keep={}
      for _,tid in ipairs(keys(rw.walk_ep)) do rw.ep_keep[tid]=now+M.EP_KEEP end
    end
    rw.ep_ans=nil
    pv.rst=rw
  end
end

local function flat(x,path,out)
  if type(x)=='table' then
    if is_list(x) then
      for i,v in ipairs(x) do flat(v,path..(path=='' and '' or '/')..tostring(i-1),out) end
    else
      for k,v in pairs(x) do flat(v,path..(path=='' and '' or '/')..tostring(k),out) end
    end
  else
    out[path]=x
  end
  return out
end

local function top(p)
  local a,b=string.match(p,'^([^/]*)/?([^/]*)')
  if a=='ctl' and b~='' then return b end
  return a
end

local function same(a,b)
  if type(a)~=type(b) then return false end
  if type(a)~='table' then return a==b end
  for k,v in pairs(a) do if not same(v,b[k]) then return false end end
  for k in pairs(b) do if a[k]==nil then return false end end
  return true
end

local function failp(p)  -- a12-108: see py _fail
  if FAIL[top(p)] then return true end
  return string.match(p,'^hosts/[^/]+/soft/')~=nil
end

function M.change(old,new)
  if old==nil then old={ctl={},hosts={}} end
  if same(old,new) then return nil end
  local lo,ln=flat(old,'',{}),flat(new,'',{})
  local added,gone=false,false
  local urgent_add,urgent_gone,fail_add=false,false,false
  for p,v in pairs(ln) do
    if lo[p]==nil or lo[p]~=v then
      added=true
      if URGENT[top(p)] then urgent_add=true end
      if failp(p) then fail_add=true end
    end
  end
  for p in pairs(lo) do
    if ln[p]==nil then gone=true;if URGENT_GONE[top(p)] then urgent_gone=true end end
  end
  if not added then
    if not gone then return nil end
    return urgent_gone and 'urgent' or 'idle'
  end
  if fail_add then return 'fail' end
  return urgent_add and 'urgent' or 'normal'
end

function M.gap(kind,writes,now)
  local g=(kind=='urgent' or kind=='fail') and M.URGENT_GAP or kind=='normal' and M.SAVE_GAP or M.IDLE_GAP
  local n=0
  for _,t in ipairs(writes or {}) do if num(t) and now-t>=0 and now-t<3600 then n=n+1 end end
  if n>=(kind=='fail' and M.FAIL_CAP or M.HOUR_CAP) then return math.max(g,M.CAP_GAP) end
  return g
end

function M.due(last,kind,writes,now)
  if kind==nil then return false end
  return last==nil or now<last or now-last>=M.gap(kind,writes,now)
end

function M.used(st,now)  -- a12-97 (critic A-02): {tid: s} the walk time spent in each open episode, from the cap's start (see py)
  st=type(st)=='table' and st or {}
  local we=type(st.walk_ep)=='table' and st.walk_ep or {}
  local ea=type(st.ep_ans)=='table' and st.ep_ans or {}
  local out=nil
  for _,tid in ipairs(keys(we)) do
    local t0=we[tid]
    if num(t0) and type(tid)=='string' then
      if num(ea[tid]) and ea[tid]>t0 then t0=ea[tid] end
      out=out or {}
      out[tid]=math.max(0,now-t0)
    end
  end
  return out or {}
end

function M.file(snap,boot,now,wall,synced,spent,rec)  -- spent = M.used(st,now) (a12-97 A-02); rec = the pending re-age (a12-98 A-04, see py)
  local out={v=M.VERSION,boot=type(boot)=='string' and boot or '',t=now,ctl=snap.ctl,hosts=snap.hosts}
  if synced and num(wall) then out.wall=wall
  elseif type(rec)=='table' and num(rec.w) and type(rec.leaves)=='table' and #rec.leaves>0 then
    out.reage={w=rec.w+now,leaves=deep(rec.leaves)}  -- a12-98 A-04: a write before NTP keeps the anchor of the pending re-age (see py)
  end
  if type(spent)=='table' and next(spent)~=nil then out.used=spent end
  return out
end
local function anchor(saved)  -- a12-98 A-04: the 'reage' anchor of a file written before NTP -> {w, leaves} or nil (see py)
  local a=saved.reage
  if num(saved.wall) or type(a)~='table' or not num(a.w) or type(a.leaves)~='table' then return nil end
  local lv={}
  for _,x in ipairs(a.leaves) do
    if type(x)=='table' and type(x[1])=='table' and #x[1]>0 and num(x[2]) then lv[#lv+1]={x[1],x[2]} end
  end
  if #lv==0 then return nil end
  return {w=a.w,leaves=lv}
end

function M.valid(saved)
  if saved==false then return 'damaged' end
  if type(saved)~='table' then return 'type' end
  if saved.v~=M.VERSION then return 'version' end
  if not num(saved.t) or saved.t<0 or type(saved.boot)~='string' then return 'clock' end
  if type(saved.ctl)~='table' or (saved.hosts~=nil and type(saved.hosts)~='table') then return 'fields' end
  return ''
end

-- a12-111: the time leaves of a ctl part (the main one, prov.rwalk) under the path prefix `pre`; see py _ctl_times
local function pth(pre,...)
  local p={}
  for i,x in ipairs(pre) do p[i]=x end
  for _,x in ipairs({...}) do p[#p+1]=x end
  return p
end
local function ctl_times(ctl,pre,add)
  for _,k in ipairs(keys(M.TIMES)) do
    local kind,v=M.TIMES[k],ctl[k]
    if v~=nil then
      if kind=='s' then
        if num(v) then add(ctl,k,pth(pre,k)) end
      elseif type(v)=='table' then
        if kind=='m' then
          for _,a in ipairs(keys(v)) do if num(v[a]) then add(v,a,pth(pre,k,a)) end end
        elseif kind=='m2' then
          for _,a in ipairs(keys(v)) do
            if type(v[a])=='table' then for _,b in ipairs(keys(v[a])) do if num(v[a][b]) then add(v[a],b,pth(pre,k,a,b)) end end end
          end
        elseif kind=='m1' then
          for _,a in ipairs(keys(v)) do
            if type(v[a])=='table' and #v[a]>=2 and num(v[a][2]) then add(v[a],2,pth(pre,k,a,1)) end
          end
        elseif kind=='ml' then
          for _,a in ipairs(keys(v)) do
            if type(v[a])=='table' then for i,x in ipairs(v[a]) do if num(x) then add(v[a],i,pth(pre,k,a,i-1)) end end end
          end
        elseif kind=='l' then
          for i,x in ipairs(v) do if num(x) then add(v,i,pth(pre,k,i-1)) end end
        elseif kind=='l0' then
          for i,x in ipairs(v) do if type(x)=='table' and num(x[1]) then add(x,1,pth(pre,k,i-1,0)) end end
        elseif type(kind)=='table' and kind[1]=='o' then
          for _,f in ipairs(kind[2]) do if num(v[f]) then add(v,f,pth(pre,k,f)) end end
        elseif type(kind)=='table' and kind[1]=='mo' then
          for _,a in ipairs(keys(v)) do
            if type(v[a])=='table' then for _,f in ipairs(kind[2]) do if num(v[a][f]) then add(v[a],f,pth(pre,k,a,f)) end end end
          end
        end
      end
    end
  end
end

-- -> {{container,key,path}} of every time value (paths: list indexes from 0, like the Python twin)
local function times(snap)
  local out={}
  local function add(c,k,p) out[#out+1]={c,k,p} end
  local ctl=type(snap.ctl)=='table' and snap.ctl or {}
  ctl_times(ctl,{'ctl'},add)
  local pv=ctl.prov
  if type(pv)=='table' then  -- a12-111: the provider state and the reserve tier's walk memory
    for _,f in ipairs(M.PROV_TIMES) do if num(pv[f]) then add(pv,f,{'ctl','prov',f}) end end
    if type(pv.ret)=='table' and num(pv.ret.back) then add(pv.ret,'back',{'ctl','prov','ret','back'}) end
    if type(pv.rwalk)=='table' then ctl_times(pv.rwalk,{'ctl','prov','rwalk'},add) end
  end
  local hosts=type(snap.hosts)=='table' and snap.hosts or {}
  for _,tid in ipairs(keys(hosts)) do
    local rec=type(hosts[tid])=='table' and hosts[tid] or {}
    if type(rec.soft)=='table' then
      for _,h in ipairs(keys(rec.soft)) do
        local r=rec.soft[h]
        if type(r)=='table' and #r>=2 and num(r[2]) then add(r,2,{'hosts',tid,'soft',h,1}) end
      end
    end
    if type(rec.held)=='table' then
      for _,h in ipairs(keys(rec.held)) do if num(rec.held[h]) then add(rec.held,h,{'hosts',tid,'held',h}) end end
    end
  end
  return out
end

local function fm(cfg)
  local v=type(cfg)=='table' and cfg.failed_memory or nil
  if num(v) and v>0 then return v end
  return M.FAILED_MEMORY
end

function M.counts(snap,now,cfg)
  local ctl,f=snap.ctl or {},fm(cfg)
  local tried,held,bl,ep=0,0,0,0
  for _,x in pairs(type(ctl.failed_at)=='table' and ctl.failed_at or {}) do
    if type(x)=='table' then for _,v in pairs(x) do if num(v) and now-v>=0 and now-v<f then tried=tried+1 end end end
  end
  for _,r in pairs(snap.hosts or {}) do
    if type(r)=='table' and type(r.held)=='table' then for _,v in pairs(r.held) do if num(v) and v>now then held=held+1 end end end
  end
  for _,v in pairs(type(ctl.blocked)=='table' and ctl.blocked or {}) do if num(v) and v>now then bl=bl+1 end end
  for _ in pairs(type(ctl.walk_ep)=='table' and ctl.walk_ep or {}) do ep=ep+1 end
  return {episodes=ep,tried=tried,held=held,blocked=bl}
end

local function end_episodes(ctl,tids)
  local set=nil
  if tids~=nil then set={};for _,t in ipairs(tids) do set[t]=true end end
  for _,k in ipairs({'walk_ep','ep_keep','ovdone'}) do  -- a12-111 F7: the latch of an ended episode goes with it
    local x=ctl[k]
    if type(x)=='table' then
      for _,tid in ipairs(keys(x)) do if set==nil or set[tid] then x[tid]=nil end end
      if next(x)==nil then ctl[k]=nil end
    end
  end
  if set==nil or (ctl.walk_done~=nil and set[ctl.walk_done]) then ctl.walk_done=nil end
end

function M.restore(saved,boot,now,wall,synced,cfg)
  if saved==nil then return nil,{} end
  local why=M.valid(saved)
  if why~='' then return nil,{code='OWN-PERSIST-DAMAGED',why=why} end
  local f=fm(cfg)
  local snap={ctl=deep(saved.ctl),hosts=deep(saved.hosts or {})}
  local same_boot=saved.boot==boot and boot~='' and saved.t<=now
  local w=num(saved.wall) and saved.wall or nil
  local off,clock,delta=0,'same-boot',0
  if not same_boot then
    if synced and w~=nil and num(wall) then off,clock=math.max(0,(wall-now)-w),'trusted'
    else off,clock=0,'unknown' end
    if off>=M.MAX_AGE then return nil,{code='OWN-PERSIST-STALE',why='age',off=math.floor(off),clock=clock} end
    delta=-saved.t-off
  end
  local leaves={}
  for _,x in ipairs(times(snap)) do
    x[1][x[2]]=x[1][x[2]]+delta
    leaves[#leaves+1]={x[3],x[1][x[2]]}
  end
  local anc=anchor(saved)
  if anc~=nil then  -- a12-98 A-04: the restored values of an earlier boot never re-aged keep their anchor (see py)
    local lv={}
    for _,x in ipairs(anc.leaves) do lv[#lv+1]={x[1],x[2]+delta} end
    anc={w=anc.w-(saved.t+delta),leaves=lv}
    if not same_boot and synced and num(wall) and math.max(0,(wall-now)-anc.w)>=M.MAX_AGE then  -- nanohigh H26: never in the same boot (see py)
      return nil,{code='OWN-PERSIST-STALE',why='age',off=math.floor(math.max(0,(wall-now)-anc.w)),clock='anchor'}
    end
  end
  local ctl=snap.ctl
  local long_off=clock=='trusted' and off>=f
  M.prov_restore(ctl,long_off and not same_boot,now)  -- a12-111 (G20)
  for _,leaf in ipairs(leaves) do  -- a12-111 (Nano D4): the reserve's re-age leaves follow prov.rst (see py)
    local p=leaf[1]
    if #p>=3 and p[1]=='ctl' and p[2]=='prov' and p[3]=='rwalk' then p[3]='rst' end
  end
  if not same_boot then
    ctl.ep_keep=nil
    if long_off then end_episodes(ctl,nil)
    elseif type(ctl.walk_ep)=='table' and next(ctl.walk_ep)~=nil then
      ctl.ep_keep={}
      for _,tid in ipairs(keys(ctl.walk_ep)) do ctl.ep_keep[tid]=now+M.EP_KEEP end
    end
  end
  do  -- a12-97 (critic A-02): the OpenVPN cap counts only the walk time spent in the episode (see py)
    local sp=type(saved.used)=='table' and saved.used or {}
    local ea=nil
    for _,tid in ipairs(keys(type(ctl.walk_ep)=='table' and ctl.walk_ep or {})) do
      if num(sp[tid]) and sp[tid]>=0 then ea=ea or {};ea[tid]=now-sp[tid] end
    end
    ctl.ep_ans=ea
  end
  local info={code=long_off and 'OWN-PERSIST-STALE' or 'OWN-PERSIST-RESTORED',why=long_off and 'off' or '',clock=clock}
  if clock~='unknown' then info.off=math.floor(off) end
  if clock=='unknown' and w~=nil and #leaves>0 then info.reage={w=w,leaves=leaves} end
  if anc~=nil and info.reage==nil then
    if synced and num(wall) then  -- a12-98 A-04: the clock is known - the anchored values move by the real gaps at once (see py)
      local _,r=M.reage(snap,anc,now,wall,cfg)
      info.clock='anchor';info.off=r.off
    else info.reage=anc end
  end
  for k,v in pairs(M.counts(snap,now,cfg)) do info[k]=v end
  return snap,info
end

local function at(snap,path)
  local cur=snap
  for i,p in ipairs(path) do
    local last=i==#path
    local k=nil
    if type(cur)~='table' then return nil end
    if type(p)=='string' then k=p elseif num(p) then k=math.floor(p)+1 end
    if k==nil or cur[k]==nil then return nil end
    if last then return cur,k end
    cur=cur[k]
  end
  return nil
end

M.at=at
function M.reage(snap,rec,now,wall,cfg)
  if type(rec)~='table' or not num(rec.w) or not num(wall) then return snap,{off=0,n=0,long=false} end
  local off=math.max(0,(wall-now)-rec.w)
  local n,eps=0,{}
  for _,leaf in ipairs(rec.leaves or {}) do
    if type(leaf)=='table' and type(leaf[1])=='table' and num(leaf[2]) then
      local par,key=at(snap,leaf[1])
      if par~=nil and num(par[key]) and math.abs(par[key]-leaf[2])<0.01 then
        par[key]=leaf[2]-off
        n=n+1
        local p=leaf[1]
        if #p==3 and p[1]=='ctl' and p[2]=='walk_ep' then eps[#eps+1]=p[3] end
      end
    end
  end
  local long_off=off>=fm(cfg)
  if long_off and #eps>0 and type(snap.ctl)=='table' then end_episodes(snap.ctl,eps) end
  return snap,{off=math.floor(off),n=n,long=long_off}
end

function M.freeze(raw,d,rec)  -- Nano n96persist X1: the pending re-age leaves of the walk memory move with it (see py)
  if not (num(d) and d>0) or type(raw)~='table' then return raw end
  if type(rec)=='table' then
    for _,leaf in ipairs(rec.leaves or {}) do
      local p=type(leaf)=='table' and leaf[1] or nil
      if type(p)=='table' and #p>=3 and p[1]=='ctl' and (p[2]=='failed_at' or p[2]=='walk_ep' or p[2]=='ovdone' or M.prov_walk(p)) and num(leaf[2]) then
        local par,key=M.at({ctl=raw},p)
        if par~=nil and num(par[key]) and math.abs(par[key]-leaf[2])<0.01 then leaf[2]=leaf[2]+d end
      elseif type(p)=='table' and #p>=4 and p[1]=='hosts' and (p[3]=='soft' or p[3]=='held') and num(leaf[2]) then
        leaf[2]=leaf[2]+d  -- a12-97 (critic A-03): the daemon moves every host record d s at the same moment (see py)
      end
    end
  end
  if type(raw.ep_ans)=='table' then  -- a12-97 (A-02): the cap start of the episode moves too (see py)
    for tid,v in pairs(raw.ep_ans) do if num(v) then raw.ep_ans[tid]=v+d end end
  end
  if type(raw.prov)=='table' then  -- a12-111 (Nano D4): the provider latches and the reserve's walk move too (see py)
    for _,k in ipairs(M.PROV_EP) do if num(raw.prov[k]) then raw.prov[k]=raw.prov[k]+d end end
    if type(raw.prov.rst)=='table' then M.freeze(raw.prov.rst,d) end
  end
  if type(raw.failed_at)=='table' then
    local mu=type(raw.mute)=='table' and raw.mute or {}
    for tid,x in pairs(raw.failed_at) do
      if type(x)=='table' then
        local row=type(mu[tid])=='table' and mu[tid] or {}
        for sid,v in pairs(x) do
          if num(v) then
            if row[sid]==v then row[sid]=v+d end  -- a13-148 (Codex 148 r3 #4): its silence mark moves with it (see py)
            x[sid]=v+d
          end
        end
      end
    end
  end
  if type(raw.walk_ep)=='table' then
    for tid,v in pairs(raw.walk_ep) do if num(v) then raw.walk_ep[tid]=v+d end end
  end
  if type(raw.ovdone)=='table' then  -- a12-111 F7: the walk-end latch keeps naming its (moved) episode (see py)
    for tid,v in pairs(raw.ovdone) do if num(v) then raw.ovdone[tid]=v+d end end
  end
  return raw
end

local function withdraw_tier(st,t0,t1)  -- withdraw on the ov_ctl state of one tier (see py _withdraw_tier)
  local function inside(v) return num(v) and v>=t0 and v<=t1 end
  local sids={}
  local fa=type(st.failed_at)=='table' and st.failed_at or {}
  for _,tid in ipairs(keys(fa)) do
    local x=type(fa[tid])=='table' and fa[tid] or {}
    for _,sid in ipairs(keys(x)) do if inside(x[sid]) then x[sid]=nil;sids[sid]=true end end
    if next(x)==nil then fa[tid]=nil end
  end
  if st.failed_at~=nil and next(fa)==nil then st.failed_at=nil end
  local sk=type(st.strikes)=='table' and st.strikes or {}
  for _,sid in ipairs(keys(sk)) do
    local v=sk[sid]
    if type(v)=='table' and #v==2 and inside(v[2]) then
      if num(v[1]) and v[1]>1 then sk[sid]={v[1]-1,v[2]}
      else
        sk[sid]=nil
        if type(st.prob)=='table' then st.prob[sid]=nil end
      end
      if type(st.blocked)=='table' then st.blocked[sid]=nil end
      sids[sid]=true
    end
  end
  local sl=type(st.silent)=='table' and st.silent or {}
  for _,sid in ipairs(keys(sl)) do
    if type(sl[sid])=='table' and #sl[sid]==2 and inside(sl[sid][2]) then sl[sid]=nil;sids[sid]=true end
  end
  if type(st.run)=='table' then
    local r={}
    for _,x in ipairs(st.run) do if not sids[x] then r[#r+1]=x end end
    st.run=r
  end
  local ck=st.check
  if type(ck)=='table' and ck.suspect~=true and inside(ck.t) then st.check=nil end
  local we=type(st.walk_ep)=='table' and st.walk_ep or {}
  for _,tid in ipairs(keys(we)) do
    if inside(we[tid]) then
      we[tid]=nil
      if type(st.ep_keep)=='table' then st.ep_keep[tid]=nil end
    end
  end
  if st.walk_ep~=nil and next(we)==nil then st.walk_ep=nil end
  if type(st.ep_keep)=='table' and next(st.ep_keep)==nil then st.ep_keep=nil end
  return st,sids
end
-- Nano -111 R5 (SPEC-FAILOVER G21): the reserve tier's walk memory prov.rst is withdrawn too (see py withdraw)
function M.withdraw(st,t0,t1)
  local sids
  st,sids=withdraw_tier(st,t0,t1)
  local pv=st.prov
  if type(pv)=='table' and type(pv.rst)=='table' then
    local _,rs=withdraw_tier(pv.rst,t0,t1)
    for k in pairs(rs) do sids[k]=true end
  end
  return st,keys(sids)
end

local function keep_tier(st,now)  -- keep_episodes on the ov_ctl state of one tier (see py _keep_tier)
  local we=type(st.walk_ep)=='table' and st.walk_ep or {}
  if next(we)~=nil then
    local ek=type(st.ep_keep)=='table' and st.ep_keep or {}
    for _,tid in ipairs(keys(we)) do ek[tid]=math.max(num(ek[tid]) and ek[tid] or now,now+M.EP_KEEP) end
    st.ep_keep=ek
  end
  return st
end
-- Nano -111 R5 follow-up (SPEC-FAILOVER G13/G21): the reserve tier's open episodes in prov.rst are kept too (see py keep_episodes)
function M.keep_episodes(st,now)
  keep_tier(st,now)
  local pv=st.prov
  if type(pv)=='table' and type(pv.rst)=='table' then keep_tier(pv.rst,now) end
  return st
end

return M
