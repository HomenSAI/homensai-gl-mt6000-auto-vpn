-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module: the transaction journal and its rollback plan (pure). Python twin: py/ov_journal.py (the reference;
-- read its header). Phases APPLYING -> COMMITTED | ROLLING-BACK -> ROLLED-BACK | ROLLBACK-INCOMPLETE; steps strictly in
-- order; rollback = undo of the done steps in reverse (the failed step's own undo first, may_fail); on_boot after a power
-- cut: kernel objects are RAM-only, only a GL hand-off changed flash. line(): code first, then named key=value fields.
local codes=require('ov_codes')
local M={}
M.SCHEMA=1

local function C(key) return codes.code(key) end
local function copy(j) local k={};for a,b in pairs(j) do k[a]=b end;return k end
local function int(v) return type(v)=='number' and v==math.floor(v) end

function M.begin(plan,boot,t0,kind)
  return {schema=M.SCHEMA,boot=boot,t0=t0,phase='APPLYING',total=#plan.steps,done=0,failed=nil,kind=kind or 'apply'}
end

local PHASES={APPLYING=true,COMMITTED=true,['ROLLING-BACK']=true,['ROLLED-BACK']=true,['ROLLBACK-INCOMPLETE']=true}
function M.valid(j)
  return type(j)=='table' and j.schema==M.SCHEMA and int(j.total) and int(j.done) and j.done>=0 and j.done<=j.total
    and PHASES[j.phase]==true
    and (j.failed==nil or (int(j.failed) and j.failed>=j.done+1 and j.failed<=j.total))  -- Nano D6
end

function M.step_done(j,n)
  if not M.valid(j) or j.phase~='APPLYING' or n~=j.done+1 or n>j.total then return j,C('OWN-JOURNAL-BAD') end
  local k=copy(j);k.done=n
  return k,C('OWN-JOURNAL-STEP')
end

function M.step_failed(j,n)
  if not M.valid(j) or j.phase~='APPLYING' or n~=j.done+1 then return j,C('OWN-JOURNAL-BAD') end
  local k=copy(j);k.phase='ROLLING-BACK';k.failed=n
  return k,C('OWN-JOURNAL-FAILED')
end

function M.commit(j)
  if not M.valid(j) or j.phase~='APPLYING' or j.done~=j.total then return j,C('OWN-JOURNAL-BAD') end
  local k=copy(j);k.phase='COMMITTED'
  return k,C('OWN-JOURNAL-COMMITTED')
end

function M.rolled_back(j,ok)
  if not M.valid(j) or j.phase~='ROLLING-BACK' then return j,C('OWN-JOURNAL-BAD') end
  local k=copy(j)
  k.phase=ok and 'ROLLED-BACK' or 'ROLLBACK-INCOMPLETE'
  if j.kind=='gl-restore' then return k,C('OWN-GL-RESTORE-STUCK') end  -- Nano D2: never «clean» after a GL restore failed
  return k,ok and C('OWN-JOURNAL-ROLLED-BACK') or C('OWN-JOURNAL-ROLLBACK-INCOMPLETE')
end

function M.rollback(plan,j)
  local out={}
  if not M.valid(j) then return out end
  local steps=plan.steps
  local order={}
  if int(j.failed) and j.failed>=1 and j.failed<=#steps then order[#order+1]={j.failed,true} end
  for n=math.min(j.done,#steps),1,-1 do order[#order+1]={n,false} end
  for _,o in ipairs(order) do
    local s=steps[o[1]]
    if s.irreversible then break end
    if s.kind=='cmd' and type(s.undo)=='table' then
      local argv={};for i,a in ipairs(s.undo.argv) do argv[i]=a end
      out[#out+1]={n=o[1],argv=argv,stdin=s.undo.stdin,may_fail=o[2],only_if_applied=(o[2] and s.undo.blind==false) or nil}
    end
  end
  return out
end

function M.rollback_complete(plan,j)
  if not M.valid(j) then return false end
  local upto=math.min(j.done,#plan.steps)
  if int(j.failed) and j.failed>=1 and j.failed<=#plan.steps and j.failed>upto then upto=j.failed end
  for n=1,upto do if plan.steps[n].irreversible then return false end end
  return true
end

function M.on_boot(j,boot)
  if j==nil then return {code=C('OWN-PLAN-NOOP'),action='none'} end
  if not M.valid(j) then return {code=C('OWN-JOURNAL-BAD'),action='gl-restore'} end
  if j.boot==boot then
    -- the process died mid-plan in this boot: read the live kernel and build again (finishes either way, never give up)
    if j.phase=='APPLYING' or j.phase=='ROLLING-BACK' then return {code=C('OWN-PROCESS-RESTART'),action='resume'} end
    return {code=C('OWN-PLAN-NOOP'),action='none'}
  end
  if j.phase=='APPLYING' or j.phase=='ROLLING-BACK' then
    return {code=C('OWN-INTERRUPTED'),action=j.kind=='gl-off' and 'gl-revert' or 'replan'}
  end
  if j.phase=='ROLLBACK-INCOMPLETE' then return {code=C('OWN-JOURNAL-ROLLBACK-INCOMPLETE'),action='gl-restore'} end
  return {code=C('OWN-PLAN-NOOP'),action='replan'}
end

-- fields: list of {name, value}; values: unsafe characters -> '_', at most 96; an unknown code raises
function M.line(code,fields)
  if not codes.CODES[code] then error('VPN-OWN unknown code '..tostring(code),2) end
  local parts={code}
  for _,f in ipairs(fields or {}) do
    local name,value=f[1],f[2]
    if type(name)~='string' or #name<1 or #name>24 or not string.find(name,'^[a-z_]+$') then error('bad field name',2) end
    local v
    if value==nil then v='-'
    elseif value==true then v='true'
    elseif value==false then v='false'
    elseif int(value) then v=(value>=2^31 or value<-2^31) and string.format('%.0f',value) or string.format('%d',value)  -- Fable FR73 #6: LNUM int32
    elseif type(value)=='number' then v=value~=value and 'nan' or string.format('%.14g',value)  -- O21: the py twin writes '%.14g' too
    else v=string.sub(string.gsub(tostring(value),'[^A-Za-z0-9_.:/@+=,-]','_'),1,96) end
    parts[#parts+1]=name..'='..v
  end
  return table.concat(parts,' ')
end
return M
