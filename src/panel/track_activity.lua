-- The finder reads existing L/R meters only while the big view is visible.
-- Keep signal history separate from the visible rows: a peak may change the
-- meter under the mouse, but must never redirect a click to a different track.
local activity={}
do
local function id(t) return r.GetTrackGUID(t) end

-- Optional recent-signal history. Capture runs from the main loop, independent
-- of the finder being expanded, and stores only project identity, track GUID,
-- capture time and level. Defaults to off; the window is persisted per machine.
local ns="MarinePocketStage4"
local HIST_GAP,HIST_MAX,HIST_FLOOR=.1,48000,10^(-60/20)
local hist={window=0,loaded=false,project=nil,active=false,nextAt=0,cursor=nil,
  g={},t={},v={},first=1,last=0,list={},built=false,
  polls=0,reads=0,stored=0,dropped=0}
local function projectId()
  if not r.EnumProjects then return tostring(0) end
  local p=r.EnumProjects(-1,"")
  return tostring(p)
end
local function clearEvents()
  local g,t,v=hist.g,hist.t,hist.v
  for i=hist.first,hist.last do g[i],t[i],v[i]=nil,nil,nil end
  hist.g,hist.t,hist.v={},{},{}
  hist.first,hist.last=1,0
  hist.cursor=nil
end
local function compact()
  local h=hist
  local f,l=h.first,h.last
  if f>l then
    h.g,h.t,h.v={},{},{}
    h.first,h.last=1,0
    return
  end
  local g,t,v=h.g,h.t,h.v
  local ng,nt,nv={},{},{}
  local k=0
  for i=f,l do
    k=k+1;ng[k],nt[k],nv[k]=g[i],t[i],v[i]
  end
  h.g,h.t,h.v=ng,nt,nv
  h.first,h.last=1,k
end
local function prune(cutoff)
  local h=hist
  local g,t,v=h.g,h.t,h.v
  local f,l=h.first,h.last
  while f<=l and t[f]<cutoff do g[f],t[f],v[f]=nil,nil,nil;f=f+1 end
  h.first=f
  if f>l or f>4096 then compact() end
end
local function record(guid,now,level)
  local h=hist
  if h.last-h.first+1>=HIST_MAX then
    local f=h.first
    h.g[f],h.t[f],h.v[f]=nil,nil,nil
    h.first=f+1
    h.dropped=h.dropped+1
  end
  local idx=h.last+1
  h.last=idx
  h.g[idx],h.t[idx],h.v[idx]=guid,now,level
  h.stored=h.stored+1
  if h.first>4096 then compact() end
end
local function load()
  if hist.loaded then return end
  hist.loaded=true
  local raw=r.GetExtState and r.GetExtState(ns,"trackHistory") or ""
  local v=tonumber(raw)
  if v==5 or v==15 or v==30 then hist.window=v end
end
function activity.window() load();return hist.window end
function activity.cursor() return hist.cursor end
function activity.count() return hist.last-hist.first+1 end
function activity.clear()
  if hist.window<=0 then clearEvents();return end
  clearEvents()
  hist.active=false
  hist.nextAt=0
end
function activity.cycleWindow()
  load()
  local h=hist
  local w=h.window
  w=w==0 and 5 or w==5 and 15 or w==15 and 30 or 0
  h.window=w
  if r.SetExtState then r.SetExtState(ns,"trackHistory",tostring(w),true) end
  if w==0 then
    clearEvents()
    h.list,h.built,h.project=nil,false,nil
    h.active=false
  else
    h.nextAt=0
    if h.cursor then prune(h.cursor-w) else clearEvents() end
  end
  return w
end
function activity.stats()
  local h=hist
  return {enabled=h.window>0,window=h.window,active=h.active,project=h.project,cursor=h.cursor,
    count=h.last-h.first+1,cap=HIST_MAX,interval=HIST_GAP,polls=h.polls,reads=h.reads,
    stored=h.stored,dropped=h.dropped}
end
-- Called every main-loop iteration. Returns immediately while disabled. While
-- playing it polls at most ten times per second; when stopped the cursor and
-- stored events freeze in place until playback resumes or history is cleared.
function activity.tick(self,now)
  load()
  local h=hist
  if h.window<=0 then return end
  local proj=projectId()
  if proj~=h.project then
    clearEvents()
    h.project,h.list,h.built,h.version=proj,{},false,nil
    h.active,h.nextAt,h.dropped=false,0,0
  end
  local ps=r.GetPlayState and r.GetPlayState() or 0
  if (ps&5)==0 then h.active=false;return end
  if now<h.nextAt then return end
  h.nextAt=now+HIST_GAP
  h.active=true
  h.cursor=now
  h.polls=h.polls+1
  prune(now-h.window)
  local version=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0) or nil
  if not h.built or version~=h.version then
    h.built,h.version=true,version
    local list={}
    for i=0,r.CountTracks(0)-1 do
      local t=r.GetTrack(0,i)
      if t then list[#list+1]={t=t,id=id(t)} end
    end
    h.list=list
  end
  local list,floor=h.list,HIST_FLOOR
  for i=1,#list do
    local e=list[i]
    local l=r.Track_GetPeakInfo(e.t,0) or 0
    local rr=r.Track_GetPeakInfo(e.t,1) or 0
    h.reads=h.reads+2
    if l<0 then l=0 end
    if rr<0 then rr=0 end
    local v=l>rr and l or rr
    if v>=floor then record(e.id,now,v) end
  end
end
function work:trackHistoryTick(now) activity.tick(self,now) end
function work:trackHistoryStats() return activity.stats() end

local function rebuild(self,s,n,version)
  local tracks,lookup={},{}
  for _,e in ipairs(s.tracks or {}) do e.missing=true end
  local root,depth=nil,0
  for i=0,n-1 do
    local t=r.GetTrack(0,i)
    if t then
      local guid=id(t)
      local e=s.lookup and s.lookup[guid] or {id=guid,l=0,r=0,last=-math.huge,window={}}
      local delta=get_tr_num(t,"I_FOLDERDEPTH",0)
      if guid==s.folder then root=depth end
      e.missing,e.tr,e.index,e.depth=false,t,i,depth
      e.name=self:trackLabel(t)
      e.folder,e.inside=delta>0,not s.folder or root~=nil
      e.receives=r.GetTrackNumSends and r.GetTrackNumSends(t,-1) or 0
      e.bus=e.folder or e.receives>0
      e.fx=r.TrackFX_GetCount(t)
      e.armed=get_tr_num(t,"I_RECARM",0)>0
      e.mute=get_tr_num(t,"B_MUTE",0)>0
      e.color=get_track_color_rgb(t)
      tracks[#tracks+1],lookup[guid]=e,e
      depth=depth+delta
      if root and depth<=root then root=nil end
    end
  end
  s.tracks,s.lookup,s.count,s.version=tracks,lookup,n,version
end

-- A short rolling maximum for explicit HOT snapshots. Remove smaller peaks
-- superseded by a later one so a long steady signal costs just one entry.
local function sample(e,now,threshold)
  local t=e.tr
  e.l,e.r=max(0,r.Track_GetPeakInfo(t,0) or 0),max(0,r.Track_GetPeakInfo(t,1) or 0)
  local v=max(e.l,e.r)
  local q=e.window
  while q[1] and now-q[1].time>3 do table.remove(q,1) end
  if v>=threshold then
    e.last=now
    while q[1] and q[#q].value<v do q[#q]=nil end
    if q[1] and q[#q].value==v then q[#q].time=now
    else q[#q+1]={time=now,value=v} end
  end
  if v>=1 then
    e.clip=max(e.clip or 0,v)
    e.clipL,e.clipR=e.clipL or e.l>=1,e.clipR or e.r>=1
  end
  e.max3=q[1] and q[1].value or 0
  -- The bars react on every poll. Avoid a flickering numeric readout.
  e.pending=max(e.pending or 0,v)
  if not e.readAt or now>=e.readAt then
    e.peak,e.pending,e.readAt=e.pending,0,now+.25
  end
end

function activity.exists(self,e)
  return e and not e.missing and self:same() and self:validTrack(e.tr)
    and r.GetTrack(0,e.index)==e.tr and id(e.tr)==e.id
end

function activity.reset(s)
  s.hold,s.capture,s.offsets[1],s.reset,s.nextSample=false,nil,0,true,nil
  s.rowsMode=nil
  if s.mode=="HOT" or s.mode=="RECENT" then s.capture=true end
end

local function qualifies(s,e,stars,now)
  local mode,filter=s.mode,s.trackMode
  if not e.inside or (s.role=="BUS" and not e.bus) or (s.role=="SOURCE" and e.bus) then return false end
  if mode=="CLIP" and not e.clip or mode~="ALL" and mode~="CLIP" and now-e.last>3 then return false end
  if filter and not (filter=="FOLDERS" and e.folder or filter=="WITH FX" and e.fx>0 or
      filter=="ARMED" and e.armed or filter=="MUTED" and e.mute or
      filter=="SELECTED" and r.IsTrackSelected(e.tr) or filter=="FAV" and stars[e.id]) then return false end
  return s.query=="" or e.name:lower():find(s.needle,1,true)
end

local function histQualifies(s,e,stars)
  if not e.inside or (s.role=="BUS" and not e.bus) or (s.role=="SOURCE" and e.bus) then return false end
  local filter=s.trackMode
  if filter and not (filter=="FOLDERS" and e.folder or filter=="WITH FX" and e.fx>0 or
      filter=="ARMED" and e.armed or filter=="MUTED" and e.mute or
      filter=="SELECTED" and r.IsTrackSelected(e.tr) or filter=="FAV" and stars[e.id]) then return false end
  return s.query=="" or e.name:lower():find(s.needle,1,true)
end

-- Aggregate stored events for the selected window. The newest level per GUID
-- and the highest level in the window are enough for the list; no signals are
-- kept as audio or arrays. Order is newest first with the track index as a
-- stable tie breaker. While the pointer or scrollbar owns the list, existing
-- rows keep their slots and new rows append at the end.
local function historyRows(s,stars,now)
  local h=hist
  local endT=h.cursor or now
  local startT=endT-h.window
  local agg={}
  for i=h.first,h.last do
    local t=h.t[i]
    if t>=startT then
      local guid=h.g[i]
      local a=agg[guid]
      local level=h.v[i]
      if not a then
        agg[guid]={t=t,v=level,peak=level,count=1}
      else
        if t>=a.t then a.t,a.v=t,level end
        if level>a.peak then a.peak=level end
        a.count=a.count+1
      end
    end
  end
  local list,missing={},{}
  for _,e in ipairs(s.tracks) do
    local a=agg[e.id]
    if a then
      e.hTime,e.hLevel,e.hPeak,e.hCount,e.hAge=a.t,a.v,a.peak,a.count,endT-a.t
      agg[e.id]=nil
      if histQualifies(s,e,stars) then list[#list+1]=e end
    elseif e.hTime then
      e.hTime,e.hLevel,e.hPeak,e.hCount,e.hAge=nil,nil,nil,nil,nil
    end
  end
  local unfiltered=s.query=="" and not s.role and not s.trackMode and not s.folder
  if unfiltered then
    for guid,a in pairs(agg) do
      local m={id=guid,missing=true,name="Track removed",l=0,r=0,last=-math.huge,index=1e9,
        inside=true,hTime=a.t,hLevel=a.v,hPeak=a.peak,hCount=a.count,hAge=endT-a.t}
      missing[#missing+1]=m
    end
  end
  for _,m in ipairs(missing) do list[#list+1]=m end
  table.sort(list,function(a,b)
    if a.hTime==b.hTime then
      if a.index==b.index then return tostring(a.id)<tostring(b.id) end
      return a.index<b.index
    end
    return a.hTime>b.hTime
  end)
  if s.protect and not s.reset and s.rowsMode=="HIST" and #s.rows>0 then
    local current,rows,seen={},{},{}
    for _,e in ipairs(list) do current[e.id]=e end
    for _,old in ipairs(s.rows) do
      if not seen[old.id] then
        local e=current[old.id] or old
        rows[#rows+1],seen[e.id]=e,true
      end
    end
    for _,e in ipairs(list) do
      if not seen[e.id] then rows[#rows+1],seen[e.id]=e,true end
    end
    return rows
  end
  return list
end

function activity.update(self,s,c)
  local now=c.now
  local hover=self:hit(c.x-24,297,c.w+34,c.height-37)
  if hover or self.scrollGrab or self.audition then s.lockUntil=now+.85 end
  s.protect=(s.lockUntil or 0)>now
  local n=r.CountTracks(0)
  local version=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0) or self.index
  local fresh=s.count~=n or s.version~=version or s.reset
  if not fresh and s.nextSample and now<s.nextSample then return end
  s.nextSample=now+.045
  if fresh then rebuild(self,s,n,version) end
  local threshold=10^(s.gate/20)
  local stars={}
  if s.trackMode=="FAV" then for _,guid in pairs(self.pins) do stars[guid]=true end end
  s.needle=s.query:lower()
  local live,clips=0,0
  local history=s.mode=="HIST"
  for _,e in ipairs(s.tracks) do
    sample(e,now,threshold)
    if now-e.last<=.35 then live=live+1 end
    if e.clip then clips=clips+1 end
    if not s.hold and not history then e.match=qualifies(s,e,stars,now) end
  end
  s.live,s.clips=live,clips
  if s.hold then return end
  if history then
    s.rows,s.reset,s.rowsMode=historyRows(s,stars,now),nil,"HIST"
    return
  end
  -- Do not shift existing rows down when an earlier track starts sounding
  -- while the user is still aiming at the list. Prune expired rows in batches
  -- only when the pointer is clear, including a grace period after it leaves.
  local rows,seen={},{}
  if not s.reset and (s.protect or s.mode=="LIVE" or s.mode=="CLIP") then
    local prune=not s.protect and now>=(s.pruneAt or 0)
    if prune then s.pruneAt=now+.65 end
    for _,e in ipairs(s.rows) do
      if not prune or (not e.missing and e.match) then
        rows[#rows+1],seen[e.id]=e,true
      end
    end
  end
  for _,e in ipairs(s.tracks) do
    if e.match and not seen[e.id] then rows[#rows+1]=e end
  end
  if s.capture then
    local key=s.mode=="HOT" and "max3" or "last"
    for _,e in ipairs(rows) do e.snap=e.max3 end
    table.sort(rows,function(a,b)
      if a[key]==b[key] then return a.index<b.index end
      return a[key]>b[key]
    end)
    s.capture,s.hold=nil,true
  end
  s.rows,s.reset,s.rowsMode=rows,nil,s.hold and "HOLD" or s.mode
end

-- Touch only the ordinary solo switches needed for the momentary audition.
-- Leave solo-safe tracks and changes made by another controller alone.
function work:endTrackListen()
  local a=self.audition
  if not a then return end
  self.audition=nil
  self.rackNext=nil
  if r.ValidatePtr and not r.ValidatePtr(a.proj,"ReaProject*") then return end
  for i=#a.changes,1,-1 do
    local d=a.changes[i]
    if (not r.ValidatePtr2 or r.ValidatePtr2(a.proj,d.tr,"MediaTrack*"))
      and id(d.tr)==d.id and get_tr_num(d.tr,"I_SOLO",0)==d.applied then
      set_tr_num(d.tr,"I_SOLO",d.old)
    end
  end
end
function activity.listen(self,s,e)
  if self.audition or not activity.exists(self,e) or (r.GetPlayState()&4)~=0 then return end
  if get_tr_num(e.tr,"B_MUTE",0)>0 then return self:notice("TRACK MUTED") end
  local a={proj=self.proj,track=e,start=r.time_precise(),changes={},focus=GFX.getchar(65537)&6}
  self.audition=a
  local function change(t,old,v)
    a.changes[#a.changes+1]={tr=t,id=id(t),old=old,applied=v}
    set_tr_num(t,"I_SOLO",v)
    return get_tr_num(t,"I_SOLO",0)==v
  end
  -- Solo the destination first. Restore it last so the full mix never leaks
  -- through between two exclusive solo configurations.
  if get_tr_num(e.tr,"I_SOLO",0)==0 and not change(e.tr,0,2) then
    self:endTrackListen();return self:notice("SOLO UNAVAILABLE")
  end
  for _,v in ipairs(s.tracks) do
    if v~=e and self:validTrack(v.tr) then
      local old=get_tr_num(v.tr,"I_SOLO",0)
      if (old==1 or old==2) and not change(v.tr,old,0) then
        self:endTrackListen();return self:notice("SOLO UNAVAILABLE")
      end
    end
  end
end

-- Show both explicit sends and the implicit parent/child paths of a folder.
function activity.routes(self,s,e)
  local tracks,names={},{}
  local function add(t,kind)
    if self:validTrack(t) then
      tracks[#tracks+1]=t
      names[#names+1]=string.format("%s   %02d   %s",kind,get_tr_num(t,"IP_TRACKNUMBER",0),self:trackLabel(t))
    end
  end
  for _,k in ipairs({-1,0}) do
    for i=0,r.GetTrackNumSends(e.tr,k)-1 do
      local muted=r.GetTrackSendInfo_Value(e.tr,k,i,"B_MUTE")==1
      add(r.GetTrackSendInfo_Value(e.tr,k,i,k==0 and "P_DESTTRACK" or "P_SRCTRACK"),
          (k==0 and "TO" or "IN")..(muted and " (MUTE)" or ""))
    end
  end
  if r.GetParentTrack then
    if get_tr_num(e.tr,"B_MAINSEND",0)>0 then add(r.GetParentTrack(e.tr),"TO FOLDER") end
    if e.folder then
      for _,v in ipairs(s.tracks) do
        if r.GetParentTrack(v.tr)==e.tr and get_tr_num(v.tr,"B_MAINSEND",0)>0 then add(v.tr,"CHILD") end
      end
    end
  end
  if #tracks==0 then return self:notice("NO TRACK ROUTES") end
  local ok,t=self:pick("保持当前位置 / Stay here",tracks,nil,nil,names)
  if ok and self:validTrack(t) then return t end
end
end
