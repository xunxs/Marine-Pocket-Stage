"""A late tree read must not take ownership of the active sample results."""
from pathlib import Path
from tempfile import TemporaryDirectory

from check_sample_index_ui import build_panel, start


CASES = r"""
local w=H.work
w:showSamples(true)
assert(w:sampleBuildBadge({phase="scan",rawN=800})=="INDEX 800")
assert(w:sampleBuildBadge({phase="scan",rawN=24000})=="INDEX 24K")
assert(w:sampleBuildBadge({phase="mergeFile",rawN=24000,outN=16000})=="INDEX 66%")
local originalSort,maxBlock=table.sort,0
table.sort=function(rows,compare)
  local first=rows[1]
  if type(first)=="string" and first:match("%.wav$") or type(first)=="table" and first.sort then
    maxBlock=math.max(maxBlock,#rows)
  end
  return originalSort(rows,compare)
end
local base="C:/Overlap/"
local files={}
for i=5000,1,-1 do
  files[#files+1]=(i%2==0 and "Snare" or "Kick").."_"..i..".wav"
end
H.special[base]={files={},dirs={"Drums"}}
H.special[base.."Drums/"]={files=files,dirs={}}

local function finish(tree)
  for i=1,2000 do
    if tree then w:scanFiles() end
    w:sampleIndexTick(reaper.time_precise())
    local idx=w.sampleIdx.idx
    if not (w.searchBusy or idx.loadOp or idx.build or idx.saveOp or idx.verifyOp
        or tree and (w.scan or w.branchQueue[1])) then return end
  end
  error("browse or query never settled")
end
local function expand()
  w:fileFolder(base)
  finish(true)
  assert(#w.fileRows==1 and w.fileRows[1].dir)
  w:toggleFolder(w.fileRows[1],1)
  assert(w.branchQueue[1] and w.files[1].reading)
end
local function held(n)
  -- Advance the query to completion before delivering the folder result.
  finish(false)
  local rows=w.fileRows
  assert(w.fileDeep and #rows==n and w.branchQueue[1])
  finish(true)
  assert(w.files[1].open and not w.files[1].reading and #w.files[1].children==5000)
  assert(w.fileRows==rows and #w.fileRows==n,
    ("late branch replaced %d hits with %d rows"):format(n,#w.fileRows))
end
local function cleared()
  w:fileAction("clear")
  assert(#w.fileRows==5001 and not w.fileDeep)
  assert(w.fileRows[2].name=="Kick_1.wav" and w.fileRows[3].name=="Kick_3.wav")
  assert(w.fileRows[5001].name=="Snare_5000.wav" and w.fileRows[5001].parentIndex==1)
  local row=w.fileRows[5001]
  assert(row.depth==1 and row.category=="SNARE" and row.kind==nil and row.rel=="Drums/")
  assert(row.path==base.."Drums/Snare_5000.wav" and row.search=="drums snare 5000 wav")
end

-- DIR from the basket can predate the first library and its tree.
assert(not w.directory)
w:revealSample({path=base.."Drums/Kick_1.wav"})
finish(true)
w:fileAction("up")
assert(not w.directory and not w.hasAudio and #w.fileRows==0)

-- Warm index, rapid term change, then a late directory completion.
w:fileFolder(base)
finish(true)
w:fileFilter("snare")
finish(true)
local first=w.fileRows[1]
assert(#w.fileRows==2500)
w:starSample(first)
expand()
w:fileFilter("kick")
w:fileFilter("snare")
held(2500)
assert(w.fileRows==w.sampleIdx.result.rows and w.fileRows[1].path==first.path)
cleared()
expand()
w:fileFilter("no-such-sample")
held(0)
cleared()
expand()
w.fileCategory="KICK"
w:fileFilter("")
held(2500)
assert(w.fileRows[1].category=="KICK")
cleared()
expand()
w:favoriteSamples()
held(1)
assert(not w:sampleIndexBadge(1))
assert(w.fileRows[1].path==first.path)
w:favoriteSamples()
assert(#w.fileRows==5001)

-- A root rescan can also finish after an in-memory query. Do not reset its
-- position, replay the filter or briefly empty the list when that happens.
w:fileFolder(base)
w:fileFilter("snare")
finish(false)
local rows=w.fileRows
w.offsets[3]=32
finish(true)
assert(w.fileRows==rows and w.offsets[3]==32 and #rows==2500)

-- Revealing a hit can interrupt a pending search and an open child together.
expand()
w:fileFilter("snare")
w:revealSample(first)
finish(true)
w:fileAction("up")
finish(true)
assert(w.fileDeep and w.fileQuery=="snare" and #w.fileRows==2500)
cleared()

-- The opposite order still works when the user clears the filter early.
expand()
w:fileFilter("kick")
w:fileAction("clear")
finish(true)
assert(not w.fileDeep and #w.fileRows==5001)
assert(w.hasAudio)
w:revealSample(first)
finish(true)
w:fileAction("up")
assert(w.hasAudio and not w.fileDeep and #w.fileRows==5001)

-- Don't revive a stale set when a tag or the index changed during DIR.
w:metaSetFix(first.path,{bpm=125})
w.metaBpmMin,w.metaBpmMax,w.metaUnknown=120,130,false
w:fileFilter("snare")
finish(true)
assert(#w.fileRows==1 and w.fileRows[1].path==first.path)
w:revealSample(first)
finish(true)
w:metaSetFix(first.path,{bpm=90})
w:fileAction("up")
finish(true)
assert(w.fileDeep and #w.fileRows==0)
w:fileAction("clear")
w:fileFilter("snare")
finish(true)
w:revealSample(first)
finish(true)
files[1]="Tambourine.wav"
w:fileFolder(w.directory,true)
assert(w.returnSearch.dirty and not w.returnSearch.fileRows)
finish(true)
w:fileAction("up")
finish(true)
assert(w.fileDeep and w.fileQuery=="snare" and #w.fileRows==2499)
w:fileAction("clear")
finish(true)
assert(#w.fileRows==5001 and w.fileRows[1].open)
assert(w.fileRows[5001].path==base.."Drums/Tambourine.wav","old tree after refresh")
assert(w.fileRows[5001].rel=="Drums/" and w.fileRows[5001].parentIndex==1)
-- Clearing with a selection must not construct thousands of unused paths.
local playing=w.fileRows[5001]
w.sample,w.sampleRow={path=playing.path},playing
w:fileFilter("tambourine")
finish(true)
w:fileAction("clear")
assert(w.sample and not rawget(w.fileRows[4000],"path"))
-- Returning before the previous directory page was consumed must discard it.
expand()
w:scanFiles()
assert(w.branchQueue[1])
w:fileFilter("snare")
finish(false)
w:revealSample(w.fileRows[1])
finish(true)
files[1]="Zither.wav"
w:fileFolder(w.directory,true)
w:fileAction("up")
finish(true)
assert(#w.fileRows==2499)
w:fileAction("clear")
finish(true)
assert(w.fileRows[5001].path==base.."Drums/Zither.wav")

-- A deferred query uses the tempo at input, even on a hidden page. A
-- later tempo sync replaces that one result for all folders together.
local pack="C:/128BPM/"
H.special[pack]={files={"Kick.wav","Kick_120BPM.wav","Kick_140BPM.wav"},dirs={}}
assert(w:addLibrary(pack))
w:fileFolder(pack)
finish(true)
H.bpm=120
w.metaUnknown=false
w:setMetaNear(2)
H.bpm=140
finish(true)
assert(w.projBpm==120 and #w.fileRows==1 and w.fileRows[1].name=="Kick_120BPM.wav")
w:syncMetaTempo()
finish(true)
assert(w.projBpm==140 and #w.fileRows==1 and w.fileRows[1].name=="Kick_140BPM.wav")
w:fileFolder(base)
finish(true)
-- Favourites from a different library must never inherit its root name.
local untagged=pack.."Kick.wav"
assert(w:metaFor(untagged).bpm==nil)
w:metaSetFix(untagged,{bpm=131})
assert(w:metaFor(untagged).bpm==131)
w:metaSetFix(untagged,{})
assert(w:metaFor(untagged).bpm==nil)

-- The nearest pack has the same meaning in the tree, an opened subfolder,
-- favourites, a cold search, and an index saved with the old outer category.
local kits="D:/Packs/"
local sub=kits.."Drums/Kicks/"
H.special[kits]={files={},dirs={"Drums"}}
H.special[kits.."Drums/"]={files={},dirs={"Kicks"}}
H.special[sub]={files={"01.wav","Snare_02.wav"},dirs={}}
assert(w:addLibrary(kits))
w:fileFolder(kits)
finish(true)
w:toggleFolder(w.fileRows[1],1)
finish(true)
w:toggleFolder(w.fileRows[2],2)
finish(true)
assert(w.fileRows[3].path==sub.."01.wav" and w.fileRows[3].category=="KICK")
w.fileCategory="KICK"
w:fileFilter("")
finish(true)
assert(#w.fileRows==1 and w.fileRows[1].path==sub.."01.wav","nested category")
local st=w.sampleIdx
st.idx.rows.cat[w.fileRows[1].index]="PERC"
assert(st.idx:save(st.cachePath))
w:sampleIndexReset(kits)
finish(true)
assert(w.sampleIdx.loadedFromCache and #w.fileRows==1 and w.fileRows[1].path==sub.."01.wav")
w:fileFolder(sub)
finish(true)
assert(w.fileRows[1].rel=="" and w.fileRows[1].category=="KICK" and w.fileRows[2].category=="SNARE")
-- A folder token can keep a playing match even inside the folder itself.
w.sample,w.sampleRow={path=sub.."01.wav"},w.fileRows[1]
w.playingFile=w.sample.path
w:fileFilter("kicks 01")
finish(true)
assert(#w.fileRows==1 and w.playingFile==sub.."01.wav" and w.sample)
w:fileFilter("snare")
finish(true)
assert(not w.sample and not w.playingFile)
w:fileAction("clear")
w:starSample(w.fileRows[1])
w:favoriteSamples()
w.fileCategory="KICK"
w:fileFilter("")
assert(#w.fileRows==1 and w.fileRows[1].path==sub.."01.wav")

-- Retyping during the last library's build must show earlier hits first,
-- and resume the same build. The same holds for a cache read.
local big="E:/Large/"
H.special[big]={files=files,dirs={}}
local large=assert(w:addLibrary(big))
w:libraryHomeView()
local function startLarge(load)
  w:fileFilter("snare")
  for i=1,1000 do
    w:sampleIndexTick(reaper.time_precise())
    if w.allSearch and w.allSearch.current==large then break end
  end
  assert(w.allSearch.current==large)
  assert(w:sampleIndexBadge(0)=="SCAN 3/3")
  local idx=large.index.idx
  if load then
    assert(idx.loadOp and idx:loadProgress(reaper.time_precise(),0)=="loading")
    assert(idx.loadOp.parsed>0)
  else
    assert(idx:step(reaper.time_precise(),0)=="scanning")
    assert(idx:step(reaper.time_precise(),0)=="scanning")
    assert(idx.build.job.page or idx.build.rawN>0)
  end
  w:fileFilter("k")
  for i=1,10 do
    w:sampleIndexTick(reaper.time_precise())
    if w.fileRows[1] then break end
  end
  assert(w.fileRows[1] and w.fileRows[1].root==pack)
  assert(w:sampleIndexBadge(1)=="SCAN 1/3")
  assert(large.index and large.index.idx==idx and (load and idx.loadOp or idx.build),"restarted last library")
  return idx
end
for _,load in ipairs({false,true}) do
  if load then large.index=nil end
  local idx=startLarge(load)
  w:fileFilter("kick")
  finish(true)
  assert(large.index.idx==idx and large.index.cacheState==(load and "loaded" or "saved"))
  assert(w.fileRows[1].root==pack and w.fileRows[#w.fileRows].root==big)
  assert(#w.fileRows==2505 and not w.allSearch and not w.searchBusy)
end
large.index=nil
local loading=startLarge(true)
w:fileAction("clear")
assert(not loading.loadOp and not large.index and not w.allSearch and not w.searchBusy)

-- Leaving a registered library after its first hits must close file handles.
-- On return only unfinished work should restart, using the committed rows.
do
  local path="F:/Session/"
  local names={}
  for i=1,1536 do names[i]="Snare_"..i..".wav" end
  H.special[path]={files=names,dirs={}}
  local current=assert(w:addLibrary(path))
  local other=assert(w:libraryFor(pack))
  local function switch()
    w:libraryPick(other)
    finish(true)
    assert(w.sampleIdx==other.index)
  end
  local function pauseWhen(op)
    for _=1,2000 do
      w:sampleIndexTick(reaper.time_precise())
      if w.sampleIdx.idx[op] then return w.sampleIdx end
    end
    error("missing background task "..op)
  end
  w:libraryPick(current)
  w:fileFilter("snare")
  local s=pauseWhen("saveOp")
  local snap=s.idx.rows
  assert(s.idx:saveProgress(reaper.time_precise(),0)=="writing")
  local temp=s.idx.saveOp.tmp
  switch()
  assert(not s.idx.saveOp and not io.open(temp,"rb"))
  w:libraryPick(current)
  assert(w.sampleIdx==s and s.idx.rows==snap and not s.idx.build and not s.idx.loadOp)
  assert(s.idx.saveOp and s.idx.saveOp.row==1 and w:sampleIndexBadge(0)=="SAVE 0%","lost save after switching")
  w:fileFilter("snare")
  finish(true)
  assert(#w.fileRows==1536 and s.cacheState=="saved" and not s.idx.saveOp)

  w:sampleIndexReset(path)
  assert(w.sampleIdx.idx.loadOp)
  local check=pauseWhen("verifyOp")
  local before=check.idx.rows
  assert(check.idx:stepVerify(reaper.time_precise(),0)=="verifying")
  switch()
  assert(not check.idx.verifyOp)
  names[#names+1]="Snare_extra.wav"
  w:libraryPick(current)
  assert(w.sampleIdx==check and check.idx.rows==before and not check.idx.loadOp)
  assert(check.idx.verifyOp and w:sampleIndexBadge(0)=="CHECK...","lost check after switching")
  finish(true)
  assert(check.idx.stale and check.idx.staleInfo.added==1)

  w:sampleIndexRequestRefresh()
  assert(check.idx:step(reaper.time_precise(),0)=="scanning")
  switch()
  assert(not check.idx.build)
  w:libraryPick(current)
  assert(w.sampleIdx==check and check.idx.rows==before and not check.idx.loadOp,"reread a committed library")
  assert(check.idx.build and check.idx.build.refresh,"lost requested refresh")
  w:fileFilter("extra")
  finish(true)
  assert(#w.fileRows==1 and w.fileRows[1].path==path.."Snare_extra.wav")
  assert(not check.idx.stale and check.cacheState=="saved" and check.lastDiff.added==1)
  local saved=check.idx.rows
  switch()
  w:libraryPick(current)
  assert(w.sampleIdx==check and check.idx.rows==saved)
  assert(not (check.idx.build or check.idx.loadOp or check.idx.saveOp or check.idx.verifyOp))
  finish(true)

  -- A no-change refresh still checks the directory and publishes a fresh
  -- query. Only a confirmed cache can skip the second write.
  local writes,locked,open=0,false,io.open
  io.open=function(file,mode)
    if file==check.cachePath..".tmp" and mode=="wb" then
      writes=writes+1
      if locked then return nil,"busy" end
    end
    return open(file,mode)
  end
  local function refresh()
    w:fileFilter("extra")
    local gen=check.idx.generation
    w:fileAction("pick",true)
    finish(true)
    assert(check.idx.generation>gen and check.idx.rows==saved and check.event=="refresh")
    assert(check.lastDiff.reused==#names and #w.fileRows==1)
  end
  refresh()
  assert(writes==0 and check.cacheState=="saved")
  assert(os.remove(check.cachePath))
  locked=true
  refresh()
  assert(writes==1 and check.cacheState=="error" and check.cacheError=="open")
  locked=false
  refresh()
  assert(writes==2 and check.cacheState=="saved" and not check.cacheError)
  local f=assert(open(check.cachePath,"r+b"))
  assert(f:seek("end",-2))
  assert(f:write("X\n") and f:close())
  refresh()
  assert(writes==3 and check.idx:cacheCurrent(check.cachePath))
  io.open=open
end

-- The sticky parent of a file below an expanding pack must move with it.
local siblings="C:/Siblings/"
H.special[siblings]={files={"root.WaV"},dirs={"B","A"}}
H.special[siblings.."A/"]={files=files,dirs={}}
H.special[siblings.."B/"]={files={"two.wav","one.v2.FlAc"},dirs={}}
w:fileFolder(siblings)
finish(true)
local a,b=w.fileRows[1],w.fileRows[2]
w:toggleFolder(b,2)
finish(true)
local two=w.fileRows[4]
assert(b.dir and b.type=="DIR" and w.fileRows[3].type=="FLAC" and two.dir==false)
assert(two.name=="two.wav" and two.parentIndex==2 and two.depth==1)
w:toggleFolder(a,1)
finish(true)
assert(#w.fileRows==5005 and w.fileRows[2].parentIndex==1 and w.fileRows[5001].depth==1)
assert(w.fileRows[5004]==two and two.parentIndex==5002 and w.fileRows[two.parentIndex]==b)
assert(w.fileRows[5005].depth==0 and not w.fileRows[5005].parentIndex and w.fileRows[5005].type=="WAV")
w:toggleFolder(a,1)
assert(w.fileRows[4]==two and two.parentIndex==2)
w:toggleFolder(a,1)
assert(w.fileRows[5004]==two and w.fileRows[two.parentIndex]==b)

-- Two compact file runs surround a nested directory. Keep the exact
-- audition path without walking all the same-named items in its sibling.
do
  local root="C:/Spans/"
  local names={"HAT.wav","hat.wav","01.wav","1.wav","深夜.wav"}
  for i=5000,1,-1 do names[#names+1]=("Tail_%d.wav"):format(i) end
  H.special[root]={files={"last.wav"},dirs={"B","A"}}
  H.special[root.."A/"]={files=names,dirs={"Inner"}}
  H.special[root.."A/Inner/"]={files={"middle.wav"},dirs={}}
  H.special[root.."B/"]={files=names,dirs={}}
  local mt,made=setmetatable,0
  setmetatable=function(row,m)
    if m and m.browse then made=made+1 end
    return mt(row,m)
  end
  w:fileFolder(root)
  finish(true)
  local a,b=w.fileRows[1],w.fileRows[2]
  w:toggleFolder(b,2)
  finish(true)
  local selected=w.fileRows[#w.fileRows-1]
  assert(selected.path==root.."B/深夜.wav" and selected.parentIndex==2)
  w:toggleFolder(a,1)
  finish(true)
  w:toggleFolder(w.fileRows[2],2)
  finish(true)
  local count=#names
  assert(#w.fileRows==2*count+5 and w.fileRows[3].name=="middle.wav")
  assert(w.fileRows[3].depth==2 and w.fileRows[3].parentIndex==2)
  assert(w.fileRows[4].name=="01.wav" and w.fileRows[5].name=="1.wav")
  assert(w.fileRows[6].name=="HAT.wav" and w.fileRows[7].name=="hat.wav")
  assert(w.fileRows[count+3].path==root.."A/深夜.wav" and w.fileRows[count+4]==b)
  assert(w.fileRows[2*count+4]==selected and selected.parentIndex==count+4)
  assert(w.fileRows[2*count+5].name=="last.wav" and w.fileRows[2*count+6]==nil)
  assert(not rawget(w.fileRows,4000) and not rawget(w.fileRows,count+4000))
  w.sample,w.sampleRow={path=selected.path},selected
  w:fileFilter("深夜")
  finish(true)
  assert(w.sample and #w.fileRows==2)
  w:fileAction("clear")
  assert(w.sample and w.fileRows[#w.fileRows-1]==selected and made>0 and made<64,made)
  w:toggleFolder(b,count+4)
  w.sample,w.sampleRow={path=selected.path},selected
  w:fileFilter("")
  assert(not w.sample,"an identically named file in the open sibling must not keep a hidden selection")
  w:toggleFolder(b,count+4)
  assert(w.fileRows[#w.fileRows-1]==selected)
  local n=0
  for i,row in pairs(w.fileRows) do n=n+1;assert(n==i and row.name) end
  assert(n==2*count+5)

  -- A subdirectory plus 4095 files also totals 4096. Crossing that
  -- boundary must not defer thousands of row creations to one flatten.
  local mixed="C:/Mixed/"
  H.special[mixed]={files=table.move(names,1,4095,1,{}),dirs={"Inner"}}
  local flatten=w.flattenLibrary
  w.flattenLibrary=function(self)
    local before=made
    flatten(self)
    assert(made-before<4,"large materialisation in flatten")
  end
  w:fileFolder(mixed)
  finish(true)
  assert(#w.fileRows==4096 and w.fileRows[1].dir and not w.fileRows[4096].dir)
  w.flattenLibrary,setmetatable=flatten,mt
end

-- Start typing before the first draw. One missing draw may defer a new
-- scan once, but not leave a search waiting indefinitely for the browser.
do
  local root="C:/Immediate/"
  H.special[root]={files={},dirs={"Pack"}}
  H.special[root.."Pack/"]={files=files,dirs={}}
  w:fileFolder(root)
  w:fileFilter("kick")
  local clock,opened=reaper.time_precise,w.fileOpen
  local now=clock()
  reaper.time_precise=function() return now end
  w.fileOpen=true
  local build=w.sampleIdx.idx.build
  w:sampleIndexTick(now)
  assert(w.scan.yielded and not w.scan.started and build.rawN==0)
  w:sampleIndexTick(now)
  assert(build.job.path==root.."Pack/" and build.job.page)
  w:scanFiles()
  assert(not w.scan.started,"hidden root displaced the active pack")
  reaper.time_precise,w.fileOpen=clock,opened
  finish(true)
  assert(#w.fileRows==2500 and w.fileRows[1].name=="Kick_1.wav")
  w:fileAction("clear")
  assert(#w.fileRows==1 and w.fileRows[1].name=="Pack")
end

-- The real loop ticks the index first, then draws the browser if due.
-- Simulate a slow host lookup in the parent during the child's first page.
for _,mode in ipairs({"search","clear","skip"}) do
  local root="C:/Priority_"..mode.."/"
  H.special[root]={files={},dirs={"Pack"}}
  H.special[root.."Pack/"]={files=files,dirs={}}
  w:fileFolder(root)
  finish(true)
  local clock,list=reaper.time_precise,reaper.EnumerateSubdirectories
  local now=clock()
  reaper.time_precise=function() return now end
  w:toggleFolder(w.fileRows[1],1)
  w:scanFiles()
  local branch=w.branchQueue[1]
  assert(branch and branch.page and not branch.page.ready)
  w:fileFilter("kick")
  reaper.EnumerateSubdirectories=function(path,i)
    if path==root and i==0 then now=now+.030 end
    return list(path,i)
  end
  w:sampleIndexTick(now)
  assert(w.sampleIdx.idx.build.job.path==root)
  if mode=="search" then
    local at=H.dirReads+H.fileReads
    w:scanFiles()
    assert(H.dirReads+H.fileReads==at,"hidden branch evicted the active directory")
    w:sampleIndexTick(now)
    assert(w.sampleIdx.idx.build.job.path==branch.dir)
  elseif mode=="clear" then
    w:fileAction("clear")
  else
    -- No draw on this tick. A later frame must not inherit its hold.
    w:sampleIndexClose()
    w:sampleIndexTick(now)
  end
  local at=H.dirReads+H.fileReads
  w:scanFiles()
  assert(H.dirReads+H.fileReads>at,"tree read did not resume: "..mode)
  reaper.time_precise,reaper.EnumerateSubdirectories=clock,list
  finish(true)
  if mode=="search" then assert(#w.fileRows==2500) end
  w:fileAction("clear")
  assert(#w.fileRows==5001 and w.fileRows[2].parentIndex==1)
end
-- Large ordinary searches expose a prefix without building every view.
-- Cover both sides of the 32k slot collision and retain this exact snapshot
-- across edits, a scoped search in DIR and a refresh of the index.
do
  local root="C:/LargeView/"
  local names={}
  for i=1,33023 do names[i]=("Kick_%05d.wav"):format(i) end
  H.special[root]={files={},dirs={"A","B"}}
  H.special[root.."A/"]={files=names,dirs={}}
  H.special[root.."B/"]={files={"Kick_33024.wav"},dirs={}}
  w:fileFolder(root)
  finish(true)
  for _,s in ipairs({"_", "-", ".", "　"}) do
    w:fileFilter(s)
    assert(not w.fileDeep and not w.searchBusy and #w.fileRows==2)
    assert(not w.sampleIdx.idx.build and not w.sampleIdx.views)
  end
  w.fileCategory="KICK"
  w:fileFilter("_")
  assert(w.fileDeep and w.searchBusy)
  for i=1,4000 do
    w:sampleIndexTick(reaper.time_precise())
    if #w.fileRows>0 then break end
  end
  local partial=w.fileRows
  assert(#partial==6000 and w.searchBusy and partial[6001]==nil)
  assert(not rawget(partial,1) and partial[1].name==names[1])
  w.fileCategory=nil
  w:fileFilter("kick")
  finish(true)
  assert(#partial==6000 and partial[6001]==nil)
  local rows=w.fileRows
  assert(#rows==33024 and rows[0]==nil and rows[33025]==nil and rows.other==nil)
  local count=0
  for k in pairs(w.sampleIdx.views) do if type(k)=="number" then count=count+1 end end
  assert(count<=2,"materialised invisible results")
  local held=rows[1]
  local path=root.."A/"..names[1]
  assert(held.path==path and rows[32769].index==held.index+32768)
  assert(rows[1]~=held and w:sameSample(rows[1],held) and held.path==path)
  local last=rows[#rows]
  assert(last.path==root.."B/Kick_33024.wav")
  local listen,visited=w.listen
  w.listen=function(_,row) visited=row end
  w.offsets[3]=32768
  w:stepSampleDir(1)
  assert(visited and visited.name==names[32769])
  w.listen=listen
  w:revealSample(last)
  finish(true)
  w:fileFilter("33024")
  finish(true)
  assert(#w.fileRows==1 and w.fileRows[1].path==last.path)
  w:fileAction("up")
  finish(true)
  assert(w.fileRows==rows and #rows==33024 and w.offsets[3]==32768)
  w:revealSample(held)
  finish(true)
  w:fileFilter("kick")
  finish(true)
  local scoped=w.fileRows
  assert(#scoped==33023 and scoped[32769].path==rows[32769].path and not rawget(scoped,1))
  assert(w.sampleIdx.result.q.hits==33024 and #w.sampleIdx.result.filtered==33023)
  w:fileAction("up")
  finish(true)
  assert(w.fileRows==rows and rows[33024].path==last.path and #scoped==33023)
  count=0
  for i,r in pairs(rows) do
    count=count+1
    assert(i==count and r.name==(names[i] or last.name))
  end
  assert(count==#rows and held.path==path)
  w:fileFilter("kick")
  w:sampleIndexTick(reaper.time_precise())
  assert(w.sampleIdx.result.q.exact and #w.fileRows==33024)
  assert(not rawget(w.fileRows,1) and w.fileRows[32769].path==rows[32769].path)
  finish(true)
  -- Let one search slice see more than 6000 but fewer than all matches.
  -- Every edit supersedes that query while SAVE still advances each tick.
  local st=w.sampleIdx
  local idx=st.idx
  idx:clearSnapshots()
  assert(idx:saveStart(st.cachePath))
  local clock,engineClock=reaper.time_precise,idx.clock
  local stamp=clock()
  reaper.time_precise=function() return stamp end
  idx.clock=function() stamp=stamp+.0003;return stamp end
  w:fileFilter("kick")
  w:sampleIndexTick(stamp)
  local early,q=w.fileRows,st.result.q
  assert(not q.complete and q.hits>6000 and q.hits<33024 and #early==6000)
  assert(early[6000].name==names[6000] and not early[6001] and idx.saveOp.written>0)
  for i=1,18 do
    local at=idx.saveOp.written
    w:fileFilter(i%2==0 and "33024" or "kick")
    w:sampleIndexTick(stamp)
    assert(idx.saveOp.written>at and #early==6000 and q.stale)
  end
  reaper.time_precise,idx.clock=clock,engineClock
  finish(true)
  assert(st.cacheState=="saved" and idx:cacheCurrent(st.cachePath))
  assert(#w.fileRows==1 and w.fileRows[1].path==last.path)
  w:fileFilter("kick")
  finish(true)
  names[1]="Hat_00001.wav"
  w:fileAction("pick",true)
  finish(true)
  assert(#w.fileRows==33023 and w.fileRows[1].name==names[2])
  assert(rows[1].path==path and rows[#rows].path==last.path and held.path==path)
  w:fileAction("clear")
end
table.sort=originalSort
assert(maxBlock>0 and maxBlock<=256,"directory sorting was not split into runs")
w:sampleIndexClose()
"""


def main():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "Scripts" / "MarineVSTAGE").mkdir(parents=True)
        p, h = start(build_panel.assemble(), root)
        for _ in range(2):
            p.step(.06)
        p.rt.execute(CASES)
        assert not h.err, h.err
    print("OK: late reads, filters, favourites, DIR/BACK, tempo, playback, multi-library retyping and interrupted cache tasks")


if __name__ == "__main__":
    main()
