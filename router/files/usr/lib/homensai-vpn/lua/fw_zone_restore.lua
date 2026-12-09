-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-63 (stand finding F2, 19.11.2026): the GL firewall lost the zone of a pair tunnel. Python twin: fw_zone_restore.py (the reference: same
-- constants, codes, files, setting, limits and decision order; read its header for the why and the rules; the pure cases are shared:
-- tests/fw_zone_restore_cases.json). Setting homensai_vpn.main.fw_zone_restore: '1' = restore allowed; absent / '0' = report only (DEFAULT OFF).
-- Entry: M.tick(env,system,busy,tunnels) from pair_own.wg_side (the supervisor's idle loop). M.system is the router (tests replace it).
local canon=require('canon')
local M={}
M.SETTING_OPTION='fw_zone_restore'
M.FIREWALL_CONFIG='/etc/config/firewall'
M.BACKUP_DIR='/etc/homensai-vpn'
M.BACKUP_PREFIX='firewall-before-zone-restore-'
M.BACKUP_KEEP=3
M.STATE_PATH='/tmp/homensai-fw-zone-restore.json'
M.NOTICES_PATH='/tmp/homensai-wg-endpoint-notices.json'
M.FILE_MAX=262144
M.RECHECK_EVERY=60
M.MIN_BETWEEN=300
M.MAX_RESTORE_PER_BOOT=3
M.RELOAD_SECONDS=60
M.NOTICE_KEEP=8
M.OWN_MODE_FILE='/etc/homensai-ov/mode.json'  -- a12-103: the own VPN module's mode (see py OWN_MODE_FILE / OWN_SETTLE / OWN_RECHECK)
M.OWN_SETTLE=90
M.OWN_RECHECK=10
M.OWN_SETTLE_MAX=300  -- a12-106: the quiet after `off` while GL's clients of the module's saved copy are not up (see py)
M.OWN_COPY='/etc/homensai-ov/gl-backup.prev.json'
M.OWN_WATCH='/var/run/homensai-ov/gl-lan-watch.json'
M.SYS_NET='/sys/class/net'

local function sorted_keys(t) local o={};for k in pairs(t) do if type(k)=='string' then o[#o+1]=k end end;table.sort(o);return o end
local function log(text) pcall(function() local tj=require('takeover_journal');tj.event('carry',{t=text}) end);pcall(function() require('durable').log(text) end) end

local function tunnel_kind(name)
  local kind,num=string.match(name,'^(wgclient)([1-9]%d*)$')
  if not kind then kind,num=string.match(name,'^(ovpnclient)([1-9]%d*)$') end
  if kind and #num<=4 then return kind,tonumber(num) end
  return nil
end
local function key_ok(k) return type(k)=='string' and #k>=1 and #k<=64 and string.find(k,'^[A-Za-z0-9_]+$')~=nil end
local function value_ok(v) return type(v)=='string' and #v<=256 and not string.find(v,'[\n%z]') end

---------------------------------------------------------------------------------------------------------------------------
-- pure parts (Python: same names)
---------------------------------------------------------------------------------------------------------------------------
local function unquote(text)
  text=string.match(text,'^%s*(.-)%s*$')
  if #text>=2 then
    local a,b=string.sub(text,1,1),string.sub(text,-1)
    if a==b and (a=="'" or a=='"') then return string.sub(text,2,-2) end
  end
  return text
end

function M.parse_firewall(text)
  local sections,cur={},nil
  for raw in string.gmatch(text..'\n','([^\n]*)\n') do
    local line=string.match(raw,'^%s*(.-)%s*$')
    if line~='' and string.sub(line,1,1)~='#' then
      local typ,rest=string.match(line,'^config%s+(%S+)%s*(.*)$')
      if typ then
        cur={type=typ,id=(rest~='' and unquote(rest) or nil),opts={},lists={},order={}}
        sections[#sections+1]=cur
      else
        local kind,key,value=string.match(line,'^(%a+)%s+(%S+)%s*(.*)$')
        if cur and (kind=='option' or kind=='list') then
          value=unquote(value)
          if kind=='option' then cur.opts[key]=value
          else cur.lists[key]=cur.lists[key] or {};table.insert(cur.lists[key],value) end
        end
      end
    end
  end
  return sections
end

function M.zone_names(sections)
  local out={}
  for _,s in ipairs(sections) do if s.type=='zone' and type(s.opts.name)=='string' then out[#out+1]=s.opts.name end end
  return out
end

function M.missing_zones(sections,tunnels)
  local have={};for _,n in ipairs(M.zone_names(sections)) do have[n]=true end
  local seen,out={},{}
  for _,t in ipairs(tunnels) do
    if type(t)=='string' and tunnel_kind(t) and not have[t] and not seen[t] then seen[t]=true;out[#out+1]=t end
  end
  table.sort(out)
  return out
end

function M.pick_template(sections,tunnel)
  local kind=tunnel_kind(tunnel)
  local found={}
  for _,s in ipairs(sections) do
    local name=s.type=='zone' and s.opts.name or nil
    local k,n=nil,nil
    if type(name)=='string' then k,n=tunnel_kind(name) end
    local g=s.opts.gl_vpn_rules
    if k and k==kind and name~=tunnel and g~=nil and g~='' and g~='0' then found[#found+1]={n,name,s} end
  end
  table.sort(found,function(a,b) if a[1]~=b[1] then return a[1]<b[1] end;return a[2]<b[2] end)
  return found[1] and found[1][3] or nil
end

function M.plan(sections,tunnel,template)
  if not tunnel_kind(tunnel) or template==nil then return nil end
  local ids={};for _,s in ipairs(sections) do if s.id then ids[s.id]=true end end
  if ids[tunnel] then return nil end
  local tname=template.opts.name
  local ops={{'set','firewall.'..tunnel,'zone'},{'set','firewall.'..tunnel..'.name',tunnel}}
  for _,key in ipairs(sorted_keys(template.opts)) do
    if key~='name' and key~='network' then  -- review D6: the network list is ours only
      if not key_ok(key) or not value_ok(template.opts[key]) then return nil end
      ops[#ops+1]={'set','firewall.'..tunnel..'.'..key,template.opts[key]}
    end
  end
  local lists={};for k,v in pairs(template.lists) do lists[k]=v end
  lists.network={tunnel}
  for _,key in ipairs(sorted_keys(lists)) do
    if not key_ok(key) then return nil end
    for _,value in ipairs(lists[key]) do
      if not value_ok(value) then return nil end
      ops[#ops+1]={'add_list','firewall.'..tunnel..'.'..key,value}
    end
  end
  for _,s in ipairs(sections) do
    if s.type=='forwarding' and s.opts.dest==tname then
      local src=s.opts.src
      if type(src)=='string' and string.find(src,'^[A-Za-z0-9_]+$') and #src<=64 then
        local fid=src..'2'..tunnel
        if not ids[fid] then
          ops[#ops+1]={'set','firewall.'..fid,'forwarding'}
          for _,key in ipairs(sorted_keys(s.opts)) do
            if not key_ok(key) or not value_ok(s.opts[key]) then return nil end
            ops[#ops+1]={'set','firewall.'..fid..'.'..key,key=='dest' and tunnel or s.opts[key]}
          end
          if next(s.lists)~=nil then return nil end
        end
      end
    end
  end
  return ops
end

function M.decide(text,tunnels)
  local sections=M.parse_firewall(text)
  local missing=M.missing_zones(sections,tunnels)
  local plans,no_template={},{}
  for _,t in ipairs(missing) do
    local template=M.pick_template(sections,t)
    local ops=template and M.plan(sections,t,template) or nil
    if ops==nil then no_template[#no_template+1]=t else plans[t]={template.opts.name,ops} end
  end
  return {missing=missing,plans=plans,no_template=no_template}
end

---------------------------------------------------------------------------------------------------------------------------
-- files
---------------------------------------------------------------------------------------------------------------------------
local function read_json(path)
  local f=io.open(path,'rb')
  if not f then return nil end
  local text=f:read(M.FILE_MAX+1);f:close()
  if text==nil or #text>M.FILE_MAX then return nil end
  local ok,value=pcall(canon.decode,text)
  if ok and canon.is_object(value) then return value end
  return nil
end
local function write_json(path,value)
  local tmp=path..'.tmp.'..tostring(os.time())..tostring(math.random(100000,999999))
  local ok=pcall(function()
    local f=assert(io.open(tmp,'wb'));assert(f:write(canon.encode(value)));f:close();assert(os.rename(tmp,path))
  end)
  if not ok then os.remove(tmp) end
  return ok
end
local function load_state()
  local s=read_json(M.STATE_PATH) or canon.object({})
  local out={told={},restores=tonumber(s.restores) or 0,last_try=tonumber(s.last_try),seen=nil,own_at=tonumber(s.own_at)}
  if type(s.told)=='table' then for _,v in ipairs(s.told) do if type(v)=='string' then out.told[#out.told+1]=v end end end
  if canon.is_object(s.seen) and type(s.seen.status)=='string' then
    out.seen={at=tonumber(s.seen.at),status=s.seen.status,sig=(type(s.seen.sig)=='table' and #s.seen.sig==2) and {s.seen.sig[1],s.seen.sig[2]} or nil}
  end
  return out
end
local function save_state(st)
  local seen=nil
  if st.seen then seen=canon.object({at=st.seen.at,status=st.seen.status,sig=st.seen.sig and canon.array({st.seen.sig[1],st.seen.sig[2]}) or nil}) end
  local told=canon.array(st.told)
  return write_json(M.STATE_PATH,canon.object({restores=st.restores,last_try=st.last_try,seen=seen,told=told,own_at=st.own_at}))
end
local function sig_equal(a,b)
  if a==nil or b==nil then return a==nil and b==nil end
  return a[1]==b[1] and a[2]==b[2]
end

function M.notice(env,code,st,key,fields)
  local mark=code..'|'..key
  for _,v in ipairs(st.told) do if v==mark then return false end end
  st.told[#st.told+1]=mark
  while #st.told>64 do table.remove(st.told,1) end
  local data=read_json(M.NOTICES_PATH)
  local items={}
  if data and type(data.items)=='table' then for _,it in ipairs(data.items) do if canon.is_object(it) then items[#items+1]=it end end end
  local item=canon.object({code=code,key=key,at=math.floor(canon.number(env.run.wall()) or 0)})
  for k,v in pairs(fields or {}) do item[k]=v end
  items[#items+1]=item
  while #items>M.NOTICE_KEEP do table.remove(items,1) end
  write_json(M.NOTICES_PATH,canon.object({v=1,items=canon.array(items)}))
  return true
end

---------------------------------------------------------------------------------------------------------------------------
-- the system (every command bounded). Tests replace M.system with a fake having the same functions.
---------------------------------------------------------------------------------------------------------------------------
local S={}
M.system=S
local function exec(argv,seconds,max)
  local rc,out=require('sys').exec(argv,{timeout=seconds,max=max or 262144})
  return rc,out
end
function S.allowed()
  local rc,out=exec({'uci','-q','get','homensai_vpn.main.'..M.SETTING_OPTION},5)
  return rc==0 and (string.match(out,'^%s*(.-)%s*$'))=='1'
end
function S.firewall_sig()
  local ok,st=pcall(function() return require('sys').stat(M.FIREWALL_CONFIG) end)
  if ok and type(st)=='table' and st.mtime and st.size then return {st.mtime,st.size} end
  return nil
end
function S.read_firewall()
  local f=io.open(M.FIREWALL_CONFIG,'rb')
  if not f then return nil end
  local text=f:read(M.FILE_MAX+1);f:close()
  if text==nil or #text>M.FILE_MAX or not canon.valid_utf8(text) then return nil end
  return text
end
function S.backup(text,wall)
  local path=string.format('%s/%s%d.bak',M.BACKUP_DIR,M.BACKUP_PREFIX,math.floor(wall))
  local ok=pcall(function() assert(require('durable').write(path,text)) end)
  if not ok then return nil end
  pcall(function()
    local sys=require('sys')
    local names={}
    for _,n in ipairs(sys.dir(M.BACKUP_DIR) or {}) do
      if string.sub(n,1,#M.BACKUP_PREFIX)==M.BACKUP_PREFIX and string.sub(n,-4)=='.bak' then names[#names+1]=n end
    end
    table.sort(names)
    for i=1,#names-M.BACKUP_KEEP do os.remove(M.BACKUP_DIR..'/'..names[i]) end
  end)
  return path
end
function S.pending_delta()  -- review D2: uncommitted foreign uci change of the firewall package (or unknown): nothing is written
  local ok,res=pcall(function()
    local f=io.open('/tmp/.uci/firewall','rb')
    if not f then return false end
    local byte=f:read(1);f:close()
    return byte~=nil
  end)
  return (not ok) or res
end
function S.apply(ops)
  for _,op in ipairs(ops) do
    if exec({'uci',op[1],op[2]..'='..op[3]},5)~=0 then exec({'uci','revert','firewall'},5);return false end
  end
  return true
end
function S.commit()
  if exec({'uci','commit','firewall'},8)~=0 then exec({'uci','revert','firewall'},5);return false end  -- Nano review: no staged change of ours is left
  pcall(function() require('durable').sync_directory('/etc/config') end)  -- review D4: the committed file's directory entry is on flash
  return true
end
function S.reload() return exec({'/etc/init.d/firewall','reload'},M.RELOAD_SECONDS)==0 end
-- a12-103: the own VPN module's mode by the one truth table (control_request.own_vpn_state) and the wall time its file was written (or nil)
function S.own_mode()  -- Nano fix103 X2: no mode file = off; a present file by the truth table, else by its own `mode` value (see py)
  local function rd(p) local f=io.open(p,'rb');if not f then return nil end;local t=f:read('*a') or '';f:close();return t end
  local function ex(p) local f=io.open(p,'rb');if f then f:close();return true end;return false end
  if not ex(M.OWN_MODE_FILE) then return 'off',nil end
  local ok,mode=pcall(function() return require('control_request').own_vpn_state({read=rd,exists=ex},M.OWN_MODE_FILE) end)
  if not ok or type(mode)~='string' then
    local m=read_json(M.OWN_MODE_FILE)
    mode=(m and (m.mode=='off' or m.mode=='on' or m.mode=='enabling' or m.mode=='restoring')) and m.mode or 'unknown'
  end
  local sok,st=pcall(function() return require('sys').stat(M.OWN_MODE_FILE) end)
  return mode,(sok and type(st)=='table' and tonumber(st.mtime)) or nil
end

-- a12-106: the GL clients of a module copy that GL brings back (the clients up at the hand-off and the LAN's clients; see py copy_clients)
function M.copy_clients(b)
  local set,out={},{}
  for _,key in ipairs({'up','lan'}) do
    local v=type(b)=='table' and b[key] or nil
    if type(v)=='table' then
      for _,n in ipairs(v) do if type(n)=='string' and tunnel_kind(n) and not set[n] then set[n]=true;out[#out+1]=n end end
    end
  end
  table.sort(out)
  return out
end
function S.own_clients_waiting()  -- a12-106 (see py System.own_clients_waiting)
  local f=io.open(M.OWN_WATCH,'rb')
  if f then f:close();return true end
  local b=read_json(M.OWN_COPY)
  if b==nil then return true end
  for _,n in ipairs(M.copy_clients(b)) do
    local h=io.open(M.SYS_NET..'/'..n..'/flags','rb')
    if not h then return true end
    local t=h:read('*a') or '';h:close()
    local v=tonumber((string.gsub(t,'%s','')),16)
    if v==nil or v%2==0 then return true end
  end
  return false
end

function M.uci_missing(tunnels,system)
  local text=(system or M.system).read_firewall()
  if text==nil then return {} end
  return M.missing_zones(M.parse_firewall(text),tunnels)
end

---------------------------------------------------------------------------------------------------------------------------
-- the supervisor pass
---------------------------------------------------------------------------------------------------------------------------
-- a12-103: 'OWN' while the own VPN module is not `off`, 'SETTLING' within OWN_SETTLE s after it went `off`, else nil (see py _own_quiet)
local function own_quiet(env,system,st,now)
  local mode,changed='off',nil
  if type(system.own_mode)=='function' then mode,changed=system.own_mode() end
  if mode=='on' or mode=='enabling' or mode=='restoring' then st.own_at=now;return 'OWN' end  -- Nano fix103 X2: never `unknown` (see py)
  local at,off=st.own_at,nil
  if type(at)=='number' and now-at>=0 then off=now-at end
  local wall=canon.number(env.run.wall()) or 0
  if type(changed)=='number' and wall-changed>=0 and (off==nil or wall-changed<off) then off=wall-changed end
  if off==nil then return nil end
  if off<M.OWN_SETTLE then return 'SETTLING' end
  -- a12-106: still quiet while GL's clients of the saved copy are not up, at most OWN_SETTLE_MAX s (see py _own_quiet)
  if off<M.OWN_SETTLE_MAX and type(system.own_clients_waiting)=='function' and system.own_clients_waiting() then return 'SETTLING' end
  return nil
end

local function restore(env,system,st,text,d)
  local path=system.backup(text,canon.number(env.run.wall()) or 0)
  if path==nil then log('FW3-TUNNEL-ZONE-MISSING: restore not done, the backup of '..M.FIREWALL_CONFIG..' could not be written');return 'FAILED' end
  local ops={}
  local names=sorted_keys(d.plans)
  for _,t in ipairs(names) do for _,op in ipairs(d.plans[t][2]) do ops[#ops+1]=op end end
  if not (system.apply(ops) and system.commit()) then
    log('FW3-TUNNEL-ZONE-MISSING: restore not done, uci refused the change (reverted; backup '..path..')');return 'FAILED'
  end
  st.restores=st.restores+1
  local reloaded=system.reload()
  local after=system.read_firewall()
  local left=after~=nil and M.missing_zones(M.parse_firewall(after),names) or names
  if #left>0 then
    log('FW3-TUNNEL-ZONE-MISSING: restore of '..table.concat(left,',')..' not visible in the config after the commit (backup '..path..')');return 'FAILED'
  end
  for _,t in ipairs(names) do
    log('FW3-TUNNEL-ZONE-RESTORED: zone of '..t..' created from '..d.plans[t][1]..', backup '..path..', firewall reload '..(reloaded and 'done' or 'FAILED (retry by GL)'))
    M.notice(env,'FW3-TUNNEL-ZONE-RESTORED',st,t,{interface=t,name=d.plans[t][1]})
  end
  return 'RESTORED'
end

function M.tick(env,system,busy,tunnels)
  local ok,status=pcall(function()
    system=system or M.system
    local now=canon.number(env.run.clock()) or 0
    local st=load_state()
    local sig=system.firewall_sig()
    local seen=st.seen
    local short=seen and (seen.status=='BUSY' or seen.status=='OWN' or seen.status=='SETTLING')  -- a12-103: + OWN / SETTLING
    if seen and sig_equal(seen.sig,sig) and seen.at and now-seen.at>=0 and now-seen.at<(short and M.OWN_RECHECK or M.RECHECK_EVERY) then return 'SKIP' end
    local names=type(tunnels)=='function' and tunnels() or tunnels
    if type(names)~='table' or #names==0 then return 'OFF' end
    local text=system.read_firewall()
    if text==nil then return 'SKIP' end
    local d=M.decide(text,names)
    if #d.missing==0 then st.seen={sig=sig,at=now,status='OK'};save_state(st);return 'OK' end
    local quiet=own_quiet(env,system,st,now)
    if quiet then st.seen={sig=sig,at=now,status=quiet};save_state(st);return quiet end  -- a12-103: not said, not written (see py)
    for _,t in ipairs(d.missing) do
      if M.notice(env,'FW3-TUNNEL-ZONE-MISSING',st,t,{interface=t}) then
        log('FW3-TUNNEL-ZONE-MISSING: no firewall zone for tunnel '..t..' in '..M.FIREWALL_CONFIG..' (GL lost it; recreate the line in GL, or allow the product to restore the zone in the settings)')
      end
    end
    local result='REPORTED'
    if system.allowed() and next(d.plans)~=nil then
      local last=st.last_try
      if busy~=nil and busy()~=false then result='BUSY'
      elseif system.pending_delta() then result='REPORTED'
      elseif st.restores>=M.MAX_RESTORE_PER_BOOT then result='LIMIT'
      elseif last and now-last>=0 and now-last<M.MIN_BETWEEN then result='LIMIT'
      else
        st.last_try=now;save_state(st)
        result=restore(env,system,st,text,d)
      end
    end
    st.seen={sig=sig,at=now,status=result};save_state(st)
    return result
  end)
  if ok then return status end
  return 'FAILED'
end

return M
