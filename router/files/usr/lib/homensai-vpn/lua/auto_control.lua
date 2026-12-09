-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- auto_control.lua: auto_control.py for the Lua supervisor (2.0.0-lua-alpha2).
--
-- control.lua (lua-core, alpha1) already owns control_lock / require_control_revision; this module ports the
-- rest of auto_control.py that hv-auto needs: current_revision/revision_locked (the RAM fence that Stop rotates),
-- effective_intent, valid_stop, action_context, manual_action_source, normalize_request_source and the
-- native_switch.stop_latch. UI entry points (start/stop/return_request/public_status) stay with the monitor.
-- File formats are the Python ones: auto-control-revision.json = {"revision":"<32 hex>"} exactly.
-- Everything external goes through env.run (runner.lua on the router, fakes in tests): run.fs.read,
-- run.fs.write_atomic, run.lock(fn,directory), run.require_revision(expected), run.wall().
local canon=require('canon')

local M={}
-- shell-quote one argument (CWE-78 defence in depth): a name with ' or a newline/NUL is refused, never passed on
local function shq(arg)
  if type(arg)~='string' or string.find(arg,"[%z\n']") then error('auto_control: unsafe command argument',0) end
  return "'"..arg.."'"
end
local NULL=canon.null

local Refused={}
Refused.__index=Refused
Refused.__tostring=function(e) return e.code end
M.Refused=Refused
function M.refuse(code) error(setmetatable({code=code},Refused),0) end
function M.is_refused(e) return type(e)=='table' and type(e.code)=='string' end  -- any coded refusal of the core

function M.isnone(v) return v==nil or v==NULL end
local isnone=M.isnone
function M.num(v) return canon.number(v) end
local num=M.num
function M.finite(v)
  local x=num(v)
  return x~=nil and x==x and x~=math.huge and x~=-math.huge
end
local finite=M.finite
function M.hex(v,n) return type(v)=='string' and #v==n and string.find(v,'^[a-f0-9]+$')~=nil end
function M.code_ok(v) return type(v)=='string' and #v<=96 and string.find(v,'^[A-Z][A-Z0-9_-]*$')~=nil end

-- agent.read_json(path, default): decoded value (canon types), default when the file is missing; a parse
-- error is raised (the Python ValueError).
-- status.json (the monitor's observation, read-only here, renamed into place on every write) is decoded once
-- per file version: the supervisor reads it several times per pass and a pure-Lua decode is not free.
local resident={}
-- decode_resident(path, text, key): the decoded value of this version of a resident file (status.json), shared
-- by read_json() and backend.status(): one pure-Lua decode per monitor write instead of one per reader. The
-- text decides (Lua strings are interned, so an unchanged file costs a pointer comparison); the file key only
-- lets read_json() skip reading an unchanged file.
-- The only top-level fields of the monitor's status.json that the supervisor reads (failure_diagnosis,
-- committed_recovery_decision, the pair/manual sample streaks; the same keys as the Python supervisor). The rest
-- (accounting, histories, events, speed tests: ~85 % of the file) is skipped without being built.
-- wan_diagnosis: the WAN-DOWN / WAN-RECOVERING hold of diagnosis.diagnose (GL-SENSORS-2026-11-04, wan_diag.lua).
M.STATUS_KEYS={time=true,error=true,profiles=true,samples=true,vendor_observation=true,uplink_observation=true,
  observation_valid_for=true,wan_diagnosis=true}
function M.decode_resident(path,text,key)
  local row=resident[path]
  if row and row.text==text then
    if key then row.key=key end
    return row.value
  end
  local value
  if string.sub(path,-12)=='/status.json' then value=canon.decode_keys(text,M.STATUS_KEYS)
  else value=canon.decode(text) end
  resident[path]={key=key,text=text,value=value}
  return value
end
-- seed_resident(path, text, key, value): hv-core (Lua plan item 8) hands over the status the monitor of the
-- same process has just written (text and file key of that write, value = decode_keys(text) built from memory
-- by hv_core.restore): read_json() and backend.status() then neither read nor parse that file version.
function M.seed_resident(path,text,key,value)
  if type(text)~='string' or value==nil then return end
  resident[path]={key=key,text=text,value=value}
end
function M.read_json(run,path,default)
  local keyfn=run.fs.key
  local key=nil
  if keyfn and string.sub(path,-12)=='/status.json' then
    key=keyfn(path)
    if key=='absent' then return default end
    local row=resident[path]
    if key and row and row.key==key then return row.value end
  end
  -- F-38 (Python read_json: `if path.is_symlink(): raise ValueError`): a symlink or a non-file in the place of a
  -- state file is a refusal, never 'no file'; run.fs.read itself errors on an unreadable existing file.
  if run.fs.unsafe and run.fs.unsafe(path,4*1024*1024) then
    error(setmetatable({code=M.UNREADABLE,value_error=true,detail=string.match(path,'[^/]+$')},M.Refused),0)
  end
  local text=run.fs.read(path)
  if text==nil then return default end
  if #text>4*1024*1024 then error('oversize state',0) end
  local ok,value
  if key then ok,value=pcall(M.decode_resident,path,text,key) else ok,value=pcall(canon.decode,text) end
  if ok then return value end
  M.damaged(run,path,text)
end
-- A state file that does not decode (empty, zero-filled, cut short: flash damage or a non-atomic foreign writer)
-- is a known state, never a plain Lua error that would end the daemon and repeat at every restart: a coded
-- refusal (Python: ValueError -> NATIVE-SYSTEM-001 in the loop) after one quarantine copy of a flash file.
M.DAMAGED='STATE-FILE-DAMAGED'
M.UNREADABLE='STATE-FILE-UNREADABLE'  -- a symlink, a directory or an oversize file where a state file should be
function M.damaged(run,path,text)
  local durable=require('durable')
  if not durable.in_ram(path) then pcall(durable.quarantine,path,text,M.DAMAGED,run.fs) end
  error(setmetatable({code=M.DAMAGED,value_error=true,detail=string.match(path,'[^/]+$')},M.Refused),0)
end
function M.write_json(run,path,value) run.fs.write_atomic(path,canon.encode(value)) end
-- read_json that turns any read/parse error into `default` (Python: `except (OSError,ValueError): row={}`).
function M.read_json_safe(run,path,default)
  local ok,value=pcall(M.read_json,run,path,default)
  if ok then return value end
  return default
end

function M.uuid_hex()
  local f=io.open('/proc/sys/kernel/random/uuid','r')
  local id=f and f:read('*l') or nil
  if f then f:close() end
  id=id and string.gsub(id,'-','') or nil
  if not id or #id~=32 then
    id=string.format('%08x%08x%08x%08x',math.random(0,0x7fffffff),math.random(0,0x7fffffff),math.random(0,0x7fffffff),math.random(0,0x7fffffff))
  end
  return id
end

function M.normalize_request_source(value)
  if value=='manual' or value=='test' or value=='programmatic' then return value end
  return 'unknown'
end

-- action_context(runtime,persist,now): the latest well-formed start/stop record, as the Python.
function M.action_context(env,now)
  local run=env.run
  local rows={{env.runtime..'/auto-control.json','time','start'},{env.runtime..'/pair-auto-control.json','time','start'},
              {env.persist..'/native-stop.json','requested','stop'}}
  local best=nil
  for _,spec in ipairs(rows) do
    local ok,row=pcall(M.read_json,run,spec[1],canon.object({}))
    if ok and canon.is_object(row) then
      local action=spec[3]
      local skip=false
      if action=='start' and row.mode~='on' then
        if string.find(spec[1],'pair%-auto%-control%.json$') and row.mode=='off' then action='stop' else skip=true end
      end
      if not skip then
        local epoch=num(row[spec[2]])
        if epoch and finite(epoch) and epoch>0 and epoch<=now then
          if not best or epoch>best.control_time then
            best={control_action=action,control_source=M.normalize_request_source(row.request_source),control_time=epoch}
          end
        end
      end
    end
  end
  return best or {}
end

function M.manual_action_source(env,value,now)
  for _,name in ipairs({'pair-manual-control.json','manual-control.json'}) do
    local ok,row=pcall(M.read_json,env.run,env.runtime..'/'..name,canon.object({}))
    if ok and canon.is_object(row) and (row.state=='CLAIMED' or row.state=='APPLYING' or row.state=='WAIT-CLIENT') then
      local updated=num(row.updated~=nil and row.updated or row.updated_at)
      if updated and now-90<=updated and updated<=now then
        local pair
        if name=='pair-manual-control.json' then pair=row.selection
        else pair=canon.object({source=row.source_id,target=row.target_id}) end
        if canon.is_object(pair) and type(value.source)=='string' and type(value.target)=='string'
           and pair.source==value.source and pair.target==value.target then
          return M.normalize_request_source(row.request_source)
        end
      end
    end
  end
  return 'unknown'
end

function M.valid_stop(record)
  if not canon.is_object(record) then return false end
  if next(record)==nil then return true end
  local epoch=num(record.requested)
  if not epoch or not finite(epoch) or epoch<=0 then return false end
  if record.all_trials~=nil and type(record.all_trials)~='boolean' then return false end
  if record.control_revision_failed~=nil and type(record.control_revision_failed)~='boolean' then return false end
  return record.all_trials==true or (type(record.trial)=='string' and record.trial~='')
end

-- revision_locked(directory, rotate): caller holds the control lock.
function M.revision_locked(env,rotate)
  local path=env.runtime..'/auto-control-revision.json'
  local record=M.read_json_safe(env.run,path,canon.object({}))
  local revision=nil
  if canon.is_object(record) then
    local keys=0
    for _ in pairs(record) do keys=keys+1 end
    if keys==1 and record.revision~=nil then revision=record.revision end
  end
  if rotate or not M.hex(revision,32) then
    revision=M.uuid_hex()
    M.write_json(env.run,path,canon.object({revision=revision}))
  end
  return revision
end

function M.current_revision(env,rotate)
  return env.run.lock(function() return M.revision_locked(env,rotate) end,env.runtime)
end

-- native_switch.stop_latch(trial,origin): rotate the revision and write the durable stop under the UI lock.
-- a12-46: origin 'give-up' (rollback.give_up only) marks give_up's own latch (boot_resume.give_up_resume), never on a latch that
-- already stopped the owner's marker without the mark (an owner Stop keeps winning).
function M.stop_latch(env,trial,origin)
  env.run.lock(function()
    local rok,rerr=pcall(M.revision_locked,env,true)
    local old=M.read_json_safe(env.run,env.persist..'/native-stop.json',canon.object({}))
    local previous=canon.is_object(old) and num(old.requested) or 0
    local now=env.run.wall()
    if previous and finite(previous) then now=math.max(now,previous) end
    -- T1: no RTC on the router: the latch is newer than the owner's marker also with a wall clock behind it
    local started=require('boot_resume').marker_time(function(p) return env.run.fs.read(p) end,env.persist)
    if finite(started) then now=math.max(now,started) end
    -- F-155-5: and newer than a legacy Start request stamped just after a latch ahead of the clock (auto_control.start)
    now=math.max(now,M.stop_floor(M.read_json_safe(env.run,env.runtime..'/auto-control.json',canon.object({}))))
    local record=canon.object({requested=canon.float(now),trial=trial==nil and NULL or trial,all_trials=true})
    if not rok then record.control_revision_failed=true end
    if origin=='give-up' then
      local prior=canon.is_object(old) and num(old.requested) or nil
      local stopped_marker=prior~=nil and finite(prior) and prior>=started and old.origin~='give-up'
      if not stopped_marker then record.origin='give-up' end
    end
    M.write_json(env.run,env.persist..'/native-stop.json',record)
    if not rok then error(rerr,0) end
  end,env.runtime)
end

-- F-155-5 (fault matrix 09.11.2026): the latest valid stamp of a legacy Start request. Normally the wall clock. No RTC:
-- after a backward clock step auto_control.start (Python) stamps the request just after a stop latch that stands ahead of
-- the clock (boot_resume.start_time), so such a stamp is valid up to 2*LATCH_STEP after that latch. Every Stop floors its
-- latch at the request stamp (stop_floor), so a later Stop still wins. Python: auto_control.request_horizon.
function M.request_horizon(stopped,now)
  local epoch=canon.is_object(stopped) and num(stopped.requested) or nil
  if epoch~=nil and finite(epoch) and epoch>now then return math.max(now,epoch+2*require('boot_resume').LATCH_STEP) end
  return now
end
-- F-155-5: the stamp of the legacy Start request (auto-control.json) a new stop latch must reach; 0 without one.
-- Python: auto_control.stop_floor.
function M.stop_floor(request)
  local stamp=canon.is_object(request) and request.time or nil
  if stamp~=nil and type(stamp)~='boolean' and finite(stamp) and num(stamp)>0 then return num(stamp) end
  return 0
end

-- effective_intent(settings, stopped, request, now) -> enabled, stop_latched
function M.effective_intent(settings,stopped,request,now,deadline_fn)
  if not (canon.is_object(settings) and canon.is_object(stopped) and canon.is_object(request)) then return false,true end
  if not M.valid_stop(stopped) then return false,true end
  if stopped.control_revision_failed==true then return false,true end
  local enabled=settings.native_enabled=='1'
  local epoch=num(stopped.requested) or 0
  if stopped.all_trials==true then
    local stamp=num(request.time)
    if not (finite(epoch) and epoch>0 and request.mode=='on' and stamp and finite(stamp) and epoch<stamp and stamp<=M.request_horizon(stopped,now)
            and type(request.trial)=='string' and request.trial~='' and request.trial==settings.native_trial) then
      return false,true
    end
  end
  local stop_latched=next(stopped)~=nil and stopped.trial==settings.native_trial
  if stop_latched and not (finite(epoch) and epoch>0) then return false,true end
  if next(request)==nil or request.trial~=settings.native_trial then return enabled,stop_latched end
  local ok,until_=pcall(deadline_fn,settings.native_until)
  if not ok then return false,true end
  local r_until,r_time=num(request["until"]),num(request.time)
  local valid=request.trial==settings.native_trial and r_until and finite(r_until) and r_until==until_
    and r_time and finite(r_time) and 0<r_time and r_time<=M.request_horizon(stopped,now) and (request.mode=='on' or request.mode=='off')
  if not valid then return false,true end
  if request.mode=='off' or now>=r_until then return false,true end
  if stopped.trial==request.trial and (num(stopped.requested) or 0)>=r_time then return false,true end
  return true,false
end

-- A second flock-based lock on any file of ours (native-history.lock): the same technique as control.lua -
-- busybox flock(1) on the descriptor this process keeps open; released when the file closes.
M.HISTORY_LOCK_SECONDS=10  -- a12-13 CR-12: the longest wait for native-history.lock (Python: native_history.HISTORY_LOCK_SECONDS)
function M.flock_file(path,fn)
  if not (type(path)=='string' and string.find(path,'^/[A-Za-z0-9_./-]+$') and not string.find(path,'..',1,true)) then
    M.refuse('HISTORY-PATH')
  end
  local file=io.open(path,'a')
  if not file then M.refuse('HISTORY-PATH') end
  -- hv-core: the lock registry hears of the file (control.inproc; nil and a no-op in the separate daemons)
  local control=package.loaded['control']
  local token=type(control)=='table' and control.inproc_opened and control.inproc_opened(path) or nil
  -- a12-13 CR-12 (review 10.11.2026): a bounded wait (busybox flock has no -w): -xn once per second, at most HISTORY_LOCK_SECONDS
  local p=io.popen('for f in /proc/$$/fd/*; do if [ "$f" -ef '..shq(path)..' ]; then i=0; while ! flock -xn "${f##*/}"; do '..
                   'i=$((i+1)); if [ $i -ge '..tostring(M.HISTORY_LOCK_SECONDS)..' ]; then echo timeout; exit 0; fi; sleep 1; done; '..
                   'echo ok; exit 0; fi; done; exit 97','r')
  local out=p and p:read('*a') or ''
  if p then p:close() end
  if out=='timeout\n' then file:close();if token then control.inproc_closed(token) end;M.refuse('HISTORY-LOCK-TIMEOUT') end
  if out~='ok\n' then file:close();if token then control.inproc_closed(token) end;M.refuse('HISTORY-PATH') end
  M.flock_held=(M.flock_held or 0)+1  -- hv-core: counted (locked_yields) while the supervisor waits under it
  local results={pcall(fn)}
  M.flock_held=M.flock_held-1
  file:close()
  if token then control.inproc_closed(token) end
  if not results[1] then error(results[2],0) end
  return unpack(results,2)
end

return M
