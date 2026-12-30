-- A private, in-memory message between REAPER Lua invocations. Lengths
-- preserve opaque MIDI bytes and exact doubles. No Lua source, handles,
-- disk, project state or arbitrary metatables are accepted. Escape NUL
-- only at the string API boundary.
local wire={private=2*1024*1024,shared=180*1024}
local function pack(value,limit)
  local parts,bytes={},0
  local function put(s)
    bytes=bytes+#s
    assert(bytes<=limit)
    parts[#parts+1]=s
  end
  local function write(x,depth)
    assert(depth<16)
    local t=type(x)
    if t=="string" then put("s"..string.pack("<s4",x))
    elseif t=="number" then
      assert(math.abs(x)<math.huge)
      put(math.type(x)=="integer" and "i"..string.pack("<i8",x) or "d"..string.pack("<d",x))
    elseif t=="boolean" then put(x and "t" or "f")
    else
      assert(t=="table")
      local mt=getmetatable(x)
      assert(not mt or mt.__array)
      put(mt and "[" or "{")
      for k,v in pairs(x) do
        assert(type(k)=="string" or math.type(k)=="integer")
        write(k,depth+1)
        write(v,depth+1)
      end
      put("}")
    end
  end
  write(value,0)
  local s="o1"..table.concat(parts):gsub("[\0\1]",{["\0"]="\1a",["\1"]="\1b"})
  assert(#s<=limit)
  return s
end
local function unpackMessage(s,limit)
  assert(type(s)=="string" and #s<=limit and s:sub(1,2)=="o1" and not s:find("%z") and not s:find("\1$"))
  s=s:sub(3):gsub("\1(.)",function(c) assert(c=="a" or c=="b");return c=="a" and "\0" or "\1" end)
  local at=1
  local function read(depth)
    assert(depth<16)
    local tag=s:sub(at,at)
    at=at+1
    if tag=="t" or tag=="f" then return tag=="t" end
    if tag=="s" or tag=="d" or tag=="i" then
      local x
      x,at=string.unpack(tag=="s" and "<s4" or tag=="d" and "<d" or "<i8",s,at)
      if tag=="d" then assert(math.abs(x)<math.huge) end
      return x
    end
    assert(tag=="{" or tag=="[")
    local row,n={},0
    while s:sub(at,at)~="}" do
      local k=read(depth+1)
      assert((type(k)=="string" or math.type(k)=="integer") and row[k]==nil)
      row[k]=read(depth+1)
      n=n+1
    end
    at=at+1
    if tag=="[" then
      for i=1,n do assert(row[i]~=nil) end
      setmetatable(row,{__array=true})
    end
    return row
  end
  local out=read(0)
  assert(type(out)=="table" and at==#s+1)
  return out
end
function wire.pack(value,limit)
  local ok,encoded=pcall(pack,value,limit)
  if ok then return encoded end
end
function wire.read(data,limit)
  local ok,obj=pcall(unpackMessage,data,limit)
  if ok then return obj end
end
return wire
