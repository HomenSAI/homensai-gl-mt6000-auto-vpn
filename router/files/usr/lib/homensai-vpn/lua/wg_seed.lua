-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-22 WG ENDPOINT SEED (T_lan; plug alpha12-20 P10). Python twin: wg_seed.py (the reference: same constants, names, statuses, log
-- lines and decision order; read its header for the rules). GL's wgclient proto resolves its endpoint NAME inside `wg setconf`; before
-- the WAN exists every try ends in musl's 5 s timeout. The seed answers that one resolution from a VERIFIED cached IPv4, for the boot
-- window only: ONE dnsmasq addn-hosts line in /tmp/hosts (RAM) from the tunnel start until the WAN is up (hotplug 15-homensai-wgseed ->
-- auto.lua wg-seed-wan -> seed_wan_up; seed_tick is the backstop). a12-27: seed_boot also acts with the WAN already up (the real boot), and the
-- seed is HELD after the WAN until the handshake of every seeded member or WG_SEED_HOLD s (it no longer goes first at the WAN ifup). Then: a peer still on the cached IP
-- with no handshake is re-created at runtime from its own live config (backend.wg_kick), a cached IP the real DNS answer excludes or no
-- handshake WG_HANDSHAKE_SECONDS after the WAN restarts the interface through netifd once (the stock path). The cache is our own file,
-- written only from a verified resolution (refresh), and it expires (WG_CACHE_MAX_AGE, WG_CACHE_MAX_USES). Stop: everything goes.
-- a12-26 B: SHIPS ENABLED (WG_SEED_ENABLED=true; shipped off a12-22..a12-25; plug alpha12-23/-24: wgclient1 ~64 s late in 17 % of the
-- boots, netifd 'Try again' at 58-66 s). With the flag off every entry point returns 'OFF' first - no read, no write, no log.
-- a12-36 (plug a1235 on -35, P4 43284/43288; VPN-FLT-046): the early seed of a12-34/-35 (seed_early, /etc/init.d/homensai-wgseed,
-- WG-SEED-EARLY / VPN-SET-103) is REMOVED - GL's watcher then fired before the first handshake and cycled the servers (late P4: 0/8 on
-- -30..-33 without it, 6/6 on -34/-35 with it, Fisher p = 0.0003). A boot after a finished Stop is the -33 one; KEPT-STOP stays.
-- Entry points take env (env.backend, env.run.clock, env.run.wall). M.log is set by pair.lua (early_log); tests replace it.
local canon=require('canon')
local M={}
M.WG_SEED_ENABLED=true
M.WG_CACHE_PATH='/etc/homensai-vpn/wg-endpoint.json'
M.WG_SEED_HOSTS='/tmp/hosts/homensai-wg-seed'
M.WG_SEED_TMP='/tmp/homensai-wg-seed.hosts.tmp'
M.WG_SEED_STATE='/tmp/homensai-wg-seed.json'
M.WG_SEED_CLAIMS='/tmp/homensai-wg-seed.claims'
M.WG_SEED_WINDOW=600
M.WG_CACHE_MAX_AGE=7*86400
M.WG_CACHE_MAX_USES=3
M.WG_CACHE_REWRITE=86400
M.WG_RESOLVE_SECONDS=2
M.WG_FILE_MAX=65536  -- a12-27: no file of ours (cache, state) is read beyond this many bytes
M.WG_SEED_HOLD=20  -- a12-27: the seed is held until the handshake, at most this long after the WAN
-- a12-30 (plug alpha12-28 P1 02:07, uptime 78.6 s): the handshake (our kick) came while netifd's wgclient1 proto was still in its own
-- name loop; the seed went with the handshake and netifd reported the interface up only at ~133 s. The seed now stays until netifd says
-- the member is UP, at most this long after the WAN (then the old rule: the handshake decides). Python: WG_SEED_UP_HOLD
M.WG_SEED_UP_HOLD=60
M.WG_HANDSHAKE_FRESH=180
-- a12-41 (plug a1239 P4/P8, WG-SEED-NO-REKICK): under Stop the seeded member that is down, has no handshake and sees the WAN up is restarted
-- through netifd ONCE per boot (backend.tunnel_restart, the seed kept), not later than this uptime. Python: WG_STOP_REKICK_LATEST
M.WG_STOP_REKICK_LATEST=120
M.GL_NUDGE_CLAIM='/tmp/homensai-gl-nudge.claim'  -- gl_nudge's RAM claim: its handler already ran, never kick after it
-- a12-43 (plug -41 P4 43497: the re-kick at 67.9 s cut the setup our early stock reload had started at 65 s; GL rotated all 4 profiles,
-- 207 s without internet): under Stop nothing here restarts the tunnel; WG-SEED-STOP-REKICK only logs once that the old condition
-- held. No KEPT-STOP seed from GL_QUIET_FROM s (= gl_nudge.QUIET_FROM) or while GL's tunnel-switch runs ('LATE' / 'SWITCHING'), and a
-- held seed goes at once when GL's rotation starts ('released (SWITCHING)'): the rotation's other profiles share the seeded name.
-- Python: GL_QUIET_FROM, _gl_switching
M.GL_QUIET_FROM=75
M.WG_REFRESH_AFTER=90
M.WG_REFRESH_EVERY=60
M.WG_REFRESH_TRIES=5
local NEEDS={'wg_profile','wg_peer','wg_kick','resolve','dns_reload','seed_contract','tunnel_restart','tunnel_up','tunnel_device','carry_pair','wan_up'}
local LEARN={'wg_profile','wg_peer','resolve','tunnel_up','tunnel_device','carry_pair'}
local okfs,nfs=pcall(require,'nixio.fs')
if not (okfs and type(nfs)=='table') then nfs=nil end

function M.log(env,text)
  -- a12-41 (Nano round 10 twins): journaled like Python's _log (pair_auto.carry_log: event 'carry', gated)
  pcall(function() local tj=require('takeover_journal');tj.event('carry',{t=text}) end)
  pcall(function() require('durable').log(text) end)
end
local function log(env,text) pcall(M.log,env,text) end
-- the cache on flash: durable.write (temp + fsync + rename + directory fsync); tests replace it
function M.durable_write(path,text) return require('durable').write(path,text) end

local function enabled() return M.WG_SEED_ENABLED==true end
local function now_of(env) return canon.number(env.run.clock()) or 0 end
local function wall_of(env) return canon.number(env.run.wall()) or 0 end
local function num(v) return canon.number(v) end
local function int(v) if type(v)=='number' and v%1==0 then return v end;return nil end
local function str(v) return type(v)=='string' end
local function has(B,names) for _,n in ipairs(names) do if type(B[n])~='function' then return false end end;return true end
local function sorted_keys(t) local o={};for k in pairs(t) do if type(k)=='string' then o[#o+1]=k end end;table.sort(o);return o end
local function exists(path) return os.rename(path,path)==true end  -- a file or a directory
local function call(fn,...) local ok,a=pcall(fn,...);if ok then return a end;return nil end

---------------------------------------------------------------------------------------------------------------------------
-- pure parsers (Python: wg_seed.ipv4 / valid_host / valid_pub / valid_dev / endpoint / parse_peer / parse_nslookup / conf_ok / contract_ok)
---------------------------------------------------------------------------------------------------------------------------
function M.ipv4(text)
  if type(text)~='string' then return nil end
  local a,b,c,d=string.match(text,'^(%d+)%.(%d+)%.(%d+)%.(%d+)$')
  if not a then return nil end
  local out={}
  for i,part in ipairs({a,b,c,d}) do
    if #part>3 or (#part>1 and string.sub(part,1,1)=='0') then return nil end
    out[i]=tonumber(part)
    if out[i]>255 then return nil end
  end
  if out[1]==0 or out[1]==127 or out[1]>=224 or (out[1]==169 and out[2]==254) then return nil end
  return table.concat({out[1],out[2],out[3],out[4]},'.')
end
function M.valid_host(host)
  if type(host)~='string' or #host<1 or #host>253 or string.find(host,'^[0-9.]+$') then return false end
  local labels=0
  for label in string.gmatch(host..'.','([^.]*)%.') do
    if #label<1 or #label>63 or not string.find(label,'^[a-z0-9]$') and not string.find(label,'^[a-z0-9][a-z0-9-]*[a-z0-9]$') then return false end
    labels=labels+1
  end
  return labels>=2
end
function M.valid_pub(pub)
  return type(pub)=='string' and #pub==44 and string.find(pub,'^[A-Za-z0-9+/]+=$')~=nil
    and string.find('AEIMQUYcgkosw048',string.sub(pub,43,43),1,true)~=nil
end
function M.valid_dev(dev) return type(dev)=='string' and #dev>=1 and #dev<=15 and string.find(dev,'^[A-Za-z0-9_.-]+$')~=nil end
function M.endpoint(text)
  if type(text)~='string' then return nil end
  text=string.match(text,'^%s*(.-)%s*$')
  local host,port=string.match(text,'^([A-Za-z0-9][A-Za-z0-9.-]*):([0-9]+)$')
  if not host or #host>253 or #port>5 then return nil end
  host=string.lower(host);port=tonumber(port)
  if not M.valid_host(host) or port<1 or port>65535 then return nil end
  return host,port
end
local function rows(text)
  local out={}
  if type(text)~='string' then return out end
  for line in string.gmatch(text,'[^\n]+') do
    line=string.match(line,'^%s*(.-)%s*$')
    if line~='' then
      local cells={};for cell in string.gmatch(line..'\t','([^\t]*)\t') do cells[#cells+1]=cell end
      out[#out+1]=cells
    end
  end
  return out
end
function M.parse_peer(endpoints,handshakes)
  local first,second=rows(endpoints),rows(handshakes)
  if #first~=1 or #second~=1 or #first[1]~=2 or #second[1]~=2 then return nil end
  local pub,where=first[1][1],first[1][2]
  local shake=second[1][2]
  if not M.valid_pub(pub) or second[1][1]~=pub or not (shake=='0' or string.find(shake,'^[1-9][0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?$')) then return nil end
  local host,port=string.match(where,'^([0-9.]+):([0-9]+)$')
  local ip=host and #host>=7 and #host<=15 and M.ipv4(host) or nil
  if ip==nil or #port>5 or tonumber(port)<1 or tonumber(port)>65535 then return nil end
  return {pub=pub,ip=ip,port=tonumber(port),handshake=tonumber(shake)}
end
function M.parse_nslookup(text)
  if type(text)~='string' then return nil end
  if string.find(text,"can't find [^\n]*NXDOMAIN") then return {} end
  local out,seen,named={},{},false
  for line in string.gmatch(text,'[^\n]+') do
    line=string.match(line,'^%s*(.-)%s*$')
    if string.sub(line,1,5)=='Name:' then named=true
    elseif named and string.sub(line,1,7)=='Address' then
      local value=string.match(line,'^[^:]*:%s*(.*)$') or ''
      local ip=M.ipv4(string.match(value,'^(%S*)') or '')
      if ip and not seen[ip] then seen[ip]=true;out[#out+1]=ip end
    end
  end
  if #out>0 or named then return out end
  return nil
end
function M.conf_ok(conf,pub)
  if type(conf)~='string' or not M.valid_pub(pub) or #conf>8192 then return false end
  local lines={};for line in string.gmatch(conf..'\n','([^\n]*)\n') do lines[#lines+1]=string.match(line,'^%s*(.-)%s*$') end
  local iface,peer,ifaces,peers=nil,nil,0,0
  for i,line in ipairs(lines) do
    if line=='[Interface]' then ifaces=ifaces+1;iface=i end
    if line=='[Peer]' then peers=peers+1;peer=i end
  end
  if ifaces~=1 or peers~=1 or iface>peer then return false end
  local key,public,endpoint=false,false,false
  for i,line in ipairs(lines) do
    if i<peer and string.find(line,'^PrivateKey = [A-Za-z0-9+/]+=$') and #line==57 then key=true end
    if i>peer and line=='PublicKey = '..pub then public=true end
    if i>peer and string.sub(line,1,11)=='Endpoint = ' then endpoint=true end
  end
  return key and public and endpoint
end
function M.contract_ok(resolv,configs)
  if type(resolv)~='string' or type(configs)~='table' then return false end
  local first=nil
  for line in string.gmatch(resolv,'[^\n]+') do
    local word,value=string.match(line,'^%s*(%S+)%s+(%S+)')
    if word=='nameserver' and first==nil then first=value end
  end
  if first~='127.0.0.1' then return false end
  for _,text in ipairs(configs) do
    if type(text)=='string' then
      for line in string.gmatch(text,'[^\n]+') do if string.match(line,'^%s*(.-)%s*$')=='addn-hosts=/tmp/hosts' then return true end end
    end
  end
  return false
end

---------------------------------------------------------------------------------------------------------------------------
-- files (all ours: RAM except the cache)
---------------------------------------------------------------------------------------------------------------------------
local function wireguard(m)
  return type(m)=='table' and str(m.id) and str(m.interface) and string.sub(m.interface,1,8)=='wgclient'
end
local function members_of(env)
  local ok,pair=pcall(env.backend.carry_pair)
  local out={}
  if not ok or type(pair)~='table' then return out end
  for _,m in ipairs(pair) do if type(m)=='table' and str(m.id) then out[m.id]=m end end
  return out
end
local function dev_of(env,m)
  local dev=call(env.backend.tunnel_device,m)
  if M.valid_dev(dev) then return dev end
  return m.interface
end
local function profile(env,m)
  local prof=call(env.backend.wg_profile,m)
  if type(prof)~='table' or not str(prof.host) then return nil end
  local host,port,pub=string.lower(prof.host),prof.port,prof.pub
  if not M.valid_host(host) or int(port)==nil or port<1 or port>65535 or not M.valid_pub(pub) then return nil end
  return {host=host,port=port,pub=pub}
end
local function peer_of(env,dev)
  if not M.valid_dev(dev) then return nil end
  local p=call(env.backend.wg_peer,dev)
  if type(p)~='table' then return nil end
  local ip=M.ipv4(p.ip)
  if ip==nil or int(p.port)==nil or int(p.handshake)==nil or p.handshake<0 or not M.valid_pub(p.pub) then return nil end
  return {pub=p.pub,ip=ip,port=p.port,handshake=p.handshake}
end
local function resolve(env,host)
  local answer=call(env.backend.resolve,host,M.WG_RESOLVE_SECONDS)
  if type(answer)~='table' then return nil end
  local out={}
  for _,a in ipairs(answer) do local ip=M.ipv4(a);if ip then out[#out+1]=ip end end
  return out
end
local function read_json(path)
  local f=io.open(path,'rb')
  if not f then return nil end
  local text=f:read(M.WG_FILE_MAX+1);f:close()
  if text~=nil and #text>M.WG_FILE_MAX then return nil end  -- a12-27: bounded read; an oversized file is no cache
  local ok,value=pcall(canon.decode,text or '')
  if ok then return value end
  return nil
end
local function load()
  local data=read_json(M.WG_CACHE_PATH)
  local entries=type(data)=='table' and data.v==1 and data.entries or nil
  local out={}
  if not canon.is_object(entries) then return out end
  for k,v in pairs(entries) do if str(k) and canon.is_object(v) then out[k]=v end end
  return out
end
M.load=load
local function save(entries)
  if next(entries)==nil then
    os.remove(M.WG_CACHE_PATH)
    return not exists(M.WG_CACHE_PATH)
  end
  local obj=canon.object({})
  for k,v in pairs(entries) do obj[k]=v end
  return pcall(M.durable_write,M.WG_CACHE_PATH,canon.encode(canon.object({v=1,entries=obj})))
end
local function state()
  local s=read_json(M.WG_SEED_STATE)
  if canon.is_object(s) then return s end
  return canon.object({})
end
-- a12-41 (Nano round 9, P3 wgseed-fixed-tmp): a per-process temporary name (hotplug writer and monitor). Python: _state_store
local okpid,nixio=pcall(require,'nixio')
local function tmp_suffix()
  if okpid and type(nixio)=='table' and nixio.getpid then local ok,pid=pcall(nixio.getpid);if ok and pid then return tostring(pid) end end
  return (string.gsub(tostring({}),'[^%w]',''))
end
local TMP_SUFFIX=tmp_suffix()
local function state_store(s)
  local tmp=M.WG_SEED_STATE..'.tmp.'..TMP_SUFFIX
  local ok=pcall(function()
    local f=assert(io.open(tmp,'wb'));assert(f:write(canon.encode(s)));f:close()
    assert(os.rename(tmp,M.WG_SEED_STATE))
  end)
  if not ok then os.remove(tmp) end
  return ok
end
-- one shell argument (CWE-78 defence in depth, as sys.lua): a quote, NUL or newline is refused, never passed on
local function shq(arg)
  if type(arg)~='string' or string.find(arg,"[%z\n']") then error('wg_seed: unsafe command argument',0) end
  return "'"..arg.."'"
end
local function mkdir(path)
  if nfs and nfs.mkdir then return nfs.mkdir(path)~=nil end
  local ok,q=pcall(shq,path);if not ok then return false end
  return os.execute('mkdir '..q..' 2>/dev/null')==0
end
-- one mkdir claim per boot (RAM); true only for the first caller. Python: _claim
local function claim(name)
  if not exists(M.WG_SEED_CLAIMS) then mkdir(M.WG_SEED_CLAIMS) end
  if not string.find(name,'^[A-Za-z0-9_.-]+$') then return false end
  return mkdir(M.WG_SEED_CLAIMS..'/'..name)
end
local function claims_list()
  local out={}
  if nfs and nfs.dir then
    local ok,iter=pcall(nfs.dir,M.WG_SEED_CLAIMS)
    if ok and iter then for n in iter do if n~='.' and n~='..' then out[#out+1]=n end end end
    return out
  end
  local qok,q=pcall(shq,M.WG_SEED_CLAIMS);if not qok then return out end
  local h=io.popen('ls -1A '..q..' 2>/dev/null')
  if h then for n in h:lines() do if n~='' then out[#out+1]=n end end;h:close() end
  return out
end
local function reload(env) pcall(env.backend.dns_reload) end
-- no seed left (dnsmasq re-reads only when one was removed). Python: _seed_clear
local function seed_clear(env)
  if not exists(M.WG_SEED_HOSTS) then return true end
  os.remove(M.WG_SEED_HOSTS)
  if exists(M.WG_SEED_HOSTS) then return false end
  reload(env);return true
end
-- the cached IP when the entry matches this profile and has not expired, else nil. Python: _valid
local function valid(entry,prof,interface,wall)
  if not canon.is_object(entry) or type(prof)~='table' then return nil end
  local ip,at,uses=M.ipv4(entry.ip),num(entry.verified_at),int(entry.uses)
  if ip==nil or ip~=entry.ip or at==nil or uses==nil or uses<0 or uses>=M.WG_CACHE_MAX_USES then return nil end
  if entry.host~=prof.host or entry.port~=prof.port or entry.pub~=prof.pub or entry.interface~=interface then return nil end
  if wall-at>=0 and wall-at<=M.WG_CACHE_MAX_AGE then return ip end
  return nil
end
local function forget(key,ip)
  local entries=load()
  if canon.is_object(entries[key]) and entries[key].ip==ip then entries[key]=nil;save(entries) end
end
local function safe(key) return string.sub(string.gsub(key,'[^A-Za-z0-9_.-]','_'),1,64) end
local function fmt1(x) return string.format('%.1f',x) end
-- the stock path, once per member and boot: the seed cleared again, then netifd restarts the interface. Python: _restart_once
local function restart_once(env,key,m,why)
  if not claim('restart-'..safe(key)) then return false end
  seed_clear(env)
  local ok=call(env.backend.tunnel_restart,m)==true
  log(env,'WG-SEED-RESTART: '..key..' '..why..'; netifd restart (stock resolution) '..(ok and 'done' or 'FAILED')..' at '..fmt1(now_of(env))..' s')
  return ok
end

-- a12-43: GL's tunnel-switch.sh runs or holds a lock (gl_nudge.switching; any doubt: true). Python: _gl_switching
local function gl_switching()
  local sok,sw=pcall(function() return require('gl_nudge').switching() end)
  return not sok or sw~=false
end
M.gl_switching=gl_switching
-- a12-41 restarted the seeded member through netifd once per boot under Stop. a12-43: NO restart any more (the early stock reload is the
-- one boot action, GL finishes its own start); when the old condition holds (netifd down, the WAN up, no handshake, inside the hold
-- after the WAN) ONE line per boot and member. -> 'LOGGED' | skip reason 'UP','NOWAN','LATE','SHAKEN','CLAIMED','ERROR'. Never raises.
-- Python: _stop_rekick
local function stop_rekick(env,key,m)
  local ok,res=pcall(function()
    local B=env.backend
    local t=now_of(env);local since=num(state().wan_up_at)
    if t>M.WG_SEED_WINDOW or (since==nil and t>M.WG_STOP_REKICK_LATEST) or (since~=nil and t>since+M.WG_SEED_UP_HOLD) then return 'LATE' end
    if call(B.tunnel_up,m)==true then return 'UP' end
    if call(B.wan_up)~=true then return 'NOWAN' end
    local peer=peer_of(env,dev_of(env,m))
    if peer~=nil and peer.handshake>0 then return 'SHAKEN' end
    if not claim('rekick-'..safe(key)) then return 'CLAIMED' end
    log(env,'WG-SEED-STOP-REKICK: '..key..' not up and no handshake with the seed in place at '..fmt1(now_of(env))..' s; no netifd restart '
      ..'(the early stock reload is the one boot action, GL finishes its own start)')
    return 'LOGGED'
  end)
  return ok and res or 'ERROR'
end

---------------------------------------------------------------------------------------------------------------------------
-- entry points
---------------------------------------------------------------------------------------------------------------------------
-- own_boot_start, before tunnel_start: seed the pair's WireGuard members that are not up. Short status, never raises. Python: seed_boot
-- a12-31: stop=true (own_boot_start under Stop): the state says 'stop' (released like the normal seed, never kicked or restarted)
-- a12-33: why valid() gave no IP (the WG-SEED-KEPT-STOP-SKIP reasons): missing, uses, expired, profile, invalid. Python: _why
local function why(entry,prof,interface,wall)
  if type(prof)~='table' then return 'profile' end
  if not canon.is_object(entry) then return 'missing' end
  local uses=int(entry.uses)
  if uses~=nil and uses>=M.WG_CACHE_MAX_USES then return 'uses' end
  local ip=M.ipv4(entry.ip)
  if ip==nil or ip~=entry.ip or num(entry.verified_at)==nil or uses==nil or uses<0 then return 'invalid' end
  if entry.host~=prof.host or entry.port~=prof.port or entry.pub~=prof.pub or entry.interface~=interface then return 'profile' end
  return 'expired'
end
local seed_boot_inner
-- a12-33: under Stop every outcome but SEEDED (and OFF: switched off, silent) leaves ONE log line
-- WG-SEED-KEPT-STOP-SKIP: <status> [(<member> <reason>, ...)] (missing, uses, expired, profile, invalid, UP; a12-35 ALREADY: '<member>
-- seeded <N> s held|released|gone'). Python: seed_boot
function M.seed_boot(env,members,stop)
  local skipped={}
  local status=seed_boot_inner(env,members,stop,skipped)
  if stop==true and status~='SEEDED' and status~='OFF' then
    pcall(function()
      local parts={};for i,row in ipairs(skipped) do parts[i]=row[1]..' '..row[2] end
      log(env,'WG-SEED-KEPT-STOP-SKIP: '..status..(#parts>0 and (' ('..table.concat(parts,', ')..')') or '')..' at '
        ..string.format('%d',math.floor(now_of(env)))..' s')
    end)
  end
  return status
end
seed_boot_inner=function(env,members,stop,skipped)
  local ok,status=pcall(function()
    if not enabled() then return 'OFF' end
    local B=env.backend
    if not has(B,NEEDS) then return 'NONE' end
    local now=now_of(env)
    if now>M.WG_SEED_WINDOW then return 'WINDOW' end
    local old=state()
    -- a12-27: a 'seeded' state is only real while its line exists (a kill between the state and the hosts write left a state alone)
    if canon.is_object(old.seeded) and next(old.seeded)~=nil and (exists(M.WG_SEED_HOSTS) or old.done==true or num(old.wan_up_at)~=nil) then
      -- a12-35 (plug a1233 43201: the seed line of 51 s was lost from the log ring, the bare ALREADY at 73 s read as a use count
      -- problem): name this boot's seed - member, second, held (line there) / released (done) / gone (line missing, not released)
      local gone=old.done==true and 'released' or (exists(M.WG_SEED_HOSTS) and 'held' or 'gone')
      local at=num(old.seeded_at)
      for _,key in ipairs(sorted_keys(old.seeded)) do
        if type(key)=='string' then skipped[#skipped+1]={key:sub(1,64),'seeded '..(at~=nil and string.format('%d s',math.floor(at)) or '?')..' '..gone} end
      end
      return 'ALREADY'
    end
    if stop and now>=M.GL_QUIET_FROM then return 'LATE' end  -- a12-43: GL's own start window - its rotation sees only the stock DNS
    if stop and gl_switching() then return 'SWITCHING' end
    -- a12-27: the WAN being up is no reason to refuse; the seed is HELD until the handshake (seed_tick / seed_wan_up)
    local wan=B.wan_up()==true
    if B.seed_contract()~=true then return 'CONTRACT' end
    local entries,wall,seeded,hosts=load(),wall_of(env),{},{}
    for _,m in ipairs(type(members)=='table' and members or {}) do
      if wireguard(m) and B.tunnel_up(m)==true then skipped[#skipped+1]={m.id,'UP'}
      elseif wireguard(m) then
        local key=m.id
        local prof=profile(env,m)
        local ip=prof and valid(entries[key],prof,m.interface,wall) or nil
        if ip==nil then skipped[#skipped+1]={key,why(entries[key],prof,m.interface,wall)} end
        if ip~=nil then
          if hosts[prof.host]~=nil and hosts[prof.host]~=ip then return 'AMBIGUOUS' end
          hosts[prof.host]=ip
          seeded[key]=canon.object({host=prof.host,port=prof.port,pub=prof.pub,ip=ip,interface=m.interface})
        end
      end
    end
    if next(seeded)==nil then return 'WG-SEED-NO-CACHE' end
    for key in pairs(seeded) do  -- the use is counted before it is used
      local row=canon.object({});for k,v in pairs(entries[key]) do row[k]=v end
      row.uses=entries[key].uses+1;entries[key]=row
    end
    if not save(entries) then return 'WG-SEED-CACHE-WRITE' end
    local fresh=canon.object({seeded=canon.object(seeded),seeded_at=canon.float(now)})
    if stop==true then fresh.stop=true end
    if wan then fresh.wan_up_at=canon.float(now) end  -- the hold starts now; the hotplug of this WAN ifup is long past
    if not state_store(fresh) then return 'WG-SEED-STATE-WRITE' end
    if wan then claim('wan') end
    local wrote=pcall(function()
      local lines={};for _,host in ipairs(sorted_keys(hosts)) do lines[#lines+1]=hosts[host]..' '..host..'\n' end
      local f=assert(io.open(M.WG_SEED_TMP,'wb'));assert(f:write(table.concat(lines)));f:close()
      assert(os.rename(M.WG_SEED_TMP,M.WG_SEED_HOSTS))
    end)
    if not wrote then
      os.remove(M.WG_SEED_TMP);seed_clear(env);state_store(canon.object({}))
      return 'WG-SEED-HOSTS-WRITE'
    end
    reload(env)
    for _,key in ipairs(sorted_keys(seeded)) do
      log(env,(stop==true and 'WG-SEED-KEPT-STOP' or 'WG-SEED-SEEDED')..': '..key..' '..seeded[key].host..' -> '..seeded[key].ip..' (use '..string.format('%d',entries[key].uses)..') at '
        ..string.format('%d',math.floor(now))..' s')
    end
    if stop==true then  -- a12-41: at once when the WAN is up
      local have=members_of(env)
      for _,key in ipairs(sorted_keys(seeded)) do if have[key]~=nil then stop_rekick(env,key,have[key]) end end
    end
    return 'SEEDED'
  end)
  if ok then return status end
  return 'ERROR'
end
-- one seeded member while the seed is HELD (a12-27). 'HANDSHAKE' / 'STOCK' resolved, 'WAIT', at the deadline (final) 'NOSHAKE' or 'NONE'.
-- The seed is NOT cleared here; the peer is kicked once. Python: _member_pass
local function shaken(env,m,grace)
  if grace then return 'HANDSHAKE' end
  local ok,up=pcall(env.backend.tunnel_up,m)
  if ok and up==true then return 'HANDSHAKE' end
  return 'WAIT'
end
-- a12-31: under Stop the held seed goes when netifd reports the member up or WG_SEED_UP_HOLD s after the WAN; nothing is kicked or
-- restarted. Python: _stop_pass
-- a12-33 (plug P4 a1231: the cache stood at uses=3 from 10:22 on although Auto ran): the peer on the SEEDED address with the seeded key and
-- port has a handshake, so that address serves this key; the use count of the matching entry goes back to 0 (refresh cannot: in a seeded
-- boot the peer stays on the cached address while the provider's DNS pool answers others). The age limit is unchanged. true only when a
-- count above 0 was written back to 0. Never raises. Python: _proved
local function proved(env,key,m,seed)
  local ok,res=pcall(function()
    local peer=peer_of(env,dev_of(env,m))
    if peer==nil or peer.pub~=seed.pub or peer.port~=seed.port or peer.ip~=seed.ip or not (peer.handshake>0) then return false end
    local entries=load();local entry=entries[key]
    if not canon.is_object(entry) then return false end
    for _,k in ipairs({'ip','host','port','pub','interface'}) do if entry[k]~=seed[k] then return false end end
    if int(entry.uses)==0 then return false end
    local row=canon.object({});for k,v in pairs(entry) do row[k]=v end
    row.uses=0;entries[key]=row
    return save(entries)==true
  end)
  return ok and res==true
end
-- a12-43: at once when GL's tunnel-switch runs ('SWITCHING'). Python: _stop_pass
local function stop_pass(env,m,grace)
  local ok,up=pcall(env.backend.tunnel_up,m)
  if ok and up==true then return 'UP' end
  if grace then return 'RELEASED' end
  if gl_switching() then return 'SWITCHING' end
  return 'WAIT'
end
local function member_pass(env,key,m,seed,final,grace)
  local B=env.backend
  local dev=dev_of(env,m)
  local peer=peer_of(env,dev)
  if peer==nil then return final and 'NONE' or 'WAIT' end
  if peer.pub~=seed.pub or peer.port~=seed.port or peer.ip~=seed.ip then return 'STOCK' end
  if peer.handshake>0 then return shaken(env,m,grace) end
  if claim('kick-'..safe(key)) then
    if call(B.wg_kick,dev,seed.pub)~=true then log(env,'WG-SEED-KICK-FAILED: '..key..' handshake kick failed on '..tostring(dev)) end
    peer=peer_of(env,dev)
    if peer~=nil and peer.ip==seed.ip and peer.handshake>0 then return shaken(env,m,grace) end
  end
  return final and 'NOSHAKE' or 'WAIT'
end
local function sleeper(env)
  local B=env.backend
  return type(B.sleep)=='function' and B.sleep or (type(env.carry_nap)=='function' and env.carry_nap) or function(x) require('sys').sleep(x) end
end
-- the HELD seed's one decision step (a12-27): the seed stays until every seeded member has its handshake (or left the seeded address) or
-- the deadline (final): then the seed goes, a cached IP the real DNS answer excludes is forgotten and the interface restarts ONCE through
-- netifd. Returns the joined statuses ('WAIT' while undecided). Python: _decide
local function decide(env,seeded,final,sleep)
  local members,results=members_of(env),{}
  local st0=state();local stopped=st0.stop==true
  local since=num(st0.wan_up_at)
  local grace=since==nil or now_of(env)>=since+M.WG_SEED_UP_HOLD or now_of(env)>M.WG_SEED_WINDOW  -- a12-30
  for _,key in ipairs(sorted_keys(seeded)) do
    if members[key]~=nil and canon.is_object(seeded[key]) then
      if stopped and not grace then stop_rekick(env,key,members[key]) end  -- a12-41
      results[#results+1]={key,stopped and stop_pass(env,members[key],grace) or member_pass(env,key,members[key],seeded[key],final,grace)}
    end
  end
  local noshake=false
  for _,r in ipairs(results) do
    if r[2]=='WAIT' then return 'WAIT' end
    if r[2]=='NOSHAKE' then noshake=true end
  end
  if not seed_clear(env) then log(env,'WG-SEED-CLEAR-FAILED: seed removal FAILED at '..fmt1(now_of(env))..' s') end
  if stopped then
    local o2={}
    for _,r in ipairs(results) do
      -- a12-33: UP with the handshake on the seeded address resets the use count; RELEASED (no proof) never does
      local reset=r[2]=='UP' and proved(env,r[1],members[r[1]],seeded[r[1]])
      log(env,'WG-SEED-KEPT-STOP: '..r[1]..' released ('..r[2]..') at '..fmt1(now_of(env))..' s'..(reset and ', uses reset' or ''));o2[#o2+1]=r[2]
    end
    local s3=state();s3.done=true;state_store(s3)
    if #o2==0 then return 'NONE' end
    return table.concat(o2,',')
  end
  if noshake then sleep(0.1) end  -- dnsmasq handles the SIGHUP before our own question
  local out={}
  for _,r in ipairs(results) do
    local key,st=r[1],r[2]
    if st=='NOSHAKE' then
      local seed=seeded[key];local answer=resolve(env,seed.host)
      local wrong=false
      if answer and #answer>0 then
        wrong=true;for _,ip in ipairs(answer) do if ip==seed.ip then wrong=false end end
      end
      if wrong then
        forget(key,seed.ip)
        local shown={};for i=1,math.min(4,#answer) do shown[i]=answer[i] end
        restart_once(env,key,members_of(env)[key],'cached '..seed.ip..' not in the DNS answer '..table.concat(shown,','))
        st='WRONG'
      else
        restart_once(env,key,members_of(env)[key],'no handshake '..string.format('%d',M.WG_SEED_HOLD)..' s after the seed was held')
        st='WG-SEED-NO-HANDSHAKE'
      end
    end
    local reset=st=='HANDSHAKE' and members[key]~=nil and proved(env,key,members[key],seeded[key])  -- a12-33
    log(env,'WG-SEED-RESULT: '..key..' '..st..' at '..fmt1(now_of(env))..' s'..(reset and ', uses reset' or ''))
    out[#out+1]=st
  end
  local s2=state();s2.done=true;state_store(s2)
  if #out==0 then return 'NONE' end
  return table.concat(out,',')
end
-- a WAN interface is up (hotplug, own process: wait=true; seed_tick: wait=false). Once per boot. The seed is NOT removed here (a12-27).
-- Never raises. Python: seed_wan_up
function M.seed_wan_up(env,wait)
  local ok,status=pcall(function()
    if not enabled() then return 'OFF' end
    local s=state();local seeded=s.seeded
    if not canon.is_object(seeded) or next(seeded)==nil then return 'NONE' end
    if s.done==true then return 'DONE' end
    if not claim('wan') then return 'CLAIMED' end
    local since=now_of(env)
    s.wan_up_at=canon.float(since);state_store(s)
    local sleep=sleeper(env)
    local st=decide(env,seeded,false,sleep)
    if wait~=true or st~='WAIT' then return st end
    while now_of(env)<since+M.WG_SEED_HOLD do
      sleep(0.2)
      st=decide(env,seeded,false,sleep)
      if st~='WAIT' then return st end
    end
    -- a12-34: under Stop (the kept boot seed, KEPT-STOP) the hotplug's own process waits for netifd's UP or the
    -- bounded hold (WG_SEED_UP_HOLD s after the WAN) in 1 s steps: the release never depends on the supervisor's tick alone
    while state().stop==true and now_of(env)<since+M.WG_SEED_UP_HOLD+1 do
      sleep(1.0)
      st=decide(env,seeded,false,sleep)
      if st~='WAIT' then return st end
    end
    return decide(env,seeded,true,sleep)
  end)
  if ok then return status end
  return 'ERROR'
end
-- the supervisor's backstop (pair.wg_side), non-blocking: a missed WAN-up hotplug, the handshake, the hold deadline, the window end.
-- Python: seed_tick
function M.seed_tick(env)
  local ok,status=pcall(function()
    if not enabled() then return 'OFF' end
    local s=state();local seeded=s.seeded;local now=now_of(env)
    if not canon.is_object(seeded) or next(seeded)==nil then
      if now>M.WG_SEED_WINDOW and exists(M.WG_SEED_HOSTS) then seed_clear(env) end
      return 'NONE'
    end
    if s.done==true then return 'DONE' end
    local since=num(s.wan_up_at)
    if since==nil then
      local up=call(env.backend.wan_up)==true
      if up then
        local st=M.seed_wan_up(env,false)
        if st=='CLAIMED' then
          -- the hotplug's process holds the claim; the deadline below then also counts from now (it may have died)
          local s2=state()
          if num(s2.wan_up_at)==nil then s2.wan_up_at=canon.float(now);state_store(s2) end
        end
        return st
      end
      if now>M.WG_SEED_WINDOW then
        seed_clear(env);s.done=true;state_store(s)
        return 'WINDOW'
      end
      return 'WAIT'
    end
    local final=now>=since+M.WG_SEED_HOLD+1 or now>M.WG_SEED_WINDOW  -- the hotplug's process normally decides first
    return decide(env,seeded,final,sleeper(env))
  end)
  if ok then return status end
  return 'ERROR'
end
-- the cache from a verified resolution only (allowed: the Auto gate, asked only before acting). Never raises. Python: refresh
function M.refresh(env,allowed)
  local ok,status=pcall(function()
    if not enabled() then return 'OFF' end
    local B=env.backend
    if not has(B,LEARN) then return 'NONE' end
    local now=now_of(env)
    if now<M.WG_REFRESH_AFTER then return 'EARLY' end
    if exists(M.WG_SEED_HOSTS) then return 'SEED' end  -- an answer could be our own seed
    local s=state()
    local period=math.floor(now/M.WG_CACHE_REWRITE)
    if s.refresh_period~=period then s.refresh_period=period;s.refresh_tries=0;s.refreshed=false;s.refresh_at=nil end
    if s.refreshed==true then return 'DONE' end
    local tries=int(s.refresh_tries) or 0
    local last=num(s.refresh_at)
    if tries>=M.WG_REFRESH_TRIES or (last~=nil and now-last>=0 and now-last<M.WG_REFRESH_EVERY) then return 'SKIP' end
    if allowed~=nil and allowed()~=true then return 'GATE' end
    s.refresh_tries=tries+1;s.refresh_at=canon.float(now);state_store(s)
    local entries,wall,written,result,members=load(),wall_of(env),{},'NONE',members_of(env)
    for _,key in ipairs(sorted_keys(members)) do
      local m=members[key]
      if wireguard(m) and call(B.tunnel_up,m)==true then
        local prof=profile(env,m)
        local peer=prof and peer_of(env,dev_of(env,m)) or nil
        if peer~=nil and peer.pub==prof.pub and peer.port==prof.port and peer.handshake>0 and math.abs(wall-peer.handshake)<=M.WG_HANDSHAKE_FRESH then
          local answer=resolve(env,prof.host)
          local found=false
          for _,ip in ipairs(answer or {}) do if ip==peer.ip then found=true end end
          if found then
            local row=canon.object({interface=m.interface,host=prof.host,port=prof.port,pub=prof.pub,ip=peer.ip,uses=0})
            local old=entries[key];local at=canon.is_object(old) and num(old.verified_at) or nil
            local same=canon.is_object(old)
            if same then for k,v in pairs(row) do if old[k]~=v then same=false end end end
            if same and at~=nil and wall-at>=0 and wall-at<M.WG_CACHE_REWRITE then result='FRESH'
            else row.verified_at=math.floor(wall);entries[key]=row;written[#written+1]=key end
          end
        end
      end
    end
    if #written>0 then
      if not save(entries) then return 'WG-SEED-CACHE-WRITE' end
      for _,key in ipairs(written) do
        log(env,'WG-SEED-CACHE: '..key..' '..entries[key].host..' -> '..entries[key].ip..' verified (DNS answer + handshake) at '
          ..string.format('%d',math.floor(now))..' s')
      end
      result='REFRESHED'
    end
    if result~='NONE' then local s2=state();s2.refreshed=true;state_store(s2) end
    return result
  end)
  if ok then return status end
  return 'ERROR'
end
-- anything of ours exists (seed, state, cache, claims). Read-only. Python: present
function M.present(owner)  -- owner=true: not the cache (Stop keeps it, a12-31)
  return exists(M.WG_SEED_HOSTS) or exists(M.WG_SEED_STATE) or (owner~=true and exists(M.WG_CACHE_PATH)) or exists(M.WG_SEED_CLAIMS)
end
-- Stop / Auto off: a seeded peer still on the cached IP without a handshake goes back to the stock path (netifd restart once), then the
-- seed, the state, the claims and the cache go. Never raises. Python: stop
-- a12-31 owner=true (the owner's Stop / Auto not wanted): the verified cache STAYS and a seed still held inside the boot window STAYS
-- until its normal release ('HELD', state 'stop': no kick, no restart); any later Stop removes it as before.
function M.stop(env,owner)
  local ok,status=pcall(function()
    if not enabled() then return 'OFF' end
    local st=state()
    if owner==true then
      if canon.is_object(st.seeded) and next(st.seeded)~=nil and st.done~=true and now_of(env)<=M.WG_SEED_WINDOW and exists(M.WG_SEED_HOSTS) then
        if st.stop~=true then
          st.stop=true;state_store(st)
          log(env,'WG-SEED-KEPT-STOP: Stop in the boot window, seed held until netifd up at '..fmt1(now_of(env))..' s')
        end
        return 'HELD'
      end
    end
    local good=seed_clear(env)
    local seeded=st.seeded
    if canon.is_object(seeded) and next(seeded)~=nil and not (owner==true and st.stop==true) then
      local members=members_of(env)
      for _,key in ipairs(sorted_keys(seeded)) do
        local seed,m=seeded[key],members[key]
        if m~=nil and canon.is_object(seed) then
          local peer=peer_of(env,dev_of(env,m))
          if peer~=nil and peer.ip==seed.ip and peer.pub==seed.pub and peer.handshake==0 then
            restart_once(env,key,m,'Stop with the seeded endpoint and no handshake')
          end
        end
      end
    end
    local paths={M.WG_SEED_STATE,M.WG_SEED_STATE..'.tmp',M.WG_SEED_STATE..'.tmp.'..TMP_SUFFIX,M.WG_SEED_TMP}
    if owner~=true then paths[#paths+1]=M.WG_CACHE_PATH;paths[#paths+1]=M.WG_CACHE_PATH..'.tmp' end
    for _,path in ipairs(paths) do
      os.remove(path)
      if exists(path) then good=false end
    end
    for _,name in ipairs(claims_list()) do
      os.remove(M.WG_SEED_CLAIMS..'/'..name)
      if exists(M.WG_SEED_CLAIMS..'/'..name) then good=false end
    end
    os.remove(M.WG_SEED_CLAIMS)
    if exists(M.WG_SEED_CLAIMS) then good=false end
    log(env,'WG-SEED-REMOVED: seed, state'..(owner==true and '' or ' and cache')..' removed ('..(good and 'Stop' or 'Stop, partly')..')')
    if good then return 'STOPPED' end
    return 'WG-SEED-STOP-PARTIAL'
  end)
  if ok then return status end
  return 'ERROR'
end
return M
