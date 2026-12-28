-- Private QA profile only. Observe the live source track and its neighbours.
  if cmd=="wetMark" then
    assert(root:match("/build/MCP%-qa%-[^/]+/Profile/$"))
    assert(select(2,r.EnumProjects(-1,"")):gsub("\\","/")==root:gsub("Profile/$","lab.rpp"))
    assert(r.GetPlayState()==0 and r.CountTracks(0)==7)
    r.Undo_OnStateChangeEx2(0,"W3 fixture",-1,-1)
    return r.Undo_CanUndo2(0)
  end
  if cmd=="wetGraph" or cmd=="wetPeers" then
    assert(root:match("/build/MCP%-qa%-[^/]+/Profile/$"))
    assert(select(2,r.EnumProjects(-1,"")):gsub("\\","/")==root:gsub("Profile/$","lab.rpp"))
    assert(r.GetPlayState()==0 and r.CountTracks(0)==7)
    local src,dst,notes=r.GetTrack(0,1),r.GetTrack(0,2),r.GetTrack(0,6)
    local total=24576
    if cmd=="wetGraph" then
      assert(r.GetTrackNumSends(src,0)==1 and r.GetTrackNumSends(dst,-1)==0)
      local send=r.CreateTrackSend(src,dst)
      assert(send>=0)
      for k,v in pairs({D_VOL=.5,D_PAN=0,I_SENDMODE=0,I_SRCCHAN=0,I_DSTCHAN=0,I_MIDIFLAGS=31}) do
        assert(r.SetTrackSendInfo_Value(src,0,send,k,v))
      end
      assert(r.CountTrackMediaItems(notes)==0)
      local it=assert(r.CreateNewMIDIItemInProj(notes,0,120,false))
      local take=assert(r.GetActiveTake(it))
      local messages={}
      for i=0,total-1 do
        local pitch=48+i%24
        messages[#messages+1]=string.pack("i4Bs4",i==0 and 0 or 3,0,string.char(0x90,pitch,72))
        messages[#messages+1]=string.pack("i4Bs4",3,0,string.char(0x80,pitch,0))
      end
      local rest=math.floor(r.MIDI_GetPPQPosFromProjTime(take,120)+.5)-6*total+3
      assert(rest>0)
      messages[#messages+1]=string.pack("i4Bs4",rest,0,string.char(0xb0,123,0))
      assert(r.MIDI_SetAllEvts(take,table.concat(messages)))
      r.MIDI_Sort(take)
    end
    assert(r.GetTrackNumSends(src,0)==2 and r.GetTrackNumSends(dst,-1)==1)
    assert(r.GetTrackSendInfo_Value(dst,-1,0,"P_SRCTRACK")==src)
    local it=assert(r.GetTrackMediaItem(notes,0))
    local take=assert(r.GetActiveTake(it))
    local ok,count=r.MIDI_CountEvts(take)
    assert(ok and count==total)
    local success,bytes=r.MIDI_GetAllEvts(take,"")
    assert(success)
    local hash=5381
    for i=1,#bytes do hash=33*hash+bytes:byte(i) end
    local facts={count,#bytes,string.format("%016x",hash),r.GetTrackGUID(notes),r.GetTrackGUID(dst)}
    for j=0,1 do
      facts[#facts+1]=r.GetTrackGUID(r.GetTrackSendInfo_Value(src,0,j,"P_DESTTRACK"))
      for _,key in ipairs({"D_VOL","D_PAN","I_SENDMODE","I_SRCCHAN","I_DSTCHAN","I_MIDIFLAGS"}) do
        facts[#facts+1]=r.GetTrackSendInfo_Value(src,0,j,key)
      end
    end
    return table.concat(facts,"|")
  end
  if cmd=="wetFacts" or cmd=="wetNested" then
    assert(root:match("/build/MCP%-qa%-[^/]+/Profile/$"))
    assert(select(2,r.EnumProjects(-1,"")):gsub("\\","/")==root:gsub("Profile/$","lab.rpp"))
    assert(r.GetPlayState()==0 and r.CountTracks(0)==7)
    if cmd=="wetNested" then
      local t=r.GetTrack(0,1)
      assert(r.TrackFX_GetCount(t)==1 and r.TrackFX_Delete(t,0))
      assert(r.TrackFX_AddByName(t,"Container",false,-1)==0)
      local idx=0x2000003
      assert(r.TrackFX_AddByName(t,"JS: utility/volume",false,-1000-idx)>=0)
      assert(r.TrackFX_SetParam(t,idx,0,6) and r.TrackFX_EndParamEdit(t,idx,0))
      return "nested"
    end
    local values={}
    for _,i in ipairs({-1,0,1,2,3,4,5,6}) do
      local t=i==-1 and r.GetMasterTrack(0) or r.GetTrack(0,i)
      values[#values+1]=r.GetTrackGUID(t)
      values[#values+1]=r.GetMediaTrackInfo_Value(t,"D_VOL")
      values[#values+1]=r.GetMediaTrackInfo_Value(t,"D_PAN")
      values[#values+1]=r.GetMediaTrackInfo_Value(t,"B_MUTE")
      values[#values+1]=r.GetTrackNumSends(t,0)
      if i<=1 then
        assert(r.TrackFX_GetCount(t)==1)
        local _,child=r.TrackFX_GetNamedConfigParm(t,0,"container_item.0")
        local idx=tonumber(child) or 0
        local k=r.TrackFX_GetParamFromIdent(t,idx,":wet")
        values[#values+1]=r.TrackFX_GetFXGUID(t,0)
        values[#values+1]=r.TrackFX_GetFXGUID(t,idx)
        values[#values+1]=r.TrackFX_GetParam(t,idx,0)
        values[#values+1]=r.TrackFX_GetParam(t,idx,1)
        values[#values+1]=r.TrackFX_GetParamNormalized(t,idx,k)
      end
    end
    values[#values+1]=r.Undo_CanUndo2(0) or "-"
    values[#values+1]=r.Undo_CanRedo2(0) or "-"
    return table.concat(values,"|")
  end
