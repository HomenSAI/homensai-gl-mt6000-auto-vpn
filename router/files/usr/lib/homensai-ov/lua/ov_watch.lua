-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module a13-162: what the ping cannot see (the big packet check, the counter of LAN packets past the tunnels).
-- Python twin: py/ov_watch.py (the reference; read its header).
local M={}
local I=require('ov_import')
M.TARGETS={'1.0.0.1','9.9.9.9'}
M.PAD=2400
M.TMO=4
M.BIG_TMO=6
M.FAST=2.0
M.EVERY=20
M.AGAIN=3
M.CONFIRM=2
M.WINDOW=600
M.SUSPEND=1800
M.NFT_TABLE='homensai_watch'
M.BYPASS_EVERY=10
M.BYPASS_SAY=3600
local PRIVATE4='0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/3'
local PRIVATE6='::1/128, fc00::/7, fe80::/10, ff00::/8'

function M.targets(given)
  local out={}
  for _,ip in ipairs(type(given)=='table' and given or {}) do
    if I.ipv4(ip) and ip~=out[1] and #out<2 then out[#out+1]=ip end
  end
  if #out>=2 then return out end
  return {M.TARGETS[1],M.TARGETS[2]}
end

function M.script(dev,given,n,turn)  -- n = 2 both targets, 1 = one of them (turn picks it)
  dev=tostring(dev or '')
  if not string.match(dev,'^[A-Za-z0-9_.-]+$') or #dev>15 then return nil end
  local parts={}
  local list=M.targets(given)
  if (n or 2)<2 then list={list[(turn or 0)%2+1]} end
  for _,ip in ipairs(list) do
    parts[#parts+1]="( r=$(curl -q -s -m "..M.TMO.." --max-filesize 65536 --noproxy '*' --interface 'if!"..dev.."' -w '\\nT=%{time_total}' "..
      "https://"..ip.."/cdn-cgi/trace 2>/dev/null); e=$?; t=$(printf '%s\\n' \"$r\" | sed -n 's/^T=\\([0-9.]*\\)$/\\1/p'); "..
      "echo \"S "..ip.." $e ${t:-99}\"; printf '%s\\n' \"$r\" | sed -n 's/^loc=\\([A-Z][A-Z]\\)$/L \\1/p' ) &"
    parts[#parts+1]="( curl -q -s -o /dev/null -m "..M.BIG_TMO.." --noproxy '*' --interface 'if!"..dev.."' -H 'X-Pad: "..
      string.rep('a',M.PAD).."' https://"..ip.."/cdn-cgi/trace 2>/dev/null; echo \"B "..ip.." $?\" ) &"
  end
  return table.concat(parts,' ')..' wait\n'
end

function M.parse(text)  -- {round, loc} | nil (see py)
  local small,big,loc={},{},nil
  for ln in string.gmatch(tostring(text or ''),'[^\n]+') do
    local ip,rc,t=string.match(ln,'^S ([0-9.]+) ([0-9]+) ([0-9.]+)%s*$')
    local whole,frac=string.match(t or '','^([0-9]+)(.*)$')
    if ip and #rc<=3 and whole and #whole<=4 and (frac=='' or (string.match(frac,'^%.[0-9]+$') and #frac<=10)) then
      small[ip]={tonumber(rc),tonumber(t)}
    else
      local bip,brc=string.match(ln,'^B ([0-9.]+) ([0-9]+)%s*$')
      if bip and #brc<=3 then
        big[bip]=tonumber(brc)
      else
        local l=string.match(ln,'^L ([A-Z][A-Z])%s*$')
        if l then loc=l end
      end
    end
  end
  if next(big)==nil then return nil end
  for ip in pairs(big) do if small[ip]==nil then return nil end end
  for ip in pairs(small) do if big[ip]==nil then return nil end end
  local good,n,all=false,0,0
  for ip,rc in pairs(big) do
    all=all+1
    if rc==0 then good=true end
    if rc==28 and small[ip][1]==0 and small[ip][2]<M.FAST then n=n+1 end
  end
  return {round=good and 'good' or (n>=2 and 'bad' or ((all==1 and n==1) and 'suspect' or 'unknown')),loc=loc}
end

function M.due(st,key,now)
  if st==nil or st.key~=key or st.t==nil then return true end
  local gap=st.ask==2 and M.AGAIN or M.EVERY
  return now-st.t>=gap or now<st.t
end

function M.suspended(book,scope,now)
  local u=(book['until'] or {})[scope]
  return u~=nil and u-M.SUSPEND<=now and now<u
end

function M.fresh(old,key)  -- the record of a tunnel's new server (see py)
  return {key=key,streak=0,bad=false,watch=old~=nil and (old.bad==true or old.watch==true)}
end

function M.step(book,scope,tid,key,res,now)  -- nil | 'lost' | 'path' (see py)
  book.tun=book.tun or {}
  book.hits=book.hits or {}
  book['until']=book['until'] or {}
  local st=book.tun[tid]
  if st==nil or st.key~=key then st=M.fresh(st,key);book.tun[tid]=st end
  st.scope=scope
  if res==nil then return nil end
  if res.loc then st.loc=res.loc end
  st.ask=((res.round=='suspect' or res.round=='bad') and not st.bad) and 2 or 1
  if res.round=='suspect' then return nil end
  if res.round~='bad' then
    st.streak=0
    if res.round=='good' then st.bad=false;st.watch=false;book.hits[scope]=nil end
    return nil
  end
  if M.suspended(book,scope,now) then st.streak=0;return nil end
  book['until'][scope]=nil
  st.streak=st.streak+1
  if st.bad or st.streak<M.CONFIRM then return nil end
  local hits,other={},false
  for _,h in ipairs(book.hits[scope] or {}) do
    if now-h[1]>=0 and now-h[1]<M.WINDOW then hits[#hits+1]=h;if h[2]~=key then other=true end end
  end
  if other then
    book['until'][scope]=now+M.SUSPEND
    book.hits[scope]=nil
    for _,x in pairs(book.tun) do if x.scope==scope then x.bad=false;x.watch=false;x.streak=0 end end
    return 'path'
  end
  hits[#hits+1]={now,key}
  book.hits[scope]=hits
  st.bad=true
  st.ask=1  -- confirmed: from now the usual pace, one target
  return 'lost'
end

function M.lost(book,scope,tid,key,now)
  local st=(book.tun or {})[tid]
  if M.suspended(book,scope,now) then return false end
  return st~=nil and st.key==key and st.bad==true
end

function M.exits(book)
  local out={}
  for tid,st in pairs(book.tun or {}) do if st.loc then out[tid]=st.loc end end
  return out
end

function M.nft_setup(ins,keep)  -- see py
  local function ok(x) x=tostring(x);return #x<=15 and string.match(x,'^[A-Za-z0-9_.-]+$')~=nil end
  local function uniq(list)
    local seen,out={},{}
    for _,x in ipairs(list) do if ok(x) and not seen[x] then seen[x]=true;out[#out+1]=x end end
    table.sort(out)
    return out
  end
  local i=uniq(ins or {'br-lan'})
  if #i==0 then i={'br-lan'} end
  local all={}
  for _,x in ipairs(i) do all[#all+1]=x end
  for _,x in ipairs(keep or {}) do all[#all+1]=x end
  local q,excl={},''
  for _,x in ipairs(i) do q[#q+1]='"'..x..'"' end
  for _,x in ipairs(uniq(all)) do excl=excl..' oifname != "'..x..'"' end
  local head='iifname { '..table.concat(q,', ')..' } oifname != "ovw*" oifname != "ovo*"'..excl
  local t=M.NFT_TABLE
  return 'table inet '..t..'\ndelete table inet '..t..'\ntable inet '..t..' {\n chain forward {\n  type filter hook forward priority 250; policy accept;\n'..
    '  '..head..' ip daddr != { '..PRIVATE4..' } counter comment "hv_ov_bypass"\n  '..head..' ip6 daddr != { '..PRIVATE6..' } counter comment "hv_ov_bypass6"\n }\n}\n'
end

function M.nft_count(text)
  local n,sum=0,0
  for p,six in string.gmatch(tostring(text or ''),'counter packets (%d+) bytes %d+ comment "hv_ov_bypass(6?)"') do
    n=n+1;sum=sum+tonumber(p)
  end
  if n~=2 then return nil end
  return sum
end

return M
