-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-29: what the installed busybox/system really supports, found by cheap local feature tests (never by version number, never over the
-- network), cached in RAM for the boot (runtime/capabilities.json). Python twin: capabilities.py (same probes, same argv, same file).
-- The MT3000 busybox (GL 4.11, OpenWrt 21.02) rejects 'nslookup NAME SERVER:PORT' but takes 'nslookup -p PORT NAME SERVER'.
-- Map: nslookup_p, nslookup_server_port, nslookup_port ('p'|'server_port'|'none'), sleep_fractional (real delay, not only rc 0), gzip_t,
-- timeout ('plain' = timeout SECS cmd | 'dash_t' = timeout -t SECS cmd | 'none'), flock, sha256sum, busybox (informational string).
local M={}
M.RUNTIME='/var/run/homensai-vpn'
M.FILE='capabilities.json'
M.SCHEMA=1
M.PROBE_NAME='homensai-capability-probe.test'
M.PROBE_PORT='9'
M.PROBE_SECONDS=3
M.SLEEP_MIN=0.08
local BOOLS={'nslookup_p','nslookup_port_eq','nslookup_server_port','sleep_fractional','gzip_t','flock','sha256sum'}
local PARSE_ERRORS={'invalid ns server address','invalid number','bad port','invalid port','invalid option','unrecognized option',
  'unknown option','usage:','invalid server'}
local memo={}
local function shq(s) return "'"..s.."'" end  -- only called for a path that matched ^/[%w_./-]+$ (no quote possible)

function M.defaults()
  return {schema=M.SCHEMA,busybox='',nslookup_p=true,nslookup_port_eq=false,nslookup_server_port=false,nslookup_port='p',sleep_fractional=true,gzip_t=true,
    timeout='plain',flock=true,sha256sum=true,known=false}
end

function M.timeout_argv(caps,seconds,argv)
  local form=caps and caps.timeout
  local out={}
  if form=='plain' then out={'timeout',string.format('%d',math.floor(seconds))}
  elseif form=='dash_t' then out={'timeout','-t',string.format('%d',math.floor(seconds))} end
  for _,a in ipairs(argv) do out[#out+1]=a end
  return out
end

function M.nslookup_argv(caps,port,name,server)
  local form=caps and caps.nslookup_port
  if form=='p' then return {'nslookup','-p',tostring(port),name,server} end
  if form=='port_eq' then return {'nslookup','-port='..tostring(port),name,server} end
  if form=='server_port' then return {'nslookup',name,server..':'..tostring(port)} end
  return nil
end

local function refused(out)
  local low=string.lower(out or '')
  for _,marker in ipairs(PARSE_ERRORS) do
    if string.find(low,marker,1,true) then return true end
  end
  return false
end

local function version(out)
  local v=string.match(out or '','BusyBox v([0-9][0-9A-Za-z._%-]*)')
  return v and string.sub(v,1,32) or ''
end

-- x(argv)->rc,text; clock()->seconds (sub-second). Pure: nothing is written.
function M.probe(x,clock)
  clock=clock or require('sys').clock
  local caps={schema=M.SCHEMA,known=true}
  local _,banner=x({'sh','-c','busybox 2>&1 | head -n 3'})
  caps.busybox=version(banner)
  if (x({'timeout','1','true'}))==0 then caps.timeout='plain'
  elseif (x({'timeout','-t','1','true'}))==0 then caps.timeout='dash_t'
  else caps.timeout='none' end
  local before=clock()
  local rc=x({'sleep','0.1'})
  caps.sleep_fractional=rc==0 and clock()-before>=M.SLEEP_MIN
  caps.gzip_t=(x({'sh','-c','echo x | gzip -c | gzip -t'}))==0
  caps.flock=(x({'sh','-c','command -v flock >/dev/null 2>&1'}))==0
  caps.sha256sum=(x({'sh','-c','command -v sha256sum >/dev/null 2>&1'}))==0
  local function shell(tail)
    local argv={'sh','-c','exec nslookup "$@" 2>&1','sh'}
    for _,a in ipairs(tail) do argv[#argv+1]=a end
    return M.timeout_argv(caps,M.PROBE_SECONDS,argv)
  end
  local _,out_p=x(shell({'-p',M.PROBE_PORT,M.PROBE_NAME,'127.0.0.1'}))
  caps.nslookup_p=not refused(out_p)
  local _,out_e=x(shell({'-port='..M.PROBE_PORT,M.PROBE_NAME,'127.0.0.1'}))
  caps.nslookup_port_eq=not refused(out_e)
  local _,out_s=x(shell({M.PROBE_NAME,'127.0.0.1:'..M.PROBE_PORT}))
  caps.nslookup_server_port=not refused(out_s)
  caps.nslookup_port=caps.nslookup_p and 'p' or caps.nslookup_port_eq and 'port_eq' or caps.nslookup_server_port and 'server_port' or 'none'
  return caps
end

-- flat JSON, sorted keys, no spaces: byte-identical to Python's json.dumps(sort_keys, separators=(',',':'))
function M.encode(caps)
  local keys={}
  for k in pairs(caps) do keys[#keys+1]=k end
  table.sort(keys)
  local parts={}
  for _,k in ipairs(keys) do
    local v=caps[k]
    local text
    if type(v)=='boolean' then text=tostring(v)
    elseif type(v)=='number' then text=string.format('%d',v)
    else text='"'..string.gsub(tostring(v),'[^%w%._ %-]','')..'"' end
    parts[#parts+1]='"'..k..'":'..text
  end
  return '{'..table.concat(parts,',')..'}'
end

local function decode(text)
  if type(text)~='string' or #text>4096 then return nil end
  local value={}
  for k,v in string.gmatch(text,'"([%w_]+)":([^,}]+)') do
    if v=='true' then value[k]=true
    elseif v=='false' then value[k]=false
    elseif string.match(v,'^%d+$') then value[k]=tonumber(v)
    else
      local s=string.match(v,'^"([^"]*)"$')
      if s==nil then return nil end
      value[k]=s
    end
  end
  return value
end

local function valid(value)
  if type(value)~='table' or value.schema~=M.SCHEMA then return false end
  for _,k in ipairs(BOOLS) do if type(value[k])~='boolean' then return false end end
  if value.timeout~='plain' and value.timeout~='dash_t' and value.timeout~='none' then return false end
  if value.nslookup_port~='p' and value.nslookup_port~='port_eq' and value.nslookup_port~='server_port' and value.nslookup_port~='none' then return false end
  return type(value.busybox)=='string'
end

function M.load(runtime)
  local f=io.open((runtime or M.RUNTIME)..'/'..M.FILE,'rb')
  if not f then return nil end
  local text=f:read(4097)
  f:close()
  local value=decode(text)
  return valid(value) and value or nil
end

function M.store(caps,runtime)
  runtime=runtime or M.RUNTIME
  local path=runtime..'/'..M.FILE
  local tmp=path..'.tmp'
  local f=io.open(tmp,'wb')
  if not f and string.match(runtime,'^/[%w_./%-]+$') then
    os.execute('mkdir -p '..shq(runtime)..' && chmod 700 '..shq(runtime))
    f=io.open(tmp,'wb')
  end
  if not f then return false end
  local ok=f:write(M.encode(caps)..'\n')
  f:close()
  if not ok or not os.rename(tmp,path) then os.remove(tmp);return false end
  return true
end

-- the cached map of this boot, else probe once and cache it (RAM only); a cache that cannot be written is still used in-process
function M.ensure(runtime,x,clock,force)
  runtime=runtime or M.RUNTIME
  if not force then
    local cached=M.load(runtime)
    if cached then memo[runtime]=cached;return cached end
  end
  local caps=M.probe(x or require('own_carry').exec,clock)
  M.store(caps,runtime)
  memo[runtime]=caps
  return caps
end

-- read-only, no command is run: the memo, else the cached file, else defaults() (known=false, never memoised)
function M.current(runtime)
  runtime=runtime or M.RUNTIME
  local cached=memo[runtime] or M.load(runtime)
  if not cached then return M.defaults() end
  memo[runtime]=cached
  return cached
end

-- the map for status / diagnostics: {known=false} before any probe, else every capability without the schema number
function M.summary(caps)
  if not caps.known then return {known=false} end
  local out={}
  for k,v in pairs(caps) do if k~='schema' then out[k]=v end end
  return out
end

function M.forget() memo={} end

-- 'timeout N ' / 'timeout -t N ' (shell prefix, trailing space) for the detected syntax, '' when the system has none. caps unknown ->
-- 'command -v timeout' decides, plain syntax (the behaviour before a12-29).
local probed_plain=nil
function M.timeout_prefix(seconds,runtime)
  local caps=M.current(runtime)
  local n=string.format('%d',math.floor(seconds))
  if caps.known then
    if caps.timeout=='plain' then return 'timeout '..n..' ' end
    if caps.timeout=='dash_t' then return 'timeout -t '..n..' ' end
    return ''
  end
  if probed_plain==nil then probed_plain=os.execute('command -v timeout >/dev/null 2>&1')==0 end
  return probed_plain and ('timeout '..n..' ') or ''
end

-- ASCII 'CAPABILITY name=value' lines (install kit)
function M.lines(caps)
  local keys={}
  for k in pairs(caps) do if k~='schema' and k~='known' then keys[#keys+1]=k end end
  table.sort(keys)
  local out={}
  for _,k in ipairs(keys) do
    local v=caps[k]
    out[#out+1]='CAPABILITY '..k..'='..((v==true and 'true') or (v==false and 'false') or ((v=='' and 'unknown') or tostring(v)))
  end
  return out
end

return M
