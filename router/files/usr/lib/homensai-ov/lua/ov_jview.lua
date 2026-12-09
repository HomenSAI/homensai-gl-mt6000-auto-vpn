-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-119: the FULL journal by time (pure). Python twin: py/ov_jview.py (the reference: read its header). Shared cases:
-- tests/test_ov_journal119.py.   M.parse(line) M.select(lines,since,until,limit) M.period_s(name)
local M={}
M.PROBES={['VPN-OWN-664']=true,['VPN-OWN-673']=true,['VPN-OWN-665']=true,['VPN-OWN-290']=true,['VPN-OWN-109']=true,['VPN-OWN-114']=true,['VPN-OWN-124']=true}
M.MAX_LIMIT=2000
M.FIELDS_MAX=240
M.PERIODS={['6h']=6*3600,['1d']=86400,['3d']=3*86400,['7d']=7*86400,['10d']=10*86400}

function M.parse(line)
  if type(line)~='string' then return nil end
  line=line:gsub('[\r\n]+$','')
  local w,rest=line:match('^(%d+) (.*)$')
  if not w or #w<9 or #w>11 then return nil end
  local up,code,fields=rest:match('^(%d+%.?%d*) (VPN%-%u+%-%d+)(.*)$')
  if not up then return nil end
  if fields~='' then
    if fields:sub(1,1)~=' ' then return nil end
    fields=fields:sub(2)
  end
  return tonumber(w),code,fields:sub(1,M.FIELDS_MAX)
end

function M.select(lines,since,upto,limit)
  limit=math.floor(tonumber(limit) or 200)
  if limit<1 then limit=1 end
  if limit>M.MAX_LIMIT then limit=M.MAX_LIMIT end
  local parsed,oldest={},nil
  for _,ln in ipairs(lines) do
    local w,code,fields=M.parse(ln)
    if w then
      if oldest==nil or w<oldest then oldest=w end
      if (since==nil or w>=since) and (upto==nil or w<=upto) then parsed[#parsed+1]={w,code,fields} end
    end
  end
  local rows,run,stop={},nil,false
  for i=#parsed,1,-1 do
    local w,code,fields=parsed[i][1],parsed[i][2],parsed[i][3]
    if M.PROBES[code] then
      if run~=nil and run[2]==code then
        run[4]=run[4]+1;run[5]=w
      else
        if run~=nil then
          rows[#rows+1]=run
          if #rows>=limit then stop=true;run=nil;break end
        end
        run={w,code,fields,1,w}
      end
    else
      if run~=nil then
        rows[#rows+1]=run;run=nil
        if #rows>=limit then stop=true;break end
      end
      rows[#rows+1]={w,code,fields,1,w}
      if #rows>=limit then stop=true;break end
    end
  end
  if run~=nil then rows[#rows+1]=run end
  if #rows>limit then
    local cut={}
    for i=1,limit do cut[i]=rows[i] end
    rows=cut;stop=true
  end
  local more=nil
  if stop and #rows>0 then
    local lastold=rows[#rows][5]
    for _,r in ipairs(parsed) do
      if r[1]<lastold then more=lastold-1;break end
    end
  end
  local out={}
  for i,r in ipairs(rows) do out[i]={r[1],r[2],r[3],r[4]} end
  return {rows=out,oldest=oldest,more_before=more}
end

function M.period_s(name) return M.PERIODS[name] or M.PERIODS['6h'] end
return M
