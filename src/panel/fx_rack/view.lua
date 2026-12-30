local R=work.fxRack
local fmt=string.format
local tips={
  ["+ FX"]="ADD TO CHAIN",["+ RACK"]="ADD NESTED RACK",["OPEN FX"]="OPEN SELECTED FX",
  LEARN="MOVE A PLUG-IN CONTROL TO PIN IT",ARMED="CANCEL LEARN",PARAMS="PICK A PARAMETER TO PIN",
  PRESETS="RACK PRESETS / RIGHT: CHAIN",SOLO="SOLO CHAIN / ESC RESTORES",
  TRACE="TRACE CURRENT CHAIN",ROLE="LABEL THIS CHAIN",NOTES="RACK NOTES",
  OPEN="OPEN FX",ENTER="ENTER RACK",NATIVE="OPEN REAPER CONTAINER",
  ["+ SET"]="CHAIN TEMPLATES",["+ DRY"]="ADD DRY CHAIN",["+ CHAIN"]="ADD PARALLEL CHAIN",
  ["MIX+"]="ADD RACK OUTPUT TO EACH CHAIN",JSFX="OPEN RACK OUTPUT",
  ["..."]="OPTIONS",FIT="RESET MAP ZOOM",["-"]="ZOOM OUT",["+"]="ZOOM IN",
  LISTEN="HOLD TO SOLO / RELEASE TO RESTORE",
}
local moveTip=onMac and "DRAG TO MOVE / CMD DRAG TO COPY" or "DRAG TO MOVE / CTRL DRAG TO COPY"
local function nodeHint(group)
  return group and "INSPECT / DOUBLE CLICK TO ENTER / RIGHT: OPTIONS"
    or "INSPECT / DOUBLE CLICK TO OPEN / RIGHT: OPTIONS"
end
local function percent(wet)
  if wet>0 and wet<.01 then return "<1%" end
  if wet<1 and wet>.99 then return ">99%" end
  return fmt("%.0f%%",100*wet)
end
-- A copied group can have the same name and insert number in two parallel
-- branches. Include the outer branch. When the path is too deep to fit,
-- use the ordinal in the full outline, independent of folds and scrolling.
local function dropIndex(s,d,n)
  if d.indexFor==n.id then return d.indexText end
  local text=fmt("%02d",n.pos)
  local parent=n.parent
  while parent and parent.id~=s.root do
    text=parent.pos.."."..text
    parent=parent.parent
  end
  if #text>7 then
    local root,count=s.nodes[s.root],0
    for _,v in ipairs(s.order) do
      if v~=root and (v.kind=="chain" or v.kind=="rack") and R.inside(v,root) then count=count+1 end
      if v==n then break end
    end
    text="#"..count
  end
  d.indexFor,d.indexText=n.id,text
  return text
end
-- Describe the configured path, never infer an audio level from selection.
-- REAPER crossfades a single Container with dry input. With parallel
-- Containers the same Wet parameter scales that branch's contribution.
local function laneState(s,l)
  local wet,k=R.wet(s,l)
  local parallel=#l.parent.kids>1
  local a={wet=wet,k=k,enabled=r.TrackFX_GetEnabled(s.tr,l.idx)}
  if not wet then s.version=nil;return a end
  a.level=(parallel and "LEVEL " or "WET ")..percent(wet)
  if l.trim then
    local function param(i) return r.TrackFX_GetParam(s.tr,l.trim.idx,i) end
    a.gain,a.pan=param(0),param(1)
    a.mute,a.solo,a.gated=param(2)>.5,param(3)>.5,param(4)>.5
    a.level=(wet<1 and percent(wet).."  " or "")..fmt("%.1f dB",a.gain)
  end
  if r.TrackFX_GetOffline and r.TrackFX_GetOffline(s.tr,l.idx) then
    a.code,a.hint="OFFLINE","Check chain in REAPER"
  elseif not a.enabled then
    a.code,a.hint="BYPASS","Enable chain in MIX"
  elseif wet==0 then
    a.code=parallel and "LEVEL 0%" or "WET 0%"
    if l.trim then a.hint="Check Container Wet"
    else a.hint=parallel and "Raise LEVEL in MIX" or "Dry only  /  raise WET" end
  elseif a.mute then
    a.code,a.hint="MUTE","Press M in MIX"
  elseif a.gated then
    a.code,a.hint="GATED","Clear solo in MIX"
  elseif a.gain and a.gain<=-60 then
    a.code,a.hint="-INF dB","Raise gain in MIX"
  end
  if a.code and not parallel and wet<1 and a.enabled and a.code~="OFFLINE" then
    a.dry=true
    if wet>0 then a.hint="Dry blend  /  "..percent(wet).." wet" end
  end
  return a
end
local function leaveRack(s,previous)
  -- Undoing Group or ungrouping the root can leave the inspected insert
  -- back on the track. Reveal that insert without selecting a new range.
  if previous and work.singlePage and work:target()==s.tr then
    local current=s.nodes[previous.id]
    while current and current.parent~=s.tree do current=current.parent end
    while previous.parent and previous.parent.idx~=-1 do previous=previous.parent end
    local target=current or s.tree.kids[min(previous.pos,#s.tree.kids)]
    work:pageState("CHAIN").returnTo=target and target.id
  end
  R.close(s)
end
local function ungroupPrompt(s,n)
  local l=n.kids[1]
  local function state(fx)
    local wet=R.wet(s,fx)
    local status=r.TrackFX_GetOffline(s.tr,fx.idx) and " OFFLINE" or
      not r.TrackFX_GetEnabled(s.tr,fx.idx) and " BYPASS" or ""
    return (wet and fmt("Wet %.1f%%",100*wet) or "Wet ?")..status
  end
  local msg=fmt("解组「%s」并按原顺序移出 %d 个插件？\n\n将移除组和分支的设置，声音可能改变。\n%s   /   %s\n%s   /   %s",
    n.name,R.size(l),n.name,state(n),l.name,state(l))
  if l.trim then msg=msg.."\nMIX+ Rack Output 的增益、声像和静音设置也会移除。" end
  return msg.."\n容器上的参数映射和自动化无法保留。"
end
function R.draw(s,now)
  local self=work
  if not R.valid(s) then return R.close(s) end
  -- A controller or the deck's own strip can change tracks after the
  -- last paint. Finish gestures on the old track before dispatching any
  -- input. R.valid must still accept it for solo and fader restoration.
  if self:target()~=s.tr then
    local editing=s.drag or s.input and (s.input[3] or s.input[4] or s.input[7]~=0)
    R.close(s)
    if editing and not R.pendingSolo then self:notice("TRACK CHANGED") end
    return
  end
  if (s.drag or s.viewGrab) and (GFX.getchar(65537)&2==0 or GFX.mouse_x<0 or GFX.mouse_x>=GFX.w or
      s.drag and s.input and s.input[4] or
      GFX.mouse_y<0 or GFX.mouse_y>=GFX.h or r.GetPlayState()&4~=0) then
    R.interrupt(s)
  end
  if s.drag and s.drag.id and s.drag.version~=r.GetProjectStateChangeCount(0) then
    R.interrupt(s)
    s.version=nil
    R.note(s,"Project changed / drag again")
  end
  local previous
  local press=s.input and (s.input[3] or s.input[4]) or self.point and self.point.press
  if not s.drag and (not s.version or (press or now>=s.nextCheck) and r.GetProjectStateChangeCount(0)~=s.version) then
    previous=R.cursor(s)
    local ok,err=pcall(function()
      R.read(s)
      if s.nodes[s.root] then R.verify(s);R.load(s) end
    end)
    if not ok then R.note(s,"Check rack / "..tostring(err));return R.close(s) end
  end
  if not s.nodes[s.root] then return leaveRack(s,previous) end
  R.reconcile(s,previous)
  R.listen(s)
  -- Escape, a right click, losing focus and a cancelled branch chooser
  -- all end the grip without a move. Undo the temporary scrolling as well.
  if s.dragHome and not s.drag then
    local home=s.dragHome
    s.dragHome=nil
    s.scroll=home.scroll
    if s.viewY~=home.y then
      s.viewY=home.y
      fit:editorWindow(s)
      s.input=nil
    end
  end
  if s.lastRecall and s.lastRecall.version~=r.GetProjectStateChangeCount(0) then s.lastRecall=nil end
  if s.drag and s.input then
    -- Keep wheel scrolling for insert and mapping drops, never while
    -- trimming a parameter or grabbing a scrollbar.
    s.input[3],s.input[4]=false,false
    if not s.drag.id and not s.drag.target then s.input[7]=0 end
  end
  if s.input then self:input(table.unpack(s.input));s.input=nil
  else self:input(-100,-100,false,false,false,false,0) end
  -- Apply the held gesture before reading this frame's lane, inspector and
  -- macro values. The temporary readout must agree with the visible fader.
  local drag=s.drag
  if drag and drag.span then
    if self.down then drag.fine=self.shift end
    if (self.down or drag.relative) and not drag.failed and GFX.mouse_x~=drag.mouse then
      local dx=GFX.mouse_x-drag.mouse
      drag.mouse=GFX.mouse_x
      drag.value=clamp(drag.value+dx/drag.span*(drag.fine and .1 or 1),0,1)
      R.apply(s,drag,drag.value)
    end
  end
  local root,rack,lane,sel=s.nodes[s.root],s.nodes[s.rid],s.nodes[s.lid],s.nodes[s.sel]
  local mixer=lane.trim~=nil
  local parallel=#rack.kids>1
  local readings={}
  local function reading(l)
    if not readings[l] then readings[l]=laneState(s,l) end
    return readings[l]
  end
  local map,macro=s.mode=="map",s.mode=="macro"
  local left,rc,mx,my=self.left,self.right,self.x,self.y
  if s.monitor and (left or rc) then
    -- Restore before any other action can read or persist preview levels.
    if not R.unlisten(s) then left,rc=false,false;self.left,self.right=false,false end
    s.justReleased=true
  else s.justReleased=nil end
  local wheel=self.wheel~=0 and (self.wheel<0 and 1 or -1) or 0
  local action,drop,wheelUsed,blocked,dragInfo
  local function later(fn) action=fn end
  local stacked=fit.sideTabs~=nil
  local W,H=stacked and fit.parts[#fit.parts][3] or fit.rackW,fit.rackH
  -- One toolbar leaves room for two complete lanes in a 720pt docker.
  -- Re-slice immediately when entering from CHAIN, before the first paint.
  local short=stacked and H<320
  local slim=short and H<218
  local lower=clamp(H-44,136,short and 212 or 183)
  -- In a wide, low docker the second row would end just beyond the
  -- clip. Trim the two header margins, keeping the keys at full size.
  local extent=stacked and min((slim and H+48 or short and 266 or 271)+lower,fit.editorMin) or nil
  if s.editorHeight~=extent then
    s.editorHeight=extent
    fit:editorWindow(s)
  end
  local limit=max(0,(extent or fit.editorMin)-H)
  if not s.pick then s.viewY=clamp(s.viewY or 0,0,limit) end
  local viewport=fit.parts[#fit.parts]
  local moving=s.drag and s.drag.id and s.drag
  if moving then
    -- The page can move under the pointer. Keep the original grip in
    -- backing pixels for both the initial threshold and a return gesture.
    local dx,dy=GFX.mouse_x-moving.startX,GFX.mouse_y-moving.startY
    local threshold=5*(fit.ratio or 1)
    moving.atGrip=dx*dx+dy*dy<threshold*threshold
    if self.down and not moving.atGrip then moving.moved=true end
  end
  local edgeScroll
  if fit.navPart and moving and moving.moved then
    local top,bottom=viewport[2],viewport[2]+viewport[4]
    if my>=top and my<bottom then
      if my<top+7 and s.viewY>0 then edgeScroll=-1
      elseif my>=bottom-7 and s.viewY<limit then edgeScroll=1 end
    end
  end
  -- Only one surface can own edge scrolling. Pause on entry so crossing
  -- a boundary to drop in the last visible gap never skips a row.
  local zone
  local function held(id,direction,interval)
    if not self.down or wheel~=0 then return false end
    local drag=s.drag
    zone=id..direction
    if drag.zone~=zone then drag.nextScroll=now+.30
    elseif now>=drag.nextScroll then
      drag.nextScroll=now+interval
      return true
    end
  end
  local function fullyShown(y,h)
    return not fit.navPart or y<296 or (y>=viewport[2]-1 and y+h<=viewport[2]+viewport[4]+1)
  end
  local function pointNode(n,x,y,w,h)
    if self.point and fullyShown(y,h) then self.point:fx(x,y,w,h,s.tr,n.idx,n.id) end
  end
  local function pointPin(b,x,y,w,h)
    if self.point and fullyShown(y,h) then self.point:pin(x,y,w,h,s,b) end
  end
  local function hit(...) return self:hit(...) end
  local D=night.on
  local ink,dim,rose=focus.primary(),focus.soft(),focus.accent()
  local edge=D and night.edge or BORDER_LAV
  local card=D and C(30,36,57) or CREAM_L
  local rail=D and C(36,44,68) or CREAM
  local active=D and C(64,48,75) or C(255,226,235)
  local gold,aqua=focus.amber(),focus.signal()
  local lilac=D and PERI or INDIGO
  local lcd=D and C(21,27,46) or C(55,50,94)
  local lamp={aqua,gold,rose,lilac}
  local faderInk=D and {} or {[aqua]=mix(aqua,MINT,.55),[gold]=mix(gold,night.gold,.63),[rose]=PINK_D}
  local function laneInk(n) return lamp[(n.pos-1)%#lamp+1] end
  self.rackText={};self.rackFontSize=18
  local function txt(s,x,y,w,h,size,c,align,bold)
    focus.label(self,s,x,y,w,h,size,c or ink,align,bold)
  end
  local function key(s,x,y,w,h,style,off)
    if not fullyShown(y,h) then return end
    if s=="+ FX" or s=="+ RACK" or s=="OPEN FX" or s=="ENTER RACK" then
      return focus.button(self,x,y,w,h,s,tips[s],style=="mint" and "mint" or "light",off,15)
    end
    local tab=s=="MIX" or s=="MAP" or s=="MACRO"
    local on=style=="mint" or style=="rose" or style=="gold"
    local role=tab and "tab" or style=="gold" and "warn" or (on or s=="OFF" or s=="SOLO" or s=="LISTEN") and "switch" or "ghost"
    return focus.flat(self,x,y,w,h,s,tips[s],role,on,off,h>=24 and 14 or 13,nil,style)
  end
  local function power(node,x,y,w,h,on,name)
    if not fullyShown(y,h) then return end
    local offline=r.TrackFX_GetOffline and r.TrackFX_GetOffline(s.tr,node.idx)
    local over=hit(x,y,w,h,offline and "FX OFFLINE" or (on and "BYPASS " or "ENABLE ")..node.name)
    if over and not offline then rect(x,y,w,h,ink,self.down and .17 or .09) end
    local col=focus.lamp(x+4,y+h//2,on,offline)
    focus.label(self,offline and (w>=78 and "OFFLINE" or "OFF") or name,x+16,y,w-17,h,14,col,.5,true,"lcd")
    if over and left and not offline then R.bypass(s,node) end
  end
  local function panel(x,y,w,h,c,b)
    if c==card then focus.pane(x,y,w,h,false);return end
    rect(x+2,y+2,w-2,h,b,.45)
    rect(x+2,y,w-4,h,b);rect(x,y+2,w,h-4,b)
    rect(x+2,y+1,w-4,h-2,c);rect(x+1,y+2,w-2,h-4,c)
  end
  local function icon(x,y,c)
    rect(x,y+6,4,4,c);rect(x+3,y+7,14,2,c)
    rect(x+6,y+1,2,14,c)
    for i=0,2 do
      rect(x+7,y+i*6+1,8,2,c)
      rect(x+13,y+i*6,5,4,({rose,aqua,gold})[i+1])
    end
  end
  local function arrow(x,y,c)
    for i=0,4 do rect(x+i,y-4+i,2,2,c);rect(x+i,y+4-i,2,2,c) end
  end
  local function grip(x,y,c,hot)
    if hot then rect(x-5,y-5,16,20,rose,.15);c=rose end
    for j=0,2 do for k=0,1 do rect(x+k*4,y+j*4,2,2,c,.73) end end
  end
  -- Keep exactly the same navigation strip as the parent FX chain. The
  -- picker uses this strip for its search field, leaving room for results.
  local Y=296
  local B=H+252+(s.pick and 0 or limit)
  local mainTop=Y+(slim and 36 or short and 42 or 47)
  -- A side docker has one full-width editor above a pair of inspectors.
  -- Keep each panel in the same logical space as its controls and drag handles.
  local body=s.pick and Y+5 or stacked and B-(limit>0 and lower or max(lower,(B-mainTop)//2)) or mainTop
  local compact=stacked and B-body<210
  local shallow=stacked and B-body<178
  local navX=self.singlePage and (stacked and floor(focus.toolLeft()*W/fit.rackW)-95 or focus.toolLeft()) or 10
  local L=10
  local X=min(map and 257 or 333,floor(W*(map and .21 or .25)))
  local Z=W-clamp(floor(W*.23),227,315)
  if stacked then X=W//2+4;Z=X end
  local right=W-10;local cW=stacked and W-20 or Z-X-8
  local Cw=right-Z
  local soft=mix(rail,edge,.38)
  local muted=mix(edge,dim,.43)
  local deep=D and C(22,27,46) or C(247,243,251)
  local focusbg=D and C(48,39,66) or C(255,238,243)
  local function wire(x1,y1,x2,y2,c,a)
    rect(min(x1,x2),min(y1,y2),abs(x1-x2)+1,abs(y1-y2)+1,c,a)
  end
  local function pad(x,y,w,h,c)
    rect(x+2,y,w-4,h,c);rect(x,y+2,w,h-4,c)
  end
  local function chip(s,x,y,w,c,sel)
    pad(x,y,w,19,sel and c or mix(card,c,.16))
    txt(s,x,y-1,w,20,12,sel and card or c,.5,true)
  end
  local function sep(x,y,len)
    rect(x,y,len,1,edge,.64)
  end
  local function led(x,y,c)
    rect(x-2,y-2,5,5,c);rect(x-1,y-1,3,3,rail,.27)
  end
  local function caption(s,x,y,w,col)
    rect(x,y+11,3,13,col)
    focus.label(self,s,x+10,y,w-10,34,14,dim,0,true,"lcd")
  end
  local function field(s,x,y,w,active,clear)
    focus.inlay(x,y,w,26,active and rose or nil)
    frame(x+10,y+7,8,8,dim,1,2)
    for i=0,4 do rect(x+17+i,y+14+i,2,2,dim) end
    txt(s,x+29,y,w-(clear and 56 or 34),26,15,active and ink or dim)
    if clear then txt("X",x+w-25,y,23,26,0,dim) end
  end
  local function front(x,w,top,bottom)
    top,bottom=top or body,bottom or B
    panel(x,top,w,bottom-top,card,edge)
    local depth=slim and top==mainTop and 30 or 34
    rect(x+2,top+1,w-4,depth,rail,.37)
    sep(x+1,top+depth+1,w-2)
    return depth
  end
  local function centerPanel()
    local x=stacked and L or X
    local bottom=stacked and body-8 or B
    local depth=front(x,cW,mainTop,bottom)
    focus.fxTint(x+2,mainTop+1,cW-4,depth)
    return x,x+cW+8,mainTop,bottom
  end
  local function window(id,count,rows,x,y,w,h,seek)
    local limit=max(0,count-rows)
    local off=s.scroll[id] or 0
    if seek then off=clamp(off,seek-rows,seek-1) end
    if wheel~=0 and hit(x,y,w,h) and not self.shift then
      local nextOff=clamp(off+wheel*max(1,rows//5),0,limit)
      if nextOff~=off then off,wheelUsed=nextOff,true end
    end
    if moving and moving.moved and not edgeScroll and limit>0 and
       (id=="mix" or id=="lanes" or id=="tree") and hit(x,y,w,h) then
      local bottom=y+(id=="tree" and rows*30 or h)
      local dir=my<y+8 and off>0 and -1 or my>=bottom-8 and off<limit and 1
      if dir and held(id,dir,.23) then off=off+dir end
    end
    if limit>0 then
      local bar=max(12,floor(h*rows/count))
      if left and hit(x+w-9,y,9,h) then s.drag={bar=id} end
      if s.drag and s.drag.bar==id then off=floor((my-y-bar/2)*limit/(h-bar)+.5) end
      focus.scroll(x+w-8,y,7,h,y+floor((h-bar)*clamp(off,0,limit)/limit),bar,s.drag and s.drag.bar==id and rose)
    end
    off=clamp(off,0,limit);s.scroll[id]=off
    return off+1,min(count,off+rows)
  end
  local function parameterText(d)
    if d.macro then return fmt("%.1f%%",100*s.macros[d.macro].val) end
    local value,text=R.getValue(s,d.bind)
    -- Native containers can return a numbered wet identifier and a
    -- truncated integer for the formatted value. The lane slider and
    -- fine readout must use the same normalized gain.
    if value and d.axis=="level" then
      return fmt("%.1f%%",100*value)
    elseif value and d.axis=="gain" then
      local db=r.TrackFX_GetParam(s.tr,s.nodes[d.bind.id].idx,0)
      return db<=-60 and "-INF" or fmt("%.1f",db)
    elseif value and d.axis=="pan" then
      return self.mixPan(2*value-1)
    end
    return text
  end
  local function control(x,y,w,c,b,m,zero,hint,axis,extension,gain)
    if not fullyShown(y-9,19) then return end
    local v=m and s.macros[m].val or (b and R.getValue(s,b))
    if v and gain then v=clamp((gain+60)/72,0,1) end
    local hot=v and hit(x-3,y-9,w+3+(extension or 3),19,
      (hint or (m and "DRAG MACRO" or "DRAG VALUE / RIGHT: OPTIONS")).." / SHIFT: FINE")
    local d=s.drag
    local held=d and d.span and (m and d.macro==m or b and d.bind and d.bind.id==b.id and d.bind.key==b.key)
    local pos=floor(w*(v or 0)+.5)
    focus.rail(x,y,w,pos,v and (faderInk[c] or c) or muted,held or hot and not d,axis=="pan")
    if axis=="gain" then
      local tick=x+floor(w*zero+.5)
      rect(tick,y-7,1,3,dim);rect(tick,y+4,1,3,dim)
    end
    if hot then
      if left then
        -- Match the inset grip at either endpoint, including silence.
        -- Clicking the rail still jumps. Shift can start anywhere.
        local jump=not self.shift and (not extension or mx<x+w) and abs(mx-x-clamp(pos,3,w-3))>5
        s.drag={bind=b,macro=m,label=m and s.macros[m].name or b.name,axis=axis,relative=not jump,fine=self.shift,
          mouse=GFX.mouse_x,span=w*viewport[7]/viewport[3],value=v}
        s.drag.initial=parameterText(s.drag)
        if jump then
          s.drag.value=clamp((mx-x)/w,0,1)
          R.apply(s,s.drag,s.drag.value)
        end
      elseif rc and b then
        -- A reset replaces the enclosing lane's context action.
        if zero then later(function()
          s.drag={bind=b,label=b.name,axis=axis}
          R.apply(s,s.drag,zero)
          R.endDrag(s)
        end)
        else later(function() R.editParam(s,b) end) end
      end
    end
  end
  local function nameNode(n)
    local value=self:ask("RENAME","Name",n.name)
    if value then R.change(s,"Rename",function() R.rename(s,R.at(s,n.id),value) end) end
  end
  local function addLane(dry)
    local id
    if R.change(s,"Add chain",function()
      id=R.lane(s,rack.id,dry and "Dry" or "Chain "..(#rack.kids+1),true)
    end) then R.focus(s,id);R.note(s,mixer and "New chain muted / M to enable" or "New branch at 0% / raise LEVEL") end
  end
  local function addMixer()
    if r.MB("在本组每条链末尾添加 MARINE Rack Output JSFX，提供增益、平衡、静音、独奏和宏源。\n"..
      "并联 0% 改为 JSFX 静音，其他电平保持原值。换机需带上 RackOutput_v1.jsfx。继续吗？\n\n"..
      "Add Rack Output JSFX to each chain? Parallel 0% branches become muted. "..
      "Keep the JSFX with your project when moving to another machine.","MARINE / MIX+",4)==6 then
      R.enableMixer(s,rack.id)
    end
  end
  local function menu(n)
    local branch=n.kind=="chain"
    local group=n.kind=="rack"
    local version=s.version
    local function change(label,fn)
      if version and version~=r.GetProjectStateChangeCount(0) then
        s.version=nil
        return R.note(s,"Project changed / try again")
      end
      return R.change(s,label,fn)
    end
    local block=group and R.ungroupBlock(s,n)
    local anchor=sel and sel.parent==n.parent and sel.pos or n.pos
    local first,last=min(anchor,n.pos),max(anchor,n.pos)
    local range=first==last and "编组此插件 / Group this FX" or
      fmt("编组 %02d–%02d / Group %d FX",first,last,last-first+1)
    local items={"重命名 / Rename","打开原生界面 / Open native","删除 / Delete"}
    if branch then
      items[4]="插入预设子组 / Insert rack preset"
      items[5]="链用途 / Chain role"
    elseif group then
      items[4]=block and ("无法解组 / "..block) or "解散单链组 / Ungroup single chain"
      items[5]="打开子组 / Enter rack"
      items[6]="结构说明与音色备注 / Rack notes"
      if first~=last then items[7]=range end
    elseif not branch then
      items[4]="复制 / Duplicate"
      items[5]=range
      items[6]="插件输入 / FX inputs"
    end
    local k=self:menu(items)
    if not branch and not group and k==6 then
      if not R.live(s,n) or version~=r.GetProjectStateChangeCount(0) then return R.note(s,"FX changed / try again") end
      self:fxInputMenu(s.tr,n.id,s)
    elseif k==1 then nameNode(n)
    elseif k==2 then R.editor(s,n)
    elseif k==3 then
      if branch and #n.parent.kids<2 then return R.note(s,"Keep one chain") end
      local previous=R.cursor(s)
      local warn=branch and #n.parent.kids==2 and "\nLast chain becomes serial. Wet will blend in dry signal below 100%." or ""
      if r.MB("Delete "..n.name.." and its contents?"..warn,"MARINE",4)==6 and
        change("Delete",function()
          R.remove(s,n.id)
          if branch then R.gates(s,n.parent.id) end
          if n.id==s.root then s.root=nil end
        end) then
        if not s.root then leaveRack(s,previous) end
      end
    elseif k==4 and branch then R.presets(s,n.id)
    elseif k==4 and group then
      if block then return R.note(s,block) end
      if not R.live(s,n) then return R.note(s,"Rack changed / try again") end
      local previous=R.cursor(s)
      if r.MB(ungroupPrompt(s,n),"MARINE / Ungroup",4)==6 and
        change("Ungroup",function() R.dissolve(s,n.id) end) then
        if not s.root then leaveRack(s,previous) end
      end
    elseif k==4 then
      local id
      if change("Duplicate",function() id=R.move(s,n.id,n.parent.id,n.pos+1,true) end) then R.focus(s,id) end
    elseif k==6 and group or k==5 and branch then R.annotate(s,n)
    elseif k==5 and group then R.enter(s,n.id)
    elseif k==5 or k==7 and items[7] then
      local ids,id={},nil
      for i=first,last do ids[#ids+1]=n.parent.kids[i].id end
      if change("Group range",function() id=R.group(s,n.parent.id,ids,"Layer") end) then R.focus(s,id) end
    end
  end
  local function choose(n,dbl)
    if rc then later(function() menu(n) end)
    elseif left then
      later(function()
        if dbl and s.last==n.id and now-s.time<.36 then
          if n.kind=="rack" then R.enter(s,n.id) else R.editor(s,n) end
          s.last=nil
        else s.last=n.id;s.time=now;R.focus(s,n.id) end
      end)
    end
  end
  local function search(x,y,w,owner,title,jump)
    if not fullyShown(y,26) then return end
    local function apply(q)
      owner.query=q;s.scroll.pick=0
      if jump and q~="" then jump(0) end
    end
    local editing=self:searchEditing("rack")
    field(self:searchDisplay("rack",owner.query,title),x,y,w,editing or owner.query~="",owner.query~="")
    if hit(x,y,w,26,mx>x+w-26 and owner.query~="" and "CLEAR SEARCH" or title) and left then
      if mx>x+w-26 and owner.query~="" then apply("")
      else self:searchStart("rack",owner.query,{apply=apply,commit=function() if jump then jump(0) end end}) end
    end
  end
  local function pick(params)
    local p={params=params,query="",list={},next=0,id=sel and sel.id,favOnly=false,favKey=""}
    if params then p.count=r.TrackFX_GetNumParams(s.tr,sel.idx)
    else p.list=self:loadFXCatalog(false) or {} end
    s.pick=p;s.scroll.pick=0;s.learn=nil
    self:searchStart("rack","",{apply=function(q) p.query=q;s.scroll.pick=0 end})
  end
  local function browser(p)
    if p.params then
      if not sel or not R.live(s,sel) or sel.id~=p.id then return R.back(s) end
      for j=p.next,min(p.next+95,p.count-1) do
        local _,name=r.TrackFX_GetParamName(s.tr,sel.idx,j,"")
        if name and name~="" and name~="MIDI" then p.list[#p.list+1]={label=name,k=j} end
        p.next=j+1
      end
    end
    panel(10,Y+1,W-20,B-Y,card,edge)
    local fieldX=navX+(stacked and 108 or 219)
    if not stacked then caption(p.params and "PARAMETERS" or "ADD FX",navX+103,260,113,aqua) end
    search(fieldX,265,W-fieldX-(p.params and 20 or 91),p,stacked and (p.params and "Find parameters..." or "Find FX...") or "Filter by name...")
    local stars={}
    for _,name in ipairs(self.fxStars or {}) do stars[name]=true end
    if not p.params and key(p.favOnly and "ALL" or "FAV",W-79,265,59,25,p.favOnly and "normal" or "gold") then
      p.favOnly=not p.favOnly;p.favKey="";p.filtered=nil
    end
    if p.q~=p.query or p.loaded~=#p.list then
      p.q,p.loaded,p.filtered=p.query,#p.list,{}
      for _,it in ipairs(p.list) do
        if it.label:lower():find(p.q:lower(),1,true) and (not p.favOnly or stars[it.label]) then p.filtered[#p.filtered+1]=it end
      end
    end
    local n=#p.filtered
    local room=B-body-(H>=116 and 33 or 0)
    local i,j=window("pick",n,room//30,15,body,W-30,room)
    for a=i,j do
      local it=p.filtered[a]
      local y=body+(a-i)*30
      local hot=hit(16,y,W-44,30,p.params and "PIN PARAMETER" or "ADD FX / RIGHT: STAR")
      rect(16,y,W-44,29,hot and active or a%2==0 and rail or deep)
      local tx=stacked and 69 or 100
      local bx=W-(stacked and 100 or 112)
      txt(tostring(it.k and it.k+1 or a),23,y,tx-28,29,14,lilac)
      txt((stars[it.label] and '★ ' or '')..it.label,tx,y,bx-tx-8,29,stacked and 15 or 17,ink)
      if hot then chip(p.params and "PIN" or "+ ADD",bx,y+5,70,aqua,true)
      else txt(p.params and "PIN" or "+ ADD",bx,y,70,29,14,dim,.5,true) end
      if hot and rc and not p.params then
        self:fxStar(it.label);p.loaded=nil;p.favKey='';return
      end
      if hot and left then later(function()
        if p.params then
          local b=R.binding(s,sel,it.k)
          if not b then return R.note(s,"No stable parameter ID") end
          R.pin(s,b)
        else
          local id
          if not R.change(s,"Add FX",function()
            local dest=R.at(s,lane.id)
            local anchor=p.id and R.at(s,p.id)
            assert(not anchor or anchor.parent==dest,"FX moved / try again")
            id=R.insert(s,dest.id,anchor and anchor.pos+1 or R.size(dest)+1,it.label).id
          end) then return end
          R.focus(s,id)
        end
        s.pick=nil;self:searchStop()
      end) end
    end
    if H>=116 then
      local dest=p.params and sel.name or lane.path..(sel and "  /  INSERT AFTER  "..sel.name or "  /  INSERT AT END")
      txt(fmt("%d  matches     /     %s",n,dest),25,B-32,W-50,29,14,dim)
    end
  end
  local function switchView(mode,node)
    later(function()
      if node then R.focus(s,node.id) end
      s.mode=mode;s.reveal=true;s.learn=nil;s.viewY=0
    end)
  end
  local function header()
    local y=Y+(slim and 5 or 7)
    focus.pane(10,Y+1,W-20,slim and 33 or 39)
    local a=stacked and W-205 or W>=1130 and 300 or 179
    local fieldX=stacked and min(243,W//4+44) or a+194
    local nx=22
    local nameW=(stacked and fieldX-55 or a)-nx-7
    local rename=fullyShown(y,25) and hit(nx,y,nameW,25,"RENAME RACK")
    txt(root.name,nx,y,nameW,25,17,rename and rose or ink,0,true)
    pointNode(root,nx,y,nameW,25)
    if left and rename then later(function() nameNode(root) end) end
    for i,mode in ipairs({"mix","map","macro"}) do
      if key(mode:upper(),a+(i-1)*62,stacked and 265 or y,58,25,s.mode==mode and "rose" or "light")==1 then
        switchView(mode)
      end
    end
    local hits,pos={},nil
    local function matches()
      hits={};pos=nil
      local query=s.query:lower()
      for _,n in ipairs(s.order) do
        local role=s.roles[n.id]
        if n~=root and R.inside(n,root) and n.kind~="trim" and
            (n.name:lower():find(query,1,true) or role and role:lower():find(query,1,true)) then
          hits[#hits+1]=n
          if n.id==s.match then pos=#hits end
        end
      end
    end
    local function jump(dir)
      matches()
      if #hits==0 then s.match=nil;return end
      local n=hits[dir==0 and 1 or ((pos or 0)+dir-1)%#hits+1]
      s.match=n.id
      R.focus(s,n.id);s.mode="map"
    end
    if s.query~="" then matches() end
    local b=W-311
    local on=r.TrackFX_GetEnabled(s.tr,root.idx)
    -- Input drops keyboard focus on mouse-down. Keep the empty field
    -- in place so a disappearing arrow cannot turn into PRESETS or SAVE.
    local finding=s.query~=""
    local expanded=stacked and finding
    local endX=stacked and W-(expanded and 60 or 225) or b
    power(root,stacked and fieldX-55 or b,y,stacked and 52 or 84,25,on,(stacked and "" or "RACK ")..(on and "ON" or "BYP"))
    local arrows=not stacked or finding
    search(fieldX,y,endX-fieldX-(arrows and 131 or 0),s,(stacked or b-a<512) and "Find..." or "Find FX / chains...",jump)
    if arrows then
      txt(s.query=="" and "" or (pos or 0).."/"..#hits,endX-130,y,52,25,13,dim,.5,true)
      if key("<",endX-75,y,28,25,nil,#hits==0)==1 then jump(-1) end
      if key(">",endX-43,y,28,25,nil,#hits==0)==1 then jump(1) end
    end
    if not expanded then
      local preset=key("PRESETS",b+90,y,91,25,"normal")
      if preset then later(function() R.presets(s,preset==2 and lane.id or nil) end) end
      if key("SAVE",b+187,y,61,25)==1 then later(function() R.save(s) end) end
    end
    if key("...",b+254,y,38,25)==1 then later(function() menu(root) end) end
  end
  local function rememberScroll()
    local scroll={}
    for k,v in pairs(s.scroll) do scroll[k]=v end
    s.dragHome={y=s.viewY,scroll=scroll}
  end
  local function beginDrag(n)
    rememberScroll()
    s.drag={id=n.id,label=n.name,startX=GFX.mouse_x,startY=GFX.mouse_y,copy=s.copy,version=r.GetProjectStateChangeCount(0),
      root=s.root,parent=n.parent.id,slot=n.pos}
  end
  -- The name of a nested rack owns its centre. A refused drop or a
  -- dismissed branch picker must never fall through to the nearest gap.
  local function offer(n,pos)
    if edgeScroll or not moving or not moving.moved then return end
    local d=s.drag
    local from=s.nodes[d.id]
    if not from or R.inside(n,from) then blocked="Cannot move into itself";return end
    if n.kind=="rack" then
      drop={group=n.id,first=from.parent==n.parent and from.pos<n.pos}
    else
      local copy=self.down and (d.copy or s.copy) or not self.down and d.previewCopy
      if from.parent==n and (not copy or d.atGrip) and (pos==from.pos or pos==from.pos+1) then
        blocked="No change";return
      end
      drop={pid=n.id,rid=n.parent.id,pos=pos}
    end
    return true
  end
  local function finishDrop(d)
    local copy=d.previewCopy
    if drop.group then
      local dest=R.pickLane(s,s.nodes[drop.group])
      if not dest then return end
      drop.pid,drop.rid=dest.id,drop.group
      drop.pos=drop.first and 1 or R.size(dest)+1
    end
    local id
    if R.change(s,copy and "Copy" or "Move",function()
      assert(d.version==r.GetProjectStateChangeCount(0),"Project changed / drag again")
      local dest,from=R.at(s,drop.pid),R.at(s,d.id)
      assert(s.root==d.root and self.activeRack==s and self:target()==s.tr,"Track changed")
      assert(dest.kind=="chain" and dest.parent.kind=="rack" and dest.parent.id==drop.rid and
        from.parent.kind=="chain" and from.parent.id==d.parent and from.pos==d.slot and
        (from.kind=="fx" or from.kind=="rack") and R.inside(dest,s.nodes[s.root]) and
        R.inside(from,s.nodes[s.root]) and not R.inside(dest,from) and
        drop.pos>=1 and drop.pos<=R.size(dest)+1,"Chain changed")
      -- R.move checks both routes, including pin banks and parallel
      -- boundaries, before opening the undo block. It re-reads every GUID.
      id=R.move(s,d.id,drop.pid,drop.pos,copy)
    end) then
      R.focus(s,id)
      s.dragHome=nil
      s.viewY=0
    end
  end
  local function inspector()
    front(Z,Cw)
    local x,w,y=Z+12,Cw-24,body+(shallow and 36 or 41)
    caption("INSPECT",x,body,w-90,aqua)
    if key("OPEN FX",right-102,body+5,94,24,"normal",not sel)==1 then R.editor(s,sel) end
    local path=reading(lane)
    if not sel then
      txt(path.code or "Dry path",x,y,w,32,18,gold,0,true)
      txt(path.hint or path.level,x,y+36,w,25,15,dim)
      if key("+ FX",x,y+(shallow and 61 or 72),w,26,"light")==1 then later(function() pick(false) end) end
      return
    end
    local group=sel.kind=="rack"
    local on=r.TrackFX_GetEnabled(s.tr,sel.idx)
    txt(shallow and path.hint or sel.name,x,y,w-62,shallow and 25 or 30,shallow and 15 or 18,shallow and path.hint and gold or ink,0,true)
    if not (shallow and path.hint) then pointNode(sel,x,y,w-62,shallow and 25 or 30) end
    power(sel,right-66,y+2,54,24,on,on and "ON" or "BYP")
    local detail=group and (#sel.kids==1 and "Serial chain" or #sel.kids.." parallel chains") or sel.title
    if not group then
      local info=self:chainInfo(sel.title)
      if info and fxGroups.displayName(info)==sel.name then
        detail=info.maker=="OTHER" and info.format or info.maker.."  /  "..info.format
      end
    end
    if not shallow and (path.hint or detail~=sel.name) then
      txt(path.hint or detail,x,y+28,w,20,14,path.code and gold or dim)
    end
    local list=s.pins[sel.id] or {}
    if group then
      list={}
      for _,n in ipairs(s.order) do
        if R.inside(n,sel) then for _,b in ipairs(s.pins[n.id] or {}) do list[#list+1]=b end end
      end
    end
    local top=y+(shallow and 28 or compact and 51 or 57)
    local room=B-top-(shallow and 36 or compact and 42 or 56)
    local slots=clamp(room//42,1,group and 4 or 3)
    -- Leave one short prompt above the pin controls when no faders exist.
    if #list==0 then slots=1 end
    local ht=min(#list==0 and 68 or 58,room//slots)
    local iy=top+slots*ht
    if #list>0 then focus.inlay(x-2,top-3,w+4,slots*ht+3)
    else sep(x,top-2,w) end
    local lo,hi=window("pins"..sel.id,#list,slots,x,top,w,slots*ht)
    if #list==0 then
      local msg=group and "Open rack to pin" or s.learn and "Move an FX control" or "Pin a control"
      txt(msg,x+4,top,w-8,slots*ht,15,dim,.5)
    end
    for i=lo,hi do
      local b=list[i];local cy=top+(i-lo)*ht
      local c=lamp[(i-1)%4+1]
      local v,str=R.getValue(s,b)
      local readout=clamp(#str*8,54,min(92,w//2))
      txt(b.name,x+8,cy+1,w-30-readout,ht-19,14,ink)
      pointPin(b,x+4,cy,w-15,ht-1)
      focus.label(self,str,x+w-17-readout,cy+1,readout,ht-19,14,v and c or gold,1,true,"readout")
      control(x+10,cy+ht-13,w-29,c,b)
      if fullyShown(cy,ht-19) and hit(x+4,cy,w-15,ht-23,"PIN OPTIONS / MAP TO MACRO") and (rc or left) then later(function() R.editParam(s,b) end) end
    end
    if group then
      if key("ENTER RACK",x,iy+9,w-44,24,"normal")==1 then later(function() R.enter(s,sel.id) end) end
    else
      local p=floor((w-47)/2)
      if key(s.learn and "ARMED" or "LEARN",x,iy+9,p,24,s.learn and "gold" or "normal")==1 then
        R.arm(s);if s.learn then R.editor(s,sel) end
      end
      if key("PARAMS",x+p+4,iy+9,p,24)==1 then later(function() pick(true) end) end
    end
    if key("...",x+w-39,iy+9,39,24)==1 then later(function() menu(sel) end) end
    if B-iy>=112 and (#list>0 or sel.parent~=lane or rack~=root) then
      sep(x,iy+46,w);caption("SIGNAL PATH",x,iy+50,114,gold)
      txt(sel.path,x,iy+81,w,23,14,dim)
    end
    if #list>0 and B-iy>=153 then
      sep(x,iy+116,w)
      txt("Right-click a pin to map a macro",x,iy+120,w,26,14,dim)
    end
  end
  local function strip(l,x,y,w)
    if not fullyShown(y,23) then return end
    local count=R.size(l)
    if count<1 then return end
    local visible=min(count,max(1,w//21))
    local off=clamp((sel and sel.parent==l and sel.pos or 1)-1-visible//2,0,count-visible)
    -- Keep the position strip compact even for a single insert.
    local span=min(w,visible*46)
    if span<w then
      local gap=(w-span)//2
      if gap>5 then
        wire(x,y+11,x+gap-5,y+11,edge,.65)
        wire(x+w-gap+4,y+11,x+w,y+11,edge,.65)
      end
      x,w=x+gap,span
    end
    if not s.drag and wheel~=0 and sel and sel.parent==l and hit(x,y,w,23) then
      local n=l.kids[clamp(sel.pos+wheel,1,count)]
      if n~=sel then
        wheelUsed=true
        later(function() R.focus(s,n.id) end)
      end
    end
    for i=1,visible do
      local n=l.kids[i+off]
      local cx=x+floor((i-1)*w/visible)
      local cw=floor(w/visible)-2
      local hot=hit(cx,y,cw,23,"SELECT / WHEEL: STEP THROUGH FX")
      local a=sel==n
      rect(cx,y,cw,22,a and active or hot and soft or deep)
      if a or n.kind=="rack" then rect(cx+2,y+20,cw-4,2,a and rose or gold) end
      txt(tostring(n.pos),cx,y,cw,22,13,a and rose or dim,.5,a)
      pointNode(n,cx,y,cw,22)
      if hot then choose(n,true) end
    end
  end
  local function mixView()
    local levelTip=parallel and "DRAG LEVEL / RIGHT: 0%" or "DRAG WET / RIGHT: 100%"
    local gainTip="DRAG GAIN / RIGHT: 0 DB"
    local w=X-L-8
    front(L,w)
    if w>=299 then caption(parallel and "PARALLEL" or "SERIAL",L+9,body,78,rose) end
    if key("+ SET",X-216,body+5,56,24,"normal")==1 then
      local k=self:menu({"低频保护 / Low protect 120 Hz  ·  JS 3-Band Splitter",
        "并联失真 / Parallel drive 75:25  ·  JS Saturation","Dry + Wet 50:50",
        "Mid + Side  ·  JS Stereo Field","空链 / Sub + Punch + Air","空链 / Dry + Punch + Space + Air","Cancel"})
      if k and k>0 and k<7 then later(function()
        if k<=4 then R.recipe(s,k) else R.structure(s,k-3) end
      end) end
    end
    if key("+ CHAIN",X-156,body+5,81,24,"normal")==1 then later(function() addLane(false) end) end
    if key("+ DRY",X-71,body+5,55,24)==1 then later(function() addLane(true) end) end
    local y=body+(shallow and 36 or compact and 38 or 41)
    local room=B-y-(shallow and 26 or 29)
    local rows=max(1,room//(shallow and 47 or compact and 55 or 69))
    local h=min(82,room//rows)
    local first,last=window("lanes",#rack.kids,rows,L+2,y,w-4,room,s.reveal and lane.pos)
    local colw=w-23
    for i=first,last do
      local l=rack.kids[i]
      local x,cy=L+10,y+(i-first)*h
      local c=laneInk(l)
      local tight=h<60
      local nameY,nameH=cy+(tight and 1 or 4),tight and 22 or 27
      local hot=fullyShown(nameY,nameH) and hit(x,cy,colw,moving and h or h-5,"SELECT CHAIN / RIGHT: OPTIONS")
      local chosen=l==lane
      local target=hot and s.drag and s.drag.id and offer(l,R.size(l)+1)
      local state=reading(l)
      local wet,k,enabled=state.wet,state.k,state.enabled
      if not wet then return end
      -- Lane colour follows the chain across the mixer and the slot list.
      -- Reserve the rose selection wash for the inspected effect.
      panel(x,cy,colw,h-5,hot and soft or chosen and mix(card,c,.10) or rail,
        target and aqua or chosen and mix(edge,c,.55) or edge)
      rect(x,cy+3,3,h-11,c)
      local nameX=mixer and colw<236 and 10 or 34
      if nameX>10 then txt(fmt("%02d",i),x+10,nameY,25,nameH,14,c,0,true) end
      local extra=mixer and (wet<1 or not enabled) and 51 or 0
      txt(l.name,x+nameX,nameY,colw-73-extra-nameX,nameH,16,enabled and ink or dim,0,true)
      pointNode(l,x,nameY,colw-73-extra,nameH)
      if hot and (rc or left and mx<x+colw-72-extra and my<nameY+nameH) then choose(l) end
      local ky=cy+(tight and 1 or 6)
      if extra>0 and fullyShown(ky,22) then
        local bx=x+colw-120
        local over=hit(bx,ky,47,22,"OPEN NATIVE CONTAINER")
        chip(enabled and percent(wet) or "BYP",bx,ky+1,47,enabled and c or gold,over)
        if over and left then R.editor(s,l) end
      end
      local sy=cy+h-(tight and 15 or compact and 18 or 25)
      if mixer then
        local gain,pan,mute,solo=state.gain,state.pan,state.mute,state.solo
        if key("M",x+colw-69,ky,28,22,mute and "rose" or nil)==1 then later(function() R.switch(s,l,2) end) end
        if key("S",x+colw-36,ky,28,22,solo and "gold" or nil)==1 then later(function() R.switch(s,l,3) end) end
        local sw=floor((colw-114)*.62)
        control(x+13,sy,sw,c,R.binding(s,l.trim,0),nil,60/72,gainTip,"gain",58,gain)
        local gate=state.gated and not mute
        focus.label(self,gate and "GATE" or gain<=-60 and "-INF" or fmt("%.1f",gain),
          x+sw+15,sy-10,gate and 55 or 35,20,14,gate and gold or ink,gate and .5 or 1,true,"readout")
        if not gate then focus.label(self,"dB",x+sw+52,sy-10,19,20,12,dim,0,false,"readout") end
        control(x+sw+76,sy,colw-sw-115,lilac,R.binding(s,l.trim,1),nil,.5,"DRAG PAN / RIGHT: CENTER","pan",35)
        focus.label(self,self.mixPan(pan/100),x+colw-37,sy-10,33,20,13,dim,.5,true,"readout")
      else
        power(l,x+colw-60,ky,51,22,enabled,enabled and "ON" or "BYP")
        focus.label(self,parallel and "LEVEL" or "WET",x+10,sy-11,44,22,12,dim,0,true,stacked and "lcd" or nil)
        if hot and my>=sy-11 then self.hover=levelTip end
        local readout=stacked and 49 or 41
        control(x+57,sy,colw-75-readout,c,R.binding(s,l,k),nil,parallel and 0 or 1,levelTip,"level",readout+10)
        focus.label(self,percent(wet),x+colw-8-readout,sy-11,readout,22,14,wet>0 and ink or gold,1,true,stacked and "lcd" or nil)
      end
    end
    if key("NATIVE",L+7,B-27,80,22,"normal")==1 then R.editor(s,rack) end
    txt(fmt("%d FX",R.size(lane)),L+87,B-28,w-157,24,13,dim,.5)
    if key(mixer and "JSFX" or "MIX+",L+w-70,B-27,62,22,"normal")==1 then
      if mixer then R.editor(s,lane.trim) else later(addMixer) end
    end
    local X,Z,body,B=centerPanel()
    y=body+(short and 36 or stacked and 38 or 41)
    rect(X+11,body+11,3,13,laneInk(lane))
    -- On a shallow dock the lane faders are a full scroll away. Use
    -- the open space beside the chain name for its existing level trim.
    local trim=short and reading(lane)
    local show=trim and (not trim.code or (mixer and trim.code=="-INF dB")
      or (not mixer and (trim.code=="LEVEL 0%" or trim.code=="WET 0%")))
    local nameW=cW-188
    if trim and trim.wet and fullyShown(body,35) then
      local endX=X+cW-173
      if show then
        local x=endX-151
        local value=mixer and (trim.gain<=-60 and "-INF dB" or fmt("%.1f dB",trim.gain)) or trim.level
        if mixer then control(x,body+17,64,laneInk(lane),R.binding(s,lane.trim,0),nil,60/72,gainTip,"gain",87,trim.gain)
        else control(x,body+17,64,laneInk(lane),R.binding(s,lane,trim.k),nil,parallel and 0 or 1,levelTip,"level",87) end
        focus.label(self,value,x+69,body+6,82,22,14,trim.code and gold or ink,1,true,"readout")
      else
        focus.label(self,trim.code,endX-114,body+6,114,22,14,gold,1,true,"readout")
      end
      nameW=nameW-(show and 164 or 126)
    end
    txt(lane.name,X+21,body,nameW,35,16,ink,0,true)
    pointNode(lane,X+21,body,nameW,35)
    if key("+ FX",Z-170,body+5,55,24,"mint")==1 then later(function() pick(false) end) end
    if key("+ RACK",Z-111,body+5,62,24,"normal")==1 then later(function()
      local id
      if R.change(s,"New layer",function() id=R.group(s,lane.id,{},"Layer") end) then R.enter(s,id) end
    end) end
    if key("...",Z-45,body+5,31,24)==1 then later(function() menu(lane) end) end
    local x,cw=X+8,cW-21
    local bank=s.ab and s.ab[lane.id] or {}
    if s.lastRecall and s.lastRecall.id==lane.id and s.lastRecall.wet~=reading(lane).wet then s.lastRecall=nil end
    for i,slot in ipairs({"A","B"}) do
      local bx=x+(i-1)*40
      local saved=bank[slot]
      local current=s.lastRecall and s.lastRecall.id==lane.id and s.lastRecall.slot==slot
      local b=fullyShown(y,23) and focus.flat(self,bx,y,36,23,slot,saved and "RECALL "..slot.." / RIGHT: REPLACE" or "CAPTURE SNAPSHOT "..slot,
        current and "switch" or "ghost",saved,false,14,not current and "lamp",current and "mint" or "gold")
      if b then later(function() R.compare(s,lane.id,slot,b==2) end) end
    end
    local audition=s.monitor
    local solo=key("SOLO",x+82,y,55,23,audition and not audition.hold and "gold" or nil,not parallel)
    local ear=key("LISTEN",x+141,y,72,23,audition and audition.hold and "mint" or nil,not parallel)
    if not parallel then hit(x+82,y,131,23,"NEEDS PARALLEL CHAINS") end
    if ear==1 or solo==1 and not s.justReleased then
      later(function() R.monitor(s,lane.id,ear==1,GFX.getchar(65537)&3) end)
    end
    local role=s.roles[lane.id]
    if key("ROLE",x+220,y,51,23,role and "normal" or nil)==1 then later(function() R.annotate(s,lane) end) end
    txt(role or (cw>612 and "Add a chain role" or ""),x+278,y,cw-353,23,14,role and gold or dim,0,true)
    if key("NOTES",x+cw-69,y,69,23,s.notes[root.id] and "normal" or nil)==1 then later(function() R.annotate(s,root) end) end
    y=y+(short and 24 or stacked and 26 or 30)
    local n=R.size(lane)
    local room=B-y-(stacked and 34 or 40)
    if short then room=min(room,max(31,H+258-y)) end
    local nr=max(1,room//(short and 30 or stacked and 31 or 35))
    local rh=min(43,room//nr)
    local lo,hi=window("mix",n,nr,X+2,y,cW-4,room,s.reveal and sel and sel.pos)
    s.reveal=nil
    local dy,overRow
    for i=lo,hi do
      local f=lane.kids[i]
      local cy=y+(i-lo)*rh
      local hot=fullyShown(cy,rh-2) and hit(x-6,cy,cw+6,rh)
      local on=r.TrackFX_GetEnabled(s.tr,f.idx)
      local group=f.kind=="rack"
      local c=group and gold or sel==f and rose or dim
      if i%2==0 then rect(x,cy,cw,rh-2,deep) end
      focus.rowTint(x,cy,cw,rh-2,f==sel,hot)
      if hot and mx<x+cw-143 then self.hover=mx<x+22 and moveTip or nodeHint(group) end
      grip(x+9,cy+rh//2-6,c,moving and moving.id==f.id or not s.drag and hot and mx<x+22)
      txt(fmt("%02d",i),x+23,cy,26,rh-2,14,c,0,true)
      txt(f.name,x+51,cy,cw-218,rh-2,16,on and ink or dim,0,sel==f)
      pointNode(f,x,cy,cw,rh-2)
      if group then icon(x+cw-165,cy+rh//2-8,c) end
      local ky=cy+(rh-24)//2
      if fullyShown(cy,rh-2) then
        power(f,x+cw-141,ky,42,22,on,on and "ON" or "BYP")
        if key(group and "ENTER" or "OPEN",x+cw-94,ky,55,22,"normal")==1 then later(function()
          if group then R.enter(s,f.id) else R.focus(s,f.id);R.editor(s,f) end
        end) end
        if key("...",x+cw-34,ky,30,22)==1 then later(function() menu(f) end) end
      end
      if hot and mx<x+cw-143 then
        if left and mx<x+22 then beginDrag(f) else choose(f,true) end
      end
      if hot and s.drag and s.drag.id then
        overRow=true
        if group and mx>=x+51 and mx<x+cw-143 and abs(my-cy-rh/2)<rh*.25 then
          if offer(f) then frame(x,cy,cw,rh-2,aqua,1,2) end
        else
          local below=my>=cy+rh/2
          if offer(lane,i+(below and 1 or 0)) then dy=cy+(below and rh or 0) end
        end
      end
    end
    if n==0 then txt("Add FX or drag here",x,y,cw,room-2,16,dim,.5) end
    if s.drag and s.drag.id and not overRow and fullyShown(y,room) and hit(x,y,cw,room) and offer(lane,hi+1) then
      dy=y+max(0,hi-lo+1)*rh
    end
    if dy then rect(x,dy-1,cw,2,aqua) end
    strip(lane,x,B-33,cw)
  end
  local function mapView()
    local w=X-L-8
    front(L,w)
    caption("OUTLINE",L+11,body,79,rose)
    if key("+ CHAIN",X-98,body+5,80,24,"normal")==1 then later(function() addLane(false) end) end
    local tree={}
    local function walk(p,depth)
      for _,n in ipairs(p.kids) do
        if n.kind=="chain" or n.kind=="rack" then
          local a={n=n,depth=depth}
          tree[#tree+1]=a
          if n==lane then tree.seek=#tree end
          for _,v in ipairs(n.kids) do if v.kind=="rack" or v.kind=="chain" then a.more=true;break end end
          if a.more and not s.collapsed[n.id] then walk(n,depth+1) end
        end
      end
    end
    walk(root,0)
    local top=body+40
    local rows=(B-top-5)//30
    local lo,hi=window("tree",#tree,rows,L+1,top,w-4,B-top-6,s.reveal and tree.seek)
    for i=lo,hi do
      local t=tree[i];local n=t.n
      local y=top+30*(i-lo)
      local x=L+8+min(t.depth*14,w//2)
      local chosen=lane==n or sel==n
      local hot=fullyShown(y,30) and hit(L+4,y,w-16,30,t.more and mx<x+18 and "FOLD / UNFOLD" or
        n.kind=="rack" and "ENTER RACK / RIGHT: OPTIONS" or "SELECT / RIGHT: OPTIONS")
      local c=n.kind=="rack" and gold or laneInk(n)
      if i%2==0 then rect(L+4,y,w-16,29,rail) end
      focus.rowTint(L+4,y,w-16,29,chosen,hot)
      if chosen then rect(L+4,y,3,29,c) end
      if t.more then txt(s.collapsed[n.id] and ">" or "V",x,y,15,30,0,dim)
      else rect(x+4,y+13,5,5,c) end
      txt(n.name,x+20,y,L+w-x-62,30,15,chosen and ink or dim,0,n.kind=="rack" or chosen)
      pointNode(n,L+4,y,w-16,29)
      txt(tostring(R.size(n)),L+w-41,y,22,30,13,dim,1)
      if hot and s.drag and s.drag.id then
        if n.kind=="chain" then
          if offer(n,R.size(n)+1) then frame(L+4,y,w-16,29,aqua,1,2) end
        else blocked="Drop on a chain" end
      elseif hot and left then later(function()
        if t.more and mx<x+18 then s.collapsed[n.id]=not s.collapsed[n.id]
        elseif n.kind=="rack" then R.enter(s,n.id) else R.focus(s,n.id) end
      end) elseif hot and rc then later(function() menu(n) end) end
    end
    local X,Z,body,B=centerPanel()
    top=body+(slim and 32 or stacked and 36 or 40)
    local y,rx=body+5,Z-15
    local summary=parallel and #rack.kids.." parallel chains" or "Serial chain"
    local status=sel and (r.TrackFX_GetOffline and r.TrackFX_GetOffline(s.tr,sel.idx) and "OFFLINE"
      or not r.TrackFX_GetEnabled(s.tr,sel.idx) and "BYPASSED")
    if stacked and status then
      local sw=status=="OFFLINE" and 68 or 76
      txt(sel.name,X+12,body,cW-296-sw,35,15,ink,0,true)
      focus.label(self,status,X+cW-281-sw,body+5,sw,25,14,gold,1,true,"readout")
    else txt(stacked and summary or rack.path,X+12,body,cW-293,35,16,ink,0,true) end
    if key("+ FX",rx-260,y,50,24,"mint")==1 then later(function() pick(false) end) end
    if fullyShown(y,24) and focus.flat(self,rx-206,y,59,24,"TRACE",tips.TRACE,"tab",s.trace,false,14,nil,"mint")==1 then s.trace=not s.trace end
    if key("-",rx-141,y,26,24)==1 then s.zoom=max(.55,s.zoom-.15);s.reveal=true end
    txt(fmt("%.0f%%",100*s.zoom),rx-113,y,46,24,13,dim,.5)
    if key("+",rx-66,y,26,24)==1 then s.zoom=min(1.75,s.zoom+.15);s.reveal=true end
    if key("FIT",rx-37,y,37,24)==1 then s.zoom=1;s.reveal=true end
    local x0,x1=X+43,X+cW-44
    local full=x1-x0
    -- Keep the branch comparison visible at FIT. The compact footer
    -- shares a baseline with the position strip instead of taking a row.
    local footer=stacked and 32 or 60
    local height=B-top-footer
    local n=#rack.kids
    local count=clamp(floor(height/max(60,96*s.zoom)),1,n)
    if n>=2 and height>=(slim and 96 or 104)*max(1,s.zoom) then count=max(2,count) end
    local h=min(182,floor(height/count))
    local start=top+floor((height-count*h)/2)
    rect(X+2,top,cW-4,height,deep)
    for y1=top+7,top+height-1,16 do for x=X+8,rx,16 do rect(x,y1,1,1,dim,.25) end end
    local id="map"..rack.id
    local horiz=id.."slots"
    -- At minimum zoom the grip, state lamp and editor action still need
    -- to leave a name between them, even on the narrowest canvas.
    local page=max(1,floor(full/max(stacked and 120 or 0,155*s.zoom)))
    local longest=1
    for _,l in ipairs(rack.kids) do longest=max(longest,R.size(l)) end
    local xoff=s.scroll[horiz] or 0
    if s.reveal then xoff=sel and clamp(xoff,sel.pos-page,sel.pos-1) or 0 end
    local over=hit(X+4,top,cW-15,height)
    if over and self.shift then xoff=xoff+wheel end
    local pan=s.drag
    if pan and pan.pan then
      xoff=pan.col+floor((pan.x-mx)*page/full+.5)
      s.scroll[id]=pan.row+floor((pan.y-my)/h+.5)
    end
    local cap=max(0,longest-page)
    if moving and moving.moved and over and not edgeScroll then
      local row=s.scroll[id] or 0
      local dx=mx<x0 and xoff>0 and -1 or mx>x1 and xoff<cap and 1
      local dy=my<top+11 and row>0 and -1 or my>top+height-11 and row<n-count and 1
      if dx then
        if held(horiz,dx,.25) then xoff=xoff+dx end
      elseif dy and held(id,dy,.25) then s.scroll[id]=row+dy end
    end
    if over and (cap>0 or n>count) then
      self.hover=cap>0 and "DRAG MAP / SHIFT WHEEL: SCROLL ACROSS" or "DRAG MAP / WHEEL: SCROLL"
    end
    if cap>0 then
      if hit(X+13,B-9,cW-26,8) and left then s.drag={line=true} end
      if s.drag and s.drag.line then xoff=floor((mx-X-13)*longest/(cW-26)-page/2+.5) end
    end
    xoff=clamp(xoff,0,cap);s.scroll[horiz]=xoff
    local first,last=window(id,n,count,X+2,top,cW-4,height,s.reveal and lane.pos)
    s.reveal=nil
    local nodeH=min(64,max(clamp(h-26,24,28),floor(h*.65)-10))
    local bus=start+max(23+nodeH//2,floor(h*.62))
    local center=bus+(last-first)*h//2
    for _,x in ipairs({x0,x1}) do
      wire(x,bus,x,bus+(last-first)*h,muted,1)
      if s.trace and lane.pos>=first and lane.pos<=last and not reading(lane).code then
        wire(x,center,x,bus+(lane.pos-first)*h,laneInk(lane),1)
      end
    end
    txt("IN",X+4,center-24,34,18,0,aqua);txt("OUT",x1+4,center-24,36,18,0,rose)
    wire(X+8,center,x0,center,aqua,1);wire(x1,center,rx,center,rose,1)
    led(X+8,center,aqua);led(rx,center,rose)
    local block=false
    for i=first,last do
      local l=rack.kids[i]
      local selected=l==lane
      local c=laneInk(l)
      local state=reading(l)
      if not state.wet then return end
      local trace=s.trace and selected and not state.code and c or muted
      local cy=bus+(i-first)*h
      local y0=start+(i-first)*h
      local len=R.size(l)
      local offset=min(xoff,max(0,len-page))
      local visible=min(page,len)
      local nodeW=min(200,floor(full/max(1,visible))-20)
      local outW=mixer and 62 or 0
      local role=s.roles[l.id]
      txt(fmt("%02d   %s",i,l.name)..(role and "  /  "..role or ""),x0+16,y0,full-148-outW,23,15,c,0,true)
      pointNode(l,x0,y0,full-outW,23)
      focus.label(self,state.code or state.level,x1-125-outW,y0,112,23,14,state.code and gold or dim,1,selected,"readout")
      if mixer and key("JSFX",x1-61,y0,57,21,"normal")==1 then
        block=true;R.editor(s,l.trim)
      elseif fullyShown(y0,23) and hit(x0,y0,full-outW,23,"SELECT CHAIN / RIGHT: OPTIONS") then block=true;choose(l) end
      wire(x0,cy,x1,cy,trace,1)
      -- Break the wire at a clipped end. The three dots belong to the
      -- specific lane, since parallel chains can have different lengths.
      for _,side in ipairs({-1,1}) do
        local port=side<0 and x0 or x1
        if (side<0 and offset>0) or (side>0 and offset+visible<len) then
          rect(port-7,cy-2,15,5,deep)
          for dx=-5,5,5 do rect(port+dx-1,cy-1,3,3,c) end
        else led(port,cy,state.code and muted or c) end
      end
      if len==0 then
        local mode=state.dry and "DRY" or state.code and "EMPTY" or "DRY"
        chip(mode,x0+full//2-29,cy-9,58,state.code and dim or gold,false)
      end
      local overGroup
      for j=1,visible do
        local f=l.kids[j+offset]
        local x=x0+floor(full*(j-.5)/visible)-nodeW//2
        local ny=cy-nodeH//2
        local offline=r.TrackFX_GetOffline and r.TrackFX_GetOffline(s.tr,f.idx)
        local on=not offline and r.TrackFX_GetEnabled(s.tr,f.idx)
        local hot=fullyShown(ny+2,nodeH>=45 and 30 or nodeH-3) and hit(x-6,ny,nodeW+6,nodeH)
        local group=f.kind=="rack"
        local line=sel==f and rose or group and lilac or c
        panel(x,ny,nodeW,nodeH,sel==f and deep or rail,sel==f and rose or edge)
        pointNode(f,x,ny,nodeW,nodeH)
        focus.rowTint(x+2,ny+2,nodeW-4,nodeH-4,sel==f,hot)
        led(x,cy,line);led(x+nodeW,cy,line)
        if j>1 or offset==0 then arrow(x-9,cy,trace) end
        grip(x+8,cy-5,line,moving and moving.id==f.id or not s.drag and hot and mx<x+20)
        focus.lamp(x+19,ny+(nodeH>=45 and 16 or nodeH//2),on,offline)
        if group and nodeW>144 then icon(x+32,ny+7,lilac) end
        local dx=group and nodeW>144 and 54 or 32
        focus.label(self,f.name,x+dx,ny+2,nodeW-dx-27,nodeH>=45 and 30 or nodeH-3,15,on and ink or dim,0,true,"readout")
        if nodeH>=45 then
          local b=(s.pins[f.id] or {})[1]
          local str=group and (#f.kids==1 and "1 chain" or #f.kids.." chains") or b and select(2,R.getValue(s,b)) or "FX  /  "..f.pos
          txt(offline and "Offline" or on and str or "Bypassed",x+9,ny+nodeH-24,nodeW-17,21,13,dim)
        end
        if group then arrow(x+nodeW-17,ny+15,lilac)
        else
          frame(x+nodeW-21,ny+9,11,11,dim,1,1)
          rect(x+nodeW-15,ny+7,7,6,rail)
          for k=0,6 do rect(x+nodeW-16+k,ny+13-k,2,2,line) end
          rect(x+nodeW-14,ny+7,6,1,line);rect(x+nodeW-9,ny+7,1,6,line)
        end
        if hot then
          block=true
          self.hover=mx<x+20 and moveTip or mx>x+nodeW-27 and (group and "ENTER RACK" or "OPEN FX") or nodeHint(group)
          if group and s.drag and s.drag.id and mx>=x+min(dx,nodeW//3) and mx<x+nodeW-min(27,nodeW//4)
             and my>=ny+3 and my<ny+nodeH-3 then
            overGroup=true
            if offer(f) then frame(x,ny,nodeW,nodeH,aqua,1,2) end
          elseif left and mx<x+20 then beginDrag(f)
          elseif left and mx>x+nodeW-27 then later(function()
            if group then R.enter(s,f.id) else R.focus(s,f.id);R.editor(s,f) end
          end) else choose(f,true) end
        end
      end
      if not overGroup and s.drag and s.drag.id and fullyShown(y0,23) and hit(x0,y0+22,full,h-22) then
        local slot=clamp(floor((mx-x0)*visible/full+.5),0,visible)
        local at=visible==0 and x0+full//2 or x0+floor(full*slot/visible)
        if offer(l,offset+slot+1) then
          local y=cy-nodeH//2-2
          rect(at-1,y,3,nodeH+4,aqua)
          rect(at-5,y,11,3,aqua);rect(at-5,y+nodeH+1,11,3,aqua)
        end
      end
    end
    if over and left and not block and not s.drag then s.drag={pan=true,col=xoff,row=first-1,x=mx,y=my} end
    sep(X+1,B-footer,cW-2)
    local size=R.size(lane)
    local visibleStart=min(xoff,max(0,size-page))
    local position=size>page and ((visibleStart+1).."-"..(visibleStart+page)) or (sel and sel.pos or 0)
    local where=size==0 and "Empty chain" or position.." of "..size
    if stacked then
      local side=min(172,cW//3-18)
      focus.label(self,where,X+13,B-31,side-12,22,14,ink,0,true,"readout")
      strip(lane,X+side,B-31,cW-2*side)
      txt(lane.name,X+cW-side+3,B-31,side-16,22,14,laneInk(lane),1,true)
    else
      txt(lane.name.."   /   "..where,X+14,B-59,cW-194,24,15,ink,0,true)
      txt(summary,rx-175,B-59,170,24,14,gold,1,true)
      strip(lane,X+12,B-35,cW-24)
    end
    if cap>0 then
      rect(X+13,B-7,cW-26,3,soft)
      rect(X+13+xoff*(cW-26)/longest,B-8,page*(cW-26)/longest,5,s.drag and s.drag.line and rose or lilac)
    end
  end
  local function macros()
    local w=X-L-8
    local activeMacro=s.macros[s.macro]
    local list=activeMacro.targets
    s.macroTarget=#list>0 and clamp(s.macroTarget or 1,1,#list) or nil
    local pins={}
    for _,n in ipairs(s.order) do
      if R.inside(n,root) then for _,b in ipairs(s.pins[n.id] or {}) do pins[#pins+1]=b end end
    end
    local contextTarget=list[s.macroTarget]
    local contextNode=contextTarget and s.nodes[contextTarget.id]
    local y=body+41
    front(L,w);caption("MACRO BANK",L+10,body,100,rose)
    if key("NAME",X-76,body+5,58,24,nil,activeMacro.link)==1 then later(function()
      local name=self:ask("MACRO","Name",activeMacro.name)
      if name and name~="" then activeMacro.name=name;R.persist(s) end
    end) end
    -- Use the same 42-unit minimum as pinned parameters. Binding a macro
    -- must not move the other slots or push the last one below the fold.
    local rows=clamp((B-y-6)//42,1,8)
    local h=min(65,(B-y-6)//rows)
    local lo,hi=window("bank",8,rows,L+2,y,w-4,B-y-6,s.reveal and s.macro)
    for i=lo,hi do
      local m=s.macros[i]
      if m.link then
        local src=R.sourcePin(s,i)
        if src then m.val=R.getValue(s,src) or m.val end
      end
      local cy=y+(i-lo)*h
      local c=#m.targets>0 and lamp[(i-1)%4+1] or muted
      local a=s.macro==i
      local bound=#m.targets>0
      local hot=fullyShown(cy,bound and h-23 or h-3) and hit(L+6,cy,w-18,h-3,"SELECT "..m.name)
      if bound then rect(L+6,cy,w-18,h-3,rail) end
      focus.rowTint(L+6,cy,w-18,h-3,a,hot)
      txt(fmt("%02d   %s",i,m.name),L+16,cy,w-(bound and 79 or 34),bound and h-23 or h-3,16,a and rose or bound and ink or dim,0,true)
      if bound then
        focus.label(self,percent(m.val),X-75,cy,50,h-23,14,c,1,true,"readout")
        if fullyShown(cy,h-3) then control(L+20,cy+h-15,w-47,c,nil,i) end
      end
      if hot and left then
        local adjusting=s.drag and s.drag.macro==i
        later(function()
          if s.macro~=i then
            s.macro=i;s.scroll.targets=0
            R.selectTarget(s,1)
          end
          -- The name takes us to the targets. A fader gesture must
          -- keep the bank under the pointer, including its first frame.
          if bound and not adjusting then s.viewY=0;s.reveal=true end
        end)
      end
    end
    do
      local X,Z,body,B=centerPanel()
      -- Each row already owns its path. Share the footer with the
      -- navigation keys so two complete mappings fit in a pocket dock.
      local y=body+(slim and 32 or 39)
      caption("TARGETS",X+10,body,78,aqua)
      local inline=short and #list>0
      txt(activeMacro.name,X+95,body,cW-(inline and 338 or 196),35,17,ink,0,true)
      if inline then
        local c=lamp[(s.macro-1)%4+1]
        control(X+cW-231,body+17,80,c,nil,s.macro,nil,nil,nil,53)
        focus.label(self,percent(activeMacro.val),X+cW-147,body+6,46,22,14,c,1,true,"readout")
      end
      if key(activeMacro.link and "UNLINK" or "LINK",X+cW-88,body+5,76,24,activeMacro.link and "mint" or "normal",#activeMacro.targets==0)==1 then
        later(function() R.link(s,s.macro) end)
      end
      local room=B-y-29
      local nr=max(1,room//(slim and 48 or 52))
      local row=min(62,room//nr)
      if s.drag and s.drag.target and #list>nr and mx>=X and mx<Z then
        -- In a short dock the last row reaches the window edge. Keep
        -- the dwell zone inside the visible row, like the FX list.
        local offset=s.scroll.targets or 0
        local top,bottom=max(y,viewport[2]),min(y+nr*row,viewport[2]+viewport[4])
        local dir=my>=top and my<bottom and (my<top+7 and offset>0 and -1 or my>=bottom-7 and offset<#list-nr and 1)
        if dir and held("targets",dir,.23) then s.scroll.targets=offset+dir end
      end
      lo,hi=window("targets",#list,nr,X+2,y,cW-4,room,s.reveal and s.macroTarget)
      s.reveal=nil
      if #list==0 then
        local room=B-y-6
        local cy=y+room//2
        local title=#pins>0 and "Choose a pinned parameter" or "Pin a parameter in MIX"
        local hint=#pins>0 and (short and "Scroll down to PINNED and click +" or "Click + in PINNED to assign it here") or
          sel and "Use LEARN or PARAMS on the selected FX" or "Select an effect, then use LEARN or PARAMS"
        if room>=52 then
          txt(title,X+10,cy-24,cW-20,23,17,ink,.5,true)
          txt(hint,X+10,cy+1,cW-20,21,15,dim,.5)
        else txt(title,X+10,y,cW-20,room,15,dim,.5) end
      end
      for i=lo,hi do
        local b=list[i];local n=s.nodes[b.id]
        local cy=y+(i-lo)*row
        local v,value=R.getValue(s,b)
        local a=i==s.macroTarget
        local shown=fullyShown(cy,row-3)
        local grabbing=#list>1 and shown and hit(X+6,cy,21,row-3,"REORDER")
        local hot=shown and n and hit(X+28,cy,cW-240,row-3,"OPEN TARGET FX")
        rect(X+6,cy,cW-18,row-3,rail)
        focus.rowTint(X+6,cy,cW-18,row-3,a,hot or grabbing)
        if #list>1 then grip(X+13,cy+row//2-6,a and rose or dim,s.drag and s.drag.target==b or not s.drag and grabbing) end
        local role=b.role and b.role~="" and b.role
        if n and role==n.parent.name then role=nil end
        local path=n and n.path or "Unavailable"
        if stacked and n and n~=root then path=path:sub(#root.path+4) end
        local top=cy+(row-48)//3
        local bottom=cy+row-27
        txt(path..(role and "   ·   "..role or ""),X+28,top,cW-182,21,14,dim)
        local width=clamp(#value*8,59,min(100,(cW-240)//2))
        txt(b.name,X+28,bottom,cW-248-width,22,15,ink,0,true)
        pointPin(b,X+28,cy,cW-240,row-3)
        focus.label(self,value,X+cW-212-width,bottom,width,22,14,v and aqua or gold,1,true,"readout")
        if shown and key("ROLE",X+cW-149,top,54,21,role and "normal" or nil)==1 then
          later(function() R.targetEdit(s,s.macro,b) end)
        end
        if left and grabbing then
          rememberScroll()
          s.drag={target=b,index=i,macroIndex=s.macro,version=r.GetProjectStateChangeCount(0)}
        end
        if s.drag and s.drag.target and shown and hit(X+6,cy,cW-18,row) then
          local below=my>=cy+row//2
          local slot=i+(below and 1 or 0)
          drop={to=slot-(slot>s.drag.index and 1 or 0)}
          if drop.to~=s.drag.index then
            local line=clamp(cy+(below and row-2 or -2),viewport[2],viewport[2]+viewport[4]-3)
            rect(X+7,line,cW-19,2,aqua)
          end
        end
        focus.label(self,fmt("%g > %g %%",b.lo*100,b.hi*100),X+cW-208,bottom,94,22,14,gold,.5,false,"readout",
          fmt("%.1f>%.1f%%",b.lo*100,b.hi*100))
        if shown and key("RANGE",X+cW-112,bottom,59,22,nil,activeMacro.link)==1 then later(function() R.mapParam(s,b,s.macro) end) end
        if shown and key("X",X+cW-47,bottom,28,22,nil,activeMacro.link)==1 then later(function() R.removeTarget(s,i) end) end
        if shown and key((b.curve or "linear"):upper(),X+cW-91,top,72,21,"normal",activeMacro.link)==1 then
          b.curve=({linear="slow",slow="fast",fast="smooth",smooth="linear"})[b.curve or "linear"]
          R.selectTarget(s,i);R.persist(s)
        end
        if left and hot then
          R.selectTarget(s,i)
          R.editor(s,n)
        end
      end
      if #list>0 then
        local info=activeMacro.link and "REAPER link   /   Automate on outer container" or
          root.kids[1].trim and "Direct   /   LINK for linear VST targets" or "Direct   /   LINK needs MIX+ on root rack"
        if contextNode and (s.macroTarget<lo or s.macroTarget>hi) then info=contextNode.path end
        txt(info,X+12,B-28,cW-134,25,14,dim)
        if key("MAP",X+cW-116,B-27,52,22,"normal",not contextNode)==1 then switchView("map",contextNode) end
        if key("MIX",X+cW-61,B-27,50,22,"normal",not contextNode)==1 then switchView("mix",contextNode) end
      end
    end
    front(Z,Cw);caption("PINNED",Z+10,body,78,gold)
    if key("MIX",right-66,body+5,56,24,"normal")==1 then switchView("mix",contextNode) end
    if #pins==0 then txt("No pinned parameters",Z+10,y,Cw-20,B-y,15,dim,.5) end
    lo,hi=window("links",#pins,max(1,(B-y-7)//51),Z+2,y,Cw-4,B-y-7)
    for i=lo,hi do
      local b=pins[i];local cy=y+(i-lo)*51
      local mapped=R.mapping(activeMacro,b)
      local linked=R.owner(s,b)
      local locked=activeMacro.link or linked
      local hint=locked and "UNLINK NATIVE MACRO FIRST" or mapped and "EDIT RANGE / "..activeMacro.name or "MAP TO "..activeMacro.name
      local hot=fullyShown(cy,48) and hit(Z+7,cy,Cw-21,48,hint) and not locked
      rect(Z+7,cy,Cw-21,48,rail)
      focus.rowTint(Z+7,cy,Cw-21,48,mapped and mapped==contextTarget,hot)
      txt(s.nodes[b.id].parent.name.."  /  "..s.nodes[b.id].name,Z+14,cy,Cw-34,22,13,dim)
      local cw=(linked or mapped) and 39 or 26
      txt(b.name,Z+14,cy+20,Cw-43-cw,26,15,locked and dim or ink,0,true)
      pointPin(b,Z+7,cy,Cw-21,48)
      chip(linked and "LINK" or mapped and "EDIT" or "+",right-22-cw,cy+23,cw,locked and dim or aqua,hot)
      if left and hot then later(function() R.mapParam(s,b,s.macro) end) end
    end
  end
  self.rackNext=nil
  focus.backdrop(260,W,B-252)
  focus.pane(10,260,W-20,35)
  if self.singlePage then
    focus.singleNav(self,"FX RACK")
    if self.activeRack~=s then return end
  end
  if focus.backKey(self,navX,R.parent(s)) then
    s.learn=nil
    R.back(s)
    return
  end
  local editor=not s.pick
  if s.pick then browser(s.pick)
  else
    header()
    if s.viewW~=W or s.viewH~=H then
      s.viewW,s.viewH,s.reveal=W,H,true
    end
    if macro then macros()
    else
      if map then mapView() else mixView() end
      inspector()
    end
  end
  if fit.navPart and limit>0 then
    local p=fit.parts[#fit.parts]
    local top,h=p[2],p[4]
    local thumb=floor(h*h/(h+limit))
    local at=top-Y
    if not self.down then s.viewGrab=nil end
    if edgeScroll then
      -- While the grip is down the user still needs to reach the lower
      -- lanes. Never commit an edge scroll as a drop on an unnamed row.
      drop,blocked=nil,nil
      if held("page",edgeScroll,.17) then
        s.viewY=clamp(at+edgeScroll*36,0,limit)
      end
    elseif not s.drag then
      if left and hit(W-10,top,10,h) then s.viewGrab=true end
      if s.viewGrab then
        s.viewY=clamp(floor((my-top-thumb/2)*limit/(h-thumb)+.5),0,limit)
      elseif wheel~=0 and my>=260 and not wheelUsed and not self.shift then
        s.viewY=clamp(at+wheel*48,0,limit)
      end
    end
    focus.scroll(W-9,top,8,h,top+floor(at*(h-thumb)/limit),thumb,s.viewGrab and rose)
  end
  local d=s.drag
  if d and (d.id or d.target) then d.zone=zone end
  -- A fader uses the same temporary title slot as a placement gesture.
  -- Read back the host's value so stepped controls keep their real units.
  local trimming=d and d.span and self.down and not d.failed
  if trimming then
    local owner=d.bind and s.nodes[d.bind.id]
    local lane=owner and (owner.kind=="trim" and owner.parent or owner)
    local title=d.axis and lane and lane.name or d.label
    local tag=d.macro and "MACRO" or d.axis=="level" and (parallel and "LEVEL" or "WET")
      or d.axis=="gain" and "GAIN" or d.axis=="pan" and "PAN" or "EDIT"
    local current=parameterText(d)
    local values=d.initial==current and current or d.initial.." > "..current
    if d.axis=="gain" then values=values.." DB" end
    dragInfo={self.shift and "FINE" or tag,title,values}
    s.message=title.."  "..current
    s.untilTime=now+.08
  end
  if d and d.id and d.moved and self.down then
    d.preview,d.previewCopy=drop,d.copy or s.copy
    local verb=d.previewCopy and "COPY" or "MOVE"
    local dest=drop and s.nodes[drop.pid or drop.group]
    if dest then
      -- Branch labels can be identical. Keep the row number and placement
      -- outside the ellipsized name, also when dragging across levels.
      local index=dropIndex(s,d,dest)
      local tail,warning
      if drop.group then
        if not map then index=fmt("FX %02d",dest.pos) end
        tail=#dest.kids>1 and "CHOOSE" or "INTO"
      else
        local shift=d.parent==dest.id and not d.previewCopy and d.slot<drop.pos
        warning=reading(dest).code
        tail=warning or fmt("FX %02d",drop.pos-(shift and 1 or 0))
      end
      dragInfo={verb.." > "..index,dest.name,tail,warning}
      s.message=dragInfo[1].."  "..dest.name.." / "..tail
      self.hover=dragInfo[1].."  "..dest.path.." / "..tail
    else
      s.message=(blocked or "Chain or gap").."   /   Esc cancels"
      self.hover=s.message
    end
    s.untilTime=now+.1
  end
  if d and d.target and self.down then
    d.previewTo=drop and drop.to
    local fx=s.nodes[d.target.id]
    local name=(fx and fx.name.." / " or "")..d.target.name
    local dest=not drop and "CANCEL" or drop.to==d.index and "NO MOVE" or fmt("TO %02d",drop.to)
    dragInfo={fmt("MOVE %02d",d.index),name,dest,not drop}
    s.message,s.untilTime=name.."  "..dest,now+.08
    self.hover="REORDER"
  end
  if d and not self.down then
    R.endDrag(s)
    if d.target and drop and drop.to and d.index~=drop.to then
      if d.version~=r.GetProjectStateChangeCount(0) then R.note(s,"Project changed / drag again")
      elseif d.previewTo~=drop.to then R.note(s,"Drop cancelled")
      elseif R.targetEdit(s,d.macroIndex,d.target,drop.to) then s.dragHome=nil end
    elseif d.id and d.moved then
      -- A viewport or tree can scroll between the last hover and button
      -- release. Only commit the exact branch or gap visible to the user.
      local shown=d.preview
      if drop and shown and shown.group==drop.group and shown.pid==drop.pid and shown.pos==drop.pos then
        finishDrop(d)
      elseif drop then R.note(s,"Drop cancelled")
      elseif blocked then R.note(s,blocked) end
    end
  end
  if R.pendingSolo and R.pendingSolo.s.tr==s.tr then
    s.message="SOLO / restore pending"
    s.untilTime=now+.08
  elseif s.monitor then
    -- The lit key already identifies the mode. Keep the exit gesture intact
    -- in the narrow title slot of a side docker.
    s.message=s.monitor.hold and "Release to restore" or "Esc to restore"
    s.untilTime=now+.08
  end
  -- Keep feedback in the navigation row. In a wide dock the track name
  -- fits beside a notice and the search field stays visible and usable.
  local notice=editor and s.untilTime and now<s.untilTime and not self.search
  local dragging=trimming or d and d.target and self.down or moving and moving.moved and self.down
  local x,y=navX+103,263
  if editor and (not notice or not stacked and not dragging) then
    local nested=rack~=root
    local name=stacked and nested and rack.path or self:trackLabel(s.tr)
    local width=stacked and W-x-223 or (nested or notice) and 182 or W-x-35
    rect(x,270,4,15,get_track_color_rgb(s.tr) or rose)
    txt(fmt(stacked and "%02d  %s" or "%02d   %s",get_tr_num(s.tr,"IP_TRACKNUMBER",0),name),x+12,y,width,29,stacked and W<520 and 14 or 16,ink,0,true)
    x=x+202
    if nested and not stacked and not notice then txt("/   "..rack.path,x,y,W-x-23,29,15,dim) end
  end
  if notice then
    local width=W-x-(stacked and not dragging and 206 or 15)
    if dragging and stacked then
      for i=#self.rackText,1,-1 do
        local a=self.rackText[i]
        if a[3]>=y-1 and a[3]<y+30 and a[2]>=x and a[2]<x+width then table.remove(self.rackText,i) end
      end
    end
    rect(x,y,width,30,deep)
    local lit=dragging and glass.enabled
    local cue=lit and night.gold or gold
    if lit then focus.display(x,y,width,30,"strip") end
    if dragInfo then
      local lead=trimming and 60 or #dragInfo[1]>12 and 140 or #dragInfo[1]>9 and 125 or 96
      local tail=trimming and min(205,width//2) or dragInfo[4] and 91 or 75
      -- Short numeric target positions can lend room to the parameter
      -- name. Keep the larger slot for NO MOVE and three-digit indices.
      if d.target and stacked then
        if d.index<100 then lead=76 end
        if drop and drop.to~=d.index and drop.to<100 then tail=54 end
      end
      focus.label(self,dragInfo[1],x+6,y,lead,30,14,cue,0,true,"lcd")
      txt(dragInfo[2],x+lead+10,y,width-lead-tail-20,30,15,lit and night.frost or ink,0,true)
      focus.label(self,dragInfo[3],x+width-tail-6,y,tail,30,14,dragInfo[4] and cue or lit and MINT or aqua,1,true,"lcd")
    else txt(s.message,x+4,y,width-8,30,stacked and 13 or 15,cue,.5,true) end
  end
  if action then action() end
end
