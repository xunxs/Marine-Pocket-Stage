-- Use the parent's REAPER view state. Never rewrite folder depth, child
-- heights, track visibility, selection or routing to simulate a collapse.
function work:folderButton(t,x,cy,hot)
  local value=get_tr_num(t,"I_FOLDERCOMPACT",0)
  local over=hot and not self.cargo and self:hit(x-1,cy-8,17,17,
    value==2 and "EXPAND / RIGHT: SMALL" or value==1 and "FOLD / RIGHT: EXPAND" or "FOLD / RIGHT: SMALL")
  local ink=over and WHITE or night.on and (value==2 and PINK or MINT) or (value==2 and RASPBERRY or INDIGO_L)
  if over then rect(x,cy-7,15,15,night.on and INDIGO_L or PINK_D) end
  if value==1 then
    rect(x+3,cy-2,9,2,ink);rect(x+3,cy+2,9,2,ink)
  else
    for j=0,3 do
      for _,d in ipairs({3+j,10-j}) do
        if value==2 then rect(x+5+j,cy-7+d,2,2,ink)
        else rect(x+d,cy-2+j,2,2,ink) end
      end
    end
  end
  if not over then return false end
  if not (self.left or self.right) or not self:same() or not self:validTrack(t)
      or get_tr_num(t,"I_FOLDERDEPTH",0)<=0 then return true end
  local target=self.right and (value==1 and 0 or 1) or (value==2 and 0 or 2)
  set_tr_num(t,"I_FOLDERCOMPACT",target)
  if get_tr_num(t,"I_FOLDERCOMPACT",0)~=target then self:notice("FOLDER UNAVAILABLE");return true end
  if r.TrackList_AdjustWindows then r.TrackList_AdjustWindows(false) end
  if r.UpdateArrange then r.UpdateArrange() end
  if r.Undo_OnStateChangeEx2 then r.Undo_OnStateChangeEx2(0,"MARINE: Set folder view",1,-1) end
  local state=self:pageState("TRACKS")
  state.matches,state.pick=nil,nil
  state.narrow=nil
  self.rackNext=nil
  return true
end

function work:matchTracks(state)
  local list={}
  local needle=state.query:lower()
  local mode=state.trackMode
  local stars={}
  if mode=="FAV" then for _,id in pairs(self.pins) do stars[id]=true end end
  local depth,root,folded=0,nil,nil
  local tree=needle=="" and not mode and not state.folder
  state.parents={}
  for i=0,r.CountTracks(0)-1 do
    local t=r.GetTrack(0,i)
    if t then
      local delta=get_tr_num(t,"I_FOLDERDEPTH",0)
      if state.folder and not root and r.GetTrackGUID(t)==state.folder then root=depth end
      if not folded and (not state.folder or root) and
         (not mode or mode=="FAV" and stars[r.GetTrackGUID(t)] or
          mode=="SELECTED" and r.IsTrackSelected(t) or
          mode=="FOLDERS" and delta>0 or
          mode=="WITH FX" and r.TrackFX_GetCount(t)>0 or
          mode=="ARMED" and get_tr_num(t,"I_RECARM",0)>0 or
          mode=="MUTED" and get_tr_num(t,"B_MUTE",0)>0) and
         (needle=="" or self:trackLabel(t):lower():find(needle,1,true)) then list[#list+1]=i end
      if tree and delta>0 and not folded then
        local compact=get_tr_num(t,"I_FOLDERCOMPACT",0)
        state.parents[i]=compact
        if compact==2 then folded=depth end
      end
      depth=depth+delta
      if folded and depth<=folded then folded=nil end
      if root and depth<=root then break end
    end
  end
  return list
end

function work:trackRows(narrow)
  local state=self:pageState("TRACKS")
  -- A narrow dock cannot display or clear filters from the wide browser.
  if narrow then
    state.narrow=state.narrow or {query=""}
    state=state.narrow
  end
  local n=r.CountTracks(0)
  -- Native TCP clicks can change only the view. Poll visible parents, not
  -- every child of a large orchestral template, between project revisions.
  local now=r.time_precise()
  if state.matches and state.parents and now>=(state.checkAt or 0) then
    state.checkAt=now+.2
    for i,v in pairs(state.parents) do
      if get_tr_num(r.GetTrack(0,i),"I_FOLDERCOMPACT",0)~=v then
        state.matches,state.pick=nil,nil
        break
      end
    end
  end
  if not state.matches or state.queryCount~=n or state.version~=self.index then
    state.matches=self:matchTracks(state)
    state.queryCount,state.version=n,self.index
  end
  if #state.matches==n and state.query=="" and not state.trackMode and not state.folder then return n end
  return #state.matches,state.matches
end

function work:setQuery(query)
  local state=self:pageState("TRACKS")
  state.query,state.matches,state.pick=query,nil,nil
  self.offsets[1]=0
  self.rackNext=nil
end

function work:trackAnchor()
  local prev=self.navAnchor
  if not self:validTrack(prev) or not r.IsTrackSelected or not r.IsTrackSelected(prev) then
    prev=r.GetSelectedTrack(0,0)
  end
  return prev
end

function work:chooseTrack(t,extend,order)
  if self.lock then return self:notice("UNPIN TO SWITCH") end
  if not self:same() or not self:validTrack(t) then return end
  local prev=self:trackAnchor()
  local range=extend and self:validTrack(prev) and r.SetTrackSelected and r.IsTrackSelected
  if range then
    local a=floor(get_tr_num(prev,"IP_TRACKNUMBER",0))-1
    local b=floor(get_tr_num(t,"IP_TRACKNUMBER",0))-1
    local lo,hi=min(a,b),max(a,b)
    if lo<0 then return end
    local matched=order
    if not order then local _,list=self:trackRows();matched=list end
    if matched then
      local first,last
      for j,i in ipairs(matched) do
        if i==a then first=j end
        if i==b then last=j end
      end
      if first and last then lo,hi=min(first,last),max(first,last)
      else range=false end
    end
    if range then
      -- Ranges are in the filtered order, even across pages. Do not select
      -- intervening tracks that are invisible to the user in the results.
      if r.PreventUIRefresh then r.PreventUIRefresh(1) end
      local ok=pcall(function()
        r.SetOnlyTrackSelected(prev)
        for k=lo,hi do
          local i=matched and matched[k] or k
          if i>=0 and i~=a then
            local u=r.GetTrack(0,i)
            if u then r.SetTrackSelected(u,true) end
          end
        end
      end)
      if r.PreventUIRefresh then r.PreventUIRefresh(-1) end
      if not ok then return self:notice("SELECTION CHANGED") end
      self.navAnchor,self.navFocus,self.navFirst=prev,t,r.GetSelectedTrack(0,0)
      if r.UpdateArrange then r.UpdateArrange() end
    end
  end
  if not range then
    r.SetOnlyTrackSelected(t)
    self.navAnchor,self.navFocus,self.navFirst=t,nil,nil
  end
  if r.SetMixerScroll then r.SetMixerScroll(t) end
  self.rackNext=nil
end

-- History rows remember a GUID, never a row number. Resolve it against the
-- current project on every gesture so reordering follows the track and a
-- removed track can never switch to a new track that reused its number.
function work:trackByGuid(guid)
  if not guid or guid=="" or not r.GetTrackGUID or not r.CountTracks or not r.GetTrack then return nil end
  for i=0,r.CountTracks(0)-1 do
    local t=r.GetTrack(0,i)
    if t and r.GetTrackGUID(t)==guid then return self:validTrack(t) and t or nil end
  end
end

function work:selectRecordedTrack(guid,extend,order)
  if self.lock then return self:notice("UNPIN TO SWITCH") end
  if not self:same() then return self:notice("PROJECT CHANGED") end
  local t=self:trackByGuid(guid)
  if not t then return self:notice("TRACK CHANGED") end
  return self:chooseTrack(t,extend,order)
end

-- Jump to a recorded project position without starting playback. The record
-- must belong to the open project. Any failure leaves cursor, selection and
-- transport untouched and reports a notice instead.
function work:seekRecordedTime(rec)
  if not self:same() then return self:notice("PROJECT CHANGED") end
  if not rec then return self:notice("NO TIME RECORDED") end
  if rec.hProject and r.EnumProjects and rec.hProject~=tostring(r.EnumProjects(-1,"")) then
    return self:notice("PROJECT CHANGED")
  end
  local pos=rec.hPos
  if type(pos)~="number" or pos~=pos or pos<0 or pos==math.huge then
    return self:notice("NO TIME RECORDED")
  end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  if not r.SetEditCurPos then return self:notice("SEEK UNAVAILABLE") end
  local ok,res=pcall(r.SetEditCurPos,pos,true,true)
  if not ok or res==false then return self:notice("SEEK FAILED") end
  if r.GetCursorPosition then
    local okc,cur=pcall(r.GetCursorPosition)
    if not okc or (type(cur)=="number" and abs(cur-pos)>.125) then
      return self:notice("SEEK FAILED")
    end
  end
  self:notice("SEEK "..fmt_time(pos))
end

function work:jumpTrack(s)
  local state=self:pageState("TRACKS")
  if self.lock then return self:notice("UNPIN TO SWITCH") end
  local n=r.CountTracks(0)
  if n<1 then return self:notice("NO TRACKS") end
  local answer=s or self:ask("GO TO TRACK","输入轨号  1-"..n,"")
  if not answer then return end
  local i=tonumber(answer:match("^#?(%d+)$"))
  if not i or i<1 or i>n then return self:notice("TRACK NOT FOUND") end
  state.trackMode,state.folder,state.folderName=nil,nil,nil
  self:setQuery("")
  self.rackTrack=nil
  self:chooseTrack(r.GetTrack(0,i-1),false)
end

function work:findTrack()
  local state=self:pageState("TRACKS")
  local s=self:ask("FIND TRACK","输入轨名或 #轨号",state.query)
  if not s then return end
  if s:match("^#%d+$") then return self:jumpTrack(s) end
  self:setQuery(s)
end
function work:trackFilter(folder,reset,finderState)
  local state=finderState or self:pageState("TRACKS")
  local ok,key,title=true
  if folder then
    if not reset then
      local keys,names={},{}
      for i=0,r.CountTracks(0)-1 do
        local t=r.GetTrack(0,i)
        if t and get_tr_num(t,"I_FOLDERDEPTH",0)>0 then
          keys[#keys+1]=r.GetTrackGUID(t)
          names[#names+1]=string.rep("   ",r.GetTrackDepth and r.GetTrackDepth(t) or 0)..(i+1).."  "..self:trackLabel(t)
        end
      end
      if #keys==0 and not state.folder then return self:notice("NO TRACK FOLDERS") end
      ok,key,title=self:pick("全部文件夹 / ALL FOLDERS",keys,nil,state.folder,names)
    end
    if ok then state.folder,state.folderName=key,title and title:match("^%s*(.*)") end
  else
    if not reset then
      ok,key=self:pick("全部轨道 / ALL TRACKS",{"FOLDERS","FAV","SELECTED","WITH FX","ARMED","MUTED"},nil,state.trackMode,
        {"文件夹轨 / FOLDERS","收藏 / FAV","已选 / SELECTED","有插件 / WITH FX","录音准备 / ARMED","静音 / MUTED"})
    end
    if ok then state.trackMode=key end
  end
  if ok and not finderState then self:setQuery(state.query) end
  return ok
end

local function hit(self,state,t,label,wide,start)
  if wide and self.x<start then
    self:beginDrop("SEND",t,nil,label)
    local d=self.cargo
    local at,rows=self.offsets[1],state.matches
    local anchor=d.shift and self:trackAnchor()
    d.selectTrack=function()
      if at~=self.offsets[1] or rows~=state.matches or (d.shift and anchor~=self:trackAnchor()) or
          (d.version and d.version~=r.GetProjectStateChangeCount(0)) then
        return self:notice("SELECTION CHANGED")
      end
      self:chooseTrack(t,d.shift,rows)
    end
  else self:chooseTrack(t,wide and self.shift) end
end

local function controls(self,tool,query)
  if tool("GO",30,"GO TO TRACK NUMBER")==1 then self:jumpTrack();return true end
  if query~="" and tool("X",18,"CLEAR SEARCH","rose")==1 then self:setQuery("");return true end
  if tool("FIND",40,"FIND TRACK / #NUMBER / SHIFT: DIALOG","light")==1 then
    if self.shift then self:findTrack()
    else
      local state=self:pageState("TRACKS")
      local pickId
      state.pick=nil
      self:searchStart("tracks",state.query or "",{
        apply=function(v) self:setQuery(tostring(v):match("^%s*(.-)%s*$")) end,
        commit=function(v,ed)
          if not v:match("^#%d+$") then
            if state.pick then
              local index=state.matches and state.matches[state.pick]
              local tr=index and r.GetTrack(0,index)
              if self:validTrack(tr) and r.GetTrackGUID(tr)==pickId then self:chooseTrack(tr,false)
              else self:notice("TRACK CHANGED") end
            end
            return
          end
          local i=tonumber(v:sub(2))
          if i and i>=1 and i<=r.CountTracks(0) then self:jumpTrack(v)
          else self:setQuery(ed.seed or "");self:notice("TRACK NOT FOUND") end
        end,
        move=function(dir)
          local n,matches=self:trackRows()
          if n==0 then return end
          local k=clamp((state.pick or 0)+dir,1,n)
          local tr=r.GetTrack(0,matches and matches[k] or k-1)
          pickId=tr and r.GetTrackGUID(tr)
          state.pick=k
          local rows=max(1,self.rackRows or 1)
          self.offsets[1]=clamp(floor((k-1)/rows)*rows,0,max(0,n-rows))
          self.rackNext=nil
        end,
      })
    end
    return true
  end
end

-- The wheel and native folder changes can both move a different track
-- under the pointer before this frame sees the press. Snapshot GUIDs,
-- not mutable live rows. A drag already in progress keeps its own target.
function work:trackPressGuard(state,c)
  local old=state.displayedTracks
  local rows={proj=self.proj,x=c.x,w=c.w,top=c.top,h=c.rowH,at=c.at}
  state.displayedTracks=rows
  local same=old and old.proj==rows.proj and old.x==c.x and old.w==c.w
    and old.top==c.top and old.h==c.rowH and old.at==c.at
  return function(i,guid,hot)
    rows[i]=guid
    if hot and (self.left or self.right) and not (same and old[i]==guid) then
      self:notice("TRACK CHANGED")
      self.rackNext=nil
      return false
    end
    return true
  end
end

local function draw(self,state,c)
  local count,matches=self:trackRows(not c.wide)
  if state.pick and (not self:searchEditing("tracks") or state.pick>count) then state.pick=nil end
  if c.wide then c.query=state.query end
  if c.changed then
    local tr,offsets,rows=c.tr,self.offsets,c.rows
    local i=tr and floor(get_tr_num(tr,"IP_TRACKNUMBER",1)) or 1
    if matches then
      local idx=i-1
      i=0
      for j,v in ipairs(matches) do if v==idx then i=j;break end end
    end
    if i>0 and (i<=offsets[1] or i>offsets[1]+rows) then offsets[1]=(i-1)//rows*rows end
  end
  if self.point then self.point:scroll(c,matches) end
  if not c:begin(count,controls) then return end
  if state.pick and (state.pick<=c.at or state.pick>c.finish+1) then state.pick=nil end
  if c.wide then
    local room=c.room-57
    local bw=min(94,floor(room*.46))
    local key=c:chip("ALL",state.trackMode,bw,"FILTER TRACKS")
    if key then self:trackFilter(false,key==2);return end
    key=c:chip("FOLDER",state.folderName,min(171,room-bw-4),"FILTER FOLDER")
    if key then self:trackFilter(true,key==2);return end
    if focus.areaKey(self,c.cx,286,53,19) then return end
  end
  local guard=self:trackPressGuard(state,c)
  if count==0 then return c:empty(matches and "NO MATCHES" or "NO TRACKS") end
  for i=c.at,c.finish do
    local real=matches and matches[i+1] or i
    local t=r.GetTrack(0,real)
    if not t then break end
    local label=self:trackLabel(t)
    local color=get_track_color_rgb(t) or c.accent
    local active=t==c.tr or (c.wide and r.IsTrackSelected and r.IsTrackSelected(t))
    local picked=c.wide and state.pick==i+1
    local tip=c.wide and ("DRAG NUMBER: SEND / "..(onMac and "CMD" or "CTRL").."+DRAG: SIDECHAIN / SHIFT: RANGE") or "SELECT TRACK"
    local indent=min(4,r.GetTrackDepth and r.GetTrackDepth(t) or 0)*8
    local group=get_tr_num(t,"I_FOLDERDEPTH",0)>0 and real or nil
    local hot,cy,y=c:row(i,tip,active or picked,group,t)
    if self.point then self.point:track(c.x+3,y,c.right-c.x-6,c.rowH,t) end
    if not guard(i,r.GetTrackGUID and r.GetTrackGUID(t) or t,hot) then hot=false end
    local start=c:label(cy,string.format("%02d",real+1),label,color,db(get_tr_num(t,"D_VOL",1)),indent+(group and 18 or 0))
    if group and self:folderButton(t,start-18,cy+3,hot) and (self.left or self.right) then return end
    if hot and self.left and self:same() then ui.hit(self,"TRACKS",t,label,c.wide,start) end
  end
end

ui.register{id="TRACKS",title="TRACKS",slot="tools",order=10,state=function() return {query=""} end,draw=draw,hit=hit}
