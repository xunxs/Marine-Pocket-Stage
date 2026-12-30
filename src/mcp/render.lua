-- Fixed startup script for a disposable offline instance. No bridge, no
-- arbitrary actions. Use the host planner and writer on a fresh copy per round.
local r=reaper
local root=r.GetResourcePath():gsub("\\","/").."/"
if not root:match("/MarineMCP/Render%-%x+/$") then return end
local project=root.."snapshot.rpp"
local function evaluate(request,renderCopy)
--@@PLANNER@@
  return read()
end

local function requireOK(value,code)
  if not value then error(code,0) end
  return value
end

-- inspectRender already binds track/FX identities, bypass and media availability.
-- Also compare mixer state, the actual item sources and the ordered send paths.
-- RPP fader precision is the same as in the planner's native gain guard.
local function mixFacts(depend,number,fold)
  depend(string.pack("iid",r.TimeMap_GetTimeSigAtTime(0,0)))
  local markers=r.CountTempoTimeSigMarkers(0)
  depend(markers)
  for i=0,markers-1 do
    local ok,time,_,_,tempo,num,den,ramp=r.GetTempoTimeSigMarker(0,i)
    requireOK(ok,"COPY_READBACK_FAILED")
    depend(string.pack("ddiiB",time,tempo,num,den,ramp and 1 or 0))
  end
  for i=-1,r.CountTracks(0)-1 do
    local t=i<0 and r.GetMasterTrack(0) or r.GetTrack(0,i)
    if i>=0 then
      local ok,name=r.GetSetMediaTrackInfo_String(t,"P_NAME","",false)
      requireOK(ok,"COPY_READBACK_FAILED")
      depend(name)
    end
    for _,field in ipairs({"D_VOL","D_PAN","D_WIDTH","I_PANMODE","B_PHASE","I_SOLO","I_FXEN",
      "B_MUTE","I_NCHAN","I_FOLDERDEPTH","B_MAINSEND","C_MAINSEND_OFFS","C_MAINSEND_NCH"}) do
      depend(string.format("%.10g",number(t,field)))
    end
    local sends=r.GetTrackNumSends(t,0)
    depend(sends)
    for j=0,sends-1 do
      local function get(key) return r.GetTrackSendInfo_Value(t,0,j,key) end
      depend(r.GetTrackGUID(requireOK(get("P_DESTTRACK"),"COPY_READBACK_FAILED")))
      for _,key in ipairs({"I_SENDMODE","I_SRCCHAN","I_DSTCHAN","I_MIDIFLAGS","D_VOL","D_PAN",
        "B_MUTE","B_PHASE","B_MONO"}) do
        depend(string.format("%.10g",get(key)))
      end
    end
    local items=r.CountTrackMediaItems(t)
    depend(items)
    for j=0,items-1 do
      local ok,chunk=r.GetItemStateChunk(r.GetTrackMediaItem(t,j),"",false)
      requireOK(ok and chunk~="","COPY_READBACK_FAILED")
      -- Match itemVersion's selection-independent fingerprint. Keep one item
      -- at a time, not a second copy of all MIDI events across project loads.
      chunk=chunk:gsub("\n%s*SEL [^\n]*","")
      depend(#chunk);depend(fold(5381,chunk))
    end
  end
end

-- PT holds 12 decimals of time and 10 of BPM. A tempo setter after
-- loading would move beat-attached items, selections and razor edits. Lift
-- only exact round trips in the worker's own, freshly saved files, before
-- opening them. All other bytes, including flags and plug-ins, pass through.
local function exactTempo(file,pins)
  if not pins then return end
  local err="PLAN_CHANGED"
  local restore,remaining={},0
  for pin in pins:gmatch("([^;]+);") do
    local i,t,b=pin:match("^(%d+),([^,]+),([^,]+)$")
    i,t,b=tonumber(i),tonumber(t),tonumber(b)
    requireOK(i and not restore[i] and t and b and math.abs(t)<math.huge and b>0 and b<math.huge,err)
    restore[i]={t,b}
    remaining=remaining+1
  end
  local data
  do
    local f <close> = requireOK(io.open(file,"rb"),"COPY_READBACK_FAILED")
    data=f:read(16*1024*1024+1)
  end
  requireOK(remaining>0 and data and #data<=16*1024*1024,err)
  local section="\n  <TEMPOENVEX"
  local first=data:find(section,1,true)
  local last=first and data:find("\n  >",first,true)
  requireOK(last and not data:find(section,first+1,true),err)
  local index=-1
  local body=data:sub(first,last-1):gsub("(\n    PT )([^ ]+) ([^ ]+) ",function(prefix,time,bpm)
    index=index+1
    local p=restore[index]
    if not p then return nil end
    requireOK(time==string.format("%.12f",p[1]) and bpm==string.format("%.10f",p[2]),err)
    remaining=remaining-1
    return prefix..string.format("%.17g %.17g ",p[1],p[2])
  end)
  requireOK(remaining==0 and #data+#body-(last-first)<=16*1024*1024,err)
  local f <close> = requireOK(io.open(file,"wb"),"COPY_SAVE_FAILED")
  requireOK(f:write(data:sub(1,first-1),body,data:sub(last)) and f:flush(),"COPY_SAVE_FAILED")
end

-- A saved time selection loses precision beyond the 14th decimal. Check
-- the reopened value before restoring it. Run once per actual open only,
-- never during a recheck: a later gesture must invalidate the plan.
local function restoreSelection(proof)
  local times=proof and proof:match("_times([^_]+)")
  if not times then return end
  local a,b=times:match("^([^,]+),([^,]+)$")
  a,b=tonumber(a),tonumber(b)
  local function matches(v,exact)
    return v==exact or v==tonumber(string.format("%.14f",exact))
  end
  local x,y=r.GetSet_LoopTimeRange2(0,false,false,0,0,false)
  requireOK(a and b and a<b and matches(x,a) and matches(y,b),"STALE_AREA")
  if x~=a or y~=b then r.GetSet_LoopTimeRange2(0,true,false,a,b,false) end
end

-- The host may still be interpolating from the old wet mix after a successful
-- parameter readback. Load the edited state as the initial state for frame 0.
local function reloadMix(n,request,copy,pins,proof)
  copy.recheck=mixFacts
  local expected=evaluate(request,copy)
  requireOK(type(expected)=="string" and expected~="","COPY_READBACK_FAILED")
  local file=root.."candidate"..n..".rpp"
  local proj,path=r.EnumProjects(-1,"")
  requireOK(path:gsub("\\","/")==project and r.GetPlayState()==0,"COPY_NOT_READY")
  requireOK(not r.file_exists(file),"COPY_EXISTS")
  requireOK(pcall(r.Main_SaveProjectEx,proj,file,0),"COPY_SAVE_FAILED")
  local current,unchanged=r.EnumProjects(-1,"")
  requireOK(current==proj and unchanged==path and r.file_exists(file),"COPY_SAVE_FAILED")
  do
    local f <close> = requireOK(io.open(file,"rb"),"COPY_SAVE_FAILED")
    requireOK((f:seek("end") or 0)>0,"COPY_SAVE_FAILED")
  end
  exactTempo(file,pins)
  requireOK(pcall(r.Main_openProject,"noprompt:"..file),"COPY_REOPEN_FAILED")
  local _,loaded=r.EnumProjects(-1,"")
  requireOK(loaded:gsub("\\","/")==file and r.GetPlayState()==0,"COPY_REOPEN_FAILED")
  restoreSelection(proof)
  requireOK(evaluate(request,copy)==expected,"COPY_RELOAD_CHANGED")
  if copy.verifyTakes then
    -- The original item pointers no longer exist. Use the same complete
    -- item and route comparison that guarded the wet reload.
    copy.verifyTakes=function() requireOK(evaluate(request,copy)==expected,"COPY_RELOAD_CHANGED") end
  end
  return file
end

-- Scan exports in bounded blocks in the disposable process.
local function levels(read,bytes)
  local peak,sum=0,0
  for offset=0,bytes-1,65536 do
    local size=math.min(bytes-offset,65536)
    local block=read(size)
    requireOK(block and #block==size,"BAD_WAVE")
    for j=1,size,8 do
      local l,r=string.unpack("<ff",block,j)
      peak=math.max(peak,math.abs(l),math.abs(r))
      sum=sum+l*l+r*r
    end
  end
  requireOK(peak<=1e12 and sum<math.huge,"INVALID_SAMPLES")
  return peak,math.sqrt(sum/(bytes/4))
end

local function samples(file,length,export,skip)
  skip=skip or 0
  local f <close> = requireOK(io.open(file,"rb"),"NO_OUTPUT")
  local s=f:read(65536)
  requireOK(s and s:sub(1,4)=="RIFF" and s:sub(9,12)=="WAVE","BAD_WAVE")
  local offset,ok=13,false
  while offset+7<=#s do
    local tag,n,i=string.unpack("<c4I4",s,offset)
    if tag=="fmt " then
      local format,ch,sr,_,block,bits=string.unpack("<I2I2I4I4I2I2",s,i)
      ok=n>=16 and format==3 and ch==2 and sr==48000 and block==8 and bits==32
    elseif tag=="data" then
      requireOK(ok and n==(length+skip)*8 and i+n-1<=f:seek("end"),"BAD_WAVE_FORMAT")
      requireOK(f:seek("set",i-1+skip*8),"BAD_WAVE")
      if not export then return requireOK(f:read(length*8),"BAD_WAVE") end
      return "levels"..string.pack("<dd",levels(function(size) return f:read(size) end,n))
    end
    offset=i+n+(n%2)
  end
  error("BAD_WAVE",0)
end

-- Bind each handoff record to the bytes actually inspected, including chunks,
-- RIFF padding and the final partial word. This is a local change detector.
local function inspectStem(file,w)
  local f <close> = requireOK(io.open(file.path,"rb"),"NO_OUTPUT")
  local size=f:seek("end")
  local bytes=w.duration_ms*48*8
  requireOK(size and size>bytes and size<=bytes+65536 and f:seek("set",0),"BAD_WAVE")
  local pos,hash,tail=0,5381,""
  local function read(n)
    requireOK(n<=65536 and pos+n<=size,"BAD_WAVE")
    local raw=n>0 and f:read(n) or ""
    requireOK(raw and #raw==n,"BAD_WAVE")
    pos=pos+n
    local s=tail..raw
    for j=1,#s-7,8 do hash=hash*33 ~ string.unpack("<i8",s,j) end
    tail=s:sub(#s-#s%8+1)
    return raw
  end
  local riff,length,kind=string.unpack("<c4I4c4",read(12))
  requireOK(riff=="RIFF" and length+8==size and kind=="WAVE","BAD_WAVE")
  local format,start,frames,peak,rms
  while pos<size do
    local tag,n=string.unpack("<c4I4",read(8))
    if tag=="data" then
      requireOK(format and not frames and n>0 and n==bytes,"BAD_WAVE_FORMAT")
      frames=n//8
      peak,rms=levels(read,n)
    else
      local chunk=read(n)
      if tag=="fmt " then
        requireOK(not format and n>=16,"BAD_WAVE_FORMAT")
        local code,ch,rate,bps,block,bits=string.unpack("<I2I2I4I4I2I2",chunk)
        format=code==3 and ch==2 and rate==48000 and bps==384000 and block==8 and bits==32
        requireOK(format,"BAD_WAVE_FORMAT")
      elseif tag=="bext" then
        requireOK(not start and n>=602,"BAD_WAVE_TIME")
        start=string.unpack("<I8",chunk,339)
        requireOK(start==w.start_ms*48,"BAD_WAVE_TIME")
      end
    end
    if n%2==1 then read(1) end
  end
  requireOK(start,"BAD_WAVE_TIME")
  requireOK(frames and f:seek("end")==size,"BAD_WAVE")
  if #tail>0 then hash=hash*33 ~ string.unpack("<i8",tail..string.rep("\0",8-#tail)) end
  return string.pack("<I4I4I4ddI8",file.number,start,frames,peak,rms,hash)
end

-- Change only the selection in this disposable copy. The master is rendered
-- by settings bit 0 alongside stems, never by altering the signal paths.
local function selectStems(targets)
  local wanted,point,count={},nil,0
  for i,row in ipairs(targets) do
    if row.position=="master" then
      requireOK(not wanted[0] and not row.track_ref and not row.track_number,"BAD_RENDER_TARGET")
      wanted[0]=i
    else
      point=point or row.position
      local id=row.track_number
      requireOK(point==row.position and (point=="post_fader" or point=="post_fx")
        and id and id>0 and not wanted[id] and row.track_ref,"BAD_RENDER_TARGET")
      wanted[id]=i
      count=count+1
    end
  end
  -- 8193 reports the requested flags but actually renders post-fader stems.
  requireOK(count>0 and count<=8 and not (point=="post_fx" and wanted[0]),"BAD_RENDER_TARGET")
  for i=1,r.CountTracks(0) do r.SetTrackSelected(r.GetTrack(0,i-1),wanted[i]~=nil) end
  requireOK(r.CountSelectedTracks(0)==count,"TRACK_CHANGED")
  for id,i in pairs(wanted) do
    if id>0 then
      local t=r.GetTrack(0,id-1)
      requireOK(t and r.IsTrackSelected(t) and r.GetMediaTrackInfo_Value(t,"IP_TRACKNUMBER")==id
        and r.GetTrackGUID(t):gsub("[{}%-]","")==targets[i].track_ref:sub(-32),"TRACK_CHANGED")
    end
  end
  return wanted[0] and 1 or point=="post_fx" and 8195 or 3,wanted
end

local function checkDirectory(dir,expected)
  r.EnumerateFiles(dir,-1)
  r.EnumerateSubdirectories(dir,-1)
  requireOK(not r.EnumerateSubdirectories(dir,0),"UNEXPECTED_OUTPUT")
  local i=0
  while true do
    local name=r.EnumerateFiles(dir,i)
    if not name then break end
    requireOK(expected[name],"UNEXPECTED_OUTPUT")
    expected[name]=nil
    i=i+1
  end
  requireOK(not next(expected),"NO_OUTPUT")
end

local function stemFiles(dir,stem,wanted,paths)
  local files,expected={},{}
  checkDirectory(dir,{})
  for path in paths:gmatch("[^;]+") do
    local name=path:sub(#dir+1)
    local number=tonumber(name:match("^"..stem.."_(%d+)%.wav$"))
    local index=wanted[number]
    requireOK(path:sub(1,#dir)==dir and index,"RENDER_TARGET_MISMATCH")
    local output=root.."output"..index..".wav"
    requireOK(not r.file_exists(path) and not r.file_exists(output),"OUTPUT_EXISTS")
    files[index]={number=number,path=path,output=output}
    expected[name],wanted[number]=true,nil
  end
  requireOK(not next(wanted),"RENDER_TARGET_MISMATCH")
  return files,expected
end

-- Short source material is generated in the disposable worker. No samples,
-- file handles or floating-point arrays cross the host's control channel.
local function synth(w,index)
  local frames=w.duration_ms*48
  local file=requireOK(io.open(root.."output"..index..".wav","wb"),"NO_OUTPUT")
  local bytes=frames*8
  file:write(string.pack("<c4I4c4c4I4I2I2I4I4I2I2c4I4",
    "RIFF",bytes+36,"WAVE","fmt ",16,3,2,48000,384000,8,32,"data",bytes))
  local block,noise={},1337
  for _,v in ipairs(w.layers) do
    local amp=10^(v.gain_db/20)
    v.l,v.r=amp*math.sqrt(1-v.pan),amp*math.sqrt(1+v.pan)
    v.phase,v.memory=0,0
  end
  for i=0,frames-1 do
    local ms,l,r=i/48,0,0
    for _,v in ipairs(w.layers) do
      local hz=v.end_hz+(v.hz-v.end_hz)*math.exp(-ms/v.sweep_ms)
      local phase,dt=v.phase,hz/48000
      local z
      if v.wave=="sine" then z=math.sin(2*math.pi*phase)
      elseif v.wave=="triangle" then z=1-4*math.abs(phase-.5)
      elseif v.wave=="noise" then
        noise=(noise*1664525+1013904223)&0xffffffff
        v.memory=v.memory+(noise/2147483648-1-v.memory)*(1-math.exp(-2*math.pi*dt))
        z=v.memory
      else
        local function edge(p)
          return math.max(0,1-p/dt)^2-math.max(0,1-(1-p)/dt)^2
        end
        if v.wave=="saw" then z=2*phase-1+edge(phase)
        else z=(phase<.5 and 1 or -1)-edge(phase)+edge((phase+.5)%1) end
      end
      v.phase=(phase+dt)%1
      z=z*math.min(1,ms/math.max(v.attack_ms,.05),(frames-1-i)/240)*math.exp(-ms/v.decay_ms)
      l,r=l+z*v.l,r+z*v.r
    end
    local peak=math.max(1,math.abs(l),math.abs(r))
    block[#block+1]=string.pack("<ff",l/peak,r/peak)
    if #block==2048 or i==frames-1 then
      requireOK(file:write(table.concat(block)),"OUTPUT_FAILED")
      block={}
    end
  end
  requireOK(file:close(),"OUTPUT_FAILED")
end

-- Only this disposable worker may attach the approved B after validating
-- the ordinary A snapshot. Reuse the native Trial, including pre-FX trim,
-- transient offset, pitch mode and looping. Never substitute A on failure.
local function attachMix(request)
  local evidence=request:match("^%S+ %S+ %S+ (%S+)")
  local expected=evidence and evidence:match("_deckb([^_]+)")
  local err="DECK_SOURCE_UNAVAILABLE"
  requireOK(expected and r.MarineDeck_CompareState and r.MarineDeck_CompareState()=="",err)
  local trim,offset,rate,flags,id=expected:match("^%d+|(%-?%d+)|(%-?%d+)|(%d+)|(%-?%d+)|[%d.]+|%d+|({[%x%-]+})$")
  requireOK(id,err)
  local item
  for i=0,r.CountMediaItems(0)-1 do
    local it=r.GetMediaItem(0,i)
    local take=r.GetActiveTake(it)
    if take then
      local ok,guid=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
      if ok and guid==id then requireOK(not item,err);item=it end
    end
  end
  requireOK(item,err)
  local f=io.open(root.."mix","rb")
  requireOK(f,err)
  local path=f:read(131073)
  f:close()
  requireOK(path and #path<=131072 and not path:find("%z"),err)
  r.SelectAllMediaItems(0,false)
  r.SetMediaItemSelected(item,true)
  requireOK(r.CountSelectedMediaItems(0)==1 and r.GetSelectedMediaItem(0,0)==item,err)
  local token=r.MarineDeck_Compare(path,0,1)
  requireOK(token and token>0,err)
  if flags~="-1" then
    requireOK(r.MarineDeck_CompareAlign(token,tonumber(offset),tonumber(rate),tonumber(flags))==0,err)
  end
  requireOK(r.MarineDeck_CompareTrim(token,tonumber(trim))==tonumber(trim),err)
  local value=expected:gsub("^%d+",tostring(token))
  requireOK(r.MarineDeck_CompareState()==value,err)
  return function()
    requireOK(r.MarineDeck_CompareState()==value and r.MarineDeck_Compare("",token,0)==0,"SOURCE_CHANGED")
  end
end
local function run(n,request)
  local proof=request:match("^%S+ %S+ %S+ (%S+)")
  local pins=proof and proof:match("_exact([^_]+)")
  if n==0 and pins then
    local _,boot=r.EnumProjects(-1,"")
    requireOK(boot:gsub("\\","/")==root.."clock.rpp" and r.GetPlayState()==0,"COPY_NOT_READY")
    exactTempo(project,pins)
  end
  if n>0 or pins then r.Main_openProject("noprompt:"..project) end
  local _,path=r.EnumProjects(-1,"")
  requireOK(path:gsub("\\","/")==project and r.GetPlayState()==0,"COPY_NOT_READY")
  local phase=request:match("^%S+ %S+ (%S+) ")
  local output=n==0 and phase=="commit" and request:find(" y,",1,true)
  requireOK(output or phase==(n==0 and "begin" or "trial"),"BAD_JOB")
  if not output then restoreSelection(proof) end
  local copy={controls={}}
  local data=evaluate(request,copy)
  requireOK(not data.error,data.error)
  requireOK((output and data.state=="file_ready") or data.state=="authorized" or data.state=="applied" or
    data.state=="already_satisfied","COPY_WRITE_FAILED")
  local staged=copy.wet and reloadMix(n,request,copy,pins,proof)
  -- Keep load-warning detection active through the last project open, never
  -- through the render dialog itself.
  requireOK(os.remove(root..n..".request"),"COPY_NOT_READY")
  local w=data.window
  if output and data.changes[1].op=="media.synthesize" then
    for index,row in ipairs(data.changes) do synth(row,index) end
    return "published"
  end
  local mode,wanted
  if w.targets then
    requireOK(output and data.state=="file_ready" and w.pre_roll_ms==0 and w.tail_ms==0,"BAD_JOB")
    mode,wanted=selectStems(w.targets)
  else
    mode=({master=0,post_fx=8195,post_fader=3})[w.position]
    requireOK(mode,"BAD_RENDER_TARGET")
    if w.track_ref then
      -- A stem intentionally changes selection only in the disposable
      -- worker. Bind the original members before that change, then keep
      -- checking their tracks, media layers and actual time selection.
      local selected=copy.verifyAreas and copy.verifyAreas(true)
      local t=r.GetTrack(0,w.track_number-1)
      requireOK(t and r.GetTrackGUID(t):gsub("[{}%-]","")==w.track_ref:sub(-32),"TRACK_CHANGED")
      r.SetOnlyTrackSelected(t)
      requireOK(r.CountSelectedTracks(0)==1 and r.GetSelectedTrack(0,0)==t,"TRACK_CHANGED")
      copy.areaSelection=selected
    end
  end
  local function field(name,value)
    local key="RENDER_"..name
    r.GetSetProjectInfo(0,key,value,true)
    requireOK(math.abs(r.GetSetProjectInfo(0,key,0,false)-value)<1e-7,"RENDER_SETTINGS")
  end
  local function text(name,s)
    requireOK(r.GetSetProjectInfo_String(0,"RENDER_"..name,s,true),"RENDER_SETTINGS")
  end
  -- Match the offline engine clock to the WAV grid in this copy only.
  r.GetSetProjectInfo(0,"PROJECT_SRATE",48000,true)
  r.GetSetProjectInfo(0,"PROJECT_SRATE_USE",1,true)
  field("SETTINGS",mode)
  field("BOUNDSFLAG",0)
  local lead=w.pre_roll_ms or 0
  field("STARTPOS",(w.start_ms-lead)/1000)
  -- Keep a decimal millisecond boundary from truncating one sample short.
  field("ENDPOS",w.end_ms/1000+1e-9)
  field("SRATE",48000)
  field("CHANNELS",2)
  field("TAILFLAG",0)
  field("NORMALIZE",0)
  field("DITHER",16)
  field("ADDTOPROJ",0)
  local stem="round"..n
  local dir=wanted and root.."stems/" or root
  text("FILE",dir)
  text("EXTRAFILEDIR",dir)
  text("PATTERN",stem.."_$tracknumber")
  text("FORMAT","ZXZhdyAAAQ==") -- 32-bit floating point WAV
  text("FORMAT2","")
  local ok,target=r.GetSetProjectInfo_String(0,"RENDER_TARGETS","",false)
  requireOK(ok and target,"RENDER_TARGET_MISMATCH")
  target=target:gsub("\\","/")
  local files,expected
  if wanted then
    files,expected=stemFiles(dir,stem,wanted,target)
    requireOK(r.GetSetProjectInfo(0,"PROJECT_SRATE",0,false)==48000
      and r.GetSetProjectInfo(0,"PROJECT_SRATE_USE",0,false)==1
      and r.GetSetProjectInfo(0,"RENDER_SETTINGS",0,false)==mode,"RENDER_SETTINGS")
  else
    local suffix=target:sub(#root+1):match("^"..stem.."_(%d+)%.wav$")
    requireOK(target:sub(1,#root)==root and tonumber(suffix)==(w.track_number or 0),"RENDER_TARGET_MISMATCH")
    requireOK(not r.file_exists(target),"OUTPUT_EXISTS")
  end
  if copy.verifyAreas then copy.verifyAreas(true) end
  if copy.verifyTakes then
    local ok,err=pcall(copy.verifyTakes)
    if not ok and copy.verifyAreas and type(err)=="table" then error(err,0) end
    requireOK(ok,"COPY_READBACK_FAILED")
  end
  if copy.verifyAreas and w.track_ref then
    local t=r.GetTrack(0,w.track_number-1)
    requireOK(t and r.CountSelectedTracks(0)==1 and r.GetSelectedTrack(0,0)==t
      and r.GetTrackGUID(t):gsub("[{}%-]","")==w.track_ref:sub(-32),"TRACK_CHANGED")
  end
  local finish=w.source=="in_mix" and attachMix(request)
  r.Main_OnCommand(42230,0)
  if finish then finish() end
  if files then
    requireOK(r.GetSetProjectInfo(0,"RENDER_SETTINGS",0,false)==mode,"RENDER_SETTINGS")
    checkDirectory(dir,expected)
    local records={"stems"}
    for i,file in ipairs(files) do records[i+1]=inspectStem(file,w) end
    for _,file in ipairs(files) do
      requireOK(not r.file_exists(file.output),"OUTPUT_EXISTS")
      requireOK(os.rename(file.path,file.output),"OUTPUT_FAILED")
    end
    checkDirectory(dir,{})
    return table.concat(records)
  end
  if output then
    local levels=samples(target,w.duration_ms*48,true)
    requireOK(os.rename(target,root.."output.wav"),"OUTPUT_FAILED")
    return levels
  end
  local pcm=samples(target,w.duration_ms*48,false,lead*48)
  if staged then requireOK(os.remove(staged),"COPY_CLEANUP_FAILED") end
  os.remove(target)
  if copy.takes then return copy.takes..pcm end
  return pcm
end

local round,last=0,0
local function poll()
  if r.time_precise()-last<.08 then r.defer(poll);return end
  last=r.time_precise()
  local file=root..round
  local f=io.open(file..".request","rb")
  if not f then r.defer(poll);return end
  local request=f:read("*a")
  f:close()
  local ok,res=pcall(run,round,request)
  if not ok then
    local code=type(res)=="table" and res.error or res
    res=type(code)=="string" and code:match("^[A-Z0-9_]+$") or "RENDER_FAILED"
  end
  local out=assert(io.open(file..".tmp","wb"))
  assert(out:write(res));out:close()
  assert(os.rename(file..".tmp",file..".ready"))
  round=round+1
  if ok then r.defer(poll) end
end
r.defer(poll)
