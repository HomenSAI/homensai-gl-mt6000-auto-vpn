-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage Ф1: the LIVE kernel -> the plan's `observed` form (pure parsers). Python twin: py/ov_kernel.py
-- (the reference; read its header). JSON = lua-cjson (the product's JSON library on the router); a JSON null stays
-- cjson.null here (nft -j writes {"accept": null}: the key is the verdict).
--   M.parse_wg_dump(text) M.parse_addr(text) M.parse_routes(text) M.parse_rules(text,marks) M.nft_meta_text(text)
--   M.nft_meta_json(text) M.observe(raw,model,idpub,hint) M.handshake_of(text,dev,pub)
-- a72c B5: M.nft_meta_list(text) reads the PLAIN `nft list table` text (GL 4.11.0 has nftables-nojson), M.nft_meta(text) takes
-- either form; B7: M.ipt_meta(text) reads `iptables-save -t nat` (the nat part of the data plane under the iptables backend)
local json=require('cjson')
local codes=require('ov_codes')
local I=require('ov_import')
local M={}
M.TABLE_MIN,M.TABLE_MAX=5200,5299
M.NFT_TABLE='homensai_ov'
M.BLACKHOLE_METRIC=65535
M.RT_PROTO='199'  -- = ov_plan.RT_PROTO (stage A)
local NULL=json.null
local function C(key) return codes.code(key) end
local find,match,format=string.find,string.match,string.format

local function int(v)
  if type(v)=='number' and v==math.floor(v) then return v end
  if type(v)=='string' and find(v,'^%d+$') and #v<=10 then return tonumber(v) end
  return nil
end
local function dev_ok(d) return type(d)=='string' and (find(d,'^ovw%d$') or find(d,'^ovw%d%d$'))~=nil end
local function split(text,sep)
  local out,i={},1
  while true do
    local a=find(text,sep,i,true)
    if not a then out[#out+1]=string.sub(text,i);break end
    out[#out+1]=string.sub(text,i,a-1);i=a+#sep
  end
  return out
end
local function sorted(list) local out={};for i,x in ipairs(list) do out[i]=x end;table.sort(out);return out end
local function contains(list,v) for _,x in ipairs(list or {}) do if x==v then return true end end;return false end

-- WireGuard byte counters are unsigned 64-bit decimals.
local function wg_bytes(v)
  if type(v)~='string' or #v>20 or not find(v,'^%d+$') then return nil end
  if #v==20 and v>'18446744073709551615' then return nil end
  return tonumber(v)
end

function M.parse_wg_dump(text)
  if type(text)~='string' then return nil end
  local out={}
  for _,line in ipairs(split(text,'\n')) do
    if find(line,'%S') then
      local f=split(line,'\t')
      if #f==5 then
        out[f[1]]=out[f[1]] or {peers={}}
        out[f[1]].pub=f[3]~='(none)' and f[3] or nil   -- f[2] = the private key: dropped here, never kept
      elseif #f==9 then
        local host,port
        local h,p=match(f[4],'^(.+):(%d%d?%d?%d?%d?)$')
        if f[4]~='(none)' and h then host,port=h,tonumber(p) end
        local hs=int(f[6])
        local ka=f[9]=='off' and 0 or int(f[9])
        if hs==nil or ka==nil or wg_bytes(f[7])==nil or wg_bytes(f[8])==nil then return nil end
        local allowed=false
        for _,a in ipairs(split(f[5],',')) do if a=='0.0.0.0/0' then allowed=true end end
        out[f[1]]=out[f[1]] or {peers={}}
        local ps=out[f[1]].peers
        ps[#ps+1]={pub=f[2],psk=f[3]~='(none)',host=host,port=port,allowed=allowed,handshake=hs,rx=wg_bytes(f[7]),
          tx=wg_bytes(f[8]),keepalive=ka}
      else return nil end
    end
  end
  return out
end

local function decode(text)
  if type(text)~='string' then return nil end
  local ok,v=pcall(json.decode,text)
  if not ok then return nil end
  return v
end

function M.parse_addr(text)
  local v=decode(text)
  if type(v)~='table' then return nil end
  local out={}
  for _,x in ipairs(v) do
    if type(x)~='table' or type(x.ifname)~='string' then return nil end
    if dev_ok(x.ifname) then
      local addrs={}
      for _,a in ipairs(type(x.addr_info)=='table' and x.addr_info or {}) do
        if type(a)=='table' and a.family=='inet' and type(a['local'])=='string' then
          addrs[#addrs+1]=format('%s/%d',a['local'],int(a.prefixlen) or 32)
        end
      end
      out[x.ifname]={mtu=int(x.mtu),up=contains(type(x.flags)=='table' and x.flags or {},'UP'),address=addrs}
    end
  end
  return out
end

local function tbl(v)
  local t=int(v)
  if t~=nil and t>=M.TABLE_MIN and t<=M.TABLE_MAX then return t end
  return nil
end

-- -> routes, holes, foreign (stage A №13: a route in our table neither ours by proto 199 nor on our device / our
-- blackhole; see py/ov_kernel.parse_routes)
function M.parse_routes(text)
  local v=decode(text)
  if type(v)~='table' then return nil end
  local routes,holes,foreign={},{},{}
  -- a13-137 R11: a foreign multipath route (no top-level dev) is deleted by dst + proto (+ metric) only when that key names ONE route
  -- of the table (see py)
  local keys={}
  local function key(x) return tostring(tbl(x.table))..'|'..tostring(x.dst)..'|'..tostring(x.protocol) end  -- any metric (see py)
  for _,x in ipairs(v) do
    if type(x)=='table' and tbl(x.table)~=nil then local kk=key(x); keys[kk]=(keys[kk] or 0)+1 end
  end
  for _,x in ipairs(v) do
    if type(x)~='table' then return nil end
    local t=tbl(x.table)
    if t~=nil then
      local ours=tostring(x.protocol)==M.RT_PROTO
      local hole=x.type=='blackhole' and x.dst=='default' and int(x.metric)==M.BLACKHOLE_METRIC
      -- stage G part 3: a route on our OpenVPN device (ovoN, the executor's) is ours too, never foreign
      local dev_ours=(x.type==nil or x.type=='unicast') and (dev_ok(x.dev) or (type(x.dev)=='string'
        and (find(x.dev,'^ovo%d$') or find(x.dev,'^ovo%d%d$'))~=nil))
      if not (ours or hole or dev_ours) then
        foreign[#foreign+1]={table=t,dst=type(x.dst)=='string' and x.dst or '?',
          dev=type(x.dev)=='string' and x.dev or ((type(x.type)=='string' and x.type~='unicast') and x.type or '?'),  -- R12 (see py)
          proto=(type(x.protocol)=='string' or type(x.protocol)=='number') and tostring(x.protocol) or nil,
          metric=int(x.metric),one=keys[key(x)]==1}
      end
    end
    if t~=nil and x.dst=='default' then
      if x.type=='blackhole' then
        if int(x.metric)==M.BLACKHOLE_METRIC and not contains(holes,t) then holes[#holes+1]=t end
      elseif (x.type==nil or x.type=='unicast') and type(x.dev)=='string' then
        routes[#routes+1]={table=t,dev=x.dev}
      end
    end
  end
  table.sort(routes,function(a,b) if a.table~=b.table then return a.table<b.table end;return a.dev<b.dev end)
  table.sort(holes)
  table.sort(foreign,function(a,b)
    if a.table~=b.table then return a.table<b.table end
    if a.dst~=b.dst then return a.dst<b.dst end
    return a.dev<b.dev
  end)
  return routes,holes,foreign
end

-- stage A (№14): priorities of foreign rules (outside 5200..5299) matching a fwmark inside the lane mask 0x00ff0000
function M.foreign_marks(text)
  local v=decode(text)
  if type(v)~='table' then return nil end
  local out={}
  for _,x in ipairs(v) do
    if type(x)~='table' then return nil end
    local p=int(x.priority)
    if p~=nil and not (p>=M.TABLE_MIN and p<=M.TABLE_MAX) and type(x.fwmark)=='string' then
      local fm=type(x.fwmask)=='string' and x.fwmask or '0xffffffff'
      local mask=find(fm,'^0x%x+$') and tonumber(fm) or nil
      local mark=find(x.fwmark,'^0x%x+$') and tonumber(x.fwmark) or nil
      -- bit test without the bit library: the 3rd byte (bits 16..23) of both values
      if mask and mark and math.floor(mask/65536)%256~=0 and math.floor(mark/65536)%256~=0 and not contains(out,p) then
        out[#out+1]=p
      end
    end
  end
  table.sort(out)
  return out
end

local function mark(v,marks)
  if type(v)~='string' or not find(v,'^0x%x+$') then return nil end
  local n=tonumber(v)
  for _,m in ipairs(marks) do if tonumber(m)==n then return m end end
  return format('0x%04x%04x',math.floor(n/65536),n%65536)  -- a12-73 lab gl411: no %x of a number >= 2^31 (firmware Lua int32)
end

-- a13-137 C6/C7 (see py RULE_KEYS / _rule_own / split_rules): a rule of ours = exactly a shape the module adds, ownership by the full rule and
-- the module's tables, never by the priority; any other rule in 5200..5299 is foreign - never planned against, never deleted (VPN-OWN-711)
local RULE_KEYS={priority=true,src=true,table=true,iif=true,iif_detached=true,fwmark=true,fwmask=true,suppress_prefixlen=true,protocol=true}
local function rule_own(x,p,marks)
  for k in pairs(x) do if not RULE_KEYS[k] then return nil end end
  if x.src~=nil and x.src~='all' then return nil end
  local iif,fwm=x.iif,x.fwmark
  if fwm==NULL then fwm=nil end
  if (type(iif)=='string')==(fwm~=nil) then return nil end  -- exactly one selector
  local t=tbl(x.table)
  local sup=x.suppress_prefixlen
  if sup==NULL then sup=nil end
  if x.table=='main' then  -- Ф2: the suppress rule looks up main
    if type(iif)~='string' or p~=I.SUPPRESS_PRIO or int(sup)~=0 then return nil end
    return {prio=p,table='main',iif=iif,suppress=0}
  end
  if t==nil or sup~=nil then return nil end
  if type(iif)=='string' then return {prio=p,table=t,iif=iif} end
  local mk=mark(fwm,marks or {})
  local ms=mark(type(x.fwmask)=='string' and x.fwmask or (x.fwmask==nil and '0xffffffff' or nil),{I.MARK_MASK})
  if mk==nil or ms==nil then return nil end
  return {prio=p,table=t,mark=mk,mask=ms}
end

function M.split_rules(text,marks)
  local v=decode(text)
  if type(v)~='table' then return nil end
  local out,foreign={},{}
  for _,x in ipairs(v) do
    if type(x)~='table' then return nil end
    local p=int(x.priority)
    if p~=nil and p>=M.TABLE_MIN and p<=M.TABLE_MAX then
      local r=rule_own(x,p,marks)
      if r~=nil then out[#out+1]=r
      else
        local ks={}
        for k in pairs(x) do if type(k)=='string' then ks[#ks+1]=k end end
        table.sort(ks)
        local t=x.table
        if type(t)~='string' then t=int(t)~=nil and tostring(int(t)) or '?' end
        foreign[#foreign+1]={prio=p,table=t,keys=table.concat(ks,',')}
      end
    end
  end
  table.sort(out,function(a,b)
    if a.prio~=b.prio then return a.prio<b.prio end
    if (a.iif or '')~=(b.iif or '') then return (a.iif or '')<(b.iif or '') end
    if (a.mark or '')~=(b.mark or '') then return (a.mark or '')<(b.mark or '') end
    if (a.suppress or -1)~=(b.suppress or -1) then return (a.suppress or -1)<(b.suppress or -1) end
    return tostring(a.table)<tostring(b.table)
  end)
  table.sort(foreign,function(a,b)
    if a.prio~=b.prio then return a.prio<b.prio end
    if a.table~=b.table then return a.table<b.table end
    return a.keys<b.keys
  end)
  return out,foreign
end

function M.parse_rules(text,marks)  -- a13-137: only the rules of ours (see py parse_rules)
  local out=M.split_rules(text,marks)
  return out
end

local function keys(set)  -- a12-107: a set -> its sorted keys
  local out={}
  for k in pairs(set) do out[#out+1]=k end
  table.sort(out)
  return out
end

-- a13-137 R11/R12: the `iifname` / `oifname` matches of a rule -> list of {neg, names-set, n} (see py T_IIF / T_OIF / _oif_names)
local function fld_all(line,field)
  local r={}
  local s=' '..line
  local i=1
  while true do
    local a,b=find(s,' '..field..' ',i,true)
    if not a then break end
    local rest=string.sub(s,b+1)
    local neg=false
    if string.sub(rest,1,3)=='!= ' then neg=true;rest=string.sub(rest,4) end
    local v
    if string.sub(rest,1,2)=='{ ' then v=match(rest,'^({ [^}]* })')
    elseif string.sub(rest,1,1)=='"' then v=match(rest,'^("[^"]*")')
    else v=match(rest,'^([^ {}"]+)') end
    if v==nil then r[#r+1]={neg=neg,names={},n=0} break end
    local names,n={},0
    if string.sub(v,1,1)=='{' or string.sub(v,1,1)=='"' then
      for d in string.gmatch(v,'"([^"]*)"') do if not names[d] then names[d]=true;n=n+1 end end
    else names[v]=true;n=1 end
    r[#r+1]={neg=neg,names=names,n=n}
    i=b+1
  end
  return r
end
local function is_pass(body)  -- a13-137 R11: a rule ending the packet's walk with a pass (see py T_FWD_PASS)
  local sb=' '..body..' '
  return (find(sb,' accept $') or find(sb,' return $') or find(sb,' jump ',1,true) or find(sb,' goto ',1,true)
    or find(sb,' queue ',1,true) or find(sb,' vmap ',1,true) or find(sb,' fwd ',1,true)) and true or false
end
local function fld(body,field)  -- '' | '!a,b' | 'a,b' | '?' (see py _fld)
  local o=fld_all(body,field)
  if #o==0 then return '' end
  if #o>1 then return '?' end
  local ks={}
  for d in pairs(o[1].names) do ks[#ks+1]=d end
  table.sort(ks)
  return (o[1].neg and '!' or '')..table.concat(ks,',')
end
-- a13-137 R12 (Codex 6.3 r12 CRITICAL): the forward chain's security signature (see py fwd_sec)
function M.fwd_sec(bodies)
  local out={}
  for _,b in ipairs(bodies) do
    b=string.gsub(string.gsub(b,'^%s+',''),'%s+$','')
    local c=match(b,' comment "([^"]*)"$')
    local body=string.gsub(b,' comment "[^"]*"$','')
    if c=='hv_ov_out' then out[#out+1]='out:'..fld(body,'iifname')..':'..fld(body,'oifname')
    elseif c=='hv_ov_leak' then out[#out+1]='leak:'..fld(body,'iifname')  -- R13 (see py)
    elseif c=='hv_ov_leak6' then
      out[#out+1]='l6:'..fld(body,'iifname')..':'..fld(body,'oifname')..':'..(find(' '..body..' ',' meta nfproto ipv6 ',1,true) and 'v6' or '?')
    elseif is_pass(body) then out[#out+1]='pass:'..fld(body,'iifname')..':'..fld(body,'oifname')..':'..(match(body,'([^ ]*)$') or '') end
  end
  return out  -- R13: in order (see py)
end
local FWD_RULE='add rule inet '..M.NFT_TABLE..' forward '
function M.nft_meta_text(text)
  if type(text)~='string' or string.sub(text,1,#('add table inet '..M.NFT_TABLE))~='add table inet '..M.NFT_TABLE then return nil end
  local owned,lanes,loc,dns,sports,marked,hosts={},{},{},nil,{},{},{}
  local masq,spoof,deny={},{},{}  -- a72c B7; A81-01 deny
  local carry,cdns={},{}  -- a12-107 (see py CARRY_LINE / CDNS_LINE)
  local fwd={}  -- a13-137 R12
  for line in string.gmatch(text,'[^\n]+') do
    if string.sub(line,1,#FWD_RULE)==FWD_RULE then fwd[#fwd+1]=string.sub(line,#FWD_RULE+1) end
    local cx=match(line,'^add rule inet homensai_ov forward iifname "([A-Za-z0-9_.%-]+)" oifname { [^}]* } accept comment "hv_ov_carry"$')
    if cx then carry[cx]=true end
    local cd=match(line,'^add rule inet homensai_ov dstnat iifname "([A-Za-z0-9_.%-]+)" udp dport 53 counter redirect to :%d+$')
    if cd and cd~=I.LAN then cdns[cd]=true end
    local mq=match(line,'^add rule inet homensai_ov postrouting oifname { ([^}]*) } masquerade$')
    if mq and #masq==0 then for d in string.gmatch(mq,'"([^"]+)"') do masq[#masq+1]=d end end
    local sip,sdevs=match(line,'^add rule inet homensai_ov raw ip daddr ([0-9.]+) iifname != { ([^}]*) } fib saddr type != local counter drop comment "hv_ov_spoof"$')
    if sip then
      local ds={};for d in string.gmatch(sdevs,'"([^"]+)"') do ds[#ds+1]=d end
      table.sort(ds)
      spoof[#spoof+1]=sip..'='..table.concat(ds,',')
    end
    local hh=match(line,'^add rule inet homensai_ov raw .* comment "hv_ov_hs72 ([0-9.]+)"$')  -- stage A (T3)
    if hh then hosts[#hosts+1]=hh end
    local mk=match(line,'^add rule inet homensai_ov prerouting .* ip daddr @(lane_[A-Za-z0-9_]+) meta mark set ')
    if mk then marked[#marked+1]=mk end
    local sp=match(line,'^add rule inet homensai_ov output udp sport (%d+) meta mark set ')  -- Ф3 lane resolver
    if sp then sports[#sports+1]=tonumber(sp) end
    local inner=match(line,'^add rule inet homensai_ov forward iifname "br%-lan" oifname { ([^}]*) } accept$')
    if inner and #owned==0 then for d in string.gmatch(inner,'"([^"]+)"') do owned[#owned+1]=d end end
    local li=match(line,'^add rule inet homensai_ov forward iifname "br%-lan" oifname { ([^}]*) } accept comment "hv_ov_local"$')
    if li and #loc==0 then for d in string.gmatch(li,'"([^"]+)"') do loc[#loc+1]=d end end
    local dp=match(line,'^add rule inet homensai_ov dstnat iifname "br%-lan" udp dport 53 counter redirect to :(%d+)$')
    if dp and dns==nil then dns=tonumber(dp) end
    local set=match(line,'^add set inet homensai_ov (lane_[A-Za-z0-9_]+) ')
    if set then lanes[#lanes+1]=set end
    if find(line,'^add rule inet homensai_ov forward ') then  -- owner 26.11 (16): the all-network IPv6 drop (see py FWD_GUARD_LINE)
      local cm=match(line,' counter drop comment "(hv_ov_[%w_]+)"$')
      if cm=='hv_ov_leak6' or cm=='hv_ov_out' then deny[#deny+1]='fwd/'..cm end
    end
    if find(line,'^add rule inet homensai_ov input ') then  -- A81-01: the DNS deny (see py DENY_LINE)
      local pr,cm=match(line,'[%s](%a+) dport 53 counter drop comment "(hv_ov_dns[%w]+)"$')
      if (pr=='udp' or pr=='tcp') and (cm=='hv_ov_dns53' or cm=='hv_ov_dns6') then deny[#deny+1]=pr..'/'..cm end
      -- a12-85 R1: the deny by the ORIGINAL destination port (see py DENYO_LINE)
      local co=find(line,' ct original proto%-dst ') and match(line,' counter drop comment "(hv_ov_dns[%w]+)"$')
      if co=='hv_ov_dns53o' or co=='hv_ov_dns6o' then deny[#deny+1]='ct/'..co end
    end
  end
  table.sort(owned);table.sort(lanes);table.sort(loc);table.sort(sports);table.sort(marked);table.sort(hosts)
  table.sort(masq);table.sort(spoof);table.sort(deny)
  return {owned=owned,lanes=lanes,['local']=loc,dns=dns,sports=sports,marked=marked,hosts=hosts,masq=masq,spoof=spoof,deny=deny,
    carry=keys(carry),carry_dns=keys(cdns),fsec=M.fwd_sec(fwd)}
end

-- a72c B5: the PLAIN `nft list table inet homensai_ov` text -> the table nft_meta_json returns (+ masq, spoof) or nil (python twin:
-- nft_meta_list; read its comment). Only OUR rule shapes count.
local function names(group)
  local out={}
  for d in string.gmatch(group or '','"([^"]*)"') do out[#out+1]=d end
  return out
end
local function devs_and_rest(line,prefix)
  local g,rest=match(line,'^'..prefix..' (%b{}) (.*)$')
  if not g then g,rest=match(line,'^'..prefix..' ("[^"]*") (.*)$') end
  return g,rest
end
local function drop_counter(rest)
  local p,r=match(rest,'^counter packets (%d+) bytes %d+ (.*)$')
  if p then return r,tonumber(p) end
  return rest,nil
end
function M.nft_meta_list(text)
  if type(text)~='string' or not find(text,'^%s*table inet '..M.NFT_TABLE..' {') then return nil end
  local owned,lanes,loc,dns,leak,packets={},{},{},nil,false,0
  local sports,marked,hosts,masq,spoof,deny={},{},{},{},{},{}
  local carry,cdns={},{}  -- a12-107
  local fwd={}  -- a13-137 R12: the forward chain's rules (fwd_sec)
  local chain=nil
  for raw in string.gmatch(text..'\n','([^\n]*)\n') do
    local set=match(raw,'^%s*set (lane_[A-Za-z0-9_]+) {%s*$')
    local ch=match(raw,'^%s*chain ([a-z_0-9]+) {%s*$')
    if set then lanes[#lanes+1]=set
    elseif ch then chain=ch
    else
      local line=string.gsub(raw,'^%s+',''):gsub('%s+$','')
      if chain=='forward' then
        fwd[#fwd+1]=line
        local g,rest=devs_and_rest(line,'iifname "br%-lan" oifname')
        local handled=false
        if g then
          local r2=drop_counter(rest)
          local cm
          if r2=='accept' then handled=true
          else
            cm=match(r2,'^accept comment "([^"]*)"$')
            if cm then handled=true end
          end
          if handled then
            if cm=='hv_ov_local' then loc=names(g) elseif cm==nil then owned=names(g) end
          end
        end
        if not handled then  -- a12-107: a carried network's accept (see py T_CARRY)
          local cx,cg,crest=match(line,'^iifname "([A-Za-z0-9_.%-]+)" oifname (%b{}) (.*)$')
          if not cx then cx,cg,crest=match(line,'^iifname "([A-Za-z0-9_.%-]+)" oifname ("[^"]*") (.*)$') end
          if cx and drop_counter(crest)=='accept comment "hv_ov_carry"' then carry[cx]=true;handled=true end
        end
        if not handled then
          local r3=match(line,'^iifname "br%-lan" (.*)$')
          if r3 then
            local r4,p=drop_counter(r3)
            if r4=='drop comment "hv_ov_leak"' then leak=true;packets=p or 0;handled=true end
          end
        end
        if not handled then  -- owner 26.11 (16): the all-network IPv6 drop (see py T_FWD_GUARD)
          local cm=match(line,'drop comment "(hv_ov_[%w_]+)"$')
          local pre=cm and string.sub(line,1,#line-#('drop comment "'..cm..'"')) or nil
          if pre then pre=string.gsub(pre,'counter packets %d+ bytes %d+ $','') end
          if (cm=='hv_ov_leak6' or cm=='hv_ov_out') and (pre=='' or string.sub(pre,-1)==' ') then deny[#deny+1]='fwd/'..cm end
        end
      elseif chain=='prerouting' then
        local mk=match(line,' ip daddr @(lane_[A-Za-z0-9_]+) meta mark set ')
        if mk then marked[#marked+1]=mk end
      elseif chain=='output' then
        local sp=match(line,'^udp sport (%d+) meta mark set ')
        if sp then sports[#sports+1]=tonumber(sp) end
      elseif chain=='raw' then
        local hh=match(line,' comment "hv_ov_hs72 ([0-9.]+)"$')
        if hh then hosts[#hosts+1]=hh
        else
          local ip,rest
          ip,rest=match(line,'^ip daddr ([0-9.]+) iifname != (%b{} .*)$')
          if not ip then ip,rest=match(line,'^ip daddr ([0-9.]+) iifname != ("[^"]*" .*)$') end
          if ip and find(rest,'comment "hv_ov_spoof"$') then
            local g=match(rest,'^(%b{})') or match(rest,'^("[^"]*")')
            local ds={}
            for _,d in ipairs(names(g)) do if d~='lo' then ds[#ds+1]=d end end
            table.sort(ds)
            spoof[#spoof+1]=ip..'='..table.concat(ds,',')
          end
        end
      elseif chain=='dstnat' then
        local rest=match(line,'^iifname "br%-lan" udp dport 53 (.*)$')
        if rest then
          local r2=drop_counter(rest)
          local pt=match(r2,'^redirect to :(%d+)$')
          if pt then dns=tonumber(pt) end
        else  -- a12-107: a carried network's DNS redirect (see py T_CDNS)
          local cx,crest=match(line,'^iifname "([A-Za-z0-9_.%-]+)" udp dport 53 (.*)$')
          if cx and cx~=I.LAN and match(drop_counter(crest),'^redirect to :%d+$') then cdns[cx]=true end
        end
      elseif chain=='postrouting' then
        local g,rest=devs_and_rest(line,'oifname')
        if g then
          local r2=drop_counter(rest)
          if r2=='masquerade' then masq=names(g) end
        end
      elseif chain=='input' then  -- A81-01 (see py T_DENY)
        local pr,rest=match(line,'[%s](%a+) dport 53 (.*)$')
        if (pr=='udp' or pr=='tcp') and rest then
          local r2=drop_counter(rest)
          local cm=match(r2,'^drop comment "(hv_ov_dns[%w]+)"$')
          if cm=='hv_ov_dns53' or cm=='hv_ov_dns6' then deny[#deny+1]=pr..'/'..cm end
        else  -- a12-85 R1: the deny by the ORIGINAL destination port - only the comment is read (see py T_DENYO)
          local co=match(line,'^drop comment "(hv_ov_dns[%w]+)"$') or match(line,' drop comment "(hv_ov_dns[%w]+)"$')
          if co=='hv_ov_dns53o' or co=='hv_ov_dns6o' then deny[#deny+1]='ct/'..co end
        end
      end
    end
  end
  table.sort(owned);table.sort(lanes);table.sort(loc);table.sort(sports);table.sort(marked);table.sort(hosts)
  table.sort(masq);table.sort(spoof);table.sort(deny)
  return {owned=owned,lanes=lanes,['local']=loc,dns=dns,leak=leak,leak_packets=packets,sports=sports,marked=marked,
    hosts=hosts,masq=masq,spoof=spoof,deny=deny,carry=keys(carry),carry_dns=keys(cdns),fsec=M.fwd_sec(fwd)}
end

-- a13-137 C2: the LAN-blocking part of the kill switch in the plain listing -> true / false, nil = not a plain listing (see py nft_guard)
local function oif_all(line) return fld_all(line,'oifname') end
-- a13-137 R12 (Codex 6.3 r12): the EXACT shapes of the two all-network drops (see py T_L6_OK / T_OUT_OK)
local function neg_set(s,field)  -- `<field> != <set> ` at the start -> the rest | nil
  local r=match(s,'^'..field..' != { [^}]* } (.*)$') or match(s,'^'..field..' != "[^"]*" (.*)$')
  return r
end
local function drop_tail(s,cm)
  return s=='drop comment "'..cm..'"' or s=='counter drop comment "'..cm..'"'
    or find(s,'^counter packets %d+ bytes %d+ drop comment "'..cm..'"$')~=nil
end
local function l6_ok(line)
  local s=line
  local r=neg_set(s,'iifname')
  if r then s=neg_set(r,'oifname');if s==nil then return false end end
  local t=match(s,'^meta nfproto ipv6 (.*)$')
  return t~=nil and drop_tail(t,'hv_ov_leak6')
end
local function out_ok_shape(line)
  local s=neg_set(line,'iifname') or line
  local t=neg_set(s,'oifname')
  return t~=nil and drop_tail(t,'hv_ov_out')
end

function M.nft_guard(text)
  if type(text)~='string' or not find(text,'^%s*table inet '..M.NFT_TABLE..' {') then return nil end
  local chain,hooked,leak,l6,out=nil,false,false,false,false
  local out_ok,passes,l6_seen=nil,{},false
  for raw in string.gmatch(text..'\n','([^\n]*)\n') do
    if find(raw,'^%s*flags dormant%s*$') or find(raw,'^%s*flags [%w, ]*dormant') then return false end  -- a13-137 R12 (see py)
    local ch=match(raw,'^%s*chain ([a-z_0-9]+) {%s*$')
    if ch then chain=ch
    elseif chain=='forward' then
      local line=string.gsub(raw,'^%s+',''):gsub('%s+$','')
      if find(line,'^type filter hook forward priority ') then hooked=true
      elseif find(line,'^iifname "br%-lan" drop comment "hv_ov_leak"$')
        or find(line,'^iifname "br%-lan" counter packets %d+ bytes %d+ drop comment "hv_ov_leak"$') then leak=true
      else
        local cm=match(line,'drop comment "(hv_ov_[%w_]+)"$')
        local pre=cm and string.sub(line,1,#line-#('drop comment "'..cm..'"')) or nil
        if pre then pre=string.gsub(pre,'counter packets %d+ bytes %d+ $','') end
        if pre=='' or (pre and string.sub(pre,-1)==' ') then
          if cm=='hv_ov_leak6' then l6=l6 or l6_ok(line);l6_seen=l6_seen or l6_ok(line) elseif cm=='hv_ov_out' then
            out=out or out_ok_shape(line)  -- a13-137 R12: only the exact shape counts (see py)
            local o=oif_all(line)  -- a13-137 R11: the devices the all-network drop lets through (see py)
            out_ok=(#o==1 and o[1].neg) and o[1].names or {}
          end
        else
          local body=string.gsub(line,' comment "[^"]*"$','')
          if is_pass(body) then
            passes[#passes+1]=body
            if not l6_seen then return false end  -- R13: the IPv6 drop before every pass (see py)
          end
        end
      end
    end
  end
  if not (hooked and leak and l6 and out) then return false end
  -- a13-137 R11: every pass names its out devices, only those hv_ov_out lets through (see py)
  for _,body in ipairs(passes) do
    local o=oif_all(body)
    if #o~=1 or o[1].neg or o[1].n==0 then return false end
    for d in pairs(o[1].names) do if not (out_ok or {})[d] then return false end end
  end
  return true
end

-- either form (the JSON of the earlier stages starts with `{`)
function M.nft_meta(text)
  if type(text)=='string' and find(text,'^%s*{') then return M.nft_meta_json(text) end
  return M.nft_meta_list(text)
end

-- a72c B7: `iptables-save` (nat [+ filter + raw], a72d O1/O2) -> {present, hooked, masq, dns, fwd, raw_dns} (python twin: ipt_meta)
-- a12-107 (critic 107 HIGH-2): + HV_OV_IN (filter, jump from INPUT; carry_in = the carried devices it accepts at the redirect port)
local IPT_JUMP_KEYS={['PREROUTING>HV_OV_DNS']=true,['POSTROUTING>HV_OV_POST']=true,['FORWARD>HV_OV_FWD']=true,['PREROUTING>HV_OV_RAW']=true,
  ['INPUT>HV_OV_IN']=true}
local IPT_CHAIN_NAMES={HV_OV_DNS=true,HV_OV_POST=true,HV_OV_FWD=true,HV_OV_RAW=true,HV_OV_IN=true}
function M.ipt_meta(text)
  if type(text)~='string' then return nil end
  local chains,jumps,masq,dns={},{},{},nil
  local fwd_out,fwd_in,raw_dns={},{},false
  local cdns,craw,cout,cin,cacc={},{},{},{},{}  -- a12-107
  local masq_seen={}
  for raw in string.gmatch(text..'\n','([^\n]*)\n') do
    local line=string.gsub(raw,'^%s+',''):gsub('%s+$','')
    if string.sub(line,1,1)==':' then
      local name=match(string.sub(line,2),'^(%S*)')
      if IPT_CHAIN_NAMES[name] then chains[name]=true end
    else
      local h,c=match(line,'^%-A (%u+) %-j (HV_OV_%u+)$')
      if h and IPT_JUMP_KEYS[h..'>'..c] then jumps[h..'>'..c]=true
      else
        local d=match(line,'^%-A HV_OV_POST %-o ([A-Za-z0-9_.%-]+) %-j MASQUERADE$')
        if d then if not masq_seen[d] then masq_seen[d]=true;masq[#masq+1]=d end
        else
          local pt=match(line,'^%-A HV_OV_DNS %-i br%-lan %-p udp %-m udp %-%-dport 53 %-j REDIRECT %-%-to%-ports (%d+)$')
            or match(line,'^%-A HV_OV_DNS %-i br%-lan %-p udp %-%-dport 53 %-j REDIRECT %-%-to%-ports (%d+)$')
          if pt then dns=tonumber(pt)
          else
            local fo=match(line,'^%-A HV_OV_FWD %-i br%-lan %-o ([A-Za-z0-9_.%-]+) %-j ACCEPT$')
            local fi=match(line,'^%-A HV_OV_FWD %-i ([A-Za-z0-9_.%-]+) %-o br%-lan %-m conntrack %-%-ctstate RELATED,ESTABLISHED %-j ACCEPT$')
            if fo then fwd_out[fo]=true
            elseif fi then fwd_in[fi]=true
            elseif match(line,'^%-A HV_OV_RAW %-i br%-lan %-p udp %-m udp %-%-dport 53 %-j ACCEPT$')
              or match(line,'^%-A HV_OV_RAW %-i br%-lan %-p udp %-%-dport 53 %-j ACCEPT$') then raw_dns=true
            else  -- a12-107: the carried networks (see py I_CDNS / I_CFWD_* / I_CRAW)
              local D='([A-Za-z0-9_.%-]+)'
              local x=match(line,'^%-A HV_OV_DNS %-i '..D..' %-p udp %-m udp %-%-dport 53 %-j REDIRECT %-%-to%-ports %d+$')
                or match(line,'^%-A HV_OV_DNS %-i '..D..' %-p udp %-%-dport 53 %-j REDIRECT %-%-to%-ports %d+$')
              local a,b=match(line,'^%-A HV_OV_FWD %-i '..D..' %-o '..D..' %-j ACCEPT$')
              local a2,b2=match(line,'^%-A HV_OV_FWD %-i '..D..' %-o '..D..' %-m conntrack %-%-ctstate RELATED,ESTABLISHED %-j ACCEPT$')
              local r=match(line,'^%-A HV_OV_RAW %-i '..D..' %-p udp %-m udp %-%-dport 53 %-j ACCEPT$')
                or match(line,'^%-A HV_OV_RAW %-i '..D..' %-p udp %-%-dport 53 %-j ACCEPT$')
              local ci,cp,cport=match(line,'^%-A HV_OV_IN %-i '..D..' %-p (%l+) %-m %l+ %-%-dport (%d+) %-j ACCEPT$')
              if not ci then ci,cp,cport=match(line,'^%-A HV_OV_IN %-i '..D..' %-p (%l+) %-%-dport (%d+) %-j ACCEPT$') end
              if x then cdns[x]=true
              elseif a then cout[a..'>'..b]=true
              elseif a2 then cin[b2..'>'..a2]=true
              elseif r then craw[r]=true
              elseif ci and (cp=='udp' or cp=='tcp') then cacc[ci..'|'..cp..'|'..cport]=true end
            end
          end
        end
      end
    end
  end
  local present=next(chains)~=nil or next(jumps)~=nil
  local nj=0;for _ in pairs(jumps) do nj=nj+1 end
  local nc=0;for _ in pairs(chains) do nc=nc+1 end
  local hooked=nc==5 and nj==5
  local cacc_ok={}
  if dns then
    for k in pairs(cacc) do
      local d=match(k,'^([^|]+)|')
      if cacc[d..'|udp|'..dns] and cacc[d..'|tcp|'..dns] then cacc_ok[d]=true end
    end
  end
  table.sort(masq)
  local fwd={}
  for d in pairs(fwd_out) do if fwd_in[d] then fwd[#fwd+1]=d end end
  table.sort(fwd)
  local cf={}
  for k in pairs(cout) do if cin[k] then cf[k]=true end end
  return {present=present,hooked=hooked,masq=hooked and masq or {},dns=hooked and dns or nil,
          fwd=hooked and fwd or {},raw_dns=(raw_dns and hooked) and true or false,
          carry_dns=hooked and keys(cdns) or {},carry_raw=hooked and keys(craw) or {},carry_fwd=hooked and keys(cf) or {},
          carry_in=hooked and keys(cacc_ok) or {}}
end

function M.nft_meta_json(text)
  local v=decode(text)
  if type(v)~='table' or type(v.nftables)~='table' then return nil end
  local owned,lanes,loc,dns,leak,packets,sports,marked,hosts={},{},{},nil,false,0,{},{},{}
  for _,item in ipairs(v.nftables) do
    if type(item)=='table' then
      local s=item.set
      if type(s)=='table' and type(s.name)=='string' and string.sub(s.name,1,5)=='lane_' then lanes[#lanes+1]=s.name end
      local r=item.rule
      if type(r)=='table' and r.chain=='raw' then  -- stage A (T3): the candidate endpoints counted
        local a,b=match(type(r.comment)=='string' and r.comment or '','^(%S+) (%S+)$')
        if a=='hv_ov_hs72' then hosts[#hosts+1]=b end
      elseif type(r)=='table' and r.chain=='prerouting' and type(r.expr)=='table' then  -- Ф3: lane sets the mark rules use
        for _,e in ipairs(r.expr) do
          local mt=type(e)=='table' and e.match or nil
          if type(mt)=='table' and type(mt.right)=='string' and string.sub(mt.right,1,6)=='@lane_' then
            marked[#marked+1]=string.sub(mt.right,2)
          end
        end
      elseif type(r)=='table' and r.chain=='output' and type(r.expr)=='table' then  -- Ф3: the lane resolver's source port
        for _,e in ipairs(r.expr) do
          local mt=type(e)=='table' and e.match or nil
          if type(mt)=='table' and type(mt.left)=='table' and type(mt.left.payload)=='table'
            and mt.left.payload.protocol=='udp' and mt.left.payload.field=='sport' and int(mt.right)~=nil then
            sports[#sports+1]=int(mt.right)
          end
        end
      elseif type(r)=='table' and r.chain=='dstnat' and type(r.expr)=='table' then  -- Ф2: the LAN DNS redirect
        local udp53,port=false,nil
        for _,e in ipairs(r.expr) do
          if type(e)=='table' then
            local mt=e.match
            if type(mt)=='table' and type(mt.left)=='table' and mt.right==53 and type(mt.left.payload)=='table'
              and mt.left.payload.protocol=='udp' and mt.left.payload.field=='dport' then udp53=true end
            if type(e.redirect)=='table' then port=int(e.redirect.port) end
          end
        end
        if udp53 and port~=nil then dns=port end
      elseif type(r)=='table' and r.chain=='forward' and type(r.expr)=='table' then
        local lan,devs,verdict,counter=false,nil,nil,nil
        for _,e in ipairs(r.expr) do
          if type(e)=='table' then
            local mt=e.match
            if type(mt)=='table' and type(mt.left)=='table' then
              local key=type(mt.left.meta)=='table' and mt.left.meta.key or nil
              local right=mt.right
              if key=='iifname' and right==I.LAN then lan=true
              elseif key=='oifname' then
                if type(right)=='string' then devs={right}
                elseif type(right)=='table' and type(right.set)=='table' then
                  devs={}
                  for _,d in ipairs(right.set) do if type(d)=='string' then devs[#devs+1]=d end end
                end
              end
            end
            if e.accept~=nil then verdict='accept' end
            if e.drop~=nil then verdict='drop' end
            if type(e.counter)=='table' then counter=int(e.counter.packets) end
          end
        end
        if lan and verdict=='accept' and devs~=nil and r.comment=='hv_ov_local' then loc=devs
        elseif lan and verdict=='accept' and devs~=nil then owned=devs end
        if lan and verdict=='drop' and r.comment=='hv_ov_leak' then leak=true;packets=counter or 0 end
      end
    end
  end
  return {owned=sorted(owned),lanes=sorted(lanes),['local']=sorted(loc),dns=dns,leak=leak,leak_packets=packets,
    sports=sorted(sports),marked=sorted(marked),hosts=sorted(hosts)}
end

local function server_of(model,pub,host,port)
  local first
  for _,s in ipairs(model.servers or {}) do
    if s.pub==pub then
      if s.host==host and s.port==port then return s end
      if first==nil then first=s end
    end
  end
  return first
end

local function same(a,b)
  if #a~=#b then return false end
  for i=1,#a do if a[i]~=b[i] then return false end end
  return true
end

function M.observe(raw,model,idpub,hint)
  raw=type(raw)=='table' and raw or {}
  idpub=type(idpub)=='table' and idpub or {}
  hint=type(hint)=='table' and hint or {}
  local wg=M.parse_wg_dump(raw.wg)
  local addr=M.parse_addr(raw.addr)
  local routes,holes,foreign=M.parse_routes(raw.routes)
  local marks={}
  for _,c in ipairs(model.channels or {}) do if type(c.mark)=='string' then marks[#marks+1]=c.mark end end
  local rules,frules=M.split_rules(raw.rules,marks)  -- a13-137 C6/C7 (see py)
  local meta
  if raw.nft~=nil then meta=M.nft_meta(raw.nft) end  -- a72c B5: the plain text listing (or the JSON of the earlier stages)
  local ipt=nil
  if raw.ipt~=nil then
    ipt=M.ipt_meta(raw.ipt)
    if ipt==nil then return {code=C('OWN-STATE-UNKNOWN'),observed=nil,handshakes={},leak_packets=nil} end
  end
  if meta~=nil and ipt~=nil then  -- a72c B7: the nat part lives in iptables - meta is the union of both parts
    local m2={}
    for k,v in pairs(meta) do m2[k]=v end
    m2.dns=ipt.dns;m2.masq=ipt.masq;m2.carry_dns=ipt.carry_dns  -- a12-107
    meta=m2
  end
  if wg==nil or addr==nil or routes==nil or rules==nil or (raw.nft~=nil and meta==nil) then
    return {code=C('OWN-STATE-UNKNOWN'),observed=nil,handshakes={},leak_packets=nil}
  end
  local ids={}
  for k in pairs(idpub) do ids[#ids+1]=k end
  table.sort(ids)
  local by_pub={}
  for i=1,#ids do by_pub[idpub[ids[i]]]=ids[i] end   -- like Python's dict comprehension: the last id in sorted order wins
  local devs={}
  for d in pairs(addr) do devs[#devs+1]=d end
  table.sort(devs)
  local links,peers,hs,xfer={},{},{},{}
  for _,dev in ipairs(devs) do
    local a=addr[dev]
    local w=wg[dev]
    links[#links+1]={dev=dev,identity=(w and w.pub) and by_pub[w.pub] or nil,address=a.address,mtu=a.mtu,up=a.up}
    for _,p in ipairs(w and w.peers or {}) do
      hs[dev]=hs[dev] or {}
      hs[dev][p.pub]=p.handshake
      xfer[dev]=xfer[dev] or {}
      xfer[dev][p.pub]={p.rx,p.tx}  -- stage A (№1/R1): passive liveness
      local host=p.host
      for _,h in ipairs(type(hint.peers)=='table' and hint.peers or {}) do
        if type(h)=='table' and h.dev==dev and h.pub==p.pub and h.port==p.port then host=h.host;break end
      end
      local s=server_of(model,p.pub,host,p.port)
      peers[#peers+1]={dev=dev,server=s and s.id or nil,pub=p.pub,host=host,port=p.port,keepalive=p.keepalive,
        psk=p.psk,allowed=p.allowed}
    end
  end
  local nft,leak=nil,nil
  -- a72d O1/O2 (python twin): the content of the filter / raw chains must be the one the kernel table asks for, or the text is not
  -- recognised (observed nft nil) and the next plan writes the iptables part again
  local ipt_ok=true
  if ipt~=nil then
    local want={};local seen={}
    if meta~=nil then
      for _,d in ipairs(meta.owned or {}) do if not seen[d] then seen[d]=true;want[#want+1]=d end end
      for _,d in ipairs(meta['local'] or {}) do if not seen[d] then seen[d]=true;want[#want+1]=d end end
      table.sort(want)
    end
    ipt_ok=ipt.hooked and meta~=nil and same(ipt.fwd,want) and (ipt.raw_dns==(ipt.dns~=nil))
    if ipt_ok then  -- a12-107: every carried network reaches every owned tunnel both ways; its raw DNS accept = its redirect (see py)
      local cw,os_={},{}
      for _,c in ipairs(meta.carry or {}) do for _,d in ipairs(meta.owned or {}) do if not os_[c..'>'..d] then os_[c..'>'..d]=true;cw[#cw+1]=c..'>'..d end end end
      table.sort(cw)
      ipt_ok=same(ipt.carry_fwd,cw) and same(ipt.carry_raw,ipt.carry_dns) and same(ipt.carry_in,ipt.carry_dns)  -- critic 107 HIGH-2
    end
    ipt_ok=ipt_ok and true or false
  end
  if meta~=nil then
    leak=meta.leak_packets
    for _,t in ipairs(type(hint.nft_texts)=='table' and hint.nft_texts or {}) do
      local mt=M.nft_meta_text(t)
      if mt~=nil and ipt_ok and meta.leak and same(mt.owned,meta.owned) and same(mt.lanes,meta.lanes)
        and same(mt['local'],meta['local']) and mt.dns==meta.dns and same(mt.sports,meta.sports) and same(mt.marked,meta.marked)
        and same(mt.hosts,meta.hosts) and (meta.masq==nil or same(mt.masq,meta.masq))
        and (meta.spoof==nil or same(mt.spoof,meta.spoof)) and (meta.deny==nil or same(mt.deny,meta.deny))
        and (meta.carry==nil or same(mt.carry,meta.carry)) and (meta.carry_dns==nil or same(mt.carry_dns,meta.carry_dns))
        and (meta.fsec==nil or same(mt.fsec,meta.fsec)) then nft=t;break end
    end
  end
  local observed={links=links,peers=peers,routes=routes,blackholes=holes,rules=rules,nft=nft,nft_present=meta~=nil}
  -- a13-137 R12 (Codex 6.3 r12 CRITICAL): the forward chain's security signature must be one of the texts we wrote (see py)
  local sec_bad=false
  if meta~=nil and meta.fsec~=nil then
    local any,hit=false,false
    for _,t in ipairs(type(hint.sec_texts)=='table' and hint.sec_texts or (type(hint.nft_texts)=='table' and hint.nft_texts or {})) do
      local mt=M.nft_meta_text(t)  -- R13: only the texts that may vouch (see py)
      if mt~=nil then any=true;if same(mt.fsec,meta.fsec) then hit=true end end
    end
    sec_bad=any and not hit
  end
  if meta~=nil and (M.nft_guard(raw.nft)==false or sec_bad) then observed.nft_broken=true;observed.nft=nil end  -- a13-137 C2 + F1 (see py)
  if ipt~=nil then observed.ipt_present=ipt.present;observed.ipt_hooked=ipt.hooked and ipt_ok end  -- a72c B7: only under the iptables backend
  local out={code=C('OWN-PLAN-NOOP'),observed=observed,
    handshakes=hs,transfer=xfer,foreign_routes=foreign,leak_packets=leak}
  if #frules>0 then out.foreign_rules=frules end  -- a13-137 C6/C7 (VPN-OWN-711)
  return out
end

-- stage A: `wg show all transfer` (dev pub rx tx) -> the peer's received bytes, nil = absent/unreadable
function M.rx_of(text,dev,pub)
  if type(text)~='string' then return nil end
  for _,line in ipairs(split(text,'\n')) do
    local f=split(line,'\t')
    if #f==4 and f[1]==dev and f[2]==pub then return wg_bytes(f[3]) end  -- 136: uint64 like the dump
  end
  return nil
end

function M.handshake_of(text,dev,pub)
  if type(text)~='string' then return nil end
  for _,line in ipairs(split(text,'\n')) do
    local f=split(line,'\t')
    if #f==2 and f[1]==pub then return int(f[2]) end
    if #f==9 and f[1]==dev and f[2]==pub then return int(f[6]) end
  end
  return nil
end

return M
