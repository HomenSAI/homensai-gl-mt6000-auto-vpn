-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-48 EXPERIMENT SWITCHES (owner 17.11.2026): stand-only options of the section 'lab' of /etc/config/homensai_vpn (no page, no RPC,
-- never written by the product); a missing section/option or an invalid value = the default = exactly the behaviour of -47. Read straight
-- from the file (no uci library), at most once per CACHE_SECONDS per process. `lua lab_switch.lua journal` (init.d, every service start):
-- one LAB-SWITCH-ON line per option not at its default, one LAB-SWITCH-INVALID per invalid/unknown option; LAB-SWITCH-ACTION for a
-- decision a non-default switch changed. Python twin: lab_switch.py (same names, defaults, limits, lines).
pcall(require,'fmt_safe')  -- a13-162: string.format safe past int32 (uptime over 24.85 days)
local M={}
M.CONFIG='/etc/config/homensai_vpn'
M.SECTION='lab'
M.CACHE_SECONDS=5
M.FILE_MAX=65536
M.CODE_ON='LAB-SWITCH-ON'
M.CODE_INVALID='LAB-SWITCH-INVALID'
M.CODE_ACTION='LAB-SWITCH-ACTION'
-- {name, kind, default, limits, hypothesis}; the ORDER is the order of the journal lines. Python: SPEC
M.SPEC={
  {'dns_stale_cache','bool',false,nil,'H1 own carry DNS cache use-stale-cache'},
  {'dns_cache_bin','enum','dnsmasq',{'dnsmasq','link','copy'},'H4 own carry DNS cache process name hv-dnscache'},
  {'dns_cache_port','int',5354,{1024,65535},'H4 own carry DNS cache port'},
  {'dns_handback','enum','start',{'start','stop-server','stop-router'},'H3 DNS hand-back trigger'},
  {'dns_stall_span','int',5,{1,60},'H3 OWN_DNS_STALL_SPAN s'},
  {'dns_stall_min','int',3,{1,1000},'H3 OWN_DNS_STALL_MIN questions'},
  {'fw_repair','enum','pass',{'pass','fast'},'H2 carry rules re-applied after a firewall reload'},
  {'gl_nudge','bool',true,nil,'H5 gl_nudge watch under Stop'},
  {'gl_nudge_poll','int',2,{1,30},'H5 gl_nudge poll interval s'},
  {'boot_hook','enum','wan',{'wan','lan'},'H6 boot watcher start event'},
  {'stop_seed','enum','late',{'off','late','early'},'H6 WG endpoint seed under Stop: off as before -31, late -47, early LAN ifup'},
  {'ntp_wait','int',0,{0,300},'H7 boot watcher waits for the NTP step s'},
  {'prep_early','bool',true,nil,'H8 PREP-STOCK early reload by the boot watcher'},
  {'boot_keep_primary','bool',true,nil,'H8 hold the working channel after the boot'},
  {'stop_quick','bool',true,nil,'H9 -47 rollback as Stop (0 = -46 HELD-ON-RESERVE)'},
  {'kpu_retry','int',0,{0,120},'H11 KERNEL-POLICY-UNVERIFIED re-verified s before BLOCKED'},
  {'adopt_firewall','bool',false,nil,'H12 firewall change of GL adopted instead of held'},
}
local ROWS={}
for _,row in ipairs(M.SPEC) do ROWS[row[1]]=row end
local cache={at=nil,raw=nil}

local function trim(s) return (string.gsub(s,'^%s+',''):gsub('%s+$','')) end
local function unquote(s)
  if #s>=2 then
    local a,b=string.sub(s,1,1),string.sub(s,-1)
    if a==b and (a=='"' or a=="'") then return string.sub(s,2,-2) end
  end
  return s
end

-- The raw options of the section named SECTION -> {name=raw}. Pure. Python: parse
function M.parse(text)
  local out={}
  if type(text)~='string' then return out end
  local inside=false
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    line=trim(line)
    if line~='' and string.sub(line,1,1)~='#' then
      if string.match(line,'^config%s') or line=='config' then
        local name=string.match(line,'^config%s+%S+%s+(%S+)$')
        inside=name~=nil and unquote(name)==M.SECTION
      elseif inside then
        local key,value=string.match(line,'^option%s+([%w_]+)%s+(.-)$')
        if key and not string.match(key,'[^A-Za-z0-9_]') then out[key]=unquote(trim(value)) end
      end
    end
  end
  return out
end

-- -> value, valid. Pure. Python: check
function M.check(name,raw)
  local row=ROWS[name]
  if row==nil then return nil,false end
  local kind,default,limits=row[2],row[3],row[4]
  if type(raw)~='string' then return default,false end
  if kind=='bool' then
    if raw=='0' or raw=='1' then return raw=='1',true end
    return default,false
  end
  if kind=='int' then
    if not string.match(raw,'^%d%d?%d?%d?%d?%d?$') then return default,false end
    local value=tonumber(raw)
    if value>=limits[1] and value<=limits[2] then return value,true end
    return default,false
  end
  for _,v in ipairs(limits) do if raw==v then return raw,true end end
  return default,false
end

function M.text(value)
  if value==true then return '1' end
  if value==false then return '0' end
  if type(value)=='number' then return string.format('%d',value) end
  return tostring(value)
end

local function path() return os.getenv('HOMENSAI_LAB_CONFIG') or M.CONFIG end

function M.reset() cache.at=nil;cache.raw=nil end

-- {name=raw}, read at most once per CACHE_SECONDS; a missing/unreadable file = {}. Never raises. Python: raw
function M.raw()
  local now=os.time()
  if cache.at~=nil and now>=cache.at and now-cache.at<M.CACHE_SECONDS and type(cache.raw)=='table' then return cache.raw end
  local values={}
  local ok,res=pcall(function()
    local f=io.open(path(),'r')
    if not f then return {} end
    local data=f:read(M.FILE_MAX+1) or ''
    f:close()
    if #data>M.FILE_MAX then return {} end
    return M.parse(data)
  end)
  if ok and type(res)=='table' then values=res end
  cache.at=now;cache.raw=values
  return values
end

-- true when the section 'lab' has any option (the stand). Never raises. Python: present
function M.present()
  local ok,r=pcall(M.raw)
  return ok and type(r)=='table' and next(r)~=nil
end
-- The effective value of one switch. Never raises. Python: get
function M.get(name)
  local row=ROWS[name]
  if row==nil then return nil end
  local ok,value=pcall(function()
    local r=M.raw()
    if r[name]==nil then return row[3] end
    return (M.check(name,r[name]))
  end)
  if ok and value~=nil then return value end
  return row[3]
end

function M.is_default(name)
  local row=ROWS[name]
  return row==nil or M.get(name)==row[3]
end

-- The service-start journal lines. Pure for values. Python: lines
function M.lines(values)
  values=values or M.raw()
  local out={}
  for _,row in ipairs(M.SPEC) do
    local name,default,hypothesis=row[1],row[3],row[5]
    if values[name]~=nil then
      local value,valid=M.check(name,values[name])
      if not valid then
        local shown=string.sub(string.gsub(values[name],'[^A-Za-z0-9%._:/%-]','?'),1,24)
        if shown=='' then shown='(empty)' end
        out[#out+1]=M.CODE_INVALID..': '..name..' '..shown..' ignored, default '..M.text(default)..' used ('..hypothesis..')'
      elseif value~=default then
        out[#out+1]=M.CODE_ON..': '..name..' '..M.text(value)..' (default '..M.text(default)..'; '..hypothesis..')'
      end
    end
  end
  local unknown={}
  for name in pairs(values) do if ROWS[name]==nil then unknown[#unknown+1]=name end end
  table.sort(unknown)
  for _,name in ipairs(unknown) do
    out[#out+1]=M.CODE_INVALID..': '..string.sub(string.gsub(name,'[^A-Za-z0-9_]','?'),1,32)..' unknown option ignored'
  end
  return out
end

-- One system log line (tag homensai-vpn), the character set of durable.log. Never raises. Python: log
function M.log(line)
  local text=string.gsub(tostring(line),"[^%w %.%,%:%;%-%_%/%(%)]",'')
  pcall(os.execute,"logger -t homensai-vpn '"..string.sub(text,1,400).."' >/dev/null 2>&1")
end

-- LAB-SWITCH-ACTION: a decision a non-default switch changed. every: at most one line per `every` s for this name in this process
-- (0 = once per process). Never raises. Python: action
local action_at={}
function M.action(name,detail,every)
  local ok,res=pcall(function()
    if every~=nil then
      local now=os.time();local last=action_at[name]
      if last~=nil and (every==0 or (now>=last and now-last<every)) then return false end
      action_at[name]=now
    end
    M.log(M.CODE_ACTION..': '..name..' '..M.text(M.get(name))..': '..tostring(detail))
    return true
  end)
  return ok and res==true
end

function M.journal()
  M.reset()
  local ok,out=pcall(M.lines)
  if not ok or type(out)~='table' then out={} end
  for _,line in ipairs(out) do M.log(line) end
  return out
end

function M.main(argv)
  if argv[1]=='journal' then
    for _,line in ipairs(M.journal()) do print(line) end
    return 0
  end
  if argv[1]=='show' then
    M.reset()
    for _,row in ipairs(M.SPEC) do print(row[1]..' '..M.text(M.get(row[1]))..' '..M.text(row[3])..' '..string.match(row[5],'^(%S+)')) end
    return 0
  end
  io.stderr:write('usage: lab_switch.lua journal|show\n')
  return 2
end

if arg and type(arg[0])=='string' and string.match(arg[0],'lab_switch%.lua$') and (arg[1]=='journal' or arg[1]=='show' or arg[1]=='help') then
  os.exit(M.main(arg))
end
return M
