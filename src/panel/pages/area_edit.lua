-- Local Razor gestures only. The headless Actions share the reader, never
-- this writer. A frame is a preview, not permission to change the project.
local reader=work.readModel
local edit={}
focus.areaEdit=edit
local changed="AREAS CHANGED / RETRY"
local function check(ok,notice)
  if not ok then error({area=notice or changed},0) end
  return ok
end
local function attempt(fn,...)
  local ok,value=pcall(fn,...)
  if ok then return value end
  return nil,type(value)=="table" and value.area or "AREA API FAILED"
end
local function number(v)
  check(type(v)=="number" and math.abs(v*1000.0)<math.huge,"INVALID TIME")
  return v
end
local function span(a,b)
  check(number(b)>number(a),"EMPTY RANGE")
  return {a=a,b=b}
end
local function earlier(a,b) return a.a<b.a or a.a==b.a and a.b<b.b end
local function project(proj)
  check(proj and proj==r.EnumProjects(-1,""),"PROJECT CHANGED")
end
local function current(x)
  check(x.state=="ok" or x.state=="none",x.state=="limit" and "AREA LIMIT" or "CHECK RAZOR DATA")
  return x
end
local function transport()
  local v=math.tointeger(r.GetPlayState())
  check(v and v>=0 and v&4==0,"RECORDING")
end

-- Keep the exact cursor, even inside a bar. Across a meter change, carry
-- the same fraction of the bar in musical time, not a fixed second count.
local function fromCursor(proj,bars)
  local a=number(r.GetCursorPositionEx(proj))
  local q=number(r.TimeMap2_timeToQN(proj,a))
  -- GetMeasureInfo needs the zero-based index, not the displayed measure
  -- number returned by QNToMeasures. The beat within the bar is rounded.
  local _,i=r.TimeMap2_timeToBeats(proj,a)
  i=check(math.tointeger(i),"CHECK TEMPO MAP")
  local start,left,right=r.TimeMap_GetMeasureInfo(proj,i)
  local eps=1e-9
  -- At a bar line the two conversions can land on opposite sides of it.
  -- Snap only the musical fraction; the native selection still starts at a.
  if math.abs(q-number(right))<=eps then
    i=i+1
    start,left,right=r.TimeMap_GetMeasureInfo(proj,i)
  end
  if math.abs(q-number(left))<=eps then q=left end
  check(number(start)<=a+eps and left<=q and q<number(right),"CHECK TEMPO MAP")
  local time,first,last=r.TimeMap_GetMeasureInfo(proj,i+bars)
  check(number(last)>number(first) and first>=right-eps and number(time)>a,"CHECK TEMPO MAP")
  local finish=first+(q-left)/(right-left)*(last-first)
  local b=number(r.TimeMap2_QNToTime(proj,finish))
  check(math.abs(number(r.TimeMap2_timeToQN(proj,b))-finish)<1e-7,"CHECK TEMPO MAP")
  return span(a,b)
end
local function source(proj,mode,bars)
  local x={mode=mode,spans={},items={}}
  if not mode or mode=="TIME" then
    local a,b=r.GetSet_LoopTimeRange2(proj,false,false,0,0,false)
    check(number(a)<=number(b),"CHECK TIME SELECTION")
    if b>a then x.mode="TIME";x.spans[1]=span(a,b);return x end
    if mode then x.notice="SELECT TIME ON RULER";return x end
  end
  if not mode or mode=="ITEMS" then
    local n=math.tointeger(r.CountSelectedMediaItems(proj))
    check(n and n>=0 and n<=128,"ITEM LIMIT / 128")
    if n>0 then
      x.mode="ITEMS"
      local all={}
      for i=0,n-1 do
        local it=r.GetSelectedMediaItem(proj,i)
        check(it and r.ValidatePtr2(proj,it,"MediaItem*") and r.IsMediaItemSelected(it),"ITEM CHANGED")
        local ok,id=r.GetSetMediaItemInfo_String(it,"GUID","",false)
        check(ok and type(id)=="string" and id~="","CHECK ITEMS")
        local a=number(r.GetMediaItemInfo_Value(it,"D_POSITION"))
        local b=a+number(r.GetMediaItemInfo_Value(it,"D_LENGTH"))
        local tr=r.GetMediaItemTrack(it)
        check(tr and r.ValidatePtr2(proj,tr,"MediaTrack*"),"ITEM CHANGED")
        x.items[i+1]={it=it,id=id,tr=tr,a=a,b=b}
        all[i+1]=span(a,b)
      end
      -- Union only actual coverage. Never bridge a rest between items.
      table.sort(all,earlier)
      for _,v in ipairs(all) do
        local prev=x.spans[#x.spans]
        if prev and v.a<=prev.b then prev.b=max(prev.b,v.b)
        else x.spans[#x.spans+1]=v end
      end
      return x
    end
    if mode then x.notice="SELECT MEDIA ITEMS";return x end
  end
  check(not mode or mode=="CURSOR")
  check(math.tointeger(bars) and bars>=1 and bars<=128,"CHECK BAR COUNT")
  x.mode,x.bars="CURSOR",bars
  x.spans[1]=fromCursor(proj,bars)
  return x
end
local function sameSource(x,y)
  if x.mode~=y.mode or x.bars~=y.bars or #x.spans~=#y.spans or #x.items~=#y.items then return false end
  for i,u in ipairs(x.spans) do
    local v=y.spans[i]
    if u.a~=v.a or u.b~=v.b then return false end
  end
  for i,u in ipairs(x.items) do
    local v=y.items[i]
    if u.it~=v.it or u.id~=v.id or u.tr~=v.tr or u.a~=v.a or u.b~=v.b then return false end
  end
  return true
end

local function scan(proj,mode,bars)
  project(proj)
  local version=r.GetProjectStateChangeCount(proj)
  local areas=current(reader.readAreas(proj,"r"))
  local master=r.GetMasterTrack(proj)
  check(master and r.ValidatePtr2(proj,master,"MediaTrack*"))
  local s={proj=proj,master=master,masterId=r.GetTrackGUID(master),areas=areas.rows,
    stamp=areas.rows[1] and areas.rows[1].stamp or "",byTrack={},tracks={},selected={}}
  for _,v in ipairs(s.areas) do
    local rows=s.byTrack[v.track] or {}
    rows[#rows+1]=v
    s.byTrack[v.track]=rows
  end
  local n=math.tointeger(r.CountTracks(proj))
  check(n and n>=0 and n<=4096)
  for i=0,n do
    local tr=i==0 and master or r.GetTrack(proj,i-1)
    check(tr and r.ValidatePtr2(proj,tr,"MediaTrack*"))
    local chosen=r.IsTrackSelected(tr)
    check(type(chosen)=="boolean","CHECK SELECTION")
    if i==0 then s.masterSelected=chosen
    else
      local t={tr=tr,id=r.GetTrackGUID(tr),number=i,selected=chosen}
      s.tracks[i]=t
      if chosen then s.selected[#s.selected+1]=t end
    end
  end
  check(#s.selected+(s.masterSelected and 1 or 0)==r.CountSelectedTracks2(proj,true),"CHECK SELECTION")
  s.source,s.notice=attempt(source,proj,mode,bars)
  s.mode,s.bars=s.source and s.source.mode or mode or "TIME",bars
  s.notice=s.notice or s.source.notice
  project(proj)
  check(version==r.GetProjectStateChangeCount(proj) and n==r.CountTracks(proj))
  return s
end
function edit.inspect(...) return attempt(scan,...) end
local function matches(a,b)
  return a and b and a.tr==b.tr and a.id==b.id and a.number==b.number
end
local function sameInput(a,b,target)
  check(a.proj==b.proj and a.master==b.master and a.masterId==b.masterId,"PROJECT CHANGED")
  if target=="undo" then return end
  check(not a.notice and not b.notice and sameSource(a.source,b.source),"RANGE CHANGED / RETRY")
  if target=="selected" then
    check(not a.masterSelected and not b.masterSelected,"DESELECT MASTER")
    check(#a.selected>0 and #a.selected==#b.selected,"SELECTION CHANGED")
    for i,t in ipairs(a.selected) do check(matches(t,b.selected[i]),"SELECTION CHANGED") end
  else check(matches(a.tracks[target],b.tracks[target]),"TRACK CHANGED") end
end

local reasons={folder="FOLDER",master="MASTER",fixed="LANES",free="FREE",vertical="LAYER",
  media_group="GROUP",group_unknown="GROUP?",envelope="ENV"}
function edit.reason(row) return reasons[row.reason] or "READ ONLY" end
local function read(proj,t)
  project(proj)
  check(r.GetTrack(proj,t.number-1)==t.tr and r.ValidatePtr2(proj,t.tr,"MediaTrack*")
    and r.GetTrackGUID(t.tr)==t.id,"TRACK CHANGED")
  local v=current(reader.readAreaTrack(proj,t.tr))
  local function allow(row)
    check(row.editable and row.track_mode=="normal","TR "..t.number.." / "..edit.reason(row))
  end
  allow(v)
  for _,row in ipairs(v.rows) do allow(row) end
  return v
end
local function sameRaw(x,y) return x.raw==y.raw and x.ext==y.ext end
local function bounds(rows)
  local list={}
  for i,v in ipairs(rows or {}) do list[i]=span(v.start_seconds,v.end_seconds) end
  table.sort(list,earlier)
  return list
end
local function sameBounds(x,y)
  if #x~=#y then return false end
  for i,a in ipairs(x) do if a.a~=y[i].a or a.b~=y[i].b then return false end end
  return true
end
local function add(s,t,before)
  before=before or read(s.proj,t)
  local old=bounds(before.rows)
  for _,v in ipairs(s.byTrack[t.tr] or {}) do check(v.editable and v.guid==before.guid) end
  check(sameBounds(old,bounds(s.byTrack[t.tr])))
  local expected,parts={},{}
  if before.raw~="" then parts[1]=before.raw end
  for i,v in ipairs(old) do
    -- Reject an old view the host would merge or round on re-entry.
    check((i==1 or old[i-1].b<v.a) and tonumber(string.format("%.14f",v.a))==v.a
      and tonumber(string.format("%.14f",v.b))==v.b,"CHECK ORIGINAL AREAS")
    expected[i]=v
  end
  local added=0
  for _,v in ipairs(s.source.spans) do
    -- REAPER exposes ordinary boundaries at fourteen decimal places.
    local a,b=string.format("%.14f",v.a),string.format("%.14f",v.b)
    check(#a<=40 and #b<=40,"INVALID TIME")
    local p=span(tonumber(a),tonumber(b))
    local exists=false
    for _,u in ipairs(expected) do
      if p.a==u.a and p.b==u.b then exists=true
      else
        -- REAPER coalesces touching edges too. Keep every existing edge.
        check(p.a>u.b or p.b<u.a,"TR "..t.number.." / OVERLAP OR TOUCH")
      end
    end
    if not exists then
      parts[#parts+1]=a.." "..b..' ""'
      expected[#expected+1]=p
      added=added+1
    end
  end
  table.sort(expected,earlier)
  return {t=t,before=before,value=table.concat(parts," "),expected=expected,count=added}
end

-- Reuse the write planner to paint hints once per visible snapshot.
-- Never use this cached result to authorize a write.
function edit.preview(s,t)
  if t.meta then return t.blocked end
  local v=reader.readAreaTrack(s.proj,t.tr)
  t.meta=v
  if not v.editable then t.blocked=edit.reason(v)
  else
    for _,row in ipairs(v.rows) do
      if not row.editable then t.blocked=edit.reason(row);break end
    end
  end
  if not t.blocked and not s.notice then
    local step,why=attempt(add,s,t,v)
    if not step then t.blocked=why:find("OVERLAP",1,true) and "CLASH" or "CHECK"
    elseif step.count==0 then t.blocked="EXISTS"
    elseif #s.areas+step.count>128 then t.blocked="LIMIT"
    else t.count=step.count end
  end
  return t.blocked
end
function edit.selected(s)
  if #s.selected>128 then return "LIMIT" end
  local count=0
  for _,t in ipairs(s.selected) do
    local reason=edit.preview(s,t)
    if reason and reason~="EXISTS" then return reason,t.number end
    count=count+(t.count or 0)
  end
  if #s.areas+count>128 then return "LIMIT" end
  if #s.selected>0 and count==0 then return "EXISTS" end
end
local function plan(s,target,last)
  local steps,n={},0
  if target=="undo" then
    check(last and last.proj==s.proj and last.master==s.master and last.stamp==s.stamp,"UNDO EXPIRED")
    for _,item in ipairs(last.steps) do
      check(sameRaw(read(s.proj,item.t),item.after),"UNDO EXPIRED")
      steps[#steps+1]={t=item.t,before=item.after,value=item.before.raw,expected=bounds(item.before.rows),
        exact=item.before,count=item.count}
      n=n+item.count
    end
  else
    for _,t in ipairs(target=="selected" and s.selected or {s.tracks[target]}) do
      local item=add(s,t)
      if item.count>0 then
        steps[#steps+1]=item
        n=n+item.count
        check(#s.areas+n<=128,"AREA LIMIT / 128")
      end
    end
  end
  return {proj=s.proj,master=s.master,steps=steps,count=n}
end
local function expected(step,v)
  return sameBounds(bounds(v.rows),step.expected) and (not step.exact or sameRaw(step.exact,v))
end

-- Verify every part of the batch, including all untouched tracks. New
-- bounds on a neighbour are never ours to remove, even on API failure.
local function verify(s,batch,restore)
  local fresh=current(reader.readAreas(s.proj,"r"))
  local edited={}
  for _,step in ipairs(batch.steps) do
    local v=read(s.proj,step.t)
    check(sameRaw(v,restore and step.before or step.after))
    edited[step.t.tr]=bounds(v.rows)
  end
  local actual,untouched={},{}
  for _,v in ipairs(fresh.rows) do
    if edited[v.track] then
      local a=actual[v.track] or {}
      a[#a+1]=v
      actual[v.track]=a
    else untouched[#untouched+1]=v end
  end
  for tr,wanted in pairs(edited) do check(sameBounds(wanted,bounds(actual[tr]))) end
  local n=0
  for _,v in ipairs(s.areas) do
    if not edited[v.track] then
      n=n+1
      local w=untouched[n]
      check(w and v.track==w.track and v.guid==w.guid and v.number==w.number
        and v.start_seconds==w.start_seconds and v.end_seconds==w.end_seconds
        and v.top==w.top and v.bottom==w.bottom and v.envelope_guid==w.envelope_guid
        and v.track_mode==w.track_mode)
    end
  end
  check(n==#untouched)
  project(s.proj)
  return fresh.rows[1] and fresh.rows[1].stamp or ""
end
local function set(proj,step,raw)
  project(proj)
  -- Recording can begin during a batch. Never write again, including
  -- compensation, once the transport is no longer safe.
  transport()
  local ok=r.GetSetMediaTrackInfo_String(step.t.tr,"P_RAZOREDITS",raw,true)
  check(ok==true,"RAZOR WRITE FAILED")
end
local function refresh()
  if r.UpdateArrange then check(r.UpdateArrange()~=false,"REFRESH FAILED") end
end
local function run(s,batch,target)
  local rows=current(reader.readAreas(s.proj,"r")).rows
  check((rows[1] and rows[1].stamp or "")==s.stamp)
  for i,step in ipairs(batch.steps) do
    project(s.proj)
    transport()
    if target~="undo" then
      check(sameSource(source(s.proj,s.mode,s.bars),s.source))
      if target=="selected" then
        check(r.ValidatePtr2(s.proj,step.t.tr,"MediaTrack*") and r.IsTrackSelected(step.t.tr)
          and r.CountSelectedTracks2(s.proj,true)==#s.selected,"SELECTION CHANGED")
      end
    end
    check(sameRaw(read(s.proj,step.t),step.before))
    batch.attempted=i
    set(s.proj,step,step.value)
    step.after=read(s.proj,step.t)
    check(expected(step,step.after),"CHECK RAZOR READBACK")
  end
  refresh()
  transport()
  sameInput(s,scan(s.proj,s.mode,s.bars),target)
  batch.stamp=verify(s,batch,false)
  return batch
end
local function restore(s,step)
  local v=read(s.proj,step.t)
  if sameRaw(v,step.before) then return end
  -- Even a failed setter can have applied its value. A different value,
  -- moved track or non-ordinary layer belongs to someone else.
  check(expected(step,v) and (not step.after or sameRaw(step.after,v)))
  set(s.proj,step,step.before.raw)
end
function edit.apply(shown,target,last)
  local s,why=edit.inspect(shown.proj,shown.mode,shown.bars)
  if not s then return nil,why end
  local batch,reason=attempt(function()
    transport()
    sameInput(shown,s,target)
    check(s.stamp==shown.stamp)
    return plan(s,target,last)
  end)
  if not batch then return nil,reason end
  if batch.count==0 then return nil,"ALREADY FRAMED" end
  local done,issue=attempt(run,s,batch,target)
  if done then return done end
  if not batch.attempted then return nil,issue end
  for i=batch.attempted,1,-1 do attempt(restore,s,batch.steps[i]) end
  attempt(refresh)
  local stamp=attempt(verify,s,batch,true)
  if stamp==s.stamp then return nil,"FAILED / RESTORED" end
  return nil,"CHECK RAZOR / PARTIAL"
end
