-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage Б part 1 (phase Ф4): the mode gate of the product setting and the OpenVPN members of the
-- controller (pure). Python twin: py/ov_mode.py (the reference; read its header). Shared cases ov_cases_b1.json.
--   M.allowed(settings) M.ovpn_members(model) M.is_ovpn(model,tid) M.alive_devs(checks) M.switch_refused(model,tid,alive)
--   M.ovpn_addr(text)
local json=require('cjson')
local codes=require('ov_codes')
local M={}
local function C(key) return codes.code(key) end

-- a95 A-06 (docs/DECISIONS.md): the rename keeps the meaning of the consent - the version stays 1 (see py)
M.WARNING_VERSION=1
M.WARNING={
  ru='«Свой VPN»: пока режим включён, VPN этого роутера ведёт модуль HomenS.AI. Приложение GL, облако GL '..
     'и страницы VPN в интерфейсе GL больше не управляют VPN (их изменения не применяются). Выключение режима '..
     'возвращает всё под управление GL. IPv6 из сети в интернет в этом режиме блокируется.',
  en='«Own VPN»: while the mode is on, the VPN of this router is run by the HomenS.AI module. The GL app, the '..
     'GL cloud and the VPN pages of the GL interface no longer control VPN (their changes are not applied). Turning '..
     'the mode off hands everything back to GL. IPv6 from the network to the internet is blocked in this mode.'}
M.DEFAULTS={full_control=false,full_control_consent=0}

local function ovo(s) return type(s)=='string' and string.match(s,'^ovo%d%d?$')~=nil end
local function isint(v) return type(v)=='number' and v==math.floor(v) end

function M.allowed(settings)
  local s=type(settings)=='table' and settings or {}
  if s.full_control~=true then return {ok=false,code=C('OWN-MODE-NOT-ALLOWED')} end
  local v=s.full_control_consent
  if not isint(v) or v~=M.WARNING_VERSION then return {ok=false,code=C('OWN-CONSENT-MISSING')} end
  return {ok=true,code=nil}
end

local function entries(model)
  local ents={}
  for _,e in ipairs(model.openvpn or {}) do
    if type(e)=='table' and e.kind=='ovpn' and e.id~=nil then ents[e.id]=e end
  end
  return ents
end

function M.ovpn_members(model)
  local ents,out,seen=entries(model),{},{}
  for _,c in ipairs(model.channels or {}) do
    local list={}
    for _,tid in ipairs(c.members or {}) do list[#list+1]=tid end
    local r=(c.role=='pair' and type(c.reserve)=='table') and c.reserve or {}  -- a12-111 (d): + the reserve's kept-up OpenVPN (see py)
    for _,x in ipairs(type(r.up)=='table' and r.up or {}) do
      for _,m in ipairs(r.members or {}) do if m==x then list[#list+1]=x end end
    end
    for _,tid in ipairs(list) do
      if ents[tid] and not seen[tid] then seen[tid]=true;out[#out+1]=ents[tid] end
    end
  end
  return out
end

function M.is_ovpn(model,tid) return entries(model)[tid]~=nil end

function M.alive_devs(checks)
  local keys,out={},{}
  for k in pairs(checks or {}) do keys[#keys+1]=k end
  table.sort(keys)
  for _,tid in ipairs(keys) do
    local x=checks[tid]
    if type(x)=='table' and x.verdict=='alive' and ovo(x.dev) then out[tid]=x.dev end
  end
  return out
end

function M.switch_refused(model,tid,alive)
  if M.is_ovpn(model,tid) and not (alive or {})[tid] then return C('OWN-OVPN-RESERVE-NOT-ALIVE') end
  return nil
end

function M.ovpn_addr(text)
  if type(text)~='string' or text=='' then return {} end
  local ok,v=pcall(json.decode,text)
  if not ok or type(v)~='table' then return {} end
  local out={}
  for _,x in ipairs(v) do
    if type(x)=='table' and ovo(x.ifname) then
      local addrs={}
      local ai=type(x.addr_info)=='table' and x.addr_info or {}
      for _,a in ipairs(ai) do
        if type(a)=='table' and a.family=='inet' and type(a['local'])=='string' then
          local p=a.prefixlen
          if not (isint(p) and p>=0 and p<=32) then p=32 end
          addrs[#addrs+1]=string.format('%s/%d',a['local'],p)
        end
      end
      if #addrs>0 then out[x.ifname]=addrs end
    end
  end
  return out
end


-- A81-10: WHO OWNS THE TUNNELS - the one truth table (read py/ov_mode.owner: the table, the marks, every place that answers alike)
M.OWNER_MODES={off=true,on=true,enabling=true,restoring=true}
M.TAKEOVER_MARKS={'gl-backup.json','gl-backup.2.json','gl-neutral/99-vpn-client-tunnel-switch','gl-neutral/network-rules'}
function M.takeover_marks(conf)
  local out={}
  for _,m in ipairs(M.TAKEOVER_MARKS) do
    local f=io.open(conf..'/'..m,'rb')
    if f then f:close();out[#out+1]=m end
  end
  return out
end
function M.owner(m,marks)
  if m==nil then return #marks()>0 and 'unknown' or 'off' end
  local v=type(m)=='table' and m.mode or nil
  if type(v)=='string' and M.OWNER_MODES[v] then return v end
  return 'unknown'
end

return M
