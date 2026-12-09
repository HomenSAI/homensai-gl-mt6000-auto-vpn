-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- lane_audit.lua: lanes completeness audit (owner spec 12.11.2026 "Проверка полноты лестниц", "Ошибки неполной лестницы").
-- Lua twin of lane_audit.py (shared cases router/tests/lane_audit_cases.json). Pure logic, no I/O: audit(view,places)
-- reads the lanes view (lanes.view: lanes -> protocols -> servers with endpoint) and endpoint host/IP -> ISO2 (the
-- caller builds it from server_place) and returns the red/yellow findings. An unknown country is never a finding.
-- A protocol is every tunnel of that protocol in the lane with at least one server. `protocol` of a finding is where
-- to add servers, `country` is what to add ('' = unknown). Disjoint protocols give one DIFFERENT-COUNTRIES finding
-- instead of the per-country ones. Sorted: red first, then lane id, code, country, protocol, order found.
local canon=require('canon')

local M={}
local NULL=canon.null
M.ONE='LANE-COUNTRY-ONE-PROTOCOL';M.DIFFERENT='LANE-PROTOCOLS-DIFFERENT-COUNTRIES'
M.MISSING='LANE-SECOND-PROTOCOL-MISSING';M.NO_SPARE='LANE-NO-SPARE-SERVER'
M.DIFFERENT_TARGETS='LANE-PROTOCOLS-DIFFERENT-TARGETS';M.TARGETS_UNREADABLE='LANE-TARGETS-UNREADABLE'  -- L2 (a12-54)
M.SEVERITY_OF={[M.ONE]='red',[M.DIFFERENT]='red',[M.MISSING]='red',[M.NO_SPARE]='yellow',[M.DIFFERENT_TARGETS]='yellow',[M.TARGETS_UNREADABLE]='yellow'}
M.SEVERITY_RANK={red=0,yellow=1}
M.PROTOCOLS={'wireguard','openvpn'}
M.KEYS={'lane','purpose','code','severity','country','protocol','detail_ru','detail_en','fix_ru','fix_en'}
local PROTOCOL_NAME={wireguard='WireGuard',openvpn='OpenVPN'}
-- ISO2 -> {Russian genitive for "серверы <...>", English}; lane_audit.py lists the same rows
M.COUNTRIES={UA={'Украины','Ukraine'},DE={'Германии','Germany'},NL={'Нидерландов','Netherlands'},
  PL={'Польши','Poland'},FR={'Франции','France'},GB={'Великобритании','United Kingdom'},
  US={'США','United States'},SE={'Швеции','Sweden'},FI={'Финляндии','Finland'},
  NO={'Норвегии','Norway'},DK={'Дании','Denmark'},CH={'Швейцарии','Switzerland'},
  AT={'Австрии','Austria'},BE={'Бельгии','Belgium'},IE={'Ирландии','Ireland'},
  IT={'Италии','Italy'},ES={'Испании','Spain'},PT={'Португалии','Portugal'},
  CZ={'Чехии','Czechia'},SK={'Словакии','Slovakia'},HU={'Венгрии','Hungary'},
  RO={'Румынии','Romania'},BG={'Болгарии','Bulgaria'},MD={'Молдовы','Moldova'},
  LT={'Литвы','Lithuania'},LV={'Латвии','Latvia'},EE={'Эстонии','Estonia'},
  GE={'Грузии','Georgia'},TR={'Турции','Turkey'},IL={'Израиля','Israel'},
  CA={'Канады','Canada'},JP={'Японии','Japan'},SG={'Сингапура','Singapore'}}
local UNKNOWN_RU,UNKNOWN_EN='той же страны','same-country'
local ONE_RU='Серверы {c} есть только на {p}: при отказе {p} выход уйдёт в другую страну.'
local ONE_EN='{c} servers exist only on {p}: if {p} fails, the exit moves to another country.'
local DIFFERENT_RU='У протоколов нет общей страны ({p}: {a}; {q}: {b}): при отказе {p} выход уйдёт в другую страну.'
local DIFFERENT_EN='The protocols share no country ({p}: {a}; {q}: {b}): if {p} fails, the exit moves to another country.'
local MISSING_RU='У полосы только один протокол ({p}): при его отказе запасного протокола нет.'
local MISSING_EN='The lane has only one protocol ({p}): if it fails there is no spare protocol.'
local NO_SPARE_RU='На {p} только один сервер: при его отказе запаса внутри протокола нет.'
local NO_SPARE_EN='{p} has only one server: if it fails there is no spare inside the protocol.'
local DIFFERENT_TARGETS_RU='Полосы {a} и {b} (WireGuard и OpenVPN) стоят рядом, но списки целей отличаются: это две полосы, переключения протокола между ними нет.'
local DIFFERENT_TARGETS_EN='Lanes {a} and {b} (WireGuard and OpenVPN) stand next to each other but their target lists differ: they are two lanes, there is no protocol switch between them.'
local TARGETS_UNREADABLE_RU='Список целей правила GL не читается: цели сравниваются по именам, туннели считаются разными полосами.'
local TARGETS_UNREADABLE_EN=[[GL's target list of the rule cannot be read: the targets are compared by name and the tunnels count as separate lanes.]]
local TARGETS_FIX_RU='В панели GL сделайте цели туннеля на {q} такими же, как у другого туннеля полосы (один и тот же список адресов), убедитесь, что список читается, затем «Проверить снова».'
local TARGETS_FIX_EN=[[In the GL panel give the tunnel on {q} the same targets as the other tunnel of the lane (the same address list), make sure the list is readable, then press 'Check again'.]]
local FIX_RU='В панели GL добавьте серверы {c} на {q}, лучше несколько, затем «Проверить снова».'
local FIX_EN="In the GL panel add {c} servers on {q}, preferably several, then press 'Check again'."

local function is_dict(v) return type(v)=='table' and v~=NULL and not canon.is_array(v) and not canon.is_float(v) and (canon.is_object(v) or next(v)~=nil) end
local function dict(v) if is_dict(v) then return v end;return {} end
local function list(v) if type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_object(v) then return v end;return {} end
local function int(v) if type(v)=='number' and v%1==0 and v>-1e15 and v<1e15 then return v end;return nil end
local function fill(template,fields) return (template:gsub('{(%a)}',function(k) return fields[k] end)) end
local function sorted(set) local out={};for k in pairs(set) do out[#out+1]=k end;table.sort(out);return out end

-- Russian genitive and English name for the texts; '' = the same (unknown) country, unlisted ISO2 = the code
local function names(country)
  if country=='' then return UNKNOWN_RU,UNKNOWN_EN end
  local row=M.COUNTRIES[country]
  if row then return row[1],row[2] end
  return 'страны '..country,country
end

-- upper-case ISO2 of a server endpoint, or '': the exact key first, then the host of host:port or [v6]:port
function M.country_of(endpoint,places)
  if type(endpoint)~='string' or endpoint=='' then return '' end
  places=dict(places)
  local keys={endpoint}
  local host,port=endpoint:match('^([^:%[%]]+):(%d+)$')
  if not host then
    host=endpoint:match('^%[([^%[%]]+)%]$')
    if not host then host,port=endpoint:match('^%[([^%[%]]+)%]:(%d+)$') end
  end
  if host and (port==nil or #port<=5) then keys[2]=host end
  for _,key in ipairs(keys) do
    local v=places[key]
    if type(v)=='string' and v:match('^[A-Za-z][A-Za-z]$') then return string.upper(v) end
  end
  return ''
end

local function finding(lane,purpose,code,country,protocol,detail_ru,detail_en)
  local ru,en=names(country);local q=PROTOCOL_NAME[protocol]
  return canon.object({lane=lane,purpose=purpose,code=code,severity=M.SEVERITY_OF[code],country=country,protocol=protocol,
    detail_ru=detail_ru,detail_en=detail_en,fix_ru=fill(FIX_RU,{c=ru,q=q}),fix_en=fill(FIX_EN,{c=en,q=q})})
end

local function target_finding(lane,purpose,code,protocol,detail_ru,detail_en)
  return canon.object({lane=lane,purpose=purpose,code=code,severity=M.SEVERITY_OF[code],country='',protocol=protocol,
    detail_ru=detail_ru,detail_en=detail_en,fix_ru=fill(TARGETS_FIX_RU,{q=PROTOCOL_NAME[protocol]}),fix_en=fill(TARGETS_FIX_EN,{q=PROTOCOL_NAME[protocol]})})
end

-- L2: findings about the targets of the lanes' rules (lane_audit.py _target_findings; never the addresses)
local function target_findings(view)
  local found,single={},{}
  for _,lane in ipairs(list(dict(view).lanes)) do
    local id=is_dict(lane) and int(lane.lane_id) or nil
    if id then
      local rule=dict(lane.rule);local purpose=type(lane.purpose)=='string' and lane.purpose or ''
      local names,seen={},{}
      for _,p in ipairs(list(lane.protocols)) do
        if is_dict(p) and PROTOCOL_NAME[p.protocol] and not seen[p.protocol] then
          local has=false
          for _,s in ipairs(list(p.servers)) do if is_dict(s) then has=true end end
          if has then seen[p.protocol]=true;names[#names+1]=p.protocol end
        end
      end
      if #names>0 then
        if rule.list=='unreadable' then found[#found+1]=target_finding(id,purpose,M.TARGETS_UNREADABLE,names[1],TARGETS_UNREADABLE_RU,TARGETS_UNREADABLE_EN) end
        if #names==1 and rule.list=='ok' and int(rule.slot)~=nil and type(rule.signature)=='string' then
          single[#single+1]={id,purpose,names[1],type(rule.kind)=='string' and rule.kind or '',rule.signature,rule.slot,rule.targets,rule.from_key}
        end
      end
    end
  end
  for i,x in ipairs(single) do
    for j=i+1,#single do
      local y=single[j]
      local first,second=x,y
      if not (x[6]<y[6]) then first,second=y,x end
      if first[3]~=second[3] and first[4]==second[4] and math.abs(x[6]-y[6])==1
         and type(first[7])=='string' and type(second[7])=='string' and first[7]~=second[7] and type(first[8])=='string' and first[8]==second[8] then
        local f={a=first[1],b=second[1]}
        found[#found+1]=target_finding(first[1],first[2],M.DIFFERENT_TARGETS,second[3],fill(DIFFERENT_TARGETS_RU,f),fill(DIFFERENT_TARGETS_EN,f))
      end
    end
  end
  return found
end

-- the completeness findings of every lane of a lanes view, sorted (never raises on junk input)
function M.audit(view,places)
  places=dict(places)
  local found={}
  for _,lane in ipairs(list(dict(view).lanes)) do
    local id=is_dict(lane) and int(lane.lane_id) or nil
    if id then
      local purpose=type(lane.purpose)=='string' and lane.purpose or ''
      local order,servers={},{}
      for _,p in ipairs(list(lane.protocols)) do
        local name=is_dict(p) and p.protocol or nil
        if type(name)=='string' and PROTOCOL_NAME[name] then
          local rows={}
          for _,s in ipairs(list(p.servers)) do if is_dict(s) then rows[#rows+1]=s end end
          if #rows>0 then
            if not servers[name] then servers[name]={};order[#order+1]=name end
            for _,s in ipairs(rows) do local l=servers[name];l[#l+1]=s end
          end
        end
      end
      local countries,known,complete,main={},{},{},{}
      for _,name in ipairs(order) do
        local located,set,full,first,current={},{},true,'',''
        for i,s in ipairs(servers[name]) do
          local c=M.country_of(s.endpoint,places)
          located[i]=c
          if c=='' then full=false else
            set[c]=true
            if first=='' then first=c end
            if current=='' and s.current==true then current=c end
          end
        end
        -- the protocol's own country: the current server's, else the first located one
        countries[name],known[name],complete[name]=located,set,full
        main[name]=(current~='' and current) or first
      end
      local function add(code,country,protocol,detail_ru,detail_en)
        found[#found+1]=finding(id,purpose,code,country,protocol,detail_ru,detail_en)
      end
      for _,name in ipairs(order) do
        if #servers[name]==1 then
          local f={p=PROTOCOL_NAME[name]}
          add(M.NO_SPARE,countries[name][1],name,fill(NO_SPARE_RU,f),fill(NO_SPARE_EN,f))
        end
      end
      if #order==1 then
        local name=order[1];local other=name=='wireguard' and 'openvpn' or 'wireguard';local f={p=PROTOCOL_NAME[name]}
        add(M.MISSING,main[name],other,fill(MISSING_RU,f),fill(MISSING_EN,f))
      elseif #order==2 then
        local a,b=order[1],order[2]
        local common=false
        for c in pairs(known[a]) do if known[b][c] then common=true end end
        if complete[a] and complete[b] and not common then
          local f={p=PROTOCOL_NAME[a],q=PROTOCOL_NAME[b],a=table.concat(sorted(known[a]),', '),b=table.concat(sorted(known[b]),', ')}
          add(M.DIFFERENT,main[a],b,fill(DIFFERENT_RU,f),fill(DIFFERENT_EN,f))
        else
          for _,pair in ipairs({{a,b},{b,a}}) do
            local x,y=pair[1],pair[2]
            if complete[y] then
              local only={}
              for c in pairs(known[x]) do if not known[y][c] then only[#only+1]=c end end
              table.sort(only)
              for _,c in ipairs(only) do
                local ru,en=names(c)
                add(M.ONE,c,y,fill(ONE_RU,{c=ru,p=PROTOCOL_NAME[x]}),fill(ONE_EN,{c=en,p=PROTOCOL_NAME[x]}))
              end
            end
          end
        end
      end
    end
  end
  for _,f in ipairs(target_findings(view)) do found[#found+1]=f end
  local keyed={}
  for i,f in ipairs(found) do keyed[i]={f=f,i=i} end
  table.sort(keyed,function(x,y)
    local a,b=x.f,y.f
    local sa,sb=M.SEVERITY_RANK[a.severity],M.SEVERITY_RANK[b.severity]
    if sa~=sb then return sa<sb end
    if a.lane~=b.lane then return a.lane<b.lane end
    if a.code~=b.code then return a.code<b.code end
    if a.country~=b.country then return a.country<b.country end
    if a.protocol~=b.protocol then return a.protocol<b.protocol end
    return x.i<y.i end)
  local out=canon.array({})
  for i,k in ipairs(keyed) do out[i]=k.f end
  return out
end

-- ---- the monitor's side (a12-18 part A): log once, events, Telegram, the wizard invitation (lane_audit.py: the same)
M.SEEN='lane-audit-seen.json'
M.STATE_OF={red='LANE-AUDIT-ERROR',yellow='LANE-AUDIT-UNAVAILABLE'}
local SOURCES={host=true,provider=true,rdap=true}
local TELEGRAM={ru={'HomenSAI Auto VPN: полоса {n} — {s}','Код {k}. {d}','Как устранить: {f}'},
  en={'HomenSAI Auto VPN: lane {n} — {s}','Code {k}. {d}','How to fix: {f}'}}
local SEVERITY_WORD={ru={red='красный: смена страны при отказе',yellow='жёлтый: нет запаса'},
  en={red='red: the country changes on a failure',yellow='yellow: no spare'}}
local function str(v) return type(v)=='string' end

-- endpoint -> upper-case ISO2 from the place fields of the lanes view (server_place: country with source host/provider/rdap)
function M.places_of(view)
  local out={}
  for _,lane in ipairs(list(dict(view).lanes)) do
    for _,p in ipairs(list(dict(lane).protocols)) do
      for _,s in ipairs(list(dict(p).servers)) do
        if is_dict(s) and str(s.endpoint) and s.endpoint~='' and str(s.country) and string.find(s.country,'^[A-Za-z][A-Za-z]$') and SOURCES[s.place or ''] then
          out[s.endpoint]=string.upper(s.country)
        end
      end
    end
  end
  return out
end

local function show(v) if v==nil or v==NULL then return 'None' end;if type(v)=='number' and v%1==0 then return string.format('%d',v) end;return tostring(v) end
function M.key(f) return show(f.lane)..':'..show(f.code)..':'..show(f.country)..':'..show(f.protocol) end

-- (the findings not in seen, the keys to remember); seen becomes exactly the current keys
function M.news(findings,seen)
  local old={}
  if canon.is_array(seen) or (type(seen)=='table' and seen~=NULL and not canon.is_object(seen)) then for _,k in ipairs(seen) do if str(k) then old[k]=true end end end
  local new,keys,have=canon.array({}),{},{}
  for _,f in ipairs(list(findings)) do
    if is_dict(f) then
      local k=M.key(f)
      if not have[k] then
        have[k]=true;keys[#keys+1]=k
        if not old[k] then new[#new+1]=f end
      end
    end
  end
  table.sort(keys)
  return new,canon.array(keys)
end

local function lane_name(f)
  local purpose=str(f.purpose) and f.purpose or ''
  return show(f.lane)..(purpose~='' and ' "'..purpose..'"' or '')
end

function M.log_line(f)
  return show(f.code)..': lane '..lane_name(f)..' '..show(f.severity)..', country '..((str(f.country) and f.country~='') and f.country or '?')..
    ', protocol '..(PROTOCOL_NAME[f.protocol or ''] or '?')..': '..show(f.detail_en)..' Fix: '..show(f.fix_en)
end

function M.events(new,now)
  local out=canon.array({})
  for _,f in ipairs(list(new)) do
    if is_dict(f) then out[#out+1]=canon.object({time=now,code=f.code,state=M.STATE_OF[f.severity or ''] or 'LANE-AUDIT-UNAVAILABLE',lane_id=f.lane}) end
  end
  return out
end

-- a12-54: the code as the database line (errdb.code_line); the bare code when the table is not on this machine.
local function code_line(code,lang)
  local ok,out=pcall(function() return require('errdb').code_line(code,lang) end)
  if ok then return out end
  return code
end

function M.telegram_text(f,lang)
  local function block(l)
    local t=TELEGRAM[l];local sev=SEVERITY_WORD[l][f.severity or ''] or ''
    if str(f['state_'..l]) and f['state_'..l]~='' then sev=f['state_'..l] end  -- a12-65 F1: lane_identity's own words
    return fill(t[1],{n=lane_name(f),s=sev})..'\n'..fill(t[2],{k=show(code_line(f.code,l)),d=show(f['detail_'..l])})..'\n'..fill(t[3],{f=show(f['fix_'..l])})
  end
  if lang=='ru' or lang=='en' then return block(lang) end
  return block('en')..'\n\n'..block('ru')
end

function M.invite(view)
  local ids,seen,n={},{},0
  for _,lane in ipairs(list(dict(view).lanes)) do
    if is_dict(lane) and int(lane.lane_id)~=nil then
      n=n+1
      for _,p in ipairs(list(lane.protocols)) do
        local tid=int(dict(p).tunnel_id)
        if tid~=nil and not seen[tid] then seen[tid]=true;ids[#ids+1]=tid end
      end
    end
  end
  if n<2 then return nil end
  table.sort(ids)
  local parts={};for i,v in ipairs(ids) do parts[i]=string.format('%d',v) end
  return canon.object({lanes=n,signature=table.concat(parts,',')})
end

return M
