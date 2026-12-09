-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 wear: the FLASH WEAR INDICATOR (pure). Python twin: py/ov_wear.py (the reference: read its header - the UBI
-- counters, the estimate against flash_rated_cycles, the thresholds, the daily record). Shared cases: tests/test_ov_wear111.py +
-- tests/ov_driver_wear111.lua.
--   M.parse_detail(text) M.num(text) M.rated(v) M.view(detail,sysv,rated,ts) M.level(pct) M.notes(said,v) M.day_add(days,date,mx,mean)
--   M.day_delta(days)
local M={}
M.DEBUG='/sys/kernel/debug/ubi/ubi0/detailed_erase_block_info'
M.SYS='/sys/class/ubi/ubi0'
M.SYS_KEYS={'max_ec','total_eraseblocks','bad_peb_count','reserved_for_bad'}
M.RATED={1000,1000000,30000}
M.EVERY=3600
M.WARN=70
M.CRIT=90
M.HOME=50
M.FILE='flash-wear.json'
M.SAID='flash-wear-said.json'
M.DAYS=8
M.VIEW={'max_ec','mean_ec','min_ec','n','bad','reserved','rated','pct_max','pct_mean','src','ts'}
local function isint(v) return type(v)=='number' and v==math.floor(v) end
function M.round1(x) return math.floor(x*10+0.5)/10 end
function M.num(text)
  if type(text)~='string' then return nil end
  local s=string.match(text,'^%s*(.-)%s*$')
  if string.match(s,'^%-?%d+$') then return tonumber(s) end
  return nil
end
function M.rated(v)
  if type(v)=='number' and v==math.floor(v) and v>=M.RATED[1] and v<=M.RATED[2] then return v end
  return M.RATED[3]
end
function M.parse_detail(text)
  local n,tot,mn,mx=0,0,nil,nil
  for line in string.gmatch((text or '')..'\n','([^\n]*)\n') do
    local a,b=string.match(line,'^%s*(%S+)%s+(%S+)')
    if a and string.match(a,'^%d+$') and string.match(b,'^%-?%d+$') then
      local ec=tonumber(b)
      if ec>=0 then
        n=n+1;tot=tot+ec
        if mn==nil or ec<mn then mn=ec end
        if mx==nil or ec>mx then mx=ec end
      end
    end
  end
  if n==0 then return nil end
  return {n=n,mean=M.round1(tot/n),min=mn,max=mx}
end
function M.view(detail,sysv,rated_cycles,ts)
  sysv=type(sysv)=='table' and sysv or {}
  local r=M.rated(rated_cycles)
  local out={src=nil,ts=ts,rated=r}
  local mx=(type(detail)=='table') and detail.max or sysv.max_ec
  if not isint(mx) or mx<0 then return out end
  local mean=(type(detail)=='table') and detail.mean or nil
  out.max_ec=mx;out.src=(type(detail)=='table') and 'debugfs' or 'sysfs';out.pct_max=M.round1(mx*100/r)
  if mean~=nil then out.mean_ec=mean;out.pct_mean=M.round1(mean*100/r) end
  if type(detail)=='table' then out.min_ec=detail.min;out.n=detail.n
  elseif isint(sysv.total_eraseblocks) then out.n=sysv.total_eraseblocks end
  if isint(sysv.bad_peb_count) then out.bad=sysv.bad_peb_count end
  if isint(sysv.reserved_for_bad) then out.reserved=sysv.reserved_for_bad end
  return out
end
function M.level(pct)
  if type(pct)~='number' then return 0 end
  if pct>=M.CRIT then return M.CRIT end
  if pct>=M.WARN then return M.WARN end
  return 0
end
function M.clean_said(said)
  local s=type(said)=='table' and said or {}
  local lv=(s.lv==0 or s.lv==M.WARN or s.lv==M.CRIT) and s.lv or 0
  local bad=(isint(s.bad) and s.bad>=0) and s.bad or nil
  return {lv=lv,bad=bad}
end
function M.notes(said,v)
  local s=M.clean_said(said)
  local out={}
  if type(v)~='table' or v.src==nil then return out,s end
  local lv=M.level(v.pct_max)
  if lv>s.lv then
    out[#out+1]={(lv==M.CRIT) and 'OWN-FLASH-WEAR-CRITICAL' or 'OWN-FLASH-WEAR',
      {{'pct',v.pct_max},{'pct_mean',v.pct_mean},{'max_ec',v.max_ec},{'rated',v.rated},{'reason',string.format('%d',lv)}}}
  end
  s.lv=lv
  local b=v.bad
  if isint(b) then
    if s.bad~=nil and b>s.bad then
      out[#out+1]={'OWN-FLASH-BAD-BLOCKS',{{'bad',b},{'was',s.bad},{'reserved',v.reserved},{'reason','grew'}}}
    end
    s.bad=b
  end
  return out,s
end
function M.day_add(days,date,mx,mean)
  local ds={}
  for _,d in ipairs(days or {}) do if type(d)=='table' and type(d[1])=='string' and #d>=2 then ds[#ds+1]=d end end
  if type(date)~='string' or not isint(mx) or (#ds>0 and ds[#ds][1]>=date) then return ds,nil end
  ds[#ds+1]={date,mx,mean}
  while #ds>M.DAYS do table.remove(ds,1) end
  local rec={d=date,max_ec=mx}
  if mean~=nil then rec.mean_ec=mean end
  return ds,rec
end
function M.day_delta(days)
  local ds={}
  for _,d in ipairs(days or {}) do if type(d)=='table' and #d>=2 then ds[#ds+1]=d end end
  if #ds<2 then return {} end
  local a,b=ds[#ds-1],ds[#ds]
  local out={day=a[1]}
  if isint(a[2]) and isint(b[2]) then out.day_max=b[2]-a[2] end
  if type(a[3])=='number' and type(b[3])=='number' then out.day_mean=M.round1(b[3]-a[3]) end
  return out
end
return M
