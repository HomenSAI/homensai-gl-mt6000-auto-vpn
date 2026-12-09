-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- net_canary.lua: a12-70 A70-HANG A (the internal design notes), the second way of the owner option «Перезагрузка при зависании
-- сети» (net_freeze_reboot, DEFAULT OFF) on a kernel WITHOUT kernel.hung_task_panic (the MT3000 GL kernel: net_freeze.lua says
-- NET-FREEZE-UNSUPPORTED). H1 (docs/KNOWN-LIMITATIONS.md): the GL mtkhnat driver blocks the shared events workqueue of CPU0
-- (entry_delete_by_mac) and the router stays dead 4-21 min before it reboots by itself (22.11.2026: 06:08, 09:17, 10:43). User space
-- still runs in H1 (the h1_sentinel of 19.11 wrote its dump), so procd keeps feeding the hardware watchdog and nothing reboots.
-- The canary: every EVERY s a short child writes /proc/sys/vm/stat_refresh, which runs refresh_vm_stats on EVERY CPU through that same
-- events workqueue (schedule_on_each_cpu) and waits for it. A child that has not come back after STUCK s means the events queue of a
-- CPU is stuck: the monitor writes the evidence record on flash and reboots (sysrq s, b) - about 2 min instead of 4-21 min. Never in
-- the first BOOT_GRACE s of uptime, never twice within LOOP_GUARD s of wall time (a boot loop is held and named). Pure logic, no I/O.
-- Python twin: net_canary.py (shared cases router/tests/net_canary_cases.json).
-- a12-70 NANO-A: the child writes its own pid first (M.PID); a running child whose process is gone (alive=false: killed, OOM, a service
-- restart) is lost, not stuck - it is spawned again, never a reboot (a child blocked in the stat_refresh write is in D state and stays
-- in /proc). The loop guard also holds when the wall clock is BEHIND the last canary reboot (MT3000 has no RTC: after the sysrq reboot
-- the clock restarts from sysfixtime until NTP syncs), so an unsynced clock can never turn the guard off.
local canon=require('canon')
local M={}
local NULL=canon.null
M.EVERY=30;M.STUCK=90;M.BOOT_GRACE=300;M.LOOP_GUARD=1800
M.TRIGGER='/proc/sys/vm/stat_refresh'
M.START='net-canary.start';M.DONE='net-canary.done';M.PID='net-canary.pid'  -- RAM (runtime): the child's pid and uptime stamps
M.RECORD='net-canary-reboot.json'                    -- flash (persist): the last reboot of the canary
M.ARMED='NET-FREEZE-CANARY-ARMED';M.REBOOT='NET-FREEZE-CANARY-REBOOT';M.REBOOTED='NET-FREEZE-CANARY-REBOOTED';M.HELD='NET-FREEZE-CANARY-HELD'

local function finite(x) return type(x)=='number' and x==x and x~=math.huge and x~=-math.huge end

-- decide{enabled,supported,uptime,started,done,alive,last_reboot,wall} -> {action=,stuck=,code=}
--   alive: true/false when the child's pid was read (false = its process is gone), nil when unknown (old behaviour)
--   action: 'off' | 'unsupported' | 'spawn' | 'wait' | 'reboot' | 'held'
function M.decide(s)
  s=type(s)=='table' and s or {}
  if s.enabled~=true then return {action='off',stuck=NULL,code=NULL} end
  if s.supported~=true then return {action='unsupported',stuck=NULL,code=NULL} end
  local up=s.uptime
  if not finite(up) or up<0 then return {action='wait',stuck=NULL,code=NULL} end
  local started=finite(s.started) and s.started or nil
  local done=finite(s.done) and s.done or nil
  if started~=nil and started>up then started=nil end  -- a stamp of an earlier boot
  local running=started~=nil and (done==nil or done<started)
  if running and s.alive==false then return {action='spawn',stuck=NULL,code=NULL} end  -- a lost child, not a stuck queue
  if running then
    local stuck=up-started
    if stuck<M.STUCK then return {action='wait',stuck=stuck,code=NULL} end
    if up<M.BOOT_GRACE then return {action='wait',stuck=stuck,code=NULL} end
    if M.guard_held(s) then return {action='held',stuck=stuck,code=M.HELD} end  -- NETWD/M7: the shared boot-loop guard
    return {action='reboot',stuck=stuck,code=M.REBOOT}
  end
  if started==nil or up-started>=M.EVERY then return {action='spawn',stuck=NULL,code=NULL} end
  return {action='wait',stuck=NULL,code=NULL}
end

-- the child: its own uptime stamps around the trigger write (sh, backgrounded by the caller)
function M.child_script(start_path,done_path,pid_path)
  -- the child's pid first (field 4 of cut's /proc/self/stat = the shell that then blocks in the write)
  local head=pid_path and string.format("cut -d' ' -f4 /proc/self/stat > '%s'; ",pid_path) or ''
  return head..string.format("cut -d' ' -f1 /proc/uptime > '%s'; echo 1 > %s; cut -d' ' -f1 /proc/uptime > '%s'",start_path,M.TRIGGER,done_path)
end
-- the reboot: sync, then the immediate reboot (root's /proc/sysrq-trigger ignores the kernel.sysrq mask); reboot -f if that fails
M.REBOOT_SCRIPT="echo s > /proc/sysrq-trigger; sleep 3; echo b > /proc/sysrq-trigger; sleep 5; reboot -f"

function M.parse_stamp(text)
  if type(text)~='string' then return nil end
  local v=tonumber(string.match(text,'^%s*([0-9]+%.?[0-9]*)%s*$') or '')
  if finite(v) then return v end
  return nil
end

function M.parse_pid(text)
  if type(text)~='string' then return nil end
  local d=string.match(text,'^%s*([1-9]%d*)%s*$')
  if d and #d<=10 then return tonumber(d) end
  return nil
end

-- a12-70 NETWD (Codex M7; Python: net_canary.elapsed/history/guard_held/remember): the boot-loop guard shared by the canary and the
-- TX-hang path. Every reboot of either path is kept in the record as {wall, uptime, boot} (the last M.HISTORY). The time elapsed since
-- a reboot is the monotonic difference when it was written in THIS boot (same boot ID); for an earlier boot it is at least the current
-- uptime (the reboot came before this boot started), and the wall difference only when that is larger - a router without an RTC whose
-- clock restarted behind the record (sysfixtime until NTP) is never held for ever: after LOOP_GUARD s of uptime the guard opens.
M.MAX_PER_HOUR=2;M.HOUR=3600;M.HISTORY=4
M.BOOT_ID='/proc/sys/kernel/random/boot_id'
local function nonempty(x) return type(x)=='string' and x~='' end
function M.elapsed(entry,now)
  entry=type(entry)=='table' and entry or {};now=type(now)=='table' and now or {}
  local up=now.uptime
  if not finite(up) then return nil end
  if nonempty(now.boot) and now.boot==entry.boot and finite(entry.uptime) then return math.max(0,up-entry.uptime) end
  if finite(now.wall) and finite(entry.wall) then return math.max(now.wall-entry.wall,up) end
  return up
end
function M.history(row)
  if type(row)~='table' or row==NULL then return {} end
  local out={}
  local num=canon.number  -- decoded floats are wrapped (canon.float)
  if type(row.history)=='table' and row.history~=NULL then
    for _,e in ipairs(row.history) do
      if type(e)=='table' and e~=NULL and finite(num(e.wall)) then
        out[#out+1]={wall=num(e.wall),uptime=finite(num(e.uptime)) and num(e.uptime) or nil,boot=nonempty(e.boot) and e.boot or nil}
      end
    end
  end
  if #out==0 and finite(num(row.time)) then out={{wall=num(row.time),uptime=finite(num(row.uptime)) and num(row.uptime) or nil}} end
  local cut={};for i=math.max(1,#out-M.HISTORY+1),#out do cut[#cut+1]=out[i] end
  return cut
end
-- s: {history={entries}, uptime, wall, boot} or the old {last_reboot, wall, uptime} -> true: no reboot now
function M.guard_held(s)
  s=type(s)=='table' and s or {}
  local rows=(type(s.history)=='table' and s.history~=NULL) and s.history or nil
  if rows==nil then rows=finite(s.last_reboot) and {{wall=s.last_reboot}} or {} end
  local now={wall=s.wall,uptime=s.uptime,boot=s.boot}
  local loop=(finite(s.loop_guard) and s.loop_guard>0) and s.loop_guard or M.LOOP_GUARD  -- a12-72d: the KMEM path has its own limits
  local per_hour=(finite(s.max_per_hour) and s.max_per_hour>0) and s.max_per_hour or M.MAX_PER_HOUR
  local hour=0
  for _,e in ipairs(rows) do
    local x=M.elapsed(e,now)
    if x==nil then return true end  -- no uptime: never a reboot on a guess
    if x<loop then return true end
    if x<M.HOUR then hour=hour+1 end
  end
  return hour>=per_hour
end
function M.remember(row,now)
  local rows=M.history(row)
  rows[#rows+1]={wall=now.wall,uptime=now.uptime,boot=nonempty(now.boot) and now.boot or nil}
  local cut={};for i=math.max(1,#rows-M.HISTORY+1),#rows do cut[#cut+1]=rows[i] end
  return cut
end

-- a12-70 NETWD (the internal design notes §1, §7 P1; Python: net_canary.decide_tx): the MediaTek frame engine TX
-- hang. The kernel logs «mtk_soc_eth ... eth0: transmit timed out» every ~5 s and «No need to do FE reset !», the whole network path
-- is dead, conntrack is frozen, user space runs on (the hardware watchdog never fires) - 10-21 min or a power cut. The signal: a NEW
-- kernel line «ethN: transmit timed out» (N 0/1), or eth0 TX packets AND the conntrack count unchanged for FROZEN s while the carrier
-- is up, a default route exists and LAN clients are present. WAN simply down (no carrier or no default route) never fires.
M.TX_IFACE='eth0';M.FROZEN=60;M.REBOOT_WAIT=10
M.TXHANG='NET-FREEZE-TXHANG-REBOOT'
-- a12-71 OP-M1 (Opus review 22.11): the record of a reboot could not be written (flash full / read-only) - no reboot, the loop guard has
-- no memory without it (VPN-SYS-078)
M.RECORD_FAILED='NET-FREEZE-RECORD-FAILED'
-- a12-71 OPA-2b: the watch reads eth0 TX counters. That is the right interface only where the MediaTek frame engine hang was
-- observed (MT3000, board glinet,mt3000-snand: the WAN port is eth0). On the MT6000 eth0 is the DSA master of the wired LAN ports
-- (WAN and Wi-Fi do not go through it): there the counters say nothing, so the watch is off with the honest code (VPN-SYS-079)
M.NOT_FOR_DEVICE='NET-FREEZE-TXHANG-NOT-FOR-THIS-DEVICE'
M.TX_BOARDS={['glinet,mt3000-snand']=true}
M.BOARD_FILE='/tmp/sysinfo/board_name'
function M.tx_supported(board_text)
  if type(board_text)~='string' then return false end
  local name=string.match(board_text,'^%s*([^%s]+)%s*$')
  return name~=nil and M.TX_BOARDS[name]==true
end
-- a12-71 OPA-2a (Opus review 22.11): ONE kernel line «transmit timed out» is no proof (a link pause or a PHY renegotiation may log one and
-- the queue lives on). The reboot needs the line to REPEAT in a later pass at least CONFIRM s after the first one and eth0 TX packets not
-- to have grown since: a real hang logs every ~5 s and sends nothing. Option net_freeze_confirm_s (0..CONFIRM_MAX, default CONFIRM_S);
-- 0 = the old behaviour (the first new line is enough). A candidate without a new line for CONFIRM_WINDOW s is forgotten.
M.CONFIRM_S=15;M.CONFIRM_MAX=120;M.CONFIRM_WINDOW=60
-- a12-71 Nano X1 (nano-review-wt-a1270): 20 s of unchanged counters is no hang - a quiet router sends a WireGuard keepalive only every
-- 25 s. FROZEN is now 60 s (option net_freeze_frozen_s, 20..FROZEN_MAX) AND the counters must have been ALIVE before: eth0 TX packets
-- changed at least ACTIVE_MIN times within an ACTIVE_WINDOW s span that ended where the freeze began (the monitor's own probes alone
-- move the counter every pass on a healthy router). A router whose counters never moved is not «frozen», it is idle.
M.FROZEN_MAX=600;M.ACTIVE_MIN=3;M.ACTIVE_WINDOW=300
function M.frozen_s(value)  -- the option as a whole number 20..FROZEN_MAX (a string from uci too), else FROZEN
  local v=type(value)=='string' and string.match(value,'^%d+$') and tonumber(value) or value
  if finite(v) and v%1==0 and v>=20 and v<=M.FROZEN_MAX then return v end
  return M.FROZEN
end
function M.confirm_s(value)  -- the option as a whole number 0..CONFIRM_MAX, else the default (a string from uci too)
  local v=type(value)=='string' and string.match(value,'^%d+$') and tonumber(value) or value
  if finite(v) and v%1==0 and v>=0 and v<=M.CONFIRM_MAX then return v end
  return M.CONFIRM_S
end
M.TXHANG_DIR='net-txhang-evidence'
M.KMSG_COMMAND="dmesg 2>/dev/null | grep -F 'transmit timed out' | tail -n 8"

local function lines_of(text)
  local out={}
  for line in string.gmatch(type(text)=='string' and text or '','[^\n]+') do out[#out+1]=line end
  return out
end
-- the kernel lines of KMSG_COMMAND, the last seen stamp (nil: first read) -> iface of a NEW line or nil, the new stamp
function M.parse_tx_timeout(text,last)
  local top=finite(last) and last or nil
  local hit=nil
  local all=lines_of(text)
  for i=math.max(1,#all-63),#all do
    local line=all[i]
    local ts=tonumber(string.match(line,'^%s*%[%s*([0-9]+%.[0-9]+)%]') or '')
    local pre,iface=string.match(line,'(.?)(eth[01]): transmit timed out')
    if pre and string.find(pre,'[%w_]') then iface=nil end
    if finite(ts) and iface then
      if finite(last) and ts>last then hit=iface end
      if top==nil or ts>top then top=ts end
    end
  end
  return hit,top or 0
end
function M.has_default_route(text)
  local all=lines_of(text)
  for i=2,#all do
    local f={};for w in string.gmatch(all[i],'%S+') do f[#f+1]=w end
    if #f>=8 and f[2]=='00000000' and f[8]=='00000000' then return true end
  end
  return false
end
function M.lan_clients(text)
  local all,n=lines_of(text),0
  for i=2,#all do
    local f={};for w in string.gmatch(all[i],'%S+') do f[#f+1]=w end
    if #f>=6 and f[3]=='0x2' and string.sub(f[6],1,6)=='br-lan' then n=n+1 end
  end
  return n
end
-- s {enabled,tx_supported,uptime,carrier,route,clients,tx,ct,kmsg,held,confirm,frozen_s}, mem {tx,ct,since,mv_n,mv_t0,k_since,k_last,k_tx,k_n}
-- -> decision {action,reason,frozen,code,pending}, new mem. action off|unsupported|down|watch|wait|reboot|held
-- (pending: a kernel line is waiting for its confirmation, see CONFIRM_S)
function M.decide_tx(s,mem)
  s=type(s)=='table' and s or {};mem=type(mem)=='table' and mem or {}
  local none={}
  if s.enabled~=true then return {action='off',reason=NULL,frozen=NULL,code=NULL},none end
  if s.tx_supported==false then return {action='unsupported',reason=NULL,frozen=NULL,code=M.NOT_FOR_DEVICE},none end
  local up=s.uptime
  if s.carrier~=true or s.route~=true or not finite(up) then
    return {action='down',reason=NULL,frozen=NULL,code=NULL},none  -- WAN simply down: never a reboot
  end
  local frozen=nil;local new=none
  -- the span of TX movement before the freeze (Nano X1): mv_n changes of the TX counter, the first one at mv_t0 (all within ACTIVE_WINDOW)
  local mv_n,mv_t0=mem.mv_n,mem.mv_t0
  if not (finite(mv_n) and finite(mv_t0)) or mv_t0>up then mv_n,mv_t0=0,nil end
  if finite(s.tx) and finite(s.ct) and finite(s.clients) and s.clients>0 then
    if mem.tx==s.tx and mem.ct==s.ct and finite(mem.since) and mem.since<=up then new={tx=mem.tx,ct=mem.ct,since=mem.since};frozen=up-mem.since
    else
      new={tx=s.tx,ct=s.ct,since=up}
      if finite(mem.tx) and mem.tx~=s.tx then  -- the TX counter moved since the last pass: the path was alive
        if mv_t0==nil or up-mv_t0>M.ACTIVE_WINDOW then mv_n,mv_t0=1,up else mv_n=mv_n+1 end
      end
    end
    new.mv_n=mv_n;new.mv_t0=mv_t0
  end
  -- the kernel line candidate (a12-71 OPA-2a)
  local confirm=M.confirm_s(s.confirm)
  local k_since,k_last,k_tx,k_n=mem.k_since,mem.k_last,mem.k_tx,mem.k_n
  if not (finite(k_since) and finite(k_last) and finite(k_n)) or k_since>up or k_last>up or up-k_last>M.CONFIRM_WINDOW then k_since,k_last,k_tx,k_n=nil,nil,nil,nil end
  local line=nonempty(s.kmsg)
  local kmsg_ok=false
  if line then
    if k_since==nil then k_since=up;k_last=up;k_tx=finite(s.tx) and s.tx or nil;k_n=1
    else k_last=up;k_n=k_n+1 end
    if confirm<=0 then kmsg_ok=true
    else
      local grown=finite(k_tx) and finite(s.tx) and s.tx>k_tx
      kmsg_ok=k_n>=2 and up-k_since>=confirm and not grown
    end
  end
  if k_since~=nil then new.k_since=k_since;new.k_last=k_last;new.k_tx=k_tx;new.k_n=k_n end
  local pending=line and not kmsg_ok or nil
  local reason=nil
  local alive_before=mv_n>=M.ACTIVE_MIN
  if kmsg_ok then reason='kmsg' elseif frozen~=nil and frozen>=M.frozen_s(s.frozen_s) and alive_before then reason='frozen' end
  local fz=frozen==nil and NULL or frozen
  if reason==nil then return {action='watch',reason=NULL,frozen=fz,code=NULL,pending=pending==true},new end
  if up<M.BOOT_GRACE then return {action='wait',reason=reason,frozen=fz,code=NULL},new end
  if s.held==true then return {action='held',reason=reason,frozen=fz,code=M.HELD},new end
  return {action='reboot',reason=reason,frozen=fz,code=M.TXHANG},new
end
-- the evidence on flash (bounded, the previous set kept as .1), then reboot -f; still up after REBOOT_WAIT s: sysrq b
function M.txhang_script(directory)
  local d="'"..directory.."'";local old="'"..directory..".1'"
  return string.format("rm -rf %s; [ -d %s ] && mv %s %s; mkdir -p %s; dmesg 2>/dev/null | tail -n 400 | head -c 65536 > %s/dmesg.txt; "..
    "head -c 16384 /proc/meminfo > %s/meminfo.txt; ( tc -s qdisc 2>&1 | head -c 32768 > %s/tc.txt ) & p=$!; sleep 3; "..
    "kill $p 2>/dev/null; sync; reboot -f & sleep %d; echo b > /proc/sysrq-trigger",old,d,d,old,d,d,d,d,M.REBOOT_WAIT)
end

-- a12-71 (owner 22.11, hang-2037/REPORT.ru.md; Python: net_canary.decide_kmem): the KERNEL MEMORY PRESSURE hang. 22.11 20:37 (and the long
-- tail of 15:50): the GL MediaTek WiFi driver (mt_wifi MCU assert, ApCli reconnect) fails, then the kernel's UNRECLAIMABLE slab grows
-- ~1 MB/s (SUnreclaim 49 -> 102 MB), MemAvailable falls below 30 MB, the OOM killer works, the load goes to 44 - and conntrack is NOT
-- frozen, no «transmit timed out» line: the TX watch above does not see it. The cause is the kernel / the driver of GL (the product is
-- the victim); the signal is the pressure itself: MemAvailable below KMEM_MA_MB AND (load1 at or above KMEM_LOAD OR SUnreclaim grew
-- KMEM_SU_GROW_MB within 60 s or stands at KMEM_SU_MB), all of it held for KMEM_HOLD_S (an episode: pressure passes closer than KMEM_GAP s
-- belong together, so a killed process that frees memory for a moment does not restart the count). The thresholds are options (all
-- net_freeze_kmem_*; net_freeze_kmem = 0 turns the signal off); the defaults sit well away from the stand's normal life (MemAvailable
-- never below 44 MB, load at most 7.8 with MemAvailable above 47 MB, SUnreclaim 47-49 MB). Same boot-loop guard as the other signals.
M.KMEM='NET-FREEZE-KMEM-REBOOT'
M.KMEM_DIR='net-kmem-evidence'
M.KMEM_GAP=45;M.KMEM_RING=120;M.KMEM_SU_WINDOW=60
-- a12-72 (hang-1725, owner 23.11): the HARD slab signal, independent of MemAvailable. After the OOM killer has freed process memory
-- MemAvailable climbs back above KMEM_MA_MB (45-62 MB) while SUnreclaim stands at 102 MB and the load at 40: the ma branch never fires.
-- a12-72b (hang-2123, owner 23.11 21:37): SUnreclaim stuck at 79.7 MB (under the 90 MB mark) and the growth branch held 25 s of 30. Four su branches,
-- each its own episode (pressure passes closer than KMEM_GAP s belong together), all independent of the load:
--   h su_hard   SUnreclaim >= high mark (su_mb, 90 MB)                                  held 30 s
--   g su_grow   growth >= su_grow_mb (20 MB) within 60 s AND SUnreclaim >= floor (65 MB) held 20 s  (was 30)
--   l su_ma     SUnreclaim >= floor (65 MB) AND MemAvailable < ma_mb (40 MB)           held 30 s
--   m su_mid    SUnreclaim >= mid mark (70 MB)                                          held 60 s
-- The marks follow the option su_mb (MT6000: measure the normal first, then raise it): floor = max(65, su_mb - 25) MB, mid = floor + 5, high = max(su_mb, floor).
-- pressure = (mem_low and (load_hi or su_sig)) or any su branch. The normal day (SUnreclaim 47-50 MB) never reaches the floor.
-- a12-72d (hang 01:48, owner night 24.11): the boot-loop limit of the KMEM path (the monitor twin and the ash guard) is NOT the 30 min of the canary:
-- not more often than once in KMEM_LOOP_GUARD s and at most KMEM_MAX_PER_HOUR in an hour of wall time; the first BOOT_GRACE s after the boot stay free
M.KMEM_LOOP_GUARD=600;M.KMEM_MAX_PER_HOUR=4
M.KMEM_SU_FLOOR_MB=65;M.KMEM_HOLD_SU_S=30;M.KMEM_HOLD_GROW_S=20;M.KMEM_HOLD_LOW_S=30;M.KMEM_HOLD_MID_S=60;M.KMEM_MARK_FLOOR=25;M.KMEM_MARK_MID=5
M.KMEM_BRANCHES={{'h','su_hard',M.KMEM_HOLD_SU_S},{'g','su_grow',M.KMEM_HOLD_GROW_S},{'l','su_ma',M.KMEM_HOLD_LOW_S},{'m','su_mid',M.KMEM_HOLD_MID_S}}
-- the episode survives a monitor respawn: a RAM file (uptime stamps of this boot), ignored when stale
M.KMEM_EPISODE_FILE='/tmp/hv-kmem-episode';M.KMEM_EPISODE_STALE=120
-- the independent ash guard (usr/sbin/homensai-vpn-kmemwatch): its record on flash after the reboot is named once by the monitor
M.KMEM_ASH='NET-FREEZE-KMEM-ASH-REBOOT';M.KMEM_ASH_RECORD='net-kmem-ash-record'
-- the monitor is not the first OOM victim (the kernel kills the biggest score first; its children inherit the value): written at the start
M.OOM_SCORE_ADJ=-900;M.OOM_SCORE_FILE='/proc/self/oom_score_adj'
M.KMEM_DEFAULTS={ma_mb=40,load=8,su_grow_mb=20,su_mb=90,hold_s=60}
M.KMEM_RANGES={ma_mb={10,200},load={2,200},su_grow_mb={5,200},su_mb={50,400},hold_s={30,600}}
M.KMEM_KEYS={'ma_mb','load','su_grow_mb','su_mb','hold_s'}
-- raw: the settings table (keys net_freeze_kmem_<name>, numbers or numeric strings) -> the whole numbers in range, else the default
function M.kmem_opts(raw)
  raw=type(raw)=='table' and raw or {}
  local out={}
  for _,k in ipairs(M.KMEM_KEYS) do
    local v=raw['net_freeze_kmem_'..k]
    if type(v)=='string' and string.match(v,'^%d+$') then v=tonumber(v) end
    local r=M.KMEM_RANGES[k]
    if finite(v) and v%1==0 and v>=r[1] and v<=r[2] then out[k]=v else out[k]=M.KMEM_DEFAULTS[k] end
  end
  return out
end
function M.parse_meminfo(text)  -- /proc/meminfo -> MemAvailable kB, SUnreclaim kB (nil when absent)
  if type(text)~='string' then return nil,nil end
  return tonumber(string.match(text,'MemAvailable:%s*(%d+)')),tonumber(string.match(text,'SUnreclaim:%s*(%d+)'))
end
function M.parse_loadavg(text)  -- /proc/loadavg -> the 1 minute load
  if type(text)~='string' then return nil end
  return tonumber(string.match(text,'^%s*(%d+%.?%d*)'))
end
-- one episode: pressure passes closer than KMEM_GAP s belong together -> since,last
local function episode(active,since,last,up)
  if active then
    if since==nil or up-last>M.KMEM_GAP then since=up end
    return since,up
  end
  if since~=nil and up-last>M.KMEM_GAP then return nil,nil end
  return since,last
end
local function pair(a,b,up)
  if finite(a) and finite(b) and a<=b and b<=up then return a,b end
  return nil,nil
end
-- the options -> floor, mid, high in MB: floor = max(65, su_mb - 25), mid = floor + 5, high = max(su_mb, floor)
function M.kmem_marks(o)
  local floor=math.max(M.KMEM_SU_FLOOR_MB,o.su_mb-M.KMEM_MARK_FLOOR)
  return floor,floor+M.KMEM_MARK_MID,math.max(o.su_mb,floor)
end
local EPKEYS={'since','last','hsince','hlast','gsince','glast','lsince','llast','msince','mlast'}
-- mem {since,last,hsince,hlast,gsince,glast,lsince,llast,msince,mlast,ring} -> one text line for KMEM_EPISODE_FILE ('-' = none; ring t:su,t:su)
function M.episode_encode(mem)
  mem=type(mem)=='table' and mem or {}
  local function f(v) return finite(v) and string.format('%.2f',v) or '-' end
  local ring={}
  if type(mem.ring)=='table' then
    for _,e in ipairs(mem.ring) do
      if type(e)=='table' and finite(e[1]) and finite(e[2]) then ring[#ring+1]=string.format('%.2f:%d',e[1],e[2]) end
    end
  end
  local out={}
  for i,k in ipairs(EPKEYS) do out[i]=f(mem[k]) end
  return string.format('2 %s %s\n',table.concat(out,' '),#ring>0 and table.concat(ring,',') or '-')
end
-- the file text -> mem, or nil: unreadable, or the newest stamp is older than KMEM_EPISODE_STALE s (or from the future: another boot)
function M.episode_decode(text,up)
  if type(text)~='string' or not finite(up) then return nil end
  local w={}
  for x in string.gmatch(text,'%S+') do w[#w+1]=x end
  if #w~=12 or w[1]~='2' then return nil end
  local function num(x) local v=tonumber(x);if finite(v) then return v end;return nil end
  local function opt(x) if x=='-' then return nil end;return num(x) end
  local ring={}
  if w[12]~='-' then
    for part in string.gmatch(w[12],'[^,]+') do
      local t,v=string.match(part,'^([^:]+):([^:]+)$')
      t,v=num(t),num(v)
      if t~=nil and v~=nil and t<=up then ring[#ring+1]={t,v} end
    end
  end
  local out={ring=ring}
  local newest=nil
  for i=1,5 do
    local ks,kl=EPKEYS[2*i-1],EPKEYS[2*i]
    local a,b=pair(opt(w[2*i]),opt(w[2*i+1]),up)
    out[ks],out[kl]=a,b
    if b and (newest==nil or b>newest) then newest=b end
  end
  for _,e in ipairs(ring) do if newest==nil or e[1]>newest then newest=e[1] end end
  if newest==nil or up-newest>M.KMEM_EPISODE_STALE then return nil end
  return out
end
-- s {enabled,uptime,ma_kb,load,su_kb,held,opts}, mem {since,last,hsince,hlast,gsince,glast,lsince,llast,msince,mlast,ring={{t,su},...}}
-- -> decision {action,reason,since,code}, new mem. action off|watch|wait|reboot|held (wait = inside BOOT_GRACE)
-- Episodes: the ma branch (held hold_s) and the su branches of KMEM_BRANCHES; reason su_hard | su_grow | su_ma | su_mid | su | load
function M.decide_kmem(s,mem)
  s=type(s)=='table' and s or {};mem=type(mem)=='table' and mem or {}
  if s.enabled~=true then return {action='off',reason=NULL,since=NULL,code=NULL},{} end
  local up=s.uptime
  if not finite(up) then return {action='watch',reason=NULL,since=NULL,code=NULL},{} end
  local o=M.kmem_opts(type(s.opts)=='table' and s.opts or {})
  if type(s.opts)=='table' then  -- the options as short names (the cases) win over the settings keys
    for _,k in ipairs(M.KMEM_KEYS) do
      local v=s.opts[k]
      local r=M.KMEM_RANGES[k]
      if finite(v) and v%1==0 and v>=r[1] and v<=r[2] then o[k]=v end
    end
  end
  local ring={}
  if type(mem.ring)=='table' then
    for _,e in ipairs(mem.ring) do
      if type(e)=='table' and finite(e[1]) and finite(e[2]) and e[1]<up and up-e[1]<=M.KMEM_RING then ring[#ring+1]={e[1],e[2]} end
    end
  end
  local mem_low=finite(s.ma_kb) and s.ma_kb<o.ma_mb*1024
  local load_hi=finite(s.load) and s.load>=o.load
  local su=finite(s.su_kb) and s.su_kb or nil
  local su_sig=false
  local active={h=false,g=false,l=false,m=false}
  if su~=nil then
    local floor,mid,high=M.kmem_marks(o)
    local low=nil
    for _,e in ipairs(ring) do if up-e[1]<=M.KMEM_SU_WINDOW and (low==nil or e[2]<low) then low=e[2] end end
    local grow=low~=nil and su-low>=o.su_grow_mb*1024
    su_sig=su>=o.su_mb*1024 or grow
    active.h=su>=high*1024
    active.g=(grow and su>=floor*1024) and true or false
    active.l=(mem_low and su>=floor*1024) and true or false
    active.m=su>=mid*1024
    ring[#ring+1]={up,su}
  end
  local since,last=pair(mem.since,mem.last,up)
  local pressure=(mem_low and (load_hi or su_sig)) and true or false
  since,last=episode(pressure,since,last,up)
  local new={since=since,last=last,ring=ring}
  local fired,first=nil,nil
  for _,br in ipairs(M.KMEM_BRANCHES) do
    local key=br[1]
    local a,b=pair(mem[key..'since'],mem[key..'last'],up)
    a,b=episode(active[key],a,b,up)
    new[key..'since'],new[key..'last']=a,b
    if active[key] then
      if first==nil then first={br[2],a} end
      if fired==nil and a~=nil and up-a>=br[3] then fired={br[2],a} end
    end
  end
  local ma_ok=pressure and since~=nil and up-since>=o.hold_s
  local ma_reason=su_sig and 'su' or 'load'
  local reason,sv
  if fired then reason,sv=fired[1],fired[2]
  elseif pressure then reason,sv=ma_reason,since
  elseif first then reason,sv=first[1],first[2]
  else reason,sv=nil,since end
  if not (fired or ma_ok) then return {action='watch',reason=reason==nil and NULL or reason,since=sv==nil and NULL or sv,code=NULL},new end
  if not fired then reason,sv=ma_reason,since end
  local sn=sv==nil and NULL or sv
  if up<M.BOOT_GRACE then return {action='wait',reason=reason,since=sn,code=NULL},new end
  if s.held==true then return {action='held',reason=reason,since=sn,code=M.HELD},new end
  return {action='reboot',reason=reason,since=sn,code=M.KMEM},new
end

return M
