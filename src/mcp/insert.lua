-- Approved additions only. No arbitrary plug-in names, absolute paths or RPP chunks.
local stock={ReaEQ=true,ReaComp=true,ReaLimit=true,ReaDelay=true,
             ReaVerbate=true,ReaSynth=true,ReaGate=true}
local function clipSpace(o,start,finish,ignore)
  check(start>=0 and finish>start and finish<=86400,"INVALID_ITEM_BOUNDS")
  local function free(pos,len)
    check(pos+len<=start+1e-8 or pos>=finish-1e-8,"ITEM_OVERLAP")
  end
  if not o.new then
    for i=0,r.CountTrackMediaItems(o.t)-1 do
      local it=r.GetTrackMediaItem(o.t,i)
      if it~=ignore then free(r.GetMediaItemInfo_Value(it,"D_POSITION"),r.GetMediaItemInfo_Value(it,"D_LENGTH")) end
    end
  end
  o.clips=o.clips or {}
  for _,bounds in ipairs(o.clips) do free(bounds[1],bounds[2]) end
  o.clips[#o.clips+1]={start,finish-start}
  depend(string.format("%.17g,%.17g",start,finish))
end
local function inspectWav(name)
  local stem=name:match("^([%w_%-]+)%.wav$")
  check(stem and #stem<=80 and not (" CON PRN AUX NUL "):find(" "..stem:upper().." ",1,true)
    and not stem:upper():match("^COM%d$") and not stem:upper():match("^LPT%d$"),"INVALID_MEDIA_NAME")
  local _,project=r.EnumProjects(-1,"")
  local root=project:match("^(.*[/\\])[^/\\]+$")
  check(root,"SAVE_PROJECT_FIRST")
  local path=root.."Media\\"..name
  local file=io.open(path,"rb")
  check(file,"SOURCE_UNAVAILABLE")
  -- Bound work on the UI thread. Bind the path, format, size and edge samples,
  -- not a promise that externally edited media is immutable.
  local size=file:seek("end")
  local head,tail
  if size and size>=44 and file:seek("set",0) then
    head=file:read(4096)
    if file:seek("set",math.max(0,size-4096)) then tail=file:read(4096) end
  end
  file:close()
  check(head and tail and head:sub(1,4)=="RIFF" and head:sub(9,12)=="WAVE","INVALID_WAV")
  depend(path);depend(size);depend(fold(fold(5381,head),tail))
  local src=r.PCM_Source_CreateFromFile(path)
  check(src,"SOURCE_UNAVAILABLE")
  local len,qn=r.GetMediaSourceLength(src)
  local sr,n=r.GetMediaSourceSampleRate(src),r.GetMediaSourceNumChannels(src)
  r.PCM_Source_Destroy(src)
  check(not qn and len>0 and sr>0 and (n==1 or n==2),"INVALID_WAV")
  depend(sr);depend(n)
  return path,len
end
local noteCount=0
local function parseNotes(data,len)
  check(#data>0 and #data%20==0 and len>0 and len<=100000000,"INVALID_MIDI")
  noteCount=noteCount+#data//20
  check(noteCount<=8192,"MIDI_BATCH_TOO_LARGE")
  local notes,ends={},{}
  for j=1,#data,20 do
    local function val(k,n) return tonumber(data:sub(j+k,j+k+n-1),16) end
    local pos,dur,pitch,vel=val(0,8),val(8,8),val(16,2),val(18,2)
    check(pos+dur<=len and dur>0 and pitch<128 and vel>0 and vel<128,"INVALID_NOTE")
    notes[#notes+1]={pos=pos,finish=pos+dur,pitch=pitch,vel=vel}
  end
  table.sort(notes,function(x,y) return x.pos<y.pos end)
  for _,n in ipairs(notes) do
    check(n.pos>=(ends[n.pitch] or 0),"NOTE_OVERLAP")
    ends[n.pitch]=n.finish
  end
  return notes
end

-- Reject shared or external MIDI instead of changing other items implicitly.
local function checkMidiSource(it,take)
  local _,chunk=itemVersion(it)
  local pool=chunk:match("\n%s*POOLEDEVTS%s+({[%x%-]+})")
  check(pool and r.GetMediaSourceFileName(r.GetMediaItemTake_Source(take),"")=="" and
    r.GetMediaItemTakeInfo_Value(take,"D_STARTOFFS")==0 and
    r.GetMediaItemTakeInfo_Value(take,"D_PLAYRATE")==1,"UNSUPPORTED_MIDI_SOURCE")
  for i=0,r.CountMediaItems(proj)-1 do
    local other=r.GetMediaItem(proj,i)
    if other~=it then
      for j=0,r.CountTakes(other)-1 do
        if r.TakeIsMIDI(r.GetTake(other,j)) then
          local ok,s=r.GetItemStateChunk(other,"",false)
          check(ok and not s:find(pool,1,true),"SHARED_MIDI_SOURCE")
          break
        end
      end
    end
  end
end
local function planEdit(spec)
  local kind,id,version,data=spec:match("^([eE]),([%w_]+),(%x+),(.+)$")
  check(kind and not seen[id],"DUPLICATE_OPERATION")
  seen[id]=true
  local it=findItem(id)
  local before=itemInfo(it)
  check(before.item_version==version,"ITEM_CHANGED")
  check(not before.locked and r.CountTakes(it)==1 and r.GetMediaItemInfo_Value(it,"I_GROUPID")==0,
        "PROTECTED_ITEM")
  local take=r.GetActiveTake(it)
  local o=target(before.track_ref)
  local step={dst=o,it=it,take=take,before=before,fields={}}
  local item={item_ref=id,before=before}
  depend(version)
  local summary=caption(o).." / "..encode(before.name).." · "..string.format("%.3f ms",before.start_ms)
  if kind=="E" then
    check(data:match("^%x+$") and before.kind=="midi" and not before.looped and before.note_count<=8192,
          "UNSUPPORTED_MIDI_SOURCE")
    checkMidiSource(it,take)
    step.qn=r.TimeMap2_timeToQN(proj,before.start_ms/1000)
    step.notes=parseNotes(data,before.length_ticks)
    depend(step.qn);depend(before.length_ticks)
    item.op,item.note_count="item.replace_midi",#step.notes
    summary=summary..string.format(" · 替换全部音符 %d → %d，通道 1，保留 CC",before.note_count,#step.notes)
  else
    local pos,len,mute,level,name=data:match("^([%d%-]+),([%d%-]+),([01%-]),([%x%-]+),([%x%-]+)$")
    check(pos,"BAD_QUERY")
    local function field(key,value,label)
      local old=r.GetMediaItemInfo_Value(it,key)
      if math.abs(old-value)>1e-10 then
        step.fields[#step.fields+1]={key=key,old=old,value=value}
        summary=summary.." · "..label
      end
    end
    item.op="item.edit"
    if pos~="-" or len~="-" then
      local start=pos=="-" and before.start_ms or tonumber(pos)
      local duration=len=="-" and before.length_ms or tonumber(len)
      check(start and start>=0 and duration and duration>0 and duration<=before.length_ms+1e-7,"INVALID_ITEM_BOUNDS")
      clipSpace(o,start/1000,(start+duration)/1000,it)
      field("D_POSITION",start/1000,"移动至 "..start.." ms")
      field("D_LENGTH",duration/1000,"裁短至 "..duration.." ms")
      item.start_ms,item.length_ms=start,duration
    end
    if mute~="-" then
      item.muted=mute=="1"
      field("B_MUTE",tonumber(mute),item.muted and "静音" or "解除静音")
    end
    if level~="-" then
      item.gain_db=unpackValue(level)
      check(item.gain_db>=-96 and item.gain_db<=12,"INVALID_GAIN")
      field("D_VOL",10^(item.gain_db/20),string.format("%.3f dB",item.gain_db))
    end
    if name~="-" then
      item.name=decode(name)
      check(safe(before.name) and before.name~="[hidden]","BAD_NAME")
      if item.name~=before.name then step.name=item.name;summary=summary.." · 改名 "..encode(item.name) end
    end
    if #step.fields==0 and not step.name then skipped[#skipped+1]=result.operation_index;return end
  end
  add("edit",item,summary,step)
end
local function planInsert(spec)
  local kind,id,body=spec:match("^([xwM]),([%w_]+),(.+)$")
  check(kind,"BAD_QUERY")
  local o=target(id)
  if kind=="x" then
    check(stock[body],"UNSUPPORTED_FX")
    if not o.fxCount then
      o.fxCount=o.new and 0 or r.TrackFX_GetCount(o.t)
      depend(o.fxCount)
      for j=0,o.fxCount-1 do depend(r.TrackFX_GetFXGUID(o.t,j)) end
    end
    result.unchanged[2]=nil
    add("append_fx",{op="fx.add",track_ref=id,plugin=body,position=o.fxCount+1},
        "追加 "..body.." 至 "..caption(o),{dst=o,plugin=body,index=o.fxCount})
    o.fxCount=o.fxCount+1
    return
  end
  local step={dst=o}
  local item={track_ref=id}
  local detail
  if kind=="w" then
    local ms,hex=body:match("^(%d+),(%x+)$")
    check(ms,"BAD_QUERY")
    step.start=tonumber(ms)/1000
    step.name=decode(hex)
    step.path,step.length=inspectWav(step.name)
    item.op,item.file="item.insert_audio",step.name
    detail="插入 Media/"..step.name
  else
    local tick,len,hex,data=body:match("^(%d+),(%d+),(%x+),(%x+)$")
    tick,len=tonumber(tick),tonumber(len)
    check(tick and tick<=100000000 and len>0 and len<=100000000,"INVALID_MIDI")
    step.name=decode(hex)
    step.qn=tick/960
    step.start=r.TimeMap2_QNToTime(proj,step.qn)
    step.length=r.TimeMap2_QNToTime(proj,(tick+len)/960)-step.start
    step.notes=parseNotes(data,len)
    item.op,item.name,item.note_count="item.insert_midi",step.name,#step.notes
    detail=string.format("插入 MIDI %s · %d 音符",encode(step.name),#step.notes)
  end
  clipSpace(o,step.start,step.start+step.length)
  item.start_seconds,item.length_seconds=step.start,step.length
  add("clip",item,string.format("%s · %.3f s + %.3f s → %s",detail,step.start,step.length,caption(o)),step)
end
