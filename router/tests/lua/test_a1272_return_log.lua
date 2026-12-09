-- a12-72 (coordinator 23.11.2026): one log line per automatic return, code + numeric code. Python twin: tests/test_a1272_return_log.py
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local CM=require('channel_model')
t.test('the return line carries the code and the numeric code',function()
  t.eq(CM.return_done_line('PRIMARY-STABLY-RECOVERED','wireguard:p','openvpn:r'),
    'PRIMARY-STABLY-RECOVERED VPN-PAIR-170 (005-001-170): the primary channel works again and held steady, the return to it is done (reason PRIMARY-STABLY-RECOVERED; wireguard:p -> openvpn:r)')
  t.eq(CM.return_done_line('SOMETHING-ELSE','a','b'),
    'RESTORE-PRIMARY VPN-PAIR-180 (005-001-180): the return to the primary channel is done (reason SOMETHING-ELSE; a -> b)')
end)
t.test('pair.lua writes it after the ROLLED-BACK publish',function()
  local f=assert(io.open(t.here..'/../../files/usr/lib/homensai-vpn/lua/pair.lua','rb'));local s=f:read('*a');f:close()
  t.truthy(s:find('return_done_line(decision.reason',1,true))
end)
t.run()
