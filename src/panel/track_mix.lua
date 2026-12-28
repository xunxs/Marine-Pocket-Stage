-- The channel strip owns one hardware gesture at a time, even when a dock
-- has separate transforms for the ribbon, track strip and workspace.
;(function()
local r=reaper
local span=FADER_MAX-FADER_MIN
local names={D_VOL="volume",D_PAN="pan",B_MUTE="mute",I_SOLO="solo",I_RECARM="arm"}
local function level(v) return v>0 and 20*log(v)/LN10 or -math.huge end
local function panText(v)
  local pct=floor(abs(v)*100+.5)
  return pct==0 and "C" or (v<0 and "L" or "R")..pct
end
local function dbText(v,fine)
  if v<=0 then return "-INF" end
  local db=level(v)
  if abs(db)<(fine and .005 or .05) then return fine and "0.00" or "0.0" end
  return string.format(fine and "%+.2f" or "%+.1f",db)
end
work.mixDb,work.mixPan=dbText,panText

local function mode(t)
  local m=get_tr_num(t,"I_PANMODE",0)
  if m<0 and r.GetTrackUIPan then
    local ok,_,_,actual=r.GetTrackUIPan(t)
    if ok then m=actual end
  end
  return m
end
function work:dualPan(t)
  if t and mode(t)==6 then
    return "DUAL "..panText(get_tr_num(t,"D_DUALPANL",-1)).." "..panText(get_tr_num(t,"D_DUALPANR",1))
  end
end

local function blocked(t,key)
  if key=="D_PAN" and mode(t)==6 then return "DUAL PAN / USE REAPER" end
  if key=="I_RECARM" or key=="I_SOLO" then
    return (r.GetPlayState()&4)~=0 and "RECORDING" or nil
  end
  return work:routeWriteBlocked(t)
end
local function close(a,b)
  return a==b or a and b and abs(a-b)<=1e-9*max(1,abs(a),abs(b))
end
local writer=work.writeModel
local function undo(g)
  if g.mark then
    writer.finishStripUndo(g.proj,g.mark)
    g.mark=nil
  elseif not g.history and not close(g.original,g.value) and r.Undo_OnStateChangeEx2 then
    local label=g.num<0 and "Master" or string.format("Track %02d",g.num)
    r.Undo_OnStateChangeEx2(g.proj,"MARINE - "..label.." "..names[g.key],-1,-1)
  end
end
local function start(t,key)
  if not work:same() or not work:validTrack(t) then return nil,"TRACK CHANGED" end
  local why=blocked(t,key)
  if why then return nil,why end
  local v=get_tr_num(t,key)
  if type(v)~="number" or v~=v then return nil,"CONTROL UNAVAILABLE" end
  local id=work.readModel.guid(t)
  if not id or id=="" then return nil,"TRACK CHANGED" end
  return {proj=work.proj,tr=t,key=key,id=id,num=get_tr_num(t,"IP_TRACKNUMBER",0),
          history=(key=="D_VOL" or key=="D_PAN") and writer.undoHistory(work.proj),
          panMode=key=="D_PAN" and mode(t),original=v,value=v}
end
local function owns(g)
  if work.proj~=g.proj or not work:same() or not writer.stripPending(g.proj,g.mark) then return false end
  if r.ValidatePtr and not r.ValidatePtr(g.proj,"ReaProject*") then return false end
  if r.ValidatePtr2 and not r.ValidatePtr2(g.proj,g.tr,"MediaTrack*") then return false end
  if g.history and g.history~=writer.undoHistory(g.proj) then return false end
  return g.id==work.readModel.guid(g.tr) and g.value==get_tr_num(g.tr,g.key)
end
local function finish(g)
  if g and g.mark then undo(g) end
end
local function write(g,v)
  if close(v,g.value) then return true end
  local ok=set_tr_num(g.tr,g.key,v)
  if work.proj~=g.proj or not work:same() or not work:validTrack(g.tr)
     or g.id~=work.readModel.guid(g.tr) then return false end
  local actual=get_tr_num(g.tr,g.key)
  -- A refusal can follow a real write. Only an exact match is evidence
  -- of that edit. Never cancel back over a different controller value.
  if not close(v,actual) or not ok and actual~=v then return false end
  g.value=actual
  if g.history then
    g.history=writer.undoHistory(g.proj)
    writer.stageStripUndo(g,not close(g.original,g.value))
  end
  return ok
end
function work:mixButton(t,key,v)
  if not t then return self:notice(self.lock and "PIN MISSING" or "SELECT A TRACK") end
  local g,reason=start(t,key)
  if not g then return self:notice(reason) end
  if not write(g,v) then self:notice("EDIT FAILED / CHECK "..names[key]:upper()) end
  undo(g)
  return g.value
end

-- Coalesce only notches of the same parameter. Never keep a host undo
-- block open between frames or include the next unrelated deck action.
function work:flushMixWheel()
  local g=self.mixWheel
  self.mixWheel=nil
  finish(g)
end
-- A first press on empty fader space already writes. Defer its undo only
-- while a second stationary click could turn that same edit into a reset.
function work:flushMixTap()
  local tap=self.mixTap
  self.mixTap=nil
  finish(tap)
end
function work:mixTapTick(now,ch)
  local g=self.mixTap
  local cap=GFX.mouse_cap
  if now-g.at>=.34 or ch~=0 or (GFX.mouse_wheel or 0)~=0 or (cap&2)~=0
      or (GFX.getchar(65537)&2)==0 or not self:same() or self:target()~=g.tr
      or not owns(g) or fit.parts[g.slot]~=g.part or
      (cap&1~=0 and ((cap&8)~=0 or abs(GFX.mouse_x-g.x)+abs(GFX.mouse_y-g.y)>4*fit.ratio)) then
    self:flushMixTap()
  end
end
function work:mixWheelTick(now,ch)
  local g=self.mixWheel
  if not g then return end
  -- A wheel nudge over e.g. a send can arrive before the strip's
  -- debounce interval ends. Finish the previous edit before routing it.
  local changed=(GFX.mouse_wheel or 0)~=0 and
    not inside(g.key=="D_VOL" and C_TR_VOL or C_TR_PAN,fit:mouse())
  if changed or now>=g.untilTime or ch~=0 or (GFX.mouse_cap&3)~=0 or not self:same()
     or self:target()~=g.tr or (GFX.getchar(65537)&2)==0 then self:flushMixWheel() end
end
function work:nudgeMix(t,key,cap,wheel,now)
  local g=self.mixWheel
  if g and (g.tr~=t or g.key~=key or not owns(g) or blocked(t,key)) then
    self:flushMixWheel();g=nil
  end
  if not g then
    local reason
    g,reason=start(t,key)
    if not g then return self:notice(reason) end
  end
  self.msg=nil
  local fine,fast=cap&4~=0,cap&8~=0
  local dir=(wheel>0 and 1 or -1)*max(1,floor(abs(wheel)/120+.5))
  local v=g.value
  if key=="D_VOL" then
    -- Keep the same range for the entire wheel gesture, including the
    -- return trip from an imported gain outside the visible scale.
    local first=level(g.original)
    local low=g.original>0 and first<=FADER_MIN+1e-6 and -150 or FADER_MIN
    local db=v>0 and level(v) or low
    local target=clamp(db+dir*(fine and .1 or fast and 2 or .5),low,max(FADER_MAX,first))
    v=target<=low+1e-6 and 0 or 10^(target/20)
  else
    v=clamp(v+dir*(fine and .01 or fast and .2 or .05),-1,1)
    if abs(v)<1e-7 then v=0 end
  end
  g.untilTime,g.fine=now+.34,fine
  self.mixWheel=g
  if not write(g,v) then self:flushMixWheel();self:notice("EDIT FAILED") end
end

function work:endMixDrag(reason)
  local g=self.mixDrag
  if not g then return end
  self.mixDrag,self.mixTap,drag_mode,fit.drag=nil,nil,nil,nil
  if g.reset and (reason or g.moved) then finish(g.reset);g.reset=nil end
  if not owns(g) or g.reset and not owns(g.reset) then
    finish(g.reset);finish(g)
    return self:notice("TRACK CHANGED / CHECK "..names[g.key]:upper())
  end
  local guard=blocked(g.tr,g.key)
  if guard then reason=guard end
  if reason then
    if not close(g.original,g.value) then
      -- Restore only our own last value. If write automation has taken
      -- control, retain an undo point instead of writing into the pass.
      if guard or not write(g,g.original) then
        undo(g)
        return self:notice("CHECK "..names[g.key]:upper().." / "..(guard or "RESTORE FAILED"))
      end
    end
    return self:notice(reason)
  end
  if not g.moved and not g.fine then
    if g.reset then
      g.original,g.mark=g.reset.original,g.reset.mark
      if not write(g,g.key=="D_VOL" and 1 or 0) then self:notice("RESET FAILED") end
    else self.mixTap=g;return end
  end
  undo(g)
end
function work:interruptMix()
  self:flushMixWheel()
  self:flushMixTap()
  self:endMixDrag("CANCELLED")
end

local function adjust(g,n)
  -- Preserve imported gains outside the visible scale until the user
  -- returns to it. The zero dB marker uses the same span as the drawing.
  g.pos=clamp(n,min(0,g.start),max(1,g.start))
  local v
  if g.key=="D_VOL" then
    local db=FADER_MIN+span*g.pos
    if abs(db)<=(g.fine and .025 or span/g.width) then v=1
    elseif g.pos<=0 and g.start>=0 then v=0
    else v=10^(db/20) end
  else
    v=g.pos*2-1
    if abs(v)<(g.fine and .004 or .06) then v=0 end
  end
  if not write(g,v) then work:endMixDrag("EDIT FAILED") end
end
function work:beginMixDrag(t,key,b,mx,shift,now)
  local g,why=start(t,key)
  local part=fit.parts[fit.hover]
  local tap=self.mixTap
  if not g then self:flushMixTap();return self:notice(why) end
  if not part then self:flushMixTap();return end
  local vol=key=="D_VOL"
  local startX=vol and b.x+3 or b.x
  local width=vol and b.w-6 or b.w
  g.part,g.slot,g.focused=part,fit.hover,(GFX.getchar(65537)&2)~=0
  g.x,g.y,g.at,g.fine=GFX.mouse_x,GFX.mouse_y,now,shift
  g.width,g.lastX=width*part[7]/part[3],g.x
  g.start=vol and (g.value>0 and (level(g.value)-FADER_MIN)/span or 0) or (g.value+1)*.5
  g.pos=g.start
  if tap and not shift and tap.tr==t and tap.id==g.id and tap.key==key and tap.part==part and
      owns(tap) and now-tap.at<.34 and abs(g.x-tap.x)+abs(g.y-tap.y)<=4*fit.ratio then
    g.reset,self.mixTap=tap,nil
  elseif tap then
    self:flushMixTap()
    g.history=writer.undoHistory(g.proj)
  end
  self.mixDrag,self.msg,self.hover=g,nil,nil
  drag_mode=vol and "vol" or "pan"
  -- The pan key has no moving thumb. Its label is the relative grip.
  local thumb=vol and clamp(floor(width*g.start+.5),2,width-1) or width*.5
  if not g.reset and not shift and abs(mx-startX-thumb)>4+part[3]/part[7] then
    adjust(g,(mx-startX)/width)
  end
end
function work:mixTick(tr)
  local g=self.mixDrag
  if not g then return end
  local cap=fit:buttons()
  local x,y=GFX.mouse_x,GFX.mouse_y
  if not owns(g) or g.reset and not owns(g.reset) or self.proj~=g.proj or tr~=g.tr then
    return self:endMixDrag("TRACK CHANGED")
  end
  if g.panMode and g.panMode~=mode(tr) then return self:endMixDrag("PAN MODE CHANGED") end
  if blocked(g.tr,g.key) or fit.parts[g.slot]~=g.part or cap&2~=0 or
     x<0 or x>=GFX.w or y<0 or y>=GFX.h or g.focused and GFX.getchar(65537)&2==0 then
    return self:endMixDrag("CANCELLED")
  end
  -- The mouse-up frame can be the first to show movement. Use the
  -- precision from the last held frame if Shift lifted with the button.
  local held=cap&1~=0
  if held and g.fine~=(cap&8~=0) then
    g.pos=g.key=="D_VOL" and (g.value>0 and (level(g.value)-FADER_MIN)/span or 0) or (g.value+1)*.5
    g.fine=cap&8~=0
  end
  if abs(x-g.x)>=2*fit.ratio or abs(y-g.y)>=3*fit.ratio then g.moved=true end
  if g.reset and (g.moved or g.fine) then
    finish(g.reset)
    g.reset,g.history=nil,writer.undoHistory(g.proj)
  end
  if g.moved and x~=g.lastX then
    local delta=x-g.lastX
    g.lastX=x
    adjust(g,g.pos+delta/g.width*(g.fine and .1 or 1))
  end
  if not held then self:endMixDrag() end
end
function work:mixHint()
  -- The page header already carries the destination and both values.
  -- Keep the clock's tiny hint actionable instead of clipping a tooltip.
  local d=self.activeRack and self.activeRack.drag
  if self.routingDrag or d and d.span and not d.failed then
    return (GFX.mouse_cap&8)~=0 and "ESC CANCEL" or "SHIFT FINE"
  end
  local g=self.mixDrag or self.mixWheel
  if not g then return end
  local vol=g.key=="D_VOL"
  local v=vol and dbText(g.value,g.fine).." DB" or panText(g.value)
  local label=g.fine and "FINE " or vol and "VOL " or "PAN "
  return label..v
end
-- The ENV key is idle during a fader capture. Reuse its space for the
-- starting value, leaving the track name, PIN and meters visible throughout.
function work:mixReadout(x,y,width)
  self:clearTouchTip()
  local g=self.mixDrag
  local vol=g.key=="D_VOL"
  local before=vol and dbText(g.original) or panText(g.original)
  local after=vol and dbText(g.value,g.fine) or panText(g.value)
  local w=min(width,172)
  x=x+width-w
  local room=w-4
  if fit.legends then
    local left,right=fit:point(x+2,y),fit:point(x+w-2,y)
    room=floor((right-left)/fit.ratio)
  end
  local pair=before.." > "..after
  if px_w(pair,1)>room then pair=before..">"..after end
  local line=px_w(pair,1)<=room and pair or after
  local ink=vol and g.value>1.006 and PINK or MINT
  rect(x+1,y+1,w-2,19,LCDBG)
  glass:readout(x+1,y+1,w-2,19)
  frame(x,y,w,21,night.on and night.edge or BORDER_LAV)
  if not fit:letter(line,x+2,y,w-4,21,11,ink) then
    px_c(line,x+w//2,y+7,1,ink)
  end
end
end)()
