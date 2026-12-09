-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- ext2_lib.lua: small shared helpers of the «Внешние причины» G2 group modules (ext_gl, ext_router, ext_uplink, ext_provider2;
-- a12-70, contract the internal design notes). Pure, no I/O. Python twin: ext2_lib.py.
-- Rings are plain arrays capped at a constant (push drops the oldest). Findings carry ints and strings only.
local canon=require('canon')
local M={}
local NULL=canon.null
M.CONFIDENCE={'low','medium','high'}
M.AREA='VPN-EXT-';M.NUMERIC='005-016-'

function M.num(x)
  if type(x)~='number' then x=canon.number(x) end
  if type(x)~='number' or x~=x or x==math.huge or x==-math.huge then return nil end
  return math.floor(x)
end
function M.obj(x) if type(x)=='table' and x~=NULL then return x end return {} end
function M.list(x) if type(x)=='table' and x~=NULL and (canon.is_array(x) or (#x>0)) then return x end return nil end
function M.str(x) if type(x)=='string' then return x end return nil end

function M.push(ring,item,cap)
  ring[#ring+1]=item
  while #ring>cap do table.remove(ring,1) end
end

function M.fill(text,evidence)
  local keys={}
  for k in pairs(evidence) do keys[#keys+1]=k end
  table.sort(keys)
  for _,k in ipairs(keys) do
    local v=evidence[k]
    local s=(v==nil or v==NULL) and '-' or (type(v)=='number' and string.format('%d',v) or tostring(v))
    text=string.gsub(text,'{'..k..'}',(string.gsub(s,'%%','%%%%')))
  end
  return text
end

-- {{time, code}} of status.events newer than state.seen, oldest first
function M.new_codes(state,status,cap)
  cap=cap or 300
  local out={};local seen=M.num(state.seen) or 0;local top=seen
  local events=M.list(M.obj(status).events)
  if not events then return out end
  local first=math.max(1,#events-cap+1)
  for i=first,#events do
    local e=events[i]
    if type(e)=='table' and e~=NULL then
      local t=M.num(e.time);local code=e.code
      if t~=nil and type(code)=='string' and t>seen then
        out[#out+1]={t,code}
        if t>top then top=t end
      end
    end
  end
  state.seen=top
  return out
end

function M.delta(state,key,total)
  total=M.num(total)
  if total==nil then return 0 end
  local last=M.num(state[key]);state[key]=total
  if last==nil or total<last then return 0 end
  return total-last
end

function M.lower_median(values)
  if #values==0 then return nil end
  local v={};for i,x in ipairs(values) do v[i]=x end
  table.sort(v)
  return v[math.floor((#v-1)/2)+1]
end

local function nullify(t) local o=canon.object({});for k,v in pairs(t) do o[k]=v end;return o end

-- evidence: a table whose absent values are given as NULL
function M.finding(group,codes,alias,confidence,since,subject,evidence,servers,texts)
  local c=codes[alias];local t=texts[alias]
  local list=canon.array({})
  for i=1,math.min(#(servers or {}),8) do list[i]=servers[i] end
  return canon.object({group=group,pattern=alias,code=alias,db=c[1],numeric=c[2],confidence=M.CONFIDENCE[confidence+1],
    since=since,subject=subject==nil and NULL or subject,evidence=nullify(evidence),servers=list,
    explain=canon.object({ru=M.fill(t[1],evidence),en=M.fill(t[2],evidence)}),
    advice=canon.object({ru=M.fill(t[3],evidence),en=M.fill(t[4],evidence)})})
end

function M.make_codes(tbl)
  local out={}
  for alias,row in pairs(tbl) do out[alias]={M.AREA..row[1],M.NUMERIC..row[1],row[2],row[3]} end
  return out
end

function M.near(t,times,grace)
  for _,o in ipairs(times) do if math.abs(t-o)<=grace then return true end end
  return false
end

function M.nz(v) if v==nil then return NULL end return v end

return M
