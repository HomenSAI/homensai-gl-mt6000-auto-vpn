-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- boot_resume.lua: Auto that the owner switched on comes back by itself after a power cut or reboot.
--
-- Owner decision 31.10.2026 (soak trial: after sysrq-b Auto stayed off, the tunnels down and the LAN without
-- internet until somebody pressed Start). The owner's own Start leaves a durable marker on flash
-- (auto-resume.json); Stop and every give-up leave the stop latch native-stop.json, which is newer and wins.
-- After a boot the monitor presses Start once for the owner, with the same request and every check Start has
-- (journal, preparation, pair state): nothing else is bypassed. Programmatic and test starts leave no marker.
--
-- Owner decision extension 31.10.2026 (soak: kill -9 of the idle Lua supervisor; procd restarted it, its
-- recovery revoked the intent and Auto stayed off until somebody pressed Start): an unintended supervisor restart
-- without a reboot is treated like a power cut. Every supervisor start that finished its recovery writes a fresh
-- token (RAM supervisor-start.json); a token this monitor has not handled yet starts the same resume once more -
-- the same marker/stop-latch decision (a deliberate Stop or give-up is newer and wins), every Start check, the
-- monotonic window - bounded to RESTART_LIMIT resumes per RESTART_WINDOW against a crash loop.
--
-- 01.11.2026 (BOOT-RECOVERY-2026-11-01.ru.md, power-cut soak alpha21/alpha24): (1) attempts every EVERY=5 s instead
-- of 15 s - a refused Start is a read under the lock, and the supervisor finishes its recovery at an unknown moment
-- (Start was accepted 12-15 s after it); a Start handed to agent.py still waits FALLBACK_EVERY. (2) The marker and the
-- stop latch are read again before every attempt: a Stop pressed during the boot window wins at once. (3) An accepted
-- Start is watched for START_WATCH s: when the pair start it queued fails (the intent row says failed_request_id =
-- that request, e.g. the vendor still rebuilding right after the boot) the same Start is pressed again, at most
-- START_RETRIES times, inside the same window and with every check. Before, Auto stayed off after such a failure until
-- somebody pressed Start (soak: idle cuts, 495 s with the bench's Start at 240 s).
-- Python counterpart: boot_resume.py (same marker, same decision, same state file).
local canon=require('canon')

local M={}
M.MARKER='auto-resume.json'     -- persist: {enabled=true,time=<owner Start>,request_source='manual'}
M.STATE='boot-resume.json'      -- runtime (RAM): what this boot decided, for the page and the soak bench
M.WINDOW=600                    -- at least this many seconds after the first attempt; later refusals end as FAILED
M.UNTIL_UPTIME=900              -- and never before 15 min of uptime: a held/committed journal after a cut is
                                -- settled by the supervisor's pair cleanup (~1-2 min after the tunnels are up)
M.EVERY=5                       -- seconds between attempts (15 before 01.11.2026)
M.FALLBACK_EVERY=15             -- after a Start handed to agent.py (a Python process; never two at once)
M.START_WATCH=240               -- an accepted Start is watched this long (pair begin: ifup -w + vendor quiet, bounded)
M.START_RETRIES=2               -- (kept for the record; the boot resume no longer counts failed pair starts, see HOUR)
-- Fix P5 (plug-cut test on the MT3000 alpha12, 09.11.2026: Stop, Start, the plug pulled ~1 s after the Start; after the boot
-- the resume's Start was accepted, its pair session was re-adopted with a new request id (an outside change right after the
-- boot) and that session failed minutes later - but the state already said RESUMED, the hour of retries never ran and Auto
-- stayed off). An accepted Start is no proof: RESUMED now needs the pair session of the current request on flash, begun
-- (ran) and not ended (session_running). Until then WAITING / AUTO-RESUME-STARTING. The Start is watched until the end of
-- the window (HOUR at a boot, WINDOW after a supervisor restart), not START_WATCH: whenever the intent goes off while the
-- owner's marker is still newer than the stop latch (wanted), it is a failed (the failure_code of a request seen while on)
-- or lost (AUTO-RESUME-START-LOST) Start - also after a re-adoption (new id) and also after an earlier proof - and Start is
-- pressed again after BACKOFF with every check. The owner's Stop (the latch, or his own off row) ends it at once. The off
-- row a queued Start has not replaced yet is waited for QUEUE_GRACE s. A Start still on without proof at the end of the
-- window is FAILED / AUTO-RESUME-UNCONFIRMED and is never pressed twice while on. Python: boot_resume (same rules).
M.QUEUE_GRACE=60
M.PAIR_STATE='pair-auto-state.json'
-- Owner decision 10.11.2026 ("RESUMED only with traffic"; PC power-cut matrix: 2072 cases said RESUMED about 65 s after the boot
-- while the WAN came up only at 300 s). The begun session is not enough: RESUMED also needs the supervisor's proof that the
-- channel of that session carries traffic - the RAM record TRAFFIC (pair.traffic_proof: the kernel policy verified on the channel
-- of that session and a successful health probe through it, DNS + HTTPS) naming the same session id. A begun session without it
-- is WAITING / CHANNEL_WAIT ("starting, waiting for the channel"); without a begun session WAITING / AUTO-RESUME-STARTING as
-- before. Python: boot_resume.TRAFFIC / boot_resume.proof_level.
M.TRAFFIC='pair-traffic.json'
M.CHANNEL_WAIT='AUTO-RESUME-CHANNEL-WAIT'
-- Owner decision 09.11.2026 (plug-cut test on the MT3000 alpha12: after the boot the reserve's provider refused it for ~3 min,
-- AUTH_FAILED loop; three Starts failed VENDOR-WORKER-QUIET-UNVERIFIED within ~4 min and Auto stayed off for good; the owner's
-- Start at 13 min worked). After a boot with the owner's Auto on, the resume keeps trying CONTINUOUSLY for HOUR s: a failed
-- pair start is pressed again after BACKOFF s (15, 30, 60, 90, then every 120 s - never a burst); a refused Start (a cheap read
-- under the lock) every EVERY s during the first CHEAP s, then every REFUSED_EVERY s. After HOUR the state is FAILED with the
-- code of the last attempt (the page, Help and the Telegram brief show it: Auto could not be resumed) and the resume keeps
-- trying every SLOW_EVERY s. An owner Stop (the latch, read before every attempt) ends it at any time. A failed attempt never
-- stops a carrying tunnel (pair.tick: a failed programmatic Start releases by the Stop rule). RAM state: a new boot starts a
-- new hour. A supervisor-restart resume keeps its WINDOW. Python: boot_resume.HOUR.
M.HOUR=3600
M.BACKOFF={15,30,60,90,120}
M.CHEAP=600
M.REFUSED_EVERY=60
M.SLOW_EVERY=600
M.BOOT_AGE=900                  -- only a monitor started within 15 min of the boot resumes the boot itself
M.SUPERVISOR='supervisor-start.json'  -- runtime: {id=<hex32>,time=} written by each supervisor start after recovery
M.RESTART_LIMIT=3               -- resumes after supervisor restarts within RESTART_WINDOW (monotonic seconds)
M.RESTART_WINDOW=900
-- false = final: the refusal cannot clear within this service run, the resume ends FAILED with that code at once.
-- IR-03 (integration review 07.11.2026): INTEGRITY-AUTO-BLOCKED (BH-04) reads integrity.json, rewritten only at a
-- service start. MAINTENANCE-IN-PROGRESS stays a waiting code on purpose (a package operation ends within the window).
-- Python: boot_resume.FINAL.
M.RETRY={['TRANSACTION-IN-PROGRESS']=true,['PAIR-RECOVERY-REQUIRED']=true,['START-STATE-UNVERIFIED']=true,
  ['CONTROL-REVISION-STALE']=true,['PAIR-STATE-UNVERIFIED']=true,['JOURNAL-INTEGRITY-FAILED']=false,
  ['INTEGRITY-AUTO-BLOCKED']=false,['MAINTENANCE-IN-PROGRESS']=true}

function M.marker(now)
  return canon.encode(canon.object({enabled=true,time=canon.float(now),request_source='manual'}))
end

-- F-155-5 (fault matrix 09.11.2026): the stamp of the owner's Start in the marker. No RTC: after a backward wall clock
-- step the stop latch (at least the marker time of the Start before it, T1) stands ahead of the clock and a marker with
-- the plain wall time lost against it (wanted: stopped>=at) - Auto stayed off after the next power cut although the
-- owner's last action was Start. The Start is the later action: just after such a latch. A missing latch or a damaged
-- stamp keeps the wall time. Python: boot_resume.start_time.
M.LATCH_STEP=0.001
function M.start_time(read,persist,now)
  local ok,text=pcall(read,persist..'/native-stop.json')
  if not ok or text==nil then return now end
  local lok,row=pcall(canon.decode,text)
  local stopped=lok and canon.is_object(row) and canon.number(row.requested) or nil
  if stopped~=nil and stopped==stopped and stopped~=math.huge and stopped>=now then return stopped+M.LATCH_STEP end
  return now
end

-- read(path) -> text|nil. Returns true, or false and the reason.
function M.wanted(read,persist)
  local text=read(persist..'/'..M.MARKER)
  if text==nil then return false,'AUTO-RESUME-NOT-REQUESTED' end
  local ok,marker=pcall(canon.decode,text)
  local at=ok and canon.is_object(marker) and marker.enabled==true and canon.number(marker.time) or nil
  if not at then return false,'AUTO-RESUME-MARKER-INVALID' end
  local latch_path=persist..'/native-stop.json'
  local latch=read(latch_path)
  -- a12-41 (Nano round 9, P3 lua-wanted-latch-read): a latch that exists but cannot be read (EIO, EACCES) is never 'no latch':
  -- fail closed like Python (agent.read_json raises -> AUTO-RESUME-STOP-UNREADABLE). os.rename(p,p) only tests that it exists
  if latch==nil and os.rename(latch_path,latch_path) then return false,'AUTO-RESUME-STOP-UNREADABLE' end
  if latch~=nil then
    local lok,row=pcall(canon.decode,latch)
    if not lok or not canon.is_object(row) then return false,'AUTO-RESUME-STOP-UNREADABLE' end
    local stopped=canon.number(row.requested)
    if stopped==nil or stopped>=at then return false,'AUTO-RESUME-STOPPED' end
  end
  return true
end

-- a12-46 (Nano review of -45, X7 confirmed): give_up's own stop latch (auto_control.stop_latch origin 'give-up') is stamped no lower
-- than the owner's marker, so wanted() was false whenever ROLLBACK-GIVEN-UP was published and the resume never pressed Start. That
-- latch is not the owner's word: while the alarm is published it does not cancel his marker. Python: boot_resume.give_up_resume
M.GIVE_UP_ORIGIN='give-up'
M.RECOVERED='give-up-recovered.json'  -- persist: {time, latch=<requested of the give-up latch it ended>, how} (rollback.give_up_recovered)
function M.give_up_resume(read,persist,runtime)
  local function object(path)
    local ok,text=pcall(read,path)
    if not ok or text==nil then return nil end
    local dok,row=pcall(canon.decode,text)
    return (dok and canon.is_object(row)) and row or nil
  end
  local marker=object(persist..'/'..M.MARKER)
  local at=marker and marker.enabled==true and canon.number(marker.time) or nil
  if at==nil or at~=at or at==math.huge or at==-math.huge then return false end
  local latch=object(persist..'/native-stop.json')
  if not latch or latch.origin~=M.GIVE_UP_ORIGIN then return false end
  -- a12-68 (OVPN-FAST-FIX F4; rollback.give_up_recovered): the give-up that latch belongs to ended by itself (a retry, or the live
  -- rescue proved a working channel) - Auto comes back like after a power cut; never a permanent STOPPED from that path
  local done=object(persist..'/'..M.RECOVERED)
  local requested=canon.number(latch.requested)
  local ended=done and canon.number(done.latch) or nil
  if requested~=nil and ended~=nil and requested==requested and ended>=requested then return true end
  local row=object(runtime..'/native-status.json')
  return row~=nil and row.state=='BLOCKED' and row.alarm=='ROLLBACK-GIVEN-UP'
end

-- wanted(), or give_up_resume(): the resume presses the owner's Start, which ends ROLLBACK-GIVEN-UP (agent.py auto_control.start).
-- Python: boot_resume.resume_wanted
function M.resume_wanted(read,persist,runtime)
  local ok,reason=M.wanted(read,persist)
  if not ok and reason=='AUTO-RESUME-STOPPED' and runtime and M.give_up_resume(read,persist,runtime)==true then return true,nil end
  return ok,reason
end

-- T1 (trace conformance 04.11.2026): the moment of the owner's last Start as this file tells it, for every writer of the
-- stop latch: 0 without a marker, math.huge for a marker that cannot be read (a Stop then always writes). A Stop must be
-- newer than this, or wanted() stays true and Auto comes back after the next power cut against the owner's last Stop.
-- Python: boot_resume.marker_time.
function M.marker_time(read,persist)
  local rok,text=pcall(read,persist..'/'..M.MARKER)
  if not rok then return math.huge end
  if text==nil then return 0 end
  local ok,marker=pcall(canon.decode,text)
  local at=ok and canon.is_object(marker) and canon.number(marker.time) or nil
  if at==nil or at~=at or at==math.huge or at==-math.huge then return math.huge end
  return at
end

-- P5: positive evidence that the pair session of request id has begun and not ended: the flash record (checksum valid) of
-- that id, ran=true, phase RUNNING or HELD. Any doubt (no file, a bad checksum, another id, a RAM-only ending record): false -
-- no proof only delays the word RESUMED, it never presses a second Start while the intent is on. Python: session_running.
function M.session_running(read,persist,id)
  if type(id)~='string' or id=='' then return false end
  local ok,text=pcall(read,persist..'/'..M.PAIR_STATE)
  if not ok or type(text)~='string' then return false end
  local dok,envelope=pcall(canon.decode,text)
  local data=dok and canon.is_object(envelope) and envelope.data or nil
  if not canon.is_object(data) then return false end
  local cok,digest=pcall(canon.digest,data)
  if not cok or envelope.sha256~=digest then return false end
  return data.id==id and data.ran==true and (data.phase=='RUNNING' or data.phase=='HELD')
end

-- Owner decision 10.11.2026: the supervisor's RAM proof that the channel of the session id carries traffic (TRAFFIC, written by
-- pair.traffic_proof once the kernel policy is verified and a health probe through that channel passed). Any doubt: false.
-- Python: boot_resume.channel_carrying.
-- Review a12-3 v007: the proof names the session instance too (its begin stamp 'started'): a session begun again under the same
-- request needs its own proof.
function M.channel_carrying(read,runtime,id,started)
  if type(id)~='string' or id=='' or type(runtime)~='string' then return false end
  started=canon.number(started)
  if type(started)~='number' or started~=started or started==math.huge or started==-math.huge then return false end
  local ok,text=pcall(read,runtime..'/'..M.TRAFFIC)
  if not ok or type(text)~='string' then return false end
  local dok,row=pcall(canon.decode,text)
  return dok and canon.is_object(row) and row.session==id and (row.role=='source' or row.role=='target')
    and canon.number(row.started)==started
end
-- the begin stamp of the running session of id (the flash record, as session_running), or nil
function M.session_started(read,persist,id)
  if not M.session_running(read,persist,id) then return nil end
  local ok,text=pcall(read,persist..'/'..M.PAIR_STATE)
  local dok,envelope=false,nil
  if ok and type(text)=='string' then dok,envelope=pcall(canon.decode,text) end
  local data=dok and canon.is_object(envelope) and envelope.data or nil
  local started=canon.is_object(data) and canon.number(data.started) or nil
  if type(started)~='number' or started~=started or started==math.huge or started==-math.huge then return nil end
  return started
end
-- -> 'carrying' (begun, not ended, its channel proven: RESUMED), 'running' (begun, the channel not proven yet: CHANNEL_WAIT) or
-- nil (not begun: AUTO-RESUME-STARTING). Python: boot_resume.proof_level.
function M.proof_level(read,persist,runtime,id)
  if not M.session_running(read,persist,id) then return nil end
  return M.channel_carrying(read,runtime,id,M.session_started(read,persist,id)) and 'carrying' or 'running'
end

-- P5: the label of a stop latch after a power cut. The owner's Start record (RAM auto-control.json) dies with the power, the
-- latch (flash) stays: the supervisor then saw a latch without a newer Start and said STOPPED / CLIENT-STOP although the
-- owner's last action was Start (the marker is newer). The decision is unchanged (Auto stays off until the resume's Start
-- runs); only the reason: AUTO-RESUME-PENDING, or AUTO-RESUME-FAILED after the resume gave up, with the resume row.
-- -> reason, row|nil. Python: boot_resume.stop_label.
function M.stop_label(read,persist,runtime)
  local ok,wanted=pcall(M.wanted,read,persist)
  if not ok or wanted~=true then return 'CLIENT-STOP',nil end
  local rok,text=pcall(read,runtime..'/'..M.STATE)
  local dok,row=false,nil
  if rok and type(text)=='string' then dok,row=pcall(canon.decode,text) end
  row=(dok and canon.is_object(row)) and row or nil
  if row and row.state=='FAILED' then return 'AUTO-RESUME-FAILED',row end
  return 'AUTO-RESUME-PENDING',row
end

-- token(read,runtime) -> the id of the supervisor start that finished its recovery, or nil
function M.token(read,runtime)
  local text=read(runtime..'/'..M.SUPERVISOR)
  if text==nil then return nil end
  local ok,row=pcall(canon.decode,text)
  local id=ok and canon.is_object(row) and row.id or nil
  if type(id)~='string' or not string.find(id,'^[0-9a-f]+$') or #id~=32 then return nil end
  return id
end

-- ctx: read, write_ram(path,text), exists(path), now(), uptime(), runtime, persist, intent() -> pair intent,
--      revision() -> control revision, start(arguments) -> reply | ctx.FALLBACK, fallback(arguments) (agent.py)
--      optional clock() -> monotonic seconds (default: uptime())
-- The window and the pacing run on the monotonic clock: the router has no RTC, NTP steps the wall clock forward
-- right after the boot (power-cut soak 31.10.2026: "time sync success via chrony" ended the old wall-clock window
-- after 4 attempts). now() is only the published time.
function M.new(ctx)
  local self={state=nil,first=nil,next_at=0,done=false,attempts=0,deadline=nil,token=nil,restart=false,restarts={},checked=false,
    watch_until=nil,request=nil,failed_starts=0,slow=false,gave_up=false,seen={},queued=nil,accepted_at=nil,proven=false,notice=nil}
  local source=nil
  -- ROADMAP 21: the id (hex32) of the give-up episode; the Telegram sender tells it once. nil when none can be made: then
  -- nothing is told (never a deduplication key that could swallow a later notice). Python: boot_resume.new_id.
  local function new_id()
    local ok,id=pcall(ctx.new_id or function() return require('auto_control').uuid_hex() end)
    if ok and type(id)=='string' and #id==32 and string.find(id,'^[0-9a-f]+$') then return id end
    return nil
  end
  local function clock()
    if source==nil then
      -- chosen once: a monotonic source that fails later is never mixed with the wall clock
      local candidate=ctx.clock or ctx.uptime
      local ok,value=pcall(candidate or error)
      source=(ok and type(value)=='number') and candidate or ctx.now
    end
    local ok,value=pcall(source)
    if ok and type(value)=='number' then return value end
    return self.first or 0  -- a failed read never advances the window
  end
  local function current_token() local ok,id=pcall(M.token,ctx.read,ctx.runtime);return ok and id or nil end
  local function publish(state,code)
    self.state=state
    local row=canon.object({state=state,code=code==nil and canon.null or code,attempts=self.attempts,time=canon.float(ctx.now()),
      trigger=self.restart and 'supervisor-restart' or 'boot',supervisor=self.token==nil and canon.null or self.token})
    if self.notice~=nil then row.notice=self.notice end  -- only inside an episode: every other row stays byte-identical
    pcall(ctx.write_ram,ctx.runtime..'/'..M.STATE,canon.encode(row))
  end
  -- the episode ends with anything but FAILED (RUNNING, SKIPPED = the owner's Stop, RESUMED after the watch = proof at the end
  -- of the window). A transient RESUMED row (P5: a slow retry whose session began, then ends again) keeps the same id: never a
  -- second notice for the same give-up.
  local function finish(state,code) if state~='FAILED' then self.notice=nil end;self.watch_until=nil;publish(state,code);self.done=true;return self.state end
  local function resumed() self.proven=true;publish('RESUMED',nil) end
  -- HOUR is over (boot resume): FAILED with the last code; the ONE place where the give-up episode id is made (once: the
  -- 10-min retries publish the same id, the Telegram sender tells it once). watch=true (P5: a Start still on without proof at
  -- the end of the hour, AUTO-RESUME-UNCONFIRMED): the Start stays watched, no second Start while the intent is on. Otherwise
  -- (refused Starts; failed or lost Starts up to the end of the hour) the slow retries go on (not done).
  local function give_up(code,watch)
    self.gave_up=true
    if not watch then self.watch_until=nil;self.request=nil;self.next_at=clock()+M.SLOW_EVERY end
    self.last_code=code or self.last_code or 'AUTO-RESUME-TIMEOUT'
    if self.notice==nil then self.notice=new_id() end  -- once per episode: the slow retries publish the same id
    publish('FAILED',self.last_code)
    return self.state
  end
  local function intent_key(row)
    if not canon.is_object(row) then return '' end
    local ok,text=pcall(canon.encode,row)
    return ok and text or ''
  end
  -- P5: an accepted Start is watched until the end of the window; RESUMED only on proof (watching)
  -- owner decision 10.11.2026: a begun session whose channel is not proven yet says so (CHANNEL_WAIT)
  local function waiting(level)
    if self.gave_up then return 'FAILED',self.last_code end
    return 'WAITING',level=='running' and M.CHANNEL_WAIT or 'AUTO-RESUME-STARTING'
  end
  local function show_waiting(level) local state,code=waiting(level);self.shown=state..' '..tostring(code);publish(state,code) end
  local function level_of(id) if id==nil then return nil end;return M.proof_level(ctx.read,ctx.persist,ctx.runtime,id) end
  local function watch_start(intent)
    local row=canon.is_object(intent) and intent or nil
    if row and row.mode=='on' and type(row.id)=='string' then self.request=row.id;self.seen[row.id]=true;self.queued=nil
    else self.request=nil;self.queued=intent_key(row) end  -- queued: the off row the Start has not replaced yet
    self.accepted_at=clock();self.watch_until=true;self.proven=false
    local level=level_of(self.request)
    if level=='carrying' then self.shown=nil;resumed()  -- already begun, its channel proven
    else show_waiting(level) end
    return self.state
  end
  -- a failed or lost Start of this resume: pressed again after BACKOFF (every check before the attempt), or the window is over
  local function start_failed(code)
    self.watch_until=nil;self.request=nil;self.queued=nil;self.proven=false;self.failed_starts=self.failed_starts+1
    self.last_code=code
    if self.gave_up or clock()>self.deadline then
      if not self.slow then return finish('FAILED',self.last_code) end
      return give_up(self.last_code)
    end
    self.next_at=clock()+M.BACKOFF[math.min(self.failed_starts,#M.BACKOFF)]
    publish('WAITING',self.last_code)
    return self.state
  end
  -- a state when this tick ends here; nil when the watch is over (done) and the tick goes on as before
  local function watching()
    local iok,intent=pcall(ctx.intent)
    local row=iok and canon.is_object(intent) and intent or nil
    if row==nil or row.mode=='on' then
      if row~=nil and type(row.id)=='string' then self.request=row.id;self.seen[row.id]=true;self.queued=nil end  -- a re-adoption: new id
      local level=row~=nil and level_of(self.request) or nil
      if row~=nil and level=='carrying' then
        if not self.proven then self.shown=nil;resumed() end
      elseif row~=nil then
        local state,code=waiting(level)
        if self.proven or self.shown~=state..' '..tostring(code) then self.proven=false;show_waiting(level) end  -- a new session of the same Start
      end
      if clock()>self.deadline then
        if self.proven then finish('RESUMED');return nil end
        if not self.gave_up then
          self.last_code='AUTO-RESUME-UNCONFIRMED'
          -- review a12-3 v008: a supervisor-restart resume (not slow) whose session has begun keeps watching for its channel
          -- proof another window (FAILED shown meanwhile, no episode id); one that has not begun ends as before
          if not self.slow and level~='running' then return finish('FAILED',self.last_code) end
          if self.slow then give_up(self.last_code,true)  -- still watched: no second Start while the intent is on
          else self.gave_up=true;self.hard_deadline=self.deadline+M.WINDOW;publish('FAILED',self.last_code) end
          local state,code=waiting(level);self.shown=state..' '..tostring(code)
        elseif not self.slow and self.hard_deadline~=nil and clock()>self.hard_deadline then
          return finish('FAILED',self.last_code)
        end
      end
      return self.state
    end
    -- off. The row the queued Start has not replaced yet is not an answer (bounded)
    local key=intent_key(row)
    if self.queued~=nil and key==self.queued and clock()<self.accepted_at+M.QUEUE_GRACE then return self.state end
    -- the owner's Stop wins at once: his latch, or his own off row (a manual Stop without a failed request)
    local wok,wanted,why=pcall(M.resume_wanted,ctx.read,ctx.persist,ctx.runtime)
    if not wok then wanted,why=false,'AUTO-RESUME-STOP-UNREADABLE' end
    if not wanted then return finish('SKIPPED',why) end
    if row.request_source=='manual' and type(row.failed_request_id)~='string' and key~=self.queued then return finish('SKIPPED','AUTO-RESUME-STOPPED') end
    local mine=type(row.failed_request_id)=='string' and self.seen[row.failed_request_id]==true
    return start_failed((mine and type(row.failure_code)=='string') and row.failure_code or 'AUTO-RESUME-START-LOST')
  end
  -- a decision about the boot already exists (a restarted monitor) or the boot is old: watch supervisor restarts only
  local function watch_only(token) self.token=token;self.done=true;return nil end
  function self.tick()
    if not self.done and self.watch_until~=nil then
      local stop=watching()
      if stop~=nil then return stop end
    end
    if self.done then
      local token=current_token()
      if token==nil or token==self.token then return self.state end
      -- a supervisor start this monitor has not handled: the owner's Auto comes back after an unintended restart
      local now=clock()
      local kept={};for _,t in ipairs(self.restarts) do if now-t<M.RESTART_WINDOW then kept[#kept+1]=t end end
      self.restarts=kept
      self.token=token;self.restart=true;self.first=nil;self.attempts=0;self.last_code=nil;self.next_at=0;self.done=false
      self.request=nil;self.failed_starts=0;self.slow=false;self.gave_up=false;self.seen={};self.queued=nil;self.watch_until=nil;self.proven=false
      self.notice=nil;self.hard_deadline=nil
      if #kept>=M.RESTART_LIMIT then return finish('FAILED','AUTO-RESUME-RESTART-LIMIT') end
      kept[#kept+1]=now
    end
    if self.first==nil then
      if not self.restart then
        -- once per boot: a restarted monitor finds this boot's decision in RAM; an old boot is never resumed
        local uptime=ctx.uptime() or math.huge
        if ctx.exists(ctx.runtime..'/'..M.STATE) then
          local ok,row=pcall(canon.decode,ctx.read(ctx.runtime..'/'..M.STATE) or '')
          local handled=ok and canon.is_object(row) and type(row.supervisor)=='string' and row.supervisor or nil
          -- a12-41 (P3 boot-resume-state-exists): a boot episode still WAITING was cut by a monitor restart: only watch, but with
          -- no handled start, so the next tick resumes once as a supervisor restart (WINDOW, RESTART_LIMIT, wanted). Python: _boot.
          if ok and canon.is_object(row) and row.state=='WAITING' and row.trigger=='boot' then handled=nil end
          return watch_only(handled)
        end
        if uptime>M.BOOT_AGE then return watch_only(current_token()) end
        self.token=current_token()
        local ok,reason=M.resume_wanted(ctx.read,ctx.persist,ctx.runtime)
        if not ok then return finish('SKIPPED',reason) end
        local now=clock()
        self.first=now
        self.deadline=now+math.max(M.HOUR,M.UNTIL_UPTIME-uptime);self.slow=true
      else
        local ok,reason=M.resume_wanted(ctx.read,ctx.persist,ctx.runtime)
        if not ok then return finish('SKIPPED',reason) end
        local now=clock()
        self.first=now
        self.deadline=now+M.WINDOW
      end
    end
    local now=clock()
    if now<self.next_at then return self.state end
    self.next_at=now+(self.gave_up and M.SLOW_EVERY or ((not self.slow or now-(self.first or now)<M.CHEAP) and M.EVERY) or M.REFUSED_EVERY)
    local token=current_token()
    if token~=nil then self.token=token end  -- a supervisor restart during this run is served by this run
    local iok,intent=pcall(ctx.intent)
    if iok and canon.is_object(intent) and intent.mode=='on' then
      if self.attempts>0 then return watch_start(intent) end  -- e.g. the Start handed to agent.py went through
      return finish('RUNNING')
    end
    if now>self.deadline and not self.gave_up then
      if not self.slow then return finish('FAILED',self.last_code or 'AUTO-RESUME-TIMEOUT') end
      give_up(self.last_code)  -- and this tick still makes its attempt
    end
    -- the owner's Stop (or a give-up) during the window is newer than the marker and wins before every attempt
    local wok,wanted,why=pcall(M.resume_wanted,ctx.read,ctx.persist,ctx.runtime)
    if not wok then wanted,why=false,'AUTO-RESUME-STOP-UNREADABLE' end
    if not wanted then return finish('SKIPPED',why) end
    local rok,revision=pcall(ctx.revision)
    if not rok then self.last_code='CONTROL-REVISION-STALE';publish(self.gave_up and 'FAILED' or 'WAITING',self.last_code);return self.state end
    local arguments=canon.object({control_revision=revision,request_source='programmatic'})
    self.attempts=self.attempts+1
    local sok,reply=pcall(ctx.start,arguments)
    if sok and reply==ctx.FALLBACK then
      -- Start would first repair the router preparation (or a lock is busy): agent.py does it, as for a click
      self.next_at=now+M.FALLBACK_EVERY
      pcall(ctx.fallback,arguments);publish('WAITING','AGENT-START');return self.state
    end
    if sok and canon.is_object(reply) and reply.accepted==true then
      local rok,row=pcall(ctx.intent)
      return watch_start(rok and row or nil)
    end
    local code=sok and canon.is_object(reply) and type(reply.blockers)=='table' and reply.blockers[1] or 'AUTO-RESUME-UNCONFIRMED'
    self.last_code=code
    if M.RETRY[code]==false then return finish('FAILED',code) end
    publish(self.gave_up and 'FAILED' or 'WAITING',code)
    return self.state
  end
  return self
end

return M
