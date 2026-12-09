-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- plain_lanes.lua: Lua 5.1 twin of plain_lanes.py (R31 part B; shared cases router/tests/plain_lanes_cases.json).
-- Pure, no I/O. Same integer arithmetic, plain string scans, byte-wise sorts. None -> nil (top level) / canon.null (inside containers).
-- Plain Linux/OpenWrt mode (owner 09.11.2026): off by default, never on GL.iNet firmware; developed and verified only in
-- emulation, not tested on a real router. Fixes of 12.11.2026 as in the Python twin (lan_ifs/wan_ifs, accept_residual, DYN_SETS).
local canon=require('canon')
local NULL=canon.null
local M={}
local function A(t) return canon.array(t or {}) end
local function O(t) return canon.object(t or {}) end
local LANE_CAP,CHAN_CAP,LANE_MASK,CHAN_MASK=32,127,16711680,2130706432
local LANE_MASK_HEX,CHAN_MASK_HEX,KEEP_HEX='0x00ff0000','0x7f000000','0x8000ffff'
local TABLE_LANE,TABLE_CHAN,PRIO_LANE,PRIO_CHAN,PORT_BASE=20100,20200,8000,9000,5300
local BH_METRIC,RT_METRIC,MAX_ITEMS=65000,10,256
local CANARY='use-application-dns.net'
local INV,LIMIT,UNAV,NOSRV,V6,CONFLICT='PLAIN-LANE-INVALID','PLAIN-LANE-LIMIT','PLAIN-DNS-UNAVAILABLE','PLAIN-LANE-NO-SERVER','PLAIN-LANE-V6-UNSAFE','PLAIN-TABLE-CONFLICT'
local BESTEFFORT='PLAIN-DOH-BESTEFFORT'
local DIGITS,HEX,LOWER,UPPER='0123456789','0123456789abcdef','abcdefghijklmnopqrstuvwxyz','ABCDEFGHIJKLMNOPQRSTUVWXYZ'
local KINDS={'all','devices','dest','vlan'}
local CHARACTERS={'stable','normal','fast'}
local DNS_MODES={'strict','relaxed'}
local PROTOCOLS={'wireguard','openvpn'}
local FIELDS={all={ifaces=true},vlan={ifaces=true},devices={macs=true,ips=true,cidrs=true},dest={ips=true,cidrs=true,domainsets=true}}
local RULE_KIND={all='all',devices='devices',dest='targets',vlan='vlan'}
local SET_SPECS={devs={'ifname',''},['if']={'ifname',''},mac={'ether_addr',''},src4={'ipv4_addr','interval'},src6={'ipv6_addr','interval'},dst4_net={'ipv4_addr','interval'},dst6_net={'ipv6_addr','interval'},dst4_dom={'ipv4_addr',''},dst6_dom={'ipv6_addr',''},dns4={'ipv4_addr',''},dns6={'ipv6_addr',''}}
local DYN_SETS={dst4_dom=true,dst6_dom=true}
local SET_ORDER={'devs','if','mac','src4','src6','dst4_net','dst6_net','dst4_dom','dst6_dom','dns4','dns6'}
M.SCHEMA=1;M.LANE_CAP=LANE_CAP;M.CHAN_CAP=CHAN_CAP;M.LANE_MASK=LANE_MASK;M.CHAN_MASK=CHAN_MASK;M.LANE_MASK_HEX=LANE_MASK_HEX;M.CHAN_MASK_HEX=CHAN_MASK_HEX;M.KEEP_HEX=KEEP_HEX
M.TABLE_LANE=TABLE_LANE;M.TABLE_CHAN=TABLE_CHAN;M.PRIO_LANE=PRIO_LANE;M.PRIO_CHAN=PRIO_CHAN;M.PORT_BASE=PORT_BASE;M.BH_METRIC=BH_METRIC;M.RT_METRIC=RT_METRIC;M.MAX_ITEMS=MAX_ITEMS
M.CANARY=CANARY;M.BESTEFFORT=BESTEFFORT;M.DYN_SETS=DYN_SETS;M.INV=INV;M.LIMIT=LIMIT;M.UNAV=UNAV;M.NOSRV=NOSRV;M.V6=V6;M.CONFLICT=CONFLICT;M.DIGITS=DIGITS;M.HEX=HEX;M.LOWER=LOWER;M.UPPER=UPPER
M.KINDS=KINDS;M.CHARACTERS=CHARACTERS;M.DNS_MODES=DNS_MODES;M.PROTOCOLS=PROTOCOLS;M.SET_SPECS=SET_SPECS;M.SET_ORDER=SET_ORDER;M.CLIENT_KINDS={'all','devices','vlan'}

-- ---- generic helpers (type tests mirror Python type(x) is dict/list/int/str) ----
local function istable(v) return type(v)=='table' and v~=NULL and not canon.is_float(v) end
local function is_float(v) return type(v)=='table' and v~=NULL and not not canon.is_float(v) end
local function is_dict(v) return istable(v) and not canon.is_array(v) and (canon.is_object(v) or (next(v)~=nil and v[1]==nil)) end
local function is_list(v) return istable(v) and not canon.is_object(v) and (canon.is_array(v) or next(v)==nil or v[1]~=nil) end
local function get(t,k) if is_dict(t) then local v=t[k];if v==NULL then return nil end;return v end;return nil end
local function isint(v) return type(v)=='number' and v==v and v%1==0 and v<1e15 and v>-1e15 end
local function istr(v) return string.format('%.0f',v+0) end
local function find0(s,t,from) local p=string.find(s,t,(from or 0)+1,true);if p then return p-1 end;return -1 end
local function pyfloat(x)
  if x~=x then return 'nan' end
  if x==math.huge then return 'inf' end;if x==-math.huge then return '-inf' end
  local s
  for p=1,17 do s=string.format('%.'..p..'g',x);if tonumber(s)==x then break end end
  if not string.find(s,'[%.eni]') then s=s..'.0' end
  return s
end
local function pystr(v)
  if v==nil or v==NULL then return 'None' end
  local t=type(v)
  if t=='string' then return v end
  if t=='boolean' then if v then return 'True' end;return 'False' end
  if t=='number' then if isint(v) then return istr(v) end;return pyfloat(v) end
  if is_float(v) then return pyfloat(canon.number(v)) end
  return '?'
end
local function truthy(v)
  if v==nil or v==NULL or v==false or v==0 or v=='' then return false end
  if is_float(v) then return canon.number(v)~=0 end
  if is_list(v) then return #v>0 end
  if is_dict(v) then for k in pairs(v) do if type(k)=='string' then return true end end;return false end
  return true
end
local function member(t,v) for i=1,#t do if t[i]==v then return true end end;return false end
local function cat(a,b)
  local o={}
  if is_list(a) then for i=1,#a do o[#o+1]=a[i] end end
  if is_list(b) then for i=1,#b do o[#o+1]=b[i] end end
  return A(o)
end
local function slt(a,b)
  local n=#a;if #b<n then n=#b end
  for i=1,n do local x,y=string.byte(a,i),string.byte(b,i);if x~=y then return x<y end end
  return #a<#b
end
local function glt(a,b)
  if type(a)=='number' and type(b)=='number' then return a<b end
  if type(a)=='string' and type(b)=='string' then return slt(a,b) end
  return slt(pystr(a),pystr(b))
end
local function sorted(t) local o={};for i=1,#t do o[i]=t[i] end;table.sort(o,glt);return A(o) end
local function sorted_set(t)
  local seen,o={},{}
  for i=1,#t do local x=t[i];if not seen[x] then seen[x]=true;o[#o+1]=x end end
  table.sort(o,glt);return A(o)
end
local function split(s,sep)
  local out,cur={},''
  for i=1,#s do local ch=string.sub(s,i,i);if ch==sep then out[#out+1]=cur;cur='' else cur=cur..ch end end
  out[#out+1]=cur
  return out
end
local function all_in(s,chars)
  if s=='' then return false end
  for i=1,#s do if not string.find(chars,string.sub(s,i,i),1,true) then return false end end
  return true
end
local function lower(s)
  local o={}
  for i=1,#s do local b=string.byte(s,i);if b>=65 and b<=90 then b=b+32 end;o[i]=string.char(b) end
  return table.concat(o)
end
local function ulen(s) local n=0;for i=1,#s do local b=string.byte(s,i);if b<128 or b>=192 then n=n+1 end end;return n end
local function uint(s,maxlen)
  if type(s)~='string' or not all_in(s,DIGITS) or #s>maxlen then return nil end
  if #s>1 and string.sub(s,1,1)=='0' then return nil end
  return tonumber(s)
end
local function parse_hex(s)
  if type(s)~='string' then return nil end
  local h=string.sub(s,1,2)
  if h=='0x' or h=='0X' then s=string.sub(s,3) end
  s=lower(s)
  if not all_in(s,HEX) or #s>8 then return nil end
  local v=0
  for i=1,#s do v=v*16+(string.find(HEX,string.sub(s,i,i),1,true)-1) end
  return v
end
local function num(v)
  if isint(v) then return v end
  if type(v)=='string' then return uint(v,9) end
  return nil
end
local function word(s) return type(s)=='string' and #s>=1 and #s<=32 and all_in(s,LOWER..DIGITS..'_-') end
local function is_ipv4(s)
  if type(s)~='string' then return false end
  local parts=split(s,'.')
  if #parts~=4 then return false end
  for i=1,4 do local v=uint(parts[i],3);if v==nil or v>255 then return false end end
  return true
end
local function is_ipv6(s)
  if type(s)~='string' or #s<2 or #s>39 then return false end
  s=lower(s)
  local p=string.find(s,'::',1,true)
  local groups={}
  if p then
    if string.find(s,'::',p+1,true) then return false end
    local head=string.sub(s,1,p-1);local tail=string.sub(s,p+2)
    if head~='' then for _,g in ipairs(split(head,':')) do groups[#groups+1]=g end end
    if tail~='' then for _,g in ipairs(split(tail,':')) do groups[#groups+1]=g end end
    if #groups>7 then return false end
  else
    groups=split(s,':')
    if #groups~=8 then return false end
  end
  for i=1,#groups do local g=groups[i];if not (#g>=1 and #g<=4 and all_in(g,HEX)) then return false end end
  return true
end
local function ip_family(s) if is_ipv4(s) then return 4 end;if is_ipv6(s) then return 6 end;return nil end
local function is_mac(s)
  if type(s)~='string' then return false end
  local parts=split(lower(s),':')
  if #parts~=6 then return false end
  for i=1,6 do local p=parts[i];if #p~=2 or not all_in(p,HEX) then return false end end
  return true
end
local function is_domain(s)
  if type(s)~='string' or #s<3 or #s>253 then return false end
  local labels=split(s,'.')
  if #labels<2 then return false end
  for _,lab in ipairs(labels) do
    if #lab<1 or #lab>63 or not all_in(lab,LOWER..DIGITS..'-') then return false end
    if string.sub(lab,1,1)=='-' or string.sub(lab,-1)=='-' then return false end
  end
  return true
end
local function is_ifname(s) return type(s)=='string' and #s>=1 and #s<=15 and all_in(s,LOWER..UPPER..DIGITS..'_.-') and string.sub(s,1,1)~='-' end
local function net_family(s)
  if type(s)~='string' then return nil end
  local i=find0(s,'/')
  local a=s;if i>=0 then a=string.sub(s,1,i) end
  if is_ipv4(a) then return 4 end
  if is_ipv6(a) then return 6 end
  return nil
end

-- ---- prefixes (16-bit groups) ----
local function groups_of(addr,fam)
  if fam==4 then
    local o=split(addr,'.')
    return {tonumber(o[1])*256+tonumber(o[2]),tonumber(o[3])*256+tonumber(o[4])}
  end
  local i=string.find(addr,'::',1,true)
  local parts
  if i then
    local h=string.sub(addr,1,i-1);local t=string.sub(addr,i+2)
    local head,tail={},{}
    if h~='' then head=split(h,':') end
    if t~='' then tail=split(t,':') end
    parts={}
    for _,g in ipairs(head) do parts[#parts+1]=g end
    for _=1,8-#head-#tail do parts[#parts+1]='0' end
    for _,g in ipairs(tail) do parts[#parts+1]=g end
  else parts=split(addr,':') end
  local out={}
  for k,g in ipairs(parts) do out[k]=parse_hex(g) end
  return out
end
local function prefix(s,fam)
  local i=find0(s,'/')
  local bits=32;if fam~=4 then bits=128 end
  local addr=s;local n=bits
  if i>=0 then addr=string.sub(s,1,i);n=uint(string.sub(s,i+2),3) end
  if n==nil or n<1 or n>bits then return nil end
  if fam==4 then if not is_ipv4(addr) then return nil end elseif not is_ipv6(addr) then return nil end
  local g=groups_of(lower(addr),fam)
  for x=0,#g-1 do
    local kept=math.min(math.max(n-16*x,0),16)
    if g[x+1]%(2^(16-kept))~=0 then return nil end
  end
  return {g=g,n=n}
end
local function overlap(a,b)
  local m=math.min(a.n,b.n)
  for x=0,#a.g-1 do
    local kept=math.min(math.max(m-16*x,0),16)
    local d=2^(16-kept)
    if math.floor(a.g[x+1]/d)~=math.floor(b.g[x+1]/d) then return false end
  end
  return true
end
local function norm_nets(items,fam)
  local bits=32;if fam~=4 then bits=128 end
  local seen,pf,keys={},{},{}
  for _,s in ipairs(items) do
    local p=prefix(s,fam)
    if p==nil then return nil end
    local e=s
    local i=find0(s,'/')
    if p.n==bits and i>=0 then e=string.sub(s,1,i) end
    if not seen[e] then seen[e]=true;pf[#pf+1]=p;keys[#keys+1]=e end
  end
  for i=1,#pf do for j=i+1,#pf do if overlap(pf[i],pf[j]) then return nil end end end
  table.sort(keys,slt)
  if #keys>MAX_ITEMS then return nil end
  return A(keys)
end
local function split_nets(items)
  local v4,v6={},{}
  for _,s in ipairs(items) do
    local f=net_family(s)
    if f==4 then v4[#v4+1]=s elseif f==6 then v6[#v6+1]=s else return nil end
  end
  return v4,v6
end
local function hexs(v)
  if v==0 then return '0' end
  local o=''
  while v>0 do local d=v%16;o=string.sub(HEX,d+1,d+1)..o;v=(v-d)/16 end
  return o
end
local function elem_key(e)
  if type(e)~='string' then return '' end
  local i=find0(e,'/')
  local a=e;local tail=''
  if i>=0 then a=string.sub(e,1,i);tail=string.sub(e,i+1) end
  if is_ipv6(a) then
    local parts={}
    for _,g in ipairs(groups_of(lower(a),6)) do parts[#parts+1]=hexs(g) end
    return table.concat(parts,':')..tail
  end
  return lower(e)
end

-- ---- marks, tables, priorities ----
local function hex8(v)
  local neg=v<0
  local d=hexs(neg and -v or v)
  local w=8;if neg then w=7 end
  if #d<w then d=string.rep('0',w-#d)..d end
  return '0x'..(neg and '-' or '')..d
end
local function fdiv(a,b) return math.floor(a/b) end
local function lane_num(id)
  if type(id)~='string' or string.sub(id,1,1)~='L' then return nil end
  local n=uint(string.sub(id,2),3)
  if n~=nil and n>=1 and n<=LANE_CAP then return n end
  return nil
end
local function lane_mark(n) if isint(n) and n>=1 and n<=127 then return n*65536 end;return nil end
local function chan_mark(k) if isint(k) and k>=1 and k<=CHAN_CAP then return k*16777216 end;return nil end
local function lane_field(m) return fdiv(m,65536)%256 end
local function chan_field(m) return fdiv(m,16777216)%128 end
local function low_bits(m) return m%65536 end
local function top_bit(m) return fdiv(m,2147483648)%2 end
local function lane_mark_ok(m)
  return isint(m) and m>0 and m<4294967296 and top_bit(m)==0 and chan_field(m)==0 and low_bits(m)==0 and lane_field(m)>=1 and lane_field(m)<=127
end
local function chan_mark_ok(m)
  return isint(m) and m>0 and m<4294967296 and top_bit(m)==0 and lane_field(m)==0 and low_bits(m)==0 and chan_field(m)>=1 and chan_field(m)<=CHAN_CAP
end
local function alloc_ok(lane_marks,chan_marks)
  local seen={}
  for _,m in ipairs(lane_marks) do if not lane_mark_ok(m) or seen[m] then return false end;seen[m]=true end
  for _,m in ipairs(chan_marks) do if not chan_mark_ok(m) or seen[m] then return false end;seen[m]=true end
  return true
end
local function lane_table(n) return TABLE_LANE+n end
local function lane_prio(n) return PRIO_LANE+n-1 end
local function chan_table(k) return TABLE_CHAN+k end
local function chan_prio(k) return PRIO_CHAN+k-1 end
local function dns_port(n) return PORT_BASE+n end

-- ---- conflicts ----
local function parse_fwmark(s)
  if type(s)~='string' then return nil end
  local i=find0(s,'/')
  local a=s;local mk=4294967295
  if i>=0 then a=string.sub(s,1,i);mk=parse_hex(string.sub(s,i+2)) end
  local v=parse_hex(a)
  if v==nil or mk==nil then return nil end
  return {v,mk}
end
local function rule_fwmark(r)
  if not is_dict(r) then return nil end
  local s=get(r,'fwmark');local mk=get(r,'fwmask')
  if type(s)=='string' and type(mk)=='string' and find0(s,'/')<0 then s=s..'/'..mk end
  return parse_fwmark(s)
end
local function in_range(v,lo,hi) return isint(v) and v>=lo and v<=hi end
local function mask_touches(mk) return fdiv(mk,65536)%32768~=0 end
local function own_rule(prio,tbl,mark,mask,specs)
  for _,s in ipairs(specs) do if s.prio==prio and s.table==tbl and s.mark==mark and s.mask==mask then return true end end
  return false
end
local function foreign_rule(r,specs)
  if not is_dict(r) then return nil end
  local prio=num(get(r,'priority'));local tbl=num(get(r,'table'))
  local mk=rule_fwmark(r)
  if mk~=nil and own_rule(prio,tbl,mk[1],mk[2],specs) then return nil end
  if in_range(prio,8000,8099) or in_range(prio,9000,9199) then return 'priority' end
  if in_range(tbl,TABLE_LANE,TABLE_CHAN+CHAN_CAP) then return 'table' end
  if mk~=nil and mask_touches(mk[2]) then
    if mk[2]==4294967295 and not mask_touches(mk[1]) then return nil end
    return 'mask'
  end
  return nil
end
local function conflict(part) return O({code=CONFLICT,lane=NULL,part=part}) end
local function check_conflicts(lanes,chans,rules,routes,masks)
  local specs,tables={},{}
  for _,p in ipairs(lanes) do specs[#specs+1]={prio=p.prio,table=p.table,mark=p.mark,mask=LANE_MASK};tables[p.table]=true end
  for _,k in ipairs(chans) do specs[#specs+1]={prio=chan_prio(k),table=chan_table(k),mark=chan_mark(k),mask=CHAN_MASK};tables[chan_table(k)]=true end
  if not is_dict(masks) then masks={} end
  local keys={}
  for k in pairs(masks) do if type(k)=='string' then keys[#keys+1]=k end end
  table.sort(keys,slt)
  for _,key in ipairs(keys) do
    local v=parse_hex(masks[key])
    if v~=nil and mask_touches(v) then return conflict('mask:'..key) end
  end
  if is_list(rules) then for _,r in ipairs(rules) do
    local why=foreign_rule(r,specs)
    if why~=nil then return conflict(why) end
  end end
  if is_list(routes) then for _,r in ipairs(routes) do
    local tbl=nil;if is_dict(r) then tbl=num(get(r,'table')) end
    if in_range(tbl,TABLE_LANE,TABLE_CHAN+CHAN_CAP) and not tables[tbl] then return conflict('table') end
  end end
  return nil
end
-- a12-70 item 10: twin of plain_lanes.pbr_conflict (OpenWrt pbr fw_mask overlaps our lane/channel mark bits)
local PBR_CONFLICT,PBR_DEFAULT_MASK='LANES-PBR-CONFLICT','0x00ff0000'
local UCI_ON={'1','on','yes','true','enabled'}
local UCI_OFF={'0','off','no','false','disabled'}
local function strip(s) return (string.gsub(string.gsub(s,'^%s+',''),'%s+$','')) end
local function pbr_conflict(info)
  if not is_dict(info) or get(info,'installed')~=true then return nil end
  local en=get(info,'enabled')
  if type(en)=='string' then en=lower(strip(en)) else en='' end
  if get(info,'running')~=true then  -- Nano 4e52c176 X1: a live pbr counts whatever enabled/boot say
    if member(UCI_OFF,en) then return nil end
    if not member(UCI_ON,en) and get(info,'boot')~=true then return nil end
  end
  local raw=get(info,'fw_mask')
  if type(raw)=='string' then raw=strip(raw) else raw='' end
  if raw=='' then raw=PBR_DEFAULT_MASK end
  local v=parse_hex(raw)
  if v~=nil and not mask_touches(v) then return nil end
  return O({code=PBR_CONFLICT,lane=NULL,part='mask:pbr',mask=v~=nil and hex8(v) or NULL})
end

-- ---- validation ----
local function _err(code,lane_id,part) if lane_id==nil then lane_id=NULL end;return O({code=code,lane=lane_id,part=part}) end
local function strs(v)
  if v==nil or v==NULL then return A() end
  if not is_list(v) or #v>MAX_ITEMS then return nil end
  local out={}
  for i=1,#v do
    if type(v[i])~='string' then return nil end
    out[i]=lower(v[i])
  end
  return A(out)
end
local function ifnames(v)
  if v==nil or v==NULL then return A() end
  if not is_list(v) or #v>MAX_ITEMS then return nil end
  for i=1,#v do if not is_ifname(v[i]) then return nil end end
  return sorted_set(v)
end
local function selector(sel,kind,lid,nctx)
  for _,key in ipairs({'macs','ips','cidrs','domainsets','ifaces'}) do
    local v=get(sel,key)
    if v~=nil and not (is_list(v) and #v==0) and not FIELDS[kind][key] then return nil,_err(INV,lid,'selector.'..key) end
  end
  local fl={ifaces=A(),macs=A(),src4=A(),src6=A(),net4=A(),net6=A(),doms=A()}
  if kind=='all' or kind=='vlan' then
    local v=get(sel,'ifaces')
    if v==nil and kind=='all' then fl.ifaces=nctx.lan_ifs;return fl,nil end
    local ifs=ifnames(v)
    if ifs==nil or #ifs==0 then return nil,_err(INV,lid,'selector.ifaces') end
    fl.ifaces=ifs
    return fl,nil
  end
  local ips=strs(get(sel,'ips'));local cidrs=strs(get(sel,'cidrs'))
  if ips==nil or cidrs==nil then return nil,_err(INV,lid,'selector') end
  local v4,v6=split_nets(cat(ips,cidrs))
  if v4==nil then return nil,_err(INV,lid,'selector.ips') end
  local a=norm_nets(v4,4);local b=norm_nets(v6,6)
  if a==nil or b==nil then return nil,_err(INV,lid,'selector.cidrs') end
  if kind=='devices' then
    local macs=strs(get(sel,'macs'))
    if macs==nil then return nil,_err(INV,lid,'selector.macs') end
    if #macs==0 then
      local code=INV;if #ips>0 or #cidrs>0 then code=V6 end
      return nil,_err(code,lid,'selector.macs')
    end
    for _,x in ipairs(macs) do if not is_mac(x) then return nil,_err(INV,lid,'selector.macs') end end
    fl.macs=sorted_set(macs);fl.src4=a;fl.src6=b
    return fl,nil
  end
  local doms=strs(get(sel,'domainsets'))
  if doms==nil then return nil,_err(INV,lid,'selector.domainsets') end
  for _,d in ipairs(doms) do if not is_domain(d) then return nil,_err(INV,lid,'selector.domainsets') end end
  if #a==0 and #b==0 and #doms==0 then return nil,_err(INV,lid,'selector') end
  fl.net4=a;fl.net6=b;fl.doms=sorted_set(doms)
  return fl,nil
end
local function server_dev(server)
  if not is_dict(server) then return nil end
  local d=get(server,'device')
  if d==nil then if get(server,'protocol')=='wireguard' then d=get(server,'iface') else d=get(server,'instance') end end
  if is_ifname(d) then return d end
  return nil
end
local function server_iface(server)
  if not is_dict(server) then return nil end
  local d=get(server,'iface')
  if d==nil then d=server_dev(server) end
  if is_ifname(d) then return d end
  return nil
end
local function chain(lane,servers,lid)
  local ch=get(lane,'chain')
  if not is_dict(ch) then return nil,nil,_err(NOSRV,lid,'chain') end
  local rows,devs={},{}
  for _,key in ipairs({'p1','p2'}) do
    local part=get(ch,key)
    if part~=nil then
      local prot=nil;if is_dict(part) then prot=get(part,'protocol') end
      if not is_dict(part) or not (prot=='wireguard' or prot=='openvpn') or not is_list(get(part,'servers')) then return nil,nil,_err(INV,lid,'chain.'..key) end
      local sl=get(part,'servers')
      for _,sid in ipairs(sl) do
        local sv=nil
        if type(sid)=='string' then sv=get(servers,sid) end
        if not is_dict(sv) or get(sv,'protocol')~=prot then return nil,nil,_err(NOSRV,lid,'chain.'..key) end
        local d=server_dev(sv)
        if d==nil then return nil,nil,_err(NOSRV,lid,'chain.'..key) end
        devs[#devs+1]=d
      end
      local cp={};for i=1,#sl do cp[i]=sl[i] end
      rows[#rows+1]=O({position=#rows+1,protocol=prot,servers=A(cp)})
    end
  end
  if #devs==0 then return nil,nil,_err(NOSRV,lid,'chain') end
  return A(rows),sorted_set(devs),nil
end
local function client(k) return k=='all' or k=='devices' or k=='vlan' end

function M.build_lane(lane,servers,nctx)
  if not is_dict(lane) then return nil,_err(INV,nil,'lane') end
  local lid=get(lane,'lane_id');local n=lane_num(lid)
  if n==nil then return nil,_err(INV,nil,'lane_id') end
  local character=lane['character'];if character==nil then character='normal' end
  if not member(CHARACTERS,character) then return nil,_err(INV,lid,'character') end
  local pr=lane['priority'];if pr==nil then pr=n end
  if not isint(pr) or pr<0 or pr>9999 then return nil,_err(INV,lid,'priority') end
  local mode=lane['dns_mode'];if mode==nil then mode='strict' end
  if not member(DNS_MODES,mode) then return nil,_err(INV,lid,'dns_mode') end
  local purpose=lane['purpose'];if purpose==nil then purpose='' end
  if type(purpose)~='string' or ulen(purpose)>64 then return nil,_err(INV,lid,'purpose') end
  local sel=get(lane,'selector')
  if not is_dict(sel) or not member(KINDS,get(sel,'kind')) then return nil,_err(INV,lid,'selector.kind') end
  local kind=get(sel,'kind')
  local fl,err=selector(sel,kind,lid,nctx)
  if err~=nil then return nil,err end
  if kind=='all' or kind=='vlan' then
    for _,i in ipairs(fl.ifaces) do
      if not member(nctx.lan_ifs,i) then return nil,_err(INV,lid,'selector.ifaces') end
    end
  end
  if #fl.doms>0 and lane['accept_residual']~=true then return nil,_err(BESTEFFORT,lid,'accept_residual') end
  local dns=get(lane,'dns')
  local res=A()
  if is_dict(dns) then res=strs(get(dns,'resolvers')) end
  if res==nil then return nil,_err(INV,lid,'dns.resolvers') end
  local d4,d6={},{}
  for _,r in ipairs(res) do
    local f=ip_family(r)
    if f==4 then d4[#d4+1]=r elseif f==6 then d6[#d6+1]=r else return nil,_err(INV,lid,'dns.resolvers') end
  end
  d4=sorted_set(d4);d6=sorted_set(d6)
  if (client(kind) or #fl.doms>0) and #d4==0 and #d6==0 then return nil,_err(UNAV,lid,'resolvers') end
  local zone='lan'
  if is_dict(dns) then zone=dns['zone'];if zone==nil then zone='lan' end end
  if not word(zone) then return nil,_err(INV,lid,'dns.zone') end
  local rows,devs,cerr=chain(lane,servers,lid)
  if cerr~=nil then return nil,cerr end
  for _,d in ipairs(devs) do
    if member(nctx.lan_ifs,d) or member(nctx.wan_ifs,d) then return nil,_err(INV,lid,'chain') end
  end
  local mk=lane_mark(n)
  return O({id=lid,n=n,kind=kind,priority=pr,character=character,purpose=purpose,dns_mode=mode,zone=zone,
    mark=mk,mark_hex=hex8(mk),table=lane_table(n),prio=lane_prio(n),port=dns_port(n),devs=devs,
    ifaces=fl.ifaces,macs=fl.macs,src4=fl.src4,src6=fl.src6,net4=fl.net4,net6=fl.net6,
    doms=fl.doms,dns4=d4,dns6=d6,chain=rows,best_effort=(kind=='dest' and #fl.doms>0)}),nil
end

function M.norm_ctx(ctx)
  if not is_dict(ctx) then ctx={} end
  local ifs=ifnames(ctx['lan_ifs'])
  if ifs==nil or #ifs==0 then return nil,_err(INV,nil,'lan_ifs') end
  local wan=ifnames(ctx['wan_ifs'])
  if wan==nil then return nil,_err(INV,nil,'wan_ifs') end
  for _,i in ipairs(ifs) do if member(wan,i) then return nil,_err(INV,nil,'lan_ifs') end end
  local caps=get(ctx,'caps');if not is_dict(caps) then caps={} end
  local out=O({lan_ifs=ifs,wan_ifs=wan,caps=caps})
  for _,spec in ipairs({{'doh4',4},{'doh6',6}}) do
    local v=strs(ctx[spec[1]])
    if v~=nil then v=norm_nets(v,spec[2]) end
    if v==nil then return nil,_err(INV,nil,spec[1]) end
    out[spec[1]]=v
  end
  local ch=ctx['chans']
  if ch==nil or ch==NULL then ch={} end
  if not (is_list(ch) or (type(ch)=='table' and ch~=NULL and next(ch)==nil)) or #ch>CHAN_CAP then return nil,_err(INV,nil,'chans') end
  for _,k in ipairs(ch) do if chan_mark(k)==nil then return nil,_err(INV,nil,'chans') end end
  out.chans=sorted_set(ch)
  local up=strs(ctx['main_upstreams'])
  if up==nil then return nil,_err(INV,nil,'main_upstreams') end
  out.main_upstreams=up
  return out,nil
end

local function strict_doh(ps)
  for _,p in ipairs(ps) do if #p.doms>0 and p.dns_mode=='strict' then return true end end
  return false
end

function M.check_dns(ps,nctx)
  local caps=nctx.caps;local used={}
  for _,a in ipairs(nctx.main_upstreams) do used[a]='main' end
  for _,p in ipairs(ps) do
    local need={}
    if client(p.kind) then need={'multi_instance','nat_redirect','zone'} end
    if #p.doms>0 then for _,c in ipairs({'nftset','nat_redirect','zone'}) do need[#need+1]=c end end
    for _,c in ipairs(need) do if caps[c]~=true then return _err(UNAV,p.id,c) end end
    for _,r in ipairs(cat(p.dns4,p.dns6)) do
      if used[r]~=nil then return _err(UNAV,p.id,'resolvers') end
      used[r]=p.id
    end
  end
  if strict_doh(ps) and #nctx.doh4==0 and #nctx.doh6==0 then return _err(UNAV,nil,'doh_list') end
  return nil
end

function M.build(lanes,servers,ctx)
  local nctx,err=M.norm_ctx(ctx)
  if err~=nil then return nil,err end
  if not is_list(lanes) or #lanes>LANE_CAP then return nil,_err(LIMIT,nil,'lanes') end
  if not is_dict(servers) then servers={} end
  local out,seen,dom={},{},{}
  for _,lane in ipairs(lanes) do
    local p,e=M.build_lane(lane,servers,nctx)
    if e~=nil then return nil,e end
    if seen[p.n] then return nil,_err(INV,p.id,'lane_id') end
    seen[p.n]=true
    for _,d in ipairs(p.doms) do
      if dom[d] then return nil,_err(INV,p.id,'selector.domainsets') end
      dom[d]=true
    end
    out[#out+1]=p
  end
  table.sort(out,function(a,b) if a.priority~=b.priority then return a.priority<b.priority end;return a.n<b.n end)
  local e2=M.check_dns(out,nctx)
  if e2~=nil then return nil,e2 end
  local domain=false
  for _,p in ipairs(out) do if #p.doms>0 then domain=true end end
  return O({lanes=A(out),lan_ifs=nctx.lan_ifs,wan_ifs=nctx.wan_ifs,doh4=nctx.doh4,doh6=nctx.doh6,chans=nctx.chans,strict=strict_doh(out),domain=domain}),nil
end

-- ---- selector expressions and sets ----
local function sel_exprs(p)
  local n=istr(p.n);local k=p.kind;local out={}
  if k=='all' or k=='vlan' then out[#out+1]='iifname @L'..n..'_if'
  elseif k=='devices' then
    out[#out+1]='ether saddr @L'..n..'_mac'
    if #p.src4>0 then out[#out+1]='ip saddr @L'..n..'_src4' end
    if #p.src6>0 then out[#out+1]='ip6 saddr @L'..n..'_src6' end
  else
    if #p.net4>0 then out[#out+1]='ip daddr @L'..n..'_dst4_net' end
    if #p.net6>0 then out[#out+1]='ip6 daddr @L'..n..'_dst6_net' end
    if #p.doms>0 then
      out[#out+1]='ip daddr @L'..n..'_dst4_dom'
      out[#out+1]='ip6 daddr @L'..n..'_dst6_dom'
    end
  end
  return A(out)
end
local function lane_set_elems(p)
  local out={devs=p.devs};local k=p.kind
  if k=='all' or k=='vlan' then out['if']=p.ifaces end
  if k=='devices' then out.mac=p.macs;out.src4=p.src4;out.src6=p.src6 end
  if k=='dest' then
    out.dst4_net=p.net4;out.dst6_net=p.net6
    if #p.doms>0 then out.dst4_dom=A();out.dst6_dom=A() end
  end
  if #p.dns4>0 or #p.dns6>0 then out.dns4=p.dns4;out.dns6=p.dns6 end
  return out
end
local function lane_sets(p)
  local el=lane_set_elems(p);local out={}
  for _,suf in ipairs(SET_ORDER) do
    if el[suf]~=nil then
      out[#out+1]=O({name='L'..istr(p.n)..'_'..suf,type=SET_SPECS[suf][1],flags=SET_SPECS[suf][2],elems=el[suf],dyn=(DYN_SETS[suf]==true)})
    end
  end
  return A(out)
end

-- ---- DNS ----
local function copy(t) local o={};for i=1,#t do o[i]=t[i] end;return A(o) end
local function pair(k,v) return A({k,v}) end
local function argv(...) return A({...}) end
local function domain_entries(ps)
  local srv={}
  for _,p in ipairs(ps) do
    for _,d in ipairs(p.doms) do
      for _,r in ipairs(cat(p.dns4,p.dns6)) do srv[#srv+1]='/'..d..'/'..r end
    end
  end
  return A(srv)
end
local function ipset_sections(ps)
  local out={}
  for _,p in ipairs(ps) do
    if #p.doms>0 then
      local n=istr(p.n)
      for _,f in ipairs({4,6}) do
        local fs=istr(f)
        out[#out+1]=O({section='hs_L'..n..'_'..fs,type='ipset',options=A({pair('table','homensai'),pair('table_family','inet'),pair('family',fs)}),
          lists=A({pair('name',A({'L'..n..'_dst'..fs..'_dom'})),pair('domain',copy(p.doms))})})
      end
    end
  end
  return A(out)
end
M.ipset_sections=ipset_sections
function M.render_dns(m)
  local ps=m.lanes
  local srv=domain_entries(ps);local dom=#srv>0
  local inst={}
  for _,p in ipairs(ps) do
    if client(p.kind) then
      local n=istr(p.n)
      local opts=A({pair('port',istr(p.port)),pair('noresolv','1'),pair('nonwildcard','0'),pair('leasefile','/tmp/hs_L'..n..'.leases'),pair('cachesize','1000')})
      local lists={pair('server',cat(cat(p.dns4,p.dns6),srv))}
      if dom then lists[#lists+1]=pair('address',A({'/'..CANARY..'/'})) end
      inst[#inst+1]=O({section='hs_L'..n,type='dnsmasq',options=opts,lists=A(lists)})
    end
  end
  local main=O({lists=A()})
  if dom then main.lists=A({pair('server',copy(srv)),pair('address',A({'/'..CANARY..'/'}))}) end
  return O({instances=A(inst),ipsets=ipset_sections(ps),main=main})
end
function M.dns_flat(r)
  local out={}
  for _,i in ipairs(cat(r.instances,r.ipsets)) do
    for _,o in ipairs(i.options) do out[#out+1]=i.section..'.'..o[1]..'='..o[2] end
    for _,l in ipairs(i.lists) do for _,v in ipairs(l[2]) do out[#out+1]=i.section..'.'..l[1]..'+='..v end end
  end
  for _,l in ipairs(r.main.lists) do for _,v in ipairs(l[2]) do out[#out+1]='main.'..l[1]..'+='..v end end
  return sorted(out)
end
function M.dns_steps(new,old,main_section)
  if main_section==nil or main_section==NULL then main_section='@dnsmasq[0]' end
  local hasold=old~=nil and old~=NULL
  local olds,steps={},{}
  if hasold then for _,i in ipairs(cat(old.instances,old.ipsets)) do olds[#olds+1]=i.section end end
  for _,i in ipairs(cat(new.instances,new.ipsets)) do olds[#olds+1]=i.section end
  for _,sec in ipairs(sorted_set(olds)) do steps[#steps+1]=argv('uci','-q','delete','dhcp.'..sec) end
  for _,i in ipairs(cat(new.instances,new.ipsets)) do
    local x='dhcp.'..i.section
    steps[#steps+1]=argv('uci','set',x..'='..i.type)
    for _,o in ipairs(i.options) do steps[#steps+1]=argv('uci','set',x..'.'..o[1]..'='..o[2]) end
    for _,l in ipairs(i.lists) do for _,v in ipairs(l[2]) do steps[#steps+1]=argv('uci','add_list',x..'.'..l[1]..'='..v) end end
  end
  local mn='dhcp.'..main_section
  if hasold then
    for _,l in ipairs(old.main.lists) do for _,v in ipairs(l[2]) do steps[#steps+1]=argv('uci','-q','del_list',mn..'.'..l[1]..'='..v) end end
  end
  for _,l in ipairs(new.main.lists) do for _,v in ipairs(l[2]) do
    steps[#steps+1]=argv('uci','-q','del_list',mn..'.'..l[1]..'='..v)
    steps[#steps+1]=argv('uci','add_list',mn..'.'..l[1]..'='..v)
  end end
  steps[#steps+1]=argv('uci','commit','dhcp')
  return A(steps)
end
local function word_sec(s) return type(s)=='string' and #s>=1 and #s<=64 and all_in(s,LOWER..UPPER..DIGITS..'_') end
M.word_sec=word_sec
function M.dhcp_unpinned(sections)
  local main=nil;local names={}
  if is_list(sections) then for _,x in ipairs(sections) do
    if is_dict(x) and word_sec(get(x,'.name')) then
      local nm=get(x,'.name')
      if get(x,'.type')=='dnsmasq' and main==nil and string.sub(nm,1,3)~='hs_' then main=nm end
      if get(x,'.type')=='dhcp' and get(x,'instance')==nil then names[#names+1]=nm end
    end
  end end
  return main,sorted(names)
end
function M.pin_steps(names,main)
  if not word_sec(main) then return A() end
  local s={}
  for _,n in ipairs(names) do if word_sec(n) then s[#s+1]=argv('uci','set','dhcp.'..n..'.instance='..main) end end
  if #s>0 then s[#s+1]=argv('uci','commit','dhcp') end
  return A(s)
end
function M.unpin_steps(names)
  local s={}
  for _,n in ipairs(names) do if word_sec(n) then s[#s+1]=argv('uci','-q','delete','dhcp.'..n..'.instance') end end
  if #s>0 then s[#s+1]=argv('uci','commit','dhcp') end
  return A(s)
end

-- ---- uci / runtime steps ----
local function sec(name,typ,opts)
  local out={argv('uci','-q','delete',name),argv('uci','set',name..'='..typ)}
  for _,o in ipairs(opts) do out[#out+1]=argv('uci','set',name..'.'..o[1]..'='..o[2]) end
  return out
end
local function push(dst,src) for _,x in ipairs(src) do dst[#dst+1]=x end end
function M.route_steps(p)
  local n=istr(p.n);local t=istr(p.table);local mk=p.mark_hex..'/'..LANE_MASK_HEX;local pr=istr(p.prio)
  local s={}
  push(s,sec('network.hs_L'..n..'_bh4','route',{{'interface','loopback'},{'type','blackhole'},{'target','0.0.0.0/0'},{'table',t},{'metric',istr(BH_METRIC)}}))
  push(s,sec('network.hs_L'..n..'_bh6','route6',{{'interface','loopback'},{'type','blackhole'},{'target','::/0'},{'table',t},{'metric',istr(BH_METRIC)}}))
  push(s,sec('network.hs_L'..n..'_r4','rule',{{'mark',mk},{'lookup',t},{'priority',pr}}))
  push(s,sec('network.hs_L'..n..'_r6','rule6',{{'mark',mk},{'lookup',t},{'priority',pr}}))
  s[#s+1]=argv('uci','commit','network')
  return A(s)
end
function M.default_steps(p,iface,v6)
  if not is_ifname(iface) then return A() end
  local n=istr(p.n);local t=istr(p.table)
  local s={}
  push(s,sec('network.hs_L'..n..'_default','route',{{'interface',iface},{'target','0.0.0.0/0'},{'table',t},{'metric',istr(RT_METRIC)}}))
  if truthy(v6) then push(s,sec('network.hs_L'..n..'_default6','route6',{{'interface',iface},{'target','::/0'},{'table',t},{'metric',istr(RT_METRIC)}}))
  else s[#s+1]=argv('uci','-q','delete','network.hs_L'..n..'_default6') end
  s[#s+1]=argv('uci','commit','network')
  return A(s)
end
function M.fw_steps(p)
  if not client(p.kind) then return A() end
  local n=istr(p.n)
  local s=sec('firewall.hs_L'..n..'_dns','rule',{{'name','HomenSAI-lane-L'..n..'-dns'},{'src',p.zone},{'proto','tcp udp'},{'dest_port',istr(p.port)},{'target','ACCEPT'}})
  s[#s+1]=argv('uci','commit','firewall')
  return A(s)
end
function M.remove_steps(n)
  local s={}
  for _,suf in ipairs({'bh4','bh6','r4','r6','default','default6'}) do s[#s+1]=argv('uci','-q','delete','network.hs_L'..istr(n)..'_'..suf) end
  s[#s+1]=argv('uci','commit','network')
  s[#s+1]=argv('uci','-q','delete','firewall.hs_L'..istr(n)..'_dns')
  s[#s+1]=argv('uci','commit','firewall')
  return A(s)
end
function M.chan_steps(k,iface)
  if chan_mark(k)==nil or not is_ifname(iface) then return A() end
  local ks=istr(k);local t=istr(chan_table(k));local mk=hex8(chan_mark(k))..'/'..CHAN_MASK_HEX;local pr=istr(chan_prio(k))
  local s={}
  push(s,sec('network.hs_c'..ks..'_bh4','route',{{'interface','loopback'},{'type','blackhole'},{'target','0.0.0.0/0'},{'table',t},{'metric',istr(BH_METRIC)}}))
  push(s,sec('network.hs_c'..ks..'_bh6','route6',{{'interface','loopback'},{'type','blackhole'},{'target','::/0'},{'table',t},{'metric',istr(BH_METRIC)}}))
  push(s,sec('network.hs_c'..ks..'_rt4','route',{{'interface',iface},{'target','0.0.0.0/0'},{'table',t},{'metric',istr(RT_METRIC)}}))
  push(s,sec('network.hs_c'..ks..'_rt6','route6',{{'interface',iface},{'target','::/0'},{'table',t},{'metric',istr(RT_METRIC)}}))
  push(s,sec('network.hs_c'..ks..'_r4','rule',{{'mark',mk},{'lookup',t},{'priority',pr}}))
  push(s,sec('network.hs_c'..ks..'_r6','rule6',{{'mark',mk},{'lookup',t},{'priority',pr}}))
  s[#s+1]=argv('uci','commit','network')
  return A(s)
end
function M.chan_remove_steps(k)
  if chan_mark(k)==nil then return A() end
  local s={}
  for _,suf in ipairs({'bh4','bh6','rt4','rt6','r4','r6'}) do s[#s+1]=argv('uci','-q','delete','network.hs_c'..istr(k)..'_'..suf) end
  s[#s+1]=argv('uci','commit','network')
  return A(s)
end
local ZONE='hs_vpn'
M.ZONE=ZONE
function M.zone_nets(m,servers,zoned)
  if not is_list(zoned) then zoned={} end
  if not is_dict(servers) then servers={} end
  local out={}
  for _,p in ipairs(m.lanes) do for _,row in ipairs(p.chain) do for _,sid in ipairs(row.servers) do
    local i=server_iface(get(servers,sid))
    if i~=nil and not member(zoned,i) and not member(out,i) then out[#out+1]=i end
  end end end
  return sorted(out)
end
function M.zone_src(m)
  local out={}
  for _,p in ipairs(m.lanes) do if not member(out,p.zone) then out[#out+1]=p.zone end end
  return sorted(out)
end
function M.zone_steps(nets,srcs,old_fwds)
  local s={argv('uci','-q','delete','firewall.'..ZONE)}
  if is_list(old_fwds) then for _,f in ipairs(old_fwds) do
    if type(f)=='string' and string.sub(f,1,9)=='hs_vpn_f_' then s[#s+1]=argv('uci','-q','delete','firewall.'..f) end
  end end
  if #nets>0 then
    local z=sec('firewall.'..ZONE,'zone',{{'name',ZONE},{'input','REJECT'},{'output','ACCEPT'},{'forward','REJECT'},{'masq','1'},{'mtu_fix','1'}})
    for i=2,#z do s[#s+1]=z[i] end
    for _,n in ipairs(nets) do s[#s+1]=argv('uci','add_list','firewall.'..ZONE..'.network='..n) end
    for _,zn in ipairs(srcs) do
      if word(zn) then push(s,sec('firewall.hs_vpn_f_'..zn,'forwarding',{{'src',zn},{'dest',ZONE}})) end
    end
  end
  s[#s+1]=argv('uci','commit','firewall')
  return A(s)
end
function M.runtime_cmds(p)
  local t=istr(p.table);local mk=p.mark_hex..'/'..LANE_MASK_HEX;local pr=istr(p.prio);local out={}
  for _,f in ipairs({'-4','-6'}) do
    out[#out+1]=argv('ip',f,'route','replace','blackhole','default','table',t,'metric',istr(BH_METRIC))
    out[#out+1]=argv('ip',f,'rule','del','priority',pr,'fwmark',mk,'lookup',t)
    out[#out+1]=argv('ip',f,'rule','add','priority',pr,'fwmark',mk,'lookup',t)
  end
  return A(out)
end
function M.runtime_remove_cmds(p)
  local t=istr(p.table);local mk=p.mark_hex..'/'..LANE_MASK_HEX;local pr=istr(p.prio);local out={}
  for _,f in ipairs({'-4','-6'}) do
    out[#out+1]=argv('ip',f,'rule','del','priority',pr,'fwmark',mk,'lookup',t)
    out[#out+1]=argv('ip',f,'route','flush','table',t)
  end
  return A(out)
end

-- ---- ladder helpers, projection, egress ----
function M.auto_chain(order,servers)
  local wg,ov={},{}
  if is_list(order) then for _,sid in ipairs(order) do
    local sv=nil
    if is_dict(servers) and type(sid)=='string' then sv=get(servers,sid) end
    if is_dict(sv) and get(sv,'protocol')=='wireguard' then wg[#wg+1]=sid
    elseif is_dict(sv) and get(sv,'protocol')=='openvpn' then ov[#ov+1]=sid end
  end end
  return O({p1=O({protocol='wireguard',servers=A(wg)}),p2=O({protocol='openvpn',servers=A(ov)})})
end
local function notices(p) if p.best_effort then return A({'PLAIN-DOH-BESTEFFORT'}) end;return A() end
function M.project(m)
  local out={}
  for _,p in ipairs(m.lanes) do
    local k=p.kind;local frm,to=0,0
    if k=='dest' then to=#p.net4+#p.net6+#p.doms elseif k=='devices' then frm=#p.macs else frm=#p.ifaces end
    out[#out+1]=O({lane_id=p.id,standard=false,mode='plain-owned',purpose=p.purpose,
      rule=O({kind=RULE_KIND[k],from_count=frm,to_count=to,signature=RULE_KIND[k]..':'..istr(frm)..':'..istr(to)}),
      chain=p.chain,character=p.character,priority=p.priority,dns_mode=p.dns_mode,best_effort=p.best_effort,notices=notices(p)})
  end
  return A(out)
end
function M.egress(sel_on,rt_on,ks_on,tunnel_up)
  if truthy(sel_on) then
    if truthy(rt_on) then if truthy(tunnel_up) then return 'tunnel' end;return 'blackhole' end
    if truthy(ks_on) then return 'drop' end;return 'direct'
  end
  if truthy(ks_on) then return 'drop' end
  return 'direct'
end

-- ---- exports ----
M.lower=lower;M.uint=uint;M.parse_hex=parse_hex;M.num=num;M.word=word;M.is_ipv4=is_ipv4;M.is_ipv6=is_ipv6;M.ip_family=ip_family
M.is_mac=is_mac;M.is_domain=is_domain;M.is_ifname=is_ifname;M.net_family=net_family;M.norm_nets=norm_nets;M.split_nets=split_nets
M.elem_key=elem_key;M.hex8=hex8;M.lane_num=lane_num;M.lane_mark=lane_mark;M.chan_mark=chan_mark;M.lane_field=lane_field;M.chan_field=chan_field
M.low_bits=low_bits;M.top_bit=top_bit;M.lane_mark_ok=lane_mark_ok;M.chan_mark_ok=chan_mark_ok;M.alloc_ok=alloc_ok
M.lane_rule_matches=function(mark,n) return isint(mark) and lane_field(mark)==n end
M.chan_rule_matches=function(mark,k) return isint(mark) and chan_field(mark)==k end
M.lane_table=lane_table;M.lane_prio=lane_prio;M.chan_table=chan_table;M.chan_prio=chan_prio;M.dns_port=dns_port
M.parse_fwmark=parse_fwmark;M.rule_fwmark=rule_fwmark;M.in_range=in_range;M.mask_touches=mask_touches;M.own_rule=own_rule;M.foreign_rule=foreign_rule
M.check_conflicts=check_conflicts;M.pbr_conflict=pbr_conflict;M.PBR_CONFLICT=PBR_CONFLICT;M.PBR_DEFAULT_MASK=PBR_DEFAULT_MASK;M.server_dev=server_dev;M.server_iface=server_iface;M.strict_doh=strict_doh;M.sel_exprs=sel_exprs;M.lane_set_elems=lane_set_elems
M.lane_sets=lane_sets;M.domain_entries=domain_entries;M.notices=notices
M._split=split;M._all_in=all_in;M._groups=groups_of;M._prefix=prefix;M._overlap=overlap;M._strs=strs;M._ifnames=ifnames;M._selector=selector;M._chain=chain;M._err=_err;M._conflict=conflict
M._h={A=A,O=O,is_dict=is_dict,is_list=is_list,is_float=is_float,get=get,isint=isint,istr=istr,find0=find0,pystr=pystr,truthy=truthy,member=member,cat=cat,slt=slt,sorted=sorted,sorted_set=sorted_set}
return M
