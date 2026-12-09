-- HomenS.AI «Свой VPN» / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 glui: GL's /rpc object «homensai_ov» (installed as /usr/lib/oui-httpd/rpc/homensai_ov by homensai-ov-glui.sh, removed with
-- it). GL's oui-rpc.lua calls it only after its own access check of the admin session (Admin-Token): call [sid, "homensai_ov",
-- "glui_status", {}]. Read only; every failure is an answer (VPN-OWN-604), never an error inside GL's nginx.
local M = {}
local SRC = '/usr/lib/homensai-ov/glui/glui_status.lua'

local function fallback(why)
  return {v = 1, product = 'HomenS.AI', mode = 'unknown', state = 'unknown', code = 'VPN-OWN-604', why = why,
    page = '/cgi-bin/luci/admin/services/homensai-vpn', channels = {}}
end

function M.glui_status(args)
  local ok, mod = pcall(dofile, SRC)
  if not ok or type(mod) ~= 'table' or type(mod.status) ~= 'function' then return fallback('module') end
  local lang
  pcall(function()
    local uci = require('uci')
    lang = uci.cursor():get('oui-httpd', 'main', 'lang')
  end)
  local ok2, res = pcall(mod.status, {lang = lang, now = os.time()})
  if not ok2 or type(res) ~= 'table' then return fallback('status') end
  return res
end

return M
