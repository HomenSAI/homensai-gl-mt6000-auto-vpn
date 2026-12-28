-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a13-158 neuro: the records and the brain on the USB stick. Python twin: py/ov_neurostick.py (the reference: read its header).
--   M.step(app,now)  the daemon, every tick   M.put(app)  the process `neuro-put`   M.mount_of(text,base)
local N=require('ov_neuro')
local D=require('ov_neurod')
local UB=require('ov_usb')
local E=require('ov_exec')
local json=require('cjson')
local M={}
M.PUT_EVERY,M.PUT_SOON,M.PUT_BYTES=600,60,32*1024
M.BATCH,M.ACK,M.PID='neuro/batch.json','neuro/ack.json','neuro/put.pid'
M.SUB,M.FILE,M.FILE_SIZE,M.FILES='neuro','neuro.jsonl',8*1024*1024,12
M.FREE_MB,M.SALT=200,'neuro-salt'
local floor=math.floor
local function nul(v) if v==nil then return json.null end return v end
local function obj(v) if type(v)=='table' then return v end return {} end
local function usb_file(app) return obj(E.read_json(app:r('usb.json'))) end

local function step(app,m,now)
  local p=m.put
  if not p then p={n=0,wait=false,at=now-M.PUT_EVERY+M.PUT_SOON};m.put=p
    local b=E.read_json(app:r(M.BATCH))  -- a batch the last daemon could not hand over goes again (see py)
    if type(b)=='table' and type(b.text)=='string' and type(b.ids)=='table' and N.num(b.n) and type(b.boot)=='string' and type(b.brain)=='table' and D.unpacked(b.brain) then p.fly,p.wait=b,true
    else  -- (see py)
      local a=E.read_json(app:r(M.ACK))
      if type(a)=='table' and a.ok==true and type(a.newer)=='table' then p.newer=D.unpacked(a.newer) end
    end
  end
  if p.wait then
    local a=E.read_json(app:r(M.ACK))
    if type(a)=='table' and a.boot==p.fly.boot and a.n==p.fly.n then
      p.wait=false
      if a.ok==true then
        local b=p.fly.brain.brain
        os.remove(app:r(M.BATCH))
        p.n,p.fly,p.ok,p.err,p.sent=p.n+1,nil,now,nil,{b.learned,b.gen}
        local newer=type(a.newer)=='table' and D.unpacked(a.newer) or nil
        if newer then p.newer=newer end
      else p.err=a.err end
    end
  end
  if p.newer and m.pend==nil then  -- never in the middle of a check (see py)
    if N.brain_newest({m.brain,p.newer})==p.newer then D.adopt(app,m,p.newer,now) end
    p.newer=nil
  end
  local gap=now-p.at
  if gap<M.PUT_SOON or (gap<M.PUT_EVERY and (p.fly~=nil or m.bytes<M.PUT_BYTES)) then return end
  p.at=now
  local u=usb_file(app)
  local who=E.read_json(app:r(app.USB_WPID))  -- its writer: a new one counts its takes from 1 again
  if not (u.target=='usb' and N.num(u.hb) and now-u.hb<=UB.WRITER_STALE) then p.err='none';return end
  if D.alive(app,M.PID,'neuro-put') and not (p.fly~=nil and (p.fly.take~=u.take or p.fly.who~=who)) then p.err='hung';return end
  if p.fly==nil then
    local b=m.brain
    if #m.q==0 and p.sent and p.sent[1]==b.learned and p.sent[2]==b.gen then return end
    local out,size={},0
    if m.lost>0 then out[1]=json.encode({k='gap',lost=m.lost,m=D.r1(now)})..'\n';m.lost=0 end
    while #m.q>0 and size+#m.q[1]<M.PUT_BYTES do
      local line=table.remove(m.q,1)
      m.bytes=m.bytes-#line-1
      size=size+#line+1
      out[#out+1]=line..'\n'
    end
    local ids={}
    for k,s in pairs(m.srv) do ids[k]=s.who end
    p.fly={boot=m.run,n=p.n,text=table.concat(out),brain=D.packed(b),ids=ids}
  end
  p.fly.take,p.fly.who=u.take,who
  E.write_json(app:r(M.BATCH),p.fly,false)
  os.remove(app:r(M.ACK))
  D.spawn(app,'neuro-put','neuro-spawned.json')
  p.wait=true
end

function M.step(app,now)
  pcall(function() if type(app.neuro)=='table' and app.daemon then D.copy_step(app,app.neuro,now);step(app,app.neuro,now) end end)
end

-- ------------------------------------------------ the process
local function stop(why) error({stop=why},0) end

function M.mount_of(text,base)
  local best
  for w in string.gmatch(text or '','[^\n]+') do
    local d=string.match(w,'^%S+%s+(%S+)')
    if d and string.sub(base,1,#d+1)==d..'/' and string.sub(base,#d+2,#d+2+#UB.TOP)==UB.TOP..'/' and (best==nil or #d>#best) then best=d end
  end
  return best
end

local function salted(app,ids)
  local path=app:p(M.SALT)
  local salt=E.read_json(path)
  if type(salt)~='string' or #salt~=64 then
    local f=assert(io.open('/dev/urandom','rb'))
    local s=f:read(32)
    f:close()
    salt=string.gsub(s,'.',function(c) return string.format('%02x',string.byte(c)) end)
    E.write_json(path,salt)
  end
  local out={}
  for k,who in pairs(ids) do
    local rc,h=app.ctx:run({'sha256sum'},salt..'\n'..who)
    local x=rc==0 and string.match(h or '','^(%x+)') or nil
    if not x then stop('io') end
    out[k]=string.sub(x,1,10)
  end
  return out
end

local function append(app,base,dev,data)
  local path=base..'/'..M.FILE
  local st=app:usb_node(path,'reg',dev)
  local cur=st and st.size or 0
  if cur>0 and cur+#data>M.FILE_SIZE then
    local plan=UB.rotation(M.FILE,M.FILES)
    if app:usb_node(base..'/'..plan.remove,'reg',dev)~=nil and not os.remove(base..'/'..plan.remove) then stop('gone') end
    for _,ab in ipairs(plan.renames) do
      if app:usb_node(base..'/'..ab[1],'reg',dev)~=nil then
        app:usb_node(base..'/'..ab[2],'reg',dev)
        if not os.rename(base..'/'..ab[1],base..'/'..ab[2]) then stop('gone') end
      end
    end
    cur=0
  end
  app:usb_write_file(path,dev,'ab',data)
  st=app:usb_node(path,'reg',dev)
  if not st or st.size~=cur+#data then stop('io') end
end

local function put(app,b)
  local u,x=usb_file(app),obj(E.read_json(app:r(UB.USB_MIRROR)))
  local base=x.base
  if u.target~='usb' or u.take~=b.take or type(base)~='string' then stop('gone') end
  if not (app.usb_nixio and app.usb_nixio.fs) then stop('gone') end
  local mount=M.mount_of(E.read_file(app.USB_MOUNTS),base)
  if not mount then stop('gone') end
  local head={k='ids',v=1,run=b.boot,n=b.n,t=floor(app.ctx:wall()),s=salted(app,b.ids)}
  local data='\n'..json.encode(head)..'\n'..b.text
  local free=app:usb_free(mount)
  if not free then stop('gone') end
  if free<M.FREE_MB then stop('full') end
  local dir,dev=app:usb_base(mount,string.sub(base,#mount+2)..'/'..M.SUB)
  append(app,dir,dev,data)
  local docs={}
  for i,n in ipairs(D.COPIES) do
    local raw=app:kit_file(dir,dev,n)
    local ok,doc=pcall(json.decode,raw or '')
    docs[i]=ok and type(doc)=='table' and D.unpacked(doc) or nil
  end
  local top,mine=N.brain_newest(docs),D.unpacked(b.brain)
  if not mine then return top end
  local both={}
  both[1],both[2]=top,mine
  local best=N.brain_newest(both)
  if best==mine then
    local slot=(top~=nil and top==docs[1]) and 2 or 1
    app:usb_copy(dir,dev,D.COPIES[slot],json.encode(b.brain),function(n) return n==D.COPIES[1] or n==D.COPIES[2] end)
    return nil
  end
  if top.learned~=mine.learned or top.gen~=mine.gen then return top end
end

function M.put(app)
  local b=E.read_json(app:r(M.BATCH))
  if type(b)~='table' or type(b.text)~='string' or type(b.ids)~='table' then return end
  local a=E.read_json(app:r(M.ACK))
  if type(a)=='table' and a.ok==true and a.boot==b.boot and a.n==b.n then return end
  D.pid(app,M.PID)
  local out={boot=nul(b.boot),n=nul(b.n)}
  local ok,res=pcall(put,app,b)
  if ok then
    out.ok=true
    if res then out.newer=D.packed(res) end
  elseif type(res)=='table' and res.stop then out.err=res.stop
  else out.err=UB.fail_kind(type(res)=='table' and res.name or UB.err_name(nil,tostring(res))) end
  E.write_json(app:r(M.ACK),out,false)
end

return M
