        -- Injected after work:dispatch() in the disposable Mac profile only.
        -- Advance one completed frame at a time, including the native reopen.
        if fit.dockTried and not work.probeDone then
          local r,ns=reaper,"MarinePocketStage"
          local root=assert(os.getenv("MARINE_PROBE_PROFILE"))
          local p=work.macProbe or {step=0,tabs={"VU","LOOP","FAV","FX","MARK","USER"}}
          work.macProbe=p
          local f=assert(io.open(root.."/probe.log",p.step==0 and "w" or "a"))
          local ok,err=pcall(function()
            local step=p.step
            local function checkPoint(x,y,label)
              local a,b=fit:point(x,y)
              assert(a>0 and a<ww and b>0 and b<hh,label.." off screen")
            end
            local function checkImages()
              local n=0
              for slot,path in pairs(imageFiles) do
                local w,h=GFX.getimgdim(slot)
                assert(path:sub(1,#A+1)==A.."/" and w>0 and h>0,"image "..path)
                n=n+1
              end
              assert(n==41 and #IMG_LOOP==24 and #BACKDROPS==4 and #GALLERY==6,"art inventory")
              f:write("gfx ",n," decoded images\n")
            end
            assert(not _G.__mv_err,"panel draw error")
            assert(r.GetResourcePath()==root and r.get_ini_file()==root.."/reaper.ini","isolated profile")
            assert(script_path==root.."/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua","panel source")
            local proj,file=r.EnumProjects(-1,"")
            assert(proj and proj==work.proj and (not p.proj or p.proj==proj) and file=="","blank project")
            assert(r.CountTracks(0)==0 and r.CountMediaItems(0)==0 and r.IsProjectDirty(0)==0
              and r.GetPlayState()==0,"project changed or transport active")
            assert(compact and (dock&1)~=0 and fit.ww==ww and fit.hh==hh,"dock")
            local bw,bh=GFX.getimgdim(fit.slot)
            assert(bw==fit.bw and bh==fit.bh and #fit.parts>0,"deck surface")
            local blue=step==9 or step==11
            local dark=step~=7 and step~=10
            local base=root.."/ColorThemes/MarinePocketStage"
            local theme=base..(blue and "_Blue" or dark and "_Night" or "")..".ReaperThemeZip"
            assert(night.marine and night.on==dark and night.blue==blue and fit.dark==dark and r.GetLastColorThemeFile()==theme,
              "theme "..tostring(r.GetLastColorThemeFile()))
            if step==0 then
              p.proj=proj
              local arch=assert(os.getenv("MARINE_PROBE_ARCH"))
              local version=r.GetAppVersion()
              f:write("host ",platform," ",version," runner ",arch,"\nprofile ",root,"\n")
              assert(onMac and platform==({arm64="macOS-arm64",x86_64="OSX64"})[arch],"host architecture")
              assert(version=="7.86" or version:match("^7%.86/"),"host version")
              assert(canvas.mac and r.file_exists(root.."/UserPlugins/reaper_marine_canvas.dylib"),"Mac extension")
              p.command=r.NamedCommandLookup("_MARINEPOCKETSTAGE")
              assert(p.command>0 and r.GetExtState(ns,"deckRunning")=="1","native deck action")
              f:write("blank unsaved project, zero tracks and items, night theme\n")
              checkImages()
              for i=1,5 do assert(r.MarineCanvas_Set(i,10)==1,"arrange art "..i) end
              assert(r.MarineCanvas_Drop(5,5,120,36,1,string.rep("8",192))==1 and
                r.MarineCanvas_Drop(0,0,0,0,0,"")==0,"drop preview")
              assert(r.MarineDeck_Scope(0,0,0,0,0)==0 and r.MarineDeck_ScopeView(0,0,0,0,0)==0,"scope off")
              assert(work:truncate("标记",100)=="标记" and GFX.measurestr("标记")>0,"CJK")
              f:write("canvas art 1-5, drop overlay, scope off, CJK metrics\n")

              -- 1 s, 440 Hz sine with peak 0.1. No playback, take or project import.
              local path=root.."/test-tone.wav"
              local sample=work:readSample({path=path,name="test-tone.wav"},true)
              assert(sample and abs(sample.duration-1)<1e-6,"WAV duration")
              local level=r.MarineDeck_CompareLevel(path,0,1000)
              f:write("WAV ",sample.duration," s, IN MIX RMS ",level," centi-dBFS\n")
              assert(abs(level+2301)<=2 and r.MarineDeck_CompareLevel(path,1100,100)==-32768,"RMS window")
              work:startMix()
              assert(not work.compare and work.msg=="SELECT ONE AUDIO ITEM","IN MIX selection guard")
              assert(r.MarineDeck_Compare("",0,2)==-1 and r.MarineDeck_CompareTrim(0,0)==-32768,"idle trial")
              assert(r.MarineDeck_CompareAlign(0,0,0,256)==1 and r.MarineDeck_AuditionInfo(0)&1==1,"SYNC")
              assert(r.MarineDeck_Audition("",-49,-1,0)==-1 and
                r.MarineDeck_AuditionEx(path,-49,1100,0,100000,1,0)==-1,"preview past EOF")
              f:write("IN MIX no selection, idle trial, SYNC, idle audition and EOF rejection\n")

              -- Inject a logical click at the centre of each tab. Let the real
              -- controls select and draw it, then restore the pointer for the rack.
              assert(work.page=="VU","startup page")
              fit:setFocus(false)
              p.paint=work.paint
              function work:paint(...)
                local x,y,left=self.x,self.y,self.left
                p.tabX=229+floor((fit.meter-18)*(p.step-.5)/6)
                self.x,self.y,self.left=p.tabX,181,true
                p.paint(self,...)
                p.painted=self.page
                self.x,self.y,self.left=x,y,left
              end
            elseif p.tabs[step] then
              local title=p.tabs[step]
              assert(p.painted==title and work.page==title and work.pageStates[title],"draw "..title)
              checkPoint(p.tabX,181,title)
              checkPoint(580+fit.middle,55,"BPM")
              f:write(platform," ",floor(ww),"x",floor(hh)," ",title,"\n")
              p.painted=nil
              if step==#p.tabs then
                work.paint,work.page=p.paint,"VU"
                night:toggle()
              end
            elseif step==7 then
              canvas:syncMac(now,true)
              assert(not canvas.macError and canvas.pct>0,"day canvas")
              f:write("day theme and canvas\n")
              night:toggle()
              fit:setFocus(true)
            elseif step==8 then
              canvas:syncMac(now,true)
              assert(not canvas.macError and canvas.pct>0,"night canvas")
              assert(fit.focused and fit.rackH>=105 and work.rackHeight==fit.rackH,"folded workspace")
              checkPoint(60,280,"workspace")
              f:write("night restored, workspace focused\n")
              fit:setFocus(false)
              r.OpenColorThemeFile(base.."_Blue.ReaperThemeZip")
              night.last=-1
            elseif step==9 or step==10 then
              assert(night.preferBlue and not fit.focused,"dark preference or unfold")
              canvas:syncMac(now,true)
              assert(not canvas.macError and canvas.pct>0,"blue and day canvas")
              night:toggle()
            elseif step==11 then
              assert(night.preferBlue and night.blue,"remembered Blue")
              f:write("blue theme, day, blue restored\n")
              r.OpenColorThemeFile(base.."_Night.ReaperThemeZip")
              night.last=-1
            elseif step==12 then
              assert(not night.preferBlue and not fit.focused,"midnight and unfold")
              checkPoint(580+fit.middle,55,"restored BPM")
              closeDeck(false)
              assert(canvas.hidden and r.GetExtState(ns,"deckHidden")=="1","hide")
              r.Main_OnCommand(p.command,0)
              assert(r.GetExtState(ns,"deckRequest")=="toggle","native show request")
              f:write("deck unfolded, hidden, native show requested\n")
            else
              assert(not canvas.hidden and r.GetExtState(ns,"deckHidden")=="0"
                and r.GetExtState(ns,"deckRequest")=="" and work.page=="VU","native reopen")
              checkImages()
              checkPoint(580+fit.middle,55,"reopened BPM")
              f:write("deck reopened, project still blank\nPASS native REAPER / six tabs\n")
              work.probeDone=true
            end
            p.step=step+1
          end)
          if not ok then
            f:write("FAIL step ",p.step," ",tostring(err),"\n")
            if p.paint then work.paint=p.paint end
            work.probeDone=true
          end
          f:close()
        end
