-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- flow_reset.lua: after a verified move of the LAN traffic from one channel to the other, drop the LAN flows
-- that are still source-NATed to the channel left, so applications reconnect at once (flow_reset.py is the
-- Python twin; tests/flow_reset_cases.json is shared by both).
--
-- Why (MT3000, 03.11.2026, external LAN client): GL route_policy marks every packet again (MARK, no CONNMARK
-- save for TCP: the TCP flow's ctmark stays 0x0), so after the move the packets of an old TCP flow leave
-- through the new tunnel while conntrack still rewrites their source to the OLD tunnel address; the new peer
-- drops them silently and the connection hangs until the application's own timeout (~40 s). The existing
-- `conntrack -D -m <old mark>` only catches the few flows whose ctmark was saved (DNS).
--
-- What identifies exactly those flows: masqueraded (source-NAT) and reply destination = the old tunnel's
-- IPv4 address. One command (conntrack-tools 1.4.6 of GL 4.x, -D accepts -f, --reply-dst and --src-nat):
--   conntrack -D -f ipv4 --reply-dst <old address> --src-nat
-- Not matched, by construction: the router's own flows (not NATed: SSH/LuCI from the LAN, the router's probes
-- bound to a tunnel), inbound flows, the new tunnel's flows (other address; equal addresses -> nothing done).
-- After the delete the next packet of such a flow creates a fresh entry through the CURRENT policy (new tunnel,
-- new NAT address); the far end does not know that address/port and answers with a reset, so the application
-- sees the error now instead of after its timeout. Nothing opens a WAN path: the routing and the VPN-only guard
-- are untouched. Bounded (timeout 1 s); every failure is a code in the system log, never a switch failure.
-- On by default; `option flow_reset '0'` in /etc/config/homensai_vpn turns it off. Without that file (a host,
-- the tests) nothing runs.
--
-- Active TCP reset (R16, 08.11.2026; expert opt-in, OFF by default: `option flow_reset_rst '1'`). The delete above
-- leaves the client waiting for its own next retransmission (measured 16.6 s on alpha7), and the reset then has to
-- come from the far end, which may stay silent. With the opt-in the router answers that retransmission itself:
-- the TCP flows the delete just printed (original direction: LAN client, server, ports) go into one kernel set
-- whose elements EXPIRE BY THEMSELVES after RST_TTL seconds, and one rule rejects with a TCP reset only a packet
-- that is (a) one of exactly those four-tuples, (b) a NEW conntrack entry (the loose pick-up of a mid-stream
-- segment after the delete) and (c) neither SYN nor RST. A new connection always starts with SYN and is then
-- ESTABLISHED, so it is never matched, also after a return to the old channel; nothing else is ever matched.
-- The reset takes its sequence number from the client's own segment, so the client accepts it (RFC 5961).
-- One atomic `nft -f` batch per switch: table/set/chain created if missing, the previous switch's elements and
-- rule flushed (any new switch cancels the old window), the rule and the new elements added. If the process dies,
-- the kernel still expires every element; an empty set matches nothing. The rule sits in its own table
-- (homensai_vpn_rst, forward priority -300, after the VPN-only guard at -310) and opens no path anywhere: it only
-- drops a packet and answers the LAN client. Every result is a code (FLOW-RESET-RST-*), never a switch failure.
-- Not done (research 05.11, option C): injecting a reset at commit time needs packet capture; a silent idle socket
-- learns about the move only at its next send, as before. Router check pending (needs the kernel module
-- nft_reject_inet; without it the batch is refused and the code is FLOW-RESET-RST-FAILED, nothing changes).
local M={}
M.CONFIG='/etc/config/homensai_vpn'
M.TIMEOUT=1
M.PREFIX='FLOW-RESET-'
M.RST_TABLE='homensai_vpn_rst'
M.RST_TTL=60
M.RST_MAX=256
M.RST_TIMEOUT=2

-- enabled(config text): on unless `option flow_reset '0'`; no config -> off
function M.enabled(text)
  if type(text)~='string' then return false end
  return not require('uci_text').off(text,'flow_reset')  -- a12-13 CR-07: any quoting, main section
end

-- strict dotted quad, no leading zeros; not 0/8, 127/8, multicast/reserved
function M.ipv4(text)
  if type(text)~='string' or #text>15 then return nil end
  local a,b,c,d=string.match(text,'^(%d+)%.(%d+)%.(%d+)%.(%d+)$')
  if not a then return nil end
  local parts={a,b,c,d}
  for i=1,4 do
    local p=parts[i]
    if #p>1 and string.sub(p,1,1)=='0' then return nil end
    local n=tonumber(p)
    if not n or n>255 then return nil end
    parts[i]=n
  end
  if parts[1]==0 or parts[1]==127 or parts[1]>=224 then return nil end
  return text
end

-- address(netifd interface status): the first IPv4 address of an interface that is up, else nil
function M.address(status)
  if type(status)~='table' or status.up~=true then return nil end
  local list=status['ipv4-address']
  if type(list)~='table' then return nil end
  for _,row in ipairs(list) do
    if type(row)=='table' then
      local address=M.ipv4(row.address)
      if address then return address end
    end
  end
  return nil
end

function M.argv(address) return {'conntrack','-D','-f','ipv4','--reply-dst',address,'--src-nat'} end

local function lines(out)
  local n=0
  for line in string.gmatch(type(out)=='string' and out or '','[^\n]+') do
    if string.find(line,'%S') then n=n+1 end
  end
  return n
end

-- outcome(rc, stdout, timed_out) -> code, deleted. conntrack -D prints one line per deleted flow and
-- exits 1 when it deleted none; timeout(1) ends it with 124 (coreutils) or 143 (busybox, SIGTERM).
function M.outcome(rc,out,timed_out)
  local deleted=lines(out)
  if timed_out or rc==124 or rc==143 or rc==137 then return 'FLOW-RESET-TIMEOUT',deleted end
  if rc==126 or rc==127 then return 'FLOW-RESET-NO-TOOL',0 end
  if rc==0 then return 'FLOW-RESET-DONE',deleted end
  if rc==1 and deleted==0 then return 'FLOW-RESET-NONE',0 end
  return 'FLOW-RESET-FAILED',deleted
end

-- rst_enabled(config text): the LAST `option flow_reset_rst` line decides; on only for exactly 1 (no option,
-- no config, any other value -> off)
function M.rst_enabled(text)
  if type(text)~='string' then return false end
  local value=nil
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    local v=string.match(line,"^%s*option%s+flow_reset_rst%s+['\"]?([%w]*)['\"]?%s*$")
    if v then value=v end
  end
  return value=='1'
end

local function port(text)
  if type(text)~='string' or #text<1 or #text>5 or string.find(text,'^0') then return nil end
  local n=tonumber(text)
  if not n or n<1 or n>65535 then return nil end
  return text
end

-- flows(conntrack -D stdout) -> list of {src,dst,sport,dport}: the ORIGINAL direction of every printed TCP entry
-- (the first src=/dst=/sport=/dport= of the line), valid addresses and ports only, no duplicates, in order
function M.flows(out)
  local list,seen={},{}
  for line in string.gmatch(type(out)=='string' and out or '','[^\n]+') do
    local rest=string.match(line,'^%s*%[%u+%]%s+(.*)$') or string.match(line,'^%s*(.*)$')
    if string.find(rest,'^tcp%s') then
      local src,dst,sport,dport=string.match(rest,'src=(%S+)%s+dst=(%S+)%s+sport=(%d+)%s+dport=(%d+)')
      if src and M.ipv4(src) and M.ipv4(dst) and port(sport) and port(dport) then
        local key=src..' . '..dst..' . '..sport..' . '..dport
        if not seen[key] then seen[key]=true;list[#list+1]={src,dst,sport,dport} end
      end
    end
  end
  return list
end

-- rst_script(flows) -> the one nft batch (at most RST_MAX elements, each with the set's own timeout)
function M.rst_script(flows)
  local t,ttl='inet '..M.RST_TABLE,tostring(M.RST_TTL)..'s'
  local lines={
    'add table '..t,
    'add set '..t..' stale { type ipv4_addr . ipv4_addr . inet_service . inet_service; flags timeout; timeout '..ttl..'; }',
    'add chain '..t..' forward { type filter hook forward priority -300; policy accept; }',
    'flush chain '..t..' forward',
    'flush set '..t..' stale',
    'add rule '..t..' forward ct state new tcp flags & (syn | rst) == 0 ip saddr . ip daddr . tcp sport . tcp dport @stale counter reject with tcp reset comment "homensai-owned-rst"'}
  local elements={}
  for i=1,math.min(#flows,M.RST_MAX) do local f=flows[i];elements[i]=f[1]..' . '..f[2]..' . '..f[3]..' . '..f[4] end
  if #elements>0 then lines[#lines+1]='add element '..t..' stale { '..table.concat(elements,', ')..' }' end
  return table.concat(lines,'\n')..'\n'
end

-- rst_outcome(rc, timed_out) -> code of the nft batch
function M.rst_outcome(rc,timed_out)
  if timed_out or rc==124 or rc==143 or rc==137 then return 'FLOW-RESET-RST-TIMEOUT' end
  if rc==126 or rc==127 then return 'FLOW-RESET-RST-NO-TOOL' end
  if rc==0 then return 'FLOW-RESET-RST-DONE' end
  return 'FLOW-RESET-RST-FAILED'  -- nft refused the batch (most likely no nft_reject_inet module): nothing changed
end

-- run(ctx): ctx.config (text|nil), ctx.old_status / ctx.new_status (netifd status|nil),
-- ctx.exec(argv) -> rc, stdout, timed_out; ctx.log(line); ctx.rst(nft script) -> rc, timed_out (only used with
-- the expert opt-in). Returns {code=, deleted=, address=, rst=nil|code, tcp=, armed=}.
function M.run(ctx)
  local result={code='FLOW-RESET-OFF',deleted=0,address=nil}
  if not M.enabled(ctx.config) then return result end
  local old,new=M.address(ctx.old_status),M.address(ctx.new_status)
  result.address=old
  local code,deleted,out=nil,0,nil
  if not old or not new then code='FLOW-RESET-NO-ADDRESS'
  elseif old==new then code='FLOW-RESET-SAME-ADDRESS'
  else
    local ok,rc,text,timed_out=pcall(ctx.exec,M.argv(old))
    if ok then code,deleted=M.outcome(rc,text,timed_out);out=text else code='FLOW-RESET-FAILED' end
  end
  result.code=code;result.deleted=deleted
  if ctx.log then pcall(ctx.log,result.code..': address '..(old or 'none')..' deleted '..tostring(deleted)) end
  -- the active reset: only after a delete that ran (its printed entries are the flows), only with the opt-in
  if old and new and old~=new and M.rst_enabled(ctx.config) then
    local flows=M.flows(out)
    result.tcp=#flows;result.armed=math.min(#flows,M.RST_MAX)
    if type(ctx.rst)~='function' then result.rst='FLOW-RESET-RST-NO-TOOL'
    else
      local ok,rc,timed_out=pcall(ctx.rst,M.rst_script(flows))
      result.rst=ok and M.rst_outcome(rc,timed_out) or 'FLOW-RESET-RST-FAILED'
    end
    if result.rst~='FLOW-RESET-RST-DONE' then result.armed=0 end
    if ctx.log then pcall(ctx.log,result.rst..': tcp '..tostring(result.tcp)..' armed '..tostring(result.armed)..' ttl '..tostring(M.RST_TTL)) end
  end
  return result
end

-- remove(ctx) -> 'absent' | 'removed' | 'foreign' | 'failed'. Idempotent removal of the owned reset table at Stop, release of the
-- pair, uninstall and the emergency/restore path (R16 follow-up, review 08.11). ctx.exec(argv) -> rc, stdout, timed_out;
-- ctx.log(line). A missing table (or no nft) is not an error. Only a table carrying our rule comment is deleted. Silent on success
-- and when nothing is there; a refused or hung delete is FLOW-RESET-RST-FAILED in the log. Never raises.
M.REMOVE_LIST={'nft','list','table','inet',M.RST_TABLE}
M.REMOVE_DELETE={'nft','delete','table','inet',M.RST_TABLE}
function M.remove(ctx)
  local function failed(why)
    if ctx.log then pcall(ctx.log,'FLOW-RESET-RST-FAILED: the owned reset table could not be removed ('..why..')') end
    return 'failed'
  end
  local ok,rc,out,timed_out=pcall(ctx.exec,M.REMOVE_LIST)
  if not ok then return failed('list') end
  if timed_out or rc==124 or rc==143 or rc==137 then return failed('list timeout') end
  if rc~=0 then return 'absent' end
  if not string.find(type(out)=='string' and out or '','homensai-owned-rst',1,true) then return 'foreign' end
  local dok,drc,_,dtimed=pcall(ctx.exec,M.REMOVE_DELETE)
  if not dok or dtimed or drc~=0 then
    -- a table that vanished between list and delete is the wanted end state
    local lok,lrc,_,ltimed=pcall(ctx.exec,M.REMOVE_LIST)
    if lok and not ltimed and lrc~=0 and lrc~=124 and lrc~=143 and lrc~=137 then return 'removed' end
    return failed('delete')
  end
  return 'removed'
end

return M
