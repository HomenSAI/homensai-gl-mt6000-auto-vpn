-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, lessons 22.11 №12 + №7: the network watchdog against the MT7981 frame-engine TX hang. Python twin:
-- py/ov_netwd.py (the reference; read its header: trigger A «transmit timed out», trigger B eth TX + conntrack frozen
-- >= 20 s with the carrier up, never on a plain WAN-down, one verdict per boot, evidence always, reboot only with the
-- setting (default OFF) and the boot-loop guard by uptime + boot_id, never the wall clock).
--   M.step(st,persist,sample,cfg) -> st,persist,verdict|nil   M.cfg_of(cfg)   M.sample(dev,kmsg)   M.kmsg()
--   M.evidence(sample,verdict)
local codes=require('ov_codes')
local S=require('ov_stops')
local M={}
local function C(key) return codes.code(key) end

-- a12-73: the watchdog limits come from ov_stops (the ONE table)
M.CFG={enabled=false,freeze=S.val('netwd_freeze'),min_uptime=S.val('netwd_min_uptime'),max_chain=S.val('netwd_max_chain'),
  stable_uptime=S.val('netwd_stable_uptime')}
local NUMS={'freeze','min_uptime','max_chain','stable_uptime'}
M.PATTERN='transmit timed out'
local CHAIN_MAX=8
local GAP=S.val('netwd_gap')  -- s: a longer silence between two samples restarts the freeze timer (see py/ov_netwd)
-- Opus 22.11 OP-M5: an ethN line only (not usb0 / wlan / a bridge): «eth0: transmit timed out»
local function eth_line(x) return type(x)=='string' and x:find('%f[%w_]eth%d+: transmit timed out')~=nil end

local function num(v) return type(v)=='number' and v==v and v~=math.huge and v~=-math.huge end
local function int(v) return num(v) and v==math.floor(v) end

function M.cfg_of(cfg)
  local out={}
  for k,v in pairs(M.CFG) do out[k]=v end
  if type(cfg)=='table' then
    if cfg.enabled==true then out.enabled=true end
    for _,k in ipairs(NUMS) do if int(cfg[k]) and cfg[k]>=1 then out[k]=cfg[k] end end
  end
  out.freeze=math.max(out.freeze,10)
  return out
end

local function chain_of(persist)
  local p=type(persist)=='table' and persist or {}
  local c,out=type(p.chain)=='table' and p.chain or {},{}
  for _,b in ipairs(c) do if type(b)=='string' then out[#out+1]=b end end
  while #out>CHAIN_MAX do table.remove(out,1) end
  return out
end
local function has(l,v) for _,x in ipairs(l) do if x==v then return true end end;return false end

function M.step(st,persist,sample,cfg)
  cfg=M.cfg_of(cfg)
  local s=type(sample)=='table' and sample or {}
  local up,boot=s.up,s.boot
  local t={}
  for k,v in pairs(type(st)=='table' and st or {}) do t[k]=v end
  st=t
  local chain=chain_of(persist)
  local unknown=persist==false  -- Opus 22.11 OP-M7: a damaged netwd.json is an unknown history
  if not num(up) or type(boot)~='string' or boot=='' then
    if unknown then return st,false,nil end
    return st,{chain=chain},nil
  end
  if st.boot~=boot then st={boot=boot} end
  if #chain>0 and up>=cfg.stable_uptime and not st.fired and st.pending==nil and not has(chain,boot) then chain={} end
  if unknown and up>=cfg.stable_uptime and not st.fired then unknown=false end  -- the history starts again (file healed)
  if unknown then persist=false else persist={chain=chain} end  -- false = still unknown: the daemon leaves the file alone
  if st.fired then return st,persist,nil end
  st.pending=nil  -- Opus 22.11 OP-M5: nothing is remembered across the min_uptime guard
  local reason=nil
  local klog=type(s.klog)=='table' and s.klog or {}
  for _,x in ipairs(klog) do
    if eth_line(x) then reason='tx-timeout';break end
  end
  local tx,ct,carrier=s.tx,s.ct,s.carrier
  local last=st.last
  local gap=num(last) and (up-last>GAP or up<last)
  st.last=up
  local frozen=0
  if carrier==true and s.route==true and s.lan==true and int(tx) and int(ct) then
    if st.tx==tx and st.ct==ct and num(st.since) and not gap then frozen=up-st.since
    else st.tx=tx;st.ct=ct;st.since=up end
  else
    st.tx=nil;st.ct=nil;st.since=nil
  end
  if reason==nil and frozen>=cfg.freeze then reason='frozen' end
  if reason==nil then return st,persist,nil end
  if up<cfg.min_uptime then return st,persist,nil end  -- dropped, a real hang shows again later
  if s.busy==true then return st,persist,nil end  -- Opus 22.11 OP-M6: a transition / the lock runs - postponed, not latched
  st.fired=true
  local v={reason=reason,evidence=true,frozen_s=frozen,chain=#chain}
  if not cfg.enabled then v.code=C('OWN-NETWD-HANG');v.reboot=false
  elseif unknown then v.code=C('OWN-NETWD-HANG');v.reboot=false;v.history='unknown'
  elseif #chain>=cfg.max_chain then v.code=C('OWN-NETWD-LOOP-GUARD');v.reboot=false
  else
    v.code=C('OWN-NETWD-REBOOT');v.reboot=true
    local nc={}
    for _,b in ipairs(chain) do nc[#nc+1]=b end
    if nc[#nc]~=boot then nc[#nc+1]=boot end
    while #nc>CHAIN_MAX do table.remove(nc,1) end
    persist={chain=nc}
  end
  return st,persist,v
end

-- I/O helpers (the router; tests replace them) -------------------------------------------------------------------
local function read(path,limit)
  local f=io.open(path,'r')
  if not f then return nil end
  local s=f:read(limit or 256);f:close()
  return s
end
local function int_of(text)
  local t=(text or ''):match('^%s*(%d+)%s*$')
  return t and tonumber(t) or nil
end

-- new kernel lines since the open: /dev/kmsg non-blocking through nixio (present with LuCI); without nixio trigger A is
-- off and only trigger B (frozen TX + conntrack) works. Reading /dev/kmsg never writes to the kernel log.
function M.kmsg(path)
  local ok,nixio=pcall(require,'nixio')
  if not ok or type(nixio)~='table' or not nixio.open then return nil end
  local fd=nixio.open(path or '/dev/kmsg','r')
  if not fd then return nil end
  fd:setblocking(false)
  pcall(function() fd:seek(0,'end') end)
  return {lines=function(cap)
    local out={}
    cap=cap or 64
    while #out<cap do
      local rec,_,errno=fd:read(8192)
      -- a12-72e FIX (stage V 24.11: `ov_netwd.lua:127: attempt to index local 'rec' (a boolean value)` x1964): nixio answers a
      -- non-blocking read with nothing new (EAGAIN) by FALSE, not nil - the end of the new records, never a record
      if rec==nil or rec==false then
        if errno~=32 then break end  -- EPIPE: records overwritten meanwhile - continue with the next one
      elseif rec=='' then break
      else out[#out+1]=((rec:match(';(.*)$') or rec):gsub('%s+$','')):sub(1,200) end
    end
    return out
  end}
end

local function route_up()
  local first=true
  for line in (read('/proc/net/route',8192) or ''):gmatch('[^\n]+') do
    if first then first=false
    else
      local f={}
      for w in line:gmatch('%S+') do f[#f+1]=w end
      if #f>=8 and f[2]=='00000000' and f[8]=='00000000' then return true end
    end
  end
  return false
end
local function lan_neighbour(dev)
  local first=true
  for line in (read('/proc/net/arp',8192) or ''):gmatch('[^\n]+') do
    if first then first=false
    else
      local f={}
      for w in line:gmatch('%S+') do f[#f+1]=w end
      if #f>=6 and f[6]==dev and f[3]=='0x2' then return true end
    end
  end
  return false
end

function M.sample(dev,kmsg)
  local up=(read('/proc/uptime') or ''):match('^(%d+%.?%d*)')
  local car=read('/sys/class/net/'..dev..'/carrier')
  local boot=(read('/proc/sys/kernel/random/boot_id') or ''):gsub('%s+','')
  local carrier=nil
  if car~=nil then carrier=(car:gsub('%s+',''))=='1' end
  return {up=up and tonumber(up) or nil,boot=boot~='' and boot or nil,carrier=carrier,
    tx=int_of(read('/sys/class/net/'..dev..'/statistics/tx_packets')),
    ct=int_of(read('/proc/sys/net/netfilter/nf_conntrack_count')),
    route=route_up(),lan=lan_neighbour('br-lan'),
    klog=kmsg and kmsg.lines() or {}}
end

function M.evidence(smp,verdict)
  local mem={}
  for line in (read('/proc/meminfo',4096) or ''):gmatch('[^\n]+') do
    local k,v=line:match('^([%w_]+):%s*(.-)%s*$')
    if k=='MemTotal' or k=='MemAvailable' or k=='Slab' or k=='SUnreclaim' then mem[k]=v end
  end
  return {sample=smp,verdict=verdict,mem=mem,load=((read('/proc/loadavg') or ''):gsub('%s+$',''))}
end

return M
