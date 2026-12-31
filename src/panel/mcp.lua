-- Optional local MCP controls. The host owns permissions and their lifetime.
do
  local r=reaper
  local lookup=r.NamedCommandLookup
  local auto=lookup and lookup("_MARINE_MCP_AUTO") or 0
  if auto>0 and r.GetToggleCommandState and GFX.showmenu then
    local read=lookup("_MARINE_MCP_READ")
    local review=lookup("_MARINE_MCP_REVIEW")
    local status=lookup("_MARINE_MCP_STATUS")
    local example=lookup("_MARINE_MCP_EXAMPLE")
    local folder=lookup("_MARINE_MCP_SAMPLE_FOLDER") or 0
    local stop=lookup("_MARINE_MCP_SAMPLE_STOP") or 0
    local modes={"OFF","READ","ASK","AUTO","LOST"}
    local function current()
      local a=r.GetToggleCommandState(auto)
      if a<0 then return 5 end
      if a==1 then return 4 end
      if get_toggle(review) then return 3 end
      if get_toggle(read) then return 2 end
      return 1
    end
    local function change(old,choice)
      if choice==5 then r.Main_OnCommand(status,0);return end
      if choice==6 then r.Main_OnCommand(example,0);return end
      if (choice==7 or choice==8) and old>=2 and old<=4 and current()==old and folder>0 and stop>0 then
        if choice==7 then r.Main_OnCommand(folder,0)
        elseif get_toggle(folder) then r.Main_OnCommand(stop,0) end
        return
      end
      if choice<1 or choice>4 or choice==old or current()~=old then return end
      -- ASK and AUTO share a write-capable binding. Changing the tool set
      -- (read-only vs writes) instead creates a fresh session.
      if (old==3 or old==4) and choice>=3 then
        r.Main_OnCommand(auto,0)
        return
      end
      if old~=1 then
        r.Main_OnCommand(get_toggle(read) and read or review,0)
        if current()~=1 then return end
      end
      if choice>1 then r.Main_OnCommand(({0,read,review,auto})[choice],0) end
    end
    -- Keep opinions on a second menu, away from playback and access changes.
    -- The host issues a one-use ticket for this task, range and revision.
    local function feedbackMenu(stamp,count)
      local call=r.MarineRead_ListenFeedback
      if count==0 or type(call)~="function" then return end
      local snapshot=call("open "..stamp) or ""
      local ticket,through,value=snapshot:match("^(%d+%.%d+%.%d+%.%x+) (%d+) ([%w_]+)$")
      if not ticket or ticket:sub(1,#stamp+1)~=stamp.."." then return end
      through=tonumber(through)
      local names={unset="未表态",original="喜欢原版",none="都不满意",try_again="再试试",withdrawn="已撤回"}
      for n=1,count do names[tostring(n)]="喜欢第 "..n.." 轮" end
      if not names[value] or through>count or (through==0)~=(value=="unset") or (tonumber(value) or 0)>through then return end
      local summary=names[value]..(through>0 and "（截至第 "..through.." 轮）" or "")
      local function request(command)
        if r.MarineRead_ListenFeedback==call then return call(command) end
      end
      local function close() request(ticket.." close") end
      local function unavailable(reason)
        work:notice(reason=="transport" and "STOP TRANSPORT FIRST" or "REOPEN MCP / CHECK TASK")
      end
      local function show(mode,x)
        -- The first popup can outlive a task, round or opinion. Check our
        -- existing ticket without replacing another menu's newer one.
        local live=current()==mode and request("check "..ticket)
        if live~=snapshot then close();return unavailable(live) end
        local rows={"#已完成 "..count.." 轮  ·  当前  "..summary,"#对方查询任务时可见，不授权、不选轮、不写入"}
        local actions={}
        local function add(key,notice)
          rows[#rows+1]=(through==count and value==key and "!" or "")..names[key]
          actions[#rows]={key,notice}
        end
        add("original","ORIGINAL")
        for n=1,count do add(tostring(n),"ROUND "..n) end
        add("none","NONE")
        add("try_again","TRY AGAIN")
        local canClear=value~="unset" and value~="withdrawn"
        rows[#rows+1]=(canClear and "" or "#").."撤回偏好"
        if canClear then actions[#rows]={"withdrawn","WITHDRAWN"} end
        GFX.x,GFX.y=fit:point(x,23)
        local picked=actions[GFX.showmenu(table.concat(rows,"|"))]
        if not picked then return close() end
        if current()~=mode then close();return unavailable() end
        local ok=request(ticket.." "..picked[1])
        if ok~="ok" then return unavailable(ok) end
        work:notice("FEEDBACK / "..picked[2])
      end
      return {label="试听偏好…  ·  "..summary,close=close,show=show}
    end
    -- Only inspect the live comparison when the menu opens. The host checks
    -- the task stamp again on click. A replay never selects a version to apply.
    local function replayMenu(mode)
      if (mode~=3 and mode~=4) or not r.MarineRead_Replay or folder<=0 or stop<=0 then return "" end
      local token,count,tap,start,ms,source,gain=r.MarineRead_Replay(""):match(
        "^(%d+%.(%d+)) ([%a_]+) (%d+) (%d+) ([%a_]+) (%-?%d+)$")
      local title=({pre_fx="FX 前估算",post_fx="FX 后",post_fader="推子后",master="母带"})[tap]
      if not title or tonumber(count)>20 then return "" end
      local rows={string.format("#回听  ·  %s  ·  %s  ·  %d–%d ms  ·  监听 %.1f dB",
        source=="in_mix" and "IN MIX B" or "工程",title,start,start+ms,gain/10),"播放原版"}
      for n=1,tonumber(count) do rows[#rows+1]="播放第 "..n.." 轮" end
      rows[#rows+1]="停止回听"
      local feedback=feedbackMenu(token,tonumber(count))
      if feedback then rows[#rows+1]=feedback.label end
      return "||"..table.concat(rows,"|"),token,tonumber(count),feedback
    end
    if r.MarineRead_Point then fit.pointMode=current end
    function fit:mcp(x,mx,my,click,now,right)
      local w=self.portraitRail and 74 or 68
      x=x+68-w
      local hot=mx>=x and mx<x+w and my>=3 and my<24
      if not self.mcpPoll or now>=self.mcpPoll or (hot and click) then
        self.mcpMode,self.mcpPoll=current(),now+.25
      end
      local mode=self.mcpMode
      local ink=mode==4 and DEEP or WHITE
      local accent=mode==4 and YELLOW_L or mode==2 and MINT or mode==3 and PINK or mode==5 and CORAL or LAV
      local fill=mode==4 and (hot and YELLOW_L or C(247,206,111)) or night.on and night.key or C(86,62,116)
      local edge=hot and WHITE or accent
      rect(x+2,5,w-4,17,edge);rect(x,7,w,13,edge)
      rect(x+2,6,w-4,15,fill);rect(x+1,7,w-2,13,fill)
      -- Always show the exact permission mode, even on a narrow dock.
      local title="MCP "..modes[mode]
      if not (self.portraitRail and self:letter(title,x+1,4,w-2,19,10,ink)) then
        spr(mode==4 and "heart" or "heart_o",x+5,10,1,mode==4 and RASPBERRY or accent)
        px_c(title,x+39,10,1,ink)
      end
      local point=work.point
      if point and mode>=2 and mode<=4 then
        point:momentBox(x,3,w,21)
        if hot and right then point:menu(x) end
        -- Keep the full mode word, even on the portrait strip.
        if point.demo or point.hasCue then
          rect(x-1,3,7,7,DEEP);rect(x,4,5,5,point.hasCue and MINT or YELLOW_L)
        end
        if point.serial~="0" or point.sent then
          local col=point.serial~="0" and (point.view and MINT or YELLOW_L) or PINK_L
          rect(x+w-6,3,7,7,DEEP);rect(x+w-5,4,5,5,col)
        end
      end
      if hot and click then
        local labels={"OFF    断开连接","READ   只读","ASK    逐批确认","AUTO   完全授权（仅本次打开的工程）"}
        if mode<=4 then labels[mode]="!"..labels[mode] end
        GFX.x,GFX.y=self:point(x,23)
        local menu=table.concat(labels,"|").."||连接状态 / 查看当前任务|模拟确认（不写入）"
        if folder<=0 or stop<=0 then menu=menu.."|#当前扩展仅支持 Media 采样目录"
        elseif mode>=2 and mode<=4 then
          local shared=get_toggle(folder)
          menu=menu.."|"..(shared and "查看或更换额外采样目录..." or "选择额外采样目录...")..
            "|"..(shared and "" or "#").."停止共享额外采样目录"
        else menu=menu.."|#绑定已保存的工程后可选择额外采样目录" end
        local rounds,stamp,count,feedback=replayMenu(mode)
        menu=menu..rounds
        local pointChoice,cueChoice,demoChoice,adjustChoice,excerpts
        local trial=r.MarineRead_TrialAdjust
        local function append(text,separator)
          local i=1
          for _ in menu:gmatch("[^|]+") do i=i+1 end
          menu=menu..(separator and "||" or "|")..text
          return i
        end
        if stamp and count>0 and type(trial)=="function" then
          local state=trial("check "..stamp)
          if state=="ok" then adjustChoice=append("接着调…  ·  生成新试听轮")
          elseif state=="fixed" then append("#固定候选  ·  不能调参")
          elseif state=="limit" then append("#试听轮数已用完") end
        end
        if point and mode>=2 and mode<=4 then
          local gesture="中键或 "..(onMac and "Option" or "Alt").."+单击"
          if stamp and point.listenMenu and type(r.MarineRead_ListenMoment)=="function" then
            if point.cueChoices then excerpts=point:cueChoices(mode,stamp,append) end
            cueChoice=append("回听瞬间…  ·  "..gesture.."记下")
          end
          pointChoice=append("指给对方看…    "..gesture,true)
          local demo=point.demoLabel and point:demoLabel()
          if demo then demoChoice=append(demo) end
        end
        menu=menu.."||#完全授权允许所有接入客户端写入、渲染和获取 WAV|#重开工程后失效，收起掌机不影响授权"
        if mode==4 then menu=menu.."|#切回逐批确认会终止正在执行的自动任务" end
        if mode==5 then menu=menu.."|#原绑定已失效，请重新选择模式" end
        local choice=GFX.showmenu(menu) or 0
        local express=feedback and choice==12+count
        if feedback and not express then feedback.close() end
        if express then feedback.show(mode,x)
        elseif excerpts and excerpts[choice] then excerpts[choice]()
        elseif adjustChoice and choice==adjustChoice then
          local ok=current()==mode and r.MarineRead_TrialAdjust==trial and trial("open "..stamp)
          if ok~="ok" then work:notice(ok=="transport" and "STOP TRANSPORT FIRST" or "REOPEN MCP / CHECK TASK") end
        elseif cueChoice and choice==cueChoice then point:listenMenu(mode,x,stamp)
        elseif demoChoice and choice==demoChoice then point:demoMenu(mode,x)
        elseif pointChoice and choice==pointChoice then point:menu(x)
        elseif stamp and choice>=10 and choice<=11+count then
          local n=choice-10
          local action=n>count and "stop" or tostring(n)
          local ok=current()==mode and r.MarineRead_Replay(stamp.." "..action)
          if ok=="ok" then
            work:notice(n>count and "REPLAY STOPPED" or n==0 and "MCP / ORIGINAL" or "MCP / ROUND "..n)
          else
            work:notice(ok=="transport" and "STOP TRANSPORT FIRST" or "REOPEN MCP / CHECK TASK")
          end
        else
          change(mode,choice)
          local nextMode=point and current()
          if point and nextMode~=mode and (nextMode<3 or nextMode>4 or mode<3) then point:close() end
        end
        self.mcpPoll=nil
      end
      if hot and point then return point:tip(now) end
      return hot and (mode==4 and "MCP AUTO / THIS PROJECT" or mode==5 and "MCP / REBIND PROJECT" or "MCP / PROJECT ACCESS")
    end
  end
end
