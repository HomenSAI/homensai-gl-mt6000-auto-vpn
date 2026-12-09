-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-11 OWN EARLY CARRY at tunnel-up (owner 12.11.2026; measured alpha12-10: tunnel up ~71 s, GL's vendor worker busy until
-- ~96-144 s, LAN internet only at ~170 s). Attached to pair by pair.lua (pair.own_*); Python twin: pair_own.py (entry points in pair_auto).
-- The first pair tunnel netifd reports up AND that passes ONE quick probe through itself (backend.recheck(id,1)) carries the LAN by OUR
-- OWN volatile pieces (backend.own_install): no rtp2.sh, no vendor lock, never a WAN route, nothing for IPv6. Handed to GL (own pieces
-- removed) only after GL's path for the carried channel is verified twice OWN_READY_HOLD s apart (backend.own_ready + the stock graph
-- backend.carry_view routing the carrier first; one carry_swap when not) and verified again right before the removal. Removed on Stop /
-- Auto off / mode / session, after OWN_FAILS failed probes (the other tunnel when it passes, else nothing) and as a leftover at every
-- service start. a12-20 (owner 12.11.2026: once online never interrupted again): our table 5100 only (default dev + blackhole), the
-- read-first repair at every check, a failed probe moves make-before-break or keeps the carry (never released to nothing), no hand-off
-- before this boot's session begins, the begin never releases, SESSION-GL only after GL's path is proven for the LAN. The RAM marker (fast-carry.json: own, dev, own_at, handed_at, stay) is written BEFORE every kernel change.
-- stay: a carry on the pair's primary while the journal is held on the reserve - never moved back to the reserve (carry_back STAY).
-- a12-21: with a settled journal the first placement no longer waits for the probe (place_first: placed, then probed through the
-- tunnel); SESSION-GL releases only while GL routes the LAN by the carrier itself, else the carry first follows GL (follow_gl).
local P={}
function P.attach(M,h)
  local canon=require('canon')
  local NULL,num,code_of,log=h.null,h.num,h.code,h.log
  M.OWN_CHECK_EVERY=5
  M.OWN_READY_HOLD=5
  M.OWN_FAILS=2
  -- a12-17 (plug 12.11.2026 alpha12-15 P10: the 240 s bound released the carry at ~310 s uptime while the session was HELD
  -- KERNEL-POLICY-UNVERIFIED ~9 min -> 533 s LAN gap): a safety ceiling only (Python: pair_own.OWN_SESSION_CEILING)
  M.OWN_SESSION_CEILING=3600
  -- a12-20 (owner 12.11.2026: once online after a power cut the LAN client is never interrupted again; plug alpha12-18 P2 x3: gaps
  -- 7-13 s after 'own carry handed to GL', right before the resumed session's begin): no hand-off before this boot's session begins,
  -- bounded from own_at (Python: pair_own.OWN_BEGIN_WAIT)
  M.OWN_BEGIN_WAIT=300
  -- a12-22 review D2: SESSION-GL waits for a pending boot rebuild at most this long from the first pending pass (rebuild_kept) or the
  -- last rebuild try, whichever is later (a rebuild never needed is never tried). Python: pair_own.OWN_REBUILD_WAIT
  M.OWN_REBUILD_WAIT=45
  -- a12-24 (plug alpha12-23 P3, power cut in RESTORING: the boot cleanup returned to the primary and ended the old session STOPPED at
  -- 244.2 s, SESSION-GL released the carry at 244.3 s because the session mark of the refused boot handover (101 s) said 'a session
  -- began'; the resumed Start's begin() then found no carry and armed the self-releasing LAN-wide block for its client waits: the LAN
  -- client had no internet 252.7-260.4 s). SESSION-GL now releases only while the session of this boot is RUNNING and no switch of it is
  -- live; between sessions (STARTING / STOPPING / STOPPED) the carry stays and begin() keeps the guard VPN-only (own_vpn_guard). The
  -- hold (OWN_READY_HOLD) restarts after it. Bounded by OWN_BEGIN_WAIT from the first such pass (between_kept), then the rules as
  -- before. Python: pair_own.OWN_BETWEEN
  -- review G2: FAILED too - the boot resume presses Start again after a failed one (boot_resume start_failed, BACKOFF), and that
  -- begin() would arm the LAN-wide block without a carry; a FAILED that stays is released after OWN_BEGIN_WAIT as any other
  M.OWN_BETWEEN={STARTING=true,STOPPING=true,STOPPED=true,FAILED=true}
  -- a12-24 (plug alpha12-23 P2: the own carry on OpenVPN stopped carrying ~5 s after wgclient1's ifup (GL's hotplug: firewall reload,
  -- rtp2.sh interface_status_change, conntrack clean), the 5 s check cadence + OWN_FAILS noticed it only ~8.5 s later): the carrier is
  -- probed at every pass (at most every OWN_EVENT_EVERY s) after one failed probe and while a pair tunnel came up less than
  -- OWN_EVENT_WINDOW s ago (netifd uptime). Python: pair_own.OWN_EVENT_WINDOW / OWN_EVENT_EVERY
  M.OWN_EVENT_WINDOW=30
  M.OWN_EVENT_EVERY=1
  -- a12-24 review E1: OWN_FAILS failed probes move the carry only when they span at least OWN_FAIL_SPAN s (failed_since: the first
  -- failure of the run), so two probes 1 s apart inside one GL ifup blip (firewall reload, conntrack clean) never move it and reset
  -- the LAN flows; the 5 s cadence spans it anyway. E2: the netifd uptime of the pair is read at most every OWN_UPTIME_EVERY s.
  -- Python: pair_own.OWN_FAIL_SPAN / OWN_UPTIME_EVERY
  M.OWN_FAIL_SPAN=3
  M.OWN_UPTIME_EVERY=2
  local function active(marker) return type(marker)=='table' and marker.own==true end
  local function held(phase) return phase=='COMMITTED' or phase=='HELD-ON-RESERVE' end
  local function row(marker,fields)
    local out=canon.object({})
    if type(marker)=='table' then for key,item in pairs(marker) do out[key]=item end end
    for key,item in pairs(fields) do if item==NULL then out[key]=nil else out[key]=item end end
    return out
  end
  function M.own_gate(env)
    local B=env.backend
    if B.carry_platform()~=true then return 'BOOT-CARRY-PLATFORM' end
    if M.boot_mode(B.policy().settings)~='fast' then return 'MODE' end
    local wok,wanted=pcall(require('boot_resume').wanted,function(p) return env.run.fs.read(p) end,env.persist)
    if not wok or wanted~=true then return 'BOOT-CARRY-NOT-WANTED' end
    -- a12-11 (MT3000 11.11.2026 calm power cut, LAN internet only at ~215 s): a session of this boot no longer blocks the own carry;
    -- it stays until GL's path is verified (hand-off); own_session_release keeps it while that path is not ready. Python: pair_own.own_gate
    local jok,phase,journal=M.carry_journal_phase(env)
    if not jok then return 'JOURNAL' end
    -- boot-B/P2: the boot rollback of a switch cut by the power (its RAM mark of this boot and this tx) carries the LAN first;
    -- a live switch (no mark, another tx) never. Python: pair_own.own_gate
    if M.ROLLBACK_PHASE[phase]==true and M.carry_rollback_live(env,journal) then return nil,phase,journal end
    if phase~=nil and phase~='ROLLED-BACK' and not held(phase) then return 'JOURNAL' end
    return nil,phase,journal
  end
  function M.own_release(env,marker,reason,final)
    local ok,removed=pcall(env.backend.own_remove)
    if not ok or removed~=true then log(env,'fast boot: own carry removal failed ('..tostring(reason)..')');return false end
    local at=env.run.clock()
    if active(marker) then
      M.carry_store(env,row(marker,{own=false,swapped=false,done=final==true,released=reason,own_removed_at=canon.float(at)}))
    end
    log(env,'fast boot: own carry removed ('..tostring(reason)..') at '..tostring(math.floor(at))..' s')
    return true
  end
  -- a12-19 C (plug 12.11.2026 alpha12-18 P10/P9: the own carry on OpenVPN, the client's first HTTPS ~29 s after it, ~12 s on
  -- WireGuard): with both pair tunnels up WireGuard is tried first; on the first placement an OpenVPN tunnel up for less than
  -- OWN_WG_GRACE s (netifd uptime, backend.tunnel_uptime; unknown = no wait) waits for a WireGuard member that is not up yet. Owner
  -- rule 11.11 (any first VPN) after the grace. Only with a settled journal (none / ROLLED-BACK); a held reserve or a boot rollback keeps
  -- the saved order as before. Python: pair_own._pick
  -- a12-39 (owner decision 16.11.2026): 8 -> 5 s (plug cycles -28...-36: WireGuard within 4 s of OpenVPN in 48 boots, 5.6-8.8 s in 4,
  -- 55-62 s in 25 where OpenVPN carried after the wait anyway). Python twin: pair_own.OWN_WG_GRACE
  M.OWN_WG_GRACE=5
  local function wireguard(m) return type(m)=='table' and type(m.interface)=='string' and string.sub(m.interface,1,8)=='wgclient' end
  local function young(B,m)
    if type(B.tunnel_uptime)~='function' then return false end
    local ok,age=pcall(B.tunnel_uptime,m)
    return ok and type(age)=='number' and age>=0 and age<M.OWN_WG_GRACE
  end
  local function settled(phase) return phase==nil or phase=='ROLLED-BACK' end
  -- a12-21: the members netifd reports up (skip excluded) in the try order. WireGuard goes first when prefer; {} while a young
  -- OpenVPN tunnel waits for WireGuard (OWN_WG_GRACE, first placement only). No probe. Python: pair_own._order
  local function try_order(env,members,skip,prefer)
    local B=env.backend
    local up,upid={},{}
    for _,m in ipairs(members) do
      if m.id~=skip and B.tunnel_up(m)==true then up[#up+1]=m;upid[m.id]=true end
    end
    local wg_up=false
    for _,m in ipairs(up) do if wireguard(m) then wg_up=true end end
    if prefer==true and skip==nil and #up>0 and not wg_up then
      local waiting=false
      for _,m in ipairs(members) do if wireguard(m) and not upid[m.id] then waiting=true end end
      if waiting then for _,m in ipairs(up) do if young(B,m) then return {} end end end
    end
    if prefer~=true then return up end
    local order={}
    for _,m in ipairs(up) do if wireguard(m) then order[#order+1]=m end end
    for _,m in ipairs(up) do if not wireguard(m) then order[#order+1]=m end end
    return order
  end
  local function pick(env,members,skip,prefer)
    local B=env.backend
    for _,m in ipairs(try_order(env,members,skip,prefer)) do
      if B.recheck(m.id,M.EARLY_PROBE_SECONDS)==true then
        local dev=B.tunnel_device(m)
        if type(dev)=='string' and dev~='' then return m,dev end
      end
    end
    return nil,nil
  end
  -- a12-20: the LAN's egress really left old_id for new_id (a carry move off a failed carrier, a release onto GL's OTHER tunnel): its
  -- flows NATed to old_id's address are dropped (backend.flow_reset takes profile ids). One line FLOW-RESET-MOVED. Never raises.
  -- Python: pair_own._flow_move
  local function flow_move(env,old_id,new_id)
    local B=env.backend
    if type(B.flow_reset)~='function' or type(old_id)~='string' or old_id=='' or type(new_id)~='string' or new_id=='' or old_id==new_id then return nil end
    local ok,res=pcall(B.flow_reset,old_id,new_id)
    local code=nil
    if not ok then code='FLOW-RESET-FAILED' elseif type(res)=='table' and type(res.code)=='string' then code=res.code end
    pcall(log,env,'FLOW-RESET-MOVED: the LAN left '..old_id..' for '..new_id..' ('..(code or 'none')..')')
    return code
  end
  -- a12-20: the read-first own_install as the repair (fw3 flush, vendor script, tunnel restart); a failure logged once per code
  -- (repair_code). Never raises. Python: pair_own._repair
  -- a12-33 (plug P3 a1228..a1232: LAN DNS dead 28-37 s from GL's dnsmasq restart to the carry's removal; the questions reach our cache):
  -- LAN DNS to the router's resolver once GL restarted its dnsmasq after the carry was placed AND that resolver answers (one line
  -- OWN-CARRY-DNS-HANDED, the carry stays); the cache's counters at every pass: >= OWN_DNS_STALL_MIN questions in OWN_DNS_STALL_SPAN s and
  -- not one answer = OWN-CARRY-DNS-STALL, then the hand-over when the router's resolver answers, else the redirect to own.DNS_SERVER.
  -- Python: pair_own._dns_mode / _dns_side
  M.OWN_DNS_STALL_SPAN=5
  M.OWN_DNS_STALL_MIN=3
  -- a12-41 (b): after GL's dnsmasq restart the router resolver is asked again every OWN_DNS_POLL_STEP s inside the same pass until it answers
  -- (at most OWN_DNS_POLL_TRIES asks and OWN_DNS_POLL_SECONDS s); only while our cache still serves (no stall). Python: pair_own._await_gl
  M.OWN_DNS_POLL_STEP=0.2
  M.OWN_DNS_POLL_TRIES=15
  M.OWN_DNS_POLL_SECONDS=6.0
  -- a12-48 EXPERIMENT SWITCHES (stand-only, lab_switch.lua; every default = -47): H3 lab.dns_stall_span / dns_stall_min,
  -- lab.dns_handback 'start' (default) | 'stop-server' | 'stop-router'; H2 lab.fw_repair 'pass' (default) | 'fast'. Python: pair_own.py
  local lab=require('lab_switch')
  local function stall_span() return lab.get('dns_stall_span') end
  local function stall_min() return lab.get('dns_stall_min') end
  function M.dns_pause(seconds) os.execute('sleep '..string.format('%.1f',seconds)) end
  function M.dns_mono()
    local f=io.open('/proc/uptime','r')
    local v=f and tonumber(string.match(f:read('*a') or '','^(%S+)')) or nil
    if f then f:close() end
    return v or os.time()
  end
  local function await_gl(B,patient)
    -- a12-41 (Nano round 10 G2): the window counts from before the first ask, every patient ask is quick, the limit checked after
    -- each. Python: _await_gl
    local stop=M.dns_mono()+M.OWN_DNS_POLL_SECONDS
    local asks=1
    local ok=B.gl_dns_proof(patient and true or nil)==true
    if not ok and patient then
      while not ok and asks<M.OWN_DNS_POLL_TRIES and M.dns_mono()+M.OWN_DNS_POLL_STEP<stop do
        M.dns_pause(M.OWN_DNS_POLL_STEP)
        asks=asks+1;ok=B.gl_dns_proof(true)==true
      end
    end
    if patient then
      local tjok,tj=pcall(require,'takeover_journal')
      if tjok then pcall(tj.event,'dns',{step='gl_proof',asks=asks,ok=ok and 1 or 0}) end
    end
    return ok
  end
  local function dns_mode(env,marker)
    local mode=nil
    if type(marker)=='table' and num(marker.dns_handed)~=nil then mode='off'
    elseif type(marker)=='table' and num(marker.dns_server)~=nil then mode='server' end
    pcall(function() env.backend.own_dns_mode=mode end)
    return mode
  end
  -- a12-48 H3: GL's dnsmasq going down (fewer live instances than this carry has seen) moves LAN DNS at once (stop-server: to
  -- own.DNS_SERVER through the carrier; stop-router: to the router's resolver without proof). Never raises. Python: _handback_stop
  local function handback_stop(env,marker,now)
    local ok,res=pcall(function()
      local B=env.backend
      local mode=lab.get('dns_handback')
      if mode=='start' or type(B.gl_dns_live)~='function' then return marker end
      local live=B.gl_dns_live()
      if type(live)~='number' then return marker end
      local peak=num(marker.dns_live_peak) or 0
      if live>peak then return M.carry_store(env,row(marker,{dns_live_peak=live})) end
      if live>=peak then return marker end
      local dev=tostring(marker.dev)
      local at=string.format('%d',math.floor(now))
      local counts=string.format('%d',live)..' of '..string.format('%d',peak)
      if mode=='stop-server' then
        if num(marker.dns_server)~=nil then return marker end
        if B.own_dns_server()==true then
          marker=M.carry_store(env,row(marker,{dns_server=canon.float(now),dns_sample=NULL,dns_live_peak=live}))
          dns_mode(env,marker)
          lab.action('dns_handback','GL dnsmasq down ('..counts..' live) at '..at..' s, LAN DNS to 1.1.1.1:53 through '..dev)
        end
        return marker
      end
      if B.own_dns_release()==true then
        marker=M.carry_store(env,row(marker,{dns_handed=canon.float(now),dns_sample=NULL,dns_live_peak=live}))
        dns_mode(env,marker)
        log(env,'OWN-CARRY-DNS-HANDED: LAN DNS handed to the router resolver (GL dnsmasq stopped, lab dns_handback) while the carry stays on '
          ..dev..' at '..at..' s')
        lab.action('dns_handback','GL dnsmasq down ('..counts..' live) at '..at..' s, LAN DNS handed to the router resolver without proof')
      end
      return marker
    end)
    if ok and res~=nil then return res end
    return marker
  end
  M.dns_handback_stop=handback_stop  -- (tests)
  local function dns_side(env,marker,now)
    local ok,res=pcall(function()
      local B=env.backend
      for _,name in ipairs({'own_dns_counters','gl_dns_started','gl_dns_proof','own_dns_release','own_dns_server'}) do
        if type(B[name])~='function' then return marker end
      end
      if num(marker.dns_handed)~=nil then return marker end
      local dev,own_at=marker.dev,num(marker.own_at)
      local stall_q,stall_a=nil,nil
      if num(marker.dns_server)==nil then
        local counters=B.own_dns_counters()
        local sample=nil
        if type(counters)=='table' then sample=canon.object({dnat=counters.dnat,answers=counters.answers,t=canon.float(now)}) end
        local before=marker.dns_sample
        if sample~=nil and type(before)=='table' and before~=NULL then
          stall_q,stall_a=require('own_carry').dns_stalled(before,sample,stall_span(),stall_min())  -- a12-48 H3: defaults 5 s / 3
          local bt=num(before.t) or now
          if stall_q~=nil or now-bt>=stall_span() then marker=M.carry_store(env,row(marker,{dns_sample=sample})) end
        elseif sample~=nil or (before~=nil and before~=NULL) then
          marker=M.carry_store(env,row(marker,{dns_sample=sample==nil and NULL or sample}))
        end
      end
      if stall_q==nil then
        marker=handback_stop(env,marker,now)  -- a12-48 H3 (default 'start': nothing)
        if num(marker.dns_handed)~=nil then return marker end
      end
      local started=B.gl_dns_started()
      -- a12-45: a start after this pass took `now` (while its probe or repair ran) counts at once. Python: _fresh_uptime
      local fresh=now
      pcall(function() local c=env.run.clock();if type(c)=='number' and c>fresh then fresh=c end end)
      local restarted=own_at~=nil and type(started)=='number' and own_at<started and started<=fresh
      if not restarted and stall_q==nil then return marker end
      local proven=await_gl(B,restarted and stall_q==nil)
      if stall_q~=nil then
        local action=proven and 'handed to the router resolver' or ('LAN DNS to 1.1.1.1:53 through '..tostring(dev))
        log(env,'OWN-CARRY-DNS-STALL: '..string.format('%d',stall_q)..' LAN questions and '..string.format('%d',stall_a)..' answers of the cache in '
          ..string.format('%d',stall_span())..' s on '..tostring(dev)..'; '..action..' at '..string.format('%d',math.floor(now))..' s')
      end
      if proven then
        if B.own_dns_release()==true then
          local why=restarted and ('GL dnsmasq restarted at '..string.format('%d',math.floor(started))..' s') or 'stalled cache'
          log(env,'OWN-CARRY-DNS-HANDED: LAN DNS handed to the router resolver ('..why..') while the carry stays on '..tostring(dev)..' at '
            ..string.format('%d',math.floor(now))..' s')
          marker=M.carry_store(env,row(marker,{dns_handed=canon.float(now),dns_sample=NULL}))
          dns_mode(env,marker)
        end
        return marker
      end
      if stall_q~=nil and B.own_dns_server()==true then
        marker=M.carry_store(env,row(marker,{dns_server=canon.float(now),dns_sample=NULL}))
        dns_mode(env,marker)
      end
      return marker
    end)
    if ok and res~=nil then return res end
    return marker
  end
  local function repair(env,marker)
    local dev=type(marker)=='table' and marker.dev or nil
    if type(dev)~='string' or dev=='' then return marker end
    local ok,res=pcall(env.backend.own_install,dev)
    local code=nil
    if not ok then code=tostring(code_of(res)) end
    pcall(function()
      if code~=marker.repair_code then
        marker=M.carry_store(env,row(marker,{repair_code=(code==nil) and NULL or code}))
        if code~=nil then log(env,'fast boot: own carry repair failed '..code..' on '..dev) end
      end
      if code==nil and tostring(res)~=marker.own_table then marker=M.carry_store(env,row(marker,{own_table=tostring(res)})) end
    end)
    return marker
  end
  -- a12-23 F1 (plug alpha12-21 P6, power cut during a settings save: 'PAIR-OUTSIDE-CHANGE-GUARD: no VPN tunnel up, LAN blocked until
  -- Start or Stop' at ~57 s, the own carry on WireGuard at ~68 s, the client's first HTTPS only at 130-141 s in 6 of 8 cycles): a
  -- self-releasing LAN-wide block (nft forward hook, priority -310, ahead of our iptables carry chains) installed before any tunnel was
  -- up dropped the LAN the carry routed. After every own_step pass that keeps the carry active on a pair tunnel netifd reports up (the
  -- own_vpn_guard condition; the watcher ~1 s, at once on an ifup kick) our guard is made to let the LAN into the carrier: a LAN-wide
  -- block becomes VPN-only on the up tunnels, a VPN-only guard that misses the carrier (a carry moved, a tunnel up later) is extended
  -- by it; LAN -> WAN and IPv6 stay dropped. The end stays (backend.guard_narrow: a narrowed block ends exactly when its full block
  -- would have, a permanent guard stays permanent, Start/Stop end it). Only an EXISTING guard is rewritten (one nft transaction that
  -- aborts when the table is gone); the control revision is read first, the Stop gate re-checked after it and the write dispatched
  -- under the control lock. With Auto off the carry gate is closed. One line BOOT-CARRY-GUARD-NARROWED per write. Never raises.
  -- Python: pair_own._guard_narrow / _narrow_after
  local function guard_narrow(env,marker,revision)
    local B=env.backend
    if type(B.guard_narrow)~='function' or type(B.guard_state)~='function' or not active(marker) then return false end
    local ok,res=pcall(function()
      local dev=marker.dev
      if type(dev)~='string' or dev=='' then return false end
      local have=B.guard_state()
      if have==nil or (have~='full' and have[dev]) then return false end
      local dok,devices=pcall(B.devices)  -- one unreadable profile: the carrier's own netifd state below
      if not dok or type(devices)~='table' then devices={} end
      local seen,list,found={},{},false
      for _,d in ipairs(devices) do
        if type(d)=='string' and d~='' and not seen[d] then seen[d]=true;list[#list+1]=d end
        if d==dev then found=true end
      end
      if not found then
        -- the carrier itself up (netifd, the carry's own reader) with its device: VPN-only on it (never the WAN), else the guard stays
        local carrier=nil
        for _,m in ipairs(B.carry_pair()) do if m.id==marker.carrier then carrier=m;break end end
        if carrier==nil or B.tunnel_up(carrier)~=true or B.tunnel_device(carrier)~=dev then return false end
        list[#list+1]=dev
      end
      table.sort(list)
      local written=B.guard_narrow(list,revision)
      if type(written)~='table' then return false end
      log(env,'BOOT-CARRY-GUARD-NARROWED: the guard lets the LAN only into '..table.concat(written,' ')..' (own carry on '
        ..tostring(marker.carrier)..') at '..tostring(math.floor(env.run.clock()))..' s')
      return true
    end)
    return ok and res==true
  end
  -- the current control revision (under the control lock, which the carry callers never hold; a re-entry refuses). Python: pair_own._revision
  function M.own_revision(env) return require('auto_control').current_revision(env) end
  -- after a pass that left the carry active: the revision first, then the Stop gate and the marker again. Python: pair_own._narrow_after
  local function narrow_after(env)
    local ok,res=pcall(function()
      local B=env.backend
      if type(B.guard_state)~='function' or type(B.guard_narrow)~='function' then return false end
      local revision=M.own_revision(env)
      local wok,wanted=pcall(require('boot_resume').wanted,function(p) return env.run.fs.read(p) end,env.persist)
      if not wok or wanted~=true then return false end
      local marker=M.carry_marker(env)
      return active(marker) and guard_narrow(env,marker,revision)
    end)
    return ok and res==true
  end
  local function place(env,members,m,dev,phase,marker,move)
    local B=env.backend
    local saved=members[1].id
    local now=env.run.clock()
    local intent=M.carry_store(env,row(marker,{own=true,early=true,carrier=m.id,primary=saved,dev=dev,swapped=false,done=false,used=true,
      stay=(m.id~=saved and held(phase)),probed=canon.float(now),fails=0,ready_since=NULL,switch_kept=NULL,session_ready_since=NULL,
      probe_kept=NULL,repair_code=NULL,follow_kept=NULL,follow_tried=NULL,unproven=NULL,failed_since=NULL}))  -- intent first
    local ok,res=pcall(B.own_install,dev)
    if not ok then
      local code=code_of(res)
      if move==true then
        -- a12-20 (make-before-break): a failed move keeps the carry on the old carrier - its marker back, its pieces repaired at once
        local back=M.carry_store(env,marker)
        log(env,'fast boot: own carry move to '..tostring(m.id)..' failed '..tostring(code)..', kept on '..tostring(back.carrier))
        repair(env,back)
        return code
      end
      pcall(B.own_remove)
      M.carry_store(env,row(intent,{own=false,swapped=false,done=false,released='INSTALL'}))
      log(env,'fast boot: own carry install failed '..tostring(code))
      return code
    end
    -- a12-20 review: a move keeps the carry's start (OWN_BEGIN_WAIT / OWN_SESSION_CEILING / OWN_HANDOVER_BOUND count from it)
    local kept=nil
    if move==true and type(marker)=='table' then kept=num(marker.own_at) end
    local at=canon.float(now)
    if kept~=nil and kept<=now then at=canon.float(kept) end
    M.carry_store(env,row(intent,{own_at=at,own_table=tostring(res)}))
    M.boot_carry(env,canon.object({id=m.id,name=m.id}),m.id==saved and 'source' or 'target')
    M.fast_boot_write(env,'carrying',m.id)
    log(env,'fast boot: own carry on '..m.id..' at '..tostring(math.floor(now))..' s')
    return 'OWN-ON'
  end
  -- a12-21 A (T_lan): the first placement with a settled journal does not wait for the probe. The first up member with a device
  -- (WireGuard first, OWN_WG_GRACE kept) gets the carry at once (marker first), then ONE quick probe runs through the same tunnel.
  -- Fail-closed (table 5100 = default dev <tunnel> + blackhole, never main/WAN). Probe false: fails=1, unproven, failed_since.
  -- a12-26 C (plug alpha12-23/-24: ONE failed early probe inside GL's firewall reload of the other tunnel's ifup moved the carry and
  -- reset the LAN flows): no move here; own_step retries the probe at every pass (unproven) and moves make-before-break only after
  -- OWN_FAILS failures spanning OWN_FAIL_SPAN s, as on every other path. Python: pair_own._place_first
  local function place_first(env,members,phase,marker)
    local B=env.backend
    local m,dev=nil,nil
    for _,c in ipairs(try_order(env,members,nil,true)) do
      local d=B.tunnel_device(c)
      if type(d)=='string' and d~='' then m,dev=c,d;break end
    end
    if m==nil then return 'WAIT' end
    local status=place(env,members,m,dev,phase,marker)
    if status~='OWN-ON' then return status end
    if B.recheck(m.id,M.EARLY_PROBE_SECONDS)~=false then return 'OWN-ON' end
    local placed=M.carry_marker(env)
    if not active(placed) or placed.carrier~=m.id then return 'OWN-ON' end
    local now=env.run.clock()
    -- a12-21 review: unproven -> own_step checks it at every pass within the window. Python: pair_own._place_first
    M.carry_store(env,row(placed,{probed=canon.float(now),fails=1,unproven=true,failed_since=canon.float(now)}))  -- review E1: the run starts here
    log(env,'fast boot: own carry probe failed on '..tostring(m.id)..' right after placing at '..tostring(math.floor(now))..' s; retried before any move')
    return 'OWN-ON'
  end
  -- a12-21 B (tunnel-preserving release): GL routes the LAN, proven for the hold, by ANOTHER tunnel than the carrier. The carry
  -- first follows GL: a make-before-break move of our table onto GL's first member when it passes our probe. The intent row clears
  -- session_ready_since, so the hold restarts. No swap (the session owns the order); no move during a live switch; else kept
  -- (follow_kept, one line). -> status or nil, marker. Python: pair_own._follow_gl
  local function follow_gl(env,members,marker,first,phase,switch_phase,now)
    local B=env.backend
    local old=marker.carrier
    -- a12-21 review: at most one follow attempt per OWN_CHECK_EVERY (follow_tried). Python: pair_own._follow_gl
    local tried=num(marker.follow_tried)
    local due=tried==nil or tried>now or now-tried>=M.OWN_CHECK_EVERY
    if switch_phase==nil and due then marker=M.carry_store(env,row(marker,{follow_tried=canon.float(now)})) end
    if switch_phase==nil and due and B.recheck(first.id,M.EARLY_PROBE_SECONDS)==true then
      local dev=B.tunnel_device(first)
      if type(dev)=='string' and dev~='' then
        log(env,'fast boot: own carry follows GL from '..tostring(old)..' to '..tostring(first.id)..' before the SESSION-GL release at '..tostring(math.floor(now))..' s')
        local status=place(env,members,first,dev,phase,marker,true)
        if status=='OWN-ON' then
          flow_move(env,old,first.id)
          return status,marker
        end
        -- a12-21 review: a FAILED move (marker restored, follow_tried kept) falls through so own_step reaches the
        -- OWN_SESSION_CEILING check at any caller cadence. Python: pair_own._follow_gl
      end
    end
    if num(marker.follow_kept)==nil then
      marker=M.carry_store(env,row(marker,{follow_kept=canon.float(now)}))
      log(env,'fast boot: own carry kept on '..tostring(old)..' at '..tostring(math.floor(now))..' s (GL routes the LAN by '
        ..tostring(first.id)..'; no release that changes the egress)')
    end
    return nil,marker
  end
  local function verified(env,dev)
    local B=env.backend
    local rok,ready=pcall(B.own_ready,dev)
    local vok,view=pcall(B.carry_view)
    if not (vok and type(view)=='table') then view=nil end
    return rok and ready==true,view
  end
  -- a12-20: the pair member GL's stock graph routes the LAN by first, when it is UP and its GL path is proven for the LAN (own_ready:
  -- GL's pieces + GL's mark routed out of the tunnel + the router's LAN resolver), else nil. Read-only, never raises.
  -- Python: pair_own._gl_first
  local function gl_first(env)
    local ok,res=pcall(function()
      local B=env.backend
      local view=B.carry_view()
      local first
      for i,t in ipairs(view.tunnels) do if t==view.kernel_first then first=view.profiles[i];break end end
      if first==nil then return nil end
      for _,m in ipairs(B.carry_pair()) do
        if m.id==first then
          local dev=B.tunnel_device(m)
          if type(dev)=='string' and dev~='' and B.tunnel_up(m)==true and B.own_ready(dev)==true then return m end
          return nil
        end
      end
      return nil
    end)
    if ok and type(res)=='table' then return res end
    return nil
  end
  M.own_gl_first=gl_first
  -- a12-15: GL's stock graph routes the LAN first by an UP pair tunnel whose GL path is proven. Python: pair_own._gl_routes_lan
  local function gl_routes_lan(env) return M.own_gl_first(env)~=nil end
  M.own_gl_routes_lan=gl_routes_lan  -- a12-19 (Python: pair_own._gl_routes_lan)
  -- a12-20: release onto GL's proven first member; another tunnel than the carrier resets the carrier's flows. Python: pair_own._release_to
  local function release_to(env,marker,first,reason,final)
    local carrier=type(marker)=='table' and marker.carrier or nil
    if M.own_release(env,marker,reason,final)~=true then return false end
    if type(first)=='table' and first.id~=carrier then flow_move(env,carrier,first.id) end
    return true
  end
  -- a12-20 (owner 12.11.2026: no interruption once online): the own carry goes ONLY onto GL's path proven for the LAN, never to
  -- nothing. true when released. Used by pair.own_handover_bound. Never raises. Python: pair_own.own_release_to_gl
  function M.own_release_to_gl(env,marker,reason,final)
    local ok,res=pcall(function()
      local first=M.own_gl_first(env)
      return first~=nil and release_to(env,marker,first,reason,final)
    end)
    return ok and res==true
  end
  -- a12-20 review: the profile id GL's stock graph routes the LAN by first (unproven), or nil. Python: pair_own._view_first_id
  local function view_first_id(env)
    local ok,res=pcall(function()
      local view=env.backend.carry_view()
      for i,t in ipairs(view.tunnels) do if t==view.kernel_first then return view.profiles[i] end end
      return nil
    end)
    if ok and type(res)=='string' and res~='' then return res end
    return nil
  end
  -- a12-20 review: an unproven release (gate reason / SESSION-BOUND); another GL first member than the carrier resets the carrier's
  -- flows (flow_reset_carried skipped every reset during the carry). Python: pair_own._release_follow
  local function release_follow(env,marker,reason,final)
    local carrier=type(marker)=='table' and marker.carrier or nil
    local first=view_first_id(env)
    if M.own_release(env,marker,reason,final)~=true then return false end
    if first~=nil and first~=carrier then flow_move(env,carrier,first) end
    return true
  end
  -- a12-53 (X1, private/A1252-X1-REVIEW.ru.md): after the cleanup bound closed a held journal while the carry rode the healthy primary
  -- (pair.bound_keeps_carry), GL's order routes reserve-first by the reserve that is not connected. The gate releases (owner Stop, mode)
  -- and the OWN_SESSION_CEILING then go only onto GL's proven first tunnel (own_release_to_gl, tried at most every OWN_CHECK_EVERY s,
  -- with the read-first repair of the kept pieces); otherwise the carry stays (one line BOOT-CARRY-BOUND-KEPT per carry). The platform
  -- gate is never held. -> nil (the caller releases as before) | true (released onto GL's proven first) | false (kept), marker.
  -- Never raises; once the rule applies any failure keeps the carry (fail-closed, Nano on ab958bac). Python: pair_own._bound_hold
  M.BOUND_KEPT='BOOT-CARRY-BOUND-KEPT'
  local function bound_hold(env,marker,reason)
    local aok,applies=pcall(function()
      return reason~='BOOT-CARRY-PLATFORM' and active(marker) and M.bound_keeps_carry(env,marker)==true
    end)
    if not aok or applies~=true then return nil,marker end
    local ok,res,out=pcall(function()
      local now=env.run.clock()
      local tried=num(marker.bound_tried)
      if tried==nil or tried>now or now-tried>=M.OWN_CHECK_EVERY then
        marker=M.carry_store(env,row(marker,{bound_tried=canon.float(now)}))
        if M.own_release_to_gl(env,marker,reason,true) then return true,marker end
        marker=repair(env,marker)
      end
      if num(marker.bound_kept)==nil then
        marker=M.carry_store(env,row(marker,{bound_kept=canon.float(now)}))
        log(env,M.BOUND_KEPT..': '..tostring(reason)..', own carry kept on '..tostring(marker.carrier)..' at '..tostring(math.floor(now))
          .." s (the cleanup bound moved GL's order reserve-first; GL's first "..tostring(view_first_id(env))
          .." is not proven for the LAN; released only onto GL's proven first tunnel)")
      end
      return false,marker
    end)
    if ok then return res,out end
    return false,marker  -- fail-closed: never an unproven release onto the reserve-first graph
  end
  -- alpha12-16: the journal phase of a LIVE switch of this boot's session while an own carry is active, else nil. Read-only, never
  -- raises; an unreadable journal is nil (release as before). Python: pair_own._live_switch_phase
  local function live_switch_phase(env,marker)
    if not active(marker) or M.carry_session_live(env)~=true then return nil end
    local ok,jok,phase=pcall(M.carry_journal_phase,env)
    if not ok or not jok or phase==nil or phase=='ROLLED-BACK' then return nil end
    return phase
  end
  -- a12-24 (P3): why SESSION-GL must wait now, or nil; second value: the session record's phase. 'SWITCH' while a switch of this boot's
  -- session is live; the phase while the session is between STARTING / STOPPING / STOPPED, for at most OWN_BEGIN_WAIT from the first
  -- such pass (between_kept). Read-only, never raises. Python: pair_own._session_between
  local function session_between(env,marker,switch_phase,now)
    if switch_phase~=nil then return 'SWITCH',nil end
    local phase=M.carry_session_phase(env)
    if not M.OWN_BETWEEN[phase] then return nil,phase end
    local since=num(marker.between_kept)
    -- review (GLM): a stamp ahead of the clock fails toward the release (the bound ends), never suspends it
    if since~=nil and (since>now or now-since>=M.OWN_BEGIN_WAIT) then return nil,phase end
    return phase,phase
  end
  -- a12-24 (P2): a pair tunnel netifd reports up for less than OWN_EVENT_WINDOW s (GL's hotplug of its ifup may still change the kernel
  -- under the carry). Read-only, never raises; an unknown uptime is false. Python: pair_own._recent_up
  local uptime_memo=nil  -- review E2: {at, value} of the last read (this process)
  local function recent_up(env,members,now)
    local B=env.backend
    if type(B.tunnel_uptime)~='function' then return false end
    if uptime_memo~=nil and now-uptime_memo.at>=0 and now-uptime_memo.at<M.OWN_UPTIME_EVERY then return uptime_memo.value end
    local value=false
    for _,m in ipairs(members) do
      local ok,age=pcall(B.tunnel_uptime,m)
      if ok and type(age)=='number' and age>=0 and age<M.OWN_EVENT_WINDOW then value=true;break end
    end
    uptime_memo={at=now,value=value}
    return value
  end
  function M.own_uptime_reset() uptime_memo=nil end  -- tests
  local function handoff(env,marker,now)
    local B=env.backend
    local ready,view=verified(env,marker.dev)
    if not ready or view==nil then
      if marker.ready_since~=nil then M.carry_store(env,row(marker,{ready_since=NULL})) end
      return 'OWN'
    end
    local since=num(marker.ready_since)
    if since==nil or since>now then M.carry_store(env,row(marker,{ready_since=canon.float(now)}));return 'OWN-GL-SEEN' end
    if now-since<M.OWN_READY_HOLD then return 'OWN-GL-SEEN' end
    local index=nil
    for i=1,2 do if view.profiles[i]==marker.carrier then index=i end end
    if index==nil then return 'OWN' end
    local tj=require('takeover_journal')  -- a12-41: gated observation, no behaviour change
    pcall(tj.window_start,'own-handoff')
    pcall(tj.event,'handoff',{step='begin',carrier=marker.carrier,kernel_first_is_carrier=(view.kernel_first==view.tunnels[index]) and 1 or 0})
    if view.kernel_first~=view.tunnels[index] then pcall(tj.event,'handoff',{step='carry_swap'}) end
    if view.kernel_first~=view.tunnels[index] and not pcall(B.carry_swap,marker.carrier) then return 'OWN-SWAP-WAIT' end
    local ready2,view2=verified(env,marker.dev)
    if not ready2 or view2==nil or view2.kernel_first~=view2.tunnels[index] then return 'OWN-GL-UNVERIFIED' end
    local saved=view2.profiles[1]
    local moved=marker.carrier~=saved
    local handed=M.carry_store(env,row(marker,{own=false,early=true,primary=saved,swapped=moved,done=not moved,handed_at=canon.float(now),ready_since=NULL}))
    pcall(tj.event,'handoff',{step='own_remove'})
    local dok,removed=pcall(B.own_remove)
    pcall(tj.event,'handoff',{step='own_removed',ok=(dok and removed==true) and 1 or 0})
    if not dok or removed~=true then M.carry_store(env,row(handed,{own=true}));return 'OWN-REMOVE-RETRY' end
    M.fast_boot_write(env,'carrying',marker.carrier)
    log(env,'fast boot: own carry handed to GL at '..tostring(math.floor(now))..' s')
    return 'HANDED'
  end
  local own_pass
  -- one pass, then (a12-23 F1) the guard made to let the LAN into a carry that stays. Python: pair_own.own_step
  function M.own_step(env)
    local status=own_pass(env)
    narrow_after(env)
    return status
  end
  own_pass=function(env)
    local ok,result=pcall(function()
      local B=env.backend
      if type(B.own_install)~='function' then return 'NONE' end
      local marker=M.carry_marker(env)
      dns_mode(env,marker)  -- a12-33: every own_install of this pass keeps the DNS mode of the carry
      local reason,phase=M.own_gate(env)
      -- alpha12-16 (plug 12.11.2026 alpha12-15 P1: carry at 70 s, LAN from ~81 s; the resumed session began a switch at ~166 s ->
      -- 'JOURNAL' released the carry while GL kept 'iif br-lan blackhole' (rtp2 marks ~229 s, fw3 ~238 s) -> a 78 s gap; alpha12-14
      -- 26-66 s): a LIVE switch of this boot's session keeps an ACTIVE carry (never places one, no move, no hand-off swap); it goes
      -- by the session rules (SESSION-GL / SESSION-BOUND) or after OWN_FAILS failed probes. Python: pair_own._live_switch_phase
      local switch_phase=nil
      if reason=='JOURNAL' then switch_phase=live_switch_phase(env,marker) end
      if switch_phase~=nil then reason,phase=nil,switch_phase end
      if reason~=nil then
        -- a12-53 (X1): the status stays the gate reason (the boot watcher's Stop handling is unchanged), only the release is held
        if active(marker) and bound_hold(env,marker,reason)==nil then release_follow(env,marker,reason,true) end
        return reason
      end
      local now=env.run.clock()
      if active(marker) then
        -- a12-45: the DNS side first in the pass, before the probe and the repair (HANDED no longer waits for them). Python: own_pass
        marker=dns_side(env,marker,now)
        local members=B.carry_pair()
        local probed=num(marker.probed)
        -- a12-21 review: an unproven carry (place_first, probe failed) is checked at every pass within the window. Python: own_step
        local unproven=marker.unproven==true and now<=M.FAST_CARRY_WINDOW
        local due=unproven or probed==nil or probed>now or now-probed>=M.OWN_CHECK_EVERY
        -- a12-24 (P2): every pass after one failed probe or while a pair tunnel came up less than OWN_EVENT_WINDOW s ago
        if not due and now-probed>=M.OWN_EVENT_EVERY and ((num(marker.fails) or 0)>=1 or recent_up(env,members,now)) then due=true end
        if due then
          local answer=B.recheck(marker.carrier,M.EARLY_PROBE_SECONDS)
          local fails=num(marker.fails) or 0
          if answer==false then fails=fails+1 elseif answer==true then fails=0 end
          local fields={probed=canon.float(now),fails=fails}
          if answer==true then fields.unproven=NULL end
          -- review E1: the first failure of a run is stamped, a pass clears it
          if answer==false and num(marker.failed_since)==nil then fields.failed_since=canon.float(now) end
          if answer==true and marker.failed_since~=nil then fields.failed_since=NULL end
          marker=M.carry_store(env,row(marker,fields))
          local since=num(marker.failed_since)
          if fails>=M.OWN_FAILS and (since==nil or since>now or now-since>=M.OWN_FAIL_SPAN) then
            -- alpha12-16: no move during a live switch (the session owns the order)
            local old=marker.carrier
            local m,dev=nil,nil
            if switch_phase==nil then m,dev=pick(env,members,old,settled(phase)) end
            if m~=nil then
              -- a12-20: make-before-break (our table now routes by the new tunnel), then the dead carrier's flows go
              log(env,'fast boot: own carry probe failed on '..tostring(old)..', moving to '..m.id)
              -- the intent row sets fails=0/ready_since; a failed move restores THIS marker (fails kept: the next check retries)
              local status=place(env,members,m,dev,phase,marker,true)
              if status=='OWN-ON' then flow_move(env,old,m.id) end
              return status
            end
            -- a12-20 (plug 12.11.2026 alpha12-18 P1 19:33: 'removed (PROBE)' then a new carry 2.2 s later -> a 7.5 s gap): never
            -- released to nothing; only GL routing the LAN by ANOTHER up, proven tunnel takes it, else the carry stays (its table's
            -- blackhole keeps the LAN fail-closed) and every check tries a move again. Python: pair_own.own_step
            local first=M.own_gl_first(env)
            if first~=nil and first.id~=old then
              if release_to(env,marker,first,'PROBE',switch_phase~=nil) then return 'OWN-LOST' end
              return 'OWN-REMOVE-RETRY'
            end
            if num(marker.probe_kept)==nil then
              marker=M.carry_store(env,row(marker,{probe_kept=canon.float(now)}))
              log(env,'fast boot: own carry kept on '..tostring(old)..' at '..tostring(math.floor(now))..' s (probe failing, no other carrier)')
            end
          elseif marker.probe_kept~=nil then
            marker=M.carry_store(env,row(marker,{probe_kept=NULL}))
          end
          -- a12-20: the read-first repair of the carry's pieces at every check
          marker=repair(env,marker)
        elseif lab.get('fw_repair')=='fast' then
          marker=repair(env,marker)  -- a12-48 H2 (lab.fw_repair fast): the read-first repair at every pass. Python: own_pass
        end
        -- P2: no hand-off (it may swap mangle ROUTE_POLICY) while the boot rollback owns the kernel; after ROLLED-BACK as usual
        if switch_phase==nil and M.ROLLBACK_PHASE[phase]==true then return 'OWN-ROLLBACK' end
        if switch_phase~=nil and num(marker.switch_kept)==nil then
          marker=M.carry_store(env,row(marker,{switch_kept=canon.float(now)}))
          log(env,'fast boot: own carry kept through the session switch ('..tostring(switch_phase)..') at '..tostring(math.floor(now))..' s')
        end
        -- a12-14 B / a12-17: once a session of this boot began, the own carry stays until GL carries the LAN, bounded only by
        -- OWN_SESSION_CEILING from its start
        local own_at=num(marker.own_at)
        if switch_phase~=nil or M.carry_session_live(env) then
          -- a12-15 / a12-17 (plug 12.11.2026 alpha12-15 P10: a 533 s gap after the 240 s bound). No swap under a session. The carry
          -- goes once GL's graph has routed the LAN, by an up pair tunnel whose GL path is ready, continuously for OWN_READY_HOLD s
          -- (session_ready_since). At the latest it goes at the ceiling. Python: pair_own.own_step
          -- a12-20: GL's path proven for the LAN for the whole hold; own_remove takes our rule first and the DNS redirect last; a
          -- release onto GL's OTHER tunnel resets the carrier's flows (FLOW-RESET-MOVED). Python: pair_own.own_step
          -- a12-22 (plug alpha12-21 P3: SESSION-GL at 108.5 s, the boot rebuild refused VENDOR-WORKER-BUSY at 115.5 s, the LAN
          -- without a route ~115-127 s): no release and no follow while this boot's rebuild may still come (pair.boot_rebuild_pending);
          -- afterwards GL's path is proven again for OWN_READY_HOLD s from after the last try. Python: pair_own.own_step
          local pending,rebuilt=M.boot_rebuild_pending(env,now)
          local kept=num(marker.rebuild_kept)
          if pending and kept~=nil and kept<=now and now-math.max(kept,rebuilt or kept)>=M.OWN_REBUILD_WAIT then
            pending=false  -- review D2: bounded
          end
          -- a12-24 (plug alpha12-23 P3): no release and no follow while a switch of this session is live or the session is between
          -- STARTING / STOPPING / STOPPED (session_between); the hold restarts once it RUNS with no live switch. Python: pair_own.own_step
          local between,session_phase=nil,nil
          if not pending then between,session_phase=session_between(env,marker,switch_phase,now) end
          -- review M2: the bound's stamp stays (a flapping session never re-arms OWN_BEGIN_WAIT); only the log key is cleared
          if between==nil and session_phase=='RUNNING' and marker.between_logged~=nil then
            marker=M.carry_store(env,row(marker,{between_logged=NULL}))
          end
          local first=nil
          if not pending and between==nil then first=M.own_gl_first(env) end
          if pending then
            if num(marker.rebuild_kept)==nil then
              marker=M.carry_store(env,row(marker,{rebuild_kept=canon.float(now),session_ready_since=NULL}))
              log(env,'fast boot: own carry kept while the boot kernel rebuild is pending (no SESSION-GL release) at '..tostring(math.floor(now))..' s')
            elseif marker.session_ready_since~=nil then
              marker=M.carry_store(env,row(marker,{session_ready_since=NULL}))
            end
          elseif between~=nil then
            local fields={}
            if marker.session_ready_since~=nil then fields.session_ready_since=NULL end
            if between~='SWITCH' and num(marker.between_kept)==nil then fields.between_kept=canon.float(now) end
            if between~='SWITCH' and marker.between_logged~=between then fields.between_logged=between end
            if next(fields)~=nil then marker=M.carry_store(env,row(marker,fields)) end
            if fields.between_logged~=nil then
              log(env,'BOOT-CARRY-SESSION-WAIT: own carry kept while the session of this boot is '..tostring(between)
                ..' (SESSION-GL waits for RUNNING) at '..tostring(math.floor(now))..' s')
            end
          elseif first~=nil and first.id~=marker.carrier and switch_phase==nil and M.boot_keeps_carry(env) then
            -- a12-38 (owner 16.11.2026, "keep the channel that works"; plug P23 nt10-plugp233329: the follow onto the reserve at 124 s,
            -- FLOW-RESET-MOVED 45 flows): no follow off the working primary while the session of this boot accepts it
            -- (pair.boot_keeps_carry); the SESSION-GL hold starts once GL routes by the carrier. The ceiling below still bounds it.
            if marker.session_ready_since~=nil then marker=M.carry_store(env,row(marker,{session_ready_since=NULL})) end
            if num(marker.primary_kept)==nil then
              marker=M.carry_store(env,row(marker,{primary_kept=canon.float(now)}))
              log(env,M.BOOT_PRIMARY_KEPT..': own carry kept on the working primary '..tostring(marker.carrier)..' at '
                ..tostring(math.floor(now))..' s (GL routes the LAN by '..tostring(first.id)..'; the session accepts the primary, no follow)')
            end
          elseif first~=nil then
            local since=num(marker.session_ready_since)
            if since==nil or since>now or (rebuilt~=nil and since<rebuilt) then
              marker=M.carry_store(env,row(marker,{session_ready_since=canon.float(now)}));since=now
            end
            if now-since>=M.OWN_READY_HOLD then
              -- a12-21 B: release only while GL routes the LAN by the CARRIER; otherwise follow GL first (follow_gl)
              if first.id==marker.carrier then
                if release_to(env,marker,first,'SESSION-GL',true) then return 'OWN-SESSION-HANDED' end
                return 'OWN-REMOVE-RETRY'
              end
              local status
              status,marker=follow_gl(env,members,marker,first,phase,switch_phase,now)
              if status~=nil then return status end
            end
          elseif marker.session_ready_since~=nil then
            marker=M.carry_store(env,row(marker,{session_ready_since=NULL}))
          end
          if own_at==nil or own_at>now or now-own_at>=M.OWN_SESSION_CEILING then
            -- a12-53 (X1): never released onto the reserve-first graph of a source-carrier bound close while GL's first is unproven
            local held
            held,marker=bound_hold(env,marker,'SESSION-BOUND')
            if held==true then return 'OWN-SESSION-BOUND' end
            if held==false then return 'OWN-SESSION-WAIT' end
            release_follow(env,marker,'SESSION-BOUND',true);return 'OWN-SESSION-BOUND'
          end
          return 'OWN-SESSION-WAIT'
        end
        -- a12-20: no hand-off before this boot's session begins (bounded by OWN_BEGIN_WAIT from own_at). Python: pair_own.own_step
        if own_at~=nil and now-own_at>=0 and now-own_at<M.OWN_BEGIN_WAIT then
          if num(marker.begin_wait)==nil then
            M.carry_store(env,row(marker,{begin_wait=canon.float(now)}))
            log(env,'fast boot: own carry kept until the session of this boot begins (no hand-off before it) at '..tostring(math.floor(now))..' s')
          end
          return 'OWN-BEGIN-WAIT'
        end
        return handoff(env,marker,now)
      end
      if type(marker)=='table' and (marker.done==true or marker.swapped==true) then return 'NONE' end
      if now>M.FAST_CARRY_WINDOW then return 'WINDOW' end
      local members=B.carry_pair()
      -- a12-21 A: settled journal -> place first, probe right after; held reserve / boot rollback: probe-first, saved order
      if settled(phase) then return place_first(env,members,phase,marker) end
      local m,dev=pick(env,members,nil,false)
      if m==nil then return 'WAIT' end
      return place(env,members,m,dev,phase,marker)
    end)
    if ok then return result end
    return type(result)=='table' and result.code or 'ERROR'
  end
  function M.own_tick(env)
    if M.carry_busy(env) then return 'OWN-WATCH' end
    local token=M.carry_lock(env)
    if token==nil then return 'OWN-WATCH' end
    local ok,status=pcall(M.own_step,env)
    M.carry_unlock(env,token)
    return ok and status or 'ERROR'
  end
  -- a12-22: the WireGuard endpoint seed's side work, from the supervisor's idle loop (pair.fast_carry_tick, every pass, not under
  -- carry.lock: the early watcher holds that lock for the whole carry). Off with wg_seed.WG_SEED_ENABLED false (no read, no write).
  -- Every pass wg_seed.seed_tick; every WG_SIDE_EVERY s the own carry gate: open or only the journal busy -> wg_seed.refresh; any other
  -- gate (Stop / Auto off / another boot mode / platform) -> wg_seed.stop when anything of ours is left. Never raises. Python: pair_own.wg_side
  -- a12-59: true while a pair transaction/journal is active (any phase but none, ROLLED-BACK or held; unreadable too) or GL's tunnel-switch
  -- runs: wg_endpoint_fix then writes nothing (any doubt: true). Python: pair_own._wef_busy
  function M.wef_busy(env)
    local ok,busy=pcall(function()
      local jok,phase=M.carry_journal_phase(env)
      if not jok then return true end
      if phase~=nil and phase~='ROLLED-BACK' and not held(phase) then return true end
      return require('wg_seed').gl_switching()~=false
    end)
    return not ok or busy~=false
  end
  -- a12-63: the selected pair tunnels whose firewall zone fw_zone_restore watches (any doubt: none). Python: pair_own._zone_tunnels
  function M.zone_tunnels(env)
    local ok,list=pcall(function()
      local settings=env.backend.policy().settings
      local roles=require('identity').roles(settings)
      local seen,out={},{}
      for _,name in pairs(roles) do if not seen[name] then seen[name]=true;out[#out+1]=name end end
      table.sort(out)
      return out
    end)
    return ok and list or {}
  end
  -- review D3: fw_zone_restore also waits while a pair session is live (STARTING / RUNNING / STOPPING); any doubt: busy. Python: pair_own._zone_busy
  function M.zone_busy(env)
    local ok,busy=pcall(function()
      if M.wef_busy(env) then return true end
      local state=require('pair').read_state(env)
      if type(state)~='table' then return true end
      return state.phase=='STARTING' or state.phase=='RUNNING' or state.phase=='STOPPING'
    end)
    return not ok or busy~=false
  end
  M.WG_SIDE_EVERY=5
  local wg_side_at=nil
  function M.wg_side(env)
    pcall(function() require('wg_endpoint_fix').tick(env,nil,function() return M.wef_busy(env) end) end)  -- a12-59: GL's pool end_point with one server's key -> that server's address (own setting and throttle; busy: journal / GL switch; Python: wef.tick)
    pcall(function() require('fw_zone_restore').tick(env,nil,function() return M.zone_busy(env) end,function() return M.zone_tunnels(env) end) end)  -- a12-63 F2: a lost GL firewall zone of a pair tunnel (own setting fw_zone_restore, default OFF; Python: fzr.tick)
    local ok,status=pcall(function()
      local wgs=require('wg_seed')
      if wgs.WG_SEED_ENABLED~=true then return 'OFF' end
      local tick=wgs.seed_tick(env)
      local now=env.run.clock()
      if wg_side_at~=nil and now-wg_side_at>=0 and now-wg_side_at<M.WG_SIDE_EVERY then return tick end
      wg_side_at=now
      local gok,reason=pcall(M.own_gate,env)
      if not gok then return tick end  -- unknown: neither learn nor remove
      if reason==nil or reason=='JOURNAL' then return wgs.refresh(env) end
      local own=reason=='BOOT-CARRY-NOT-WANTED'  -- a12-31: the owner's Stop keeps the verified cache and a held boot seed
      if wgs.present(own) then return wgs.stop(env,own) end
      return tick
    end)
    if ok then return status end
    return 'ERROR'
  end
  function M.wg_side_reset() wg_side_at=nil end  -- tests
  function M.own_then_early(env)
    local status=M.own_step(env)
    if status=='NONE' then return M.early_carry(env,nil) end
    return status
  end
  function M.own_cleanup_start(env)
    local ok,status=pcall(function()
      local B=env.backend
      if type(B.own_present)~='function' or B.own_present()~=true then return 'CLEAN' end
      local mok,marker=pcall(M.carry_marker,env)
      if not mok then marker=nil end
      if active(marker) then return 'KEPT' end
      return M.own_release(env,marker,'LEFTOVER',true) and 'REMOVED' or 'RETRY'
    end)
    return ok and status or 'ERROR'
  end
  -- A session of this boot begins. a12-20: the begin never releases the own carry (a release here left begin's guard without
  -- own_vpn_guard - the self-releasing FULL block, the likely cause of the plug alpha12-18 P2 gaps); it goes by own_step's SESSION-GL
  -- rule (GL proven for the LAN for OWN_READY_HOLD s) or the ceiling. One log line per boot (begin_kept). true = the begin may go on
  -- (nothing is changed here). Python: pair_own.own_session_release
  function M.own_session_release(env)
    pcall(function()
      local marker=M.carry_marker(env)
      if active(marker) and num(marker.begin_kept)==nil then
        local now=env.run.clock()
        M.carry_store(env,row(marker,{begin_kept=canon.float(now)}))
        log(env,'fast boot: own carry kept at the begin of the session (SESSION-GL hands it to GL) at '..tostring(math.floor(now))..' s')
      end
    end)
    return true
  end
  -- P7-boot (plug data alpha12-10 P7a/P1c/P10/P9b): begin's self-releasing FULL block (nft forward hook, priority -310) dropped the
  -- LAN the own carry of this boot carried until RUNNING (~200 s). True when an own carry of this boot is active on a pair tunnel
  -- that is up now: begin keeps the guard VPN-only on the up tunnels. Read-only, never raises; unreadable = false (the full block
  -- as before). Python: pair_own.own_vpn_guard
  -- alpha12-17: the own carry of this boot is active (marker own=true). Read-only, never raises. Python: pair_own.own_active
  -- a12-19 B (plug 12.11.2026 alpha12-18 P2: 7.5 s LAN gap while the own carry carried the LAN through the boot rollback, whose end ran
  -- FLOW-RESET-DONE): true when the own carry of this boot is active ON the channel a switch or rollback just left; its LAN flows are live
  -- (rule prio 5000), so the flow reset is skipped (FLOW-RESET-CARRIED, one log line). Otherwise false, the reset as before. Never raises.
  -- The dnsmasq restarts of that window are GL's rtp2.sh, DNS-MARK-SYNC writes only /proc/dns_mark, and the carried LAN's DNS goes to
  -- 1.1.1.1 through the carried tunnel: not changed. Python: pair_own.flow_reset_carried
  -- a12-20: ANY active own carry skips the reset (rule 5000 routes every LAN flow by the carrier, GL's mark rules are at 6000, so a
  -- GL-level switch moves no LAN flow). The reset happens when the LAN's egress really changes: a carry move off a failed carrier or a
  -- release onto GL's OTHER tunnel (flow_move, FLOW-RESET-MOVED) and every switch after the release. The role may be an id or a profile.
  function M.flow_reset_carried(env,old_id)
    local ok,res=pcall(function()
      if type(old_id)=='table' then old_id=old_id.id end
      local marker=M.carry_marker(env)
      if not active(marker) then return false end
      log(env,'FLOW-RESET-CARRIED: the own carry on '..tostring(marker.carrier)..' routes the LAN; no flow reset for '
        ..((type(old_id)=='string' and old_id~='') and old_id or '?'))
      return true
    end)
    return ok and res==true
  end
  function M.own_active(env)
    local ok,marker=pcall(M.carry_marker,env)
    return ok and active(marker)
  end
  function M.own_vpn_guard(env)
    local ok,result=pcall(function()
      local marker=M.carry_marker(env)
      if not active(marker) or type(marker.dev)~='string' or marker.dev=='' then return false end
      local devices=env.backend.devices()
      if type(devices)~='table' then return false end
      for _,d in ipairs(devices) do if d==marker.dev then return true end end
      return false
    end)
    return ok and result==true
  end
  -- boot-B (owner decision 11.11.2026 18:41; plug data alpha12-10 P7a/P1c/P10/P9b, the type B boots: no tunnel at the boot, the first
  -- one only from the resume's Start at ~140 s). Called ONCE by the service start (auto.recover, before the first early carry): with
  -- the owner's Auto on before the cut (own_gate: MT3000, boot_mode 'fast', boot_resume.wanted), a settled journal, the boot window,
  -- no session and no carry of this boot, and NO pair tunnel up (type A: GL brings one up itself), the FIRST tunnel of the saved pair
  -- is brought up (backend.tunnel_start: `ubus ... up` only when netifd reports it stopped and the owner has it enabled; no UCI). The
  -- early carry then gives it to the LAN after ONE quick probe. Short status, never raises. Python: pair_own.own_boot_start
  -- a12-31 (owner 15.11.2026, plug P4): under Stop / Auto not wanted the boot still seeds the verified WireGuard endpoint (RAM hosts line
  -- only; no tunnel is started, nothing else of ours is made); removed at the normal release. Never raises. Python: pair_own._stop_seed
  -- a12-48 H6 (lab.stop_seed): 'late' (default) = exactly this; 'off' = no seed under Stop as before -31 (seed_boot not called, nothing written); 'early'
  -- = also from the LAN ifup (lab_seed_early). On the stand every mode writes one LAB-SWITCH-ACTION line per call. Python: _stop_seed
  function M.stop_seed(env,by)
    local ok,status=pcall(function()
      local wgs=require('wg_seed')
      local mode=lab.get('stop_seed')
      if mode=='off' then
        lab.action('stop_seed','no WG seed under Stop at '..string.format('%d',math.floor(env.run.clock()))..' s (as before -31, nothing seeded)',0)
        return 'LAB-OFF'
      end
      if env.run.clock()>wgs.WG_SEED_WINDOW then return 'WINDOW' end
      -- a12-35 (plug a1233 43201 136 s, 43214 73 s: 'WG-SEED-NO-CACHE' with no reason while wgclient1 was up): the whole pair goes in;
      -- seed_boot skips an up member itself and names it (reason UP) in its WG-SEED-KEPT-STOP-SKIP line. Python: pair_own._stop_seed
      local pair=env.backend.carry_pair()
      if type(pair)~='table' then return 'ERROR' end
      local st=wgs.seed_boot(env,pair,true)
      if mode~='late' or lab.present() then
        lab.action('stop_seed','KEPT-STOP seed at '..string.format('%d',math.floor(env.run.clock()))..' s by '..tostring(by or 'the WAN watcher')..': '..tostring(st))
      end
      return st
    end)
    return ok and status or 'ERROR'
  end
  -- a12-48 H6 (coordinator 17.11.2026: under Stop the KEPT-STOP seed was 'LATE at 77 s', GL rotated): lab.stop_seed 'early' (default
  -- 'late') -> at the LAN ifup (hotplug 61-homensai-carry, auto.lua lab-seed-stop), under Stop and before wg_seed.GL_QUIET_FROM, the
  -- KEPT-STOP seed of stop_seed (RAM hosts line only, no tunnel start). One LAB-SWITCH-ACTION line. Never raises. Python: lab_seed_early
  function M.lab_seed_early(env,iface)
    local ok,status=pcall(function()
      if lab.get('stop_seed')~='early' then return 'OFF' end
      local now=env.run.clock()
      local wgs=require('wg_seed')
      if now>=wgs.GL_QUIET_FROM then
        lab.action('stop_seed','no early seed at '..string.format('%d',math.floor(now))..' s by '..tostring(iface or '-')..': GL start window (LATE)')
        return 'LATE'
      end
      local reason=M.own_gate(env)
      if reason~='BOOT-CARRY-NOT-WANTED' then return reason or 'WANTED' end
      return M.stop_seed(env,tostring(iface or '-')..' ifup')  -- its LAB-SWITCH-ACTION line names the mode and the outcome
    end)
    if ok then return status end
    return 'ERROR'
  end
  function M.own_boot_start(env)
    local ok,status=pcall(function()
      local B=env.backend
      if type(B.tunnel_start)~='function' or type(B.own_install)~='function' then return 'NONE' end
      local reason,phase,journal=M.own_gate(env)
      if reason=='BOOT-CARRY-NOT-WANTED' then M.stop_seed(env) end
      if reason~=nil then return reason end
      -- a12-65 B1 safety net (B-DIAG B1b): an open journal of a CONFIRMED return (COMMITTED, current role the primary; alpha12-64 and
      -- older; pair.open_return) is no reserve hold: the pair tunnels start as with a settled journal (tunnel_start only, no UCI)
      if phase~=nil and phase~='ROLLED-BACK' and not M.open_return(journal) then return 'JOURNAL' end
      local now=env.run.clock()
      if now>M.FAST_CARRY_WINDOW then return 'WINDOW' end
      if M.carry_session_live(env) then return 'SESSION' end
      if M.carry_marker(env)~=nil then return 'NONE' end
      local members=B.carry_pair()
      -- a12-14 A2 (owner 12.11.2026): every tunnel of the pair that is not up is started at once (Python: pair_own.own_boot_start)
      local down={}
      for _,m in ipairs(members) do if B.tunnel_up(m)~=true then down[#down+1]=m end end
      if #down==0 then return 'UP' end
      -- a12-22 (T_lan): the WireGuard endpoint seed (one volatile /tmp/hosts line from the verified cache) before the start, so the
      -- proto's first resolution answers at once; 'OFF' unless wg_seed.WG_SEED_ENABLED; its own log line; never raises
      require('wg_seed').seed_boot(env,down)
      local started={}
      for _,m in ipairs(down) do if B.tunnel_start(m)==true then started[#started+1]=tostring(m.id) end end
      if #started==0 then return 'START-REFUSED' end
      log(env,'fast boot: tunnels '..table.concat(started,', ')..' started at '..tostring(math.floor(now))..' s')
      return 'STARTED'
    end)
    if ok then return status end
    return type(status)=='table' and status.code or 'ERROR'
  end
  -- P2: the routing table of the own carry of this boot's rollback (the RAM mark of this boot and of the journal's tx, an active own
  -- marker), or nil. attest.rule_bindings then skips exactly 'prio 5000 iif br-lan lookup <table>'. Never raises.
  -- Python: pair_own.rollback_carry_table
  function M.rollback_carry_table(env)
    local ok,table_=pcall(function()
      local jok,_,journal=M.carry_journal_phase(env)
      -- a12-14 B: also while a session of this boot runs (bounded by OWN_SESSION_CEILING in own_step)
      -- a12-50: also after this boot's rollback of the same tx closed (pair.carry_rollback_done)
      if not jok or (not M.carry_rollback_live(env,journal) and not M.carry_rollback_done(env,journal) and not M.carry_session_live(env)) then return nil end
      local marker=M.carry_marker(env)
      if not active(marker) then return nil end
      local t=marker.own_table
      if type(t)~='string' or not string.match(t,'^[1-9]%d?%d?%d?%d?$') or tonumber(t)>32765 then return nil end
      return t
    end)
    if ok then return table_ end
    return nil
  end
end
return P
