-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- The Lua `cond and X or Y` trap (CR-01 follow-up, 11.11.2026): when X is false or nil the result is Y, not X.
-- CR-01 itself (monitor.lua Monitor:sample_wan) is covered by test_monitor_pass.lua and test_uplink_parity.py; this file
-- proves the other places found by `grep "and (false|nil) or"` / boolean-typed `and v or` against their Python twins.
-- (rpc.lua auto_live dns_ok=false -> null is asserted in test_monitor_rpc.lua 'auto_live: bounded fields only'.)
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')

-- monitor_io.endpoint_fs().read: nil = the file does not exist (server_endpoint.py FileNotFoundError -> skip),
-- false = another error. `errno==2 and nil or false` always gave false, so server_endpoint.lua failed with
-- ENDPOINT-READ on a missing /proc file (e.g. /proc/<pid>/net/tcp6 without IPv6) where Python goes on.
t.test('monitor_io.endpoint_fs read: a missing file is nil, not false',function()
  local fs=require('monitor_io').endpoint_fs()
  t.eq(fs.read((os.getenv('HOMENSAI_TEST_RUNTIME') or '/tmp')..'/hv-no-such-file-cr01/x',64),nil)
  local here=(arg[0]:match('^(.*)/[^/]*$') or '.')
  local data=fs.read(here..'/test_and_or_traps.lua',16)
  t.eq(type(data),'string');t.eq(#data,17,'limit+1 bytes')
end)

-- manual.recover_pending (manual_dispatch.recover_pending in Python): a verified reserve hold is COMPLETED with
-- code None; only an unverified one is UNCONFIRMED with MANUAL-SUPERVISOR-RECOVERED. `verified and nil or CODE`
-- always gave CODE, so a completed manual switch carried the recovery error code.
t.test('manual.recover_pending: COMPLETED carries no error code, UNCONFIRMED carries MANUAL-SUPERVISOR-RECOVERED',function()
  local manual=require('manual');local ctl=require('auto_control');local T=require('transaction')
  local saved={read=ctl.read_json_safe,journal=T.journal_read,confirmed=manual.confirmed_reserve}
  local tx=string.rep('cd',16)
  local function run(verified)
    local calls={}
    ctl.read_json_safe=function() return canon.object({request_id=string.rep('ab',16),state='CLAIMED'}) end
    T.journal_read=function() return canon.object({tx=tx}) end
    manual.confirmed_reserve=function() return verified end
    local env={runtime='/run/hv',backend={order=function() return canon.array(),'h' end},
      deps={manual_control={valid_record=function() return true end,
        publish_result=function(...) calls[#calls+1]={n=select('#',...),...} end}}}
    local ok,err=pcall(manual.recover_pending,env)
    ctl.read_json_safe=saved.read;T.journal_read=saved.journal;manual.confirmed_reserve=saved.confirmed
    if not ok then error(err,0) end
    t.eq(#calls,1);return calls[1]
  end
  local done=run(true)
  t.eq(done[2],'COMPLETED');t.eq(done[3],tx);t.eq(done[4],nil,'a verified hold has no error code (Python code=None)')
  local lost=run(false)
  t.eq(lost[2],'UNCONFIRMED');t.eq(lost[3],nil);t.eq(lost[4],'MANUAL-SUPERVISOR-RECOVERED')
end)

t.run()
