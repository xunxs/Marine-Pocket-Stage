-- Transient destinations inside FIND ALL. The normal transport drag handler
-- still owns the arrange ghost, edit position, lane, sync and undo.
local function chain(self,d,x,y,w,h)
  local tr=self:target()
  local title=tr and (string.format("%02d  ",get_tr_num(tr,"IP_TRACKNUMBER",0))..self:trackLabel(tr)) or "NO TARGET"
  focus.label(self,"INSERT   /   "..title,x+8,y-28,w-16,24,15,focus.primary(),0,true)
  if not tr then return end
  local count=r.TrackFX_GetCount(tr)
  -- A row represents one real insertion point (including the last gap).
  -- Browser filters, bookmarks and chain selections are left untouched.
  local rows=max(1,h//27)
  local rh=min(36,h//rows)
  if self:hit(x,y,w,h) and self.wheel~=0 then
    d.gapOffset=(d.gapOffset or 0)+(self.wheel>0 and -2 or 2)
  end
  local last=max(0,count+1-rows)
  local at=self:dragScroll("gaps",x,y,w,rows*rh,clamp(d.gapOffset or 0,0,last),last)
  d.gapOffset=at
  local body=w-focus.dragRail(x,y,w,rows*rh-2,rows,count+1,at)
  for gap=at,min(count,at+rows-1) do
    local top=y+(gap-at)*rh
    local hot=not d.nearOrigin and self:hit(x,top,w,rh)
    local name="End of chain"
    if gap<count then
      local _,fx=r.TrackFX_GetFXName(tr,gap,"")
      local item=self:chainInfo(fx or "")
      name="Before  "..(item and fxGroups.displayName(item) or fx or "")
    elseif count==0 then name="First effect" end
    rect(x,top,body,rh-2,hot and MINT or night.on and night.key or CREAM)
    focus.label(self,string.format("+ %02d",gap+1),x+6,top,48,rh-2,14,hot and DEEP or focus.accent(),0,true,"lcd")
    focus.label(self,name,x+56,top,body-62,rh-2,15,hot and DEEP or focus.primary())
    if hot then self:fxSetAt(tr,gap) end
  end
end

local function tray(self,x,y,w,h)
  local state=self:projectBasket()
  focus.label(self,"BASKET   "..state.count.." / 6",x+8,y-28,w-16,24,15,focus.primary(),0,true,"lcd")
  local cols=w>=320 and 3 or 2
  local unit=math.min(78,h//(6//cols))
  local chosen
  for i=1,6 do
    local u,bw=cell(x,w,(i-1)%cols+1,cols)
    local top=y+(i-1)//cols*unit
    local occupied=state.slots[i]
    local hot=not self.cargo.nearOrigin and self:hit(u,top,bw-4,unit-3)
    local lit=hot and not occupied
    focus.sampleSlot(u,top,bw-4,unit-3,occupied,hot,false,lit,occupied and hot)
    if occupied then
      local color=hot and PINK or ICE
      local caption=hot and "IN USE" or state.labels[i] or occupied.name
      if unit>=46 then
        focus.label(self,tostring(i),u+4,top+3,20,20,14,color,.5,true,"lcd")
        focus.miniWave(occupied.wave,u+27,top+(unit-24)//2,bw-42,unit-33,color)
        focus.label(self,caption,u+8,top+unit-27,bw-20,21,14,night.frost,0,true)
      else
        focus.label(self,i.."  "..caption,u+4,top,bw-12,unit-3,14,color,.5,true)
      end
    else
      if lit then
        focus.label(self,i.."   + KEEP",u+4,top,bw-12,unit-3,14,focus.signal(),.5,true,"key")
      else
        focus.label(self,tostring(i),u+4,top+3,20,20,14,focus.soft(),.5,true,"lcd")
        focus.label(self,"+",u+4,top,bw-12,unit-3,14,focus.soft(),.5,true,"key")
      end
    end
    if hot then chosen=occupied and 0 or i end
  end
  return chosen
end

local function draw(self,_,c)
  local d=self.cargo
  local x,y,w,h=c.x+6,320,c.w-12,c.height-76
  local audio=d.kind=="SAMPLE"
  local width=w//2-5
  local right=x+width+10
  self.rackNext=nil
  if self.right or not self:same() or d.recording or (r.GetPlayState()&4)~=0 then
    self:clearDrop()
    drag_mode=nil
    return
  end
  focus.label(self,audio and "TRACK  /  CURSOR" or "TRACK  /  APPEND",x+6,y-28,width-12,24,14,focus.primary(),0,true,"lcd")
  focus.destinations(self,x,y,width,h,audio and "INSERT AT EDIT CURSOR" or "APPEND TO TRACK")
  local slot
  if audio then slot=tray(self,right,y,width,h)
  else chain(self,d,right,y,width,h) end

  -- Ignore a small mouse wobble or a target that changed underneath the
  -- pointer between the last rendered hover and the release. External
  -- drops still go through the normal native hit test.
  local tr=self.dropRow
  local id=tr and r.GetTrackGUID(tr)
  local gap=d.fxAt and d.fxAt.anchor
  if self.down then
    d.over,d.overGap,d.overSlot=id,gap,slot
    d.keepSlot=slot
  elseif self:hit(x,y,w,h) then
    if d.nearOrigin or d.over~=id or d.overSlot~=slot or d.overGap~=gap then
      self:clearDrop()
      self:notice("DROP CANCELLED")
    elseif slot then
      self:clearDrop()
      if slot==0 then self:notice("SLOT IN USE")
      else self:keepFile(d.findRow,slot) end
    end
  end
end
ui.register{id="FIND_DROP",title="DROP",slot="embedded",draw=draw}
