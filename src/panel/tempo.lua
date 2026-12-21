-- One captured edit target per gesture. Changing the play position during a
-- drag cannot scatter tempo events across the following measures.
do
local r=reaper
local denominators={1,2,4,8,16,32,64}
local presets={{2,4},{3,4},{4,4},{5,4},{6,8},{7,8},{9,8},{12,8},{3,8},{5,8},{6,4},{7,4},{11,8}}
local function cent(v) return floor(v*100+.5) end
local function fmt(v) return string.format("%.2f",v) end
local function recordUndo(s)
  if r.Undo_OnStateChangeEx2 then r.Undo_OnStateChangeEx2(0,"MARINE - "..s,-1,-1) end
end
local function active(t)
  if not r.FindTempoTimeSigMarker then return nil end
  local idx=r.FindTempoTimeSigMarker(0,t+1e-7)
  if not idx or idx<0 then return nil end
  local ok,pos,_,_,bpm,n,d,linear=r.GetTempoTimeSigMarker(0,idx)
  if ok then return {id=idx,t=pos,bpm=bpm,n=n,d=d,linear=linear} end
end
function work:singleTempo()
  local n=r.CountTempoTimeSigMarkers and r.CountTempoTimeSigMarkers(0) or 0
  return n==0 or (n==1 and active(0)~=nil)
end
function work:anchor(st,mode)
  local count=r.CountTempoTimeSigMarkers and r.CountTempoTimeSigMarkers(0) or 0
  local bar=self:measure(st.pos)
  local first=mode=="start" or (mode~="bar" and self:singleTempo())
  local t=first and 0 or self:bar(bar) or 0
  local prev=active(t)
  -- For BPM only, prefer an existing tempo event later in this measure.
  if not mode and not first then
    local under=active(st.pos)
    if under and under.t>t+1e-7 then t=under.t;prev=under end
  end
  local at=prev and abs(prev.t-t)<1e-6
  local n,d,bpm=st.ts_num,st.ts_den,st.bpm
  if r.TimeMap_GetTimeSigAtTime then n,d,bpm=r.TimeMap_GetTimeSigAtTime(0,t) end
  return {t=t,bar=first and 0 or bar,plain=count==0 and first,proj=self.proj,
    n=at and prev.n or 0,d=at and prev.d or 0,linear=prev and prev.linear or false,
    original=at and prev.bpm or bpm,sigN=n,sigD=d,exists=at}
end
function work:tempoWrite(a,bpm,n,d)
  if not self:same() or a.proj~=self.proj or (r.GetPlayState()&4)~=0 then return false end
  if not bpm or bpm<1 or bpm>960 then self:notice("BPM 1.00 - 960.00");return false end
  if not n and a.plain then
    r.SetCurrentBPM(0,bpm,false)
  else
    local v=active(a.t)
    local at=v and abs(v.t-a.t)<1e-6
    if a.exists and not at then self:notice("TEMPO MAP CHANGED");return false end
    local ok=r.SetTempoTimeSigMarker(0,at and v.id or -1,a.t,-1,-1,bpm,n or a.n,d or a.d,a.linear)
    if not ok then self:notice("TEMPO EDIT REJECTED");return false end
    a.exists=true
  end
  a.last=bpm
  if r.UpdateTimeline then r.UpdateTimeline() end
  return true
end
function work:writeOnce(a,bpm)
  if abs(bpm-a.original)<1e-7 then return true end
  if not self:tempoWrite(a,bpm) then return false end
  recordUndo("BPM "..fmt(bpm))
  self:notice("BPM "..fmt(bpm).." / BAR "..(a.bar+1))
  return true
end
function work:finishDrag()
  local a=self.dragBpm
  if not a then return end
  self.dragBpm=nil;fit.drag=nil
  if drag_mode=="bpm" then drag_mode=nil end
  if a.last and self:same() and a.proj==self.proj then
    recordUndo("Adjust BPM")
    self:notice("BPM "..fmt(a.last).." / BAR "..(a.bar+1))
  end
end
function work:clearTempo()
  self:finishDrag()
  self.edit=nil;self.firstClick=nil;self:cancelTap()
end
-- Consume the complete keyboard stream before shortcut dispatch, including R / L / Space.
function work:editKey(ch)
  local ed=self.edit
  if not ed then return false end
  if not self:same() or ch==27 or (r.GetPlayState()&4)~=0 then self.edit=nil;return true end
  if ch==13 or ch==10 then
    local v=tonumber(ed.s)
    if v and v>=1 and v<=960 and self:writeOnce(ed.a,cent(v)/100) then self.edit=nil
    else ed.bad=true;ed.select=true;self:notice("BPM 1.00 - 960.00") end
    return true
  end
  if ch==0 then return true end
  if ch==1 then ed.select=true;return true end
  local s,pos=ed.s,ed.pos
  if ch==1818584692 or ch==1919379572 then
    ed.pos=clamp(pos+(ch==1818584692 and -1 or 1),0,#s);ed.select=false;return true
  end
  if ed.select then s="";pos=0 end
  if ch==8 then
    if pos>0 then s=s:sub(1,pos-1)..s:sub(pos+1);pos=pos-1 end
  elseif ch==6579564 or ch==127 then s=s:sub(1,pos)..s:sub(pos+2)
  elseif ch==46 or ch==44 or (ch>=48 and ch<=57) then
    local c=ch==44 and "." or string.char(ch)
    if c=="." and s=="" then s="0";pos=1 end
    s=s:sub(1,pos)..c..s:sub(pos+1);pos=pos+1
    if not (s:match("^%d?%d?%d?$") or s:match("^%d?%d?%d?%.%d?%d?$")) then return true end
  else return true end
  ed.s=s;ed.pos=pos;ed.select=false;ed.bad=false
  return true
end
local function dotX(b) return b.x+(b.w>120 and 65 or 39) end
function work:tempoInput(st,b,now,mx,my,click,rclick,down,wheel)
  local hot=inside(b,mx,my)
  local fine=mx>=dotX(b)+2
  if st.recing then self:clearTempo();return end
  if self.edit and (rclick or (click and not hot)) then self.edit=nil end
  if self.edit then return end
  if hot and rclick then self:clearTempo();return end
  if self.dragBpm then
    local a=self.dragBpm
    if not down then self:finishDrag();return end
    local delta=(a.y-GFX.mouse_y)/(4*fit.ratio)
    local steps=delta<0 and -floor(-delta) or floor(delta)
    if steps~=a.steps then
      self.firstClick=nil
      a.steps=steps
      local v=clamp(cent(a.original)+steps*(a.fine and 1 or 100),100,96000)/100
      if a.last~=v and not self:tempoWrite(a,v) then self:finishDrag() end
    end
    return
  end
  if not hot then
    if click then self.firstClick=nil end
    return
  end
  if click and self.preview then
    self:writeOnce(self:anchor(st),self.preview);self:cancelTap();self.firstClick=nil
  elseif click then
    local a=self:anchor(st)
    if self.firstClick and now-self.firstClick<.38 then
      local s=fmt(a.original)
      self.edit={a=a,s=s,pos=#s,select=true}
      self.firstClick=nil;self.msg=nil
    else
      self.firstClick=now
      a.y=GFX.mouse_y;a.fine=fine;a.steps=0
      self.dragBpm=a;drag_mode="bpm"
    end
  elseif wheel~=0 and not self.preview then
    local a=self:anchor(st)
    local v=cent(a.original)+(wheel>0 and 1 or -1)*(fine and 1 or 100)
    self:writeOnce(a,clamp(v,100,96000)/100)
    self.firstClick=nil
  end
end
function work:tempoTip(hot,st,mx,b)
  if self.edit then return self.edit.bad and "ENTER 1.00 TO 960.00" or "ENTER OK / ESC CANCEL" end
  if self.dragBpm then return (self.dragBpm.fine and "STEP 0.01" or "STEP 1.00").." / BAR "..(self.dragBpm.bar+1) end
  if hot then
    if st.recing then return "LOCKED WHILE RECORDING" end
    if self.preview then return "APPLY / RIGHT CANCEL" end
    return (mx>=dotX(b)+2 and "0.01" or "1.00").." / DBL TYPE / "..(self:singleTempo() and "ALL" or ("B"..st.disp_bar))
  end
end
function work:plate(st,b,hot,mx,now)
  local x,y,w,h=b.x,b.y,b.w,b.h
  local full=w>120
  local d=full and 3 or 2
  local z=dotX(b)
  local base=y+floor((h-7*d)/2)
  local a=self.dragBpm
  local ed=self.edit
  local active=ed or a or self.preview
  local tint=ed and ed.bad and CORAL or active and MINT or YELLOW
  rect(x,y,w,h,C(34,28,62))
  frame(x,y,w,h,(hot and not active) and WHITE or tint,.98,2)
  if ed then
    local tx=x+6
    if ed.select then rect(tx-1,base-2,max(4,px_w(ed.s,d)+3),7*d+4,INDIGO) end
    px(ed.s,tx,base,d,tint)
    if not ed.select then
      rect(tx+(ed.pos>0 and px_w(ed.s:sub(1,ed.pos),d)+1 or 0),base-1,1,7*d+2,IVORY)
    end
  else
    local v=self.preview or (a and (a.last or a.original)) or st.bpm
    local whole,dec=fmt(v):match("^(%d+)%.(%d%d)$")
    whole=whole or "---";dec=dec or "--"
    local fine=(a and a.fine) or (not a and mx>=z+2)
    local focus=(hot or a) and not self.preview and not st.recing
    px_r(whole,z-d,base,d,(focus and not fine) and IVORY or tint)
    px(".",z,base,d,tint)
    px(dec,z+3*d,base,d,(focus and fine) and IVORY or tint)
    if focus then
      rect(fine and z+3*d or z-18*d,base+7*d+2,(fine and 11 or 17)*d,1,MINT)
    end
  end
  local label=ed and "SET" or self.preview and "APPLY" or "BPM"
  px_r(label,x+w-4,y+(full and 8 or 12),1,active and MINT or IVORY)
  if full then px_r(st.ts_num.."/"..st.ts_den,x+w-5,y+21,1,LAV) end
end

local function denIndex(d)
  for i,v in ipairs(denominators) do if v==d then return i end end
end
function work:setBeat(a,n,d)
  if not n or not d or n%1~=0 or n<1 or n>32 or not denIndex(d) then
    self:notice("USE 1-32 / 1 2 4 8 16 32 64");return false
  end
  if a.sigN==n and a.sigD==d then return true end
  if self:tempoWrite(a,a.original,n,d) then
    recordUndo("Time signature "..n.."/"..d)
    self:notice(n.."/"..d.." FROM BAR "..(a.bar+1))
    return true
  end
  return false
end
function work:beatMenu(st,forceBar)
  local mode=(forceBar or not self:singleTempo()) and "bar" or "start"
  for _=1,8 do
    local a=self:anchor(st,mode)
    local labels={"#从第 "..(a.bar+1).." 小节起",mode=="start" and "改为从当前小节起" or "改为从工程开头起",""}
    for _,v in ipairs(presets) do
      labels[#labels+1]=(a.sigN==v[1] and a.sigD==v[2] and "!" or "")..v[1].."/"..v[2]
    end
    labels[#labels+1]="";labels[#labels+1]="自定义拍号..."
    GFX.x,GFX.y=fit:point(self.x,self.y)
    local k=GFX.showmenu(table.concat(labels,"|"))
    if not self:same() then return end
    if k==2 then mode=mode=="bar" and "start" or "bar"
    elseif presets[k-2] then
      local v=presets[k-2];return self:setBeat(a,v[1],v[2])
    elseif k==#presets+3 then
      local ok,s=r.GetUserInputs("MARINE  /  BAR "..(a.bar+1),1,"拍号（如 7/8）",a.sigN.."/"..a.sigD)
      if ok then
        local n,d=s:match("^%s*(%d+)%s*/%s*(%d+)%s*$")
        self:setBeat(a,tonumber(n),tonumber(d))
      end
      return
    else return end
  end
end
function work:beatInput(st,mx,my,click,right,wheel,shift,full)
  self.x,self.y=mx,my
  local x=full and 270 or 676+fit.middle
  local y=full and 250 or 32
  local w=full and 302 or 163+fit.side
  local h=full and 42 or 42
  self.beatHover,self.beatIndex=nil,nil
  if mx<x or mx>=x+w or my<y or my>=y+h or self.dragBpm then return end
  if st.recing then self.beatHover="LOCKED WHILE RECORDING";return end
  local head=(full and mx<320) or (not full and my<51)
  if right or (head and click) then self:beatMenu(st,shift);return end
  if head then
    self.beatHover="METER / SHIFT WHEEL UNIT"
    if wheel~=0 then
      local a=self:anchor(st,self:singleTempo() and "start" or "bar")
      local dir=wheel>0 and 1 or -1
      local d=denominators[clamp((denIndex(a.sigD) or 3)+dir,1,#denominators)]
      self:setBeat(a,shift and a.sigN or clamp(a.sigN+dir,1,32),shift and d or a.sigD)
    end
    return
  end
  local n=clamp(st.ts_num,1,32)
  local step,origin=self:lightSpacing(n,full)
  local i=floor((mx-origin)/step+.5)
  if i>=0 and i<n then
    self.beatIndex=i+1
    self.beatHover="GO TO BEAT "..(i+1).." / R METER"
    if click and r.TimeMap2_beatsToTime then
      seek_to(r.TimeMap2_beatsToTime(0,i,self:measure(st.pos)))
    end
  elseif click then self:beatMenu(st,shift) end
end
function work:lightSpacing(n,full)
  if full then return min(34,floor(230/max(1,n-1))),330+(n<=8 and 7 or 3) end
  return min(26,floor(144/max(1,n-1)))+floor(fit.side/max(1,n-1)),684+fit.middle+(n<=6 and 4 or n<=9 and 3 or n>20 and 1 or 2)
end
end
