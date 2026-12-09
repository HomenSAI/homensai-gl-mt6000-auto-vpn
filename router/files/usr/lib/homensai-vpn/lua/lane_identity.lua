-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- lane_identity.lua: a12-65 F1 (C2 of the 19-21.11 marathon). The lane id of lanes_auto is the GL tunnel_id of protocol 1 of the
-- lane (lanes.lua), and GL gives a rule a NEW tunnel_id when it re-creates it: lanes_auto=7749 named a lane that no longer
-- existed, the dispatcher answered 'none / not-found' 1702 times out of 1702 and said nothing. Lua twin of lane_identity.py
-- (shared cases router/tests/lane_identity_cases.json). Pure logic, no I/O:
--   * remember(): the identity of every chosen lane that is found - the rule signature (server_pick.rule_of: what the rule
--     sends into the lane), the sorted tunnel interfaces (via) and the rule kind - kept on flash by the monitor (written only
--     when it changes);
--   * resolve(): a chosen lane that is not found is re-bound to the ONE lane (not the pair's, not chosen already) with the same
--     remembered signature (two or more: the same interfaces too; still not one: no guess) - the owner setting lanes_rebind,
--     ON by default (option absent or '1'); the monitor rewrites lanes_auto / lanes_character / section lane_<id> in UCI
--     (LANE-AUTO-REMAPPED); otherwise LANE-AUTO-NOT-FOUND;
--   * findings(): both codes as lane audit findings: the system log and the page journal once, Telegram once (lane_audit
--     plumbing), red NOT-FOUND while the lane is missing (with the lane wizard), yellow REMAPPED for REMAP_SHOW seconds.
local canon=require('canon')
local M={}
local NULL=canon.null
M.FILE='lane-identity.json';M.SCHEMA=1
M.NOT_FOUND='LANE-AUTO-NOT-FOUND';M.REMAPPED='LANE-AUTO-REMAPPED'
M.REMAP_SHOW=86400;M.MAX_LANES=8;M.MAX_REMAPPED=8
M.DELTA='lane-rebind'  -- the private uci change directory under the runtime directory (never another writer's staged changes)

local function is_dict(v) return type(v)=='table' and v~=NULL and not canon.is_array(v) and not canon.is_float(v) and (canon.is_object(v) or next(v)~=nil) end
local function dict(v) if is_dict(v) then return v end;return {} end
local function list(v) if type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_object(v) then return v end;return {} end
local function str(v) return type(v)=='string' end
local function hex8(v) return str(v) and #v==8 and string.find(v,'^[0-9a-f]+$')~=nil end
local function int(v) if type(v)=='number' and v==math.floor(v) and v>-2^53 and v<2^53 then return v end;return nil end
local function num(v) local x=type(v)~='boolean' and canon.number(v) or nil;if x==nil or x~=x or x>=1e15 or x<=-1e15 then return nil end;return x end
local function idtext(v) if int(v)~=nil then return string.format('%d',v) end;if str(v) and string.find(v,'^[0-9]+$') and #v<=9 then return v end;return nil end
local function fill(t,f) return (string.gsub(t,'{(%a)}',function(k) return f[k] end)) end

-- the owner setting (inventory: main.lanes_rebind = option ~= '0'); absent = on
function M.rebind_on(settings) return dict(settings).lanes_rebind~=false end

-- {signature, vias, kind} of a lanes.view lane, or nil (no readable rule signature)
function M.identity(lane)
  if not is_dict(lane) or not is_dict(lane.rule) or not hex8(lane.rule.signature) then return nil end
  local vias={}
  for _,p in ipairs(list(lane.protocols)) do
    if is_dict(p) and str(p.interface) and #p.interface<=15 then vias[#vias+1]=p.interface end
  end
  table.sort(vias)
  return canon.object({signature=lane.rule.signature,vias=table.concat(vias,','),kind=str(lane.rule.kind) and lane.rule.kind or NULL})
end

local function chosen(settings) return require('lane_dispatch').chosen(settings) end
local function lanes_of(view) return list(dict(view).lanes) end
local function find(view,id)
  for _,l in ipairs(lanes_of(view)) do if is_dict(l) and idtext(l.lane_id)==id then return l end end
  return nil
end

-- the memory to keep: the identities of the chosen lanes found now (not the pair's), the earlier identities of the chosen
-- lanes not found now, the remaps younger than REMAP_SHOW (applied: this pass's remaps {from,to,signature})
function M.remember(memory,view,settings,now,applied)
  memory=dict(memory);now=num(now) or 0
  local old=dict(memory.lanes)
  local lanes=canon.object({})
  for _,id in ipairs(chosen(settings)) do
    local lane=find(view,id)
    local ident=lane and lane.standard~=true and M.identity(lane) or nil
    if ident then lanes[id]=ident
    elseif is_dict(old[id]) and hex8(old[id].signature) then
      lanes[id]=canon.object({signature=old[id].signature,vias=str(old[id].vias) and old[id].vias or '',kind=str(old[id].kind) and old[id].kind or NULL})
    end
  end
  local remapped=canon.array({})
  for _,r in ipairs(list(memory.remapped)) do
    local t=is_dict(r) and num(r.time) or nil
    if t and now-t>=0 and now-t<M.REMAP_SHOW and idtext(r.from) and idtext(r.to) then
      remapped[#remapped+1]=canon.object({from=idtext(r.from),to=idtext(r.to),time=t})
    end
  end
  for _,r in ipairs(list(applied)) do
    if is_dict(r) and idtext(r.from) and idtext(r.to) then remapped[#remapped+1]=canon.object({from=r.from,to=r.to,time=now}) end
  end
  while #remapped>M.MAX_REMAPPED do table.remove(remapped,1) end
  return canon.object({schema=M.SCHEMA,lanes=lanes,remapped=remapped})
end

-- the words of lanes_auto / lanes_character with each remap applied ('' stays '')
local function rewrite(text,map,characters)
  if not str(text) or text=='' then return text end
  if not characters then text=(string.gsub(text,',',' ')) end  -- lane_dispatch.chosen reads '6010,6020' too
  local out={}
  for w in string.gmatch(text,'%S+') do
    if characters then
      local id,name=string.match(w,'^([^:]*):(.*)$')
      if id and map[id] then w=map[id]..':'..name end
    elseif map[w] then w=map[w] end
    out[#out+1]=w
  end
  return table.concat(out,' ')
end

-- {missing=[ids], remaps=[{from,to,signature}], lanes_auto, lanes_character, lanes_config} for this pass; nothing to do: the
-- settings words as they are. Only with option lanes on.
function M.resolve(view,settings,memory,now)
  settings=dict(settings);memory=dict(memory)
  local out=canon.object({missing=canon.array({}),remaps=canon.array({}),rebind=M.rebind_on(settings),
    lanes_auto=settings.lanes_auto==nil and NULL or settings.lanes_auto,lanes_character=settings.lanes_character==nil and NULL or settings.lanes_character})
  if settings.lanes~=true then return out end
  local ids=chosen(settings)
  local taken={};for _,id in ipairs(ids) do taken[id]=true end
  local known=dict(memory.lanes)
  local map={}
  for _,id in ipairs(ids) do
    if find(view,id)==nil then
      local mem=is_dict(known[id]) and hex8(known[id].signature) and known[id] or nil
      local pick=nil
      if out.rebind and mem then
        local same={}
        for _,l in ipairs(lanes_of(view)) do
          local lid=is_dict(l) and idtext(l.lane_id) or nil
          if lid and l.standard~=true and not taken[lid] then
            local ident=M.identity(l)
            if ident and ident.signature==mem.signature then same[#same+1]={id=lid,ident=ident} end
          end
        end
        if #same>1 then
          local narrow={}
          for _,c in ipairs(same) do if c.ident.vias==mem.vias then narrow[#narrow+1]=c end end
          same=narrow
        end
        if #same==1 then pick=same[1].id end
      end
      if pick then
        taken[pick]=true;map[id]=pick
        out.remaps[#out.remaps+1]=canon.object({from=id,to=pick,signature=mem.signature})
      else out.missing[#out.missing+1]=id end
    end
  end
  if #out.remaps>0 then
    out.lanes_auto=rewrite(settings.lanes_auto,map,false)
    out.lanes_character=settings.lanes_character==nil and NULL or rewrite(settings.lanes_character,map,true)
  end
  return out
end

-- the uci argv steps of the remaps (the private change directory delta: never another writer's staged changes):
-- lanes_auto, lanes_character, the per-lane section lane_<from> -> lane_<to> when it exists and lane_<to> does not, commit
function M.uci_steps(plan,settings,delta)
  plan=dict(plan);settings=dict(settings)
  local steps={}
  if #list(plan.remaps)==0 then return steps end
  local function uci(...) local a={'uci','-q','-t',delta};for _,v in ipairs({...}) do a[#a+1]=v end;return a end
  steps[#steps+1]=uci('set','homensai_vpn.main.lanes_auto='..tostring(plan.lanes_auto))
  if str(plan.lanes_character) and plan.lanes_character~=settings.lanes_character then
    steps[#steps+1]=uci('set','homensai_vpn.main.lanes_character='..plan.lanes_character)
  end
  local have={}
  for i,row in ipairs(list(settings.lanes_config)) do
    if i>64 then break end
    local id=is_dict(row) and idtext(row.lane_id) or nil
    if id then have[id]=true end
  end
  for _,r in ipairs(list(plan.remaps)) do
    if have[r.from] and not have[r.to] then
      steps[#steps+1]=uci('rename','homensai_vpn.lane_'..r.from..'=lane_'..r.to);have[r.to]=true
    end
  end
  steps[#steps+1]=uci('commit','homensai_vpn')
  return steps
end

-- the settings of this pass after a committed remap (lanes_auto, lanes_character, lanes_config ids), in place
function M.apply(settings,plan)
  if not is_dict(settings) then return settings end
  local map={}
  for _,r in ipairs(list(dict(plan).remaps)) do map[r.from]=r.to end
  if next(map)==nil then return settings end
  settings.lanes_auto=plan.lanes_auto
  if str(plan.lanes_character) then settings.lanes_character=plan.lanes_character end
  local present={}
  for _,row in ipairs(list(settings.lanes_config)) do local id=is_dict(row) and idtext(row.lane_id) or nil;if id then present[id]=true end end
  for _,row in ipairs(list(settings.lanes_config)) do
    local id=is_dict(row) and idtext(row.lane_id) or nil
    if id and map[id] and not present[map[id]] then row.lane_id=tonumber(map[id]);present[map[id]]=true end
  end
  return settings
end

local function purpose_of(settings,id)
  for i,row in ipairs(list(dict(settings).lanes_config)) do
    if i>64 then break end
    if is_dict(row) and idtext(row.lane_id)==id then return require('lane_free').purpose(row.purpose) end
  end
  return ''
end

local NF_RU='Полоса {i} из настройки Auto полос не найдена среди правил GL: GL пересоздал правило с новым номером или полоса удалена. Auto этой полосы не работает.'
local NF_EN='Lane {i} of the Auto lanes setting is not among the GL rules: GL re-created the rule with a new number or the lane was removed. Auto does not run for this lane.'
local NF_FIX_RU='Откройте мастер «Архитектура полос» и выберите полосу заново. С включённой перепривязкой продукт сам находит полосу по её правилу, если видел её раньше.'
local NF_FIX_EN="Open the 'Lanes architecture' wizard and choose the lane again. With rebinding on the product finds the lane by its rule by itself when it has seen it before."
local RM_RU='GL дал правилу полосы новый номер: {a} → {b}. Полоса найдена по своему правилу (те же цели), настройка Auto полос переписана на {b}.'
local RM_EN='GL gave the lane rule a new number: {a} -> {b}. The lane was found by its rule (the same targets); the Auto lanes setting now names {b}.'
local RM_FIX_RU='Делать ничего не нужно. Проверьте в мастере полос, что выбрана нужная полоса.'
local RM_FIX_EN='Nothing to do. Check in the lanes wizard that the right lane is chosen.'
M.STATE={[M.NOT_FOUND]={ru='красный: Auto полосы не работает',en='red: Auto does not run for the lane'},
  [M.REMAPPED]={ru='полоса перепривязана к новому номеру правила',en='the lane is rebound to the new rule number'}}

local function finding(lane,purpose,code,severity,f)
  local out=canon.object({lane=tonumber(lane),purpose=purpose,code=code,severity=severity,country='',protocol=NULL,
    detail_ru=fill(code==M.NOT_FOUND and NF_RU or RM_RU,f),detail_en=fill(code==M.NOT_FOUND and NF_EN or RM_EN,f),
    fix_ru=code==M.NOT_FOUND and NF_FIX_RU or RM_FIX_RU,fix_en=code==M.NOT_FOUND and NF_FIX_EN or RM_FIX_EN,
    state_ru=M.STATE[code].ru,state_en=M.STATE[code].en})
  return out
end

-- the lane audit findings of this pass: red NOT-FOUND per missing chosen lane, yellow REMAPPED per remembered remap
function M.findings(plan,memory,settings,now)
  now=num(now) or 0
  local out=canon.array({})
  for _,id in ipairs(list(dict(plan).missing)) do
    out[#out+1]=finding(id,purpose_of(settings,id),M.NOT_FOUND,'red',{i=id})
  end
  for _,r in ipairs(list(dict(memory).remapped)) do
    local t=is_dict(r) and num(r.time) or nil
    if t and now-t>=0 and now-t<M.REMAP_SHOW and idtext(r.from) and idtext(r.to) then
      out[#out+1]=finding(r.to,purpose_of(settings,r.to),M.REMAPPED,'yellow',{a=r.from,b=r.to})
    end
  end
  return out
end

-- the published block status.lanes.identity
function M.public(plan)
  plan=dict(plan)
  local remaps=canon.array({})
  for _,r in ipairs(list(plan.remaps)) do remaps[#remaps+1]=canon.object({from=r.from,to=r.to}) end
  local missing=canon.array({});for i,v in ipairs(list(plan.missing)) do missing[i]=v end
  local deferred=canon.array({});for i,v in ipairs(list(plan.deferred)) do deferred[i]=v end  -- the control lock was busy: next pass
  return canon.object({rebind=plan.rebind~=false,missing=missing,remaps=remaps,deferred=deferred})
end

-- the system log line of a remap
function M.log_line(r)
  return M.REMAPPED..': lane '..tostring(r.from)..' -> '..tostring(r.to)..' (rule signature '..tostring(r.signature)..'): lanes_auto rewritten'
end

return M
