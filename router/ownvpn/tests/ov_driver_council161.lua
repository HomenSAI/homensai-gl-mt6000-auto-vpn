-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-161 council: the Lua side of test_ov_council161.py. argv = lua dir, ram; stdin = the steps; stdout = the answers
package.path=arg[1]..'/?.lua;'..package.path
local json=require('cjson')
local R=require('ov_rival')
local O,K,Ctl,D=require('ov_council'),require('ov_councild'),require('ov_ctl'),require('ov_neurod')
D.START=nil
local wall=1798000000
local app={settings={},root=arg[2],ctx={boot_id=function() return 'abcdef12-3456' end,wall=function() return wall end}}
function app:p(n) return arg[2]..'/conf/'..n end
function app:r(n) return arg[2]..'/'..n end
function app:self_argv() return {'me'} end
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local function un(v) if v==json.null then return nil end;return v end
local out={}
local function say(v) out[#out+1]=v end
local function slurp(p) local f=assert(io.open(p,'rb'));local s=f:read('*a');f:close();return s end
local function put(p,s) local f=assert(io.open(p,'wb'));f:write(s);f:close() end
for _,s in ipairs(json.decode(io.read('*a'))) do
  local k=s[1]
  if k=='tick' then
    wall=1798000000+math.floor(s[2])
    app.nl_obs={chans={c1={role='pair',carrier='t1',server=s[3],proto='wg'}}}
    local dead={}
    for i,t in ipairs(s[5]) do dead[i]={tunnel=t} end
    D.watch(app,{servers={{id='s1'},{id='s2'},{id='s3'}},channels={}},{},{dead_now=dead,code=s[7]},strip(s[4]),{},un(s[6]),s[2])
  elseif k=='check' then
    wall=1798000000+math.floor(s[2])
    D.probe_start(app,{},s[3],s[2],'key-'..s[3])
    D.heard(app,s[4] and 1 or 0,s[2]+(s[4] and 1 or 11))
    D.probe_end(app,s[2]+12)
  elseif k=='lab' then if s[2] then put(app:r(D.LAB),'1') else os.remove(app:r(D.LAB)) end
  elseif k=='set' then app.settings={council=s[2]}
  elseif k=='restart' then app.neuro=nil
  elseif k=='spoil' then
    local d=json.decode(slurp(app:r(D.RAM_COPY)))
    d.council,d.alog,d.rival=s[2],s[3],s[2]
    put(app:r(D.RAM_COPY),json.encode(d))
  elseif k=='prune' then local ids={};for _,x in ipairs(s[2]) do ids[x]=true end;K.prune(app.neuro,ids)
  elseif k=='facts' then local st={votes={old=1}};D.facts(app,st,s[2]);say(st.votes or {})
  elseif k=='view' then say(D.view(app).neuro.council)
  elseif k=='recs' then
    local l={}
    for _,x in ipairs(app.neuro.q) do if string.find(x,'"alarm"',1,true) then l[#l+1]=json.decode(x) end end
    say(l)
  elseif k=='state' then say(K.extra(app.neuro))
  elseif k=='rank' then say(Ctl.rank_order(Ctl._st(strip(s[2])),s[3],20))
  elseif k=='live' then say(Ctl._fresh_live(Ctl._st(strip(s[2])),s[3],Ctl._cfg_of({})))
  elseif k=='word' then app.neuro.rival.jc.on=s[2];app.neuro.vout=nil
  elseif k=='judge' then
    local j,o=R.judge(),{}
    for i,q in ipairs(s[2]) do R.judged(j,q[1],q[2]);o[i]=j.on end
    say(o)
  elseif k=='rival' then
    local r=R.new()
    for _,q in ipairs(s[2]) do
      if q[1]=='c' then R.checked(r,q[2],q[3],q[4],q[5],q[6],q[7],q[8])
      elseif q[1]=='f' then r=R.read(json.decode(json.encode(R.packed(r))))
      else
        local got={R.alarm_p(r,q[2],q[3])}
        R.alarm_learn(r,q[2],got,q[3],q[4],q[5])
        say(string.format('%.17g',got[1]))
      end
    end
    say(R.packed(r))
  elseif k=='reread' then say(R.packed(R.read(s[2])))
  elseif k=='pure' then
    local v,al=O.vote_new('a',100),O.alarm_new()
    for _,q in ipairs(s[2]) do
      v=O.vote_add(O.vote_age(v,q[3]),q[1],q[2],q[3])
      local ks=O.alarm_keys(strip(q[4]))
      local got={O.alarm_p(al,ks)}
      O.alarm_learn(al,ks,got,q[1])
      say({string.format('%.17g',O.vote(v,q[3])),string.format('%.17g',got[1]),ks})
    end
    local n=0
    for _ in pairs(al.tab) do n=n+1 end
    say(n)
  end
end
io.write(json.encode(out))
