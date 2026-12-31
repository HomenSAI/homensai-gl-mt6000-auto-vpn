-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage Ф2: the PAIR controller decision (pure). Python twin: py/ov_ctl.py (the reference; read its
-- header: probe statistics, «no WAN» != «tunnel dead», restart without ifdown, growing server blocks 1 -> 2 -> 5 min,
-- budget of optional switches, return to the primary with hysteresis; stage A: two WG thresholds (silent seconds T2),
-- tick-late reset №2, tx without rx R1, clock no-penalty T4/R4, key/account check after silent servers №5, account
-- guards №7, jitter №19, probation №16, probe generations №18; shared cases tests/ov_cases_f2.json, ov_cases_a.json).
--   M.decide(model,st,probes,now,cfg,wan,facts) -> action, st2     M.after(st,action,ok,now,cfg,model) -> st2
--   M.prune(st,now,cfg)  M.probe_timeout(st,tid)  M.loss(st,tid)  M.blocked_for(st,sid,now)  M.gate(s,a,now,cfg,facts,walk,later,model,tid)  M.account_of(model,tid)
local codes=require('ov_codes')
local Council=require('ov_council')
local J=require('ov_judge')  -- a13-130 judge (see py)
local H=require('ov_health')
local I=require('ov_import')
local Mo=require('ov_model')
local L=require('ov_loss')
local S=require('ov_stops')
local M={}
-- a12-73 (owner 24.11 15:00): every stop / limit value comes from ov_stops (the ONE table; see py/ov_ctl.CFG)
local V=S.val
-- a12-82 L7: the product value = the ov_stops rule fails_needed via ov_main; the controller's own default = ov_stops.lib (see py)
M.CFG={fails_needed=S.lib('fails_needed'),all_dead='killswitch',all_dead_gl_after=V('all_dead_gl_after'),block_steps=V('block_steps'),
  strike_forget=V('strike_forget'),window=20,
  return_primary='never',return_after=V('return_after'),return_max=V('return_max'),return_flap=V('return_flap'),
  return_reset=V('return_reset'),hold=V('switch_hold'),budget_window=V('budget_window'),
  budget_optional=V('budget_optional'),budget_return=V('budget_return'),restart='on',restart_every=V('restart_every'),budget_lane=V('budget_lane'),
  pending_wait=V('pending_wait'),
  dead_wait=V('dead_wait'),silent_forget=V('silent_forget'),cool=V('cool'),jitter=10,check_after=V('account_check'),
  account_backoff=V('account_pause'),account_sessions=V('session_budget'),sessions_others=S.knob('sessions_others'),attempts_per_min=V('storm'),probation=2,
  -- the owner's golden rule (23.11, see py/ov_ctl.CFG): servers of the failed channel first, the other member after
  server_first='on',first_total=V('first_total'),
  bridge='off',  -- owner 25.11: the bridge; the product default 'on' comes from ov_main.SETTINGS (see py)
  server_order='fastest',  -- owner 23.11: the product setting server_order 'fastest' | 'list' (see py/ov_ctl.CFG)
  warm='on',warm_every=V('warm_every'),warm_fresh=V('warm_fresh'),warm_best=2,
  hold_max=V('hold_max'),
  bridge_confirm=V('bridge_confirm'),  -- a12-82 (Fable -81 R6): the bridge's way back (see py)
  -- a12-82 (Fable -81 L2): the limiter of the bridge (see py)
  bridge_flap=V('bridge_flap'),bridge_flap_window=V('bridge_flap_window'),bridge_budget=V('bridge_budget'),
  bridge_window=V('bridge_window'),bridge_stable=V('bridge_stable'),
  failed_memory=V('failed_memory'),
  walk_fresh=V('walk_fresh'),  -- a12-82 W1: the end of a failure episode (see py)
  round_pause=V('round_pause'),  -- a12-73: the pace of the later rounds when nothing untried is left (see py/ov_ctl.CFG)
  wan_cold=S.lib('wan_cold'),wan_cold_wait=V('wan_cold_wait'),  -- a12-102: the cold WAN window (0 = off here; the product value via ov_main)
  steady_miss=S.lib('steady_miss'),  -- a12-107: isolated lost probes keep ok_since (0 here; the product value via ov_main; see py)
  test='off',test_window=6,test_batch=4,  -- a12-110: the continuous test while every member is dead (off here; the product value via ov_main)
  loss_bad=20,  -- a12-112 loss: the WAN loss bar of the 'fastest' walk (rank_order; the product value via ov_main, see py)
  outage_max=S.lib('outage_max'),  -- a12-112 outage: the outage guard (0 = off here; the product value 180 via ov_main, see py)
  ovprobe_guard=900,ovprobe_round=60,  -- a12-111 probeguard: the OpenVPN pre-auth probe in the guard / the all-dead rounds (see py)
  online_strict=0,  -- a13-137 stage 5 (owner 13.12): 0 = a fresh site «yes» moves the LAN at once (M.online_now, see py CFG)
  passive_max=0,  -- a12-111 walkfix R2: the cap of the passive liveness (0 = off here; the product value 20 via ov_main, see py)
  stops={}}  -- a12-73: the stop module settings {master, rules} (ov_stops.conf)
M.WARM_GAP=V('warm_gap')  -- s between two background probe starts (storm guard)
-- a12-72e FIX Н7: the background probe's wait before «dead» = two dead thresholds (see py/ov_ctl.warm_wait); defined after cfg_of
function M.warm_wait(cfg) local c=M._cfg_of(cfg);return math.max(c.pending_wait,2*c.dead_wait) end
M.HS_FRESH=V('hs_fresh')
M.LOSS_MUTE=60  -- a13-154 (see py)
M.FORCE_KEYS={['OWN-TUNNEL-SLOW']=true,['OWN-QUALITY-FAIL']=true}  -- a12-110: the daemon's failure signals on a probe (see py FORCE_KEYS)
local function C(key) return codes.code(key) end
local function num(v) return type(v)=='number' end
M.HOLD_TIMES={'since','pz','wd','out','away','k','hw'}  -- a12-82: the times of a hold record; a12-83 R82-01: hw (see py)
local function by_id(items,i)
  for _,x in ipairs(items or {}) do if x.id==i then return x end end
  return nil
end
local function dict(t) local o={};if type(t)=='table' then for k,v in pairs(t) do o[k]=v end end;return o end
local function keys(t) local o={};for k in pairs(t) do o[#o+1]=k end;table.sort(o);return o end
local function contains(l,v) for _,x in ipairs(l or {}) do if x==v then return true end end;return false end
local function pair_lane_mates(model,pair)  -- a12-96 (Nano n95og2b): the non-pair members of every lane with a pair tunnel (see py)
  local out={}
  for _,c in ipairs(model.channels or {}) do
    local mem=c.members or {}
    local has=false
    for _,m in ipairs(mem) do if contains(pair,m) then has=true end end
    if c.role=='lane' and has then
      for _,m in ipairs(mem) do  -- review O1-04: never the active member of its lane (it walks its own lane, see py)
        if not contains(pair,m) and not contains(out,m) and m~=c.active then out[#out+1]=m end
      end
    end
  end
  return out
end
local function round2(x) return math.floor(x*100+0.5)/100 end
local function round1(x) return math.floor(x*10+0.5)/10 end
local function strlist(v)
  local o={}
  if type(v)=='table' then for _,x in ipairs(v) do if type(x)=='string' then o[#o+1]=x end end end
  return o
end
local function numlist(v)
  local o={}
  if type(v)=='table' then for _,x in ipairs(v) do if num(x) then o[#o+1]=x end end end
  return o
end

M.SPARE_WAIT=30  -- a13-149 (Codex r5 #3 / #8, see py)
function M.standing(model,tid,hosts)  -- the server / OpenVPN host a member stands on, '' = not known (see py)
  for _,t in ipairs(model.tunnels or {}) do if t.id==tid then return type(t.active)=='string' and t.active or '' end end
  local x=type(hosts)=='table' and hosts[tid] or nil
  return type(x)=='string' and x or ''
end
function M._spare_unconfirmed(model,s,probes,c,tid,now,need,hosts)  -- an unconfirmed spare of a dead carrier: waited for, then not answering (see py)
  s.unc=s.unc or {}
  local u=s.unc
  local car=c and c.active or nil
  local mem=false
  for _,x in ipairs(c and c.members or {}) do if x==tid then mem=true end end
  if not mem or tid==car then return false end
  local p=probes[tid]
  local pc=car~=nil and probes[car] or nil
  local alive=false
  if type(pc)=='table' then alive=pc.ok==true else alive=pc==true end
  alive=alive and M._fresh_answer(probes,car)
  if type(p)~='table' or p.held or alive or (u[tid]==nil and (s.fails[car] or 0)<need) then u[tid]=nil;return false end
  if p.ok==true and M._fresh_answer(probes,tid) then u[tid]=nil;return false end
  local sid=M.standing(model,tid,hosts)
  if u[tid]==nil or u[tid][1]~=sid or u[tid][2]>now then u[tid]={sid,now} end
  return now-u[tid][2]>=M.SPARE_WAIT
end

function M._judge_wait(s,tid,now,gen)  -- a13-130 judge (see py _judge_wait; trio 07.12: a new generation = a new wait)
  s.wsite=s.wsite or {}
  s.wsgen=s.wsgen or {}
  local g=((type(gen)=='number' and gen==gen) or type(gen)=='string') and gen or -1  -- trio R4: the tunnel's own server (see py)
  local w=s.wsite[tid]
  if type(w)~='number' or w>now or s.wsgen[tid]~=g then s.wsite[tid]=now;s.wsgen[tid]=g;w=now end
  return now-w<J.WAIT_MAX
end

function M._judge_ident(model,tid)  -- trio R4 (see py _judge_ident)
  for _,t in ipairs(type(model)=='table' and type(model.tunnels)=='table' and model.tunnels or {}) do
    if type(t)=='table' and t.id==tid then return type(t.active)=='string' and t.active or nil end
  end
  return nil
end

function M._fresh_answer(probes,m)  -- trio R7 (see py _fresh_answer)
  local p=type(probes)=='table' and probes[m] or nil
  if type(p)=='table' and type(p.ready)=='number' and p.ready==p.ready then return true end  -- a13-137 F4: the map's fresh «yes» (see py)
  if type(p)=='table' and p.passive then return false end  -- all-variants (see py)
  if type(p)=='table' and p.ready~=nil and type(p.ready)~='number' then return false end  -- a13-137 stage 5: the readiness map (see py)
  if type(p)~='table' or p.judged~='sites' then return true end
  local a=p.web_age
  return type(a)=='number' and a>=0 and a<=J.WEB_FRESH/2
end

function M._judge_hold(need)  -- trio 07.12 (see py _judge_hold)
  return math.min(need,math.max(2,need-1))
end

local function st_of(st)
  st=type(st)=='table' and st or {}
  local stats={}
  for tid,x in pairs(type(st.stats)=='table' and st.stats or {}) do
    if type(x)=='table' then
      stats[tid]={ring=type(x.ring)=='string' and x.ring or '',rtt=num(x.rtt) and x.rtt or nil,
        ok_since=num(x.ok_since) and x.ok_since or nil}
    end
  end
  local strikes={}
  for k,v in pairs(type(st.strikes)=='table' and st.strikes or {}) do
    if type(v)=='table' and #v==2 and num(v[1]) and num(v[2]) then strikes[k]={v[1],v[2]} end
  end
  local restarts={}
  for k,v in pairs(type(st.restarts)=='table' and st.restarts or {}) do if num(v) then restarts[k]=v end end
  -- Ф3: the budget is counted PER TUNNEL ({tid: [t ...]}; an old Ф2 list is dropped)
  local opt={}
  if type(st.opt)=='table' then
    for k,v in pairs(st.opt) do
      if type(k)=='string' and type(v)=='table' then opt[k]=numlist(v) end
    end
  end
  local pending={}
  for k,v in pairs(type(st.pending)=='table' and st.pending or {}) do
    if type(v)=='table' and #v>=3 and #v<=6 and (v[1]=='server' or v[1]=='restart' or v[1]=='rotate') and type(v[2])=='string'
      and num(v[3]) then
      pending[k]={v[1],v[2],v[3],num(v[4]) and v[4] or 0,num(v[5]) and v[5] or 0,v[6]==true}  -- [6] the check (X2)
    end
  end
  local ret=type(st.ret)=='table' and st.ret or {}
  local sf={}
  for k,v in pairs(type(st.switch_fail)=='table' and st.switch_fail or {}) do if num(v) then sf[k]=v end end
  local silent={}
  for k,v in pairs(type(st.silent)=='table' and st.silent or {}) do
    if type(v)=='table' and #v==2 and num(v[1]) and num(v[2]) then silent[k]={v[1],v[2]} end
  end
  local cool,good,prob={},{},{}
  for k,v in pairs(type(st.cool)=='table' and st.cool or {}) do if num(v) then cool[k]=v end end
  for k,v in pairs(type(st.good)=='table' and st.good or {}) do if type(v)=='string' then good[k]=v end end
  for k,v in pairs(type(st.prob)=='table' and st.prob or {}) do if num(v) then prob[k]=v end end
  local ck
  if type(st.check)=='table' then
    local c=st.check
    ck={servers=strlist(c.servers),tunnel=type(c.tunnel)=='string' and c.tunnel or nil,tried=c.tried==true,
      suspect=c.suspect==true,next=num(c.next) and c.next or nil,n=num(c.n) and c.n or 0,t=num(c.t) and c.t or 0}
  end
  local cdead={}
  for k,v in pairs(type(st.cdead)=='table' and st.cdead or {}) do if num(v) then cdead[k]=v end end
  local warm={}
  local wm=type(st.warm)=='table' and st.warm or {}
  for _,k in ipairs({'ok','fail','try'}) do
    if type(wm[k])=='table' then
      local x={}
      for a,b in pairs(wm[k]) do if type(a)=='string' and num(b) then x[a]=b end end
      if next(x)~=nil then warm[k]=x end
    end
  end
  if num(wm.last) then warm.last=wm.last end
  local ev={}
  if type(st.ev)=='table' then
    for _,x in ipairs(st.ev) do if type(x)=='table' and type(x.code)=='string' then ev[#ev+1]=x end end
  end
  local out={fails=dict(st.fails),blocked=dict(st.blocked),dead_since=num(st.dead_since) and st.dead_since or nil,
    strikes=strikes,stats=stats,wan=st.wan=='down' and 'down' or 'up',restarts=restarts,opt=opt,pending=pending,
    last_switch=num(st.last_switch) and st.last_switch or nil,switch_fail=sf,
    ret={after=num(ret.after) and ret.after or nil,back=num(ret.back) and ret.back or nil},
    silent=silent,cool=cool,run=strlist(st.run),good=good,check=ck,prob=prob,att=numlist(st.att),cdead=cdead,
    gen=num(st.gen) and st.gen or 0,nopen=st.nopen==true,ev=ev}
  local hd={}  -- the start of an attempt held by the executor (only for a pending action)
  for k,v in pairs(type(st.held)=='table' and st.held or {}) do if num(v) and pending[k]~=nil then hd[k]=v end end
  if next(hd)~=nil then out.held=hd end
  if next(warm)~=nil then out.warm=warm end  -- only when there is something (see py _st)
  local fa={}  -- a12-72e FIX: failed_at {tid: {sid: t}} - only when there is something
  for k,v in pairs(type(st.failed_at)=='table' and st.failed_at or {}) do
    if type(k)=='string' and type(v)=='table' then
      local x={}
      for a,b in pairs(v) do if type(a)=='string' and num(b) then x[a]=b end end
      if next(x)~=nil then fa[k]=x end
    end
  end
  if next(fa)~=nil then out.failed_at=fa end
  local rk={}  -- a12-73: the learned speed table {sid: {answers, failures, seconds}} (see py _st)
  for k,v in pairs(type(st.rank)=='table' and st.rank or {}) do
    if type(k)=='string' and type(v)=='table' and #v==3 and num(v[1]) and num(v[2]) and num(v[3]) then
      rk[k]={math.floor(v[1]),math.floor(v[2]),v[3]}
    end
  end
  if next(rk)~=nil then out.rank=rk end
  local lo={}  -- a12-112 loss: the FRESH WAN loss of the WireGuard servers {sid: {loss %, rtt ms | -1}} (see py _st)
  for k,v in pairs(type(st.loss)=='table' and st.loss or {}) do
    if type(k)=='string' and type(v)=='table' and #v==2 and num(v[1]) and num(v[2]) then lo[k]={v[1],v[2]} end
  end
  if next(lo)~=nil then out.loss=lo end
  local vo={}  -- a13-161: the votes of the methods (see py _st)
  for k,v in pairs(type(st.votes)=='table' and st.votes or {}) do if type(k)=='string' and num(v) then vo[k]=v end end
  if next(vo)~=nil then out.votes=vo end
  -- a12-72e merge: the ONE walk memory is failed_at; walk_done = only the latch of the walk-end event 159 (see py _st)
  if num(st.bridge_end) then out.bridge_end=st.bridge_end end  -- a12-95 (see py)
  if type(st.walk_done)=='string' then out.walk_done=st.walk_done end
  local we={}  -- a12-82 W1: {tid: start of its failure episode} (see py _st)
  for k,v in pairs(type(st.walk_ep)=='table' and st.walk_ep or {}) do if type(k)=='string' and num(v) then we[k]=v end end
  if next(we)~=nil then out.walk_ep=we end
  local ek={}  -- a12-96: {tid: an open episode is kept until} (see py)
  for k,v in pairs(type(st.ep_keep)=='table' and st.ep_keep or {}) do if type(k)=='string' and num(v) then ek[k]=v end end
  if next(ek)~=nil then out.ep_keep=ek end
  local en={}  -- a12-110 golden3 X2: {lane tid: its death threshold} (see py _st)
  for k,v in pairs(type(st.ep_need)=='table' and st.ep_need or {}) do if type(k)=='string' and num(v) then en[k]=v end end
  if next(en)~=nil then out.ep_need=en end
  local od={}  -- a12-110: {tid: the episode whose walk end was said} (see py)
  for k,v in pairs(type(st.ovdone)=='table' and st.ovdone or {}) do if type(k)=='string' and num(v) then od[k]=v end end
  if next(od)~=nil then out.ovdone=od end
  local bp={}  -- a12-111 F5: {tid: the OpenVPN gap of its bridge probe} (see py)
  for k,v in pairs(type(st.bprobe)=='table' and st.bprobe or {}) do if type(k)=='string' and num(v) then bp[k]=v end end
  if next(bp)~=nil then out.bprobe=bp end
  if num(st.wan_since) then out.wan_since=st.wan_since end  -- a12-96 O1-01 (see py)
  local tk={}  -- a12-112 F3: {sid: taken on a check's answer at} (see py)
  for k,v in pairs(type(st.ttake)=='table' and st.ttake or {}) do if type(k)=='string' and num(v) then tk[k]=v end end
  if next(tk)~=nil then out.ttake=tk end
  local rc={}  -- a13-148: {tid: its last recovery attempt (recover_live)} (see py)
  for k,v in pairs(type(st.rcv)=='table' and st.rcv or {}) do if type(k)=='string' and num(v) then rc[k]=v end end
  if next(rc)~=nil then out.rcv=rc end
  local mu={}  -- a13-148 (Codex 147 r1 #4): mute {tid: {sid: t}} - no handshake (see py)
  for k,v in pairs(type(st.mute)=='table' and st.mute or {}) do
    if type(k)=='string' and type(v)=='table' then
      local x={}
      for a,b in pairs(v) do if type(a)=='string' and num(b) then x[a]=b end end
      if next(x)~=nil then mu[k]=x end
    end
  end
  if next(mu)~=nil then out.mute=mu end
  local ps={}  -- a13-152: psil {tid: {sid: t}} - a silent bridge probe (see py)
  for k,v in pairs(type(st.psil)=='table' and st.psil or {}) do
    if type(k)=='string' and type(v)=='table' then
      local x={}
      for a,b in pairs(v) do if type(a)=='string' and num(b) then x[a]=b end end
      if next(x)~=nil then ps[k]=x end
    end
  end
  if next(ps)~=nil then out.psil=ps end
  local pz={}  -- walkfix R2: {tid: first failed active probe in a row} (see py)
  for k,v in pairs(type(st.pas)=='table' and st.pas or {}) do if type(k)=='string' and num(v) then pz[k]=v end end
  if next(pz)~=nil then out.pas=pz end
  local ws={}  -- a13-130 judge: {tid: since the verdict waits} (see py)
  for k,v in pairs(type(st.wsite)=='table' and st.wsite or {}) do if type(k)=='string' and num(v) then ws[k]=v end end
  if next(ws)~=nil then
    out.wsite=ws
    local wg={}  -- trio 07.12 (see py)
    for k,v in pairs(type(st.wsgen)=='table' and st.wsgen or {}) do if ws[k]~=nil and (num(v) or type(v)=='string') then wg[k]=v end end
    if next(wg)~=nil then out.wsgen=wg end
  end
  local tv={}  -- a12-112 H1: {sid: {n, until}} a check's answer voided by a failed real attempt (see py)
  for k,v in pairs(type(st.tvoid)=='table' and st.tvoid or {}) do
    if type(k)=='string' and type(v)=='table' and #v==2 and num(v[1]) and num(v[2]) then tv[k]={v[1],v[2]} end
  end
  if next(tv)~=nil then out.tvoid=tv end
  local sp={}  -- a12-111 lanespare: {spare OpenVPN tid: {repairs, since}} (see py)
  for k,v in pairs(type(st.sprep)=='table' and st.sprep or {}) do
    if type(k)=='string' and type(v)=='table' and #v==2 and num(v[1]) and num(v[2]) then sp[k]={math.floor(v[1]),v[2]} end
  end
  if next(sp)~=nil then out.sprep=sp end
  local lm={}  -- a13-137 stage 5: {lane channel: its dead member walked behind the move} (see py)
  for k,v in pairs(type(st.lmove)=='table' and st.lmove or {}) do if type(k)=='string' and type(v)=='string' then lm[k]=v end end
  if next(lm)~=nil then out.lmove=lm end
  if num(st.dark) then out.dark=st.dark end  -- a12-112 outage: the dark clock of the LAN (see py)
  if num(st.dark_wd) then out.dark_wd=st.dark_wd end
  if num(st.wan_up) then out.wan_up=st.wan_up end  -- a12-102: when the WAN came up (see py)
  if num(st.wan_dn) then out.wan_dn=st.wan_dn end  -- a12-102: the first WAN-down verdict of this outage (see py)
  local ca={}  -- a12-102: {tid: {sid: t}} the cold WAN attempts that did not answer - only the walk order (see py)
  for k,v in pairs(type(st.cold_at)=='table' and st.cold_at or {}) do
    if type(k)=='string' and type(v)=='table' then
      local x={}
      for a,b in pairs(v) do if type(a)=='string' and num(b) then x[a]=b end end
      if next(x)~=nil then ca[k]=x end
    end
  end
  if next(ca)~=nil then out.cold_at=ca end
  local ea={}  -- a12-96 OG2-06: {tid: its last answer in its episode} (see py)
  for k,v in pairs(type(st.ep_ans)=='table' and st.ep_ans or {}) do if type(k)=='string' and num(v) then ea[k]=v end end
  if next(ea)~=nil then out.ep_ans=ea end
  local br=st.bridge  -- owner 25.11: the bridge (see py _st)
  if type(br)=='table' and type(br.from)=='string' and num(br.since) then
    out.bridge={from=br.from,since=br.since}
    if type(br.flap)=='string' then out.bridge.flap=br.flap end  -- a12-82 L2 (see py _st)
    if br.stable==true then out.bridge.stable=true end
    if num(br.up) then out.bridge.up=br.up end  -- a12-84 F83-05: the calm window of bridge_stable (see py _st)
    if br.online==true then out.bridge.online=true end  -- a13-137 stage 5: started by online_now (see py _st)
    if br.held==true then out.bridge.held=true end  -- a13-152: the walked member is the owner's choice (see py _st)
  end
  local bh={}  -- a12-82 L2: the bridge history [t, from, server|''] (see py _st)
  for _,x in ipairs(type(st.brh)=='table' and st.brh or {}) do
    if type(x)=='table' and #x==3 and num(x[1]) and type(x[2])=='string' and type(x[3])=='string' then bh[#bh+1]={x[1],x[2],x[3]} end
  end
  if #bh>0 then out.brh=bh end
  local ag={}  -- F79-1: {tid: sid} a FAILED server of the tunnel answered again (see py)
  for k,v in pairs(type(st.again)=='table' and st.again or {}) do if type(k)=='string' and type(v)=='string' then ag[k]=v end end
  if next(ag)~=nil then out.again=ag end
  local hd={}  -- a12-82: the held country's wait (see py _st / hold_track)
  for k,v in pairs(type(st.hold)=='table' and st.hold or {}) do
    if type(k)=='string' and type(v)=='table' and type(v.cc)=='string' then
      local r={cc=v.cc}
      for _,f in ipairs(M.HOLD_TIMES) do if num(v[f]) then r[f]=v[f] end end
      hd[k]=r
    end
  end
  if next(hd)~=nil then out.hold=hd end
  local un={}  -- a13-149: {spare tid: {server, unconfirmed since}} (see py)
  for k,v in pairs(type(st.unc)=='table' and st.unc or {}) do
    if type(k)=='string' and type(v)=='table' and #v==2 and type(v[1])=='string' and num(v[2]) then un[k]={v[1],v[2]} end
  end
  if next(un)~=nil then out.unc=un end
  if type(st.prov)=='table' then out.prov=st.prov end  -- a12-111 item 31: the provider level's own state, carried untouched (see py)
  return out
end

M.BRIDGE_CONFIRM=10  -- F79-2 (see py)
-- a12-82 (Fable -81 L3): the ONE decision of the bridge -> nil | 'plain' | 'start' (see py bridge_entry); untried = a function
function M.bridge_entry(s,cfg,now,carrier,primary,member,held,untried)
  if cfg.bridge~='on' or cfg.server_first=='off' then return nil end
  if carrier~=primary and not held then
    if member==primary then return 'plain' end
    return nil
  end
  if untried() then return 'start' end
  return nil
end
-- a13-152 (logic run 23.12): the lossy carrier is left BEHIND the bridge -> the member that carries meanwhile | nil (see py leave_by)
function M.leave_by(c,s,cfg,now,carrier,primary,others,held,signal,fine)
  if signal~='OWN-QUALITY-FAIL' or s.bridge~=nil then return nil end
  if s.last_switch~=nil and now-s.last_switch<cfg.hold and S.active('switch_hold',cfg) then return nil end
  if select(3,M.bridge_limits(s,cfg,now,carrier,'')) then return nil end
  for _,m in ipairs(others) do
    if s.pending[m]==nil and fine(m) and M.bridge_entry(s,cfg,now,carrier,primary,m,held,function() return true end)=='start' then return m end
  end
  return nil
end
-- Fable a1279 M4: the ov_stops rule behind a wait of the OpenVPN executor (see py)
M.OVPN_WAIT_RULE={[C('OWN-OVPN-LOGIN-PACE')]='ovpn_login_pace',[C('OWN-OVPN-AUTH-PAUSE')]='ovpn_auth_pause',
  [C('OWN-OVPN-AUTH-ACCOUNT')]='ovpn_auth_pause',
  [C('OWN-OVPN-LOGIN-GAP')]='ovpn_login_gap',[C('OWN-OVPN-UNCLEAN')]='ovpn_unclean_pause',
  [C('OWN-OVPN-GL-SESSION')]='ovpn_unclean_pause',  -- a12-97 C1 (see py)
  [C('OWN-OVPN-SESSION-GAP')]='ovpn_session_gap'}  -- a12-111 sessgap (owner 01.12, see py)
M.EXEC_WAIT={ovpn_login_gap=true,ovpn_unclean_pause=true,ovpn_session_gap=true}  -- a12-82 (see py); a12-111 sessgap
-- a12-111 probewalk: the walk asks the pre-auth probe for its next untried OpenVPN hosts; the walk end why=probe_dead (see py)
M.PROBE_REQ_MAX=8
function M.ov_probe_req(facts,tid)
  if type(facts)~='table' or facts.ovprobe_on~=true then return end
  local rq,ah=facts.ovprobe_req,facts.ovpn_ahead
  if type(rq)~='table' or type(ah)~='table' or type(ah[tid])~='table' then return end
  for _,h in ipairs(ah[tid]) do
    if #rq>=M.PROBE_REQ_MAX then return end
    if type(h)=='string' then
      local has=false
      for _,x in ipairs(rq) do if x==h then has=true;break end end
      if not has then table.insert(rq,h) end
    end
  end
end
function M.ov_end_why(facts,tid)
  local pd=type(facts)=='table' and type(facts.ovpn_pdead)=='table' and facts.ovpn_pdead or {}
  local ou=type(facts)=='table' and type(facts.ovpn_untried)=='table' and facts.ovpn_untried or {}
  if type(pd[tid])=='number' and pd[tid]>0 and ou[tid]==false then return 'probe_dead' end
  return 'tried'
end
M.RANK_FAIL_S=30.0  -- a12-73 (see py)
M.RANK_UNKNOWN_S=8.0
local function rank_note(s,sid,ok,secs)  -- a12-73: after every real attempt the speed table moves (see py _rank_note)
  if type(sid)~='string' or sid=='' then return end
  s.rank=s.rank or {}
  local r=s.rank[sid] or {0,0,M.RANK_UNKNOWN_S}
  local seen=r[1]+r[2]
  local x
  if ok and num(secs) and secs>=0 then x=secs
  elseif ok then x=(seen>0) and r[3] or M.RANK_UNKNOWN_S/2  -- Nano a73-rank X2 (see py)
  else x=M.RANK_FAIL_S end
  local v=seen==0 and x or (r[3]+x)/2
  s.rank[sid]={r[1]+(ok and 1 or 0),r[2]+(ok and 0 or 1),math.floor(v*100+0.5)/100}
end
M.LOSS_VOTE=0.02  -- a13-161 (see py)
function M.vote_of(s,x)
  local m,v=(s.loss or {})[x],(s.votes or {})[x] or 0
  return Council.vote_round(v-(m and M.LOSS_VOTE*m[1] or 0))
end
function M.rank_order(s,cands,bad)  -- a12-73: fast first, never measured in the middle, slow last; ties keep the list order (see py)
  -- a12-112 loss: + the fresh WAN loss s.loss (>= bad % below every lesser one, LOSS_S_PER_PCT s per lost %, ties by rtt), see py
  local rk=s.rank or {}
  local lo=s.loss or {}
  local votes=s.votes~=nil and next(s.votes)~=nil  -- a13-161 (see py)
  if not num(bad) then bad=M.CFG.loss_bad end
  local idx={}
  for i,x in ipairs(cands) do idx[x]=i end
  local key={}
  for _,x in ipairs(cands) do
    local r=rk[x]
    local sc=r and r[3] or M.RANK_UNKNOWN_S
    local m=lo[x]
    local vt=votes and -M.vote_of(s,x) or 0
    if not m then key[x]={0,vt,sc,L.RTT_NONE}
    else
      local b=m[1]>=bad and 1 or 0
      key[x]={b,vt,b==1 and sc or sc+L.LOSS_S_PER_PCT*m[1],m[2]>=0 and m[2] or L.RTT_NONE}
    end
  end
  local out={}
  for i,x in ipairs(cands) do out[i]=x end
  table.sort(out,function(a,b)
    local ka,kb=key[a],key[b]
    for j=1,4 do if ka[j]~=kb[j] then return ka[j]<kb[j] end end
    return idx[a]<idx[b]
  end)
  return out
end

-- a12-82: member m of channel c stands outside the country the channel holds - never a switch target nor a bridge (see py _held_out)
local function held_out(c,m) return contains(c.hold_out,m) end
M._held_out=function(c,m) return type(c)=='table' and held_out(c,m) or false end  -- trio R4: for ov_provctl (see py)
-- a12-89 (stand -88 lanes_ops83 o6): member m stands on a server the owner took away - never the target of an optional move (see py _gone)
local function gone_of(model,facts,m)
  if type(facts)=='table' and type(facts.gone)=='table' and contains(facts.gone,m) then return true end
  local t=type(model)=='table' and by_id(model.tunnels,m) or nil
  return t~=nil and Mo.must_leave(model,t)==true
end
-- a12-89 laneoff / a12-92 (Nano n90c9 X1): the devices of the answering non-carrying WireGuard lane members, never one the owner took away (see py)
function M.lane_ready(model,probes,gone)
  local out={}
  probes=type(probes)=='table' and probes or {}
  local chans=type(model)=='table' and model.channels or {}
  local pair={}
  for _,c in ipairs(chans) do if c.role=='pair' then for _,m in ipairs(c.members or {}) do pair[#pair+1]=m end end end
  for _,c in ipairs(chans) do
    if c.role=='lane' then
      for _,tid in ipairs(c.members or {}) do
        local t=by_id(model.tunnels or {},tid)
        if t~=nil and not contains(pair,tid) and tid~=c.active and ((type(probes[tid])=='table' and probes[tid].ok==true) or probes[tid]==true)
          and not gone_of(model,{gone=type(gone)=='table' and gone or {}},tid) and t.dev and not contains(out,t.dev) then
          out[#out+1]=t.dev
        end
      end
    end
  end
  return out
end
-- a12-111 rc4 reserve: the devices of the reserve's kept-up members ready by the pair members' criterion (OpenVPN: last check alive;
-- WireGuard: answered THIS tick); never one on a server the owner took away (see py)
function M.reserve_ready(model,probes,ovalive,gone)
  local out={}
  probes=type(probes)=='table' and probes or {}
  ovalive=type(ovalive)=='table' and ovalive or {}
  local chans=type(model)=='table' and model.channels or {}
  for _,c in ipairs(chans) do
    if c.role=='pair' then
      for _,tid in ipairs(Mo.reserve_up(c)) do
        if not gone_of(model,{gone=type(gone)=='table' and gone or {}},tid) then
          local dev=nil
          if ovalive[tid]~=nil then dev=ovalive[tid]
          else
            local t=by_id(model.tunnels or {},tid)
            if t~=nil and ((type(probes[tid])=='table' and probes[tid].ok==true) or probes[tid]==true) then dev=t.dev end
          end
          if type(dev)=='string' and dev~='' and not contains(out,dev) then out[#out+1]=dev end
        end
      end
    end
  end
  return out
end
-- a12-88 (stand -86 walk_ovpn_golden83): the account whose key / login a tunnel uses - 'wg:<identity>' | 'ovpn:<id>' | nil (see py)
function M.account_of(model,tid)
  if type(model)~='table' then return nil end
  local t=by_id(model.tunnels,tid)
  if t~=nil then  -- a12-89 (Fable F88-04): the key of the ACTIVE server; the tunnel's own identity only without it (see py)
    local sv=nil
    for _,x in ipairs(model.servers or {}) do if sv==nil and type(x)=='table' and x.id~=nil and x.id==t.active then sv=x end end
    local ident=(sv~=nil and sv.identity~=nil and sv.identity~='' and sv.identity~=false) and sv.identity or t.identity
    return 'wg:'..tostring(ident or '')
  end
  for _,e in ipairs(model.openvpn or {}) do if type(e)=='table' and e.id==tid then return 'ovpn:'..tid end end
  return nil
end
-- a12-88: the key/account check concerns only a tunnel of its own account; unknown = every tunnel (see py _check_scope)
local function check_scope(model,ck,tid)
  if ck==nil then return false end
  local a,b=M.account_of(model,ck.tunnel),M.account_of(model,tid)
  return a==nil or b==nil or a==b
end
-- a12-72e FIX: server sid failed on tunnel tid now (see py _mark_failed)
local function mark_failed(s,tid,sid,now)
  if type(tid)=='string' and type(sid)=='string' and sid~='' then
    s.failed_at=s.failed_at or {}
    s.failed_at[tid]=s.failed_at[tid] or {}
    s.failed_at[tid][sid]=now
  end
end
M.MUTE_KEEP=3600  -- a13-148 (see py)
M.RECOVER_EVERY=60  -- a13-148 (see py)
-- a13-148 (Codex 147 r1 #4): server sid gave NO handshake on tunnel tid now (see py _mark_mute)
local function mark_mute(s,tid,sid,now,key)  -- a13-152: key 'psil' = a failed bridge probe (see py)
  key=key or 'mute'
  if type(tid)=='string' and type(sid)=='string' and sid~='' then
    s[key]=s[key] or {}
    local all=s[key]
    all[tid]=all[tid] or {}
    all[tid][sid]=now
    for _,k in ipairs(keys(all)) do  -- Codex 148 r1 #4: every row is pruned (see py)
      local row=type(all[k])=='table' and all[k] or {}
      local old={}
      for x,t in pairs(row) do if not num(t) or now-t>M.MUTE_KEEP then old[#old+1]=x end end
      for _,x in ipairs(old) do row[x]=nil end
      if next(row)~=nil then all[k]=row else all[k]=nil end
    end
  end
end
local function answer_void(s,tid,sid,now)  -- a12-112 F3: taken on a check's answer, that real attempt failed, its block runs (see py)
  local tv=(s.tvoid or {})[sid]
  if tv~=nil and tv[2]>now then return true end  -- a12-112 H1: voided by a failed real attempt, block or not (see py)
  local tk=(s.ttake or {})[sid]
  local fa=((s.failed_at or {})[tid] or {})[sid]
  local b=s.blocked[sid]
  return num(tk) and num(fa) and fa>=tk and num(b) and b>now
end
M.TAKE_PROVEN=30  -- a13-145 (see py)
M.TVOID_WINDOW=60  -- a12-112 H1 (see py)
local function tvoid_note(s,sid,ok,now,cfg)  -- a12-112 H1: a failed real attempt taken on a check's answer voids the answers (see py)
  local tk=(s.ttake or {})[sid]
  local tv=s.tvoid or {}
  if ok then tv[sid]=nil
  elseif num(tk) and now-tk>=0 and now-tk<=M.TVOID_WINDOW then
    local prev=tv[sid]
    local n=prev~=nil and prev[1]+1 or 1
    tv[sid]={n,now+S.next_wait('test_void',n,cfg)}
  end
  s.tvoid=next(tv)~=nil and tv or nil
end
local function failed_recent(s,tid,now,cfg)
  local out={}
  for k,v in pairs((s.failed_at or {})[tid] or {}) do
    if num(v) and now-v>=0 and now-v<cfg.failed_memory then out[k]=v end
  end
  return out
end
-- a12-82 W1 (stand 26.11 walkstat80): the start of the current failure episode of tid (see py _episode) and the servers tried in it
local function episode(s,tid)
  local t0=(s.walk_ep or {})[tid]
  if num(t0) then return t0 end
  return nil
end
local function walk_tried(s,tid,now,cfg)
  local f=failed_recent(s,tid,now,cfg)
  local e=episode(s,tid)
  if e==nil then return f end
  local out={}
  for k,v in pairs(f) do if v>=e then out[k]=v end end
  return out
end
-- F79-1: the walk memory of a total outage is void once a server it calls failed answers BRIDGE_CONFIRM s without a break and it leaves
-- no untried server in the channel (see py _memory_refuted)
local function memory_refuted(model,s,tid,now,cfg)
  local t=by_id(model.tunnels,tid)
  local failed=failed_recent(s,tid,now,cfg)
  local x=s.stats[tid] or {}
  local ag=s.again or {}
  if t==nil or next(failed)==nil then
    ag[tid]=nil
  elseif num(x.ok_since) and now-x.ok_since>=M.BRIDGE_CONFIRM and (failed[t.active]~=nil or ag[tid]==t.active) then
    ag[tid]=nil
    local cands=Mo.ranked(model,tid,{now=now,blocked={},avoid_hosts={}})
    local all=#cands>0
    for _,c in ipairs(cands) do if failed[c]==nil then all=false end end
    if all then
      s.failed_at[tid]=nil
      if next(s.failed_at)==nil then s.failed_at=nil end
    end
  end
  if s.again~=nil and next(ag)==nil then s.again=nil end
end

-- wrong type or range -> the default (Nano F2-X2, see py/ov_ctl._cfg; stage A: dead_wait never below 11 s)
M.RET_KEY='return:'  -- -73 indep: the key prefix of the return budget in s.opt
local MIN1={fails_needed=true,window=true,walk_fresh=true,bridge_confirm=true,bridge_flap=true,bridge_budget=true,bridge_stable=true,budget_optional=true,budget_return=true,budget_lane=true,check_after=true,attempts_per_min=true,
  probation=true,account_sessions=true,warm_best=true,test_window=true,test_batch=true}
local LISTS={block_steps=true,account_backoff=true}
local function cfg_of(cfg)
  local out=dict(M.CFG)
  if type(cfg)=='table' then
    for k,d in pairs(M.CFG) do
      local v=cfg[k]
      if v~=nil then
        if LISTS[k] then
          local good=type(v)=='table' and #v>0
          for _,x in ipairs(type(v)=='table' and v or {}) do if not (num(x) and x>0) then good=false end end
          if good then out[k]=v end
        elseif k=='stops' then
          if type(v)=='table' then out[k]=S.conf(v) end
        elseif num(d) then
          local low=MIN1[k] and 1 or (k=='dead_wait' and M.CFG.dead_wait or 0)
          if num(v) and v>=low and (k~='jitter' or v<=50) then out[k]=v end
        elseif type(v)=='string' then out[k]=v end
      end
    end
  end
  return out
end

M._cfg_of=cfg_of  -- (M.warm_wait)

-- -> ok, rtt (integer ms) | nil, hs_age | nil, txnorx, gen | nil
local function probe_of(v)
  if type(v)=='table' then
    local rtt,hs=v.rtt,v.hs_age
    return v.ok==true,(num(rtt) and rtt>=0) and math.floor(rtt+0.5) or nil,(num(hs) and hs>=0) and hs or nil,
      v.txnorx==true,num(v.gen) and v.gen or nil
  end
  return v==true,nil,nil,false,nil
end

-- a12-107 (stand -106 again82 --bridge on): does the lost probe just written into `ring` keep the answer window ok_since? Only an
-- ISOLATED miss: steady_miss on, the previous probe answered, at most steady_miss misses in the ring, no «tx without rx» (see py)
function M.steady_keeps(ring,txnorx,cfg)
  local n=cfg.steady_miss
  if not num(n) or n<1 or not S.active('steady_miss',cfg) or txnorx then return false end
  if string.sub(ring,-2)=='00' then return false end
  local _,zeros=string.gsub(ring,'0','')
  return zeros<=math.floor(n)
end

function M.probe_timeout(st,tid)
  local x=st_of(st).stats[tid]
  if not x or x.rtt==nil then return 1 end
  return math.min(S.val('probe_timeout_max'),math.max(1,math.floor((3*math.floor(x.rtt)+200+999)/1000)))
end

function M.loss(st,tid)
  local x=st_of(st).stats[tid]
  if not x or x.ring=='' then return nil end
  local _,zeros=string.gsub(x.ring,'0','')
  return math.floor(zeros*100/#x.ring)
end

-- the background check: fresh window s 120..900, check period s 60..fresh-60 (see py _wcfg)
local function wcfg(cfg)
  local fresh=math.min(900,math.max(120,cfg.warm_fresh))
  return fresh,math.min(math.max(60,cfg.warm_every),fresh-60)
end
-- 'live' | 'dead' | nil (see py warm_state)
local function warm_state(s,sid,now,cfg)
  local w=s.warm or {}
  local fresh=wcfg(cfg)
  local ok,bad=(w.ok or {})[sid],(w.fail or {})[sid]
  local ok_f=num(ok) and now-ok>=0 and now-ok<fresh
  local bad_f=num(bad) and now-bad>=0 and now-bad<fresh
  if ok_f and (not bad_f or ok>=bad) then return 'live' end
  if bad_f then return 'dead' end
  return nil
end
local function fresh_live(s,now,cfg)
  local w=s.warm or {}
  local ids={}
  for k in pairs(w.ok or {}) do if warm_state(s,k,now,cfg)=='live' then ids[#ids+1]=k end end
  local vt={}  -- a13-161: by the votes of the methods first (see py)
  for _,k in ipairs(ids) do vt[k]=s.votes~=nil and next(s.votes)~=nil and M.vote_of(s,k) or 0 end
  table.sort(ids,function(a,b)
    if vt[a]~=vt[b] then return vt[a]>vt[b] end
    if w.ok[a]~=w.ok[b] then return w.ok[a]>w.ok[b] end
    return a<b
  end)
  return ids
end
-- blocked or cooling servers -> {sid: until}; a server the background check found dead within the window is skipped too
-- a12-82: the candidates in the order of the countries, the order inside a country kept (see py _by_country)
function M.by_country(model,cands,order)
  local by={}
  for _,x in ipairs(model.servers or {}) do by[x.id]=x.country end
  local rk,idx={},{}
  for i,x in ipairs(cands) do
    idx[x]=i
    rk[x]=#order+1
    for j,cc in ipairs(order) do if by[x]==cc then rk[x]=j;break end end
  end
  local out={}
  for i,x in ipairs(cands) do out[i]=x end
  table.sort(out,function(a,b) if rk[a]~=rk[b] then return rk[a]<rk[b] end;return idx[a]<idx[b] end)
  return out
end
-- a12-72e FIX (the owner's golden rule): the next server of tunnel tid -> sid|nil, fresh, untried (see py/ov_ctl.walk_pick)
function M.walk_avoid(model,tid)  -- the hosts the walk of `tid` never takes (see py walk_avoid)
  local out={}
  for _,t in ipairs(model.tunnels or {}) do
    if t.id~=tid then
      local sv=by_id(model.servers or {},t.active)
      if sv~=nil and sv.host and sv.host~='' then out[#out+1]=sv.host end
    end
  end
  return out
end
-- a12-110 golden3 (decision 7): a background «dead» verdict younger than walk_fresh = known dead, skipped by the walk (see py _warm_dead_fresh)
local function warm_dead_fresh(s,sid,now,cfg)
  if warm_state(s,sid,now,cfg)~='dead' or not S.active('warm_dead_skip',cfg) then return false end
  local t=((s.warm or {}).fail or {})[sid]
  return num(t) and now-t>=0 and now-t<cfg.walk_fresh
end
M._warm_dead_fresh=warm_dead_fresh
-- a12-110 (owner 30.11 ~16:30): TESTING is separate from CARRYING - while every member of a pair is dead and the WAN is up, the WireGuard
-- servers of its dead WireGuard members are tested in the background (ov_main test_step) -> {{tunnel,server},...} | nil (see py test_cands)
function M.test_cands(model,st,now,cfg,facts)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  local f=type(facts)=='table' and facts or {}
  if cfg.test~='on' or cfg.server_first=='off' or f.late==true or s.wan~='up' then return nil end
  local need=cfg.fails_needed
  local out,seen={},{}
  for _,c in ipairs(model.channels or {}) do
    local mem=c.members or {}
    local all=c.role=='pair' and #mem>0
    for _,m in ipairs(mem) do if (tonumber(s.fails[m]) or 0)<need then all=false end end
    if all then
      for _,tid in ipairs(mem) do
        local t=by_id(model.tunnels or {},tid)
        if t~=nil and (t.kind or 'wg')=='wg' and s.pending[tid]==nil then
          local avoid=M.walk_avoid(model,tid)
          local sv=by_id(model.servers or {},t.active)
          if sv~=nil and sv.host and sv.host~='' then avoid[#avoid+1]=sv.host end
          for _,sid in ipairs(Mo.ranked(model,tid,{now=now,blocked={},avoid_hosts=avoid})) do
            if not seen[sid] then
              seen[sid]=true
              out[#out+1]={tid,sid}
            end
          end
        end
      end
    end
  end
  if #out==0 then return nil end
  return out
end
function M.walk_pick(model,s,tid,now,cfg,skip,avoid,first,fresh_only,warm_first,late_hosts)  -- a12-98: warm_first; golden3: late_hosts (see py)
  local t=by_id(model.tunnels,tid)
  local listed=Mo.order_mode(model,'wg',cfg.server_order)=='list'  -- a12-81: the mode of the protocol, else the common setting
  local after=(t~=nil and listed) and t.active or nil
  local cands=Mo.ranked(model,tid,{now=now,blocked=skip,avoid_hosts=avoid,after=after})
  if not listed then cands=M.rank_order(s,cands,cfg.loss_bad) end  -- a12-73: «самые быстрые» = the learned speed table; a12-112: + the WAN loss
  if t~=nil and type(t.hold_order)=='table' then cands=M.by_country(model,cands,t.hold_order) end  -- a12-82: the countries in order
  local keep={}  -- a12-110 golden3 (decision 7): the known dead are no candidates (see py)
  for _,x in ipairs(cands) do if not warm_dead_fresh(s,x,now,cfg) then keep[#keep+1]=x end end
  cands=keep
  local failed=failed_recent(s,tid,now,cfg)
  -- a12-82 W1: in the golden walk of an episode «tried» = failed in THIS episode; earlier failures / blocks only order (see py)
  local ep=first==true and episode(s,tid)~=nil
  local tried=ep and walk_tried(s,tid,now,cfg) or failed
  -- a12-72e FIX Н7: a server only the background probe found silent goes after the other untried ones, never excluded (see py)
  local fresh,wdead,old={},{},{}
  local idx={}
  for i,x in ipairs(cands) do
    idx[x]=i
    if tried[x]==nil then
      if ep and (failed[x]~=nil or (num(s.blocked[x]) and s.blocked[x]>now)) then old[#old+1]=x
      elseif warm_state(s,x,now,cfg)=='dead' then wdead[#wdead+1]=x else fresh[#fresh+1]=x end
    end
  end
  for _,x in ipairs(wdead) do fresh[#fresh+1]=x end
  local function old_t(x)
    if failed[x]~=nil then return failed[x] end
    if s.strikes[x]~=nil then return s.strikes[x][2] end
    return 0
  end
  table.sort(old,function(a,b) local ta,tb=old_t(a),old_t(b);if ta~=tb then return ta<tb end;return idx[a]<idx[b] end)
  for _,x in ipairs(old) do fresh[#fresh+1]=x end
  local ca=s.cold_at and s.cold_at[tid] or nil
  if ca~=nil then  -- a12-102: a server whose cold WAN attempt did not answer goes after the others (see py)
    local fi={}
    for i,x in ipairs(fresh) do fi[x]=i end
    table.sort(fresh,function(a,b) local ta,tb=ca[a] or 0,ca[b] or 0;if ta~=tb then return ta<tb end;return fi[a]<fi[b] end)
  end
  local far=fresh
  if type(late_hosts)=='table' and #late_hosts>0 then  -- a12-110 golden3 (decision 10, A-6): the OpenVPN member's host last (see py)
    local hosts={}
    for _,x in ipairs(model.servers or {}) do hosts[x.id]=x.host end
    local near={}
    far={}
    for _,x in ipairs(fresh) do if contains(late_hosts,hosts[x]) then near[#near+1]=x else far[#far+1]=x end end
    fresh={}
    for _,x in ipairs(far) do fresh[#fresh+1]=x end
    for _,x in ipairs(near) do fresh[#fresh+1]=x end
  end
  local pin=Mo.pin_of(model,'wg')  -- a12-81: the owner's pinned server goes first while it is untried and not known silent
  if pin~=nil and contains(fresh,pin) and not contains(wdead,pin) then
    return pin,first==true and cfg.warm=='on' and warm_state(s,pin,now,cfg)=='live',#fresh-1
  end
  if (first or warm_first) and cfg.warm=='on' and not listed then
    for _,sid in ipairs(fresh_live(s,now,cfg)) do
      if contains(far,sid) and not contains(old,sid) then return sid,true,#fresh-1 end  -- a12-82 W1; golden3 decision 10 (see py)
    end
  end
  if #fresh>0 then return fresh[1],false,#fresh-1 end
  if fresh_only then return nil,false,0 end  -- another member answers: no second round (see py walk_pick)
  local best,bi=nil,nil
  for i,x in ipairs(cands) do
    if best==nil or tried[x]<tried[best] or (tried[x]==tried[best] and i<bi) then best,bi=x,i end
  end
  return best,false,0
end

local function skip_of(s,now,cfg)
  local out=dict(s.blocked)
  for k,v in pairs(s.cool) do
    if num(v) and v>now and not (num(out[k]) and out[k]>=v) then out[k]=v end
  end
  if cfg~=nil then
    local fresh=wcfg(cfg)
    for k,v in pairs((s.warm or {}).fail or {}) do
      if warm_state(s,k,now,cfg)=='dead' and not (num(out[k]) and out[k]>=v+fresh) then out[k]=v+fresh end
    end
  end
  return out
end
function M.walk_skip(s,tid,now,first)  -- blocks + cooling; a12-82 W1: an episode skips only its own blocks (see py walk_skip)
  local e=nil
  if first then e=episode(s,tid) end
  if e==nil then return skip_of(s,now) end
  local skip={}
  for k,v in pairs(s.blocked) do if s.strikes[k]~=nil and s.strikes[k][2]>=e then skip[k]=v end end
  for k,v in pairs(s.cool) do if num(v) and v>now and not (num(skip[k]) and skip[k]>=v) then skip[k]=v end end
  return skip
end
local function retry_of(s,now,cfg)
  local r
  for _,u in pairs(skip_of(s,now,cfg)) do if num(u) and u>now and (r==nil or u<r) then r=u end end
  return r
end
-- a12-73: the short skip / the block / the suspect pause are the rules cool / block_steps / account_pause of ov_stops (see py)
local function cool(s,sid,now,cfg)
  if S.active('cool',cfg) then s.cool[sid]=now+cfg.cool end
end
local function backoff(cfg,n,now)
  local base=S.next_wait('account_pause',math.floor(n)+1,cfg,cfg.account_backoff)
  return now+math.floor(base*(100+H.jitter('account',n,now,cfg.jitter))/100)
end

-- stage A account guards (see py/ov_ctl.gate) -> a | nil, held | nil; a12-72e Ф6: walk=true (the first walk of the pair carrier)
-- is never held by the suspect pause or the storm guard, walk='lane' (a dead lane) never by the suspect pause (see py)
-- a12-73: ONE decision ov_stops.may_try - an attempt on an UNTRIED server (walk true | 'lane') is never held by a guard (see py gate)
function M.gate(s,a,now,cfg,facts,walk,later,model,tid)
  if a==nil then return nil,nil end
  local ck=s.check
  if ck~=nil and model~=nil and not check_scope(model,ck,tid~=nil and tid or a.tunnel) then ck=nil end  -- a12-88: another account's check (see py)
  local n,oldest=0,nil
  for _,t in ipairs(s.att) do
    if now-t<60 then n=n+1;if oldest==nil or t<oldest then oldest=t end end
  end
  local f=type(facts)=='table' and facts or {}
  local ctx={untried=(walk~=nil and walk~=false),now=now,ev=s.ev,
    suspect_until=(ck~=nil and ck.suspect and num(ck.next)) and ck.next or nil,
    storm_until=n>=cfg.attempts_per_min and oldest+60 or nil,
    session_over=a['do']=='server' and num(f.sessions) and f.sessions+1>cfg.account_sessions-cfg.sessions_others,
    extra={tunnel=a.tunnel,server=a.server}}
  local ok,rid,wait=S.may_try(ctx,cfg)
  if not ok then return nil,{code=C(S.rule(rid).code),retry_at=wait,rule=rid} end
  if later and not walk then  -- a12-73: a later round - at most one attempt per round_pause s (see py gate)
    local last
    for _,t in ipairs(s.att) do if num(t) and t<=now and (last==nil or t>last) then last=t end end
    local untl=last and last+cfg.round_pause or nil
    if untl~=nil and now<untl and not (S.decide('round_pause',{wait=untl,ev=s.ev},cfg)) then
      return nil,{code=C('OWN-ALL-DEAD'),retry_at=untl,rule='round_pause'}
    end
  end
  return a,nil
end

-- the action record of a pending action judged later; 'rotate' = the host rotation of an OpenVPN tunnel (see py)
local function async_action(do_,tid,sid,oks,chk)
  local a={['do']=do_=='rotate' and 'restart' or do_,tunnel=tid,server=sid,oks=oks,check=chk,async=true}
  if do_=='rotate' then a.rotate=true end
  return a
end

-- a12-102 (stand -101 c3): the cold WAN window (see py/ov_ctl.cold / _cold_at / _wg / _forget_down)
M.COLD_KEEP=120
function M.cold(st,now,cfg)
  local c=cfg_of(cfg)
  local t=type(st)=='table' and st.wan_up or nil
  return c.wan_cold>0 and num(t) and now-t>=0 and now-t<c.wan_cold
end
local function cold_at(s,t0,cfg)
  return cfg.wan_cold>0 and num(s.wan_up) and num(t0) and t0<s.wan_up+cfg.wan_cold
end
-- a12-103 (Nano cold102): an attempt begun inside the cold window still waits for its verdict (see py/ov_ctl._cold_pending)
local function cold_pending(s,cfg)
  for _,p in pairs(type(s.pending)=='table' and s.pending or {}) do
    if type(p)=='table' and cold_at(s,p[3],cfg) then return true end
  end
  return false
end
local function is_wg(model,tid)
  local m=type(model)=='table' and model or {}
  if by_id(m.tunnels,tid)==nil then return false end
  for _,e in ipairs(m.openvpn or {}) do if type(e)=='table' and e.id==tid then return false end end
  return true
end
local function forget_down(s,since)
  if not num(since) then return {} end
  local out,seen={},{}
  local function add(sid) if not seen[sid] then seen[sid]=true;out[#out+1]=sid end end
  for _,sid in ipairs(keys(s.strikes)) do
    if s.strikes[sid][2]>=since then s.strikes[sid]=nil;s.blocked[sid]=nil;s.prob[sid]=nil;add(sid) end
  end
  for _,sid in ipairs(keys(s.silent)) do
    if s.silent[sid][2]>=since then s.silent[sid]=nil;add(sid) end
  end
  if s.failed_at~=nil then
    for _,tid in ipairs(keys(s.failed_at)) do
      local fa=s.failed_at[tid]
      for _,sid in ipairs(keys(fa)) do if fa[sid]>=since then fa[sid]=nil;add(sid) end end
      if next(fa)==nil then s.failed_at[tid]=nil end
    end
    if next(s.failed_at)==nil then s.failed_at=nil end
  end
  s.cool={}
  s.run={}
  table.sort(out)
  return out
end

-- a12-111 probeguard (owner 01.12; design ovprobe DESIGN §2.3, §2.4, §3): the OpenVPN pre-auth probe in decide
-- (facts ovprobe / ovprobe_on / ovprobe_cal / ovprobe_req / ovpn_try - see py). A probe answer is NO attempt: only a real login is one.
M.OVP_BIG=2147483647
function M.ovp_on(facts)
  return type(facts)=='table' and facts.ovprobe_on==true and type(facts.ovprobe)=='table'
end
function M.ovp_cal(facts,tid)  -- 'ok' | 'bad' | nil (not calibrated, see py)
  local c=type(facts)=='table' and type(facts.ovprobe_cal)=='table' and facts.ovprobe_cal or {}
  if c[tid]=='ok' or c[tid]=='bad' then return c[tid] end
  return nil
end
function M.ovp_hosts(facts,tid)  -- {host={ok,failed}} of the executor (facts ovpn_try, see py)
  local tr=type(facts)=='table' and type(facts.ovpn_try)=='table' and facts.ovpn_try or {}
  return type(tr[tid])=='table' and tr[tid] or {}
end
local function ovp_sorted(t)
  local ks={}
  for k in pairs(t) do if type(k)=='string' then ks[#ks+1]=k end end
  table.sort(ks)
  return ks
end
local function ovp_in(list,x)
  for _,v in ipairs(list or {}) do if v==x then return true end end
  return false
end
function M.ovp_live(facts,tid,now,since,window,avoid)  -- the probed live host the executor may log in to now (see py) -> host, rec | nil
  if not M.ovp_on(facts) or M.ovp_cal(facts,tid)=='bad' then return nil,nil end
  local pr=facts.ovprobe
  local tr=M.ovp_hosts(facts,tid)
  local best=nil
  for _,h in ipairs(ovp_sorted(tr)) do
    local x,r=tr[h],pr[h]
    if type(x)=='table' and x.ok==true and not ovp_in(avoid,h) and type(r)=='table' and r.alive==true then
      local at=r.at
      if num(at) and at<=now and now-at<window and not (num(since) and at<since) then
        local fa=x.failed
        if not (num(fa) and fa~=0 and fa>=at) then  -- a real login failed there after the answer (see py)
          local rtt=num(r.rtt_ms) and r.rtt_ms or M.OVP_BIG
          if best==nil or rtt<best[1] then best={rtt,h,r} end
        end
      end
    end
  end
  if best==nil then return nil,nil end
  return best[2],best[3]
end
function M.ovp_req(facts,tid,now,every,avoid)  -- the all-dead probe round: append the hosts to facts.ovprobe_req in place (see py)
  local q=type(facts)=='table' and facts.ovprobe_req or nil
  if not M.ovp_on(facts) or type(q)~='table' or M.ovp_cal(facts,tid)=='bad' then return {} end
  local out={}
  for _,h in ipairs(ovp_sorted(M.ovp_hosts(facts,tid))) do
    local r=facts.ovprobe[h]
    local at=type(r)=='table' and r.at or nil
    if not ovp_in(avoid,h) and not ovp_in(q,h) and not (num(at) and now-at>=0 and now-at<every) then
      q[#q+1]=h
      out[#out+1]=h
    end
  end
  return out
end
function M.ovp_action(model,tid,host,rec,why)  -- a real login of OpenVPN member tid on the probed host (see py)
  local sid=nil
  for _,e in ipairs(model.openvpn or {}) do
    if type(e)=='table' and e.id==tid then
      for _,x in ipairs(e.servers or {}) do
        if type(x)=='table' and x.host==host and type(x.id)=='string' then sid=x.id;break end
      end
    end
  end
  local a={['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=tid,
    probe={host=host,port=rec.port,proto=rec.proto,server=sid,rtt_ms=rec.rtt_ms,at=rec.at}}
  a[why]=true
  return a
end

local function decide_core(model,st,probes,now,cfg,wan,facts)  -- the pair's decision (see py _decide)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  facts=type(facts)=='table' and facts or {}
  s.nopen=facts.no_penalty==true
  probes=type(probes)=='table' and probes or {}
  local c
  for _,x in ipairs(model.channels or {}) do if x.role=='pair' then c=x;break end end
  local act={['do']='none',code=C('OWN-PLAN-NOOP'),all_dead=false}
  if c then act.channel=c.id end
  if facts.late==true and not (S.decide('late_tick',{ev=s.ev},cfg)) then  -- stage A (№2): stale counters - reset, no verdict
    s.fails={}
    s.dead_since=nil  -- a12-97 (Nano X5): the all-dead clock starts anew too (see py)
    for _,p in pairs(s.pending) do p[3]=now;p[4]=0 end
    s.held=nil
    s.pas=nil  -- walkfix R2 (see py)
    act.code=C('OWN-TICK-LATE')
    return act,s
  end
  local tids={}
  for tid in pairs(probes) do tids[#tids+1]=tid end
  table.sort(tids)
  local parsed={}
  local forced={}  -- a12-110: {tid: code key} of a failure signal of the daemon (see py)
  local pasv,capped={},{}  -- walkfix R2: alive by the passive liveness only / its cap ran out (see py)
  for _,tid in ipairs(tids) do
    local ok,rtt,hs,txnorx,gen=probe_of(probes[tid])
    if cfg.passive_max>0 and wan~=false then  -- walkfix R2: the passive liveness is capped (see py)
      local pv=type(probes[tid])=='table' and probes[tid].passive==true
      s.pas=s.pas or {}
      local pz=s.pas
      if ok and not pv then pz[tid]=nil
      elseif ok or num(pz[tid]) then  -- (Nano R2 F2) from the first passive tick (see py)
        if not (num(pz[tid]) and pz[tid]<=now) then pz[tid]=now end
        if ok then
          local pq=type(probes[tid])=='table' and probes[tid] or {}
          if pq.nocap or type(pq.ready)=='number' then pz[tid]=nil  -- a13-130 judge: alive by its traffic; a13-137 R2-3: a fresh site «yes» (see py)
          elseif now-pz[tid]>=cfg.passive_max and not (pq.wait_sites and M._judge_wait(s,tid,now,M._judge_ident(model,tid))) then
            ok=false;capped[tid]=math.floor(now-pz[tid])
          else pasv[tid]=math.floor(now-pz[tid]) end
        end
      end
    end
    if wan~=false and M._spare_unconfirmed(model,s,probes,c,tid,now,cfg.fails_needed,facts.ovpn_host) then ok=false end  -- a13-149 (see py)
    local fk=type(probes[tid])=='table' and probes[tid].force or nil
    if fk~=nil and M.FORCE_KEYS[fk] and ok then forced[tid]=fk end  -- a12-110 golden3 H-2: a signal on a WORKING tunnel (see py)
    parsed[tid]={ok=ok,rtt=rtt,hs=hs,txnorx=txnorx,gen=gen}
    local x=s.stats[tid] or {ring='',rtt=nil,ok_since=nil}
    x.ring=string.sub(x.ring..(ok and '1' or '0'),-math.floor(cfg.window))
    if ok and rtt~=nil then
      if x.rtt==nil then x.rtt=rtt else x.rtt=math.floor((7*math.floor(x.rtt)+3*rtt+5)/10) end
    end
    if ok and type(probes[tid])=='table' and probes[tid].held then x.ok_since=nil  -- trio R11: no window without a session (see py)
    elseif ok then x.ok_since=x.ok_since or now
    elseif not M.steady_keeps(x.ring,txnorx,cfg) then x.ok_since=nil end  -- a12-107: an isolated miss keeps the answer window
    s.stats[tid]=x
    local wt=by_id(model.tunnels or {},tid)
    if wt~=nil and (wt.kind or 'wg')=='wg' and type(wt.active)=='string' then  -- a13-153: the owner changed the server (see py)
      if ok and wan~=false and s.pending[tid]==nil and s.good[tid]~=nil and s.good[tid]~=wt.active and M._fresh_yes(probes[tid]) then s.good[tid]=wt.active end
    end
  end
  if s.pas~=nil and next(s.pas)==nil then s.pas=nil end
  if wan==false or (s.unc~=nil and next(s.unc)==nil) then s.unc=nil end
  local resolved={}
  if wan==false then
    s.pas=nil  -- walkfix R2 (see py)
    s.wsite=nil;s.wsgen=nil  -- all-variants: the wait for the sites starts anew after the WAN (see py)
    for _,tid in ipairs(tids) do if parsed[tid].ok then s.fails[tid]=0 end end
    for _,tid in ipairs(keys(s.pending)) do  -- Ф3: an asynchronous action during a WAN outage is judged by nobody
      resolved[#resolved+1]={tunnel=tid,['do']=s.pending[tid][1],server=s.pending[tid][2]}
    end
    s.pending={}
    s.held=nil
    if #resolved>0 then act.resolved=resolved end
    if num(s.dark) and not num(s.dark_wd) then s.dark_wd=now end  -- a12-112 outage: the WAN-down time never counts (see py)
    if cfg.wan_cold>0 and s.wan~='down' then s.wan_dn=now end  -- a12-102: the first WAN-down verdict of this outage (see py)
    s.wan='down'
    act.code=C('OWN-WAN-DOWN')
    act.rule='wan_down_no_verdict'  -- a12-73: the stop rule (ov_stops, see py)
    act.wan=false
    return act,s
  end
  local wan_back=s.wan=='down'
  if wan_back then s.wan='up';s.fails={};s.dead_since=nil end  -- a12-97 (Nano X5): the GL hand-over clock starts anew (see py)
  if wan_back and cfg.wan_cold>0 then  -- a12-102: the cold WAN window starts; the marks made while the WAN was down go (see py)
    s.wan_up=now
    local cleared=forget_down(s,s.wan_dn)
    s.ev[#s.ev+1]={code=C('OWN-WAN-COLD'),seconds=cfg.wan_cold,cleared=cleared}
  elseif num(s.wan_up) and not (now-s.wan_up>=0 and now-s.wan_up<cfg.wan_cold+M.COLD_KEEP) and not (now>=s.wan_up and cold_pending(s,cfg)) then  -- a12-103 (Nano cold102, see py)
    s.wan_up=nil
    s.cold_at=nil
  end
  s.wan_dn=nil
  if num(s.dark_wd) then  -- a12-112 outage: the WAN is up again - the dark clock goes on where it stopped (see py)
    if num(s.dark) then s.dark=s.dark+math.max(0,now-s.dark_wd) end
    s.dark_wd=nil
  end
  local cold_now=M.cold(s,now,cfg)
  -- Ф3 (lesson A-5) + stage A (№18 generations, №16 probation): see py/ov_ctl.decide
  local done_now={}
  for _,tid in ipairs(keys(s.pending)) do
    local p=s.pending[tid]
    local pr=parsed[tid]
    if pr~=nil and pr.gen~=nil and pr.gen<p[5] then pr=nil end
    local need_ok=(p[1]=='server' and s.strikes[p[2]]~=nil) and cfg.probation or 1
    local oks=p[4]
    if pr~=nil then if pr.ok then oks=oks+1 else oks=0 end end
    local cold_try=(p[1]=='server' or p[1]=='restart') and cold_at(s,p[3],cfg) and is_wg(model,tid)  -- a12-102 (see py)
    local wait=cold_try and math.max(cfg.pending_wait,cfg.wan_cold_wait) or cfg.pending_wait
    local ok
    if oks>=need_ok then ok=true
    elseif oks==0 and now-p[3]>=wait then
      -- trio R6/R7: one bounded deferral per attempt, pending_wait + WAIT_MAX from its start (see py). a13-150 F15: asked only here, as in py -
      -- asked every tick it started the wait with the attempt and the attempt was judged 10 s early
      if not (type(probes[tid])=='table' and probes[tid].wait_sites and M._judge_wait(s,tid,now,M._judge_ident(model,tid))
        and now-p[3]<cfg.pending_wait+J.WAIT_MAX) then ok=false end
    end
    if ok==nil then
      p[4]=oks
    else
      s.pending[tid]=nil
      if s.held then s.held[tid]=nil end
      done_now[#done_now+1]=tid
      local aa=async_action(p[1],tid,p[2],oks,p[6])
      if cold_try then aa.cold=true end
      if not ok and pr~=nil and num(pr.hs) and pr.hs<M.HS_FRESH then aa.hs_fresh=true end  -- a13-148 (Codex 148 r1 #3, see py)
      s=M.after(s,aa,ok,now,cfg,model)  -- timeout = dead
      resolved[#resolved+1]={tunnel=tid,['do']=p[1],server=p[2],ok=ok}
    end
  end
  if #resolved>0 then act.resolved=resolved end
  local need=cfg.fails_needed
  local jlo=M._judge_hold(need)  -- trio 07.12 (see py)
  local dead_now={}
  for _,k in ipairs((function() local r={} for k in pairs(type(s.wsite)=='table' and s.wsite or {}) do if probes[k]==nil then r[#r+1]=k end end return r end)()) do
    s.wsite[k]=nil
    if type(s.wsgen)=='table' then s.wsgen[k]=nil end
  end
  for _,tid in ipairs(tids) do
    local before=tonumber(s.fails[tid]) or 0
    if parsed[tid].ok then s.fails[tid]=0 else s.fails[tid]=before+1 end
    if parsed[tid].txnorx and not parsed[tid].ok then s.fails[tid]=math.max(s.fails[tid],need) end  -- stage A (R1)
    local pq=type(probes[tid])=='table' and probes[tid] or {}
    if parsed[tid].ok and not (pq.passive and not pq.nocap) then  -- trio 07.12: a held passive «ok» does not end the wait (see py)
      if type(s.wsite)=='table' then s.wsite[tid]=nil end
      if type(s.wsgen)=='table' then s.wsgen[tid]=nil end
    elseif not parsed[tid].ok and before<jlo and s.fails[tid]>=jlo and pq.wait_sites and M._judge_wait(s,tid,now,M._judge_ident(model,tid)) then
      s.fails[tid]=jlo-1  -- a13-130 judge: the verdict waits for the sites (see py)
      before=jlo-1
    end
    if before<need and s.fails[tid]>=need then
      local dt=by_id(model.tunnels,tid)
      if dt~=nil and not (cold_now and is_wg(model,tid)) then
        mark_failed(s,tid,dt.active,now)  -- a12-72e FIX; a12-102: never cold (see py)
        local h0=parsed[tid].hs
        if h0==nil or h0>=M.HS_FRESH then mark_mute(s,tid,dt.active,now) end  -- a13-148 (Codex 148 r2 #3, see py)
      end
      local hs=parsed[tid].hs
      local code
      if parsed[tid].txnorx then code=C('OWN-TX-NO-RX')
      elseif hs~=nil and hs<M.HS_FRESH then code=C('OWN-HANDSHAKE-NO-TRAFFIC')
      else code=C('OWN-PROBE-FAIL') end
      dead_now[#dead_now+1]={tunnel=tid,code=code,passive_s=capped[tid]}  -- walkfix R2: + passive_s (see py)
    end
  end
  if #dead_now>0 then act.dead_now=dead_now end
  for _,tid in ipairs(tids) do
    if parsed[tid].ok and s.pending[tid]==nil then memory_refuted(model,s,tid,now,cfg) end
  end
  do  -- a12-91 (stand -90 lanes83 c9): a suspect check whose own tunnel answers again is over (see py)
    local ck=s.check
    if ck~=nil and ck.suspect and s.pending[ck.tunnel]==nil and parsed[ck.tunnel]~=nil and parsed[ck.tunnel].ok then
      local x=s.stats[ck.tunnel] or {}
      if num(x.ok_since) and now-x.ok_since>=M.BRIDGE_CONFIRM then
        s.ev[#s.ev+1]={code=C('OWN-ACCOUNT-OK'),tunnel=ck.tunnel}
        s.check=nil
      end
    end
  end
  if s.walk_ep~=nil then  -- a12-82 W1: a tunnel up walk_fresh s without a break - its failure episode is over (see py)
    for _,tid in ipairs(keys(s.walk_ep)) do
      local x=s.stats[tid] or {}
      if num(x.ok_since) and now-x.ok_since>=cfg.walk_fresh and (tonumber(s.fails[tid]) or 0)==0 then s.walk_ep[tid]=nil end
    end
    if next(s.walk_ep)==nil then s.walk_ep=nil end
  end
  if s.ttake~=nil then  -- a13-145: a take on a check's answer proven by real carrying is dropped (see py)
    for _,t in ipairs(model.tunnels or {}) do
      local tid,sid=t.id,t.active
      local x=s.stats[tid] or {}
      local tk=type(sid)=='string' and s.ttake[sid] or nil
      if num(tk) and s.pending[tid]==nil and (tonumber(s.fails[tid]) or 0)==0 and parsed[tid]~=nil and parsed[tid].ok
        and num(x.ok_since) and x.ok_since>=tk and now-x.ok_since>=M.TAKE_PROVEN and M._fresh_answer(probes,tid)
        and type(probes[tid])=='table' and num(probes[tid].ready) then s.ttake[sid]=nil end  -- Codex 145 M1 (see py)
    end
    if next(s.ttake)==nil then s.ttake=nil end
  end
  if s.ovdone~=nil then  -- a12-110 seed590: the walk-end latch of a member WITHOUT an episode ends when it answers (see py)
    for _,tid in ipairs(tids) do
      if parsed[tid].ok and s.pending[tid]==nil and s.ovdone[tid]~=nil and (s.walk_ep or {})[tid]==nil then s.ovdone[tid]=nil end
    end
    if next(s.ovdone)==nil then s.ovdone=nil end
  end
  do  -- a12-96 (Fable OG2-06): the cap counts from the carrier's last answer inside its open episode (see py)
    local cp=type(facts)=='table' and type(facts.ovpn_cap)=='table' and facts.ovpn_cap or {}
    for _,tid in ipairs(keys(s.walk_ep or {})) do
      if cp[tid]~=nil and parsed[tid]~=nil and parsed[tid].ok then s.ep_ans=s.ep_ans or {};s.ep_ans[tid]=now end
    end
    if s.ep_ans~=nil then
      local ea={}
      for k,v in pairs(s.ep_ans) do if (s.walk_ep or {})[k]~=nil then ea[k]=v end end
      s.ep_ans=next(ea)~=nil and ea or nil
    end
  end
  -- stage A (№16): probation of the active server
  for _,tid in ipairs(tids) do
    local t=by_id(model.tunnels,tid)
    local sid=t and t.active or nil
    if sid~=nil and not contains(done_now,tid) and not s.pending[tid] and s.prob[sid]~=nil then
      if parsed[tid].ok then
        s.prob[sid]=s.prob[sid]-1
        if s.prob[sid]<=0 then
          s.prob[sid]=nil;s.strikes[sid]=nil
          s.ev[#s.ev+1]={code=C('OWN-SERVER-TRUSTED'),server=sid}
        end
      else s.prob[sid]=cfg.probation end
    end
  end
  if wan_back then act.code=C('OWN-WAN-BACK') end
  if c==nil then return act,s end
  -- a12-112 outage (owner 30.11 ~18:55): the dark clock of the pair's LAN, kept only while the guard is on (see py)
  local guard_on=cfg.bridge=='on' and cfg.server_first~='off' and cfg.outage_max>0 and S.active('outage_max',cfg)
  if not guard_on then s.dark=nil;s.dark_wd=nil
  elseif parsed[c.active]~=nil then
    if parsed[c.active].ok and pasv[c.active]==nil then s.dark=nil  -- walkfix R2: never stopped by the passive liveness (see py)
    elseif not num(s.dark) then s.dark=now-(pasv[c.active] or 0) end
  end
  local held=nil
  local later=false  -- a12-73: true once no member answers (see py decide)
  local hold_n=0  -- a12-72e Ф6: how many times a guard held a repair in this decide (see py)
  local picked=nil  -- a12-72e merge: {server|nil, untried} of repair's last pick on the walk (see py)
  local function dead(tid) return (tonumber(s.fails[tid]) or 0)>=need end
  local function pick(tid,first,fresh_only)
    local avoid=M.walk_avoid(model,tid)  -- Nano F3 p2-X1: every OTHER tunnel's host (pair member or lane)
    local ck=s.check
    if ck~=nil and not ck.suspect and not ck.tried and ck.tunnel==tid and s.good[tid] then  -- stage A (№5)
      local sel=Mo.select_server(model,tid,{now=now,blocked={},avoid_hosts=avoid,target=s.good[tid]})
      if sel.code==C('OWN-SERVER-CHANGE') then return sel.to,true,false,nil end
    end
    -- owner 23.11: fresh live (background check) first, applied without a probe; a12-72e FIX: the just failed ones last
    -- a12-72e FIX Н7: blocks and cooling only - a background «dead» is ordered by walk_pick, not skipped
    -- a12-72e merge: failed_at is the ONE walk memory (Ф6's walk.tried is gone, see py)
    local skip=M.walk_skip(s,tid,now,first)  -- a12-82 W1 (see py walk_skip)
    local late={}  -- a12-110 golden3 (decision 10, A-6): the hosts the pair's OpenVPN members stand on now (see py ovpn_hosts)
    local ovhost=type(facts)=='table' and type(facts.ovpn_host)=='table' and facts.ovpn_host or {}
    for _,m in ipairs(c.members or {}) do if m~=tid and type(ovhost[m])=='string' then late[#late+1]=ovhost[m] end end
    local to,fresh,untried=M.walk_pick(model,s,tid,now,cfg,skip,avoid,first,fresh_only,false,late)
    return to,false,fresh,untried
  end
  local ovnext=type(facts)=='table' and type(facts.ovpn_next)=='table' and facts.ovpn_next or nil
  local ovwait=type(facts)=='table' and type(facts.ovpn_wait)=='table' and facts.ovpn_wait or {}
  local function ovpn_wait(tid)  -- Fable a1279 M4: the executor's untried hosts only wait for their time (see py)
    local w=ovwait[tid]
    if ovnext[tid]==true or type(w)~='table' or #w~=2 or type(w[1])~='string' or not num(w[2]) or w[2]<=now then return nil end
    return {code=w[1],retry_at=w[2],rule=M.OVPN_WAIT_RULE[w[1]]}
  end
  local function ovpn_known(tid)
    if ovnext==nil or ovnext[tid]==nil then return false end
    for _,e in ipairs(model.openvpn or {}) do
      if type(e)=='table' and e.id==tid and e.kind=='ovpn' then return true end
    end
    return false
  end
  local ovfresh=type(facts)=='table' and type(facts.ovpn_fresh)=='table' and facts.ovpn_fresh or {}
  -- a12-110: {tid=false} = no host of the member's episode is untried (ov_main ovpn_untried); the continuous test's walk end (see py)
  local ovun=type(facts)=='table' and type(facts.ovpn_untried)=='table' and facts.ovpn_untried or {}
  local testing=false  -- a12-110: the continuous test of the all-dead state (set below; read by ov_walk_over)
  local function ovp_quiet(tid)  -- a12-111 probeguard: all dead, the OpenVPN episode walked, the probe calibrated: no blind round (see py)
    -- Nano -111 R1 (golden rule): server_first 'off' = the old paced later rounds (the probe rounds run only with it on; see py)
    if not (later and cfg.server_first~='off' and M.ovp_on(facts) and M.ovp_cal(facts,tid)=='ok' and ovun[tid]==false) then return false end
    for _,m in ipairs(c.members) do if not dead(m) then return false end end
    return true
  end
  local function ovp_avoid(tid)  -- a12-111 probeguard: other tunnels' hosts + the hosts other OpenVPN members stand on (see py)
    local out=M.walk_avoid(model,tid)
    local oh=type(facts)=='table' and type(facts.ovpn_host)=='table' and facts.ovpn_host or {}
    local ks={}
    for k in pairs(oh) do if type(k)=='string' then ks[#ks+1]=k end end
    table.sort(ks)
    for _,m in ipairs(ks) do if m~=tid and type(oh[m])=='string' then out[#out+1]=oh[m] end end
    return out
  end
  local function ovpn_capped(tid)  -- a12-95 (Fable A95-01): the safety cap of the pacing wait (see py)
    local cap=type(facts)=='table' and type(facts.ovpn_cap)=='table' and facts.ovpn_cap[tid] or nil
    local t0=(s.walk_ep or {})[tid]
    local ans=(s.ep_ans or {})[tid]  -- a12-96 (Fable OG2-06): from the carrier's last answer inside the episode (see py)
    if num(t0) and num(ans) and ans>t0 then t0=ans end
    return num(cap) and cap>0 and num(t0) and now-t0>=cap
  end
  local function ovn(tid)  -- a12-96 (review O1-02): a host to try now AND the walk within its cap (see py)
    return ovnext~=nil and ovnext[tid]==true and not ovpn_capped(tid)
  end
  local function ovn_late(tid)  -- a12-97 (critic A-01): the cap ended THIS round, the executor has a host now: a later round, paced (see py)
    return ovnext~=nil and ovnext[tid]==true and ovpn_capped(tid)
  end
  local function ovpn_walking(tid)  -- a12-95: an untried host only waits for its PACING - its walk is not over (F95G-01, see py)
    local w=(ovpn_known(tid) and ovfresh[tid]==true) and ovpn_wait(tid) or nil
    return w~=nil and M.PACE_RULES[w.rule]==true and not ovpn_capped(tid)
  end
  -- first = the golden-rule search inside the carrier's channel: servers only (see py/ov_ctl.repair)
  -- a12-72e FIX: fresh_only = only a server not failed within failed_memory; a12-72e Ф6 + merge: walk = the carrier's own walk -
  -- an attempt on an UNTRIED server is never held by the suspect pause / the storm guard (see py/ov_ctl.repair)
  local function repair(tid,first,fresh_only,walk)
    if s.pending[tid] then return nil end  -- Ф3: its asynchronous action is still being judged
    local last=s.restarts[tid]
    local a,h
    local ck=s.check
    local t=by_id(model.tunnels,tid)
    if ovpn_known(tid) then
      if ovp_quiet(tid) then
        a,h=nil,nil  -- a12-111 probeguard: no blind later round - the probe rounds name the host (see py ovp_quiet)
      elseif ovn(tid) then
        a,h=M.gate(s,{['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=tid},now,cfg,facts,walk==true,later,model)  -- the executor's own walk
      elseif not first and ovn_late(tid) then  -- a12-97 A-01: a later round after the cap - paced by the guards (see py)
        a,h=M.gate(s,{['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=tid},now,cfg,facts,false,later,model)
      else
        h=ovpn_wait(tid)
      end
    elseif ck~=nil and not ck.suspect and not ck.tried and ck.tunnel==tid and t~=nil and s.good[tid]~=nil
      and s.good[tid]==t.active and not gone_of(model,facts,tid) then
      -- stage A (№5): the last good server is this tunnel's own server - the check is a restart of its peer
      picked={nil,false}
      a,h=M.gate(s,{['do']='restart',code=C('OWN-TUNNEL-RESTART'),tunnel=tid,check=true},now,cfg,facts,false,later,model)  -- after the walk: paced
    elseif not first and cfg.restart=='on' and (last==nil or now-last>=cfg.restart_every) and not gone_of(model,facts,tid) then
      -- a12-110 golden3 N2: never a restart on a server the owner removed / switched off (see py repair)
      a,h=M.gate(s,{['do']='restart',code=C('OWN-TUNNEL-RESTART'),tunnel=tid},now,cfg,facts,false,later,model)
    else
      local to,is_check,fresh,untried=pick(tid,first,fresh_only)
      local x=to and {['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=tid,server=to} or nil
      if x and is_check then x.check=true end
      if x and untried~=nil then x.untried=untried end  -- a12-72e FIX: no key/account check while one is left (after)
      if x and fresh then x.fresh=true end
      local untried_pick=x~=nil and not is_check and walk_tried(s,tid,now,cfg)[to]==nil  -- a12-82 W1
      picked={to,untried_pick}
      a,h=M.gate(s,x,now,cfg,facts,walk==true and untried_pick,later,model)
    end
    -- Nano f1ad1e80 X2: «tried» is set by launch() when the action really leaves decide (after the budget)
    if h then
      if not (held and M.EXEC_WAIT[held.rule]) then held=h end  -- a12-82: the carrier's executor wait stays the reason (see py)
      hold_n=hold_n+1
    end
    return a
  end
  local function recover_live(tid) return M.recover_live(model,s,tid,now,cfg) end  -- a13-155: shared with the lanes
  local function budget(tid)  -- Ф3: per tunnel; a12-73: the rule budget_optional (see py)
    local wait=M.budget_of(s,tid,now,cfg,cfg.budget_optional)
    if wait~=nil and (S.decide('budget_optional',{wait=wait,ev=s.ev,extra={tunnel=tid}},cfg)) then return nil end
    return wait
  end
  local function budget_ret(tid)  -- -73 indep (STOPS-73 6.3): the return has its own budget (see py budget_ret)
    local wait=M.budget_of(s,M.RET_KEY..tid,now,cfg,cfg.budget_return)
    if wait~=nil and (S.decide('budget_return',{wait=wait,ev=s.ev,extra={tunnel=tid}},cfg)) then return nil end
    return wait
  end
  local function cost(tid)
    local t=by_id(model.tunnels,tid)
    local v=t and t.cost or nil
    return num(v) and v or 0
  end
  local function merge(a) for k,v in pairs(a) do act[k]=v end end
  local function launch(a)  -- Nano a85135b3 X3 / f1ad1e80 X2: the check is tried only when it really starts
    if a.check and s.check~=nil then s.check.tried=true end
    merge(a)
  end
  local function switch_ok(m)  -- Nano F2-X3: a switch that just failed is not repeated before `hold`
    local u=s.switch_fail[m]
    if num(u) and u>now and S.active('switch_hold',cfg) then return false end  -- a12-73: the rule switch_hold
    return not M._login_waits(model,c,m,s,probes,now,cfg,facts)
  end
  local carrier=c.active
  local function ov_epkey(tid)  -- a12-110 (see py)
    local ep=(s.walk_ep or {})[tid]
    if num(ep) then return ep end
    return 0
  end
  local function ov_said(tid)  -- a12-110: VPN-OWN-159 why=tried of an OpenVPN member once per episode (see py)
    s.ovdone=s.ovdone or {}
    local k=ov_epkey(tid)
    if s.ovdone[tid]==k or (k==0 and num(s.ovdone[tid])) or (tid==carrier and s.walk_done==carrier) then return end
    -- a12-111 F7 (golden A12): said before this tick's decide opened the member's episode - latched with now, its start (see py)
    if k==0 then k=now end
    s.ovdone[tid]=k
    if tid==carrier then s.walk_done=carrier end
    s.ev[#s.ev+1]={code=C('OWN-WALK-DONE'),tunnel=tid,why=M.ov_end_why(facts,tid)}  -- a12-111 probewalk: + probe_dead
  end
  -- the golden rule: true = decide's answer is already in `act` (a server change of the carrier's channel / the wait for
  -- the attempt in flight); false = nothing left to try or the optional cap expired: the pair may move
  -- a12-72e FIX: fresh_only (another member answers) = every server ONCE, then the pair may move (see py first_step)
  -- a12-72e Ф6 VPN-OWN-159, once per walk: no server of the carrier's channel is untried any more (see py walk_end)
  local function walk_end()
    if s.walk_done==carrier or ovpn_known(carrier) then return end
    local n=0
    for _ in pairs(walk_tried(s,carrier,now,cfg)) do n=n+1 end  -- a12-82 W1
    if n>0 then
      s.walk_done=carrier
      s.ev[#s.ev+1]={code=C('OWN-WALK-DONE'),tunnel=carrier,tried=n}
    end
  end
  -- a12-95 (owner 27.11, the no-stall rule): the OpenVPN carrier's walk of this episode is over - VPN-OWN-159 why=<code|tried> once (see py)
  local function ov_walk_over()
    if not ovpn_known(carrier) or type(facts)~='table' or facts.ovpn_fresh==nil or s.pending[carrier]~=nil then return end
    if ovpn_walking(carrier) or (ovn(carrier) and not (testing and ovun[carrier]==false)) then
      if s.walk_done==carrier then s.walk_done=nil end
      return
    end
    if (s.ovdone or {})[carrier]==ov_epkey(carrier) then s.walk_done=carrier;return end  -- a12-110: said already (ov_said)
    if s.walk_done~=carrier then
      local w=nil  -- a12-112: a later round's wait is no reason when every host was tried (see py)
      if ovun[carrier]~=false then w=ovpn_wait(carrier) end
      s.walk_done=carrier
      s.ovdone=s.ovdone or {};s.ovdone[carrier]=ov_epkey(carrier)  -- a12-111 F7 (I-ONCE): the member's latch too (see py)
      s.ev[#s.ev+1]={code=C('OWN-WALK-DONE'),tunnel=carrier,why=((w or ovnext[carrier]==true) and ovpn_capped(carrier)) and 'cap' or (w and w.code) or M.ov_end_why(facts,carrier)}
    end
  end
  -- the bridge from the walked member bf ends (nothing untried left there): bridge_end (a12-95 lab ovgolden-e) + VPN-OWN-159 bridge=end
  -- for EVERY walked member - a12-110 K110-1: an OpenVPN member said nothing before; it names why= instead of tried= (see py bridge_ended)
  local function bridge_ended(bf)
    s.bridge=nil
    s.bridge_end=now
    local e={code=C('OWN-WALK-DONE'),tunnel=bf,bridge='end'}
    if ovpn_known(bf) then
      local w=nil  -- a12-112 (see py)
      if ovun[bf]~=false then w=ovpn_wait(bf) end
      e.why=((w or ovnext[bf]==true) and ovpn_capped(bf)) and 'cap' or (w and w.code) or M.ov_end_why(facts,bf)
      s.ovdone=s.ovdone or {};s.ovdone[bf]=ov_epkey(bf)  -- a12-112: the walk end of this episode is said (see py)
    else
      local n=0
      for _ in pairs(walk_tried(s,bf,now,cfg)) do n=n+1 end
      e.tried=n
    end
    s.ev[#s.ev+1]=e
  end
  local function ov_hold(tid,bridge)  -- a12-95: the OpenVPN walk only waits for its pacing - the answer names the wait (see py)
    local w=ovpn_wait(tid)
    merge({code=w.code,tunnel=tid,retry_at=w.retry_at,rule=w.rule})
    if bridge then act.bridge=bridge end
    return act,s
  end
  -- a12-110: rounds=false = a dead other member still has an untried server / host - the WireGuard carrier's walk ends here (159) and no
  -- LATER round starts now (see py first_step)
  local function first_step(fresh_only,rounds)
    if cfg.server_first=='off' then return false end
    local t0=s.cdead[carrier]
    if t0==nil or t0>now then t0=now end
    s.cdead={[carrier]=t0}
    if s.walk_done~=nil and s.walk_done~=carrier then s.walk_done=nil end
    if cfg.first_total>0 and now-t0>=cfg.first_total then
      -- a12-73: the rule first_total - never while an untried server of the channel is left (see py)
      local to,is_check=pick(carrier,true,true)
      if not (S.decide('first_total',{untried=to~=nil and not is_check,ev=s.ev,extra={tunnel=carrier}},cfg)) then return false end
    end
    if s.pending[carrier] then return true end
    if (rounds==false or fresh_only) and ovpn_known(carrier) and ovun[carrier]==false then return false end  -- a12-112 F4: a later round waits (see py)
    if rounds==false and not ovpn_known(carrier) then
      local to,is_check=pick(carrier,true,fresh_only)
      if to==nil or is_check or walk_tried(s,carrier,now,cfg)[to]~=nil then
        walk_end()  -- every server of the carrier's channel tried: the other protocol's untried ones go first (see py)
        return false
      end
    end
    local held_before=hold_n
    picked=nil
    local a=repair(carrier,true,fresh_only,true)
    local pk=picked
    if (a==nil and hold_n==held_before) or (pk~=nil and not pk[2]) then
      walk_end()  -- a12-72e Ф6: nothing untried is left - now, and only now, the other protocol (see py)
    elseif pk~=nil then
      s.walk_done=nil  -- an untried server: a walk is (again) in progress
    end
    if a==nil then return false end
    launch(a)
    return true
  end
  local primary=c.members[1]
  for _,m in ipairs(c.members) do if m==c.primary then primary=c.primary end end
  local others={}
  for _,m in ipairs(c.members) do if m~=carrier then others[#others+1]=m end end
  -- owner 23.11: the owner's choice of the member holds the channel (see py/ov_ctl.decide)
  local owner_held=type(facts)=='table' and type(facts.manual)=='table' and facts.manual[c.id]==carrier
  local ret=s.ret
  for _,m in ipairs(c.members) do  -- a12-111 probewalk: an OpenVPN member that missed an answer asks the probe (see py)
    if ovpn_known(m) and (tonumber(s.fails[m]) or 0)>=1 then M.ov_probe_req(facts,m) end
  end
  -- a12-112 outage: the walk end of a dead OpenVPN member that is not the carrier, once per episode, on every path (see py)
  for _,m in ipairs(others) do
    if ovpn_known(m) and dead(m) and ovun[m]==false and ov_epkey(m)<now and m~=(s.bridge or {}).from then
      if s.walk_done==m then s.ovdone=s.ovdone or {};s.ovdone[m]=ov_epkey(m) else ov_said(m) end  -- said while it carried: latched (see py)
    end
  end
  if not dead(carrier) then
    if parsed[carrier]~=nil and parsed[carrier].ok and s.pending[carrier]==nil then  -- a12-96 (review O1-05): a REAL answer only (see py)
      s.cdead={}
      s.walk_done=nil  -- the carrier answers: the walk of its failure is over
      if s.dead_since~=nil then act.code=C('OWN-RECOVERED');s.dead_since=nil end
    end
    if carrier==primary and ret.back~=nil and now-ret.back>=cfg.return_reset then ret.after=nil;ret.back=nil end
    if forced[carrier]~=nil and s.pending[carrier]==nil then
      -- a12-110 golden3 H-2: a slow / bad-quality signal on the working carrier = its normal server change (see py)
      local ovc=ovpn_known(carrier)  -- a13-153: ... unless another protocol answers NOW (see py)
      local to=nil
      local spent=type(probes[carrier])=='table' and probes[carrier].spent==true  -- a13-158: the hourly limit of server changes is used up (see py)
      if not ovc and not spent then to=M.signal_target(model,s,carrier,now,cfg) end
      local a=nil
      if to~=nil then
        a=M.gate(s,{['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=carrier,server=to,signal=forced[carrier]},now,cfg,facts,false,false,model)
      end
      if to==nil or a~=nil then
        local function fine(x)
          return parsed[x]~=nil and parsed[x].ok and not dead(x) and switch_ok(x) and not held_out(c,x) and not gone_of(model,facts,x)
            and M._fresh_answer(probes,x)
        end
        local m=nil
        if not ovc and not spent then m=M.leave_by(c,s,cfg,now,carrier,primary,others,owner_held,forced[carrier],fine) end  -- a13-152: behind the bridge (see py)
        if m~=nil then
          local lv=by_id(model.tunnels,carrier).active or ''
          merge({['do']='switch',code=C('OWN-BRIDGE'),tunnel=m,from=carrier,from_primary=carrier==primary,bridge='start',from_server=lv,leave=lv})
          if owner_held then act.owner_from=true end
          return act,s
        end
        if a~=nil and facts.reserve_live==true and forced[carrier]=='OWN-QUALITY-FAIL' and s.bridge==nil then  -- a13-154: one silent server is enough (see py)
          for _,t in pairs(type(s.mute)=='table' and type(s.mute[carrier])=='table' and s.mute[carrier] or {}) do
            if num(t) and now-t>=0 and now-t<=M.LOSS_MUTE then act.lossy=carrier;return act,s end
          end
        end
        if a~=nil then
          mark_failed(s,carrier,by_id(model.tunnels,carrier).active,now)
          launch(a)
          return act,s
        end
        if forced[carrier]=='OWN-QUALITY-FAIL' and s.bridge==nil and (s.last_switch==nil or now-s.last_switch>=cfg.hold or not S.active('switch_hold',cfg)) then
          for _,x in ipairs(others) do
            if s.pending[x]==nil and fine(x) then
              if s.stats[carrier] then s.stats[carrier].ok_since=nil end  -- a13-158 (see py)
              merge({['do']='switch',code=C('OWN-CHANNEL-SWITCH'),tunnel=x,from=carrier,from_primary=carrier==primary,signal=forced[carrier]})
              return act,s
            end
          end
          if to==nil then act.lossy=carrier;return act,s end  -- a13-154 (see py)
        end
      elseif forced[carrier]=='OWN-QUALITY-FAIL' and s.bridge==nil and facts.reserve_live==true then
        act.lossy=carrier  -- a13-156: a guard holds the change - the live reserve needs no login (see py)
        return act,s
      end
    end
    -- owner 25.11 (the bridge): the walked channel is searched behind the live member; back at once / ends (see py decide)
    local br=s.bridge
    if br~=nil then
      local inside=false
      for _,m in ipairs(others) do if m==br.from then inside=true end end
      if not inside or owner_held then s.bridge=nil;br=nil end  -- a13-150 (Codex r4 A1, see py)
    end
    if br~=nil then
      local bf=br.from
      local bx=s.stats[bf] or {}
      local bt=by_id(model.tunnels,bf)  -- a12-82 L2: a flapping server is left behind the bridge (see py)
      local leaving=br.flap~=nil and bt~=nil and bt.active==br.flap
      local proof=num(bx.ok_since) and bx.ok_since>=br.since and now-bx.ok_since>=cfg.bridge_confirm  -- F79-2 + Nano a1279pm X2 (see py)
      -- a12-84 F83-05: the spent budget's calm window counts «not dead» by the carrier's loss rule (see py decide)
      if dead(bf) then br.up=nil
      elseif not num(br.up) or br.up<br.since then br.up=now end
      if br.stable then proof=(proof and num(br.up) and now-br.up>=cfg.bridge_stable) and true or false end
      -- a12-82 (Fable -81 R6): the way back inside the episode obeys switch_hold, not the return policy (see py); never outside the held country
      local calm=s.last_switch==nil or now-s.last_switch>=cfg.hold or not S.active('switch_hold',cfg)
      if not leaving and parsed[bf] and parsed[bf].ok and not dead(bf) and switch_ok(bf) and proof and calm and not held_out(c,bf)
        and not gone_of(model,facts,bf) and M._fresh_answer(probes,bf) then  -- a12-89 + trio R8: a fresh answer for every LAN move (see py)
        -- M7: the mark leaves in after() when this switch succeeded (see py)
        merge({['do']='switch',code=C('OWN-CHANNEL-SWITCH'),tunnel=bf,from=carrier,bridge='back'})
        return act,s
      end
      if s.pending[bf]~=nil then return act,s end  -- Nano a79 X1: the walked channel's attempt is being judged (see py)
      if (dead(bf) or leaving) and ovpn_known(bf) and ovun[bf]==false then
        bridge_ended(bf)  -- a12-112 C1: every host of the walked OpenVPN member's episode tried - the bridge ends (see py)
      elseif dead(bf) or leaving then
        local held_before=hold_n
        picked=nil
        local a=repair(bf,true,false,true)
        local pk=picked
        if (a==nil and hold_n==held_before) or (pk~=nil and not pk[2]) then
          bridge_ended(bf)  -- the member carries as itself from here on; 159 bridge=end (a12-110 K110-1: also OpenVPN, see py)
        elseif a~=nil then
          launch(a)
          act.bridge='walk'
          return act,s
        elseif held then
          act.code=held.code;act.tunnel=bf;act.retry_at=held.retry_at;act.rule=held.rule;act.bridge='walk'
          return act,s
        end
      else
        return act,s  -- neither dead nor answering yet: wait for its verdict (see py)
      end
    end
    for _,m in ipairs(others) do
      if dead(m) then
        local rx=nil
        if not ovpn_known(m) then rx=recover_live(m) end  -- a13-148 (Codex 147 r1 #5): a blocked server answered again (see py)
        if rx~=nil then
          local a=M.gate(s,{['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=m,server=rx,recover=true},now,cfg,facts,false,later,model)
          if a~=nil then
            local wait=budget(m)
            if wait~=nil then act.code=C('OWN-BUDGET');act.tunnel=m;act.retry_at=wait;act.rule='budget_optional';return act,s end
            launch(a)
            s.rcv=s.rcv or {};s.rcv[m]=now
            s.ttake=s.ttake or {};s.ttake[rx]=now  -- its failure voids the answers (see py)
            act.optional=true
            return act,s
          end
        end
        local a=repair(m)
        if a then
          local wait=budget(m)
          if wait~=nil then act.code=C('OWN-BUDGET');act.tunnel=m;act.retry_at=wait;act.rule='budget_optional';return act,s end
          launch(a)
          act.optional=true
          return act,s
        end
        if held then act.code=held.code;act.tunnel=m;act.retry_at=held.retry_at;act.rule=held.rule;return act,s end
        break
      end
    end
    if carrier~=primary and not owner_held and (cfg.return_primary=='always' or (cfg.return_primary=='cost' and cost(carrier)>cost(primary))) then
      local px=s.stats[primary]
      local after=ret.after or cfg.return_after
      -- a13-137 C4: the return needs THIS tick's answer - a miss steady_miss tolerates keeps the window, never moves the LAN (see py)
      if px and px.ok_since~=nil and not dead(primary) and now-px.ok_since>=after and parsed[primary]~=nil and parsed[primary].ok
        and M._fresh_answer(probes,primary) and switch_ok(primary) and not held_out(c,primary)
        and not gone_of(model,facts,primary) and (s.last_switch==nil or now-s.last_switch>=cfg.hold or not S.active('switch_hold',cfg)) then
        local wait=budget_ret(primary)
        if wait~=nil then act.code=C('OWN-BUDGET');act.tunnel=primary;act.retry_at=wait;act.rule='budget_return';return act,s end
        merge({['do']='switch',code=C('OWN-RETURN-PRIMARY'),tunnel=primary,from=carrier,optional=true,budget='return'})
      end
    end
    -- a12-116: the member the OWNER chose gets the channel back like the primary (see py)
    local mh=type(facts.manual)=='table' and facts.manual[c.id] or nil
    if act['do']=='none' and type(mh)=='string' and mh~=carrier and mh~=primary and contains(c.members,mh) then
      local mx=s.stats[mh]
      local after=ret.after or cfg.return_after
      if mx and mx.ok_since~=nil and not dead(mh) and now-mx.ok_since>=after and parsed[mh]~=nil and parsed[mh].ok  -- a13-137 C4 (see py)
        and M._fresh_answer(probes,mh) and switch_ok(mh) and not held_out(c,mh)
        and not gone_of(model,facts,mh) and (s.last_switch==nil or now-s.last_switch>=cfg.hold or not S.active('switch_hold',cfg)) then
        local wait=budget_ret(mh)
        if wait~=nil then act.code=C('OWN-BUDGET');act.tunnel=mh;act.retry_at=wait;act.rule='budget_return';return act,s end
        merge({['do']='switch',code=C('OWN-RETURN-PRIMARY'),tunnel=mh,from=carrier,optional=true,budget='return',owner=true})
      end
    end
    return act,s
  end
  local function untried_left(tid)  -- owner 25.11 (see py)
    if ovpn_known(tid) then return ovun[tid]~=false and (ovn(tid) or ovpn_wait(tid)~=nil) end  -- a12-112 C1 (see py)
    local to,is_check=pick(tid,true,true)
    return to~=nil and not is_check and not walk_tried(s,tid,now,cfg)[to]  -- a12-82 W1
  end
  local function other_untried(m)  -- a12-110: a dead member's untried server / host of THIS walk (see py)
    if ovpn_known(m) then return ovn(m) or (cfg.test~='on' and ovpn_walking(m)) end  -- the test on: a pace wait never holds (see py)
    return untried_left(m)
  end
  local function wg_untried(tid)  -- a12-110: the next pick of the WireGuard walk of tid is untried in THIS walk (see py)
    local to,is_check=pick(tid,true,false)
    return to~=nil and not is_check and walk_tried(s,tid,now,cfg)[to]==nil
  end
  local function tested_live(tid)  -- a12-110: the first server of tid's walk order whose TEST answered after the outage began (see py)
    local t=by_id(model.tunnels or {},tid)
    local ok=(s.warm or {}).ok or {}
    if t==nil or (t.kind or 'wg')~='wg' or not num(s.dead_since) or next(ok)==nil then return nil end
    for _,x in ipairs(Mo.ranked(model,tid,{now=now,blocked={},avoid_hosts=M.walk_avoid(model,tid)})) do
      if num(ok[x]) and ok[x]>=s.dead_since and warm_state(s,x,now,cfg)=='live' and not answer_void(s,tid,x,now) then return x end  -- a12-112 F3
    end
    return nil
  end
  local function guard_live(tid)  -- a12-112 outage: a server of tid that answered a check within walk_fresh s, not failed since (see py)
    local t=by_id(model.tunnels or {},tid)
    local ok=(s.warm or {}).ok or {}
    if t==nil or (t.kind or 'wg')~='wg' or next(ok)==nil then return nil end
    local fa=(s.failed_at or {})[tid] or {}
    for _,x in ipairs(Mo.ranked(model,tid,{now=now,blocked={},avoid_hosts=M.walk_avoid(model,tid)})) do
      local o=ok[x]
      if x~=t.active and num(o) and now-o>=0 and now-o<cfg.walk_fresh and warm_state(s,x,now,cfg)=='live'
        and not (num(fa[x]) and fa[x]>o) and not (num(s.blocked[x]) and s.blocked[x]>now) and not answer_void(s,tid,x,now) then return x end  -- a12-112 F3 (see py)
    end
    return nil
  end
  s.walk_ep=s.walk_ep or {}  -- a12-82 W1: the carrier's failure episode starts at its death (see py)
  local opened=s.walk_ep[carrier]==nil  -- a12-112 F1: the carrier's failure episode opens in THIS call
  if s.walk_ep[carrier]==nil then
    s.walk_ep[carrier]=now
    -- a12-95 (Fable OG2-01 / OG2-02, variant B): a NEW failure of the pair = a new episode for every member (see py)
    local br0=s.bridge
    local bridged=false
    if type(br0)=='table' then for _,m in ipairs(others) do if br0.from==m then bridged=true end end end
    local since=-1e18  -- lab ovgolden-e: a bridge whose walk just ended counts from the end of the bridge (see py new_failure)
    if num(s.last_switch) and s.last_switch>since then since=s.last_switch end
    if num(s.bridge_end) and s.bridge_end>since then since=s.bridge_end end
    if not bridged and now-since>=cfg.walk_fresh then
      local pair={carrier}
      for _,m in ipairs(others) do pair[#pair+1]=m end
      local mates={}
      for _,m in ipairs(others) do mates[#mates+1]=m end
      for _,m in ipairs(pair_lane_mates(model,pair)) do mates[#mates+1]=m end  -- a12-96 (Nano n95og2b, see py)
      for _,m in ipairs(mates) do
        if s.walk_ep[m]~=nil or dead(m) then s.walk_ep[m]=now end
      end
    end
  end
  if opened and ovpn_known(carrier) and type(facts)=='table' and facts.ovpn_untried~=nil then
    -- a12-112 F1 / F2: the executor's facts of this tick answer for the OLD episode - no move, no walk end this tick (see py)
    act.code=C('OWN-PLAN-NOOP');act.tunnel=carrier;act.why='ovpn_episode'
    return act,s
  end
  local brd=s.bridge
  if brd~=nil then  -- Fable a1279 M3: a stale mark (see py)
    local inside=false
    for _,m in ipairs(others) do if m==brd.from then inside=true end end
    if not inside then s.bridge=nil;brd=nil end
  end
  if brd~=nil then brd.up=nil end  -- a12-84 F83-05: the bridge member died - the calm window starts again (see py)
  for _,m in ipairs(others) do
    if parsed[m] and parsed[m].ok and switch_ok(m) and not held_out(c,m) and M._fresh_answer(probes,m) then  -- a12-82 + trio R7 (see py)
      if brd~=nil and m==brd.from then  -- Fable a1279 M1: the walked channel answers again - the way back (see py)
        if gone_of(model,facts,m) then  -- a12-110 golden3 X9: never back onto a removed server - its server change first (see py)
          if s.pending[m]~=nil then act.bridge='walk';return act,s end
          local a=repair(m,true,true,true)
          if a~=nil then launch(a);act.bridge='walk';return act,s end
        end
        merge({['do']='switch',code=C('OWN-CHANNEL-SWITCH'),tunnel=m,from=carrier,from_primary=carrier==primary,bridge='back'})
        return act,s
      end
      local be=M.bridge_entry(s,cfg,now,carrier,primary,m,owner_held,function() return untried_left(carrier) end)
      -- a12-95 (owner 27.11 decision 2): a bridge, the OpenVPN walk goes on behind it (see py)
      if be=='plain' and (ovpn_walking(carrier) or (ovpn_known(carrier) and ovn(carrier)
        and string.find((s.stats[carrier] or {}).ring or '','1',1,true)~=nil)) then be='start' end  -- the walk is open (see py)
      if be=='start' then
        -- owner 25.11 (the bridge): the LAN through the live member at once, the carrier's channel walked behind it (see py);
        -- Fable a1279 M3: the mark is set by after() only on success; a12-82 L2: from_server (see py)
        local ct=by_id(model.tunnels,carrier)
        merge({['do']='switch',code=C('OWN-BRIDGE'),tunnel=m,from=carrier,from_primary=carrier==primary,bridge='start',
          from_server=ct and ct.active or ''})
        if owner_held then act.owner_from=true end  -- a13-152 (see py)
        return act,s
      end
      if be=='plain' then  -- a12-82 L3: the reserve died, the primary answers: a plain move, no mark (see py)
        merge({['do']='switch',code=C('OWN-CHANNEL-SWITCH'),tunnel=m,from=carrier,from_primary=false})
        return act,s
      end
      if cfg.bridge=='on' and cfg.server_first=='off' and (carrier==primary or owner_held) then
        s.ev[#s.ev+1]={code=C('OWN-BRIDGE-INACTIVE'),tunnel=carrier,why='server_first_off'}  -- a12-82 R6/L14 (see py)
      end
      if first_step(true) then return act,s end
      -- a12-95 (owner 27.11 decision 1, F95G-05): the bridge off - the LAN waits for every untried OpenVPN host first (see py)
      if cfg.bridge~='on' and cfg.server_first~='off' and ovpn_walking(carrier) then return ov_hold(carrier) end
      ov_walk_over()
      merge({['do']='switch',code=C('OWN-CHANNEL-SWITCH'),tunnel=m,from=carrier,from_primary=carrier==primary})
      return act,s
    end
  end
  local all_dead=true
  later=true  -- a12-73: no member answers (see py decide)
  for _,m in ipairs(others) do if not dead(m) then all_dead=false end end
  act.all_dead=all_dead
  if all_dead and s.dead_since==nil then s.dead_since=now end
  -- a12-110 (owner 30.11 ~16:30): TESTING is separate from CARRYING - a server whose background test answered after the outage began is
  -- taken AT ONCE (fresh, never held by a guard), the carrier's channel first, then the members; the test replaces the WireGuard later
  -- rounds (see py decide)
  testing=all_dead and cfg.test=='on' and cfg.server_first~='off'
  if testing and ovpn_known(carrier) and dead(carrier) and ovun[carrier]==false and ov_epkey(carrier)<now then
    ov_said(carrier)  -- every host of its episode tried (the other members: ov_member_done); a12-112: never in its first tick (see py)
  end
  if testing then
    local list={carrier}
    for _,m in ipairs(others) do list[#list+1]=m end
    for _,tid in ipairs(list) do
      local sid=nil
      if s.pending[tid]==nil and not ovpn_known(tid) then sid=tested_live(tid) end
      if sid~=nil then
        local a=M.gate(s,{['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=tid,server=sid,fresh=true,test=true},now,cfg,facts,true,false,model)
        if a~=nil then
          picked={sid,true}
          launch(a)
          s.ttake=s.ttake or {};s.ttake[sid]=now  -- a12-112 F3: taken on the test's answer (see py)
          return act,s
        end
      end
    end
  end
  if all_dead and M.ovp_on(facts) and cfg.server_first~='off' then
    -- a12-111 probeguard (design §2.4): the OpenVPN members are tested by probe rounds, a real login only on a host that answered (see py)
    local list={carrier}
    for _,m in ipairs(others) do list[#list+1]=m end
    for _,tid in ipairs(list) do
      if ovpn_known(tid) and s.pending[tid]==nil then
        local avoid=ovp_avoid(tid)
        local asked=M.ovp_req(facts,tid,now,cfg.ovprobe_round,avoid)
        if #asked>0 then
          act.ovprobe_req=act.ovprobe_req or {}
          for _,x in ipairs(asked) do act.ovprobe_req[#act.ovprobe_req+1]=x end
        end
        local h,r=M.ovp_live(facts,tid,now,s.dead_since,2*cfg.ovprobe_round,avoid)
        if h~=nil then
          local a=M.gate(s,M.ovp_action(model,tid,h,r,'test'),now,cfg,facts,false,false,model)
          if a~=nil then
            launch(a)
            s.ev[#s.ev+1]={code=C('OWN-TEST-ANSWER'),tunnel=tid,server=a.probe.server or '',seconds=math.floor(now-s.dead_since),probe='alive'}
            return act,s
          end
        end
      end
    end
  end
  -- a12-112 outage (owner 30.11 ~18:55, bridge on): the LAN dark >= outage_max s and a server of a member answered a check recently -
  -- the LAN goes to it AT ONCE (fresh, never held by a guard), the carrier's list first; VPN-OWN-543 (see py)
  if guard_on and num(s.dark) and now-s.dark>=cfg.outage_max then
    local list={carrier}
    for _,m in ipairs(others) do list[#list+1]=m end
    for _,tid in ipairs(list) do
      local sid=nil
      if s.pending[tid]==nil and not ovpn_known(tid) then sid=guard_live(tid) end
      if sid~=nil then
        local a=M.gate(s,{['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=tid,server=sid,fresh=true,guard=true},now,cfg,facts,true,false,model)
        if a~=nil then
          picked={sid,true}
          launch(a)
          s.ttake=s.ttake or {};s.ttake[sid]=now  -- a12-112 F3
          s.ev[#s.ev+1]={code=C('OWN-OUTAGE-GUARD'),tunnel=tid,server=sid,seconds=math.floor(now-s.dark),rule='outage_max'}
          return act,s
        end
      end
    end
    -- a12-111 probeguard (design §2.3): no WireGuard server answered recently - an OpenVPN host whose probe answered within ovprobe_guard s
    -- gets a REAL login (a try: the account guards apply, walk=false; never its member's own current host) (see py)
    local oh=type(facts)=='table' and type(facts.ovpn_host)=='table' and facts.ovpn_host or {}
    for _,tid in ipairs(list) do
      if ovpn_known(tid) and s.pending[tid]==nil then
        local avoid=ovp_avoid(tid)
        if type(oh[tid])=='string' then avoid[#avoid+1]=oh[tid] end
        local h,r=M.ovp_live(facts,tid,now,nil,cfg.ovprobe_guard,avoid)
        if h~=nil then
          local a=M.gate(s,M.ovp_action(model,tid,h,r,'guard'),now,cfg,facts,false,false,model)
          if a~=nil then
            launch(a)
            local e={code=C('OWN-OUTAGE-GUARD'),tunnel=tid,server=a.probe.server or '',seconds=math.floor(now-s.dark),rule='outage_max',probe='alive'}
            if num(r.rtt_ms) then e.rtt_ms=r.rtt_ms end
            s.ev[#s.ev+1]=e
            return act,s
          end
        end
      end
    end
  end
  local order={carrier}
  for _,m in ipairs(others) do if dead(m) then order[#order+1]=m end end
  -- Nano ov1 23.11 (2): the golden rule on EVERY path (see py/ov_ctl.decide)
  if brd~=nil and cfg.server_first~='off' then  -- Fable a1279 M2: the walked channel's untried servers first (see py)
    local bf=brd.from
    if s.pending[bf]~=nil then
      if not ovpn_known(bf) then
        if all_dead then act.code=C('OWN-ALL-DEAD') end
        act.bridge='walk'
        return act,s
      end
    elseif dead(bf) and ovpn_known(bf) and ovun[bf]==false then
      bridge_ended(bf)  -- a12-112 C1 (see py)
    elseif dead(bf) then
      local held_before=hold_n
      picked=nil
      local a=repair(bf,true,true,true)
      local pk=picked
      if a~=nil and (pk==nil or pk[2]) then
        launch(a)
        act.bridge='walk'
        return act,s
      end
      -- a12-95 F95G-04 (owner 27.11 decision 1): the bridge off - the walked OpenVPN channel's untried hosts first (see py)
      if a==nil and cfg.bridge~='on' and ovpn_walking(bf) then return ov_hold(bf,'walk') end
      if a==nil and hold_n==held_before then
        bridge_ended(bf)  -- nothing untried is left there: the bridge ends, the walk of the carrier's channel goes on (see py)
      end
    elseif parsed[bf] and not parsed[bf].ok then
      act.bridge='walk'
      return act,s
    end
  end
  -- a12-110 (mutation test -110, the golden rule): the dead members' untried servers / hosts before the carrier's later round (see py pend)
  local pend={}
  if cfg.server_first=='on' then
    for _,m in ipairs(others) do if dead(m) and other_untried(m) then pend[#pend+1]=m end end
  end
  -- a12-72e FIX Н5: an action keeps its own code (012 / 065), all_dead=true says the rest; 055 = nothing runs now (see py)
  if first_step(nil,#pend==0 and not testing) then
    if all_dead and act['do']=='none' then act.code=C('OWN-ALL-DEAD') end
    return act,s
  end
  -- a12-95 (the golden rule): while the OpenVPN carrier's untried hosts only wait, the dead other member is not walked (see py)
  -- (owner 27.11 decision 2 / F95G-03: with the bridge ON the dead other member IS walked meanwhile, see py)
  if cfg.server_first~='off' and cfg.bridge~='on' and ovpn_walking(carrier) then order={carrier} end
  ov_walk_over()
  if ovpn_known(carrier) and ovn_late(carrier) and cfg.server_first=='on' then
    -- a12-97 A-01: the cap ended the OpenVPN carrier's round - the other protocol's UNTRIED servers first, then its later round (see py)
    for _,m in ipairs(others) do
      if dead(m) and untried_left(m) then
        local a=repair(m,true,false,true)
        if a then
          launch(a)
          return act,s
        end
      end
    end
  end
  if #pend>0 and #order>1 then  -- a12-110: not while the OpenVPN carrier's walk waits (order={carrier}, see py walking)
    local held_before=hold_n
    for _,m in ipairs(pend) do
      local a=repair(m,true,false,true)
      if a then
        launch(a)
        return act,s
      end
    end
    if hold_n~=held_before then table.remove(order,1) end  -- a held untried one holds the LAN: no later round of the carrier meanwhile
  end
  for _,tid in ipairs(order) do
    -- a12-110: the background test replaces the WireGuard later rounds (see py)
    local probe=tid~=carrier and not ovpn_known(tid) and cfg.server_first=='on' and cfg.bridge=='on' and ovpn_walking(carrier)
      and not wg_untried(tid)
    if probe and not (testing and not ovpn_known(tid)) then
      -- a12-111 F5 (owner 01.12, option A «проба моста»): ONE bridge probe per OpenVPN gap, outside the walk memory and 203 (see py)
      local w=ovpn_wait(carrier)
      if w~=nil and (s.bprobe or {})[tid]~=w.retry_at then
        local a=repair(tid,true,false,true)
        if a~=nil and a['do']=='server' then
          a.probe=true
          s.bprobe=s.bprobe or {}
          s.bprobe[tid]=w.retry_at
          launch(a)
          return act,s
        end
      end
    elseif not (testing and not ovpn_known(tid) and (tid==carrier or not wg_untried(tid))) then
      local a=nil
      if tid~=carrier and cfg.server_first=='on' then a=repair(tid,true,false,true) end  -- Nano merge72e p1 X2 (see py)
      if a==nil then a=repair(tid) end
      if a then
        launch(a)
        return act,s
      end
    end
  end
  act.retry_at=retry_of(s,now,cfg)
  act.code=all_dead and C('OWN-ALL-DEAD') or C('OWN-SERVER-EXHAUSTED')
  if all_dead then act.rule='kill_switch' end  -- a12-73: the safety rule of ov_stops (see py)
  if held then act.code=held.code;act.retry_at=held.retry_at;act.rule=held.rule end  -- stage A: an account guard holds the repair
  -- a12-82: never back to GL while the pair holds its country and was not let leave (see py)
  local holding=Mo.hold_of(c)~=nil and not num(((s.hold or {})[c.id] or {}).out)
  if all_dead and cfg.all_dead=='gl' and s.dead_since~=nil and not holding and now-s.dead_since>=cfg.all_dead_gl_after then
    act['do']='gl-restore'
  end
  return act,s
end

-- a12-111 walkfix R1 (review A): a switch onto an OpenVPN member without a session of its account ('held' probe) becomes the login that
-- claims the session (see py _carry_held)
local function carry_held(model,act,s,probes,now,cfg,facts)
  if type(act)~='table' or act['do']~='switch' or act.tier=='reserve' then return act end
  local tid=act.tunnel
  local p=type(probes)=='table' and probes[tid] or nil
  if type(p)~='table' or p.held~=true then return act end
  local f=type(facts)=='table' and facts or {}
  local out={}
  for k,v in pairs(act) do
    if k~='from' and k~='from_primary' and k~='bridge' and k~='from_server' then out[k]=v end
  end
  out['do']='none';out.code=C('OWN-PLAN-NOOP');out.tunnel=tid;out.why='ovpn_session'
  if s.pending[tid]~=nil then return out end  -- its login is in flight: the job answers
  local oh=type(f.ovpn_host)=='table' and f.ovpn_host or {}
  local avoid={}
  for _,m in ipairs(keys(oh)) do
    if m~=tid and type(oh[m])=='string' then avoid[#avoid+1]=oh[m] end
  end
  -- the executor's 'carry' word for a member without a session; only a fresh answer (two probe rounds) picks the host (see py)
  local tr={}
  for hh,x in pairs(M.ovp_hosts(f,tid)) do
    if type(x)=='table' then
      local y=dict(x)
      if x.carry~=nil then y.ok=x.carry==true else y.ok=x.ok==true end
      tr[hh]=y
    else tr[hh]=x end
  end
  local fc=dict(f)
  fc.ovpn_try=dict(f.ovpn_try)
  fc.ovpn_try[tid]=tr
  local h,r=M.ovp_live(fc,tid,now,nil,2*cfg.ovprobe_round,avoid)
  if h==nil and next(tr)~=nil then  -- (Nano R1 F2) no host may take a login now: wait, the lane keeps its session (see py)
    local any=false
    for _,x in pairs(tr) do if type(x)=='table' and x.ok==true then any=true end end
    if not any then return out end
  end
  local a
  if h~=nil then a=M.ovp_action(model,tid,h,r,'carry')
  else a={['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=tid,server=nil,carry=true} end
  a=M.gate(s,a,now,cfg,f,false,false,model)
  if a==nil then return out end
  out.why=nil
  for k,v in pairs(a) do out[k]=v end
  local e={code=C('OWN-OVPN-ACCT-SESSIONS'),tunnel=tid,step='claim',channel=act.channel}
  if h~=nil then e.server=a.probe.server or '' end
  s.ev[#s.ev+1]=e
  return out
end
-- a13-156: member m answers only the probe without a login and no login of it may start now -> no target of the LAN yet (see py)
function M._login_waits(model,c,m,s,probes,now,cfg,facts)
  local p=type(probes)=='table' and probes[m] or nil
  if type(p)~='table' or p.held~=true or s.pending[m]~=nil then return false end
  local s2={}
  for k,v in pairs(s) do s2[k]=v end
  s2.ev={}
  local a=carry_held(model,{['do']='switch',code=C('OWN-CHANNEL-SWITCH'),channel=c.id,tunnel=m},s2,probes,now,cfg,facts)
  return a['do']=='none'
end
function M.online_now(model,st,probes,cfg)  -- a13-137 stage 5 (owner 13.12): the bridge rules for a fresh site «yes» (see py online_now)
  local c=cfg_of(cfg)
  if c.bridge=='on' or c.online_strict==1 or c.server_first=='off' then return false end
  local br=type(st)=='table' and st.bridge or nil
  if type(br)=='table' and br.online==true then return true end
  local pr=type(probes)=='table' and probes or {}
  for _,ch in ipairs(type(model)=='table' and type(model.channels)=='table' and model.channels or {}) do
    if type(ch)=='table' and ch.role=='pair' then
      for _,m in ipairs(type(ch.members)=='table' and ch.members or {}) do
        local p=pr[m]
        if m~=ch.active and type(p)=='table' and type(p.ready)=='number' and p.ready==p.ready then return true end
      end
    end
  end
  return false
end

function M.switch_held(st,tid,now,cfg)  -- a13-137 (Nano X1): the recent failed switch onto `tid` under the switch_hold rule (see py)
  local sf=type(st)=='table' and type(st.switch_fail)=='table' and st.switch_fail or {}
  local u=sf[tid]
  return (num(u) and u>now and S.active('switch_hold',cfg)) and true or false
end

function M.recover_live(model,s,tid,now,cfg)  -- a13-155: shared with the lanes; a13-148 (Codex 147 r1 #5): a BLOCKED server of dead WireGuard member tid answered again (see py)
  local t=by_id(model.tunnels or {},tid)
  local ok=(s.warm or {}).ok or {}
  if t==nil or (t.kind or 'wg')~='wg' or s.pending[tid]~=nil or next(ok)==nil then return nil end
  local r=(s.rcv or {})[tid]
  if num(r) and now-r>=0 and now-r<M.RECOVER_EVERY then return nil end
  local fa=(s.failed_at or {})[tid] or {}
  local tv=s.tvoid or {}
  for _,x in ipairs(Mo.ranked(model,tid,{now=now,blocked={},avoid_hosts=M.walk_avoid(model,tid)})) do
    local o,b=ok[x],s.blocked[x]
    if x~=t.active and num(o) and now-o>=0 and now-o<cfg.walk_fresh and num(b) and b>now then
      local st_=s.strikes[x]
      local last=num(fa[x]) and fa[x] or 0
      if type(st_)=='table' and num(st_[2]) and st_[2]>last then last=st_[2] end
      if o>last and warm_state(s,x,now,cfg)=='live' and not (tv[x]~=nil and tv[x][2]>now) then return x end
    end
  end
  return nil
end

function M.decide(model,st,probes,now,cfg,wan,facts)  -- the pair's decision + walkfix R1 (see py decide); a13-137: online_now
  local on=M.online_now(model,st,probes,cfg)
  if on then
    local c2={}
    for k,v in pairs(type(cfg)=='table' and cfg or {}) do c2[k]=v end
    c2.bridge='on'
    cfg=c2
  end
  local act,s=decide_core(model,st,probes,now,cfg,wan,facts)
  if on and act.bridge=='start' then
    act.online=true
    if act.code==C('OWN-BRIDGE') then act.code=C('OWN-ONLINE-MOVE') end  -- a13-137 F11 (see py)
  end
  return carry_held(model,act,s,probes,now,cfg_of(cfg),facts),s
end

local function block(s,cfg,sid,n,now)  -- a12-73: the rule block_steps (off = nil: no block, see py _block_base)
  local base=S.next_wait('block_steps',n,cfg,cfg.block_steps)
  if base<=0 then return nil end
  return now+math.floor(base*(100+H.jitter(sid,n,now,cfg.jitter))/100)
end

-- the last good server answered the check: the servers silent before it get their usual first block (see py _reblock)
-- a12-82 (Fable -81 L2): the limiter of a bridge starting now (see py bridge_limits) -> flap|nil, count, stable, used
function M.bridge_limits(s,cfg,now,frm,server)
  local same,used=1,0
  for _,x in ipairs(s.brh or {}) do
    local age=now-x[1]
    if x[2]==frm and x[3]==server and age>=0 and age<cfg.bridge_flap_window then same=same+1 end
    if age>=0 and age<cfg.bridge_window then used=used+1 end
  end
  local flap=nil
  if server~=nil and server~='' and same>=cfg.bridge_flap and S.active('bridge_flap',cfg) then flap=server end
  return flap,same,used>=cfg.bridge_budget and S.active('bridge_budget',cfg),used
end
-- after(): the bridge carries now - mark, history, the limiter's verdicts, a flapping server's strike + block (see py _bridge_started)
local function bridge_started(s,action,now,cfg)
  local frm=action.from
  local sv=type(action.from_server)=='string' and action.from_server or ''
  local flap,same,stable,used=M.bridge_limits(s,cfg,now,frm,sv)
  s.bridge={from=frm,since=now}
  if action.online==true then s.bridge.online=true end  -- a13-137 stage 5 (see py _bridge_started)
  if action.owner_from==true then s.bridge.held=true end
  if flap==nil and type(action.leave)=='string' and action.leave~='' then  -- a13-152: the lossy server is left BEHIND the bridge (see py)
    s.bridge.flap=action.leave
    mark_failed(s,frm,action.leave,now)
  end
  s.brh=s.brh or {}
  s.brh[#s.brh+1]={now,frm,sv}
  if flap~=nil then
    s.bridge.flap=flap
    mark_failed(s,frm,flap,now)
    local prev=s.strikes[flap]
    local n=1
    if prev and now-prev[2]<cfg.strike_forget then n=prev[1]+1 end
    s.strikes[flap]={n,now}
    s.prob[flap]=nil
    local b=block(s,cfg,flap,n,now)
    if b~=nil then s.blocked[flap]=b end
    s.ev[#s.ev+1]={code=C('OWN-BRIDGE-FLAP'),tunnel=frm,server=flap,count=same,window=cfg.bridge_flap_window,rule='bridge_flap'}
  end
  if stable then
    s.bridge.stable=true
    s.ev[#s.ev+1]={code=C('OWN-BRIDGE-BUDGET'),tunnel=frm,used=used,window=cfg.bridge_window,stable=cfg.bridge_stable,rule='bridge_budget'}
  end
end

local function reblock(s,ck,good,now,cfg)
  local out={}
  for _,x in ipairs(ck.servers) do
    if x~=good then
      s.strikes[x]={1,now}
      s.blocked[x]=block(s,cfg,x,1,now)
      out[#out+1]=x
    end
  end
  return out
end

function M.after(st,action,ok,now,cfg,model)  -- a12-88: model scopes the account check (see py)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  local d=action['do']
  if action.optional and action.tunnel~=nil then  -- -73 indep: a return spends its own budget (budget_ret)
    local key=(action.budget=='return' and M.RET_KEY or '')..action.tunnel
    local l=s.opt[key] or {};l[#l+1]=now;s.opt[key]=l
  end
  if d=='server' or d=='restart' then s.att[#s.att+1]=now end  -- stage A (№7)
  if d=='server' or d=='restart' or d=='switch' then s.gen=s.gen+1 end  -- stage A (№18)
  if ok==nil then
    -- a72d O6 (py twin): a just failed, not judged server is skipped for `cool` seconds (no strike, no block)
    if d=='server' and action.failed_now==true and type(action.server)=='string' then cool(s,action.server,now,cfg) end
    return s
  end
  if not ok and action.probe==true and d=='server' then  -- a12-111 F5: a failed bridge probe counts nowhere (see py)
    if type(action.server)=='string' then
      cool(s,action.server,now,cfg)
      if action.diag~=C('OWN-HS-COOKIE') then mark_mute(s,action.tunnel,action.server,now,'psil') end  -- a13-152: the silent bridge counts it (see py)
    end
    return s
  end
  if not ok and action.cold==true and (d=='server' or d=='restart') then  -- a12-102: a cold WAN attempt is no verdict (see py)
    if d=='server' and type(action.server)=='string' then
      cool(s,action.server,now,cfg)
      if type(action.tunnel)=='string' then  -- the walk takes the others first (see py)
        s.cold_at=s.cold_at or {}
        s.cold_at[action.tunnel]=s.cold_at[action.tunnel] or {}
        s.cold_at[action.tunnel][action.server]=now
        if action.hs_fresh~=true and action.diag~=C('OWN-HS-COOKIE') then mark_mute(s,action.tunnel,action.server,now,'psil') end  -- a13-152 (see py)
      end
    elseif d=='restart' and not action.rotate and action.tunnel~=nil then s.restarts[action.tunnel]=now end
    s.ev[#s.ev+1]={code=C('OWN-WAN-COLD'),tunnel=action.tunnel,server=action.server,['do']=d,judged=false}
    return s
  end
  local tid=action.tunnel
  local ck=s.check
  local sk=nil  -- a12-88: the check as it concerns tid (see py)
  if ck~=nil and (model==nil or check_scope(model,ck,tid)) then sk=ck end
  if d=='server' then
    local sid=action.server
    local nopen_now=(s.nopen and select(4,S.decide('clock_no_penalty',{},cfg))=='stop') or (sk~=nil and sk.suspect)
      or (ck~=nil and tid==ck.tunnel and action.check) or action.diag==C('OWN-HS-COOKIE')
    if type(sid)=='string' then tvoid_note(s,sid,ok,now,cfg) end  -- a12-112 H1 (see py)
    if ok or not nopen_now then rank_note(s,sid,ok,action.hs_s) end  -- Nano a73-rank X5 (see py)
    if ok then
      local prev_good=s.good[tid]
      s.fails[tid]=0
      if s.bridge~=nil and s.bridge.from==tid then  -- a12-82 L2: a new server behind the bridge - the proof starts again (see py)
        s.bridge.since=now
        s.bridge.up=nil  -- a12-84 F83-05: the calm window too
        if s.stats[tid]~=nil then s.stats[tid].ok_since=nil end
      end
      s.silent[sid]=nil;s.cool[sid]=nil
      if not action.lane then s.run={} end  -- a12-110 golden3 X4: a lane's success never clears the pair's run (see py)
      s.good[tid]=sid
      local ps=s.psil and s.psil[tid] or nil
      if ps and ps[sid]~=nil then  -- a13-152 (see py)
        ps[sid]=nil
        if next(ps)==nil then s.psil[tid]=nil end
        if next(s.psil)==nil then s.psil=nil end
      end
      local mu=s.mute and s.mute[tid] or nil
      if mu and mu[sid]~=nil then  -- a13-148 (Codex 148 r1 #4): it answered - its old silence never counts again (see py)
        mu[sid]=nil
        if next(mu)==nil then s.mute[tid]=nil end
        if next(s.mute)==nil then s.mute=nil end
      end
      local fa=s.failed_at and s.failed_at[tid] or nil
      if fa and fa[sid]~=nil then  -- a12-72e FIX: it answered - no longer a failed one for the walk
        s.again=s.again or {};s.again[tid]=sid  -- F79-1: a failed one answers again (see py)
        fa[sid]=nil
        if next(fa)==nil then s.failed_at[tid]=nil end
        if next(s.failed_at)==nil then s.failed_at=nil end
      end
      if s.strikes[sid]~=nil then  -- stage A (№16)
        local left=cfg.probation-(tonumber(action.oks) or 0)
        if left<=0 then
          s.strikes[sid]=nil;s.prob[sid]=nil
          s.ev[#s.ev+1]={code=C('OWN-SERVER-TRUSTED'),server=sid}
        else s.prob[sid]=left end
      end
      if ck~=nil and tid==ck.tunnel then  -- Nano a85135b3 X1: only the check tunnel's success ends it
        local ev={code=C('OWN-ACCOUNT-OK'),server=sid}
        if not ck.suspect and action.check and sid==prev_good then ev.blocked=reblock(s,ck,sid,now,cfg) end
        s.ev[#s.ev+1]=ev
        s.check=nil
      end
      return s
    end
    if s.warm~=nil and s.warm.ok~=nil then s.warm.ok[sid]=nil end  -- a real failure outweighs an older background answer
    mark_failed(s,tid,sid,now)  -- a12-72e FIX: slow, cookie, suspect, struck alike
    local silent,diag=action.silent,action.diag
    -- a12-73: the rule clock_no_penalty (off = an unsynchronised clock punishes like a synchronised one, see py)
    if (s.nopen and select(4,S.decide('clock_no_penalty',{},cfg))=='stop') or (sk~=nil and sk.suspect) then
      cool(s,sid,now,cfg)
      if sk~=nil and sk.suspect then sk.n=sk.n+1;sk.next=backoff(cfg,sk.n,now) end
      return s
    end
    if ck~=nil and tid==ck.tunnel and action.check then
      ck.suspect=true;ck.n=0;ck.next=backoff(cfg,0,now)
      cool(s,sid,now,cfg)
      s.ev[#s.ev+1]={code=C('OWN-ACCOUNT-SUSPECT'),server=sid,retry_at=ck.next}
      return s
    end
    if diag==C('OWN-HS-COOKIE') then cool(s,sid,now,cfg);if not action.lane then s.run={} end;return s end  -- golden3 X4 (see py)
    if (diag==C('OWN-HS-SILENT') or diag==C('OWN-HS-OTHER')) and not action.hs_fresh then
      mark_mute(s,tid,sid,now)  -- a13-148 (Codex 148 r2 #1): the counters prove no answer (see py)
    end
    if num(silent) then
      local prev=s.silent[sid]
      local total=((prev and now-prev[2]<cfg.silent_forget) and prev[1] or 0)+silent
      if total<cfg.dead_wait then
        s.silent[sid]={round2(total),now}
        cool(s,sid,now,cfg)
        s.ev[#s.ev+1]={code=C('OWN-SERVER-SLOW'),server=sid,silent=round1(total)}
        return s
      end
      s.silent[sid]=nil
    end
    if diag==nil and not action.hs_fresh then
      mark_mute(s,tid,sid,now)  -- a13-148 (Codex 147 r1 #4 / 148 r1 #3): no counters - only after the slow verdict (see py)
    end
    local prev=s.strikes[sid]
    local n=1
    if prev and now-prev[2]<cfg.strike_forget then n=prev[1]+1 end
    s.strikes[sid]={n,now}
    s.prob[sid]=nil
    s.blocked[sid]=block(s,cfg,sid,n,now)
    -- «other» (the server's own initiations) counts like silence; only a response proves our packets arrive
    if action.lane or action.async then
      -- Nano fix72e p1 X1: a lane / asynchronous repair never feeds the pair's run (see py after)
    elseif diag==nil or diag==C('OWN-HS-SILENT') or diag==C('OWN-HS-OTHER') then
      if not contains(s.run,sid) then s.run[#s.run+1]=sid end
    else s.run={} end
    -- Nano a85135b3 X5: a lane / an asynchronous repair never opens the check
    -- a12-72e FIX (stage V 24.11): never while a server never failed is left in the channel (see py after)
    -- a12-73: ONE decision - ov_stops.may_pause (the rule account_check, see py after)
    if ck==nil and not action.lane and not action.async and (S.may_pause({untried_left=num(action.untried) and action.untried or 0,
      run=#s.run,check_after=cfg.check_after},cfg)) then
      local run={}
      for i,x in ipairs(s.run) do
        run[i]=x;s.blocked[x]=nil;s.strikes[x]=nil;s.silent[x]=nil
      end
      local good=s.good[tid]
      local suspect=good==nil or contains(run,good)
      s.check={servers=run,tunnel=tid,tried=false,suspect=suspect,n=0,t=now,next=suspect and backoff(cfg,0,now) or nil}
      s.run={}
      s.ev[#s.ev+1]={code=C('OWN-ACCOUNT-CHECK'),servers=run,good=good}
      if suspect then s.ev[#s.ev+1]={code=C('OWN-ACCOUNT-SUSPECT'),retry_at=s.check.next} end
    end
  elseif d=='restart' then
    if not action.rotate then s.restarts[tid]=now end  -- a host rotation of an OpenVPN tunnel is no restart
    if ok then
      s.fails[tid]=0
      if ck~=nil and tid==ck.tunnel then  -- Nano a85135b3 X1
        local ev={code=C('OWN-ACCOUNT-OK'),tunnel=tid}
        if action.check and not ck.suspect then ev.blocked=reblock(s,ck,s.good[tid],now,cfg) end
        s.ev[#s.ev+1]=ev
        s.check=nil
      end
    elseif sk~=nil and sk.suspect then  -- a12-88: only its own account grows the pause
      sk.n=sk.n+1;sk.next=backoff(cfg,sk.n,now)
    elseif ck~=nil and action.check and tid==ck.tunnel then  -- the check itself failed: suspected
      ck.suspect=true;ck.n=0;ck.next=backoff(cfg,0,now)
      s.ev[#s.ev+1]={code=C('OWN-ACCOUNT-SUSPECT'),tunnel=tid,retry_at=ck.next}
    end
  elseif d=='switch' and ok==false then
    s.switch_fail[tid]=now+cfg.hold
  elseif d=='switch' and ok and action.lane then  -- a lane moved to its other-protocol member: the pair's clocks stay
    s.switch_fail[tid]=nil
    s.fails[tid]=0
  elseif d=='switch' and ok then
    s.switch_fail[tid]=nil
    s.fails[tid]=0
    s.last_switch=now
    if action.bridge=='start' and type(action.from)=='string' then bridge_started(s,action,now,cfg)  -- Fable a1279 M3; a12-82 L2
    elseif action.bridge=='back' then s.bridge=nil end  -- M7 (see py)
    local ret=s.ret
    if action.code==C('OWN-RETURN-PRIMARY') then ret.back=now
    elseif action.from_primary then
      if ret.back~=nil and now-ret.back<cfg.return_flap then
        ret.after=math.min((ret.after or cfg.return_after)*2,cfg.return_max)
      end
      ret.back=nil
    end
  end
  return s
end

-- Ф3 (budgets per tunnel): nil when tunnel tid may spend one more optional action now, else the time it may
function M.budget_of(st,tid,now,cfg,limit)
  local used={}
  for _,t in ipairs(st.opt[tid] or {}) do if now-t<cfg.budget_window then used[#used+1]=t end end
  if #used<limit then return nil end
  local m=used[1]
  for _,t in ipairs(used) do if t<m then m=t end end
  return m+cfg.budget_window
end

-- a12-82 (Fable -81 L12): the log fields of a pair switch, + bridge=start|back (see py switch_fields)
function M.switch_fields(act,phase)
  local out={{'channel',act.channel},{'to',act.tunnel},{'from',act.from},{'phase',phase}}
  if act.bridge=='start' or act.bridge=='back' then out[#out+1]={'bridge',act.bridge} end
  return out
end

-- Ф3 (A-5) + a12-82 (Fable -81 L8): ov_main runs this action without waiting for its handshake (see py asynchronous)
function M.asynchronous(act)
  -- a12-111 (critic M3): + a step of the main tier behind the reserve (see py)
  return (act.optional==true or act.fresh==true or (act.bridge=='walk' and act.all_dead==false) or act.behind==true) and true or false
end

-- Ф3 (A-5): an action that ran WITHOUT waiting for its handshake: budget spent now, judged by the next ticks
function M.start_pending(st,action,now,cfg)
  local s=M.after(st,action,nil,now,cfg)
  local pdo=(action['do']=='restart' and action.rotate==true) and 'rotate' or action['do']
  if s.held then s.held[action.tunnel]=nil end
  s.pending[action.tunnel]={pdo,action.server or '',now,0,s.gen,action.check==true}  -- Nano X2
  return s
end

-- stage B part 2: the OpenVPN executor of tid is still connecting: the pending clock restarts (see py)
function M.hold_pending(st,tid,now,cfg)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  if s.pending[tid]~=nil then
    s.held=s.held or {}
    if s.held[tid]==nil then s.held[tid]=s.pending[tid][3] end
    if now-s.held[tid]<cfg.hold_max then s.pending[tid][3]=now end
  end
  return s
end

-- stage B part 2: the OpenVPN executor finished the asynchronous action of tid -> s, resolved|nil (see py)
function M.resolve_pending(st,tid,ok,now,cfg,model)
  local s=st_of(st)
  local p=s.pending[tid]
  if p==nil then return s,nil end
  s.pending[tid]=nil
  if s.held then s.held[tid]=nil end
  s=M.after(s,async_action(p[1],tid,p[2],p[4],p[6]),ok,now,cfg,model)  -- a12-88: the model scopes the account check
  return s,{tunnel=tid,['do']=p[1],server=p[2],ok=ok}
end

-- an OpenVPN lane tunnel the executor reports (ov_main ovpn_next): the controller has no list of its hosts
local function ovpn_lane(model,facts,tid)
  local on=type(facts)=='table' and facts.ovpn_next or nil
  if type(on)~='table' or on[tid]==nil then return false end
  for _,e in ipairs(model.openvpn or {}) do
    if type(e)=='table' and e.id==tid and e.kind=='ovpn' then return true end
  end
  return false
end

local function mhost(model,tid)
  local t=by_id(model.tunnels,tid)
  local sv=t and by_id(model.servers,t.active) or nil
  return sv and sv.host or nil
end

-- the lane's next server: the ones the background check found alive first (its own country only), then the list order
-- a12-83 R82-06: old = the servers of an EARLIER failure episode - never skipped, only after every other one of the country (see py)
local function lane_select(model,s,tid,now,cfg,skip,avoid,foreign_ok,old)
  local late=dict(skip)
  for _,k in ipairs(old or {}) do late[k]=now+1 end
  local listed=Mo.order_mode(model,'wg',cfg.server_order)=='list'
  -- a12-111 F6: in the list order the lane goes on AFTER its active (failed) server with the wrap, like the pair (see py sel_list)
  local function sel_list(blocked,oc)
    local sel=Mo.select_server(model,tid,{now=now,blocked=blocked,avoid_hosts=avoid,other_country=oc})
    local t=by_id(model.tunnels or {},tid)
    if listed and t~=nil and sel.code==C('OWN-SERVER-CHANGE') and not sel.other_country then
      local cands=Mo.ranked(model,tid,{now=now,blocked=blocked,avoid_hosts=avoid,after=t.active})
      if #cands>0 and cands[1]~=sel.to then
        local sel2=Mo.select_server(model,tid,{now=now,blocked=blocked,avoid_hosts=avoid,target=cands[1]})
        if sel2.code==C('OWN-SERVER-CHANGE') then return sel2 end
      end
    end
    return sel
  end
  local pin=Mo.pin_of(model,'wg')  -- a12-81
  if pin~=nil then
    local sel=Mo.select_server(model,tid,{now=now,blocked=late,avoid_hosts=avoid,target=pin})
    if sel.code==C('OWN-SERVER-CHANGE') then return sel end
  end
  if cfg.warm=='on' and Mo.order_mode(model,'wg',cfg.server_order)~='list' then
    for _,sid in ipairs(fresh_live(s,now,cfg)) do
      local sel=Mo.select_server(model,tid,{now=now,blocked=late,avoid_hosts=avoid,target=sid})
      if sel.code==C('OWN-SERVER-CHANGE') then return sel end
    end
  end
  if old==nil or #old==0 then
    return sel_list(skip,foreign_ok)
  end
  -- a12-87: the old ones in walk_pick's order - the one failed the longest ago first, the last failed last (see py)
  local failed=failed_recent(s,tid,now,cfg)
  local function old_t(k)
    if failed[k]~=nil then return failed[k] end
    if s.strikes[k]~=nil then return s.strikes[k][2] end
    return 0
  end
  local by_age={}
  for _,k in ipairs(old) do by_age[#by_age+1]=k end
  table.sort(by_age,function(a,b) local ta,tb=old_t(a),old_t(b);if ta~=tb then return ta<tb end;return a<b end)
  local sel
  for _,oc in ipairs(foreign_ok and {false,true} or {false}) do
    sel=sel_list(late,oc)
    if sel.code==C('OWN-SERVER-CHANGE') then return sel end
    for _,k in ipairs(by_age) do
      local sel2=Mo.select_server(model,tid,{now=now,blocked=skip,avoid_hosts=avoid,target=k,other_country=oc})
      if sel2.code==C('OWN-SERVER-CHANGE') then return sel2 end
    end
    sel=sel_list(skip,oc)
    if sel.code==C('OWN-SERVER-CHANGE') then return sel end
  end
  return sel
end
-- a12-87 (stand -86 lanes83 c9): the second stage of a dead lane walks a member of the other protocol that does not answer (see py
-- _lane_member_repair) -> action|nil, member|nil, waiting
local function lane_member_repair(model,s,c,members,probes,now,cfg,skip,foreign_ok,facts,pair_tids)
  local ovnext=type(facts)=='table' and facts.ovpn_next or nil
  for _,m in ipairs(members) do
    if not held_out(c,m) and not (probe_of(probes[m])) and not contains(pair_tids or {},m) then  -- a pair member: the pair's business
      if s.pending[m] then return nil,nil,true end
      if ovpn_lane(model,facts,m) then
        M.ov_probe_req(facts,m)  -- a12-111 probewalk: the dead spare's next untried hosts to the probe
        if ovnext[m]==true then
          return {['do']='server',code=C('OWN-SERVER-CHANGE'),async=true,other_country=false,spare=true},m,false
        end
      elseif by_id(model.tunnels,m)~=nil then
        local sel=lane_select(model,s,m,now,cfg,skip,M.walk_avoid(model,m),foreign_ok)
        if sel.code==C('OWN-SERVER-CHANGE') then
          return {['do']='server',code=sel.other_country and C('OWN-LANE-OTHER-COUNTRY') or C('OWN-SERVER-CHANGE'),
            server=sel.to,async=true,other_country=sel.other_country==true,spare=true},m,false
        end
      end
    end
  end
  return nil,nil,false
end
-- a12-111 lanespare: the n-th wait of the rule ovpn_self_retry for OpenVPN member tid (the fact ovpn_retry, else the rule's own steps
-- capped by ovpn_soft_backoff; the rule off = 0) - see py _spare_wait
local function spare_wait(n,cfg,facts,tid)
  local f=type(facts)=='table' and facts or {}
  local steps=type(f.ovpn_retry)=='table' and f.ovpn_retry[tid] or nil
  local good=type(steps)=='table' and #steps>0
  if good then for _,x in ipairs(steps) do if not num(x) or x<0 then good=false end end end
  if not good then
    local cap=S.val('ovpn_soft_backoff')
    if type(cap)=='table' then local m=cap[1];for _,x in ipairs(cap) do if x>m then m=x end end;cap=m end
    steps={}
    for i,x in ipairs(S.val('ovpn_self_retry')) do steps[i]=math.min(x,cap) end
  end
  return S.next_wait('ovpn_self_retry',n,cfg,steps)
end
-- a12-111 lanespare (stand -110 01.12 07:41, lane c2): the lane's active member is healthy and a spare OpenVPN member is dead - its
-- repair, paced by ovpn_self_retry (s.sprep {tid: {repairs, since}}) -> action|nil, member|nil, note|nil (see py _lane_spare_fix)
local function lane_spare_fix(model,s,members,probes,now,cfg,facts,pair_tids,need)
  local f=type(facts)=='table' and facts or {}
  local ovnext=type(f.ovpn_next)=='table' and f.ovpn_next or {}
  local rec=s.sprep or {}
  local done,a,sp,note=false,nil,nil,nil
  for _,m in ipairs(members) do
    if not contains(pair_tids,m) and ovpn_lane(model,f,m) then
      if (probe_of(probes[m])) or (tonumber(s.fails[m]) or 0)<need then
        rec[m]=nil  -- it answers (or is not judged dead): a later death starts the count anew
      elseif not done then
        done=true
        if not s.pending[m] then  -- (a repair in flight: its job's answer resolves it)
          local r=rec[m]
          if r==nil then r={0,now};rec[m]=r end  -- first seen dead
          local at=r[2]+spare_wait(r[1]+1,cfg,f,m)
          if now<at then
            note={code=C('OWN-OVPN-HOST-PAUSE'),tunnel=m,retry_at=at,rule='ovpn_self_retry'}
          elseif ovnext[m]==true then
            a,sp={['do']='server',code=C('OWN-SERVER-CHANGE'),async=true,other_country=false,spare_fix=true},m
          else
            local w=type(f.ovpn_wait)=='table' and f.ovpn_wait[m] or nil
            if type(w)=='table' and #w==2 and type(w[1])=='string' and num(w[2]) and w[2]>now then
              note={code=w[1],tunnel=m,retry_at=w[2],rule=M.OVPN_WAIT_RULE[w[1]]}
            else
              done=false  -- nothing to try for it now: the next spare
            end
          end
        end
      end
    end
  end
  s.sprep=next(rec)~=nil and rec or nil
  return a,sp,note
end
-- a12-83 R82-06: the servers of lane tunnel `tid` failed or blocked BEFORE its current failure episode (see py _lane_old)
local function lane_old(s,tid,now,cfg)
  local e=episode(s,tid)
  if e==nil then return {} end
  local failed=failed_recent(s,tid,now,cfg)
  local set={}
  for k,v in pairs(failed) do if v<e then set[k]=true end end
  for k,v in pairs(s.blocked) do
    if num(v) and v>now and not (s.strikes[k]~=nil and s.strikes[k][2]>=e) and not (failed[k]~=nil and failed[k]>=e) then set[k]=true end
  end
  return keys(set)
end

-- Ф3: one decision for the LANES after decide() (see py/ov_ctl.decide_lanes: golden rule, OpenVPN lanes, the second stage)
-- a12-110 K110-3: the lane's walk end (VPN-OWN-159 lane=<channel>) in the tick of its move to the other protocol (see py _lane_walk_end)
local function lane_walk_end(s,ch,tid,ov,facts,now,cfg)
  local e={code=C('OWN-WALK-DONE'),tunnel=tid,lane=ch}
  if ov then
    local w=type(facts)=='table' and type(facts.ovpn_wait)=='table' and facts.ovpn_wait[tid] or nil
    if type(w)=='table' and #w==2 and type(w[1])=='string' and num(w[2]) and w[2]>now then e.why=w[1] else e.why=M.ov_end_why(facts,tid) end  -- a12-111: + probe_dead
  else
    local n=0
    for _ in pairs(walk_tried(s,tid,now,cfg)) do n=n+1 end
    e.tried=n
  end
  return e
end

-- a12-110 golden3 H-2: the server a slow / bad-quality signal on WireGuard tunnel tid changes to -> sid | nil (see py signal_target)
function M._fresh_yes(p) return type(p)=='table' and num(p.ready) end  -- a13-153 (see py)
function M.signal_other(model,st,tid,probes,reserve)  -- a13-153; a13-154: + the reserve provider (see py)
  local s=st_of(st)
  for _,c in ipairs(model.channels or {}) do
    if c.role=='pair' and c.active==tid then
      local mem={}
      for _,m in ipairs(c.members or {}) do mem[#mem+1]=m end
      if reserve and type(c.reserve)=='table' then for _,m in ipairs(c.reserve.members or {}) do mem[#mem+1]=m end end
      for _,m in ipairs(mem) do
        local p=probes[m]
        if m~=tid and s.pending[m]==nil and type(p)=='table' and p.ok==true and M._fresh_yes(p) then return true end
      end
      return false
    end
  end
  return false
end
function M.signal_target(model,st,tid,now,cfg)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  local t=by_id(model.tunnels or {},tid)
  if t==nil or (t.kind or 'wg')~='wg' or s.pending[tid]~=nil then return nil end
  local sv=by_id(model.servers or {},t.active)
  local avoid=M.walk_avoid(model,tid)
  if sv~=nil and sv.host and sv.host~='' then avoid[#avoid+1]=sv.host end
  local to=M.walk_pick(model,s,tid,now,cfg,skip_of(s,now,cfg),avoid,false,true,true)
  if to~=nil and to~=t.active then return to end
  return nil
end
-- a12-110 golden3 F9: the OpenVPN lane's untried host only waits for its pacing -> {code, retry_at, rule} | nil (see py _lane_pace_wait)
function M.lane_pace_wait(s,facts,tid,now)
  local f=type(facts)=='table' and facts or {}
  if not (type(f.ovpn_fresh)=='table' and f.ovpn_fresh[tid]==true) then return nil end
  local w=type(f.ovpn_wait)=='table' and f.ovpn_wait[tid] or nil
  if type(w)~='table' or #w~=2 or type(w[1])~='string' or not num(w[2]) or w[2]<=now then return nil end
  local rule=M.OVPN_WAIT_RULE[w[1]]
  if rule==nil or M.PACE_RULES[rule]~=true then return nil end
  local cap=type(f.ovpn_cap)=='table' and f.ovpn_cap[tid] or nil
  local t0=(s.walk_ep or {})[tid]
  if num(cap) and cap>0 and num(t0) and now-t0>=cap then return nil end
  return {w[1],w[2],rule}
end
function M.decide_lanes(model,st,probes,now,cfg,lanes_cfg,wan,facts)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  local lc=type(lanes_cfg)=='table' and lanes_cfg or {}
  local act={['do']='none',code=C('OWN-PLAN-NOOP'),lane=true,notes={}}
  if s.lmove~=nil then  -- Nano D7: the walk record of a removed lane goes (see py)
    local lanes={}
    for _,c in ipairs(model.channels or {}) do if type(c)=='table' and c.role=='lane' and c.id~=nil then lanes[c.id]=true end end
    for k in pairs(s.lmove) do if not lanes[k] then s.lmove[k]=nil end end
    if next(s.lmove)==nil then s.lmove=nil end
  end
  if wan==false or (type(facts)=='table' and facts.late==true) then return act,s end
  local pair_tids={}
  for _,c in ipairs(model.channels or {}) do
    if c.role=='pair' then for _,m in ipairs(c.members or {}) do pair_tids[#pair_tids+1]=m end end
  end
  local skip_nowarm=skip_of(s,now)  -- a12-73: blocks and cooling only (the background «dead» = the rule warm_dead_skip, see py)
  local skip=S.active('warm_dead_skip',cfg) and skip_of(s,now,cfg) or skip_nowarm
  local wdead={}  -- the background «dead» part of skip (see py)
  for k,v in pairs(skip) do if skip_nowarm[k]~=v then wdead[k]=v end end
  local ovnext=type(facts)=='table' and facts.ovpn_next or nil
  probes=type(probes)=='table' and probes or {}
  local function switch_blocked(m) return M.switch_held(s,m,now,cfg) end
  for _,c in ipairs(model.channels or {}) do
    local tid=c.active
    if c.role=='lane' and not contains(pair_tids,tid) then
      local t=by_id(model.tunnels,tid)
      local ov=t==nil and ovpn_lane(model,facts,tid)
      if (t~=nil or ov) and not s.pending[tid] then
        local x=lc[(c.targets or {}).set] or {}
        local ch=(x.character=='normal' or x.character=='stable' or x.character=='fast') and x.character or 'normal'
        local need=cfg.fails_needed+(ch=='stable' and 1 or (ch=='fast' and -1 or 0))
        if need<1 then need=1 end
        if ch=='fast' and need<2 then need=2 end  -- a12-113 A MED-3 (owner 02.12 16:16): «fast» >= 2 (see py)
        local foreign_ok=x.other_country==true and ch~='stable'
        local members={}
        for _,m in ipairs(c.members or {}) do if m~=tid then members[#members+1]=m end end
        local home=(c.members or {tid})[1]
        local avoid={}
        for _,o in ipairs(model.tunnels or {}) do
          if o.id~=tid then local h=mhost(model,o.id);if h then avoid[#avoid+1]=h end end
        end
        local sv=t~=nil and by_id(model.servers,t.active) or nil
        local on_foreign=t~=nil and t.countries~=nil and sv~=nil and not contains(t.countries,sv.country)
        local a,down
        if ov and (tonumber(s.fails[tid]) or 0)>=1 then M.ov_probe_req(facts,tid) end  -- a12-111 probewalk (see py)
        if (tonumber(s.fails[tid]) or 0)>=need then
          -- a12-83 R82-06 (W1): a dead lane is a failure episode too (see py)
          if s.walk_ep==nil then s.walk_ep={} end
          if s.walk_ep[tid]==nil then s.walk_ep[tid]=now end
          if need~=cfg.fails_needed then  -- a12-110 golden3 X2: the lane's own death threshold for prune (see py)
            s.ep_need=s.ep_need or {};s.ep_need[tid]=need
          end
          if cfg.online_strict~=1 and cfg.server_first~='off' and x.other_protocol==true then
            -- a13-137 stage 5 (owner 13.12): a member with a FRESH site «yes» takes the lane at once (see py)
            for _,m in ipairs(members) do
              local p=probes[m]
              if type(p)=='table' and type(p.ready)=='number' and p.ready==p.ready and (probe_of(p)) and M._fresh_answer(probes,m)
                and not switch_blocked(m) and not held_out(c,m) and not contains(pair_tids,m) and not gone_of(model,facts,m) then
                local e=lane_walk_end(s,c.id,tid,ov,facts,now,cfg)  -- a13-137 F10 (see py)
                e.online=true
                s.ev[#s.ev+1]=e
                s.lmove=s.lmove or {};s.lmove[c.id]=tid
                act['do']='switch';act.code=C('OWN-CHANNEL-SWITCH');act.channel=c.id;act.tunnel=m;act.from=tid;act.lane=true;act.online=true
                return act,s
              end
            end
          end
          local pw=nil
          if ov and ovnext[tid]~=true and cfg.server_first~='off' then pw=M.lane_pace_wait(s,facts,tid,now) end
          if pw~=nil then
            -- a12-110 golden3 F9: an OpenVPN lane whose untried host only waits for its pacing holds like the pair (see py)
            act.notes[#act.notes+1]={code=pw[1],channel=c.id,tunnel=tid,retry_at=pw[2],rule=pw[3]}
            down=true
          else
          local old=lane_old(s,tid,now,cfg)
          local lskip_nowarm=M.walk_skip(s,tid,now,true)
          -- a12-92: a server tried in THIS episode is never taken again while another is left, also without a block (see py)
          for k in pairs(walk_tried(s,tid,now,cfg)) do
            if not (num(lskip_nowarm[k]) and lskip_nowarm[k]>now) then lskip_nowarm[k]=now+1 end
          end
          local lskip=lskip_nowarm
          if skip~=skip_nowarm then lskip=dict(lskip_nowarm);for k,v in pairs(wdead) do lskip[k]=v end end
          local last=s.restarts[tid]
          local restart,server
          if cfg.restart=='on' and (last==nil or now-last>=cfg.restart_every) and not gone_of(model,facts,tid) then  -- golden3 N2 (see py)
            restart={['do']='restart',code=C('OWN-TUNNEL-RESTART'),async=true}
          end
          if ov then
            if ovnext[tid]==true then
              server={['do']='server',code=C('OWN-SERVER-CHANGE'),async=true,other_country=false}
            end
          else
            local sel=lane_select(model,s,tid,now,cfg,lskip,avoid,foreign_ok,old)
            if sel.code~=C('OWN-SERVER-CHANGE') and lskip~=lskip_nowarm then
              -- a12-73: the rule warm_dead_skip - a background «dead» server never failed a real attempt: untried, tried last (see py)
              local sk2=lskip_nowarm  -- a12-110 golden3 (decision 7): a verdict younger than walk_fresh stays skipped (see py)
              for k,v in pairs(wdead) do
                if warm_dead_fresh(s,k,now,cfg) then if sk2==lskip_nowarm then sk2=dict(lskip_nowarm) end;sk2[k]=v end
              end
              local sel2=lane_select(model,s,tid,now,cfg,sk2,avoid,foreign_ok,old)
              if sel2.code==C('OWN-SERVER-CHANGE') and (S.decide('warm_dead_skip',{untried=failed_recent(s,tid,now,cfg)[sel2.to]==nil,
                ev=s.ev,extra={tunnel=tid,server=sel2.to}},cfg)) then sel=sel2 end
            end
            if sel.code==C('OWN-SERVER-CHANGE') then
              server={['do']='server',code=sel.other_country and C('OWN-LANE-OTHER-COUNTRY') or C('OWN-SERVER-CHANGE'),
                server=sel.to,async=true,other_country=sel.other_country==true}
            else  -- a13-155: every server failed in this episode, one of them answered the background check since (see py)
              local rx=M.recover_live(model,s,tid,now,cfg)
              -- a recovery a guard holds never keeps the lane from its other protocol below (Codex 155-02, see py)
              local wt=M.budget_of(s,tid,now,cfg,cfg.budget_lane)
              -- the same «untried» as the guards below (Codex 155 r3 #4, see py)
              local lw=rx~=nil and (tonumber(s.fails[tid]) or 0)>=need and walk_tried(s,tid,now,cfg)[rx]==nil
              if rx~=nil and (wt==nil or (S.decide('budget_lane',{untried=lw,wait=wt,ev={}},cfg))) and M.gate(setmetatable({ev={}},{__index=s}),
                {['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=tid,server=rx},now,cfg,facts,lw and 'lane' or false,false,model,tid)~=nil then server={['do']='server',code=C('OWN-SERVER-CHANGE'),server=rx,async=true,other_country=false,recover=true} end
            end
          end
          -- the golden rule (23.11): every server of the lane's channel before a restart of the failed one
          if cfg.server_first=='off' then a=restart or server else a=server end
          local waiting=false
          if a==nil and x.other_protocol==true then  -- the second stage: another protocol, only when the lane allows it
            -- a12-87: before a restart of the failed server, and a member that does not answer is walked itself (see py)
            for _,m in ipairs(members) do
              -- a13-137 C5: the pair's rule - only a FRESH active answer moves the lane (see py)
              if (probe_of(probes[m])) and M._fresh_answer(probes,m) and not switch_blocked(m) and not held_out(c,m) and not contains(pair_tids,m)
                and not gone_of(model,facts,m) then  -- a12-87 Nano n87lane X1; a13-137 F10: never a member the owner takes away (see py)
                s.ev[#s.ev+1]=lane_walk_end(s,c.id,tid,ov,facts,now,cfg)  -- a12-110 K110-3: the lane's walk end BEFORE its 034 (see py)
                act['do']='switch';act.code=C('OWN-CHANNEL-SWITCH');act.channel=c.id;act.tunnel=m;act.from=tid;act.lane=true
                return act,s  -- an emergency like the pair's: no budget, only the hold after a failed move
              end
            end
            local atid
            a,atid,waiting=lane_member_repair(model,s,c,members,probes,now,cfg,skip,foreign_ok,facts,pair_tids)
            if a~=nil then tid=atid end
          end
          if a==nil and not waiting and cfg.server_first~='off' then a=restart end
          if a==nil then
            if not waiting then
              act.notes[#act.notes+1]={code=C('OWN-LANE-DOWN'),channel=c.id,tunnel=tid,retry_at=retry_of(s,now,cfg)}
            end
            down=true
          end
          end
        elseif t~=nil and type(probes[tid])=='table' and M.FORCE_KEYS[probes[tid].force] and (probe_of(probes[tid])) then
          -- a12-110 golden3 H-2: a signal on the working lane = its normal server change (see py)
          local to=M.signal_target(model,s,tid,now,cfg)
          if to~=nil then a={['do']='server',code=C('OWN-SERVER-CHANGE'),server=to,async=false,other_country=false,signal=probes[tid].force} end
        elseif tid~=home and x.other_protocol==true and num(x.return_after) and x.return_after>0 then
          local ph=s.stats[home]
          if ph and ph.ok_since~=nil and now-ph.ok_since>=x.return_after and (probe_of(probes[home])) and (tonumber(s.fails[home]) or 0)<need  -- a13-137 C4
            and not switch_blocked(home) and not held_out(c,home) and not contains(pair_tids,home)
            and not gone_of(model,facts,home) and M._fresh_answer(probes,home) then  -- a12-89; all-variants: a fresh answer (see py)
            act['do']='switch';act.code=C('OWN-LANE-HOME');act.channel=c.id;act.tunnel=home;act.from=tid;act.lane=true
            return act,s
          end
        elseif on_foreign and num(x.return_after) and x.return_after>0 then
          local px=s.stats[tid]
          if px and px.ok_since~=nil and now-px.ok_since>=x.return_after then
            local sel=Mo.select_server(model,tid,{now=now,blocked=skip,avoid_hosts=avoid})
            if sel.code==C('OWN-SERVER-CHANGE') and not sel.other_country then
              a={['do']='server',code=C('OWN-LANE-HOME'),server=sel.to,async=false,home=true}
            end
          end
        end
        local lm=s.lmove and s.lmove[c.id] or nil
        if lm~=nil and (lm==tid or not contains(c.members or {},lm) or contains(pair_tids,lm) or
            ((probe_of(probes[lm])) and (tonumber(s.fails[lm]) or 0)==0)) then
          s.lmove[c.id]=nil  -- a13-137 stage 5: the walked member's walk is over (see py)
          if next(s.lmove)==nil then s.lmove=nil end
          lm=nil
        end
        if a==nil and not down and lm~=nil and (tonumber(s.fails[tid]) or 0)<need and s.pending[lm]==nil and
          by_id(model.tunnels,lm)~=nil and (tonumber(s.fails[lm]) or 0)>=need then
          -- a13-137 stage 5 (owner 13.12): the dead WireGuard member's own servers walked behind the live one (see py)
          local lsk=dict(skip)
          for k in pairs(walk_tried(s,lm,now,cfg)) do
            if not (num(lsk[k]) and lsk[k]>now) then lsk[k]=now+1 end
          end
          local sel=lane_select(model,s,lm,now,cfg,lsk,M.walk_avoid(model,lm),foreign_ok,lane_old(s,lm,now,cfg))
          if sel.code==C('OWN-SERVER-CHANGE') then
            a={['do']='server',code=sel.other_country and C('OWN-LANE-OTHER-COUNTRY') or C('OWN-SERVER-CHANGE'),server=sel.to,async=true,
              other_country=sel.other_country==true,spare=true}
            tid=lm
          end
        end
        if a==nil and not down and (tonumber(s.fails[tid]) or 0)<need then
          -- a12-111 lanespare: a dead spare OpenVPN member of a healthy lane is repaired (see py decide_lanes / _lane_spare_fix)
          local sp,note
          a,sp,note=lane_spare_fix(model,s,members,probes,now,cfg,facts,pair_tids,need)
          if note~=nil then note.channel=c.id;act.notes[#act.notes+1]=note end
          if a~=nil then tid=sp end
        end
        if a~=nil and not down then
          -- a12-72e Ф6 + merge (Nano merge72e p1 X1): only an UNTRIED server of a dead lane bypasses the guards (see py);
          -- a12-73: every guard of ov_stops, the lane budget too
          -- a12-87 (W1, like the pair's walk): «untried» = not failed in THIS failure episode (see py)
          local lane_walk=((tonumber(s.fails[tid]) or 0)>=need or a.spare==true) and a['do']=='server' and
            (a.server==nil or walk_tried(s,tid,now,cfg)[a.server]==nil) and not a.spare_fix  -- a12-111 lanespare: no walk (see py)
          local wait=M.budget_of(s,tid,now,cfg,cfg.budget_lane)
          if wait~=nil and not (S.decide('budget_lane',{untried=lane_walk,wait=wait,ev=s.ev,extra={tunnel=tid,server=a.server}},cfg)) then
            act.notes[#act.notes+1]={code=C('OWN-BUDGET'),channel=c.id,tunnel=tid,retry_at=wait,rule='budget_lane'}
          else
            local held
            a,held=M.gate(s,a,now,cfg,facts,lane_walk and 'lane' or false,false,model,tid)
            if held then
              act.notes[#act.notes+1]={code=held.code,channel=c.id,tunnel=tid,retry_at=held.retry_at,rule=held.rule}
            else
              for k,v in pairs(a) do act[k]=v end
              act.channel=c.id;act.tunnel=tid;act.optional=true
              if a.recover==true then  -- a13-155: paced and voided like the pair's
                s.rcv=s.rcv or {};s.rcv[tid]=now
                s.ttake=s.ttake or {};s.ttake[a.server]=now
              end
              if a.spare_fix then  -- a12-111 lanespare: the next repair waits the next step of ovpn_self_retry (see py)
                local r=(s.sprep or {})[tid]
                s.sprep=s.sprep or {};s.sprep[tid]={(r and r[1] or 0)+1,now}
              end
              if a.signal and t~=nil then mark_failed(s,tid,t.active,now) end  -- a12-110 golden3 H-2 (see py)
              return act,s
            end
          end
        end
      end
    end
  end
  return act,s
end

-- the background check's result of server sid: true = fresh live, false = fresh dead (skipped, no strike, no block),
-- nil = the probe was only STARTED (the storm guard's clock) -> st2 (see py warm_note)
function M.warm_note(st,sid,ok,now,cfg,secs)
  local s=st_of(st)
  s.warm=s.warm or {}
  if ok==true then
    s.warm.ok=s.warm.ok or {};s.warm.ok[sid]=now
    local r=(s.rank or {})[sid]  -- a faster background answer pulls the score half way down (see py warm_note)
    if num(secs) and secs>=0 and r and secs<r[3] then s.rank[sid]={r[1],r[2],math.floor((r[3]+secs)/2*100+0.5)/100} end
    -- a12-82 W1: a background handshake after a failure clears the «known bad» mark (see py warm_note);
    -- a12-110 golden3 (decision 9): never the memory of an OPEN walk (a failure inside its tunnel's open episode, see py)
    local ep=s.walk_ep or {}
    local keep=false
    for tid,x in pairs(s.failed_at or {}) do
      if num(x[sid]) and num(ep[tid]) and x[sid]>=ep[tid] then keep=true
      else
        x[sid]=nil
        if next(x)==nil then s.failed_at[tid]=nil end
      end
    end
    if s.failed_at~=nil and next(s.failed_at)==nil then s.failed_at=nil end
    if not keep then s.blocked[sid]=nil;s.strikes[sid]=nil;s.prob[sid]=nil end
  elseif ok==false then s.warm.fail=s.warm.fail or {};s.warm.fail[sid]=now
  else s.warm.try=s.warm.try or {};s.warm.try[sid]=now end  -- started (or abandoned): not tried again before warm_every
  s.warm.last=now
  return s
end

-- the next spare server to probe in the background -> {tunnel=,server=} | nil (see py warm_pick)
M.RECOVER_PROBE_EVERY=60  -- a13-148 (see py)
local function recover_pick(model,s,now,cfg,w)  -- a13-148 (Codex 148 r1 #1): a blocked server of a dead WireGuard member behind a carrier (see py _recover_pick)
  local need=cfg.fails_needed
  local pair={}  -- a13-155: their search is the pair's own
  for _,c in ipairs(model.channels or {}) do if c.role=='pair' then for _,m in ipairs(c.members or {}) do pair[m]=true end end end
  local best,bk=nil,nil  -- Codex 148 r2 #2: the least recently checked eligible server (see py)
  local function less(k1,k2)
    for i=1,4 do if k1[i]~=k2[i] then return k1[i]<k2[i] end end
    return false
  end
  for _,c in ipairs(model.channels or {}) do
    local a,lane=c.active,c.role=='lane'  -- a13-155: a dead lane's own active tunnel too (see py)
    if ((lane and not pair[a]) or c.role=='pair') and type(a)=='string' and ((tonumber(s.fails[a]) or 0)>=need)==lane then
      for mi,m in ipairs(lane and {a} or c.members or {}) do
        local t=by_id(model.tunnels or {},m)
        if (m~=a or lane) and t~=nil and (t.kind or 'wg')=='wg' and (tonumber(s.fails[m]) or 0)>=need then
          for ri,x in ipairs(Mo.ranked(model,m,{now=now,blocked={},avoid_hosts=M.walk_avoid(model,m)})) do
            local b=s.blocked[x]
            local tv=(s.tvoid or {})[x]
            if x~=t.active and num(b) and b>now and not (tv~=nil and tv[2]>now) then  -- a13-155 (Codex 155-04, see py)
              local last
              for _,v in ipairs({(w.ok or {})[x] or false,(w.fail or {})[x] or false,(w.try or {})[x] or false}) do
                if num(v) and (last==nil or v>last) then last=v end
              end
              if last==nil or now-last>=M.RECOVER_PROBE_EVERY or now<last then
                local fresh=(last==nil or now<last)
                local k={fresh and 0 or 1,fresh and 0 or last,ri,mi}
                if bk==nil or less(k,bk) then bk=k;best={tunnel=m,server=x,recover=true} end
              end
            end
          end
        end
      end
    end
  end
  return best
end
function M.warm_pick(model,st,now,cfg,facts)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  local f=type(facts)=='table' and facts or {}
  if cfg.warm~='on' or cfg.server_first~='on' or f.late==true or f.no_penalty==true then return nil end
  local w=s.warm or {}
  if num(w.last) and now-w.last>=0 and now-w.last<M.WARM_GAP then return nil end
  if s.wan~='up' or next(s.pending)~=nil or s.check~=nil or s.nopen then return nil end
  local sessions=f.sessions
  if not num(sessions) or cfg.account_sessions-cfg.sessions_others-sessions<2 then return nil end
  local rec=recover_pick(model,s,now,cfg,w)  -- a13-148 (Codex 148 r1 #1, see py)
  if rec~=nil then return rec end
  local tiers={}  -- a13-160: the reserve provider's own counters (see py _warm_busy)
  for _,x in pairs(type(st)=='table' and type(st.prov)=='table' and st.prov or {}) do
    if type(x)=='table' and type(x.fails)=='table' then
      tiers[#tiers+1]=x
      if type(x.pending)=='table' and next(x.pending)~=nil then return nil end
    end
  end
  for _,c in ipairs(model.channels or {}) do  -- a13-160: only a repair of what carries waits (see py _warm_busy)
    local n=c.active~=nil and tonumber(s.fails[c.active]) or 0
    for _,x in ipairs(tiers) do n=math.max(n,c.active~=nil and tonumber(x.fails[c.active]) or 0) end
    if n>0 and c.role=='pair' then return nil end
    local t=c.active~=nil and by_id(model.tunnels,c.active) or nil
    if t~=nil and (t.kind or 'wg')=='wg' and n>0 and n<=cfg.fails_needed then return nil end
  end
  for _,t in ipairs(s.att) do if now-t<60 then return nil end end
  local _,every=wcfg(cfg)
  local skip=skip_of(s,now,cfg)
  local seen={}
  for _,c in ipairs(model.channels or {}) do
    local tid=c.active
    local t=by_id(model.tunnels,tid)
    if t~=nil and not contains(seen,tid) and (t.kind or 'wg')=='wg' then
      seen[#seen+1]=tid
      local avoid={}
      for _,o in ipairs(model.tunnels or {}) do
        if o.id~=tid then local h=mhost(model,o.id);if h then avoid[#avoid+1]=h end end
      end
      local chosen={}
      for _=1,math.floor(cfg.warm_best) do
        local blocked=dict(skip)
        for _,x in ipairs(chosen) do blocked[x]=now+1 end
        local sel=Mo.select_server(model,tid,{now=now,blocked=blocked,avoid_hosts=avoid})
        if sel.code~=C('OWN-SERVER-CHANGE') then break end
        chosen[#chosen+1]=sel.to
      end
      for _,sid in ipairs(chosen) do
        local last
        for _,v in ipairs({(w.ok or {})[sid] or false,(w.fail or {})[sid] or false,(w.try or {})[sid] or false}) do
          if num(v) and (last==nil or v>last) then last=v end
        end
        if last==nil or now-last>=every or now<last then return {tunnel=tid,server=sid} end
      end
    end
  end
  return nil
end

-- a12-82 (owner 26.11 «Держать страну»): see py/ov_ctl hold_out / _hold_exhausted / hold_track
function M.hold_out(st)
  local out={}
  for k,v in pairs(type(st)=='table' and type(st.hold)=='table' and st.hold or {}) do
    if type(v)=='table' and num(v.out) then out[k]=(num(v.k) and v.k>=1) and math.floor(v.k) or 1 end
  end
  return out
end
-- a12-83 R82-01: the held country answers without touching the working carrier (see py _hold_home)
local function hold_home(model,s,c,mem,carrier,cc,now,cfg,cur)
  local srv={}
  for _,x in ipairs(model.servers or {}) do if type(x)=='table' then srv[x.id]=x end end
  for _,m in ipairs(mem) do
    local x=s.stats[m] or {}
    local up=m~=carrier and math.floor(s.fails[m] or 0)==0 and x.ok_since~=nil
    local t=by_id(model.tunnels,m)
    if t==nil then
      if up and cur[m]==cc then return true end
    else
      if up and (srv[t.active] or {}).country==cc then return true end
      local tried=failed_recent(s,m,now,cfg)
      local skip=skip_of(s,now)  -- a12-110 golden3 (decision 9): a background answer confirms home even when blocked (see py)
      for _,sid in ipairs(Mo.ranked(model,m,{now=now,blocked={},avoid_hosts=M.walk_avoid(model,m)})) do
        if (srv[sid] or {}).country==cc then
          local w=warm_state(s,sid,now,cfg)
          if w=='live' or (m==carrier and tried[sid]==nil and w~='dead' and not (num(skip[sid]) and skip[sid]>now)) then return true end
        end
      end
    end
  end
  return false
end
M.PACE_RULES={ovpn_login_gap=true,ovpn_unclean_pause=true,ovpn_login_pace=true,ovpn_session_gap=true}  -- a12-95 F95G-01 (see py PACE_RULES); a12-111 sessgap
local function hold_mem(c,carrier,lane,x)
  local mem={carrier}
  for _,m in ipairs(c.members or {}) do if m~=carrier and (not lane or x.other_protocol==true) then mem[#mem+1]=m end end
  return mem
end
local function hold_exhausted(model,s,c,mem,now,cfg,f)
  local nx=type(f.ovpn_next)=='table' and f.ovpn_next or {}
  local wt=type(f.ovpn_wait)=='table' and f.ovpn_wait or {}
  local un=type(f.ovpn_untried)=='table' and f.ovpn_untried or {}
  for _,m in ipairs(mem) do
    if s.pending[m]~=nil then return false end
    local x=s.stats[m] or {}
    if m~=c.active and not held_out(c,m) and math.floor(s.fails[m] or 0)==0 and x.ok_since~=nil then return false end
    if by_id(model.tunnels,m)~=nil then  -- Nano n82hold X3: the SAME candidates as the walk (see py)
      if M.walk_pick(model,s,m,now,cfg,M.walk_skip(s,m,now,true),M.walk_avoid(model,m),true,true)~=nil then return false end
    elseif un[m]~=false and (nx[m]==true or (type(wt[m])=='table' and #wt[m]==2 and M.PACE_RULES[M.OVPN_WAIT_RULE[wt[m][1]] or '']==true)) then
      return false  -- a13-150 F13 (see py)
    end
  end
  return true
end
local function hold_done(model,s,rs,c,mem,now,cfg,f,cc,out)  -- a13-150 F2 (see py _hold_done)
  if rs==nil then return hold_exhausted(model,s,c,mem,now,cfg,f) end
  if not hold_exhausted(model,s,c,c.members or {},now,cfg,f) then return false end
  local rmem=c.reserve.members
  if out then return hold_exhausted(model,rs,c,rmem,now,cfg,f) end
  local cur=type(f.ovpn_country)=='table' and f.ovpn_country or {}
  local wg,home,tun,away,list={},{},{},{},{}
  for i,t in ipairs(model.tunnels or {}) do
    if contains(rmem,t.id) then
      wg[t.id]=(by_id(model.servers,t.active) or {}).country or ''
      local t2={}
      for k,v in pairs(t) do t2[k]=v end
      t2.countries={cc};t=t2
    end
    tun[i]=t
  end
  for _,e in ipairs(model.openvpn or {}) do
    if type(e)=='table' and type(e.countries)=='table' and #e.countries==1 and e.countries[1]==cc then home[e.id]=true end
  end
  for _,m in ipairs(rmem) do
    if (wg[m] or cur[m])~=cc then away[#away+1]=m end
    if wg[m] or home[m] then list[#list+1]=m end
  end
  local m2,c2={},{}
  for k,v in pairs(model) do m2[k]=v end
  for k,v in pairs(c) do c2[k]=v end
  m2.tunnels=tun;c2.hold_out=away
  return hold_exhausted(m2,rs,c2,list,now,cfg,f)
end
function M.hold_track(model,st,now,wan,cfg,lanes_cfg,facts)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  local f=type(facts)=='table' and facts or {}
  local cur=type(f.ovpn_country)=='table' and f.ovpn_country or {}
  local lc=type(lanes_cfg)=='table' and lanes_cfg or {}
  local rec=s.hold or {}
  local keep,any={},false
  for _,c in ipairs(model.channels or {}) do
    local h=Mo.hold_of(c)
    if h~=nil then
      local r0=rec[c.id]
      local r
      if type(r0)=='table' and r0.cc==h.country then r={};for k,v in pairs(r0) do r[k]=v end else r={cc=h.country} end
      if wan==false then
        if num(r.since) and not num(r.wd) then r.wd=now end
      elseif f.late~=true then
        if num(r.wd) then r.pz=(r.pz or 0)+math.max(0,now-r.wd);r.wd=nil end
        local lane=c.role=='lane'
        local x=lane and lc[(c.targets or {}).set] or nil
        x=type(x)=='table' and x or {}
        local ch=(x.character=='normal' or x.character=='stable' or x.character=='fast') and x.character or 'normal'
        local d=0
        if lane then d=(ch=='stable') and 1 or ((ch=='fast') and -1 or 0) end
        local need=math.max((lane and ch=='fast') and 2 or 1,cfg.fails_needed+d)  -- a12-113 A MED-3: «fast» >= 2 (see py)
        local carrier=c.active
        if lane and ch=='stable' then  -- the character «Стабильная» never leaves its country (see py)
          local h2={};for k2,v in pairs(h) do h2[k2]=v end;h2.leave=false;h=h2
        end
        local function ev(code,extra)
          local e={code=C(code),channel=c.id,country=h.country}
          for k,v in pairs(extra or {}) do e[k]=v end
          s.ev[#s.ev+1]=e
        end
        -- a13-150 F1 / F2 / F11: the carrier judged by its own tier; neither dead nor proven alive = nothing changes (see py)
        local onres=not lane and type(c.reserve)=='table' and contains(c.reserve.members,carrier)
        local rs=onres and st_of(type(s.prov)=='table' and s.prov.rst or nil) or nil
        local t0=rs or s
        local proven=num((t0.stats[carrier] or {}).ok_since) and (t0.pas or {})[carrier]==nil and t0.pending[carrier]==nil
        local open=false
        for _,k in ipairs({'since','pz','wd','out','away','k','hw'}) do if num(r[k]) then open=true end end
        local down=math.floor(t0.fails[carrier] or 0)>=need
        if down or (not proven and num((t0.walk_ep or {})[carrier])) then
          if down then r.away=nil;r.hw=nil end
          if not num(r.since) then
            if hold_done(model,s,rs,c,hold_mem(c,carrier,lane,x),now,cfg,f,h.country,num(r.out)) then
              r.since=now;r.pz=0
              ev('OWN-HOLD-WAIT',h.leave and {minutes=h.after} or nil)
            end
          end
          local lo=Mo.leave_order(model,c)
          if not h.leave then
            r.out=nil;r.k=nil
          elseif num(r.since) and not num(r.out) and now-r.since-(r.pz or 0)>=h.after*60 then
            r.out=now;r.k=1
            ev('OWN-HOLD-LEFT',{minutes=h.after,to=lo[1] or 'any'})
          elseif num(r.out) and r.out<now and (r.k or 1)<#lo and hold_done(model,s,rs,c,hold_mem(c,carrier,lane,x),now,cfg,f,h.country,true) then
            r.k=math.floor(r.k or 1)+1  -- the countries let so far are exhausted too: the next one of the list (see py)
            ev('OWN-HOLD-LEFT',{minutes=h.after,to=lo[r.k]})
          end
        elseif proven or not open then
          local t=by_id(model.tunnels,carrier)
          local cc
          if t~=nil then local sv=by_id(model.servers,t.active);cc=sv and sv.country or nil else cc=cur[carrier] end
          if cc==h.country then
            if num(r.since) or num(r.out) or num(r.away) then ev('OWN-HOLD-BACK') end
            r={cc=h.country}
          else
            r.since=nil;r.pz=nil
            if not num(r.away) then r.away=now end
            local ra  -- Nano n82hold X2: a lane without its own return_after keeps none (never the pair's value; = py)
            if lane then ra=x.return_after else ra=cfg.return_after end
            local due=num(r.out) and num(ra) and ra>0 and now-r.away>=ra and not onres
            if due and h.leave and not hold_home(model,s,c,hold_mem(c,carrier,lane,x),carrier,h.country,now,cfg,cur) then
              -- a12-83 R82-01: nobody at home is confirmed alive - the leave stays, VPN-OWN-260 once (see py)
              if not num(r.hw) then r.hw=now;ev('OWN-HOLD-HOME-DEAD',{seconds=math.floor(now-r.away)}) end
            elseif num(r.out) and (not h.leave or due) then
              r.out=nil;r.k=nil;r.hw=nil
            end
          end
        end
      end
      local n=0
      for _ in pairs(r) do n=n+1 end
      if n>1 then keep[c.id]=r;any=true end
    end
  end
  s.hold=any and keep or nil
  return s
end

function M.blocked_for(st,sid,now)
  local u=st_of(st).blocked[sid]
  if num(u) and u>now then return u-now end
  return 0
end

function M.prune(st,now,cfg)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  local b={}
  for k,v in pairs(s.blocked) do if num(v) and v>now then b[k]=v end end
  s.blocked=b
  local k2={}
  for k,v in pairs(s.strikes) do if now-v[2]<cfg.strike_forget then k2[k]=v end end
  s.strikes=k2
  local o={}
  for k,v in pairs(s.opt) do
    local l={};for _,t in ipairs(v) do if now-t<cfg.budget_window then l[#l+1]=t end end
    if #l>0 then o[k]=l end
  end
  s.opt=o
  local f={}
  for k,v in pairs(s.switch_fail) do if v>now then f[k]=v end end
  s.switch_fail=f
  local cool,silent,prob,att={},{},{},{}
  for k,v in pairs(s.cool) do if v>now then cool[k]=v end end
  for k,v in pairs(s.silent) do if now-v[2]<cfg.silent_forget then silent[k]=v end end
  for k,v in pairs(s.prob) do if s.strikes[k]~=nil then prob[k]=v end end
  local cd={}
  for k,v in pairs(s.cdead) do if v<=now then cd[k]=v end end
  s.cdead=cd
  for _,t in ipairs(s.att) do if now-t<60 then att[#att+1]=t end end
  s.cool,s.silent,s.prob,s.att=cool,silent,prob,att
  if s.failed_at~=nil then  -- a12-72e FIX: failures older than failed_memory are forgotten
    local fa={}
    for tid,x in pairs(s.failed_at) do
      local y={}
      for k,v in pairs(x) do if now-v>=0 and now-v<cfg.failed_memory then y[k]=v end end
      if next(y)~=nil then fa[tid]=y end
    end
    s.failed_at=next(fa)~=nil and fa or nil
  end
  if s.warm~=nil then  -- the background check's memory: answers older than twice the window are forgotten
    local keep=2*wcfg(cfg)
    for _,k in ipairs({'ok','fail','try'}) do
      local x={}
      for a,b in pairs(s.warm[k] or {}) do if now-b>=0 and now-b<keep then x[a]=b end end
      if next(x)~=nil then s.warm[k]=x else s.warm[k]=nil end
    end
    if num(s.warm.last) and not (now-s.warm.last>=0 and now-s.warm.last<keep) then s.warm.last=nil end
    if next(s.warm)==nil then s.warm=nil end
  end
  if num(s.bridge_end) and not (now-s.bridge_end>=0 and now-s.bridge_end<cfg.walk_fresh) then s.bridge_end=nil end  -- a12-95 (see py)
  if s.walk_ep~=nil then  -- a12-82 W1 (see py prune)
    local we={}
    local ek=s.ep_keep or {}
    local en=s.ep_need or {}  -- a12-110 golden3 X2: «dead» by the tunnel's own threshold (see py)
    for k,v in pairs(s.walk_ep) do  -- a12-95 F95G-02: kept while its member is dead; a12-96: or while its keep runs (see py)
      if now-v>=0 and (now-v<cfg.failed_memory or (tonumber(s.fails[k]) or 0)>=(en[k] or cfg.fails_needed) or (num(ek[k]) and ek[k]>now)) then we[k]=v end
    end
    s.walk_ep=next(we)~=nil and we or nil
  end
  if s.ep_need~=nil then  -- a12-110 golden3 X2: a threshold only with its episode (see py)
    local en={}
    for k,v in pairs(s.ep_need) do if (s.walk_ep or {})[k]~=nil then en[k]=v end end
    s.ep_need=next(en)~=nil and en or nil
  end
  if s.ep_keep~=nil then  -- a12-96: a keep ends with its time or with its episode (see py)
    local ek={}
    for k,v in pairs(s.ep_keep) do if v>now and (s.walk_ep or {})[k]~=nil then ek[k]=v end end
    s.ep_keep=next(ek)~=nil and ek or nil
  end
  if s.ep_ans~=nil then  -- a12-96 OG2-06: only inside its episode (see py)
    local ea={}
    for k,v in pairs(s.ep_ans) do if (s.walk_ep or {})[k]~=nil then ea[k]=v end end
    s.ep_ans=next(ea)~=nil and ea or nil
  end
  if s.tvoid~=nil then  -- a12-112 H1: remembered failed_memory s after it ended (see py)
    local tv={}
    for k,v in pairs(s.tvoid) do if now-v[2]<cfg.failed_memory then tv[k]=v end end
    s.tvoid=next(tv)~=nil and tv or nil
  end
  if s.ttake~=nil then  -- a12-112 F3: as long as the walk memory (see py)
    local tk={}
    for k,v in pairs(s.ttake) do if now-v>=0 and now-v<cfg.failed_memory then tk[k]=v end end
    s.ttake=next(tk)~=nil and tk or nil
  end
  if s.sprep~=nil then  -- a12-111 lanespare: ends with the spare's death (see py)
    local sp={}
    for k,v in pairs(s.sprep) do if (tonumber(s.fails[k]) or 0)>0 then sp[k]=v end end
    s.sprep=next(sp)~=nil and sp or nil
  end
  if s.brh~=nil then  -- a12-82 L2: the bridge history only as long as a window needs it (see py)
    local keep=math.max(cfg.bridge_window,cfg.bridge_flap_window)
    local bh={}
    for _,x in ipairs(s.brh) do if now-x[1]>=0 and now-x[1]<keep then bh[#bh+1]=x end end
    s.brh=#bh>0 and bh or nil
  end
  if s.check~=nil and not s.check.suspect and now-s.check.t>=cfg.silent_forget then s.check=nil  -- never ran
  elseif s.check~=nil and s.check.suspect and now-s.check.t>=cfg.strike_forget then s.check=nil end  -- Nano X5
  return s
end

M._skip,M._lane_select,M._mark_failed,M._host,M.warm_state=skip_of,lane_select,mark_failed,mhost,warm_state  -- a12-81: ov_servers.view

-- a12-81: the owner took away the server a tunnel stands on - the normal change (see py/ov_ctl.decide_leave)
-- the member a leaving tunnel's channel moves to, make-before-break -> channel, member | nil (see py _leave_member)
local function leave_member(model,mine,tid,probes,s,now,cfg,lanes_cfg,gone)
  for _,c in ipairs(mine) do
    local x=type(lanes_cfg)=='table' and lanes_cfg[(c.targets or {}).set] or nil
    x=type(x)=='table' and x or {}
    if not (c.role=='lane' and x.other_protocol~=true and Mo.member_live(model,c,tid)) then
      for _,m in ipairs(c.members or {}) do
        local u=s.switch_fail[m]
        if m~=tid and probe_of(probes[m])==true and M._fresh_answer(probes,m) and not (num(u) and u>now and S.active('switch_hold',cfg))  -- a13-137 C5
          and not held_out(c,m) and not gone_of(model,{gone=gone},m) then  -- a12-89: never onto a leaving member
          return c,m
        end
      end
    end
  end
  return nil,nil
end
function M.decide_leave(model,st,probes,now,cfg,lanes_cfg,wan,facts,gone)
  cfg=cfg_of(cfg)
  local s=st_of(st)
  local f=type(facts)=='table' and facts or {}
  probes=type(probes)=='table' and probes or {}
  local act={['do']='none',code=C('OWN-PLAN-NOOP'),leave=true,notes={}}
  gone=type(gone)=='table' and gone or {}
  local gone_all=gone  -- a12-89: every leaving tunnel (the bridge narrows `gone` below), never a target of the leave
  local br=s.bridge
  if br~=nil then gone=contains(gone,br.from) and {br.from} or {} end  -- only the walked member itself, behind the bridge (see py)
  if wan==false or f.late==true or #gone==0 then return act,s end
  local chans=model.channels or {}
  local first,order={},{}
  for _,c in ipairs(chans) do if c.role=='pair' then first[#first+1]=c.active end end
  for _,x in ipairs(first) do if contains(gone,x) then order[#order+1]=x end end
  for _,x in ipairs(gone) do if not contains(first,x) then order[#order+1]=x end end
  for _,tid in ipairs(order) do
    local mine,member={},false
    for _,c in ipairs(chans) do
      if c.active==tid then mine[#mine+1]=c end
      if contains(c.members,tid) then member=true end
    end
    if s.pending[tid]==nil and (#mine>0 or member) then
      local ov=false
      for _,e in ipairs(I.ov_entries(model)) do if e.id==tid then ov=true end end
      local a
      if ov then
        if type(f.ovpn_next)=='table' and f.ovpn_next[tid]==true then
          a={['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=tid}
        end
      else
        local avoid={}
        for _,o in ipairs(model.tunnels) do if o.id~=tid then local h=mhost(model,o.id);if h then avoid[#avoid+1]=h end end end
        local to=M.walk_pick(model,s,tid,now,cfg,skip_of(s,now),avoid,false,#mine>0,true)  -- a12-98: live first (see py)
        if to~=nil then a={['do']='server',code=C('OWN-SERVER-CHANGE'),tunnel=tid,server=to} end
        local lane
        for _,c in ipairs(mine) do if lane==nil and c.role=='lane' then lane=c end end
        local x=lane~=nil and type(lanes_cfg)=='table' and lanes_cfg[(lane.targets or {}).set] or nil
        if a==nil and type(x)=='table' and x.other_country==true and x.character~='stable' then
          -- nothing left at home and the lane may use another country (see py)
          local blocked=skip_of(s,now)
          for k in pairs(failed_recent(s,tid,now,cfg)) do blocked[k]=now+1 end
          local sel=Mo.select_server(model,tid,{now=now,blocked=blocked,avoid_hosts=avoid,other_country=true})
          if sel.code==C('OWN-SERVER-CHANGE') then
            a={['do']='server',code=sel.other_country and C('OWN-LANE-OTHER-COUNTRY') or C('OWN-SERVER-CHANGE'),tunnel=tid,server=sel.to,
              other_country=sel.other_country==true}
          end
        end
      end
      if a~=nil and ov and br==nil and cfg.bridge=='on' and #mine>0 and mine[1].role=='pair' then
        for _,m in ipairs(mine[1].members or {}) do
          local u=s.switch_fail[m]
          if m~=tid and probe_of(probes[m])==true and M._fresh_answer(probes,m) and not (num(u) and u>now and S.active('switch_hold',cfg))  -- a13-137 C5
            and not held_out(mine[1],m) and not gone_of(model,{gone=gone_all},m) then  -- a12-91 (Nano n89laneoff X1)
            act['do']='switch';act.code=C('OWN-BRIDGE');act.channel=mine[1].id;act.tunnel=m;act.from=tid;act.lane=false
            act.from_primary=mine[1].primary==tid;act.bridge='start'
            return act,s
          end
        end
      end
      if a~=nil and ov and #mine>0 and held_out(mine[1],tid) then
        -- a12-83 R82-01: the OpenVPN carrier outside its held country, no bridge: a member answering at home takes the channel (see py)
        local _c,lm=leave_member(model,mine,tid,probes,s,now,cfg,lanes_cfg,gone_all)
        if lm~=nil then a=nil end
      end
      if a~=nil then
        local held
        a,held=M.gate(s,a,now,cfg,f,false,false,model)
        if held~=nil then
          act.notes[#act.notes+1]={code=held.code,tunnel=tid,retry_at=held.retry_at,rule=held.rule}
        else
          if br~=nil and s.stats[tid]~=nil then s.stats[tid].ok_since=nil end  -- the proof of the way back: the NEW host only
          if br~=nil then br.up=nil end  -- a12-84 F83-05: the calm window too
          a.channel=#mine>0 and mine[1].id or nil
          a.async=true;a.wait=#mine>0;a.all_dead=false
          for k,v in pairs(a) do act[k]=v end
          return act,s
        end
      else
        local c,m=leave_member(model,mine,tid,probes,s,now,cfg,lanes_cfg,gone_all)
        if m~=nil then
          act['do']='switch';act.code=C('OWN-CHANNEL-SWITCH');act.channel=c.id;act.tunnel=m;act.from=tid
          act.lane=c.role=='lane';act.from_primary=c.primary==tid
          return act,s
        end
        -- a12-89 (Fable -88 F88-01): no server to change to now - said, never silent (VPN-OWN-013 leave=true; see py)
        act.notes[#act.notes+1]={code=C('OWN-SERVER-EXHAUSTED'),tunnel=tid,retry_at=retry_of(s,now)}
      end
    end
  end
  return act,s
end

M._carry_held=carry_held  -- a13-155: ov_provctl (a dead reserve, the main carrier without its session)
M._fresh_live=fresh_live
M._st,M._walk_tried=st_of,walk_tried  -- a12-111: ov_provctl (exhausted)
return M
