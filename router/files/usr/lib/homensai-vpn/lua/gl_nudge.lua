-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-40 GL KEYPAIR NUDGE (owner decision 16.11.2026, plug P4.1 = VPN-FLT-046 / 005-011-046). Under the owner's Stop GL's
-- KEYPAIR-CREATED event (its handler /etc/hotplug.d/wireguard/ifup.sh marks wgclient1 up) can wait ~60 s in procd's one-at-a-time
-- hotplug queue behind GL's kmwan event (99-atp -> /usr/bin/atp); GL's 30 s watcher then rotates the servers (LAN at ~142-146 s instead
-- of ~85 s). The nudge runs GL's OWN handler once with that event's variables (ACTION=KEYPAIR-CREATED, ifname) only while: Auto off
-- (gate re-read every pass), the boot window, a handshake on the device (latest-handshakes > 0), GL state 'connecting', GL '_boot'
-- marker, netifd not up, GL kmwan hotplug running and GL wireguard hotplug NOT running. Nothing else (no server/profile change, no
-- Auto start, no UCI, no ifup/ifdown/restart/kick). The queued run of the same handler exits by its own checks ('_boot' removed,
-- state 'connected'). One nudge per boot (RAM claim). Log code GL-KEYPAIR-NUDGE (VPN-SET-104 / 005-005-104).
-- Python twin: gl_nudge.py (same names, constants, statuses and log lines).
local M={}
M.WINDOW=240
M.POLL=2
M.WATCH_AFTER=20
M.PASSES=math.floor(M.WINDOW/M.POLL)  -- bound of the loop independent of the clock
M.STATE_DIR='/tmp/wireguard'
M.HANDLER='/etc/hotplug.d/wireguard/ifup.sh'
M.CLAIM='/tmp/homensai-gl-nudge.claim'
-- a12-41 (plug -40 8365/8366: the nudge in the middle of GL's own rotation, 44-47 s outages): never while GL's tunnel-switch.sh runs
-- or holds a lock (/var/run/tunnel-switch*.lock); a rotation seen ends the nudge watch for the boot. Python: same names
M.SWITCH='tunnel-switch.sh'
M.SWITCH_DIR='/var/run'
M.KMWAN='/sbin/hotplug-call kmwan'
M.WGHOT='/sbin/hotplug-call wireguard'
M.FILE_MAX=4096
-- a12-43 (plug -39/-40/-41 P4/P8, 27 boots: every action on wgclient1 inside or near GL's start window - watcher timeout 77-82 s, then
-- tunnel-switch - made GL's rotation worse; -39 without any action lost 11-12 s): the nudge only before QUIET_FROM s of uptime; a GL
-- rotation is observed to its end untouched, one line at its start and one at its end, once per boot (ROTATION_SEEN); an UP tunnel is
-- still watched until ROTATION_WATCH. Python: same names
M.QUIET_FROM=75
M.ROTATION_SEEN='/tmp/homensai-gl-rotation.seen'
M.ROTATION_WATCH=120

local function iface_ok(s)
  return type(s)=='string' and (string.match(s,'^wgclient[1-9]$') or string.match(s,'^wgclient[1-9]%d$')
    or string.match(s,'^wgclient[1-9]%d%d$') or string.match(s,'^wgclient[1-9]%d%d%d$'))~=nil
end
M.iface_ok=iface_ok

-- raw reads -> {state,boot,handshake,up,kmwan,wg_hotplug}. Pure (shared cases with the Python twin)
function M.parse(state_text,boot,handshakes_text,status_text,ps_text,switch_lock)
  local state=nil
  if type(state_text)=='string' and #state_text<=M.FILE_MAX then
    state=string.match(state_text,'^%s*(.-)%s*$')
    if state=='' then state=nil end
  end
  local hs=false
  if type(handshakes_text)=='string' and #handshakes_text<=65536 then
    for line in (handshakes_text..'\n'):gmatch('([^\n]*)\n') do
      line=line:gsub('\r$','')
      local value=string.match(line,'^%S+\t(%d+)$')
      if value and #value<=12 and tonumber(value)>0 then hs=true end
    end
  end
  local up=type(status_text)=='string' and string.find(status_text,'"up":%s*true')~=nil
  local ps=type(ps_text)=='string' and ps_text or ''
  return {state=state,boot=boot==true,handshake=hs,up=up,kmwan=string.find(ps,M.KMWAN,1,true)~=nil,
          wg_hotplug=string.find(ps,M.WGHOT,1,true)~=nil,switching=switch_lock==true or string.find(ps,M.SWITCH,1,true)~=nil}
end

-- -> 'UP' | 'NUDGE' | 'WAIT'. Pure
function M.decide(obs)
  if type(obs)~='table' then return 'WAIT' end
  if obs.switching==true then return 'SWITCHING' end  -- a12-41
  if obs.up==true then return 'UP' end
  if obs.state=='connecting' and obs.boot==true and obs.handshake==true and obs.kmwan==true and obs.wg_hotplug~=true then return 'NUDGE' end
  return 'WAIT'
end

function M.read(path)
  local f=io.open(path,'r')
  if not f then return nil end
  local text=f:read(M.FILE_MAX+1)
  f:close()
  return text
end
function M.exists(path) return os.rename(path,path)==true end
-- a12-40 (Nano round 9, E lua-popen-no-timeout): bounded like the Python twin (timeout=5): the detected 'timeout 5 ' / 'timeout -t 5 '
-- prefix (capabilities.lua), '' when the system has none (then as before).
function M.run(cmd)
  local okp,prefix=pcall(function() return require('capabilities').timeout_prefix(5) end)
  if not okp or type(prefix)~='string' then prefix='' end
  local h=io.popen(prefix..cmd..' 2>/dev/null')
  if not h then return nil end
  local text=h:read('*a')
  h:close()
  return text
end

-- a12-41: one of GL's tunnel-switch locks exists; any doubt is true. Python: switch_lock
function M.switch_lock()
  local ok,res=pcall(function()
    local okfs,nfs=pcall(require,'nixio.fs')
    if okfs and type(nfs)=='table' and nfs.dir then
      local iter=nfs.dir(M.SWITCH_DIR)
      if not iter then return false end
      for name in iter do if string.match(name,'^tunnel%-switch.*%.lock$') then return true end end
      return false
    end
    local text=M.run('ls '..M.SWITCH_DIR)
    if text==nil then return true end
    for name in string.gmatch(text,'[^\n]+') do if string.match(name,'^tunnel%-switch.*%.lock$') then return true end end
    return false
  end)
  if ok then return res end
  return true
end
-- a12-41: GL's tunnel-switch.sh runs or holds a lock now; never raises (any doubt: true). Python: switching
function M.switching()
  local ok,res=pcall(function() return M.switch_lock() or string.find(M.run('ps w') or '',M.SWITCH,1,true)~=nil end)
  if ok then return res end
  return true
end
-- read-only observation of one GL WireGuard client; never raises
function M.observe(iface)
  local ok,obs=pcall(function()
    if not iface_ok(iface) then return M.parse(nil,false,nil,nil,nil) end
    return M.parse(M.read(M.STATE_DIR..'/'..iface..'_state'),M.exists(M.STATE_DIR..'/'..iface..'_boot'),
      M.run('wg show '..iface..' latest-handshakes'),M.run('ubus -t 3 call network.interface.'..iface..' status'),M.run('ps w'),M.switch_lock())
  end)
  if ok and type(obs)=='table' then return obs end
  return M.parse(nil,false,nil,nil,nil)
end

-- true once per boot (RAM directory claim; mkdir is atomic)
function M.claim()
  local ok,rc=pcall(os.execute,'mkdir '..M.CLAIM..' 2>/dev/null')
  return ok and (rc==0 or rc==true)
end

-- a12-41 (Nano round 9, E claim-before-spawn): a spawn that failed gives the claim back. Python: release
function M.release()
  pcall(os.execute,'rmdir '..M.CLAIM..' 2>/dev/null')
end

-- GL's own handler with the event variables, detached; the interface name is checked (only wgclient<N> reaches the shell)
function M.spawn(iface)
  if not iface_ok(iface) then return false end
  local ok,rc=pcall(os.execute,'ACTION=KEYPAIR-CREATED ifname='..iface..' /bin/sh '..M.HANDLER..' </dev/null >/dev/null 2>&1 &')
  return ok and (rc==0 or rc==true)
end

-- the WireGuard client of the saved pair or nil; never raises
function M.wg_member(env)
  local ok,member=pcall(function()
    for _,m in ipairs(env.backend.carry_pair()) do
      if type(m)=='table' and iface_ok(m.interface) then return m end
    end
    return nil
  end)
  if ok then return member end
  return nil
end

-- a12-43: GL's tunnel-switch rotates the servers: never touched. Once per boot (ROTATION_SEEN) one line at its start and one at its
-- end; between them only observation (POLL steps, the gate re-read, bounded by WINDOW and PASSES). Never raises. Python: rotation
-- a12-48 (H5, stand switch lab.gl_nudge_poll; default 2 s = POLL/PASSES as before): -> poll seconds, passes. Python: poll_passes
function M.poll_passes()
  local ok,lab=pcall(require,'lab_switch')
  if not ok or lab.is_default('gl_nudge_poll') then return M.POLL,M.PASSES end
  local poll=lab.get('gl_nudge_poll')
  if type(poll)~='number' or poll<1 or poll~=math.floor(poll) then return M.POLL,M.PASSES end  -- Nano review of -48 (X2). Python: same
  return poll,math.floor(M.WINDOW/poll)
end
function M.rotation_claim()
  local ok,rc=pcall(os.execute,'mkdir '..M.ROTATION_SEEN..' 2>/dev/null')
  return ok and (rc==0 or rc==true)
end
function M.rotation(iface,now,allowed,log,uptime,sleep)
  local ok,status=pcall(function()
    local poll,passes=M.poll_passes()  -- a12-48 H5
    if not M.rotation_claim() then return 'switching' end
    log(string.format('GL-KEYPAIR-NUDGE: %s SKIPPED: GL tunnel-switch or its route-policy reload is running at %d s; GL finishes it untouched, the devices have no '
      ..'VPN internet until it ends',iface,math.floor(now)))
    for _=1,passes do
      sleep(poll)
      now=tonumber(uptime()) or 0
      if now>M.WINDOW then return 'window' end
      if allowed()~=true then return 'stop' end
      if M.switching()==false then
        local obs=M.observe(iface)
        log(string.format('GL-KEYPAIR-NUDGE: %s GL tunnel-switch ended at %d s (netifd %s, GL state %s)',iface,math.floor(now),
          obs.up==true and 'up' or 'not up',tostring(obs.state or '-')))
        pcall(os.execute,'rmdir '..M.ROTATION_SEEN..' 2>/dev/null')  -- a12-45 (Nano round 12 finding 7): one claim per rotation. Python: rotation
        return 'switching'
      end
    end
    return 'window'
  end)
  if ok then return status end
  return 'switching'
end

local function quiet_line(log,iface,now)
  log(string.format('GL-KEYPAIR-NUDGE: %s not nudged at %d s: the GL start window runs from %d s; GL finishes its start untouched',
    iface,math.floor(now),M.QUIET_FROM))
end

-- the Stop boot loop (pair.carry_watch on BOOT-CARRY-NOT-WANTED). allowed() re-reads the gate, log(text), uptime() seconds,
-- sleep(seconds). Statuses as in the Python twin (a12-43: + 'switching', 'quiet'; the nudge only before QUIET_FROM). Never raises
function M.watch(env,allowed,log,uptime,sleep)
  sleep=sleep or function(s) os.execute('sleep '..tostring(s)) end
  local ok,status=pcall(function()
    local poll,passes=M.poll_passes()  -- a12-48 H5 (default: POLL / PASSES)
    local member=M.wg_member(env)
    if member==nil then return 'no-wg' end
    local iface=member.interface
    local now
    local found=false
    local gl_seen,quiet,seen_up=false,false,false
    local function ended()
      if seen_up then return 'up' end
      if not gl_seen then return 'no-gl' end
      if quiet then return 'quiet' end
      return 'window'
    end
    for _=1,passes do
      now=tonumber(uptime()) or 0
      if seen_up and now>=M.ROTATION_WATCH then return 'up' end
      if now>M.WINDOW then return ended() end
      if allowed()~=true then return 'stop' end
      if not M.exists(M.STATE_DIR) then  -- GL's proto has not set up any client YET in this boot: re-checked every pass (a12-40)
        sleep(poll)
      else
        gl_seen=true
        local verdict=M.decide(M.observe(iface))
        if verdict=='SWITCHING' then return M.rotation(iface,now,allowed,log,uptime,sleep) end
        if verdict=='UP' or seen_up then
          -- a12-43: netifd up = nothing to do, but GL's watcher may still rotate (its state 'connecting'): observed to ROTATION_WATCH
          seen_up=true
        elseif verdict=='NUDGE' then
          if now<M.QUIET_FROM then found=true;break end
          if not quiet then quiet=true;quiet_line(log,iface,now) end
        end
        sleep(poll)
      end
    end
    if not found then return ended() end
    if allowed()~=true then return 'stop' end  -- a12-41 (E nudge-gate-before-spawn)
    if M.switching() then return M.rotation(iface,now,allowed,log,uptime,sleep) end  -- a12-41: GL's rotation began during the probes
    local later=tonumber(uptime()) or 0
    if later>=M.QUIET_FROM then quiet_line(log,iface,later);return 'quiet' end  -- a12-43: the probes took us into GL's window
    if not M.claim() then return 'claimed' end  -- one nudge per boot
    if not M.spawn(iface) then
      M.release()  -- a12-41 (E claim-before-spawn)
      log(string.format('GL-KEYPAIR-NUDGE: %s SPAWN-FAILED at %d s',iface,math.floor(now)));return 'spawn-failed'
    end
    log(string.format('GL-KEYPAIR-NUDGE: %s handshake, GL state connecting, _boot, netifd not up, kmwan hotplug running: GL handler ifup.sh '
      ..'KEYPAIR-CREATED started at %d s (%s)',iface,math.floor(now),tostring(member.id or '?')))
    local start=now
    for _=1,math.floor(M.WATCH_AFTER/poll)+1 do
      if (tonumber(uptime()) or 0)-start>M.WATCH_AFTER then break end
      if allowed()~=true then return 'stop' end  -- a12-41 (E nudge-gate-after-spawn)
      local obs=M.observe(iface)
      if obs.up==true then
        log(string.format('GL-KEYPAIR-NUDGE: %s UP at %d s (GL state %s)',iface,math.floor(tonumber(uptime()) or 0),tostring(obs.state or '-')))
        return 'nudged-up'
      end
      sleep(poll)
    end
    local obs=M.observe(iface)
    log(string.format('GL-KEYPAIR-NUDGE: %s NOT-UP after %d s (GL state %s)',iface,M.WATCH_AFTER,tostring(obs.state or '-')))
    return 'nudged-not-up'
  end)
  if ok then return status end
  return 'error'
end

return M
