-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 glui: the Lua side of test_ov_glui111.py. One JSON case on stdin -> one JSON answer on stdout.
--   serve  {src, var, novar}: the text of glui/serve.lua (paths moved under the test root) run with a fake ngx -> {kind, body, ctype}
--   status {lib, conf, ram, now, lang}: glui_status.lua M.status -> the answer
--   summary{lib, mode, core, model, ovpn, now, lang}: M.summary on decoded values
--   rpc    {src}: the text of glui/rpc_homensai_ov.lua (its SRC moved) -> glui_status({})
--   app    {dir, root, sh, rc, out, on}: ov_main App.glui_set with a fake ctx (OV_MAIN_LIB=1) -> {res, argv, timeout}
-- usage: lua5.1 ov_driver_glui111.lua
local json = require('cjson')
local case = json.decode(io.read('*a'))
local function out(v) io.write(json.encode(v)) end
local function null(v) if v == json.null then return nil end return v end

if case.op == 'serve' then
  local res = {}
  ngx = {header = {}}
  if not case.novar then ngx.var = {homensai_glui_v = null(case.var)} end
  ngx.print = function(s) res.kind = 'print'; res.body = s end
  ngx.exec = function(l) res.kind = 'exec'; res.body = l end
  ngx.exit = function(c) res.kind = 'exit'; res.body = tostring(c) end
  local f = assert(loadstring(case.src, 'serve.lua'))
  f()
  res.ctype = ngx.header['Content-Type']
  out(res)
elseif case.op == 'status' then
  local M = dofile(case.lib)
  out(M.status({conf = case.conf, ram = case.ram, now = null(case.now), lang = null(case.lang), up = null(case.up), boot = null(case.boot), proc = null(case.proc)}))
elseif case.op == 'summary' then
  local M = dofile(case.lib)
  out(M.summary(null(case.mode), null(case.core), null(case.model), null(case.ovpn), null(case.now), null(case.lang), null(case.up), null(case.boot), null(case.gone)))
elseif case.op == 'rpc' then
  local obj = assert(loadstring(case.src, 'homensai_ov'))()
  local keys = {}
  for k, v in pairs(obj) do if type(v) == 'function' then keys[#keys + 1] = k end end
  table.sort(keys)
  out({methods = keys, res = obj.glui_status({})})
elseif case.op == 'app' then
  package.path = case.dir .. '/?.lua;' .. package.path
  local lib = dofile(case.dir .. '/ov_main.lua')
  local App = lib.App
  if case.sh then App.GLUI_SH = case.sh end
  local seen = {}
  local self = {root = case.root, ctx = {run = function(_, argv, stdin, max, timeout) seen.argv = argv; seen.timeout = timeout; return case.rc, case.out, '' end}}
  setmetatable(self, {__index = App})
  local r = App.glui_set(self, case.on)
  out({res = r, argv = seen.argv or json.null, timeout = seen.timeout or json.null})
end
