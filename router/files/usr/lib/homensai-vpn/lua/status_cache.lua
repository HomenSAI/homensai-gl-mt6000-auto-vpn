-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- status_cache.lua: the cached 'status' answer (a12-67, private/fix-a1266/STATUS-CACHE.ru.md). Twin of status_cache.py
-- (same rules and constants; shared cases router/tests/status_cache_cases.json).
-- Why: rpcd is one process for the whole router (GL's own page too). Every 'status' call used to wait for the Lua
-- monitor to build the full answer in its event loop (~15 file reads, page controls, the pure-Lua encoding of the whole
-- status), and an unclear outcome started python3 agent.py; several pollers stacked these calls and rpcd stopped
-- answering (21.11.2026, MT3000 stand, alpha12-66: the object homensai-vpn vanished from ubus three times).
-- Now:
--   * the monitor writes the finished answer to RAM (PART, atomic rename) at most every REFRESH_EVERY s and only while
--     somebody asks (the WANT marker the rpcd plugin touches), plus once as soon as the first pass is published;
--   * the rpcd plugin only reads PART (cat, no Lua, no Python, no ubus) and closes the object with the reading's facts:
--       "server_time": the router clock now (the page measures every observation's age against it, so an old
--                      snapshot never looks fresh), "served_from":"snapshot", "served_age": whole seconds since PART was
--                      written, "served_code": null, STATUS-SNAPSHOT-OLD (older than OLD_AGE) or STATUS-SNAPSHOT-BUSY;
--   * the PART file is one stamp line "<uptime s> <wall s>" (when it was written, whole seconds) followed by the canonical
--     JSON object without its closing brace (and with a trailing comma when it is not empty), so the plugin computes the
--     age and the time with shell builtins (no date process) and appends the facts without parsing or re-encoding.
local canon=require('canon')

local M={}
M.PART='status-reply.part'     -- the cached answer in the runtime directory (RAM)
M.WANT='status.want'           -- touched by the rpcd plugin: somebody wants a newer snapshot
M.LOCK='status-slow.lock'      -- the plugin's single slow call (no snapshot yet): one at a time
M.REFRESH_EVERY=1              -- the monitor builds the snapshot at most this often (seconds)
M.WANT_AGE=1                   -- the plugin asks for a newer snapshot when PART is at least this old
M.WAIT_AGE=3                   -- ... and waits up to WAIT_LIMIT for it when PART is at least this old
M.WAIT_LIMIT=1                 -- the plugin never waits longer than this (seconds)
M.OLD_AGE=30                   -- an answer at least this old carries STATUS-SNAPSHOT-OLD
M.LOCK_STALE=40                -- a slow-call lock older than this belongs to a killed call (rpcd -t 30)
M.CODE_OLD='STATUS-SNAPSHOT-OLD'
M.CODE_BUSY='STATUS-SNAPSHOT-BUSY'

-- part(text): the encoded object without its closing brace, ending with '{' or ','. nil for anything that is not an object.
function M.part(text)
  if type(text)~='string' or string.sub(text,1,1)~='{' or string.sub(text,-1)~='}' then return nil end
  if text=='{}' then return '{' end
  return string.sub(text,1,-2)..','
end

-- file(part, uptime, wall): the PART file's content: the stamp line, then the part.
function M.file(part,uptime,wall)
  return string.format('%d %d\n',math.floor(uptime),math.floor(wall))..part
end

-- due(now, last, want, has_part, published): the monitor builds a snapshot now?
--   only after the first published pass; without PART at once; otherwise only when asked (WANT) and not more often
--   than REFRESH_EVERY (a clock step backwards counts as due).
function M.due(now,last,want,has_part,published)
  if not published then return false end
  if has_part and not want then return false end
  if last==nil or now<last then return true end
  return now-last>=M.REFRESH_EVERY
end

-- code(age): the served_code of an answer of this age (whole seconds).
function M.code(age)
  if type(age)=='number' and age>=M.OLD_AGE then return M.CODE_OLD end
  return nil
end

-- tail(server_time, age, code): the facts the rpcd plugin appends to PART (whole seconds, like its `date +%s`).
function M.tail(server_time,age,code)
  local function int(v) return string.format('%d',math.floor(v)) end
  return '"server_time":'..int(server_time)..',"served_from":"snapshot","served_age":'..int(age)..
    ',"served_code":'..(code and ('"'..code..'"') or 'null')..'}'
end

-- serve(part, server_time, age): the full answer the rpcd plugin prints for this PART.
function M.serve(part,server_time,age)
  if age<0 then age=0 end
  return part..M.tail(server_time,age,M.code(age))
end

-- busy(published, server_time): the plugin's answer while no snapshot exists and another call holds the slow path:
-- the last published pass (status.json text, nil when missing) without page fields, or a stub without it.
M.BUSY_STUB='{"mode":"monitor","error":"STATUS-SNAPSHOT-BUSY",'
function M.busy(published,server_time)
  local head=(published~=nil and published~='{}') and M.part(published) or nil
  return (head or M.BUSY_STUB)..'"server_time":'..string.format('%d',math.floor(server_time))..
    ',"served_from":"status.json","served_age":null,"served_code":"'..M.CODE_BUSY..'"}'
end

-- snapshot(reply, cost_ms): PART for a finished status reply (rpc.status_reply()). Its own server_time is dropped (the
-- plugin writes the time of the reading); snapshot_ms says how long the monitor needed to build it.
function M.snapshot(reply,cost_ms)
  local copy=canon.object();for k,v in pairs(reply) do copy[k]=v end  -- the caller's table stays untouched (Python: dict(reply))
  reply=copy
  reply.server_time=nil
  reply.snapshot_ms=math.floor((cost_ms or 0)+0.5)
  return M.part(canon.encode(reply))
end

return M
