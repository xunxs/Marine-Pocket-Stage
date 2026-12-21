        do
          local seen=work.probePage or 1
          local pages={"VU","LOOP","FAV","FX","MARK","USER"}
          if seen<=#pages then
            local path=reaper.GetResourcePath().."/probe.log"
            local f=assert(io.open(path,"a"))
            local ok,err=pcall(function()
              assert(onMac and canvas.mac, "Mac extension API")
              assert(reaper.MarineCanvas_Set(5,10)==1, "Mac arrange view")
              assert(compact and (dock&1)~=0, "dock")
              assert(reaper.CountTracks(0)==10, "demo tracks")
              assert(reaper.GetLastColorThemeFile():find("MarinePocketStage",1,true),"theme")
              assert(reaper.GetMediaSourceLength(reaper.GetMediaItemTake_Source(
                reaper.GetActiveTake(reaper.GetTrackMediaItem(reaper.GetTrack(0,0),0))))>0,"WAV")
              assert(night.on and night.art>=0 and night.face>=0 and night.full>=0,"night art")
              assert(IMG_BG_DOCK>=0 and IMG_HERO>=0 and glass.slot>=0, "main graphics")
              for _,img in ipairs(IMG_LOOP) do assert(img>=0,"animation") end
              for _,img in ipairs(BACKDROPS) do assert(img.slot>=0,"transport art") end
              for _,img in ipairs(GALLERY) do assert(img.slot>=0,"gallery") end
              assert(work.page==pages[seen],"tab")
              local x,y=fit:point(580+fit.middle,55)
              assert(x>0 and x<ww and y>0 and y<hh,"BPM coordinates")
              assert(work:truncate("标记",100)=="标记","CJK")
              f:write(platform," ",math.floor(ww),"x",math.floor(hh)," ",work.page,"\n")
            end)
            if not ok then
              f:write("FAIL ",tostring(err),"\n")
              work.probePage=99
            else
              work.probePage=seen+1
              work.page=pages[seen+1] or "VU"
              if seen==#pages then f:write("PASS native REAPER / six tabs\n") end
            end
            f:close()
          end
        end
