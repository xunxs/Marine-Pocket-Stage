-- Some VST3 serializers make a fresh ZIP at every read. A strictly timed
-- single-entry archive can be checked against the *original* raw fingerprint
-- by reproducing its two clock fields in a private comparison string. No
-- track, plug-in state, RPP, or audio is ever written here.
local alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
local digit={}
for i=1,64 do digit[alphabet:byte(i)]=i-1 end
local function decode(s)
  if #s%4~=0 or not s:match("^[A-Za-z0-9+/]+=*$") then return end
  local n=s:sub(-2)=="==" and 2 or s:sub(-1)=="=" and 1 or 0
  if n>0 and s:find("=",1,true)~=#s-n+1 then return end
  local bytes={}
  for i=1,#s,4 do
    local a,b,c,d=s:byte(i,i+3)
    local v=digit[a]<<18 | digit[b]<<12 | (digit[c] or 0)<<6 | (digit[d] or 0)
    if i+3==#s and v & ((1<<(8*n))-1)~=0 then return end
    bytes[#bytes+1]=string.pack(">I3",v)
  end
  return table.concat(bytes):sub(1,#s//4*3-n)
end

local function dos(epoch)
  local t=os.date("*t",epoch)
  if t.year<1980 or t.year>2107 then return end
  return t.sec//2 | t.min<<5 | t.hour<<11 | t.day<<16 | t.month<<21 | (t.year-1980)<<25
end

-- All positions below are one-based. No extraction, decompression, or file
-- access. Unknown layouts, encryption, ZIP64, comments, extra fields and
-- ambiguous headers take the ordinary byte-exact path.
local function archive(s)
  local a=s:find("PK\3\4",1,true)
  local e=s:find("PK\5\6",1,true)
  if not a or not e or e<a+76 or e+21>#s or s:find("PK\3\4",a+1,true)
      or s:find("PK\5\6",e+1,true) then return end
  local disk,dirDisk,count,total,size,offset,comment=string.unpack("<I2I2I2I2I4I4I2",s,e+4)
  local c=a+offset
  if disk~=0 or dirDisk~=0 or count~=1 or total~=1 or comment~=0 or c+size~=e
      or size<47 or c<a+31 or s:sub(c,c+3)~="PK\1\2" then return end
  local version,flags,method,stamp,crc,packed,raw,name,extra=string.unpack("<I2I2I2I4I4I4I4I2I2",s,a+4)
  local check,n,m,len,x,note,volume,_,_,relative=string.unpack("<I4I4I4I2I2I2I2I2I4I4",s,c+16)
  if version~=20 or flags & ~0x808~=0 or method~=8 or raw==0xffffffff
      or name==0 or len~=name or size~=46+name or extra+x+note+volume+relative~=0
      or s:sub(a+4,a+13)~=s:sub(c+6,c+15) or s:sub(a+30,a+29+name)~=s:sub(c+46,e-1)
      or n==0 or m==0 or m==0xffffffff then return end
  local finish=a+30+name+n
  if flags & 8~=0 then
    if crc+packed+raw~=0 or finish+16~=c or s:sub(finish,finish+3)~="PK\7\8"
        or s:sub(finish+4,c-1)~=s:sub(c+16,c+27) then return end
  elseif finish~=c or check~=crc or n~=packed or m~=raw then return end
  return stamp,a+10,c+12
end

-- Change only the bits encoding four timestamp bytes. Preserve wrapping,
-- padding and the adjacent data bits, even across a REAPER line boundary.
local function atTime(text,raw,pos,stamp)
  local first=(pos-1)//3*3+1
  local bytes=raw:sub(first,pos-1)..string.pack("<I4",stamp)..raw:sub(pos+4,first+5)
  local function quartet(i)
    local v=string.unpack(">I3",bytes,i)
    local function char(shift) local n=(v>>shift & 63)+1;return alphabet:sub(n,n) end
    return char(18)..char(12)..char(6)..char(0)
  end
  local i=(first-1)//3*4+1
  return text:sub(1,i-1)..quartet(1)..quartet(4)..text:sub(i+8)
end

local function wrap(text)
  local lines={}
  for i=1,#text,280 do lines[#lines+1]=text:sub(i,i+279) end
  return table.concat(lines,"\n")
end

-- The initial tag always covers the unmodified chunk. Additional private
-- evidence binds the observed clock, exact field positions and revision.
-- On recheck use one fold of the complete project, including all payloads.
return function(previous,revision,fold)
  local original,epoch,layout,rev=previous:match("^(%x+)z(%d+)z(%x+)z(r%d+)$")
  if previous~="" and not original then return end
  local reference=epoch and revision==rev and dos(tonumber(epoch))
  local limit,places=65536,5381
  local captured,adjusted
  local function map(index,chunk,started,finished)
    if (original and not reference) or limit<=0 or not chunk:find('\n<VST "VST3',1,true) then return chunk end
    local now=dos(started)
    if not now or (started~=finished and now~=dos(finished)) then return chunk end
    local pos,keep,out=1,1,{}
    while limit>0 do
      local i=chunk:find('\n<VST "VST3',pos,true)
      if not i then break end
      pos=i+1
      if not chunk:match('^<VST "VST3i?:',pos) then goto skip end
      local h=chunk:find("\n",pos,true)
      local b=h and chunk:find("\n",h+1,true)
      if not b or b-h>1025 then goto skip end
      -- Fast rejection only. PK\3\4 in each base64 alignment. Decode
      -- just a bounded VST state, never the rest of a large track.
      local head=chunk:sub(b+1,b+280)
      if not (head:find("UEsDB",1,true) or head:find("BLAwQ",1,true) or head:find("QSwME",1,true)) then goto skip end
      local header=decode(chunk:sub(h+1,b-1))
      if not header or #header<12 then goto skip end
      local length=string.unpack("<I4",header,#header-11)
      if length<100 or length>limit then goto skip end
      local chars=(length+2)//3*4
      local last=b+chars+(chars-1)//280
      if chunk:sub(last+1,last+1)~="\n" then goto skip end
      local encoded=chunk:sub(b+1,last)
      local text=encoded:gsub("\n","")
      if #text~=chars or encoded~=wrap(text) then goto skip end
      limit=limit-length
      local raw=decode(text)
      if not raw or #raw~=length then goto skip end
      local stamp,left,right=archive(raw)
      if stamp~=now or (captured and dos(captured)~=now) then goto skip end
      captured=started
      places=fold(places,string.pack("<i4I4I4I4",index,b,left,right))
      if reference and reference~=now then
        adjusted=true
        text=atTime(atTime(text,raw,left,reference),raw,right,reference)
        out[#out+1]=chunk:sub(keep,b)
        out[#out+1]=wrap(text)
        keep=last+1
      end
      pos=last+1
      ::skip::
    end
    if keep==1 then return chunk end
    out[#out+1]=chunk:sub(keep)
    return table.concat(out)
  end
  local function result(tag)
    if not original and captured then
      return tag.."z"..captured.."z"..string.format("%016x",places).."z"..revision
    end
    if original==tag and (not adjusted or
        (revision==rev and layout==string.format("%016x",places) and captured>=tonumber(epoch))) then
      return previous
    end
    return tag
  end
  return {map=map,result=result}
end
