-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-119: the FULL journal by time (pure). Python twin: py/ov_jview.py (the reference: read its header). Shared cases:
-- tests/test_ov_journal119.py, test_ov_core137.py.   M.parse(line) M.select(lines,since,until,limit,before,key) M.line_key M.cursor_wall M.period_s(name)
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

-- a13-137 (O7 / C15 / S3): the stable id of a line and the cursor (see py line_key / cursor_wall / select)
function M.line_key(raw,key)
  if type(raw)~='string' then return nil end
  raw=raw:gsub('[\r\n]+$','')
  local w,up=raw:match('^(%d+) (%d+%.?%d*) VPN%-%u+%-%d+')
  if not w or #w<9 or #w>11 then return nil end
  if key=='up' then return up end
  return w..'|'..up
end

function M.cursor_wall(before)
  if type(before)~='string' then return nil end
  local w=before:match('^(%d+)|')
  if not w or #w<9 or #w>11 then return nil end
  return tonumber(w)
end

function M.select(lines,since,upto,limit,before,key)
  limit=math.floor(tonumber(limit) or 200)
  if limit<1 then limit=1 end
  if limit>M.MAX_LIMIT then limit=M.MAX_LIMIT end
  key=(key=='up') and 'up' or 'wup'
  local bid,bw=nil,nil
  if type(before)=='string' and before:find('|',1,true) then
    bid=before:sub(before:find('|',1,true)+1)
    bw=M.cursor_wall(before)
  end
  local all,oldest,seen,cut={},nil,{},nil
  for _,ln in ipairs(lines) do
    local w,code,fields=M.parse(ln)
    if w then
      local k=M.line_key(ln,key)
      seen[k]=(seen[k] or -1)+1
      local lid=k..'#'..seen[k]
      if oldest==nil or w<oldest then oldest=w end
      if bid~=nil and lid==bid then cut=#all end
      all[#all+1]={w,code,fields,lid}
    end
  end
  if bid~=nil then
    local keep={}
    if cut~=nil then
      for i=1,cut do keep[i]=all[i] end
      all=keep
    elseif bw~=nil then
      for _,r in ipairs(all) do if r[1]<bw then keep[#keep+1]=r end end
      all=keep
    end
  end
  local parsed={}
  for _,r in ipairs(all) do
    if (since==nil or r[1]>=since) and (upto==nil or r[1]<=upto) then parsed[#parsed+1]=r end
  end
  local rows,run,stop={},nil,false
  for i=#parsed,1,-1 do
    local w,code,fields,lid=parsed[i][1],parsed[i][2],parsed[i][3],parsed[i][4]
    if M.PROBES[code] then
      if run~=nil and run[2]==code then
        run[4]=run[4]+1;run[5]=w;run[7]=i
      else
        if run~=nil then
          rows[#rows+1]=run
          if #rows>=limit then stop=true;run=nil;break end
        end
        run={w,code,fields,1,w,lid,i}
      end
    else
      if run~=nil then
        rows[#rows+1]=run;run=nil
        if #rows>=limit then stop=true;break end
      end
      rows[#rows+1]={w,code,fields,1,w,lid,i}
      if #rows>=limit then stop=true;break end
    end
  end
  if run~=nil then rows[#rows+1]=run end
  if #rows>limit then
    local cut2={}
    for i=1,limit do cut2[i]=rows[i] end
    rows=cut2;stop=true
  end
  local more,cur=nil,nil
  if stop and #rows>0 then
    local lastold=rows[#rows][5]
    for _,r in ipairs(parsed) do
      if r[1]<lastold then more=lastold-1;break end
    end
    local last=rows[#rows][7]
    if last>1 then cur=string.format('%d|%s',parsed[last][1],parsed[last][4]) end
  end
  local out={}
  for i,r in ipairs(rows) do out[i]={r[1],r[2],r[3],r[4],r[6]} end
  return {rows=out,oldest=oldest,more_before=more,cursor=cur}
end

function M.period_s(name) return M.PERIODS[name] or M.PERIODS['6h'] end
return M
