-- Effect chain page. Each key is split into three explicit gestures:
-- grip (drag to reorder or copy), name (toggle the plug-in window) and the
-- status lamp (toggle bypass). Existing right-click bypass and Shift-click
-- favorites are preserved. GUIDs identify the targeted instance on every hit.
local function tone(style,hot)
  local a=colors[style or "normal"]
  if night.on and a==colors.light then a={night.key,night.edge,night.edge,night.shade,night.frost}
  elseif night.on and a==colors.gold then a={YELLOW,YELLOW_D,YELLOW_L,YELLOW_D,DEEP}
  elseif hot and (not style or style=="normal") then a=colors.indigo end
  return a
end

local HANDLE_W,STATUS_W=11,16

local function draw(self,state,ctx)
  local x,w,tr=ctx.x,ctx.w,ctx.tr
  if not tr then px_c("SELECT A TRACK",x+floor(w/2),215,1,ICE);return end
  local count=r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  local per=w>=370 and 4 or 3
  local last=max(0,math.ceil(count/per)-1)
  state.page=clamp(state.page,0,last)
  if count==0 then px_c("NO FX  /  OPEN CHAIN TO ADD",x+floor(w/2),202,1,ICE) end
  local cargo=self.cargo
  local dragging=cargo and cargo.moved
  local function gridGap()
    if not dragging or not tr then return nil end
    if not (cargo.kind=="ADD FX" or (cargo.kind=="MOVE FX" and cargo.src==tr)) then return nil end
    if self.y<194 or self.y>=218 or self.x<x or self.x>=x+w then return nil end
    for j=1,per do
      local bx,bw=cell(x,w+3,j,per)
      local i=state.page*per+j-1
      if self.x<bx+bw then
        if i>=count then return count end
        return self.x<bx+floor(bw/2) and i or i+1
      end
    end
    return count
  end
  local gap=gridGap()
  if gap then
    gap=clamp(gap,0,count)
    self:fxSetAt(tr,gap)
    self.hover=self:fxGapText(tr,gap)
  end
  for j=1,per do
    local i=state.page*per+j-1
    if i>=count then break end
    local bx,bw=cell(x,w+3,j,per)
    local _,s=r.TrackFX_GetFXName(tr,i,"")
    local off=r.TrackFX_GetOffline and r.TrackFX_GetOffline(tr,i)
    local enabled=r.TrackFX_GetEnabled and r.TrackFX_GetEnabled(tr,i)
    local guid=self:fxGUID(tr,i)
    local txt=s:gsub("^[%w ]+: *",""):gsub(" %([^()]+%)$","")
    local starred=false
    for _,v in ipairs(self.fxStars) do if v==s then starred=true end end
    local label=off and "OFFLINE" or (starred and "* " or "")..txt
    local style=off and "dim" or enabled and "mint" or "normal"
    local tip=off and "FX OFFLINE" or enabled and "NAME: OPEN / STATUS: BYPASS / GRIP: REORDER" or
      "NAME: OPEN / STATUS: ENABLE / GRIP: REORDER"
    local k=self:key(bx,194,bw,24,"",style,tip)
    local ty,mid=202,206
    local zone="name"
    if k then
      if self.x<bx+HANDLE_W then zone="handle"
      elseif self.x>=bx+bw-STATUS_W then zone="status" end
      if not off then
        self.hover=zone=="handle" and "DRAG: REORDER / OTHER TRACK: COPY" or
          zone=="status" and (enabled and "CLICK: BYPASS" or "CLICK: ENABLE") or
          "CLICK: OPEN PLUG-IN WINDOW"
      end
    end
    local a=tone(style,k~=nil)
    -- Independent drag grip.
    local draggingThis=dragging and cargo.kind=="MOVE FX" and cargo.src==tr and cargo.data==i
    local grip=(zone=="handle" and k) and (night.on and PINK or RASPBERRY) or
      draggingThis and (night.on and PINK or PLUM) or (night.on and night.soft or LAV_D)
    for row=0,2 do
      rect(bx+4,mid-5+row*4,2,2,grip)
      rect(bx+8,mid-5+row*4,2,2,grip)
    end
    self:text(label,bx+13,ty,max(0,bw-13-STATUS_W-2),a[5])
    -- Status lamp: solid = enabled, hollow = bypass, coral = offline.
    local lx=bx+bw-13
    if off then
      rect(lx,mid-4,8,8,CORAL)
      rect(lx+1,mid-3,6,2,CORAL,.45)
    elseif enabled then
      rect(lx,mid-4,8,8,night.on and MINT or TEAL)
      rect(lx+1,mid-3,6,2,WHITE,.45)
    else
      frame(lx,mid-4,8,8,night.on and night.soft or PLUM,1,2)
    end
    if k and not cargo then
      if k==2 then self:fx(tr,i,"bypass",guid)
      elseif self.shift then self:fx(tr,i,"star",guid)
      elseif zone=="handle" then self:beginDrop("MOVE FX",tr,i,label,guid)
      elseif zone=="status" then self:fx(tr,i,"bypass",guid)
      else self:fx(tr,i,"show",guid) end
    end
  end
  if gap then
    local base=state.page*per
    local visible=clamp(count-base,0,per)
    local col=night.on and PINK or RASPBERRY
    local lineX
    if visible<=0 then lineX=x+4
    elseif gap<base+visible then
      local bx=cell(x,w+3,gap-base+1,per)
      lineX=max(x,bx-2)
    elseif gap==base+visible then
      local bx,bw=cell(x,w+3,visible,per)
      lineX=bx+bw+1
    end
    if lineX then
      rect(lineX,192,2,28,col)
      rect(lineX-2,192,6,2,col)
    end
  end
  for j,v in ipairs({"<",">","CHAIN","FAV +","DRY"}) do
    local bx,bw=cell(x,w+3,j,5)
    local k=self:key(bx,222,bw,23,v,(v=="DRY" and self.dryState) and "rose" or v=="FAV +" and "gold" or "normal",
      v=="DRY" and "HOLD DRY / MAX 8 SEC" or v=="FAV +" and "FX FAVORITES" or nil,
      (j==1 and state.page==0) or (j==2 and state.page==last) or (j==5 and count==0))
    if k==1 then
      if j<=2 then state.page=clamp(state.page+(j==1 and -1 or 1),0,last)
      elseif j==3 then r.TrackFX_Show(tr,0,1)
      elseif j==4 then self:fxMenu(tr)
      else self:dry(tr) end
    end
  end
end

ui.register{
  id="FX",title="FX",order=40,hint="RIGHT: BYPASS / SHIFT: FAV",
  state=function() return {page=0} end,
  draw=draw,
}
