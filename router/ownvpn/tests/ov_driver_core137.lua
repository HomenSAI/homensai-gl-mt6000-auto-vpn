-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-137 single data core: the Lua side of test_ov_core137.py. One JSON case on stdin -> one JSON result on stdout.
--   build  {inp}                              -> ov_state.build(inp)
--   serve  {state, now_up, boot, alive, mode} -> ov_state.serve(...)
--   select {lines, since, upto, limit, before, key} -> ov_jview.select (the stable id cursor)
-- usage: lua5.1 ov_driver_core137.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local function nul(v) if v==json.null then return nil end return v end
local case=json.decode(io.read('*a'))
if case.op=='build' then
  local S=require('ov_state')
  print(json.encode(S.build(case.inp)))
elseif case.op=='serve' then
  local S=require('ov_state')
  print(json.encode(S.serve(nul(case.state),nul(case.now_up),nul(case.boot),nul(case.alive),nul(case.mode))))
elseif case.op=='overlay' then
  print(json.encode(require('ov_state').overlay(case.view,case.state)))
elseif case.op=='select' then
  local J=require('ov_jview')
  local r=J.select(case.lines,nul(case.since),nul(case.upto),case.limit,nul(case.before),nul(case.key))
  if r.more_before==nil then r.more_before=json.null end
  if r.oldest==nil then r.oldest=json.null end
  if r.cursor==nil then r.cursor=json.null end
  print(json.encode(r))
end
