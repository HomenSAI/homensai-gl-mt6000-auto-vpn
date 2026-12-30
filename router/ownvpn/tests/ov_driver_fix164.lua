-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-164: the Lua side of test_ov_fix164.py. argv = lua dir, scratch dir; stdin = JSON scenario; stdout = JSON answers
package.path=arg[1]..'/?.lua;'..package.path
local json=require('cjson')
local App=require('ov_main').App
local tmp=arg[2]
local S=json.decode(io.read('*a'))
local notes,seq,answer,nftrc={},0,'',0
local me=setmetatable({
  judge_spawn=function(_,_tid,_script)
    seq=seq+1
    local p=tmp..'/w'..seq
    local f=assert(io.open(p,'wb'));f:write(answer);f:close()
    return p
  end,
  probe_note=function(_,code,fields) local v={} for _,x in ipairs(fields) do v[x[1]]=tostring(x[2]) end notes[#notes+1]={code,v} end,
  event=function() end,
},{__index=App})
local out={}
for _,s in ipairs(S) do
  if s.op=='watch' then
    answer=s.answer
    local probes={} for k,v in pairs(s.probes) do local q={} for a,b in pairs(v) do q[a]=b end probes[k]=q end
    local carriers={} for _,x in ipairs(s.carriers) do carriers[x]=true end
    local items={} for _,x in ipairs(s.items) do items[#items+1]={x,'ovw'..x} end
    local got=me:watch_big(probes,items,carriers,s.srv,{},s.now,false)
    local held=me:watch_hold(got)
    local r={}
    for k,v in pairs(held) do
      local st=me.wb.book.tun and me.wb.book.tun[k]
      r[k]={v.ok==true,v.lossy==true,v.ready==false,(st and st.loc) or ''}
    end
    out[#out+1]=r
  elseif s.op=='wan' then
    me.wan_up=function() return false end
    me.ov={}
    out[#out+1]={me:wan_seen(s.probes),me:wan_seen(s.probes)}
  elseif s.op=='bypass' then
    nftrc=s.rc
    me.wbp_t=nil
    me.mode=function() return 'on' end
    me.net_plan=function() return {carry={},direct={}} end
    me.settings={local_ifaces={'eth1','br-iot'}}
    me.wan_devs={'eth1'}
    local text=''
    me.ctx={run=function(_,argv,stdin)
      if argv[2]=='-f' then text=stdin;return nftrc,'','/tmp/x.in:1:1-2: Error: boom\nmore' end
      return 1,'',''
    end}
    local before=#notes
    me:watch_bypass(1000)
    local new={} for i=before+1,#notes do new[#new+1]=notes[i] end
    out[#out+1]={n=#new,first=new[1] or json.null,text=text}
  end
end
local codes={} for _,n in ipairs(notes) do codes[#codes+1]=n[1] end
out[#out+1]=codes
io.write(json.encode(out))
