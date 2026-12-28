-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a13-158 neuro: the DAEMON side. Python twin: py/ov_neurod.py (the reference: read its header). The App's own state
-- (RAM): app.neuro. Nothing here raises and nothing changes what the VPN does.
--   M.flush(app) M.save_run(app) M.publish(app,m,now) M.adopt(app,m,brain,now) M.probe_start(app,st,sid,now,who) M.heard(app,hs,now) M.probe_end(app,now,cut) M.watch(app,model,st,act,probes,peers,wan,now) M.load(app) M.view(app) M.packed(b) M.unpacked(doc)
local N=require('ov_neuro')
local E=require('ov_exec')
local K=require('ov_councild')
local json=require('cjson')
local M={}
local floor=math.floor
M.DIR,M.COPIES,M.LAB='neuro',{'brain-a.json','brain-b.json'},'neuro-lab'
M.RAM_COPY,M.SAVE_SOON,M.SAVE_WAIT='neuro-brain.json',600,120
M.STATE_OLD=7*86400
M.GIVE='neuro/give.json'
M.SAVED,M.SAVE_PID,M.DOC_MAX='neuro/saved.json','neuro/save.pid',256*1024
M.LOG_KEEP=100
M.START=(string.match(debug.getinfo(1,'S').source,'^@(.*)/[^/]*$') or '.')..'/../neuro-start.json'  -- the net of the package
M.SAVE_EVERY,M.QUEUE_BYTES,M.RECENT,M.NEAR_S=3600,256*1024,100,600

local DUEL={'n0','n1','rule','champ','prev','student'}
local function mil(v) return floor(v*1000+0.5) end
local function r1(v) if v==nil then return nil end return floor(v*10+0.5)/10 end
M.r1=r1
local function nul(v) if v==nil then return json.null end return v end  -- a record: unknown is always null, never left out
local function exists(p) local f=io.open(p,'rb');if f then f:close() end;return f~=nil end

local function check_of(b)
  local s=0
  for _,k in ipairs({'student','champ','prev'}) do
    for i,v in ipairs(type(b[k])=='table' and b[k] or {}) do s=s+i*floor((v+40000)*1000+0.5) end
  end
  for i,k in ipairs(DUEL) do s=s+i*mil(b.duel[k]) end
  return s+floor(b.base or 0)*23+floor(b.learned or 0)*7+floor(b.gen or 0)*13+floor(b.v)*17+floor(b.signs)*19
end
M.check_of=check_of

local function copy(t) local o={};for k,v in pairs(t) do o[k]=v end;return o end

function M.packed(b)
  local out=copy(b)
  out.student={}
  for i,v in ipairs(b.student) do
    local x=v*1000+(v>=0 and 0.5 or -0.5)
    out.student[i]=(x>=0 and floor(x) or math.ceil(x))/1000
  end
  out.duel={}
  for _,k in ipairs(DUEL) do out.duel[k]=mil(b.duel[k])/1000 end
  return {check=check_of(out),brain=out}
end

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end

function M.unpacked(doc)
  local ok,b=pcall(function()
    local d=strip(doc)
    if d.check~=check_of(d.brain) then return nil end
    return N.brain_ok(d.brain) and d.brain or nil
  end)
  return ok and b or nil
end

-- a kept document as it is (its nulls too) | nil (see py)
local function doc_read(path)
  local ok,doc=pcall(function()
    local sh=E.ro_path(path)
    local f=sh and io.open(sh,'rb') or io.open(path,'rb')
    if not f then return nil end
    local raw=f:read(M.DOC_MAX+1)
    f:close()
    if not raw or #raw>M.DOC_MAX then return nil end
    return json.decode(raw)
  end)
  return ok and type(doc)=='table' and doc or nil
end

-- -> {document|nil ...} of the two flash copies (only intact ones), the index of the newest | nil, its brain
local function flash_copies(app)
  local docs,brains={},{}
  for i,n in ipairs(M.COPIES) do
    local d=doc_read(app:p(M.DIR..'/'..n))
    brains[i]=d and M.unpacked(d) or nil
    docs[i]=brains[i] and d or nil
  end
  local top=N.brain_newest(brains)
  local at
  for i=1,2 do if top~=nil and brains[i]==top then at=i end end
  return docs,at,top
end

-- -> {brain|nil, doc|nil, kept={learned,gen} of the newest flash copy|nil} (see py)
function M.load(app)
  local ram=doc_read(app:r(M.RAM_COPY))
  local docs,i,top=flash_copies(app)
  local mine=ram and M.unpacked(ram) or nil
  local both={}
  both[1],both[2]=mine,top
  local best=N.brain_newest(both)
  local kept=top and {top.learned,top.gen} or nil
  if best==nil then
    local first=M.START and doc_read(M.START)
    best=first and M.unpacked(first) or nil
    if best then best.base=best.learned end  -- everything after it is learned here
    return {brain=best,kept=kept}
  end
  return {brain=best,doc=best==mine and ram or docs[i],kept=kept}
end

function M.doc_of(app,m,now)
  local d=M.packed(m.brain)
  d.v,d.m,d.w,d.boot,d.all,d.srv,d.recent,d.log=1,now,app.ctx:wall(),app.ctx:boot_id(),m.all,m.srv,m.recent,m.log
  for k,v in pairs(K.extra(m)) do d[k]=v end
  return d
end

function M.publish(app,m,now) pcall(function() E.write_json(app:r(M.RAM_COPY),M.doc_of(app,m,now),false) end) end

local function r4(v) return floor(v*10000+0.5)/10000 end
local function r2(v) return floor(v*100+0.5)/100 end
local function r2s(l) local o={};for i=1,#l do o[i]=r2(l[i]) end;return o end
-- one learned check for the page (see py log_row)
local function log_row(b,p,y,wall)
  local stu=p.x and N.net_p(b.student,p.x)
  if not (stu and N.num(p.p.net)) then return nil end
  local _,hs=N.forward(b.champ or b.student,p.x)
  return {t=floor(wall),s=p.sid,y=y,by=p.by,p={r4(p.p.rule),r4(p.p.bandit),r4(p.p.net),r4(stu)},h=r2s(hs),x=r2s(p.x)}
end

local EVENTS={promote=true,back=true,drop=true}
-- the kept checks, only their known fields | {} (see py log_read); rows as decoded: a null is no number and no hole
local function log_read(rows)
  if type(rows)~='table' then return {} end
  local function fit(v,n,lo)
    if type(v)~='table' or #v~=n then return false end
    for i=1,n do if not N.num(v[i],lo,1) then return false end end
    return true
  end
  local o={}
  for i=math.max(1,#rows-M.LOG_KEEP+1),#rows do
    local r=rows[i]
    if not (type(r)=='table' and N.num(r.t,0) and type(r.s)=='string' and #r.s<=32 and (r.y==0 or r.y==1) and (r.by=='student' or r.by=='champ')
      and (r.ev==nil or r.ev==json.null or EVENTS[r.ev]) and fit(r.p,4,0) and fit(r.h,N.NHID,-1) and fit(r.x,N.NSIGN,-1)) then return {} end
    local e=r.ev
    if e==json.null then e=nil end
    o[#o+1]={t=r.t,s=r.s,y=r.y,by=r.by,p=r.p,h=r.h,x=r.x,ev=e}
  end
  return o
end

-- -> {all,srv,recent} with the times of THIS boot | nil (see py)
function M.state_read(raw,now,wall,boot)
  local ok,got=pcall(function()
    local doc=strip(raw)
    if doc.v~=1 or not (N.num(doc.m) and N.num(doc.w)) then return nil end
    local gap=doc.boot==boot and now-doc.m or math.max(0,wall-doc.w)
    if not (gap>=0 and gap<=M.STATE_OLD) then return nil end
    local k=now-doc.m-gap
    local function moved(c)
      if not (N.num(c.a,0,1e6) and N.num(c.b,0,1e6) and N.num(c.mark)) then error('counter') end
      return {a=c.a,b=c.b,mark=c.mark+k}
    end
    local srv={}
    for sid,s in pairs(doc.srv) do
      for _,f in ipairs({'ok','bad','loss'}) do if s[f]~=nil and not N.num(s[f]) then return nil end end
      srv[sid]={who=s.who,h6=moved(s.h6),h24=moved(s.h24),loss=s.loss,ok=s.ok and s.ok+k or nil,bad=s.bad and s.bad+k or nil}
    end
    local recent,list={},type(raw.recent)=='table' and raw.recent or {}  -- as decoded: a null in it is no hole
    for i=math.max(1,#list-M.RECENT+1),#list do
      local r=list[i]
      if not N.num(r[1]) or (r[3]~=0 and r[3]~=1) then return nil end
      recent[#recent+1]={r[1]+k,r[2],r[3]}
    end
    return {all=moved(doc.all),srv=srv,recent=recent}
  end)
  return ok and got or nil
end

local function mem(app,now)
  local m=app.neuro
  if type(m)~='table' then
    local got=M.load(app)
    m={brain=got.brain or N.brain_new(1),all=N.cnt_new(now),srv={},recent={},log={},q={},bytes=0,lost=0,saved=now-M.SAVE_EVERY+M.SAVE_SOON,
       kept=got.kept,seq=0,run=string.format('%s-%d',string.sub(app.ctx:boot_id(),1,8),floor(now))}
    K.setup(m,got.doc)
    if got.doc then
      m.log=log_read(got.doc.log)
      local old=M.state_read(got.doc,now,app.ctx:wall(),app.ctx:boot_id())
      if old then m.all,m.srv,m.recent=old.all,old.srv,old.recent end
    end
    app.neuro=m
  end
  return m
end

local function server(m,sid,now,who)
  local s=m.srv[sid]
  if not s or s.who~=who then s={who=who,h6=N.cnt_new(now),h24=N.cnt_new(now)};m.srv[sid]=s end
  N.cnt_age(s.h6,now)
  N.cnt_age(s.h24,now,N.DAY_HOUR)
  N.cnt_age(m.all,now)
  return s
end

local function drop(app) if type(app.neuro)=='table' then app.neuro.pend=nil end end

function M.probe_start(app,st,sid,now,who)
  if not pcall(function()
    local m=mem(app,now)
    local s=server(m,sid,now,who)
    local lr=type(st.loss)=='table' and st.loss[sid] or nil
    local loss=type(lr)=='table' and type(lr[1])=='number' and lr[1] or nil
    local near,nbad=0,0
    for _,r in ipairs(m.recent) do
      if now-r[1]<=M.NEAR_S and r[2]~=sid then near=near+1;if r[3]==0 then nbad=nbad+1 end end
    end
    local x=N.signs({h6=s.h6,h24=s.h24,ok_age=s.ok and now-s.ok or nil,bad_age=s.bad and now-s.bad or nil,loss=loss,loss0=s.loss,
      near=near,near_bad=nbad,n=s.h6.a+s.h6.b})
    local rank=type(st.rank)=='table' and st.rank[sid] or nil
    local rule=N.rule_p(type(rank)=='table' and rank[3] or nil,N.num(loss) and loss>=20)
    local b=m.brain
    local net
    if x then net=N.net_p(b.champ or b.student,x) end
    m.pend={sid=sid,who=who,lab=exists(app:r(M.LAB)),gen=b.gen,n=b.learned,by=b.champ==nil and 'student' or 'champ',t0=now,bad=0,x=x,loss=loss,p={rule=rule,bandit=N.bandit_p(s.h6,m.all),net=nul(net)}}
  end) then drop(app) end
end

function M.heard(app,hs,now)
  if not pcall(function()
    local p=type(app.neuro)=='table' and app.neuro.pend or nil
    if not p then return end
    if hs==nil then p.bad=p.bad+1
    elseif hs>0 then if not p.first then p.first=now end
    else p.empty=now end
  end) then drop(app) end
end

function M.queue(m,rec)
  m.seq=m.seq+1
  rec.id=string.format('%s-%d',m.run,m.seq)
  local line=json.encode(rec)
  m.q[#m.q+1]=line
  m.bytes=m.bytes+#line+1
  while m.bytes>M.QUEUE_BYTES and #m.q>0 do
    m.bytes=m.bytes-#table.remove(m.q,1)-1
    m.lost=m.lost+1
  end
end

-- a brain that knows more came back from the stick (ov_neurostick)
function M.copy_get(app)  -- (see py)
  local b=M.load(app).brain
  return {done=b~=nil,code=json.null,why=b==nil and 'none' or json.null,copy=b and M.packed(b) or json.null}
end
function M.copy_put(app,doc,alive)
  local b=type(doc)=='table' and M.unpacked(doc) or nil
  local why
  if b==nil then why='bad'
  elseif not alive then why='off'
  else
    local both={}
    both[1],both[2]=M.load(app).brain,b
    if N.brain_newest(both)~=b then why='less' else E.write_json(app:r(M.GIVE),M.packed(b),false) end
  end
  return {done=why==nil,code=json.null,why=why or json.null,learned=b and b.learned or json.null}
end
function M.copy_step(app,m,now)
  if m.pend~=nil or not exists(app:r(M.GIVE)) then return end
  local doc=doc_read(app:r(M.GIVE))
  local b=doc and M.unpacked(doc)
  os.remove(app:r(M.GIVE))
  if b and N.brain_newest({m.brain,b})==b then M.adopt(app,m,b,now,'file') end
end
function M.adopt(app,m,brain,now,src)
  m.brain=brain
  M.publish(app,m,now)
  M.queue(m,{k='restored',from=src or 'stick',gen=brain.gen,n=brain.learned,m=r1(now)})
end

local function qsh(s) return "'"..(string.gsub(s,"'","'\\''")).."'" end
function M.spawn(app,word,mark)
  local argv=app:self_argv()
  argv[#argv+1]=word
  local root=app.root or ''
  if root~='' then E.write_json(root..'/'..mark,argv,false);return end  -- tests (see py)
  local q={}
  for i,x in ipairs(argv) do q[i]=qsh(x) end
  os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')
end
function M.pid(app,name) E.write_json(app:r(name),tonumber((E.read_file('/proc/self/stat') or ''):match('^(%d+)')) or 0,false) end
-- the process whose pid stands in <ram>/<name> still runs `word`
function M.alive(app,name,word)
  local pid=E.read_json(app:r(name))
  if type(pid)~='number' then return false end
  local f=io.open(string.format('/proc/%d/cmdline',pid),'rb')
  if not f then return false end
  local s=f:read('*a') or ''
  f:close()
  return string.find(s,word,1,true)~=nil
end

-- the daemon: is a flash save due? (see py)
local function save_step(app,m,now,event)
  local a=m.fly and E.read_json(app:r(M.SAVED)) or nil
  if type(a)=='table' and a.ok==true and type(a.n)=='table' and #a.n==2 then m.kept,m.saved,m.fly=a.n,m.fly,nil end
  local b=m.brain
  if (m.kept and m.kept[1]==b.learned and m.kept[2]==b.gen) or (event==nil and now-m.saved<M.SAVE_EVERY) or M.alive(app,M.SAVE_PID,'neuro-save') then return end
  m.saved,m.fly=now-M.SAVE_EVERY+M.SAVE_SOON,now
  os.remove(app:r(M.SAVED))
  M.spawn(app,'neuro-save','neuro-save-spawned.json')
end

-- the process `neuro-save` (see py)
function M.save_run(app)
  local n=0
  while M.alive(app,M.SAVE_PID,'neuro-save') do  -- one after the other (see py)
    n=n+1
    if n>M.SAVE_WAIT then return end
    app.ctx:sleep(1)
  end
  M.pid(app,M.SAVE_PID)
  local doc=doc_read(app:r(M.RAM_COPY))
  local mine=doc and M.unpacked(doc)
  if not mine then return end
  local out={ok=false,n={mine.learned,mine.gen}}
  pcall(function()
    local docs,i,top=flash_copies(app)
    if i==nil or N.brain_newest({top,mine})==mine then
      local k=i==1 and 2 or 1
      local path=app:p(M.DIR..'/'..M.COPIES[k])
      if docs[k]==nil and exists(path) then os.rename(path,path..'.bad') end
      E.write_json(path,doc)
      local back=doc_read(path)
      local b=back and M.unpacked(back)
      out.ok=E.ro_path(path)==nil and b~=nil and check_of(b)==check_of(mine)
    else out.ok=E.ro_path(app:p(M.DIR..'/'..M.COPIES[i]))==nil end  -- a read-only flash: its RAM shadow is no flash
  end)
  E.write_json(app:r(M.SAVED),out,false)
end

-- the mode ends: the last RAM document goes to flash (by the process: the return waits for nothing)
function M.flush(app)
  pcall(function() if exists(app:r(M.RAM_COPY)) then M.spawn(app,'neuro-save','neuro-save-spawned.json') end end)
end

-- the main pair as the loss recorder saw it in THIS tick, before its actions (see py _pair_seen)
local function pair_seen(app)
  local obs=app.nl_obs
  local chans=type(obs)=='table' and type(obs.chans)=='table' and obs.chans or {}
  local ids={}
  for ch,c in pairs(chans) do if type(c)=='table' and c.role=='pair' then ids[#ids+1]=ch end end
  table.sort(ids)
  if ids[1]~=nil then return ids[1],chans[ids[1]] end
end

-- the votes of the methods, before the controller (see py facts)
function M.facts(app,st,now)
  if not pcall(function() K.facts(app,mem(app,now),st) end) then st.votes=nil end
end

local function alarm(app,act,probes,wan,now)  -- the net «alarm» forecasts and learns, nothing is switched by it (see py)
  if not pcall(function()
    local m=mem(app,now)
    local recs,real=K.watch(app,m,act,probes,wan,now,exists(app:r(M.LAB))),false
    for _,r in ipairs(recs) do
      M.queue(m,r)
      if not r.lab then real=true end
    end
    if real then M.publish(app,m,now) end
  end) and type(app.neuro)=='table' then app.neuro.car={} end
end

-- the records «out» and «late»: from what this tick already read; nothing is asked, changed or said (see py watch)
function M.watch(app,model,st,act,probes,peers,wan,now)
  alarm(app,act,probes,wan,now)
  if not pcall(function()
    local m=mem(app,now)
    local n,ids=0,{}
    for _ in pairs(m.srv) do n=n+1 end
    if n>#model.servers then
      for _,x in ipairs(model.servers) do ids[x.id]=true end
      for k in pairs(m.srv) do if not ids[k] then m.srv[k]=nil end end
      K.prune(m,ids)
    end
    local ch,c=pair_seen(app)
    if ch==nil then m.out,m.late,m.key=nil,nil,nil;return end
    local tid=c.carrier
    local p=tid~=nil and type(probes[tid])=='table' and probes[tid] or nil
    local ok
    if p~=nil and p.passive~=true then ok=c.ok==true end
    local dead=false
    for _,d in ipairs(type(act.dead_now)=='table' and act.dead_now or {}) do if type(d)=='table' and d.tunnel==tid then dead=true end end
    if m.out==nil then m.ep=(m.ep or 0)+1 end
    local out,done=N.out_step(m.out,{now=now,ok=ok,dead=dead,wan=wan,ep=m.ep})
    m.out=out
    local lab=exists(app:r(M.LAB))
    if done~=nil then
      M.queue(m,{k='out',ep=done.ep,t0=r1(done.t),dead=r1(done.dead),back=nul(r1(done.back)),dark=nul(r1(done.dark)),unk=r1(done.unk),void=nul(done.void),
        lab=lab,m=r1(now)})
    end
    local had=done or out
    local key=tostring(tid)..'/'..tostring(c.server)
    local d=act['do']
    local moved=act.channel==ch and (d=='switch' or d=='server' or d=='tier' or d=='restart')
    local other=moved or (m.key~=nil and m.key~=key)
    m.key=key
    local e=c.proto=='wg' and tid~=nil and type(peers)=='table' and type(peers[tid])=='table' and peers[tid] or {}
    local age
    if N.num(e.seen) then age=now-e.seen end
    local spare=false
    for _,x in ipairs(model.channels) do
      if x.id==ch then
        for _,t in ipairs(x.members or {}) do if t~=tid and type(probes[t])=='table' and probes[t].ok==true then spare=true end end
      end
    end
    local ep
    if had~=nil and had.dead~=nil then ep=had.ep end
    local late,case=N.late_step(m.late,{now=now,gen=tostring(e.pub)..'/'..tostring(e.hs),age=age,tx=e.tx,ok=ok,wan=wan,out=ep,other=other,spare=spare})
    m.late=late
    if case~=nil then
      M.queue(m,{k='late',ep=nul(case.ep),t0=r1(case.t),age=r1(case.age),spare=case.spare,came=nul(r1(case.came)),broke=nul(r1(case.broke)),void=nul(case.void),
        lab=lab,m=r1(now)})
    end
  end) and type(app.neuro)=='table' then app.neuro.out,app.neuro.late,app.neuro.key=nil,nil,nil end
end

function M.probe_end(app,now,cut)
  if not pcall(function()
    local m=type(app.neuro)=='table' and app.neuro or nil
    local p=m and m.pend
    if not p then return end
    m.pend=nil
    now=now or p.t0
    local y
    if not cut then y=N.label(p.t0,p.empty,p.first) end
    local lab=p.lab or exists(app:r(M.LAB))  -- a fault of the stand at either end
    local s=server(m,p.sid,now,p.who)
    local event
    if y~=nil and not lab then
      local row=log_row(m.brain,p,y,app.ctx:wall())
      m.brain,event=N.brain_check(m.brain,p.x,y,p.p.rule)
      N.cnt_add(s.h6,y);N.cnt_add(s.h24,y);N.cnt_add(m.all,y)
      if y==1 then s.ok=now else s.bad=now end
      K.checked(app,m,p.sid,p.who or '',y,now)
      m.recent[#m.recent+1]={now,p.sid,y}
      while #m.recent>M.RECENT do table.remove(m.recent,1) end
      if row then
        row.ev=event
        m.log[#m.log+1]=row
        while #m.log>M.LOG_KEEP do table.remove(m.log,1) end
      end
    end
    s.loss=p.loss
    if y~=nil and not lab then  -- a daemon restart loses nothing
      M.publish(app,m,now)
    end
    M.queue(m,{k='probe',t0=r1(p.t0),sid=p.sid,y=nul(y),lab=lab,bad=p.bad,x=nul(p.x),p=p.p,event=nul(event),gen=p.gen,n=p.n,by=p.by})
    save_step(app,m,now,event)
  end) then drop(app) end
end

-- the page «Нейро»: read from the files the daemon wrote; nothing is written, asked or learned here (see py)
function M.view(app)
  local got=M.load(app)
  local b=got.brain or N.brain_new(1)
  local docs,i=flash_copies(app)
  local w=i and E.ro_path(app:p(M.DIR..'/'..M.COPIES[i]))==nil and docs[i].w or nil
  local saved=N.num(w,0) and floor(w) or nil
  return {done=true,code=json.null,why=json.null,neuro={v=1,nsign=N.NSIGN,nhid=N.NHID,nw=N.NW,gen=b.gen,learned=b.learned,champ=b.champ~=nil,start=b.base or 0,
    w=b.champ or N.whole(b.student),duel={b.duel.n0,b.duel.n1,N.DUEL_NEED},saved=nul(saved),now=floor(app.ctx:wall()),
    lab=exists(app:r(M.LAB)),log=got.doc and log_read(got.doc.log) or {},council=K.view(got.doc,app.settings.council~=0)}}
end
return M
