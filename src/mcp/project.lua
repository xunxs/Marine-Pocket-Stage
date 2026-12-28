-- Work only on the bound tab. No tab changes, save dialogs or client paths.
local function projectStep(spec)
  check(not scope,"UNSUPPORTED_SCOPE_OPERATION")
  if spec:sub(1,2)=="t," then
    local version,data=spec:match("^t,(%x+),(%x+)$")
    check(version and #a==first,"TEMPO_REQUIRES_OWN_BATCH")
    check(r.GetPlayState()==0,"STOP_TRANSPORT")
    local step=tempoIO.prepare(version,data)
    depend(version)
    if #step.edits==0 then skipped[#skipped+1]=1;return end
    local detail={"修改速度图，后续素材将按工程时基跟随。960 tick / 四分音符"}
    for _,change in ipairs(step.edits) do
      local p=change.after
      local meter=p.numerator and (" · "..p.numerator.."/"..p.denominator) or ""
      detail[#detail+1]=string.format("%d tick · %.8g BPM%s",p.tick,p.tempo_bpm,meter)
    end
    add("tempo",{op="tempo.write",tempo_version=version,points=step.edits},table.concat(detail,"\n"),step)
  elseif spec:sub(1,2)=="j," then
    local bits,num,den=spec:match("^j,(%x+),(%d+),(%d+)$")
    local bpm=unpackValue(bits)
    num,den=tonumber(num),tonumber(den)
    check(bpm>=20 and bpm<=400 and num>=1 and num<=32 and den>=1 and den<=32 and den&(den-1)==0,"INVALID_METER")
    check(#a==first and count==0 and r.CountTempoTimeSigMarkers(proj)==0
      and r.CountProjectMarkers(proj)==0 and r.GetPlayState()==0 and r.GetProjectLength(proj)==0,
      "EMPTY_PROJECT_REQUIRED")
    local n,d,tempo=r.TimeMap_GetTimeSigAtTime(proj,0)
    depend(n);depend(d);depend(tempo)
    local row={op="project.initialize",tempo_bpm=bpm,numerator=num,denominator=den}
    add("init",row,string.format("初始化当前空工程 · %.6g BPM · %d/%d",bpm,num,den),
      {row=row,old={tempo_bpm=tempo,numerator=n,denominator=d}})
  else
    local start,finish,color,hex=spec:match("^z,(%d+),(%d+),([%x%-]+),(%x+)$")
    start,finish=tonumber(start),tonumber(finish)
    check(start and start<finish and finish<=86400000 and (color=="-" or
          (#color==6 and color:match("^%x+$"))),"BAD_REGION")
    local name=decode(hex)
    local rgb=tonumber(color,16)
    local row={op="region.add",start_ms=start,end_ms=finish,name=name,color_rgb=rgb and color}
    add("region",row,string.format("新增区域 %s · %d 至 %d ms",encode(name),start,finish),
        {row=row,color=rgb and r.ColorToNative(rgb>>16,(rgb>>8)&255,rgb&255)|0x1000000 or 0})
  end
end
local function setClock(v)
  local ok=r.SetTempoTimeSigMarker(proj,r.CountTempoTimeSigMarkers(proj)==0 and -1 or 0,
                                  0,-1,-1,v.tempo_bpm,v.numerator,v.denominator,false)
  local n,d,t=r.TimeMap_GetTimeSigAtTime(proj,0)
  return ok and v.numerator==n and v.denominator==d and math.abs(v.tempo_bpm-t)<1e-6
end
local function regionExists(step)
  local row=step.row
  for i=0,r.CountProjectMarkers(proj)-1 do
    local _,region,s,e,name,id=r.EnumProjectMarkers3(proj,i)
    if region and id==row.number then
      return name==row.name and math.abs(s*1000-row.start_ms)<1e-5 and math.abs(e*1000-row.end_ms)<1e-5
    end
  end
  return false
end
local function layers(raw)
  local list=array()
  for layer in raw:gmatch("[^,]+") do
    local wave,data=layer:match("^(%a+)_(%x+)$")
    check(({sine=true,saw=true,square=true,triangle=true,noise=true})[wave] and #data==112 and #list<8,
          "BAD_OSCILLATOR")
    local function field(i,lo,hi)
      local value=unpackValue(data:sub(i*16+1,i*16+16))
      check(value>=lo and value<=hi,"BAD_OSCILLATOR")
      return value
    end
    list[#list+1]={wave=wave,hz=field(0,20,16000),end_hz=field(1,20,16000),sweep_ms=field(2,1,4000),
      attack_ms=field(3,0,4000),decay_ms=field(4,1,4000),gain_db=field(5,-96,0),pan=field(6,-1,1)}
  end
  check(#list>0,"BAD_OSCILLATOR")
  return list
end
-- Standalone file plans have no project undo action. Actual publication is
-- exclusive, local and owned by the same reviewed host slot as offline A/B.
local exporting
local function outputPath(kind,stem)
  check(kind and stem:match("^[%w_%-]+$") and #stem<=64 and not (" CON PRN AUX NUL "):find(" "..stem:upper().." ",1,true)
    and not stem:upper():match("^COM%d$") and not stem:upper():match("^LPT%d$"),"INVALID_OUTPUT_NAME")
  local file=kind=="first" and stem.."/"..stem..".rpp" or kind=="save" and stem..".rpp" or "Media/"..stem..".wav"
  local key="output:"..file:lower()
  check(not seen[key],"DUPLICATE_OUTPUT")
  seen[key]=true
  if not renderCopy then
    local _,path=r.EnumProjects(-1,"")
    local root=path:match("^(.*[/\\])[^/\\]+$")
    if kind=="first" then
      check(path=="","PROJECT_ALREADY_SAVED")
      check(r.GetPlayState()==0,"STOP_TRANSPORT")
      path=r.GetProjectPathEx(proj)
      check(path and path:match("^%a:[/\\]"),"SAVE_LOCATION_UNAVAILABLE")
      root=path.."/"
    else check(root,"SAVE_PROJECT_FIRST") end
    -- During a multi-file delivery the host owns the published prefix and
    -- checks every remaining path exclusively. Still bind the saved project.
    if kind~="stems" or op~="commit" then check(not r.file_exists(root..file),"OUTPUT_EXISTS") end
    exporting=path
  end
  return file
end
local function renderLength(start,len,files)
  if len==0 then len=math.ceil(r.GetProjectLength(proj)*1000-1e-6)-start end
  check(start>=0 and start<=86400000 and len>=20 and len<=1800000//files and start+len<=86400000,"BAD_WINDOW")
  return len
end
local function stemPlan(spec)
  local start,len,rest=spec:match("^y,stems,(%d+),(%d+)(,.*)$")
  check(rest,"BAD_RENDER_TARGET")
  local targets,used,tracks,position=array(),{},0
  while rest~="" do
    local stem,mode,id,more=rest:match("^,([^,]*),([^,]*),([^,]*)(.*)$")
    check(id and #targets<9,"BAD_RENDER_TARGET")
    if mode=="master" then
      check(id=="-","BAD_RENDER_TARGET")
    else
      check((mode=="post_fx" or mode=="post_fader") and id:match("^[%w_]+$"),"BAD_RENDER_TARGET")
      check(not position or mode==position,"MIXED_RENDER_POSITIONS")
      position=mode
      tracks=tracks+1
      check(tracks<=8,"BAD_RENDER_TARGET")
    end
    check(not used[id:lower()],"DUPLICATE_RENDER_TARGET")
    used[id:lower()]=true
    targets[#targets+1]={position=mode,track_ref=id~="-" and id or nil,file=stem}
    rest=more
  end
  check(tracks>0,"BAD_RENDER_TARGET")
  check(not used["-"] or position~="post_fx","POST_FX_WITH_MASTER")
  start=tonumber(start)
  len=renderLength(start,tonumber(len),#targets)
  for _,point in ipairs(targets) do point.file=outputPath("stems",point.file) end
  native={targets=targets,start_ms=start,duration_ms=len,end_ms=start+len,
    sample_rate_hz=48000,channels=2,recipient="local",pre_roll_ms=0,tail_ms=0}
  depend(spec);depend(len)
  inspectRender(native)
  local lines={string.format("同一遍渲染 · %d 至 %d ms · 48 kHz 双声道 · 不预热，不追加尾音",start,start+len)}
  for _,point in ipairs(targets) do
    local name="完整主控（含未选中的可听轨及主控 FX）"
    if point.track_ref then
      name=caption(objects[point.track_ref])..(point.position=="post_fx" and " FX 后、推子前" or " 推子后")
    end
    lines[#lines+1]=name.." → "..point.file
  end
  lines[#lines+1]="仅本地新文件，不覆盖。中途停止时保留已交付的文件。"
  result.window=native
  local row={op="project.render"}
  for k,v in pairs(native) do row[k]=v end
  add("file",row,table.concat(lines,"\n"),{})
end
-- A saved RPP includes both ranges and repeat, even when a fixed-window
-- render would ignore them. Never undo or temporarily replace a user's range.
local function saveDependencies()
  check(reader.temporary,"DECK_RESTORE_PENDING")
  local temp=reader.temporary(proj)
  for _,field in ipairs({"b","rack","loop"}) do
    local state=temp and temp[field]
    check(state and state~="pending" and state~="check","DECK_RESTORE_PENDING")
  end
  check(temp.rack=="none","DECK_MONITOR_ACTIVE")
  check(temp.b=="none","DECK_COMPARE_ACTIVE")
  check(temp.loop=="none","DECK_LOOP_ACTIVE")
  depend(renderStamp(true));depend(exporting)
  local ok,a,b,x,y,on=pcall(function()
    local s,e=r.GetSet_LoopTimeRange2(proj,false,false,0,0,false)
    local l,h=r.GetSet_LoopTimeRange2(proj,false,true,0,0,false)
    return s,e,l,h,r.GetSetRepeatEx(proj,-1)
  end)
  local function range(s,e)
    return type(s)=="number" and type(e)=="number" and s> -math.huge and s<=e and e<math.huge
  end
  check(ok and range(a,b) and range(x,y) and (on==0 or on==1),"SNAPSHOT_UNAVAILABLE")
  depend(string.pack("ddddB",a,b,x,y,on))
end
local function filePlan(spec)
  check(not scope and not proposing,"STANDALONE_OUTPUT_REQUIRED")
  if #a~=first then
    check(#a-first<8,"BAD_BATCH_SIZE")
    for j=first,#a do check(a[j]:match("^y,tone,"),"STANDALONE_OUTPUT_REQUIRED") end
  end
  if spec:sub(1,8)=="y,stems," then return stemPlan(spec) end
  local kind,stem,rest=spec:match("^y,(%a+),([%w_%-]+)(.*)$")
  local file=outputPath(kind,stem)
  local row={file=file}
  local detail
  if kind=="first" then
    check(rest=="" and not renderCopy,"BAD_QUERY")
    row.op,row.base="project.save_first","recording_directory"
    detail="首次保存当前工程到录音目录下的新文件夹 · 当前标签将使用新路径，不复制媒体"
    saveDependencies()
  elseif kind=="save" then
    check(rest=="","BAD_QUERY")
    row.op="project.save_copy"
    detail="另存当前工程副本 · 不切换工程，不复制媒体"
    saveDependencies()
  elseif kind=="tone" then
    local ms,raw=rest:match("^,(%d+),(.+)$")
    ms=tonumber(ms)
    check(ms and ms>=20 and ms<=4000,"BAD_WINDOW")
    row.op,row.duration_ms,row.layers="media.synthesize",ms,layers(raw)
    detail=string.format("合成音色 · %d 层 · %d ms",#row.layers,ms)
    depend(ms)
  elseif kind=="render" then
    local mode,id,start,len=rest:match("^,([%a_]+),([%w_%-]+),(%d+),(%d+)$")
    start,len=tonumber(start),tonumber(len)
    check((mode=="master" and id=="-") or ((mode=="post_fx" or mode=="post_fader") and id~="-"),
          "BAD_RENDER_TARGET")
    len=renderLength(start,len,1)
    row.op,row.position,row.track_ref="project.render",mode,id~="-" and id or nil
    row.start_ms,row.end_ms,row.duration_ms=start,start+len,len
    native=row
    inspectRender(row)
    depend(start);depend(len)
    detail=string.format("渲染 %s · %s · %d 至 %d ms",row.track_ref and caption(objects[id]) or "完整母带",mode,start,start+len)
  else check(false,"BAD_QUERY") end
  if kind~="save" and kind~="first" then
    row.sample_rate_hz,row.channels,row.recipient=48000,2,"local"
    if #a==first then result.window=row end
  end
  add("file",row,detail.." → "..file.." · 仅本地新文件，不覆盖",{})
end
