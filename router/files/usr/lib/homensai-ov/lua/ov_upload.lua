-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-81: the files of the page «Servers and lines» (.conf WireGuard, .ovpn, .zip of both) - pure functions, no I/O.
-- Python twin: py/ov_upload.py (the reference; read its header). The inflate is written here (Lua 5.1, no zlib, no bit library).
local codes=require('ov_codes')
local I=require('ov_import')
local O=require('ov_ovpn')
local P=require('ov_ovprof')
local Srv=require('ov_servers')
local M={}
M.MAX_FILE=P.MAX_TEXT
local byte,sub,find=string.byte,string.sub,string.find
local unpack=unpack or table.unpack
local function C(key) return codes.code(key) end
local function lower(v) return (string.gsub(v,'%u',string.lower)) end

-- ---------------------------------------------------------------------------------------------------------------- inflate
-- Raw deflate -> text of exactly `size` bytes or nil (broken / longer = a bomb)
local LBASE={3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258}
local LEXT={0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,4,5,5,5,5,0}
local DBASE={1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,257,385,513,769,1025,1537,2049,3073,4097,6145,8193,12289,16385,24577}
local DEXT={0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11,12,12,13,13}
local CLORD={16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15}

local function huff(lens,n)  -- canonical Huffman: count per length, symbols in order
  local count,sym,offs={},{},{}
  for l=0,15 do count[l]=0 end
  for i=0,n-1 do count[lens[i]]=count[lens[i]]+1 end
  local left=1
  for l=1,15 do
    left=left*2-count[l]
    if left<0 then return nil end
  end
  offs[1]=0
  for l=1,14 do offs[l+1]=offs[l]+count[l] end
  for i=0,n-1 do
    if lens[i]~=0 then sym[offs[lens[i]]]=i;offs[lens[i]]=offs[lens[i]]+1 end
  end
  return {count,sym}
end

local FIXED_L,FIXED_D
local function fixed()
  if FIXED_L==nil then
    local l={}
    for i=0,143 do l[i]=8 end
    for i=144,255 do l[i]=9 end
    for i=256,279 do l[i]=7 end
    for i=280,287 do l[i]=8 end
    FIXED_L=huff(l,288)
    local d={}
    for i=0,29 do d[i]=5 end
    FIXED_D=huff(d,30)
  end
  return FIXED_L,FIXED_D
end

local function inflate(data,size)
  local pos,buf,cnt=1,0,0
  local out,n={},0
  local function bits(k)
    while cnt<k do
      local b=byte(data,pos)
      if b==nil then error('short',0) end
      buf=buf+b*2^cnt
      pos=pos+1;cnt=cnt+8
    end
    local m=2^k
    local v=buf%m
    buf=(buf-v)/m
    cnt=cnt-k
    return v
  end
  local function decode(h)
    local code,first,index=0,0,0
    for l=1,15 do
      code=code+bits(1)
      local c=h[1][l]
      if code-c<first then return h[2][index+code-first] end
      index=index+c
      first=(first+c)*2
      code=code*2
    end
    error('code',0)
  end
  local function codes_run(hl,hd)
    while true do
      local s=decode(hl)
      if s==nil then error('code',0) end
      if s<256 then
        n=n+1
        if n>size then error('long',0) end
        out[n]=s
      elseif s==256 then return
      else
        s=s-256
        if s>29 then error('code',0) end
        local len=LBASE[s]+bits(LEXT[s])
        local d=decode(hd)
        if d==nil or d>29 then error('code',0) end
        local dist=DBASE[d+1]+bits(DEXT[d+1])
        if dist>n then error('dist',0) end
        if n+len>size then error('long',0) end
        for _=1,len do n=n+1;out[n]=out[n-dist] end
      end
    end
  end
  local ok=pcall(function()
    local last
    repeat
      last=bits(1)
      local t=bits(2)
      if t==0 then
        bits(cnt%8)
        local len=bits(16)
        local nlen=bits(16)
        if len+nlen~=65535 then error('stored',0) end
        if n+len>size then error('long',0) end
        for _=1,len do n=n+1;out[n]=bits(8) end
      elseif t==1 then
        local hl,hd=fixed()
        codes_run(hl,hd)
      elseif t==2 then
        local nl,nd,nc=bits(5)+257,bits(5)+1,bits(4)+4
        if nl>286 or nd>30 then error('count',0) end
        local lens={}
        for i=0,18 do lens[i]=0 end
        for i=1,nc do lens[CLORD[i]]=bits(3) end
        local hc=huff(lens,19)
        if hc==nil then error('lens',0) end
        local l,i={},0
        while i<nl+nd do
          local s=decode(hc)
          if s==nil then error('code',0) end
          if s<16 then l[i]=s;i=i+1
          else
            local prev,rep=0,nil
            if s==16 then
              if i==0 then error('rep',0) end
              prev=l[i-1];rep=3+bits(2)
            elseif s==17 then rep=3+bits(3) else rep=11+bits(7) end
            if i+rep>nl+nd then error('rep',0) end
            for _=1,rep do l[i]=prev;i=i+1 end
          end
        end
        if l[256]==0 then error('end',0) end
        local d={}
        for k=0,nd-1 do d[k]=l[nl+k] end
        local hl,hd=huff(l,nl),huff(d,nd)
        if hl==nil or hd==nil then error('lens',0) end
        codes_run(hl,hd)
      else error('type',0) end
    until last==1
  end)
  if not ok or n~=size then return nil end
  local parts={}
  for i=1,n,4096 do parts[#parts+1]=string.char(unpack(out,i,math.min(i+4095,n))) end
  return table.concat(parts)
end
M.inflate=inflate

-- ---------------------------------------------------------------------------------------------------------------- zip
local function u16(b,i) return byte(b,i+1)+256*byte(b,i+2) end  -- i = 0-based
local function u32(b,i) return u16(b,i)+65536*u16(b,i+2) end

local function path_bad(name)
  if name=='' or sub(name,1,1)=='/' or find(name,'\\',1,true) or find(name,':',1,true) or find(name,'%z') then return true end
  for seg in string.gmatch(name..'/','([^/]*)/') do if seg=='..' then return true end end
  return false
end
local function ext_of(low)
  if #low>=5 and (sub(low,-5)=='.conf' or sub(low,-5)=='.ovpn') then return sub(low,-5) end
  return nil
end
local function last_seg(name) return string.match(name,'([^/]*)$') end
local function rfind(data,pat,from)
  local at,i=nil,from
  while true do
    local a=find(data,pat,i,true)
    if a==nil then return at end
    at=a;i=a+1
  end
end

-- -> {{name,bytes|false}...}, nil  or  nil, why
function M.unzip(data)
  local n=#data
  local head=sub(data,1,4)
  if n<22 or (head~='PK\3\4' and head~='PK\5\6') then return nil,'zip' end
  local at=rfind(data,'PK\5\6',math.max(1,n-65557+1))
  if at==nil then return nil,'zip' end
  at=at-1
  if at+22>n then return nil,'zip' end
  local count,size,start=u16(data,at+10),u32(data,at+12),u32(data,at+16)
  if count~=u16(data,at+8) or start+size>at or count==65535 then return nil,'zip' end
  if count>Srv.ZIP_FILES then return nil,'zip_files' end
  local out,total,i={},0,start
  for _=1,count do
    if i+46>at or sub(data,i+1,i+4)~='PK\1\2' then return nil,'zip' end
    local flags,method=u16(data,i+8),u16(data,i+10)
    local csize,usize,nl,xl,cl,off=u32(data,i+20),u32(data,i+24),u16(data,i+28),u16(data,i+30),u16(data,i+32),u32(data,i+42)
    local name=sub(data,i+47,i+46+nl)
    i=i+46+nl+xl+cl
    if i>at or #name~=nl then return nil,'zip' end
    if Srv.utf8_len(name)==nil then name=string.gsub(name,'[^\32-\126]','?') end
    if path_bad(name) then return nil,'zip_path' end
    if sub(name,-1)~='/' then
      if flags%2==1 then return nil,'zip_encrypted' end
      total=total+usize
      if total>Srv.ZIP_UNPACKED then return nil,'zip_bomb' end
      local base=last_seg(name)
      if sub(base,1,1)~='.' and sub(name,1,9)~='__MACOSX/' then
        if ext_of(lower(base))==nil or usize>M.MAX_FILE then out[#out+1]={name,false}
        else
          if (method~=0 and method~=8) or off+30>n or sub(data,off+1,off+4)~='PK\3\4' then return nil,'zip' end
          local body=off+30+u16(data,off+26)+u16(data,off+28)
          if body+csize>n then return nil,'zip' end
          local comp=sub(data,body+1,body+csize)
          local got
          if method==0 then if csize==usize then got=comp end else got=inflate(comp,usize) end
          if got==nil then return nil,method==8 and 'zip_bomb' or 'zip' end
          out[#out+1]={name,got}
        end
      end
    end
  end
  return out,nil
end

-- ---------------------------------------------------------------------------------------------------------------- the files
function M.text_of(data)
  if type(data)~='string' or #data>M.MAX_FILE or find(data,'%z') or Srv.utf8_len(data)==nil then return nil end
  if sub(data,1,3)=='\239\187\191' then return sub(data,4) end
  return data
end
local function lines(text)
  local o={}
  for l in string.gmatch(text..'\n','([^\n]*)\n') do o[#o+1]=l end
  return o
end
local function strip(v) return (string.gsub(string.gsub(v,'^[ \t\r]+',''),'[ \t\r]+$','')) end
local SINGLE={privatekey=true,publickey=true,presharedkey=true,endpoint=true}

function M.parse_conf(text)
  local sec,iface,peers=nil,{},{}
  if type(text)~='string' or text=='' or #text>M.MAX_FILE then return nil,'text' end
  for _,raw in ipairs(lines(text)) do
    local ln=strip(string.match(string.match(raw,'^[^#]*'),'^[^;]*'))
    if ln~='' then
      local s=string.match(ln,'^%[(%a+)%]$')
      if s then
        sec=string.lower(s)
        if sec=='peer' then peers[#peers+1]={} elseif sec~='interface' then return nil,'section' end
      else
        local k,v=string.match(ln,'^(%a+)[ \t]*=[ \t]*(.*)$')
        if k==nil or sec==nil then return nil,'line' end
        k=string.lower(k)
        local d=sec=='interface' and iface or peers[#peers]
        if k=='address' then d[k]=(d[k]~=nil and d[k]..',' or '')..v
        elseif d[k]~=nil and SINGLE[k] then return nil,'twice'
        else d[k]=v end
      end
    end
  end
  if #peers~=1 then return nil,'peers' end
  local p=peers[1]
  local priv,pub,psk=iface.privatekey,p.publickey,p.presharedkey
  if not I.valid_key(priv) or not I.valid_key(pub) or priv==pub or (psk~=nil and not I.valid_key(psk)) then return nil,'key' end
  local addrs={}
  for a in string.gmatch((iface.address or '')..',','([^,]*),') do
    a=string.gsub(string.gsub(a,'^[ \t]+',''),'[ \t]+$','')
    if a~='' and not find(a,':',1,true) then
      local x=I.address(a)
      if x==nil then return nil,'address' end
      addrs[#addrs+1]=x
    end
  end
  if #addrs==0 or #addrs>4 then return nil,'address' end
  local host,port=I.endpoint(p.endpoint)
  if host==nil then return nil,'endpoint' end
  if I.is_pool(host) then return nil,'pool' end
  local function num(v,lo,hi)
    if type(v)=='string' and find(v,'^%d+$') and #v<=5 and tonumber(v)>=lo and tonumber(v)<=hi then return tonumber(v) end
    return nil
  end
  return {proto='wg',host=host,port=port,pub=pub,psk=psk,keepalive=num(p.persistentkeepalive,1,65535),
    account={private_key=priv,address=addrs,mtu=num(iface.mtu,1280,1500) or I.DEFAULT_MTU}},nil
end

function M.base_name(name)
  local b=last_seg(name)
  if ext_of(lower(b)) then b=sub(b,1,#b-5) end
  for _,x in ipairs({'.udp','.tcp'}) do if sub(lower(b),-4)==x then b=sub(b,1,#b-4) end end
  b=string.gsub(string.gsub(b,'^ +',''),' +$','')
  return Srv.name_ok(b) and b or nil
end

local function remotes(text,resolve,names)
  local out,failed={},0
  for _,raw in ipairs(lines(text)) do
    local w={}
    for x in string.gmatch(raw,'%S+') do w[#w+1]=x end
    if #w>=2 and w[1]=='remote' and I.ipv4(w[2])==nil and I.valid_host(lower(w[2])) then
      local h=lower(w[2])
      if names[h]==nil then names[h]=resolve(h) or false end
      if names[h]==false then failed=failed+1
      else w[2]=names[h];raw=table.concat(w,' ') end
    end
    out[#out+1]=raw
  end
  return table.concat(out,'\n'),failed
end

local OVPN_SAME={'cipher','auth','comp_lzo','key_direction','tls','mtu'}
local function profile_of(prof,blobs,model,secrets)
  for _,e in ipairs(I.ov_entries(model)) do
    local s=secrets[e.secrets or '']
    local ok=type(s)=='table'
    if ok then for _,k in ipairs(OVPN_SAME) do if prof[k]~=e[k] then ok=false end end end
    if ok and (s.ca~=blobs.ca or s.tls~=blobs.tls) then ok=false end
    if ok and type(blobs.auth)=='string' then
      local u,p=P.login_text(blobs.auth)
      if u~=nil and (u~=s.user or p~=s.password) then ok=false end
    end
    if ok then return e end
  end
  return nil
end

local function same_new(a,b)  -- a12-111 (see py _same_new)
  for _,k in ipairs({'ca','tls','auth'}) do if a[k]~=b[k] then return false end end
  for _,k in ipairs(OVPN_SAME) do if a.opts[k]~=b.opts[k] then return false end end
  return true
end
-- a12-111 (owner 30.11, BACKLOG-110 item 30): the parsed new profile of a .ovpn no entry of the copy has (see py new_profile)
function M.new_profile(prof,blobs,names)
  local pid,plan=O.provider_detect(names,blobs.ca)
  local out={opts={},ca=blobs.ca,tls=blobs.tls,provider=pid,plan=plan}
  for _,k in ipairs(OVPN_SAME) do out.opts[k]=prof[k] end
  if type(blobs.auth)=='string' and P.login_text(blobs.auth)~=nil then out.auth=blobs.auth end
  return out
end

-- files = {{name,bytes|false}...} -> stash {["n"]=item}, rows, {name=IPv4}
function M.items(files,model,secrets,resolve)
  local m=I.upgrade(model)
  secrets=type(secrets)=='table' and secrets or {}
  local stash,rows,names,seen={},{},{},{}
  local groups={}  -- a12-111: {new profile, group id} of the new OpenVPN accounts of this upload
  local function row(fname,typ,result,key,why,item,k)
    local r={n=#rows,file=last_seg(fname),type=typ,result=result,code=C(key),why=why}
    if item~=nil then
      local hn=I.ipv4(item.host)==nil and item.host or nil
      r.name=item.name
      r.host=hn and (names[hn] or nil) or item.host
      r.host_name=hn or item.host_name
      r.port=item.port;r.transport=item.transport or 'udp';r.country=item.country
    end
    for a,b in pairs(k or {}) do r[a]=b end
    rows[#rows+1]=r
    if item~=nil and (result=='new' or result=='account') then stash[string.format('%.0f',r.n)]=item end
  end
  local function ip_of(h)
    if I.ipv4(h)~=nil then return h end
    if names[h]==nil then names[h]=resolve(h) or false end
    return names[h] or nil
  end
  local function wg_one(name,text,label)
    local it,why=M.parse_conf(text)
    if it==nil then return row(name,'wg','bad','OWN-UPLOAD-BAD',why) end
    local acc,have=it.account,nil
    for _,i in ipairs(m.identities or {}) do
      if have==nil and secrets['key:'..tostring(i.id)]==acc.private_key then have=i end
    end
    it.name=label
    it.country=(I.place(label,it.host,nil))
    if have~=nil and table.concat(have.address or {},',')~=table.concat(acc.address,',') then
      return row(name,'wg','bad','OWN-UPLOAD-BAD','address',nil,{account=have.id,account_new=false})
    end
    if have~=nil then it.account=have.id end
    local ip=ip_of(it.host)
    local k={account=have and have.id or nil,account_new=have==nil}
    if ip==nil then return row(name,'wg','bad','OWN-HOST-NOT-IPV4','resolve',nil,k) end
    for _,s in ipairs(m.servers or {}) do
      if k.dup==nil and s.pub==it.pub and s.host==ip and s.port==it.port and s.del~=true then k.dup=s.id end
    end
    local key='wg:'..it.pub..':'..ip..':'..string.format('%.0f',it.port)
    if k.dup~=nil or seen[key] then return row(name,'wg','dup','OWN-EDIT-DUP',k.dup~=nil and 'dup' or 'upload',it,k) end
    seen[key]=true
    row(name,'wg',have~=nil and 'account' or 'new','OWN-EDIT-ADDED',nil,it,k)
  end
  local function ovpn_one(name,text,label)
    local failed
    text,failed=remotes(text,resolve,names)
    local prof,blobs,bad=P.parse_profile(text)
    if bad~=nil then return row(name,'ovpn','bad','OWN-UPLOAD-BAD',(bad.reason=='remote' and failed>0) and 'resolve' or bad.reason) end
    local e=profile_of(prof,blobs,m,secrets)
    local hs,back={},{}
    for h in pairs(names) do hs[#hs+1]=h end
    table.sort(hs)
    for _,h in ipairs(hs) do if names[h] then back[names[h]]=h end end
    local newp,gid=nil,nil
    if e==nil then  -- a12-111: a new provider / account (see py)
      local dn={name}
      for _,s in ipairs(prof.servers) do if back[s.host] then dn[#dn+1]=back[s.host] end end
      for _,s in ipairs(prof.servers) do if type(s.x509)=='string' then dn[#dn+1]=s.x509 end end
      newp=M.new_profile(prof,blobs,dn)
      local g=nil
      for _,x in ipairs(groups) do if g==nil and same_new(x[1],newp) then g=x end end
      if g==nil then g={newp,'p'..string.format('%d',#groups+1)};groups[#groups+1]=g end
      newp,gid=g[1],g[2]
    end
    local strict=false
    if e~=nil then for _,s in ipairs(I.ov_hosts(e)) do if type(s.x509)=='string' then strict=true end end end
    for _,s in ipairs(prof.servers) do
      local hn=back[s.host]
      local it={proto='ovpn',host=hn or s.host,port=s.port,transport=s.proto,profile=e and e.id or nil,newprof=newp,x509=s.x509,
        x509_type=s.x509~=nil and s.x509_type or nil}
      if label~=nil then
        it.name=label
        if #prof.servers>1 then it.name=Srv.utf8_cut(label..' '..string.format('%.0f',s.port)..' '..s.proto,Srv.NAME_MAX) end
      end
      local _,c=I.host_place(s)
      it.country=c or (I.place(label,hn,nil))
      local k={account_new=false,profile=e and e.id or nil}
      if e==nil then
        k={account_new=true,group=gid,login=newp.auth~=nil and 'file' or 'need',provider=newp.provider,plan=newp.plan,
          warn=(not O.PROVIDERS[newp.provider].ovpn) and C('OWN-OVPN-PROVIDER-NO-OVPN') or nil}
      end
      if strict and s.x509==nil then row(name,'ovpn','bad','OWN-UPLOAD-BAD','x509',nil,k)
      else
        local key=I.ov_key(s)
        for _,e2 in ipairs(I.ov_entries(m)) do
          for _,h in ipairs(I.ov_hosts(e2)) do if k.dup==nil and I.ov_key(h)==key then k.dup=h.id end end
        end
        if k.dup~=nil or seen[key] then row(name,'ovpn','dup','OWN-EDIT-DUP',k.dup~=nil and 'dup' or 'upload',it,k)
        else
          seen[key]=true
          row(name,'ovpn',e~=nil and 'account' or 'new','OWN-EDIT-ADDED',nil,it,k)
        end
      end
    end
  end
  for _,f in ipairs(files) do
    local name,data=f[1],f[2]
    local ext=ext_of(lower(name))
    local typ=ext=='.conf' and 'wg' or (ext=='.ovpn' and 'ovpn' or nil)
    if typ==nil then row(name,nil,'bad','OWN-UPLOAD-BAD','type')
    else
      local text=data and M.text_of(data) or nil
      if text==nil then row(name,typ,'bad','OWN-UPLOAD-BAD',data and 'text' or 'size')
      elseif typ=='wg' then wg_one(name,text,M.base_name(name))
      else ovpn_one(name,text,M.base_name(name)) end
    end
  end
  local good={}
  for h,v in pairs(names) do if v then good[h]=v end end
  return stash,rows,good
end

function M.kind(name,data)
  local low=lower(name)
  if sub(low,-4)=='.zip' or sub(data,1,4)=='PK\3\4' then return 'zip' end
  return ext_of(low) and 'file' or nil
end
function M.name_safe(v)
  if type(v)~='string' or v=='' or find(v,'[%c/\\]') then return false end
  local n=Srv.utf8_len(v)
  return n~=nil and n<=128
end
return M
