-- The finder reads existing L/R meters only while the big view is visible.
-- Keep signal history separate from the visible rows: a peak may change the
-- meter under the mouse, but must never redirect a click to a different track.
local activity={}
do
local function id(t) return r.GetTrackGUID(t) end

-- Optional recent-signal history. Capture runs from the main loop, independent
-- of the finder being expanded, and stores only project identity, track GUID,
-- capture time (monotonic), project position, observed L/R peaks and track
-- role. Peaks are what Track_GetPeakInfo reports at each 0.1 s poll, not a
-- per-sample true peak. Observed overload (either channel >= 0 dBFS) is merged
-- into one segment until a poll drops below overload, the playhead jumps
-- (loop wrap or drag), playback stops or the track disappears. Defaults to off;
-- the window is persisted per machine.
local ns="MarinePocketStage4"
local HIST_GAP,HIST_MAX,HIST_FLOOR=.1,48000,10^(-60/20)
local OVL_MAX,OVL_PROJECTS,OVERLOAD=256,8,1
local ROLE_SOURCE,ROLE_BUS,ROLE_RETURN="SOURCE","BUS","RETURN"
local hist={window=0,loaded=false,project=nil,active=false,nextAt=0,cursor=nil,
  g={},t={},p={},l={},r={},v={},k={},first=1,last=0,list={},built=false,
  polls=0,reads=0,stored=0,dropped=0,breaks=0,lastPos=nil,lastAt=nil,
  ovl={},ovlProjects={},ovlOrder={},openSeg={},token=0}
local function projectId()
  if not r.EnumProjects then return tostring(0) end
  local p=r.EnumProjects(-1,"")
  return tostring(p)
end
local function closeOpen() hist.openSeg={} end
local function clearEvents()
  local g,t,p,l,rr,v,k=hist.g,hist.t,hist.p,hist.l,hist.r,hist.v,hist.k
  for i=hist.first,hist.last do
    g[i],t[i],p[i],l[i],rr[i],v[i],k[i]=nil,nil,nil,nil,nil,nil,nil
  end
  hist.g,hist.t,hist.p,hist.l,hist.r,hist.v,hist.k={},{},{},{},{},{},{}
  hist.first,hist.last=1,0
  hist.cursor=nil
end
local function compact()
  local h=hist
  local f,l=h.first,h.last
  local g,t,p,lv,rv,v,k=h.g,h.t,h.p,h.l,h.r,h.v,h.k
  local ng,nt,np,nl,nr,nv,nk={},{},{},{},{},{},{}
  local n=0
  for i=f,l do
    n=n+1
    ng[n],nt[n],np[n],nl[n],nr[n],nv[n],nk[n]=g[i],t[i],p[i],lv[i],rv[i],v[i],k[i]
  end
  h.g,h.t,h.p,h.l,h.r,h.v,h.k=ng,nt,np,nl,nr,nv,nk
  h.first,h.last=1,n
end
local function prune(cutoff)
  local h=hist
  local g,t,p,lv,rv,v,k=h.g,h.t,h.p,h.l,h.r,h.v,h.k
  local f,l=h.first,h.last
  while f<=l and t[f]<cutoff do
    g[f],t[f],p[f],lv[f],rv[f],v[f],k[f]=nil,nil,nil,nil,nil,nil,nil
    f=f+1
  end
  h.first=f
  if f>l or f>4096 then compact() end
end
local function record(guid,now,pos,lv,rv,role)
  local h=hist
  if h.last-h.first+1>=HIST_MAX then
    local f=h.first
    h.g[f],h.t[f],h.p[f],h.l[f],h.r[f],h.v[f],h.k[f]=nil,nil,nil,nil,nil,nil,nil
    h.first=f+1
    h.dropped=h.dropped+1
  end
  local idx=h.last+1
  local v=lv>rv and lv or rv
  h.last=idx
  h.g[idx],h.t[idx],h.p[idx],h.l[idx],h.r[idx],h.v[idx],h.k[idx]=guid,now,pos,lv,rv,v,role
  h.stored=h.stored+1
  if h.first>4096 then compact() end
end
local function orderDrop(p)
  local o=hist.ovlOrder
  for i=1,#o do if o[i]==p then table.remove(o,i);break end end
end
local function orderTouch(p)
  orderDrop(p)
  local o=hist.ovlOrder
  o[#o+1]=p
end
local function trimSegments(list)
  while #list>OVL_MAX do
    local old=table.remove(list,1)
    if old and hist.openSeg[old.guid]==old then hist.openSeg[old.guid]=nil end
  end
end
local function archiveCurrent()
  local h=hist
  closeOpen()
  local p=h.project
  if p and #h.ovl>0 then
    trimSegments(h.ovl)
    h.ovlProjects[p]=h.ovl
    orderTouch(p)
  elseif p then
    h.ovlProjects[p]=nil
    orderDrop(p)
  end
  h.ovl={}
end
local function evictProjects()
  local h=hist
  local o=h.ovlOrder
  while #o>OVL_PROJECTS do
    local idx
    for i=1,#o do if o[i]~=h.project then idx=i;break end end
    if not idx then break end
    local p=table.remove(o,idx)
    h.ovlProjects[p]=nil
  end
end
local function switchProject(proj)
  local h=hist
  archiveCurrent()
  local incoming=h.ovlProjects[proj]
  h.ovlProjects[proj]=nil
  h.ovl=incoming or {}
  h.project=proj
  orderTouch(proj)
  evictProjects()
  clearEvents()
  h.list,h.built,h.version=nil,false,nil
  h.active,h.nextAt,h.dropped=false,0,0
  h.lastPos,h.lastAt=nil,nil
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
function activity.projectId() return projectId() end
local function clearOverloads()
  local h=hist
  closeOpen()
  h.ovl={}
  if h.project then
    h.ovlProjects[h.project]=nil
    orderDrop(h.project)
  end
end
function activity.clear()
  clearEvents()
  clearOverloads()
  hist.active=false
  hist.nextAt=0
end
-- Clear only this project's overload log and merged segments. Other open
-- projects keep their own overload records. Signal window events stay.
function activity.clearClips()
  clearOverloads()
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
    closeOpen()
    h.ovl,h.ovlProjects,h.ovlOrder={},{},{}
    h.list,h.built,h.project=nil,false,nil
    h.active=false
    h.lastPos,h.lastAt=nil,nil
  else
    h.nextAt=0
    if h.cursor then prune(h.cursor-w) else clearEvents() end
  end
  return w
end
function activity.stats()
  local h=hist
  local ovlTotal=#h.ovl
  for _,list in pairs(h.ovlProjects) do ovlTotal=ovlTotal+#list end
  return {enabled=h.window>0,window=h.window,active=h.active,project=h.project,cursor=h.cursor,
    count=h.last-h.first+1,cap=HIST_MAX,interval=HIST_GAP,polls=h.polls,reads=h.reads,
    stored=h.stored,dropped=h.dropped,
    precision="observed",pollHz=1/HIST_GAP,peakSource="Track_GetPeakInfo at poll",
    precisionNote="observed peak per 0.1 s poll, not per-sample true peak",
    overloads=#h.ovl,overloadCap=OVL_MAX,overloadProjects=OVL_PROJECTS,overloadTotal=ovlTotal,
    overloadThreshold=OVERLOAD,breaks=h.breaks}
end
function activity.events(proj)
  local h=hist
  if h.window<=0 or (proj~=nil and proj~=h.project) then return {} end
  local out={}
  for i=h.first,h.last do
    out[#out+1]={guid=h.g[i],time=h.t[i],pos=h.p[i],l=h.l[i],r=h.r[i],v=h.v[i],
      role=h.k[i],project=h.project}
  end
  return out
end
function activity.overloads(proj)
  local h=hist
  if proj==nil or proj==h.project then return h.ovl end
  return h.ovlProjects[proj] or {}
end
-- A send to destination channels past 1/2 (for example 3/4) is a sidechain or
-- auxiliary path, never the track's stereo main path. Values come from REAPER
-- as integers; tolerate missing or non-integer mock values as ordinary 1/2.
local function channelOffset(v)
  if type(v)~="number" or v~=v or v<0 or v~=floor(v) then return 0 end
  v=v%1024
  if v>=2 then return v end
  return 0
end
local function sendSidechain(t,cat,i)
  if not r.GetTrackSendInfo_Value then return false end
  local ok1,d=pcall(r.GetTrackSendInfo_Value,t,cat,i,"I_DSTCHAN")
  local ok2,s=pcall(r.GetTrackSendInfo_Value,t,cat,i,"I_SRCCHAN")
  return (ok1 and channelOffset(d)>=2) or (ok2 and channelOffset(s)>=2)
end
local function receiveCounts(t)
  local total=r.GetTrackNumSends and r.GetTrackNumSends(t,-1) or 0
  local normal=0
  for i=0,total-1 do
    if not sendSidechain(t,-1,i) then normal=normal+1 end
  end
  return total,normal
end
local function trackRole(t,depth)
  if depth>0 then return ROLE_BUS end
  local sends=r.GetTrackNumSends and r.GetTrackNumSends(t,0) or 0
  local _,normal=receiveCounts(t)
  if normal>0 then
    -- A track whose receives are only sidechain/key paths keeps its own main
    -- signal and is still a SOURCE. Normal receives without sends are an FX
    -- return; normal receives that keep forwarding are a BUS.
    if sends>0 then return ROLE_BUS end
    return ROLE_RETURN
  end
  return ROLE_SOURCE
end
local function startSegment(e,pos,now,lv,rv)
  local h=hist
  local seg={guid=e.id,role=e.role or ROLE_SOURCE,project=h.project,
    startT=now,endT=now,startPos=pos,endPos=pos,
    peakL=lv,peakR=rv,peak=max(lv,rv),polls=1,
    clipL=lv>=OVERLOAD,clipR=rv>=OVERLOAD,mark=h.token}
  h.openSeg[e.id]=seg
  local list=h.ovl
  list[#list+1]=seg
  if #list>OVL_MAX then trimSegments(list) end
  return seg
end
local function extendSegment(seg,pos,now,lv,rv)
  seg.endT=now
  seg.endPos=pos
  seg.polls=seg.polls+1
  if lv>seg.peakL then seg.peakL=lv end
  if rv>seg.peakR then seg.peakR=rv end
  local peak=lv>rv and lv or rv
  if peak>seg.peak then seg.peak=peak end
  if lv>=OVERLOAD then seg.clipL=true end
  if rv>=OVERLOAD then seg.clipR=true end
  seg.mark=hist.token
end
-- Called every main-loop iteration. Returns immediately while disabled. While
-- playing or recording it polls at most ten times per second. Stopping or
-- pausing freezes the cursor and stored events. A playhead jump (loop wrap or
-- drag) and a stop/resume split overload segments and are counted in breaks.
function activity.tick(self,now)
  load()
  local h=hist
  if h.window<=0 then return end
  local proj=projectId()
  if proj~=h.project then switchProject(proj) end
  local ps=r.GetPlayState and r.GetPlayState() or 0
  if (ps&5)==0 then
    if h.active or h.lastPos then
      h.active=false
      h.lastPos,h.lastAt=nil,nil
      closeOpen()
    end
    return
  end
  if now<h.nextAt then return end
  h.nextAt=now+HIST_GAP
  h.active=true
  local pos=tonumber(r.GetPlayPosition and r.GetPlayPosition() or 0) or 0
  if pos<0 or pos~=pos then pos=0 end
  if h.lastPos and h.lastAt then
    local dt=now-h.lastAt
    local rate=1
    if r.Master_GetPlayRate then
      local ok,v=pcall(r.Master_GetPlayRate,0)
      if ok and type(v)=="number" and v>0 then rate=v end
    end
    local dp=pos-h.lastPos
    if dt>.45 or dp<-.04 or dp>max(.2,dt*rate*1.5+.08) then
      closeOpen()
      h.breaks=h.breaks+1
    end
  end
  h.lastPos,h.lastAt=pos,now
  h.cursor=now
  h.polls=h.polls+1
  prune(now-h.window)
  local version=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0) or nil
  if not h.built or version~=h.version then
    h.built,h.version=true,version
    local list={}
    for i=0,r.CountTracks(0)-1 do
      local t=r.GetTrack(0,i)
      if t then
        local depth=get_tr_num(t,"I_FOLDERDEPTH",0)
        list[#list+1]={t=t,id=id(t),role=trackRole(t,depth)}
      end
    end
    h.list=list
  end
  local list,floor=h.list,HIST_FLOOR
  local token=h.token+1
  h.token=token
  local hasOpen=next(h.openSeg)~=nil
  for i=1,#list do
    local e=list[i]
    local lv=r.Track_GetPeakInfo(e.t,0) or 0
    local rv=r.Track_GetPeakInfo(e.t,1) or 0
    h.reads=h.reads+2
    if lv<0 then lv=0 end
    if rv<0 then rv=0 end
    if (lv>rv and lv or rv)>=floor then record(e.id,now,pos,lv,rv,e.role) end
    if lv>=OVERLOAD or rv>=OVERLOAD then
      local seg=h.openSeg[e.id]
      if seg then extendSegment(seg,pos,now,lv,rv)
      else seg=startSegment(e,pos,now,lv,rv) end
      seg.mark=token
      hasOpen=true
    end
  end
  if hasOpen then
    for guid,seg in pairs(h.openSeg) do
      if seg.mark~=token then h.openSeg[guid]=nil end
    end
  end
end
function work:trackHistoryTick(now) activity.tick(self,now) end
function work:trackHistoryStats() return activity.stats() end
function work:trackHistoryEvents(proj) return activity.events(proj) end
function work:trackHistoryOverloads(proj) return activity.overloads(proj) end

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
      -- Keep three explicit kinds. Folder parents and receive+send sub-mixes
      -- are BUS; a track that only receives sends (and feeds main/parent or
      -- hardware outputs) is RETURN. Hardware output sends do not promote an
      -- otherwise plain track. Everything else is SOURCE.
      e.role=trackRole(t,delta)
      e.bus=e.role~=ROLE_SOURCE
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

local function rolePass(s,e)
  return not s.role or e.role==s.role
end

local function qualifies(s,e,stars,now)
  local mode,filter=s.mode,s.trackMode
  if not e.inside or not rolePass(s,e) then return false end
  if mode=="CLIP" and not e.clip or mode~="ALL" and mode~="CLIP" and now-e.last>3 then return false end
  if filter and not (filter=="FOLDERS" and e.folder or filter=="WITH FX" and e.fx>0 or
      filter=="ARMED" and e.armed or filter=="MUTED" and e.mute or
      filter=="SELECTED" and r.IsTrackSelected(e.tr) or filter=="FAV" and stars[e.id]) then return false end
  return s.query=="" or e.name:lower():find(s.needle,1,true)
end

local function histQualifies(s,e,stars)
  if not e.inside or not rolePass(s,e) then return false end
  local filter=s.trackMode
  if filter and not (filter=="FOLDERS" and e.folder or filter=="WITH FX" and e.fx>0 or
      filter=="ARMED" and e.armed or filter=="MUTED" and e.mute or
      filter=="SELECTED" and r.IsTrackSelected(e.tr) or filter=="FAV" and stars[e.id]) then return false end
  return s.query=="" or e.name:lower():find(s.needle,1,true)
end

local function clearRowHistory(e)
  e.hTime,e.hPos,e.hEndPos,e.hLevel,e.hCount,e.hAge=nil,nil,nil,nil,nil,nil
  e.hL,e.hR,e.hPeak,e.hPeakL,e.hPeakR=nil,nil,nil,nil,nil
  e.hOverload,e.hOvlStart,e.hOvlEnd,e.hOvlPeakL,e.hOvlPeakR,e.hOvlPolls=nil,nil,nil,nil,nil,nil
  e.hProject,e.hRole=nil,nil
end
-- One row may combine the newest window event and this project's merged
-- overload segments. hEndPos is the newest observed project position; hPos is
-- the seek target (the start of the newest overload segment when the latest
-- observations are overloads, otherwise the newest event position).
local function fillRowHistory(e,a,o,project,endT)
  local t,pos
  if a then
    t,pos=a.t,a.pos
    e.hL,e.hR,e.hLevel=a.l,a.r,a.v
    e.hPeakL,e.hPeakR=a.peakL,a.peakR
  end
  if o then
    e.hOverload=o.count
    e.hOvlStart=o.latest.startPos
    e.hOvlEnd=o.latest.endPos
    e.hOvlPeakL=o.peakL
    e.hOvlPeakR=o.peakR
    e.hOvlPolls=o.polls
    if not t or o.t>t then t=o.t end
    if not pos then pos=o.latest.endPos end
    if not e.hL then e.hL,e.hR=o.latest.peakL,o.latest.peakR end
    if not e.hLevel then e.hLevel=o.latest.peak end
    if not e.hPeakL or o.peakL>e.hPeakL then e.hPeakL=o.peakL end
    if not e.hPeakR or o.peakR>e.hPeakR then e.hPeakR=o.peakR end
  end
  local overloadLatest=o and (not a or o.latest.endT>=a.t-1e-9)
  e.hTime=t
  e.hEndPos=pos
  e.hPos=overloadLatest and o.latest.startPos or (a and a.pos or o.latest.startPos)
  e.hPeak=max(e.hPeakL or 0,e.hPeakR or 0)
  e.hCount=(a and a.count or 0)+(o and o.count or 0)
  e.hAge=endT-(t or endT)
  e.hProject=project
  e.hRole=o and o.latest.role or (a and a.role)
end
-- Aggregate stored events for the selected window plus merged overload
-- segments of this project. The newest L/R and highest peak per GUID are
-- enough for the list; no signals are kept as audio. Order is newest capture
-- time first (project position may jump at a loop wrap), with track index as
-- a stable tie breaker. While the pointer or scrollbar owns the list, rows
-- keep their slots and new rows append at the end.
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
      local lv,rv,pos,role=h.l[i],h.r[i],h.p[i],h.k[i]
      local level=h.v[i]
      if not a then
        agg[guid]={t=t,v=level,peak=level,count=1,pos=pos,l=lv,r=rv,role=role,peakL=lv,peakR=rv}
      else
        if t>=a.t then a.t,a.v,a.pos,a.l,a.r,a.role=t,level,pos,lv,rv,role end
        if level>a.peak then a.peak=level end
        if lv>a.peakL then a.peakL=lv end
        if rv>a.peakR then a.peakR=rv end
        a.count=a.count+1
      end
    end
  end
  local ov={}
  for _,seg in ipairs(h.ovl) do
    local guid=seg.guid
    local a=ov[guid]
    if not a then
      ov[guid]={count=1,latest=seg,peakL=seg.peakL,peakR=seg.peakR,polls=seg.polls,t=seg.endT,role=seg.role}
    else
      a.count=a.count+1
      if seg.endT>=a.latest.endT then a.latest=seg end
      if seg.peakL>a.peakL then a.peakL=seg.peakL end
      if seg.peakR>a.peakR then a.peakR=seg.peakR end
      a.polls=a.polls+seg.polls
      if seg.endT>a.t then a.t=seg.endT end
    end
  end
  local list,missing={},{}
  for _,e in ipairs(s.tracks) do
    local a,o=agg[e.id],ov[e.id]
    if a or o then
      fillRowHistory(e,a,o,h.project,endT)
      agg[e.id],ov[e.id]=nil,nil
      if histQualifies(s,e,stars) then list[#list+1]=e end
    elseif e.hTime or e.hOverload then
      clearRowHistory(e)
    end
  end
  local unfiltered=s.query=="" and not s.role and not s.trackMode and not s.folder
  if unfiltered then
    local function removed(guid,a,o)
      local m={id=guid,missing=true,name="Track removed",l=0,r=0,last=-math.huge,index=1e9,
        inside=true,role=(o and o.latest.role or (a and a.role))}
      fillRowHistory(m,a,o,h.project,endT)
      missing[#missing+1]=m
    end
    for guid,a in pairs(agg) do
      local o=ov[guid]
      ov[guid]=nil
      removed(guid,a,o)
    end
    for guid,o in pairs(ov) do removed(guid,nil,o) end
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
  -- Only the unfiltered ALL list is a tree. Keep monitoring every track
  -- under a folded bus, including hidden sources that clip or start playing.
  local tree=s.mode=="ALL" and not s.hold and s.query=="" and not s.role and not s.trackMode and not s.folder
  local folded
  for _,e in ipairs(s.tracks) do
    sample(e,now,threshold)
    if now-e.last<=.35 then live=live+1 end
    if e.clip then clips=clips+1 end
    if not s.hold and not history then
      if folded and e.depth<=folded then folded=nil end
      local hidden=folded~=nil
      if e.hidden~=nil and hidden~=e.hidden then s.reset,s.pick=true,nil end
      e.hidden=hidden
      e.match=not hidden and qualifies(s,e,stars,now)
      if tree and not hidden and e.folder and get_tr_num(e.tr,"I_FOLDERCOMPACT",0)==2 then folded=e.depth end
    end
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
local function soloValue(a,d)
  if r.ValidatePtr2 then
    if not r.ValidatePtr2(a.proj,d.tr,"MediaTrack*") then return false end
  elseif r.EnumProjects and r.EnumProjects(-1,"")~=a.proj then return end
  if id(d.tr)~=d.id then return false end
  return get_tr_num(d.tr,"I_SOLO")
end
local function soloGone(a)
  if r.ValidatePtr and not r.ValidatePtr(a.proj,"ReaProject*") then return true end
  for _,d in ipairs(a.changes) do
    if not d.released then
      local value=soloValue(a,d)
      if value==nil or value==d.applied then return false end
      d.released=true
    end
  end
  return true
end
function work:endTrackListen()
  local a=self.audition
  if not a then return end
  self.audition=nil
  self.rackNext=nil
  if r.ValidatePtr and not r.ValidatePtr(a.proj,"ReaProject*") then self:temporary(a);return end
  local failed=false
  for i=#a.changes,1,-1 do
    local d=a.changes[i]
    -- Release may also be our last frame. Retry one refused restore only
    -- while both the track and the value still belong to this gesture.
    for attempt=1,2 do
      local value=soloValue(a,d)
      if value~=d.applied then d.released=value~=nil;break end
      set_tr_num(d.tr,"I_SOLO",d.old)
      value=soloValue(a,d)
      if value~=d.applied then d.released=value~=nil;break end
    end
    if not d.released then failed=true end
  end
  if failed then
    self:temporary(a,"rack","check",soloGone)
    self:notice("CHECK SOLO")
  else self:temporary(a) end
end

-- Stop the hold if another controller takes over a solo or if the
-- project starts writing automation while the button is still down.
function activity.checkListen(self)
  local a=self.audition
  if not a then return end
  if not activity.exists(self,a.track) or get_tr_num(a.track.tr,"B_MUTE",0)>0 or
      get_tr_num(a.track.tr,"I_SOLO",0)~=a.solo then
    return self:endTrackListen()
  end
  local reason=self:routeWriteBlocked(a.track.tr)
  for _,d in ipairs(a.changes) do
    if not self:validTrack(d.tr) or id(d.tr)~=d.id or get_tr_num(d.tr,"I_SOLO",0)~=d.applied then
      return self:endTrackListen()
    end
    reason=reason or self:routeWriteBlocked(d.tr)
  end
  if reason then self:notice(reason);self:endTrackListen() end
end
function activity.listen(self,s,e)
  if self.audition or (GFX.mouse_cap&3)~=1 then return end
  if not activity.exists(self,e) or (r.GetPlayState()&4)~=0 then return end
  if get_tr_num(e.tr,"B_MUTE",0)>0 then return self:notice("TRACK MUTED") end
  -- Preflight every affected track before changing the sound of the mix.
  local changes={}
  local reason=self:routeWriteBlocked(e.tr)
  if reason then return self:notice(reason) end
  -- Solo the destination first. Restore it last so the full mix never leaks
  -- through between two exclusive solo configurations.
  local solo=get_tr_num(e.tr,"I_SOLO")
  if not solo then return self:notice("SOLO UNAVAILABLE") end
  if solo==0 then
    changes[1]={tr=e.tr,id=e.id,old=0,applied=2}
  end
  for _,v in ipairs(s.tracks) do
    if v~=e and self:validTrack(v.tr) then
      local old=get_tr_num(v.tr,"I_SOLO")
      if not old then return self:notice("SOLO UNAVAILABLE") end
      if old==1 or old==2 then
        if not activity.exists(self,v) then return self:notice("TRACK CHANGED") end
        reason=self:routeWriteBlocked(v.tr)
        if reason then return self:notice(reason) end
        changes[#changes+1]={tr=v.tr,id=v.id,old=old,applied=0}
      end
    end
  end
  self.audition={proj=self.proj,track=e,start=r.time_precise(),solo=solo==0 and 2 or solo,
    changes={},focus=GFX.getchar(65537)&6}
  for i,d in ipairs(changes) do
    self.audition.changes[i]=d
    set_tr_num(d.tr,"I_SOLO",d.applied)
    if get_tr_num(d.tr,"I_SOLO")~=d.applied then
      self:notice("SOLO UNAVAILABLE");return self:endTrackListen()
    end
  end
  if #changes>0 then self:temporary(self.audition,"rack","track") end
end

-- Show both explicit sends and the implicit parent/child paths of a folder.
-- Labels distinguish ordinary sends, sidechain sends/receives and sends into
-- an FX return or bus track. Ordering stays receives, sends, folder links.
local function routeEntries(self,e)
  local out={}
  local function add(t,kind)
    if self:validTrack(t) then
      out[#out+1]={track=t,kind=kind,
        label=string.format("%s   %02d   %s",kind,get_tr_num(t,"IP_TRACKNUMBER",0),self:trackLabel(t))}
    end
  end
  for _,k in ipairs({-1,0}) do
    for i=0,r.GetTrackNumSends(e.tr,k)-1 do
      local muted=r.GetTrackSendInfo_Value(e.tr,k,i,"B_MUTE")==1
      local other=r.GetTrackSendInfo_Value(e.tr,k,i,k==0 and "P_DESTTRACK" or "P_SRCTRACK")
      local tag=k==0 and "TO" or "IN"
      local side=sendSidechain(e.tr,k,i)
      if side then
        tag=tag.." SC"
      elseif k==0 and other then
        local role=trackRole(other,get_tr_num(other,"I_FOLDERDEPTH",0))
        if role==ROLE_RETURN then tag="TO RETURN"
        elseif role==ROLE_BUS then tag="TO BUS" end
      end
      add(other,tag..(muted and " (MUTE)" or ""))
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
  return out
end

function activity.routes(self,s,e)
  local entries=routeEntries(self,e)
  if #entries==0 then return self:notice("NO TRACK ROUTES") end
  local tracks,names={},{}
  for i,v in ipairs(entries) do
    tracks[i],names[i]=v.track,v.label
  end
  local ok,t=self:pick("保持当前位置 / Stay here",tracks,nil,nil,names)
  if ok and self:validTrack(t) then return t end
end
-- Read-only classification helpers for tests and callers.
function work:trackRoleOf(t)
  if not self:validTrack(t) then return nil end
  return trackRole(t,get_tr_num(t,"I_FOLDERDEPTH",0))
end
function work:trackRouteList(e)
  if not e or not e.tr or not self:validTrack(e.tr) then return {} end
  return routeEntries(self,e)
end
end
