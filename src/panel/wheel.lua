-- Smooth only native wheel navigation. The Win64 extension owns the clock.
do
  local names={"WHEEL","PRECISE","FLOW"}
  local labels={"NATIVE   原生滚轮","PRECISE   精准定位 · 实验","FLOW   连续浏览 · 实验"}
  local function apply(self,choice,explicit)
    local ok,result=pcall(reaper.MarineDeck_Wheel,choice)
    if not ok or result~=choice then
      pcall(reaper.MarineDeck_Wheel,0)
      self.wheelMode=0
      if explicit then
        reaper.MB(result==-2 and "检测到 SmoothWheelScroll，已停用掌机平滑滚轮，避免双重滚动。"
          or "当前无法启用平滑滚轮，已恢复原生操作。","MARINE // WHEEL",0)
      end
      return
    end
    self.wheelMode=result
    if explicit then reaper.SetExtState("MarinePocketStage","wheelMode",tostring(choice),true) end
  end

  function canvas:syncWheel(marine)
    if not reaper.MarineDeck_Wheel or self.wheelTheme==marine then return end
    self.wheelTheme=marine
    if not marine then
      if (self.wheelMode or 0)>0 then apply(self,0,false) end
      return
    end
    local choice=tonumber(reaper.GetExtState("MarinePocketStage","wheelMode"))
    self.wheelMode=0
    if choice==1 or choice==2 then apply(self,choice,false) end
  end

  function canvas:wheelButton(x,mx,my,click,right)
    if not self.wheelTheme then return end
    local hot=mx>=x and mx<x+68 and my>=3 and my<24
    local mode=self.wheelMode
    local fill=night.on and night.key or C(86,62,116)
    local accent=mode==1 and MINT or mode==2 and YELLOW_L or night.soft
    local edge=hot and night.berry or accent
    rect(x+2,5,64,17,edge);rect(x,7,68,13,edge)
    rect(x+2,6,64,15,fill);rect(x+1,7,66,13,fill)
    local full=fit.portraitRail and mode==1
    if not full then
      rect(x+6,8,5,11,accent);rect(x+5,9,7,9,accent)
      rect(x+6,10,5,7,fill);rect(x+8,10,1,3,WHITE)
    end
    local text=fit.thinBar and ({"WHL","PRE","FLW"})[mode+1] or names[mode+1]
    if not fit:letter(text,x+(full and 2 or 15),5,full and 64 or 50,17,10,WHITE) then px_c(text,x+39,10,1,WHITE) end
    if hot and right then apply(self,0,true)
    elseif hot and click then
      local menu={table.unpack(labels)}
      menu[mode+1]="!"..menu[mode+1]
      GFX.x,GFX.y=fit:point(x,23)
      local text=table.concat(menu,"|")
      local piano=self.present and self.api.PianoPlay and self.api.PianoStop
      if piano then text=text.."||"..(self.pianoSmooth and "!" or "").."钢琴窗平滑播放线" end
      local picked=GFX.showmenu(text)
      if picked>=1 and picked<=3 then apply(self,picked-1,true)
      elseif picked==4 and piano then
        self.pianoSmooth=not self.pianoSmooth
        reaper.SetExtState("MarinePocketStage","pianoSmooth",self.pianoSmooth and "1" or "0",true)
        if self.piano then self.api.PianoStop();self.piano=false end
      end
    end
    return hot
  end
end
