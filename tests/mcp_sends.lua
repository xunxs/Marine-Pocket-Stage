local r={}
reaper=setmetatable(r,{__index=function(_,k) missing=k;error("Unexpected host API "..k) end})
local function track(id,n,channels)
  return {guid=id,IP_TRACKNUMBER=n,name='Track '..id,I_NCHAN=channels,B_MAINSEND=1,D_VOL=1,sends={}}
end
a,b,c=track('A',1,2),track('B',2,4),track('C',3,2)
local proj={a,b,c}
local seq=0
local function edge(src,dst,i,j)
  seq=seq+1
  local s={I_SRCCHAN=i,I_DSTCHAN=j,I_SENDMODE=0,B_MUTE=0,I_MIDIFLAGS=31,D_VOL=1,D_PAN=0,
    D_PANLAW=-1,I_AUTOMODE=-1,B_PHASE=0,B_MONO=0,P_DESTTRACK=dst,P_SRCTRACK=src,
    ["P_ENV:<VOLENV"]={id=seq},["P_ENV:<PANENV"]={id=seq+100}}
  table.insert(src.sends,s)
  return s
end
s0=edge(a,b,0,2)
local function links(t,cat)
  if cat==0 then return t.sends end
  local res={}
  if cat==-1 then
    for _,u in ipairs(proj) do
      for _,s in ipairs(u.sends) do if s.P_DESTTRACK==t then table.insert(res,s) end end
    end
  else assert(cat==1) end
  return res
end
function r.MarineRead_Claim() local q=request;request=nil;return q end
function r.MarineRead_Reply(value) assert(not response);response=value end
r.MarineRead_ParamPage=false
function r.defer(fn) fn() end
function r.set_action_options(flags) assert(flags==3) end
function r.time_precise() return 0 end
function r.EnumProjects() return proj end
function r.GetProjectStateChangeCount() return 12 end
function r.GetPlayState() return 0 end
function r.GetGlobalAutomationOverride() return -1 end
function r.CountTracks(t) assert(t==proj);return #proj end
function r.GetTrack(t,i) assert(t==proj);return proj[i+1] end
function r.GetTrackGUID(t) return t.guid end
function r.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function r.GetSetMediaTrackInfo_String(t,k,v,set)
  assert(k=='P_NAME' and not set)
  return true,t.name
end
function r.GetParentTrack() return nil end
function r.IsTrackSelected() return false end
function r.TrackFX_GetCount() return 0 end
function r.CountTrackMediaItems() return 0 end
function r.GetTrackNumSends(t,cat) return #links(t,cat) end
function r.GetTrackSendInfo_Value(t,cat,i,k) return assert(links(t,cat)[i+1])[k] end
function r.ValidatePtr2(p,t,kind) return p==proj and
  ((kind=='MediaTrack*' and (t==a or t==b or t==c)) or (kind=='TrackEnvelope*' and t.id~=nil)) end
function r.GetTrackEnvelopeByChunkName() return nil end
function r.GetSetEnvelopeInfo_String(e,k,v,set)
  assert(not set and k=='GUID')
  return true,('{A0000000-0011-4000-B000-%012x}'):format(e.id)
end
function r.GetEnvelopeStateChunk() return true,'<AUXVOLENV\nACT 0 -1\n>\n' end
function r.CountEnvelopePoints() return 0 end
function r.CountAutomationItems() return 0 end
function r.GetExtState() return "" end
begun,ended,mutations=0,0,0
function r.Undo_BeginBlock2(p) assert(p==proj);begun=begun+1 end
function r.Undo_EndBlock2(p,title) assert(p==proj);ended=ended+1;last=title end
function r.Undo_CanUndo2() return last end
function r.PreventUIRefresh() end
function r.TrackList_AdjustWindows() end
function r.UpdateArrange() end
function r.SetMediaTrackInfo_Value(t,k,v)
  mutations=mutations+1
  t[k]=v
  return true
end
function r.CreateTrackSend(u,t)
  mutations=mutations+1
  edge(u,t,0,0)
  return #u.sends-1
end
function r.RemoveTrackSend(t,cat,i)
  assert(cat==0)
  mutations=mutations+1
  return table.remove(t.sends,i+1)~=nil
end
-- A and C have the same visible name. The A->B sends and B receives start in
-- different orders. IDs in the event log come only from simulated envelopes.
b.I_NCHAN=6
a.name,c.name="Twin","Twin"
local V,P="P_ENV:<VOLENV","P_ENV:<PANENV"
local other=edge(a,b,0,0)
local decoy=edge(c,b,0,2)
decoy.D_VOL=.625
local function eid(s) return s[V].id end
local function ordered(t,cat)
  local rows=links(t,cat)
  if cat==-1 then table.sort(rows,function(x,y) return eid(x)>eid(y) end) end
  return rows
end
local function row(t,cat,i)
  local s=ordered(t,cat)[i+1]
  assert(s,"bad route index")
  return s
end
local override,play=-1,0
function r.GetGlobalAutomationOverride() return override end
function r.GetPlayState() return play end
local guid=r.GetSetEnvelopeInfo_String
function r.GetSetEnvelopeInfo_String(e,k,v,w)
  assert(not w and k=="GUID")
  if e.noGuid then return false,"" end
  if e.zeroGuid then return true,"{00000000-0000-0000-0000-000000000000}" end
  return guid(e,k,v,w)
end
function r.GetEnvelopeStateChunk(e)
  if e.badChunk then return false,"" end
  return true,("<%s\nACT %d -1\nARM %d\n>\n"):format(
    e.id<100 and "AUXVOLENV" or "AUXPANENV",e.active or 0,e.armed or 0)
end
function r.CountEnvelopePoints(e) return e.points or 0 end
function r.CountAutomationItems(e) return e.items or 0 end
events,reads={},{}
local function event(op,s,key,old,request,actual)
  table.insert(events,{op=op,id=s and eid(s),key=key,old=old,request=request,actual=actual})
end
function r.GetTrackSendInfo_Value(t,cat,i,k)
  local s=row(t,cat,i)
  local v=s[k]
  if k==V and s.hideVolume then v=nil end
  if cat==-1 and s.rxFault and k=="D_VOL" then v=s.rxFault end
  if observing and k=="D_VOL" then
    table.insert(reads,{cat=cat,id=eid(s),index=i,value=v,after=#events})
  end
  return v
end
local function replaced(s,reuse)
  -- Same index, same public fields. For 'reuse' the two synthetic pointer
  -- values are reused too. The only changed observable is the envelope GUID.
  local rows=s.P_SRCTRACK.sends
  local new=edge(s.P_SRCTRACK,s.P_DESTTRACK,s.I_SRCCHAN,s.I_DSTCHAN)
  assert(table.remove(rows)==new)
  for k,v in pairs(s) do if k~=V and k~=P then new[k]=v end end
  if reuse then
    for _,k in ipairs({V,P}) do s[k].id=new[k].id;new[k]=s[k] end
  end
  for i,v in ipairs(rows) do if v==s then rows[i]=new;return new end end
  error("missing test subject")
end
function external(kind,s)
  s=s or s0
  local side,m=kind:match("^(%a+)([234])$")
  if side=="src" then a.I_AUTOMODE=tonumber(m)
  elseif side=="dst" then b.I_AUTOMODE=tonumber(m)
  elseif side=="global" then override=tonumber(m)
  elseif side=="send" then s.I_AUTOMODE=tonumber(m)
  elseif kind=="normal" then return
  elseif kind=="record" then play=5
  elseif kind=="read" then a.I_AUTOMODE,b.I_AUTOMODE,override=3,4,1
  elseif kind=="active" then s[V].active=1
  elseif kind=="point" then s[V].points=1
  elseif kind=="panpoint" then s[P].points=1
  elseif kind=="item" then s[V].items=1
  elseif kind=="armed" then s[V].active,s[V].armed=1,1
  elseif kind=="chunk" then s[V].badChunk=true
  elseif kind=="hidden" then s.hideVolume=true
  elseif kind=="noguid" then s[V].noGuid=true
  elseif kind=="zero-guid" then s[V].zeroGuid=true
  elseif kind=="feedback" then edge(b,a,0,0)
  elseif kind=="order" then a.sends[1],a.sends[2]=a.sends[2],a.sends[1]
  elseif kind=="tracks" then
    proj[1],proj[3]=proj[3],proj[1]
    a.IP_TRACKNUMBER,c.IP_TRACKNUMBER=c.IP_TRACKNUMBER,a.IP_TRACKNUMBER
  elseif kind=="swap" or kind=="swap-order" then
    local peer=s==s0 and other or s0
    s.I_DSTCHAN,peer.I_DSTCHAN=peer.I_DSTCHAN,s.I_DSTCHAN
    if kind=="swap-order" then
      local last=#a.sends
      a.sends[1],a.sends[last]=a.sends[last],a.sends[1]
    end
  elseif kind=="replace" or kind=="reuse" then
    local new=replaced(s,kind=="reuse")
    if s==s0 then s0=new end
  elseif kind=="duplicate" or kind=="occupy" then
    if kind=="occupy" then assert(table.remove(a.sends,1)~=s) end
    local copy=edge(a,b,s.I_SRCCHAN,s.I_DSTCHAN)
    for k,v in pairs(s) do if k~=V and k~=P then copy[k]=v end end
  elseif kind=="lost" then
    for i,v in ipairs(a.sends) do if v==s then table.remove(a.sends,i);return end end
    error("missing target")
  elseif kind=="volume" then s.D_VOL=.375
  elseif kind=="tiny-step" then s.D_VOL=s.D_VOL+2^-27
  elseif kind=="pan" then s.D_PAN=.4
  elseif kind=="main" then a.B_MAINSEND=1
  elseif kind=="mix" then
    s.B_MUTE,s.B_PHASE,s.B_MONO,s.I_SENDMODE=1,1,1,3
    s.D_PAN,s.D_PANLAW,s.I_MIDIFLAGS=-.375,.707,0
  elseif kind=="zero" then s.D_VOL=0
  elseif kind=="tiny" then s.D_VOL=1e-30
  elseif kind=="rx" then s.rxFault=.125
  else error("unknown test change: "..kind) end
end
local create,remove=r.CreateTrackSend,r.RemoveTrackSend
function r.CreateTrackSend(src,dst)
  local i=create(src,dst)
  added=src.sends[i+1]
  event("create",added)
  return i
end
function r.RemoveTrackSend(src,cat,i)
  event("remove",row(src,cat,i))
  return remove(src,cat,i)
end
function r.SetTrackSendInfo_Value(t,cat,i,k,v)
  local s=row(t,cat,i)
  local old=s[k]
  mutations=mutations+1
  local mode=injectSetter
  injectSetter=nil
  assert(t==a and cat==0)
  if mode=="round" then s[k]=string.unpack("f",string.pack("f",v))
  elseif mode=="wrong" then s[k]=.75
  elseif mode~="ignore" then s[k]=v end
  event("set",s,k,old,v,s[k])
  if mode=="rx" then external("rx",s) end
  if k=="I_DSTCHAN" and interfere then external(interfere,s) end
  if mode=="throw" then error("synthetic setter exception") end
  return mode~="false"
end
local setTrack=r.SetMediaTrackInfo_Value
function r.SetMediaTrackInfo_Value(t,k,v)
  event("track",nil,t.guid.."."..k,t[k],v)
  if k=="D_VOL" and onFader then
    local change=onFader
    onFader=nil
    external(change,focusAdded and assert(added) or s0)
  end
  return setTrack(t,k,v)
end
local getName=r.GetSetMediaTrackInfo_String
function r.GetSetMediaTrackInfo_String(t,k,v,write)
  if not write then return getName(t,k,v,write) end
  assert(t==c and k=="P_NAME" and (v=="test" or (t.name=="test" and v=="Twin")),"unexpected rename")
  mutations=mutations+1
  event("rename",nil,t.guid,t.name,v)
  if v=="Twin" then t.name=v;return true end
  local s=focusAdded and assert(added) or s0
  if onRename then external(onRename,s) end
  if snapshotFault then snapshotFault() end
  if failRename=="throw" then error("synthetic later exception") end
  if failRename then return false end
  t.name=v
  return true
end
