-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- plain_lane_apply.lua: Lua 5.1 twin of plain_lane_apply.py (R31; owner 12.11.2026: the Lua executor of the plain
-- OpenWrt lanes, identical behaviour). The same steps through the same injected io, in the same order, with the same
-- journal; tests/test_plain_lane_apply.py drives BOTH twins against one emulated router (tests/plain_router_emu.py,
-- bridge tests/lua/plain_apply_driver.lua) incl. a power cut at every operation, and compares the operation traces.
-- io: exec(argv) -> rc; read(path) -> text|nil; write(path,text) -> bool (atomic); snapshot() -> snap,r4,r6,o4,o6;
--     now(); masks(). M.router_io() is the router's.
-- OFF by default and refused on GL.iNet firmware (plain_owned.gate); the GL mode never loads it.
-- DEVELOPED AND VERIFIED IN EMULATION AND IN A DOCKER OPENWRT 23.05 CONTAINER; NOT TESTED ON A REAL ROUTER.
local canon=require('canon')
local PL=require('plain_lanes')
local KS=require('plain_killswitch')
local PO=require('plain_owned')
local H=PL._h
local NULL=canon.null
local A,O,is_dict,is_list,get,member=H.A,H.O,H.is_dict,H.is_list,H.get,H.member
local M={}
local NL=string.char(10)

M.DOC=KS.DIR..'/providers.json'
M.JOURNAL=KS.DIR..'/journal.json'
M.STATE=KS.DIR..'/state.json'
M.TMP=KS.DIR..'/.check.nft'
M.CLEAN=KS.DIR..'/.cleanup.nft'
M.DNSMASQ_RELOAD={'/etc/init.d/dnsmasq','reload'}
M.FIREWALL_RELOAD={'/etc/init.d/firewall','reload'}
M.NET_RELOAD={'ubus','call','network','reload'}
M.FAILED='PLAIN-APPLY-FAILED';M.CHECK='PLAIN-NFT-CHECK-FAILED';M.CONFIRM='PLAIN-LANE-CONFIRM';M.UNKNOWN='PLAIN-LANE-UNKNOWN'
M.NOCT='PLAIN-LANE-NO-CONNTRACK';M.CT_PROBE={'conntrack','-V'}
M.DOM_EVERY=600

-- ---- failures: {failed=true, code, part}; anything else (a power cut in the emulation) passes through untouched ----
local function failed(code,part) error({failed=true,code=code,part=part},0) end
local function is_failed(e) return type(e)=='table' and e.failed==true end
local function rethrow(e) error(e,0) end
M.is_failed=is_failed

local function tolerant(argv)
  if #argv>1 and argv[1]=='uci' and argv[2]=='-q' then return true end
  if argv[1]=='ip' and (member(argv,'del') or member(argv,'flush')) then return true end
  return argv[1]=='conntrack'
end
local function copy_list(t) local o={};for i=1,#t do o[i]=t[i] end;return A(o) end
-- review 12.11.2026 finding 1: a conntrack that could not start (a shell's 127, -1) is never tolerated: without the flush the
-- offloaded WAN flows of the lane clients would live on although the kill switch is loaded
local function missing(rc) return rc==nil or rc==NULL or rc==-1 or rc==127 end
local function run(io_,argv)
  local rc=io_.exec(copy_list(argv))
  if rc~=0 and argv[1]=='conntrack' and missing(rc) then failed(M.NOCT,'conntrack') end
  if rc~=0 and not tolerant(argv) then failed(M.FAILED,argv[1]..' '..argv[#argv]) end
end
local function run_all(io_,steps) for _,argv in ipairs(steps) do run(io_,argv) end end
local function cat(...)
  local out={}
  for _,t in ipairs({...}) do for _,x in ipairs(t) do out[#out+1]=x end end
  return A(out)
end
M.run=run;M.run_all=run_all

local function write_nft(io_,path,text)
  if not io_.write(M.TMP,text) then failed(M.FAILED,'write') end
  if io_.exec(KS.check_argv(M.TMP))~=0 then failed(M.CHECK,path) end
  if not io_.write(path,text) then failed(M.FAILED,'write') end
end

local function decode(text)
  if type(text)~='string' or text=='' then return nil end
  local ok,v=pcall(canon.decode,text)
  if ok then return v end
  return nil
end
function M.load_doc(io_)
  local doc=decode(io_.read(M.DOC))
  if not is_dict(doc) or get(doc,'schema')~=1 or not is_list(get(doc,'lanes')) then doc=O({schema=1,lanes=A()}) end
  return doc
end
local function save_doc(io_,doc) if not io_.write(M.DOC,canon.encode(doc)..NL) then failed(M.FAILED,'providers') end end
local function journal(io_,op,lane_id,last)
  local rec=O({op=op,lane=lane_id==nil and NULL or lane_id,last=last,time=math.floor(io_.now())})
  if not io_.write(M.JOURNAL,canon.encode(rec)..NL) then failed(M.FAILED,'journal') end
end
function M.read_journal(io_)
  local rec=decode(io_.read(M.JOURNAL))
  if is_dict(rec) then return rec end
  return nil
end
local function records(doc)
  local out={}
  for _,r in ipairs(doc.lanes) do
    local c={}
    for k,v in pairs(r) do if k~='state' and k~='servers_seen' then c[k]=v end end
    out[#out+1]=O(c)
  end
  return A(out)
end
function M.known_servers(doc,servers)
  local out={}
  for _,r in ipairs(doc.lanes) do
    local s=get(r,'servers_seen')
    if is_dict(s) then
      local keys={};for k in pairs(s) do if type(k)=='string' then keys[#keys+1]=k end end
      table.sort(keys)
      for _,k in ipairs(keys) do if is_dict(s[k]) then out[k]=s[k] end end
    end
  end
  if is_dict(servers) then for k,v in pairs(servers) do if type(k)=='string' then out[k]=v end end end
  return O(out)
end
local function set_state(doc,lane_id,state) for _,r in ipairs(doc.lanes) do if get(r,'lane_id')==lane_id then r.state=state end end end
local function state_of(doc,lane_id)
  for _,r in ipairs(doc.lanes) do
    if get(r,'lane_id')==lane_id then local s=get(r,'state');if s==nil then return 'active' end;return s end
  end
  return nil
end
M._state=state_of
local function dns_of(m,doc,extra)
  local lanes={}
  for _,p in ipairs(m.lanes) do if state_of(doc,p.id)=='active' or p.id==extra then lanes[#lanes+1]=p end end
  local mm={};for k,v in pairs(m) do mm[k]=v end;mm.lanes=A(lanes)
  return PL.render_dns(O(mm))
end
local function pins(io_,doc,ctx,render)
  local pin=get(doc,'dhcp_pinned')
  if #render.instances>0 and not is_dict(pin) then
    local names={}
    for _,n in ipairs(get(ctx,'dhcp_unpinned') or {}) do if PL.word_sec(n) then names[#names+1]=n end end
    local main=get(ctx,'dhcp_main')
    doc.dhcp_pinned=O({main=main==nil and NULL or main,names=A(names)});save_doc(io_,doc)
    run_all(io_,PL.pin_steps(names,main))
  elseif #render.instances==0 and is_dict(pin) then
    run_all(io_,PL.unpin_steps(get(pin,'names') or {}))
    doc.dhcp_pinned=nil;save_doc(io_,doc)
  end
end
function M.model(doc,servers,ctx,skip)
  local lanes={}
  for _,r in ipairs(records(doc)) do if get(r,'lane_id')~=skip then lanes[#lanes+1]=r end end
  return PL.build(A(lanes),M.known_servers(doc,servers),ctx)
end
local function zone_of(m,servers,ctx)
  return PL.zone_steps(PL.zone_nets(m,servers,get(ctx,'zoned') or A()),PL.zone_src(m),get(ctx,'fw_fwds') or A())
end
local function revert_dns(io_,doc,servers,ctx,lane_id)
  local m,err=M.model(doc,servers,ctx)
  if err==nil then
    local new=dns_of(m,doc)
    run_all(io_,PL.dns_steps(new,dns_of(m,doc,lane_id)));pins(io_,doc,ctx,new);run(io_,M.DNSMASQ_RELOAD)
  end
end
local function lane_of(m,lane_id) for _,p in ipairs(m.lanes) do if p.id==lane_id then return p end end;return nil end
local function verify(io_,m,mode)
  local snap,r4,r6,o4,o6=io_.snapshot()
  local v=KS.verify(snap,r4,r6,o4,o6,m,mode)
  if v.ok~=true then failed(v.code,v.part) end
  return snap
end
local function sel_off(io_,m)
  local snap=io_.snapshot()
  local chains=get(snap,'chains');if not is_dict(chains) then chains={} end
  for _,pr in ipairs(KS.sel_rules(m)) do
    local bad=KS._check_chain(pr[1],pr[2],chains)
    if bad~=nil then failed(bad.code,bad.part) end
  end
end

function M.preview(doc,lane,servers,ctx)
  if is_dict(lane) then
    for _,r in ipairs(doc.lanes) do
      if get(r,'lane_id')==get(lane,'lane_id') then
        return O({ok=false,error=O({code=PL.INV,lane=get(lane,'lane_id') or NULL,part='lane_id'})})
      end
    end
  end
  local all=records(doc);all[#all+1]=lane
  -- review finding 7: the lanes on file also from servers_seen; the new lane only from the live channels
  local m,err=PL.build(all,M.known_servers(doc,servers),ctx)
  if err==nil then local _,e2=PL.build(A({lane}),servers,ctx);err=e2 end
  if err~=nil then return O({ok=false,error=err}) end
  local p=lane_of(m,get(lane,'lane_id'))
  local proj=nil
  for _,x in ipairs(PL.project(m)) do if x.lane_id==p.id then proj=x;break end end
  return O({ok=true,error=NULL,lane=proj,ks=KS.render_ks(m),sel=KS.render_sel(m),dns=PL.dns_flat(PL.render_dns(m)),routes=cat(PL.route_steps(p),PL.fw_steps(p))})
end

local function result(t) return O(t) end

-- a12-70 item 10: LANES-PBR-CONFLICT or nil from io_.pbr() (an io without it - an old emulator - has no pbr)
function M.pbr_check(io_)
  if type(io_.pbr)~='function' then return nil end
  return PL.pbr_conflict(io_.pbr())
end

function M.add(io_,lane,servers,ctx)
  local doc=M.load_doc(io_)
  local pv=M.preview(doc,lane,servers,ctx)
  if pv.ok~=true then
    local e=pv.error;return result({code=e.code,lane=e.lane,part=e.part,done=false,step=NULL})
  end
  local pc=M.pbr_check(io_)
  if pc~=nil then return result({code=pc.code,lane=pc.lane,part=pc.part,mask=pc.mask,done=false,step=NULL}) end
  local lid=get(lane,'lane_id')
  local snap,r4,r6,o4,o6=io_.snapshot()
  local m_old=M.model(doc,servers,ctx)
  local all=records(doc);all[#all+1]=lane
  local m=PL.build(all,M.known_servers(doc,servers),ctx)
  local clash=PL.check_conflicts(m.lanes,m.chans,cat(r4 or {},r6 or {}),cat(o4 or {},o6 or {}),io_.masks())
  if clash~=nil then return result({code=clash.code,lane=clash.lane,part=clash.part,done=false,step=NULL}) end
  local p=lane_of(m,lid)
  -- review finding 1: without conntrack the lane is refused before anything is written (never a blocked half lane)
  if missing(io_.exec(copy_list(M.CT_PROBE))) then return result({done=false,code=M.NOCT,part='conntrack',lane=lid,step=NULL}) end
  journal(io_,'add',lid,'intent')
  local rec={};for k,v in pairs(lane) do rec[k]=v end;rec.state='pending'
  -- review finding 7: the servers this lane resolved now (a channel disabled later must not fail every lane's model)
  local seen={}
  for _,row in ipairs(p.chain) do for _,sid in ipairs(row.servers) do local sv=get(servers,sid);if is_dict(sv) then seen[sid]=sv end end end
  rec.servers_seen=O(seen)
  doc.lanes[#doc.lanes+1]=O(rec)
  save_doc(io_,doc)
  local step=nil
  local ok,e=pcall(function()
    for _,s in ipairs(KS.ADD_PLAN) do
      step=s.step
      if step=='persist' then
        write_nft(io_,KS.KS_FILE,KS.render_ks(m))
        write_nft(io_,KS.DOM_FILE,KS.render_dom(m,snap))
        run_all(io_,cat(KS.include_steps(),PL.route_steps(p),PL.fw_steps(p),zone_of(m,servers,ctx)))
      elseif step=='apply_ks' then
        -- review finding 1: the flush right after the kill switch load (a later failed step must not keep the WAN flows)
        run(io_,{'nft','-f',KS.KS_FILE});run_all(io_,KS.flush_steps())
        -- review finding 2: netifd reload only after the KS is loaded (twin of the .py)
        run_all(io_,cat({M.NET_RELOAD},PL.runtime_cmds(p)));run(io_,M.FIREWALL_RELOAD)
      elseif step=='verify_ks' then verify(io_,m,'ks')
      elseif step=='persist_sel' then write_nft(io_,KS.SEL_FILE,KS.render_sel(m))
      elseif step=='apply_sel' then run(io_,{'nft','-f',KS.SEL_FILE})
      elseif step=='verify_full' then verify(io_,m,'full')
      elseif step=='flush_ct' then run_all(io_,KS.flush_steps())
      elseif step=='persist_dns' then
        local new=dns_of(m,doc,lid)
        local old=nil;if m_old~=nil then old=dns_of(m_old,doc) end
        run_all(io_,PL.dns_steps(new,old));pins(io_,doc,ctx,new)
      elseif step=='apply_dns' then run(io_,M.DNSMASQ_RELOAD)
      elseif step=='done' then set_state(doc,lid,'active');save_doc(io_,doc) end
      journal(io_,'add',lid,s.journal)
    end
  end)
  if not ok then
    if not is_failed(e) then rethrow(e) end
    set_state(doc,lid,'blocked')
    local ok2,e2=pcall(function()
      save_doc(io_,doc)
      if step=='persist_dns' or step=='apply_dns' or step=='done' then revert_dns(io_,doc,servers,ctx,lid) end
    end)
    if not ok2 and not is_failed(e2) then rethrow(e2) end
    return result({done=false,code=e.code,part=e.part,lane=lid,step=step,blocked=true})
  end
  return result({done=true,code=NULL,part=NULL,lane=lid,step='done'})
end

local function remove_steps(io_,doc,lane_id,servers,ctx,start)
  local m_old,err=M.model(doc,servers,ctx)
  local m_new,err2=M.model(doc,servers,ctx,lane_id)
  if err~=nil or err2~=nil then local x=err or err2;failed(x.code,x.part) end
  local p=lane_of(m_old,lane_id)
  local n=PL.lane_num(lane_id)
  local on=false
  for _,s in ipairs(KS.REMOVE_PLAN) do
    local step=s.step
    if step==start then on=true end
    if on then
      if step=='persist_sel' then write_nft(io_,KS.SEL_FILE,KS.render_sel(m_new))
      elseif step=='apply_sel' then run(io_,{'nft','-f',KS.SEL_FILE})
      elseif step=='verify_sel_off' then sel_off(io_,m_new)
      elseif step=='dns_off' then
        local new=dns_of(m_new,doc)
        run_all(io_,PL.dns_steps(new,dns_of(m_old,doc,lane_id)));pins(io_,doc,ctx,new);run(io_,M.DNSMASQ_RELOAD)
      elseif step=='rt_off' then
        if p~=nil then run_all(io_,PL.runtime_remove_cmds(p)) end
        run_all(io_,cat(PL.remove_steps(n),{M.NET_RELOAD}))
      elseif step=='removed' then
        local keep={}
        for _,r in ipairs(doc.lanes) do if get(r,'lane_id')~=lane_id then keep[#keep+1]=r end end
        doc.lanes=A(keep);save_doc(io_,doc)
      elseif step=='persist_ks' then
        write_nft(io_,KS.KS_FILE,KS.render_ks(m_new));write_nft(io_,KS.DOM_FILE,KS.render_dom(m_new,(io_.snapshot())))
      elseif step=='apply_ks' then
        run_all(io_,zone_of(m_new,servers,ctx));run(io_,{'nft','-f',KS.KS_FILE});run(io_,M.FIREWALL_RELOAD)
        if io_.write(M.CLEAN,KS.render_cleanup(A({n}))) then io_.exec({'nft','-f',M.CLEAN}) end
      end
      journal(io_,'remove',lane_id,s.journal)
      if step=='removed' then m_old=m_new end
    end
  end
end

function M.remove(io_,lane_id,servers,ctx,confirm)
  if confirm~=true then return result({done=false,code=M.CONFIRM,part='confirm',lane=lane_id==nil and NULL or lane_id,step=NULL}) end
  local doc=M.load_doc(io_)
  local found=false
  for _,r in ipairs(doc.lanes) do if get(r,'lane_id')==lane_id then found=true end end
  if not found then
    -- review finding 6: a removal that failed after 'removed' is finished from its journal (not UNKNOWN until a boot)
    local rec=M.read_journal(io_)
    local steps=A()
    if rec~=nil and get(rec,'op')=='remove' and get(rec,'lane')==lane_id then steps=KS.remove_resume(get(rec,'last')) end
    if #steps>0 and steps[1]~='keep_ks' and not member(steps,'removed') then
      local ok,e=pcall(remove_steps,io_,doc,lane_id,servers,ctx,steps[1])
      if not ok then
        if not is_failed(e) then rethrow(e) end
        return result({done=false,code=e.code,part=e.part,lane=lane_id,step=NULL,blocked=true})
      end
      return result({done=true,code=NULL,part=NULL,lane=lane_id,step='cleaned'})
    end
    return result({done=false,code=M.UNKNOWN,part='lane_id',lane=lane_id==nil and NULL or lane_id,step=NULL})
  end
  local ok,e=pcall(function()
    journal(io_,'remove',lane_id,'remove-intent')
    set_state(doc,lane_id,'removing');save_doc(io_,doc)
    remove_steps(io_,doc,lane_id,servers,ctx,'persist_sel')
  end)
  if not ok then
    if not is_failed(e) then rethrow(e) end
    return result({done=false,code=e.code,part=e.part,lane=lane_id,step=NULL,blocked=true})
  end
  return result({done=true,code=NULL,part=NULL,lane=lane_id,step='cleaned'})
end

local function keep_ks(io_,doc,servers,ctx,lid)
  set_state(doc,lid,'blocked');save_doc(io_,doc)
  revert_dns(io_,doc,servers,ctx,lid)
  local m,err=M.model(doc,servers,ctx)
  if err~=nil then return end
  local snap=io_.snapshot()
  write_nft(io_,KS.KS_FILE,KS.render_ks(m))
  -- fail-closed first (twin of _keep_ks): KS loaded and old flows flushed before any uci/netifd step that can fail
  run(io_,{'nft','-f',KS.KS_FILE});run_all(io_,KS.flush_steps())
  write_nft(io_,KS.DOM_FILE,KS.render_dom(m,snap))
  run_all(io_,cat(KS.include_steps(),zone_of(m,servers,ctx)))
  local p=lane_of(m,lid)
  if p~=nil then run_all(io_,cat(PL.route_steps(p),PL.fw_steps(p),{M.NET_RELOAD},PL.runtime_cmds(p))) end
end

local function same_list(a,b)
  if #a~=#b then return false end
  for i=1,#a do if a[i]~=b[i] then return false end end
  return true
end

function M.resume(io_,servers,ctx)
  local rec=M.read_journal(io_)
  local out=O({action='none',lane=NULL,steps=A()})
  local doc=M.load_doc(io_)
  local last=rec and get(rec,'last')
  if rec~=nil and last~='done' and last~='cleaned' and last~='blocked' then
    local lid=get(rec,'lane')
    if get(rec,'op')=='remove' then
      local steps=KS.remove_resume(last)
      local blocked=same_list(steps,{'keep_ks','mark_blocked'})
      if #steps>0 and not blocked and member(steps,'removed') then
        local all={};for i,x in ipairs(KS.REMOVE_PLAN) do if i>1 then all[#all+1]=x.step end end
        steps=A(all)
      end
      if blocked then
        if state_of(doc,lid)~=nil then keep_ks(io_,doc,servers,ctx,lid) end
        journal(io_,'remove',lid,'blocked')
        out=O({action='blocked',lane=lid==nil and NULL or lid,steps=steps})
      else
        if #steps>0 then remove_steps(io_,doc,lid,servers,ctx,steps[1]) end
        out=O({action='removed',lane=lid==nil and NULL or lid,steps=steps})
      end
    else
      local steps=KS.add_resume(last)
      if #steps>0 then
        if state_of(doc,lid)~=nil then keep_ks(io_,doc,servers,ctx,lid) end
        journal(io_,'add',lid,'blocked')
        out=O({action='blocked',lane=lid==nil and NULL or lid,steps=steps})
      end
    end
  end
  doc=M.load_doc(io_)
  local list={};for i,r in ipairs(doc.lanes) do list[i]=r end
  for _,r in ipairs(list) do
    local st=get(r,'state')
    if st=='pending' or st=='removing' then
      keep_ks(io_,doc,servers,ctx,get(r,'lane_id'))
      out=O({action='blocked',lane=get(r,'lane_id'),steps=A({'keep_ks','mark_blocked'})})
    end
  end
  return out
end

local function pending(doc,lane_id)
  local s=state_of(doc,lane_id)
  return s=='pending' or s=='blocked' or s=='removing'
end

function M.boot(io_,servers,ctx)
  local doc=M.load_doc(io_)
  local m,err=M.model(doc,servers,ctx)
  if err~=nil then return O({steps=A({'keep_blocked','alarm','auto_paused'}),code=err.code}) end
  local snap,r4,r6,o4,o6=io_.snapshot()
  local v=KS.verify(snap,r4,r6,o4,o6,m,'ks')
  local steps=KS.boot_next(v)
  if steps[1]~='load_sel' then return O({steps=steps,code=v.code}) end
  local ok,e=pcall(function()
    run(io_,{'nft','-f',KS.SEL_FILE})
    verify(io_,m,'full')
    run_all(io_,KS.flush_steps())
  end)
  if not ok then
    if not is_failed(e) then rethrow(e) end
    return O({steps=A({'keep_blocked','alarm','auto_paused'}),code=e.code,stage='full'})  -- the selector is loaded already
  end
  return O({steps=steps,code=NULL})
end

function M.move(io_,p,server,v6)
  local st=PO.move_steps(p,server,v6)
  if st==nil then return O({done=false,code=PL.NOSRV}) end
  -- review finding 2: netifd learns hs_L<n>_default (re-added after an ifup); the reload is not fatal
  local ok,e=pcall(function() run_all(io_,st.up);run_all(io_,st.route);run_all(io_,st.persist);io_.exec(copy_list(M.NET_RELOAD)) end)
  if not ok then
    if not is_failed(e) then rethrow(e) end
    return O({done=false,code=e.code,part=e.part})
  end
  return O({done=true,code=NULL})
end

function M.tick(io_,health,servers,ctx,stopped)
  local doc=M.load_doc(io_)
  local state=decode(io_.read(M.STATE) or '{}')
  if not is_dict(state) then state=O({}) end
  local m,err=M.model(doc,servers,ctx)
  if err~=nil then return O({code=err.code,lanes=A()}) end
  local out={}
  for _,p in ipairs(m.lanes) do
    if not pending(doc,p.id) then
      local st=get(state,p.id);if not is_dict(st) then st={} end
      local d,mem=PO.pick(p,health,get(st,'memory'),get(st,'current'),stopped==true)
      local cur=get(st,'current')
      if d.action=='switch' then
        local sv=get(servers,d.to)
        local v6=is_dict(sv) and get(sv,'v6')~=nil and get(sv,'v6')~=false and get(sv,'v6')~=0
        local r=M.move(io_,p,sv,v6==true)
        if r.done==true then cur=d.to end
        d.done=r.done;d.code=r.code
      end
      state[p.id]=O({memory=mem,current=cur==nil and NULL or cur})
      d.lane=p.id
      out[#out+1]=d
    end
  end
  local now=math.floor(io_.now())
  local last=tonumber(get(state,'_dom_time') or 0) or 0
  if m.domain==true and now-math.floor(last)>=M.DOM_EVERY then
    local text=KS.render_dom(m,(io_.snapshot()))
    if text~=io_.read(KS.DOM_FILE) then
      local ok,e=pcall(write_nft,io_,KS.DOM_FILE,text)
      if not ok and not is_failed(e) then rethrow(e) end
    end
    state._dom_time=now
  end
  io_.write(M.STATE,canon.encode(state)..NL)
  return O({code=NULL,lanes=A(out)})
end

-- ---- the router-wide inputs from read texts (twin of plain_lane_apply.ctx_from) ----
local function sections(text)
  local out={};local index={}
  for line in string.gmatch((text or '')..NL,'([^\n]*)\n') do
    local key,raw=string.match(line,'^([^=]+)=(.*)$')
    if key then
      local parts={};for x in string.gmatch(key,'[^.]+') do parts[#parts+1]=x end
      if #parts==2 then
        local s={['.name']=parts[2],['.type']=(string.gsub(raw,"'",''))}
        index[parts[2]]=s;out[#out+1]=s
      elseif #parts==3 and index[parts[2]] then
        local vals={}
        for v in string.gmatch(raw,"'([^']*)'") do vals[#vals+1]=v end
        if #vals==0 then vals[1]=raw end
        if #vals==1 then index[parts[2]][parts[3]]=vals[1] else index[parts[2]][parts[3]]=vals end
      end
    end
  end
  return out
end
M._sections=sections
local function words(v)
  if type(v)=='table' then return v end
  local out={}
  if type(v)=='string' then for w in string.gmatch(v,'%S+') do out[#out+1]=w end end
  return out
end
function M.ctx_from(t)
  local fw=sections(get(t,'firewall'));local net=sections(get(t,'network'))
  local dev={}
  for _,s in ipairs(net) do if s['.type']=='interface' and type(s.device)=='string' then dev[s['.name']]=s.device end end
  local function zone_devs(name)
    local out={}
    for _,s in ipairs(fw) do
      if s['.type']=='zone' and s.name==name then
        for _,n in ipairs(words(s.network)) do if dev[n] and not member(out,dev[n]) then out[#out+1]=dev[n] end end
      end
    end
    return out
  end
  local lan=zone_devs('lan');local wan=zone_devs('wan')
  for _,key in ipairs({'route4','route6'}) do
    local rows=decode(get(t,key) or '[]')
    if is_list(rows) then for _,r in ipairs(rows) do
      if is_dict(r) and get(r,'dst')=='default' and type(get(r,'dev'))=='string' and not member(wan,get(r,'dev')) then wan[#wan+1]=get(r,'dev') end
    end end
  end
  local doh=decode(get(t,'doh') or '{}');if not is_dict(doh) then doh={} end
  local ups={}
  for line in string.gmatch((get(t,'resolv') or '')..NL,'([^\n]*)\n') do
    local a,b,extra=string.match(line,'^%s*(%S+)%s+(%S+)%s*(.*)$')
    if a=='nameserver' and extra=='' and PL.ip_family(b) and not member(ups,b) then ups[#ups+1]=b end
  end
  local zone=false
  local zoned={}
  for _,s in ipairs(fw) do
    if s['.type']=='zone' and s.name=='lan' then zone=true end
    if s['.type']=='zone' and s.name~=PL.ZONE then for _,n in ipairs(words(s.network)) do if not member(zoned,n) then zoned[#zoned+1]=n end end end
  end
  local fwds={}
  for _,s in ipairs(fw) do if string.sub(s['.name'],1,9)=='hs_vpn_f_' then fwds[#fwds+1]=s['.name'] end end
  local dn=get(t,'dnsmasq') or ''
  local caps=O({multi_instance=true,nat_redirect=get(t,'nft')==true,zone=zone,nftset=string.find(string.lower(dn),'nftset',1,true)~=nil})
  local main,unpinned=PL.dhcp_unpinned(sections(get(t,'dhcp')))
  return O({lan_ifs=A(lan),wan_ifs=A(wan),doh4=get(doh,'v4') or A(),doh6=get(doh,'v6') or A(),chans=A(),caps=caps,main_upstreams=A(ups),
    dhcp_main=main==nil and NULL or main,dhcp_unpinned=unpinned,zoned=A(zoned),fw_fwds=A(fwds)})
end

-- ---- one pass inside the monitor (twin of plain_lane_apply.monitor_pass) ----
M.BOOT_MARK='/var/run/homensai-vpn/plain-lanes.boot'
M.RESUME_TRIES=5
-- the RAM boot marker -> resumed, selector loaded, failed resume passes (twin of plain_lane_apply._marker)
function M._marker(mk)
  if mk=='1'..NL then return true,true,0 end
  if mk=='boot'..NL then return true,false,0 end
  local a,b=string.match(type(mk)=='string' and mk or '','^(%a+) (%d+)\n$')
  if (a~='try' and a~='sel') or #b>3 then return false,false,0 end
  return false,a=='sel',tonumber(b)
end
function M.monitor_pass(io_,rows,marker)
  marker=marker or M.BOOT_MARK
  local doc=M.load_doc(io_)
  if get(doc,'enabled')~=true then return O({enabled=false}) end
  -- review finding 3: the pass takes the RPC lock; busy = skipped, the next pass runs
  if io_.lock~=nil and not io_.lock() then return O({enabled=true,busy=true}) end
  local okp,val=pcall(function()
    local t=io_.texts();local ctx=M.ctx_from(t)
    local servers=PO.servers_from_rows(rows,sections(get(t,'network')))
    local out=O({enabled=true,auto=get(doc,'auto')==true})
    local hold=false
    local mk=io_.read(marker)
    if mk~='1'..NL then
      -- review finding 4: a failed resume no longer stops boot() and the Auto pass; Auto holds while the KS is unverified
      local resumed,loaded,tries=M._marker(mk)
      if not resumed then
        local ok,e=pcall(M.resume,io_,servers,ctx)
        if ok then out.resume=e;resumed=true
        else
          if not is_failed(e) then rethrow(e) end
          tries=tries+1;resumed=tries>=M.RESUME_TRIES
          out.resume=O({action='failed',code=e.code,part=e.part==nil and NULL or e.part,lane=NULL,steps=A(),tries=tries})
        end
      end
      if not loaded then
        out.boot=M.boot(io_,servers,ctx)
        local bc=get(out.boot,'code')  -- boot() returns code=NULL on success: never rely on get() folding NULL
        loaded=bc==nil or bc==NULL or get(out.boot,'stage')=='full'
      end
      local new
      if resumed and loaded then new='1'..NL
      elseif resumed then new='boot'..NL
      else new=(loaded and 'sel ' or 'try ')..string.format('%d',tries)..NL end
      if new~=mk then io_.write(marker,new) end
      hold=not loaded
    end
    -- a12-70 item 10: pbr over our mark bits -> no new change (no switch, no domain-set rewrite); KS/boot restore stay
    local pc=M.pbr_check(io_)
    if pc~=nil then
      out.conflict=pc;out.tick=O({code=pc.code,lanes=A()})
      return out
    end
    out.tick=M.tick(io_,PO.health(rows),servers,ctx,hold or get(M.load_doc(io_),'auto')~=true or M.auto_retired(io_))
    return out
  end)
  if io_.lock~=nil then io_.unlock() end
  if not okp then rethrow(val) end
  return val
end

-- a12-98 (owner decision 27.11.2026): Auto is off in this release - while the package ships the flag file (the one of
-- auto_control.AUTO_RETIRED_FLAG, VPN-INST-187) an Auto flag stored earlier switches nothing (the lanes hold). Twin of plain_lane_apply.auto_retired.
M.AUTO_RETIRED_FLAG='/usr/share/homensai-vpn/auto-retired'
function M.auto_retired(io_)
  local ok,text=pcall(io_.read,M.AUTO_RETIRED_FLAG)
  return ok and text~=nil
end

-- ---- the router io (Lua monitor) ----
function M.router_io()
  local sys=require('sys')
  local io_={}
  function io_.exec(argv) local rc=sys.exec(argv,{timeout=30});return rc end
  function io_.read(path) local f=io.open(path,'rb');if not f then return nil end;local s=f:read(1048576);f:close();return s end
  -- sys.write_atomic (durable.write) creates a missing directory (0700) itself and raises on any failure: pcall -> false
  function io_.write(path,text)
    os.execute('mkdir -p '..KS.DIR..' && chmod 700 '..KS.DIR)
    return (pcall(sys.write_atomic,path,text))
  end
  -- review finding 3: the same directory lock as plain_lane_apply.py _lock (the RPC); older than 300 s = stale
  local LOCK='/var/run/homensai-vpn/plain-lanes.lock'
  function io_.lock()
    sys.mkdir('/var/run/homensai-vpn',448)
    if sys.mkdir(LOCK,448) then return true end
    local st=sys.lstat(LOCK)
    if st~=nil and type(st.mtime)=='number' and sys.wall()-st.mtime>300 then sys.rmdir(LOCK);return sys.mkdir(LOCK,448) end
    return false
  end
  function io_.unlock() sys.rmdir(LOCK) end
  function io_.now() return sys.wall() end
  local function json(argv)
    local rc,out=sys.exec(argv,{timeout=10})
    if rc~=0 then return nil end
    return decode(out)
  end
  function io_.snapshot()
    local snap=KS.snap_from_json(json({'nft','-j','list','table','inet',KS.T}) or O({}))
    return snap,json({'ip','-4','-j','rule'}) or A(),json({'ip','-6','-j','rule'}) or A(),
      json({'ip','-4','-j','route','show','table','all'}) or A(),json({'ip','-6','-j','route','show','table','all'}) or A()
  end
  function io_.masks()
    local out={}
    for _,x in ipairs({{'mwan3',{'uci','-q','get','mwan3.globals.mmx_mask'}}}) do  -- pbr: io_.pbr() (only when it is on)
      local rc,v=sys.exec(x[2],{timeout=5})
      if rc==0 and type(v)=='string' and string.match(v,'%S') then out[x[1]]=string.match(v,'^%s*(.-)%s*$') end
    end
    return O(out)
  end
  local function uci_get(key)
    local rc,v=sys.exec({'uci','-q','get','pbr.config.'..key},{timeout=5})
    if rc==0 and type(v)=='string' and string.match(v,'%S') then return string.match(v,'^%s*(.-)%s*$') end
    return NULL
  end
  -- a12-70 item 10: what OpenWrt pbr (stangri) has here, for plain_lanes.pbr_conflict (twin of RealIO.pbr)
  function io_.pbr()
    local init=sys.lstat('/etc/init.d/pbr')~=nil
    if not init and sys.lstat('/etc/config/pbr')==nil then return O({installed=false}) end
    local boot=false
    if init then boot=(sys.exec({'/etc/init.d/pbr','enabled'},{timeout=5}))==0 end
    -- Nano 4e52c176 X1 (RealIO._pbr_running): started by hand / still live after enabled=0 counts too
    -- a12-71 (Nano 81a241ef X1): `lookup pbr_` rules outlive a dead pbr; only `/etc/init.d/pbr running` confirms it
    -- running==0 -> true; no `running` command (rc 1 + usage/unknown) -> `lookup pbr_` in `ip rule` AND enabled==1; else false
    local enabled=uci_get('enabled')
    local running=false
    if init then
      local rc,out=sys.exec({'/etc/init.d/pbr','running'},{timeout=5})
      if rc==0 then running=true
      elseif rc==1 and type(out)=='string' and (string.find(string.lower(out),'usage',1,true) or string.find(string.lower(out),'unknown',1,true)) then
        local _,rules=sys.exec({'ip','rule'},{timeout=5})
        running=(enabled=='1' and type(rules)=='string' and string.find(rules,'lookup pbr_',1,true)~=nil) and true or false
      end
    end
    return O({installed=true,enabled=enabled,boot=boot,running=running,fw_mask=uci_get('fw_mask')})
  end
  function io_.texts()
    local function out(argv) local rc,v=sys.exec(argv,{timeout=10});return v or '' end
    return O({firewall=out({'uci','-q','show','firewall'}),network=out({'uci','-q','show','network'}),
      route4=out({'ip','-4','-j','route','show','default'}),route6=out({'ip','-6','-j','route','show','default'}),
      resolv=io_.read('/tmp/resolv.conf.d/resolv.conf.auto') or io_.read('/tmp/resolv.conf.auto') or '',
      dnsmasq=out({'dnsmasq','--version'}),doh=io_.read('/usr/share/homensai-vpn/doh-endpoints.json') or '{}',
      nft=io.open('/usr/sbin/nft','rb')~=nil,dhcp=out({'uci','-q','-X','show','dhcp'})})
  end
  return io_
end

return M
