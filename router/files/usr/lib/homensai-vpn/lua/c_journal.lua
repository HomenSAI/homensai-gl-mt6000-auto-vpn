-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- c_journal.lua: the OPTIONAL C history journal (R12, owner decision 08.11.2026). OFF by default.
--
-- When the owner sets `option c_history '1'` in /etc/config/homensai_vpn (section main), history.lua hands each new
-- event to the static C program /usr/lib/homensai-vpn/bin/hv-history (c/src/history.c: a line-by-line port of
-- native_history.History, the same files byte for byte, the same flock native-history.lock; tests:
-- router/tests/test_c_history.py and test_c_journal.py). Lua stays the writer in every other case:
--   option absent / any value but exactly 1 -> 'off' (Lua writes, nothing logged);
--   any C problem -> 'failed' + an honest code, history.lua writes the event itself (logged once per record):
--     HISTORY-C-MISSING  the program is not installed or not executable, or the router has no `timeout` tool (the C program
--                        is then never started: nothing could stop a hung one, and it would block the history and the Auto pass)
--     HISTORY-C-TIMEOUT  it ran longer than TIMEOUT seconds (killed)
--     HISTORY-C-REFUSED  it refused (its own HISTORY-* code follows in the log line, e.g. HISTORY-LOCK-BUSY)
--     HISTORY-C-FAILED   it crashed or printed something unexpected
-- A fallback after a partial C write is safe: the journal is crash-consistent (the Lua reader repairs the archive)
-- and the same publication twice in a row is recorded once (History.record compares last_key).
-- The Python fallback runtime (native_history.py) always writes itself.
local M={}
M.CONFIG='/etc/config/homensai_vpn'
M.PROGRAM='/usr/lib/homensai-vpn/bin/hv-history'
M.TIMEOUT=10

-- enabled(config text): the LAST `option c_history` line decides; on only for exactly 1
function M.enabled(text)
  if type(text)~='string' then return false end
  local value=nil
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    local v=string.match(line,"^%s*option%s+c_history%s+['\"]?([%w]*)['\"]?%s*$")
    if v then value=v end
  end
  return value=='1'
end

-- answer(rc, out): the C program's exit status and stdout -> status, code
function M.answer(rc,out)
  if rc==124 or rc==137 or rc==143 then return 'failed','HISTORY-C-TIMEOUT' end
  if rc==126 or rc==127 then return 'failed','HISTORY-C-MISSING' end
  out=type(out)=='string' and out or ''
  if rc==0 and out=='HISTORY-C-RECORDED\n' then return 'recorded' end
  if rc==0 and out=='HISTORY-C-SAME\n' then return 'same' end
  local code=string.match(out,'^HISTORY%-C%-REFUSED ([A-Z0-9_-]+)\n$')
  if rc==3 and code then return 'failed','HISTORY-C-REFUSED',code end
  return 'failed','HISTORY-C-FAILED'
end

-- hook(sys[, log]): the env.c_history function for history.lua, or nil without sys.exec.
--   c_history(directory, limit, detail_days, now, wall, value_text) -> 'off' | 'recorded' | 'same' | 'failed', code, detail
function M.hook(sys,log)
  if type(sys)~='table' or type(sys.exec)~='function' then return nil end
  log=log or function(line) require('durable').log(line) end
  return function(directory,limit,days,now,wall,text)
    local config=sys.read and sys.read(M.CONFIG) or nil
    if not M.enabled(config) then return 'off' end
    local st=sys.stat and sys.stat(M.PROGRAM) or nil
    if sys.stat and not st then log('HISTORY-C-MISSING: '..M.PROGRAM..' absent, Lua writes the event');return 'failed','HISTORY-C-MISSING' end
    -- sys.exec silently drops opts.timeout when the tool is absent: a hung hv-history would then block for ever. Fail safe.
    if type(sys.has_timeout)=='function' and not sys.has_timeout() then
      log('HISTORY-C-MISSING: the timeout tool is absent, the C journal is not started, Lua writes the event')
      return 'failed','HISTORY-C-MISSING'
    end
    local ok,rc,out=pcall(sys.exec,{M.PROGRAM,'record',directory,string.format('%d',limit),string.format('%d',days),
      string.format('%.17g',now),string.format('%.17g',wall)},{timeout=M.TIMEOUT,input=text,max=4096})
    local status,code,detail
    if not ok then status,code='failed','HISTORY-C-FAILED' else status,code,detail=M.answer(rc,out) end
    if status=='failed' then log(code..(detail and (' '..detail) or '')..': C journal failed, Lua writes the event') end
    return status,code,detail
  end
end

return M
