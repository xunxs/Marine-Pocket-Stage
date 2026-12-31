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
  local tint=ed and ed.bad and CORAL or active and MINT or night.on and YELLOW or night.goldHi
  rect(x,y,w,h,night.on and night.bg or C(34,28,62))
  frame(x,y,w,h,(hot and not active) and WHITE or tint,.98,2)
  if ed then
    local tx=x+6
    if ed.select then rect(tx-1,base-2,max(4,px_w(ed.s,d)+3),7*d+4,INDIGO) end
    px(ed.s,tx,base,d,tint)
    if not ed.select then
      rect(tx+(ed.pos>0 and px_w(ed.s:sub(1,ed.pos),d)+1 or 0),base-1,1,7*d+2,IVORY)
    end
  elseif fit.classicPortrait and self.preview then
    -- Tap confirmation owns the whole plate. There is no fine/coarse
    -- split until it is applied or cancelled, so stamp one aligned value.
    fit:letter(fmt(self.preview),x+3,y,49,h,16,IVORY)
    fit:letter("APPLY",x+55,y,40,h,9,MINT)
    return
  else
    local v=self.preview or (a and (a.last or a.original)) or st.bpm
    local whole,dec=fmt(v):match("^(%d+)%.(%d%d)$")
    whole=whole or "---";dec=dec or "--"
    local fine=(a and a.fine) or (not a and mx>=z+2)
    local focus=(hot or a) and not self.preview and not st.recing
    local main,frac=(focus and not fine) and IVORY or tint,(focus and fine) and IVORY or tint
    if fit.legends and not full then
      local size=clamp(floor(fit.tempoWidth/8),9,16)
      fit:letter(whole,x+3,y,z-x-5,h,size,main,1)
      fit:letter(".",z-1,y,6,h,size,tint)
      fit:letter(dec,z+6,y,22,h,size,frac,0)
    else
      px_r(whole,z-d,base,d,main)
      px(".",z,base,d,tint)
      px(dec,z+3*d,base,d,frac)
    end
    if focus then
      rect(fine and z+3*d or z-18*d,base+7*d+2,(fine and 11 or 17)*d,1,MINT)
    end
  end
  local label=ed and "SET" or self.preview and "APPLY" or "BPM"
  if full or not fit:letter(label,x+w-29,y,25,h,9,active and MINT or IVORY,.5) then
    px_r(label,x+w-4,y+(full and 8 or 12),1,active and MINT or IVORY)
  end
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
-- The repeat key and the wing use the same loop points, even when the
-- native time selection is unlinked. Only format a range while it matters.
local function spanText(self,a,b)
  if not a or not b or b<=a then return "EMPTY" end
  local i,j=self:barSpan(a,b)
  if i then
    local bars="B"..(i+1)..(j>i+1 and "-"..j or "")
    if #bars<=6 or not fit.legends then return bars end
    return (j-i).."B"
  end
  local sec=b-a
  if sec<.01 then return "<.01S" end
  if sec>=60 then return fmt_time(sec):match("^[^.]+") end
  return fmt(sec):gsub("%.?0+$","").."S"
end
function work:repeatInfo(st,fallback)
  if fit.focused or fit.nano then return fallback end
  if not (r.GetSet_LoopTimeRange2 and r.GetSetRepeatEx) then return fallback end
  local a,b,on=self:range()
  st.loopA,st.loopB,st.repeatOn=a,b,on==1
  if st.repeatOn then st.repeatLabel=spanText(self,a,b) end
  return st.repeatOn
end
local function signatureBox(st)
  local x=fit.middle
  if not fit.legends then return 708+x,49 end
  if fit.nano then return 736+x,70 end
  return (fit.classicPortrait and 725 or 719)+x,(st.ts_num>=10 and st.ts_den>=10) and 62 or 50
end
local function returnPoint(self,st)
  if st.repeatOn and st.loopB>st.loopA then return "LOOP",st.loopA end
  local v=self:currentSection(st.pos)
  if v then return "REGION",v.a end
  return "BAR",self:bar(st.disp_bar-1)
end

function work:beatInput(st,mx,my,click,right,wheel,shift,full)
  self.x,self.y=mx,my
  local x=full and 270 or 676+fit.middle
  local y=full and 250 or 32
  local w=full and 302 or 163+fit.side
  local h=42
  self.beatHover,self.beatIndex,self.wingHot,self.meterHot=nil,nil,nil,nil
  if fit.portrait and not full and fit.parts[fit.hover]==fit.portrait.beats and my>=52 and my<70 then
    local n=clamp(st.ts_num,1,32)
    local step,origin=self:lightSpacing(n,false)
    mx=origin+step*clamp(floor((mx-676)*n/163),0,n-1)
  end
  if not full and mx>=839+fit.extra and mx<911+fit.extra and my>=40 and my<70 and not self.dragBpm then
    if st.recing then self.beatHover="LOCKED WHILE RECORDING";return end
    local kind,pos=returnPoint(self,st)
    if pos then
      self.wingHot=true
      self.beatHover=kind.." START  "..fmt_time(pos)
      st.cue=kind.." "..fmt_time(pos)
      if click and self:same() then seek_to(pos) end
    end
    return
  end
  if mx<x or mx>=x+w or my<y or my>=y+h or self.dragBpm then return end
  if st.recing then self.beatHover="LOCKED WHILE RECORDING";return end
  local head=(full and mx<320) or (not full and my<51)
  if not full and head then
    local bx,bw=signatureBox(st)
    if mx>=bx+bw+1 then
      -- The range is a readout, never a time signature wheel target.
      if st.repeatLabel then self.beatHover=st.loopB>st.loopA and
        ("LOOP "..fmt_time(st.loopA).." - "..fmt_time(st.loopB)) or "REPEAT ON / NO RANGE" end
      return
    end
  end
  self.meterHot=head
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
  if not full and wheel~=0 and not click then
    local delta=(wheel>0 and 1 or -1)*(shift and 4 or 1)
    self.beatHover=delta>0 and "NEXT BAR / SHIFT 4 BARS" or "PREV BAR / SHIFT 4 BARS"
    if self:same() then jump_bars(delta,st) end
    return
  end
  local n=clamp(st.ts_num,1,32)
  local step,origin=self:lightSpacing(n,full)
  local i=floor((mx-origin)/step+.5)
  if i>=0 and i<n then
    self.beatIndex=i+1
    self.beatHover="GO TO BEAT "..(i+1)..(full and " / R METER" or " / WHEEL BAR")
    if click and r.TimeMap2_beatsToTime then
      seek_to(r.TimeMap2_beatsToTime(0,i,self:measure(st.pos)))
    end
  elseif click then self:beatMenu(st,shift) end
end
function work:lightSpacing(n,full)
  if full then return min(34,floor(230/max(1,n-1))),330+(n<=8 and 7 or 3) end
  return min(26,floor(144/max(1,n-1)))+floor(fit.side/max(1,n-1)),684+fit.middle+(n<=6 and 4 or n<=9 and 3 or n>20 and 1 or 2)
end
-- Reuse the beat row for the command under the pointer. A long name
-- gets the normal delayed detail, never an extra permanent status bar.
function work:workflowTip(st,p,clickOn,dirty,undo)
  if p.id=="undo" and r.Undo_CanUndo2 then
    if not undo then st.cue="NO UNDO";return "NOTHING TO UNDO" end
    st.cue=undo:gsub("^MARINE %- ",""):gsub("^MARINE Rack / ","")
    return "UNDO / "..undo
  elseif p.id=="save" then
    local _,path
    if r.EnumProjects then _,path=r.EnumProjects(-1,"") end
    local name=path and path:match("([^/\\]+)$")
    st.cue=name or "UNTITLED"
    return (dirty and "SAVE / " or "SAVED / ")..(name or "UNTITLED")
  elseif p.id=="click" then
    st.cue=clickOn and "CLICK ON" or "CLICK OFF"
  elseif p.id=="loop" and st.loopA then
    if st.loopB>st.loopA then
      st.cue=fmt_time(st.loopA).."-"..fmt_time(st.loopB)
      return (st.repeatOn and "LOOP ON" or "LOOP OFF").." / "..st.cue
    else st.cue="NO LOOP RANGE" end
  end
  return p.tip
end

-- Leave the clock alone if the entire preview fits next to the wings.
-- Longer or multilingual labels retain the existing full detail on dwell.
function work:beatTip(st,tip)
  if not st.cue or fit.nano or not tip then return tip end
  if st.cue:match("^%d%d:%d%d%.%d%d%-%d%d:%d%d%.%d%d$") then return end
  if st.cue:find("[\128-\255]") or #st.cue>(fit.legends and 14 or 24) then return tip end
end

function work:drawBeat(st)
  local x=680+fit.middle
  local bx,bw=signatureBox(st)
  local tag=st.ts_num.."/"..st.ts_den
  if fit.legends then
    local left,y,h=x,33,18
    if fit.classicPortrait then left,y,h=x-4,32,20 end
    fit:letter("BEAT",left,y,bx-left-2,h,9,ICE,0)
    rect(bx,33,bw,18,self.meterHot and INDIGO or LCDDIM,.88)
    fit:letter(tag,bx+2,y,bw-14,h,10,IVORY)
    for j=0,3 do rect(bx+bw-11+j,40+j,7-j*2,1,ICE) end
  else
    px("BEAT",x,38,1,LAV,.95)
    rect(bx,34,bw,15,self.meterHot and INDIGO or LCDDIM,.88)
    px(tag,bx+4,38,1,PINK_LL)
    for j=0,2 do rect(bx+bw-10+j,40+j,5-j*2,1,ICE) end
  end
  local edge=836+fit.extra
  if st.repeatLabel then
    local ink=st.loopB>st.loopA and YELLOW_L or PINK
    local left=bx+bw+5
    if not fit:letter(st.repeatLabel,left,33,edge-left,18,9,ink,0) then
      px(fit_px(st.repeatLabel,edge-left,1),left,38,1,ink)
    end
  end
  local nb=clamp(st.ts_num,1,32)
  local step,first=self:lightSpacing(nb,false)
  local rad=nb<=6 and 4 or nb<=9 and 3 or nb>20 and 1 or 2
  local compound=st.ts_den==8 and nb>=6 and nb%3==0
  if st.cue then
    local ink=self.wingHot and PINK_LL or ICE
    if not fit:letter(st.cue,x,52,edge-x,20,10,ink,0) then self:text(st.cue,x,58,edge-x,ink) end
  else
    for i=1,nb do
      local lx=first+(i-1)*step
      local hot=self.beatIndex==i
      local accent=i==1 or compound and (i-1)%3==0
      -- Static targets, including during playback. Only the pointer
      -- highlights one. The transport already reports the current beat.
      local ink=hot and MINT or accent and PINK_D or LAV
      circle_fill(lx,60,rad,ink,hot and .95 or .78)
      if rad>=3 then
        circle_fill(lx,60,rad-1,night.blue and C(16,34,63) or night.on and C(29,34,59) or C(46,38,84))
        if hot then circle_fill(lx,60,1,ink,.95) end
      end
    end
  end
  spr("heart",862+fit.extra,45,3,self.wingHot and PINK or night.on and C(149,137,172) or LAV,
    (self.wingHot or night.on) and 1 or .78)
end
end
