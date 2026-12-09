-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Driver of tests/test_errdb.py (a12-32): the Lua twin errdb.lua and telegram.format_report on the same input as Python.
-- Usage: lua5.1 errdb_fixture.lua <table> labels     (codes on stdin, one per line)
--        lua5.1 errdb_fixture.lua <table> report <lang|-> (status JSON on stdin; items events, controller_events)
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/?.lua;'..package.path
local canon=require('canon')
canon.configure({runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or '/tmp'})
local errdb=require('errdb')
errdb.TABLE=arg[1]
-- a12-111 errdb-final: the whole database file (titles of the codes without a 't' row); unset = the router path (absent in tests)
if os.getenv('HOMENSAI_TEST_ERRDB_FULL') then errdb.FULL=os.getenv('HOMENSAI_TEST_ERRDB_FULL') end
if arg[2]=='labels' then
  for code in io.stdin:lines() do
    local db,number=errdb.lookup(code)
    io.write(code,'\t',db or '-','\t',number or '-','\t',errdb.label(code,'ru'),'\t',errdb.label(code,'en'),'\n')
  end
elseif arg[2]=='code_lines' then  -- a12-54: stdin lines 'code<TAB>lang' (lang '-' = none)
  for row in io.stdin:lines() do
    local code,lang=row:match('^([^\t]*)\t(.*)$')
    io.write(errdb.code_line(code,lang~='-' and lang or nil),'\n')
  end
elseif arg[2]=='report' then
  local status=canon.decode(io.stdin:read('*a'))
  local lang=arg[3]~='-' and arg[3] or nil
  io.write(require('telegram').format_report(status,60,tonumber(os.getenv('HOMENSAI_TEST_NOW')),{events=true,controller_events=true},lang))
end
