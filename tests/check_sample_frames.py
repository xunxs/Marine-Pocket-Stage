"""Profile-independent exercise of the real panel loop including early exits."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import zlib

from lupa import lua54, lua55
from check_sample_index_ui import build_panel, gfx, start

PROBE = r"""
do
  local raw=collectgarbage
  local probe={raw=raw,tuned=0,restored=0,steps=0,wrong=0,calls=0}
  H.gc=probe
  function collectgarbage(kind,n)
    probe.calls=probe.calls+1
    if kind=="count" and probe.high then return 32768 end
    if kind=="setstepmul" then
      if n==216 then probe.restored=probe.restored+1 else probe.tuned=probe.tuned+1 end
    elseif kind=="step" then
      probe.steps=probe.steps+1
      if not raw("isrunning") then probe.wrong=probe.wrong+1 end
      if probe.fail then error("step failed") end
      return probe.stopStep or false
    elseif kind~="count" and kind~="isrunning" then
      probe.wrong=probe.wrong+1
    end
    if n==nil then return raw(kind) end
    return raw(kind,n)
  end
end
"""

FRAMES = r"""
local w,p=H.work,H.gc
local raw=p.raw
local use=_VERSION=="Lua 5.4" and collectgarbage~=nil
local oldPause,oldMul
if use then
  oldPause=raw("setpause",164)
  oldMul=raw("setstepmul",216)
end
local function check()
  if use then
    assert(raw("setpause",164)==164 and raw("setstepmul",216)==216,"changed GC settings")
    assert(p.tuned==p.restored and p.wrong==0)
  else
    assert(p.calls==0,"5.4 GC controls used outside 5.4")
  end
end
local function frame()
  H.time=H.time+.05
  _defer()
  check()
  assert(not H.err,H.err)
end
local root="C:/Timing/"
H.special[root]={files={"Kick_000001.wav"},dirs={}}
w:showSamples(true)
w:fileFolder(root)
frame()
local st=w.sampleIdx
local x=st.idx
assert(x:load(...))
assert(x.n==33024)
local temp=st.cachePath..".exercise"
assert(x:saveStart(temp))
reaper.time_precise=function() return H.time end
x.clock=function() H.time=H.time+.0003;return H.time end
local function saving()
  local prev=x.saveOp.written
  frame()
  assert(x.saveOp.written>prev,"stalled temporary file")
end
raw("stop")
local t=p.tuned
saving()
assert(not raw("isrunning") and p.steps==0 and p.tuned==t)
raw("restart")
if use then
  -- A different page, an audition or a drag must not spend the transfer's
  -- allowance. A perpetually busy transfer must eventually give it up.
  local live=w.sampleIdx
  local pending={saveOp={},n=33024}
  w.sampleIdx={idx=pending}
  for _,key in ipairs({"fileOpen","sample","playingFile","audition","compare","allSearch",
      "cargo","scrollGrab","sampleSplit","listenDrag","mixDrag","routingDrag","activeRack"}) do
    local prev=w[key]
    w[key]=key~="fileOpen"
    assert(not w:sampleIndexFrame(),key)
    w[key]=prev
  end
  assert(not pending.saveOp.sweep)
  local passes=0
  for i=1,181 do
    local guard <close> = w:sampleIndexFrame()
    if not guard then break end
    passes=passes+1
    guard:begin()
    guard:finish(H.time-.020)
  end
  check()
  assert(passes>0 and passes<=180 and p.steps==0 and not w:sampleIndexFrame())
  w.sampleIdx=live
  t=p.tuned
  local tick=w.sampleIndexTick
  w.sampleIndexTick=function() error("interrupted tick") end
  local passed,err=pcall(frame)
  assert(not passed and tostring(err):find("interrupted tick",1,true))
  check()
  w.sampleIndexTick=tick
  assert(p.tuned>t,"pacing not exercised")
  local width=gfx.w
  gfx.w=0
  local prev=p.steps
  saving()
  assert(p.steps==prev)
  gfx.w=width
end
saving()
if use then assert(p.steps>0 and p.steps<=256,"unexpected step count") end
for i=1,4 do
  w:fileFilter(i%2==0 and "snare" or "kick")
  saving()
  assert(w.sampleIdx==st and w.fileQuery==(i%2==0 and "snare" or "kick"))
end
w:fileAction("clear")
if use then
  local start=p.steps
  p.stopStep=true
  saving()
  assert(p.steps==start+1,"cycle did not stop")
  local passes=p.tuned
  saving()
  assert(p.steps==start+1 and p.tuned==passes,"second cycle in one save")
  p.stopStep=false
end
p.high=true
local first=p.tuned
w:sampleIndexReset(root)
assert(not x.saveOp and not io.open(temp..".tmp","rb"))
st=w.sampleIdx
x=st.idx
assert(x:loadStart(...))
st.phase="loading"
st.cacheState="loading"
x.clock=function() H.time=H.time+.0003;return H.time end
for i=1,3 do
  local n=x.loadOp.parsed
  if i==2 then raw("stop") end
  local active,steps=p.tuned,p.steps
  w:fileFilter(i==1 and "snare" or "kick")
  frame()
  assert(x.loadOp.parsed>n)
  if i==2 then
    assert(not raw("isrunning") and p.steps==steps and active==p.tuned)
    raw("restart")
  end
end
if use then
  assert(p.tuned>first)
  w:fileAction("clear")
  p.fail=true
  local before=p.steps
  frame()
  assert(p.steps==before+1,"failed GC step not isolated")
  frame()
  assert(p.steps==before+1,"GC retry after failure")
end
w:sampleIndexClose()
assert(not x.loadOp and raw("isrunning"))
check()
if use then
  raw("setpause",oldPause)
  raw("setstepmul",oldMul)
end
return p.tuned,p.steps
"""


def check_frames(code, vm, *, missing=False):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "Scripts" / "MarineVSTAGE").mkdir(parents=True)
        path = root / "frames.tsv"
        header = (b"MARINESAMPLEINDEX\t1\nschema\t1\nroot\tC:/Timing/\nsep\t/\n"
                  b"flags\tlimited=0\treason=\ncounts\trows=33024\tdirs=0\tfiles=33024\nrows\n")
        body = b"".join(b"F\t\tKick_%06d.wav\tWAV\tKICK\t\t\t\t\t\t\n" % i for i in range(33024))
        path.write_bytes(header + body + b"end\t33024\t%08x\n" % zlib.crc32(body))
        hook = PROBE + ("collectgarbage=nil\n" if missing else "")
        with patch.object(gfx, "lupa", vm), patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + hook):
            preview, host = start(code, root)
        preview.step(.06)
        print(vm.__name__, "missing" if missing else "regular", preview.rt.execute(FRAMES, path.as_posix()))
        assert not host.err, host.err


def main():
    code = build_panel.assemble()
    for vm, missing in ((lua54, False), (lua54, True), (lua55, False)):
        check_frames(code, vm, missing=missing)


if __name__ == "__main__":
    main()
