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
    if cmd~="open" then cmd=cmd.." "..P.token..(arg and " "..arg or "") end
    local ok,value=pcall(r.MarineRead_Point,cmd)
    return ok and type(value)=="string" and value or "unavailable"
  end
  local function resolve(input)
    if work:same() and work.proj==P.project then
      local ok,row,why=pcall(model.point,P.project,input)
      if ok then return row,why end
    end
    return nil,"unavailable"
  end
  local function fail(why)
    work:notice(why=="ambiguous" and "POINT / AMBIGUOUS" or why=="unsupported" and "POINT / UNSUPPORTED"
      or why=="unavailable" and "POINT UNAVAILABLE" or "POINT CHANGED / TRY AGAIN")
  end
  function P:close()
    if self.token and active() then call("close") end
    work.point,self.token,self.project,self.paused=nil,nil,nil,nil
    self.shown,self.boxes,self.press,self.sent=nil,nil,nil,nil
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
  local function summary(row)
    if row.mark then return (row.kind=="marker" and "M" or "R")..row.mark.num.." / "..fmt_time(row.mark.a) end
    if row.tracks then return #row.tracks.." TRACKS / TR "..trackNumber(row.tracks[1]) end
    if row.src then return "TR "..trackNumber(row.src).." > "..trackNumber(row.dst).." / "..model.pairName(row.from-1).." > "..model.pairName(row.to-1) end
    return "TR "..trackNumber(row.tr)..(row.slots and " / FX "..row.slots or "")..(row.param and " / P "..(row.param+1) or "")
  end
  -- Even a delete and recreate at the same send index can leave the
  -- project revision unchanged. Store immutable IDs with each painted row.
  local function envelopes(tr,cat,i)
    local function guid(key)
      local env=r.GetTrackSendInfo_Value(tr,cat,i,key)
      if not env or not r.ValidatePtr2(work.proj,env,"TrackEnvelope*") then return end
      local ok,id=r.GetSetEnvelopeInfo_String(env,"GUID","",false)
      return ok and id
    end
    local vol,pan=guid("P_ENV:<VOLENV"),guid("P_ENV:<PANENV")
    if vol and pan then return vol.." "..pan end
  end
  -- Poll only the viewed parameter or the viewed send's two endpoint
  -- lists. No project track enumeration or FX tree scan on this path.
  local function witness(row)
    if row.param then
      local tr,n=row.tr,row.node
      if not work:validTrack(tr) or r.TrackFX_GetFXGUID(tr,n.idx)~=n.id or r.TrackFX_GetOffline(tr,n.idx) then return end
      local b=model.fxBinding(tr,n,row.param)
      if b and b.key==row.paramIdent and b.name==row.paramName then return r.TrackFX_GetNumParams(tr,n.idx) end
    elseif row.src then
      local function side(tr,cat,i)
        if not work:validTrack(tr) then return end
        local count=r.GetTrackNumSends(tr,cat)
        if i>=count or count>512 then return end
        for j=0,count-1 do
          local function get(key) return r.GetTrackSendInfo_Value(tr,cat,j,key) end
          local match=get("P_SRCTRACK")==row.src and get("P_DESTTRACK")==row.dst
            and get("I_SRCCHAN")==row.from-1 and get("I_DSTCHAN")==row.to-1
          if match~=(j==i) then return end
        end
        return envelopes(tr,cat,i)
      end
      local src=side(row.src,0,row.idx)
      if src==side(row.dst,-1,row.receive) then return src end
    end
  end
  local function view(row)
    if not row and P.view and P.view.mark then work.index=nil end
    if row and (row.src or row.param) then
      local ok,id=pcall(witness,row)
      if ok and id then row.witness=id else row=nil end
    end
    P.view,P.hint=row,row and summary(row) or nil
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
        work.point,work.rackNext=self,nil
      end
      local answer=call("ping")
      local serial=answer:match("^ok (%d+)$")
      if not serial then return lost(answer) end
      received(serial)
    end
    if not self.token then return end
    self.version=r.GetProjectStateChangeCount(0)
    self.boxes,self.press={},nil
    -- Hide a stale outline immediately. Coalesce bursts of automation
    -- changes so they don't trigger an FX tree scan on every frame.
    -- Marker manager selection (including a second selected region) can
    -- change without a project revision. Check it on the existing ping.
    if self.view and (self.revision~=self.version or heartbeat and self.view.mark) then
      if not heartbeat and now<(self.nextCheck or 0) then self.seek,self.hint=nil,nil;return end
      self.nextCheck=now+.35
      view(resolve(self.view.payload))
    elseif heartbeat and self.view and self.view.witness then
      local ok,id=pcall(witness,self.view)
      if not ok or id~=self.view.witness then view(nil) end
    end
  end

  function P:box(x,y,w,h,b)
    if w<=0 or h<=0 then return end
    b.x,b.y,b.w,b.h,b.version=x,y,w,h,self.version
    self.boxes[#self.boxes+1]=b
  end
  function P:track(x,y,w,h,tr,id)
    self:box(x,y,w,h,{kind="track",tr=tr,guid=id or model.guid(tr)})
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
      local ok,id=pcall(envelopes,tr,cat,idx)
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
  function P:buttons(cap,x,y)
    if self.held then
      if cap&67==0 then self.held=nil end
    elseif model.point and not was_down and not was_rdown and not drag_mode and not work.mixCapture
        and not work.cargo and not work.scrollGrab and not (work.activeRack and work.activeRack.drag)
        and (cap==64 or cap==17) then
      self.held=true
      -- The permission lamp can change before the next heartbeat. An
      -- unavailable share must never fall through to bypass or open FX.
      if not active() then work:notice("POINT / CONNECT MCP")
      elseif not self.token then self.due=0;fail("unavailable")
      else
        self.press={x=x,y=y,old=at(self.shown,x,y)}
        work.rackNext=nil
      end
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
    local row,why=resolve(b)
    if not row then
      if b.mark then work.index=nil end
      return fail(why)
    end
    if row.src then
      local ok,id=pcall(witness,row)
      if not ok or id~=b.witness then return fail() end
    end
    if not active() or not work:same() then return lost() end
    local reply=call("share",row.payload)
    if reply~="ok" then return lost(reply) end
    P.sent=row.payload
    work:notice("SENT / "..summary(row))
  end

  -- Reuse each list's actual filter order. Reveal only inside the user's
  -- current view, once, so a wheel event can immediately scroll away.
  function P:scroll(c,indices,ns)
    local row=self.seek and self.view
    if not row then return end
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
    if b.kind=="track" then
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
      local ink=night.on and MINT or INDIGO
      local t=max(1,floor(fit.ratio*2))
      frame(box.x,box.y,box.w,box.h,ink,1,t)
      rect(box.x,box.y+t,2*t,box.h-2*t,ink)
    end
  end
  local function reveal(row)
    view(row)
    if not P.view then return end
    work:notice(P.hint)
    if work.search or work.cargo or work.routingDrag or work.mixCapture then return end
    P.seek=row.tr~=nil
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
  function P:menu(x)
    if not active() or not work:same() then return lost() end
    local response=call("get")
    local serial,payload=response:match("^(%d+) (.+)$")
    if response~="none" and not serial then return lost(response) end
    received(serial or "0")
    local incoming=payload and resolve(payload)
    if self.view and not incoming then view(nil) end
    local outgoing=self.sent and resolve(self.sent)
    local rows={incoming and "查看并标出对方指的位置" or payload and "#对方指的位置已失效" or "#对方还没有指认",
      (payload and "" or "#").."忽略这条指认",(self.sent and "" or "#").."撤回我的指认"}
    if incoming then describe(rows,incoming) end
    if self.sent then
      rows[#rows+1]="#我的指认"..(outgoing and "" or "已失效")
      if outgoing then describe(rows,outgoing) end
    end
    rows[#rows+1]="#中键或 "..(onMac and "Option" or "Alt").."+单击轨道、FX、参数、发送或接收"
    rows[#rows+1]="#也可指向 MARK 行、ENV 最近参数或已冻结的 HOLD 键（最多 80 轨）"
    rows[#rows+1]="#收起掌机会清除双方指认，工程和选轨保持原样"
    GFX.x,GFX.y=fit:point(x,23)
    local choice=GFX.showmenu(table.concat(rows,"|"))
    if not choice or choice==0 then return end
    if not active() or not work:same() then return lost() end
    if choice==3 and self.sent then
      local result=call("clear")
      if result~="ok" then return lost(result) end
      self.sent=nil
      work:notice("POINT WITHDRAWN")
    elseif payload and (choice==1 or choice==2) then
      -- A new invitation or project edit may arrive while showmenu blocks.
      if call("get")~=response then self.due=0;view(nil);return fail() end
      if choice==2 then
        if call("dismiss",serial)~="ok" then self.due=0;return fail() end
        received("0")
        work:notice("POINT DISMISSED")
      elseif incoming then
        local fresh,why=resolve(payload)
        if not fresh then view(nil);return fail(why) end
        reveal(fresh)
      end
    end
  end
end
