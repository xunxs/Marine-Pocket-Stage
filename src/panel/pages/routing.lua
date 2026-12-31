-- Compact routing list and the expanded mixer for ordinary sends. Sends are
-- addressed by their exact send index, never by destination name: a source
-- may feed the same destination track more than once. Receives and hardware
-- outputs stay read-only until their write rules are specified separately.
local channels,pairName=work.readModel.channels,work.readModel.pairName

local function readChannels(tr,kind,idx)
  local a=r.GetTrackSendInfo_Value(tr,kind,idx,"I_SRCCHAN")
  local b=r.GetTrackSendInfo_Value(tr,kind,idx,"I_DSTCHAN")
  return math.tointeger(a),math.tointeger(b)
end

local function channelRange(first,width)
  if width==1 then return tostring(first) end
  if width==2 then return pairName(first-1) end
  return first.."-"..(first+width-1)
end

-- The channel flags describe a directed audio mapping, even on a receive.
-- Reserve the short SC label for a stereo main feed to a stereo aux pair.
local function channelMap(a,b)
  if not a or not b or a==0 and b==0 then return end
  if a<0 then return {text="NO AUDIO"} end
  local src,n,dst,m=channels(a,b)
  local from,to=channelRange(src,n),channelRange(dst,m)
  local stereo=n==2 and m==2 and dst>=3
  local aux=stereo and dst%2==1
  return {from=from,to=to,src=src-1,dst=dst-1,aux=aux,split=stereo and not aux,
    text=aux and src==1 and ("SC "..to) or (from.." > "..to)}
end

local function jumpHint(self,map,kind)
  local jump=self.lock and "UNPIN TO SWITCH" or kind==-1 and "GO TO SOURCE" or "GO TO TARGET"
  if not map then return jump end
  -- A narrow title can only show the first phrase. Say where the click
  -- goes before explaining the channel pair and the receiving FX pins.
  if not map.from then return jump.." / "..map.text end
  local hint=jump.." / SRC "..map.from.." > DST "..map.to
  if not (map.aux or map.split) then return hint end
  local check=map.aux and "FX RACK / RIGHT-CLICK FX NAME" or "CHECK PINS IN REAPER"
  return hint..(kind==-1 and " / THIS TRACK " or " / ")..check
end

local function route(self,tr,i,ns,nr)
  local kind=i<ns and 0 or i<ns+nr and -1 or 1
  local idx=i-(kind==0 and 0 or kind==-1 and ns or ns+nr)
  local dest=kind~=1 and r.GetTrackSendInfo_Value(tr,kind,idx,kind==0 and "P_DESTTRACK" or "P_SRCTRACK")
  local tag=kind==0 and "TO" or kind==-1 and "IN" or "HW"
  local label=dest and self:trackLabel(dest) or ("HARDWARE SEND "..(idx+1))
  local name,number=label
  if dest and self.singlePage then
    number=string.format("%02d",floor(get_tr_num(dest,"IP_TRACKNUMBER",0)))
    label=number.."  "..name
  end
  if kind==1 and r.GetTrackSendName then
    local ok,s=r.GetTrackSendName(tr,idx)
    if ok and s and s~="" then label,name=s,s end
  end
  local from,to
  if kind~=1 then from,to=readChannels(tr,kind,idx) end
  local map=kind~=1 and channelMap(from,to)
  if map then label=label.."  "..map.text end
  local mute=r.GetTrackSendInfo_Value(tr,kind,idx,"B_MUTE")==1
  return tag,label,mute,dest,kind,idx,map,name,number,from,to
end

local function hit(self,_,target)
  if not self.lock and self:validTrack(target) then self:jumpTrack(tostring(floor(get_tr_num(target,"IP_TRACKNUMBER",0))))
  else self:notice("UNPIN TO SWITCH") end
end

local function draw(self,state,c)
  local tr=c.tr
  local ns=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,0) or 0
  local nr=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,-1) or 0
  local nh=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,1) or 0
  c.query,c.searchTitle,c.searchTip=state.query,"FIND ROUTE","输入源轨、目标轨或输出名"
  local n,indices=c:filtered(state,ns+nr+nh,function(i)
    local tag,label,mute=route(self,tr,i,ns,nr)
    return (not state.kind or state.kind==tag) and
           (not state.mode or state.mode==(mute and "MUTED" or "ACTIVE")),label
  end)
  if self.point then self.point:scroll(c,indices,ns) end
  if not c:begin(n) then return end
  if c.wide then
    local bw=min(94,floor(c.room*.46))
    if c:filterChip("ROUTES","kind",bw,"SEND / RECEIVE / HARDWARE","所有路由 / ALL ROUTES",
                    {"TO","IN","HW"},{"发送 / SEND","接收 / RECEIVE","硬件输出 / HARDWARE"}) then return end
    if c:filterChip("STATE","mode",min(99,c.room-bw-4),"FILTER STATUS","所有状态 / ALL STATES",
                    {"ACTIVE","MUTED"}) then return end
  end
  if n==0 then return c:empty(indices and "NO MATCHES" or tr and "NO SENDS OR RECEIVES" or "SELECT A TRACK") end
  for i=c.at,c.finish do
    local real=indices and indices[i+1] or i
    local index,label,mute,target,kind,idx,map,_,_,from,to=route(self,tr,real,ns,nr)
    local value=mute and "MUTE" or db(r.GetTrackSendInfo_Value(tr,kind,idx,"D_VOL"))
    local color=mute and CORAL or kind==0 and c.accents[2] or kind==-1 and c.accents[1] or c.accent
    local hot,cy,y=c:row(i,c.wide and target and jumpHint(self,map,kind),nil,index)
    if self.point then self.point:route(c.x+3,y,c.right-c.x-6,c.rowH,tr,kind,idx,target,from,to) end
    c:label(cy,index,label,color,value)
    if hot and self.left and self:same() then ui.hit(self,"ROUTING",target) end
  end
end

-- Expanded ROUTING ---------------------------------------------------------
local button,label=focus.button,focus.label
local primary,soft,accent=focus.primary,focus.soft,focus.accent
local WRITE_MODES={[2]=true,[3]=true,[4]=true}
local MODE_W,MUTE_W,VOL_W,PAN_W,GAP=62,44,126,86,6
local VOL_BAR,PAN_BAR=78,56
local WHEEL_VOL_DB,WHEEL_PAN=0.5,0.05

local function trimmed(v) return (tostring(v or ""):match("^%s*(.-)%s*$")) end
local modeName=work.readModel.modeName
local function dbText(vol)
  if not vol or vol<=0.00001 then return "-INF" end
  local db=amp_to_db(vol)
  return string.format("%+.1f",abs(db)<.05 and 0 or db)
end
local function panText(pan)
  pan=pan or 0
  local pct=floor(abs(pan)*100+.5)
  if pct<1 then return "C" end
  return (pan<0 and "L" or "R")..pct
end
local trackGuid=work.readModel.guidOf
local writer=work.writeModel
local function blocked(tr,idx,dest)
  local why=work.readModel.routeWriteBlocked(tr) or work.readModel.routeWriteBlocked(dest)
  if why then return why end
  if r.GetGlobalAutomationOverride and r.GetGlobalAutomationOverride()>=0 then return end
  if WRITE_MODES[r.GetTrackSendInfo_Value(tr,0,idx,"I_AUTOMODE")] then return "AUTOMATION WRITE" end
end

local function recordUndo(desc)
  if r.Undo_OnStateChangeEx2 then r.Undo_OnStateChangeEx2(0,"MARINE - "..desc,-1,-1) end
end

-- A menu or a recently created row also tracks its visible controls.
-- Long fader gestures additionally use the host's envelope identity.
local function sameValue(a,b)
  return type(a)=="number" and type(b)=="number" and abs(a-b)<=max(1e-9,abs(b)*1e-7)
end

local function sendIdentity(tr,idx,key)
  if not tr or not r.GetTrackNumSends or not r.GetTrackSendInfo_Value then return end
  local n=r.GetTrackNumSends(tr,0)
  if idx<0 or idx>=n then return end
  local dest=r.GetTrackSendInfo_Value(tr,0,idx,"P_DESTTRACK")
  if not dest then return end
  local finger={}
  for _,k in ipairs({"I_SRCCHAN","I_DSTCHAN","I_MIDIFLAGS","I_SLOT_HINT",
      "I_SENDMODE","B_MUTE","B_MONO","B_PHASE","D_PANLAW","D_VOL","D_PAN"}) do
    if k~=key and (key or k~="D_VOL" and k~="D_PAN") then
      finger[k]=r.GetTrackSendInfo_Value(tr,0,idx,k)
    end
  end
  local value=key and r.GetTrackSendInfo_Value(tr,0,idx,key)
  if key and not sameValue(value,value) then return end
  return {tr=tr,trId=trackGuid(tr),idx=idx,dest=dest,destId=trackGuid(dest),
    count=n,finger=finger,key=key,value=value,original=value}
end

local function sameSend(g,idx,readingBack)
  if r.GetTrackSendInfo_Value(g.tr,0,idx,"P_DESTTRACK")~=g.dest then return false end
  for k,v in pairs(g.finger) do
    if r.GetTrackSendInfo_Value(g.tr,0,idx,k)~=v then return false end
  end
  return readingBack or not g.key or sameValue(r.GetTrackSendInfo_Value(g.tr,0,idx,g.key),g.value)
end

local function identitySame(self,g,readingBack)
  if g.id and not writer.sendPending(g) then return false,"SEND CHANGED" end
  if not self:same() or g.proj~=self.proj then return false,"PROJECT CHANGED" end
  if not self:validTrack(g.tr) or g.trId and trackGuid(g.tr)~=g.trId then return false,"TRACK CHANGED" end
  if not self:validTrack(g.dest) or g.destId and trackGuid(g.dest)~=g.destId then return false,"TRACK CHANGED" end
  if g.id then
    local id,value=writer.sendState(g.proj,g.tr,g.idx,g.key)
    if id~=g.id or not readingBack and value~=g.value then return false,"SEND CHANGED" end
    return true
  end
  if not r.GetTrackNumSends or r.GetTrackNumSends(g.tr,0)~=g.count then return false,"SEND CHANGED" end
  if g.idx<0 or g.idx>=g.count then return false,"SEND CHANGED" end
  if not sameSend(g,g.idx,readingBack) then return false,"SEND CHANGED" end
  if g.recentId then
    local vol=writer.sendEnvelope(g.proj,g.tr,0,g.idx,"D_VOL")
    local pan=writer.sendEnvelope(g.proj,g.tr,0,g.idx,"D_PAN")
    if not vol or not pan or vol..pan~=g.recentId then return false,"SEND CHANGED" end
  end
  return true
end

local function writeBlock(tr,idx,dest)
  if not r.SetTrackSendInfo_Value then return "SEND EDIT UNAVAILABLE" end
  dest=dest or r.GetTrackSendInfo_Value(tr,0,idx,"P_DESTTRACK")
  if not work:validTrack(dest) then return "TRACK CHANGED" end
  return blocked(tr,idx,dest)
end

local function canWrite(self,tr,idx,dest)
  if not self:same() then return false,"PROJECT CHANGED" end
  if not self:validTrack(tr) or not self:validTrack(dest) or self:target()~=tr then return false,"TRACK CHANGED" end
  if not r.GetTrackNumSends or not r.GetTrackSendInfo_Value or not r.SetTrackSendInfo_Value then
    return false,"SEND EDIT UNAVAILABLE"
  end
  local n=r.GetTrackNumSends(tr,0)
  if idx<0 or idx>=n or r.GetTrackSendInfo_Value(tr,0,idx,"P_DESTTRACK")~=dest then
    return false,"SEND CHANGED"
  end
  local reason=writeBlock(tr,idx,dest)
  return not reason,reason
end

local function editTarget(self,tr,idx,dest,key)
  local ok,why=canWrite(self,tr,idx,dest)
  if not ok then return nil,why end
  if key=="D_VOL" or key=="D_PAN" then
    local id,value=writer.sendState(self.proj,tr,idx,key)
    if not id then return nil,"CHECK SEND" end
    return {proj=self.proj,tr=tr,idx=idx,dest=dest,key=key,id=id,original=value,value=value}
  end
  local g=sendIdentity(tr,idx,key)
  if not g or g.dest~=dest then return nil,"SEND CHANGED" end
  g.proj=self.proj
  return g
end

local function finishGesture(self,g,msg)
  self.routingDrag,self.rackNext=nil,nil
  if g.mark then writer.finishSendUndo(g.proj,g.mark) end
  if msg then self:notice(msg) end
end

-- A fader can round the request. Remember the exact readback and never
-- replay the request on an idle frame or over a subsequent owner's value.
local function setValue(self,g,value)
  if value==g.value then return true end
  if not r.SetTrackSendInfo_Value then return false end
  local ok,written=pcall(r.SetTrackSendInfo_Value,g.tr,0,g.idx,g.key,value)
  if not identitySame(self,g,true) then return false end
  local actual=r.GetTrackSendInfo_Value(g.tr,0,g.idx,g.key)
  if actual==g.value or not sameValue(actual,actual) then return false end
  if not g.id and not sameValue(actual,value) then return false end
  if not (ok and written) and actual~=value then return false end
  g.value=actual
  if g.kind then writer.stageSendUndo(g) end
  return ok and written
end

local function cancelEdit(self,g,reason)
  -- Esc and cleanup may run before the next tick. Repeat both checks on
  -- this path, including when another project is now active.
  local ok,why=identitySame(self,g)
  if not ok then return finishGesture(self,g,why) end
  local guard=writeBlock(g.tr,g.idx,g.dest)
  if guard then
    reason=guard
    if g.original~=g.value then
      reason="SEND KEPT / "..(guard=="AUTOMATION WRITE" and "AUTO WRITE" or guard)
    end
  elseif g.value~=g.original and (not setValue(self,g,g.original) or g.value~=g.original) then
    reason="SEND RESTORE FAILED"
    if not g.kind and g.value~=g.original and identitySame(self,g) then
      recordUndo("Send edit - restore failed")
    end
  end
  finishGesture(self,g,reason or "SEND EDIT CANCELLED")
end

local function position(g)
  if g.kind=="pan" then return (g.value+1)/2 end
  if g.value<=0 then return 0 end
  return (amp_to_db(g.value)-FADER_MIN)/(FADER_MAX-FADER_MIN)
end

local function updateDrag(self,g,n)
  local fine=g.fine
  if (GFX.mouse_cap&1)~=0 then fine=(GFX.mouse_cap&8)~=0 end
  if not n then
    local delta=(GFX.mouse_x-g.lastX)*g.scale
    if fine~=g.fine then g.pos=position(g) end
    g.lastX,g.fine=GFX.mouse_x,fine
    if delta==0 then return end
    n=g.pos+delta/g.barW*(fine and .1 or 1)
  end
  -- An existing send can be outside the deck's normal range. Move back
  -- towards the scale smoothly rather than jumping to the nearest end.
  g.pos=clamp(n,min(0,g.start),max(1,g.start))
  local value
  if g.kind=="vol" then
    local db=FADER_MIN+g.pos*(FADER_MAX-FADER_MIN)
    if abs(db)<=(fine and .025 or 48/g.barW) then value=1
    elseif g.pos<=0 and g.start>=0 then value=0
    else value=10^(db/20) end
  else
    value=g.pos*2-1
    if abs(value)<(fine and .004 or .06) then value=0 end
  end
  if not setValue(self,g,value) then finishGesture(self,g,"SEND EDIT FAILED") end
end

local function beginDrag(self,tr,idx,dest,which,barX,barW)
  local key=which=="vol" and "D_VOL" or "D_PAN"
  local g,why=editTarget(self,tr,idx,dest,key)
  if not g then return self:notice(why) end
  local part=fit.parts[fit.hover]
  if not part then return end
  g.part,g.slot,g.scale=part,fit.hover,part[3]/part[7]
  g.focused=(GFX.getchar(65537)&2)~=0
  g.kind,g.barW,g.lastX,g.fine=which,barW,GFX.mouse_x,(GFX.mouse_cap&8)~=0
  g.pos=position(g)
  g.start=g.pos
  self.routingDrag=g
  -- Match focus.rail's inset thumb exactly. A press on the thumb or the
  -- numeric value is relative; ordinary clicks elsewhere still jump.
  local x=self.x-barX
  local thumb=clamp(floor(g.pos*barW+.5),3,barW-3)
  if not g.fine and x<barW and abs(x-thumb)>3+g.scale then
    updateDrag(self,g,x/barW)
  else g.relative=true end
end

function work:routingTick(tr)
  local g=self.routingDrag
  if not g then return end
  -- sync runs before the page's logical input pass. Read the current
  -- physical pointer, not the last frame or a different deck region.
  self.wheel,GFX.mouse_wheel=0,0
  local cap=GFX.mouse_cap
  if (cap&2)~=0 then self.sendCancelRight=true end
  local ok,why=identitySame(self,g)
  if not ok then return finishGesture(self,g,why) end
  if g.tr~=tr or self:target()~=g.tr then return cancelEdit(self,g,"TRACK CHANGED") end
  local reason=writeBlock(g.tr,g.idx,g.dest)
  if reason then return cancelEdit(self,g,reason) end
  local s,fx,find=self.pageStates.ROUTING_WIDE,self.pageStates.FX_BROWSER,self.pageStates.GLOBAL_SEARCH
  if not s or not s.open or s.plan or self.activeRack or self.fileOpen or self.finderOpen or
      fx and fx.open or find and find.open or
      fit.parts[g.slot]~=g.part or (cap&2)~=0 or
      GFX.mouse_x<0 or GFX.mouse_y<0 or GFX.mouse_x>=GFX.w or GFX.mouse_y>=GFX.h or
      g.focused and (GFX.getchar(65537)&2)==0 then
    return cancelEdit(self,g)
  end
  -- A fast gesture on a thumb or number may first move on mouse-up.
  -- A plain jump to a rail position already took effect on mouse-down.
  if (cap&1)~=0 or g.relative then
    updateDrag(self,g)
    if (cap&1)~=0 or not self.routingDrag then return end
  end
  local msg
  if g.value~=g.original then
    msg=g.kind=="vol" and "SEND VOL "..dbText(g.value) or "SEND PAN "..panText(g.value)
  end
  finishGesture(self,g,msg)
end

function work:routingCancel(back)
  if self.routingDrag then
    cancelEdit(self,self.routingDrag)
    return true
  end
  local states=self.pageStates
  local s=states and states.ROUTING_WIDE
  if s and s.plan then
    if self:searchEditing("route_pick") then self:searchStop() end
    if s.plan.chooser and back then
      s.plan.chooser,self.rackNext=nil,nil
      return true
    end
    local p=s.plan
    s.plan=nil
    self:notice("CANCELLED")
    self.rackNext=nil
    if back and self.finishTrackRoute then self:finishTrackRoute(p) end
    return true
  end
  return false
end

local function writeImmediate(self,tr,idx,dest,key,value,desc,msg)
  local g,why=editTarget(self,tr,idx,dest,key)
  if not g then return self:notice(why) end
  if sameValue(g.original,value) then return end
  if not setValue(self,g,value) then
    return cancelEdit(self,g,"SEND EDIT FAILED")
  end
  recordUndo(desc)
  if key=="D_VOL" then msg="SEND VOL "..dbText(g.value)
  elseif key=="D_PAN" then msg="SEND PAN "..panText(g.value) end
  self:notice(msg)
  self.rackNext=nil
  return true
end

local function closeWide(self,s)
  if self.routingDrag then self:routingCancel() end
  if self:searchEditing("routing_wide") or self:searchEditing("route_pick") then self:searchStop() end
  s.plan,s.recent=nil,nil
  s.open=false
  self.rackNext=nil
end

local function setQuery(self,s,v)
  s.query=trimmed(v)
  s.index=nil
  s.offsets[2]=0
  self.rackNext=nil
end

-- One shared layout for drawing, hit testing and wheel focus.
local function controls(right,portrait,stackWidth)
  -- Keep room for R100 and +12.0 even on the 340 pt dock. In a taller
  -- two-line row the rails can grow into the space below the track name.
  local pan,vol=PAN_BAR,VOL_BAR
  if stackWidth then
    local extra=clamp((stackWidth-394)//2,0,80)
    pan,vol=46+extra*2//3,68+extra
  end
  -- The horizontal mixer needs the original column boundary: otherwise
  -- the inline AUX meter loses its space beside the channel pair.
  local pw,vw=portrait and pan+46 or PAN_W,portrait and vol+60 or VOL_W
  local panX=right-2-(MODE_W+MUTE_W+vw+pw+GAP*3)
  local volX=panX+pw+GAP
  local muteX=volX+vw+GAP
  local modeX=muteX+MUTE_W+GAP
  return panX,volX,muteX,modeX,pan,vol,pw,vw
end

-- Preserve the rail and drag geometry. Give each value its own optical
-- centre, with decimals aligned before the unit in the two-line layout.
local function readout(self,x,y,w,h,text,ink,db)
  if db and w>=55 then
    label(self,text,x,y,w-16,h,15,ink,1,true,"readout")
    label(self,"dB",x+w-14,y,14,h,12,soft(),0,false,"readout")
  else
    label(self,text,x,y,w,h,w>=40 and 15 or 14,ink,.5,true,"readout")
  end
end

-- While choosing an endpoint, keep the *planned* connection in view.
-- Track selection and its live send count can differ from either endpoint.
local function signalPath(self,info,x,y,w,h)
  local tall=h>=92
  local pad=tall and 26 or 5
  local gap=(h-pad-4)//2
  local u=x+15
  local first=y+pad+gap//2
  focus.display(x,y,w,h,true)
  if tall then
    label(self,"SIGNAL PATH",x+11,y+2,w-22,21,14,night.soft,0,true,"lcd")
  end
  rect(u-1,first,2,gap,night.soft)
  for j=0,3 do rect(u-4+j,first+gap//2-2+j,9-j*2,1,night.frost) end
  local function port(d,num,name,pair,color)
    local cy=first+d*gap
    rect(u-4,cy-4,9,9,color)
    rect(u-2,cy-2,5,5,night.bg)
    label(self,num.."  "..name,x+27,cy-11,w-81,22,15,night.frost,0,true)
    label(self,pair,x+w-52,cy-11,43,22,15,color,1,true,"lcd")
  end
  port(0,string.format("%02d",info.srcIndex),info.srcName,info.srcPair,MINT)
  port(1,info.newTrack and "+" or string.format("%02d",info.dstIndex),info.dstName,info.dstPair,PINK)
end

-- Track meters show the whole channel pair, including other sends and FX.
-- In stereo meter mode REAPER can report zero on every auxiliary channel
-- even with a live send. Never enable multichannel metering as a side effect.
local function peaks(tr,offset)
  local mode=get_tr_num(tr,"I_VUMODE",0)
  if not r.Track_GetPeakInfo or (mode~=2 and (offset>0 or mode~=0)) or
     offset+2>get_tr_num(tr,"I_NCHAN",2) then return end
  local l,rgt=r.Track_GetPeakInfo(tr,offset),r.Track_GetPeakInfo(tr,offset+1)
  if type(l)=="number" and type(rgt)=="number" then return {l,rgt} end
end

local function silentFaders(tr,idx,map)
  if not map or map.from then return end
  local flags=math.tointeger(r.GetTrackSendInfo_Value(tr,0,idx,"I_MIDIFLAGS")) or 0
  if flags&31==31 then return "AUDIO + MIDI OFF" end
  if flags&1024==0 then return "MIDI / FADERS OFF" end
end
local function signal(self,tr,other,kind,map,muted)
  if not self.singlePage or not (map and map.aux) or not self:validTrack(other) then return end
  local src,dst=tr,other
  if kind==-1 then src,dst=other,tr end
  local out={src=peaks(src,map.src),dst=peaks(dst,map.dst),from=map.from,to=map.to,muted=muted}
  out.stereo=get_tr_num(dst,"I_VUMODE",0)==0
  out.live=out.dst or out.src
  out.tag=out.dst and "AUX" or out.src and "SRC" or "N/A"
  return out
end

local function lamps(p,x,cy,w)
  local count=max(1,w//5)
  local bars=night.blue and glass.blueBars or night.on and glass.nightBars or glass.dayBars
  for i=1,2 do
    local n=p and p[i]>0 and clamp((amp_to_db(p[i])+60)/60,0,1) or 0
    local y=cy+(i==1 and -5 or 1)
    local lit=floor(n*count+.5)
    for j=1,count do
      local color=night.edge
      if j<=lit then
        local level=meter_db_norm(60*(j/count-1))
        color=j==count and n>=1 and CORAL or bars[floor(level*128+.5)]
      end
      rect(x+5*(j-1),y,4,4,color)
    end
  end
end

local function detail(self,p,x,y,w,h)
  local title=h>=62 and 22 or 16
  local rh=(h-title-4)//2
  focus.display(x,y,w,h,true)
  label(self,p.route.."  /  TRACK PEAKS",x+9,y+2,w-79,title,13,night.frost,0,true,"lcd")
  label(self,p.muted and "MUTED" or "dBFS",x+w-69,y+2,60,title,13,p.muted and glass.alarmInk or PERI,1,true,"lcd")
  -- Continue the two coloured ports from the preview. Keep the meter
  -- origins aligned even if the channel numbers have different lengths.
  local inset=w>=207 and rh>=21 and 22 or 8
  local left=inset+(max(#p.from,#p.to)>5 and 85 or 70)
  local function line(top,name,pair,levels,col)
    if inset>8 then frame(x+8,top+rh//2-3,7,7,col) end
    label(self,name.." "..pair,x+inset,top,left-inset,rh,13,col,0,true,"lcd")
    if levels then
      lamps(levels,x+left,top+rh//2,w-left-63)
      label(self,dbText(max(levels[1],levels[2])),x+w-61,top,53,rh,14,night.frost,1,true,"lcd")
    else
      label(self,name=="AUX" and p.stereo and "MULTI METER OFF" or "METER N/A",x+left,top,w-left-8,rh,13,night.soft,1,true,"lcd")
    end
  end
  if inset>8 then rect(x+11,y+title+rh//2+6,1,rh-7,night.soft,.7) end
  line(y+title+2,"SRC",p.from,p.src,MINT)
  line(y+title+2+rh,p.main and "DST" or "AUX",p.to,p.dst,PINK)
  if self:hit(x,y,w,h) then self.hover="TRACK TOTALS / NOT SEND LEVELS" end
end

local function routeKey(self,tr,side,x,y,w,h)
  local title=side and "SIDECHAIN" or "FX RETURN"
  local tip=side and "PREVIEW SIDECHAIN / DRAG TO TARGET" or "PREVIEW NEW RETURN / DRAG TO EXISTING TRACK"
  if button(self,x,y,w,h,title,tip,side and "mint" or "light",not tr,15)~=1 then return end
  if not self:validTrack(tr) or get_tr_num(tr,"IP_TRACKNUMBER",0)<=0 then
    self:notice("SELECT A TRACK")
  else
    self:beginDrop("ROUTE",tr,side and "sidechain" or "return",title)
    self.rackNext=nil
  end
  return true
end

local function sidebarWide(self,s,c)
  local x,y,w,h=10,260,c.x-16,c.height-8
  if w<30 or h<24 then return false end
  focus.pane(x,y,w,h,true)
  local tr=c.tr
  local top=y+(fit.sideTabs and 10 or 40)
  if tr then
    local details=h>=138
    local src=get_track_color_rgb(tr) or accent()
    focus.inlay(x+7,top-3,w-14,details and 56 or 28)
    rect(x+12,top+4,4,17,src)
    label(self,string.format("%02d   %s",floor(get_tr_num(tr,"IP_TRACKNUMBER",0)),self:trackLabel(tr)),
      x+22,top,w-34,26,17,primary(),0,true)
    top=top+28
    if details then
      -- Trace the source into three indicators. Only connected ports light.
      local stops={0,(w-18)*32//100,(w-18)*74//100,w-18}
      local counts={c.ns or 0,c.nr or 0,c.nh or 0}
      rect(x+13,top-7,1,12,c.line)
      rect(x+13,top+4,stops[3]+1,1,c.line)
      for i,name in ipairs({"SEND","RECEIVE","HW"}) do
        local u=x+13+stops[i]
        local lit=counts[i]>0
        local lamp=lit and (i==1 and (night.on and MINT or TEAL) or i==2 and accent() or INDIGO_L) or c.line
        rect(u,top+4,1,9,c.line)
        rect(u-2,top+10,5,5,lamp)
        label(self,counts[i].." "..name,u+7,top+3,stops[i+1]-stops[i]-10,20,14,lit and primary() or soft(),0,true,"lcd")
      end
      top=top+28
    end
  else
    label(self,"SELECT A TRACK",x+8,top,w-16,26,16,soft(),.5)
    top=top+28
  end
  if s.plan then
    local available=y+h-top-12
    if available>=56 then
      signalPath(self,c.planInfo,x+7,top+5,w-14,min(available,111))
    end
  elseif tr then
    local by=top+(h>=138 and 6 or 0)
    local bh=min(32,y+h-by-3)
    local stacked=fit.sideTabs and h>=180
    local bw=stacked and w-16 or (w-22)//2
    if bh>=24 then
      if routeKey(self,tr,true,x+8,by,bw,bh) then return true end
      if stacked then by=by+bh+6 end
      if routeKey(self,tr,false,stacked and x+8 or x+14+bw,by,bw,bh) then return true end
      top=by+43
    end
    if self.singlePage and y+h-top>=48 and c.ns+c.nr>0 then
      c.scope={x=x+8,y=top,w=w-16,h=min(92,y+h-top-3)}
      return false
    end
    if y+h-top>=120 and c.ns+c.nr+c.nh>0 then
      focus.section(self,"CONTROLS",x+8,top+8,w-16)
      local gap=min(31,(y+h-top-39)//3)
      for i,pair in ipairs({{"Track name","JUMP"},{"Drag or wheel","ADJUST"},{"Right-click bar","RESET"}}) do
        local by=top+34+(i-1)*gap
        label(self,pair[1],x+12,by,w-104,gap,15,soft())
        rect(x+w-88,by+gap//2,12,1,c.line)
        label(self,pair[2],x+w-74,by,61,gap,14,primary(),1,true,"lcd")
      end
    end
  end
  return false
end

-- Search is idle while a send has the pointer. Keep the source, the
-- destination row and both rail positions fixed throughout the gesture.
local function sendReadout(self,g,x,y,w)
  local volume=g.kind=="vol"
  local path=string.format("%02d > %02d",get_tr_num(g.tr,"IP_TRACKNUMBER",0),get_tr_num(g.dest,"IP_TRACKNUMBER",0))
  local before=volume and work.mixDb(g.original) or panText(g.original)
  local after=volume and work.mixDb(g.value,g.fine).." DB" or panText(g.value)
  local value=before.." > "..after
  local mode=g.fine and "FINE" or volume and "LEVEL" or "PAN"
  local split=clamp(w-187,71,132)
  focus.display(x,y,w,25,true)
  label(self,w>=276 and path.."  "..mode or mode,x+8,y,split-9,25,14,night.soft,0,true,"lcd")
  label(self,w>=235 and value or after,x+split,y,w-split-9,25,15,
    volume and g.value>1.006 and PINK or MINT,1,true,"lcd")
end
local function headerWide(c,self)
  local s=c.state
  local x,w=c.x,c.w
  local filterY=c.short and 292 or 295
  rect(x+2,262,w-4,c.short and 56 or 62,c.stripe)
  focus.marquee(x+2,w-4)
  local filtered=s.query~="" or s.kind or s.mode
  local search=self.singlePage and w-12-focus.compactSpace-(filtered and 67 or 0)-(c.total>c.rows and 68 or 0) or w-300
  local k
  if self.routingDrag then
    -- The filter stays applied. Lend its reset key to the live readout
    -- so even a paged, filtered pocket list can show both endpoints.
    sendReadout(self,self.routingDrag,x+6,265,search+(filtered and 67 or 0))
  else k=focus.searchField(self,"routing_wide",s.query,"Find routes...",x+6,search,"SEARCH ROUTES") end
  if k then
    if k==2 then setQuery(self,s,"")
    else
      self:searchStart("routing_wide",s.query or "",{
        apply=function(v) setQuery(self,s,v) end,
      })
    end
    return true
  end
  local u=x+search+11
  if not self.routingDrag and (filtered or not self.singlePage) and focus.flat(self,u,265,62,25,"RESET","CLEAR SEARCH AND FILTERS","ghost")==1 then
    s.query,s.kind,s.mode="",nil,nil
    s.index=nil
    s.offsets[2]=0
    self.rackNext=nil
    return true
  end
  u=x+6
  local bw=min(94,floor((w-20)*.28))
  local routeName=s.kind=="TO" and "SEND" or s.kind=="IN" and "RECEIVE" or s.kind=="HW" and "HARDWARE"
  k=focus.flat(self,u,filterY,bw,25,routeName or "ROUTES","FILTER ROUTES / RIGHT RESET","tab",routeName,false,14,"pick")
  if k then
    if k==2 then s.kind=nil
    else
      local ok,v=self:pick("所有路由 / ALL ROUTES",{"TO","IN","HW"},nil,s.kind,
        {"发送 / SEND","接收 / RECEIVE","硬件输出 / HARDWARE"})
      if ok then s.kind=v end
    end
    s.index=nil;s.offsets[2]=0;self.rackNext=nil
    return true
  end
  u=u+bw+5
  local stateName=s.mode=="ACTIVE" and "ACTIVE" or s.mode=="MUTED" and "MUTED"
  k=focus.flat(self,u,filterY,84,25,stateName or "STATE","FILTER STATUS / RIGHT RESET","tab",stateName,false,14,"pick")
  if k then
    if k==2 then s.mode=nil
    else
      local ok,v=self:pick("所有状态 / ALL STATES",{"ACTIVE","MUTED"},nil,s.mode,
        {"未静音 / ACTIVE","已静音 / MUTED"})
      if ok then s.mode=v end
    end
    s.index=nil;s.offsets[2]=0;self.rackNext=nil
    return true
  end
  if c.portrait then
    -- Keep creation keys on the same screen as the track they affect.
    local tr=c.tr
    local title=tr and string.format("%02d  %s",get_tr_num(tr,"IP_TRACKNUMBER",0),self:trackLabel(tr)) or "SELECT A TRACK"
    local bw=clamp((w-174)//2,106,121)
    local pos=x+w-2*bw-14
    local by,bh=c.short and 320 or 328,c.short and 26 or 29
    rect(x+8,by+(bh-17)//2,4,17,tr and get_track_color_rgb(tr) or accent())
    label(self,title,x+18,by,pos-x-25,bh,16,primary(),0,true)
    if routeKey(self,tr,true,pos,by,bw,bh) then return true end
    if routeKey(self,tr,false,pos+bw+7,by,bw,bh) then return true end
    local total=c.ns+c.nr+c.nh
    if not self.routingDrag and self.msg and self.untilTime>c.now and
       (self.msg:match("^SEND ") or self.msg=="TRACK CHANGED" or self.msg=="AUTOMATION WRITE" or self.msg=="RECORDING") then
      local message=self.msg:gsub("^SEND EDIT CANCELLED$","CANCELLED")
      local warn=message:find("FAILED") or message:find("CHANGED") or message:find("WRITE") or message:find("RECORDING")
      if w<450 then
        message=message:gsub("^SEND KEPT / AUTO WRITE$","KEPT / WRITE")
          :gsub("^SEND KEPT / RECORDING$","KEPT / REC")
          :gsub("^SEND RESTORE FAILED$","CHECK SEND")
          :gsub("^SEND CLEANUP INCOMPLETE$","CHECK SEND")
      end
      label(self,message,x+206,filterY,w-216,25,14,warn and CORAL or primary(),1,true,"lcd")
    elseif total>0 then
      label(self,filtered and (c.total.." / "..total) or total..(total==1 and " ROUTE" or " ROUTES"),
        x+206,filterY,w-216,25,14,soft(),1,true,"lcd")
    end
  elseif w>=560 and c.ns>0 and c.total>0 and (not s.kind or s.kind=="TO") then
    local pan,vol=controls(x+w-(c.total>c.rows and 16 or 0))
    label(self,"PAN",pan,295,PAN_BAR,25,14,soft(),.5,true,"lcd")
    label(self,"LEVEL DB",vol,295,VOL_BAR,25,14,soft(),.5,true,"lcd")
  end
end

-- Route creation previews -------------------------------------------------
-- A plan never writes during preview. Source and target start from the
-- current track and can be changed from the preview rows; channels default to
-- an explicit sidechain pair of 3/4 while the target main path stays 1/2.
local PLAN_Y=295

local function trackChoices(self,current)
  local labels,tracks={},{}
  if r.CountTracks and r.GetTrack then
    for i=0,r.CountTracks(0)-1 do
      local t=r.GetTrack(0,i)
      if t and self:validTrack(t) then
        local n=floor(tonumber(get_tr_num(t,"IP_TRACKNUMBER",0)) or 0)
        labels[#labels+1]=(t==current and "• " or "  ")..string.format("%02d   %s",n,self:trackLabel(t))
        tracks[#tracks+1]=t
      end
    end
  end
  return labels,tracks
end

local function newSidechainPlan(self,tr)
  local dst
  if r.CountTracks and r.GetTrack then
    for i=0,r.CountTracks(0)-1 do
      local t=r.GetTrack(0,i)
      if t and t~=tr and self:validTrack(t) then dst=t;break end
    end
  end
  if not dst then return nil end
  return self:newRoutePlan("sidechain",tr,dst,{dstChan=2})
end

local function newReturnPlan(self,tr)
  local name=self.routeTrackName and self:routeTrackName("FX RETURN") or "FX RETURN"
  return self:newRoutePlan("return",tr,nil,{newTrack=true,name=name})
end

-- A click uses the existing defaults. A dropped return always refers to an
-- existing track, even if that track is different from the pinned source.
function work:routeDropPreview(kind,src,dst,fromTracks)
  local s=self:pageState("ROUTING_WIDE")
  if not s.open or s.plan or not self:same() or self.cargo or self.routingDrag then return end
  if kind~="sidechain" and kind~="return" then return end
  if not self:validTrack(src) or get_tr_num(src,"IP_TRACKNUMBER",0)<=0 then return self:notice("SELECT A TRACK") end
  local p
  if dst~=nil then
    if not self:validTrack(dst) or get_tr_num(dst,"IP_TRACKNUMBER",0)<=0 then return self:notice("TRACK CHANGED") end
    if dst==src then return self:notice("SAME TRACK") end
    p=self:newRoutePlan(kind,src,dst)
    p.pickedAt=r.time_precise()
  elseif kind=="sidechain" then
    p=newSidechainPlan(self,src)
    if not p then return self:notice("NEED TWO TRACKS") end
  else p=newReturnPlan(self,src) end
  p.fromTracks=fromTracks
  s.plan,s.recent,self.rackNext=p,nil,nil
  -- workspace redraws completed drags. A plain click also needs its
  -- preview on release, before the shared blit and label pass.
  if (not dst or not self.singlePage) and GFX.dest==fit.slot and
      not self.down and not self.left and not self.right and self.rackWide then
    self.wheel=0
    self:rack(self:target(),r.time_precise())
  end
  return true
end

local function pickPlanField(self,s,field)
  local p=s.plan
  if not p then return end
  if field=="src" then
    local labels,tracks=trackChoices(self,p.src)
    local i=self:menu(labels)
    local t=tracks[i]
    if t and self:same() then
      if not p.newTrack and t==p.dst then self:notice("SAME TRACK")
      else p.src=t;p.srcId=r.GetTrackGUID and r.GetTrackGUID(t) or nil end
    end
  elseif field=="target" then
    if p.kind=="return" then
      local labels,tracks={"+ NEW FX RETURN TRACK"},{false}
      local all,list=trackChoices(self,p.newTrack and nil or p.dst)
      if p.newTrack then labels[1]="• "..labels[1] end
      for i=1,#all do labels[#labels+1],tracks[#tracks+1]=all[i],list[i] end
      local i=self:menu(labels)
      if i and i>=1 then
        local t=tracks[i]
        if t==false then
          p.newTrack=true;p.dst=nil;p.dstId=nil;p.dstChan=0
          p.name=self.routeTrackName and self.routeTrackName("FX RETURN") or "FX RETURN"
        elseif t then
          if t==p.src then self:notice("SAME TRACK")
          else
            p.newTrack=false;p.dst=t;p.dstId=r.GetTrackGUID and r.GetTrackGUID(t) or nil
            p.dstChan=0;p.name=nil
          end
        end
      end
    else
      local labels,tracks=trackChoices(self,p.dst)
      local i=self:menu(labels)
      local t=tracks[i]
      if t and self:same() then
        if t==p.src then self:notice("SAME TRACK")
        else p.dst=t;p.dstId=r.GetTrackGUID and r.GetTrackGUID(t) or nil end
      end
    end
  elseif field=="chan" then
    if p.kind=="sidechain" then
      local keys={2,4,6}
      local names={"3/4   SIDECHAIN 3-4","5/6   SIDECHAIN 5-6","7/8   SIDECHAIN 7-8"}
      for i,k in ipairs(keys) do if p.dstChan==k then names[i]="• "..names[i] end end
      local i=self:menu(names)
      if keys[i] then p.dstChan=keys[i] end
    end
  end
  self.rackNext=nil
end

-- Search only the two endpoints of this preview. No selection change in
-- REAPER, no FX catalog access, and no writes until the existing CONFIRM.
local function matchTracks(self,p,b,query)
  b.query=query
  local exclude=b.source and p.dst or not b.source and p.src
  b.rows=self:searchTrackRows(self:fxWords(query),exclude)
  b.pick,b.offsets[2],b.version,self.rackNext=nil,0,self.index,nil
end

local function choose(self,s,p,b,row)
  if not row or s.plan~=p or p.chooser~=b or not self:same() then return end
  local t=row.track
  if not self:validTrack(t) or trackGuid(t)~=row.guid or
      get_tr_num(t,"IP_TRACKNUMBER",0)~=row.num or self:trackLabel(t)~=row.name then
    matchTracks(self,p,b,b.query)
    self:notice("TRACK CHANGED / CHOOSE AGAIN")
    return false
  end
  if b.source then
    p.src,p.srcId=t,row.guid
  else
    p.dst,p.dstId,p.newTrack,p.name=t,row.guid,false,nil
    if p.kind=="return" then p.dstChan=0 end
  end
  self:searchStop()
  if self.msg=="CHOOSE A TRACK" or self.msg=="NO MATCHES" then self.msg=nil end
  p.chooser,self.rackNext=nil,nil
end

local function findEndpoint(self,s,source)
  local p=s.plan
  local b=p.chooser or {source=source,offsets={[2]=0},visible=1}
  if not p.chooser then
    p.chooser=b
    matchTracks(self,p,b,"")
  end
  self:searchStart("route_pick",b.query,{
    apply=function(q) matchTracks(self,p,b,q) end,
    move=function(dir)
      if #b.rows==0 then return end
      b.pick=clamp((b.pick or 0)+dir,1,#b.rows)
      b.offsets[2]=clamp(b.offsets[2],max(0,b.pick-b.visible),b.pick-1)
      self.rackNext=nil
    end,
    commit=function()
      local i=b.pick or (#b.rows==1 and 1)
      if i then return choose(self,s,p,b,b.rows[i]) end
      self:notice(#b.rows==0 and "NO MATCHES" or "CHOOSE A TRACK")
      return false
    end,
    cancel=function() p.chooser=nil end,
  })
end

local function drawChooser(self,s,c)
  local p,b=s.plan,s.plan.chooser
  if b.version~=self.index then matchTracks(self,p,b,b.query) end
  local x,w=c.x,c.w
  c.top,c.available=322,c.height-76
  c.rows=clamp(c.available//30,1,48)
  c.rowH=min(40,c.available//c.rows)
  b.visible=c.rows
  c.offsets,c.pager,c.expanded=b.offsets,focus.rackPager,true
  c.header=function()
    focus.marquee(x+2,w-4)
    if button(self,x+7,265,90,25,"< BACK","RETURN TO PREVIEW","light",false,14)==1 then
      self:routingCancel(true);return true
    end
    local prompt=w<480 and "Name or #track" or "Track name or #number"
    local reserve=c.portrait and #b.rows<=c.rows and 112 or 187
    local k=focus.searchField(self,"route_pick",b.query,prompt,x+106,w-reserve-focus.compactSpace,"FIND TRACK / SHIFT: DIALOG")
    if k then
      if k==2 then matchTracks(self,p,b,"")
      elseif self.shift then
        local q=self:ask("FIND TRACK","轨道名或 #轨号",b.query)
        if q then matchTracks(self,p,b,q) end
      end
      findEndpoint(self,s,b.source)
      return true
    end
    label(self,(b.source and "SOURCE" or "TARGET").."   /   "..#b.rows,x+13,295,133,24,15,accent(),0,true,"lcd")
    label(self,w<480 and "↑↓  Pick   Enter  Use   Esc  Back" or "↑↓  Select     Enter  Use track     Esc  Back",x+152,295,w-166,24,14,soft(),1)
  end
  if not c:begin(#b.rows) then return end
  if b.pick and (b.pick<=c.at or b.pick>c.finish+1) then b.pick=nil end
  if #b.rows==0 then
    label(self,"No matching tracks",x+10,c.top,w-20,c.available,16,soft(),.5)
  end
  for i=c.at,c.finish do
    local row,y=b.rows[i+1],c.top+(i-c.at)*c.rowH
    local hot=self:hit(x+6,y,c.right-x-12,c.rowH,"USE IN PREVIEW")
    local lit=b.pick==i+1
    if i%2==0 then rect(x+5,y,c.right-x-10,c.rowH-1,c.stripe) end
    focus.rowTint(x+5,y,c.right-x-10,c.rowH-1,lit,hot)
    label(self,string.format("%02d",row.num),x+15,y,48,c.rowH,14,soft(),0,true,"lcd")
    label(self,row.name,x+68,y,c.right-x-178,c.rowH,16,primary(),0,true)
    label(self,"USE  >",c.right-101,y,86,c.rowH,14,lit and accent() or soft(),.5,true,"lcd")
    if hot and self.left then
      -- A double-click on a track must not also press CONFIRM underneath.
      p.pickedAt=r.time_precise()
      return choose(self,s,p,b,row)
    end
  end
end

-- The shared write guard compares channel offsets. It can also reject a
-- mono, wide or audio-disabled send. Explain that block without relaxing it.
local function planError(plan,err)
  if err~="SIDECHAIN EXISTS" or plan.kind~="sidechain" then return err end
  local reason,idx,count=work.readModel.sendError(plan.src,plan.dst,plan)
  if reason~=err or not idx then return err end
  if count>1 then return count.." SENDS MATCH","Check existing sends or choose another pair." end
  local a,b=readChannels(plan.src,0,idx)
  if a==plan.srcChan and b==plan.dstChan then
    return "SEND EXISTS  "..pairName(a).." > "..pairName(b)
  end
  local map=channelMap(a,b)
  return "SEND CONFLICT"..(map and "  "..map.text or ""),"Check existing send or choose another pair."
end

-- A different source can legitimately feed either half of the same pair.
-- This is an advisory only. Count mapped channels, not MIDI-only receives.
local function sharedInput(info)
  local first=info.dstChan+1
  for i=0,r.GetTrackNumSends(info.dst,-1)-1 do
    local a,b=readChannels(info.dst,-1,i)
    if a and a>=0 and b then
      local _,_,start,width=channels(a,b)
      if start<=first+1 and start+width>first then return true end
    end
  end
end

local function drawPlan(self,s,c)
  local plan=s.plan
  if plan.chooser then return drawChooser(self,s,c) end
  local info=c.planInfo
  local err,conflictHint=planError(plan,self:routePlanCheck(plan))
  local x,w=c.x,c.w
  local y=PLAN_Y
  local available=c.height-47
  if c.height<156 then
    label(self,"Raise the dock to review",x+6,y,w-290,32,16,soft())
    if self.singlePage and not fit.focused and button(self,x+w-275,y,125,32,"FOCUS","OPEN FULL PREVIEW","mint",false,16)==1 then
      fit:setFocus(true)
    end
    if focus.flat(self,x+w-138,y,130,32,"CANCEL","CLOSE PREVIEW","switch")==1 then ui.hit(self,"ROUTING_WIDE","planCancel") end
    return
  end
  -- A shallow horizontal dock can pair the endpoints. In portrait, keep
  -- two independent FIND keys and reserve a full line for a blocked write.
  local compact=not c.portrait and available<198
  local short=c.portrait and c.height<250
  if compact or c.portrait then y=260;available=c.height-8 end
  local fixed=short and 90 or 118
  local stride=compact and min(41,(available-70)//3) or min(33,(available-fixed)//4)
  local rowH=stride-2
  local height=compact and 70+stride*3 or fixed+stride*4
  if c.portrait then focus.pane(x,y,w,height)
  else focus.pane(x,260,w,c.height-8) end
  -- The short dock has room for a little breathing space between the
  -- endpoints and the confirmation. Keep taller lists at their usual pitch.
  local slack=compact and min(32,available-height) or 0
  local head=compact and 21+slack//4 or short and 22 or 30
  local titleH=y-260+head
  rect(x+2,262,w-4,titleH,c.stripe)
  local title=info.sidechain and "PREVIEW  /  CREATE SIDECHAIN" or
    info.newTrack and "PREVIEW  /  CREATE FX RETURN" or
    plan.kind=="return" and "PREVIEW  /  SEND TO FX RETURN" or "PREVIEW  /  CREATE SEND"
  label(self,title,x+12,262,w-24,titleH,15,primary(),0,true,"lcd")
  local rowX,rowW=x+10,w-20
  local ry0=y+head+4+slack//5
  local function row(i,titleText,value,action,tip)
    local endpoint=i<2
    local pair=compact and endpoint
    local a=pair and (rowW-26)//2 or rowW
    local u=pair and rowX+i*(a+26) or rowX
    local ry=ry0+(compact and max(0,i-1) or i)*stride
    if pair and i==0 then
      local mid=ry+rowH//2
      rect(u+a+3,mid,18,2,accent())
      for j=0,4 do rect(u+a+20-j,mid-j,2,2+j*2,accent()) end
    end
    if endpoint then
      a=a-60
      if button(self,u+a+4,ry,56,rowH,"FIND","SEARCH BY NAME OR #TRACK","light",false,14)==1 then
        findEndpoint(self,s,i==0)
        return true
      end
    end
    local picked=action and focus.picker(self,u,ry,a,rowH,tip)
    local tw=pair and 66 or c.portrait and 78 or 88
    label(self,titleText,u+8,ry,tw-5,rowH,14,soft(),0,true,"lcd")
    local size=compact and 14 or c.portrait and not endpoint and 15 or 16
    label(self,value or "",u+tw+6,ry,a-tw-(action and 27 or 13),rowH,size,action and primary() or soft(),0,true,
      c.portrait and not endpoint and "detail" or nil)
    if picked then
      ui.hit(self,"ROUTING_WIDE","planPick",action)
      return true
    end
  end
  local srcText=string.format("%02d   %s",info.srcIndex,info.srcName)
  local dstText=info.newTrack and ("NEW  "..string.format("%02d   %s",info.dstIndex,info.newName)) or
    string.format("%02d   %s",info.dstIndex,info.dstName)
  if row(0,"SOURCE",srcText,"src","CLICK: CHANGE SOURCE TRACK") then return end
  if row(1,"TARGET",dstText,"target",info.sidechain and "CLICK: CHANGE TARGET TRACK"
      or "CLICK: NEW RETURN OR EXISTING TRACK") then return end
  local mapping,add,hint=info.routeText,info.addText,info.pluginHint
  if c.portrait then
    mapping=info.srcPair.." → "..(info.sidechain and "AUX " or "")..info.dstPair.."   /   MAIN 1/2"
    add="+1 post-fader send"
    if info.newTrack then add=add.."  /  +1 track"
    elseif info.addChannels>0 then add=add.."  /  CH "..info.currentChannels.." → "..info.requiredChannels end
    hint=info.sidechain and "TARGET FX RACK / RIGHT-CLICK FX NAME"
      or "Existing return keeps main 1/2."
  end
  if info.newTrack then hint="Empty return adds dry signal. Use 100% wet FX." end
  if (info.sidechain or c.portrait) and err then add="No changes" end
  if row(2,"MAPPING",mapping,info.sidechain and "chan" or nil,
      info.sidechain and "CLICK: CHOOSE SIDECHAIN CHANNELS" or nil) then return end
  if row(3,"ADD",add,nil,nil) then return end
  local sy=ry0+(compact and 3 or 4)*stride
  local by=compact and sy+16+slack//3 or sy+(short and 36 or 45)
  local bh=(compact or short) and 25 or 30
  local sx=compact and x+279 or rowX+4
  local statusW=compact and w-288 or rowW-8
  local statusY=compact and by or sy
  local statusH=short and 18 or c.portrait and 22 or bh-3
  local role=c.portrait and "detail" or nil
  if err then
    label(self,"BLOCKED: "..err,sx,statusY,statusW,statusH,15,CORAL,0,true,role)
  elseif info.sidechain and info.dstValid and sharedInput(info) then
    label(self,"SHARED INPUT "..info.dstPair.." / SENDS MIX",sx,statusY,statusW,statusH,15,focus.amber(),0,true,role)
  else
    label(self,c.portrait and "READY / SINGLE UNDO STEP" or "READY / CONFIRM TO WRITE ONCE",
      sx,statusY,statusW,statusH,15,night.on and MINT or INDIGO,0,true,role)
  end
  label(self,conflictHint or hint,rowX+4,compact and sy-2 or sy+(short and 18 or 22),rowW-8,18,13,soft(),0,true,role)
  local settling=plan.pickedAt and r.time_precise()-plan.pickedAt<.30
  if settling then self.rackNext=nil end
  if button(self,x+12,by,150,bh,"CONFIRM","WRITE TRACK / CHANNELS / SEND AS ONE UNDO","rose",settling or err,16)==1 then
    ui.hit(self,"ROUTING_WIDE","planConfirm")
    return
  elseif err and not settling and self:hit(x+12,by,150,bh,err) and self.left then
    self:notice(err)
    return
  end
  if focus.flat(self,x+170,by,compact and 98 or 110,bh,"CANCEL","CLOSE PREVIEW WITHOUT WRITING","ghost")==1 then
    ui.hit(self,"ROUTING_WIDE","planCancel")
    return
  end
  if c.portrait then
    local room=c.height-height-25
    if room>=56 then signalPath(self,info,x,y+height+9,w,min(room,125)) end
  elseif not compact then label(self,"CLICK A ROW TO CHANGE",x+290,by,w-300,30,13,soft(),1,true) end
end

local function wideHit(self,s,action,value,right)
  if action=="open" then
    self:stopSample()
    s.open=true
    if self:searchEditing("routing_wide") then self:searchStop() end
    self.rackNext=nil
    return
  elseif action=="close" then
    closeWide(self,s)
    return
  elseif action=="jump" then
    if self.lock then return self:notice("UNPIN TO SWITCH") end
    if self:validTrack(value) then
      self:jumpTrack(tostring(floor(get_tr_num(value,"IP_TRACKNUMBER",0))))
    else self:notice("TRACK NOT FOUND") end
    return
  elseif action=="start" then
    local v=value
    return beginDrag(self,v.tr,v.idx,v.dest,v.which,v.barX,v.barW)
  elseif action=="mute" then
    local v=value
    local nv=v.mute and 0 or 1
    writeImmediate(self,v.tr,v.idx,v.dest,"B_MUTE",nv,"Send mute",nv==1 and "SEND MUTED" or "SEND UNMUTED")
    return
  elseif action=="mode" or action=="modeMenu" then
    local v=value
    local mode=v.mode
    if action=="modeMenu" then
      local g,why=editTarget(self,v.tr,v.idx,v.dest,"I_SENDMODE")
      if not g then return self:notice(why) end
      local version=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0)
      local keys,names={0,3,1},{"推子后（Post-Fader）","推子前、FX 后（Post-FX）","FX 前（Pre-FX）"}
      for i,k in ipairs(keys) do if k==mode then names[i]="• "..names[i] end end
      local i=self:menu(names)
      if not i or i<1 or not keys[i] then return end
      local ok,why=identitySame(self,g)
      if not ok or version and version~=r.GetProjectStateChangeCount(0) then
        return self:notice(why or "SEND CHANGED")
      end
      mode=keys[i]
    else
      mode=mode==0 and 3 or 0
    end
    if mode==v.mode then return end
    writeImmediate(self,v.tr,v.idx,v.dest,"I_SENDMODE",mode,"Send mode","SEND MODE "..modeName(mode))
    return
  elseif action=="volReset" or action=="panReset" then
    local v=value
    local ok,why=canWrite(self,v.tr,v.idx,v.dest)
    if not ok then return self:notice(why) end
    if action=="volReset" then
      writeImmediate(self,v.tr,v.idx,v.dest,"D_VOL",1,"Send volume")
    else
      writeImmediate(self,v.tr,v.idx,v.dest,"D_PAN",0,"Send pan")
    end
    return
  elseif action=="wheelVol" or action=="wheelPan" then
    local v=value
    local ok,why=canWrite(self,v.tr,v.idx,v.dest)
    if not ok then return self:notice(why) end
    local fine=(GFX.mouse_cap&4)~=0
    if action=="wheelVol" then
      local cur=r.GetTrackSendInfo_Value(v.tr,0,v.idx,"D_VOL")
      if not cur then return self:notice("SEND EDIT FAILED") end
      local curdb=cur>0 and 20*math.log(cur,10) or FADER_MIN
      local ndb=min(curdb+v.dir*(fine and .1 or WHEEL_VOL_DB),max(curdb,FADER_MAX))
      local silent=ndb<=FADER_MIN+1e-6 and curdb>=FADER_MIN-1e-6
      local nv=silent and 0 or 10^(ndb/20)
      writeImmediate(self,v.tr,v.idx,v.dest,"D_VOL",nv,"Send volume")
    else
      local cur=r.GetTrackSendInfo_Value(v.tr,0,v.idx,"D_PAN")
      if not cur then return self:notice("SEND EDIT FAILED") end
      local np=clamp(cur+v.dir*(fine and .01 or WHEEL_PAN),-1,1)
      if abs(np)<(fine and .005 or .03) then np=0 end
      writeImmediate(self,v.tr,v.idx,v.dest,"D_PAN",np,"Send pan")
    end
    return
  elseif action=="planPick" then
    pickPlanField(self,s,value)
    return
  elseif action=="planConfirm" then
    local p=s.plan
    if not p then return end
    local res,err=self:confirmRoutePlan(p)
    if not res then
      self:notice(planError(p,err) or "ROUTE FAILED")
      self.rackNext=nil
      return
    end
    s.plan,s.recent=nil,nil
    if not res.index then
      self.rackNext=nil
      self:notice("CHECK SEND / UNDO")
      return
    end
    local msg=p.kind=="sidechain" and string.format("SEND > TR %02d CH %s / FX RACK / RIGHT-CLICK FX NAME",
      get_tr_num(res.dst,"IP_TRACKNUMBER",0),res.dstPair)
      or p.newTrack and "FX RETURN CREATED"
      or string.format("SEND > TR %02d CH %s",get_tr_num(res.dst,"IP_TRACKNUMBER",0),res.dstPair)
    -- The source can change in the chooser without changing selection or PIN.
    -- Only reveal a send on its own track, never the same index on another.
    if self:target()~=res.src then
      msg=string.format("SEND %02d > %02d  CH %s",get_tr_num(res.src,"IP_TRACKNUMBER",0),
        get_tr_num(res.dst,"IP_TRACKNUMBER",0),res.dstPair)
    elseif not p.fromTracks then
      local g=sendIdentity(res.src,res.index)
      if g and g.dest==res.dst then
        g.proj,g.revealPair,g.untilTime=self.proj,res.dstPair,r.time_precise()+1.8
        g.recentId=res.sendId
        s.recent=g
      end
    end
    self:notice(msg)
    self.rackNext=nil
    if self.finishTrackRoute then self:finishTrackRoute(p,res) end
    return
  elseif action=="planCancel" then
    return self:routingCancel(true)
  end
end

-- The square is this track. The arrow shows the direction of the audio,
-- independent of the row's jump target or editable send controls.
local function port(x,cy,kind,side,muted)
  local out=kind~=-1
  local color=muted and soft() or kind==1 and focus.amber() or out and focus.signal() or accent()
  local node=out and x or x+14
  if kind==1 then
    frame(x,cy-5,12,11,color)
    rect(x+3,cy-2,6,5,color)
    rect(x+13,cy-2,4,2,color);rect(x+13,cy+2,4,2,color)
  else
    frame(node,cy-3,7,7,color)
    if side then rect(node+2,cy-1,3,3,color) end
    rect(x+7,cy,7,1,color)
    for j=0,3 do rect(out and x+16+j or x+3-j,cy-3+j,1,7-2*j,color) end
  end
  return color
end

-- Leave the source key's side inert. The shared drop banner owns y=260..291.
local function routeTargets(self,c,d)
  -- If the release is outside the panel the idle rack may otherwise
  -- cache this temporary list after dropFrame has cleared the gesture.
  if not self.down then self.rackNext=nil end
  local y,h=294,c.height-42
  local x,w=c.x,c.w
  local sx,sw=10,x-16
  if c.portrait then
    sx=clamp(floor(d.x)-16,x+146,x+w-150)
    sw,w=x+w-sx,sx-x-6
  end
  focus.pane(sx,y,sw,h,true)
  focus.pane(x,y,w,h)
  local mapping=d.data=="sidechain" and "1/2 > AUX 3/4" or "1/2 > 1/2"
  focus.dropCancel(self,sx,y,sw,h,d.src,mapping,"lcd")
  focus.destinations(self,x+5,y+5,w-10,h-10,"RELEASE TO PREVIEW",d.src)
end

-- Reveal only once. The next wheel event must be free to scroll away.
-- Recheck the send fingerprint while lit, including after a native undo.
local function recentSend(self,s,c,indices)
  local g=s.recent
  if not g then return end
  if g.tr~=c.tr or c.now>=g.untilTime or not identitySame(self,g) then
    s.recent=nil
    return
  end
  if g.revealPair then
    local pair=g.revealPair
    g.revealPair=nil
    local row=g.idx
    if indices then
      row=nil
      for i,id in ipairs(indices) do if id==g.idx then row=i-1;break end end
      if not row then
        s.recent=nil
        local result=self.dropResult
        self:notice(string.format("SEND %02d > %02d / HIDDEN BY FILTER",
          get_tr_num(g.tr,"IP_TRACKNUMBER",0),get_tr_num(g.dest,"IP_TRACKNUMBER",0)))
        if result and self.showDropResult then
          self:showDropResult(result.title,"CH "..pair.."    HIDDEN BY FILTER",true)
        end
        return
      end
    end
    s.offsets[2]=clamp(s.offsets[2],max(0,row-c.rows+1),row)
  end
  return g.idx
end

local function drawWide(self,s,c)
  -- Releasing left together with a secondary click is still a cancel.
  -- The same click must not also reset whichever rail is now underneath.
  if self.sendCancelRight then self.sendCancelRight,self.right=nil,false end
  self.rackText={}
  self.rackFontSize=focus.sizes[2]
  if fit.sideTabs then
    -- The portrait tab strip has its own viewport. Move the side controls
    -- above the list so all names and signal paths can use the full width.
    local viewport=fit.parts[#fit.parts]
    viewport[3]=max(410,fit.sideTabs[3])
    c.x,c.w,c.portrait=8,viewport[3]-16,true
    c.short=c.height<320
  end
  local d=self.cargo
  if d and d.kind=="ROUTE" then
    if d.moved then return routeTargets(self,c,d) end
    self.wheel=0
  end
  if s.plan then
    s.peakRow=nil
    c.planInfo=self:routePlanInfo(s.plan)
    -- During preview the source card and counts follow the planned endpoint.
    -- The live project selection and the browser's filter remain untouched.
    c.tr=c.planInfo.srcValid and c.planInfo.src or nil
  else
    -- Another page may have handled the selection change already. The
    -- send list owns its viewport and must compare with its own last draw.
    local id=trackGuid(c.tr)
    if s.project~=self.proj or s.track~=c.tr or s.trackId~=id then
      if s.project and (self.left or self.right or self.wheel~=0) and self:hit(c.x,260,c.w,c.height) then
        self.left,self.right,self.wheel=false,false,0
        self:notice("TRACK CHANGED")
      end
      s.project,s.track,s.trackId=self.proj,c.tr,id
      s.offsets[2],s.index,s.peakRow,s.visible=0,nil,nil,{}
    end
  end
  local tr=c.tr
  local ns=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,0) or 0
  local nr=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,-1) or 0
  local nh=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,1) or 0
  c.ns,c.nr,c.nh=ns,nr,nh
  if not c.portrait and sidebarWide(self,s,c) then return end
  if s.plan then return drawPlan(self,s,c) end
  local total=ns+nr+nh
  local n,indices=c:filtered(s,total,function(i)
    local tag,labelStr,mute=route(self,tr,i,ns,nr)
    return (not s.kind or s.kind==tag) and
           (not s.mode or s.mode==(mute and "MUTED" or "ACTIVE")),labelStr
  end)
  c.total=n
  local stacked=c.portrait and c.w<610
  c.top=c.short and 350 or c.portrait and 363 or 326
  c.available=c.height-(c.top-260)-10
  local pitch=stacked and (fit.portrait and 49 or c.short and 50 or 52) or 38
  c.rows=clamp(c.available//pitch,1,60)
  c.rowH=min(stacked and 60 or 42,c.available//c.rows)
  local nameH=stacked and min(26,c.rowH//2-1) or c.rowH
  local controlH=stacked and c.rowH-nameH or c.rowH
  local function controlRow(y)
    return y+c.rowH-controlH
  end
  c.state,c.header,c.pager,c.expanded,c.offsets=s,headerWide,focus.rackPager,true,s.offsets
  local recent=recentSend(self,s,c,indices)
  local last=max(0,n-c.rows)
  local right=c.x+c.w-(last>0 and 16 or 0)
  local panX,volX,muteX,modeX,panBar,volBar,panW,volW=controls(right,c.portrait,stacked and c.w)
  local wheel=self.wheel
  -- Bind the wheel to the send under the pointer before begin() scrolls.
  -- A read-only row may scroll a writable send into the same coordinates.
  local wheelSend
  if wheel~=0 and tr and n>0 and self.y>=c.top and self.y<c.top+c.rows*c.rowH and
     self.x>=c.x and self.x<c.x+c.w then
    local at=clamp(s.offsets[2] or 0,0,last)
    local rw=floor((self.y-c.top)/c.rowH)
    local i=at+rw
    if i>=0 and i<n then
      local real=indices and indices[i+1] or i
      local _,_,_,_,kind,idx,map=route(self,tr,real,ns,nr)
      if kind==0 and not writeBlock(tr,idx) and not silentFaders(tr,idx,map) then
        local y=controlRow(c.top+rw*c.rowH)
        if self.y>=y+2 and self.y<y+controlH-2 and
          ((self.x>=volX and self.x<volX+volW) or (self.x>=panX and self.x<panX+panW)) then
          wheelSend=idx
        end
      end
    end
  end
  if wheelSend then self.wheel=0 end
  if self.point then self.point:scroll(c,indices,ns) end
  local ok=c:begin(n)
  if wheelSend then self.wheel=wheel end
  if not ok then return end
  if n==0 then
    s.peakRow,s.visible=nil,nil
    local msg=not tr and "SELECT A TRACK" or total==0 and "NO SENDS OR RECEIVES" or "NO MATCHES"
    if self.singlePage and c.available>=104 then
      local mid,cy=c.x+c.w//2,c.top+c.available//2
      -- A pair of unplugged jacks leaves room for the next useful action.
      for d=-1,1,2 do
        local color=d<0 and (night.on and MINT or TEAL) or accent()
        rect(mid+d*21-6,cy-33,13,10,color)
        rect(mid+d*12-3,cy-30,7,4,color)
        rect(mid+d*31-4,cy-29,9,2,color)
      end
      label(self,msg,c.x+8,cy-14,c.w-16,26,16,primary(),.5,true,"lcd")
      local help=not tr and "Use TRACKS to choose a source." or total==0 and
        "Choose SIDECHAIN or FX RETURN to preview a send." or "Use RESET to show all routes."
      label(self,help,c.x+8,cy+12,c.w-16,25,14,soft(),.5,false,"detail")
    else label(self,msg,c.x+8,c.top,c.w-16,c.available,17,soft(),.5) end
    return
  end
  local rh=controlH
  right=c.right
  local ctrlX=panX
  local bh=min(24,rh-6)
  local nameX=c.x+61
  local nameW=(stacked and right or ctrlX)-8-nameX
  local busy=self.routingDrag~=nil
  local box=c.scope
  if self.singlePage and not box then
    local top=c.top+(c.finish-c.at+1)*c.rowH+6
    local height=260+c.height-top-14
    if height>=50 then box={x=c.x+6,y=top,w=c.portrait and c.w-12 or min(c.w-12,400),h=min(92,height)} end
  end
  local monitor,priority,previous=nil,0,s.peakRow
  local inspecting=busy or self:hit(c.x+3,c.top,right-c.x-2,(c.finish-c.at+1)*c.rowH)
  s.visible=s.visible or {}
  s.peakRow=nil
  for i=c.at,c.finish do
    local real=indices and indices[i+1] or i
    local tag,_,mute,dest,kind,idx,map,name,number,from,to=route(self,tr,real,ns,nr)
    local rowY=c.top+(i-c.at)*c.rowH
    if self.point then self.point:route(c.x+3,rowY,right-c.x-2,c.rowH-1,tr,kind,idx,dest,from,to) end
    local y=controlRow(rowY)
    local cy=y+rh//2
    local by=cy-bh//2
    local p=signal(self,tr,dest,kind,map,mute)
    -- Keep the track number and channel pair intact at every width. The
    -- second copy of the meter can give way to the destination name.
    local pair=map and map.text
    local pairW=pair and 21+#pair*7 or 0
    local numberW=number and max(33,7+#number*8) or 0
    local room=nameW-numberW-pairW
    local mw=p and room>=142 and clamp(room-(stacked and 126 or 78),64,98) or 0
    local nameHot=dest and nameW>12 and self:hit(c.x+42,rowY,nameW-mw+19,nameH)
    if nameHot and not busy then self.hover=jumpHint(self,map,kind) end
    if i%2==0 then
      rect(c.x+3,rowY,right-c.x-2,c.rowH-1,c.stripe)
    end
    local over=self:hit(c.x+3,rowY,right-c.x-2,c.rowH-1)
    -- A native edit can replace the send under a stationary pointer
    -- between the displayed frame and the first click or wheel tick.
    local slot=i-c.at+1
    local old=s.visible[slot]
    if not old or old.dest~=dest or old.kind~=kind or old.idx~=idx or old.pair~=pair then
      if old and over and not busy and (self.left or self.right or wheelSend) then
        self.left,self.right,wheelSend=false,false,nil
        self:notice("SEND CHANGED")
      end
      s.visible[slot]={tr=tr,dest=dest,kind=kind,idx=idx,pair=pair}
    end
    local dragging=busy and kind==0 and self.routingDrag.idx==idx
    local added=kind==0 and idx==recent
    local linked
    -- Keep the last inspected connection visible when crossing the gap
    -- to its meter. Match live endpoints and channel pairs, never names.
    if box then
      local inspect=dragging or not busy and over
      local main=not map and dest and self:validTrack(dest)
      local keep=previous and previous.tr==tr and previous.dest==dest and previous.kind==kind
        and previous.idx==idx and previous.pair==pair
      linked=inspect or keep and not inspecting
      local rank=inspect and 5 or keep and 4 or added and 3 or p and 2 or main and 1 or 0
      if rank>priority then
        -- A hovered MIDI-only or non-stereo row owns the readout too.
        -- It must not inherit another send's stereo levels.
        priority,monitor=rank,p
        if main then
          monitor={from="1/2",to="1/2",main=true,muted=mute,
            source=kind==-1 and dest or tr,target=kind==-1 and tr or dest}
        end
        if monitor then monitor.route=tag.." "..number end
        s.peakRow=monitor and rank>=3 and s.visible[slot] or nil
      end
    end
    focus.rowTint(c.x+3,rowY,right-c.x-2,c.rowH-1,added,dragging or (not busy and over and dest))
    local color=port(c.x+8,rowY+nameH//2,kind,map and map.aux,mute)
    if stacked and ctrlX>c.x+21 then
      local px=c.x+(kind==-1 and 25 or 11)
      if ctrlX>px+6 then
        local alpha=linked and .82 or .42
        rect(px,rowY+nameH//2+5,1,cy-rowY-nameH//2-5,color,alpha)
        rect(px,cy,ctrlX-px-6,1,color,alpha)
      end
    end
    label(self,tag,c.x+31,rowY,26,nameH,0,color)
    if p then
      if mw>0 then
        local u,mid=nameX+nameW-mw,rowY+nameH//2
        focus.display(u,mid-10,mw,20,true)
        label(self,p.tag,u+2,mid-10,31,20,12,mute and night.soft or p.dst and PINK or MINT,.5,true,"lcd")
        lamps(not mute and p.live,u+35,mid,mw-39)
        local hint=p.dst and "AUX "..p.to.." / TOTAL TRACK PEAK" or
          p.src and "SOURCE "..p.from.." / AUX NEEDS MULTICHANNEL METERING" or "TRACK PEAKS UNAVAILABLE"
        self:hit(u,rowY,mw,nameH,hint)
      end
    end
    -- Keep channel mapping searchable in the full string. Reserve its
    -- width before ellipsising the destination, including for CJK names.
    local span=nameW-mw
    if number then
      label(self,number,nameX,rowY,numberW-4,nameH,14,linked and color or soft(),0,true,"lcd")
    end
    if pair and span>=pairW+numberW+32 then
      label(self,pair,nameX+span-pairW,rowY,pairW-6,nameH,14,mute and soft() or accent(),1,true,"lcd")
      span=span-pairW
    elseif pair then
      name=name.."  "..pair
    end
    label(self,name,nameX+numberW,rowY,span-numberW,nameH,18,mute and soft() or dest and primary() or soft(),0,stacked)
    if nameHot and self.left and self:same() and not busy then
      ui.hit(self,"ROUTING_WIDE","jump",dest)
      return
    end
    local blocked=kind==0 and writeBlock(tr,idx)
    if kind==0 and not blocked then
      local vol=r.GetTrackSendInfo_Value(tr,0,idx,"D_VOL") or 1
      local pan=r.GetTrackSendInfo_Value(tr,0,idx,"D_PAN") or 0
      local mode=r.GetTrackSendInfo_Value(tr,0,idx,"I_SENDMODE") or 0
      local k=focus.flat(self,muteX,by,MUTE_W,bh,"MUTE",mute and "UNMUTE SEND" or "MUTE SEND",
        mute and "switch" or "ghost",mute,false,13,nil,"rose")
      if k==1 and not busy then
        ui.hit(self,"ROUTING_WIDE","mute",{tr=tr,idx=idx,dest=dest,mute=mute})
        return
      end
      k=focus.flat(self,modeX,by,MODE_W,bh,modeName(mode),
        "POST OR PRE / RIGHT: CHOOSE MODE","tab",mode~=0,false,13)
      if not busy and k==1 then
        ui.hit(self,"ROUTING_WIDE","mode",{tr=tr,idx=idx,dest=dest,mode=mode})
        return
      elseif not busy and k==2 then
        ui.hit(self,"ROUTING_WIDE","modeMenu",{tr=tr,idx=idx,dest=dest,mode=mode})
        return
      end
      local disabled=silentFaders(tr,idx,map)
      if disabled then
        label(self,disabled,panX,y,muteX-panX-GAP,rh,14,soft(),.5,true,"lcd")
        if self:hit(panX,y,muteX-panX-GAP,rh,disabled) and (self.left or self.right) then self:notice(disabled) end
      else
        local nVol=fader_vol_to_norm(vol)
        local mod=onMac and "CMD" or "CTRL"
        local hotVol=self:hit(volX,y+2,volW,rh-4,"LEVEL / SHIFT+DRAG: FINE / "..mod.."+WHEEL: 0.1 DB / RIGHT: 0 DB")
        local knob,unity=floor(nVol*volBar+.5),floor(fader_vol_to_norm(1)*volBar+.5)
        local activeVol=busy and dragging and self.routingDrag.kind=="vol" or not busy and hotVol
        focus.rail(volX,cy,volBar,knob,mute and soft() or PINK,activeVol)
        if abs(knob-unity)>3 then rect(volX+unity,cy-6,1,12,soft(),.75) end
        readout(self,volX+volBar+4,y,volW-volBar-4,rh,dbText(vol),
          activeVol and accent() or mute and soft() or primary(),true)
        local nPan=(clamp(pan,-1,1)+1)/2
        local hotPan=self:hit(panX,y+2,panW,rh-4,"PAN / SHIFT+DRAG: FINE / "..mod.."+WHEEL: 1% / RIGHT: CENTER")
        local activePan=busy and dragging and self.routingDrag.kind=="pan" or not busy and hotPan
        focus.rail(panX,cy,panBar,floor(nPan*panBar+.5),mute and soft() or night.on and PERI or INDIGO,activePan,true)
        readout(self,panX+panBar+2,y,panW-panBar-2,rh,panText(pan),activePan and primary() or soft())
        if not busy and hotVol then
          if self.right then
            ui.hit(self,"ROUTING_WIDE","volReset",{tr=tr,idx=idx,dest=dest})
            return
          elseif self.left then
            ui.hit(self,"ROUTING_WIDE","start",{tr=tr,idx=idx,dest=dest,which="vol",barX=volX,barW=volBar})
            return
          elseif wheelSend==idx then
            ui.hit(self,"ROUTING_WIDE","wheelVol",{tr=tr,idx=idx,dest=dest,dir=wheel>0 and 1 or -1})
            return
          end
        end
        if not busy and hotPan then
          if self.right then
            ui.hit(self,"ROUTING_WIDE","panReset",{tr=tr,idx=idx,dest=dest})
            return
          elseif self.left then
            ui.hit(self,"ROUTING_WIDE","start",{tr=tr,idx=idx,dest=dest,which="pan",barX=panX,barW=panBar})
            return
          elseif wheelSend==idx then
            ui.hit(self,"ROUTING_WIDE","wheelPan",{tr=tr,idx=idx,dest=dest,dir=wheel>0 and 1 or -1})
            return
          end
        end
      end
    else
      local vol=r.GetTrackSendInfo_Value(tr,kind,idx,"D_VOL") or 1
      local pan=r.GetTrackSendInfo_Value(tr,kind,idx,"D_PAN") or 0
      local mode=kind~=1 and r.GetTrackSendInfo_Value(tr,kind,idx,"I_SENDMODE") or nil
      local tip=blocked or (kind==-1 and "RECEIVE / READ ONLY" or "HARDWARE / READ ONLY")
      if self:hit(ctrlX,y+2,right-ctrlX-2,rh-4,tip) and blocked and (self.left or self.right) then
        self:notice(blocked)
      end
      -- Readouts share the send columns but never look draggable.
      label(self,"PAN",panX,y,37,rh,13,soft(),0,true,"lcd")
      readout(self,panX+panBar+2,y,panW-panBar-2,rh,panText(pan),primary())
      label(self,"LEVEL",volX+8,y,52,rh,13,soft(),0,true,"lcd")
      readout(self,volX+volBar+4,y,volW-volBar-4,rh,dbText(vol),primary(),true)
      if mute then label(self,"MUTE",muteX,y,MUTE_W,rh,0,CORAL) end
      label(self,mode and modeName(mode) or "HW",modeX,y,MODE_W,rh,0,soft())
    end
  end
  if monitor and (not busy or priority==5) then
    if monitor.main then
      monitor.src,monitor.dst=peaks(monitor.source,0),peaks(monitor.target,0)
    end
    if self.rackNext then self.rackNext=min(self.rackNext,c.now+.06) end
    detail(self,monitor,box.x,box.y,box.w,box.h)
  elseif c.scope then
    label(self,"Click a name to jump",box.x+4,box.y,box.w-8,23,15,soft())
    label(self,"Drag or scroll to adjust",box.x+4,box.y+23,box.w-8,23,15,soft())
  end
end

local function initWide()
  return {open=false,offsets={[2]=0},query="",kind=nil,mode=nil}
end

ui.register{id="ROUTING",title="ROUTING",slot="embedded",state=function() return {query=""} end,draw=draw,hit=hit}
ui.register{id="ROUTING_WIDE",title="ROUTING",slot="embedded",state=initWide,draw=drawWide,hit=wideHit}
