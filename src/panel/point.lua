-- The panel owns one surface token, never the service binding. Only an
-- explicit gesture resolves an outgoing object. Hovering publishes nothing.
if fit.pointMode then
  local r,model=reaper,work.readModel
  local P={due=0}
  fit.pointDeck=P
  local function active()
    local mode=fit.pointMode()
    return mode>=2 and mode<=4
  end
  local function call(cmd,arg)
    if cmd~="open" and cmd~="features" then cmd=cmd.." "..P.token..(arg and " "..arg or "") end
    local ok,value=pcall(r.MarineRead_Point,cmd)
    return ok and type(value)=="string" and value or "unavailable"
  end
  local function listen(cmd,text)
    local ok,reply=pcall(r.MarineRead_ListenMoment,cmd,text or "")
    return ok and type(reply)=="string" and reply or ""
  end
  local function resolve(input)
    if work:same() and work.proj==P.project then
      local ok,row,why=pcall(model.point,P.project,input)
      if ok then return row,why end
    end
    return nil,"unavailable"
  end
  -- Keep a pair indivisible, including when the unviewed half expires.
  -- A pressed box is already a point input, so resolve it just once.
  local function both(input,reference)
    local version=reference and r.GetProjectStateChangeCount(0)
    local row,why=resolve(input)
    if not row or not reference then return row,nil,why end
    local other,reason=resolve(reference)
    if not other then return nil,nil,reason end
    if not work:same() or version~=r.GetProjectStateChangeCount(0) then return end
    if model.samePoint(row,other) then return nil,nil,"duplicate" end
    return row,other
  end
  local function contents(payload)
    if not payload then return end
    if not P.p2 then return both(payload) end
    local target,reference=model.pointParts(payload)
    if target then return both(target,reference) end
  end
  local function fail(why)
    work:notice(why=="ambiguous" and "POINT / AMBIGUOUS" or why=="unsupported" and "POINT / UNSUPPORTED"
      or why=="duplicate" and "SAME POINT / TRY AGAIN"
      or why=="unavailable" and "POINT UNAVAILABLE" or "POINT CHANGED / TRY AGAIN")
  end
  function P:close()
    if self.token and active() then call("close") end
    work.point,self.token,self.project,self.paused=nil,nil,nil,nil
    self.shown,self.boxes,self.press,self.sent=nil,nil,nil,nil
    self.p2,self.armed=nil,nil
    self.listenCues,self.hasCue=nil,nil
    self.demoKey,self.demo,self.sharedDemo=nil,nil,nil
    self.serial,self.view,self.hint,self.seek,self.root,self.due="0",nil,nil,nil,nil,0
    work.rackNext=nil
  end
  local function lost(reply)
    local project=P.project
    P:close()
    -- A newer surface owns this session. Do not take its token back.
    P.paused=reply=="stale" and project or nil
    fail("unavailable")
  end
  local function received(serial)
    if serial~=P.serial then
      P.serial,P.view,P.seek,P.root=serial,nil,nil,nil
      P.hint=serial~="0" and "MCP / RIGHT: VIEW" or nil
      work.rackNext=nil
    end
  end
  local function trackNumber(tr)
    return string.format("%02d",floor(model.number(tr,"IP_TRACKNUMBER",0)))
  end
  local function seconds(n)
    local s=tostring(n)
    return tonumber(s)==n and s or string.format("%.17g",n)
  end
  local function summary(row)
    if row.area then
      local a=row.area
      return "TR "..trackNumber(row.tr).." / "..seconds(a.a).."-"..seconds(a.b).." S"
    end
    if row.mark then return (row.kind=="marker" and "M" or "R")..row.mark.num.." / "..fmt_time(row.mark.a) end
    if row.tracks then return #row.tracks.." TRACKS / TR "..trackNumber(row.tracks[1]) end
    if row.src then return "TR "..trackNumber(row.src).." > "..trackNumber(row.dst).." / "..model.pairName(row.from-1).." > "..model.pairName(row.to-1) end
    return "TR "..trackNumber(row.tr)..(row.slots and " / FX "..row.slots or "")..(row.param and " / P "..(row.param+1) or "")
  end
  -- Native edits can leave the revision unchanged. Probe only the saved
  -- track slots and FX ancestor path. Resolve by identity again on a miss.
  local function witness(row,initial)
    if not initial and model.pointSlots then
      if not model.pointSlots(P.project,row) then return end
    elseif row.param and (not work:validTrack(row.tr) or r.TrackFX_GetFXGUID(row.tr,row.idx)~=row.id) then return end
    if row.param then
      local tr,n=row.tr,row.node
      if r.TrackFX_GetOffline(tr,n.idx) then return end
      local b=model.fxBinding(tr,n,row.param)
      if b and b.key==row.paramIdent and b.name==row.paramName then return r.TrackFX_GetNumParams(tr,n.idx) end
    elseif row.src then
      if initial then return row.witness end
      if not work:validTrack(row.src) or not work:validTrack(row.dst) then return end
      local fresh={src=row.src,dst=row.dst,from=row.from,to=row.to}
      model.pointSend(work.proj,fresh)
      if fresh.idx==row.idx and fresh.receive==row.receive then return fresh.witness end
    else return true end
  end
  local function checked(row,initial)
    if not row then return true end
    if row.mark or row.area then return initial or resolve(row.payload)~=nil end
    local ok,id=pcall(witness,row,initial)
    if not ok or not id then return false end
    if initial then row.witness=id end
    return id==row.witness
  end
  local function view(row,other,isRef)
    if row and (not checked(row,true) or not checked(other,true)) then row=nil end
    local old=P.view
    if not row and old and (old.mark or old.other and old.other.mark) then work.index=nil end
    if row then row.other,row.isRef=other,isRef end
    local role=other and (isRef and "REF / " or "TARGET / ") or ""
    local hint=row and role..summary(row) or nil
    if old and P.hint and work.msg==P.hint then work.msg=hint end
    P.view,P.hint=row,hint
    P.root=row and row.node
    while P.root and P.root.parent.idx~=-1 do P.root=P.root.parent end
    if not row then P.seek=nil;work:notice("POINT EXPIRED") end
    P.revision,work.rackNext=r.GetProjectStateChangeCount(0),nil
  end
  function P:begin(now)
    if self.token and self.project~=work.proj then self:close() end
    local heartbeat=now>=self.due
    if heartbeat then
      self.due=now+.65
      if not model.point or not active() then
        if self.token then self:close() end
        self.paused=nil
        return
      end
      if not self.token then
        if self.paused==work.proj then return end
        local token=call("open")
        if #token~=32 or not token:match("^[a-f0-9]+$") then return end
        self.project,self.token,self.serial=work.proj,token,"0"
        self.p2=call("features")=="p2" and model.pointParts~=nil and model.samePoint~=nil
        self.listenCues=self.p2 and type(r.MarineRead_ListenMoment)=="function" and listen("hello "..token)=="c1"
        if self.p2 and model.observePoint then
          local key=call("demo_key")
          if #key==32 and key:match("^[a-f0-9]+$") then self.demoKey=key end
        end
        work.point,work.rackNext=self,nil
      end
      local answer=call("ping")
      local serial=answer:match("^ok (%d+)$")
      if not serial then return lost(answer) end
      received(serial)
      self.hasCue=self.listenCues and listen("signal "..self.token)=="cue"
    end
    if not self.token then return end
    self.version=r.GetProjectStateChangeCount(0)
    self.boxes,self.press={},nil
    -- Hide a stale outline immediately. Coalesce bursts of automation
    -- changes so they don't trigger an FX tree scan on every frame.
    local v=self.view
    if v and (self.revision~=self.version or heartbeat and (not checked(v) or not checked(v.other))) then
      if not heartbeat and now<(self.nextCheck or 0) then self.seek,self.hint=nil,nil;return end
      self.nextCheck=now+.35
      local row,other=both(v.payload,v.other and v.other.payload)
      view(row,other,v.isRef)
    end
  end

  function P:box(x,y,w,h,b)
    if w<=0 or h<=0 then return end
    b.x,b.y,b.w,b.h,b.version=x,y,w,h,self.version
    self.boxes[#self.boxes+1]=b
  end
  function P:momentBox(x,y,w,h)
    if self.p2 then self:box(x,y,w,h,{kind="moment",layout=fit.parts}) end
  end
  function P:tip(now)
    if self.p2 and work.msg and now<work.untilTime then return work.msg end
    if self.hasCue then return "MCP / CLICK FOR EXCERPT" end
    if self.demo then return "DEMO / CLICK MCP TO REVIEW" end
    if self.serial~="0" then return "POINT / RIGHT: VIEW" end
    return self.p2 and "MID: TIME / RIGHT: POINT" or "MCP / RIGHT: POINT"
  end
  function P:track(x,y,w,h,tr,id)
    self:box(x,y,w,h,{kind="track",tr=tr,guid=id or model.guid(tr)})
  end
  function P:area(x,y,w,h,v,mode)
    self:box(x,y,w,h,{kind="area",tr=v.track,guid=v.guid,ids={v.guid},mode=mode,areaStamp=v.stamp})
  end
  function P:fx(x,y,w,h,tr,idx,id)
    if id then self:box(x,y,w,h,{kind="fx",tr=tr,idx=idx,id=id}) end
  end
  function P:pin(x,y,w,h,s,b)
    local n=s.nodes[b.id]
    if n then
      self:box(x,y,w,h,{kind="param",tr=s.tr,idx=n.idx,id=b.id,paramName=b.name,paramIdent=b.key,rack=s,bind=b})
    end
  end
  function P:mark(x,y,w,h,kind,m)
    -- scanMap is coalesced. Only attach a GUID to a current, visible row.
    if work.index==self.version and not m.guid and model.markGuid then
      local ok,id=pcall(model.markGuid,work.proj,m.index)
      if ok then m.guid=id end
    end
    self:box(x,y,w,h,{kind=kind,mark=m,guid=m.guid})
  end
  function P:hold(x,y,w,h,rows)
    local tracks,ids={},{}
    if #rows>0 and #rows<=80 then
      for i,e in ipairs(rows) do
        if e.missing or not e.tr then tracks=nil;break end
        tracks[i],ids[i]=e.tr,e.id
      end
    end
    self:box(x,y,w,h,{kind="tracks",count=#rows,tracks=tracks,members=ids})
  end
  function P:route(x,y,w,h,tr,cat,idx,peer,from,to)
    if cat~=1 and peer then
      local ok,id=pcall(model.sendIds,work.proj,tr,cat,idx)
      self:box(x,y,w,h,{kind="send",tr=tr,idx=idx,cat=cat,peer=peer,from=from,to=to,witness=ok and id})
    end
  end
  -- Keep the hit map for a cached rack. A second layout pass replaces
  -- the first one, exactly like the rack's text pass.
  function P:rack(cached)
    for i=#self.boxes,1,-1 do if self.boxes[i].y>=260 then table.remove(self.boxes,i) end end
    if cached then
      for _,b in ipairs(self.shown or {}) do if b.y>=260 then self.boxes[#self.boxes+1]=b end end
    end
  end
  local function at(boxes,x,y)
    for i=#(boxes or {}),1,-1 do
      local b=boxes[i]
      if x>=b.x and x<b.x+b.w and y>=b.y and y<b.y+b.h then return b end
    end
  end
  -- Preserve signed project time. The main LCD clamps negatives to zero.
  local function momentTime(us)
    local n=math.tointeger(us)
    if not n or n==math.mininteger then return end
    local ms=math.abs(n)//1000
    return string.format("%s%02d:%02d.%03d",n<0 and "-" or "",ms//60000,ms//1000%60,ms%1000)
  end
  local function listenError(reply)
    if reply=="stale" then return lost(reply) end
    work:notice(({stopped="START PLAYBACK FIRST",playing="STOP REPLAY FIRST",transport="STOP TRANSPORT FIRST",
      full="16 MARKS / REMOVE ONE",invalid="CHECK TIME OR TEXT"})[reply] or "REOPEN MCP / CHECK TASK")
  end
  local function tap(box)
    -- Sample the host on button-down against the last painted layout.
    -- A changed revision during playback is normal. A remapped key isn't.
    if box.layout~=fit.parts or not work:same() then return fail() end
    if r.MarineRead_ListenMoment then
      local reply=listen("tap "..P.token)
      if reply~="project" then
        local n,ms=reply:match("^ok (%d+) (%d+)$")
        if not n or tonumber(n)>20 or tonumber(ms)>=16000 then return listenError(reply) end
        return work:notice((n=="0" and "ORIG" or "R"..n).." / ~"..ms.." MS")
      end
    end
    local reply=call("tap")
    if reply=="stale" then return lost(reply) end
    if reply=="recording" then return work:notice("REC / NO TIME SAVED") end
    if reply=="changed" then return work:notice("TIME CHANGED / RETRY") end
    if reply=="stopped" then return work:notice("START PLAYBACK FIRST") end
    local us,count=reply:match("^ok [1-9]%d* (%-?%d+) ([1-9]%d*) %d+$")
    local time=us and momentTime(us)
    work:notice(time and tonumber(count)<=16 and "TIME "..count.." / "..time or "TIME UNAVAILABLE")
  end
  -- Don't lose the initial chord (or a quick release) between repaints.
  function P:buttonEdge()
    local down=((GFX.mouse_cap or 0)&67)~=0
    local changed=down~=(self.rawDown or false)
    self.rawDown=down
    return changed
  end
  local function focused()
    return not GFX.getchar or GFX.getchar(65537)&2~=0
  end
  local function pressed(x,y)
    -- The permission lamp can change before the next heartbeat. An
    -- unavailable share must never fall through to bypass or open FX.
    if not active() then return work:notice("POINT / CONNECT MCP") end
    if not P.token then P.due=0;return fail("unavailable") end
    local old=at(P.shown,x,y)
    if old and old.kind=="moment" then return tap(old) end
    P.press={x=x,y=y,old=old}
    work.rackNext=nil
  end
  function P:buttons(cap,x,y)
    -- Track all three buttons even when another control owns the press.
    -- A transient zero on blur cannot arm a second point on re-entry.
    local fresh=not self.down
    if cap&67~=0 then self.down=true
    elseif self.down and focused() then self.down=nil end
    if self.held then
      if not self.down then self.held=nil end
    elseif model.point and not was_down and not was_rdown and not drag_mode and not work.mixCapture
        and not work.cargo and not work.scrollGrab and not (work.activeRack and work.activeRack.drag)
        and (cap&64~=0 or cap&17==17) then
      self.held=true
      if fresh and (cap==64 or cap==17) and focused() then pressed(x,y) end
    else return cap end
    -- Keep ownership through modifier-up, any additional mouse buttons
    -- and service disconnect, until the last button has been released.
    GFX.mouse_wheel=0
    return cap&(~67)
  end
  local function same(old,b)
    if not old or not b or old.version~=P.version or old.kind~=b.kind then return false end
    if old.tr~=b.tr or old.guid~=b.guid or old.idx~=b.idx or old.id~=b.id or old.peer~=b.peer
       or old.cat~=b.cat or old.from~=b.from or old.to~=b.to or old.param~=b.param
       or old.paramIdent~=b.paramIdent or old.paramName~=b.paramName then return false end
    if b.mark then return b.guid and work.index==P.version end
    if b.kind=="area" then return b.mode==old.mode and b.areaStamp==old.areaStamp end
    if b.kind=="send" then return b.witness and b.witness==old.witness end
    if b.members then
      if not b.tracks or #b.tracks==0 or #old.members~=#b.members then return false end
      for i,id in ipairs(b.members) do
        if old.members[i]~=id or not work:validTrack(b.tracks[i]) or model.guid(b.tracks[i])~=id then return false end
      end
    end
    return true
  end
  local function share(press)
    local b=at(P.boxes,press.x,press.y)
    if not b and not press.old then return fail("unsupported") end
    if b and b.kind=="tracks" and b.count>80 then return work:notice("HOLD / MAX 80 TRACKS") end
    if not same(press.old,b) or not work:same() or r.GetProjectStateChangeCount(0)~=P.version then return fail() end
    if b.kind=="track" and (not work:validTrack(b.tr) or model.guid(b.tr)~=b.guid) then return fail() end
    if b.kind=="fx" or b.kind=="param" then
      if not work:validTrack(b.tr) or r.TrackFX_GetFXGUID(b.tr,b.idx)~=b.id then return fail() end
    end
    if b.bind then
      local n,k=work.fxRack.resolve(b.rack,b.bind)
      if not n or n.idx~=b.idx then return fail() end
      b={kind="param",tr=b.tr,id=b.id,idx=b.idx,param=k,paramName=b.paramName,paramIdent=b.paramIdent}
    end
    -- The first point is still shared on its own while armed. Once
    -- paired, another ordinary gesture replaces only the target.
    local reference=P.armed and P.sent
    if P.p2 and P.sent and not reference then
      local target,ref=model.pointParts(P.sent)
      if not target then return fail() end
      reference=ref
    end
    local row,ref,why=both(b,reference)
    if not row then
      if b.mark then work.index=nil end
      return fail(why)
    end
    if row.src and row.witness~=b.witness then return fail() end
    if not active() or not work:same() then return lost() end
    if r.GetProjectStateChangeCount(0)~=P.version then return fail() end
    local payload=row.payload..(ref and " with "..ref.payload or "")
    local reply=call(ref and "pair" or "share",payload)
    if reply~="ok" then return lost(reply) end
    P.sent,P.armed=payload,nil
    work:notice((ref and "PAIRED / " or "SENT / ")..summary(row))
  end

  -- Reuse each list's actual filter order. Reveal only inside the user's
  -- current view, once, so a wheel event can immediately scroll away.
  function P:scroll(c,indices,ns)
    local row=self.seek and self.view
    if not row or row.area then return end
    local index
    if c.id=="TRACKS" and row.tr then
      -- The three-column layout draws TRACKS before CHAIN and ROUTING.
      if row.node and c.tr==row.tr or row.src and (c.tr==row.src or c.tr==row.dst) then return end
      index=model.number(row.tr,"IP_TRACKNUMBER",0)-1
    elseif c.id=="CHAIN" and c.tr==row.tr and row.node then
      index=self.root.idx
    elseif ns and row.src then
      if c.tr==row.src then index=row.idx
      elseif c.tr==row.dst then index=ns+row.receive end
    end
    if not index then return end
    self.seek=nil
    if indices then
      local raw=index
      index=nil
      for i,v in ipairs(indices) do if v==raw then index=i-1;break end end
    end
    if index then
      local offsets=c.offsets or work.offsets
      offsets[c.k]=clamp(offsets[c.k],max(0,index-c.rows+1),index)
    end
  end
  -- Prefer the precise visible control. Fall back to its instance,
  -- enclosing rack or track only when that control isn't on screen.
  local function rank(b,row)
    if b.kind=="area" and row.area then
      return b.tr==row.tr and b.mode==row.area.mode and b.areaStamp==row.area.stamp and 4
    elseif b.kind=="track" and not row.area then
      if row.tracks then
        for _,tr in ipairs(row.tracks) do if tr==b.tr then return 1 end end
      elseif row.tr==b.tr or row.dst==b.tr then return 1 end
    elseif b.kind=="fx" then
      if b.tr==row.tr and row.node then return b.id==row.id and 3 or b.id==P.root.id and 2 end
    elseif b.kind=="param" then
      if row.param and row.tr==b.tr and b.id==row.id and (not b.param or b.param==row.param)
          and b.paramName==row.paramName and b.paramIdent==row.paramIdent then return 4 end
    elseif b.kind=="send" and row.src then
      return (b.cat==0 and b.tr==row.src and b.peer==row.dst and b.idx==row.idx or
          b.cat==-1 and b.tr==row.dst and b.peer==row.src and b.idx==row.receive)
          and b.from==row.from-1 and b.to==row.to-1 and b.witness==row.witness and 4
    elseif b.mark and row.mark then return b.kind==row.kind and b.guid==row.mark.guid and 4 end
  end
  function P:finish()
    self.shown=self.boxes
    if self.press then share(self.press) end
    if not self.view or self.revision~=r.GetProjectStateChangeCount(0) then return end
    -- Draw on the final surface so no outline sticks to a cached bitmap.
    local best,boxes=0,{}
    for _,b in ipairs(self.boxes) do
      local score=rank(b,self.view)
      if score and score>=best then
        local x,y=fit:point(b.x,b.y)
        local rx,by=fit:point(b.x+b.w-1,b.y+b.h-1)
        if rx>x and by>y and (x>0 or y>0) then
          if score>best then best,boxes=score,{} end
          local target=best==1 and b.tr or 1
          local area=(rx-x)*(by-y)
          if not boxes[target] or boxes[target].area<area then
            boxes[target]={area=area,x=x,y=y,w=rx-x+1,h=by-y+1}
          end
        end
      end
    end
    for _,box in pairs(boxes) do
      local ink=night.on and C(140,235,209) or INDIGO
      local t=max(1,floor(fit.ratio*2))
      frame(box.x,box.y,box.w,box.h,ink,1,t)
      rect(box.x,box.y+t,2*t,box.h-2*t,ink)
    end
  end
  local function reveal(row,other,isRef)
    view(row,other,isRef)
    if not P.view then return end
    work:notice(P.hint)
    if work.search or work.cargo or work.routingDrag or work.mixCapture then return end
    P.seek=row.tr~=nil
    if row.area and work.finderOpen and work.showAreaPoint then work:showAreaPoint(row) end
    if row.mark and work.page=="MARK" then
      -- Marker-manager edits can also leave scanMap's revision unchanged.
      work:scanMap()
      local region=row.kind=="region"
      for i,m in ipairs(region and work.regions or work.marks) do
        if m.index==row.mark.index and m.num==row.mark.num then
          local state=work:pageState("MARK")
          state.view=region and "region" or "mark"
          state[region and "rpage" or "page"]=(i-1)//2
        end
      end
    end
    local s=work.activeRack
    if s and row.node and row.tr==s.tr and not (s.drag or s.learn or s.pick or s.monitor) then
      work.fxRack.focus(s,row.id)
      if s.sel==row.id or s.lid==row.id then P.seek=nil end
      if s.sel==row.id and row.param then
        for i,b in ipairs(s.pins[row.id] or {}) do
          if b.key==row.paramIdent then s.scroll["pins"..row.id]=i-1 end
        end
      end
    end
  end

  -- Only host-derived labels enter this local popup. Quote menu control
  -- characters and keep slot and track numbers before the long names.
  local function label(s)
    s=s:gsub("[%c|<>!#&]"," ")
    if not utf8.len(s) then return "…" end
    local cut=utf8.offset(s,41)
    return cut and s:sub(1,cut-1).."…" or s
  end
  local function describe(rows,row)
    local function track(t) return "轨道 "..trackNumber(t).."  "..label(model.name(t)) end
    local function detail(s) rows[#rows+1]="#  "..s end
    if row.tracks then
      if #row.tracks<=6 then
        for _,t in ipairs(row.tracks) do detail(track(t)) end
      else
        local ids={}
        for i,t in ipairs(row.tracks) do ids[i]=trackNumber(t) end
        detail("共 "..#ids.." 轨")
        for i=1,#ids,12 do detail(table.concat(ids,"  ",i,min(i+11,#ids))) end
      end
    elseif row.area then
      local a=row.area
      detail(track(row.tr))
      detail((a.mode=="r" and "剃刀框" or "选轨 × 时间选区").."   "..seconds(a.a).." – "..seconds(a.b).." 秒")
    elseif row.mark then
      local m=row.mark
      detail((row.kind=="marker" and "标记 " or "区域 ")..m.num.."   "..label(m.text))
      detail(fmt_time(m.a)..(m.b>m.a and " – "..fmt_time(m.b) or ""))
    elseif row.src then
      detail(track(row.src).."   发送 "..(row.idx+1).."   "..model.pairName(row.from-1))
      detail("→ "..track(row.dst).."   接收 "..(row.receive+1).."   "..model.pairName(row.to-1))
    else
      detail(track(row.tr))
      if row.node then detail("FX "..row.slots.."   "..label(row.name)) end
      if row.param then detail("参数 "..(row.param+1).."   "..label(row.paramName)) end
    end
  end
  -- Empty or malformed snapshots never supply a deletion handle. Keep
  -- the native decimal IDs verbatim, even beyond Lua's integer range.
--@@DEMONSTRATION@@
  local function moments()
    local data=call("list")
    if #data>2200 then return end
    local dropped,rest=data:match("^m1 (%d+)(.*)$")
    if not dropped then return end
    local times,last={}
    while rest~="" do
      local id,us,tail=rest:match("^ ([1-9]%d*) (%-?%d+) %d+ [1-9]%d* [01] %d+(.*)$")
      local time=us and momentTime(us)
      if not time or #times>=16 or last and (#id<#last or #id==#last and id<=last) then return end
      times[#times+1],last,rest=time,id,tail
    end
    return times,last,dropped
  end
  local function momentMenu(rows)
    local times,id,dropped=moments()
    if not times then rows[#rows+1]="#播放瞬间暂不可用";return end
    rows[#rows+1]="#播放瞬间  "..#times.."/16"..(dropped=="0" and "" or "    已自动移除 "..dropped.." 条")
    if not id then return end
    rows[#rows+1]="删除上一个瞬间    "..times[#times]
    rows[#rows+1]="清空全部瞬间"
    local wipe=#rows
    for i=1,#times,3 do
      rows[#rows+1]="#  "..table.concat(times,"    ",i,min(i+2,#times))
    end
    return id,wipe
  end
  -- The heard excerpt and the other person's latest suggestion can differ.
  -- Keep both coordinates immutable across the popup and the text dialog.
  local function listenRange(stamp)
    if not P.listenCues or not P.token then return end
    local data=listen("range "..P.token.." "..stamp)
    if #data>240 then return end
    local ticket,ms,start,playing,n,a,b,rn,ra,rb,room=data:match(
      "^(%d+%.%d+%.%d+%.%d+%.r%.%d+) (%d+) (%d+) ([01]) (%d+) (%d+) (%d+) (%d+) (%d+) (%d+) ([01])$")
    if not ticket or ticket:sub(1,#stamp+1)~=stamp.."." then return end
    local through=tonumber(stamp:match("%.(%d+)$"))
    ms,start=tonumber(ms),tonumber(start)
    if not through or through>20 or ms<20 or ms>16000 or start>86400000 then return end
    local function checked(i,x,y)
      return tonumber(i)<=through and (x=="0" and y=="0" or tonumber(x)<tonumber(y) and tonumber(y)<=ms)
    end
    if not checked(n,a,b) or not checked(rn,ra,rb) then return end
    local function label(i,x,y)
      if y=="0" then return end
      return (i=="0" and "原版" or "第 "..i.." 轮").."  ·  片内 "..x.."–"..y..
        " ms  ·  工程 "..(start+x).."–"..(start+y).." ms"
    end
    return {ticket=ticket,playing=playing=="1",heard=n,last=label(n,a,b),cue=label(rn,ra,rb),room=room=="1"}
  end
  function P:cueChoices(mode,stamp,append)
    local info=listenRange(stamp)
    if not info or not (info.last or info.cue) then return end
    local token,api,actions=self.token,r.MarineRead_ListenMoment,{}
    local function valid()
      return token and self.token==token and api==r.MarineRead_ListenMoment and fit.pointMode()==mode and
        work:same() and work.proj==self.project
    end
    local function run(op,target,note)
      if not valid() then return listenError() end
      local answer=listen(op.." "..token.." "..info.ticket.." "..target,note)
      if answer~="ok" then return listenError(answer) end
      work:notice(op=="play" and "REPLAY / EXCERPT" or "EXCERPT FEEDBACK SAVED")
    end
    local function respond(target,label)
      if not valid() or not r.GetUserInputs then return listenError() end
      local ok,note=r.GetUserInputs(label.." · 比较发起人可见",1,
        "对这段的反馈 ≤240 字节,extrawidth=240,separator="..string.char(31),"")
      if not ok then return end
      if not note:find("%S") or #note>240 or note:find("%c") or not utf8.len(note) then return listenError("invalid") end
      run("respond",target,note)
    end
    if info.cue then
      append("#对方指的片段  ·  "..info.cue,true)
      if info.playing then append("#停止回听后可只听这段")
      else actions[append("只听这段")]=function() run("play","cue") end end
    end
    if not info.room then
      append("#回听瞬间已满  ·  撤回一条后可继续反馈")
    else
      if info.cue then actions[append("反馈这段…")]=function() respond("cue",info.cue) end end
      if info.last and info.last~=info.cue then
        actions[append("反馈刚听的片段…  ·  "..info.last)]=function() respond("heard",info.last) end
      end
    end
    return actions
  end
  -- A note is only ever passed as data, never a menu label or command.
  local function listenList(data,stamp)
    if #data>5000 then return end
    local ticket,ms,playing,rest=data:match("^(%d+%.%d+%.%d+%.%d+%.[01]) (%d+) ([01])\n(.*)$")
    if not ticket or ticket:sub(1,#stamp+1)~=stamp.."." then return end
    local through=tonumber(stamp:match("%.(%d+)$"))
    ms=tonumber(ms)
    if not through or through>20 or ms<20 or ms>16000 then return end
    local items,last={}
    while rest~="" do
      local id,n,a,b,estimate,note,tail=rest:match("^([1-9]%d*) (%d+) (%d+) (%d+) ([01]) ([^\n]*)\n(.*)$")
      if not id or #items>=16 or last and (#id<#last or #id==#last and id<=last)
          or tonumber(n)>through or tonumber(a)>=ms or tonumber(b)>ms
          or b~="0" and (tonumber(b)<=tonumber(a) or estimate=="1")
          or #note>240 or note:find("%c") or not utf8.len(note) then return end
      local label=(n=="0" and "原版" or "第 "..n.." 轮").."    "..(estimate=="1" and "约 " or "")..
        a..(b=="0" and "" or "–"..b).." ms"..(note=="" and "" or "    有意图")
      items[#items+1]={id=id,n=n,a=a,b=b=="0" and "" or b,note=note,label=label}
      rest,last=tail,id
    end
    return items,ticket,ms,through,playing=="1"
  end
  function P:listenMenu(mode,x,stamp)
    local token,api=self.token,r.MarineRead_ListenMoment
    local function valid()
      return token and self.token==token and api==r.MarineRead_ListenMoment and
        fit.pointMode()==mode and work:same() and work.proj==self.project
    end
    if not valid() then return listenError() end
    local data=listen("list "..token.." "..stamp)
    local items,ticket,ms,through,playing=listenList(data,stamp)
    if not items then return listenError(data) end
    local info=listenRange(stamp)
    local function show(rows)
      GFX.x,GFX.y=fit:point(x,23)
      return GFX.showmenu(table.concat(rows,"|")) or 0
    end
    local function change(op,args,text,msg)
      if not valid() then return listenError() end
      local reply=listen(op.." "..token.." "..ticket..(args and " "..args or ""),text)
      if reply~="ok" then return listenError(reply) end
      work:notice(msg)
    end
    local rows={"#回听瞬间  "..#items.."/16  ·  比较发起人查询时可见，任务结束清除",
      "#回听时中键或 Alt+单击时间或 MCP 键，按已播毫秒估算，未校正延迟",
      "#不代表偏好、授权或选定版本。停下后点一条可查看、微调或撤回",
      (playing or #items==16) and "#手动标记时间或范围…" or "手动标记时间或范围…"}
    for _,item in ipairs(items) do rows[#rows+1]=(playing and "#" or "")..item.label end
    if #items>0 and not playing then rows[#rows+1]="清空回听瞬间" end
    local pick=show(rows)
    if pick<4 or playing or pick==4 and #items==16 then return end
    if not valid() then return listenError() end
    if #items>0 and pick==5+#items then
      if show({"#只清空本次比较的回听瞬间","确认清空","取消"})==2 then
        change("wipe",nil,nil,"REPLAY MARKS CLEARED")
      end
      return
    end
    local item=items[pick-4]
    if item then
      local canPlay=info and item.b~=""
      local action=show({"#"..item.label,"查看或修改时间与意图…","撤回这一条",canPlay and "只听这段" or nil})
      if canPlay and action==4 then return change("play",item.id,nil,"REPLAY / EXCERPT") end
      if action==3 then return change("drop",item.id,nil,"REPLAY MARK REMOVED") end
      if action~=2 then return end
    elseif pick~=4 then return end
    if not valid() or not r.GetUserInputs then return listenError() end
    local sep=string.char(31)
    local title=item and item.label or "标记回听瞬间"
    local version=item and "" or "轮次 0–"..through.."（0 原版）,"
    local values=item and table.concat({item.a,item.b,item.note},sep) or (info and info.heard or "0")..sep..sep..sep
    local ok,s=r.GetUserInputs(title.." · 比较发起人可见",item and 3 or 4,
      version.."片内起点 ms 0–"..(ms-1)..",终点 ms 可空 ≤"..ms..",意图 ≤240 字节 可空,extrawidth=240,separator="..sep,values)
    if not ok or item and s==values then return end
    if item then s=item.n..sep..s end
    local n,a,b,text=s:match("^(%d+)"..sep.."(%d+)"..sep.."(%d*)"..sep.."(.*)$")
    if not n or tonumber(n)>through or tonumber(a)>=ms or b~="" and (tonumber(b)<=tonumber(a) or tonumber(b)>ms)
       or #text>240 or text:find("%c") or not utf8.len(text) then return listenError("invalid") end
    change("set",table.concat({item and item.id or "0",n,a,b=="" and "0" or b}," "),text,"REPLAY MARK SAVED")
  end
  local function details(rows,row,ref,mine,armed)
    local whose=mine and "#我的" or "#对方的"
    if mine or ref then rows[#rows+1]=whose..(ref and "目标" or armed and "指认（已设为参考，待指目标）" or "指认") end
    describe(rows,row)
    if ref then
      rows[#rows+1]=whose.."参考"..(mine and "（再指可更换目标）" or "")
      describe(rows,ref)
    end
  end
  function P:menu(x)
    if not active() or not work:same() then return lost() end
    local token,sent,armed=self.token,self.sent,self.armed
    local response=call("get")
    local serial,payload=response:match("^(%d+) (.+)$")
    if response~="none" and not serial then return lost(response) end
    received(serial or "0")
    local incoming,ref=contents(payload)
    if self.view and not incoming then view(nil) end
    local outgoing,ownRef=contents(sent)
    local rows={ref and "查看并标出对方的目标" or incoming and "查看并标出对方指的位置"
        or payload and "#对方指的位置已失效" or "#对方还没有指认",
      (payload and "" or "#").."忽略这条指认",(sent and "" or "#").."撤回我的指认"}
    local change,id,wipe
    if ref then rows[4]="查看并标出对方的参考" end
    if self.p2 and outgoing then
      change=#rows+1
      rows[change]=ownRef and "只保留目标，恢复单个指认" or armed and "取消参考，保留我的指认" or "将我的指认设为参考"
    end
    if incoming then details(rows,incoming,ref) end
    if outgoing then details(rows,outgoing,ownRef,true,armed)
    elseif sent then rows[#rows+1]="#我的指认已失效"
    elseif self.p2 then rows[#rows+1]="#先指一个对象，在这里设为参考，再指目标" end
    local gesture="中键或 "..(onMac and "Option" or "Alt").."+单击"
    if self.p2 then
      id,wipe=momentMenu(rows)
      rows[#rows+1]="#播放时，用"..gesture.."时间数字或 MCP 键，记下瞬间"
    end
    rows[#rows+1]="#"..gesture.."轨道、剃刀框、FX、参数、发送或接收"
    rows[#rows+1]="#也可指向 MARK 行、ENV 最近参数或已冻结的 HOLD 键（最多 80 轨）"
    rows[#rows+1]="#收起掌机会清除双方指认"..(self.p2 and "和工程播放瞬间" or "").."，工程和选轨保持原样"
    GFX.x,GFX.y=fit:point(x,23)
    local choice=GFX.showmenu(table.concat(rows,"|"))
    if not choice or choice==0 then return end
    if self.token~=token or self.sent~=sent or self.armed~=armed then return fail() end
    if not active() or not work:same() then return lost() end
    if id and (choice==wipe or choice==wipe-1) then
      local result=call(choice==wipe and "wipe" or "pop",id)
      if result=="stale" then return lost(result) end
      if result~="ok" then return work:notice(result=="changed" and "TIMES CHANGED" or "TIME UNAVAILABLE") end
      work:notice(choice==wipe and "TIMES CLEARED" or "LAST TIME REMOVED")
    elseif choice==3 and sent then
      local result=call("clear")
      if result~="ok" then return lost(result) end
      self.sent,self.armed=nil,nil
      work:notice("POINT WITHDRAWN")
    elseif choice==change then
      local fresh,_,why=contents(sent)
      if not fresh then return fail(why) end
      if ownRef then
        local result=call("share",fresh.payload)
        if result~="ok" then return lost(result) end
        self.sent=fresh.payload
      else
        local result=call("ping")
        if not result:match("^ok %d+$") then return lost(result) end
        self.armed=not armed or nil
      end
      work:notice(self.armed and "REF SET / POINT TARGET" or "SINGLE / "..summary(fresh))
    elseif payload and (choice==1 or choice==2 or ref and choice==4) then
      -- A new invitation or project edit may arrive while showmenu blocks.
      if call("get")~=response then self.due=0;view(nil);return fail() end
      if choice==2 then
        if call("dismiss",serial)~="ok" then self.due=0;return fail() end
        received("0")
        work:notice("POINT DISMISSED")
      elseif incoming then
        local fresh,other,why=contents(payload)
        if not fresh then view(nil);return fail(why) end
        if choice==4 then reveal(other,fresh,true) else reveal(fresh,other) end
      end
    end
  end
end
