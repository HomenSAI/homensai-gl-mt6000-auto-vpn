-- Shared replay of the R31 plain lanes cases (plain_lanes_cases.json, plain_killswitch_cases.json): one case = one call
-- of a twin function; Python results are the expectation. Multiple returns are compared as one JSON array.
local canon=require('canon')
local NULL=canon.null
local NL=string.char(10)
local R={}

local function read_file(p) local f=assert(io.open(p,'rb'));local s=f:read('*a');f:close();return s end
function R.load(path) return canon.decode(read_file(path)) end

local MULTI={build=true,build_lane=true,norm_ctx=true,dhcp_unpinned=true}  -- (value, err) pairs in both twins

local function plain(v) if v==NULL then return nil end;return v end

local function resolve(v,m,mods,default)
  if type(v)=='string' then
    if v=='$M' then return m end
    if v=='$ML' then return m.lanes end
    if string.sub(v,1,2)=='$P' then return m.lanes[tonumber(string.sub(v,3))+1] end
    return v
  end
  if type(v)=='table' and canon.is_object(v) then
    if v['$call']~=nil then
      local args=v.args;local out={}
      for i=1,#args do out[i]=resolve(args[i],m,mods,default) end
      return mods[default][v['$call']](unpack(out,1,#args))
    end
    local o={}
    for k,x in pairs(v) do o[k]=resolve(x,m,mods,default) end
    return canon.object(o)
  end
  if type(v)=='table' and canon.is_array(v) then
    local o={}
    for i=1,#v do o[i]=resolve(v[i],m,mods,default) end
    return canon.array(o)
  end
  return v
end

local function enc(v) if v==nil then return canon.encode(NULL) end;return canon.encode(v) end

function R.replay(cases,mods,default,multi)
  local PL=mods.PL
  local built={}
  for _,c in ipairs(cases.cases) do
    local m=nil
    if c.model~=NULL then
      m=built[c.model]
      if m==nil then
        local d=cases.models[c.model]
        local err
        m,err=PL.build(d.lanes,d.servers,d.ctx)
        if m==nil then error(c.name..': model '..c.model..' did not build: '..enc(err),0) end
        built[c.model]=m
      end
    end
    local args={}
    for i=1,#c.args do args[i]=plain(resolve(c.args[i],m,mods,default)) end
    local fn=mods[default][c.fn]
    if fn==nil then error('no function '..c.fn,0) end
    local got
    if MULTI[c.fn] or (multi and multi[c.fn]) then
      local a,b=fn(unpack(args,1,#c.args))
      got=canon.array({a==nil and NULL or a,b==nil and NULL or b})
    else
      got=fn(unpack(args,1,#c.args))
    end
    local x,y=enc(got),enc(c.expect)
    if x~=y then error(c.name..NL..'  got    '..x..NL..'  expect '..y,0) end
  end
end

return R
