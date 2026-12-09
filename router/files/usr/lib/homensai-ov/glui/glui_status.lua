-- HomenS.AI «Свой VPN» / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 glui (owner 30.11, BACKLOG-110 item 9): the state of «Свой VPN» for the note on GL's admin pages. Called by GL's /rpc
-- object homensai_ov (rpc_homensai_ov.lua, inside GL's nginx: GL has checked the admin session) and by the tests (lua5.1 + cjson).
-- READ ONLY: the module's own files (mode.json on flash; core.json / ovpn.json in RAM; model.json on flash). The answer is a WHITE
-- LIST built here field by field: mode, state, wan, the channels (role, protocol, server NAME, country, connecting), the GL language
-- and the link of our page - never a key, a psk, a host address, a login or a session id.
local M = {}
M.CONF = '/etc/homensai-ov'
M.RAM = '/var/run/homensai-ov'
M.PAGE = '/cgi-bin/luci/admin/services/homensai-vpn'
M.STALE = 180         -- s: core.json older than this = the module does not answer (VPN-OWN-604)
M.MAX_CHANNELS = 8
M.MAX_NAME = 64
M.NO_STATUS = 'VPN-OWN-604'

local okj, cjson = pcall(require, 'cjson')

local function rd(p)
  local f = io.open(p, 'rb')
  if not f then return nil end
  local d = f:read('*a')
  f:close()
  return d
end

function M.read_json(p)
  local d = rd(p)
  if not d or not okj then return nil end
  local ok, v = pcall(cjson.decode, d)
  if ok and type(v) == 'table' then return v end
  return nil
end

local function str(v, max)
  if type(v) ~= 'string' then return nil end
  v = string.gsub(v, '[%c]', '')
  if v == '' then return nil end
  if #v > (max or M.MAX_NAME) then v = string.sub(v, 1, max or M.MAX_NAME) end
  return v
end

local function country(v)
  if type(v) ~= 'string' or not string.match(v, '^%a%a$') then return nil end
  return string.upper(v)
end

local function by_id(list, id)
  if type(list) ~= 'table' then return nil end
  for _, x in ipairs(list) do
    if type(x) == 'table' and x.id == id then return x end
  end
  return nil
end

function M.lang(v)
  if type(v) == 'string' and string.match(string.lower(v), '^ru') then return 'ru' end
  return 'en'
end

-- one channel -> {id, role, proto, server, country, connecting} (pure)
local function channel(ch, core, model, ovpn)
  local live = type(core) == 'table' and by_id(core.channels, ch.id) or nil
  local carrier = (live and type(live.carrier) == 'string' and live.carrier) or (type(ch.active) == 'string' and ch.active) or nil
  local out = {id = str(ch.id, 16), role = (ch.role == 'pair' or ch.role == 'lane') and ch.role or 'lane'}
  if not carrier then return out end
  local tun = by_id(model.tunnels, carrier)
  local ovp = by_id(model.openvpn, carrier)
  local srv
  if tun then
    out.proto = 'wireguard'
    local t = type(core) == 'table' and by_id(core.tunnels, carrier) or nil
    local sid = (t and type(t.server) == 'string' and t.server) or (type(tun.active) == 'string' and tun.active) or nil
    srv = sid and by_id(model.servers, sid) or nil
  elseif ovp then
    out.proto = 'openvpn'
    local st = type(ovpn) == 'table' and type(ovpn[carrier]) == 'table' and ovpn[carrier] or nil
    local now = st and type(st.now) == 'table' and st.now or nil
    if st and st.connecting == true then out.connecting = true end
    if now and type(ovp.servers) == 'table' then
      for _, h in ipairs(ovp.servers) do
        if type(h) == 'table' and h.host == now[1] and (now[2] == nil or h.port == now[2]) then srv = h; break end
      end
    end
  end
  if srv then
    out.server = str(srv.name) or str(srv.host_name)
    out.country = country(srv.country)
  end
  return out
end

-- the whole answer from the decoded files (pure; now = wall seconds)
function M.summary(mode_doc, core, model, ovpn, now, lang)
  local mode = type(mode_doc) == 'table' and mode_doc.mode or nil
  if mode ~= 'on' and mode ~= 'off' and mode ~= 'enabling' and mode ~= 'restoring' then
    mode = (mode_doc == nil) and 'off' or 'unknown'
  end
  local res = {v = 1, product = 'HomenS.AI', mode = mode, lang = M.lang(lang), page = M.PAGE, channels = {}}
  if mode == 'off' then res.state = 'off'; return res end
  local t = type(core) == 'table' and tonumber(core.t) or nil
  if t and type(now) == 'number' then res.age = math.max(0, math.floor(now - t)) end
  if type(core) == 'table' and (core.wan == 'up' or core.wan == 'down') then res.wan = core.wan end
  if mode == 'on' then
    if not t or (res.age or 0) > M.STALE then res.state = 'stale'; res.code = M.NO_STATUS
    elseif res.wan == 'down' then res.state = 'nowan'
    else res.state = 'on' end
  else
    res.state = mode
  end
  if type(model) == 'table' and type(model.channels) == 'table' then
    local pairs_first = {}
    for _, ch in ipairs(model.channels) do
      if type(ch) == 'table' and ch.enabled ~= false and ch.role == 'pair' then pairs_first[#pairs_first + 1] = ch end
    end
    for _, ch in ipairs(model.channels) do
      if type(ch) == 'table' and ch.enabled ~= false and ch.role ~= 'pair' then pairs_first[#pairs_first + 1] = ch end
    end
    for i, ch in ipairs(pairs_first) do
      if i > M.MAX_CHANNELS then break end
      res.channels[#res.channels + 1] = channel(ch, core, model, ovpn)
    end
  end
  return res
end

-- the files -> the answer. opt: {conf, ram, now, lang}
-- a12-114 (owner 03.12 09:45): GL's admin runs on port 80 (nginx), LuCI (uhttpd) on its own port (8080 on the GL routers): the link of our
-- page must name LuCI's port, else it opens GL's nginx and the page says VPN-RPC-040. The first `listen_http` port of /etc/config/uhttpd.
function M.luci_port(text)
  if type(text) ~= 'string' then return nil end
  local first
  for line in text:gmatch('[^\n]+') do
    -- Nano a116 X3: 'host:port', "host:port", [::]:port, host:port or a bare port; `list` or `option`
    local v = line:match("^%s*list%s+listen_http%s+(%S+)") or line:match("^%s*option%s+listen_http%s+(%S+)")
    if v then
      v = v:gsub("^['\"]", ''):gsub("['\"]$", '')
      local n = tonumber(v:match(':(%d+)$') or v:match('^(%d+)$'))
      if n and n >= 1 and n <= 65535 then
        if n ~= 80 and n ~= 443 then return n end
        first = first or n
      end
    end
  end
  return first
end

function M.status(opt)
  opt = opt or {}
  local conf, ram = opt.conf or M.CONF, opt.ram or M.RAM
  local mode_doc = M.read_json(conf .. '/mode.json')
  if mode_doc == nil and rd(conf .. '/mode.json') ~= nil then mode_doc = {mode = 'unknown'} end
  local mode = type(mode_doc) == 'table' and mode_doc.mode or 'off'
  local res
  if mode == 'off' or mode_doc == nil then res = M.summary(mode_doc, nil, nil, nil, opt.now, opt.lang)
  else res = M.summary(mode_doc, M.read_json(ram .. '/core.json'), M.read_json(conf .. '/model.json'), M.read_json(ram .. '/ovpn.json'),
    opt.now or os.time(), opt.lang) end
  res.luci_port = M.luci_port(rd(opt.uhttpd or '/etc/config/uhttpd'))
  return res
end

return M
