-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- experiment_plan.lua: Lua twin of the planning half of experiment.py (R8, 2.1.0-alpha12): which of the 20 scientific
-- methods can run on this router now (availability), which validated save path writes each option (groups), whether
-- Auto must be off (needs_stop), the experiment arms (ours = the owner's exact values, science = the method's values),
-- the catalogue conflicts, the science curve and the power calculation (hours needed). Same catalogue
-- (experiment_methods.json, the single source), same rules and codes; parity is proven on the shared cases
-- router/tests/experiment_plan_cases.json (Python: test_experiment_plan.py, Lua: tests/lua/test_experiment_plan.lua).
-- The runner itself stays the single Python helper experiment_control.py (design note EXPERIMENT-PAGE-NOTE.md): the
-- settings are written only through the product's validated Python save paths. Pure functions, no I/O except load().
local M={}
M.WASHOUT=600.0
M.CATALOGUE='/usr/lib/homensai-vpn/experiment_methods.json'
M.SLIDER_KEYS={'slider_t','hmm_theta','hmm_dur_b','return_pg','recovery_primary_stable','recovery_rescue_stable','hmm_or_failures','turbo_beats'}
M.GROUP={failure_model='recovery',flap_model='recovery',recovery_primary_stable='recovery',recovery_return_policy='recovery',
  server_pick='response',server_pick_model='response',advisor_mode='advisor'}
M.STOP_OPTIONS={retry_backoff=true,parallel_recheck=true,auto_event_wake=true,flap_model=true,failure_model=true,
  recovery_primary_stable=true,recovery_return_policy=true}
M.OPTION_INVENTORY={flap_model='recovery_flap_model'}
M.ORDER={'detector','recovery','response','advisor'}

local NULL=nil
do local ok,cjson=pcall(require,'cjson');if ok then NULL=cjson.null end end
-- a JSON null of lua-cjson reads as nil here
local function v(x) if x==nil or (NULL~=nil and x==NULL) then return nil end;return x end
M.value=v

function M.load(path)
  local f=assert(io.open(path or M.CATALOGUE,'rb'));local text=f:read('*a');f:close()
  return require('cjson').decode(text)
end

function M.method(cat,id)
  for _,m in ipairs(cat.methods) do if m.id==id then return m end end
  return nil
end

function M.effective(settings,option) return v(settings[M.OPTION_INVENTORY[option] or option]) end
function M.save_kind(option) return M.GROUP[option] or 'detector' end

local function sorted_keys(t) local out={};for k in pairs(t) do out[#out+1]=k end;table.sort(out);return out end

-- {option=value} -> {{group, {option=value}}, ...} in the fixed order of experiment.groups
function M.groups(values)
  if values.slider_t~=nil then local copy={};for k,x in pairs(values) do copy[k]=x end;return {{'slider',copy}} end
  local out={}
  for _,g in ipairs(M.ORDER) do
    local part,any={},false
    for k,x in pairs(values) do if M.save_kind(k)==g then part[k]=x;any=true end end
    if any then out[#out+1]={g,part} end
  end
  return out
end

function M.needs_stop(values)
  if values.slider_t~=nil then return false end
  for k in pairs(values) do if M.STOP_OPTIONS[k] then return true end end
  return false
end

-- nil when the method can run now, else {code=, why={ru, en}}
function M.availability(m,settings)
  local off=v(m.unavailable)
  if off then return {code=off.code,why=off.why} end
  local req=v(m.requires)
  if req and v(settings[req.setting])~=req.value then return {code=req.code,why=req.why} end
  return nil
end

local function finite(x) return type(x)=='number' and x==x and x~=math.huge and x~=-math.huge end
-- Python round(): half to even (the curve snaps numeric values with it)
local function round_even(x)
  local f=math.floor(x);local d=x-f
  if d>0.5 then return f+1 elseif d<0.5 then return f end
  return (f%2==0) and f or f+1
end
local function round1(x) return round_even(x*10)/10 end

function M.curve_values(cat,t)
  local comps=cat.curve.components;local n=#comps;local values,methods={},{}
  if not finite(t) or t<0 or t>1 then return nil,nil,'EXPERIMENT-CURVE-RANGE' end
  for i,c in ipairs(comps) do
    local u=math.min(1.0,math.max(0.0,(t-(i-1)/n)*n))
    if u>=0.5-1e-9 then
      if c.type=='numeric' then
        local raw=c.from+(c.to-c.from)*(u-0.5)/0.5
        local q=round_even(raw/c.step)*c.step
        values[c.option]=q>=0 and math.floor(q) or -math.floor(-q)
      else values[c.option]=c.value end
      methods[#methods+1]=c.method
    end
  end
  return values,methods
end

function M.washout_for(m)
  local s=v(m.settings)
  if s and s.flap_model~=nil then return 1800.0 end
  return M.WASHOUT
end

-- spec {method=id} or {curve=t} -> arms table, or nil, code
function M.arms(cat,spec,settings)
  local values,ids,design,primary,secondary,effect,detector,inverse
  if spec.method~=nil then
    local m=M.method(cat,spec.method)
    if not m then return nil,'EXPERIMENT-METHOD-UNKNOWN' end
    local off=M.availability(m,settings)
    if off then return nil,off.code end
    values={};for k,x in pairs(v(m.settings) or {}) do values[k]=x end
    ids={m.id};design=m.design;primary=m.primary;secondary={}
    for i,x in ipairs(v(m.secondary) or {}) do secondary[i]=x end
    effect=m.effect;detector=v(m.detector);inverse=v(m.inverse)
  else
    local methods,code
    values,methods,code=M.curve_values(cat,spec.curve)
    if not values then return nil,code end
    if next(values)==nil then return nil,'EXPERIMENT-CURVE-ZERO' end
    ids=methods;design='crossover';primary='departures';secondary={'unnecessary','reserve_share','probe_load','return_s'}
    effect=math.huge
    for _,id in ipairs(ids) do effect=math.min(effect,M.method(cat,id).effect) end
    detector=values.failure_model and {type='hmm',model=values.failure_model} or nil
  end
  local ours,ours_keys={},{}
  if values.slider_t~=nil then
    for _,k in ipairs(M.SLIDER_KEYS) do ours[k]=v(settings[k]);ours_keys[#ours_keys+1]=k end
  else
    for _,k in ipairs(sorted_keys(values)) do ours[k]=M.effective(settings,k);ours_keys[#ours_keys+1]=k end
  end
  -- a12-65 (D1/D3): the owner already runs the method's values -> compare with the method's 'inverse' values, if any
  local inverted=false
  if design~='shadow' then
    local same=true
    for k,x in pairs(values) do if M.effective(settings,k)~=x then same=false end end
    if same then
      local inv_same=true
      if type(inverse)=='table' then for k,x in pairs(inverse) do if M.effective(settings,k)~=x then inv_same=false end end end
      if type(inverse)~='table' or inv_same then return nil,'EXPERIMENT-NO-DIFFERENCE' end
      values={};for k,x in pairs(inverse) do values[k]=x end;inverted=true
    end
  end
  local washout=0.0
  if design~='shadow' then for _,id in ipairs(ids) do washout=math.max(washout,M.washout_for(M.method(cat,id))) end end
  return {methods=ids,design=design,primary=primary,secondary=secondary,effect=effect,ours=ours,ours_keys=ours_keys,
    science=values,inverted=inverted,detector=detector,stop=M.needs_stop(values),washout=washout}
end

function M.conflicts(cat,science,settings)
  for _,rule in ipairs(cat.conflicts or {}) do
    local hit
    if v(rule.when_keys) then
      hit=false;for _,k in ipairs(rule.when_keys) do if science[k]~=nil then hit=true end end
    else
      hit=true;for k,x in pairs(rule.when) do if science[k]~=x then hit=false end end
    end
    if hit then
      local value=v(settings[rule.and_setting])
      if rule.and_value~=nil then
        if value==rule.and_value then return rule.code end
      elseif value~=nil and value~=false and value~=0 and value~='0' and value~='' then return rule.code end
    end
  end
  return nil
end

-- inverse of the standard normal CDF: Wichura AS241 (PPND16), the algorithm of Python's statistics.NormalDist.inv_cdf
function M.zq(p)
  local q=p-0.5;local r,num,den,x
  if math.abs(q)<=0.425 then
    r=0.180625-q*q
    num=(((((((2.5090809287301226727e+3*r+3.3430575583588128105e+4)*r+6.7265770927008700853e+4)*r+
      4.5921953931549871457e+4)*r+1.3731693765509461125e+4)*r+1.9715909503065514427e+3)*r+
      1.3314166789178437745e+2)*r+3.3871328727963666080e+0)*q
    den=(((((((5.2264952788528545610e+3*r+2.8729085735721942674e+4)*r+3.9307895800092710610e+4)*r+
      2.1213794301586595867e+4)*r+5.3941960214247511077e+3)*r+6.8718700749205790830e+2)*r+
      4.2313330701600911252e+1)*r+1.0)
    return num/den
  end
  r=q<=0 and p or 1.0-p
  r=math.sqrt(-math.log(r))
  if r<=5.0 then
    r=r-1.6
    num=(((((((7.7454501427834140764e-4*r+2.2723844989269184583e-2)*r+2.4178072517745061177e-1)*r+
      1.2704582524523683826e+0)*r+3.6478483247632045981e+0)*r+5.7694972214606914055e+0)*r+
      4.6303378461565452959e+0)*r+1.4234371107496835773e+0)
    den=(((((((1.0507500716444168432e-9*r+5.4759380849953449460e-4)*r+1.5198666563616457197e-2)*r+
      1.4810397642748007459e-1)*r+6.8976733498510000455e-1)*r+1.6763848301838038494e+0)*r+
      2.0531916266377588219e+0)*r+1.0)
  else
    r=r-5.0
    num=(((((((2.0103343992922881326e-7*r+2.7115555687434875782e-5)*r+1.2426609473880784386e-3)*r+
      2.6532189526576123093e-2)*r+2.9656057182850489123e-1)*r+1.7848265399172913358e+0)*r+
      5.4637849111641143699e+0)*r+6.6579046435011037772e+0)
    den=(((((((2.0442631033899397856e-15*r+1.4215117583164458887e-7)*r+1.8463183175100546818e-5)*r+
      7.8686913114561325910e-4)*r+1.4875361290850614852e-2)*r+1.3692988092273580531e-1)*r+
      5.9983220655588793769e-1)*r+1.0)
  end
  x=num/den
  if q<0 then x=-x end
  return x
end

local function metric_rate(metric,base)
  if metric=='false_rate' then return base.transients_per_day/24.0 end
  if metric=='departures' then return base.departures_per_day/24.0 end
  if metric=='unnecessary' then return base.unnecessary_per_day/24.0 end
  if metric=='probe_load' then return base.probes_per_hour end
  return nil
end

-- the catalogue priors, or the router's own journal (>= 3 days): experiment.baseline
function M.baseline(cat,journal)
  local base={};for k,x in pairs(cat.baseline_prior) do base[k]=x end
  if type(journal)=='table' and type(journal.days)=='number' and journal.days%1==0 and journal.days>=3 then
    local days=journal.days;local pair=v(journal.pair) or {}
    local outages=0
    for _,t in pairs(v(journal.tunnels) or {}) do if type(t)=='table' then outages=outages+(v(t.outages) or 0) end end
    if outages>0 then base.outages_per_day=outages/days end
    if v(pair.switches) and pair.switches~=0 then base.departures_per_day=pair.switches/days end
    if v(pair.unnecessary) and pair.unnecessary~=0 then base.unnecessary_per_day=pair.unnecessary/days end
    base.source='router';base.days=days
  end
  return base
end

function M.hours_needed(cat,m,base,period)
  period=period or 3600.0
  local alpha=cat.alpha or 0.05;local power=cat.power or 0.8
  local za=M.zq(1-alpha/2);local zb=M.zq(power);local z2=(za+zb)^2
  local effect=m.effect;local metric=m.primary;local shadow=m.design=='shadow'
  local outage_h=base.outages_per_day/24.0
  local arm
  if metric=='probe_load' then
    arm=2*z2*base.probes_cv^2/effect^2*period/3600.0
  elseif metric=='false_rate' or metric=='departures' or metric=='unnecessary' then
    local l0=metric_rate(metric,base);local l1=l0*(1-effect)
    arm=z2*(l0+l1)/(l0-l1)^2
  elseif metric=='delay' then
    local n=2*z2*base.delay_sd_s^2/(effect*base.delay_mean_s)^2
    if shadow then n=n*(1-base.pair_correlation) end
    arm=n/outage_h
  elseif metric=='return_s' then
    local n=2*z2*base.return_sd_s^2/(effect*base.return_mean_s)^2
    arm=n/(base.departures_per_day/24.0)
  elseif metric=='missed' then
    local p0=0.1;local p1=p0*(1-effect);local pb=(p0+p1)/2
    local n=(za*math.sqrt(2*pb*(1-pb))+zb*math.sqrt(p0*(1-p0)+p1*(1-p1)))^2/(p0-p1)^2
    arm=n/outage_h
  else
    local l0=base.departures_per_day/24.0;local l1=l0*(1-effect)
    arm=z2*(l0+l1)/(l0-l1)^2
  end
  local total
  if shadow then total=arm else
    local wash=math.min(M.washout_for(m),period/3)
    total=2*arm/(1-wash/period)
  end
  return {hours=math.max(1.0,round1(total)),metric=metric,effect=effect,alpha=alpha,power=power,design=m.design,
    baseline=base.source or 'prior'}
end

return M
