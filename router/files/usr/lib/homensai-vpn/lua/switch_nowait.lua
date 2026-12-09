-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- switch_nowait.lua (a12-66, private/fix-a1266/SWITCH-FIX.ru.md): the pure rules of the pair switch that never waits for GL.
--
-- Live 21.11.2026 (private/fix-a1265/SRV-SINGLE-TEST.ru.md a1/a3/a5, a4): every WG->OpenVPN switch of the pair ran the stock
-- /usr/bin/rtp2.sh (the fast kernel path refused the lane layout, and the stand had fast_switch '0'); while GL itself re-raised the dead
-- WireGuard, rtp2.sh did not finish in ~50 s (COMMAND-FAILED at rtp-dispatch) -> KERNEL-POLICY-UNVERIFIED -> ROLLBACK-GIVEN-UP; a return
-- took 221 s. The switch now writes the pair's two ROUTE_POLICY jumps directly (one atomic iptables-restore, lanes untouched) after the
-- UCI order is committed, proves the result by the kernel attestation and the live probe through the destination, and does not wait for
-- GL's worker to go quiet. GL rewriting the pair's jumps afterwards is re-asserted at most REASSERT_LIMIT times (never a loop).
-- Pure: no I/O. Python twin: switch_nowait.py; shared cases: router/tests/switch_nowait_cases.json.
local M={}

M.REASSERT_LIMIT=3     -- re-asserts of the pair's jumps per transaction; the next drift refuses PAIR-FAST-REASSERT-LIMIT (normal rollback)
M.REASSERT_SPACING=2   -- s between two re-asserts (GL's own rebuild gets the time to finish; never a tight fight)
-- blockers of the diagnostic that only say "GL's worker is busy" (the diagnostic still resolved the pair). VENDOR-SETTLING is not one:
-- it comes without a selection (a half-built channel) and stays a refusal.
M.TOLERATED={['VENDOR-WORKER-BUSY']=true,['VENDOR-WORKER-QUIET-UNVERIFIED']=true}

local function dict(v) if type(v)=='table' then return v end;return {} end
local canon=require('canon')
-- numbers only (Python: int/float, not bool); a decoded JSON float (canon float) counts as its number
local function num(v)
  if canon.is_float(v) then v=canon.number(v) end
  if type(v)=='number' and v==v then return v end
  return nil
end

M.COMMIT_HOLD=60       -- s after the direct write: the COMMIT waits while GL's worker is busy (Nano a12-66 X1), then commits anyway
-- hold(busy, now, written_at, hold, deadline_left) -> true while the commit should wait: GL's worker is busy (a rebuild that may have read the
-- order before our commit can still land), less than `hold` seconds since the direct write, and the transaction keeps more than 10 s.
-- The LAN already runs on the destination (VPN-only guard); only the journal's COMMITTED waits, the loop re-asserts a drift meanwhile.
function M.hold(busy,now,written_at,hold,deadline_left)
  now,written_at,hold,deadline_left=num(now),num(written_at),num(hold) or M.COMMIT_HOLD,num(deadline_left)
  if busy~=true or now==nil or written_at==nil then return false end
  if deadline_left~=nil and deadline_left<=10 then return false end
  return now-written_at<hold
end

-- the owner setting (inventory: main.switch_nowait = option ~= '0'); absent = on
function M.enabled(settings) return dict(settings).switch_nowait~=false end

-- gate(blockers, has_current) -> 'clear' | 'tolerated' | 'blocked'
--   clear: no blocker; tolerated: only GL-busy blockers and the pair still resolved; blocked: anything else
function M.gate(blockers,has_current)
  if type(blockers)~='table' or #blockers==0 then return 'clear' end
  if has_current~=true then return 'blocked' end
  for _,b in ipairs(blockers) do if not M.TOLERATED[b] then return 'blocked' end end
  return 'tolerated'
end

-- active(facts) -> true when this transaction takes the no-wait path:
--   facts.pair (a pair transition), facts.reapply (a kernel repair: never - it may need GL's full rebuild),
--   facts.setting (switch_nowait), facts.fast (fast_switch), facts.ready (the direct kernel write is possible on the live graph)
function M.active(facts)
  facts=dict(facts)
  return facts.pair==true and facts.reapply~=true and facts.setting==true and facts.fast==true and facts.ready==true
end

-- a12-71 (B2, MT3000 22.11.2026 stand -70 with 3 lanes): the restore of a pair (rollback, rescue, held fallback, recovery) may take the pair-only
-- direct write of the lane layout: a pair journal, not a kernel repair, the setting and fast_switch on. Whether the live graph can be planned
-- decides apply_fast itself (an unplannable graph falls back to the vendor rebuild). Python: switch_nowait.restore_lanes
function M.restore_lanes(facts)
  facts=dict(facts)
  return facts.pair==true and facts.reapply~=true and facts.setting==true and facts.fast==true
end
-- after the direct write of a restore GL's worker may still be busy: only that blocker (the pair resolved) is tolerated, never a wait of
-- SETTLE_SECONDS - the proof is the kernel attestation. Python: switch_nowait.restore_tolerated
function M.restore_tolerated(blockers,has_current,fast_used)
  return fast_used==true and M.gate(blockers,has_current)=='tolerated'
end

-- a12-71 (boot, MT3000 23.11.2026 stand -70, the internal design notes C11-1): the held journal of the last run was refused KERNEL-POLICY-UNVERIFIED for 13
-- minutes (site diag:VENDOR-WORKER-BUSY, not repairable) although the direct write of the restore was plannable: the first attestation of the restore
-- stopped at the GL diagnostic, so it had no kernel fingerprint. With the direct write plannable (rollback.direct_ready) GL busy is no blocker of it.
-- Python: switch_nowait.diag_foreign
M.ALLOWED_DIAGNOSTIC={['RESERVE-NOT-CONNECTED']=true,['PROFILE-IDENTITY-CHANGED']=true,['VENDOR-SETTLING']=true,['OBSERVATION-STALE']=true,
  ['VENDOR-IDENTITY-UNKNOWN']=true}
function M.diag_foreign(blockers,tolerate_busy)
  if type(blockers)~='table' then return {'?'} end
  local out,seen={},{}
  for _,b in ipairs(blockers) do
    local name=type(b)=='string' and b or '?'
    local ok=type(b)=='string' and (M.ALLOWED_DIAGNOSTIC[b]==true or (tolerate_busy==true and M.TOLERATED[b]==true))
    if not ok and not seen[name] then seen[name]=true;out[#out+1]=name end
  end
  table.sort(out)
  return out
end

-- reassert(state, facts) -> action, new state
--   state {count=, last=} (nil = none yet); facts {drift=true|false|nil, now=<monotonic s>, limit=, spacing=}
--   drift false -> 'none'; drift nil (the graph cannot be planned now, e.g. GL mid-rebuild) -> 'wait' (not counted; the attestation decides);
--   drift true: count >= limit -> 'limit'; less than spacing since the last -> 'wait'; else 'reassert' (count+1, last=now)
function M.reassert(state,facts)
  state=dict(state);facts=dict(facts)
  local count=num(state.count) or 0
  local last=num(state.last)
  local limit=num(facts.limit) or M.REASSERT_LIMIT
  local spacing=num(facts.spacing) or M.REASSERT_SPACING
  local out={count=count,last=last}
  if facts.drift==false then return 'none',out end
  if facts.drift~=true then return 'wait',out end
  if count>=limit then return 'limit',out end
  local now=num(facts.now)
  if last~=nil and now~=nil and now-last<spacing then return 'wait',out end
  out.count=count+1;out.last=now
  return 'reassert',out
end

-- lanes_above(mangle, skip_list) -> the lane layout the pair-only direct write accepts: in mangle ROUTE_POLICY every jump of a lane tunnel
-- (skip_list) stands above the pair's exactly two jumps, no tunnel jumps twice, at least one lane (the runtime also checks the full shape:
-- kernel.attest_route). Lines split like Python's str.splitlines (fast_policy.splitlines).
local JUMP='-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL'
function M.lanes_above(mangle,skip)
  if type(mangle)~='string' or type(skip)~='table' then return false end
  local lanes_set,any={},false
  for _,s in ipairs(skip) do if type(s)=='string' then lanes_set[s]=true;any=true end end
  if not any then return false end
  local fp=require('fast_policy')
  local ids={}
  for _,line in ipairs(fp.splitlines(mangle)) do
    if string.sub(line,1,16)=='-A ROUTE_POLICY ' then
      local last=line
      local at=1
      while true do local a,b=string.find(line,' -j ',at,true);if not a then break end;last=string.sub(line,b+1);at=a+1 end
      if string.find(last,'_ROUTE_POLICY',1,true) then
        local id=string.sub(line,1,#JUMP)==JUMP and string.match(string.sub(line,#JUMP+1),'^([0-9]+)_ROUTE_POLICY$') or nil
        if not id or #id>8 then return false end
        ids[#ids+1]=id
      end
    end
  end
  local seen,lane_max,pair_min,pairs_n,lanes_n={},nil,nil,0,0
  for i,id in ipairs(ids) do
    if seen[id] then return false end
    seen[id]=true
    if lanes_set[id] then lanes_n=lanes_n+1;lane_max=i else pairs_n=pairs_n+1;if pair_min==nil then pair_min=i end end
  end
  return lanes_n>=1 and pairs_n==2 and lane_max<pair_min
end

return M
