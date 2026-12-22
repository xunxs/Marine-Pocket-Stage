-- The finder reads existing L/R meters only while the big view is visible.
-- Keep signal history separate from the visible rows: a peak may change the
-- meter under the mouse, but must never redirect a click to a different track.
local activity={}
do
local function id(t) return r.GetTrackGUID(t) end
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
  for _,e in ipairs(s.tracks) do
    sample(e,now,threshold)
    if now-e.last<=.35 then live=live+1 end
    if e.clip then clips=clips+1 end
    if not s.hold then e.match=qualifies(s,e,stars,now) end
  end
  s.live,s.clips=live,clips
  if s.hold then return end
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
  s.rows,s.reset=rows,nil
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
