"""Bounded v1 cache I/O, snapshot reuse and Windows replacement failures."""
import tempfile
import zlib
from pathlib import Path

from lupa import lua54

SOURCE = Path(__file__).resolve().parents[1] / "src/panel/sample_index.lua"


CHECK_WRITES = r'''
local M,path=...
local open,rename,remove=io.open,os.rename,os.remove
local function contents(name)
  local f=open(name,"rb")
  if not f then return end
  local data=f:read("a")
  f:close()
  return data
end
local function put(name,str)
  local f=assert(open(name,"wb"))
  assert(f:write(str))
  assert(f:close())
end
local files={}
for i=1,259 do files[i]=("Kick_%03d.wav"):format(i) end
local opts={
  list=function() return files,{} end,
  metadata=function(n)
    local i=tonumber(n:match("(%d+)"))
    return {bpm=i%2==0 and 120.0 or 120,key="A\tm",bars=2,conf=2,src=1}
  end
}
local idx=M.new("C:/Cache/",opts)
local function finish()
  while idx:step(nil,0)=="scanning" do end
end
local function busy()
  local ok,err=idx:saveStart(path)
  assert(not ok and err=="busy")
  ok,err=idx:loadStart(path)
  assert(not ok and err=="busy")
end
idx:start()
finish()
local tmp,prev=path..".tmp",path..".prev"
local fail,writeN=false,0
io.open=function(name,mode)
  if name~=tmp or mode~="wb" then return open(name,mode) end
  if fail=="open" then return nil,"open" end
  local f=assert(open(name,mode))
  return {
    write=function(_,s,...)
      writeN=writeN+1
      if fail=="write" and s:sub(1,2)=="F\t" then return nil,"full" end
      return f:write(s,...)
    end,
    close=function()
      local ok=f:close()
      if fail=="close" then return nil,"full" end
      return ok
    end,
  }
end
-- Enforce Windows' no-overwrite semantics even on POSIX.
os.rename=function(a,b)
  if contents(b) then return nil,"exists" end
  if b==path and (fail=="rollback" or fail=="rename" and a==tmp) then return nil,"busy" end
  return rename(a,b)
end
assert(idx:save(path))
assert(writeN==7 and idx:cacheCurrent(path)) -- header + five blocks + trailer
local original=contents(path)
assert(original:find("120\tA\\tm",1,true) and original:find("120.0\tA\\tm",1,true))
assert(not idx:cacheCurrent(path..".other"))
local snapshot=idx.rows
idx:refresh()
busy()
finish()
assert(idx.rows==snapshot and idx:cacheCurrent(path))
assert(idx:verify())
busy()
idx:cancel()
assert(idx:cacheCurrent(path))
for _,mode in ipairs({"open","write","close","rename","rollback"}) do
  fail=mode
  local ok,err=idx:save(path)
  assert(not ok and err==(mode=="open" and "open" or (mode=="rename" or mode=="rollback") and "rename" or "write"),mode)
  assert(not idx.saveOp and not idx:cacheCurrent(path) and not contents(tmp))
  if mode=="rollback" then
    assert(not contents(path) and contents(prev)==original)
    local saved=M.new(idx.root,opts)
    assert(saved:load(path) and saved.files==259)
  else
    assert(contents(path)==original and not contents(prev))
  end
  fail=false
  assert(idx:save(path) and idx:save(path))
  assert(contents(path)==original and not contents(prev))
end
assert(idx:saveStart(path))
assert(idx:saveProgress(nil,0)=="writing")
idx:cancel()
assert(not contents(tmp) and contents(path)==original)
put(prev,"unrelated")
assert(not idx:save(path) and contents(prev)=="unrelated" and contents(path)==original)
assert(remove(prev))
assert(idx:save(path))
assert(remove(path))
assert(not idx:cacheCurrent(path))
put(path,original:sub(1,-3).."X\n")
assert(not idx:cacheCurrent(path))
put(path,(original:gsub("Cache/","Other/",1)))
assert(not idx:cacheCurrent(path))
put(path,"x"..original)
assert(not idx:cacheCurrent(path))
assert(idx:save(path))
files[1]="Snare_001.wav"
idx:refresh()
finish()
assert(idx.rows~=snapshot and not idx:cacheCurrent(path))
assert(idx:save(path))
local changed=contents(path)
assert(changed~=original)
local copy=M.new(idx.root,opts)
assert(copy:load(path) and copy:cacheCurrent(path))
assert(math.type(copy.rows.bpm[1])=="float" and math.type(copy.rows.bpm[2])=="integer")
assert(copy.rows.name[259]=="Snare_001.wav" and copy.rows.key[1]=="A\tm")
assert(copy:save(path) and contents(path)==changed)
copy.limited=true
assert(not copy:cacheCurrent(path))
io.open,os.rename=open,rename
'''


CHECK_READ = r'''
local M,path,ok,name=...
local open=io.open
local reads=0
io.open=function(p,mode)
  local f=open(p,mode)
  if not f then return end
  return {read=function(_,n)
    assert(type(n)=="number" and n<=16384)
    reads=reads+1
    return f:read(n)
  end,close=function() return f:close() end}
end
local idx=M.new("C:/Cache/",{list=function() return {"Old.wav"},{} end})
idx:start()
while idx:step(nil,0)=="scanning" do end
local snapshot=idx.rows
local result,err=idx:load(path)
io.open=open
if ok then
  assert(result,err)
  assert(idx.n==1 and idx.rows.name[1]==name and idx.rows.bpm[1]==120)
else
  assert(not result and err and idx.rows==snapshot and not idx.loadOp)
end
return reads
'''


CHECK_PAGES = r'''
local M,path,copy,changed,n=...
local root="C:/Cache/"
local files={}
local function filename(i) return ("Kick_%06d_Loop.wav"):format(i) end
for i=1,n do files[i]=filename(i) end
local opts={
  list=function(dir)
    if dir==root then return {},{"Pack"} end
    assert(dir==root.."Pack/")
    return files,{}
  end,
  metadata=function(name)
    assert(name==filename(n+1),"reparsed a survivor")
    return {bpm=80+(n+1)%60,bars=2,conf=2,src=1}
  end
}
local function check(idx,shift)
  assert(idx.files==n and idx.dirs==1 and idx.n==n+1)
  local r=idx.rows
  assert(#r.name==n+1 and #r.type==n+1 and not r.name[n+2])
  local count,keys=0,0
  for i,name in pairs(r.name) do
    count=count+1
    assert(i==count)
    if i==1 then
      assert(name=="Pack" and r.type[i]=="DIR")
    else
      local file=i-1+shift
      assert(name==filename(file) and r.rel[i]=="Pack/")
      assert(r.bpm[i]==80+file%60 and r.bars[i]==2 and r.conf[i]==2 and r.src[i]==1)
      assert(r.key[i]==(file%4096==0 and "Am" or nil))
      assert(r.cat[i]=="KICK" and r.type[i]=="WAV" and r.kind[i]=="LOOP")
    end
  end
  for i,key in pairs(r.key) do
    keys=keys+1
    assert(key=="Am" and i==keys*4096+1-shift)
  end
  assert(count==idx.n and keys==n//4096)
  for _,i in ipairs({2,32767,32768,32769,40960,40961,65535,65536,65537,73729,n+1}) do
    assert(idx:row(i).path==root.."Pack/"..filename(i-1+shift))
  end
end
local idx=M.new(root,opts)
assert(idx:load(path) and idx:cacheCurrent(path))
check(idx,0)
assert(idx:save(copy))
local function query(filter)
  local q=idx:query(filter)
  while idx:stepQuery(q,nil,0)=="scanning" do end
  assert(q.complete)
  for i,id in ipairs(q.cands) do assert(id==i+1) end
  assert(q.hits==n and #q.cands==n)
  return q
end
local first=query("kick")
local narrowed=query("kick wav")
assert(first.stale and narrowed.reused and not narrowed.exact and narrowed.cands==first.cands)
assert(narrowed.base==nil and narrowed.baseSize==n)
local function keyed(filter)
  local q=idx:query(filter)
  while idx:stepQuery(q,nil,0)=="scanning" do end
  assert(q.complete and q.reused and q.hits==n//4096)
  for i,id in ipairs(q.cands) do assert(id==i*4096+1) end
  return q
end
local sparse=keyed({text="kick",category="KICK",key="am",barsMin=2})
local further=keyed({text="kick loop",category="KICK",key="am",barsMin=2,bpmMin=80})
assert(further.baseSize==sparse.hits and sparse.hits==18)
idx:clearSnapshots()
assert(not query("kick wav").reused)
local before=idx.rows
assert(idx:verify())
while idx:stepVerify(nil,0)=="verifying" do end
assert(not idx.stale)
table.remove(files,1)
files[n]=filename(n+1)
idx:refresh()
while idx:step(nil,0)=="scanning" do end
assert(not idx.stale and not idx:cacheCurrent(copy) and idx.lastDiff.reused==n-1)
assert(before.name[2]==filename(1) and before.name[65537]==filename(65536))
check(idx,1)
assert(idx:save(changed))
local reloaded=M.new(root,opts)
assert(reloaded:load(changed))
check(reloaded,1)
'''


def check_pages(lua, module, head, path):
    # Build the original format independently of the current writer. A single
    # directory offsets every query chunk by one relative to the page edges.
    n = 73737
    header = head.split(b"\ncounts\t")[0] + b"\ncounts\trows=%d\tdirs=1\tfiles=%d\nrows\n" % (n + 1, n)

    def v1(start):
        rows = bytearray(b"D\t\tPack\n")
        for i in range(start, start + n):
            rows += b"F\tPack/\tKick_%06d_Loop.wav\tWAV\tKICK\tLOOP\t%d\t%s\t2\t2\t1\n" % (
                i, 80 + i % 60, b"Am" if i % 4096 == 0 else b"")
        return header + rows + b"end\t%d\t%08x\n" % (n + 1, zlib.crc32(rows))

    path.write_bytes(v1(1))
    copy, changed = path.with_suffix(".copy"), path.with_suffix(".changed")
    lua.execute(CHECK_PAGES, module, path.as_posix(), copy.as_posix(), changed.as_posix(), n)
    assert copy.read_bytes() == path.read_bytes()
    assert changed.read_bytes() == v1(2)


def check_ranges(lua, module, head, path):
    # The writer checks prefix, filename and metadata separately. The reader
    # checks a range within a block. Cover all eight tail lengths in both.
    head = head.split(b"\ncounts\t")[0] + b"\ncounts\trows=72\tdirs=8\tfiles=64\nrows\n"
    parts = [b"p" * n for n in range(1, 9)]
    rows = bytearray(b"".join(b"D\t\t" + p + b"\n" for p in parts))
    tails = set()
    for i in range(8):
        name = "夜".encode() + b"z" * i + b".wav"
        for j, part in enumerate(parts):
            line = b"F\t" + part + b"/\t" + name + b"\tWAV\tOTHER\t\t120\t" + b"a" * j + b"\t2\t1\t1\n"
            tails.add(len(line) % 8)
            rows += line
    assert len(tails) == 8
    data = head + rows + b"end\t72\t%08x\n" % zlib.crc32(rows)
    path.write_bytes(data)
    copy = path.with_suffix(".ranges")
    lua.execute("""
        local mod,path,copy=...
        local idx=mod.new("C:/Cache/",{list=function() return {},{} end})
        assert(idx:load(path) and idx.files==64 and idx.dirs==8)
        assert(idx:save(copy))
    """, module, path.as_posix(), copy.as_posix())
    assert copy.read_bytes() == data


def check(vm):
    lua = vm.LuaRuntime()
    module = lua.execute(SOURCE.read_text("utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "cache.tsv"
        lua.execute(CHECK_WRITES, module, path.as_posix())
        head = path.read_bytes().split(b"\nrows\n")[0].split(b"\ncounts\t")[0]
        head += b"\ncounts\trows=1\tdirs=0\tfiles=1\nrows\n"
        start = b"F\t\t"
        fields = b"\tWAV\tKICK\tLOOP\t120\tAm\t2\t2\t1\n"

        def payload(name):
            row = start + name.replace(b"\\", b"\\\\").replace(b"\t", b"\\t") + fields
            return head + row + b"end\t1\t%08x\n" % zlib.crc32(row)

        def read(data, name=None):
            path.write_bytes(data)
            return lua.execute(CHECK_READ, module, path.as_posix(), name is not None, name)

        # Cut in the middle of UTF-8, an escape, the last field and the trailer.
        block = 16384
        for suffix in ("深夜.wav".encode(), b"\t.wav", b"\\.wav"):
            name = b"a" * (block - len(head) - len(start) - 1) + suffix
            assert read(payload(name), name) == 3
        for pos in (0, 1, 14, 15, 16, 25, 37):
            name = b"k" * (block + pos - len(payload(b".wav"))) + b".wav"
            data = payload(name)
            assert len(data) == block + pos
            read(data, name)
            read(data[:-1], name)
            read(data + b"x")
            read(data[:-12])
        # Bad headers and isolated overlong records must fail in bounded I/O.
        assert read(head.replace(b"\nrows\n", b"\n") + b"F\tstuff\n" * 90000) == 1
        assert read(head + b"x" * 1000000) < 20
        read(payload(b"known.wav").replace(b"120", b"130"))
        check_ranges(lua, module, head, path)
        check_pages(lua, module, head, path)
    print(vm.__name__, "OK: bounded v1 reads, page boundaries, refresh, flags, rollback and retry")


if __name__ == "__main__":
    check(lua54)
