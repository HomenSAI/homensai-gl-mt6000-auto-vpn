-- a12-11 own early carry (Python twin: tests/test_own_carry.py): own_carry kernel pieces (byte parity) + pair.own_* (pair_own.lua).
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
pcall(require('canon').configure,{runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'})
local pair=require('pair')
local own=require('own_carry')
local count=0
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function test(name,fn)
  local ok,err=pcall(fn)
  if not ok then error('FAIL '..name..': '..tostring(err),0) end
  count=count+1
end
local TMP=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'
local RULES=table.concat({'0:\tfrom all lookup local','1:\tfrom all iif lo lookup 16800','800:\tfrom all lookup 9910 suppress_prefixlength 0',
  '6000:\tfrom all fwmark 0x1000/0xf000 lookup 1001','6000:\tfrom all fwmark 0xa000/0xf000 lookup 1011','6000:\tfrom all fwmark 0x8000/0xf000 lookup main',
  '9910:\tnot from all fwmark 0/0xf000 blackhole','9920:\tfrom all iif br-lan blackhole','32766:\tfrom all lookup main','32767:\tfrom all lookup default'},'\n')..'\n'
local ROUTES='default via 192.168.1.1 dev eth0 proto static src 192.168.1.2 metric 10 \ndefault dev wgclient1 table 1001 proto static scope link \ndefault dev ovpnclient1 table 1011 scope link \n'
local FILTER_GL=table.concat({'-A zone_lan_forward -m comment --comment "!fw3: Zone lan to ovpnclient1 forwarding policy" -j zone_ovpnclient1_dest_ACCEPT',
  '-A zone_lan_forward -m comment --comment "!fw3: Zone lan to wgclient1 forwarding policy" -j zone_wgclient1_dest_ACCEPT',
  '-A zone_wgclient1_dest_ACCEPT -o wgclient1 -m comment --comment "!fw3" -j ACCEPT',
  '-A zone_ovpnclient1_dest_ACCEPT -o ovpnclient1 -m comment --comment "!fw3" -j ACCEPT'},'\n')..'\n'
local NAT_GL=table.concat({'-A POSTROUTING -o wgclient1 -m comment --comment "!fw3" -j zone_wgclient1_postrouting',
  '-A POSTROUTING -o ovpnclient1 -m comment --comment "!fw3" -j zone_ovpnclient1_postrouting',
  '-A zone_ovpnclient1_postrouting -m comment --comment "!fw3" -j MASQUERADE',
  '-A zone_wgclient1_postrouting -m comment --comment "!fw3" -j MASQUERADE'},'\n')..'\n'
local PAYLOAD=table.concat({'*filter',':HOMENSAI_CARRY_FWD - [0:0]','-F HOMENSAI_CARRY_FWD','-A HOMENSAI_CARRY_FWD -i br-lan -o wgclient1 -j ACCEPT',
  '-A HOMENSAI_CARRY_FWD -i wgclient1 -o br-lan -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT','-I FORWARD 1 -j HOMENSAI_CARRY_FWD','COMMIT',
  '*nat',':HOMENSAI_CARRY_NAT - [0:0]','-F HOMENSAI_CARRY_NAT','-A HOMENSAI_CARRY_NAT -o wgclient1 -j MASQUERADE','-I POSTROUTING 1 -j HOMENSAI_CARRY_NAT',
  ':HOMENSAI_CARRY_DNS - [0:0]','-F HOMENSAI_CARRY_DNS','-A HOMENSAI_CARRY_DNS -i br-lan -p udp --dport 53 -j DNAT --to-destination 1.1.1.1:53',
  '-A HOMENSAI_CARRY_DNS -i br-lan -p tcp --dport 53 -j DNAT --to-destination 1.1.1.1:53','-I PREROUTING 1 -j HOMENSAI_CARRY_DNS','COMMIT'},'\n')..'\n'
local PAYLOAD_JUMPED=table.concat({'*filter',':HOMENSAI_CARRY_FWD - [0:0]','-F HOMENSAI_CARRY_FWD','-A HOMENSAI_CARRY_FWD -i br-lan -o wgclient1 -j ACCEPT',
  '-A HOMENSAI_CARRY_FWD -i wgclient1 -o br-lan -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT','COMMIT',
  '*nat',':HOMENSAI_CARRY_NAT - [0:0]','-F HOMENSAI_CARRY_NAT','-A HOMENSAI_CARRY_NAT -o wgclient1 -j MASQUERADE',
  ':HOMENSAI_CARRY_DNS - [0:0]','-F HOMENSAI_CARRY_DNS','-A HOMENSAI_CARRY_DNS -i br-lan -p udp --dport 53 -j DNAT --to-destination 1.1.1.1:53',
  '-A HOMENSAI_CARRY_DNS -i br-lan -p tcp --dport 53 -j DNAT --to-destination 1.1.1.1:53','COMMIT'},'\n')..'\n'

local function fw3_reload(text)
  local out={}
  for line in string.gmatch(text,'[^\n]+') do if not string.find(line,'!fw3',1,true) then out[#out+1]=line end end
  return table.concat(out,'\n')..'\n'
end
local function drop(text,line)
  local s,e=string.find(text,line,1,true)
  if not s then return text,false end
  return string.sub(text,1,s-1)..string.sub(text,e+1),true
end
-- a12-20: models iptables-restore --noflush (a declared chain is flushed and refilled, '-I HOOK 1 -j X' adds the jump), table 5100
-- (default dev + the blackhole default), 'ip route get', the LAN address and busybox nslookup. Python twin: test_own_carry.py Kernel
local function split(text) local o={};for l in string.gmatch(text,'[^\n]+') do o[#o+1]=l end;return o end
local function startswith(s,p) return string.sub(s,1,#p)==p end
local function kernel(routes)
  local k={routes=routes or ROUTES,filter='',nat='',own={},calls={},restored={},t5100={},raw='',raw_restored={},  -- a12-49: raw = our zone-0 pin
    get='1.1.1.1 dev wgclient1 table 1001 src 10.0.0.2 mark 0x1000 uid 0 \n    cache \n',
    addr='7: br-lan    inet 192.168.8.1/24 brd 192.168.8.255 scope global br-lan\\       valid_lft forever preferred_lft forever\n',
    dns='Server:\t\t192.168.8.1\nAddress:\t192.168.8.1#53\n\nNon-authoritative answer:\nName:\tone.one.one.one\nAddress: 1.1.1.1\n'}
  function k.restore(text)
    local tbl=nil
    for _,line in ipairs(split(text)) do
      if startswith(line,'*') then tbl=string.sub(line,2)
      elseif line~='COMMIT' and not startswith(line,'-F ') then
        if startswith(line,':') then
          local chain=string.match(line,'^:(%S+)')
          local keep={}
          for _,x in ipairs(split(k[tbl])) do
            if not startswith(x,':'..chain..' ') and not startswith(x,'-A '..chain..' ') then keep[#keep+1]=x..'\n' end
          end
          k[tbl]=table.concat(keep)..line..'\n'
        elseif startswith(line,'-I ') then
          -- a12-30: '-I HOOK 1' is the FIRST rule of the hook
          local hook,chain=string.match(line,'^%-I (%S+) 1 %-j (%S+)$')
          local rows,at={},nil
          for _,x in ipairs(split(k[tbl])) do rows[#rows+1]=x end
          for i,x in ipairs(rows) do if at==nil and startswith(x,'-A '..hook..' ') then at=i end end
          table.insert(rows,at or (#rows+1),'-A '..hook..' -j '..chain)
          local o={};for _,x in ipairs(rows) do o[#o+1]=x..'\n' end;k[tbl]=table.concat(o)
        elseif startswith(line,'-D ') then
          local hook,chain=string.match(line,'^%-D (%S+) %-j (%S+)$')
          local want='-A '..hook..' -j '..chain;local o,found={},false
          for _,x in ipairs(split(k[tbl])) do
            if not found and x==want then found=true else o[#o+1]=x..'\n' end
          end
          if not found then error('iptables-restore -D of a missing rule: '..want,0) end
          k[tbl]=table.concat(o)
        else k[tbl]=k[tbl]..line..'\n' end
      end
    end
  end
  function k.table() local o={};for _,x in ipairs(k.t5100) do o[#o+1]=x..'\n' end;return table.concat(o) end
  k.x=function(argv)
    local c=table.concat(argv,' ');k.calls[#k.calls+1]=c
    if c=='iptables-save -t filter' then return 0,k.filter end
    if c=='iptables-save -t nat' then return 0,k.nat end
    if c=='iptables-save -t raw' then return 0,k.raw end
    if c=='ip -4 route show table all' then
      local o=k.routes;for _,x in ipairs(k.t5100) do o=o..x..' table 5100\n' end;return 0,o
    end
    if c=='ip -4 route show table 5100' then return 0,k.table() end
    if c=='ip -4 rule show' then
      local out=RULES
      for _,t in ipairs(k.own) do out=out..'5000:\tfrom all iif br-lan lookup '..t..'\n' end
      return 0,out
    end
    local t=string.match(c,'^ip %-4 rule add prio 5000 iif br%-lan lookup (%S+)$')
    if t then k.own[#k.own+1]=t;return 0,'' end
    t=string.match(c,'^ip %-4 rule del prio 5000 iif br%-lan lookup (%S+)$')
    if t then
      for i,v in ipairs(k.own) do if v==t then table.remove(k.own,i);return 0,'' end end
      return 2,''
    end
    local dev=string.match(c,'^ip %-4 route replace default dev (%S+) table 5100$')
    if dev then
      local o={};for _,x in ipairs(k.t5100) do if not startswith(x,'default dev ') then o[#o+1]=x end end
      o[#o+1]='default dev '..dev..' scope link';k.t5100=o;return 0,''
    end
    if c=='ip -4 route replace blackhole default metric 65535 table 5100' then
      for _,x in ipairs(k.t5100) do if x=='blackhole default metric 65535' then return 0,'' end end
      k.t5100[#k.t5100+1]='blackhole default metric 65535';return 0,''
    end
    if c=='ip -4 route flush table 5100' then k.t5100={};return 0,'' end
    if startswith(c,'ip -4 route get 1.1.1.1 mark ') then return 0,k.get end
    if c=='ip -4 -o addr show dev br-lan' then return 0,k.addr end
    if argv[1]=='nslookup' then return 0,k.dns end
    if argv[1]=='iptables-restore' then
      local f=io.open(argv[#argv],'r');local text=f:read('*a');f:close()
      if startswith(text,'*raw') then k.raw_restored[#k.raw_restored+1]=text else k.restored[#k.restored+1]=text end
      k.restore(text)
      return 0,''
    end
    for _,spec in ipairs({{'filter','HOMENSAI_CARRY_FWD','FORWARD'},{'nat','HOMENSAI_CARRY_NAT','POSTROUTING'},{'nat','HOMENSAI_CARRY_DNS','PREROUTING'},
                          {'raw','HOMENSAI_CARRY_CTZ','PREROUTING'},{'filter','HOMENSAI_CARRY_IN','INPUT'},{'filter','HOMENSAI_CARRY_OUT','OUTPUT'}}) do
      local name,chain,hook=spec[1],spec[2],spec[3]
      if c=='iptables -w 5 -t '..name..' -D '..hook..' -j '..chain then
        local text,hit=drop(k[name],'-A '..hook..' -j '..chain..'\n');k[name]=text;return hit and 0 or 1,''
      end
      if c=='iptables -w 5 -t '..name..' -F '..chain then
        local o={};for _,x in ipairs(split(k[name])) do if not startswith(x,'-A '..chain..' ') then o[#o+1]=x..'\n' end end
        k[name]=table.concat(o);return 0,''
      end
      if c=='iptables -w 5 -t '..name..' -X '..chain then k[name]=(drop(k[name],':'..chain..' - [0:0]\n'));return 0,'' end
    end
    return 0,''
  end
  function k.writes()
    local o={}
    for _,c in ipairs(k.calls) do
      -- a12-49: the raw transaction (zone-0 pin) has its own tests ('a1249 zone ...')
      if (startswith(c,'iptables-restore') and string.sub(c,-4)~='.raw') or startswith(c,'ip -4 route replace') or startswith(c,'ip -4 rule add') or startswith(c,'ip -4 rule del') then o[#o+1]=c end
    end
    return o
  end
  function k.logged() local o={};for _,c in ipairs(k.calls) do if startswith(c,'logger ') then o[#o+1]=c end end;return o end
  return k
end
local function index(list,item) for i,v in ipairs(list) do if v==item then return i end end;return nil end

test('payload byte parity, no !fw3 comment',function()
  eq(own.payload('wgclient1','',''),PAYLOAD)
  eq(own.payload('wgclient1','-A FORWARD -j HOMENSAI_CARRY_FWD\n','-A POSTROUTING -j HOMENSAI_CARRY_NAT\n-A PREROUTING -j HOMENSAI_CARRY_DNS\n'),PAYLOAD_JUMPED)
  eq(string.find(PAYLOAD,'!fw3',1,true),nil)
end)
test('gl_table never the WAN',function()
  eq(own.gl_table(ROUTES,'wgclient1'),'1001');eq(own.gl_table(ROUTES,'ovpnclient1'),'1011')
  eq(own.gl_table(ROUTES,'eth0'),nil);eq(own.gl_table(ROUTES,'br-lan'),nil);eq(own.gl_table('','wgclient1'),nil)
  eq(own.gl_table('default dev wgclient1 table 5100 scope link \n','wgclient1'),nil)
end)
test('own_tables',function()
  local t=own.own_tables(RULES..'5000:\tfrom all iif br-lan lookup 1001\n5000:\tfrom all iif br-lan lookup 5100\n')
  eq(#t,2);eq(t[1],'1001');eq(t[2],'5100');eq(#own.own_tables(RULES),0)
end)
test('gl_ready',function()
  local ok,code=own.gl_ready(FILTER_GL,NAT_GL,RULES,ROUTES,'wgclient1');eq(ok,true);eq(code,nil)
  ok,code=own.gl_ready('',NAT_GL,RULES,ROUTES,'wgclient1');eq(code,'GL-FORWARD')
  ok,code=own.gl_ready(FILTER_GL,'',RULES,ROUTES,'wgclient1');eq(code,'GL-MASQ')
  ok,code=own.gl_ready(FILTER_GL,NAT_GL,RULES,'','wgclient1');eq(code,'GL-TABLE')
  ok,code=own.gl_ready(FILTER_GL,NAT_GL,'0:\tfrom all lookup local\n',ROUTES,'wgclient1');eq(code,'GL-RULE')
  ok,code=own.gl_ready(FILTER_GL,NAT_GL,RULES,ROUTES,'br-lan');eq(code,'GL-DEVICE')
end)
local OWN_RULE='5000:\tfrom all iif br-lan lookup 5100\n'
-- a12-20 (plug 12.11.2026 alpha12-18 P1 19:33: the carry looked up GL's table 1001 while rtp2.sh rebuilt it). Python twin:
-- test_own_carry.py ModuleTests test_a1220_*
test('a1220 install on our table even with a GL table, never via the WAN',function()
  local k=kernel()
  local t,code=own.install('wgclient1',k.x,TMP);eq(t,'5100');eq(code,nil)
  eq(k.restored[1],PAYLOAD)
  local restore=nil
  for i,c in ipairs(k.calls) do
    if restore==nil and string.find(c,'iptables-restore',1,true) then restore=i end
    eq(string.find(c,'eth0',1,true),nil);eq(string.find(c,' via ',1,true),nil)
  end
  local route=index(k.calls,'ip -4 route replace default dev wgclient1 table 5100')
  local hole=index(k.calls,'ip -4 route replace blackhole default metric 65535 table 5100')
  local rule=index(k.calls,'ip -4 rule add prio 5000 iif br-lan lookup 5100')
  eq(restore<route,true);eq(route<hole,true);eq(hole<rule,true)
  eq(#k.own,1);eq(k.own[1],'5100');eq(index(k.calls,'ip -4 rule add prio 5000 iif br-lan lookup 1001'),nil)
  eq(#k.logged(),0,'a first install is no repair')
  eq((own.intact('wgclient1',k.filter,k.nat,RULES..OWN_RULE,k.table())),true)
end)
test('a1230 a GL rule ahead of the DNS jump is found and put behind',function()
  local k=kernel();own.install('wgclient1',k.x,TMP)
  local function rules() return RULES..OWN_RULE end
  do local old='-A PREROUTING -j HOMENSAI_CARRY_DNS'..string.char(10);local at=string.find(k.nat,old,1,true);k.nat=string.sub(k.nat,1,at-1)..'-A PREROUTING -j policy_redirect'..string.char(10)..string.sub(k.nat,at) end
  local whole,why=own.intact('wgclient1',k.filter,k.nat,rules(),k.table())
  eq(whole,false);eq(why,'OWN-DNS-ORDER')
  k.calls={}
  eq((own.install('wgclient1',k.x,TMP)),'5100')
  local l=k.logged()
  eq(#l,2);eq(l[1],'logger -t homensai-vpn OWN-CARRY-REWRITTEN: OWN-DNS-ORDER on wgclient1')
  eq(l[2],'logger -t homensai-vpn OWN-CARRY-DNS-AHEAD: first nat PREROUTING rule was: -A PREROUTING -j policy_redirect')
  local text=k.restored[#k.restored]
  eq(string.find(text,'-D PREROUTING -j HOMENSAI_CARRY_DNS',1,true)<string.find(text,'-I PREROUTING 1 -j HOMENSAI_CARRY_DNS',1,true),true)
  local first=nil;for _,x in ipairs(split(k.nat)) do if startswith(x,'-A PREROUTING ') and first==nil then first=x end end
  eq(first,'-A PREROUTING -j HOMENSAI_CARRY_DNS')
  eq((own.intact('wgclient1',k.filter,k.nat,rules(),k.table())),true)
  k.calls={};eq((own.install('wgclient1',k.x,TMP)),'5100');eq(#k.writes(),0)
end)
test('a1230 the first install puts the jump ahead without a delete',function()
  local k=kernel();k.nat='-A PREROUTING -j policy_redirect\n'
  own.install('wgclient1',k.x,TMP)
  eq(string.find(k.restored[#k.restored],'-D PREROUTING',1,true),nil)
  local first=nil;for _,x in ipairs(split(k.nat)) do if startswith(x,'-A PREROUTING ') and first==nil then first=x end end
  eq(first,'-A PREROUTING -j HOMENSAI_CARRY_DNS')
end)
-- a12-46 (Python twin: test_own_carry.py test_a1246_lan_dns_flows_follow_the_divert_when_it_is_placed / dns_flows_reset_bounds)
test('a1246 lan dns flows follow the divert when it is placed',function()
  local reset='conntrack -D -f ipv4 -p udp --orig-port-dst 53'
  local function n(list) local c=0;for _,v in ipairs(list) do if v==reset then c=c+1 end end;return c end
  local k=kernel();k.nat='-A PREROUTING -j policy_redirect\n'
  eq(own.dns_placed(k.nat),false)
  own.install('wgclient1',k.x,TMP);eq(n(k.calls),1,'first placement')
  eq(own.dns_placed(k.nat),true)
  k.calls={};own.install('wgclient1',k.x,TMP);eq(n(k.calls),0,'intact')
  local keep={};for _,x in ipairs(k.t5100) do if not startswith(x,'default dev ') then keep[#keep+1]=x end end;k.t5100=keep
  k.calls={};own.install('wgclient1',k.x,TMP);eq(#k.writes()>0,true);eq(n(k.calls),0,'divert already in force')
  do local old='-A PREROUTING -j HOMENSAI_CARRY_DNS'..string.char(10);local at=string.find(k.nat,old,1,true);k.nat=string.sub(k.nat,1,at-1)..'-A PREROUTING -j policy_redirect'..string.char(10)..string.sub(k.nat,at) end
  k.calls={};own.install('wgclient1',k.x,TMP);eq(n(k.calls),1,'put back first')
  k.calls={};own.install('wgclient1',k.x,TMP,nil,false);eq(n(k.calls),0,'no DNS piece')
  k.calls={};own.remove(k.x,TMP);eq(n(k.calls),1,'remove')
  eq(own.dns_placed(k.nat),false)
end)
test('a1246 dns flows reset bounds',function()
  local k=kernel();eq(own.dns_flows_reset(k.x,'192.168.8.1'),true)
  eq(#k.calls,1);eq(k.calls[1],'conntrack -D -f ipv4 -p udp --orig-port-dst 53')
  eq(own.dns_flows_reset(function() return 1,'' end),true)
  eq(own.dns_flows_reset(function() return 127,'' end),false)
end)
test('install without a GL default uses table 5100 dev tunnel',function()
  local k=kernel('')
  eq((own.install('wgclient1',k.x,TMP)),'5100')
  eq(index(k.calls,'ip -4 route replace default dev wgclient1 table 5100')~=nil,true)
end)
test('switch: the new rule exists before the old one goes',function()
  local k=kernel();k.own={'1001'}
  eq((own.install('wgclient1',k.x,TMP)),'5100')
  eq(#k.own,1);eq(k.own[1],'5100')
  eq(index(k.calls,'ip -4 rule add prio 5000 iif br-lan lookup 5100')<index(k.calls,'ip -4 rule del prio 5000 iif br-lan lookup 1001'),true)
  k.calls={}
  eq((own.install('ovpnclient1',k.x,TMP)),'5100')
  eq(#k.own,1);eq(index(k.t5100,'default dev ovpnclient1 scope link')~=nil,true);eq(index(k.t5100,'default dev wgclient1 scope link'),nil)
  for _,c in ipairs(k.calls) do if c~='ip -4 rule show' then eq(string.find(c,'ip -4 rule',1,true),nil,'a move never drops the rule') end end
  eq(#k.logged(),0,'a move is no repair')
  eq((own.intact('ovpnclient1',k.filter,k.nat,RULES..OWN_RULE,k.table())),true)
end)
test('a1220 read first: nothing written while intact',function()
  local k=kernel();own.install('wgclient1',k.x,TMP);k.calls={}
  eq((own.install('wgclient1',k.x,TMP)),'5100');eq(#k.writes(),0);eq(#k.logged(),0)
end)
test('a1220 repair after a fw3 flush or a tunnel restart is logged',function()
  local function rules(k) local o=RULES;for _,t in ipairs(k.own) do o=o..'5000:\tfrom all iif br-lan lookup '..t..'\n' end;return o end
  local k=kernel();own.install('wgclient1',k.x,TMP)
  k.filter='';k.calls={}
  eq((own.install('wgclient1',k.x,TMP)),'5100')
  local l=k.logged();eq(#l,1);eq(l[1],'logger -t homensai-vpn OWN-CARRY-REWRITTEN: OWN-FORWARD on wgclient1')
  eq((own.intact('wgclient1',k.filter,k.nat,rules(k),k.table())),true)
  k.t5100={'blackhole default metric 65535'};k.calls={}
  local ok,code=own.intact('wgclient1',k.filter,k.nat,rules(k),k.table());eq(ok,false);eq(code,'OWN-ROUTE')
  own.install('wgclient1',k.x,TMP)
  eq(index(k.t5100,'default dev wgclient1 scope link')~=nil,true)
  eq(index(k.calls,'ip -4 rule add prio 5000 iif br-lan lookup 5100'),nil,'the rule stays')
  k.t5100={'default dev wgclient1 scope link'}
  ok,code=own.intact('wgclient1',k.filter,k.nat,rules(k),k.table());eq(code,'OWN-BLACKHOLE')
  k.nat=(drop(k.nat,'-A PREROUTING -j HOMENSAI_CARRY_DNS\n'));k.t5100={'default dev wgclient1 scope link','blackhole default metric 65535'}
  ok,code=own.intact('wgclient1',k.filter,k.nat,rules(k),k.table());eq(code,'OWN-DNS')
  ok,code=own.intact('wgclient1',k.filter,k.nat,RULES,k.table());eq(code,'OWN-RULE')
  ok,code=own.intact('wgclient1',k.filter,k.nat,rules(k)..'5000:\tfrom all iif br-lan lookup 1001\n',k.table());eq(code,'OWN-RULE')
  ok,code=own.intact('br-lan',k.filter,k.nat,rules(k),k.table());eq(code,'OWN-DEVICE')
end)
test('a1220 GL LAN proof pieces',function()
  eq(own.gl_mark(RULES,'1001'),'0x1000');eq(own.gl_mark(RULES,'1011'),'0xa000')
  eq(own.gl_mark(RULES,'1002'),nil);eq(own.gl_mark(RULES,nil),nil);eq(own.gl_mark(RULES,'1001; reboot'),nil)
  eq(own.gl_mark('6000:\tfrom all fwmark 0x1000 lookup 1001\n','1001'),'0x1000')
  local dev='wgclient1'
  eq(own.route_proof('1.1.1.1 dev wgclient1 table 1001 src 10.0.0.2 mark 0x1000 uid 0 \n    cache \n',dev),true)
  eq(own.route_proof('blackhole 1.1.1.1 table 9920 mark 0x1000 uid 0 \n',dev),false)
  eq(own.route_proof('unreachable 1.1.1.1 mark 0x1000 uid 0 \n',dev),false)
  eq(own.route_proof('1.1.1.1 via 192.168.1.1 dev eth0 src 192.168.1.2 mark 0x1000 uid 0 \n',dev),false,'the WAN')
  eq(own.route_proof('',dev),false);eq(own.route_proof('1.1.1.1 dev br-lan \n','br-lan'),false)
  eq(own.lan_address('7: br-lan    inet 192.168.8.1/24 brd 192.168.8.255 scope global br-lan\n'),'192.168.8.1')
  eq(own.lan_address('7: br-lan    inet 999.1.1.1/24 brd x\n'),nil)
  eq(own.lan_address('7: br-lan    inet6 fe80::1/64 scope link\n'),nil);eq(own.lan_address(''),nil)
  local new='Server:\t\t192.168.8.1\nAddress:\t192.168.8.1#53\n\nNon-authoritative answer:\nName:\tone.one.one.one\nAddress: 1.1.1.1\n'
  local old='Server:    192.168.8.1\nAddress 1: 192.168.8.1 console.gl-inet.com\n\nName:      one.one.one.one\nAddress 1: 1.1.1.1 one.one.one.one\n'
  eq(own.dns_proof(new),true);eq(own.dns_proof(old),true,'the old busybox format')
  eq(own.dns_proof(new.."\n*** Can't find one.one.one.one: No answer\n"),true,'a missing AAAA answer')
  eq(own.dns_proof('Server:\t\t192.168.8.1\nAddress:\t192.168.8.1#53\n\n;; connection timed out; no servers could be reached\n'),false)
  eq(own.dns_proof('Server:\t\t192.168.8.1\nAddress:\t192.168.8.1#53\n'),false,'the server line is no answer')
  eq(own.dns_proof('Name:\tone.one.one.one\nAddress: 2606:4700:4700::1111\n'),false,'IPv6 only')
  eq(own.dns_proof(''),false);eq(own.dns_proof(nil),false)
end)
test('a1220 ready needs the LAN proof',function()
  local k=kernel();k.filter=FILTER_GL;k.nat=NAT_GL
  local ok,code=own.ready('wgclient1',k.x);eq(ok,true);eq(code,nil)
  eq(index(k.calls,'ip -4 route get 1.1.1.1 mark 0x1000')~=nil,true);eq(index(k.calls,'nslookup one.one.one.one 192.168.8.1')~=nil,true)
  ok,code=own.ready('ovpnclient1',k.x);eq(code,'GL-ROUTE',"GL's mark for 1011 routes out of wgclient1")
  k.get='blackhole 1.1.1.1 table 9920 mark 0x1000 uid 0 \n'
  ok,code=own.ready('wgclient1',k.x);eq(code,'GL-ROUTE')
  k.get='1.1.1.1 dev wgclient1 table 1001 src 10.0.0.2 mark 0x1000 uid 0 \n';k.dns=';; connection timed out; no servers could be reached\n'
  ok,code=own.ready('wgclient1',k.x);eq(code,'GL-DNS')
  k.addr='';ok,code=own.ready('wgclient1',k.x);eq(code,'GL-LAN')
  k.filter='';local n=#k.calls
  ok,code=own.ready('wgclient1',k.x);eq(code,'GL-FORWARD')
  for i=n+1,#k.calls do eq(string.find(k.calls[i],'nslookup',1,true),nil,'the cheap checks first');eq(string.find(k.calls[i],'route get',1,true),nil) end
  k.filter=FILTER_GL
  local odd=function(argv) if table.concat(argv,' ')=='ip -4 rule show' then return 0,'6000:\tfrom all fwmark 4096 lookup 1001\n' end;return k.x(argv) end
  ok,code=own.ready('wgclient1',odd);eq(code,'GL-MARK','an unparsed mark keeps the carry (safe)')
end)
test('a1220 exec bounds the DNS question',function()
  local popen,execute=io.popen,os.execute
  local lines={}
  io.popen=function(cmd) lines[#lines+1]=cmd;return {read=function() return '__rc=0\n' end,close=function() return true end} end
  os.execute=function() return 0 end
  local ok,err=pcall(function()
    package.loaded['own_carry']=nil
    local fresh=require('own_carry')
    fresh.exec({'nslookup','one.one.one.one','192.168.8.1'});fresh.exec({'ip','-4','rule','show'})
    -- a12-41 (Nano round 10 twins): every other command bounded like Python's 10 s; a polled ask by proof_seconds
    eq(string.sub(lines[1],1,22),"timeout 3 'nslookup' '");eq(string.sub(lines[2],1,16),"timeout 10 'ip' ")
    fresh.exec({'nslookup','one.one.one.one','192.168.8.1'},fresh.DNS_POLL_PROOF_SECONDS);eq(string.sub(lines[3],1,22),"timeout 1 'nslookup' '")
    eq(fresh.DNS_PROOF_SECONDS,3)
  end)
  io.popen,os.execute=popen,execute;package.loaded['own_carry']=own
  if not ok then error(err,0) end
end)
test('fw3 reload keeps the own rules',function()
  local k=kernel()
  own.install('wgclient1',k.x,TMP)
  k.filter=fw3_reload(k.filter..FILTER_GL);k.nat=fw3_reload(k.nat..NAT_GL)
  eq(own.chain_present(k.filter,'HOMENSAI_CARRY_FWD'),true);eq(own.chain_present(k.nat,'HOMENSAI_CARRY_NAT'),true)
  eq(own.present(k.x),true)
end)
test('remove leaves nothing',function()
  local k=kernel();own.install('wgclient1',k.x,TMP)
  eq(own.present(k.x),true);eq(own.remove(k.x),true);eq(own.present(k.x),false);eq(#k.own,0)
end)

-- a12-26 A (plug alpha12-23/-24, 84 boots: LAN DNS lost 18.8 % via the WireGuard carrier, 35-38 % in the evening; one UDP question to
-- 1.1.1.1, no cache, no retry): while the carry is on, LAN DNS goes to our RAM-only caching dnsmasq bound to the tunnel devices.
-- Python twin: test_own_carry.py DnsCacheTests (byte parity of CONF / PAYLOAD_CACHE)
local CONF=table.concat({'# HomenS.AI Auto VPN: LAN DNS cache of the own carry (RAM only; removed with the carry)','# dev wgclient1 ifindex 12',
  'port=5354','listen-address=192.168.8.1','bind-interfaces','no-resolv','no-hosts','cache-size=1000',
  'all-servers','pid-file=/var/run/homensai-vpn/carry-dns.pid','address=/homensai-carry-probe.test/127.0.0.1',
  'servers-file=/var/run/homensai-vpn-dns/carry-dns.servers','server=1.1.1.1@wgclient1','server=9.9.9.9@wgclient1'},'\n')..'\n'
-- a12-41 (d): the other tunnels live in the servers-file (re-read on SIGHUP, no restart). Python twin: SERVERS / SERVERS_NONE
local SERVERS_HEAD='# HomenS.AI Auto VPN: other tunnels of the own carry DNS cache (re-read on SIGHUP)\n'
local SERVERS=SERVERS_HEAD..'# dev ovpnclient1 ifindex 14\nserver=1.1.1.1@ovpnclient1\n'
local function plain_replace(text,old,new)
  local s,e=string.find(text,old,1,true)
  while s do text=string.sub(text,1,s-1)..new..string.sub(text,e+1);s,e=string.find(text,old,s+#new,true) end
  return text
end
local PAYLOAD_CACHE=plain_replace(plain_replace(PAYLOAD,'-I FORWARD 1 -j HOMENSAI_CARRY_FWD\n','-I FORWARD 1 -j HOMENSAI_CARRY_FWD\n:HOMENSAI_CARRY_IN - [0:0]\n'
  ..'-F HOMENSAI_CARRY_IN\n-A HOMENSAI_CARRY_IN -i br-lan -p udp --dport 5354 -j ACCEPT\n'
  ..'-A HOMENSAI_CARRY_IN -i br-lan -p tcp --dport 5354 -j ACCEPT\n-I INPUT 1 -j HOMENSAI_CARRY_IN\n'
  ..':HOMENSAI_CARRY_OUT - [0:0]\n-F HOMENSAI_CARRY_OUT\n-A HOMENSAI_CARRY_OUT -o br-lan -p udp -m udp --sport 5354 -j RETURN\n'
  ..'-A HOMENSAI_CARRY_OUT -o wgclient1 -p udp -m udp --dport 53 -j ACCEPT\n-A HOMENSAI_CARRY_OUT -o wgclient1 -p tcp -m tcp --dport 53 -j ACCEPT\n-I OUTPUT 1 -j HOMENSAI_CARRY_OUT\n'),
  '--to-destination 1.1.1.1:53','--to-destination 192.168.8.1:5354')
local function write_file(path,text) local f=assert(io.open(path,'wb'));f:write(text);f:close() end
local function read_file(path) local f=io.open(path,'rb');if not f then return nil end;local t=f:read('*a');f:close();return t end
local function exists(path) return read_file(path)~=nil end
local cache_n=0
-- kernel() + a fake dnsmasq: 'sh -c exec dnsmasq -C <conf>' writes the pid file named in the conf and <proc>/<pid>/cmdline, 'kill'
-- removes <proc>/<pid>/cmdline. Python twin: CacheKernel
local function cache_kernel()
  cache_n=cache_n+1
  local root=TMP..'/a1226-cache-'..tostring(os.time())..'-'..tostring(cache_n)
  os.execute("rm -rf '"..root.."'; mkdir -p '"..root.."/run' '"..root.."/proc' '"..root.."/net/wgclient1' '"..root.."/net/ovpnclient1'")
  local k=kernel()
  k.root=root;k.run=root..'/run';k.start_rc=0;k.pid=4000;k.starts={};k.kills={};k.hups={};k.nat_at_kill={}
  function k.ifindex(dev,value) write_file(root..'/net/'..dev..'/ifindex',value..'\n') end
  k.ifindex('wgclient1','12');k.ifindex('ovpnclient1','14')
  local inner=k.x
  k.x=function(argv)
    if argv[1]=='sh' and argv[2]=='-c' and string.find(argv[3],'dnsmasq',1,true) then
      k.calls[#k.calls+1]='dnsmasq '..argv[#argv];k.starts[#k.starts+1]=argv[#argv]
      if k.start_rc~=0 then return k.start_rc,'' end
      local conf=read_file(argv[#argv])
      local pidfile=string.match(conf,'\npid%-file=([^\n]+)\n')
      k.pid=k.pid+1
      write_file(pidfile,tostring(k.pid)..'\n')
      os.execute("mkdir -p '"..root..'/proc/'..tostring(k.pid).."'")
      write_file(root..'/proc/'..tostring(k.pid)..'/cmdline','dnsmasq\0-C\0'..argv[#argv]..'\0')
      return 0,''
    end
    if argv[1]=='kill' and argv[2]=='-HUP' then
      k.calls[#k.calls+1]=table.concat(argv,' ');k.hups[#k.hups+1]=argv[3]
      return 0,''
    end
    if argv[1]=='kill' then
      k.calls[#k.calls+1]=table.concat(argv,' ');k.kills[#k.kills+1]=argv[2];k.nat_at_kill[#k.nat_at_kill+1]=k.nat
      os.remove(root..'/proc/'..argv[2]..'/cmdline')
      return 0,''
    end
    if argv[1]=='sleep' then return 0,'' end
    return inner(argv)
  end
  own.PROC=root..'/proc';own.SYS_NET=root..'/net';own.cache_memo=nil
  return k
end
local function cache_done() own.PROC='/proc';own.SYS_NET='/sys/class/net';own.cache_memo=nil;require('capabilities').forget() end
local function ctest(name,fn) test(name,function() local ok,err=pcall(fn);cache_done();if not ok then error(err,0) end end) end
local function crules(k) local o=RULES;for _,t in ipairs(k.own) do o=o..'5000:\tfrom all iif br-lan lookup '..t..'\n' end;return o end
local function cinstall(k,dev,others) return own.install(dev or 'wgclient1',k.x,k.run,{others=others or {}}) end
local function count_of(list,prefix) local n=0;for _,c in ipairs(list) do if startswith(c,prefix) then n=n+1 end end;return n end
ctest('a1226 dns cache: conf byte parity, only tunnel-bound upstreams',function()
  local devs={{dev='wgclient1',ifindex='12'},{dev='ovpnclient1',ifindex='14'}}
  eq(own.dns_conf('192.168.8.1','/var/run/homensai-vpn',devs),CONF)
  eq(own.dns_servers(devs),SERVERS);eq(own.dns_servers({devs[1]}),SERVERS_HEAD)
  for line in string.gmatch(CONF,'[^\n]+') do
    if startswith(line,'server=') then eq(string.match(line,'^server=[%d%.]+@(%w+)$')~=nil,true,line) end
  end
  eq(string.find(CONF,'resolv-file',1,true),nil);eq(string.find(CONF,'eth0',1,true),nil)
  local bad={{'999.1.1.1','/var/run/homensai-vpn',devs},{nil,'/var/run/homensai-vpn',devs},{'192.168.8.1','/var/run/../x',devs},
    {'192.168.8.1','relative',devs},{'192.168.8.1','/var/run/homensai-vpn',{}},
    {'192.168.8.1','/var/run/homensai-vpn',{{dev='br-lan',ifindex='3'}}},
    {'192.168.8.1','/var/run/homensai-vpn',{{dev='wgclient1',ifindex='0'}}},
    {'192.168.8.1','/var/run/homensai-vpn',{{dev='wgclient1 ',ifindex='12'}}}}
  for i,b in ipairs(bad) do eq(own.dns_conf(b[1],b[2],b[3]),nil,'bad '..i) end
end)
ctest('a1226 dns cache: payload byte parity',function()
  eq(own.payload('wgclient1','','','192.168.8.1'),PAYLOAD_CACHE)
  eq(own.payload('wgclient1','','',nil),PAYLOAD,'without the cache: as before')
  local jumped=own.payload('wgclient1','-A FORWARD -j HOMENSAI_CARRY_FWD\n-A INPUT -j HOMENSAI_CARRY_IN\n','','192.168.8.1')
  eq(string.find(jumped,'-I INPUT 1',1,true),nil)
end)
ctest('a1226 dns cache: install starts the cache before the redirect points to it',function()
  local k=cache_kernel()
  local t,code=cinstall(k);eq(t,'5100');eq(code,nil)
  local start=index(k.calls,'dnsmasq '..k.run..'/carry-dns.conf')
  local restore=nil;for i,c in ipairs(k.calls) do if startswith(c,'iptables-restore') then restore=i;break end end
  eq(start<restore,true);eq(k.restored[1],PAYLOAD_CACHE)
  eq(read_file(k.run..'/carry-dns.conf'),plain_replace(CONF,'/var/run/homensai-vpn',k.run));eq(read_file(k.run..'-dns/carry-dns.servers'),SERVERS_HEAD)
  local ok,why=own.intact('wgclient1',k.filter,k.nat,crules(k),k.table(),'192.168.8.1');eq(ok,true);eq(why,nil)
  ok,why=own.intact('wgclient1',k.filter,k.nat,crules(k),k.table());eq(ok,false);eq(why,'OWN-DNS')
  eq(#k.logged(),0)
  k.calls={}
  eq((cinstall(k)),'5100');eq(#k.writes(),0);eq(#k.starts,1,'no restart while intact')
end)
ctest('a1227 dns cache: the cache is probed before the redirect points to it',function()
  local k=cache_kernel()
  eq((cinstall(k)),'5100')
  local probe,restore
  for i,c in ipairs(k.calls) do
    if c=='nslookup -p 5354 homensai-carry-probe.test 192.168.8.1' and not probe then probe=i end
    -- a12-28 router fact: the MT3000 busybox rejects SERVER:PORT; never that form
    eq(string.find(c,'^nslookup .*%d:%d+$'),nil,'no SERVER:PORT form')
    if startswith(c,'iptables-restore') and not restore then restore=i end
  end
  eq(probe~=nil and restore~=nil and probe<restore,true)
end)
ctest('a1227 dns cache: a failed probe keeps the old redirect and logs once',function()
  local k=cache_kernel();k.dns=';; connection timed out; no servers could be reached\n'
  eq((cinstall(k)),'5100');eq(k.restored[1],PAYLOAD)
  local l=k.logged();eq(#l,1);eq(l[1],'logger -t homensai-vpn OWN-CARRY-DNS-CACHE-FAILED: probe failed; LAN DNS to 1.1.1.1 through wgclient1')
  eq(own.cache_pid(k.run),nil)
  k.calls={};cinstall(k);eq(#k.starts,1,'not retried by this process');eq(#k.logged(),0)
end)
-- a12-29: the probe form, the waits come from the capability map (capabilities.lua); Python twin test_a1229_* in test_own_carry.py
local function set_caps(k,fields)
  local caps=require('capabilities')
  local value=caps.defaults();value.known=true
  for f,v in pairs(fields) do value[f]=v end
  eq(caps.store(value,k.run),true);caps.forget()
end
local function probes(k) local o={};for _,c in ipairs(k.calls) do if startswith(c,'nslookup') then o[#o+1]=c end end;return table.concat(o,'|') end
ctest('a1229 dns cache: the default is -p without any capability probe command',function()
  local k=cache_kernel()
  eq((cinstall(k)),'5100');eq(probes(k),'nslookup -p 5354 homensai-carry-probe.test 192.168.8.1')
  for _,c in ipairs(k.calls) do eq(startswith(c,'timeout') or startswith(c,'busybox') or startswith(c,'gzip'),false,c) end
end)
ctest('a1229 dns cache: SERVER:PORT is used when it is the only form',function()
  local k=cache_kernel();set_caps(k,{nslookup_p=false,nslookup_server_port=true,nslookup_port='server_port'})
  eq((cinstall(k)),'5100');eq(probes(k),'nslookup homensai-carry-probe.test 192.168.8.1:5354');eq(k.restored[1],PAYLOAD_CACHE)
end)
ctest('a1229 dns cache: -port=N is the form of busybox 1.36',function()
  local k=cache_kernel();set_caps(k,{nslookup_p=false,nslookup_port_eq=true,nslookup_server_port=true,nslookup_port='port_eq'})
  eq((cinstall(k)),'5100');eq(probes(k),'nslookup -port=5354 homensai-carry-probe.test 192.168.8.1')
end)
ctest('a1229 dns cache: -p is preferred when both forms work',function()
  local k=cache_kernel();set_caps(k,{nslookup_p=true,nslookup_server_port=true,nslookup_port='p'})
  cinstall(k);eq(probes(k),'nslookup -p 5354 homensai-carry-probe.test 192.168.8.1')
end)
ctest('a1229 dns cache: no port form skips the cache and logs once',function()
  local k=cache_kernel();set_caps(k,{nslookup_p=false,nslookup_server_port=false,nslookup_port='none'})
  eq((cinstall(k)),'5100');eq(k.restored[1],PAYLOAD)
  eq(probes(k),'');eq(#k.starts,0)
  local l=k.logged();eq(#l,1);eq(l[1],'logger -t homensai-vpn OWN-CARRY-DNS-CACHE-FAILED: nslookup-port-unsupported; LAN DNS to 1.1.1.1 through wgclient1')
  k.calls={};cinstall(k);eq(#k.logged(),0,'once per configuration')
end)
ctest('a1229 dns cache: waits are whole seconds when fractional sleep is not real',function()
  local k=cache_kernel()
  local seen={}
  local function x(argv) seen[#seen+1]=table.concat(argv,' ');return k.x(argv) end
  eq(own.settle(x,k.run,true),false);eq(#seen,own.DNS_CACHE_WAIT);eq(seen[1],'sleep 0.1')
  set_caps(k,{sleep_fractional=false});seen={}
  eq(own.settle(x,k.run,true),false);eq(#seen,1);eq(seen[1],'sleep 1','the same total wait, whole seconds')
end)
ctest('a1229 dns cache: only the real executor probes',function()
  local caps=require('capabilities')
  local k=cache_kernel()
  local orig=caps.ensure;local asked=0
  caps.ensure=function() asked=asked+1;return caps.defaults() end
  own.caps(k.x,k.run);eq(asked,0)
  own.caps(own.exec,k.run);eq(asked,1)
  caps.ensure=orig
end)
ctest('a1227 dns cache: reconfiguration never leaves the redirect on a closed port',function()
  local k=cache_kernel()
  cinstall(k);cinstall(k,'ovpnclient1')  -- a12-41: a MOVED carrier still restarts the cache; another tunnel is a SIGHUP
  eq(#k.kills,1)
  eq(string.find(k.nat_at_kill[1],':5354',1,true),nil);eq(string.find(k.nat_at_kill[1],'--to-destination 1.1.1.1:53',1,true)~=nil,true)
  eq(string.find(k.nat,'--to-destination 192.168.8.1:5354',1,true)~=nil,true)
end)
ctest('a1226 dns cache: the other up tunnel and a move reconfigure it',function()
  local k=cache_kernel()
  cinstall(k);cinstall(k,'wgclient1',{'ovpnclient1'})
  -- a12-41 (d): the other tunnel is a servers-file change + SIGHUP: no restart, no redirect swap
  eq(#k.starts,1);eq(#k.kills,0);eq(#k.hups,1);eq(k.hups[1],'4001')
  eq(read_file(k.run..'-dns/carry-dns.servers'),SERVERS);eq(read_file(k.run..'/carry-dns.conf'),plain_replace(CONF,'/var/run/homensai-vpn',k.run))
  -- a12-45 (Nano round 12 finding 2): one atomic rewrite with the other tunnel's exemption row, the redirect stays on the cache
  eq(#k.restored,2);eq(string.find(k.restored[2],'-A HOMENSAI_CARRY_OUT -o ovpnclient1 -p udp -m udp --dport 53 -j ACCEPT',1,true)~=nil,true)
  eq(string.find(k.restored[2],'1.1.1.1:53',1,true),nil)
  k.calls={};cinstall(k,'wgclient1',{'ovpnclient1'});eq(#k.hups,1,'unchanged: neither HUP nor restart');eq(#k.writes(),0)
  cinstall(k,'wgclient1',{});eq(#k.hups,2,'the tunnel going away is a SIGHUP too');eq(read_file(k.run..'-dns/carry-dns.servers'),SERVERS_HEAD)
  cinstall(k,'wgclient1',{'ovpnclient1'})
  cinstall(k,'ovpnclient1',{'wgclient1'})
  eq(string.find(read_file(k.run..'/carry-dns.conf'),'server=1.1.1.1@ovpnclient1\nserver=9.9.9.9@ovpnclient1\n',1,true)~=nil,true)
  eq(string.find(read_file(k.run..'-dns/carry-dns.servers'),'server=1.1.1.1@wgclient1\n',1,true)~=nil,true)
  eq(#k.kills,1,'a moved carrier restarts it')
  eq((own.intact('ovpnclient1',k.filter,k.nat,crules(k),k.table(),'192.168.8.1')),true)
  k.ifindex('ovpnclient1','21')
  cinstall(k,'ovpnclient1',{'wgclient1'});eq(#k.starts,3);eq(string.find(read_file(k.run..'/carry-dns.conf'),'ifindex 21',1,true)~=nil,true)
end)
ctest('a1241 dns cache: a re-created other device restarts, it is not a SIGHUP',function()
  local k=cache_kernel()
  cinstall(k,'wgclient1',{'ovpnclient1'});eq(#k.starts,1)
  k.ifindex('ovpnclient1','31');k.calls={}
  cinstall(k,'wgclient1',{'ovpnclient1'})
  eq(#k.hups,0);eq(#k.starts,2);eq(string.find(read_file(k.run..'-dns/carry-dns.servers'),'ifindex 31',1,true)~=nil,true)
end)
-- a12-45 (router logread 'cannot read /var/run/homensai-vpn/carry-dns.servers: Permission denied'): the servers-file in its own 0755
-- directory, 0644 whatever the umask, so the dnsmasq that dropped root reads it. Python twin: test_a1245_*
local function mode_of(path)
  local h=io.popen("stat -c %a '"..path.."' 2>/dev/null");local m=h and h:read('*l');if h then h:close() end;return m
end
ctest('a1245 dns cache: the servers-file is readable by the dnsmasq that dropped root',function()
  local k=cache_kernel()
  os.execute("chmod 0700 '"..k.run.."'")
  local ok=pcall(function() cinstall(k,'wgclient1',{'ovpnclient1'}) end);eq(ok,true)
  eq(mode_of(k.run..'-dns'),'755');eq(mode_of(k.run..'-dns/carry-dns.servers'),'644')
  eq(string.find(read_file(k.run..'/carry-dns.conf'),'servers-file='..k.run..'-dns/carry-dns.servers'..string.char(10),1,true)~=nil,true)
  eq(read_file(k.run..'/carry-dns.servers'),nil,'never in the 0700 runtime directory')
  os.execute("chmod 0700 '"..k.run.."-dns'");cinstall(k,'wgclient1',{})
  eq(mode_of(k.run..'-dns'),'755','an older private directory is put right');eq(#k.hups,1)
  write_file(k.run..'/carry-dns.servers','old');eq(own.cache_stop(k.x,k.run),true)
  eq(read_file(k.run..'/carry-dns.servers'),nil,'the file of a12-41..44 goes with the cache');eq(read_file(k.run..'-dns/carry-dns.servers'),nil)
end)
ctest('a1245 dns cache: a symlinked servers directory is refused',function()
  local k=cache_kernel()
  os.execute("mkdir -p '"..k.root.."/elsewhere' && ln -s '"..k.root.."/elsewhere' '"..k.run.."-dns'")
  eq(own.dns_dir_ready(k.run),nil);cinstall(k);eq(#k.starts,0,'no cache without its own directory')
  eq(own.dns_dir('/var/run/homensai-vpn'),'/var/run/homensai-vpn-dns');eq(own.dns_dir('/var/run/homensai-vpn/'),'/var/run/homensai-vpn-dns')
end)
ctest('a1245 dns cache: intact asks for the OUTPUT jump on top and every tunnel exemption',function()
  -- Nano round 12 findings 1-2. Python twin: test_a1245_intact_asks_for_the_output_jump_on_top_and_every_tunnel_exemption
  local k=cache_kernel()
  cinstall(k,'wgclient1',{'ovpnclient1'})
  eq((own.intact('wgclient1',k.filter,k.nat,crules(k),k.table(),'192.168.8.1',true,{'ovpnclient1'})),true)
  local behind=plain_replace(k.filter,'-A OUTPUT -j HOMENSAI_CARRY_OUT\n','-A OUTPUT -j zone_gl_out\n-A OUTPUT -j HOMENSAI_CARRY_OUT\n')
  eq(behind~=k.filter,true)
  local ok,why=own.intact('wgclient1',behind,k.nat,crules(k),k.table(),'192.168.8.1',true,{'ovpnclient1'});eq(ok,false);eq(why,'OWN-DNS-CACHE')
  local kept={}
  for l in string.gmatch(k.filter,'[^\n]+') do if not string.find(l,'-o ovpnclient1 -p',1,true) then kept[#kept+1]=l end end
  local lost=table.concat(kept,'\n')..'\n'
  ok,why=own.intact('wgclient1',lost,k.nat,crules(k),k.table(),'192.168.8.1',true,{'ovpnclient1'});eq(ok,false);eq(why,'OWN-DNS-CACHE')
  eq((own.intact('wgclient1',lost,k.nat,crules(k),k.table(),'192.168.8.1',true,{})),true,'a tunnel that went away is not asked for')
end)
ctest('a1241 dns cache: hot_reloadable rules',function()
  local devs={{dev='wgclient1',ifindex='12'},{dev='ovpnclient1',ifindex='14'}}
  eq(own.hot_reloadable(SERVERS_HEAD,devs),true);eq(own.hot_reloadable(SERVERS,devs),true)
  eq(own.hot_reloadable((SERVERS:gsub('14','15')),devs),false);eq(own.hot_reloadable(nil,devs),false,'an unreadable file restarts')
end)
ctest('a1241 dns cache: upstream questions are accepted at the head of filter output',function()
  local k=cache_kernel()
  cinstall(k,'wgclient1',{'ovpnclient1'})
  local text=own.payload('wgclient1','','','192.168.8.1',true,{'ovpnclient1','br-lan','ovpnclient1','wgclient1'})
  local rows={}
  for line in string.gmatch(text,'[^\n]+') do if startswith(line,'-A HOMENSAI_CARRY_OUT ') then rows[#rows+1]=line end end
  eq(rows[1],'-A HOMENSAI_CARRY_OUT -o br-lan -p udp -m udp --sport 5354 -j RETURN')
  local want={}
  for _,d in ipairs({'wgclient1','ovpnclient1'}) do for _,p in ipairs({'udp','tcp'}) do want[#want+1]='-A HOMENSAI_CARRY_OUT -o '..d..' -p '..p..' -m '..p..' --dport 53 -j ACCEPT' end end
  eq(#rows,5);for i=1,4 do eq(rows[i+1],want[i]) end
  eq(own.payload('wgclient1','','',nil,true,{'ovpnclient1'}),PAYLOAD,'no cache: no exemption')
  eq((own.intact('wgclient1',k.filter,k.nat,crules(k),k.table(),'192.168.8.1')),true)
  local old='';for line in string.gmatch(k.filter,'[^\n]+') do if not string.find(line,' --dport 53 -j ACCEPT',1,true) then old=old..line..'\n' end end
  local ok,why=own.intact('wgclient1',old,k.nat,crules(k),k.table(),'192.168.8.1');eq(ok,false);eq(why,'OWN-DNS-CACHE')
  eq((own.intact('wgclient1',old,k.nat,crules(k),k.table(),nil,false)),true,'handed over: no DNS piece asked for')
end)
-- a12-41 (Nano round 10 G1 / round 9 P3 dns-fallback-unchecked). Python: test_a1241_output_jump_back_to_the_top_failed_fallback_and_refused_hup,
-- test_a1241_a_refused_hup_restarts_the_cache
ctest('a1241 dns cache: output jump on top, failed fallback, refused HUP',function()
  local behind=own.payload('wgclient1','-A OUTPUT -j zone_x\n-A OUTPUT -j HOMENSAI_CARRY_OUT\n','','192.168.8.1')
  eq(string.find(behind,'-D OUTPUT -j HOMENSAI_CARRY_OUT\n-I OUTPUT 1 -j HOMENSAI_CARRY_OUT\n',1,true)~=nil,true)
  local ahead=own.payload('wgclient1','-A OUTPUT -j HOMENSAI_CARRY_OUT\n-A OUTPUT -j zone_x\n','','192.168.8.1')
  eq(string.find(ahead,'-D OUTPUT',1,true),nil);eq(string.find(ahead,'-I OUTPUT 1',1,true),nil)
  local k=cache_kernel();cinstall(k)
  local x=function(argv) if argv[1]=='iptables-restore' then return 1,'' end;return k.x(argv) end
  own.install('ovpnclient1',x,k.run,{others={}})
  eq(#k.kills,0,'never killed while the redirect may point to it')
  local found=false;for _,l in ipairs(k.logged()) do if string.find(l,'OWN-CARRY-DNS-CACHE-FAILED: dns-fallback;',1,true) then found=true end end
  eq(found,true)
  k=cache_kernel();cinstall(k)
  local y=function(argv) if argv[1]=='kill' and argv[2]=='-HUP' then return 1,'' end;return k.x(argv) end
  own.install('wgclient1',y,k.run,{others={'ovpnclient1'}})
  eq(#k.starts,2,'a refused SIGHUP: the instance is restarted')
end)
ctest('a1226 dns cache: a dead instance is restarted without an iptables write',function()
  local k=cache_kernel();cinstall(k);os.remove(k.root..'/proc/4001/cmdline');k.calls={}
  eq((cinstall(k)),'5100');eq(#k.starts,2);eq(#k.writes(),0)
end)
ctest('a1226 dns cache: fail-safe keeps the old redirect and logs once',function()
  local k=cache_kernel();k.start_rc=1
  eq((cinstall(k)),'5100');eq(k.restored[1],PAYLOAD,'the redirect to 1.1.1.1:53 as before')
  local l=k.logged();eq(#l,1);eq(l[1],'logger -t homensai-vpn OWN-CARRY-DNS-CACHE-FAILED: start rc 1; LAN DNS to 1.1.1.1 through wgclient1')
  eq(exists(k.run..'/carry-dns.conf'),false)
  eq((own.intact('wgclient1',k.filter,k.nat,crules(k),k.table())),true)
  k.calls={};cinstall(k)
  eq(#k.starts,1,'not retried by this process');eq(#k.logged(),0);eq(#k.writes(),0)
  k.start_rc=0;cinstall(k,'wgclient1',{'ovpnclient1'})
  eq(#k.starts,2,'a new configuration is tried');eq(string.find(k.nat,'--to-destination 192.168.8.1:5354',1,true)~=nil,true)
end)
ctest('a1226 dns cache: fail-safe without a LAN address or ifindex',function()
  local k=cache_kernel();k.addr=''
  cinstall(k);eq(#k.starts,0);eq(k.restored[1],PAYLOAD)
  local l=k.logged();eq(#l,1);eq(l[1],'logger -t homensai-vpn OWN-CARRY-DNS-CACHE-FAILED: no LAN address; LAN DNS to 1.1.1.1 through wgclient1')
  own.cache_memo=nil;k.addr=kernel().addr;os.remove(k.root..'/net/wgclient1/ifindex');k.calls={}
  cinstall(k);eq(#k.starts,0)
  l=k.logged();eq(#l,1);eq(l[1],'logger -t homensai-vpn OWN-CARRY-DNS-CACHE-FAILED: no ifindex of wgclient1; LAN DNS to 1.1.1.1 through wgclient1')
end)
ctest('a1226 dns cache: remove takes the redirect first, then the cache',function()
  local k=cache_kernel();cinstall(k);eq(own.present(k.x,k.run),true)
  eq(own.remove(k.x,k.run),true)
  local redirect=index(k.calls,'iptables -w 5 -t nat -D PREROUTING -j HOMENSAI_CARRY_DNS')
  local accept=index(k.calls,'iptables -w 5 -t filter -D INPUT -j HOMENSAI_CARRY_IN')
  local kill=index(k.calls,'kill 4001')
  eq(redirect<accept,true);eq(accept<kill,true)
  eq(own.present(k.x,k.run),false);eq(exists(k.run..'/carry-dns.conf'),false);eq(exists(k.run..'/carry-dns.pid'),false)
  eq(string.find(k.filter,'HOMENSAI_CARRY_IN',1,true),nil)
end)
ctest('a1226 dns cache: a leftover cache alone is present and goes',function()
  local k=cache_kernel();cinstall(k);k.filter='';k.nat='';k.own={}
  eq(own.present(k.x,k.run),true,'the instance alone')
  eq(own.remove(k.x,k.run),true);eq(index(k.calls,'kill 4001')~=nil,true);eq(own.present(k.x,k.run),false)
end)
ctest('a1226 dns cache: a foreign pid is never killed',function()
  local k=cache_kernel();cinstall(k)
  os.execute("mkdir -p '"..k.root.."/proc/77'")
  write_file(k.root..'/proc/77/cmdline','/usr/sbin/dnsmasq\0-C\0/var/etc/dnsmasq.conf.cfg01411c\0')
  write_file(k.run..'/carry-dns.pid','77\n')
  eq(own.cache_pid(k.run),nil)
  own.remove(k.x,k.run);eq(index(k.calls,'kill 77'),nil)
end)

-- pair.own_* (pair_own.lua)
local keys={'carry_marker','carry_store','boot_carry','fast_boot_write','read_state','carry_journal_phase','carry_session_live','carry_lock','carry_unlock','carry_busy','carry_rollback_live','boot_rebuild_pending','own_revision','boot_keeps_carry'}
local orig={}
for _,k in ipairs(keys) do orig[k]=pair[k] end
local orig_br=package.loaded['boot_resume']
local orig_durable=package.loaded['durable']
local function world(profiles,devs)
  for _,k in ipairs(keys) do pair[k]=orig[k] end
  profiles=profiles or {'A','B'};devs=devs or {'wgclient1','ovpnclient1'}
  local c={ev={},clock=74,wanted=true,phase=nil,marker=nil,logs={}}
  local b={up={},probe={},graph=false,first='t1',ready=false,present=false}
  for _,p in ipairs(profiles) do b.up[p]=true;b.probe[p]=true end
  function b.carry_platform() return true end
  function b.policy() return {settings={}} end
  function b.carry_pair() local o={};for i,p in ipairs(profiles) do o[i]={id=p,interface=devs[i]} end;return o end
  function b.tunnel_up(m) return b.up[m.id]==true end
  function b.tunnel_device(m) return m.interface end
  function b.recheck(id) c.ev[#c.ev+1]={'probe',id};return b.probe[id] end
  function b.carry_view()
    c.ev[#c.ev+1]={'view'}
    if not b.graph then error({code='BOOT-CARRY-GRAPH'},0) end
    return {profiles={profiles[1],profiles[2]},tunnels={'t1','t2'},kernel_first=b.first}
  end
  function b.carry_build() c.ev[#c.ev+1]={'build'};error({code='VENDOR-WORKER-BUSY'},0) end
  function b.carry_swap(id) c.ev[#c.ev+1]={'swap',id};b.first=(id==profiles[1]) and 't1' or 't2' end
  b.refuse={}
  function b.own_install(dev)
    c.ev[#c.ev+1]={'install',dev}
    if b.refuse[dev] then error({code='OWN-CARRY-IPTABLES'},0) end
    b.present=true;return '1001'
  end
  function b.own_remove() c.ev[#c.ev+1]={'remove'};if b.stuck then return false end;b.present=false;return true end
  function b.own_present() return b.present end
  function b.own_ready(dev) c.ev[#c.ev+1]={'ready',dev};return b.ready end
  function b.flow_reset(old,new) c.ev[#c.ev+1]={'reset',old,new};return {code='FLOW-RESET-DONE',deleted=3} end
  function b.health() error('health is never called by the own carry',0) end
  c.b=b
  package.loaded['boot_resume']={wanted=function() return c.wanted end}
  package.loaded['durable']={log=function(text) c.logs[#c.logs+1]=text end,boot_step=function() end}
  pair.carry_marker=function() return c.marker end
  pair.carry_store=function(_,row) local copy={};for k,v in pairs(row) do copy[k]=v end;c.marker=copy;return copy end
  pair.boot_carry=function() end
  pair.fast_boot_write=function() end
  pair.read_state=function() return nil end
  pair.carry_journal_phase=function() return true,c.phase end
  pair.carry_session_live=function() return false end
  -- a12-24 review G1: a RAM file system (the session run mark) and this boot's id; E2: the uptime memo per world
  c.files={};c.boot='b1'
  c.env={run={clock=function() return c.clock end,fs={read=function(path) if path=='/proc/sys/kernel/random/boot_id' then return c.boot..string.char(10) end;return c.files[path] end,
    write_atomic=function(path,text) c.files[path]=text end}},runtime=TMP,persist=TMP,backend=b}
  pair.own_uptime_reset()
  return c
end
local function has(ev,name,a) for _,e in ipairs(ev) do if e[1]==name and (a==nil or e[2]==a) then return true end end;return false end
local function last(ev,name) local n=nil;for i,e in ipairs(ev) do if e[1]==name then n=i end end;return n end
-- the placements: a12-20 repairs (the read-first own_install of the same carrier at every check) are folded in
local function installs(ev) local o={};for _,e in ipairs(ev) do if e[1]=='install' and o[#o]~=e[2] then o[#o+1]=e[2] end end;return o end
local function resets(ev) local o={};for _,e in ipairs(ev) do if e[1]=='reset' then o[#o+1]=e[2]..'>'..e[3] end end;return table.concat(o,',') end
local function swaps(ev) local o={};for _,e in ipairs(ev) do if e[1]=='swap' then o[#o+1]=e[2] end end;return o end

test('no own support: the a12-10 path',function()
  local c=world();c.b.own_install=nil;eq(pair.own_step(c.env),'NONE')
end)
test('own carry at tunnel-up while the vendor worker is busy',function()
  local c=world()
  eq(pair.own_step(c.env),'OWN-ON')
  eq(installs(c.ev)[1],'wgclient1');eq(#installs(c.ev),1);eq(has(c.ev,'build'),false)
  eq(c.marker.own,true);eq(c.marker.carrier,'A');eq(c.marker.dev,'wgclient1');eq(c.marker.early,true)
end)
test('hand-off only after GL is verified twice',function()
  -- a12-20: before the session of this boot begins (OWN_BEGIN_WAIT from own_at) there is no hand-off at all (OWN-BEGIN-WAIT)
  local c=world();pair.own_step(c.env);local W=74+pair.OWN_BEGIN_WAIT
  c.clock=W;eq(pair.own_step(c.env),'OWN');eq(has(c.ev,'remove'),false)
  c.b.ready=true;c.b.graph=true;c.clock=W+1;eq(pair.own_step(c.env),'OWN-GL-SEEN');eq(has(c.ev,'remove'),false)
  c.clock=W+6;eq(pair.own_step(c.env),'HANDED')
  eq(last(c.ev,'ready')<last(c.ev,'remove'),true);eq(last(c.ev,'view')<last(c.ev,'remove'),true)
  eq(c.marker.own,false);eq(c.marker.done,true);eq(c.marker.handed_at.value or c.marker.handed_at,W+6)
end)
test('Stop removes',function()
  local c=world();pair.own_step(c.env)
  c.wanted=false;eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED')
  eq(has(c.ev,'remove'),true);eq(c.marker.own,false);eq(c.marker.done,true)
end)
test('a1220 the session begin never releases the carry',function()
  -- a12-11 / P7-boot: the begin released the carry once the stock graph routed the LAN by the carrier. a12-20 (plug alpha12-18 P2):
  -- never - begin keeps its guard VPN-only on the carry and own_step's SESSION-GL releases after the proof. Python twin:
  -- test_own_carry.py test_a1220_the_session_begin_never_releases_the_carry
  local c=world();pair.own_step(c.env)
  for _,s in ipairs({{false,false,'t1'},{true,false,'t1'},{true,true,'t2'},{true,true,'t1'}}) do
    c.b.ready,c.b.graph,c.b.first=s[1],s[2],s[3]
    eq(pair.own_session_release(c.env),true);eq(has(c.ev,'remove'),false);eq(has(c.ev,'swap'),false);eq(c.marker.own,true)
  end
  local n=0;for _,l in ipairs(c.logs) do if string.find(l,'own carry kept at the begin of the session',1,true) then n=n+1 end end
  local bk=c.marker.begin_kept;if type(bk)=='table' then bk=bk.value end
  eq(n,1,'one line per boot');eq(bk,74)
  pair.carry_marker=function() error('ram') end
  eq(pair.own_session_release(c.env),true,'nothing is changed: the begin may go on')
end)
test('begin guard VPN-only while the own carry is on an up tunnel (P7-boot)',function()
  -- begin's self-releasing FULL block (nft forward hook, priority -310) dropped the LAN the own carry carried. Python twin: test_own_carry.py
  local c=world()
  c.b.devices=function() return {'wgclient1'} end
  eq(pair.own_vpn_guard(c.env),false)             -- no own carry: begin's full block as before
  pair.own_step(c.env)
  eq(pair.own_vpn_guard(c.env),true)
  c.b.devices=function() return {'ovpnclient1'} end
  eq(pair.own_vpn_guard(c.env),false)             -- the carrier's tunnel is not up
  c.b.devices=function() error({code='GUARD-DEVICE-UNVERIFIED'},0) end
  eq(pair.own_vpn_guard(c.env),false)             -- missing data never becomes VPN-only
  c.b.devices=function() return {'wgclient1'} end
  c.wanted=false;pair.own_step(c.env)             -- Stop: the own carry goes
  eq(pair.own_vpn_guard(c.env),false)
end)
test('calm boot: a session of this boot does not block the own carry (a12-10 field bug)',function()
  local c=world()
  local rs,live=pair.read_state,pair.carry_session_live
  pair.read_state=function() return {phase='STARTING'} end;pair.carry_session_live=function() return true end
  local st=pair.own_step(c.env)
  pair.read_state,pair.carry_session_live=rs,live
  eq(st,'OWN-ON');eq(installs(c.ev)[1],'wgclient1')
end)
-- a12-14 B (plug 12.11.2026 alpha12-12/13 P1: the session's kernel proof never passed while our rule 5000 stayed -> Auto not back
-- in 900 s). Python twin: test_own_carry.py SessionBoundTests
test('a12-14 B: no session keeps the hand-off path',function()
  local c=world();eq(pair.own_step(c.env),'OWN-ON')
  c.clock=74+pair.OWN_SESSION_CEILING+30;eq(pair.own_step(c.env),'OWN');eq(has(c.ev,'remove'),false)
end)
-- a12-17 (12.11.2026 alpha12-15 P10: the 240 s bound released the carry while HELD KERNEL-POLICY-UNVERIFIED ~9 min -> 533 s gap)
test('a12-17: a session keeps the carry past 240 s while GL does not route, then the ceiling',function()
  local c=world();eq(pair.own_step(c.env),'OWN-ON');pair.carry_session_live=function() return true end
  for _,clock in ipairs({80,74+240,74+600}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  eq(has(c.ev,'remove'),false);eq(c.marker.own,true)
  c.clock=74+pair.OWN_SESSION_CEILING;eq(pair.own_step(c.env),'OWN-SESSION-BOUND')
  eq(has(c.ev,'remove'),true);eq(c.marker.own,false);eq(c.marker.released,'SESSION-BOUND')
end)
test('a12-17: GL routing must hold OWN_READY_HOLD s, a flap resets it',function()
  local c=world();eq(pair.own_step(c.env),'OWN-ON');pair.carry_session_live=function() return true end
  c.b.graph=true;c.b.first='t1';c.b.ready=true
  local function fv(v) if type(v)=='table' then return v.value end;return v end
  c.clock=300;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(fv(c.marker.session_ready_since),300)
  c.b.ready=false;c.clock=303;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(c.marker.session_ready_since,nil,'reset')
  c.b.ready=true;c.clock=304;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.clock=308;eq(pair.own_step(c.env),'OWN-SESSION-WAIT','less than OWN_READY_HOLD');eq(has(c.ev,'remove'),false)
  c.clock=309;eq(pair.own_step(c.env),'OWN-SESSION-HANDED')
  eq(has(c.ev,'remove'),true);eq(#swaps(c.ev),0);eq(c.marker.released,'SESSION-GL')
end)
test('a12-17: Stop during a session releases at once',function()
  local c=world();eq(pair.own_step(c.env),'OWN-ON');pair.carry_session_live=function() return true end
  c.clock=400;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.wanted=false;c.clock=401;eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED')
  eq(has(c.ev,'remove'),true);eq(c.marker.own,false);eq(c.marker.released,'BOOT-CARRY-NOT-WANTED')
end)
test('a12-14 B: the kernel proof accepts our table during a session only',function()
  local c=world();eq(pair.own_step(c.env),'OWN-ON')
  pair.carry_rollback_live=function() return false end
  eq(pair.rollback_carry_table(c.env),nil,'no session, no rollback: strict')
  pair.carry_session_live=function() return true end
  eq(pair.rollback_carry_table(c.env),'1001')
  eq(pair.OWN_SESSION_CEILING,3600);eq(pair.OWN_SESSION_HOLD,nil,'the 240 s bound is gone')
end)
test('a12-15: a session hands off the moment GL routes the LAN, without a swap',function()
  -- a12-21 A: A (WireGuard) placed first, its probe fails, B takes the carry make-before-break (a12-26 C: after OWN_FAIL_SPAN s)
  local function fv(v) if type(v)=='table' then return v.value end;return v end
  local function logged(c,text) local n=0;for _,l in ipairs(c.logs) do if string.find(l,text,1,true) then n=n+1 end end;return n end
  local c=world();c.b.probe.A=false;eq(pair.own_step(c.env),'OWN-ON')
  c.clock=75;pair.own_step(c.env);c.clock=77;eq(pair.own_step(c.env),'OWN-ON');eq(c.marker.carrier,'B')
  local i=installs(c.ev);eq(#i,2);eq(i[1],'wgclient1');eq(i[2],'ovpnclient1')
  pair.carry_session_live=function() return true end;c.clock=90
  eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.b.graph=true;c.b.first='t1';c.clock=95;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.b.ready=true;c.clock=96;eq(pair.own_step(c.env),'OWN-SESSION-WAIT','GL routes, not yet for OWN_READY_HOLD s')
  -- a12-21 B (changed consciously; was: released onto A at 101 s): A still fails OUR probe -> kept on B, one line
  c.clock=101;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(has(c.ev,'remove'),false)
  eq(fv(c.marker.follow_kept),101);eq(logged(c,'no release that changes the egress'),1)
  -- a12-21 review D2: one follow attempt per OWN_CHECK_EVERY - the next one is due at 106 s
  c.b.probe.A=true;c.clock=102;eq(pair.own_step(c.env),'OWN-SESSION-WAIT','follow back-off');eq(c.marker.carrier,'B')
  c.clock=106;eq(pair.own_step(c.env),'OWN-ON');eq(c.marker.carrier,'A');eq(has(c.ev,'remove'),false)
  eq(c.marker.follow_kept,nil);eq(c.marker.session_ready_since,nil)
  c.clock=107;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.clock=112;eq(pair.own_step(c.env),'OWN-SESSION-HANDED')
  eq(#swaps(c.ev),0);eq(has(c.ev,'remove'),true);eq(c.marker.released,'SESSION-GL')
  eq(resets(c.ev),'A>B,B>A','no reset at the release itself')
end)
test('a12-15: no hand-off to a down tunnel',function()
  local c=world();eq(pair.own_step(c.env),'OWN-ON');pair.carry_session_live=function() return true end
  c.b.graph=true;c.b.ready=true;c.b.first='t2';c.b.up.B=false;c.clock=96
  eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(has(c.ev,'remove'),false)
end)
-- alpha12-16 (plug 12.11.2026 alpha12-15 P1: the resumed session's switch at ~166 s released the carry by 'JOURNAL' while GL's LAN
-- path came only at ~229-238 s -> a 78 s gap). Python twin: test_own_carry.py SessionSwitchTests
local function fv(v) if type(v)=='table' then return v.value end;return v end
local function sw_world(session)
  local c=world();eq(pair.own_step(c.env),'OWN-ON')
  pair.carry_rollback_live=function() return false end
  c.phase='APPLYING'
  if session~=false then pair.carry_session_live=function() return true end end
  return c
end
test('alpha12-16: a live switch of the session keeps the carry, marked once',function()
  local c=sw_world();c.clock=166
  eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(fv(c.marker.switch_kept),166)
  c.clock=170;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(fv(c.marker.switch_kept),166,'logged once')
  eq(has(c.ev,'remove'),false);eq(c.marker.own,true);eq(#installs(c.ev),1,'a12-20: repairs of the same carrier are folded')
end)
test('alpha12-16: a live switch hands off when GL routes the LAN',function()
  -- a12-24 (changed consciously; was: released at 175 s inside the live switch): the hold starts after the journal settled
  local c=sw_world();c.clock=166;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.b.graph=true;c.b.first='t1';c.b.ready=true;c.clock=170
  eq(pair.own_step(c.env),'OWN-SESSION-WAIT','a12-17: GL must route for OWN_READY_HOLD s')
  c.clock=175;eq(pair.own_step(c.env),'OWN-SESSION-WAIT','a12-24: not inside the live switch')
  eq(c.marker.session_ready_since,nil);eq(has(c.ev,'remove'),false)
  c.phase='ROLLED-BACK';c.clock=180;eq(pair.own_step(c.env),'OWN-SESSION-WAIT','the hold starts after the switch')
  eq(fv(c.marker.session_ready_since),180)
  c.clock=185
  eq(pair.own_step(c.env),'OWN-SESSION-HANDED');eq(c.marker.released,'SESSION-GL');eq(#swaps(c.ev),0);eq(has(c.ev,'remove'),true)
end)
test('alpha12-16: a live switch releases after the bound',function()
  local c=sw_world();c.clock=74+pair.OWN_SESSION_CEILING
  eq(pair.own_step(c.env),'OWN-SESSION-BOUND');eq(has(c.ev,'remove'),true);eq(c.marker.released,'SESSION-BOUND')
end)
test('alpha12-16: a live switch without a session releases as before',function()
  local c=sw_world(false);c.clock=166
  eq(pair.own_step(c.env),'JOURNAL');eq(has(c.ev,'remove'),true);eq(c.marker.own,false);eq(c.marker.released,'JOURNAL')
  eq(c.marker.switch_kept,nil)
end)
test('alpha12-16: a live switch never places a carry',function()
  local c=world();pair.carry_rollback_live=function() return false end
  c.phase='APPLYING';pair.carry_session_live=function() return true end
  eq(pair.own_step(c.env),'JOURNAL');eq(#installs(c.ev),0);eq(has(c.ev,'remove'),false);eq(has(c.ev,'probe'),false)
end)
test('alpha12-16 + a1220: a live switch with failed probes: no move, kept or released only onto GL',function()
  -- a12-20: never released to nothing; released (PROBE) onto GL's other proven tunnel with the carrier's flows reset.
  -- Python twin: test_own_carry.py test_live_switch_probe_fails_no_move_kept_or_released_only_onto_gl
  local c=sw_world();c.b.probe.A=false
  c.clock=166;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.clock=172;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  eq(has(c.ev,'remove'),false);eq(c.marker.own,true);eq(fv(c.marker.probe_kept),172)
  eq(#installs(c.ev),1);eq(has(c.ev,'probe','B'),false)
  c.b.graph=true;c.b.ready=true;c.b.first='t1'   -- GL routes by the failing carrier itself
  c.clock=178;local st=pair.own_step(c.env);eq(st~='OWN-LOST',true);eq(resets(c.ev),'')
  c.b.first='t2'                                 -- GL routes the LAN by B, proven
  c.clock=184;eq(pair.own_step(c.env),'OWN-LOST')
  eq(has(c.ev,'remove'),true);eq(c.marker.released,'PROBE');eq(c.marker.done,true)
  eq(resets(c.ev),'A>B');eq(last(c.ev,'remove')<last(c.ev,'reset'),true)
end)
test('leftover cleanup at start',function()
  local c=world();c.b.present=true
  eq(pair.own_cleanup_start(c.env),'REMOVED');eq(has(c.ev,'remove'),true)
  c.b.present=true;c.marker={own=true,carrier='A',dev='wgclient1'}
  eq(pair.own_cleanup_start(c.env),'KEPT')
  c.b.present=false;eq(pair.own_cleanup_start(c.env),'CLEAN')
end)
test('probe fail: other tunnel (make-before-break), then kept (never WAN, never to nothing)',function()
  local c=world();pair.own_step(c.env)
  c.b.probe.A=false
  c.clock=80;eq(pair.own_step(c.env),'OWN-BEGIN-WAIT')
  c.clock=86;eq(pair.own_step(c.env),'OWN-ON')
  local i=installs(c.ev);eq(#i,2);eq(i[2],'ovpnclient1');eq(c.marker.carrier,'B')
  eq(has(c.ev,'remove'),false,'a12-20: make-before-break');eq(resets(c.ev),'A>B')
  c.b.probe.B=false
  c.clock=92;pair.own_step(c.env)
  c.clock=98;eq(pair.own_step(c.env),'OWN-BEGIN-WAIT')
  eq(has(c.ev,'remove'),false);eq(#installs(c.ev),2);eq(c.marker.own,true);eq(fv(c.marker.probe_kept),98)
  local n=0;for _,l in ipairs(c.logs) do if string.find(l,'own carry kept on B at 98 s (probe failing, no other carrier)',1,true) then n=n+1 end end
  eq(n,1)
end)
test('P3 held journal stays on the working primary',function()
  local c=world({'R','P'},{'ovpnclient1','wgclient1'})
  c.phase='HELD-ON-RESERVE';c.b.probe.R=false
  eq(pair.own_step(c.env),'OWN-ON');eq(installs(c.ev)[1],'wgclient1');eq(c.marker.stay,true)
  c.b.ready=true;c.b.graph=true
  c.clock=80;eq(pair.own_step(c.env),'OWN-BEGIN-WAIT','a12-20: no hand-off before the session begins')
  local W=74+pair.OWN_BEGIN_WAIT
  c.clock=W;eq(pair.own_step(c.env),'OWN-GL-SEEN')
  c.clock=W+6;eq(pair.own_step(c.env),'HANDED')
  eq(swaps(c.ev)[1],'P');eq(c.marker.swapped,true);eq(c.marker.stay,true);eq(c.marker.done,false)
  eq(pair.carry_back(c.env,c.marker,W+226),'STAY');eq(#swaps(c.ev),1)
end)
-- a12-19 C (plug 12.11.2026 alpha12-18 P10/P9): WireGuard carries first when both are up; a fresh OpenVPN waits OWN_WG_GRACE s for
-- WireGuard; any first VPN after it (Python twin: test_own_carry.py OwnStepTests test_a1219_*)
local function probes(ev) local o={};for _,e in ipairs(ev) do if e[1]=='probe' then o[#o+1]=e[2] end end;return o end
test('a1219 C: WireGuard first when both are up',function()
  local c=world({'R','P'},{'ovpnclient1','wgclient1'})
  eq(pair.own_step(c.env),'OWN-ON');eq(installs(c.ev)[1],'wgclient1');eq(c.marker.carrier,'P')
  local p=probes(c.ev);eq(#p,1);eq(p[1],'P')
end)
test('a1219 C: a failing WireGuard probe lets OpenVPN carry',function()
  -- a12-21 A (changed consciously; was: probe-first, only OpenVPN installed): WireGuard placed first, its probe fails, OpenVPN takes
  -- the carry make-before-break (a12-26 C: once the failures span OWN_FAIL_SPAN s)
  local c=world({'R','P'},{'ovpnclient1','wgclient1'});c.b.probe.P=false
  eq(pair.own_step(c.env),'OWN-ON');eq(#installs(c.ev),1)
  c.clock=75;pair.own_step(c.env);c.clock=77
  eq(pair.own_step(c.env),'OWN-ON');local i=installs(c.ev);eq(#i,2);eq(i[1],'wgclient1');eq(i[2],'ovpnclient1')
  eq(c.marker.carrier,'R');eq(has(c.ev,'remove'),false);eq(resets(c.ev),'P>R')
end)
test('a1219 C: a fresh OpenVPN waits for WireGuard, then any first VPN',function()
  local c=world();c.b.up.A=false;local ages={B=3}
  c.b.tunnel_uptime=function(m) return ages[m.id] end
  eq(pair.own_step(c.env),'WAIT');eq(#installs(c.ev),0);eq(#probes(c.ev),0)
  ages.B=pair.OWN_WG_GRACE
  eq(pair.own_step(c.env),'OWN-ON');eq(installs(c.ev)[1],'ovpnclient1')
end)
test('a1239: the WireGuard grace is five seconds',function()
  -- a12-39 (owner decision 16.11.2026): OWN_WG_GRACE 8 -> 5 s; a fresh OpenVPN 4 s old still waits, 5 s old carries (Python twin)
  eq(pair.OWN_WG_GRACE,5)
  local c=world();c.b.up.A=false;local ages={B=4}
  c.b.tunnel_uptime=function(m) return ages[m.id] end
  eq(pair.own_step(c.env),'WAIT');eq(#installs(c.ev),0)
  ages.B=5
  eq(pair.own_step(c.env),'OWN-ON');eq(installs(c.ev)[1],'ovpnclient1')
end)
test('a1219 C: WireGuard up within the grace carries',function()
  local c=world();c.b.up.A=false;local ages={B=3}
  c.b.tunnel_uptime=function(m) return ages[m.id] end
  eq(pair.own_step(c.env),'WAIT');c.b.up.A=true
  eq(pair.own_step(c.env),'OWN-ON');eq(installs(c.ev)[1],'wgclient1')
end)
test('a1219 C: unknown uptime or no WireGuard member never waits',function()
  local c=world();c.b.up.A=false
  eq(pair.own_step(c.env),'OWN-ON');eq(installs(c.ev)[1],'ovpnclient1')
  c=world({'R','S'},{'ovpnclient1','ovpnclient2'});c.b.up.R=false;c.b.tunnel_uptime=function() return 1 end
  eq(pair.own_step(c.env),'OWN-ON');eq(installs(c.ev)[1],'ovpnclient2')
  c=world();c.b.up.A=false;c.b.tunnel_uptime=function() error('ubus') end
  eq(pair.own_step(c.env),'OWN-ON')
end)
test('a1219 C: a held reserve keeps the saved order and never waits; a settled journal prefers WireGuard',function()
  for _,phase in ipairs({'HELD-ON-RESERVE','COMMITTED'}) do
    local c=world({'R','P'},{'ovpnclient1','wgclient1'});c.phase=phase
    eq(pair.own_step(c.env),'OWN-ON');eq(installs(c.ev)[1],'ovpnclient1',phase)
    c=world();c.phase=phase;c.b.up.A=false;c.b.tunnel_uptime=function() return 1 end
    eq(pair.own_step(c.env),'OWN-ON');eq(installs(c.ev)[1],'ovpnclient1',phase)
  end
  local c=world({'R','P'},{'ovpnclient1','wgclient1'});c.phase='ROLLED-BACK'
  eq(pair.own_step(c.env),'OWN-ON');eq(installs(c.ev)[1],'wgclient1')
end)
test('a1219 C: a move after failed probes never waits',function()
  local c=world();pair.own_step(c.env);c.b.probe.A=false;c.b.tunnel_uptime=function() return 1 end
  c.clock=80;pair.own_step(c.env)
  c.clock=86;eq(pair.own_step(c.env),'OWN-ON')
  local i=installs(c.ev);eq(#i,2);eq(i[2],'ovpnclient1')
end)
test('a1219 C: the backend tunnel_uptime reads netifd',function()
  local popen=io.popen
  local calls,status={},'{"up": true, "uptime": 5}'
  io.popen=function(cmd)
    calls[#calls+1]=cmd
    return {read=function() return status end,close=function() return true end,lines=function() return function() return nil end end}
  end
  local ok,err=pcall(function()
    local B=require('backend').new({})
    eq(B.tunnel_uptime({id='B',interface='ovpnclient1'}),5)
    eq(string.find(calls[#calls],'ubus -t 3 call network.interface.ovpnclient1 status',1,true)~=nil,true)
    for _,s in ipairs({'{"up": false, "uptime": 5}','{"up": true}','{"up": true, "uptime": "5"}','not json'}) do
      status=s;eq(B.tunnel_uptime({id='B',interface='ovpnclient1'}),nil,s)
    end
    calls={}
    for _,bad in ipairs({{interface='wgclient1;reboot'},{}}) do eq(B.tunnel_uptime(bad),nil) end
    eq(B.tunnel_uptime(nil),nil);eq(#calls,0)
  end)
  io.popen=popen
  if not ok then error(err,0) end
end)
test('watch ends on HANDED',function()
  local c=world();c.b.ready=true;c.b.graph=true
  pair.carry_lock=function() return 'tok' end;pair.carry_unlock=function() end
  eq(pair.carry_watch(c.env,'wgclient1',function() c.clock=c.clock+3 end),'HANDED');eq(#installs(c.ev),1)
end)

-- boot-B (owner decision 11.11.2026 18:41; plug data alpha12-10 P7a/P1c/P10/P9b, the type B boots: no tunnel at the boot, the first one only
-- from the resume's Start at ~139.6 s). Python twin: test_own_carry.py BootStartTests
local canon=require('canon')
local function boot_world(kw)
  local c=world()
  for k in pairs(c.b.up) do c.b.up[k]=false end
  c.started={}
  function c.b.tunnel_start(m) c.ev[#c.ev+1]={'start',m.interface};c.started[#c.started+1]=m.interface;return true end
  return c
end
local function probes(ev) local o={};for _,e in ipairs(ev) do if e[1]=='probe' then o[#o+1]=e[2] end end;return o end
test('boot-B + a12-14 A2: type B starts both tunnels of the pair, then ONE probe carries',function()
  local c=boot_world()
  eq(pair.own_boot_start(c.env),'STARTED');eq(#c.started,2);eq(c.started[1],'wgclient1');eq(c.started[2],'ovpnclient1')
  eq(#probes(c.ev),0);eq(#installs(c.ev),0)
  eq(pair.own_step(c.env),'WAIT')                 -- netifd still sets it up
  c.b.up.A=true;c.clock=79
  eq(pair.own_step(c.env),'OWN-ON')
  local p=probes(c.ev);eq(#p,1);eq(p[1],'A');eq(installs(c.ev)[1],'wgclient1')
end)
test('boot-B + a12-14 A2: type A leaves the tunnel GL brought up alone and starts the other',function()
  for _,x in ipairs({{'A','ovpnclient1'},{'B','wgclient1'}}) do
    local c=boot_world();c.b.up[x[1]]=true
    eq(pair.own_boot_start(c.env),'STARTED');eq(#c.started,1);eq(c.started[1],x[2])
  end
  local c=boot_world();c.b.up.A=true;c.b.up.B=true
  eq(pair.own_boot_start(c.env),'UP');eq(#c.started,0)
end)
test('boot-B: Auto off / stopped / mode same / other platform start nothing',function()
  local c=boot_world();c.wanted=false
  eq(pair.own_boot_start(c.env),'BOOT-CARRY-NOT-WANTED');eq(#c.started,0)
  c=boot_world();c.b.policy=function() return {settings=canon.object({boot_mode='same'})} end
  eq(pair.own_boot_start(c.env),'MODE');eq(#c.started,0)
  c=boot_world();c.b.carry_platform=function() return false end
  eq(pair.own_boot_start(c.env),'BOOT-CARRY-PLATFORM');eq(#c.started,0)
end)
-- a12-65 B1 (B-DIAG B1b): an open journal of a confirmed return (COMMITTED, current role the primary) starts the pair tunnels like a
-- settled one; any other COMMITTED journal stays 'JOURNAL'. Python: test_own_carry.py test_a1265_open_return_starts_the_pair
test('a12-65: the open journal of a confirmed return starts the pair tunnels',function()
  local saved=pair.open_return
  local c=boot_world();c.phase='COMMITTED'
  pair.open_return=function() return true end
  local ok,err=pcall(function() eq(pair.own_boot_start(c.env),'STARTED');eq(#c.started,2) end)
  pair.open_return=saved
  if not ok then error(err,0) end
  c=boot_world();c.phase='COMMITTED'
  eq(pair.own_boot_start(c.env),'JOURNAL');eq(#c.started,0)
end)
test('boot-B: Stop after the start cancels the carry',function()
  local c=boot_world();eq(pair.own_boot_start(c.env),'STARTED')
  c.wanted=false;c.b.up.A=true
  eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED');eq(#installs(c.ev),0)
end)
test('boot-B: missing or unsafe data does nothing',function()
  local c=boot_world();c.b.carry_pair=function() error({code='BOOT-CARRY-ORDER'},0) end
  eq(pair.own_boot_start(c.env),'BOOT-CARRY-ORDER');eq(#c.started,0)
  c=boot_world();c.marker={early=true,done=true,carrier='A'}
  eq(pair.own_boot_start(c.env),'NONE');eq(#c.started,0)
  for _,phase in ipairs({'HELD-ON-RESERVE','COMMITTED','APPLYING','RESTORING','RELEASE-PENDING'}) do
    c=boot_world();c.phase=phase
    eq(pair.own_boot_start(c.env),'JOURNAL',phase);eq(#c.started,0)
  end
  c=boot_world();c.clock=pair.FAST_CARRY_WINDOW+1
  eq(pair.own_boot_start(c.env),'WINDOW');eq(#c.started,0)
  c=boot_world();pair.carry_session_live=function() return true end
  eq(pair.own_boot_start(c.env),'SESSION');eq(#c.started,0)
  c=boot_world();c.b.tunnel_start=nil
  eq(pair.own_boot_start(c.env),'NONE')
  c=boot_world();c.b.tunnel_start=function() return false end
  eq(pair.own_boot_start(c.env),'START-REFUSED')
  c=boot_world();pair.carry_marker=function() error('NO-BOOT-ID',0) end
  eq(pair.own_boot_start(c.env),'ERROR');eq(#c.started,0)
end)
test('boot-B: the backend start never restarts a client and writes no UCI',function()
  local popen=io.popen
  local calls,status,disabled={},'{"up": false, "pending": false}','0\n'
  io.popen=function(cmd)
    calls[#calls+1]=cmd
    local text=''
    if string.find(cmd,'uci -q get',1,true) then text=disabled
    elseif string.find(cmd,' status',1,true) then text=status
    elseif string.find(cmd,' up',1,true) then text='0\n' end
    return {read=function() return text end,close=function() return true end,lines=function() return function() return nil end end}
  end
  local ok,err=pcall(function()
    local B=require('backend').new({})
    eq(B.tunnel_start({id='A',interface='wgclient1'}),true)
    eq(string.find(calls[#calls],'ubus -t 3 call network.interface.wgclient1 up',1,true)~=nil,true)
    for _,s in ipairs({'{"up": true}','{"up": false, "pending": true}','{"up": false, "available": false}'}) do
      calls={};status=s
      eq(B.tunnel_start({id='A',interface='wgclient1'}),false,s)
      for _,cmd in ipairs(calls) do eq(string.find(cmd,'wgclient1 up',1,true),nil,s) end
    end
    calls={};status='{"up": false, "pending": false}'
    for _,bad in ipairs({{interface='br-lan'},{interface='wan'},{interface='wgclient1;reboot'},{}}) do eq(B.tunnel_start(bad),false) end
    eq(B.tunnel_start(nil),false);eq(#calls,0)
    disabled='1\n';eq(B.tunnel_start({id='A',interface='wgclient1'}),false,'disabled by the owner: never started')
    for _,cmd in ipairs(calls) do eq(string.find(cmd,'uci set',1,true),nil);eq(string.find(cmd,'uci commit',1,true),nil) end
  end)
  io.popen=popen
  if not ok then error(err,0) end
end)

-- P2 (plug data alpha12-10 P2a/P2b: power cut during APPLYING to the reserve; the boot rollback waited KERNEL-POLICY-UNVERIFIED from
-- ~101/107 s to ~160/168 s). Python twin: test_own_carry.py RollbackCarryTests
local TX=string.rep('ab',16)
local function rb_world()
  local c=world()
  c.phase='APPLYING';c.mark=nil
  pair.carry_journal_phase=function() return true,c.phase,{phase=c.phase,tx=TX} end
  pair.carry_rollback_live=function(_,journal)
    return type(journal)=='table' and pair.ROLLBACK_PHASE[journal.phase]==true and c.mark~=nil and c.mark==journal.tx
  end
  return c
end
test('P2: a live switch is never carried',function()
  local c=rb_world()
  for _,phase in ipairs({'ARMED','APPLYING','WAIT-CLIENT','RESTORING'}) do c.phase=phase;eq(pair.own_step(c.env),'JOURNAL',phase) end
  c.mark=string.rep('cd',16);eq(pair.own_step(c.env),'JOURNAL','the mark of another transaction')
  eq(#installs(c.ev),0)
end)
test('P2: the interrupted switch is carried first and handed off only after the rollback',function()
  local c=rb_world();c.mark=TX
  eq(pair.own_step(c.env),'OWN-ON');eq(installs(c.ev)[1],'wgclient1')
  c.b.ready=true;c.b.graph=true;c.b.first='t2'
  for _,x in ipairs({{80,'APPLYING'},{86,'RESTORING'},{92,'RESTORING'}}) do
    c.clock=x[1];c.phase=x[2];eq(pair.own_step(c.env),'OWN-ROLLBACK')
  end
  eq(has(c.ev,'swap'),false,'never a mangle swap under the rollback');eq(has(c.ev,'remove'),false);eq(c.marker.own,true)
  c.phase='ROLLED-BACK';c.b.first='t1'
  -- a12-20 (plug alpha12-18 P2 x3: gaps 7-13 s after 'handed to GL', right before the resumed begin): the carry waits for the
  -- session of this boot (OWN_BEGIN_WAIT); only without a session the hand-off follows. Python twin: RollbackCarryTests
  c.clock=95;eq(pair.own_step(c.env),'OWN-BEGIN-WAIT')
  c.clock=96;eq(pair.own_step(c.env),'OWN-BEGIN-WAIT');eq(has(c.ev,'remove'),false)
  local n=0;for _,l in ipairs(c.logs) do if string.find(l,'own carry kept until the session of this boot begins',1,true) then n=n+1 end end
  eq(n,1,'logged once')
  local W=74+pair.OWN_BEGIN_WAIT
  c.clock=W;eq(pair.own_step(c.env),'OWN-GL-SEEN')
  c.clock=W+5;eq(pair.own_step(c.env),'HANDED')
  eq(has(c.ev,'swap'),false);eq(has(c.ev,'remove'),true);eq(c.marker.own,false)
end)
test('P2: rollback_carry_table only for our live carry of this rollback',function()
  local c=rb_world();c.mark=TX
  eq(pair.rollback_carry_table(c.env),nil,'no own carry yet')
  pair.own_step(c.env)
  eq(pair.rollback_carry_table(c.env),'1001')
  c.phase='ROLLED-BACK';eq(pair.rollback_carry_table(c.env),nil,'the rollback is over')
  c.phase='RESTORING';c.mark=string.rep('cd',16);eq(pair.rollback_carry_table(c.env),nil,'another transaction')
  c.mark=TX;c.marker.own_table='1001; reboot';eq(pair.rollback_carry_table(c.env),nil,'only a table number')
  c.marker.own_table='1001';c.marker.own=false;eq(pair.rollback_carry_table(c.env),nil,'the carry is gone')
  c.marker.own=true;pair.carry_journal_phase=function() return false,nil,nil end
  eq(pair.rollback_carry_table(c.env),nil)
end)
test('P2: Stop during the rollback removes the carry',function()
  local c=rb_world();c.mark=TX;pair.own_step(c.env)
  c.wanted=false;eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED')
  eq(has(c.ev,'remove'),true);eq(c.marker.own,false);eq(pair.rollback_carry_table(c.env),nil)
end)
test('P2: probe fail during the rollback moves to the other tunnel, never the WAN',function()
  local c=rb_world();c.mark=TX;pair.own_step(c.env)
  c.b.probe.A=false
  c.clock=80;eq(pair.own_step(c.env),'OWN-ROLLBACK')
  c.clock=86;eq(pair.own_step(c.env),'OWN-ON')
  local i=installs(c.ev);eq(#i,2);eq(i[2],'ovpnclient1');eq(pair.rollback_carry_table(c.env),'1001')
end)
test('P2: the rollback mark is of this boot and this transaction only (power cut, later switch, broken file)',function()
  for _,k in ipairs(keys) do pair[k]=orig[k] end
  local files={['/proc/sys/kernel/random/boot_id']='b1\n'}
  local env={run={clock=function() return 75 end,fs={read=function(p) return files[p] end,write_atomic=function(p,t) files[p]=t end}},runtime=TMP}
  local journal={phase='APPLYING',tx=TX}
  eq(pair.carry_rollback_live(env,journal),false,'no mark')
  eq(pair.carry_rollback_mark(env,journal),true)
  eq(pair.carry_rollback_live(env,journal),true)
  eq(pair.carry_rollback_live(env,{phase='RESTORING',tx=TX}),true)
  eq(pair.carry_rollback_live(env,{phase='ROLLED-BACK',tx=TX}),false)
  eq(pair.carry_rollback_live(env,{phase='APPLYING',tx=string.rep('cd',16)}),false,'a later switch')
  files['/proc/sys/kernel/random/boot_id']='b2\n';eq(pair.carry_rollback_live(env,journal),false,'power cut: another boot')
  eq(pair.carry_rollback_mark(env,{phase='APPLYING'}),false,'no transaction id: no mark')
  files['/proc/sys/kernel/random/boot_id']='b1\n';files[TMP..'/'..pair.CARRY_ROLLBACK_FILE]='{broken'
  eq(pair.carry_rollback_live(env,journal),false)
end)
test('P2: rule_bindings skips only our exact rollback carry rule before the mark rules',function()
  local A=require('attest')
  local function rules(extra)
    local out={}
    for _,r in ipairs(extra or {}) do out[#out+1]=canon.object(r) end
    out[#out+1]=canon.object({priority=6000,src='all',fwmark='0x1000',fwmask='0xf000',table='1001'})
    out[#out+1]=canon.object({priority=6000,src='all',fwmark='0xb000',fwmask='0xf000',table='1012'})
    return canon.array(out)
  end
  local sel={source={kernel_binding=canon.object({mark=4096,table='1001'})},target={kernel_binding=canon.object({mark=45056,table='1012'})},
    source_rule='a',target_rule='b'}
  local marks={a=4096,b=45056}
  local ours={priority=5000,src='all',iif='br-lan',table='1001'}
  local function copy(t,f) local o={};for k,v in pairs(t) do o[k]=v end;for k,v in pairs(f or {}) do o[k]=v end;return o end
  eq(pcall(A.rule_bindings,sel,marks,rules()),true)
  eq(pcall(A.rule_bindings,sel,marks,rules({ours})),false,'strict without the carry')
  eq(pcall(A.rule_bindings,sel,marks,rules({ours}),'1001'),true,'our exact carry rule')
  eq(pcall(A.rule_bindings,sel,marks,rules({ours}),'1011'),false,'another table')
  local foreign={{priority=5000,src='all',iif='br-lan',action='blackhole'},copy(ours,{priority=4999}),copy(ours,{table='9999'}),
    copy(ours,{src='192.168.8.0/24'}),copy(ours,{fwmark='0x1000'}),copy(ours,{['not']=canon.null}),{priority=5000,src='all',table='1001'}}
  for i,f in ipairs(foreign) do
    local list={f,ours};table.sort(list,function(a,b) return a.priority<b.priority end)
    eq(pcall(A.rule_bindings,sel,marks,rules(list),'1001'),false,'foreign '..i)
  end
end)

-- a12-20 (owner 12.11.2026: once the LAN client is online after a power cut it is never interrupted again; plug alpha12-18 P1/P2/P3
-- gaps after the first HTTPS): make-before-break moves, no release to nothing, the read-first repair at every check, no hand-off
-- before the session begins, SESSION-GL only after GL's path is proven for the LAN, a flow reset exactly when the LAN's egress
-- tunnel changes. Python twin: test_own_carry.py ZeroGapTests
local function logged(c,text) local n=0;for _,l in ipairs(c.logs) do if string.find(l,text,1,true) then n=n+1 end end;return n end
local function live(c) pair.carry_session_live=function() return true end end
test('a1220: a failed move keeps the carry on the old carrier',function()
  local c=world();pair.own_step(c.env);c.b.probe.A=false;c.b.refuse={ovpnclient1=true}
  c.clock=80;pair.own_step(c.env)
  c.clock=86;eq(pair.own_step(c.env),'OWN-CARRY-IPTABLES')
  eq(has(c.ev,'remove'),false,'never to nothing');eq(c.marker.own,true);eq(c.marker.carrier,'A');eq(c.marker.dev,'wgclient1')
  local i=installs(c.ev);eq(#i,3);eq(i[2],'ovpnclient1');eq(i[3],'wgclient1','the old pieces repaired at once')
  eq(resets(c.ev),'');eq(logged(c,'own carry move to B failed OWN-CARRY-IPTABLES, kept on A'),1)
end)
test('a1220: the repair runs at every check and a failure is logged once',function()
  local c=world();pair.own_step(c.env)
  for _,clock in ipairs({80,86}) do c.clock=clock;pair.own_step(c.env) end
  local n=0;for _,e in ipairs(c.ev) do if e[1]=='install' and e[2]=='wgclient1' then n=n+1 end end
  eq(n,3,'the placement + one repair per check')
  c.b.refuse={wgclient1=true}
  for _,clock in ipairs({92,98}) do c.clock=clock;pair.own_step(c.env) end
  eq(logged(c,'own carry repair failed OWN-CARRY-IPTABLES on wgclient1'),1)
  eq(c.marker.repair_code,'OWN-CARRY-IPTABLES');eq(c.marker.own,true);eq(has(c.ev,'remove'),false)
  c.b.refuse={};c.clock=104;pair.own_step(c.env)
  eq(c.marker.repair_code,nil)
end)
test('a1220: no hand-off before the session begins',function()
  local c=world();pair.own_step(c.env);c.b.ready=true;c.b.graph=true;c.b.first='t2'
  for _,clock in ipairs({80,150,74+pair.OWN_BEGIN_WAIT-1}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-BEGIN-WAIT',tostring(clock)) end
  eq(has(c.ev,'swap'),false);eq(has(c.ev,'remove'),false)
  eq(logged(c,'own carry kept until the session of this boot begins'),1);eq(pair.OWN_BEGIN_WAIT,300)
  live(c);c.clock=380;eq(pair.own_step(c.env),'OWN-SESSION-WAIT','the session begins: SESSION-GL rules')
end)
test('a1220/a1221: SESSION-GL onto the other tunnel follows first, then releases on the same egress',function()
  -- a12-21 B (changed consciously; was: the release onto B with the reset right after it)
  local c=world();pair.own_step(c.env);live(c)
  c.b.graph=true;c.b.ready=true;c.b.first='t2'
  c.clock=120;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.clock=125;eq(pair.own_step(c.env),'OWN-ON')
  eq(c.marker.carrier,'B');eq(c.marker.own,true);eq(fv(c.marker.own_at),74);eq(has(c.ev,'remove'),false);eq(resets(c.ev),'A>B')
  eq(logged(c,'own carry follows GL from A to B before the SESSION-GL release at 125 s'),1)
  c.clock=126;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.clock=131;eq(pair.own_step(c.env),'OWN-SESSION-HANDED')
  eq(resets(c.ev),'A>B');eq(last(c.ev,'reset')<last(c.ev,'remove'),true)
  eq(logged(c,'FLOW-RESET-MOVED: the LAN left A for B (FLOW-RESET-DONE)'),1)
end)
test('a1220: SESSION-GL onto the carrier resets nothing',function()
  local c=world();pair.own_step(c.env);live(c)
  c.b.graph=true;c.b.ready=true;c.b.first='t1'
  c.clock=120;pair.own_step(c.env);c.clock=125;eq(pair.own_step(c.env),'OWN-SESSION-HANDED');eq(resets(c.ev),'')
end)
test('a1220: SESSION-GL needs the LAN proof for the whole hold',function()
  local c=world();pair.own_step(c.env);live(c)
  c.b.graph=true;c.b.first='t1';c.b.ready=false
  for _,clock in ipairs({120,125,200}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  eq(has(c.ev,'remove'),false)
end)
test('a1220: a failed release retries and keeps the carry',function()
  -- a12-21 B: GL routes by the carrier A (first='t1'; GL on B means a follow-move now, not a release)
  local c=world();pair.own_step(c.env);live(c);c.b.stuck=true
  c.b.graph=true;c.b.ready=true;c.b.first='t1'
  c.clock=120;pair.own_step(c.env);c.clock=125;eq(pair.own_step(c.env),'OWN-REMOVE-RETRY')
  eq(c.marker.own,true);eq(resets(c.ev),'')
end)
test('a1220: probe fail releases only onto GL on another proven tunnel',function()
  local c=world();pair.own_step(c.env);c.b.probe.A=false;c.b.probe.B=false
  c.b.graph=true;c.b.first='t2';c.b.ready=false
  c.clock=80;pair.own_step(c.env);c.clock=86;eq(pair.own_step(c.env),'OWN-BEGIN-WAIT')
  eq(has(c.ev,'remove'),false,'GL routes by B but not proven for the LAN: kept')
  c.b.ready=true;c.clock=92;eq(pair.own_step(c.env),'OWN-LOST')
  eq(resets(c.ev),'A>B');eq(c.marker.released,'PROBE')
end)
test('a1220: own_release_to_gl never releases to nothing',function()
  local c=world();pair.own_step(c.env)
  eq(pair.own_release_to_gl(c.env,c.marker,'HANDOVER',true),false);eq(has(c.ev,'remove'),false)
  c.b.graph=true;c.b.ready=true;c.b.up.A=false
  eq(pair.own_release_to_gl(c.env,c.marker,'HANDOVER',true),false,'a down tunnel')
  c.b.up.A=true
  eq(pair.own_release_to_gl(c.env,c.marker,'HANDOVER',true),true);eq(c.marker.released,'HANDOVER');eq(resets(c.ev),'')
end)
test('a1220: the GL-first member and flow ids',function()
  local c=world()
  eq(pair.own_gl_first(c.env),nil,'no stock graph')
  c.b.graph=true;c.b.ready=true;c.b.first='t2'
  local m=pair.own_gl_first(c.env);eq(m.id,'B');eq(pair.own_gl_routes_lan(c.env),true)
  c.b.ready=false;eq(pair.own_gl_first(c.env),nil)
end)

-- a12-21 A/B (owner 13.11.2026: T_lan <= 70 s after power-on): with a settled journal the carry (fail-closed table 5100) is placed
-- first and probed through the same tunnel right after; SESSION-GL releases only while GL routes the LAN by the carrier, else the
-- carry follows GL first. Python twin: test_own_carry.py TlanTests
local function at(ev,name,a) for i,e in ipairs(ev) do if e[1]==name and e[2]==a then return i end end;return nil end
test('a1221: the first placement installs before the probe',function()
  local c=world();eq(pair.own_step(c.env),'OWN-ON')
  eq(at(c.ev,'install','wgclient1')<at(c.ev,'probe','A'),true)
  local p=probes(c.ev);eq(#p,1);eq(p[1],'A')
  eq(c.marker.carrier,'A');eq(c.marker.fails,0);eq(fv(c.marker.own_at),74)
end)
-- a12-26 C (plug alpha12-23/-24: ONE failed early probe inside GL's firewall reload moved the carry): the placement probe is retried by
-- own_step (unproven: every pass); the carry moves only after OWN_FAILS failures spanning OWN_FAIL_SPAN s (changed consciously; was: moved
-- right after the one probe). Python twin: TlanTests.test_a1226_*
test('a1226: one failed probe after placing never moves at once',function()
  local c=world();c.b.probe.A=false;eq(pair.own_step(c.env),'OWN-ON')
  eq(#installs(c.ev),1);eq(c.marker.carrier,'A');eq(c.marker.fails,1);eq(c.marker.unproven,true);eq(fv(c.marker.failed_since),74)
  local p=probes(c.ev);eq(#p,1);eq(p[1],'A')
  eq(logged(c,'own carry probe failed on A right after placing at 74 s; retried before any move'),1)
  c.clock=75;pair.own_step(c.env);eq(c.marker.carrier,'A');eq(c.marker.fails,2)
  c.clock=77;eq(pair.own_step(c.env),'OWN-ON')
  local i=installs(c.ev);eq(#i,2);eq(i[2],'ovpnclient1');eq(c.marker.carrier,'B');eq(fv(c.marker.own_at),74);eq(c.marker.fails,0)
  eq(has(c.ev,'remove'),false);eq(resets(c.ev),'A>B');eq(logged(c,'own carry probe failed on A, moving to B'),1)
end)
test('a1226: a retry that passes keeps the carry',function()
  local c=world();c.b.probe.A=false;eq(pair.own_step(c.env),'OWN-ON')
  c.b.probe.A=true;c.clock=76;pair.own_step(c.env)
  eq(#installs(c.ev),1);eq(c.marker.carrier,'A');eq(c.marker.fails,0);eq(c.marker.unproven,nil);eq(c.marker.failed_since,nil)
  eq(resets(c.ev),'');for _,p in ipairs(probes(c.ev)) do eq(p,'A') end
end)
test('a1221: a failed probe without another carrier keeps it fail-closed',function()
  local c=world();c.b.up.B=false;c.b.probe.A=false;eq(pair.own_step(c.env),'OWN-ON')
  eq(c.marker.own,true);eq(c.marker.carrier,'A');eq(c.marker.fails,1);eq(has(c.ev,'remove'),false);eq(#installs(c.ev),1)
  eq(logged(c,'own carry probe failed on A right after placing at 74 s; retried before any move'),1)
  c.clock=79;eq(pair.own_step(c.env),'OWN-BEGIN-WAIT');eq(c.marker.fails,2);eq(fv(c.marker.probe_kept),79);eq(has(c.ev,'remove'),false)
end)
test('a1221: an unknown probe after placing is no failure',function()
  local c=world();c.b.probe.A=nil;eq(pair.own_step(c.env),'OWN-ON');eq(c.marker.fails,0);eq(#installs(c.ev),1)
end)
test('a1221: a held reserve keeps probe first',function()
  for _,phase in ipairs({'HELD-ON-RESERVE','COMMITTED'}) do
    local c=world();c.phase=phase;c.b.probe.A=false;c.b.probe.B=false
    eq(pair.own_step(c.env),'WAIT',phase);eq(#installs(c.ev),0,phase)
  end
end)
test('a1221: an install failure on the first placement as before',function()
  local c=world();c.b.refuse={wgclient1=true}
  eq(pair.own_step(c.env),'OWN-CARRY-IPTABLES');eq(c.marker.own,false);eq(c.marker.released,'INSTALL');eq(has(c.ev,'probe'),false)
end)
test('a1221: a live switch never follows or releases onto the other tunnel',function()
  local c=sw_world();c.b.graph=true;c.b.ready=true;c.b.first='t2'
  for _,clock in ipairs({166,171,172}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  eq(#installs(c.ev),1);eq(has(c.ev,'remove'),false);eq(resets(c.ev),'');eq(c.marker.carrier,'A')
  -- a12-24 (changed consciously; was: follow_kept 171 + its line): inside a live switch GL's graph is not even looked at
  eq(c.marker.follow_kept,nil);eq(logged(c,'no release that changes the egress'),0);eq(c.marker.session_ready_since,nil)
end)
test('a1221: no follow while GL first fails our probe; the ceiling still bounds the carry',function()
  local c=world();pair.own_step(c.env);live(c);c.b.probe.B=false
  c.b.graph=true;c.b.ready=true;c.b.first='t2'
  for _,clock in ipairs({120,125,126,127}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  eq(#installs(c.ev),1);eq(has(c.ev,'remove'),false);eq(resets(c.ev),'');eq(logged(c,'no release that changes the egress'),1)
  c.clock=74+pair.OWN_SESSION_CEILING;eq(pair.own_step(c.env),'OWN-SESSION-BOUND')
end)
test('a1221: a failed follow move keeps the carry',function()
  local c=world();pair.own_step(c.env);live(c);c.b.refuse={ovpnclient1=true}
  c.b.graph=true;c.b.ready=true;c.b.first='t2'
  -- a12-21: a failed follow move falls through to the ceiling check (was: returned OWN-CARRY-IPTABLES)
  c.clock=120;pair.own_step(c.env);c.clock=125;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  eq(c.marker.own,true);eq(c.marker.carrier,'A');eq(has(c.ev,'remove'),false);eq(resets(c.ev),'')
  c.clock=74+pair.OWN_SESSION_CEILING;eq(pair.own_step(c.env),'OWN-SESSION-BOUND','the ceiling bounds a failing follow')
end)

-- a12-22 (plug alpha12-21 P3 10:55, a 12 s client gap: SESSION-GL at 108.5 s, the boot rebuild refused VENDOR-WORKER-BUSY at 115.5 s,
-- the LAN without a route ~115-127 s): no SESSION-GL release and no follow while this boot's rebuild may still come
-- (pair.boot_rebuild_pending; real-state cases in test_boot_held.lua 'a12-22 rebuild pending'). Python twin: RebuildPendingTests
local function pend_world(first)
  local c=world();eq(pair.own_step(c.env),'OWN-ON');live(c)
  c.pend={true,nil};pair.boot_rebuild_pending=function() return c.pend[1],c.pend[2] end
  c.b.graph=true;c.b.ready=true;c.b.first=first or 't1'
  return c
end
test('a1222 rebuild pending: P3 replay, no SESSION-GL release while the rebuild is pending',function()
  local c=pend_world()
  for _,clock in ipairs({100,103.5,108.5,113}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  eq(has(c.ev,'remove'),false);eq(c.marker.own,true);eq(c.marker.session_ready_since,nil);eq(fv(c.marker.rebuild_kept),100)
  eq(logged(c,'fast boot: own carry kept while the boot kernel rebuild is pending (no SESSION-GL release) at 100 s'),1)
  c.pend={true,115.5}   -- the try at 115.5 s refused VENDOR-WORKER-BUSY: its retry window
  for _,clock in ipairs({115.5,120,125}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  c.pend={false,125.5}  -- the retry rebuilt the graph
  c.clock=127;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(fv(c.marker.session_ready_since),127)
  c.clock=131;eq(pair.own_step(c.env),'OWN-SESSION-WAIT','GL proven again for OWN_READY_HOLD s after the rebuild')
  eq(has(c.ev,'remove'),false)
  c.clock=132;eq(pair.own_step(c.env),'OWN-SESSION-HANDED');eq(c.marker.released,'SESSION-GL');eq(resets(c.ev),'')
  eq(logged(c,'kernel rebuild is pending'),1,'logged once')
end)
test('a1222 rebuild pending: a hold started before the last try restarts',function()
  local c=pend_world();c.pend={false,nil}
  c.clock=120;pair.own_step(c.env);eq(fv(c.marker.session_ready_since),120)
  c.pend={false,122}
  c.clock=125;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(fv(c.marker.session_ready_since),125)
  c.clock=130;eq(pair.own_step(c.env),'OWN-SESSION-HANDED')
end)
test('a1222 rebuild pending: a hold in progress is dropped while pending',function()
  local c=pend_world();c.pend={false,nil}
  c.clock=120;pair.own_step(c.env);eq(fv(c.marker.session_ready_since),120)
  c.pend={true,nil};c.clock=125;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  eq(c.marker.session_ready_since,nil);eq(has(c.ev,'remove'),false)
  c.marker.session_ready_since=125;c.clock=126;pair.own_step(c.env)
  eq(c.marker.session_ready_since,nil,'cleared again on a later pending pass')
end)
test('a1222 rebuild pending: no follow onto the other tunnel while pending',function()
  local c=pend_world('t2')
  for _,clock in ipairs({120,125,131}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  eq(#installs(c.ev),1);eq(resets(c.ev),'');eq(has(c.ev,'remove'),false)
  c.pend={false,nil};c.clock=135;pair.own_step(c.env)
  c.clock=140;eq(pair.own_step(c.env),'OWN-ON','after the rebuild the carry follows GL as before')
  eq(c.marker.carrier,'B');eq(resets(c.ev),'A>B')
end)
test('a1222 rebuild pending: review D2 - never tried is bounded by OWN_REBUILD_WAIT',function()
  local c=pend_world()
  c.clock=100;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(fv(c.marker.rebuild_kept),100)
  c.clock=100+pair.OWN_REBUILD_WAIT-1;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(c.marker.session_ready_since,nil)
  local wait=100+pair.OWN_REBUILD_WAIT
  c.clock=wait;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(fv(c.marker.session_ready_since),wait);eq(has(c.ev,'remove'),false)
  c.clock=wait+pair.OWN_READY_HOLD;eq(pair.own_step(c.env),'OWN-SESSION-HANDED')
  eq(c.marker.released,'SESSION-GL');eq(pair.OWN_REBUILD_WAIT,45)
end)
test('a1222 rebuild pending: review D2 - a try inside its window holds, then D1 closes it',function()
  -- post-fix review: with a try recorded the busy window (EVERY + GRACE = 20 s) closes before OWN_REBUILD_WAIT; the mocked states
  -- are the ones the real boot_rebuild_pending returns (pending until 149 s, closed at 150 s)
  local c=pend_world();c.clock=100;pair.own_step(c.env)
  c.pend={true,130}
  c.clock=149;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(c.marker.session_ready_since,nil)
  c.pend={false,130}
  c.clock=150;pair.own_step(c.env);eq(fv(c.marker.session_ready_since),150)
  c.clock=155;eq(pair.own_step(c.env),'OWN-SESSION-HANDED')
end)
test('a1222 rebuild pending: the safety exits stay',function()
  local c=pend_world();c.clock=100;pair.own_step(c.env)
  c.wanted=false;c.clock=101;eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED','an owner Stop');eq(c.marker.released,'BOOT-CARRY-NOT-WANTED')
  c=pend_world();c.clock=74+pair.OWN_SESSION_CEILING;eq(pair.own_step(c.env),'OWN-SESSION-BOUND','the ceiling')
  c=pend_world();c.b.probe.A=false
  c.clock=80;pair.own_step(c.env);c.clock=86;eq(pair.own_step(c.env),'OWN-ON','a dead carrier moves')
  eq(c.marker.carrier,'B');eq(c.marker.own,true)
end)

-- a12-23 F1 (plug alpha12-21 P6): the self-releasing LAN-wide block of the outside-change hold (~57 s, nft priority -310 ahead of the
-- carry's chains) is narrowed to VPN-only on the up tunnels as soon as the own carry is placed, re-asserted at every pass; never the
-- WAN; with Auto off nothing of ours blocks the LAN. Python twin: test_own_carry.py GuardNarrowTests
local function guard_world(state,up)
  local c=world()
  c.b.guarded=state;c.b.up_devs=up or {'wgclient1','ovpnclient1'};c.b.revision=string.rep('7',32)
  pair.own_revision=function() return c.b.revision end
  function c.b.devices() local o={};for i,d in ipairs(c.b.up_devs) do o[i]=d end;return o end
  function c.b.guard_state()
    if c.b.query_fails then error({code='GUARD-QUERY-FAILED'},0) end
    if type(c.b.guarded)=='table' then local s={};for d in string.gmatch(c.b.guarded.vpn,'[^,]+') do s[d]=true end;return s end
    return c.b.guarded
  end
  function c.b.guard_narrow(devices,revision)
    if revision~=c.b.revision then error({code='CONTROL-REVISION-STALE'},0) end
    if c.b.guarded==nil then return false end
    local want,add={},c.b.guarded=='full'
    if type(c.b.guarded)=='table' then for d in string.gmatch(c.b.guarded.vpn,'[^,]+') do want[d]=true end end
    for _,d in ipairs(devices) do if not want[d] then want[d]=true;add=true end end
    if not add then return false end
    local list={};for d in pairs(want) do list[#list+1]=d end;table.sort(list)
    c.ev[#c.ev+1]={'narrow',table.concat(list,',')};c.b.guarded={vpn=table.concat(list,',')};return list
  end
  function c.b.forwarded(out)
    if c.b.guarded=='full' then return false end
    if c.b.guarded==nil then return true end
    for d in string.gmatch(c.b.guarded.vpn,'[^,]+') do if d==out then return true end end
    return false
  end
  return c
end
local function vpn(c) return type(c.b.guarded)=='table' and c.b.guarded.vpn or c.b.guarded end
local function first(ev,name) for i,e in ipairs(ev) do if e[1]==name then return i end end;return nil end
test('a1223 P6 replay: the carry routes the LAN at once, never the WAN',function()
  local c=guard_world('full');c.clock=68
  eq(c.b.forwarded('wgclient1'),false,'before the fix: the carry placed under the block')
  eq(pair.own_step(c.env),'OWN-ON')
  eq(vpn(c),'ovpnclient1,wgclient1');eq(c.b.forwarded('wgclient1'),true);eq(c.b.forwarded('eth0'),false,'no WAN leak')
  eq(first(c.ev,'probe')<first(c.ev,'narrow'),true,'after the pass decided the carry stays')
  eq(logged(c,'BOOT-CARRY-GUARD-NARROWED: the guard lets the LAN only into ovpnclient1 wgclient1 (own carry on A) at 68 s'),1)
end)
test('a1223 a block re-armed later is narrowed again',function()
  local c=guard_world(nil);eq(pair.own_step(c.env),'OWN-ON')
  eq(c.b.guarded,nil,'no guard: nothing is installed by the carry');eq(logged(c,'BOOT-CARRY-GUARD-NARROWED'),0)
  c.b.guarded='full';c.clock=75;pair.own_step(c.env)
  eq(c.b.forwarded('wgclient1'),true);eq(logged(c,'BOOT-CARRY-GUARD-NARROWED'),1)
  c.clock=76;pair.own_step(c.env);eq(logged(c,'BOOT-CARRY-GUARD-NARROWED'),1,'a guard that covers the carrier is left alone')
end)
test('a1223 a carry moved after the narrowing is let through (review HIGH 1)',function()
  local c=guard_world('full',{'wgclient1'});c.b.up.B=false
  eq(pair.own_step(c.env),'OWN-ON');eq(vpn(c),'wgclient1')
  c.b.up.B=true;c.b.up_devs={'wgclient1','ovpnclient1'};c.b.probe.A=false
  c.clock=80;pair.own_step(c.env);c.clock=86;eq(pair.own_step(c.env),'OWN-ON')
  eq(c.marker.carrier,'B');eq(c.b.forwarded('ovpnclient1'),true,'the moved carry is let through');eq(c.b.forwarded('eth0'),false)
  eq(logged(c,'BOOT-CARRY-GUARD-NARROWED: the guard lets the LAN only into ovpnclient1 wgclient1 (own carry on B) at 86 s'),1)
end)
test('a1223 a Stop since the revision read refuses the write',function()
  local c=guard_world('full')
  pair.own_revision=function() local v=c.b.revision;c.b.revision=string.rep('8',32);return v end
  eq(pair.own_step(c.env),'OWN-ON');eq(c.b.guarded,'full','refused under the lock: nothing written');eq(logged(c,'BOOT-CARRY-GUARD-NARROWED'),0)
end)
test('a1223 carrier not up or an unreadable guard keeps the block fail-closed',function()
  local c=guard_world(nil);eq(pair.own_step(c.env),'OWN-ON')
  c.b.guarded='full';c.b.up_devs={'ovpnclient1'};c.b.up.A=false;c.clock=75
  pair.own_step(c.env);eq(c.b.guarded,'full','the carrier is down: the block stays');eq(logged(c,'BOOT-CARRY-GUARD-NARROWED'),0)
  c.b.up_devs={'wgclient1'};c.b.up.A=true;c.b.query_fails=true;c.clock=76
  pair.own_step(c.env);eq(c.b.guarded,'full','an unreadable guard is never touched (never raises)')
end)
test('a1223 an unreadable device list narrows onto the up carrier only',function()
  local c=guard_world('full')
  c.b.devices=function() error({code='GUARD-DEVICE-UNVERIFIED'},0) end
  eq(pair.own_step(c.env),'OWN-ON');eq(vpn(c),'wgclient1');eq(c.b.forwarded('ovpnclient1'),false);eq(c.b.forwarded('eth0'),false)
end)
test('a1223 a carry ended in the pass is not narrowed onto (review MEDIUM 2)',function()
  local c=guard_world(nil);pair.own_step(c.env)
  c.b.guarded='full';c.wanted=false;c.clock=75
  eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED');eq(c.b.guarded,'full');eq(has(c.ev,'narrow'),false)
end)
test('a1223 Auto off: nothing of ours blocks the LAN',function()
  local c=guard_world(nil);c.wanted=false
  eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED');eq(c.b.guarded,nil);eq(has(c.ev,'install'),false);eq(has(c.ev,'narrow'),false)
  c.wanted=true;pair.own_step(c.env);c.wanted=false;c.b.guarded=nil
  eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED');eq(has(c.ev,'remove'),true);eq(c.b.guarded,nil);eq(has(c.ev,'narrow'),false)
end)
test('a1223 a backend without the guard reads keeps the old path',function()
  local c=world();eq(pair.own_step(c.env),'OWN-ON');eq(has(c.ev,'narrow'),false)
end)

-- a12-24 (plug alpha12-23 P3, power cut in RESTORING: the cleanup ended the old session STOPPED at 244.2 s, SESSION-GL released the carry at
-- 244.3 s on the session mark of the refused boot handover, the resumed begin() armed the LAN-wide block without a carry: no LAN internet
-- 252.7-260.4 s). SESSION-GL waits for RUNNING and for the end of a live switch. Python twin: test_own_carry.py SessionRunningTests
local function session_world(state)
  local c=world();c.clock=70;eq(pair.own_step(c.env),'OWN-ON');eq(c.marker.carrier,'A')
  pair.carry_rollback_live=function() return false end
  pair.carry_session_live=function() return true end
  c.state=state
  pair.read_state=function() if c.state==nil then return nil end;return {id='s1',phase=c.state} end
  return c
end
-- review G1: the RAM mark a save() of a RUNNING record writes in this boot
local function run_mark(c,boot,id) c.files[TMP..'/'..pair.SESSION_RUN_FILE]='{"boot_id":"'..(boot or c.boot)..'","id":"'..(id or 's1')..'"}' end
local function waits(c) return logged(c,'BOOT-CARRY-SESSION-WAIT') end
test('a1224 P3 timeline: the carry stays through the cleanup end and the next begin',function()
  local c=session_world('STOPPING')
  c.b.graph=true;c.b.first='t1';c.b.ready=true;c.phase='RESTORING'
  for _,clock in ipairs({221.3,230,236,243.5}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  eq(c.marker.session_ready_since,nil,'no hold inside the restore')
  c.phase='ROLLED-BACK';c.state='STOPPED'
  for _,clock in ipairs({244.3,249.3,252}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  eq(fv(c.marker.between_kept),244.3);eq(c.marker.session_ready_since,nil)
  eq(waits(c),1);eq(logged(c,'BOOT-CARRY-SESSION-WAIT: own carry kept while the session of this boot is STOPPED (SESSION-GL waits for RUNNING) at 244 s'),1)
  c.state='STARTING';c.clock=252.7;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  eq(waits(c),2);eq(c.marker.own,true);eq(has(c.ev,'remove'),false)
  c.state='RUNNING';run_mark(c);c.clock=260.4;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  eq(fv(c.marker.session_ready_since),260.4);eq(fv(c.marker.between_kept),244.3,'review M2: the stamp stays');eq(c.marker.between_logged,nil)
  c.clock=264;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.clock=265.5;eq(pair.own_step(c.env),'OWN-SESSION-HANDED')
  eq(c.marker.released,'SESSION-GL');eq(resets(c.ev),'');eq(#swaps(c.ev),0)
end)
test('a1224: between sessions is bounded by OWN_BEGIN_WAIT',function()
  local c=session_world('STOPPED');c.b.graph=true;c.b.first='t1';c.b.ready=true
  c.clock=244;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.clock=244+pair.OWN_BEGIN_WAIT-1;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(has(c.ev,'remove'),false)
  c.clock=244+pair.OWN_BEGIN_WAIT;eq(pair.own_step(c.env),'OWN-SESSION-WAIT','the rules as before: the hold starts')
  c.clock=244+pair.OWN_BEGIN_WAIT+pair.OWN_READY_HOLD;eq(pair.own_step(c.env),'OWN-SESSION-HANDED')
end)
test('a1224: HELD or an unknown phase keep the rules as before',function()
  -- review G2 (changed consciously; FAILED was here): FAILED is between sessions now (the boot resume presses Start again)
  for _,state in ipairs({'HELD',false}) do
    local c=session_world(state or nil);c.b.graph=true;c.b.first='t1';c.b.ready=true
    c.clock=120;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(state))
    c.clock=125;eq(pair.own_step(c.env),'OWN-SESSION-HANDED',tostring(state));eq(waits(c),0)
  end
end)
test('a1224: no follow between sessions',function()
  local c=session_world('STARTING');c.b.graph=true;c.b.first='t2';c.b.ready=true
  for _,clock in ipairs({120,125,131}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  eq(#installs(c.ev),1);eq(c.marker.follow_kept,nil)
end)
test('a1224: carry_session_phase reads the record and never raises',function()
  local c=world()
  pair.read_state=function() return {phase='STOPPED'} end;eq(pair.carry_session_phase(c.env),'STOPPED')
  pair.read_state=function() return {} end;eq(pair.carry_session_phase(c.env),nil)
  pair.read_state=function() error({code='PAIR-STATE-UNVERIFIED'},0) end;eq(pair.carry_session_phase(c.env),nil)
  pair.read_state=function() return nil end
end)
-- a12-24 (plug alpha12-23 P2: the carry on OpenVPN died ~5 s after wgclient1's ifup, the 5 s cadence + OWN_FAILS moved it ~8.5 s later).
-- Python twin: test_own_carry.py EventProbeTests
local function probes(c,id) local n=0;for _,e in ipairs(c.ev) do if e[1]=='probe' and e[2]==id then n=n+1 end end;return n end
test('a1224: the event probe constants',function()
  eq(pair.OWN_EVENT_WINDOW,30);eq(pair.OWN_EVENT_EVERY,1);eq(pair.OWN_CHECK_EVERY,5)
end)
test('a1224 P2 timeline: a tunnel ifup makes every pass probe, the dead carrier moves within two passes',function()
  local c=world();c.b.probe.A=false;c.clock=73;eq(pair.own_step(c.env),'OWN-ON')
  c.clock=74;pair.own_step(c.env);c.clock=76;eq(pair.own_step(c.env),'OWN-ON')  -- a12-26 C: the move after OWN_FAIL_SPAN s
  eq(c.marker.carrier,'B');c.b.probe.A=true
  local ages={A=nil,B=60}
  c.b.tunnel_uptime=function(m) return ages[m.id] end
  c.clock=126;pair.own_step(c.env);c.clock=127;pair.own_step(c.env)
  local before=probes(c,'B')
  ages.A=0;c.clock=128.4;pair.own_step(c.env);eq(probes(c,'B'),before,'review E2: the uptime read of 127 s is reused')
  c.clock=129.2;pair.own_step(c.env);eq(probes(c,'B'),before+1)
  c.b.probe.B=false
  c.clock=134;ages.A=6;pair.own_step(c.env);eq(fv(c.marker.fails),1);eq(fv(c.marker.failed_since),134)
  -- review E1: two failures 1 s apart never move the carry; they must span OWN_FAIL_SPAN s
  c.clock=135;ages.A=7;pair.own_step(c.env);eq(c.marker.carrier,'B')
  c.clock=136;ages.A=8;pair.own_step(c.env);eq(fv(c.marker.fails),3)
  c.clock=137;ages.A=9;eq(pair.own_step(c.env),'OWN-ON');eq(c.marker.failed_since,nil)
  eq(c.marker.carrier,'A');eq(logged(c,'own carry probe failed on B, moving to A'),1);eq(resets(c.ev),'A>B,B>A','the placement move, then the event move')
end)
test('a1224: one failed probe makes the next pass probe',function()
  local c=world();c.clock=74;pair.own_step(c.env)
  c.b.probe.A=false;c.clock=79;pair.own_step(c.env);eq(fv(c.marker.fails),1)
  c.clock=79.5;pair.own_step(c.env);eq(fv(c.marker.fails),1,'at most every OWN_EVENT_EVERY s')
  c.clock=80;pair.own_step(c.env);eq(fv(c.marker.fails),2);eq(c.marker.carrier,'A','review E1: span < 3 s')
  c.clock=82;eq(pair.own_step(c.env),'OWN-ON');eq(c.marker.carrier,'B')
end)
test('a1224 review E1: a blip that passes again clears the run',function()
  local c=world();c.clock=74;pair.own_step(c.env)
  c.b.probe.A=false;c.clock=79;pair.own_step(c.env);c.clock=80;pair.own_step(c.env)
  c.b.probe.A=true;c.clock=81;pair.own_step(c.env);eq(fv(c.marker.fails),0);eq(c.marker.failed_since,nil)
  c.b.probe.A=false;c.clock=86;pair.own_step(c.env);eq(fv(c.marker.failed_since),86)
  c.clock=87;pair.own_step(c.env);eq(c.marker.carrier,'A','a new run counts from 86 s');eq(resets(c.ev),'')
end)
test('a1224 review E2: the uptime is read at most every two seconds',function()
  local c=world();c.clock=74;pair.own_step(c.env);local reads={}
  c.b.tunnel_uptime=function(m) reads[#reads+1]=m.id;return nil end
  for _,clock in ipairs({75,76,76.5,77,78}) do c.clock=clock;pair.own_step(c.env) end
  eq(table.concat(reads,','),'A,B,A,B','reads at 75 s and 77 s only')
end)
test('a1224 review G1: a RUNNING record of the boot before is not running',function()
  local c=session_world('RUNNING');c.b.graph=true;c.b.first='t1';c.b.ready=true
  eq(pair.carry_session_phase(c.env),'STARTING','no run mark of this boot')
  for _,clock in ipairs({120,125,130}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  eq(has(c.ev,'remove'),false);eq(waits(c),1)
  run_mark(c,'b0');eq(pair.carry_session_phase(c.env),'STARTING','another boot')
  run_mark(c,nil,'s0');eq(pair.carry_session_phase(c.env),'STARTING','another record')
  run_mark(c);eq(pair.carry_session_phase(c.env),'RUNNING')
  c.clock=131;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.clock=136;eq(pair.own_step(c.env),'OWN-SESSION-HANDED')
end)
test('a1224 review G1: save marks a RUNNING record of this boot',function()
  local c=world();local rs=pair.read_state
  pair.save(c.env,{id='s1',phase='STARTING'});eq(c.files[TMP..'/'..pair.SESSION_RUN_FILE],nil)
  pair.save(c.env,{id='s1',phase='RUNNING'})
  local row=require('canon').decode(c.files[TMP..'/'..pair.SESSION_RUN_FILE]);eq(row.boot_id,'b1');eq(row.id,'s1')
end)
test('a1224 review M1: the owner Stop releases at once while STOPPED',function()
  local c=session_world('STOPPED')
  c.clock=244;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  c.wanted=false;c.clock=245;eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED');eq(has(c.ev,'remove'),true)
  eq(c.marker.released,'BOOT-CARRY-NOT-WANTED')
end)
test('a1224 review G2: FAILED waits for the resume retry, then the bound',function()
  local c=session_world('FAILED');c.b.graph=true;c.b.first='t1';c.b.ready=true
  c.clock=150;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(fv(c.marker.between_kept),150)
  eq(logged(c,'BOOT-CARRY-SESSION-WAIT: own carry kept while the session of this boot is FAILED (SESSION-GL waits for RUNNING) at 150 s'),1)
  c.clock=155;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(has(c.ev,'remove'),false)
  c.clock=150+pair.OWN_BEGIN_WAIT;pair.own_step(c.env)
  c.clock=150+pair.OWN_BEGIN_WAIT+pair.OWN_READY_HOLD;eq(pair.own_step(c.env),'OWN-SESSION-HANDED')
end)
test('a1224 review: a stamp ahead of the clock ends the bound',function()
  local c=session_world('STOPPED');c.b.graph=true;c.b.first='t1';c.b.ready=true
  c.marker.between_kept=500
  c.clock=200;eq(pair.own_step(c.env),'OWN-SESSION-WAIT','the rules as before: the hold starts');eq(fv(c.marker.session_ready_since),200)
  c.clock=205;eq(pair.own_step(c.env),'OWN-SESSION-HANDED')
end)
test('a1224 review M2: a flapping session keeps the bound',function()
  local c=session_world('STOPPING')
  c.clock=100;pair.own_step(c.env);eq(fv(c.marker.between_kept),100)
  c.state='RUNNING';run_mark(c);c.clock=101;pair.own_step(c.env)
  c.state='STOPPING';c.clock=102;pair.own_step(c.env)
  eq(fv(c.marker.between_kept),100,'not re-armed');eq(waits(c),2,'logged again')
end)
test('a1224: no event keeps the five second cadence',function()
  local c=world();c.b.tunnel_uptime=function() return nil end;c.clock=74;pair.own_step(c.env)
  local n0=probes(c,'A')
  for _,clock in ipairs({75,76,77,78}) do c.clock=clock;pair.own_step(c.env) end
  eq(probes(c,'A'),n0)
  c.b.tunnel_uptime=function() return 31 end;c.clock=78.5;pair.own_step(c.env);eq(probes(c,'A'),n0,'older than the window')
  c.b.tunnel_uptime=function() error('ubus') end;c.clock=78.9;pair.own_step(c.env);eq(probes(c,'A'),n0,'unknown uptime: no event')
  c.clock=79;pair.own_step(c.env);eq(probes(c,'A'),n0+1)
end)

-- a12-33 (plug P3: LAN DNS dead 28-37 s from GL's dnsmasq restart to the carry's removal): counters, the stall rule, GL's dnsmasq start,
-- dns_release and the carry without DNS pieces. Python twin: A1233DnsHandTests
test('a1233 dns counters from iptables-save -c',function()
  local nat='[143:9207] -A PREROUTING -j HOMENSAI_CARRY_DNS\n'
    ..'[91:5737] -A HOMENSAI_CARRY_DNS -i br-lan -p udp -m udp --dport 53 -j DNAT --to-destination 192.168.12.1:5354\n'
    ..'[0:0] -A HOMENSAI_CARRY_DNS -i br-lan -p tcp -m tcp --dport 53 -j DNAT --to-destination 192.168.12.1:5354\n'
  local filt='[7:500] -A HOMENSAI_CARRY_OUT -o br-lan -p udp -m udp --sport 5354 -j RETURN\n'
  local c=own.dns_counters(nat,filt);eq(c.dnat,91);eq(c.answers,7)
  eq(own.dns_counters(nat,''),nil,'no answer counter')
  eq(own.dns_counters(string.gsub(nat,'192%.168%.12%.1:5354','1.1.1.1:53'),filt),nil,'DNS_SERVER is not the cache')
  eq(own.dns_counters('',''),nil)
end)
test('a1233 dns stall rule',function()
  local function s(t,q,a) return {t=t,dnat=q,answers=a} end
  local q,a=own.dns_stalled(s(100,90,80),s(105,93,80),5,3);eq(q,3);eq(a,0)
  eq(own.dns_stalled(s(100,90,80),s(105,93,81),5,3),nil,'one answer')
  eq(own.dns_stalled(s(100,90,80),s(104,99,80),5,3),nil,'too short')
  eq(own.dns_stalled(s(100,90,80),s(105,92,80),5,3),nil,'too few questions')
  eq(own.dns_stalled(s(100,90,80),s(105,10,0),5,3),nil,'counters went back')
  eq(own.dns_stalled({t=1},s(105,93,80),5,3),nil)
end)
test('a1233 dns GL dnsmasq start is the newest instance start',function()
  local root=TMP..'/a1233-gl-'..tostring(os.time())..'-'..tostring(math.random(100000,999999))
  os.execute("rm -rf '"..root.."'; mkdir -p '"..root.."/run' '"..root.."/proc'")
  for _,r in ipairs({{'dnsmasq.cfg01411c.pid','26196','9700'},{'dnsmasq.wgclient1.pid','26198','9712'},{'other.pid','1','99999'}}) do
    write_file(root..'/run/'..r[1],r[2]..'\n')
    os.execute("mkdir -p '"..root..'/proc/'..r[2].."'")
    local f={'S'};for _=1,18 do f[#f+1]='0' end;f[#f+1]=r[3];f[#f+1]='0'
    write_file(root..'/proc/'..r[2]..'/stat',r[2]..' (dns masq) '..table.concat(f,' ')..'\n')
  end
  eq(own.gl_dns_started(root..'/run',root..'/proc'),97.12)
  eq(own.gl_dns_started(root..'/none',root..'/proc'),nil)
  os.execute("rm -rf '"..root.."'")
end)
test('a1233 dns payload and intact without DNS',function()
  local text=own.payload('wgclient1','','','192.168.8.1',false)
  eq(string.find(text,'HOMENSAI_CARRY_DNS',1,true),nil);eq(string.find(text,'HOMENSAI_CARRY_IN',1,true),nil);eq(string.find(text,'HOMENSAI_CARRY_OUT',1,true),nil)
  eq(string.find(text,'-A HOMENSAI_CARRY_NAT -o wgclient1 -j MASQUERADE',1,true)~=nil,true)
  eq(own.payload('wgclient1','','',nil),PAYLOAD,'default: as before')
end)
ctest('a1233 dns release keeps the carry; install without DNS never brings it back',function()
  local k=cache_kernel()
  eq((cinstall(k)),'5100');eq(string.find(k.filter,'HOMENSAI_CARRY_OUT',1,true)~=nil,true)
  eq(own.dns_release(k.x,k.run),true)
  local a,b,c=index(k.calls,'iptables -w 5 -t nat -D PREROUTING -j HOMENSAI_CARRY_DNS'),index(k.calls,'iptables -w 5 -t filter -D INPUT -j HOMENSAI_CARRY_IN'),index(k.calls,'kill 4001')
  eq(a<b and b<c,true,'the redirect first, the cache last')
  eq(string.find(k.nat,'HOMENSAI_CARRY_DNS',1,true),nil);eq(string.find(k.nat,'HOMENSAI_CARRY_NAT',1,true)~=nil,true)
  k.calls={}
  eq((own.install('wgclient1',k.x,k.run,{others={}},false)),'5100');eq(#k.writes(),0);eq(#k.starts,1,'no new cache')
  eq(own.present(k.x,k.run),true)
end)
ctest('a1233 dns server mode points to DNS_SERVER and stops the cache',function()
  local k=cache_kernel();cinstall(k)
  eq(own.dns_server(k.x,k.run),true)
  eq(string.find(k.nat,'--to-destination 1.1.1.1:53',1,true)~=nil,true);eq(own.cache_pid(k.run),nil)
  eq((own.install('wgclient1',k.x,k.run,nil)),'5100');eq(#k.starts,1)
end)

-- a12-49 (plug -45 one-of-each 17.11.2026: 3-6 s LAN DNS gap before GL's dnsmasq SIGTERM; GL's raw zone 4096/40960 for dns_mark-marked
-- questions, our answer in zone 0 without the reverse NAT): the zone-0 pin. Python twin: A1249ZoneTests
local ZONE_FRESH='*raw\n:HOMENSAI_CARRY_CTZ - [0:0]\n-F HOMENSAI_CARRY_CTZ\n-A HOMENSAI_CARRY_CTZ -i br-lan -p udp -m udp --dport 53 -j CT --zone 0\n-I PREROUTING 1 -j HOMENSAI_CARRY_CTZ\nCOMMIT\n'
local RAW_GL='-A PREROUTING -i br-lan -m comment --comment "!fw3: lan CT helper assignment" -j zone_lan_helper\n'
  ..'-A PREROUTING -p udp -m udp --dport 53 -j pre_dns_deal_conn_zone\n'
  ..'-A pre_dns_deal_conn_zone ! -i lo -p udp -m mark --mark 0x1000/0xf000 -m addrtype --dst-type LOCAL -j CT --zone 4096\n'
local RAW_MINE='-A PREROUTING -j HOMENSAI_CARRY_CTZ\n'..RAW_GL..'-A HOMENSAI_CARRY_CTZ -i br-lan -p udp -m udp --dport 53 -j CT\n'
local function ztest(name,fn) ctest(name,function() own.zone_memo=nil;local ok,err=pcall(fn);own.zone_memo=nil;if not ok then error(err,0) end end) end
local function raw_writes(k) local o={};for _,c in ipairs(k.calls) do if startswith(c,'iptables-restore') and string.sub(c,-4)=='.raw' then o[#o+1]=c end end;return o end
local function zlogged(k,text) local o={};for _,c in ipairs(k.logged()) do if string.find(c,text,1,true) then o[#o+1]=c end end;return o end
test('a1249 zone payload byte parity',function()
  eq(own.zone_payload(''),ZONE_FRESH)
  eq(own.zone_payload(RAW_GL),ZONE_FRESH,"the jump goes in front of GL's zone rule")
  eq(own.zone_payload(RAW_GL..'-A PREROUTING -j HOMENSAI_CARRY_CTZ\n'),plain_replace(ZONE_FRESH,'-I PREROUTING 1','-D PREROUTING -j HOMENSAI_CARRY_CTZ\n-I PREROUTING 1'))
  eq(own.zone_payload(RAW_MINE),plain_replace(ZONE_FRESH,'-I PREROUTING 1 -j HOMENSAI_CARRY_CTZ\n',''))
end)
test('a1249 zone placed reads the bare CT of iptables-save',function()
  eq(own.zone_placed(RAW_MINE),true,'iptables-save prints zone 0 as a bare -j CT')
  eq(own.zone_placed(plain_replace(RAW_MINE,'-j CT\n','-j CT --zone 0\n')),true)
  eq(own.zone_placed(plain_replace(RAW_MINE,'-j CT\n','-j CT --zone 4096\n')),false,'another zone is not ours')
  eq(own.zone_placed(plain_replace(RAW_MINE,'-j CT\n','-j CT --notrack\n')),false)
  eq(own.zone_placed(RAW_GL..'-A PREROUTING -j HOMENSAI_CARRY_CTZ\n-A HOMENSAI_CARRY_CTZ -i br-lan -p udp -m udp --dport 53 -j CT\n'),false,"behind GL's zone rule")
  eq(own.zone_placed('-A PREROUTING -j HOMENSAI_CARRY_CTZ\n'),false,'jump without the rule')
  eq(own.zone_placed(''),false)
end)
ztest('a1249 zone install pins before the divert and then writes nothing',function()
  local k=cache_kernel();k.raw=RAW_GL
  eq((cinstall(k)),'5100')
  local raw,main=nil,nil
  for i,c in ipairs(k.calls) do
    if startswith(c,'iptables-restore') then
      if string.sub(c,-4)=='.raw' then raw=raw or i else main=main or i end
    end
  end
  eq(raw~=nil and main~=nil and raw<main,true,'the zone pin is in force before the DNAT exists')
  eq(split(k.raw)[1],'-A PREROUTING -j HOMENSAI_CARRY_CTZ','our jump is the first raw PREROUTING rule')
  eq(own.zone_placed(k.raw),true);eq(#k.logged(),0)
  k.calls={}
  eq((cinstall(k)),'5100');eq(#raw_writes(k),0);eq(#k.writes(),0);eq(#k.logged(),0)
end)
ztest('a1249 zone the server redirect is pinned too',function()
  local k=cache_kernel()
  eq((own.install('wgclient1',k.x,k.run,nil)),'5100')
  eq(string.find(k.nat,'--to-destination 1.1.1.1:53',1,true)~=nil,true);eq(own.zone_placed(k.raw),true)
end)
ztest('a1249 zone a rule put ahead is found and put behind with one line',function()
  local k=cache_kernel();cinstall(k)
  k.raw='-A PREROUTING -p udp -m udp --dport 53 -j pre_dns_deal_conn_zone\n'..k.raw
  k.calls={}
  eq((cinstall(k)),'5100');eq(#raw_writes(k),1);eq(own.zone_placed(k.raw),true)
  local lines=zlogged(k,'OWN-DNS-ZONE')
  eq(#lines,1);eq(lines[1],'logger -t homensai-vpn OWN-CARRY-REWRITTEN: OWN-DNS-ZONE on wgclient1')
end)
ztest('a1249 zone a refused raw write logs once and the carry goes on',function()
  local k=cache_kernel()
  local inner=k.x
  local x=function(argv)
    if argv[1]=='iptables-restore' and string.sub(argv[#argv],-4)=='.raw' then k.calls[#k.calls+1]=table.concat(argv,' ');return 2,'' end
    return inner(argv)
  end
  eq((own.install('wgclient1',x,k.run,{others={}})),'5100','fail-open: the carry as -47')
  eq(string.find(k.nat,'HOMENSAI_CARRY_DNS',1,true)~=nil,true)
  local lines=zlogged(k,'OWN-CARRY-IPTABLES')
  eq(#lines,1);eq(lines[1],'logger -t homensai-vpn OWN-CARRY-IPTABLES: raw DNS zone piece not placed (iptables-restore rc 2) on wgclient1; LAN DNS of the carry as before')
  own.install('wgclient1',x,k.run,{others={}})
  eq(#zlogged(k,'OWN-CARRY-IPTABLES'),1,'one line per reason and process')
end)
ztest('a1249 zone a failed first install leaves no pin without the divert',function()
  local k=cache_kernel()
  local inner=k.x
  local x=function(argv)
    if argv[1]=='iptables-restore' and string.sub(argv[#argv],-4)~='.raw' then k.calls[#k.calls+1]=table.concat(argv,' ');return 1,'' end
    return inner(argv)
  end
  local t,code=own.install('wgclient1',x,k.run,{others={}})
  eq(t,nil);eq(code,'OWN-CARRY-IPTABLES')
  eq(string.find(k.raw,'HOMENSAI_CARRY_CTZ',1,true),nil,'no divert: no pin')
  cinstall(k)
  eq(string.find(k.nat,'-A PREROUTING -j HOMENSAI_CARRY_DNS',1,true)~=nil,true)
  k.filter=plain_replace(k.filter,'-A FORWARD -j HOMENSAI_CARRY_FWD\n','')
  t,code=own.install('wgclient1',x,k.run,{others={}})
  eq(code,'OWN-CARRY-IPTABLES');eq(own.zone_placed(k.raw),true,'the divert is still in force: the pin stays with it')
end)
ztest('a1249 zone memo resets with the carry and a stuck pin is logged',function()
  local k=cache_kernel()
  own.zone_memo='iptables-restore rc 2'
  cinstall(k)
  eq(own.dns_release(k.x,k.run),true);eq(own.zone_memo,nil)
  local inner=k.x
  local stuck=function(argv)
    if argv[1]=='iptables' and argv[4]=='-t' and argv[5]=='raw' then k.calls[#k.calls+1]=table.concat(argv,' ');return 1,'' end
    return inner(argv)
  end
  k.raw='-A PREROUTING -j HOMENSAI_CARRY_CTZ\n:HOMENSAI_CARRY_CTZ - [0:0]\n'
  eq((own.install('wgclient1',stuck,k.run,{others={}},false)),'5100')
  local lines=zlogged(k,'OWN-CARRY-IPTABLES')
  eq(#lines,1);eq(lines[1],'logger -t homensai-vpn OWN-CARRY-IPTABLES: raw DNS zone piece not placed (removal) on wgclient1; LAN DNS of the carry as before')
  eq(own.remove(k.x,k.run),true);eq(own.zone_memo,nil)
end)
ztest('a1249 zone release, remove and off take the pin away',function()
  local k=cache_kernel();cinstall(k)
  eq(own.dns_release(k.x,k.run),true)
  local a,b,c=index(k.calls,'iptables -w 5 -t nat -D PREROUTING -j HOMENSAI_CARRY_DNS'),index(k.calls,'iptables -w 5 -t raw -D PREROUTING -j HOMENSAI_CARRY_CTZ'),index(k.calls,'kill 4001')
  eq(a~=nil and b~=nil and c~=nil and a<b and b<c,true,'the redirect, then the pin, the cache last')
  eq(string.find(k.raw,'HOMENSAI_CARRY_CTZ',1,true),nil)
  k.raw='-A PREROUTING -j HOMENSAI_CARRY_CTZ\n:HOMENSAI_CARRY_CTZ - [0:0]\n-A HOMENSAI_CARRY_CTZ -i br-lan -p udp -m udp --dport 53 -j CT\n'
  eq((own.install('wgclient1',k.x,k.run,{others={}},false)),'5100')
  eq(string.find(k.raw,'HOMENSAI_CARRY_CTZ',1,true),nil,'handed: a left-over pin goes')
  eq(own.remove(k.x,k.run),true)
  k.raw=':HOMENSAI_CARRY_CTZ - [0:0]\n'
  eq(own.present(k.x,k.run),true,'a left-over chain counts as present')
  eq(own.remove(k.x,k.run),true);eq(string.find(k.raw,'HOMENSAI_CARRY_CTZ',1,true),nil)
end)

-- a12-33 own_step: OWN-CARRY-DNS-HANDED / OWN-CARRY-DNS-STALL. Python twin: A1233DnsStepTests
local function dns_world()
  local c=world()
  local b=c.b
  pair.dns_pause=function() end  -- a12-41: no real sleeping in the poll
  b.counters=nil;b.gl_started=nil;b.gl_answers=false;b.dns_ok=true;b.modes={}
  function b.own_dns_counters() if b.counters then return {dnat=b.counters[1],answers=b.counters[2]} end;return nil end
  function b.gl_dns_started() return b.gl_started end
  b.gl_asks=0;b.gl_answer_after=nil
  function b.gl_dns_proof(quick) c.ev[#c.ev+1]={'gl_dns'};c.quick=c.quick or {};c.quick[#c.quick+1]=quick==true;b.gl_asks=b.gl_asks+1;return b.gl_answers or (b.gl_answer_after~=nil and b.gl_asks>=b.gl_answer_after) end
  function b.own_dns_release() c.ev[#c.ev+1]={'dns_release'};return b.dns_ok end
  function b.own_dns_server() c.ev[#c.ev+1]={'dns_server'};return b.dns_ok end
  local install=b.own_install
  function b.own_install(dev) b.modes[#b.modes+1]=tostring(b.own_dns_mode);return install(dev) end
  eq(pair.own_step(c.env),'OWN-ON')
  return c
end
local function nlog(c,text) local o={};for _,l in ipairs(c.logs) do if string.find(l,text,1,true) then o[#o+1]=l end end;return o end
local function nevents(ev,name) local n=0;for _,e in ipairs(ev) do if e[1]==name then n=n+1 end end;return n end
test('a1233 own_step dns: GL restart then answer hands DNS over once',function()
  local c=dns_world()
  c.clock=90;c.b.gl_started=60;pair.own_step(c.env);eq(nevents(c.ev,'dns_release'),0,'a start before the carry is no restart')
  c.b.gl_started=97;c.clock=98;pair.own_step(c.env);eq(nevents(c.ev,'dns_release'),0,'not answering yet')
  c.b.gl_answers=true;c.clock=100;pair.own_step(c.env)
  eq(nevents(c.ev,'dns_release'),1)
  local h=nlog(c,'OWN-CARRY-DNS-HANDED');eq(#h,1)
  eq(h[1],'OWN-CARRY-DNS-HANDED: LAN DNS handed to the router resolver (GL dnsmasq restarted at 97 s) while the carry stays on wgclient1 at 100 s')
  eq(fv(c.marker.dns_handed),100);eq(c.marker.own,true)
  c.clock=106;pair.own_step(c.env);eq(nevents(c.ev,'dns_release'),1,'once')
  eq(c.b.own_dns_mode,'off');eq(c.b.modes[#c.b.modes],'off','the repair keeps the hand-over')
end)
-- a12-45: the DNS side first in the pass, and a GL start after the pass clock counts at once. Python twin: A1233DnsStepTests.test_a1245_*
local function first_index(ev,name) for i,e in ipairs(ev) do if e[1]==name then return i end end;return nil end
test('a1245 own_step dns: the DNS side runs before the probe of the pass',function()
  local c=dns_world()
  c.b.gl_started=97;c.b.gl_answers=true;c.clock=98+pair.OWN_CHECK_EVERY
  for i=#c.ev,1,-1 do c.ev[i]=nil end
  pair.own_step(c.env)
  eq(first_index(c.ev,'probe')~=nil,true,'the probe of this pass is due');eq(nevents(c.ev,'dns_release'),1)
  eq(first_index(c.ev,'dns_release')<first_index(c.ev,'probe'),true)
end)
test('a1245 own_step dns: a GL start after the pass clock counts in the same pass',function()
  local c=dns_world()
  c.b.gl_started=98.6;c.b.gl_answers=true;c.clock=98
  local counters=c.b.own_dns_counters
  c.b.own_dns_counters=function() c.clock=98.7;return counters() end  -- the clock moves on while the pass runs
  pair.own_step(c.env);eq(nevents(c.ev,'dns_release'),1)
  local d=dns_world();d.b.gl_started=500;d.b.gl_answers=true;d.clock=98
  pair.own_step(d.env);eq(nevents(d.ev,'dns_release'),0,'a start in the future is still no restart')
end)
test('a1233 own_step dns: stall hands over when the router resolver answers',function()
  local c=dns_world()
  c.b.counters={90,80};c.clock=80;pair.own_step(c.env)
  c.b.counters={95,80};c.clock=86;c.b.gl_answers=true;pair.own_step(c.env)
  local s=nlog(c,'OWN-CARRY-DNS-STALL');eq(#s,1)
  eq(s[1],'OWN-CARRY-DNS-STALL: 5 LAN questions and 0 answers of the cache in 5 s on wgclient1; handed to the router resolver at 86 s')
  local h=nlog(c,'OWN-CARRY-DNS-HANDED');eq(#h,1)
  eq(h[1],'OWN-CARRY-DNS-HANDED: LAN DNS handed to the router resolver (stalled cache) while the carry stays on wgclient1 at 86 s')
end)
test('a1233 own_step dns: stall without a router resolver goes to DNS_SERVER',function()
  local c=dns_world()
  c.b.counters={90,80};c.clock=80;pair.own_step(c.env)
  c.b.counters={94,80};c.clock=86;pair.own_step(c.env)
  local s=nlog(c,'OWN-CARRY-DNS-STALL');eq(#s,1)
  eq(s[1],'OWN-CARRY-DNS-STALL: 4 LAN questions and 0 answers of the cache in 5 s on wgclient1; LAN DNS to 1.1.1.1:53 through wgclient1 at 86 s')
  eq(nevents(c.ev,'dns_server'),1);eq(nevents(c.ev,'dns_release'),0);eq(fv(c.marker.dns_server),86);eq(c.b.own_dns_mode,'server')
  c.clock=92;pair.own_step(c.env);eq(#nlog(c,'OWN-CARRY-DNS-STALL'),1,'one line')
  c.b.gl_started=95;c.b.gl_answers=true;c.clock=96;pair.own_step(c.env);eq(#nlog(c,'OWN-CARRY-DNS-HANDED'),1)
end)
-- a12-41 (b): the poll inside the pass. Python twin: A1233DnsStepTests.test_a1241_*
local function poll_world()
  local c=dns_world()
  c.pauses={};c.jev={}
  local keep_pause,keep_mono=pair.dns_pause,pair.dns_mono
  pair.dns_pause=function(s) c.pauses[#c.pauses+1]=s end
  local tj=require('takeover_journal');local keep_event=tj.event
  tj.event=function(kind,detail) c.jev[#c.jev+1]={kind,detail} end
  c.restore=function() pair.dns_pause=keep_pause;pair.dns_mono=keep_mono;tj.event=keep_event end
  return c
end
test('a1241 own_step dns: the hand-over follows the first answer inside the same pass',function()
  local c=poll_world()
  c.b.gl_started=97;c.clock=98;c.b.gl_answer_after=4
  local ok,err=pcall(pair.own_step,c.env);c.restore();if not ok then error(err,0) end
  eq(nevents(c.ev,'gl_dns'),4);eq(#c.pauses,3);eq(c.pauses[1],pair.OWN_DNS_POLL_STEP)
  eq(nevents(c.ev,'dns_release'),1);eq(#nlog(c,'OWN-CARRY-DNS-HANDED'),1)
  eq(#c.jev,1);eq(c.jev[1][1],'dns');eq(c.jev[1][2].step,'gl_proof');eq(c.jev[1][2].asks,4);eq(c.jev[1][2].ok,1)
end)
test('a1241 own_step dns: the poll is bounded and keeps the cache when GL never answers',function()
  local c=poll_world()
  c.b.gl_started=97;c.clock=98
  local ok,err=pcall(pair.own_step,c.env);c.restore();if not ok then error(err,0) end
  eq(nevents(c.ev,'gl_dns'),pair.OWN_DNS_POLL_TRIES);eq(nevents(c.ev,'dns_release'),0)
  eq(c.jev[1][2].asks,pair.OWN_DNS_POLL_TRIES);eq(c.jev[1][2].ok,0)
  eq(c.marker.dns_handed,nil,'the cache stays: it still serves')
end)
test('a1241 own_step dns: patient asks are quick (Python: test_a1241_patient_asks_are_quick_and_a_stall_ask_is_not)',function()
  local c=poll_world()
  c.b.gl_started=97;c.clock=98;c.b.gl_answer_after=3
  local ok,err=pcall(pair.own_step,c.env);c.restore();if not ok then error(err,0) end
  eq(#c.quick,3);for i=1,3 do eq(c.quick[i],true) end
end)
test('a1241 own_step dns: the poll has a wall bound',function()
  local c=poll_world()
  local ticks={0.0,1.0,2.5,7.0,9.0,11.0,13.0};local n=0
  pair.dns_mono=function() n=n+1;return ticks[n] end
  c.b.gl_started=97;c.clock=98
  local ok,err=pcall(pair.own_step,c.env);c.restore();if not ok then error(err,0) end
  eq(nevents(c.ev,'gl_dns'),3,'the first ask + the asks until OWN_DNS_POLL_SECONDS ran out')
end)
test('a1241 own_step dns: no restart no ask, and a stall is not patient',function()
  local c=poll_world()
  c.clock=98
  local ok,err=pcall(function()
    pair.own_step(c.env);eq(nevents(c.ev,'gl_dns'),0);eq(#c.jev,0)
    c.b.counters={90,80};c.clock=100;pair.own_step(c.env)
    c.b.counters={95,80};c.clock=106;pair.own_step(c.env)
    eq(nevents(c.ev,'gl_dns'),1,'a stalled cache serves nobody: one ask, no waiting');eq(#c.pauses,0)
  end)
  c.restore();if not ok then error(err,0) end
end)
test('a1233 own_step dns: an answering cache is never touched',function()
  local c=dns_world()
  c.b.counters={90,80};c.clock=80;pair.own_step(c.env)
  for _,r in ipairs({{86,95,85},{92,99,89},{98,120,110}}) do c.b.counters={r[2],r[3]};c.clock=r[1];pair.own_step(c.env) end
  eq(#nlog(c,'OWN-CARRY-DNS'),0);eq(nevents(c.ev,'gl_dns'),0)
end)

------------------------------------------------------------------------------------------------------
-- a12-38 keep primary (owner 16.11.2026 09:50, "keep the channel that works"; MT3000 plug P23 nt10-plugp233329 on -35: the own carry rode
-- the working primary, GL's graph of the COMMITTED journal routed by the reserve and the carry followed it at 124 s - FLOW-RESET-MOVED,
-- 45 flows). While the session accepts the working primary carry (pair.boot_keeps_carry) the carry does not follow GL onto the other
-- tunnel; once GL routes by the carrier, SESSION-GL on the same egress. Python twin: test_own_carry.BootKeepPrimaryTests
------------------------------------------------------------------------------------------------------
local function keep_world(first)
  local c=world();eq(pair.own_step(c.env),'OWN-ON');live(c)
  c.kept=true;pair.boot_keeps_carry=function() return c.kept end
  pair.boot_rebuild_pending=function() return false,nil end
  c.b.graph=true;c.b.ready=true;c.b.first=first or 't2'
  return c
end
test('a1238 keep primary: P23 replay, no follow onto the reserve while the primary is accepted',function()
  local c=keep_world('t2')
  for _,clock in ipairs({110,118.9,124.4,131,150}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  eq(c.marker.carrier,'A');eq(resets(c.ev),'','no FLOW-RESET-MOVED');eq(has(c.ev,'remove'),false);eq(#installs(c.ev),1)
  eq(logged(c,pair.BOOT_PRIMARY_KEPT),1,'logged once');eq(c.marker.session_ready_since,nil)
  c.b.first='t1';c.kept=false
  c.clock=160;pair.own_step(c.env);c.clock=160+pair.OWN_READY_HOLD
  eq(pair.own_step(c.env),'OWN-SESSION-HANDED');eq(resets(c.ev),'')
end)
test('a1238 keep primary: without the acceptance the carry follows GL as before',function()
  local c=keep_world('t2');c.kept=false
  c.clock=120;pair.own_step(c.env)
  c.clock=125;eq(pair.own_step(c.env),'OWN-ON');eq(c.marker.carrier,'B');eq(resets(c.ev),'A>B')
  eq(logged(c,pair.BOOT_PRIMARY_KEPT),0)
end)
test('a1250 T9 (design R1): after PAIR-CLEANUP-BOUND closed the journal no follow onto the reserve between sessions',function()
  -- boot_keeps_carry is false (journal ROLLED-BACK); the pass that closed it wrote STOPPING, then STOPPED; the resumed Start STARTING
  -- Python twin: tests/test_a1250_cleanup_bound.py R1NoFollowAfterTheBound
  local c=keep_world('t2');c.kept=false
  c.state='STOPPING';pair.read_state=function() return {id='s1',phase=c.state} end
  for _,clock in ipairs({170,175,181}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  c.state='STOPPED'
  for _,clock in ipairs({186,200}) do c.clock=clock;eq(pair.own_step(c.env),'OWN-SESSION-WAIT',tostring(clock)) end
  c.state='STARTING';c.clock=220;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  eq(c.marker.carrier,'A');eq(resets(c.ev),'');eq(has(c.ev,'remove'),false);eq(#installs(c.ev),1)
end)
test('a1238 keep primary: the ceiling still bounds the carry',function()
  local c=keep_world('t2');c.clock=100;pair.own_step(c.env)
  c.clock=74+pair.OWN_SESSION_CEILING;eq(pair.own_step(c.env),'OWN-SESSION-BOUND','the ceiling')
end)

for _,k in ipairs(keys) do pair[k]=orig[k] end
package.loaded['boot_resume']=orig_br
package.loaded['durable']=orig_durable
print('test_own_carry.lua: '..count..' tests OK')
