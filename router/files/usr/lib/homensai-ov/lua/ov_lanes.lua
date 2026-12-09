-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage Ф3: lanes - target lists, our own nft sets, the lane resolver's DNS packets (pure). Python twin:
-- py/ov_lanes.py (the reference; read its header). Packets are Lua strings (bytes); shared cases tests/ov_cases_f3.json.
local S=require('ov_stops')
local M={}
M.NFT_TABLE='homensai_ov'
M.LANE_SPORT_BASE=5360
M.MAX_NETS=2048
M.MAX_DOMAINS=512
M.MIN_PREFIX=8
M.TTL_CAP=86400
M.CHARACTERS={normal=true,stable=true,fast=true}
M.PRIVATE={{'0.0.0.0',8},{'10.0.0.0',8},{'100.64.0.0',10},{'127.0.0.0',8},{'169.254.0.0',16},{'172.16.0.0',12},
  {'192.0.0.0',24},{'192.168.0.0',16},{'198.18.0.0',15},{'224.0.0.0',3}}
local floor=math.floor
local byte,sub,format=string.byte,string.sub,string.format

local function label_ok(l)
  if #l<1 or #l>63 then return false end
  if not string.find(l,'^[a-z0-9]') or not string.find(l,'[a-z0-9]$') then return false end
  return string.find(l,'^[a-z0-9-]+$')~=nil
end

function M.ip_int(s)
  if type(s)~='string' then return nil end
  local a,b,c,d=string.match(s,'^(%d+)%.(%d+)%.(%d+)%.(%d+)$')
  if not a then return nil end
  local n=0
  for _,p in ipairs({a,b,c,d}) do
    if #p>3 or (#p>1 and sub(p,1,1)=='0') or tonumber(p)>255 then return nil end
    n=n*256+tonumber(p)
  end
  return n
end

function M.int_ip(n)
  return format('%d.%d.%d.%d',floor(n/16777216)%256,floor(n/65536)%256,floor(n/256)%256,n%256)
end

local function span(prefix) return 2^(32-prefix) end

local PRIVATE_RANGES={}
for i,x in ipairs(M.PRIVATE) do
  local b=M.ip_int(x[1])
  PRIVATE_RANGES[i]={b,b+span(x[2])-1}
end

function M.private(a,b)
  for _,r in ipairs(PRIVATE_RANGES) do if a<=r[2] and b>=r[1] then return true end end
  return false
end

function M.net(token)
  if type(token)~='string' then return nil end
  local ip,pre=string.match(token,'^([^/]*)/(.*)$')
  if not ip then ip=token end
  local n=M.ip_int(ip)
  if n==nil then return nil end
  if pre==nil then return {n,n} end
  if not string.find(pre,'^%d%d?$') or tonumber(pre)<M.MIN_PREFIX or tonumber(pre)>32 then return nil end
  local size=span(tonumber(pre))
  local start=n-n%size
  return {start,start+size-1}
end

function M.domain(token)
  if type(token)~='string' then return nil end
  local d=string.lower(token)
  if sub(d,1,2)=='*.' then d=sub(d,3) end
  if sub(d,-1)=='.' then d=sub(d,1,-2) end
  if #d<3 or #d>253 or string.find(d,'^[0-9.]+$') then return nil end
  local n=0
  for l in string.gmatch(d..'.','([^.]*)%.') do
    if not label_ok(l) then return nil end
    n=n+1
  end
  if n<2 then return nil end
  return d
end

function M.merge(nets)
  local l={}
  for i,x in ipairs(nets) do l[i]={x[1],x[2]} end
  table.sort(l,function(x,y) if x[1]~=y[1] then return x[1]<y[1] end return x[2]<y[2] end)
  local out={}
  for _,x in ipairs(l) do
    local last=out[#out]
    if last and x[1]<=last[2]+1 then
      if x[2]>last[2] then last[2]=x[2] end
    else out[#out+1]={x[1],x[2]} end
  end
  return out
end

function M.range_text(a,b)
  local size=b-a+1
  local pre=32
  while pre>0 and span(pre)<size do pre=pre-1 end
  if span(pre)==size and a%size==0 then
    if pre==32 then return M.int_ip(a) end
    return M.int_ip(a)..'/'..pre
  end
  return M.int_ip(a)..'-'..M.int_ip(b)
end

local function numeric(tok) return string.find(tok,'^[0-9./]+$')~=nil end

function M.parse_list(text)
  local nets,doms,refused,seen={},{},{},{}
  local n_ref=0
  text=type(text)=='string' and text or ''
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    line=string.match(line,'^([^#;]*)')
    for tok in string.gmatch(line,'[^%s,]+') do
      local r=numeric(tok) and M.net(tok) or nil
      local d=nil
      if r==nil and not numeric(tok) then d=M.domain(tok) end
      if r~=nil and not M.private(r[1],r[2]) and #nets<M.MAX_NETS then nets[#nets+1]=r
      elseif d~=nil and #doms<M.MAX_DOMAINS then
        if not seen[d] then seen[d]=true;doms[#doms+1]=d end
      else
        n_ref=n_ref+1
        if #refused<20 then refused[#refused+1]=sub(tok,1,64) end
      end
    end
  end
  table.sort(doms)
  return {nets=M.merge(nets),domains=doms,refused=refused,refused_n=n_ref}
end

-- -81: the owner's address list of a lane, strictly checked (see py check_list)
M.LIST_TEXT_MAX=48000
M.LIST_BAD_SHOWN=20
function M.check_list(text)
  local items,seen,bad={},{},{}
  local n={domains=0,nets=0}
  local dup,bad_n,i=0,0,0
  text=type(text)=='string' and text or ''
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    i=i+1
    line=string.match(line,'^([^#;]*)')
    for tok in string.gmatch(line,'[^ \t\r\f\v,]+') do
      local why,v,kind=nil,nil,'domains'
      if numeric(tok) then
        kind='nets'
        local r=M.net(tok)
        if r==nil then
          local ip,pre=string.match(tok,'^([0-9.]+)/(%d%d?)$')
          why=(ip and M.ip_int(ip)~=nil and tonumber(pre)<M.MIN_PREFIX) and 'broad' or 'form'
        elseif M.private(r[1],r[2]) then why='local'
        else v=M.range_text(r[1],r[2]) end
      else
        if not string.find(tok,'[\128-\255]') then v=M.domain(tok) end
        if v==nil then why='form' end
      end
      if why==nil and seen[v] then dup=dup+1
      else
        if why==nil and n[kind]>=(kind=='nets' and M.MAX_NETS or M.MAX_DOMAINS) then why='limit' end
        if why==nil then
          seen[v]=true;items[#items+1]=v;n[kind]=n[kind]+1
        else
          bad_n=bad_n+1
          if #bad<M.LIST_BAD_SHOWN then bad[#bad+1]={i,why} end
        end
      end
    end
  end
  return {items=items,domains=n.domains,nets=n.nets,dup=dup,bad=bad,bad_n=bad_n}
end

-- -81: the revision of a lane list (the same on both twins; see py list_rev); 16-bit halves: the firmware Lua is LNUM int32
function M.list_rev(source,items) return source..':'..M.text_hash(source..'\n'..table.concat(items,'\n')) end
function M.text_hash(data)
  local h=5381
  for i=1,#data do h=(h*33+string.byte(data,i))%4294967296 end
  return format('%04x%04x%04x',#data%65536,floor(h/65536),h%65536)
end

function M.set_names(name) return 'lane_'..name,'lane_'..name..'_n' end

function M.nets_fill_text(name,nets)
  local _,s=M.set_names(name)
  local lines={format('flush set inet %s %s',M.NFT_TABLE,s)}
  if #nets>0 then
    local e={};for i,x in ipairs(nets) do e[i]=M.range_text(x[1],x[2]) end
    lines[#lines+1]=format('add element inet %s %s { %s }',M.NFT_TABLE,s,table.concat(e,', '))
  end
  return table.concat(lines,'\n')..'\n'
end

local function posint(v) return type(v)=='number' and v==floor(v) and v>0 end

function M.element_timeout(ttl,ttl_min,grace)
  local t=posint(ttl) and ttl or 0
  local lo=posint(ttl_min) and ttl_min or 0
  local g=posint(grace) and grace or 0
  local v=math.min(math.max(t,lo)+g,M.TTL_CAP)
  if v==0 then return 1 end
  return v
end

function M.addr_fill_text(name,items)
  local s=M.set_names(name)
  local lines,seen={},{}
  for _,it in ipairs(items) do
    local ip,tmo=it[1],it[2]
    local n=M.ip_int(ip)
    if n~=nil and not M.private(n,n) and not seen[ip] then
      seen[ip]=true
      lines[#lines+1]=format('add element inet %s %s { %s }',M.NFT_TABLE,s,ip)
      lines[#lines+1]=format('delete element inet %s %s { %s }',M.NFT_TABLE,s,ip)
      lines[#lines+1]=format('add element inet %s %s { %s timeout %ds }',M.NFT_TABLE,s,ip,math.max(1,math.min(floor(tmo),M.TTL_CAP)))
    end
  end
  if #lines==0 then return '' end
  return table.concat(lines,'\n')..'\n'
end

function M.lane_sport(mark)
  local n=type(mark)=='string' and string.find(mark,'^0x%x+$') and #mark<=10 and tonumber(mark) or nil
  if n==nil then return nil end
  return M.LANE_SPORT_BASE+floor(n/65536)%256
end

local function ips(v,default)
  local good=type(v)=='table' and #v>0
  for _,x in ipairs(type(v)=='table' and v or {}) do if type(x)~='string' or M.ip_int(x)==nil then good=false end end
  local out={}
  if good then for i=1,math.min(#v,4) do out[i]=v[i] end;return out end
  for i,x in ipairs(default or {}) do out[i]=x end
  return out
end

-- owner 23.11: the product's returns of a lane to its home country per character: 15 / 5 / 2 min (see py/ov_lanes.CHAR_RETURN)
M.CHAR_RETURN=S.val('lane_return')  -- a12-73: from ov_stops

function M.lane_cfg(lanes,name,defaults)
  local d=type(defaults)=='table' and defaults or {}
  local x=type(lanes)=='table' and lanes[name] or nil
  x=type(x)=='table' and x or {}
  local ch=M.CHARACTERS[x.character] and x.character or 'normal'
  local oc=true  -- owner 23.11: another country ON like the product (stable never, see below)
  if type(x.other_country)=='boolean' then oc=x.other_country end
  local ra=x.return_after
  if not (type(ra)=='number' and ra>=0) then
    ra=(type(d.return_after)=='number' and d.return_after>0) and d.return_after or M.CHAR_RETURN[ch]
  end
  local op=false
  if type(x.other_protocol)=='boolean' then op=x.other_protocol end  -- owner 23.11: default = as before
  return {character=ch,other_country=oc and ch~='stable',other_protocol=op,probe_targets=ips(x.probe_targets,d.probe_targets),
    dns_servers=ips(x.dns_servers,d.dns_servers),return_after=ra}
end

function M.match_lane(qname,lanes)
  if type(qname)~='string' then return nil end
  local q=string.gsub(string.lower(qname),'%.+$','')
  local best,blen=nil,-1
  for _,l in ipairs(lanes) do
    for _,d in ipairs(l.domains or {}) do
      if (q==d or (#q>=#d+1 and sub(q,-(#d+1))=='.'..d)) and #d>blen then best,blen=l.set,#d end
    end
  end
  return best
end

-- DNS packets ---------------------------------------------------------------------------------------------------------
local function u8(b,i) return byte(b,i+1) end   -- 0-based like the Python twin
local function u16(b,i) return u8(b,i)*256+u8(b,i+1) end

local function name_at(b,i)
  local labels,stop,jumps={},nil,0
  while true do
    if i>=#b or jumps>64 then return nil,nil end
    local n=u8(b,i)
    if n==0 then return string.lower(table.concat(labels,'.')),(stop or i+1) end
    if n>=192 then
      if i+1>=#b then return nil,nil end
      if stop==nil then stop=i+2 end
      i=(n-192)*256+u8(b,i+1)
      jumps=jumps+1
    else
      if n>63 or i+1+n>#b then return nil,nil end
      labels[#labels+1]=sub(b,i+2,i+1+n)
      i=i+1+n
      jumps=jumps+1
    end
  end
end

function M.parse_query(b)
  if type(b)~='string' or #b<17 then return nil end
  local flags=u16(b,2)
  if floor(flags/32768)%2==1 or floor(flags/2048)%16~=0 or u16(b,4)~=1 then return nil end
  local name,i=name_at(b,12)
  if name==nil or i+4>#b then return nil end
  return {id=u16(b,0),qname=name,qtype=u16(b,i)}
end

-- a12-97 SEC-01: the raw question (lower case, no compression) of a message with exactly one question (see py _question)
local function question(b)
  if type(b)~='string' or #b<12 or u16(b,4)~=1 then return nil end
  local i=12
  while true do
    if i>=#b then return nil end
    local n=u8(b,i)
    if n==0 then i=i+1;break end
    if n>63 then return nil end
    i=i+1+n
  end
  if i+4>#b then return nil end
  return string.lower(sub(b,13,i+4)),i+4
end

M.CHAIN_MAX=16
local function has(list,v) for _,x in ipairs(list) do if x==v then return true end end return false end

-- a12-97 SEC-01: with `query` only an answer to exactly that question, and only the A records of its name / CNAME chain (see py)
function M.answers(b,query)
  if type(b)~='string' or #b<12 then return nil end
  local flags=u16(b,2)
  if floor(flags/32768)%2~=1 then return nil end
  local want=nil
  if query~=nil then
    local q,a=question(query),question(b)
    if q==nil or a==nil or q~=a then return nil end
    want=name_at(query,12)
    if want==nil then return nil end
  end
  local qd,an=u16(b,4),u16(b,6)
  local i=12
  for _=1,qd do
    local _n
    _n,i=name_at(b,i)
    if i==nil or i+4>#b then return nil end
    i=i+4
  end
  local recs,cnames={},{}
  for _=1,an do
    local owner
    owner,i=name_at(b,i)
    if i==nil or i+10>#b then return nil end
    local typ,cls=u16(b,i),u16(b,i+2)
    local ttl=((u8(b,i+4)*256+u8(b,i+5))*256+u8(b,i+6))*256+u8(b,i+7)
    local rdlen=u16(b,i+8)
    i=i+10
    if i+rdlen>#b then return nil end
    if typ==1 and cls==1 and rdlen==4 then
      recs[#recs+1]={owner,format('%d.%d.%d.%d',u8(b,i),u8(b,i+1),u8(b,i+2),u8(b,i+3)),ttl<2^31 and ttl or 0}
    elseif typ==5 and cls==1 and want~=nil then
      local target=name_at(b,i)
      if target~=nil then cnames[#cnames+1]={owner,target} end
    end
    i=i+rdlen
  end
  local out={}
  if want==nil then
    for _,r in ipairs(recs) do out[#out+1]={r[2],r[3]} end
  else
    local chain={want}
    for _=1,M.CHAIN_MAX do
      local nxt=nil
      for _,c in ipairs(cnames) do
        if has(chain,c[1]) and not has(chain,c[2]) then nxt=c[2];break end
      end
      if nxt==nil then break end
      chain[#chain+1]=nxt
    end
    for _,r in ipairs(recs) do if has(chain,r[1]) then out[#out+1]={r[2],r[3]} end end
  end
  return {id=u16(b,0),rcode=flags%16,a=out}
end

function M.with_id(b,qid)
  return string.char(floor(qid/256)%256,qid%256)..sub(b,3)
end

function M.error_reply(query,rcode)
  if M.parse_query(query)==nil then return nil end
  local _n,i=name_at(query,12)
  local rd=u8(query,2)%2
  return sub(query,1,2)..string.char(128+rd,128+rcode,0,1,0,0,0,0,0,0)..sub(query,13,i+4)
end

function M.resolver_conf(lanes,port,ttl_min,grace)
  local out={}
  for _,l in ipairs(lanes) do
    if l.domains and #l.domains>0 and type(l.set)=='string' and string.find(l.set,'^[A-Za-z0-9_]+$') and #l.set<=31 then
      local doms,srv={},{}
      for i,d in ipairs(l.domains) do doms[i]=d end
      for i,x in ipairs(l.servers) do srv[i]=x end
      out[#out+1]={set=l.set,domains=doms,servers=srv,sport=l.sport}
    end
  end
  return {port=port,ttl_min=ttl_min,grace=grace,lanes=out}
end

return M
