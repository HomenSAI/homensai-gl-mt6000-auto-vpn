-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage Ф3: the LANE RESOLVER (W7, C-2). Python twin: py/ov_lanedns.py (the reference; read its header).
--   lua ov_lanedns.lua --ram DIR      (started and stopped by ov_main; pid file <ram>/lanedns.pid)
-- Lane domains only (the module dnsmasq forwards them here): upstream from the lane's own source port (marked into the
-- lane tunnel by nft), every A answer into lane_<set> with a timeout BEFORE the answer goes back, nft failure ->
-- SERVFAIL. The configuration <ram>/lanedns.json is re-read when it changes (no restart).
-- Sockets: luasocket (`socket`) or nixio (GL firmware: luci-lib-nixio) - the same calls through a small adapter.
-- a12-97 SEC-01: random upstream ids, the answer must carry the pending question, only the A records of its name / CNAME chain go
-- into the set, a foreign answer is dropped and counted ('mismatch'); see py/ov_lanedns header.
local here=string.match(arg and arg[0] or '','^(.*)/[^/]*$') or '.'
package.path=here..'/?.lua;'..package.path
pcall(require,'ov_fmt')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
local json=require('cjson')
local E=require('ov_exec')
local L=require('ov_lanes')

local PENDING_S=4.0

-- a12-97 SEC-01: a random upstream id 1..65535 that no pending query holds (/dev/urandom; see py new_id)
local URANDOM=io.open('/dev/urandom','rb')
local seeded=false
local function rand16()
  if URANDOM then
    local d=URANDOM:read(2)
    if d and #d==2 then return string.byte(d,1)*256+string.byte(d,2) end
  end
  if not seeded then math.randomseed(os.time()+math.floor((os.clock()*1e6)%1e6));seeded=true end
  return math.random(0,65535)
end
local function new_id(pending)
  for _=1,64 do
    local n=rand16()
    if n~=0 and not pending[n] then return n end
  end
  local n=1
  while pending[n] and n<65535 do n=n+1 end
  return n
end

-- socket adapter ------------------------------------------------------------------------------------------------------
local Net={}
local okls,socket=pcall(require,'socket')
local oknx,nixio
if not okls then oknx,nixio=pcall(require,'nixio') end
if okls then
  Net.kind='luasocket'
  function Net.udp(ip,port)
    local u=assert(socket.udp())
    u:setoption('reuseaddr',true)
    assert(u:setsockname(ip,port))
    u:settimeout(0)
    return {s=u,port=port,
      recv=function(self) return self.s:receivefrom(4096) end,
      send=function(self,data,dip,dport) return self.s:sendto(data,dip,dport) end,
      close=function(self) self.s:close() end}
  end
  function Net.select(list,timeout)
    local raw={}
    for i,x in ipairs(list) do raw[i]=x.s end
    local r=socket.select(raw,nil,timeout) or {}
    -- luasocket keys the answer both by index and by socket (lab-proven); Nano F3 p1-X1: read the array form too
    local by={}
    for k,v in pairs(r) do if type(k)=='number' then by[v]=true else by[k]=true end end
    local out={}
    for _,x in ipairs(list) do if by[x.s] then out[#out+1]=x end end
    return out
  end
elseif oknx then
  Net.kind='nixio'
  function Net.udp(ip,port)
    local u=assert(nixio.socket('inet','dgram'))
    u:setsockopt('socket','reuseaddr',1)
    assert(u:bind(ip,port))
    u:setblocking(false)
    return {s=u,port=port,
      recv=function(self) return self.s:recvfrom(4096) end,
      send=function(self,data,dip,dport) return self.s:sendto(data,dip,dport) end,
      close=function(self) self.s:close() end}
  end
  function Net.select(list,timeout)
    local fds={}
    local flags=nixio.poll_flags('in')
    for i,x in ipairs(list) do fds[i]={fd=x.s,events=flags} end
    local n,res=nixio.poll(fds,math.floor(timeout*1000))
    local out={}
    if n and n>0 and type(res)=='table' then
      for i,f in ipairs(res) do if f.revents and f.revents~=0 then out[#out+1]=list[i] end end
    end
    return out
  end
else
  io.stderr:write('VPN-OWN-081 no socket library (luasocket or nixio)\n')
  os.exit(1)
end

-- resolver ------------------------------------------------------------------------------------------------------------
local R={}
R.__index=R

local function new(ram)
  return setmetatable({ram=ram,ctx=E.ctx(ram,ram,{},nil),text=nil,conf=nil,listen=nil,ups={},pending={},
    stat={queries=0,answers=0,filled=0,nft_fail=0,refused=0,expired=0,mismatch=0}},R)
end

-- Nano a72b-7: a port is a number 0..65535 (a numeric string is accepted like Python's int()); anything else = a damaged file
local function port_of(v)
  local n=tonumber(v)
  if n==nil or n~=n or n<0 or n>65535 then return nil end
  return math.floor(n)
end

function R:load()
  local text=E.read_file(self.ram..'/lanedns.json')
  if text==nil then return false end
  if text==self.text then return true end
  local ok,conf=pcall(json.decode,text)
  if not ok or type(conf)~='table' then return true end  -- half written: keep the old configuration
  -- Nano a72b-7 (twin of the Python hardening): a damaged file (no valid port, a lane without a set name / sport, servers that
  -- are not a list) never replaces the old configuration and never crashes the resolver
  local port=port_of(conf.port)
  if port==nil then return true end
  local want={}
  local lanes=conf.lanes
  if lanes~=nil and (type(lanes)~='table' or (next(lanes)~=nil and lanes[1]==nil)) then return true end  -- not a list (a string, a number, an object)
  for _,l in ipairs(lanes or {}) do
    local sp=type(l)=='table' and port_of(l.sport) or nil
    if sp==nil or type(l.set)~='string' or (l.servers~=nil and type(l.servers)~='table') then return true end
    for _,sv in ipairs(l.servers or {}) do if type(sv)~='string' then return true end end  -- an address is a string
    want[l.set]=sp
  end
  self.text=text
  local old=self.conf
  self.conf=conf
  -- a socket that cannot be bound (the port is taken) is tried again on the next pass; the loop waits without a listener
  local okb=pcall(function()
    if old==nil or old.port~=conf.port or self.listen==nil then
      if self.listen then self.listen:close();self.listen=nil end
      self.listen=Net.udp('127.0.0.1',port)
    end
    for name,u in pairs(self.ups) do
      if want[name]~=u.port then u:close();self.ups[name]=nil end
    end
    for name,sport in pairs(want) do
      if not self.ups[name] then self.ups[name]=Net.udp('0.0.0.0',sport) end
    end
  end)
  if not okb then self.text=nil end
  return true
end

function R:lane(name)
  for _,l in ipairs(self.conf.lanes or {}) do if l.set==name then return l end end
  return nil
end

function R:on_query(data,ip,port)
  local q=L.parse_query(data)
  if q==nil then return end
  self.stat.queries=self.stat.queries+1
  local name=L.match_lane(q.qname,self.conf.lanes or {})
  local lane=name and self:lane(name) or nil
  if lane==nil or not self.ups[name] or #(lane.servers or {})==0 then
    self.stat.refused=self.stat.refused+1
    local r=L.error_reply(data,5)
    if r then self.listen:send(r,ip,port) end
    return
  end
  local nid=new_id(self.pending)
  self.pending[nid]={ip,port,q.id,name,self.ctx:clock(),data}
  local out=L.with_id(data,nid)
  for _,sip in ipairs(lane.servers) do self.ups[name]:send(out,sip,53) end
end

function R:on_answer(name,data,sip,sport)
  local lane=self:lane(name)
  if lane==nil or sport~=53 then return end
  local known=false
  for _,x in ipairs(lane.servers or {}) do if x==sip then known=true end end
  if not known then return end
  if type(data)~='string' or #data<12 then return end
  local p=self.pending[string.byte(data,1)*256+string.byte(data,2)]
  if p==nil or p[4]~=name then return end
  local a=L.answers(data,p[6])  -- a12-97 SEC-01: exactly the pending question, A records of its name / CNAME chain only
  if a==nil then self.stat.mismatch=(self.stat.mismatch or 0)+1;return end
  local rcode=string.byte(data,4)%16
  if rcode~=0 and rcode~=3 then  -- a13-137 C12: one server's failure never ends the query (see py)
    self.stat.upfail=(self.stat.upfail or 0)+1
    local failed=p[8] or {}
    failed[sip]=true
    p[7]=data;p[8]=failed
    local nf,ns,seen=0,0,{}
    for _ in pairs(failed) do nf=nf+1 end
    for _,x in ipairs(lane.servers or {}) do if not seen[x] then seen[x]=true;ns=ns+1 end end
    if nf<ns then return end
    self.pending[a.id]=nil
    self.listen:send(L.with_id(data,p[3]),p[1],p[2])
    return
  end
  self.pending[a.id]=nil
  self.stat.answers=self.stat.answers+1
  local items={}
  for i,x in ipairs(a.a) do items[i]={x[1],L.element_timeout(x[2],self.conf.ttl_min,self.conf.grace)} end
  local text=L.addr_fill_text(name,items)
  if text~='' then
    local rc=self.ctx:run({'nft','-f','/dev/stdin'},text)
    if rc~=0 then
      self.stat.nft_fail=self.stat.nft_fail+1
      local r=L.error_reply(p[6],2)
      if r then self.listen:send(r,p[1],p[2]) end
      return
    end
    self.stat.filled=self.stat.filled+1
  end
  self.listen:send(L.with_id(data,p[3]),p[1],p[2])
end

function R:expire(now)  -- a13-137 C12: a query whose server failed gets that failure at the deadline (see py expire)
  local gone={}
  for nid,p in pairs(self.pending) do if now-p[5]>PENDING_S then gone[#gone+1]=nid end end
  for _,nid in ipairs(gone) do
    local p=self.pending[nid]
    self.pending[nid]=nil
    self.stat.expired=self.stat.expired+1
    if p[7]~=nil and self.listen~=nil then pcall(function() self.listen:send(L.with_id(p[7],p[3]),p[1],p[2]) end) end
  end
end

function R:write_stat()
  local s={}
  for k,v in pairs(self.stat) do s[k]=v end
  s.t=self.ctx:clock();s.pid=E.pid()
  E.write_json(self.ram..'/lanedns.stat',s,false)
end

function R:run()
  local t_conf,t_stat=-1e9,-1e9
  while true do
    local now=self.ctx:clock()
    if now-t_conf>=1 then
      t_conf=now
      if not self:load() then return 0 end
    end
    if now-t_stat>=5 then t_stat=now;self:write_stat() end
    self:expire(now)
    if self.listen==nil then  -- Nano a72b-7: no listening socket yet (the bind failed): wait for the next load, never crash
      self.ctx:sleep(0.5)
    else
      local socks={self.listen}
      local names={}
      for name,u in pairs(self.ups) do socks[#socks+1]=u;names[u]=name end
      for _,u in ipairs(Net.select(socks,0.5)) do
        local data,ip,port=u:recv()
        if data then
          if u==self.listen then self:on_query(data,ip,port)
          elseif names[u] then self:on_answer(names[u],data,ip,tonumber(port)) end
        end
      end
    end
  end
end

local ram='/var/run/homensai-ov'
if arg and arg[1]=='--ram' and arg[2] then ram=arg[2] end
local f=assert(io.open(ram..'/lanedns.pid','wb'))
f:write(tostring(E.pid()));f:close()
os.exit(new(ram):run())
