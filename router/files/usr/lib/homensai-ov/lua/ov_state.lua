-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a13-137 «ЕДИНОЕ ЯДРО ДАННЫХ» (owner 12.12.2026): the ONE snapshot `state`. Pure. Python twin: py/ov_state.py (the
-- reference: read its header; this file follows it line by line). Shared fixtures: tests/test_ov_core137.py.
--   M.build(inp) -> state      M.serve(state,now_up,boot,alive,mode) -> + age_s / fresh      M.verdict_of(st,tid,need) -> state, why
local M={}
local json=require('cjson')
local PF=require('ov_ovprof')  -- a13-137 F14: one probe endpoint (probe_ep)
local NULL=json.null

M.V=1
M.TICK_S=10
M.STALE_TICKS=3
M.MIN_GAP=3
M.DEAD_N=2
M.TAIL=40
M.SILENT_NAMES=20
M.GAP_SLACK=30  -- a13-152 (see py)
local OV_META={held=true,soft=true,next=true,now=true}
local PROV_TITLE={nordvpn='NordVPN',proton='Proton',mullvad='Mullvad'}
local RET={['VPN-OWN-001']=true,['VPN-OWN-058']=true,['VPN-OWN-139']=true,['VPN-OWN-144']=true,['VPN-OWN-145']=true,['VPN-OWN-163']=true,['VPN-OWN-325']=true}
M.TIER={alive=0,checking=1,wait_sites=1,unchecked=2,paused=3,dead=4,off=5,empty=6}
local TIER=M.TIER
M.HEAD={
  ['gl-hold']={'warn','VPN-OWN-232','Возврат к GL: ждём VPN GL',"Back to GL: waiting for GL's VPN"},
  restoring={'warn','VPN-OWN-163','Управление возвращается к GL','Control is going back to GL'},
  enabling={'warn','VPN-OWN-135','Модуль берёт VPN на себя','The module is taking VPN over'},
  ['enable-ovpn']={'warn','VPN-OWN-374','WireGuard молчит: пробуем OpenVPN','WireGuard is silent: trying OpenVPN'},
  ['mode-unknown']={'bad','VPN-OWN-147','Режим модуля неизвестен','The module mode is unknown'},
  gl={'ok',nil,'VPN ведёт GL','GL runs VPN'},
  wan={'bad','VPN-OWN-060','Нет интернета у провайдера','No internet from the provider'},
  ['hold-wait']={'bad','VPN-OWN-194','Держим страну: ждём сервер','Holding the country: waiting for a server'},
  bridge={'ok','VPN-OWN-175','Мост: трафик идёт через резерв','Bridge: traffic goes through the reserve'},
  ['bridge-wait']={'warn','VPN-OWN-175','Мост: ждём ответ резерва','Bridge: waiting for the reserve to answer'},
  ['all-dead']={'bad','VPN-OWN-055','Основной и резервный каналы не отвечают','Primary and reserve channels are not responding'},
  connecting={'warn',nil,'VPN подключается','VPN is connecting'},
  sites={'warn',nil,'Проверяем сайты через туннель','Checking the sites through the tunnel'},
  ['carrier-down']={'warn',nil,'Основной канал не отвечает','The carrying channel does not answer'},
  ok={'ok',nil,'VPN работает','VPN works'},
  unchecked={'nodata',nil,'Канал ещё не проверен','The channel is not checked yet'},
  none={'nodata',nil,'Канал ещё не поднят','No channel up yet'},
}
local HEAD=M.HEAD
local OFF_RU,OFF_EN=' · серверы WireGuard основного выключены в настройках',' · the primary WireGuard servers are switched off in the settings'  -- a13-144 E
local NET={ok='up',bridge='up',['all-dead']='down',['hold-wait']='down',['gl-hold']='down',wan='down',['mode-unknown']='down'}
local STALE_TEXT={restart={'служба перезапускается','the service is starting again'},['no-state']={'служба ещё не записала состояние','the service has not written the state yet'},
  daemon={'служба модуля не работает','the module service is not running'},
  boot={'состояние от прошлой загрузки роутера','the state is from the previous boot of the router'},
  age={'служба не обновляла состояние %d с','the service has not updated the state for %d s'}}

local function isnull(x) return x==nil or x==NULL end
local function d(x) if type(x)=='table' and x[1]==nil then return x end return {} end  -- a JSON object (an empty table counts)
local function l(x) if type(x)=='table' and (x[1]~=nil or next(x)==nil) then return x end return {} end  -- a JSON array
local function num(x) return type(x)=='number' and x==x and x~=math.huge and x~=-math.huge end
local function s_(x) if type(x)=='string' and x~='' then return x end return nil end
local function r_(x) return math.floor(x+0.5) end
local function nn(x) if x==nil then return NULL end return x end  -- nil -> JSON null (the Python twin writes None)
local function str(x) return type(x)=='string' end

function M.numeric(code)
  if type(code)=='string' and string.match(code,'^VPN%-OWN%-%d%d%d$') then return '005-015-'..string.sub(code,-3) end
  return nil
end
local numeric=M.numeric

function M.stale_after_s(tick) return M.STALE_TICKS*(tick or M.TICK_S) end

local function wall_of(inp,t)
  if not num(t) or not num(inp.wall) or not num(inp.now) or inp.synced~=true then return nil end
  return r_(inp.wall-(inp.now-t))
end
local function ip_(h) if type(h)=='string' and h~='' then return (string.match(h,'^([^:]*)')) end return nil end

local function ring_loss(ring)
  if type(ring)~='string' or ring=='' or string.find(ring,'[^01]') then return nil end
  local _,ones=string.gsub(ring,'1','')
  return math.floor((#ring-ones)*100/#ring)
end

local function icmp(inp,host)
  local ip=ip_(host)
  local r=ip and d(inp.loss)[ip] or nil
  if type(r)~='table' or #r<3 or not num(r[1]) or not num(r[3]) then return nil end
  local ms=nil
  if num(r[2]) and r[2]>=0 then ms=r_(r[2]) end
  local stale=num(inp.loss_stale) and num(inp.now) and inp.now-r[3]>inp.loss_stale
  return {ms=nn(ms),loss=r_(r[1]),at=nn(wall_of(inp,r[3])),old=stale and true or false}
end

local function tunnels(st)
  local out={}
  for _,x in ipairs(l(st.tunnels)) do if type(x)=='table' and str(x.tunnel) then out[x.tunnel]=x end end
  return out
end
local function members(st)
  local out={}
  if st.mode=='off' then return out end  -- a13-152 (Codex r2 10, see py)
  for k,v in pairs(d(st.ovpn)) do if not OV_META[k] and type(v)=='table' then out[k]=v end end
  return out
end
local function auth_wait(st,tid,state)
  local row=d(members(st)[tid])
  if state=='dead' and num(row.auth_wait_s) and row.auth_wait_s>0 then return row.auth_wait_s end
  return NULL
end
local function need_of(st)
  local n=d(st.settings).fails_needed
  if num(n) and n>=1 then return math.floor(n) end
  return 2
end

local function judged_yes(ready,tid,sid)  -- a13-143 A: a fresh site «yes» of the judge for THIS tunnel and server (see py _judged_yes)
  if not str(tid) or not str(sid) then return false end
  for _,x in ipairs(l(ready)) do
    if type(x)=='table' and x.key==tid and x.tunnel==tid and x.server==sid and x.fresh==true then return true end
  end
  return false
end

function M.verdict_of(st,tid,need,ready)  -- a13-143 A: ready = the readiness map items (see py verdict_of)
  need=need or need_of(st)
  local ctl=d(st.ctl)
  local pend=str(tid) and d(st.pending)[tid] or nil
  local t=str(tid) and tunnels(st)[tid] or nil
  local m=str(tid) and members(st)[tid] or nil
  local function is_list(x) return type(x)=='table' and x[1]~=nil end
  if t~=nil then
    local fails=num(t.fails) and math.floor(t.fails) or 0
    if fails>=need then return 'dead',string.format('fails %d/%d',fails,need) end
    if fails>0 then
      if d(ctl.wsite)[tid]~=nil then return 'wait_sites','sites' end
      return 'checking',string.format('fails %d/%d',fails,need)
    end
    if is_list(pend) then return 'checking','attempt' end
    if d(ctl.stats)[tid]==nil then  -- a13-143 A (review): the reserve tier counts this tunnel (see py)
      local rst=d(d(ctl.prov).rst)
      local rf=d(rst.fails)[tid]
      rf=num(rf) and math.floor(rf) or 0
      if rf>=need then return 'dead',string.format('fails %d/%d',rf,need) end
      if rf>0 then return 'checking',string.format('fails %d/%d',rf,need) end
      if is_list(d(rst.pending)[tid]) then return 'checking','attempt' end
      local rs=d(d(rst.stats)[tid])  -- a13-144 A2: the reserve tier's own answer window (see py)
      if num(rs.ok_since) then
        local good=d(rst.good)[tid]
        if isnull(good) or good==t.server or t.sites_confirmed==true then return 'alive','reserve' end
        if judged_yes(ready,tid,t.server) then return 'alive','sites' end
        return 'unchecked','server-changed'
      end
    end
    if num(t.ok_since) then
      local good=d(ctl.good)[tid]
      if isnull(good) or good==t.server or t.sites_confirmed==true then return 'alive',nil end
      if judged_yes(ready,tid,t.server) then return 'alive','sites' end
      return 'unchecked','server-changed'
    end
    if judged_yes(ready,tid,t.server) then return 'alive','sites' end
    return 'unchecked','no-check'
  end
  if m~=nil then
    local rst=d(d(ctl.prov).rst)
    if d(ctl.stats)[tid]==nil and d(rst.stats)[tid]~=nil then ctl=rst;pend=d(rst.pending)[tid] end  -- a13-153: the reserve provider's own tier (see py)
    local f0=d(ctl.fails)[tid]
    local fails=num(f0) and math.floor(f0) or 0
    if m.connecting==true then return 'checking','connecting' end
    if m.verdict=='dead' or fails>=need then return 'dead',s_(m.code) or string.format('fails %d/%d',fails,need) end
    if fails>0 then
      if d(ctl.wsite)[tid]~=nil then return 'wait_sites','sites' end
      return 'checking',string.format('fails %d/%d',fails,need)
    end
    if is_list(pend) then return 'checking','attempt' end
    if m.verdict=='alive' then return 'alive',nil end
    return 'unchecked','no-check'
  end
  if str(tid) and string.sub(tid,1,1)=='v' then return 'unchecked','not-up' end
  return 'unchecked','unknown'
end
local verdict_of=M.verdict_of

local function proto_of(st,tid)
  if tid~=nil and tunnels(st)[tid]~=nil then return 'wg' end
  if tid~=nil and (members(st)[tid]~=nil or (str(tid) and string.sub(tid,1,1)=='v')) then return 'ovpn' end
  return nil
end

local function prov_title(inp,tid)
  local name=d(inp.prov)[tid]
  if type(name)~='string' or name=='' or name=='other' then return nil end
  for _,p in ipairs(l(d(d(inp.st).providers).list)) do
    if type(p)=='table' and p.name==name and s_(p.title) then return p.title end
  end
  return PROV_TITLE[name] or name
end

local function tstats(st,tid)  -- a13-149 (Codex r6 #14, see py)
  local ctl=d(st.ctl)
  local x=d(d(ctl.stats)[tid])
  if next(x)~=nil then return x end
  return d(d(d(d(ctl.prov).rst).stats)[tid])
end

local function ok_since(st,tid)
  local t=tunnels(st)[tid]
  if t~=nil and num(t.ok_since) then return t.ok_since end
  local x=tstats(st,tid)
  if num(x.ok_since) then return x.ok_since end
  return nil
end

local function tunnel_fact(st,tid)
  local t=tunnels(st)[tid]
  local x=tstats(st,tid)
  local ms
  if t~=nil and num(t.rtt) then ms=t.rtt elseif num(x.rtt) then ms=x.rtt end
  local loss
  if t~=nil and num(t.loss) then loss=t.loss else loss=ring_loss(x.ring) end
  if ms==nil and loss==nil then return nil end
  return {ms=nn(ms and r_(ms)),loss=nn(loss and math.floor(loss))}
end

-- ---- servers ----
local function probe(inp,h)
  local p=d(d(inp.probe).hosts)[h.host]
  if type(p)~='table' or type(p.state)~='string' then return nil end
  local port,proto=PF.probe_ep(h)  -- a13-137 F14 (see py)
  if not isnull(p.port) and not (num(p.port) and p.port==port) then return nil end
  if not isnull(p.proto) and not (type(p.proto)=='string' and ((string.sub(p.proto,1,3)=='tcp') and 'tcp' or 'udp')==proto) then return nil end
  local st=p.state
  local res=({alive='answer',unverified='unverified',dead='silent',refused='refused'})[st] or 'error'
  local age=nil
  if num(p.at) and num(inp.now) then age=r_(inp.now-p.at) end
  local dn
  if num(p.dead_n) then dn=math.floor(p.dead_n) elseif st=='dead' then dn=1 else dn=0 end
  return {result=res,endpoint=tostring(h.host)..':'..string.format('%d',port)..'/'..proto,
    at=nn(wall_of(inp,p.at)),ms=nn(num(p.rtt_ms) and r_(p.rtt_ms) or nil),age=nn(age),dead_n=dn}
end

local function probe_state(inp,pr)
  local fresh=d(d(inp.st).settings).ovpn_probe_fresh
  if not num(fresh) then fresh=600 end
  if pr==nil or isnull(pr.age) or pr.age>fresh then
    return 'unchecked',(pr~=nil) and 'probe-old' or 'no-check'
  end
  if pr.result=='answer' or pr.result=='unverified' then return 'alive','probe' end
  if pr.result=='refused' then return 'dead','probe-refused' end
  if pr.result=='silent' then
    if pr.dead_n>=M.DEAD_N then return 'dead','probe-silent' end
    return 'checking','probe-silent-1'
  end
  return 'unchecked','probe-error'
end

local function roles_of(inp,pair)
  local out={}
  for _,ln in ipairs(l(d(inp.st).lanes)) do if type(ln)=='table' and str(ln.tunnel) then out[ln.tunnel]='lane' end end
  if pair.reserve_tid then out[pair.reserve_tid]='reserve' end
  if pair.carrier_tid then out[pair.carrier_tid]='carrier' end
  return out
end

local function sorted_keys(t) local o={};for k in pairs(t) do o[#o+1]=k end;table.sort(o);return o end

-- a13-137 stage 5: the readiness map (see py _ready / _sites_fact)
local READY_STATES={unchecked=true,yes=true,unsure=true,no=true}
local function ready_of(inp)
  local rv=inp.ready
  if type(rv)~='table' or rv[1]~=nil then return nil end
  local now=inp.now
  local fs=num(rv.fresh_s) and rv.fresh_s or nil
  local rows={}
  for _,x in ipairs(l(rv.items)) do
    if type(x)=='table' and type(x.key)=='string' then
      local at=num(x.at) and x.at or nil
      local age=nil
      if at~=nil and num(now) then age=r_(now-at) end
      local state=READY_STATES[x.state] and x.state or 'unchecked'
      rows[#rows+1]={key=x.key,tunnel=s_(x.tunnel),server=s_(x.server),state=state,why=s_(x.why),kind=s_(x.kind),at=wall_of(inp,at),
        age=age,ok=num(x.ok) and math.floor(x.ok) or nil,asked=num(x.asked) and math.floor(x.asked) or nil,
        remaining_s=age~=nil and fs~=nil and math.max(0,math.floor(fs-(now-at))) or NULL,
        fresh=state=='yes' and age~=nil and fs~=nil and now-at>=0 and now-at<=fs}
    end
  end
  return {carrier_s=num(rv.carrier_s) and rv.carrier_s or nil,reserve_s=num(rv.reserve_s) and rv.reserve_s or nil,
    sweep_s=num(rv.sweep_s) and rv.sweep_s or nil,fresh_s=fs,items=rows}
end
local function ready_json(r)  -- nil -> JSON null for every field (the Python twin writes None)
  if r==nil then return NULL end
  local items={}
  for i,x in ipairs(r.items) do
    items[i]={key=x.key,tunnel=nn(x.tunnel),server=nn(x.server),state=x.state,why=nn(x.why),kind=nn(x.kind),at=nn(x.at),age=nn(x.age),
      ok=nn(x.ok),asked=nn(x.asked),remaining_s=x.remaining_s,fresh=x.fresh}
  end
  return {carrier_s=nn(r.carrier_s),reserve_s=nn(r.reserve_s),sweep_s=nn(r.sweep_s),fresh_s=nn(r.fresh_s),items=items}
end
local function sites_fact(inp,sid,tid)
  local best=nil
  for _,x in ipairs((inp._ready or {}).items or {}) do
    if (sid~=nil and x.server==sid) or (tid~=nil and x.key==tid) then
      if x.age~=nil and (best==nil or best.age==nil or x.age<best.age) then best=x
      elseif best==nil then best=x end
    end
  end
  if best==nil then return NULL end
  return {state=best.state,ok=nn(best.ok),asked=nn(best.asked),kind=nn(best.kind),at=nn(best.at),age=nn(best.age),fresh=best.fresh}
end

local function connected(m,h)  -- a13-152 (Codex r2 12): the address, the port and the protocol (see py _connected)
  m=d(m)
  if not str(m.host) or ip_(m.host)~=h.host then return false end
  local w=m.now
  if not (type(w)=='table' and #w==3 and num(w[2]) and str(w[3])) then return true end
  local p1,q1=PF.probe_ep({host=h.host,port=w[2],proto=w[3]})
  local p2,q2=PF.probe_ep(h)
  return p1==p2 and q1==q2
end
local function count_of(servers,tid)  -- a13-152: the ONE count of a tunnel's servers (see py _count)
  local out={n=0,alive=0,unchecked=0,dead=0,off=0}
  if not str(tid) then return out end
  for _,r in ipairs(servers) do
    local has=r.tunnel==tid
    for _,x in ipairs(l(r.tunnels)) do if x==tid then has=true end end
    if has then
      if r.state=='off' then out.off=out.off+1
      else
        out.n=out.n+1
        if r.state=='alive' or r.state=='unchecked' or r.state=='dead' then out[r.state]=out[r.state]+1 end
      end
    end
  end
  return out
end

function M.main_wg_off(inp,pair)  -- a13-144 E: every server row of the pair's members switched off (see py main_wg_off)
  local st=d(inp.st)
  local ch=nil
  for _,c in ipairs(l(inp.chans)) do if type(c)=='table' and c.id==pair.channel then ch=c break end end
  if ch==nil then return false end
  local mem={}
  for _,m in ipairs(l(ch.members)) do mem[m]=true end
  local n=0
  for _,s in ipairs(l(st.servers)) do
    if type(s)=='table' and s.tunnel~=nil and mem[s.tunnel] then
      n=n+1
      if not (s.usable==false or s.enabled==false) then return false end
    end
  end
  return n>0
end

local function servers_of(inp,pair)
  local st=d(inp.st)
  local need=need_of(st)
  local clock=num(st.clock) and st.clock or inp.now
  local tun=tunnels(st)
  local roles=roles_of(inp,pair)
  local warm,blocked=d(st.warm),d(st.blocked)
  local rows={}
  for _,s in ipairs(l(st.servers)) do
    if type(s)=='table' and str(s.id) then
      local sid=s.id
      local act={}
      for _,k in ipairs(sorted_keys(tun)) do if tun[k].server==sid then act[#act+1]=k end end
      if #act>1 then
        local rk={carrier=0,reserve=1,lane=2}  -- a13-152 (see py ROLE_RANK)
        table.sort(act,function(a,b) local x,y=rk[roles[a]] or 3,rk[roles[b]] or 3;if x~=y then return x<y end;return a<b end)
      end
      local tid=act[1] or s.tunnel
      local state,why
      local off=s.usable==false or s.enabled==false
      if off and act[1] then state=verdict_of(st,act[1],need,d(inp._ready).items) why='disabled'  -- a13-144 E (see py)
      elseif off then state,why='off','disabled'
      elseif act[1] then state,why=verdict_of(st,act[1],need,d(inp._ready).items)  -- a13-152: it STANDS on a tunnel - that verdict (see py)
      elseif num(blocked[sid]) and (not num(clock) or blocked[sid]>clock) then state,why='paused','held'
      else
        local w=warm[sid]
        local has=type(w)=='table' and next(w)~=nil
        w=d(w)
        if w.fresh==false or not has then state,why='unchecked',has and 'warm-old' or 'no-check'
        elseif w.state=='alive' then state,why='alive','warm'
        elseif w.state=='dead' then state,why='dead','warm'
        else state,why='unchecked','no-check' end
      end
      local since=nil
      if act[1] and state=='alive' then since=wall_of(inp,ok_since(st,act[1])) end
      rows[#rows+1]={id=sid,name=s_(s.name) or s_(s.host) or sid,host=nn(s_(s.host)),proto='wg',
        provider=nn(str(tid) and prov_title(inp,tid) or nil),country=nn(s_(s.country)),tunnel=nn(str(tid) and tid or nil),
        tunnels=(type(s.tunnels)=='table' and #s.tunnels>0) and s.tunnels or NULL,
        role=(act[1] and roles[act[1]]) or 'spare',stands=act[1]~=nil,state=state,why=nn(why),since=nn(since),
        facts={icmp=nn(icmp(inp,s.host)),tunnel=nn(act[1] and tunnel_fact(st,act[1]) or nil),probe=NULL,sites=sites_fact(inp,sid,nil)}}
    end
  end
  local mem=members(st)
  local held=d(d(st.ovpn).held)
  for _,h in ipairs(l(inp.ovh)) do
    if type(h)=='table' and str(h.id) then
      local tid,cur=h.entry,false  -- a13-152 (Codex r1 4): the profile that is connected to this address now (see py)
      local best=nil
      local ents=l(h.entries)
      if ents[1]==nil then ents={h.entry} end
      for i,x in ipairs(ents) do
        local y=d(str(x) and mem[x] or nil)
        if connected(y,h) then
          local k=(y.verdict=='alive' and 0 or 1000)+(({carrier=0,reserve=1,lane=2})[roles[x]] or 3)*100+i
          if best==nil or k<best then best=k;tid=x;cur=true end
        end
      end
      local m=d(str(tid) and mem[tid] or nil)
      local hd,mh=held[h.host],d(m.held)[h.host]
      local pr=probe(inp,h)
      local state,why
      if h.enabled==false then state,why='off','disabled'
      elseif cur and (m.verdict=='alive' or m.verdict=='dead' or m.connecting==true) then state,why=verdict_of(st,tid,need)
      elseif (type(hd)=='table' and num(hd[1]) and (not num(clock) or hd[1]>clock)) or (num(mh) and (not num(clock) or mh>clock)) then
        state,why='paused','held'
      else state,why=probe_state(inp,pr) end
      local since=nil
      if cur and state=='alive' then since=wall_of(inp,ok_since(st,tid)) end
      rows[#rows+1]={id=h.id,name=s_(h.name) or s_(h.host) or h.id,host=nn(s_(h.host)),proto='ovpn',
        provider=nn(str(tid) and prov_title(inp,tid) or nil),country=nn(s_(h.country)),tunnel=nn(str(tid) and tid or nil),
        role=(cur and roles[tid]) or 'spare',stands=cur,tunnels=#ents>1 and ents or NULL,state=state,why=nn(why),since=nn(since),
        facts={icmp=nn(icmp(inp,h.host)),tunnel=nn(cur and tunnel_fact(st,tid) or nil),probe=nn(pr),
          sites=(cur and str(tid)) and sites_fact(inp,nil,tid) or NULL}}
    end
  end
  for i,r in ipairs(rows) do r._i=i end
  local function ms(r) local x=r.facts.icmp;if type(x)=='table' and num(x.ms) then return x.ms end;return 1e9 end
  table.sort(rows,function(a,b)
    local ta,tb=TIER[a.state] or 9,TIER[b.state] or 9
    if ta~=tb then return ta<tb end
    local ca,cb=(a.role=='carrier') and 0 or 1,(b.role=='carrier') and 0 or 1
    if ca~=cb then return ca<cb end
    if ms(a)~=ms(b) then return ms(a)<ms(b) end
    return a._i<b._i
  end)
  for _,r in ipairs(rows) do r._i=nil end
  return rows
end

local function ovpn_hosts(servers)
  local total,answer,silent,unchecked=0,0,0,0
  local names={}
  local at=nil
  local best={}  -- a13-149: every host once (see py)
  local function key(r) if type(r.host)=='string' and r.host~='' then return r.host end return r.name end
  for _,r in ipairs(servers) do
    if r.proto=='ovpn' and r.state~='off' then
      local k=key(r)
      local o=best[k]
      if o==nil or (o.state~='alive' and (r.state=='alive' or (o.state=='dead' and r.state~='dead'))) then best[k]=r end
      local pr=r.facts.probe
      if type(pr)=='table' and num(pr.at) and (at==nil or pr.at>at) then at=pr.at end
    end
  end
  for _,r in ipairs(servers) do
    if r.proto=='ovpn' and r.state~='off' and best[key(r)]==r then
      total=total+1
      if r.state=='alive' then answer=answer+1
      elseif r.state=='dead' then
        silent=silent+1
        if #names<M.SILENT_NAMES then names[#names+1]=r.name end
      else unchecked=unchecked+1 end
    end
  end
  return {total=total,answer=answer,silent=silent,unchecked=unchecked,silent_names=names,
    none_answered=(total>0 and answer==0 and silent>0),checked_at=nn(at)}
end

-- ---- the pair, the lanes ----
local function pair_ids(inp)
  local pc=nil
  for _,c in ipairs(l(inp.chans)) do if type(c)=='table' and c.role=='pair' then pc=c;break end end
  if pc==nil then return {channel=nil,carrier_tid=nil,reserve_tid=nil} end
  local st=d(inp.st)
  local car=(str(pc.active) and pc.active~='') and pc.active or nil
  local others={}
  for _,m in ipairs(l(pc.members)) do if str(m) and m~=car then others[#others+1]=m end end
  local cp=car and proto_of(st,car) or nil
  local res=nil
  for _,m in ipairs(others) do
    if string.sub(m,1,1)~=string.sub(car or ' ',1,1) and (cp==nil or proto_of(st,m)~=cp) then res=m;break end
  end
  if res==nil and others[1] then res=others[1] end
  if d(st.providers).state=='carrying' and car~=nil then  -- a13-152: any tunnel of the main provider that answers = available (see py)
    local pv=d(inp.prov)
    local main={}
    for _,m in ipairs(others) do if pv[m]~=pv[car] then main[#main+1]=m end end
    if #main==0 then main=others end
    local hit=nil
    for _,want in ipairs({{alive=true},{checking=true,wait_sites=true,unchecked=true}}) do
      for _,m in ipairs(main) do
        if hit==nil and want[(M.verdict_of(st,m,nil,d(inp._ready).items))] then hit=m end
      end
    end
    if hit~=nil then res=hit end
  end
  return {channel=pc.id,carrier_tid=car,reserve_tid=res}
end

local function route(inp,tid,servers,lanes_in)
  local st=d(inp.st)
  if not str(tid) then
    return {tunnel=NULL,proto=NULL,state='empty',why='no-member',server=NULL,name=NULL,host=NULL,port=NULL,country=NULL,provider=NULL,
      since=NULL,facts={tunnel=NULL,icmp=NULL},servers=count_of(servers,nil),lane=NULL}
  end
  local proto=proto_of(st,tid)
  local state,why=verdict_of(st,tid,nil,d(inp._ready).items)
  local t=tunnels(st)[tid]
  local m=members(st)[tid]
  local sid,host,port=nil,nil,nil
  if t~=nil then
    sid=str(t.server) and t.server or nil
    for _,c in ipairs(l(st.channels)) do
      if type(c)=='table' and c.tunnel==tid and c.server==sid and sid~=nil then port=num(c.port) and c.port or nil end
    end
  elseif m~=nil then
    host=ip_(m.host)
    if type(m.now)=='table' and #m.now>1 and num(m.now[2]) then port=m.now[2] end
  end
  local row=nil
  for _,r in ipairs(servers) do
    if r.tunnel==tid and ((sid~=nil and r.id==sid) or (host~=nil and r.host==host)) then
      if row==nil or (r.stands==true and row.stands~=true) then row=r end  -- the endpoint it is connected to (see py)
    end
  end
  local cnt=count_of(servers,tid)
  local lane=nil
  for i,ln in ipairs(lanes_in) do if type(ln)=='table' and ln.tunnel==tid then lane=i;break end end
  local rw=row or {}
  local since=nil
  if state=='alive' then since=wall_of(inp,ok_since(st,tid)) end
  return {tunnel=tid,proto=nn(proto),state=state,why=nn(why),server=nn(sid~=nil and sid or rw.id),name=nn(rw.name),
    host=nn(host~=nil and host or (not isnull(rw.host) and rw.host or nil)),port=nn(port),country=nn(not isnull(rw.country) and rw.country or nil),
    provider=nn(prov_title(inp,tid)),since=nn(since),
    facts={tunnel=nn(tunnel_fact(st,tid)),icmp=nn(rw.facts and not isnull(rw.facts.icmp) and rw.facts.icmp or nil)},
    servers=cnt,lane=nn(lane)}
end

local function lanes_of(inp,servers)
  local st=d(inp.st)
  local on=st.mode=='on'
  local hold=d(d(st.ctl).hold)
  local tun,mem=tunnels(st),members(st)
  local out={}
  local n=0
  for _,ln in ipairs(l(st.lanes)) do
    if type(ln)=='table' and str(ln.channel) then
      n=n+1
      local tid=str(ln.tunnel) and ln.tunnel or nil
      local fo=d(ln.follow)
      local via=str(fo.via) and fo.via or tid
      local dom=num(ln.domains) and math.floor(ln.domains) or 0
      local nets=num(ln.nets) and math.floor(ln.nets) or 0
      local state,why
      if ln.enabled==false then state,why='off','owner'
      elseif not on then state,why='unchecked','mode'
      elseif dom==0 and nets==0 then state,why='empty','no-targets'
      elseif via==nil then state,why='unchecked','no-tunnel'
      else
        state,why=verdict_of(st,via,nil,d(inp._ready).items)
        local p=tid and d(st.pending)[tid] or nil
        if (state=='alive' or state=='unchecked') and tid~=nil and type(p)=='table' and p[1]~=nil then state,why='checking','attempt' end
      end
      local server=nil
      if via~=nil and tun[via]~=nil then server=tun[via].server
      elseif via~=nil and mem[via]~=nil then server=ip_(mem[via].host) end
      if isnull(server) then server=nil end
      local name=nil
      for _,r in ipairs(servers) do
        if r.tunnel==via and server~=nil and (r.id==server or (r.host==server and r.stands==true)) then name=r.name;server=r.id;break end  -- R3: the id (see py)
      end
      local h=d(hold[ln.channel])
      local home=l(ln.home)
      local hd=NULL
      if num(h.since) then hd={country=nn(s_(h.cc)),since=nn(wall_of(inp,h.since)),out=num(h.out)} end
      local since=nil
      if state=='alive' and via then since=wall_of(inp,ok_since(st,via)) end
      out[#out+1]={id=ln.channel,n=n,set=nn(s_(ln.set)),name=nn(s_(ln.name)),enabled=ln.enabled~=false,state=state,why=nn(why),
        auth_wait_s=auth_wait(st,via,state),
        via={tunnel=nn(via),server=nn(server),name=nn(name),proto=nn(via and proto_of(st,via) or nil),follow=str(fo.via)},
        country=nn(s_(ln.country) or (str(home[1]) and home[1] or nil)),targets={domains=dom,nets=nets},hold=hd,since=nn(since),
        servers=count_of(servers,tid),  -- a13-152 (see py)
        facts={tunnel=nn(via and tunnel_fact(st,via) or nil)}}
    end
  end
  table.sort(out,function(a,b)
    local ta,tb=TIER[a.state] or 9,TIER[b.state] or 9
    if ta~=tb then return ta<tb end
    return a.n<b.n
  end)
  return out
end

-- ---- the top line ----
local function budget(st)
  local br=d(st.bridge)
  local t0=num(br.since) and br.since or nil
  local ev=l(st.events)
  for i=#ev,1,-1 do
    local e=ev[i]
    if type(e)=='table' and #e>1 and e[2]=='VPN-OWN-255' then return t0==nil or not num(e[1]) or e[1]>=t0-1 end
  end
  return false
end

local function bypass(inp,st)  -- a13-159 (see py)
  if not num(inp.wall) then return false end
  for _,e in ipairs(l(st.events)) do
    if type(e)=='table' and e[2]=='VPN-OWN-049' and num(e[1]) and inp.wall-e[1]>=0 and inp.wall-e[1]<=120 then return true end
  end
  return false
end

local function headline(inp,pair,carrier,reserve)
  local st=d(inp.st)
  local mode=st.mode
  local hold=d(d(st.ctl).hold)
  local ph=pair.channel and d(hold[pair.channel]) or {}
  local br=type(st.bridge)=='table'
  local code=nil
  local key
  if mode=='restoring' and type(st.hold)=='table' then key='gl-hold'
  elseif mode=='restoring' then key='restoring'
  elseif mode=='enabling' then key='enabling'
  elseif mode~='on' and mode~='off' then
    key='mode-unknown'
    code=(st.code=='VPN-OWN-147' or st.code=='VPN-OWN-227') and st.code or 'VPN-OWN-147'
  elseif mode=='off' then
    key='gl'
    for _,e in ipairs(l(st.events)) do if type(e)=='table' and #e>1 and RET[e[2]] then code=e[2] end end
  elseif d(st.enable).code=='VPN-OWN-374' then key='enable-ovpn'
  elseif st.wan=='down' then key='wan'
  elseif num(ph.since) and not num(ph.out) then key='hold-wait'
  elseif br then
    key=(carrier.state=='alive') and 'bridge' or 'bridge-wait'
    if st.bridge.online==true then code='VPN-OWN-712' end  -- a13-137 F11 (see py)
    if budget(st) then code='VPN-OWN-255' end  -- a13-153: only the way back waits (see py)
  elseif pair.carrier_tid==nil then key='none'
  elseif carrier.state=='dead' and (reserve.state=='dead' or reserve.state=='empty' or reserve.state=='off') then key='all-dead'
  elseif carrier.state=='wait_sites' then key='sites'
  elseif carrier.state=='checking' then key='connecting'
  elseif carrier.state=='dead' then
    key='carrier-down'
  elseif carrier.state=='alive' then key='ok'
  else key='unchecked' end
  local h=HEAD[key]
  local lv,ru,en=h[1],h[3],h[4]
  local guard_ok=d(st.guard).ok==true and not bypass(inp,st)
  if st.mode=='on' and not guard_ok then
    lv=((type(st.guard)=='table' and not isnull(st.guard)) or lv=='bad') and 'bad' or 'warn'
    if key=='ok' or key=='bridge' then ru,en='Защита VPN не подтверждена','VPN protection unconfirmed' end
  end
  code=code or h[2]
  if key=='hold-wait' and s_(ph.cc) then ru,en=ru..' '..string.upper(ph.cc),en..' '..string.upper(ph.cc) end
  local icons={}
  local sets=d(st.settings)
  if br then icons[#icons+1]='bridge'
  elseif sets.bridge=='off' or sets.bridge==0 or sets.bridge=='0' then icons[#icons+1]='nobridge' end
  if d(st.providers).state=='carrying' then icons[#icons+1]='reserve' end
  local cp=not isnull(carrier.proto) and carrier.proto or nil
  if cp and (key=='ok' or key=='bridge' or key=='bridge-wait' or key=='connecting' or key=='sites' or key=='carrier-down') then icons[#icons+1]=cp end
  local p=d(st.pending)[carrier.tunnel]
  if key=='connecting' or key=='sites' or key=='carrier-down' or key=='enabling' or key=='restoring' or key=='enable-ovpn' or
      (carrier.state=='alive' and ((type(p)=='table' and p[1]~=nil) or reserve.state=='checking')) then icons[#icons+1]='switch' end
  if guard_ok and (key=='all-dead' or key=='hold-wait' or key=='gl-hold' or key=='mode-unknown') then icons[#icons+1]='lock' end
  return {level=lv,key=key,code=nn(code),numeric=nn(numeric(code)),text=ru,text_en=en,icons=icons}
end

local function internet(inp,head,carrier)
  local st=d(inp.st)
  local w=st.wan
  local lan=NET[head.key] or 'unknown'
  if head.key=='gl' then lan='unknown' end
  local wan='unknown'
  if w=='down' then wan='down' elseif w=='up' or w=='ok' then wan='up' end
  local via=NULL
  if lan=='up' then via={tunnel=carrier.tunnel,server=carrier.server,name=carrier.name,host=carrier.host,proto=carrier.proto} end
  return {lan=lan,wan=wan,via=via,down_since=nn(d(d(inp._s24).gaps).now_down_since)}
end

local function protection(st)
  local mode=st.mode
  local g=type(st.guard)=='table' and st.guard or nil
  local nets={}
  for _,n in ipairs(l(st.nets)) do
    if type(n)=='table' then
      nets[#nets+1]={name=nn(n.name),dev=nn(n.dev),mode=nn(n.mode),lan=(n.fixed==true or n.dev=='br-lan') and true or false}
    end
  end
  local state,why
  if mode=='on' and g~=nil and g.ok==true then state,why='ok',nil
  elseif mode=='on' and g~=nil then state,why='broken',(not g.nft) and 'nft' or 'ipt'
  elseif mode=='enabling' or mode=='restoring' then state,why='unknown',type(st.hold)=='table' and 'hold' or 'switching'
  else state,why='unknown',mode=='on' and 'no-firewall-data' or 'mode' end
  local b=d(st.settings).bridge
  local dir={}
  for _,x in ipairs(l(d(st.settings).direct_ifaces)) do if str(x) then dir[#dir+1]=x end end
  return {state=state,why=nn(why),nft=nn(g and g.nft),routes=NULL,lan_block=type(st.hold)=='table',guests=nets,
    ipv6=(state=='ok') and 'blocked' or 'unknown',bridge=not (b=='off' or b==0 or b=='0'),direct=dir}
end

-- ---- statistics ----
local function stats24(inp)
  local st=d(inp.st)
  local tl=d(st.timeline)
  local B=(num(tl.bucket) and tl.bucket>0) and math.floor(tl.bucket) or 300
  local out={window=NULL,observed_s=0,vpn_s=0,down_s=0,vpn_pct=NULL,gaps={n=0,longest_s=0,now_down_since=NULL},transitions=NULL,hours={},traffic=NULL}
  if num(tl.now) and tl.now>0 then
    local to=(math.floor(tl.now)+1)*B
    local start=to-86400
    local h0=math.floor((to-1)/3600)*3600-23*3600
    local hours={}
    for i=0,23 do hours[i+1]={from=h0+i*3600,to=h0+(i+1)*3600,observed_s=0,down_s=0,by_path={}} end
    local longest=0
    for _,r in ipairs(l(tl.b)) do
      if type(r)=='table' and #r>=5 and num(r[1]) and r[1]<=tl.now then
        local t0=math.floor(r[1])*B
        if t0>=start then
          if t0<h0 then
            h0=h0-3600
            table.insert(hours,1,{from=h0,to=h0+3600,observed_s=0,down_s=0,by_path={}})
          end
          local hr=hours[math.floor((t0-h0)/3600)+1]
          local dd=(num(r[2]) and r[2]>0) and math.floor(r[2]) or 0
          hr.down_s=hr.down_s+dd
          hr.observed_s=hr.observed_s+dd
          out.down_s=out.down_s+dd
          out.gaps.n=out.gaps.n+((num(r[3]) and r[3]>0) and math.floor(r[3]) or 0)
          if num(r[4]) and r[4]>longest then longest=math.floor(r[4]) end
          local paths=d(r[5])
          for _,k in ipairs(sorted_keys(paths)) do
            local v=paths[k]
            if num(v) and v>0 then
              hr.by_path[k]=(hr.by_path[k] or 0)+math.floor(v)
              hr.observed_s=hr.observed_s+math.floor(v)
              out.vpn_s=out.vpn_s+math.floor(v)
            end
          end
        end
      end
    end
    out.gaps.longest_s=math.min(longest,86400)
    out.observed_s=out.vpn_s+out.down_s
    out.window={from=start,to=to}
    out.hours=hours
    if out.observed_s>0 then out.vpn_pct=math.floor(out.vpn_s*1000/out.observed_s+0.5)/10 end
    local dn=tl.dn
    if num(dn) and dn>0 and num(inp.wall) and inp.synced==true then out.gaps.now_down_since=r_(inp.wall-dn) end
  end
  out.switch_kinds={}
  for _,r in ipairs(l(d(st.transitions).kinds)) do
    if type(r)=='table' and type(r.kind)=='string' and num(r.n) and r.n>0 then
      local row={kind=r.kind,n=math.floor(r.n)}
      for _,k in ipairs({'avg_ds','max_ds','last_ds','last_wall'}) do if num(r[k]) then row[k]=r[k] end end
      out.switch_kinds[#out.switch_kinds+1]=row
    end
  end
  local nl=d(st.netloss)  -- a13-149: the ONE count of the losses (see py)
  if num(nl.day) and num(nl.longest_ds) then
    local top,longest=out.gaps.longest_s,math.floor(nl.longest_ds/10+0.5)
    if not isnull(out.window) and longest>math.max(top,out.down_s)+M.GAP_SLACK then longest=top end  -- a13-152: one account of the breaks (see py)
    out.gaps.n=math.floor(nl.day);out.gaps.longest_s=longest
    out.gaps.short=num(nl.short) and math.floor(nl.short) or 0;out.gaps.min_s=num(nl.min_s) and math.floor(nl.min_s) or 10
    out.gaps.lanes=num(nl.lanes) and math.floor(nl.lanes) or 0
  end
  out.switch_since=num(d(st.transitions).since) and math.floor(st.transitions.since) or NULL
  out.unobserved_s=NULL
  if not isnull(out.window) then
    if out.gaps.longest_s>out.down_s then  -- a13-152 (see py)
      local more,at=out.gaps.longest_s-out.down_s,nil  -- a13-153: the bars show the same seconds (see py)
      for i,h in ipairs(out.hours) do if at==nil or h.down_s>=out.hours[at].down_s then at=i end end
      if at~=nil then out.hours[at].down_s=out.hours[at].down_s+more;out.hours[at].observed_s=out.hours[at].observed_s+more end
      out.down_s=out.gaps.longest_s
      out.observed_s=out.vpn_s+out.down_s
      out.vpn_pct=math.floor(out.vpn_s*1000/out.observed_s+0.5)/10
    end
    out.unobserved_s=math.max(0,86400-out.observed_s)
  end
  local day=d(d(st.transitions).day)
  if num(day.n) then
    local n=math.floor(day.n)
    local avg=NULL
    if n>0 and num(day.sum_ds) then avg=math.floor(day.sum_ds/n+0.5)/10 end
    out.transitions={n=n,avg_s=avg,max_s=num(day.max_ds) and math.floor(day.max_ds+0.5)/10 or NULL,gap_s=num(day.gap_ds) and math.floor(day.gap_ds+0.5)/10 or 0,complete=day.partial~=true,
      lanes=num(day.lanes) and math.floor(day.lanes) or 0,kinds={}}
    for _,r in ipairs(l(day.kinds)) do
      if type(r)=='table' and type(r.kind)=='string' and num(r.n) and r.n>0 then
        out.transitions.kinds[#out.transitions.kinds+1]={kind=r.kind,n=math.floor(r.n),avg_s=math.floor((r.avg_ds or 0)+0.5)/10,max_s=math.floor((r.max_ds or 0)+0.5)/10}
      end
    end
  end
  local tr=d(st.traffic)
  local bins=l(tr.bins)
  if num(tr.now) and #bins>0 then
    local nb=#bins
    local per=math.floor(1440/nb)
    local first=math.floor(tr.now)-nb*per+1
    local bo={}
    for i,b in ipairs(bins) do
      local ok=type(b)=='table' and #b>1
      bo[i]={from=(first+(i-1)*per)*60,to=(first+i*per)*60,dl=(ok and num(b[1])) and b[1] or 0,ul=(ok and num(b[2])) and b[2] or 0}
    end
    out.traffic={dl=num(tr.dl) and math.floor(tr.dl) or 0,ul=num(tr.ul) and math.floor(tr.ul) or 0,
      avg={num(tr.avg_dl) and tr.avg_dl or 0,num(tr.avg_ul) and tr.avg_ul or 0},
      max={num(tr.max_dl) and tr.max_dl or 0,num(tr.max_ul) and tr.max_ul or 0},
      observed_min=num(tr.minutes) and math.floor(tr.minutes) or 0,bins=bo}
  end
  return out
end

-- ---- journal, news ----
local function journal(inp)
  local rows=l(inp.jtail)
  local cls=d(inp.cls)
  local blip={}
  for _,r in ipairs(rows) do
    if type(r)=='table' and #r>2 and r[2]=='VPN-OWN-676' then
      local id=string.match(' '..(str(r[3]) and r[3] or ''),' id=(%d+)')
      if id then blip[id]=true end
    end
  end
  local tail={}
  for _,r in ipairs(rows) do
    if type(r)=='table' and #r>=5 then
      local f=str(r[3]) and r[3] or ''
      local id=(r[2]=='VPN-OWN-669') and string.match(' '..f,' id=(%d+)') or nil
      tail[#tail+1]={id=r[5],t=r[1],code=r[2],numeric=nn(numeric(r[2])),fields=f,n=r[4],level=cls[r[2]] or 'info',short=(id~=nil and blip[id]==true)}
    end
  end
  return {rev=nn(tail[1] and tail[1].id or nil),tail=tail}
end

local function news(nv)
  local n=d(nv)
  if next(n)==nil then return NULL end
  return {rev=num(n.n) and n.n or 0,on=n.on==true,channel=nn(n.channel),checked_at=nn(n.t),via=nn(n.via),tried_at=nn(n['try']),why=nn(n.why),
    where=nn(n.where),items=l(n.items),update=nn(n.update),installed=nn(n.installed),due=n.due==true,running=n.running==true,
    wait=num(n.wait) and n.wait or 0,src=nn(n.src)}
end

local function mode_of(st)
  local m=st.mode
  local now=({on='own',off='gl',enabling='gl',restoring='own'})[m] or 'unknown'
  local sw=NULL
  if m=='enabling' then sw={to='own',step=nn(d(st.enable).code),since=NULL}
  elseif m=='restoring' then
    local hs=d(st.hold).since
    sw={to='gl',step=type(st.hold)=='table' and 'hold' or 'return',since=nn(num(hs) and hs or nil)}
  end
  return {now=now,raw=nn(str(m) and m or nil),switching=sw,full_control=nn(st.full_control)}
end

function M.build(inp)
  inp=d(inp)
  local st=d(inp.st)
  inp._ready=ready_of(inp)  -- before the pair: its verdicts read the readiness map
  local pair=pair_ids(inp)
  local servers=servers_of(inp,pair)
  local lanes_in={}
  for _,x in ipairs(l(st.lanes)) do if type(x)=='table' then lanes_in[#lanes_in+1]=x end end
  local carrier=route(inp,pair.carrier_tid,servers,lanes_in)
  local reserve=route(inp,pair.reserve_tid,servers,lanes_in)
  carrier.auth_wait_s=auth_wait(st,carrier.tunnel,carrier.state)
  reserve.auth_wait_s=auth_wait(st,reserve.tunnel,reserve.state)
  reserve.ready_for_s=NULL
  for _,item in ipairs(l(d(inp._ready).items)) do
    if reserve.state=='alive' and item.key==reserve.tunnel and item.fresh and
        (reserve.proto=='ovpn' or (str(reserve.server) and reserve.server~='' and item.server==reserve.server)) then
      reserve.ready_for_s=item.remaining_s
      break
    end
  end
  local s24=stats24(inp)
  inp._s24=s24
  local head=headline(inp,pair,carrier,reserve)
  local meta=d(inp.meta)
  local br=d(st.bridge)
  local hasbr=type(st.bridge)=='table'
  local tick=num(meta.tick_s) and meta.tick_s or M.TICK_S
  local b=d(st.settings).bridge
  local out={
    meta={v=M.V,seq=nn(meta.seq),boot=nn(meta.boot),made_at=nn(num(inp.wall) and r_(inp.wall) or nil),
      up=nn(num(inp.now) and math.floor(inp.now*10+0.5)/10 or nil),
      daemon={alive=meta.source~='rpc',pid_ok=meta.source~='rpc',pid=nn(meta.pid)},
      clock_synced=inp.synced==true,fresh=true,stale_reason=NULL,tick_s=tick,stale_after_s=M.stale_after_s(tick),source=meta.source or 'daemon'},
    headline=head,
    mode=mode_of(st),
    internet=internet(inp,head,carrier),
    protection=protection(st),
    pair={channel=nn(pair.channel),carrier=carrier,reserve=reserve,
      bridge={on=not (b=='off' or b==0 or b=='0'),active=hasbr,via=hasbr and carrier.tunnel or NULL,from=nn(str(br.from) and br.from or nil),
        since=nn(hasbr and wall_of(inp,br.since) or nil),budget_spent=hasbr and budget(st)}},
    lanes=lanes_of(inp,servers),
    servers=servers,
    ovpn_hosts=ovpn_hosts(servers),
    ready=ready_json(inp._ready),  -- a13-137 stage 5 (see py)
    stats24=s24,
    journal=journal(inp),
    news=news(inp.news),
    detail=st,
  }
  local off=M.main_wg_off(inp,pair)  -- a13-144 E (see py)
  if head.key=='all-dead' and off then head.text,head.text_en=head.text..OFF_RU,head.text_en..OFF_EN end
  local names={wg='WireGuard',ovpn='OpenVPN'}
  if head.key=='bridge' and head.level=='ok' and names[carrier.proto] then  -- a13-159 (see py)
    local ru,en='Мост: трафик идёт через '..names[carrier.proto],'Bridge: traffic goes through '..names[carrier.proto]
    if reserve.state=='dead' and names[reserve.proto] and reserve.proto~=carrier.proto then
      ru,en=ru..', '..names[reserve.proto]..' не отвечает',en..', '..names[reserve.proto]..' does not answer'
    end
    head.text,head.text_en=ru,en
  end
  if head.key=='connecting' and head.level=='warn' and carrier.state=='checking' and tostring(carrier.why):sub(1,6)=='fails '
      and d(inp.st).mode=='on' and d(d(inp.st).guard).ok==true and not bypass(inp,d(inp.st)) and num(ok_since(d(inp.st),carrier.tunnel)) then
    head.level,head.text,head.text_en='ok','VPN работает · идёт перепроверка','VPN works · checking again'
  end
  if head.key=='ok' and head.level=='ok' then
    local lost=0
    for _,lane in ipairs(out.lanes) do if lane.state=='dead' then lost=lost+1 end end
    local prov=d(d(inp.st).providers).state=='carrying'
    if reserve.state=='dead' or lost>0 or prov or off then
      local ru,en='Основной VPN работает','Primary VPN is up'
      if prov then  -- a13-143 A (review): the reserve PROVIDER carries (see py)
        ru,en='VPN работает через резервного провайдера','VPN works via the backup provider'
        if reserve.state=='dead' then ru,en=ru..' · основной недоступен',en..' · primary unavailable' end
      elseif reserve.state=='dead' then
        ru,en=ru..' · резерв недоступен',en..' · backup unavailable'
        if num(reserve.auth_wait_s) and reserve.auth_wait_s>0 then  -- a13-157 (see py)
          local m=string.format('%d',math.ceil(reserve.auth_wait_s/60))
          ru,en=ru..', вход через '..m..' мин',en..', next login in '..m..' min'
        end
      end
      if lost>0 then ru,en=ru..' · недоступно линий: '..lost,en..' · lines down: '..lost end
      if off then ru,en=ru..OFF_RU,en..OFF_EN end
      head.level,head.text,head.text_en='ok',ru,en  -- a13-159: the internet works = green (see py)
    end
  end
  local t0=out.journal.tail[1]
  out.last_event=t0 and {code=t0.code,numeric=t0.numeric,t=t0.t,id=t0.id} or NULL
  local bad=M.audit(out)
  out.meta.check={ok=#bad==0,bad=bad}
  inp._s24=nil
  inp._ready=nil
  return out
end

function M.audit(s)  -- a13-152: the state checks itself (see py audit)
  local bad={}
  local rows={}
  for _,r in ipairs(l(s.servers)) do if type(r)=='table' and r.id~=nil then rows[r.id]=r end end
  local pr=d(s.pair)
  local car,res=d(pr.carrier),d(pr.reserve)
  local head=d(s.headline).key
  if (head=='ok' or head=='bridge') and car.state~='alive' then bad[#bad+1]='headline' end
  if d(s.internet).lan=='up' and car.state~='alive' then bad[#bad+1]='internet' end
  local places={{'carrier',car,car.tunnel,car.server},{'reserve',res,res.tunnel,res.server}}
  for _,ln in ipairs(l(s.lanes)) do places[#places+1]={'lane:'..tostring(ln.id),ln,d(ln.via).tunnel,d(ln.via).server} end
  for _,p in ipairs(places) do
    local name,x,tid,sid=p[1],p[2],p[3],p[4]
    local r=str(sid) and rows[sid] or nil
    local same=r~=nil and r.tunnel==tid
    if x.state=='alive' and same and r.state~='alive' then bad[#bad+1]='server:'..name end
    local c=d(x.servers)
    if c.n~=nil and (c.alive+c.dead+c.unchecked>c.n or (x.state=='alive' and same and r.why~='disabled' and c.alive<1 and d(x.via).follow~=true)) then bad[#bad+1]='count:'..name end
  end
  local d24=d(s.stats24)
  if type(d24.window)=='table' and (d(d24.gaps).longest_s or 0)>(d24.down_s or 0) then bad[#bad+1]='gaps' end
  return bad
end

local LAMP_OF={dead='dead',paused='pause',checking='checking',wait_sites='checking',off='off',unchecked='unknown'}
function M.overlay(view,state)  -- a13-152: «Серверы и линии» takes what WORKS from the core only (see py overlay)
  if type(view)~='table' or type(view.servers)~='table' then return view end
  local s=d(state)
  local m=d(s.meta)
  local fresh=m.fresh==true
  view.core={fresh=fresh,seq=nn(m.seq),made_at=nn(m.made_at),age_s=nn(m.age_s),why=nn(m.stale_reason),stale_after_s=nn(m.stale_after_s)}
  local rows={}
  for _,r in ipairs(l(s.servers)) do if type(r)=='table' and str(r.id) then rows[r.id]=r end end
  for _,r in ipairs(view.servers) do
    local c=rows[r.id]
    local stands=(l(r.carries)[1]~=nil and 'carrier') or (l(r.reserves)[1]~=nil and 'reserve') or nil
    if not fresh then r.state=(r.state=='off') and 'off' or 'unknown'
    elseif c==nil then if stands then r.state='checking' end
    elseif stands and c.stands~=true then r.state='checking'
    elseif c.state=='alive' then r.state=stands or 'alive'
    else r.state=LAMP_OF[c.state] or 'unknown' end
  end
  local lanes={}
  for _,x in ipairs(l(s.lanes)) do if type(x)=='table' and str(x.id) then lanes[x.id]=x end end
  for _,ln in ipairs(l(view.lines)) do
    local x,via
    if ln.role=='lane' then x=d(lanes[ln.line]);via=d(x.via) else x=d(d(s.pair).carrier);via=x end
    local why='stale'
    if fresh then why=nn(x.why) end
    ln.core={state=fresh and x.state or 'unchecked',why=why,tunnel=nn(via.tunnel),server=nn(via.server),follow=via.follow==true,
      servers=(type(x.servers)=='table') and x.servers or NULL}
  end
  return view
end

local function quiet(x)  -- a13-152: a row of a state that is not fresh (see py _quiet)
  if type(x)~='table' or x.state=='off' or x.state=='empty' then return x end
  local o={}
  for k,v in pairs(x) do o[k]=v end
  o.was=nn(x.state);o.state='unchecked';o.why='stale'
  return o
end

function M.serve(state,now_up,boot,alive,mode,pid)
  local s=type(state)=='table' and state or nil
  local meta=s and d(s.meta) or {}
  local reason,age=nil,nil
  if s==nil or not num(meta.up) then reason='no-state'
  elseif boot~=nil and meta.boot~=boot then reason='boot'
  else
    if num(now_up) then age=math.max(0,r_(now_up-meta.up)) end
    local lim=num(meta.stale_after_s) and meta.stale_after_s or M.stale_after_s()
    if meta.source~='rpc' and alive==false then reason='daemon'  -- a13-137 F6 (see py)
    elseif meta.source~='rpc' and num(pid) and num(d(meta.daemon).pid) and meta.daemon.pid~=pid then reason='restart'  -- a13-153 (see py)
    elseif age~=nil and age>lim then reason='age' end
  end
  if s==nil then
    s={meta={v=M.V,seq=NULL,boot=nn(boot),made_at=NULL,up=NULL,daemon={alive=alive==true,pid_ok=false,pid=NULL},clock_synced=false,
        tick_s=M.TICK_S,stale_after_s=M.stale_after_s(),source=NULL},
      headline=NULL,mode={now='unknown',raw=nn(mode),switching=NULL,full_control=NULL},
      internet={lan='unknown',wan='unknown',via=NULL,down_since=NULL},protection={state='unknown'},
      pair=NULL,lanes={},servers={},ovpn_hosts=NULL,ready=NULL,stats24=NULL,journal=NULL,news=NULL,detail=NULL}
    meta=s.meta
  end
  local out={}
  for k,v in pairs(s) do out[k]=v end
  local m2={}
  for k,v in pairs(meta) do m2[k]=v end
  m2.age_s=nn(age);m2.fresh=(reason==nil);m2.stale_reason=nn(reason)
  if type(m2.daemon)=='table' then
    local dm={}
    for k,v in pairs(m2.daemon) do dm[k]=v end
    if meta.source~='rpc' then dm.alive=(alive==true) else dm.alive=false end
    m2.daemon=dm
  end
  out.meta=m2
  if reason~=nil then
    local tx=STALE_TEXT[reason]
    local ru,en=tx[1],tx[2]
    if reason=='age' then ru,en=string.format(ru,age or 0),string.format(en,age or 0) end
    out.headline={level='nodata',key='stale',code=NULL,numeric=NULL,text='Нет свежих данных: '..ru,text_en='No fresh data: '..en,icons={},
      was=nn(type(s.headline)=='table' and s.headline.key or nil)}
    local inet={}
    for k,v in pairs(d(s.internet)) do inet[k]=v end
    inet.lan='unknown';inet.wan='unknown';inet.via=NULL;inet.down_since=NULL
    if type(s.stats24)=='table' then  -- a13-153: an old state never says «no internet now» (see py)
      local x,g={},{}
      for k,v in pairs(s.stats24) do x[k]=v end
      for k,v in pairs(d(x.gaps)) do g[k]=v end
      g.now_down_since=NULL;x.gaps=g;out.stats24=x
    end
    out.internet=inet
    local pr={}
    for k,v in pairs(d(s.protection)) do pr[k]=v end
    pr.state='unknown'
    out.protection=pr
    local function all(t) local o={};for i,x in ipairs(l(t)) do o[i]=quiet(x) end;return o end
    out.lanes=all(s.lanes)  -- a13-152: nothing old is green for any reader (see py)
    out.servers=all(s.servers)
    if type(s.pair)=='table' then
      local p={}
      for k,v in pairs(s.pair) do p[k]=v end
      p.carrier=quiet(p.carrier);p.reserve=quiet(p.reserve)
      out.pair=p
    end
  end
  return out
end

return M
