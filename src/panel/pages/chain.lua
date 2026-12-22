local function status(tr,i)
  return r.TrackFX_GetOffline(tr,i) and "OFFLINE" or r.TrackFX_GetEnabled(tr,i) and "ON" or "BYPASS"
end

local function hit(self,_,tr,index,label,wide)
  if wide then self:beginDrop("COPY FX",tr,index,label)
  else self:fx(tr,index,"show") end
end

local function draw(self,state,c)
  local tr=c.tr
  local count=tr and r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  c.query,c.searchTitle,c.searchTip=state.query,"FIND IN CHAIN","输入效果链中的插件名"
  local n,indices=c:filtered(state,count,function(i,needle)
    if state.mode and state.mode~=status(tr,i) then return false end
    if needle=="" then return true end
    local _,name=r.TrackFX_GetFXName(tr,i,"")
    return true,name
  end)
  if not c:begin(n) then return end
  if c.wide then
    if c:filterChip("STATE","mode",min(99,c.room),"FILTER STATUS","全部插件 / ALL FX",
                    {"ON","BYPASS","OFFLINE"}) then return end
    if tr then self:text(self:trackLabel(tr),c.cx+5,293,c.room-(c.cx-c.x)-4,c.dim) end
  end
  if n==0 then return c:empty(indices and "NO MATCHES" or tr and "NO FX ON TRACK" or "SELECT A TRACK") end
  for i=c.at,c.finish do
    local real=indices and indices[i+1] or i
    local _,name=r.TrackFX_GetFXName(tr,real,"")
    local value=status(tr,real)
    local color=value=="OFFLINE" and CORAL or value=="ON" and c.accent or (night.on and YELLOW or PLUM)
    local hot,cy=c:row(i,c.wide and "CLICK: OPEN / DRAG: COPY" or "OPEN / HIDE FX")
    c:label(cy,string.format("%02d",real+1),name or "",color,value)
    if hot and self.left and self:same() then ui.hit(self,"CHAIN",tr,real,name or "",c.wide) end
  end
end

ui.register{id="CHAIN",title="FX CHAIN",slot="embedded",state=function() return {query=""} end,draw=draw,hit=hit}
