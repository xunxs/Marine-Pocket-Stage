local function hit(self,_,c,object,label,action)
  if action=="add" then self:insertFromLibrary(c.tr,object)
  elseif action=="drag" then self:beginDrop("ADD FX",nil,object,label)
  elseif action=="star" then
    self:fxStar(object)
    self:filterFX(self.fxQuery)
    self.offsets[2]=c.at
  end
end

local function draw(self,_,c)
  if self.starKey~=table.concat(self.fxStars,"\t") then
    local at=self.offsets[2]
    self:filterFX(self.fxQuery)
    self.offsets[2]=at
  end
  local n=#self.fxResults
  if not c:begin(n) then return end
  local room=c.room
  local bw=min(90,floor((room-53)*.44))
  local key=c:chip("FORMAT",self.format,bw,"FILTER FORMAT")
  if key then self:libraryFilter("format",key==2);return end
  key=c:chip("MAKER",self.maker,min(171,room-bw-53),"FILTER MAKER")
  if key then self:libraryFilter("maker",key==2);return end
  if self:key(c.cx,286,45,19,"FAV",self.starOnly and "gold" or "light","FAVORITES / RIGHT CLICK A ROW TO STAR")==1 then
    self.starOnly=not self.starOnly;self:filterFX(self.fxQuery);return
  end

  if n==0 then return c:empty("NO MATCHES") end
  for i=c.at,c.finish do
    local object=self.fxResults[i+1]
    local item=self.fxLookup[object]
    local group=item.format.."\t"..item.maker
    local color=self.fxStarred[object] and (night.on and YELLOW or RASPBERRY) or item.inst and c.accents[1] or c.accent
    local active=self.rackWide and self.fxPick==i+1
    local hot,cy=c:row(i,"DRAG TO TRACK / RIGHT: FAVORITE",active,group)
    c:label(cy,item.format,item.name,color)
    if self:key(c.right-58,cy-6,50,19,"+ ADD",hot and "mint" or "light","ADD TO CURRENT TRACK",not c.tr or (r.GetPlayState()&4)~=0)==1 then
      ui.hit(self,"LIBRARY",c,object,item.name,"add")
    elseif hot and self.left and self.x<c.right-58 then
      ui.hit(self,"LIBRARY",c,object,item.name,"drag")
    elseif hot and self.right and self.x<c.right-58 and not self.cargo then
      ui.hit(self,"LIBRARY",c,object,item.name,"star");return
    end
  end
end

ui.register{id="LIBRARY",title="FX LIBRARY",slot="embedded",draw=draw,hit=hit}
