-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-82: the STOPWATCH of the transitions (pure; it only observes, never decides). Python twin: py/ov_trans.py
-- (the reference: read its header - the definition of the start and the end of every kind, the WAN pause, the taint after a
-- daemon restart). Shared cases: tests/test_ov_trans.py + tests/ov_driver_trans.lua.
--   M.new() M.observe(s,now,view) M.feed(s,now,t,code,fields) M.summary_new() M.summary_clean(x) M.add(sm,rec,wall)
--   M.flash_due(last,now,dirty) M.rows(sm) M.secs(ds) M.fields(rec)
local codes=require('ov_codes')
local M={}
M.KINDS={'server-change','protocol-change','bridge-start','bridge-back','bridge-end','return-primary','walk-exhausted','recovered',
  'provider-failover','provider-bridge','provider-return','provider-return-dark'}  -- a12-111 item 31 (see py)
M.KEEP=50
M.DAY_KEEP=600  -- a13-149 (see py)
M.DAY=86400
M.SHOW=10
M.FLASH_EVERY=600
M.SCHEMA=1
local INT_MAX=2147483647
local function C(k) return codes.code(k) end
local function set(keys) local o={};for _,k in ipairs(keys) do o[C(k)]=true end;return o end
local DEAD=set({'OWN-PROBE-FAIL','OWN-HANDSHAKE-NO-TRAFFIC','OWN-TX-NO-RX'})
local TRY=set({'OWN-SERVER-CHANGE','OWN-LANE-OTHER-COUNTRY'})
local START=set({'OWN-SERVER-CHANGE','OWN-LANE-OTHER-COUNTRY','OWN-TUNNEL-RESTART'})
local HOST_TRY=C('OWN-OVPN-HOST-TRY')  -- 30.11 (a12-110): one OpenVPN host attempt (VPN-OWN-290) = one tried
local PROBE_SKIP=codes.BY_KEY['OWN-OVPN-PROBE-SKIP']  -- a12-111 probeguard: a host skipped by the pre-auth probe (VPN-OWN-665, see py)
local KINDSET={}
for _,k in ipairs(M.KINDS) do KINDSET[k]=true end

local function keys(t) local o={};for k in pairs(t or {}) do o[#o+1]=k end;table.sort(o);return o end
local function str(v) if type(v)=='string' and v~='' then return v end;return nil end
local function nf(fields)
  local o={}
  for _,p in ipairs(fields or {}) do if type(p)=='table' and type(p[1])=='string' then o[p[1]]=p[2] end end
  return o
end
local function tun(s,tid) local x=tid~=nil and s.tun[tid] or nil;if type(x)=='table' then return x end;return {} end

function M.new() return {open={},chans={},tun={},wan=nil,seen=false} end

local function open(s,now,tid,leave)
  local o={t0=now,from=tid,fs=tun(s,tid).server,fp=tun(s,tid).proto,tried=0,wg=0,ov=0,wd=0,bridge=0,wins={},leave=leave and 1 or 0,
    phase='fail',walk=nil,again=0}
  if s.wan~=nil then o.wins[#o.wins+1]={now,nil} end
  return o
end

local function close(s,o,ch,kind,stop,to)  -- a12-110: only the WAN windows inside [t0, stop] (see py _close)
  local pause,wanf=0,0
  for _,w in ipairs(o.wins) do
    local lo=math.max(w[1],o.t0)
    local hi=(w[2]==nil) and stop or math.min(w[2],stop)
    if hi>lo then pause=pause+(hi-lo) end
    if w[1]<stop or w[1]==o.t0 then wanf=1 end
  end
  local sec=stop-o.t0-pause
  local ds=0
  if sec>0 then ds=math.floor(sec*10+0.5) end
  local r={kind=kind,channel=ch,from=o.from,from_server=o.fs,from_proto=o.fp,to=to,to_server=tun(s,to).server,
    to_proto=tun(s,to).proto,ds=math.min(ds,INT_MAX),tried=o.tried,tried_wg=o.wg,tried_ovpn=o.ov,bridge=o.bridge,wan=wanf,leave=o.leave,again=o.again}
  if o.pb~=nil and #o.pb>0 then r.probed=#o.pb end  -- a12-111 probeguard: only when the probe skipped a host (see py)
  return r
end

local function wan(s,t,down)
  if down and s.wan==nil then
    s.wan=t
    for _,ch in ipairs(keys(s.open)) do local w=s.open[ch].wins;w[#w+1]={t,nil} end
  elseif not down and s.wan~=nil then
    s.wan=nil
    for _,ch in ipairs(keys(s.open)) do
      local o=s.open[ch]
      local w=o.wins[#o.wins]
      if w~=nil and w[2]==nil then w[2]=math.max(t,w[1]) end
    end
  end
end

local function contains(list,x) for _,v in ipairs(list) do if v==x then return true end end;return false end

function M.observe(s,now,view)
  local recs={}
  if type(view)~='table' then view={} end
  s.seen=true
  local tn={}
  if type(view.tunnels)=='table' then for k,v in pairs(view.tunnels) do tn[k]=v end end
  s.tun=tn
  if view.wan=='up' or view.wan=='down' then wan(s,now,view.wan=='down') end
  local br=str(view.bridge)
  local chans=type(view.channels)=='table' and view.channels or {}
  local seen={}
  for _,ch in ipairs(keys(chans)) do
    local v=chans[ch]
    if type(v)=='table' and str(v.carrier)~=nil then
      local members={}
      for _,m in ipairs(type(v.members)=='table' and v.members or {}) do if type(m)=='string' then members[#members+1]=m end end
      local ok=v.ok==true
      local bridged=br~=nil and contains(members,br)
      local prev=s.chans[ch]
      local taint
      if prev==nil then taint=(not ok) or bridged
      else taint=prev.taint and not (ok and not bridged) end
      s.chans[ch]={carrier=v.carrier,members=members,taint=taint}
      seen[ch]=true
      local o=s.open[ch]
      if o~=nil then
        if o.phase=='fail' and o.walk~=nil and not ok then
          local r=close(s,o,ch,'walk-exhausted',o.walk,o.from)
          r.to_server=nil  -- a12-110 golden3 X7: no switch happened, no «to» server (see py)
          recs[#recs+1]=r
          local n=open(s,o.walk,o.from,o.leave==1)
          n.again=1
          n.fs,n.fp=o.fs,o.fp
          n.tried,n.wg,n.ov,n.wd=o.tried,o.wg,o.ov,1  -- owner 30.11: the whole episode (a12-110, see py)
          if o.pb~=nil and #o.pb>0 then  -- a12-111 probeguard: the whole episode too (see py)
            n.pb={}
            for _,x in ipairs(o.pb) do n.pb[#n.pb+1]=x end
          end
          if s.wan~=nil then n.wins={{math.max(o.walk,s.wan),nil}} end
          s.open[ch]=n
        elseif ok then
          if o.phase=='fail' then
            local kind
            if v.carrier~=o.from then kind='protocol-change'
            elseif tun(s,v.carrier).server~=o.fs then kind='server-change'
            else kind='recovered' end
            recs[#recs+1]=close(s,o,ch,kind,now,v.carrier)
            s.open[ch]=nil
          elseif o.phase=='bridge' and v.carrier==o.from then
            recs[#recs+1]=close(s,o,ch,'bridge-back',now,v.carrier)
            s.open[ch]=nil
          end
        end
      end
    end
  end
  for _,ch in ipairs(keys(s.chans)) do if not seen[ch] then s.chans[ch]=nil end end
  for _,ch in ipairs(keys(s.open)) do if not seen[ch] then s.open[ch]=nil end end
  return recs
end

local function owner(s,ch,tid)
  local o=s.open[ch]
  if tid==o.from then return true end
  local c=s.chans[ch]
  if c==nil or not contains(c.members,tid) then return false end
  for k,x in pairs(s.chans) do
    if k~=ch and x.carrier==tid and s.open[k]==nil then return false end
  end
  return true
end

-- 30.11 (a12-110): a line about an OpenVPN tunnel - its attempts are counted by their VPN-OWN-290 lines, never by the 012
local function isovpn(s,tid,f) return f.ovpn==true or tun(s,tid).proto=='ovpn' end

function M.feed(s,now,t,code,fields)
  local recs={}
  if not codes.CODES[code] then return recs end
  local f=nf(fields)
  local tid=str(f.tunnel)
  if DEAD[code] and tid~=nil then
    for _,ch in ipairs(keys(s.chans)) do
      local c=s.chans[ch]
      if c.carrier==tid and s.open[ch]==nil and not c.taint then s.open[ch]=open(s,now,tid,false) end
    end
    return recs
  end
  if START[code] and tid~=nil and str(f.to)==nil then
    for _,ch in ipairs(keys(s.chans)) do
      local c=s.chans[ch]
      if c.carrier==tid and s.open[ch]==nil and not c.taint then s.open[ch]=open(s,now,tid,f.leave==true) end
    end
    if TRY[code] and not isovpn(s,tid,f) and f.probe~=true then  -- a12-111 F5: a bridge probe is no tried (see py)
      for _,ch in ipairs(keys(s.open)) do
        if owner(s,ch,tid) then local o=s.open[ch];o.tried=o.tried+1;o.wg=o.wg+1 end
      end
    end
    return recs
  end
  if code==HOST_TRY and tid~=nil then  -- 30.11 (a12-110): the attempt of the OpenVPN executor itself
    -- critic -110 A: only the walked (failed) member, never a background attempt of another member (see py)
    for _,ch in ipairs(keys(s.open)) do
      local o=s.open[ch]
      if o.from==tid or (o.wd==1 and owner(s,ch,tid)) then o.tried=o.tried+1;o.ov=o.ov+1 end
    end
    return recs
  end
  if PROBE_SKIP~=nil and code==PROBE_SKIP and tid~=nil then  -- a12-111 probeguard: one probed per distinct host of a walked member (see py)
    local h=str(f.server)
    for _,ch in ipairs(keys(s.open)) do
      local o=s.open[ch]
      if o.from==tid or (o.wd==1 and owner(s,ch,tid)) then
        o.pb=o.pb or {}
        local k=h or ('#'..#o.pb)
        local seen=false
        for _,x in ipairs(o.pb) do if x==k then seen=true end end
        if not seen then o.pb[#o.pb+1]=k end
      end
    end
    return recs
  end
  if code==C('OWN-CHANNEL-SWITCH') or code==C('OWN-BRIDGE') or code==C('OWN-ONLINE-MOVE') or code==C('OWN-RETURN-PRIMARY') or code==C('OWN-LANE-HOME') then
    local to,frm=str(f.to),str(f.from)
    if f.phase~='COMMITTED' or to==nil then return recs end
    local ch=str(f.channel)
    if ch==nil then
      for _,k in ipairs(keys(s.chans)) do if s.chans[k].carrier==frm then ch=k;break end end
    end
    local c=ch~=nil and s.chans[ch] or nil
    if c==nil then return recs end
    frm=frm or c.carrier
    local o=s.open[ch]
    if (code==C('OWN-RETURN-PRIMARY') or code==C('OWN-LANE-HOME')) and o==nil then
      if not c.taint then recs[#recs+1]=close(s,open(s,now,frm,false),ch,'return-primary',t,to) end
    elseif code==C('OWN-BRIDGE') or code==C('OWN-ONLINE-MOVE') then  -- a13-137 F11
      if o==nil and not c.taint then
        o=open(s,now,frm,f.leave==true)
        s.open[ch]=o
      end
      if o~=nil and o.phase=='fail' then
        o.phase,o.bridge,o.walk='bridge',1,nil
        recs[#recs+1]=close(s,o,ch,'bridge-start',t,to)
      end
    else
      if o~=nil then
        local kind='protocol-change'
        if o.phase=='bridge' and to==o.from then kind='bridge-back' end
        recs[#recs+1]=close(s,o,ch,kind,t,to)
        s.open[ch]=nil
      elseif not c.taint then
        recs[#recs+1]=close(s,open(s,now,frm,f.leave==true),ch,'protocol-change',t,to)
      end
    end
    c.carrier=to
    return recs
  end
  if code==C('OWN-PROVIDER-FAILOVER') or code==C('OWN-PROVIDER-BRIDGE') or code==C('OWN-PROVIDER-RETURN') or code==C('OWN-PROVIDER-RETURN-FLAP')
      or code==C('OWN-PROVIDER-FAILOVER-OFF') then  -- Fable P5: + 570 (see py)
    -- a12-111 item 31: the provider level (see py feed)
    local to,frm=str(f.to),str(f.from)
    local ch=str(f.channel)
    if ch==nil then
      for _,k in ipairs(keys(s.chans)) do if s.chans[k].carrier==frm or s.chans[k].carrier==to then ch=k;break end end
    end
    local c=ch~=nil and s.chans[ch] or nil
    if c==nil then return recs end
    to=to or c.carrier
    local o=s.open[ch]
    if code==C('OWN-PROVIDER-FAILOVER') and f.why=='from-bridge' then
      if o~=nil and o.phase=='bridge' then
        recs[#recs+1]=close(s,o,ch,'provider-failover',t,to)
        s.open[ch]=nil
      end
      return recs
    end
    if f.phase~='COMMITTED' then return recs end
    frm=frm or c.carrier
    if code==C('OWN-PROVIDER-BRIDGE') then
      if o==nil and not c.taint then
        o=open(s,now,frm,false)
        s.open[ch]=o
      end
      if o~=nil and o.phase=='fail' then
        o.phase,o.bridge,o.walk='bridge',1,nil
        recs[#recs+1]=close(s,o,ch,'provider-bridge',t,to)
      end
    elseif code==C('OWN-PROVIDER-FAILOVER') or code==C('OWN-PROVIDER-RETURN-FLAP') then  -- Fable P5 (see py)
      if o~=nil then
        recs[#recs+1]=close(s,o,ch,'provider-failover',t,to)
        s.open[ch]=nil
      elseif not c.taint then
        recs[#recs+1]=close(s,open(s,now,frm,false),ch,'provider-failover',t,to)
      end
    elseif o~=nil and o.phase=='fail' then  -- Fable P5: the dark time of a dead reserve (see py)
      recs[#recs+1]=close(s,o,ch,'provider-return-dark',t,to)
      s.open[ch]=nil
    else
      if o~=nil then s.open[ch]=nil end
      if not c.taint then
        local r=close(s,open(s,now,frm,false),ch,'provider-return',t,to)
        r.bridge=(o~=nil and o.phase=='bridge') and 1 or 0
        recs[#recs+1]=r
      end
    end
    c.carrier=to
    return recs
  end
  if code==C('OWN-WALK-DONE') and tid~=nil then
    for _,ch in ipairs(keys(s.open)) do
      local o=s.open[ch]
      if o.from==tid then
        if f.bridge=='end' and o.phase=='bridge' then
          recs[#recs+1]=close(s,o,ch,'bridge-end',t,(s.chans[ch] or {}).carrier)
          s.open[ch]=nil
        elseif o.phase=='fail' then
          o.wd=1  -- a12-110: the walk goes on with the channel's other members (see py)
          if o.again==0 and o.walk==nil then o.walk=t end
        end
      end
    end
    return recs
  end
  if code==C('OWN-WAN-DOWN') then wan(s,t,true)
  elseif code==C('OWN-WAN-BACK') then wan(s,t,false) end
  return recs
end

-- the summary ---------------------------------------------------------------------------------------------------------------
function M.summary_new() return {v=M.SCHEMA,kinds={},recent={},d={}} end

local function id(v)
  if type(v)~='string' or v=='' then return nil end
  return string.sub(string.gsub(v,'[^A-Za-z0-9_.:-]','_'),1,32)
end
local function n(v)
  if type(v)=='number' and v==math.floor(v) and v>=0 and v<=INT_MAX then return v end
  return nil
end
local function rec(x)
  if type(x)~='table' or not KINDSET[x.k] or n(x.ds)==nil then return nil end
  local r={k=x.k,ds=x.ds}
  for _,key in ipairs({'ch','f','fs','fp','t','ts','tp'}) do local v=id(x[key]);if v~=nil then r[key]=v end end
  for _,key in ipairs({'n','nw','no','w','p'}) do if n(x[key])~=nil then r[key]=x[key] end end  -- a12-110: + tried_wg / tried_ovpn
  for _,key in ipairs({'b','wan','lv','ag'}) do if x[key]==1 then r[key]=1 end end
  return r
end

local function islist(x)
  if type(x)~='table' then return false end
  local c=0
  for _ in pairs(x) do c=c+1 end
  return c==#x
end

-- a13-149: does the record count in «без интернета» (see py gap_of); its short row {wall, kind, ds, counts, channel}
local NO_GAP={['bridge-back']=true,['return-primary']=true,['provider-return']=true}  -- a12-111
local function drow(r)
  local g=(r.b~=1 or r.k=='bridge-start' or r.k=='provider-bridge') and not NO_GAP[r.k]  -- a12-111: + provider-bridge; a12-110 golden3 X5
  return {r.w,r.k,r.ds,g and 1 or 0,r.ch or ''}
end

function M._day_rows(sm)  -- (see py)
  sm.d={}
  for _,r in ipairs(sm.recent) do if r.w~=nil then sm.d[#sm.d+1]=drow(r) end end
  if #sm.recent>=M.KEEP then sm.dp=#sm.d>0 and sm.d[1][1] or INT_MAX end
end

function M.summary_clean(x)
  local sm=M.summary_new()
  if type(x)~='table' or x.v~=M.SCHEMA then return sm end
  local kinds=type(x.kinds)=='table' and x.kinds or {}
  for _,k in ipairs(M.KINDS) do
    local e=kinds[k]
    if type(e)=='table' and n(e.n)~=nil and e.n>0 then
      local y={n=e.n,sum=n(e.sum) or 0,max=n(e.max) or 0,last=n(e.last) or 0}
      if n(e.lw)~=nil then y.lw=e.lw end
      sm.kinds[k]=y
    end
  end
  local all={}
  for _,z in ipairs(islist(x.recent) and x.recent or {}) do local r=rec(z);if r~=nil then all[#all+1]=r end end
  for i=math.max(1,#all-M.KEEP+1),#all do sm.recent[#sm.recent+1]=all[i] end
  if n(x.since)~=nil then sm.since=x.since end  -- a13-125 (see py)
  if type(x.d)=='table' then  -- an empty day is a day (Codex r6 #6)
    local ok={}
    for _,r in ipairs(x.d) do
      if type(r)=='table' and #r==5 and n(r[1])~=nil and KINDSET[r[2]] and n(r[3])~=nil and (r[4]==0 or r[4]==1) and type(r[5])=='string' then
        ok[#ok+1]={r[1],r[2],r[3],r[4],r[5]}
      end
    end
    for i=math.max(1,#ok-M.DAY_KEEP+1),#ok do sm.d[#sm.d+1]=ok[i] end
    if n(x.dp)~=nil then sm.dp=x.dp end
  else  -- a summary written before a13-149 (see py)
    M._day_rows(sm)
  end
  return sm
end

function M.add(sm,r,wall)
  local k=r.kind
  if not KINDSET[k] then return sm end
  local ds=math.min(math.max(0,math.floor(r.ds)),INT_MAX)
  local w=n(wall)
  local e=sm.kinds[k] or {n=0,sum=0,max=0,last=0}
  e.n=math.min(e.n+1,INT_MAX)
  e.sum=math.min(e.sum+ds,INT_MAX)
  e.max=math.max(e.max,ds)
  e.last=ds
  e.lw=w
  sm.kinds[k]=e
  local x=rec({k=k,ds=ds,ch=r.channel,f=r.from,fs=r.from_server,fp=r.from_proto,t=r.to,ts=r.to_server,tp=r.to_proto,n=r.tried,nw=r.tried_wg,no=r.tried_ovpn,p=r.probed,w=w,
    b=r.bridge,wan=r.wan,lv=r.leave,ag=r.again})
  local all={}
  for _,z in ipairs(sm.recent) do all[#all+1]=z end
  all[#all+1]=x
  sm.recent={}
  for i=math.max(1,#all-M.KEEP+1),#all do sm.recent[#sm.recent+1]=all[i] end
  if w~=nil and sm.dp==INT_MAX then sm.dp=w end  -- a13-149 (Codex r6 #19, see py)
  if w~=nil then
    local dd={}
    for _,z in ipairs(sm.d or {}) do if z[1]>w-M.DAY then dd[#dd+1]=z end end
    dd[#dd+1]=drow(x)
    if #dd>M.DAY_KEEP then
      while #dd>M.DAY_KEEP do table.remove(dd,1) end
      sm.dp=dd[1][1]
    end
    sm.d=dd
  end
  return sm
end

-- a deep equality of two read summaries (the Python twin compares with ==)
function M.same(a,b)
  if type(a)~=type(b) then return false end
  if type(a)~='table' then return a==b end
  for k,v in pairs(a) do if not M.same(v,b[k]) then return false end end
  for k in pairs(b) do if a[k]==nil then return false end end
  return true
end

function M.flash_due(last,now,dirty)
  return dirty==true and (last==nil or now-last>=M.FLASH_EVERY or now<last)
end

-- E82-08: «За 24 часа» of the pair, from every transition of the day (a13-149, see py day)
local STAY={['walk-exhausted']=true,recovered=true,['bridge-end']=true}  -- a13-149 (Codex r6 #7, see py)
local function moved(r) return not STAY[r[2]] and not (r[2]=='provider-failover' and r[4]~=1) end  -- a13-153 (see py _moved)
function M.day(sm,now,pair)
  local n,sum,gap,mx,lanes=0,0,0,0,0
  local by={}
  if sm.d==nil then local c={};for k,v in pairs(sm) do c[k]=v end;M._day_rows(c);sm=c end
  for _,r in ipairs(sm.d) do
    if now>=r[1] and now-r[1]<M.DAY then
      if pair==nil or r[5]=='' or r[5]==pair then
        if moved(r) then
          n=n+1;sum=sum+r[3]
          if r[3]>mx then mx=r[3] end
        end  -- a13-137: the longest of the day (the core state's transitions.max_s; see py)
        if r[4]==1 then gap=gap+r[3] end
        local k=by[r[2]] or {0,0,0}
        k[1]=k[1]+1;k[2]=k[2]+r[3];k[3]=math.max(k[3],r[3])
        by[r[2]]=k
      elseif moved(r) then lanes=lanes+1 end
    end
  end
  local kinds={}
  for _,k in ipairs(M.KINDS) do
    local x=by[k]
    if x then kinds[#kinds+1]={kind=k,n=x[1],avg_ds=math.floor((2*x[2]+x[1])/(2*x[1])),max_ds=x[3]} end
  end
  return {n=n,sum_ds=math.min(sum,INT_MAX),gap_ds=math.min(gap,INT_MAX),max_ds=math.min(mx,INT_MAX),
    partial=sm.dp~=nil and now-sm.dp<M.DAY,lanes=lanes,kinds=kinds}
end

function M.rows(sm,now,pair)
  local out,total={},0
  for _,k in ipairs(M.KINDS) do
    local e=sm.kinds[k]
    if e then
      total=total+e.n
      out[#out+1]={kind=k,n=e.n,avg_ds=math.floor((2*e.sum+e.n)/(2*e.n)),max_ds=e.max,last_ds=e.last,last_wall=e.lw}
    end
  end
  local r={}
  for i=#sm.recent,math.max(1,#sm.recent-M.SHOW+1),-1 do r[#r+1]=sm.recent[i] end
  local res={kinds=out,recent=r,total=total}
  if type(now)=='number' then res.day=M.day(sm,now,pair) end
  if sm.since~=nil then res.since=sm.since end  -- a13-149 (see py)
  return res
end

function M.secs(ds) return string.format('%d.%d',math.floor(ds/10),ds%10) end

function M.fields(r)
  local out={{'kind',r.kind},{'channel',r.channel},{'from',r.from},{'from_server',r.from_server},{'to',r.to},{'to_server',r.to_server},
    {'proto',(r.from_proto or '-')..'/'..(r.to_proto or '-')},{'seconds',M.secs(r.ds)},{'tried',r.tried},{'tried_wg',r.tried_wg or 0},{'tried_ovpn',r.tried_ovpn or 0}}
  if type(r.probed)=='number' and r.probed>0 then out[#out+1]={'probed',r.probed} end  -- a12-111 probeguard (see py)
  for _,x in ipairs({{'bridge',r.bridge},{'wan',r.wan},{'leave',r.leave},{'again',r.again}}) do out[#out+1]=x end
  return out
end

return M
