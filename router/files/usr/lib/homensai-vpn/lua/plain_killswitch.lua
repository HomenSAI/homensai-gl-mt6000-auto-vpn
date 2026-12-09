-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- plain_killswitch.lua: Lua 5.1 twin of plain_killswitch.py (R31 part B; shared cases router/tests/plain_killswitch_cases.json).
-- Pure: texts and verdicts only. Rules come from ONE model (ks_rules / sel_rules) used by render and verify.
-- Plain Linux/OpenWrt mode only (owner 09.11.2026): off by default, never on GL.iNet firmware; developed and verified only in
-- emulation, not tested on a real router. Integration of 12.11.2026 as in the Python twin: fw4 ruleset-post includes (KS,
-- domain restore), SEL loaded by the daemon after verify(ks); DNS written after the full verify and taken first on removal;
-- conntrack flush after the selector; journal markers mapped to steps, unknown marker blocks; interval sets merged;
-- main default route through a lan_ifs device is STALE.
local canon=require('canon')
local PL=require('plain_lanes')
local H=PL._h
local NULL=canon.null
local A,O,is_dict,is_list,get,isint,istr,find0,pystr,truthy,cat=H.A,H.O,H.is_dict,H.is_list,H.get,H.isint,H.istr,H.find0,H.pystr,H.truthy,H.cat
local sorted,slt=H.sorted,H.slt
local M={}
local T='homensai'
local DIR='/etc/homensai/plain'
local KS_FILE,SEL_FILE,DOM_FILE=DIR..'/ks.nft',DIR..'/sel.nft',DIR..'/dom.nft'
local DOM_MAX=4096
local Q=string.char(34)
local NL=string.char(10)
local MISSING,STALE='PLAIN-KS-MISSING','PLAIN-KS-STALE'
local ACT='re-apply KS then SEL from the persisted files'
local ACT_NOKS='re-apply KS from file, do not unload SEL'
local KS_CHAINS={'ks_fwd','in','out_drop','dns_nat'}
local SEL_CHAINS={'pre','out_mark'}
local CHAIN_SPEC={ks_fwd={'filter','forward',-5,'accept','priority filter - 5'},['in']={'filter','input',-5,'accept','priority filter - 5'},
  out_drop={'filter','output',-5,'accept','priority filter - 5'},dns_nat={'nat','prerouting',-105,'accept','priority dstnat - 5'},
  pre={'filter','prerouting',-150,'accept','priority mangle'},out_mark={'route','output',-150,'accept','priority mangle'}}
local PART={ks_fwd='fwd',['in']='in',out_drop='out_drop',dns_nat='dns_nat',pre='sel_chain',out_mark='out_mark'}
local DNS53='meta l4proto { tcp, udp } th dport 53'
local MARKSET='meta mark set meta mark & '..PL.KEEP_HEX..' | '
-- nft folds (mark & KEEP) | M into (mark & (KEEP|M)) | M (docker OpenWrt 23.05 bench): the render writes the folded mask
local function markset(p) return 'meta mark set meta mark & '..PL.hex8(2147549183+p.mark)..' | '..p.mark_hex end
local LMH=PL.LANE_MASK_HEX
M.T=T;M.DIR=DIR;M.KS_FILE=KS_FILE;M.SEL_FILE=SEL_FILE;M.DOM_FILE=DOM_FILE;M.DOM_MAX=DOM_MAX;M.MISSING=MISSING;M.STALE=STALE;M.ACT=ACT;M.ACT_NOKS=ACT_NOKS;M.KS_CHAINS=KS_CHAINS;M.SEL_CHAINS=SEL_CHAINS;M.CHAIN_SPEC=CHAIN_SPEC;M.PART=PART;M.DNS53=DNS53;M.MARKSET=MARKSET

local function R(text,n,part) return A({text,n,part}) end
local function client(k) return k=='all' or k=='devices' or k=='vlan' end

-- ---- the rule model ----
local function r_fwd(m)
  local out={}
  if truthy(m.strict) then
    out[#out+1]=R('iifname @lan_ifs meta l4proto { tcp, udp } th dport 853 counter drop',0,'dot')
    out[#out+1]=R('iifname @lan_ifs ip daddr @doh4 meta l4proto { tcp, udp } th dport 443 counter drop',0,'doh4')
    out[#out+1]=R('iifname @lan_ifs ip6 daddr @doh6 meta l4proto { tcp, udp } th dport 443 counter drop',0,'doh6')
  end
  for _,p in ipairs(m.lanes) do
    local n=istr(p.n)
    for _,e in ipairs(PL.sel_exprs(p)) do
      out[#out+1]=R(e..' oifname != @L'..n..'_devs oifname != @lan_ifs counter drop',p.n,'drop')
      out[#out+1]=R(e..' counter return',p.n,'return')
    end
  end
  for _,p in ipairs(m.lanes) do
    out[#out+1]=R('meta mark & '..LMH..' == '..p.mark_hex..' oifname != @L'..istr(p.n)..'_devs oifname != @lan_ifs counter drop',p.n,'backstop')
  end
  return out
end
local function r_in(m)
  local out={}
  for _,p in ipairs(m.lanes) do
    if client(p.kind) then for _,e in ipairs(PL.sel_exprs(p)) do out[#out+1]=R(e..' '..DNS53..' counter drop',p.n,'in') end end
  end
  return out
end
local function r_out_drop(m)
  local out={}
  for _,p in ipairs(m.lanes) do
    local n=istr(p.n)
    if #p.dns4>0 then out[#out+1]=R('ip daddr @L'..n..'_dns4 '..DNS53..' oifname != @L'..n..'_devs counter drop',p.n,'out_drop') end
    if #p.dns6>0 then out[#out+1]=R('ip6 daddr @L'..n..'_dns6 '..DNS53..' oifname != @L'..n..'_devs counter drop',p.n,'out_drop') end
  end
  return out
end
local function r_dns_nat(m)
  local out={}
  for _,p in ipairs(m.lanes) do
    if client(p.kind) then for _,e in ipairs(PL.sel_exprs(p)) do out[#out+1]=R(e..' '..DNS53..' redirect to :'..istr(p.port),p.n,'dns_nat') end end
  end
  if truthy(m.domain) then out[#out+1]=R('iifname @lan_ifs '..DNS53..' redirect to :53',0,'dns_main') end
  return out
end
local function r_pre(m)
  local out={R('iifname @lan_ifs meta mark set meta mark & '..PL.KEEP_HEX,0,'sel_clear')}
  for _,p in ipairs(m.lanes) do
    for _,e in ipairs(PL.sel_exprs(p)) do
      out[#out+1]=R('meta mark & '..LMH..' == 0x00000000 '..e..' '..markset(p)..' counter',p.n,'sel_rule')
    end
  end
  return out
end
local function r_out_mark(m)
  local out={}
  for _,p in ipairs(m.lanes) do
    local n=istr(p.n)
    if #p.dns4>0 then out[#out+1]=R('ip daddr @L'..n..'_dns4 '..DNS53..' '..markset(p)..' counter',p.n,'out_mark') end
    if #p.dns6>0 then out[#out+1]=R('ip6 daddr @L'..n..'_dns6 '..DNS53..' '..markset(p)..' counter',p.n,'out_mark') end
  end
  return out
end
local RULES={ks_fwd=r_fwd,['in']=r_in,out_drop=r_out_drop,dns_nat=r_dns_nat,pre=r_pre,out_mark=r_out_mark}
function M.ks_rules(m)
  local out={}
  for _,name in ipairs(KS_CHAINS) do out[#out+1]=A({name,A(RULES[name](m))}) end
  return A(out)
end
function M.sel_rules(m)
  local out={}
  for _,name in ipairs(SEL_CHAINS) do out[#out+1]=A({name,A(RULES[name](m))}) end
  return A(out)
end
function M.ks_sets(m)
  local out={O({name='lan_ifs',type='ifname',flags='',elems=m.lan_ifs,dyn=false})}
  if truthy(m.strict) then
    out[#out+1]=O({name='doh4',type='ipv4_addr',flags='interval',elems=m.doh4,dyn=false})
    out[#out+1]=O({name='doh6',type='ipv6_addr',flags='interval',elems=m.doh6,dyn=false})
  end
  for _,p in ipairs(m.lanes) do for _,s in ipairs(PL.lane_sets(p)) do out[#out+1]=s end end
  return A(out)
end

-- ---- text ----
local function set_add(s)
  local f='';if s.flags~='' then f=' flags '..s.flags..';' end
  return 'add set inet '..T..' '..s.name..' { type '..s.type..';'..f..' }'
end
local function set_fill(s)
  local out={'flush set inet '..T..' '..s.name}
  if #s.elems>0 then
    local q='';if s.type=='ifname' then q=Q end
    local o={}
    for i,e in ipairs(s.elems) do o[i]=q..e..q end
    out[#out+1]='add element inet '..T..' '..s.name..' { '..table.concat(o,', ')..' }'
  end
  return out
end
local function chain_lines(name,rules)
  local sp=CHAIN_SPEC[name]
  local out={'add chain inet '..T..' '..name..' { type '..sp[1]..' hook '..sp[2]..' '..sp[5]..'; policy '..sp[4]..'; }','flush chain inet '..T..' '..name}
  for _,r in ipairs(rules) do out[#out+1]='add rule inet '..T..' '..name..' '..r[1] end
  return out
end
function M.render_ks(m)
  local out={'# HomenS.AI plain lanes: kill switch (generated, do not edit)','add table inet '..T}
  local sets=M.ks_sets(m)
  for _,s in ipairs(sets) do out[#out+1]=set_add(s) end
  for _,s in ipairs(sets) do if not s.dyn then for _,l in ipairs(set_fill(s)) do out[#out+1]=l end end end
  for _,pr in ipairs(M.ks_rules(m)) do for _,l in ipairs(chain_lines(pr[1],pr[2])) do out[#out+1]=l end end
  return table.concat(out,NL)..NL
end
function M.render_sel(m)
  local out={'# HomenS.AI plain lanes: selector (generated, do not edit); needs the kill-switch table'}
  for _,pr in ipairs(M.sel_rules(m)) do for _,l in ipairs(chain_lines(pr[1],pr[2])) do out[#out+1]=l end end
  return table.concat(out,NL)..NL
end
function M.render_cleanup(removed)
  local out={}
  if is_list(removed) then for _,n in ipairs(sorted(removed)) do
    for _,suf in ipairs(PL.SET_ORDER) do
      local nm='L'..istr(n)..'_'..suf;local sp=PL.SET_SPECS[suf]
      local f='';if sp[2]~='' then f=' flags '..sp[2]..';' end
      out[#out+1]='add set inet '..T..' '..nm..' { type '..sp[1]..';'..f..' }'
      out[#out+1]='delete set inet '..T..' '..nm
    end
  end end
  if #out>0 then return table.concat(out,NL)..NL end
  return ''
end

function M.render_dom(m,snap)
  local sets={}
  if is_dict(snap) and is_dict(get(snap,'sets')) then sets=get(snap,'sets') end
  local out={'# HomenS.AI plain lanes: domain set restore (generated, do not edit)','add table inet '..T}
  for _,s in ipairs(M.ks_sets(m)) do
    if s.dyn then
      out[#out+1]=set_add(s)
      local a=sets[s.name]
      local el={}
      if is_dict(a) and is_list(get(a,'elems')) then el=get(a,'elems') end
      local fam=4;if s.type~='ipv4_addr' then fam=6 end
      local keep={}
      for _,e in ipairs(el) do if type(e)=='string' and PL.ip_family(e)==fam then keep[#keep+1]=PL.lower(e) end end
      local vals=H.sorted_set(keep)
      local cut={}
      for i=1,math.min(#vals,DOM_MAX) do cut[i]=vals[i] end
      if #cut>0 then out[#out+1]='add element inet '..T..' '..s.name..' { '..table.concat(cut,', ')..' }' end
    end
  end
  return table.concat(out,NL)..NL
end
function M.include_steps()
  local out={}
  for _,sp in ipairs({{'hs_ks',KS_FILE},{'hs_dom',DOM_FILE}}) do
    local name='firewall.'..sp[1]
    out[#out+1]=A({'uci','-q','delete',name});out[#out+1]=A({'uci','set',name..'=include'});out[#out+1]=A({'uci','set',name..'.type=nftables'})
    out[#out+1]=A({'uci','set',name..'.path='..sp[2]});out[#out+1]=A({'uci','set',name..'.position=ruleset-post'})
  end
  out[#out+1]=A({'uci','commit','firewall'})
  return A(out)
end
function M.include_remove_steps()
  return A({A({'uci','-q','delete','firewall.hs_ks'}),A({'uci','-q','delete','firewall.hs_dom'}),A({'uci','commit','firewall'})})
end
function M.check_argv(path) return A({'nft','-c','-f',path}) end
function M.flush_steps() return A({A({'conntrack','-F'}),A({'conntrack','-F','-f','ipv6'})}) end

-- ---- snapshot adapter (nft -j list table inet homensai) ----
local val
local function hexn(v) if isint(v) then return PL.hex8(v) end;return val(v) end
val=function(v)
  if type(v)=='string' then return v end
  if isint(v) then return istr(v) end
  if not is_dict(v) then return '?' end
  local st=v['set']
  if st~=nil and is_list(st) then
    local o={};for i=1,#st do o[i]=val(st[i]) end
    return '{ '..table.concat(o,', ')..' }'
  end
  if v['meta']~=nil then
    local k=get(v['meta'],'key')
    if k=='iifname' or k=='oifname' then return k end
    return 'meta '..pystr(k)
  end
  if v['payload']~=nil then return pystr(get(v['payload'],'protocol'))..' '..pystr(get(v['payload'],'field')) end
  for _,op in ipairs({'&','|'}) do
    local x=v[op]
    if x~=nil and is_list(x) and #x==2 then return val(x[1])..' '..op..' '..hexn(x[2]) end
  end
  return '?'
end
local function stmt(e)
  if not is_dict(e) then return '?' end
  if e['match']~=nil then
    local mt=e['match'];local left=val(get(mt,'left'));local r=get(mt,'right');local op=pystr(get(mt,'op'))
    if string.sub(left,1,9)=='meta mark' then
      if isint(r) then return left..' '..op..' '..PL.hex8(r) end
      return left..' '..op..' '..val(r)
    end
    local bang='';if op=='!=' then bang=' !=' end
    return left..bang..' '..val(r)
  end
  if e['counter']~=nil then return 'counter' end
  if e['drop']~=nil then return 'drop' end
  if e['return']~=nil then return 'return' end
  if e['redirect']~=nil then
    local pt=nil;if is_dict(e['redirect']) then pt=get(e['redirect'],'port') end
    if isint(pt) then return 'redirect to :'..istr(pt) end
    return 'redirect'
  end
  if e['mangle']~=nil then return val(get(e['mangle'],'key'))..' set '..val(get(e['mangle'],'value')) end
  return '?'
end
function M.rule_text(exprs)
  local out={}
  if is_list(exprs) then for i,e in ipairs(exprs) do out[i]=stmt(e) end end
  return table.concat(out,' ')
end
local elem
elem=function(e)
  if type(e)=='string' then
    local i=find0(e,'/')
    if i>=0 then
      local a=string.sub(e,1,i);local b=string.sub(e,i+2)
      if (b=='32' and PL.is_ipv4(a)) or (b=='128' and PL.is_ipv6(a)) then return a end
    end
    return e
  end
  if is_dict(e) then
    local pf=e['prefix']
    if pf~=nil and is_dict(pf) then return elem(pystr(get(pf,'addr'))..'/'..pystr(get(pf,'len'))) end
    local el=e['elem']
    if el~=nil and is_dict(el) then return elem(get(el,'val')) end
    local rg=e['range']
    if rg~=nil and is_list(rg) and #rg==2 then return elem(rg[1])..'-'..elem(rg[2]) end
  end
  return pystr(e)
end
function M.snap_from_json(j)
  local out=O({table=false,sets=O({}),chains=O({})})
  local items=nil
  if is_dict(j) then items=get(j,'nftables') end
  if not is_list(items) then return out end
  for _,it in ipairs(items) do
    if is_dict(it) then
      if it['table']~=nil then
        local t=it['table']
        if is_dict(t) and get(t,'name')==T and get(t,'family')=='inet' then out['table']=true end
      elseif it['set']~=nil then
        local s=it['set']
        if is_dict(s) and get(s,'table')==T and get(s,'family')=='inet' and type(get(s,'name'))=='string' then
          local fl=get(s,'flags');if not is_list(fl) then fl=A() end
          local el=get(s,'elem');local es={}
          if is_list(el) then for i,x in ipairs(el) do es[i]=elem(x) end end
          local ty=get(s,'type');if ty==nil then ty=NULL end
          out.sets[get(s,'name')]=O({type=ty,flags=sorted(fl),elems=A(es)})
        end
      elseif it['chain']~=nil then
        local c=it['chain']
        if is_dict(c) and get(c,'table')==T and type(get(c,'name'))=='string' then
          local function n0(v) if v==nil then return NULL end;return v end
          out.chains[get(c,'name')]=O({type=n0(get(c,'type')),hook=n0(get(c,'hook')),prio=n0(get(c,'prio')),policy=n0(get(c,'policy')),rules=A()})
        end
      elseif it['rule']~=nil then
        local r=it['rule']
        if is_dict(r) and get(r,'table')==T then
          local cn=get(r,'chain')
          local ch=nil;if type(cn)=='string' then ch=out.chains[cn] end
          if ch~=nil then ch.rules[#ch.rules+1]=M.rule_text(get(r,'expr')) end
        end
      end
    end
  end
  return out
end

-- ---- verify ----
local function fail(code,part,n,action)
  local lane=NULL;if n>0 then lane='L'..istr(n) end
  return O({ok=false,code=code,part=part,lane=lane,action=action})
end
local function pass() return O({ok=true,code=NULL,part=NULL,lane=NULL,action=NULL}) end
local function lane_of(name)
  if string.sub(name,1,1)~='L' then return 0 end
  local i=find0(name,'_')
  local v=nil
  if i>1 then v=PL.uint(string.sub(name,2,i),3) end
  if v~=nil then return v end
  return 0
end
local function leq(a,b)
  if #a~=#b then return false end
  for i=1,#a do if a[i]~=b[i] then return false end end
  return true
end
local function addr_groups(a,fam)
  if (fam==4 and PL.is_ipv4(a)) or (fam==6 and PL.is_ipv6(a)) then return PL._groups(PL.lower(a),fam) end
  return nil
end
local function gcmp(a,b)
  for x=1,#a do if a[x]~=b[x] then if a[x]<b[x] then return -1 end;return 1 end end
  return 0
end
local function succ(a)
  local out={};for i=1,#a do out[i]=a[i] end
  local x=#out
  while x>=1 do
    if out[x]<65535 then out[x]=out[x]+1;return out end
    out[x]=0;x=x-1
  end
  return nil
end
local function elem_range(e,fam)
  if type(e)~='string' then return nil end
  local bits=32;if fam~=4 then bits=128 end
  local i=string.find(e,'-',1,true)
  if i then
    local a=addr_groups(string.sub(e,1,i-1),fam);local b=addr_groups(string.sub(e,i+1),fam)
    if a==nil or b==nil or gcmp(a,b)>0 then return nil end
    return {a,b}
  end
  local j=find0(e,'/')
  local addr=e;local n=bits
  if j>=0 then addr=string.sub(e,1,j);n=PL.uint(string.sub(e,j+2),3) end
  local a=addr_groups(addr,fam)
  if a==nil or n==nil or n<0 or n>bits then return nil end
  local lo,hi={},{}
  for x=0,#a-1 do
    local kept=math.min(math.max(n-16*x,0),16)
    local d=2^(16-kept)
    local base=math.floor(a[x+1]/d)*d
    lo[x+1]=base;hi[x+1]=base+d-1
  end
  return {lo,hi}
end
local function merged(elems,fam)
  local rs={}
  for _,e in ipairs(elems) do
    local r=elem_range(e,fam)
    if r==nil then return nil end
    rs[#rs+1]=r
  end
  table.sort(rs,function(a,b) return gcmp(a[1],b[1])<0 end)
  local out={}
  for _,r in ipairs(rs) do
    local joined=false
    if #out>0 then
      local last=out[#out]
      local nx=succ(last[2])
      if gcmp(r[1],last[2])<=0 or (nx~=nil and gcmp(r[1],nx)==0) then
        if gcmp(r[2],last[2])>0 then last[2]=r[2] end
        joined=true
      end
    end
    if not joined then out[#out+1]={r[1],r[2]} end
  end
  return out
end
local function rtexts(rs)
  local out={}
  for i,r in ipairs(rs) do
    local a,b={},{}
    for k,g in ipairs(r[1]) do a[k]=istr(g) end
    for k,g in ipairs(r[2]) do b[k]=istr(g) end
    out[i]=table.concat(a,',')..'-'..table.concat(b,',')
  end
  return out
end
local function check_sets(m,sets)
  for _,s in ipairs(M.ks_sets(m)) do
    local a=sets[s.name];local n=lane_of(s.name)
    if not is_dict(a) then return fail(MISSING,'set:'..s.name,n,ACT) end
    local fl={};if s.flags~='' then fl={s.flags} end
    local af=get(a,'flags');if not is_list(af) then af={} end
    if get(a,'type')~=s.type or not leq(sorted(af),fl) then return fail(STALE,'set:'..s.name,n,ACT) end
    if not s.dyn then
      local el=get(a,'elems');if not is_list(el) then el={} end
      local ok
      if s.flags=='interval' then
        local fam=4;if s.type~='ipv4_addr' then fam=6 end
        local have=merged(el,fam);local want=merged(s.elems,fam)
        ok=have~=nil and want~=nil and leq(rtexts(have),rtexts(want))
      elseif s.type=='ifname' then
        local have,want={},{}
        for _,e in ipairs(el) do if type(e)=='string' then have[#have+1]=e end end
        for _,e in ipairs(s.elems) do want[#want+1]=e end
        ok=leq(sorted(have),sorted(want))
      else
        local have,want={},{}
        for _,e in ipairs(el) do have[#have+1]=PL.elem_key(e) end
        for _,e in ipairs(s.elems) do want[#want+1]=PL.elem_key(e) end
        ok=leq(sorted(have),sorted(want))
      end
      if not ok then return fail(STALE,'set:'..s.name,n,ACT) end
    end
  end
  return nil
end
local function numval(v) if type(v)=='table' and v~=NULL and canon.is_float(v) then return canon.number(v) end;return v end
local function check_chain(name,exp,chains)
  local c=chains[name]
  if not is_dict(c) then return fail(MISSING,PART[name],0,ACT) end
  local sp=CHAIN_SPEC[name]
  if get(c,'type')~=sp[1] or get(c,'hook')~=sp[2] or numval(get(c,'prio'))~=sp[3] or get(c,'policy')~=sp[4] then return fail(STALE,PART[name],0,ACT) end
  local act=get(c,'rules');if not is_list(act) then act={} end
  local want,have={},{}
  for _,r in ipairs(exp) do want[r[1]]=true end
  for _,t in ipairs(act) do have[t]=true end
  local miss=nil
  for _,r in ipairs(exp) do if not have[r[1]] then miss=r;break end end
  local extra=false
  for _,t in ipairs(act) do if not want[t] then extra=true;break end end
  if miss~=nil then
    local code=MISSING;if extra then code=STALE end
    return fail(code,miss[3],miss[2],ACT)
  end
  local texts={}
  for i,r in ipairs(exp) do texts[i]=r[1] end
  if not leq(act,texts) then
    local part='extra'
    if not extra and leq(sorted(act),sorted(texts)) then part='order' end
    return fail(STALE,part,0,ACT)
  end
  return nil
end
local function has_rule(rules,p)
  if is_list(rules) then for _,r in ipairs(rules) do
    if is_dict(r) then
      local mk=PL.rule_fwmark(r)
      if mk~=nil and PL.num(get(r,'priority'))==p.prio and PL.num(get(r,'table'))==p.table and mk[1]==p.mark and mk[2]==PL.LANE_MASK then return true end
    end
  end end
  return false
end
local function has_bh(routes,p)
  if is_list(routes) then for _,r in ipairs(routes) do
    if is_dict(r) and get(r,'type')=='blackhole' and PL.num(get(r,'table'))==p.table and PL.num(get(r,'metric'))==PL.BH_METRIC then
      local d=get(r,'dst')
      if d=='default' or d=='0.0.0.0/0' or d=='::/0' then return true end
    end
  end end
  return false
end
local function check_routes(m,rules4,rules6,routes4,routes6)
  for _,p in ipairs(m.lanes) do
    local n=p.n
    if not has_rule(rules4,p) then return fail(MISSING,'rule4',n,ACT) end
    if not has_rule(rules6,p) then return fail(MISSING,'rule6',n,ACT) end
    if not has_bh(routes4,p) then return fail(MISSING,'bh4',n,ACT) end
    if not has_bh(routes6,p) then return fail(MISSING,'bh6',n,ACT) end
  end
  if PL.check_conflicts(m.lanes,m.chans,cat(rules4,rules6),cat(routes4,routes6),{})~=nil then return fail(STALE,'foreign',0,ACT) end
  for _,r in ipairs(cat(routes4,routes6)) do
    if is_dict(r) and get(r,'dst')=='default' then
      local tb=get(r,'table')
      if (tb==nil or tb=='main' or tb=='254' or tb==254) and H.member(m.lan_ifs,get(r,'dev')) then return fail(STALE,'lan_ifs',0,ACT) end
    end
  end
  return nil
end
function M.verify(snap,rules4,rules6,routes4,routes6,m,mode)
  if not is_dict(snap) then snap={} end
  local chains=get(snap,'chains');if not is_dict(chains) then chains={} end
  local sets=get(snap,'sets');if not is_dict(sets) then sets={} end
  if get(snap,'table')~=true then return fail(MISSING,'table',0,ACT) end
  if chains['ks_fwd']==nil and chains['pre']~=nil then return fail(MISSING,'selector-without-ks',0,ACT_NOKS) end
  local bad=check_sets(m,sets)
  if bad~=nil then return bad end
  for _,pr in ipairs(M.ks_rules(m)) do
    bad=check_chain(pr[1],pr[2],chains)
    if bad~=nil then return bad end
  end
  bad=check_routes(m,rules4,rules6,routes4,routes6)
  if bad~=nil then return bad end
  if mode~='ks' then
    for _,pr in ipairs(M.sel_rules(m)) do
      bad=check_chain(pr[1],pr[2],chains)
      if bad~=nil then return bad end
    end
  end
  return pass()
end

-- ---- plans ----
local function step(s,j) return O({step=s,journal=j}) end
local ADD_PLAN={step('persist','persisted'),step('apply_ks','ks-applied'),step('verify_ks','ks-verified'),step('persist_sel','sel-file'),step('apply_sel','sel-applied'),step('verify_full','full'),
  step('flush_ct','ct-flushed'),step('persist_dns','dns-file'),step('apply_dns','dns-applied'),step('done','done')}
local REMOVE_PLAN={step('remove_intent','remove-intent'),step('persist_sel','sel-file'),step('apply_sel','sel-off'),step('verify_sel_off','sel-verified'),step('dns_off','dns-off'),
  step('rt_off','rt-off'),step('removed','removed'),step('persist_ks','ks-file'),step('apply_ks','ks-off'),step('cleaned','cleaned')}
local NEEDS={apply_ks='persist',verify_ks='apply_ks',persist_sel='verify_ks',apply_sel='persist_sel',verify_full='apply_sel',
  flush_ct='verify_full',persist_dns='verify_full',apply_dns='persist_dns',done='apply_dns'}
M.NEEDS=NEEDS;M.ADD_PLAN=ADD_PLAN;M.REMOVE_PLAN=REMOVE_PLAN
M.ADD_STATES=A({A({'apply_ks',0,1,1,false}),A({'verify_ks',0,1,1,false}),A({'persist_sel',0,1,1,false}),A({'apply_sel',1,1,1,false}),A({'verify_full',1,1,1,false}),
  A({'flush_ct',1,1,1,false}),A({'persist_dns',1,1,1,false}),A({'apply_dns',1,1,1,false})})
M.REMOVE_STATES=A({A({'remove_intent',1,1,1,false}),A({'persist_sel',1,1,1,false}),A({'apply_sel',0,1,1,false}),A({'verify_sel_off',0,1,1,false}),
  A({'dns_off',0,1,1,false}),A({'rt_off',0,0,1,false}),A({'removed',0,0,1,false}),A({'persist_ks',0,0,1,false}),A({'apply_ks',0,0,0,true}),A({'cleaned',0,0,0,true})})
local function plan_copy(plan) local o={};for i,s in ipairs(plan) do o[i]=step(s.step,s.journal) end;return A(o) end
function M.lane_add_plan() return plan_copy(ADD_PLAN) end
function M.lane_remove_plan() return plan_copy(REMOVE_PLAN) end
local function step_of(last,plan)
  if type(last)~='string' then return nil end
  for _,s in ipairs(plan) do if s.step==last or s.journal==last then return s.step end end
  return nil
end
function M.order_ok(done)
  local seen={}
  for _,s in ipairs(done) do
    local st=step_of(s,ADD_PLAN)
    if st==nil then st=s end
    local need=nil
    if type(st)=='string' then need=NEEDS[st] end
    if need~=nil and not seen[need] then return false end
    if type(st)=='string' then seen[st]=true end
  end
  return true
end
function M.leak_free(states,tunnel_up)
  for _,s in ipairs(states) do
    if PL.egress(s[2]==1,s[3]==1,s[4]==1,tunnel_up)=='direct' and not truthy(s[5]) then return s[1] end
  end
  return nil
end
function M.remove_resume(last)
  if last==nil or last==NULL or last=='' then return A() end
  local st=step_of(last,REMOVE_PLAN)
  if st==nil then return A({'keep_ks','mark_blocked'}) end
  local names={};for i,s in ipairs(REMOVE_PLAN) do names[i]=s.step end
  local out,on={},false
  for _,x in ipairs(names) do if on then out[#out+1]=x end;if x==st then on=true end end
  return A(out)
end
function M.add_resume(last)
  if last==nil or last==NULL or last=='' then return A() end
  if step_of(last,ADD_PLAN)=='done' then return A() end
  return A({'keep_ks','revert_dns','mark_blocked'})
end
function M.boot_next(ks_result)
  if is_dict(ks_result) and get(ks_result,'ok')==true then return A({'load_sel','verify_full','flush_ct'}) end
  return A({'keep_blocked','alarm','auto_paused'})
end
M._step_of=step_of

M.render_cleanup=M.render_cleanup
M._val=val;M._stmt=stmt;M._elem=elem;M._fail=fail;M._pass=pass;M._lane_of=lane_of;M._check_chain=check_chain
return M
