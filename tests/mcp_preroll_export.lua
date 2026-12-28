-- C4. Insert only in the disposable QA command loop. No production hooks.
  if cmd=="c4Facts" or cmd=="c4Mark" or cmd:match("^c4Setup %d+$") then
    assert(root:match("/build/MCP%-qa%-[^/]+/Profile/$"))
    assert(r.get_ini_file():gsub("\\","/")==root.."reaper.ini")
    assert(select(2,r.EnumProjects(-1,"")):gsub("\\","/")==root:gsub("Profile/$","lab.rpp"))
    assert(r.GetPlayState()==0 and r.CountTracks(0)==7)
    local dry,trim,echo=r.GetTrack(0,0),r.GetTrack(0,1),r.GetTrack(0,2)
    local delay=tonumber(cmd:match("^c4Setup (%d+)$"))
    if delay then
      assert(delay>=20 and delay<=400 and delay%20==0)
      assert(r.TrackFX_GetCount(dry)==0)
      local function add(t,name,values)
        assert(r.TrackFX_AddByName(t,name,false,-1)==0)
        for i,v in ipairs(values) do
          assert(r.TrackFX_SetParam(t,0,i-1,v))
          r.TrackFX_EndParamEdit(t,0,i-1)
          assert(math.abs(r.TrackFX_GetParam(t,0,i-1)-v)<1e-7)
        end
      end
      add(trim,"JS: utility/volume",{6,12})
      add(echo,"JS: delay/delay",{delay,-12,0,-6,0,0})
      for _,t in ipairs({dry,trim,echo}) do
        assert(r.CountTrackMediaItems(t)==1)
        assert(r.SetMediaTrackInfo_Value(t,"B_MAINSEND",t==echo and 1 or 0))
      end
      assert(r.SetMediaTrackInfo_Value(echo,"D_VOL",.5))
      return "ready"
    end
    if cmd=="c4Mark" then
      r.Undo_OnStateChangeEx2(0,"C4 sources",-1,-1)
      return r.Undo_CanUndo2(0)
    end
    local facts={state(),r.CountTracks(0)}
    for i=-1,6 do
      local t=i<0 and r.GetMasterTrack(0) or r.GetTrack(0,i)
      local ok,chunk=r.GetTrackStateChunk(t,"",false)
      assert(ok and chunk~="")
      local h=5381
      for j=1,#chunk do h=33*h+chunk:byte(j) end
      facts[#facts+1]=string.format("%016x",h)
      facts[#facts+1]=r.GetTrackGUID(t)
      for _,field in ipairs({"D_VOL","D_PAN","B_MUTE","B_MAINSEND","I_SOLO"}) do
        facts[#facts+1]=r.GetMediaTrackInfo_Value(t,field)
      end
      facts[#facts+1]=r.GetTrackNumSends(t,0)
      facts[#facts+1]=r.CountTrackMediaItems(t)
      local n=r.TrackFX_GetCount(t)
      assert(n==((t==trim or t==echo) and 1 or 0))
      if n>0 then
        assert(r.TrackFX_GetEnabled(t,0))
        facts[#facts+1]=r.TrackFX_GetFXGUID(t,0)
        for k=0,r.TrackFX_GetNumParams(t,0)-1 do
          facts[#facts+1]=string.format("%.17g",r.TrackFX_GetParam(t,0,k))
        end
      end
    end
    return table.concat(facts,"|")
  end
