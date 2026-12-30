-- Two explicit observations of one point. The caller must bind these
-- private snapshots to one project session. Only export pointChanges.
do
  local reasons={stale=true,ambiguous=true,unsupported=true,unavailable=true,limit=true,timeout=true}
  local function guarded(fn)
    return function(...)
      local ok,value=pcall(fn,...)
      if ok then return value end
      if type(value)=="table" then
        if reasons[value.point] then return nil,value.point end
        if value.error=="RESULT_TOO_LARGE" then return nil,"limit" end
        if value.error=="AMBIGUOUS_FX" then return nil,"ambiguous" end
        if value.error=="SNAPSHOT_CHANGED" then return nil,"stale" end
      end
      return nil,"unavailable"
    end
  end
  local function need(v)
    pointCheck(v,"unavailable")
    return v
  end
  local function finite(n)
    need(type(n)=="number" and math.abs(n)<math.huge)
    return n
  end
  local function count(n)
    need(type(n)=="number" and math.tointeger(n) and n>=0)
    return math.tointeger(n)
  end
  local function boolean(value)
    need(type(value)=="boolean")
    return value
  end
  local function visible(s)
    if #s>160 or not utf8.len(s) or s:find("[/\\]") or s:find("%a:[^ ]") then return "[hidden]" end
    for _,v in utf8.codes(s) do
      if v<32 or v>=127 and v<=159 or v>=0x2028 and v<=0x202e
          or v>=0x2066 and v<=0x2069 then return "[hidden]" end
    end
    return s
  end
  local function equal(x,y)
    if x==y then return true end
    if type(x)~="table" or type(y)~="table" then return false end
    for k,v in pairs(x) do if not equal(v,y[k]) then return false end end
    for k in pairs(y) do if x[k]==nil then return false end end
    return true
  end
  local function level(row,v)
    need(v>=0)
    row.gain_linear,row.silent_gain=v,v==0
    if v>0 then row.gain_db=20*math.log(v,10) end
  end
  local function takeBudget(s,key,n)
    local left=s.left[key]-count(n)
    pointCheck(left>=0,"limit")
    s.left[key]=left
  end
  local function record(s,kind,track,id,data)
    local key=(kind..track..id):lower()
    pointCheck(not s.rows[key],"ambiguous")
    local row={kind=kind,track=track,id=id,data=data}
    s.rows[key]=row
    s.order[#s.order+1]=key
    return row
  end
  local function trackId(s,t)
    need(t and r.ValidatePtr2(s.proj,t,"MediaTrack*"))
    local id=need(pointId(guid(t)))
    local key=id:lower()
    pointCheck(not s.peers[key] or s.peers[key]==t,"ambiguous")
    s.peers[key]=t
    return id
  end
  -- A parent or routing peer can be outside the point. Before emitting
  -- its reference check uniqueness, without sampling its name or controls.
  local function checkPeers(s,check)
    if not next(s.peers) then return end
    local seen={}
    for i=0,r.CountTracks(s.proj)-1 do
      if i%64==0 then check() end
      local t=r.GetTrack(s.proj,i)
      local key=need(pointId(guid(t))):lower()
      if s.peers[key] then
        pointCheck(not seen[key] and t==s.peers[key],"ambiguous")
        seen[key]=true
      end
    end
    for key in pairs(s.peers) do pointCheck(seen[key]) end
  end
  local function mix(s,t,id)
    local ok,name=r.GetSetMediaTrackInfo_String(t,"P_NAME","",false)
    need(ok and type(name)=="string")
    takeBudget(s,"text",#name)
    local function v(k) return finite(r.GetMediaTrackInfo_Value(t,k)) end
    local parent=r.GetParentTrack(t)
    local data={name=name,pan=v("D_PAN"),width=v("D_WIDTH"),pan_mode=v("I_PANMODE"),
      dual_pan_l=v("D_DUALPANL"),dual_pan_r=v("D_DUALPANR"),pan_law=v("D_PANLAW"),
      muted=v("B_MUTE")~=0,solo_mode=v("I_SOLO"),fx_enabled=v("I_FXEN")~=0,
      channels=v("I_NCHAN"),main_send=v("B_MAINSEND")~=0,parent=parent and trackId(s,parent),
      main_send_offset=v("C_MAINSEND_OFFS"),main_send_channels=v("C_MAINSEND_NCH"),
      hardware_output_count=count(r.GetTrackNumSends(t,1))}
    level(data,v("D_VOL"))
    record(s,"track",id,"",data)
  end
  local function route(s,t,cat,i,expected)
    local function get(k) return r.GetTrackSendInfo_Value(t,cat,i,k) end
    local function v(k) return finite(get(k)) end
    local src,dst=get("P_SRCTRACK"),get("P_DESTTRACK")
    pointCheck((cat==0 and src==t or cat==-1 and dst==t) and src~=dst)
    local a,b=trackId(s,src),trackId(s,dst)
    local id=sendIds(s.proj,t,cat,i)
    local from,to=v("I_SRCCHAN"),v("I_DSTCHAN")
    if expected then
      pointCheck(id==expected.witness and src==expected.src and dst==expected.dst
        and from==expected.from-1 and to==expected.to-1)
    end
    local f,n,d,m=channels(from,to)
    need(from>=-1 and to>=0 and to<2048 and f+n<=129 and d+m<=129)
    local data={source_first=f,source_count=n,destination_first=d,destination_count=m,
      source_channel_flags=from,destination_channel_flags=to,mode_id=v("I_SENDMODE"),
      midi_flags=v("I_MIDIFLAGS"),muted=v("B_MUTE")~=0,pan=v("D_PAN"),pan_law=v("D_PANLAW"),
      mono=v("B_MONO")~=0,phase_inverted=v("B_PHASE")~=0,automation_mode=v("I_AUTOMODE")}
    level(data,v("D_VOL"))
    -- A send between two frozen tracks is visible from both. Require
    -- matching halves and report it once, regardless of the receive index.
    local old=s.routes[id]
    if old then
      pointCheck(not old.paired and old.cat~=cat and old.track==a and old.destination==b
        and equal(old.data,data),"ambiguous")
      old.paired=true
    else
      local row=record(s,"send",a,id,data)
      row.destination,row.cat=b,cat
      s.routes[id]=row
    end
  end
  local function parameter(s,t,n,k)
    local b=need(fxBinding(t,n,k))
    takeBudget(s,"text",#b.key+#b.name)
    local value=finite(r.TrackFX_GetParamNormalized(t,n.idx,k))
    need(value>=0 and value<=1)
    local ok,text
    if rawget(r,"TrackFX_FormatParamValueNormalized") then
      ok,text=r.TrackFX_FormatParamValueNormalized(t,n.idx,k,value)
    end
    if (not ok or not text or text=="") and rawget(r,"TrackFX_GetFormattedParamValue") then
      ok,text=r.TrackFX_GetFormattedParamValue(t,n.idx,k,"")
    end
    local display=ok and text and text~="" and visible(text) or nil
    if display then takeBudget(s,"text",#display) end
    return {key=b.key,name=b.name,index=k,value_normalized=value,display=display}
  end
  local function effect(s,t,track,n,only,check)
    check()
    local id=need(pointId(n.id))
    local offline=boolean(r.TrackFX_GetOffline(t,n.idx))
    local size=not offline and count(r.TrackFX_GetNumParams(t,n.idx)) or 0
    pointCheck(not only or not offline and only<size)
    takeBudget(s,"params",only and 1 or size)
    takeBudget(s,"text",#n.ident+#n.name)
    local parent=n.parent.idx~=-1 and need(pointId(n.parent.id)) or nil
    local data={name=n.name,parent=parent,position=n.pos,parallel=finite(n.parallel),
      enabled=boolean(r.TrackFX_GetEnabled(t,n.idx)),offline=offline,param_count=not offline and size or nil}
    local row=record(s,"fx",track,id,data)
    row.ident,row.params=n.ident,{}
    if offline then s.offline=s.offline+1 end
    if size>0 then need(n.ident~="") end
    for i=only or 0,only or size-1 do
      if i%32==0 then check() end
      row.params[#row.params+1]=parameter(s,t,n,i)
    end
    pointCheck((offline or r.TrackFX_GetNumParams(t,n.idx)==size)
      and r.TrackFX_GetOffline(t,n.idx)==offline and pointNode(t,n))
  end

  -- Compare public event fields exactly, ignoring editor selection.
  -- The packed rows never enter the result or a project state chunk.
  local function midi(s,take,row,check)
    local ok,notes,controls=r.MIDI_CountEvts(take)
    need(ok and ok~=0)
    takeBudget(s,"events",count(notes)+count(controls))
    row.notes,row.controls={},{}
    for i=0,notes-1 do
      if i%64==0 then check() end
      local found,_,muted,a,b,ch,pitch,v=r.MIDI_GetNote(take,i)
      need(found)
      row.notes[i+1]=string.pack("ddBBBB",finite(a),finite(b),boolean(muted) and 1 or 0,ch,pitch,v)
    end
    for i=0,controls-1 do
      if i%64==0 then check() end
      local found,_,muted,a,typ,ch,key,v=r.MIDI_GetCC(take,i)
      need(found)
      row.controls[i+1]=string.pack("dBBBBB",finite(a),boolean(muted) and 1 or 0,typ,ch,key,v)
    end
    row.data.note_count,row.data.control_count=notes,controls
  end
  local function items(s,t,track,check,wanted)
    local total=count(r.CountTrackMediaItems(t))
    if wanted then pointCheck(total<=8192,"limit") end
    takeBudget(s,"items",wanted and 1 or total)
    for i=0,total-1 do
      if i%32==0 then check() end
      local it=r.GetTrackMediaItem(t,i)
      pointCheck(it and r.ValidatePtr2(s.proj,it,"MediaItem*") and r.GetMediaItemTrack(it)==t)
      local ok,g=r.GetSetMediaItemInfo_String(it,"GUID","",false)
      local id=need(ok and pointId(g))
      if wanted and id:lower()~=wanted:lower() then goto continue end
      pointCheck(not s.item,"ambiguous")
      if wanted then pointCheck(wanted==id);s.item=id end
      local take=r.GetActiveTake(it)
      local function v(k) return finite(r.GetMediaItemInfo_Value(it,k)) end
      local data={start_ms=finite(v("D_POSITION")*1000),length_ms=finite(v("D_LENGTH")*1000),
        muted=v("B_MUTE")~=0,looped=v("B_LOOPSRC")~=0,take_kind="empty"}
      level(data,v("D_VOL"))
      local row=record(s,"item",track,id,data)
      if take then
        local found,token=r.GetSetMediaItemTakeInfo_String(take,"GUID","",false)
        row.take=need(found and pointId(token))
        data.take_kind=boolean(r.TakeIsMIDI(take)) and "midi" or "audio"
        data.transpose_semitones=finite(r.GetMediaItemTakeInfo_Value(take,"D_PITCH"))
        data.play_rate=finite(r.GetMediaItemTakeInfo_Value(take,"D_PLAYRATE"))
        data.source_offset_ms=finite(r.GetMediaItemTakeInfo_Value(take,"D_STARTOFFS")*1000)
        if data.take_kind=="midi" then midi(s,take,row,check) end
      end
      pointCheck(not wanted or data.take_kind=="midi","unsupported")
      pointCheck(r.GetActiveTake(it)==take and r.GetTrackMediaItem(t,i)==it)
      ::continue::
    end
    pointCheck(not wanted or s.item)
  end
  local function envelopes(s,t,track,check)
    local total=count(r.CountTrackEnvelopes(t))
    takeBudget(s,"envelopes",total)
    for i=0,total-1 do
      check()
      local env=r.GetTrackEnvelope(t,i)
      need(env and r.ValidatePtr2(s.proj,env,"TrackEnvelope*"))
      local ok,g=r.GetSetEnvelopeInfo_String(env,"GUID","",false)
      local id=need(ok and pointId(g))
      local found,name=r.GetEnvelopeName(env,"")
      need(found and type(name)=="string")
      takeBudget(s,"text",#name)
      local n=count(r.CountEnvelopePoints(env))
      takeBudget(s,"points",n)
      local row=record(s,"envelope",track,id,{name=name,point_count=n,
        automation_item_count=count(r.CountAutomationItems(env))})
      row.points={}
      for j=0,n-1 do
        if j%64==0 then check() end
        local have,time,v,shape,tension=r.GetEnvelopePoint(env,j)
        need(have)
        row.points[j+1]=string.pack("ddBd",finite(time),finite(v),shape,finite(tension))
      end
    end
  end
  local limits={fx=512,params=8192,routes=1024,items=512,events=8192,envelopes=256,
    points=8192,text=512*1024}
  local function sample(proj,payload,check)
    local target,reference=pointParts(payload)
    pointCheck(target and not reference,"unsupported")
    local track,wanted=target:match("^p1 item (%x+) (%x+)$")
    if wanted then
      pointCheck(pointId(wanted)==wanted)
      target="p1 track "..track
    end
    pointCheck(not target:match("^p1 marker ") and not target:match("^p1 region ")
      and not target:match("^p1 area "),"unsupported")
    local obj=resolvePoint(proj,target)
    local kind=wanted and "item" or obj.kind
    local s={proj=proj,payload=payload,kind=kind,tokens=obj.tokens,rows={},order={},routes={},peers={},
      left={},offline=0,from=obj.from,to=obj.to,index=obj.param}
    for k,v in pairs(limits) do s.left[k]=v end
    check()
    if wanted then
      items(s,obj.tr,track,check,wanted)
    elseif obj.node then
      takeBudget(s,"fx",1)
      effect(s,obj.tr,s.tokens[1],obj.node,obj.param,check)
      if obj.param then
        local p=s.rows[s.order[1]].params[1]
        pointCheck(p.key==obj.paramIdent and p.name==obj.paramName)
      else
        s.rows[s.order[1]].data.fx_slots=obj.slots
      end
    elseif obj.src then
      takeBudget(s,"routes",1)
      route(s,obj.src,0,obj.idx,obj)
    else
      local members={}
      for i,t in ipairs(obj.members) do
        check()
        local id=s.tokens[i]
        members[id]=true
        mix(s,t,id)
        for cat=-1,0 do
          local total=count(r.GetTrackNumSends(t,cat))
          takeBudget(s,"routes",total)
          for j=0,total-1 do
            if j%16==0 then check() end
            route(s,t,cat,j)
          end
        end
        local tree={tr=t}
        pointCheck(count(r.TrackFX_GetCount(t))<=s.left.fx,"limit")
        readFx(tree,s.left.fx,check)
        takeBudget(s,"fx",#tree.order)
        for _,n in ipairs(tree.order) do effect(s,t,id,n,nil,check) end
        items(s,t,id,check)
        envelopes(s,t,id,check)
      end
      for _,row in pairs(s.routes) do
        pointCheck(row.paired or not (members[row.track] and members[row.destination]))
      end
      checkPeers(s,check)
    end
    pointCheck(pointSlots(proj,obj))
    check()
    s.proj,s.routes,s.peers=nil,nil,nil
    s.counts={offline_fx=s.offline}
    for k,v in pairs(s.left) do if k~="text" then s.counts[k]=limits[k]-v end end
    s.left,s.offline=nil,nil
    return s
  end
  local function sameScope(a,b)
    pointCheck(a.payload==b.payload and a.kind==b.kind and equal(a.tokens,b.tokens))
    if a.item then pointCheck(a.rows[a.order[1]].take==b.rows[b.order[1]].take) end
  end
  observePoint=guarded(function(proj,payload,previous,confirm)
    pointCheck(not previous or previous.payload==payload)
    local start=r.time_precise()
    pointCheck(proj and proj==r.EnumProjects(-1,""))
    local revision=count(r.GetProjectStateChangeCount(proj))
    local function check()
      pointCheck(r.time_precise()-start<.25,"timeout")
      pointCheck(proj==r.EnumProjects(-1,"") and revision==r.GetProjectStateChangeCount(proj))
    end
    -- Some in-script edits leave the revision untouched. Resolve again
    -- from scratch and compare every observed field before returning.
    local s=sample(proj,payload,check)
    if previous then sameScope(previous,s) end
    if confirm then
      -- A blocking menu can outlive both the displayed values and the
      -- target. Compare the raw endpoint, including non-displayed facts.
      pointCheck(previous and previous.revision=="r"..revision and equal(previous.rows,s.rows)
        and equal(previous.order,s.order))
    end
    pointCheck(equal(s,sample(proj,payload,check)))
    check()
    s.revision,s.sampled_at_host_seconds="r"..revision,start
    return s
  end)

  local function array(...)
    return setmetatable({...},{__array=true})
  end
  local function paramToken(fx,row,p)
    -- Same opaque binding as fx.lua. Never expose the host's identifier,
    -- which can contain an installation path.
    local h=5381
    for _,s in ipairs({fx,row.ident,p.key,p.name}) do
      for i=1,#s do h=h*33+s:byte(i) end
      h=h*33+255
    end
    return "k"..p.index.."_"..string.format("%016x",h)
  end
  local function note(raw,index)
    local a,b,muted,ch,pitch,v=string.unpack("ddBBBB",raw)
    return {index=index-1,start_ppq=a,end_ppq=b,muted=muted~=0,channel=ch+1,pitch=pitch,velocity=v}
  end
  -- Public note indices are local to an endpoint. Only pair a key that
  -- occurs exactly once on each side. Cancel exact duplicates by count.
  local function noteChanges(old,new,emit)
    local function group(rows)
      local byKey,keys,counts={},{},{}
      for i,raw in ipairs(rows) do
        local key=raw:sub(1,8)..raw:sub(18,19)
        keys[i]=key
        byKey[key]=byKey[key] and 0 or i
        counts[raw]=(counts[raw] or 0)+1
      end
      return keys,byKey,counts
    end
    local keys,left,before=group(old)
    local _,right,after=group(new)
    local used={}
    for i,raw in ipairs(old) do
      if after[raw] then
        after[raw]=after[raw]-1
        if after[raw]==0 then after[raw]=nil end
      else
        local key=keys[i]
        local j=left[key]==i and right[key] or nil
        if j==0 then j=nil end
        if j then used[j]=true end
        emit(note(raw,i),j and note(new[j],j))
      end
    end
    for i,raw in ipairs(new) do
      if before[raw] and before[raw]>0 then before[raw]=before[raw]-1
      elseif not used[i] then emit(nil,note(raw,i)) end
    end
  end
  local function interval(a,b,points)
    local i,j,k=1,#a,#b
    while i<=j and i<=k and a[i]==b[i] do i=i+1 end
    while j>=i and k>=i and a[j]==b[k] do j,k=j-1,k-1 end
    local function span(rows,last)
      if last<i then return end
      local x={first_index=i-1,last_index=last-1}
      x[points and "first_seconds" or "first_ppq"]=string.unpack("d",rows[i])
      x[points and "last_seconds" or "last_ppq"]=string.unpack("d",rows[last])
      return x
    end
    return span(a,j),span(b,k)
  end
  pointChanges=guarded(function(a,b,key)
    sameScope(a,b)
    pointCheck(not key or #key==32 and key:match("^%x+$"),"unsupported")
    local prefix=key and "t_"..key:sub(1,12).."_"
    local suffix=key and "_ref" or "_id"
    local function ref(token) return prefix and prefix..token or token end
    local function child(t,id,tag) return key and ref(t)..tag..id or id end
    local function identify(x,row,p)
      if row.kind=="send" then
        x["source"..suffix],x["destination"..suffix]=ref(row.track),ref(row.destination)
        x.send_id=stamp(row.id)
        return
      end
      x["track"..suffix]=ref(row.track)
      if row.kind=="fx" then
        local fx=child(row.track,row.id,"_fx_")
        x["fx"..suffix]=fx
        if p then x.index,x["param"..suffix]=p.index,paramToken(fx,row,p) end
      elseif row.kind=="item" then x["item"..suffix]=child(row.track,row.id,"_i_")
      elseif row.kind=="envelope" then x.envelope_id=row.id end
    end
    local scope={kind=b.kind}
    if b.kind=="tracks" then
      local tracks=array()
      for i,t in ipairs(b.tokens) do tracks[i]=ref(t) end
      scope["track"..suffix.."s"]=tracks
    else
      local row=b.rows[b.order[1]]
      identify(scope,row,b.index and row.params[1])
      if b.from then
        scope.source_channels=array(b.from,b.from+1)
        scope.destination_channels=array(b.to,b.to+1)
      end
    end
    local changes=array()
    local function emit(row,kind,old,new,p)
      pointCheck(#changes<256,"limit")
      local x={kind=kind,before=old,after=new,change=not old and "added" or not new and "removed" or "changed"}
      identify(x,row,p)
      changes[#changes+1]=x
      return x
    end
    local function public(row)
      if not row then return end
      local x={}
      for k,v in pairs(row.data) do
        if k=="parent" then
          if row.kind=="track" then x["parent"..suffix]=ref(v)
          else x["parent_fx"..suffix]=child(row.track,v,"_fx_") end
        elseif k=="name" then
          x.name=row.ident and row.ident:lower():find("reasamplomatic",1,true)
            and "ReaSamplOmatic5000" or visible(v)
        else x[k]=v end
      end
      return x
    end
    local function value(p)
      return {name=visible(p.name),value_normalized=p.value_normalized,display=p.display}
    end
    local function compare(old,new)
      local row=old or new
      local kind=row.kind
      if not old or not new then
        emit(row,kind,public(old),public(new))
        return
      end
      pointCheck(old.track==new.track and old.id==new.id and old.destination==new.destination)
      local changed=not equal(old.data,new.data)
      if kind=="fx" then
        pointCheck(old.ident==new.ident)
        local layout=#old.params~=#new.params
        for i,p in ipairs(old.params) do
          local q=new.params[i]
          if not q or p.index~=q.index or p.key~=q.key or p.name~=q.name then
            pointCheck(not b.index)
            layout=true
          elseif p.value_normalized~=q.value_normalized or p.display~=q.display then
            emit(row,"param",value(p),value(q),p)
          end
        end
        if not b.index and (changed or layout) then
          emit(row,kind,public(old),public(new)).parameter_layout_changed=layout
        end
      elseif kind=="item" or kind=="envelope" then
        local take=old.take~=new.take
        local x,y=public(old),public(new)
        if not take then
          for _,field in ipairs({"notes","controls","points"}) do
            if old[field] and not equal(old[field],new[field]) then
              if field=="notes" and b.kind=="item" then
                noteChanges(old.notes,new.notes,function(u,v) emit(row,"note",u,v) end)
              else
                changed=true
                x[field],y[field]=interval(old[field],new[field],field=="points")
              end
            end
          end
        end
        if changed or take then
          local delta=emit(row,kind,x,y)
          if take then delta.active_take_changed=true end
        end
      elseif changed then emit(row,kind,public(old),public(new)) end
    end
    for _,k in ipairs(a.order) do compare(a.rows[k],b.rows[k]) end
    for _,k in ipairs(b.order) do if not a.rows[k] then compare(nil,b.rows[k]) end end
    local coverage={before=a.counts,after=b.counts,endpoint_only=true}
    if b.kind=="track" or b.kind=="tracks" then
      coverage.routes="sends_receives_hardware_count"
      coverage.envelopes="base_point_spans_automation_item_count"
      coverage.midi="active_take_note_and_channel_event_spans"
    elseif b.kind=="item" then
      coverage.midi="active_take_notes_and_channel_event_spans"
      coverage.note_match="unique_start_channel_pitch"
    end
    if coverage.midi then coverage.midi_excludes="selection_shapes_release_velocity_text_sysex" end
    if b.kind~="send" and b.kind~="item" then
      coverage.parameters=b.index and "pointed_only" or "matching_online_fx_index_identifier_name"
      coverage.private_state=false
    end
    return {kind=b.kind,scope=scope,coverage=coverage,change_count=#changes,changes=changes,
      before_revision=a.revision,after_revision=b.revision,
      before_host_seconds=a.sampled_at_host_seconds,after_host_seconds=b.sampled_at_host_seconds}
  end)
end
