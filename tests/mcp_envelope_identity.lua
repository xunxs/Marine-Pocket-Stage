-- Independent REAPER oracle. Insertion uses the rack stride, observations
-- always ask the host for the current container_item and the instance GUID.
local r,cmd=reaper,...
local t,other=r.GetTrack(0,5),r.GetTrack(0,6)
local function field(idx,key)
  local ok,value=r.TrackFX_GetNamedConfigParm(t,idx,key)
  return ok and value or "-"
end
local function child(idx,j)
  return assert(tonumber(field(idx,"container_item."..(j-1))))
end
if cmd=="setup" or cmd=="nested" or cmd=="existing" then
  local stock=r.GetTrack(0,3)
  while r.TrackFX_GetCount(stock)>0 do assert(r.TrackFX_Delete(stock,0)) end
  while r.TrackFX_GetCount(t)>0 do assert(r.TrackFX_Delete(t,0)) end
  if cmd=="existing" then
    for j=1,3 do assert(r.TrackFX_AddByName(t,"ReaComp",false,-1)==j-1) end
    assert(r.TrackFX_SetParam(t,2,0,.5))
    assert(r.TrackFX_EndParamEdit(t,2,0))
    local e=assert(r.GetFXEnvelope(t,2,0,true))
    assert(r.InsertEnvelopePoint(e,0,.5,0,0,false,false))
    assert(r.InsertEnvelopePoint(e,.5,.75,0,0,false,false))
  else
    assert(r.TrackFX_AddByName(t,"Container",false,-1)==0)
    local base,step=0x2000000+1,r.TrackFX_GetCount(t)+1
    if cmd=="nested" then
      assert(r.TrackFX_AddByName(t,"Container",false,-1000-base-step)>=0)
      base,step=child(0,1),step*(tonumber(field(0,"container_count"))+1)
    end
    for j=1,3 do
      assert(r.TrackFX_AddByName(t,"ReaComp",false,-1000-base-step*j)>=0)
    end
  end
  assert(r.SetMediaTrackInfo_Value(other,"D_VOL",1))
  r.Undo_OnStateChangeEx("Fixture FX", -1,-1)
  r.Undo_BeginBlock2(0)
  assert(r.SetMediaTrackInfo_Value(other,"D_VOL",.625))
  r.Undo_EndBlock2(0,"A1 manual volume",-1)
elseif cmd=="external" then
  local idx=child(0,3)
  r.Undo_BeginBlock2(0)
  assert(r.TrackFX_SetParam(t,idx,0,.875))
  assert(r.TrackFX_EndParamEdit(t,idx,0))
  r.Undo_EndBlock2(0,"A1 external dial",-1)
elseif cmd=="undoExternal" then
  assert(r.Undo_CanUndo2(0)=="A1 external dial" and r.Undo_DoUndo2(0)~=0)
elseif cmd=="checkManual" then
  assert(r.Undo_CanUndo2(0)=="A1 manual volume" and r.Undo_DoUndo2(0)~=0)
  assert(r.GetMediaTrackInfo_Value(r.GetTrack(0,6),"D_VOL")==1)
  assert(r.Undo_CanRedo2(0)=="A1 manual volume" and r.Undo_DoRedo2(0)~=0)
  assert(r.GetMediaTrackInfo_Value(r.GetTrack(0,6),"D_VOL")==.625)
elseif cmd=="redo" then
  assert((r.Undo_CanRedo2(0) or ""):match("^MARINE MCP"))
  assert(r.Undo_DoRedo2(0)~=0)
elseif cmd=="inspect" then
  local count=tonumber(field(0,"container_count"))
  local parent=count and (count==1 and child(0,1) or 0)
  assert(not parent or tonumber(field(parent,"container_count"))==3)
  local out={r.TrackFX_GetCount(t),r.TrackFX_GetCount(other),r.GetMediaTrackInfo_Value(other,"D_VOL"),
             r.Undo_CanUndo2(0) or "-",r.Undo_CanRedo2(0) or "-"}
  for j=1,3 do
    local idx=parent and child(parent,j) or j-1
    local ok,ident=r.TrackFX_GetParamIdent(t,idx,0,"")
    assert(ok and r.TrackFX_GetParamFromIdent(t,idx,ident)==0)
    local e=r.GetFXEnvelope(t,idx,0,false)
    local mapping=parent and field(parent,"container_map.get."..idx..".0") or "-"
    local outer=mapping
    if count==1 and mapping~="-" then
      outer=field(0,"container_map.get."..parent.."."..mapping)
      mapping=mapping.."/"..outer
    end
    if not e and mapping~="-" then
      -- After compensation the mapping remains, but it must not keep a
      -- hidden envelope or a modulation latch on the outer container.
      assert(tonumber(outer) and not r.GetFXEnvelope(t,0,tonumber(outer),false))
      for _,kind in ipairs({"mod","plink","lfo","acs"}) do
        assert(field(0,"param."..outer.."."..kind..".active")~="1")
      end
    end
    local values={r.TrackFX_GetFXGUID(t,idx),string.format("%#x",idx),ident,
                  string.format("%.17g",r.TrackFX_GetParam(t,idx,0)),field(idx,"param.0.mod.active"),
                  field(idx,"param.0.lfo.active"),field(idx,"param.0.acs.active"),field(idx,"param.0.plink.active"),
                  mapping,e and "envelope" or "none"}
    if e then
      for k=0,r.CountEnvelopePoints(e)-1 do
        local got,time,value,shape,tension=r.GetEnvelopePoint(e,k)
        assert(got)
        values[#values+1]=string.format("%.9g:%.9g:%d:%.9g",time,value,shape,tension)
      end
    end
    out[#out+1]=table.concat(values,",")
  end
  return table.concat(out,"|")
else error("unknown envelope fixture command") end
return "ok"
