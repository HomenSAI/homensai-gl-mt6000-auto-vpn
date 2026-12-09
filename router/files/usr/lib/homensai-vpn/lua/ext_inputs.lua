-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- ext_inputs.lua: the smallest bounded input hook of the G2 external-cause modules (a12-70): status.ext_inputs for the
-- router-side inputs the monitor status does not carry yet. Python twin: ext_inputs.py (the docstring there has the wiring).
-- io = {read(path)->text|nil, glob(pattern)->{path} , run(name)->text|nil}; never raises; a missing piece = absent key.
-- Our processes (cmdline contains 'homensai') are ours_rss_kb; the largest other one is foreign_top (E2 never blames our growth).
local M={}
M.EVERY=60;M.GLOB_MAX=256;M.OURS='homensai'

local function int(s)
  if type(s)~='string' or not string.find(s,'^%-?%d+$') or #s>13 then return nil end
  return tonumber(s)
end

function M.parse_meminfo(text)
  if type(text)~='string' then return nil,nil end
  return tonumber(string.match(text,'MemTotal:%s*(%d+)') or ''),tonumber(string.match(text,'MemAvailable:%s*(%d+)') or '')
end

function M.parse_rss(text)
  if type(text)~='string' then return nil,nil end
  local n=string.match(text,'Name:%s*(%S+)')
  return n and string.sub(n,1,32) or nil,tonumber(string.match(text,'VmRSS:%s*(%d+)') or '')
end

function M.parse_df(text)
  if type(text)~='string' then return nil,nil end
  local lines={}
  for line in string.gmatch(text,'[^\n]+') do if string.find(line,'%S') then lines[#lines+1]=line end end
  if #lines<2 then return nil,nil end
  local f={}
  for w in string.gmatch(lines[#lines],'%S+') do f[#f+1]=w end
  if #f<4 then return nil,nil end
  return int(f[4]),int(f[2])
end

function M.parse_thermal(texts)
  local best=nil
  for _,x in ipairs(texts) do
    if type(x)=='string' then
      local v=int(string.match(x,'^%s*(.-)%s*$'))
      if v~=nil and v>0 and v<200000 and (best==nil or v>best) then best=v end
    end
  end
  return best
end

function M.parse_iwinfo(text)
  if type(text)~='string' or not string.find(text,'ESSID',1,true) then return nil end
  local essid=string.match(text,'ESSID:%s*(%S+)')
  local up=essid~=nil and essid~='unknown' and not string.find(text,'Access Point:%s*00:00:00:00:00:00')
  local sig=string.match(text,'Signal:%s*(%-?%d+)%s*dBm');local ch=string.match(text,'Channel:%s*(%d+)')
  return {up=up,signal=(sig and up) and tonumber(sig) or nil,channel=ch and tonumber(ch) or nil}
end

M.BOOT_KINDS={['power-cut']=true,reboot=true,crash=true,unknown=true}  -- boot_cause.KINDS (boot-kind.json)
-- a12-71: boot {id, t, kind} of THIS boot (Python twin parse_boot): kernel boot_id, /proc/uptime, boot_cause's boot-kind.json
function M.parse_boot(boot_id,uptime,kind_text,now)
  local bid=type(boot_id)=='string' and string.match(boot_id,'^%s*(.-)%s*$') or ''
  if #bid<8 or #bid>36 or not string.find(bid,'^[0-9a-f%-]+$') then return nil end
  local out={id=bid}
  local up=type(uptime)=='string' and string.match(uptime,'^%s*(%d+)[%.%d]*%s') or nil
  if up and #up<=10 and type(now)=='number' and now>=tonumber(up) then out.t=now-tonumber(up) end
  local k=type(kind_text)=='string' and string.match(kind_text,'"kind"%s*:%s*"([a-z%-]+)"') or nil
  if k and #k<=16 and M.BOOT_KINDS[k] then out.kind=k end
  return out
end

function M.sample(io)
  local out={}
  local function safe(fn,...) local ok,v=pcall(fn,...);if ok then return v end;return nil end
  local total,avail=M.parse_meminfo(safe(io.read,'/proc/meminfo'))
  if total~=nil and avail~=nil then
    out.mem_total_kb=total;out.mem_avail_kb=avail
    local ours,top,topkb=0,nil,-1
    local paths=safe(io.glob,'/proc/[0-9]*/status') or {}
    for i=1,math.min(#paths,M.GLOB_MAX) do
      local path=paths[i]
      local name,rss=M.parse_rss(safe(io.read,path))
      if rss~=nil then
        local cmd=safe(io.read,string.sub(path,1,#path-#'status')..'cmdline') or ''
        if string.find(cmd,M.OURS,1,true) then ours=ours+rss
        elseif rss>topkb then top,topkb=name,rss end
      end
    end
    out.ours_rss_kb=ours
    if top~=nil then out.foreign_top=top;out.foreign_top_kb=topkb end
  end
  local free,ftotal=M.parse_df(safe(io.run,'df_overlay'))
  if free~=nil and ftotal~=nil and ftotal~=0 then out.overlay_free_kb=free;out.overlay_total_kb=ftotal end
  local zones=safe(io.glob,'/sys/class/thermal/thermal_zone*/temp') or {}
  local texts={}
  for i=1,math.min(#zones,8) do texts[#texts+1]=safe(io.read,zones[i]) or false end
  local mc=M.parse_thermal(texts)
  if mc~=nil then out.thermal_mc=mc end
  local ap=M.parse_iwinfo(safe(io.run,'iwinfo_apcli'))
  if ap~=nil then out.apcli=ap end
  if type(io.runtime)=='string' and type(io.now)=='function' then
    local now=safe(io.now);now=type(now)=='number' and math.floor(now) or nil
    local boot=M.parse_boot(safe(io.read,'/proc/sys/kernel/random/boot_id'),safe(io.read,'/proc/uptime'),
      safe(io.read,io.runtime..'/boot-kind.json'),now)
    if boot~=nil then out.boot=boot end
  end
  return out
end

return M
