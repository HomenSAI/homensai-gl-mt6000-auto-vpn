-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Driver of tests/test_a1254_telegram_codes.py (a12-54): every Telegram message kind that has a Lua twin, with the REAL error table.
-- Usage: lua5.1 a1254_codes_fixture.lua <table>   (JSON input on stdin, the texts separated by a line with U+001E on stdout)
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/?.lua;'..package.path
local canon=require('canon')
canon.configure({runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or '/tmp'})
require('errdb').TABLE=arg[1]
local tg=require('telegram')
local lf=require('lane_free')
local la=require('lane_audit')
local input=canon.decode(io.stdin:read('*a'))
local out={}
local function add(text) out[#out+1]=text end
add(tg.vendor_notice_text(input.vendor))
add(tg.writer_notice_text(input.writer))
for _,lang in ipairs({'en','ru'}) do add(tg.boot_notice_text(input.boot,lang)) end
add(tg.boot_notice_text(input.boot,nil))
for _,item in ipairs(input.outside) do add(tg.outside_text(item,0,nil)) end
for _,lang in ipairs({'en','ru'}) do add(lf.telegram_text(input.lane.id,input.lane.purpose,input.lane.change,'srv',lang)) end
add(lf.telegram_text(input.lane.id,input.lane.purpose,input.lane.change,'srv',nil))
for _,lang in ipairs({'en','ru'}) do add(la.telegram_text(input.finding,lang)) end
add(la.telegram_text(input.finding,nil))
add(tg.format_brief(input.status,input.start,input.finish,input.finish))
add(tg.format_report(input.status,60,input.finish,{servers=true},'ru'))
for _,lang in ipairs({'en','ru'}) do add(tg.boot_carry_text(input.marker,lang)) end
add(tg.boot_carry_text(input.marker,nil))
for _,lang in ipairs({'en','ru'}) do add(tg.online_text(input.online,lang)) end
add(tg.online_text(input.online,nil))
io.write(table.concat(out,'\n\30\n'))
