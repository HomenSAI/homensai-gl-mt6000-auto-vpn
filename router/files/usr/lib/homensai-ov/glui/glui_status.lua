-- HomenS.AI «Свой VPN» / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 glui (owner 30.11, BACKLOG-110 item 9): the state of «Свой VPN» for the note on GL's admin pages. Called by GL's /rpc
-- object homensai_ov (rpc_homensai_ov.lua, inside GL's nginx: GL has checked the admin session) and by the tests (lua5.1 + cjson).
-- READ ONLY: the module's own files (mode.json on flash; core-state.json / ovpn.json in RAM; model.json on flash). The answer is a WHITE
-- LIST built here field by field: mode, state, wan, the channels (role, protocol, server NAME, country, connecting), the GL language
-- and the link of our page - never a key, a psk, a host address, a login or a session id.
local M = {}
M.CONF = '/etc/homensai-ov'
M.RAM = '/var/run/homensai-ov'
M.PAGE = '/cgi-bin/luci/admin/services/homensai-vpn'
-- a13-137 F13 (review N-3, owner rule «one core state for every reading»): the note reads the page's own core state <ram>/core-state.json
-- (ov_state.build: meta, internet, pair.carrier, lanes[].via) with ITS freshness bound meta.stale_after_s and the same boot - never a
-- verdict of its own from core.json. STALE = the bound when the file does not carry one (= ov_state.stale_after_s(): 3 ticks of 10 s)
M.STALE = 30          -- s: a core state older than this = the module does not answer (VPN-OWN-604)
M.STATE = '/core-state.json'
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

-- the carrier of a channel by the core state -> {tunnel, server} | nil
local function live_of(cs, id)
  if type(cs) ~= 'table' then return nil end
  local p = type(cs.pair) == 'table' and cs.pair or nil
  if p and p.channel == id and type(p.carrier) == 'table' then return {tunnel = p.carrier.tunnel, server = p.carrier.server} end
  if type(cs.lanes) == 'table' then
    for _, ln in ipairs(cs.lanes) do
      if type(ln) == 'table' and ln.id == id and type(ln.via) == 'table' then return {tunnel = ln.via.tunnel, server = ln.via.server} end
    end
  end
  return nil
end

-- one channel -> {id, role, proto, server, country, connecting} (pure)
local function channel(ch, cs, model, ovpn)
  local live = live_of(cs, ch.id)
  local carrier = (live and type(live.tunnel) == 'string' and live.tunnel) or (type(ch.active) == 'string' and ch.active) or nil
  local out = {id = str(ch.id, 16), role = (ch.role == 'pair' or ch.role == 'lane') and ch.role or 'lane'}
  if not carrier then return out end
  local tun = by_id(model.tunnels, carrier)
  local ovp = by_id(model.openvpn, carrier)
  local srv
  if tun then
    out.proto = 'wireguard'
    local sid = (live and live.tunnel == carrier and type(live.server) == 'string' and live.server) or (type(tun.active) == 'string' and tun.active) or nil
    srv = sid and by_id(model.servers, sid) or nil
  elseif ovp then
    out.proto = 'openvpn'
    local st = type(ovpn) == 'table' and type(ovpn[carrier]) == 'table' and ovpn[carrier] or nil
    if st and st.connecting == true then out.connecting = true end
    -- a13-137 R2-7 (Codex 6.3 re-review №7): the OpenVPN server of the core state (its host id), never ovpn.json's host beside it
    local sid = live and live.tunnel == carrier and type(live.server) == 'string' and live.server or nil
    srv = sid and by_id(ovp.servers, sid) or nil
  end
  if srv then
    out.server = str(srv.name) or str(srv.host_name)
    out.country = country(srv.country)
  end
  return out
end

-- the whole answer from the decoded files (pure; now = wall seconds, up = uptime seconds, boot = the kernel boot id)
function M.summary(mode_doc, cs, model, ovpn, now, lang, up, boot, gone)
  local mode = type(mode_doc) == 'table' and mode_doc.mode or nil
  if mode ~= 'on' and mode ~= 'off' and mode ~= 'enabling' and mode ~= 'restoring' then
    mode = (mode_doc == nil) and 'off' or 'unknown'
  end
  local res = {v = 1, product = 'HomenS.AI', mode = mode, lang = M.lang(lang), page = M.PAGE, channels = {}}
  if mode == 'off' then res.state = 'off'; return res end
  local meta = type(cs) == 'table' and type(cs.meta) == 'table' and cs.meta or nil
  if meta and type(boot) == 'string' and meta.boot ~= boot then meta, cs = nil, nil end  -- another boot: no current state
  -- a13-137 R2-7: the rpc's rule (ov_state.serve) - a state the daemon wrote is never current without the daemon
  if meta and gone == true and meta.source ~= 'rpc' then meta, cs = nil, nil end
  local mu, mt = meta and tonumber(meta.up) or nil, meta and tonumber(meta.made_at) or nil
  if mu and type(up) == 'number' then res.age = math.max(0, math.floor(up - mu))  -- the core state's own clock (as ov_state.serve)
  elseif mt and type(now) == 'number' then res.age = math.max(0, math.floor(now - mt)) end
  local lim = meta and tonumber(meta.stale_after_s) or M.STALE
  local net = type(cs) == 'table' and type(cs.internet) == 'table' and cs.internet or nil
  if net and (net.wan == 'up' or net.wan == 'down') then res.wan = net.wan end
  if mode == 'on' then
    if not meta or res.age == nil or res.age > lim then res.state = 'stale'; res.code = M.NO_STATUS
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
      res.channels[#res.channels + 1] = channel(ch, cs, model, ovpn)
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
  else
    local up = opt.up
    if up == nil then up = tonumber(string.match(rd('/proc/uptime') or '', '^([%d%.]+)')) end
    local boot = opt.boot
    if boot == nil then boot = string.match(rd('/proc/sys/kernel/random/boot_id') or '', '^([%w%-]+)') end
    local gone = opt.gone
    if gone == nil then  -- a13-137 R2-7 / R3-7: the daemon's pid is not a live module daemon (ov_main daemon_alive; no pid = gone)
      gone = true
      local pid = tonumber(string.match(rd(ram .. '/daemon.pid') or '', '^%s*(%d+)%s*$') or '')
      if type(pid) == 'number' and pid == math.floor(pid) then
        local cmd = rd((opt.proc or '/proc') .. '/' .. string.format('%d', pid) .. '/cmdline') or ''
        gone = not (cmd:find('ov_main', 1, true) and cmd:find('daemon', 1, true))
      end
    end
    res = M.summary(mode_doc, M.read_json(ram .. M.STATE), M.read_json(conf .. '/model.json'), M.read_json(ram .. '/ovpn.json'),
      opt.now or os.time(), opt.lang, up, boot, gone)
  end
  res.luci_port = M.luci_port(rd(opt.uhttpd or '/etc/config/uhttpd'))
  return res
end

return M
