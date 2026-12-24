"""Shared in-memory host for browser and deck gesture tests."""
MOCK = r"""
H.project,H.prefs,H.ext="A",{},{A={},B={}}
H.version,H.fxReads,H.fileReads,H.dirReads,H.starts,H.ps=0,0,0,0,0,0
H.clicks={};H.writes=0;H.listening=nil;H.cue=0;H.adds=0
H.fx={
  {"VST: ReaEQ (Cockos)","reaeq.dll"},
  {"VST3: Star Light (Maker)",[[C:\VST3\Star Light.vst3]]},
  {"VST3i: Drum Room (Maker)","Drum_Room.vst3"},
  {"AU: Maker: Star Delay","delay"},
  {"VST3: 人声延迟 (深海)","vocal_delay.vst3"},
}
H.tracks={}
for i=1,24 do
  local name=({[1]="Kick In",[2]="Snare Top",[3]="Bass DI",[4]="Vox Lead",[5]="Synth Pad"})[i] or ("Stem "..i)
  H.tracks[i]={ID="tr"..i,name=name,IP_TRACKNUMBER=i,D_VOL=1,I_FXEN=1,I_SOLO=0,I_RECARM=0,B_MUTE=0}
end
H.sel=1;H.selection={[1]=true}
H.pfiles=4200
function reaper.EnumProjects() return H.project end
function reaper.CountTracks() return #H.tracks end
function reaper.GetTrack(_,i) return H.tracks[i+1] end
function reaper.GetTrackGUID(t) return t.ID end
function reaper.ValidatePtr2(_,t) return t.ID~=nil end
function reaper.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function reaper.SetMediaTrackInfo_Value(t,k,v) H.writes=H.writes+1;t[k]=v;H.version=H.version+1 end
function reaper.GetSetMediaTrackInfo_String(t,k) return true,t.name end
function reaper.GetTrackColor() return 0 end
function reaper.SetOnlyTrackSelected(t) H.sel=t.IP_TRACKNUMBER;H.selection={[t.IP_TRACKNUMBER]=true} end
function reaper.IsTrackSelected(t) return H.selection[t.IP_TRACKNUMBER] or false end
function reaper.SetTrackSelected(t,v) H.selection[t.IP_TRACKNUMBER]=v or nil end
function reaper.GetSelectedTrack() return H.tracks[H.sel] end
function reaper.SetMixerScroll(t) H.scroll=t.IP_TRACKNUMBER end
function reaper.GetProjectStateChangeCount() return H.version end
function reaper.GetExtState(s,k) return H.prefs[k] or "" end
function reaper.SetExtState(s,k,v) H.prefs[k]=v end
function reaper.DeleteExtState(s,k) H.prefs[k]=nil end
function reaper.SetProjExtState(p,s,k,v) H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1 end
function reaper.GetProjExtState(p,s,k) return H.ext[H.project][k] and 1 or 0,H.ext[H.project][k] or "" end
function reaper.GetResourcePath() return H.root or "." end
function reaper.EnumInstalledFX(i)
  H.fxReads=H.fxReads+1
  local t=H.fx[i+1]
  if not t then return false end
  return true,t[1],t[2]
end
function reaper.TrackFX_AddByName(t,name,rec,mode) assert(not rec and mode==-1);H.adds=H.adds+1;return 0 end
function reaper.TrackFX_Show() end
function reaper.TrackFX_GetCount(t) return t.fx or 0 end
function reaper.TrackFX_GetFXName(t,i) return true,"FX"..i end
function reaper.TrackFX_GetEnabled() return true end
function reaper.TrackFX_GetOffline() return false end
function reaper.TrackFX_GetFloatingWindow() return nil end
function reaper.GetTrackNumSends() return 0 end
function reaper.GetTrackSendInfo_Value() return 0 end
function reaper.GetTrackSendName() return true,"" end
function reaper.GetCursorPosition() return 0 end
function reaper.GetToggleCommandState() return 0 end
function reaper.Main_OnCommand(c,f) H.clicks[#H.clicks+1]=c end
function reaper.GetPlayPosition() return 0 end
function reaper.GetProjectLength() return 20 end
function reaper.SetEditCurPos(t) H.pos=t end
function reaper.GetSet_LoopTimeRange2() return 0,0,0 end
function reaper.GetSetRepeatEx() return 0 end
function reaper.TimeMap2_timeToBeats(p,t) return 0,0,4,0,4 end
function reaper.TimeMap_GetMeasureInfo() return 0 end
function reaper.TimeMap_GetTimeSigAtTime() return 0,0,120 end
function reaper.CountTempoTimeSigMarkers() return 0 end
function reaper.GetMediaSourceLength() return 0.5,false end
function reaper.GetMediaSourceNumChannels() return 2 end
function reaper.new_array(n) return {} end
function reaper.PCM_Source_CreateFromFile(path) return path end
function reaper.PCM_Source_Destroy() end
function reaper.PCM_Source_GetPeaks(src,rate,at,ch,n,other,buf)
  for i=1,n*ch do buf[i]=.1 end
  return n | 0x100000
end
function reaper.MarineDeck_Audition(path,gain,ms,auto)
  if ms==-2 then H.listening=nil;return -1 end
  if ms==-1 then return H.listening and H.cue or -1 end
  assert(gain>=-49 and gain<=-12)
  if path~="" then H.listening=path;H.starts=H.starts+1 end
  if ms>=0 then H.cue=ms end
  return H.cue or 0
end
function reaper.EnumerateSubdirectories(path,i)
  H.dirReads=H.dirReads+1
  if path=="C:/Test/" then return ({"Perc","Drums"})[i+1] end
  return nil
end
function reaper.EnumerateFiles(path,i)
  H.fileReads=H.fileReads+1
  if i<0 then return nil end
  if path=="C:/Test/" then
    if i<H.pfiles then return "Kick"..string.format("%04d",i+1)..".wav" end
  elseif path=="C:/Test/Perc/" then
    return ({"Snare_Loop_140.wav","Vocal_Chop.wav"})[i+1]
  elseif path=="C:/Test/Drums/" then
    return ({"Kick_Loop_90.wav"})[i+1]
  end
  return nil
end
function reaper.CF_GetClipboard(clear) return H.clip or "" end
function gfx.showmenu(s) H.menu=s;return H.choice or 0 end
function reaper.GetUserInputs() return H.text~=nil,H.text or "" end
function reaper.MB() return 7 end
function reaper.kbd_getTextFromCmd(id) return "Main "..id end
function reaper.NamedCommandLookup() return 0 end
function reaper.ReverseNamedCommandLookup() return "" end
function reaper.OpenMediaExplorer() return true end
function reaper.ValidatePtr() return true end
function reaper.TrackFX_CopyToTrack() end
function reaper.CountSelectedMediaItems() return 0 end
function reaper.EnumProjectMarkers3() return 0 end
function reaper.GetLastColorThemeFile() return "" end
function reaper.file_exists(path) return true end
function reaper.GetMousePosition() return 0,0 end
function reaper.UpdateArrange() end
function reaper.atexit(f) H.exit=f end
"""
