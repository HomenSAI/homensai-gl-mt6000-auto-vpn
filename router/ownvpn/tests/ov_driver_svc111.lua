-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 rc4c W1: the Lua side of test_ov_svc111.py. One JSON case on stdin -> one JSON answer on stdout.
--   ensure {dir, root, src, dst, rcd, glui}: ov_main App.service_ensure('enable') with a fake ctx and say (OV_MAIN_LIB=1)
--          -> {res, said: [[code, fields]], runs: [argv]}
--   app {op='app', dir, conf, ram, root, gate_refuse, skip_check}: rc5 (critic A2 LOW-5 / B2 LOW-1) a real App (A.new) under a test root:
--          enable_check() then cmd_enable() -> {chk, start, en, said: [lines], runs: [argv], gates}
-- usage: lua5.1 ov_driver_svc111.lua
local json = require('cjson')
local case = json.decode(io.read('*a'))
package.path = case.dir .. '/?.lua;' .. package.path
local lib = dofile(case.dir .. '/ov_main.lua')
local App = lib.App
if case.op == 'app' then
  local said, runs, gates = {}, {}, 0
  local app = lib.new(case.conf, case.ram, function(l) said[#said + 1] = l end)
  app.root = case.root
  app.ctx.run = function(_, argv) runs[#runs + 1] = argv; return 0, '', '' end
  if case.gate_refuse then
    app.gate = function() gates = gates + 1; return {ok = false, code = 'VPN-OWN-466', reasons = {'VPN-OWN-466'}} end
  end
  local chk, start = nil, false
  if not case.skip_check then chk, start = app:enable_check() end
  local en = app:cmd_enable()
  io.write(json.encode({chk = chk or json.null, start = start == true, en = en or json.null, said = said, runs = runs, gates = gates}))
  return
end
if case.src then App.SERVICE_SRC = case.src end
if case.dst then App.SERVICE_DST = case.dst end
if case.rcd then App.RC_D = case.rcd end
App.GLUI_SH = case.glui or App.GLUI_SH
local said, runs = {}, {}
local self = {root = case.root, ctx = {run = function(_, argv) runs[#runs + 1] = argv; return 0, '', '' end}}
setmetatable(self, {__index = App})
self.say = function(_, code, fields) said[#said + 1] = {code, fields or {}}; return code end
local r = App.service_ensure(self, 'enable')
io.write(json.encode({res = r or json.null, said = said, runs = runs}))
