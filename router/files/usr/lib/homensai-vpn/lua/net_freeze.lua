-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- net_freeze.lua: a12-65 F7, the owner option «Перезагрузка при зависании сети» (net_freeze_reboot, DEFAULT OFF - the owner has not
-- been asked yet). Lua twin of net_freeze.py (shared cases router/tests/net_freeze_cases.json). Pure logic, no I/O.
-- H1 (docs/KNOWN-LIMITATIONS.md, «★ для разработчиков»): the whole router freezes (no ping, no SSH, no forwarding) while the
-- kernel stays alive - the GL mtkhnat driver (MT7981) blocks the shared events workqueue of CPU0 (entry_delete_by_mac) behind
-- the WireGuard workers; it ended with a self-reboot after 4.4-10 min or never. Our process cannot repair a kernel driver; the
-- option only shortens the freeze: kernel.hung_task_panic=1 and kernel.hung_task_timeout_secs=TIMEOUT, so a task blocked that
-- long panics the kernel, and kernel.panic (seconds before the reboot after a panic; 0 = never) is set to REBOOT only when it is 0
-- (Nano X2: a panic without a reboot would hang for ever). Option off: nothing is touched; turned off after on: the values found
-- before are written back (a reboot restores the kernel defaults anyway).
-- plan(enabled, current, saved) -> {writes={{key,value}}, saved=<the originals to keep or NULL>, status={...}}
--   current: {panic=, timeout=, reboot=} strings or nil (nil: the file is absent)
local canon=require('canon')
local M={}
local NULL=canon.null
M.FILES={panic='/proc/sys/kernel/hung_task_panic',timeout='/proc/sys/kernel/hung_task_timeout_secs',reboot='/proc/sys/kernel/panic'}
M.TIMEOUT='60';M.PANIC='1';M.REBOOT='10'
M.ARMED='NET-FREEZE-REBOOT-ARMED';M.UNSUPPORTED='NET-FREEZE-UNSUPPORTED'
M.KEYS={'panic','timeout','reboot'}

local function value(v)
  if type(v)~='string' then return nil end
  local s=string.match(v,'^%s*([0-9]+)%s*$')
  if s==nil or #s>10 then return nil end
  return s
end

function M.plan(enabled,current,saved)
  current=type(current)=='table' and current or {}
  local cur={};for _,k in ipairs(M.KEYS) do cur[k]=value(current[k]) end
  local keep=nil
  if type(saved)=='table' and saved~=NULL then
    local all=true;for _,k in ipairs(M.KEYS) do if not value(saved[k]) then all=false end end
    if all then keep={};for _,k in ipairs(M.KEYS) do keep[k]=value(saved[k]) end end
  end
  local supported=true;for _,k in ipairs(M.KEYS) do if cur[k]==nil then supported=false end end
  local writes=canon.array({})
  local code=NULL
  local want=nil
  if enabled==true then
    if not supported then code=M.UNSUPPORTED
    else
      if keep==nil then keep={panic=cur.panic,timeout=cur.timeout,reboot=cur.reboot} end
      want={panic=M.PANIC,timeout=M.TIMEOUT,reboot=tonumber(cur.reboot)>0 and cur.reboot or M.REBOOT};code=M.ARMED
    end
  elseif keep~=nil then
    if supported then want=keep end
    keep=nil
  end
  if want then
    -- Nano round 2 X2 (net_freeze.py: the same): arming writes hung_task_panic LAST, disarming FIRST
    local order=enabled==true and {'reboot','timeout','panic'} or {'panic','timeout','reboot'}
    for _,k in ipairs(order) do if cur[k]~=want[k] then writes[#writes+1]=canon.array({k,want[k]}) end end
  end
  local armed=enabled==true and supported
  return canon.object({writes=writes,saved=keep and canon.object({panic=keep.panic,timeout=keep.timeout,reboot=keep.reboot}) or NULL,
    status=canon.object({enabled=enabled==true,supported=supported,armed=armed,code=code,timeout=armed and tonumber(M.TIMEOUT) or NULL})})
end

return M
