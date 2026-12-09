-- HomenS.AI «Свой VPN» / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 glui: content_by_lua_file of `location = /gl_home.html` (nginx-glui.conf, inside GL's nginx). GL's page is read as it is
-- on every request; only while the module owns the VPN (mode.json says anything but off) and our script is installed, one
-- stylesheet + script pair goes before </head>. Anything unexpected (no mode file, no script, no </head>, a Lua error) = GL's page
-- byte for byte; no GL page = GL's own static location (named location @homensai_gl_orig: try_files ... =404, GL's 404 handler).
local P = {
  page = '/www/gl_home.html',
  mode = '/etc/homensai-ov/mode.json',
  js = '/usr/lib/homensai-ov/glui/glui.js',
}

local function rd(p)
  local f = io.open(p, 'rb')
  if not f then return nil end
  local d = f:read('*a')
  f:close()
  return d
end

local page = rd(P.page)
if not page then return ngx.exec('@homensai_gl_orig') end

local ok, out = pcall(function()
  local m = rd(P.mode)
  local mode = m and string.match(m, '"mode"%s*:%s*"([a-z]+)"')
  if not mode or mode == 'off' then return page end
  local js = io.open(P.js, 'rb')
  if not js then return page end
  js:close()
  local at = string.find(page, '</head>', 1, true)
  if not at then return page end
  local v = ngx.var.homensai_glui_v
  if type(v) ~= 'string' or not string.match(v, '^[0-9a-f]+$') then v = '0' end
  return string.sub(page, 1, at - 1) .. '<link rel="stylesheet" href="/homensai-glui.css?v=' .. v ..
    '"><script src="/homensai-glui.js?v=' .. v .. '" defer></script>' .. string.sub(page, at)
end)
ngx.header['Content-Type'] = 'text/html'
if ok and type(out) == 'string' then ngx.print(out) else ngx.print(page) end
