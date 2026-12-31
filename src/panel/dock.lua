-- A dock ID identifies a tab group, not a screen edge. Only move our own
-- gfx window. The host and its other tabs retain their size and position.
do
  local r=reaper
  local function side(id)
    return r.DockGetPosition and r.DockGetPosition((id>>8)&255) or -1
  end

  -- Same spare slot as the two fresh profiles. Never redirect a docker
  -- containing someone else's tabs (including a closed tab's saved home).
  local leftID=1+(14<<8)
  local ns,once="MarinePocketStage","openLeftOnce"
  local function unusedLeftSlot()
    if not (r.get_config_var_string and r.set_config_var_string and r.get_ini_file)
        or side(leftID)~=0 or r.get_config_var_string("dockermode14")
        or r.get_config_var_string("dockersel14") then return false end
    local f=io.open(r.get_ini_file(),"r")
    if not f then return false end
    local prefs=false
    for line in f:lines() do
      if line:match("^%s*%[") then prefs=line:lower():match("^%s*%[reaperdockpref%]") end
      if prefs and line:match("=.*%s14%s*$") then f:close();return false end
    end
    f:close()
    return true
  end

  local function prepareLeft()
    local manual=(fit.returnDock and "先点粉色小窗回到原停靠区。" or "")..
      "按住 MARINE // POCKET STAGE 标签，拖到 REAPER 主窗口最左边缘，出现竖向高亮后松开。"
    if not unusedLeftSlot() then
      r.MB(manual.."\n\n如果左侧太窄，向右拖动分隔线即可加宽。","MARINE · 停靠到左侧",0)
      return
    end
    -- REAPER reads the edge and initial width at startup. Its global
    -- 'Docker: Show in left' action can move the mixer instead of our tab.
    if r.MB("要为掌机启用空闲的左侧停靠区吗？\n\n现在先打开靠左浮窗，下次启动 REAPER 时自动停靠。\n\n也可以点“否”后手动停靠。"..manual,
        "MARINE · 首次停靠到左侧",4)~=6 then return end
    if r.set_config_var_string("dockermode14","1",3)~=3 then
      r.MB(manual,"MARINE · 停靠到左侧",0)
      return
    end
    if not r.get_config_var_string("dockheight_l") then
      r.set_config_var_string("dockheight_l","520",3)
    end
    r.SetExtState(ns,once,"1",true)
    return "left"
  end

  if r.GetExtState and r.GetExtState(ns,once)=="1" then
    if side(leftID)==1 then
      GFX.dock(leftID)
      r.DeleteExtState(ns,once,true)
    elseif not r.get_config_var_string or select(2,r.get_config_var_string("dockermode14"))~="1" then
      r.DeleteExtState(ns,once,true)
    end
  end

  local function choose(dock)
    local names={fit.returnDock and "回到原停靠区" or "打开竖排浮窗","靠左浮窗","靠右浮窗"}
    if fit.returnDock and side(fit.returnDock)==1 then names[1]="回到左侧停靠区" end
    local targets={"toggle","left","right"}
    local seen={}
    -- Prefer the original slot and avoid the mixer's usual slot if possible.
    for i=1,16 do
      local id=1+((i%16)<<8)
      local pos=side(id)
      if not seen[pos] or id==fit.returnDock or (id==513 and seen[pos]~=fit.returnDock) then seen[pos]=id end
    end
    local labels={[1]="停靠到左侧",[3]="停靠到右侧",[0]="停靠到底部"}
    for _,pos in ipairs({1,3,0}) do
      if pos==1 and not seen[pos] then
        local pending=r.GetExtState and r.GetExtState(ns,once)=="1"
        names[#names+1]=pending and "#下次启动时停靠到左侧" or "停靠到左侧…"
        targets[#targets+1]=not pending and "prepareLeft" or false
      elseif seen[pos] and ((dock&1)==0 or side(dock)~=pos) and seen[pos]~=fit.returnDock then
        names[#names+1]=labels[pos]
        targets[#targets+1]=seen[pos]
      end
    end
    GFX.x,GFX.y=GFX.mouse_x,GFX.mouse_y
    return targets[GFX.showmenu(table.concat(names,"|"))]
  end

  function fit:dockTip(text,edge)
    if not r.TrackCtl_SetToolTip or not r.GetMousePosition or self.dockHint==text then return end
    local x,y=r.GetMousePosition()
    if edge and GFX.clienttoscreen then x,y=GFX.clienttoscreen(GFX.w,GFX.h//2) end
    r.TrackCtl_SetToolTip(text or "",x+12,y+20,false)
    self.dockHint=text
  end

  -- Run outside painting. Changing docker invalidates the client and mouse map.
  function fit:moveDeck(dock)
    local where=self.dockRequest
    self.dockRequest=nil
    self:dockTip(nil)
    if where=="menu" then where=GFX.showmenu and choose(dock) end
    if where=="prepareLeft" then where=prepareLeft() end
    if not where then return end
    if where=="toggle" and self.returnDock then where=self.returnDock end
    self.dockTried=true
    if type(where)=="number" then
      -- The destination ID may change one paint before its dimensions.
      self.pendingDock={w=GFX.w,h=GFX.h,untilTime=r.time_precise()+.25}
      self.leftHintUntil=side(where)==1 and r.time_precise()+5 or nil
      GFX.dock(where)
    else
      local l,t,bx,by=0,0,1280,900
      local x,y=0,0
      if r.GetMousePosition then x,y=r.GetMousePosition() end
      if r.my_getViewport then l,t,bx,by=r.my_getViewport(0,0,0,0,x,y,x+1,y+1,true) end
      local w,h=clamp(bx-l-32,340,560),clamp(abs(by-t)-96,510,1200)
      local pos=side(dock)
      local left=where=="left" or (where=="toggle" and (pos==1 or (pos~=3 and x<(l+bx)/2)))
      local xx,yy=left and l+16 or bx-w-16,(by+t-h)//2
      if (dock&1)~=0 then
        self.returnDock=dock
        self.homeView={manual=self.wantFocus,auto=self.autoFocus}
        self.autoFocus=nil
        GFX.dock(0)
      end
      GFX.init("",w,h,0,xx,yy)
      self.floatBox={w,h,xx,yy}
    end
    canvas.lastDock=GFX.dock(-1)
    self.returnSide=self.returnDock and side(self.returnDock)
    self.ww,work.rackNext=nil,nil
  end

  -- The four pages share a tab row. Decide from the space an unfolded deck
  -- would leave, never from the active page or the current folded height.
  function fit:ribbonRow(w)
    return clamp(floor(w/18),21,32)
  end

  -- A tab dragged free of its docker can be resized without using our own
  -- portrait command. Keep the 660 x 462 standalone design at native size.
  function fit:smallWindow(ww,hh,ratio)
    return self.singlePage and (ww<610*ratio or hh<398*ratio or hh>=ww*1.2)
  end

  function fit:windowFocus(dock,ww,hh,ratio,now)
    local attached=(dock&1)~=0
    if attached and self.returnDock then
      self.wantFocus,self.autoFocus=self.homeView.manual,self.homeView.auto
      self.returnDock,self.returnSide,self.homeView,self.floatBox=nil,nil,nil,nil
    end
    local pending=self.pendingDock
    if pending and ww==pending.w and hh==pending.h and now<pending.untilTime then
      return self.focused
    end
    self.pendingDock=nil
    local w,h=floor(ww/ratio+.5),floor(hh/ratio+.5)
    local short=false
    local portrait=attached or self.floatBox or self:smallWindow(ww,hh,ratio)
    if self.singlePage and portrait and w>=340 and w<720 and
        h>=480 and h*1.2>=w then
      local room=h-self:pocketHeight(w,h)
      short=room*max(480,w)<self.stackMin*w
    end
    -- nil outside the small size range, false after an explicit unfold.
    if not short then self.autoFocus=nil
    elseif self.autoFocus==nil then self.autoFocus=true end
    -- Leave room for the header, seven results and one line of audition
    -- controls. A newly visible but tiny rack is still too small for search.
    local find=work.pageStates and work.pageStates.GLOBAL_SEARCH
    if self.singlePage and find and find.open then
      local room=self:deckRoom(max(1,w),max(1,h),true)
      find.fromDeck=room<188 or not (portrait or w/h>=1.95)
      if room<266 or find.fromDeck then return true end
    end
    return self.wantFocus or self.autoFocus or false
  end

  function fit:setFocus(on)
    self.wantFocus=on
    if self.autoFocus~=nil then self.autoFocus=false end
  end

  -- Miniature stage with the destination pane lit, plus a separate menu notch.
  local function key(x,y,hot,menu)
    local ink=fit.returnDock and PINK or MINT
    local line=hot and WHITE or PERI
    rect(x+3,y,42,22,line,.86)
    rect(x,y+3,48,16,line,.86)
    rect(x+3,y+1,42,20,LCDBG)
    rect(x+1,y+3,46,16,LCDBG)
    rect(x+3,y+1,42,1,WHITE,.32)
    if hot then rect(x+(menu and 32 or 2),y+3,menu and 14 or 29,16,ink,.19) end
    frame(x+6,y+4,21,14,ICE)
    if fit.returnSide==0 or fit.returnSide==2 then rect(x+8,y+(fit.returnSide==0 and 12 or 6),17,4,ink)
    else rect(x+(fit.returnSide==3 and 20 or 8),y+6,5,10,ink) end
    rect(x+31,y+4,1,14,PERI,.56)
    for i=0,3 do rect(x+35+i,y+9+i,8-2*i,1,menu and ink or WHITE) end
    spr("spark",x+22,y+1,1,YELLOW_L)
  end

  function fit:dockKey(cx,mx,my,click,right)
    if not self.singlePage or not self.canDock then self:dockTip(nil);return end
    local x=cx-99
    local hot=mx>=x-2 and mx<x+51 and my>=0 and my<27 and not work.cargo and not drag_mode
    local menu=hot and mx>=x+31
    key(x,3,hot,menu)
    self:dockTip(hot and (menu and "选择浮窗或停靠位置" or self.returnDock and "回到原停靠区" or "打开竖排浮窗") or nil)
    if not hot then return end
    if click or right then self.dockRequest=(right or menu) and "menu" or "toggle" end
    return menu and "DOCK POSITION" or self.returnDock and "RETURN TO DOCK" or "PORTRAIT WINDOW"
  end

  -- REAPER can open a fresh side docker only 59 px wide. Never squeeze
  -- the 926 px stage into that sliver or hit-test its invisible controls.
  function fit:rail(ww,hh,ratio,dock)
    if not self.singlePage or not self.canDock then return end
    local w,h=floor(ww/ratio),floor(hh/ratio)
    if w>=340 and h>=94 then return end
    if fit.pointDeck then fit.pointDeck:close() end
    if self.ww~=ww or self.hh~=hh or self.ratio~=ratio then
      local gs=work.pageStates and work.pageStates.GLOBAL_SEARCH
      if gs and gs.open then work:globalCollapse() end
      work:clearTouchTip();work:searchStop();work.scope:close()
      work:stopSample();work:cancelMix();work:wet()
      if work.activeRack then work:parkRack() end
      self.ww,self.hh,self.ratio,self.parts=ww,hh,ratio,{}
      self.sideTabs,self.navPart,self.wholePart,self.drag,self.hover=nil,nil,nil,nil,nil
      self.pageKeysOnly=false
      self.rackH,work.rackNext,work.sampleStack=0,nil,nil
    end
    work:sync(r.time_precise(),true)
    GFX.dest=-1
    local cx,cy=ww//2,hh//2
    local mx,my=GFX.mouse_x,GFX.mouse_y
    local hot=mx>=0 and mx<ww and my>=0 and my<hh
    local menu=hot and mx>=cx+7 and abs(my-cy)<=14
    local ink=night.on and MINT or INDIGO
    local edge=night.on and night.edge or BORDER_LAV
    rect(0,0,ww,hh,night.on and night.bg or CREAM_L)
    local vertical=h>w
    local dir=(dock&1)~=0 and side(dock)==3 and -1 or 1
    local function bar(a,b,len,thick,c,alpha)
      if vertical then rect(cx+(dir==1 and a or -a-len),cy+b,len,thick,c,alpha)
      else rect(cx+b,cy+a,thick,len,c,alpha) end
    end
    -- A pair of folded wings frames the key. Point outwards at the real
    -- REAPER splitter, even when the docker is on the opposite side.
    local span,half=vertical and cy or cx,vertical and cx or cy
    for d=-1,1,2 do
      bar(-1,d<0 and -span or 94,1,span-94,edge,.42)
      spr("spark",cx+(vertical and 0 or 90*d)-3,cy+(vertical and 90*d or 0)-3,1,PINK)
      for i=0,4 do
        bar(-18+i*3,d*(17+i*3)-2,36-6*i,4,edge,.22)
        bar(-18+i*3,d*(17+i*3)-2,2,4,PERI,.8)
        bar(16-i*3,d*(17+i*3)-2,2,4,ink,.75)
        for j=-1,1,2 do
          bar(-i*2,d*45+j*i*2-1,3,3,hot and ink or PERI)
          bar(8-i*2,d*45+j*i*2-1,3,3,ink)
        end
      end
      for i=0,3 do
        local len=13-i*3
        bar(-len//2,d*(58+5*i)-1,len,2,edge,.72)
      end
    end
    bar(half-3,-52,2,104,ink,.74)
    key(cx-24,cy-11,hot,menu)
    local msg=vertical and (dir==1 and "向右拖动右边缘加宽" or "向左拖动左边缘加宽") or "拖动停靠区边缘增高"
    if hot then self.leftHintUntil=nil end
    if vertical and self.leftHintUntil and r.time_precise()<self.leftHintUntil and side(dock)==1 then
      self:dockTip("已停靠到左侧 · 向右拖动这条分隔线加宽",true)
    else
      self:dockTip(hot and (menu and "选择浮窗或停靠位置" or msg.." · 点击打开竖排浮窗") or nil)
    end
    local cap=self:buttons()
    local down,right=cap&1==1,cap&2==2
    if hot and (down and not was_down or right and not was_rdown) then
      self.dockRequest=(menu or right) and "menu" or "toggle"
      self:moveDeck(dock)
    end
    was_down,was_rdown=down,right
    GFX.mouse_wheel=0
    return true
  end
end
