-- A local view of the native selection, inside TRACKS. Changing the
-- source, paging, inspecting or pointing at a row never selects a track.
local edit=focus.areaEdit
local label,button,flat=focus.label,focus.button,focus.flat
local function open(self,s)
  -- Start at the top track the user was looking at. The new list uses
  -- stable project order, independent of a changing LIVE/HOT snapshot.
  local first=self.finderOpen and s.rows[s.offsets[1]+1]
  local at=self.finderOpen and (first and first.index or 0) or self.offsets[1]
  local d={offsets={at},bars=4,columns=not self.finderOpen,shown={}}
  self.finderOpen,s.areas=true,d
  self.rackNext,self.scrollGrab=nil,nil
  return d
end
function focus.areaKey(self,x,y,w,h)
  -- In columns the new view would hide SAMPLES and stop its preview.
  local listening=self.playingFile or self.compare
  local hint=listening and "先停止采样试听，再打开框选" or "框选一段 / 借时间、片段边界或从光标按小节画框"
  if button(self,x,y,w,h,"RAZOR",hint,"mint",false,14)==1 then
    if listening then self:notice("STOP SAMPLE FIRST");return end
    if self:same() and not self.audition then open(self,self:pageState("TRACK_FINDER")) end
    return true
  end
end
function work:leaveAreas()
  local s=self.finderOpen and self.pageStates.TRACK_FINDER
  if not s or not s.areas or self.activeRack or fit.rackH<105 or fit.rackW<926 then return end
  local d=s.areas
  if d.review then
    d.review,d.offsets,d.due=nil,d.home or {0},nil
  else
    if d.columns then self.finderOpen=false end
    s.areas,s.nextSample,s.displayedTracks=nil,nil,nil
  end
  self.rackNext,self.scrollGrab=nil,nil
  return true
end
local function review(self,d,mode,stamp)
  if not d.review then d.home=d.offsets end
  d.review,d.locate,d.offsets,d.due=mode,stamp,{0},nil
  self.rackNext=nil
end
function work:showAreaPoint(row)
  if self.areaPress then return end
  local s=self:pageState("TRACK_FINDER")
  review(self,s.areas or open(self,s),row.area.mode,row.area.stamp)
  self.point.seek=nil
end

local function seconds(n)
  local s=tostring(n)
  return tonumber(s)==n and s or string.format("%.17g",n)
end
local function range(a,b)
  return seconds(a).." – "..seconds(b).." s"
end
local function times(spans)
  if #spans>1 then return #spans.." RANGES" end
  local x=spans[1]
  return x and string.format("%.3f - %.3f s",x.a,x.b) or ""
end
local hints={
  TIME="借标尺选区",ITEMS="借片段边界，保留空隙",CURSOR="从编辑光标开始",
  ["FAILED / RESTORED"]="操作失败，已恢复原框",["CHECK RAZOR / PARTIAL"]="未能完整恢复，请检查编排区中的框",
  ["ALREADY FRAMED"]="这里已有相同的框",["SELECT MEDIA ITEMS"]="先选一个或多个片段",
  ["SELECT TIME ON RULER"]="先在标尺上拖一段时间",["RECORDING"]="录音中，已停下",
  ["AREA CANCELLED"]="已取消画框",["UNDO EXPIRED"]="原框已变化，撤回已停用",
}
local reasons={
  CLASH="与原框相接或重叠，请调整边界",EXISTS="已框好，原框保持不变",CHECK="原框有变化，请重试",
  LIMIT="最多读取 128 个框",ENV="还有包络框",LAYER="有局部高度的框",FREE="轨道可自由排列",
  LANES="固定分层轨",FOLDER="文件夹轨",GROUP="已启用编辑分组",["GROUP?"]="无法核对分组",
  ["READ ONLY"]="轨道只读",
}
local function reason(code,number)
  return (number and "第 "..number.." 轨 · " or "")..(reasons[code] or code)
end
local function guide(self,c,d)
  local active=d.message and (c.now<d.untilTime or d.message=="CHECK RAZOR / PARTIAL")
  local f=d.frame
  local msg=active and d.message or d.error or f.notice or d.help
    or (f.masterSelected and "同时选中了 MASTER，请先取消选择")
    or f.blocked and reason(f.blocked,f.blockedTrack)
  local track=msg and msg:match("^TR (%d+) / OVERLAP OR TOUCH$")
  local text=track and "第 "..track.." 轨与原框相接或重叠，已保留原框" or hints[msg] or msg
  if not text then
    text=hints[d.mode].."  ·  点 + ADD 给单轨画框"
    if c.w>=690 then
      local ids={}
      for i=1,min(6,#f.selected) do ids[i]=f.selected[i].number end
      text=text..(#ids==0 and "，也可先选多轨" or "  ·  已选轨 "..table.concat(ids,"、")..(#f.selected>#ids and "…" or ""))
    end
  end
  label(self,text,c.x+10,322,c.w-20,23,15,msg and focus.accent() or focus.soft(),0,true,"readout")
end
local function notify(self,d,msg)
  self:notice(msg)
  d.message,d.untilTime=msg,self.untilTime
  self.rackNext=nil
end
local function details(self,d)
  local f=d.frame
  local lines={"#只借时间，不复制内容。点轨道右侧 + ADD 单独画框。"}
  if f then
    if not f.notice then
      lines[#lines+1]="#起止位置（工程秒数）"
      for _,v in ipairs(f.source.spans) do lines[#lines+1]="#   "..range(v.a,v.b) end
    end
    local ids={}
    for _,v in ipairs(f.selected) do ids[#ids+1]=v.number end
    lines[#lines+1]="#已选 "..#ids.." 轨"..(f.masterSelected and "，另有 MASTER" or "")
    for i=1,min(128,#ids),12 do lines[#lines+1]="#   "..table.concat(ids,"  ",i,min(i+11,#ids)) end
  end
  lines[#lines+1]="#保留原框和间隔。新框与原框相接或重叠时整批停止。"
  lines[#lines+1]="#可用 UNDO 撤回刚加的框。手调过的框会保留。"
  lines[#lines+1]="#画好后可直接说“这里补一段鼓”。不用按发送。"
  GFX.x,GFX.y=fit:point(self.x,self.y)
  GFX.showmenu(table.concat(lines,"|"))
end

-- Capture the last painted control and its preview. A down edge, a point
-- chord, a wheel event or a hover can never commit a local area edit.
local function action(self,c,key,x,y,w,h,name,hint,style,off)
  local s,d=c.state,c.state.areas
  local hit=button(self,x,y,w,h,name,hint,style,off,14)
  if off then
    if self:hit(x,y,w,h,hint) then d.help=hint end
    return
  end
  d.buttons[key]={frame=d.frame,x=x,y=y,w=w,h=h,last=s.lastAreas,layout=fit.parts}
  if hit~=1 or GFX.mouse_cap~=1 or self.wheel~=0 or self.scrollGrab or self.areaPress
      or GFX.getchar(65537)&2==0 then return end
  local b=d.shown[key]
  if not b or b.layout~=fit.parts or b.x~=x or b.y~=y or b.w~=w or b.h~=h then
    return notify(self,d,"AREA VIEW CHANGED")
  end
  self.areaPress={key=key,s=s,d=d,box=b,mx=GFX.mouse_x,my=GFX.mouse_y}
end
function work:areaTick(ch)
  local p=self.areaPress
  self.mixCapture=true
  local s,d,b=p.s,p.d,p.box
  local cap=GFX.mouse_cap
  local x,y=fit:mouse()
  if ch~=0 or cap~=1 and cap~=0 or (GFX.mouse_wheel or 0)~=0 or GFX.getchar(65537)&2==0
      or b.layout~=fit.parts or fit.ww~=GFX.w or fit.hh~=GFX.h
      or not self.finderOpen or s.areas~=d or not self:same() or s.lastAreas~=b.last
      or x<b.x or x>=b.x+b.w or y<b.y or y>=b.y+b.h
      or abs(p.mx-GFX.mouse_x)>5*fit.ratio or abs(p.my-GFX.mouse_y)>5*fit.ratio then
    self.areaPress=nil
    return notify(self,d,"AREA CANCELLED")
  end
  if cap~=0 then return end
  self.areaPress=nil
  local batch,why=edit.apply(b.frame,p.key,b.last)
  if batch then
    local undo=p.key=="undo"
    if undo then s.lastAreas=nil else s.lastAreas=batch end
    why=(undo and "REMOVED " or "ADDED ")..batch.count..(batch.count==1 and " AREA" or " AREAS")
  end
  notify(self,d,why)
  d.due=nil
end

local function choose(self,d,mode)
  d.message=nil
  d.mode,d.due,self.rackNext=mode,nil,nil
  return true
end
local function barMenu(self,d)
  local lengths={1,2,4,8,16,32}
  local labels={}
  for i,n in ipairs(lengths) do labels[i]="从光标起 "..n.." 小节" end
  labels[#labels+1]="其他长度…"
  local choice=self:menu(labels)
  local n=lengths[choice]
  if choice==#labels then
    local value=self:ask("从光标开始画框","小节数  1–128",tostring(d.bars))
    if value then
      n=math.tointeger(value)
      if not n or n<1 or n>128 then self:notice("USE 1-128 BARS");return end
    end
  end
  if n then d.bars=n;return choose(self,d,"CURSOR") end
end
local function header(c,self)
  local s,x,w=c.state,c.x,c.w
  local d=s.areas
  local f=d.frame
  local u=c.portrait and x+6 or focus.toolLeft()+6
  local available=x+w-u-focus.compactSpace-74
  local y=295
  rect(x+2,262,w-4,c.top-264,c.stripe)
  focus.marquee(x+2,w-4)
  if d.review then
    if button(self,u,265,77,25,"< DRAW","返回画框","light",false,15)==1 then return self:leaveAreas() end
    if flat(self,u+82,265,83,25,"RAZOR","原生剃刀选区","tab",d.review=="r")==1 then
      review(self,d,"r");return true
    end
    if flat(self,u+169,265,min(157,available-169),25,"TIME X TRACKS","时间选区和选中轨的交集","tab",d.review=="s")==1 then
      review(self,d,"s");return true
    end
    local expired=self.msg=="POINT EXPIRED" and c.now<self.untilTime
    local msg=d.error or expired and "指认已失效，下方为当前范围"
      or (self.point and "中键或 "..(onMac and "Option" or "Alt").."+单击指认这一段" or "轨道和起止时间（秒）")
    label(self,msg,x+10,y,w-114,25,15,focus.soft(),0,true)
    label(self,(d.error and "?" or #d.list).." AREAS",x+w-101,y,92,25,14,focus.accent(),1,true,"lcd")
    return
  end
  local total=min(available,476)
  local back=total*22//100
  if button(self,u,265,back-4,25,"< TRACKS","返回轨道列表","light",false,15)==1 then return self:leaveAreas() end
  local cursor=d.mode=="CURSOR"
  local key=(total-back)//(cursor and 4 or 3)
  for i,mode in ipairs({"TIME","ITEMS","CURSOR"}) do
    local tip=({"借用标尺上的时间选区","借用所选片段的起止，保留中间空白","从编辑光标起，按工程拍号和速度数小节"})[i]
    if flat(self,u+back+(i-1)*key,265,key-3,25,mode,tip,"tab",d.mode==mode,false,15)==1 then
      return choose(self,d,mode)
    end
  end
  if cursor and button(self,u+back+3*key,265,total-back-3*key,25,d.bars..(d.bars==1 and " BAR" or " BARS"),
      "选小节数 / 变拍时保持光标在小节内的相对位置","light",false,15)==1 then return barMenu(self,d) end
  if available-total>100 then
    label(self,focus.listCount(d.offsets[1],c.rows,#d.list,"TRACK"),u+total+6,265,available-total-12,25,14,focus.soft(),1,true,"lcd")
  end
  local bw=min(149,w*26//100)
  local undoW=min(86,w*14//100)
  local right=x+w-7
  local undoX=right-undoW
  local applyX=undoX-bw-5
  local areaW=min(122,w*21//100)
  local areaX=applyX-areaW-5
  local noSource=d.error or f.notice
  local text=c.top==325 and d.message and c.now<d.untilTime and d.message or noSource or times(f.source.spans)
  local hot=self:hit(x+6,y,areaX-x-16,25,"查看每段起止时间与全部已选轨")
  focus.inlay(x+6,y,areaX-x-16,25,hot and focus.accent() or nil)
  label(self,text,x+11,y,areaX-x-26,25,16,noSource and focus.accent() or focus.primary(),.5,true,"readout")
  if hot and self.left then details(self,d) end
  local n=f and #f.areas
  if flat(self,areaX,y,areaW,25,"AREAS "..(n or "?"),"查看每个原生框，也可单独指认","ghost",n and n>0)==1 then
    review(self,d,"r");return true
  end
  local count=f and #f.selected or 0
  local off=noSource or f.masterSelected and "请先取消 MASTER 选择" or count==0 and "选轨批量添加，或点 + ADD 单独画框"
    or f.blocked and reason(f.blocked,f.blockedTrack)
  local target=f and (f.masterSelected and "MASTER" or f.blocked)
    or count==0 and "NO TRACKS" or count==1 and "+ TR "..f.selected[1].number or "+ "..count.." TRACKS"
  action(self,c,"selected",applyX,y,bw,25,target,off or "给全部已选轨画框，保留原框","mint",off)
  local last=s.lastAreas
  local stale=not last or not f or last.stamp~=f.stamp
  action(self,c,"undo",undoX,y,undoW,25,"UNDO",not last and "还没有新框" or stale and "原框已变化，保留手动修改" or
    "只撤回刚加的 "..last.count.." 个框","light",stale)
end

-- Every row shares one time axis. Solid marks are real native frames,
-- short ticks above them are the proposed span(s), including the gaps.
local function scale(d)
  local left,right=math.huge,-math.huge
  local f=d.frame
  local spans=f.source and f.source.spans or {}
  for _,v in ipairs(f.areas) do left,right=min(left,v.start_seconds),max(right,v.end_seconds) end
  for _,v in ipairs(spans) do left,right=min(left,v.a),max(right,v.b) end
  return function(t,w) return floor((t-left)/(right-left)*w+.5) end,spans
end
local function track(self,c,t,y)
  local d=c.state.areas
  local f,x,right,h=d.frame,c.x,c.right-6,c.rowH
  local tr=t.tr
  if not self:validTrack(tr) or r.GetTrack(f.proj,t.number-1)~=tr or r.GetTrackGUID(tr)~=t.id then
    d.due=nil
    return
  end
  local blocked=edit.preview(f,t)
  local v=t.meta
  local rows=f.byTrack[tr] or {}
  local key=right-min(96,c.w//6)
  local bx=key-min(410,c.w*37//100)
  local bw=key-bx-13
  local hkey=min(h-5,28)
  local cy=y+h//2
  local tint=t.selected and focus.accent() or focus.soft()
  if self.point then self.point:track(x+4,y,bx-x-6,h-1,tr,t.id) end
  label(self,string.format("%02d",t.number),x+6,y,40,h,15,tint,.5,true,"lcd")
  if t.selected then rect(x+4,y+4,3,h-9,tint) end
  label(self,v.name or "TRACK UNAVAILABLE",x+48,y,bx-x-55,h,min(20,h-6),focus.primary(),0,t.selected)
  local hot=#rows>0 and self:hit(bx,y,bw,h,"查看这条轨的 "..#rows.." 个框")
  local ink=hot and focus.accent() or night.on and MINT or INDIGO
  rect(bx,cy+2,bw,1,focus.soft(),.32)
  for _,p in ipairs(c.spans) do
    local a,b=c.axis(p.a,bw),c.axis(p.b,bw)
    rect(bx+a,cy-7,max(1,b-a),2,focus.accent(),.8)
  end
  for _,row in ipairs(rows) do
    local a,b=c.axis(row.start_seconds,bw),c.axis(row.end_seconds,bw)
    rect(bx+a,cy-2,max(1,b-a),9,row.editable and ink or focus.amber(),.86)
  end
  if hot and self.left then review(self,d,"r",rows[1].stamp);return true end
  action(self,c,t.number,key,cy-hkey//2,right-key,hkey,blocked or "+ ADD",
    blocked and reason(blocked,t.number) or f.notice or "只给第 "..t.number.." 轨画框，不改变选轨","light",blocked or f.notice)
end
local function area(self,c,v,y)
  local x,h,right=c.x,c.rowH,c.right-7
  local mode=c.state.areas.review
  local times=range(v.start_seconds,v.end_seconds)
  local tip=v.editable and (self.point and "中键指给对方看" or "查看精确秒数") or edit.reason(v)
  local hot=self:hit(x+5,y,right-x-5,h-1,times.." / "..tip)
  local nw=min(400,(right-x)*46//100)
  local id=v.master and "M" or string.format("%02d",v.number)
  label(self,id,x+6,y,40,h,15,focus.soft(),.5,true,"lcd")
  label(self,v.name,x+48,y,right-x-nw-57,h,min(19,h-6),focus.primary(),0,true)
  label(self,times,right-nw,y,nw,h,16,hot and focus.accent() or focus.primary(),1,true,"readout")
  if self.point and v.editable then self.point:area(x+4,y,right-x-2,h-1,v,mode) end
  if hot and self.left and not self.scrollGrab then
    GFX.x,GFX.y=fit:point(self.x,self.y)
    GFX.showmenu("#"..(v.master and "MASTER" or "轨道 "..id).."   "..times.."|#起点 "..seconds(v.start_seconds)
      .." s|#终点 "..seconds(v.end_seconds).." s")
  end
end

function focus.areaView(self,s,c)
  local d=s.areas
  d.help=nil
  focus.listViewport(c)
  if not c.portrait then c.x,c.w=10,fit.rackW-20 end
  local refresh=not d.due or c.now>=d.due
  if refresh then
    d.due=c.now+.25
    if d.review then
      local result=self.readModel.readAreas(self.proj,d.review)
      d.list=result.rows
      d.error=result.state~="ok" and result.state~="none" and "CHECK AREA DATA" or nil
    else
      d.frame,d.error=edit.inspect(self.proj,d.mode,d.bars)
      d.list=d.frame and d.frame.tracks or {}
      d.mode=d.frame and d.frame.mode or d.mode
      if d.frame and self.point and self.point.seek and self.point.view.tr then
        for i,t in ipairs(d.frame.tracks) do
          if t.tr==self.point.view.tr then d.offsets[1]=i-1;break end
        end
        self.point.seek=nil
      end
      if d.frame and not d.frame.notice then
        d.frame.blocked,d.frame.blockedTrack=edit.selected(d.frame)
      end
    end
    if s.lastAreas and not d.error and d.review~="s" then
      local stamp=d.review and (d.list[1] and d.list[1].stamp or "") or d.frame.stamp
      if s.lastAreas.stamp~=stamp then
        s.lastAreas=nil
        if not d.review and d.message~="CHECK RAZOR / PARTIAL" then
          d.message,d.untilTime="UNDO EXPIRED",c.now+1.8
        end
      end
    end
  end
  c.expanded,c.offsets,c.state,c.header,c.pager=true,d.offsets,s,header,focus.rackPager
  c.top=(d.review or c.height<135) and 325 or 347
  c.available=c.height-(c.top-260)-10
  c.rows=clamp(c.available//36,1,60)
  c.rowH=min(44,c.available//c.rows)
  d.buttons={}
  if d.locate then
    for i,v in ipairs(d.list) do
      if v.stamp==d.locate then d.offsets[1]=(i-1)//c.rows*c.rows;break end
    end
    d.locate=nil
  end
  if not c:begin(#d.list) then return end
  if #d.list==0 then
    local message=d.error or (not d.review and "NO TRACKS" or d.review=="r" and "NO RAZOR AREAS" or "SELECT TRACKS AND TIME")
    label(self,message,c.x+10,c.top,c.w-20,c.rowH,17,focus.soft(),.5,true)
  else
    if not d.review then c.axis,c.spans=scale(d) end
    for i=c.at,c.finish do
      local y=c.top+(i-c.at)*c.rowH
      if i%2==0 then rect(c.x+4,y,c.right-c.x-8,c.rowH-1,c.stripe) end
      if d.review then area(self,c,d.list[i+1],y)
      elseif track(self,c,d.list[i+1],y) then return end
    end
  end
  if c.top>325 then guide(self,c,d) end
  d.shown=d.buttons
  if refresh then d.due=max(d.due,c.now+min(2,(r.time_precise()-c.now)*10)) end
end
