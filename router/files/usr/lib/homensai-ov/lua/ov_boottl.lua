-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-108 tg: the BOOT TIMELINE of this boot (<ram>/boottl.json, published in core.json 'bt') and the LAST SIGN OF LIFE on
-- flash (<conf>/alive.json) - pure. Python twin: py/ov_boottl.py (the reference: read its header). Shared cases: tests/test_ov_tg108.py +
-- tests/ov_driver_tg108.lua.
--   M.new(boot,up,prev) M.clean(x,boot) M.alive(boot,up,wall,net) M.alive_clean(x) M.mark(bt,key,up) M.observe(bt,chans,now)
--   M.alive_due(last,last_net,now,net)
local M={}
M.FILE='boottl.json'
M.ALIVE_FILE='alive.json'
M.VERSION=1
M.ALIVE_EVERY=600
M.ALIVE_MIN=60
M.WINDOW=600
M.KEEP_CH=16
local INT_MAX=2147483647
local floor=math.floor

local function boot(v) if type(v)=='string' and v~='' then return string.sub(v,1,64) end;return nil end
local function n(v) if type(v)=='number' and v==floor(v) and v>=0 and v<=INT_MAX then return v end;return nil end
local function sec(v)
  if type(v)~='number' or v~=v or v<0 or v>INT_MAX then return nil end
  return floor(v)
end
local function id(v)
  if type(v)~='string' or v=='' then return nil end
  return string.sub((string.gsub(v,'[^%w_.:%-]','_')),1,32)
end
local function keys(t) local o={};for k in pairs(t or {}) do if type(k)=='string' then o[#o+1]=k end end;table.sort(o);return o end
local function count(t) local c=0;for _ in pairs(t) do c=c+1 end;return c end

function M.alive_clean(x)
  if type(x)~='table' or x.v~=M.VERSION or boot(x.b)==nil or n(x.u)==nil or n(x.w)==nil or (x.net~=0 and x.net~=1) then return nil end
  return {b=boot(x.b),u=x.u,w=x.w,net=x.net}
end

function M.alive(b,up,wall,net)
  local bb,u,w=boot(b),sec(up),sec(wall)
  if bb==nil or u==nil or w==nil or w==0 then return nil end
  return {v=M.VERSION,b=bb,u=u,w=w,net=net and 1 or 0}
end

function M.alive_due(last,last_net,now,net)
  if last==nil or now<last then return true end
  if now-last>=M.ALIVE_EVERY then return true end
  return (net and 1 or 0)~=last_net and now-last>=M.ALIVE_MIN
end

function M.new(b,up,prev)
  local bt={v=M.VERSION,b=boot(b) or 'unknown',start=sec(up) or 0,ch={}}
  local p=M.alive_clean(prev)
  if p~=nil and p.b~=bt.b then bt.prev=p end
  return bt
end

function M.clean(x,b)
  local bb=boot(b)
  if type(x)~='table' or x.v~=M.VERSION or bb==nil or x.b~=bb or n(x.start)==nil then return nil end
  local bt={v=M.VERSION,b=bb,start=x.start,ch={}}
  if type(x.prev)=='table' then
    local q={};for k,v in pairs(x.prev) do q[k]=v end;q.v=M.VERSION
    local p=M.alive_clean(q)
    if p~=nil and p.b~=bb then bt.prev=p end
  end
  for _,k in ipairs({'tun','net'}) do if n(x[k])~=nil then bt[k]=x[k] end end
  local ch=type(x.ch)=='table' and x.ch or {}
  local ks=keys(ch)
  for i=1,math.min(#ks,M.KEEP_CH) do
    local c=ks[i]
    local r,cid=ch[c],id(c)
    if cid~=nil and type(r)=='table' and n(r.u)~=nil and (r.r=='pair' or r.r=='lane') then
      local y={u=r.u,r=r.r}
      for _,k in ipairs({'t','s'}) do if id(r[k])~=nil then y[k]=id(r[k]) end end
      if r.p=='wg' or r.p=='ovpn' then y.p=r.p end
      bt.ch[cid]=y
    end
  end
  return bt
end

function M.mark(bt,key,up)
  if (key~='tun' and key~='net') or bt[key]~=nil or sec(up)==nil then return false end
  bt[key]=sec(up)
  return true
end

function M.observe(bt,chans,now)
  local changed=false
  local u=sec(now)
  if u==nil then return false end
  for _,c in ipairs(chans or {}) do
    if type(c)=='table' and c.ok==true and (c.role=='pair' or c.role=='lane') then
      local cid=id(c.id)
      if cid~=nil then
        if bt.ch[cid]==nil and count(bt.ch)<M.KEEP_CH then
          local r={u=u,r=c.role}
          if id(c.carrier)~=nil then r.t=id(c.carrier) end
          if id(c.server)~=nil then r.s=id(c.server) end
          if c.proto=='wg' or c.proto=='ovpn' then r.p=c.proto end
          bt.ch[cid]=r
          changed=true
        end
        if c.role=='pair' and bt.net==nil then bt.net=u;changed=true end
      end
    end
  end
  return changed
end

return M
