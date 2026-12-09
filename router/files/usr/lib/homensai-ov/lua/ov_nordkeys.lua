-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 nordkeys (F3, MT6000 01.12.2026): the NordVPN WireGuard servers GL keeps WITHOUT a key. Python twin:
-- py/ov_nordkeys.py (the reference; read its header). Pure: no I/O, no key read, logged or printed; GL's config never written.
--   M.on(v) M.name_of(sec) M.city_of(sec) M.keepalive_of(sec) M.record(sec,group,iid,enabled) M.wanted(items,enabled)
local M={}
local find,match,lower,gsub=string.find,string.match,string.lower,string.gsub
M.PORT=51820
M.DEFAULT_KEEPALIVE=25
M.DEFAULT=1
local OWN_DATA={'private_key','public_key','presharedkey','preshared_key','end_point','endpoint'}

local function one(v)
  if type(v)=='table' then
    if #v==1 and type(v[1])=='string' then return v[1] end
    return nil
  end
  if type(v)=='string' then return v end
  return nil
end

local function nord_name(n)  -- [a-z]{2}[0-9]{1,5}\.nordvpn\.com
  if type(n)~='string' then return false end
  local d=match(n,'^%l%l(%d+)%.nordvpn%.com$')
  return d~=nil and #d>=1 and #d<=5
end

-- the setting nord_keys -> false for 0 / '0' / false only; true for 1, absent and anything else (the default on)
function M.on(v)
  return not (v==false or v=='0' or v==0)
end

-- a GL peer section -> its NordVPN server name (lower case) when the peer is keyless, else nil
function M.name_of(sec)
  if type(sec)~='table' then return nil end
  for _,k in ipairs(OWN_DATA) do
    local v=sec[k]
    if v~=nil and v~='' and not (type(v)=='table' and next(v)==nil) then return nil end
  end
  local n=one(sec.name)
  n=type(n)=='string' and lower(n) or nil
  if n~=nil and nord_name(n) then return n end
  return nil
end

-- GL 'location' 'Ukraine,Kyiv' -> 'kyiv' | nil
function M.city_of(sec)
  if type(sec)~='table' then return nil end
  local loc=one(sec.location) or ''
  local a,b=match(loc,'^([A-Za-z .%-]+),([A-Za-z .%-]+)$')
  if a==nil or #a>40 or #b>40 then return nil end
  local c=gsub(lower(gsub(gsub(b,'^%s+',''),'%s+$','')),'[ %.]+','-')
  c=gsub(gsub(c,'^%-+',''),'%-+$','')
  if #c>=1 and #c<=40 and find(c,'^[a-z%-]+$') then return c end
  return nil
end

function M.keepalive_of(sec)
  local v=type(sec)=='table' and one(sec.persistent_keepalive) or nil
  if type(v)=='string' and find(v,'^%d+$') and #v<=6 and tonumber(v)<=65535 then return tonumber(v) end
  return M.DEFAULT_KEEPALIVE
end

-- a keyless GL peer -> record,nil | nil,refusal key | nil,nil (see py record)
function M.record(sec,group,iid,enabled)
  if enabled==nil then enabled=M.DEFAULT end
  local name=M.name_of(sec)
  if name==nil or type(sec['.name'])~='string' then return nil,nil end
  local g=one(sec.group_id)
  if g==nil or not find(g,'^%d+$') or #g>9 or g~=group then return nil,nil end
  if not M.on(enabled) then return nil,'OWN-NORDKEY-OFF' end
  if type(iid)~='string' or iid=='' then return nil,'OWN-NORDKEY-NO-ACCOUNT' end
  return {name=name,source='wireguard:'..sec['.name'],identity=iid,port=M.PORT,keepalive=M.keepalive_of(sec),
          country=string.sub(name,1,2),city=M.city_of(sec),group=g,provider='nordvpn'},nil
end

-- the body of the import hook keyless(sec,group,iid) (ov_import.import_gl, a12-111 mt6000fit) - one line there:
--   return require('ov_nordkeys').hook(peer_by[sec],group,iid,opts,function(k,s) note(notes,k,s) end)
function M.hook(sec,group,iid,opts,note)
  local en=M.DEFAULT
  if type(opts)=='table' and opts.nord_keys~=nil then en=opts.nord_keys end
  local rec,why=M.record(sec,group,iid,en)
  if why~=nil and note~=nil then note(why,'wireguard:'..sec['.name']) end
  return rec
end

-- the items of a proof run with the setting applied: off = the keyless ones (k == 'key') are not asked
function M.wanted(items,enabled)
  if enabled==nil then enabled=M.DEFAULT end
  local out={}
  for _,x in ipairs(items or {}) do
    if M.on(enabled) or not (type(x)=='table' and x.k=='key') then out[#out+1]=x end
  end
  return out
end

return M
