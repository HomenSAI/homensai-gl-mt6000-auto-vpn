-- a12-13 CR-07 (code review 10.11.2026 No 7): `option fast_switch "0"` in double quotes did not turn the fast switch
-- off. lua/uci_text.lua against the shared cases of tests/test_uci_text.py (uci_text_cases.json), and the Lua readers
-- that use it: backend.fast_switch_enabled (via manual_request), manual_request.fast_switch_enabled, flow_reset.enabled.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local U=require('uci_text')
local NULL=canon.null
local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local DATA=canon.decode(read_file(t.here..'/../uci_text_cases.json'))
local function plain(v) if v==NULL then return nil end;return v end
local MAIN="config main 'main'\n"

for _,c in ipairs(DATA.cases) do
  t.test('shared: '..c.name,function()
    t.eq(U.option(plain(c.text),c.option),plain(c.value),'value')
    t.eq(U.off(plain(c.text),c.option),c.off,'off')
    t.eq(U.on(plain(c.text),c.option),c.on,'on')
  end)
end

t.test('manual_request.fast_switch_enabled: off in any quoting, only the main section',function()
  local M=require('manual_request')
  for _,line in ipairs({"option fast_switch '0'",'option fast_switch "0"','option fast_switch 0',"option fast_switch 'off'"}) do
    t.eq(M.fast_switch_enabled(MAIN..'\t'..line..'\n'),false,line)
  end
  t.eq(M.fast_switch_enabled(MAIN..'\toption fast_switch "1"\n'),true)
  t.eq(M.fast_switch_enabled(MAIN.."\toption enabled '1'\nconfig profile 'x'\n\toption fast_switch '0'\n"),true)
end)

t.test('flow_reset.enabled: off in any quoting',function()
  local F=require('flow_reset')
  t.eq(F.enabled(MAIN..'\toption flow_reset "0"\n'),false)
  t.eq(F.enabled(MAIN.."\toption flow_reset '0'\n"),false)
  t.eq(F.enabled(MAIN..'\toption flow_reset "1"\n'),true)
  t.eq(F.enabled(nil),false)
end)

t.run()
