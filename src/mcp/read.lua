-- A single fixed Action, invoked synchronously from the extension. The empty
-- defer suppresses ReaScript's automatic undo point; there is no polling loop.
local r=reaper
r.set_action_options(3) -- replace only our own pending empty defer on a burst
r.defer(function() end)
if not r.MarineRead_Claim or not r.MarineRead_Reply then return end
local request=r.MarineRead_Claim()
if not request or request=="" then return end
local renderCopy=false
--@@PLANNER_BEGIN@@
local reader=(function()
--@@READ_MODEL@@
end)()

local function array() return setmetatable({},{__array=true}) end
local compactJSON,trimEnvelopes
local shortEscape={['"']='"',["\\"]="\\",["\b"]="b",["\f"]="f",["\n"]="n",["\r"]="r",["\t"]="t"}
local function encode(x,exact)
  if type(x)=="string" then
    return '"'..x:gsub('[%z\1-\31\\"]',function(c)
      if compactJSON and shortEscape[c] then return "\\"..shortEscape[c] end
      return string.format("\\u%04x",string.byte(c))
    end)..'"'
  end
  if type(x)=="number" then
    if x~=x or math.abs(x)==math.huge then return "null" end
    if compactJSON and math.tointeger(x) and not (x==0 and 1/x<0) then return tostring(math.tointeger(x)) end
    local text=tostring(x)
    if exact==true and tonumber(text)~=x then return string.format("%.17g",x) end
    return text
  end
  if type(x)=="boolean" then return tostring(x) end
  local parts={}
  if getmetatable(x) then
    for i,v in ipairs(x) do parts[i]=encode(v,exact) end
    return "["..table.concat(parts,",").."]"
  end
  for k,v in pairs(x) do
    local text=encode(v,exact==true or k=="observation" or k=="deck_changes" or k=="note_window"
      or k=="area" or k=="areas" or k=="_note_previews")
    if ((x.time_ms and x.shape) or x.curve_id or (x.slot and x.unit) or x.actual_shift_ms or x.actual_start_ms
        or x.revision_changed~=nil or x.area_ref
        or k=="value_normalized")
      and type(v)=="number" and tonumber(text)~=v then
      text=string.format("%.17g",v)
    end
    parts[#parts+1]=encode(k)..":"..text
  end
  return "{"..table.concat(parts,",").."}"
end

local function requireThat(ok,code)
  if not ok then error({error=code},0) end
end
-- FX display probes and change plans share finite, big-endian doubles.
local function unpackValue(bits)
  requireThat(bits and #bits==16 and bits:match("^%x+$"),"BAD_VALUES")
  local raw=bits:gsub("%x%x",function(x) return string.char(tonumber(x,16)) end)
  local v=string.unpack(">d",raw)
  requireThat(v==v and math.abs(v)<math.huge,"BAD_VALUES")
  return v
end
--@@TEMPORARY@@
local function label(s)
  if not s or s:find("[A-Za-z]:[/\\]") or s:match("^/") or s:match("^\\\\") then
    return "[hidden]"
  end
  return s
end
local function displayControl(ch)
  return ch<32 or (ch>=127 and ch<=159) or (ch>=0x2028 and ch<=0x202e)
    or (ch>=0x2066 and ch<=0x2069)
end
local function safe(s)
  if not s or #s>256 or not utf8.len(s) or label(s)=="[hidden]" then return false end
  for _,ch in utf8.codes(s) do
    if displayControl(ch) then return false end
  end
  return true
end
local function db(v)
  return v>0 and math.floor(2000*math.log(v,10)+.5)/100 or nil
end
local function number(t,field)
  local value=reader.number(t,field)
  if type(value)~="number" or value~=value or math.abs(value)==math.huge then
    error({error="READ_UNAVAILABLE",field=field},0)
  end
  return value
end

-- Page identity describes order and membership. It deliberately excludes the
-- project edit counter. Values are always fresh; no page caches a track handle.
local function fold(hash,value)
  for j=1,#value do hash=hash*33+value:byte(j) end
  return hash*33+255
end
local proof,pcm,briefRead,briefTitles
local sharedReplyBytes=0
local readback
local renderScanMs,replyLimit=300,512*1024
-- A new take has no PPQ map to inspect at preview time. Only advertise
-- and plan its audition if the host can supply the native creation grid.
local function newMidiGrid()
  if not r.get_config_var_string then return end
  local read,ok,s=pcall(r.get_config_var_string,"miditicksperbeat")
  local n=read and ok and type(s)=="string" and s:match("^%d+$") and tonumber(s)
  if n and n>0 and n<=0x7fffffff then return math.tointeger(n) end
end
local function read()
  local a={}
  for part in request:gmatch("%S+") do a[#a+1]=part end
  local key,ticks,op=a[1],tonumber(a[2]),a[3]
  if (op=="commit" or op=="choose") and a[#a]=="@capture" then
    a[#a],readback=nil,true
  end
  local proj=r.EnumProjects(-1,"")
  local revision="r"..r.GetProjectStateChangeCount(proj)
  local count=r.CountTracks(proj)
  local result={project_ref="p_"..key,revision=revision,sampled_at_host_seconds=r.time_precise()}
  local function unpackName(hex)
    if not hex or hex=="-" then return nil end
    requireThat(#hex<=512 and #hex%2==0 and hex:match("^%x+$"),"BAD_QUERY")
    return (hex:gsub("%x%x",function(pair) return string.char(tonumber(pair,16)) end)):lower()
  end
  local function ref(t)
    local guid=reader.guid(t)
    requireThat(guid~="","TRACK_CHANGED")
    return "t_"..key:sub(1,12).."_"..guid:gsub("[{}%-]","")
  end
  local function identity(t,want)
    local row={track_ref=ref(t),name=label(reader.name(t)),number=number(t,"IP_TRACKNUMBER")}
    local parentRef,parentName=not want or want("parent_ref"),not want or want("parent_name")
    if parentRef or parentName then
      local parent=r.GetParentTrack(t)
      if parent and parentRef then row.parent_ref=ref(parent) end
      if parent and parentName then row.parent_name=label(reader.name(parent)) end
    end
    return row
  end
  local function track(t,want)
    local row=identity(t,want)
    if want("gain_db") or want("silent_gain") then
      local vol=number(t,"D_VOL")
      if want("gain_db") then row.gain_db=db(vol) end
      if want("silent_gain") then row.silent_gain=vol<=0 end
    end
    if want("channels") then row.channels=number(t,"I_NCHAN") end
    if want("muted") then row.muted=number(t,"B_MUTE")~=0 end
    if want("solo") then row.solo=number(t,"I_SOLO")~=0 end
    if want("selected") then row.selected=r.IsTrackSelected(t) end
    if want("folder") then row.folder=number(t,"I_FOLDERDEPTH")>0 end
    if want("item_count") then row.item_count=r.CountTrackMediaItems(t) end
    if want("fx_count") then row.fx_count=r.TrackFX_GetCount(t) end
    if want("sends") then row.sends=r.GetTrackNumSends(t,0) end
    if want("receives") then row.receives=r.GetTrackNumSends(t,-1) end
    return row
  end
--@@MARKERS@@
--@@AREAS@@
--@@AUDIO@@
  -- Only the host can supply a root. Older extensions reject this query.
  local function sampleRoot()
    if renderCopy or not r.MarineRead_Sample then return end
    local token,folder=(r.MarineRead_Sample("?") or ""):match("^ROOT (sr_[0-9a-f]+) (.+)$")
    if token and #token==35 and safe(folder) and not folder:find("[%.:\\|]")
      and not folder:find("//",1,true) and folder:sub(-1)~="/"
      and folder:match("^[^/]+"):lower()~="media" then
      return {root_ref=token,folder=folder}
    end
  end
  local deckBridge,deckPair=rawget(r,"MarineRead_Point"),false
  if not renderCopy and type(deckBridge)=="function" and (op=="project" or op=="point" and a[4]=="pair") then
    local ok,version=pcall(deckBridge,"features")
    deckPair=ok and version=="p2"
  end
  local collaboration=false
  if op=="project" then
    if deckPair and reader.observePoint then
      local ok,version=pcall(deckBridge,"collaboration")
      collaboration=ok and version=="c1"
    end
    result.pre_fx_available=a[5]=="pcm"
    local state=r.GetPlayState()
    local name=r.GetProjectName(proj)
    result.name=label(name)
    local _,file=r.EnumProjects(-1,"")
    result.saved=file~=nil and file~=""
    if result.saved then result.sample_root=sampleRoot() end
    result.dirty=r.IsProjectDirty(proj)~=0
    result.features=array()
    result.render_scan_ms=renderScanMs
    for i,v in ipairs({"fx.installed","fx.writable_enum","fx.param_search","fx.names_only","fx.display_at","fx.latency","tempo.write","midi.cc","midi.transpose","midi.edit_notes",
      "midi.edit_pitch_bend","midi.insert_pitch_bend","midi.ppq_window","midi.digest","midi.note_channels","midi.project_time","midi.batch",
        "routing.set_main_send","routing.send_modes","changes.delete","media.synthesize_batch","project.render_levels",
        "project.save_first","envelope.dense","routing.set_send","fx.set_sample","fx.set_preset","fx.copy","fx.state","render.streamed_preflight"}) do result.features[i]=v end
    result.features[#result.features+1]="midi.audition_notes"
    result.features[#result.features+1]="midi.note_variants"
    result.features[#result.features+1]="midi.selected_notes"
    result.features[#result.features+1]="midi.selected_items"
    result.features[#result.features+1]="fx.param_suggestions"
    if markerIO.supported() then
      result.features[#result.features+1]="timeline.marker_state"
      result.features[#result.features+1]="scope.region"
    end
    result.features[#result.features+1]="midi.relative_notes"
    result.features[#result.features+1]="midi.relative_velocity_trials"
    result.features[#result.features+1]="midi.shared_ranges"
    result.features[#result.features+1]="midi.note_window"
    result.features[#result.features+1]="midi.replace_within"
    result.features[#result.features+1]="midi.audition_replace"
    if newMidiGrid() then result.features[#result.features+1]="midi.audition_insert" end
    result.features[#result.features+1]="midi.millisecond_notes"
    result.features[#result.features+1]="scope.first_proposal"
    result.features[#result.features+1]="scope.fixed_audio"
    if rawget(r,"MarineRead_Replay") then result.features[#result.features+1]="audio.round_replay" end
    if type(rawget(r,"MarineRead_ListenFeedback"))=="function" then result.features[#result.features+1]="audio.listen_feedback" end
    if collaboration then
      result.features[#result.features+1]="project.observe"
      result.features[#result.features+1]="deck.demo"
    end
    if type(rawget(r,"MarineRead_ListenMoment"))=="function" then
      result.features[#result.features+1]="audio.listen_moments"
      local ok,version=pcall(r.MarineRead_ListenMoment,"features","")
      if deckPair and ok and version=="c1" then result.features[#result.features+1]="audio.listen_cue" end
    end
    if type(rawget(r,"MarineRead_TrialAdjust"))=="function" then result.features[#result.features+1]="audio.local_trials" end
    result.features[#result.features+1]="changes.recheck"
    if a[6]=="context" then
      result.features[#result.features+1]="project.context"
      result.features[#result.features+1]="project.areas"
    end
    if type(deckBridge)=="function" then result.features[#result.features+1]="deck.point" end
    if deckPair then
      result.features[#result.features+1]="deck.pair"
      result.features[#result.features+1]="deck.moments"
    end
    result.track_count=count
    result.playing=(state&1)~=0
    result.paused=(state&2)~=0
    result.recording=(state&4)~=0
    if result.playing then result.position_seconds=r.GetPlayPosition()
    else result.position_seconds=r.GetCursorPosition() end
    requireThat(type(result.position_seconds)=="number" and math.abs(result.position_seconds)<math.huge,"READ_UNAVAILABLE")
    local num,den,bpm=r.TimeMap_GetTimeSigAtTime(proj,result.position_seconds)
    result.time_signature={numerator=num,denominator=den}
    result.tempo_bpm=bpm
    result.position_qn=r.TimeMap2_timeToQN(proj,result.position_seconds)
    result.length_seconds=r.GetProjectLength(proj)
    result.host_ticks=ticks
    result.read_only=a[4]~="reviewed"
    result.reaper_version=r.GetAppVersion()
    if not a[7] then return result end
  end

  local rows=array()
  result.tracks=rows
  if op=="tracks" then
    local first,limit=tonumber(a[4]),tonumber(a[5])
    requireThat(first and first>=0 and limit and limit>=1 and limit<=256 and a[6],"BAD_QUERY")
    local needle=unpackName(a[6])
    local all,fields=not a[8] or a[8]=="-",{}
    if not all then
      for f in a[8]:gmatch("[^,]+") do fields[f]=true end
    end
    local function want(f) return all or fields[f] end
    -- Host counters can stay unchanged during script edits. Track order and
    -- membership of a filtered result must not silently shift between pages.
    if first>0 or count>limit then
      local hash=fold(5381,key)
      for i=0,count-1 do
        local t=r.GetTrack(proj,i)
        if not needle or label(reader.name(t)):lower():find(needle,1,true) then
          hash=fold(hash,i.."|"..ref(t).."|"..number(t,"I_FOLDERDEPTH"))
          if needle then
            local parent=r.GetParentTrack(t)
            if parent then hash=fold(hash,ref(parent)) end
          end
        end
      end
      local token="t"..string.format("%016x",hash)
      requireThat((a[7]=="-" and first==0) or a[7]==token,"STALE_CURSOR")
      result.page_version=token
    else
      requireThat(a[7]=="-","STALE_CURSOR")
    end
    for i=first,count-1 do
      local t=r.GetTrack(proj,i)
      if not needle or label(reader.name(t)):lower():find(needle,1,true) then
        if #rows==limit then result.next_offset=i;break end
        rows[#rows+1]=track(t,want)
      end
    end
  else
    local budget=512
    local sendPositions={[0]="post_fader_post_pan",[1]="pre_fx",[3]="post_fx"}
    local function route(t,cat,i)
      budget=budget-1
      requireThat(budget>=0,"RESULT_TOO_LARGE")
      local function get(field)
        local v=r.GetTrackSendInfo_Value(t,cat,i,field)
        requireThat(v~=nil and v==v,"ROUTE_UNAVAILABLE")
        return v
      end
      local other=get(cat==0 and "P_DESTTRACK" or "P_SRCTRACK")
      requireThat(other and r.ValidatePtr2(proj,other,"MediaTrack*"),"TRACK_CHANGED")
      local from,n,to,m=reader.channels(get("I_SRCCHAN"),get("I_DSTCHAN"))
      local side=reader.sendSide(t,cat,i)
      local mode,level=get("I_SENDMODE"),get("D_VOL")
      return {peer=identity(other),index=i,source_first=from,source_count=n,
              destination_first=to,destination_count=m,
              panel_pair=n>0 and side>=2 and m==2 and reader.pairName(side) or nil,
              mode=reader.modeName(mode),mode_id=mode,position=sendPositions[mode],
              muted=get("B_MUTE")~=0,gain_db=db(level),silent_gain=level<=0,
              midi_enabled=(get("I_MIDIFLAGS")&31)~=31},level
    end
--@@FX@@
--@@TEMPO@@
--@@TIMELINE@@
    if op=="project" or op=="point" then
--@@CONTEXT@@
    end
--@@ENVELOPES@@
--@@RECEIPTS@@
    if op=="preview" or op=="batch" or op=="prepare" or op=="verify" or op=="commit"
      or op=="begin" or op=="trial" or op=="choose" or op=="variant" then
      -- Keep planner and transaction locals separate from the assembled read queries.
      return (function()
--@@CHANGES@@
      end)()
    end
    requireThat((op=="routes" or op=="fx" or op=="measure") and a[4],"BAD_QUERY")
    local wanted,targets={},{}
    local sourceName=op=="routes" and unpackName(a[6])
    local destName=op=="routes" and unpackName(a[7])
    local sources,dests=array(),array()
    if not sourceName then
      for id in a[4]:gmatch("[^,]+") do
        requireThat(not targets[id] and #wanted<((op=="fx" and not a[5]) and 80 or 32),"BAD_TARGETS")
        wanted[#wanted+1]=id;targets[id]=true
      end
      requireThat(#wanted>0,"BAD_TARGETS")
    end
    local masterOnly=op=="fx" and #wanted==1 and targets.master
    for i=0,masterOnly and -1 or count-1 do
      local tr=r.GetTrack(proj,i)
      local id=ref(tr)
      if sourceName or destName then
        local name=label(reader.name(tr)):lower()
        if name~="[hidden]" and name==sourceName then
          requireThat(#sources<32,"TOO_MANY_MATCHES")
          sources[#sources+1]=identity(tr)
          wanted[#wanted+1]=id;targets[id]=true
        end
        if name~="[hidden]" and name==destName then
          requireThat(#dests<32,"TOO_MANY_MATCHES")
          dests[#dests+1]=identity(tr)
        end
      end
      if targets[id] then
        requireThat(targets[id]==true,"AMBIGUOUS_TRACK")
        targets[id]=tr
      end
    end
    local function unique(name,items,role)
      if name and #items~=1 then
        error({error=#items==0 and "TRACK_NOT_FOUND" or "AMBIGUOUS_TRACK",
               connection="unknown",role=role,candidates=items,project_ref=result.project_ref,
               revision=revision},0)
      end
    end
    unique(sourceName,sources,"source")
    unique(destName,dests,"destination")


    -- Explicit paging is scoped to one track and one direction. Never use
    -- only a partial page to decide whether a destination is connected.
    local function pageRoutes(t,cat,field)
      local offset,limit=tonumber(a[9]),tonumber(a[10])
      requireThat(#wanted==1 and not destName and not sourceName and a[5]==field and
        offset and offset>=0 and limit and limit>=1 and limit<=512,"BAD_QUERY")
      local total=r.GetTrackNumSends(t,cat)
      local hash=fold(5381,ref(t)..field)
      for i=0,total-1 do
        local function get(k) return r.GetTrackSendInfo_Value(t,cat,i,k) end
        local peer=get(cat==0 and "P_DESTTRACK" or "P_SRCTRACK")
        requireThat(peer and r.ValidatePtr2(proj,peer,"MediaTrack*"),"TRACK_CHANGED")
        hash=fold(hash,ref(peer).."|"..get("I_SRCCHAN").."|"..get("I_DSTCHAN"))
      end
      local token="r"..string.format("%016x",hash)
      requireThat((offset==0 and a[11]=="-") or a[11]==token,"STALE_CURSOR")
      result.total=total
      if offset+limit<total then
        result.next_offset=offset+limit
        result.page_version=token
      end
      return offset,math.min(total,offset+limit)-1
    end

    if op=="measure" then
      requireThat(not a[9] and (not a[8] or a[8]=="p")
        and (a[5]=="pre_fx" or a[5]=="post_fx" or a[5]=="post_fader"),"BAD_QUERY")
      result.window=window(a[6],a[7])
      result.window.position=a[5]
      reader.measureSource(proj,result.window,a[8],targets,ref)
    end
    local function describe(id)
      local t=targets[id]
      local row
      if op=="fx" and id=="master" then
        requireThat(not a[5],"BAD_QUERY")
        t=r.GetMasterTrack(proj)
        requireThat(t and r.ValidatePtr2(proj,t,"MediaTrack*"),"STALE_TARGET")
        row={number=0,name="MASTER",master=true,track_ref="master"}
      else
        requireThat(t~=true,"STALE_TARGET")
        row=identity(t)
      end
      rows[#rows+1]=row
      if op=="measure" then
        stem(t,result.window,1,1)
      elseif op=="routes" then
        row.main_send=number(t,"B_MAINSEND")>0
        row.hardware_outputs=r.GetTrackNumSends(t,1)
        row.channels=number(t,"I_NCHAN")
        for cat,field in pairs({[0]="sends",[-1]="receives"}) do
          if a[5]=="both" or a[5]==field then
            row[field]=array()
            local first,last=0,r.GetTrackNumSends(t,cat)-1
            if a[9] then first,last=pageRoutes(t,cat,field) end
            for i=first,last do row[field][i-first+1]=route(t,cat,i) end
          end
        end
        if destName then
          local first=tonumber(a[8])
          requireThat(row.sends and first and first>=1 and first<128,"BAD_QUERY")
          row.connection="not_connected"
          row.destination=dests[1]
          row.destination_pair_first=first
          for _,s in ipairs(row.sends) do
            if s.peer.track_ref==dests[1].track_ref and s.destination_first<=first
                and s.destination_first+s.destination_count>first+1 then
              row.connection="connected"
            end
          end
        end
      else
        describeFx(row,t)
      end
    end
    for _,id in ipairs(wanted) do describe(id) end
  end
  requireThat(r.EnumProjects(-1,"")==proj and "r"..r.GetProjectStateChangeCount(proj)==revision,"SNAPSHOT_CHANGED")
  return result
end

--@@PLANNER_END@@
local ok,data=pcall(read)
if not ok then data=type(data)=="table" and data or {error="READ_FAILED"} end
local phase=request:match("^%S+ %S+ (%S+)")
if phase=="preview" or phase=="batch" or phase=="prepare" then
  data.preview_only=true
  data.writes_performed=0
end
if data.error and (phase=="preview" or phase=="batch" or phase=="prepare" or phase=="verify" or phase=="commit"
    or phase=="begin" or phase=="trial" or phase=="choose" or phase=="variant") then
  if not data.state then
    data.state=((phase=="commit" or phase=="choose") and not ok and data.error=="READ_FAILED") and "unknown" or "rejected"
  end
  if data.state=="rejected" then data.writes_performed=0 end
end
local function reply()
  -- A failed selection may have been compensated or taken over. Preserve
  -- the requests and source facts, never advertise a resolved candidate
  -- as the current result of a failed write.
  if data.error and data.scope and (phase=="trial" or phase=="choose") then
    data.scope.fixed_note_results,data.scope.fixed_note_results_omitted=nil,nil
    for _,slot in ipairs(data.scope.ranges) do
      for _,note in ipairs(slot.notes or {slot}) do
        if note.note_ref then
          note.actual_shift_ms,note.start_ppq,note.end_ppq=nil,nil,nil
          note.actual_velocity,note.actual_velocity_delta=nil,nil
        end
      end
    end
  end
  local body=encode(data)
  -- Give the existing receipt, native plan header, evidence and any shared
  -- trial results priority over optional MIDI details.
  if data._note_previews then
    local reserved=proof and (#proof+2+#data.confirmation_text+256) or 0
    if data.state~="previewed" or #body+reserved+sharedReplyBytes>replyLimit then
      data._note_previews=nil
      body=encode(data)
    end
  end
  -- An observation and a shared demonstration can already take most of a
  -- frame. Never return a partial selection. Leave space for auto_approve.
  if data.context and data.context.areas and #body+32>replyLimit then
    for key,source in pairs(data.context.areas) do
      if source.state=="ok" then
        data.context.areas[key]={state="limit",reason="reply_bytes",total=source.total,rows=array()}
      end
    end
    body=encode(data)
    if #body+32>replyLimit then return encode({error="RESULT_TOO_LARGE"}) end
  end
  if data.journal_operations and #body+135>replyLimit then
    data.journal_operations=nil
    body=encode(data)
  end
  if briefRead and #body>512*1024 then
    briefRead()
    body=encode(data)
  end
  if briefTitles then
    local size=#body
    if proof then
      -- Both prepare and verify carry the review twice. Use the same
      -- budget, independent of the sampling clock and edit counter.
      size=size+#proof+2+#data.confirmation_text
      if phase=="verify" then size=size+#',"preview_only":true' end
      size=size-#tostring(data.sampled_at_host_seconds)-#data.revision
               +#"-1.7976931348623157e+308"+#("r"..math.mininteger)
    end
    if size>512*1024 then
      briefTitles()
      body=encode(data)
    end
  end
  -- linked() adds up to 135 bytes for plan_id and idempotency_key. At
  -- the old receipt ceiling omit only the new, optional review text.
  if phase=="commit" and #body+135>512*1024 then
    local omitted=false
    for _,rows in ipairs({data.changes or data.attempted or {},data.verified or {}}) do
      for _,row in ipairs(rows) do
        if row.event_summary then row.event_summary=nil;omitted=true end
      end
    end
    if omitted then body=encode(data) end
  end
  if trimEnvelopes then
    -- The key is not known at preview. Reserve its maximum only to choose a
    -- smaller representation. Never refuse a short key on that estimate.
    local extra=proof and (#proof+2+#(data.confirmation_text or "")) or (phase=="commit" and 135 or 0)
    if #body+extra>512*1024 then
      compactJSON=true
      body=encode(data)
    end
    if phase=="commit" and #body+extra>512*1024 then
      for _,mode in ipairs({"targets","items","curves"}) do
        trimEnvelopes(mode)
        body=encode(data)
        if #body+extra<=512*1024 then break end
      end
    end
  end
  return body
end
-- A rendered shared range can already fill a frame with per-note results.
-- Budget for all 16 escaped annotations, the opinion and the task header,
-- plus every possible local round (round 1 always comes from the client).
if sharedReplyBytes>0 and data.state=="previewed" and data.scope and data.scope.render then
  local extraRounds=math.max(0,data.scope.max_rounds-1)
  sharedReplyBytes=sharedReplyBytes+16*1024+extraRounds*(64+25*#data.scope.ranges)
end
local encoded,value=pcall(reply)
if not encoded then value='{"error":"READ_FAILED"}'
elseif sharedReplyBytes>0 and data.state=="previewed" and #value+sharedReplyBytes>replyLimit then
  value=encode({error="RESULT_TOO_LARGE",state="rejected",writes_performed=0,
    preview_only=phase~="verify",details={phase="render_preflight",resource="shared_note_results",
      estimated_bytes=#value+sharedReplyBytes,limit=replyLimit}})
elseif type(readback)=="string" and #readback+#value+11<=replyLimit then
  value="@readback "..readback.."\n"..value
elseif pcm and not data.error and (phase=="measure" or phase=="begin" or phase=="trial") then
  value=table.concat(pcm," ").."\n"..value
elseif phase=="commit" and data.state=="file_ready" and data.window and data.window.targets then
  -- Internal only. Match the worker's actual tracks and frame ranges to this
  -- original project's resolved GUIDs, including an implicit end of project.
  local w=data.window
  local head={"@stems",w.start_ms*48,w.duration_ms*48}
  for _,target in ipairs(w.targets) do head[#head+1]=math.tointeger(target.track_number or 0) end
  value=table.concat(head," ").."\n"..value
elseif proof and phase=="trial" and data.state=="candidate" then
  value="@midi "..proof.."\n"..value
elseif proof and data.state=="previewed" then
  local bytes=#proof+2+#value+#data.confirmation_text
  if bytes>replyLimit and data.window and (data.window.targets or (data.window.position and data.window.position~="pre_fx")) then
    value=encode({error="RESULT_TOO_LARGE",state="rejected",writes_performed=0,
      preview_only=phase=="prepare" or nil,details={phase="render_preflight",
      resource="reply_bytes",observed=bytes,limit=replyLimit}})
  else
    value=proof.."\n"..value.."\n"..data.confirmation_text
  end
end
r.MarineRead_Reply(value)
