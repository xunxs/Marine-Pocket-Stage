-- One representation for queries, approval evidence and post-write checks.
-- Base envelopes only. Automation items and modulated parameters stay intact.
local envIO=(function()
  local shapes={[0]="linear","square","slow_start_end","fast_start","fast_end","bezier"}
  local function chunk(env)
    local ok,s=r.GetEnvelopeStateChunk(env,"",false)
    requireThat(ok and #s<=4*1024*1024,"ENVELOPE_UNAVAILABLE")
    return s
  end
  local function fxParameter(t,n,param)
    local k=tonumber(param:match("^k(%d+)_"))
    requireThat(k and k<r.TrackFX_GetNumParams(t,n.idx),"STALE_PARAM")
    local p=parameter(t,n,k)
    requireThat(p.param_ref==param,"STALE_PARAM")
    local blocked=(p.blocked_reason and p.blocked_reason~="PARAM_CONTROLLED") or p.discrete
      or not reader.fxParamSafe(t,n,k,true)
    return k,p,blocked
  end
  local function resolve(spec)
    local lane,id,param,start,finish=spec:match("^(%a+),([%w_]+),([%w_%-]+),(%d+),(%d+)$")
    start,finish=tonumber(start),tonumber(finish)
    requireThat(start and start<finish and finish<=86400000,"BAD_WINDOW")
    local tr=lane=="fx" and id:match("^(t_%x+_%x+)_fx_%x+$") or id
    local t
    for i=0,count-1 do
      local candidate=r.GetTrack(proj,i)
      if ref(candidate)==tr then requireThat(not t,"AMBIGUOUS_TRACK");t=candidate end
    end
    requireThat(t,"STALE_TARGET")
    local row={lane=lane,track_ref=tr,start_ms=start,end_ms=finish}
    local x={row=row,t=t,key=id..":"..param..":"..lane}
    if lane=="fx" then
      local n=fxAvailable(t,resolveFx(t,id))
      local k,p,blocked=fxParameter(t,n,param)
      if blocked then row.blocked_reason="PARAM_CONTROLLED" end
      x.idx,x.k,x.node,x.approved=n.idx,k,n,n
      x.env=r.GetFXEnvelope(t,x.idx,k,false)
      row.fx_ref,row.param_ref,row.name,row.parameter=id,param,label(n.name),p.name
      row.unit="fx_raw"
      x.base,row.min,row.max=r.TrackFX_GetParam(t,n.idx,k)
      x.format=function(value)
        local ok,s=r.TrackFX_FormatParamValue(t,x.idx,k,value)
        if ok and s~="" and #s<=256 then return label(s) end
      end
    else
      requireThat((lane=="volume" or lane=="pan") and param=="-","BAD_LANE")
      local volume=lane=="volume"
      row.unit,row.min,row.max=volume and "db" or "pan",volume and -150 or -1,volume and 12 or 1
      x.env=r.GetTrackEnvelopeByChunkName(t,volume and "<VOLENV2" or "<PANENV2")
      requireThat(x.env,"ENVELOPE_UNAVAILABLE")
      x.base=number(t,volume and "D_VOL" or "D_PAN")
    end
    x.state=x.env and chunk(x.env) or ""
    row.active=x.state:find("\nACT 1",1,true)~=nil
    row.automation_items=x.env and r.CountAutomationItems(x.env) or 0
    if row.automation_items>0 then row.blocked_reason="AUTOMATION_ITEMS_PRESENT" end
    x.mode=x.env and r.GetEnvelopeScalingMode(x.env) or 0
    return x
  end
  -- Compare native samples, including selection. Neither the printed chunk
  -- nor a display tolerance establishes who owns a point during compensation.
  local function sample(t,v,s,b,sel)
    return string.pack("ddBdb",t,v,s,b,sel and 1 or 0)
  end
  local function get(e,i)
    local ok,t,v,s,b,sel=r.GetEnvelopePoint(e,i)
    requireThat(ok and shapes[s],"ENVELOPE_UNAVAILABLE")
    return sample(t,v,s,b,sel),t,v,s,b
  end
  local function present(x,t,v,s,b)
    local row=x.row
    local value=r.ScaleFromEnvelopeMode(x.mode,v)
    if row.unit=="db" then value=value<=0 and -150 or 20*math.log(value,10) end
    -- Shorten milliseconds only when the exact native time survives.
    local ms=t*1000
    local short=tonumber(tostring(ms))
    if short/1000==t and short>=row.start_ms and short<row.end_ms then ms=short end
    return {time_ms=ms,value=value,shape=shapes[s],tension=b}
  end
  local function points(x,offset,limit)
    local e,row=x.env,x.row
    local out,n,inside,outside=array(),0,{},{}
    local total=e and r.CountEnvelopePoints(e) or 0
    requireThat(total>=0 and total<=65536,"ENVELOPE_TOO_LARGE")
    local lo,hi=row.start_ms/1000,row.end_ms/1000
    local indices={}
    for i=0,total-1 do
      local raw,t,v,s,b=get(e,i)
      if t>=lo and t<hi then
        if n>=offset and n<offset+limit then
          local point=present(x,t,v,s,b)
          point.display=x.format and x.format(point.value)
          out[#out+1]=point
        end
        n=n+1
        inside[n],indices[n]=raw,i
      elseif op~="envelope" and op~="recheck" then
        outside[#outside+1]=raw
      end
    end
    if not x.inside then x.inside=inside end
    return out,n,table.concat(outside),indices,total,inside
  end
  local function shapeId(name)
    for i=0,#shapes do if shapes[i]==name then return i end end
  end
  local function linear(x,p)
    if x.row.unit=="db" then return p.value<=-150 and 0 or 10^(p.value/20) end
    return p.value
  end
  local function native(x,p)
    return p.time_ms/1000,r.ScaleToEnvelopeMode(x.mode,linear(x,p)),shapeId(p.shape),p.tension
  end
  local function same(x,old,after)
    if #old~=#after then return false end
    for i,p in ipairs(after) do
      local a=old[i]
      local t,v,s,b=native(x,p)
      if sample(t,v,s,b,false):sub(1,-2)~=x.inside[i]:sub(1,-2)
          and not (p.time_ms==a.time_ms and p.value==a.value and p.shape==a.shape and p.tension==a.tension) then
        return false
      end
    end
    return true
  end
  -- Review only. Authorization still binds the complete operations and
  -- exact dependencies. Include timing, value, tension and outgoing shape.
  local function curve(pts)
    if #pts==0 then return {point_count=0} end
    local code,lo,hi=0xcbf29ce484222325,math.huge,-math.huge
    for _,p in ipairs(pts) do
      local bytes=string.pack(">dddB",p.time_ms,p.value,p.tension,shapeId(p.shape))
      for i=1,#bytes do code=(code~bytes:byte(i))*1099511628211 end
      lo=math.min(lo,p.value);hi=math.max(hi,p.value)
    end
    return {point_count=#pts,first=pts[1],last=pts[#pts],min_value=lo,max_value=hi,
            curve_id=string.format("%016x",code)}
  end
  local function parse(x,unit,data,unpackValue,decode)
    local pts,row=array(),x.row
    x.byDisplay=unit=="display"
    if unit=="clear" then requireThat(data=="-","BAD_POINTS");return pts end
    requireThat(unit==row.unit or (unit=="display" and row.lane=="fx"),"BAD_ENVELOPE_UNIT")
    local last,previous=-1,-1
    requireThat(not data:find("__") and data:sub(1,1)~="_" and data:sub(-1)~="_","BAD_POINTS")
    for bits in data:gmatch("[^_]+") do
      local ms=unpackValue(bits:sub(1,16))
      local shape=tonumber(bits:sub(17,17))
      local b=unpackValue(bits:sub(18,33))
      local t=ms/1000
      requireThat(ms>=row.start_ms and ms<row.end_ms and ms>last and #pts<x.limit and shapes[shape]
        and t>=row.start_ms/1000 and t<row.end_ms/1000 and t>previous
        and math.abs(b)<=1 and (shape==5 or b==0),"INVALID_POINT")
      local raw=bits:sub(34)
      local v=unit=="display" and resolveNumeric(decode(raw),x.format,row.min,row.max) or unpackValue(raw)
      requireThat(v>=row.min and v<=row.max,"ENVELOPE_VALUE_RANGE")
      pts[#pts+1]={time_ms=ms,value=v,shape=shapes[shape],tension=b,display=x.format and x.format(v)}
      last,previous=ms,t
    end
    requireThat(#pts>0,"BAD_POINTS")
    return pts
  end
  -- An ordinary FX lane can have mod.active set with every source off.
  local function plainLane(t,n,k)
    local key="param."..k.."."
    return n.parent.idx==-1 and reader.fxGet(t,n.idx,key.."mod.active")=="1"
      and reader.fxGet(t,n.idx,key.."plink.active")=="0"
      and reader.fxGet(t,n.idx,key.."lfo.active")=="0"
      and reader.fxGet(t,n.idx,key.."acs.active")=="0"
  end
  -- A nested lane is exposed through each parent. Bind the mapping numbers
  -- as well as the shared handle, never a computed container address.
  local function mappedDial(t,n,k,env)
    local path={}
    while n.parent.idx~=-1 do
      local parent=n.parent
      k=tonumber(reader.fxGet(t,parent.idx,"container_map.get."..n.idx.."."..k))
      if not k or r.GetFXEnvelope(t,parent.idx,k,false)~=env then return end
      path[#path+1]=k
      n=parent
    end
    return table.concat(path,","),n,k
  end
  local function rebind(step,before)
    local x=step.x
    local t,row=x.t,x.row
    if not x.node then
      local volume=row.lane=="volume"
      local e=r.GetTrackEnvelopeByChunkName(t,volume and "<VOLENV2" or "<PANENV2")
      requireThat(e==x.env and r.CountAutomationItems(e)==0 and r.GetEnvelopeScalingMode(e)==x.mode,"PLAN_CHANGED")
      if before then
        requireThat(number(t,volume and "D_VOL" or "D_PAN")==x.base and chunk(e)==x.state,"PLAN_CHANGED")
      end
      return true
    end
    -- Only address resolution depends on an append on this track. Identity
    -- and write ownership must still be checked after edits on other tracks.
    local n=currentFx(step.dst,x.approved)
    local k,p,blocked=fxParameter(t,n,row.param_ref)
    requireThat(p.name==row.parameter,"STALE_PARAM")
    local base,lo,hi=r.TrackFX_GetParam(t,n.idx,k)
    requireThat(lo==row.min and hi==row.max,"PLAN_CHANGED")
    local e=r.GetFXEnvelope(t,n.idx,k,false)
    -- After clearing the last point REAPER can hide a still-live lane from
    -- GetFXEnvelope. Only accept the original, empty handle on the same dial.
    local clearAll=#step.after==0 and #x.indices==x.total
    local hidden=not before and not e and x.observed and clearAll
    if hidden then
      requireThat(r.ValidatePtr2(proj,x.env,"TrackEnvelope*"),"PLAN_CHANGED")
      local track,fx,param=r.Envelope_GetParentTrack(x.env)
      requireThat(track==t and fx==n.idx and param==k and r.CountEnvelopePoints(x.env)==0,"PLAN_CHANGED")
      e=x.env
    end
    requireThat(e==x.env and (not e or (r.CountAutomationItems(e)==0 and
      r.GetEnvelopeScalingMode(e)==x.mode)),"PLAN_CHANGED")
    -- Never waive the pre-write guard. A new nested lane maps its parent,
    -- and a hidden lane can keep its original modulation flag.
    if x.maps then requireThat(mappedDial(t,n,k,e)==x.maps,"PLAN_CHANGED") end
    if blocked then
      requireThat(not before and not p.discrete and p.blocked_reason=="PARAM_CONTROLLED"
        and (x.maps or (hidden and x.plain and plainLane(t,n,k))),"PARAM_CONTROLLED")
    end
    if before then
      requireThat((row.active or base==x.base) and (not e or chunk(e)==x.state),"PLAN_CHANGED")
      if clearAll then x.plain=plainLane(t,n,k) end
    end
    x.node,x.idx=n,n.idx
    return true
  end
  local function matches(x,expected)
    local _,n,outside,_,_,inside=points(x,0,0)
    return n==#expected and outside==x.outside and table.concat(inside)==table.concat(expected)
  end
  local function guard(step)
    rebind(step,true)
    requireThat(matches(step.x,step.x.inside),"PLAN_CHANGED")
  end
  local function verify(step)
    local x=step.x
    local actual,n,outside,_,_,inside=points(x,0,x.limit)
    local state=chunk(x.env)
    requireThat(not x.observed or state==x.observed,"ENVELOPE_READBACK_FAILED")
    local active=state:find("\nACT 1",1,true)~=nil
    requireThat(n==#step.after and outside==x.outside and (#step.after==0 or active)
      and table.concat(inside)==table.concat(x.current),"ENVELOPE_READBACK_FAILED")
    for i,p in ipairs(step.after) do
      local q=actual[i]
      requireThat(math.abs(q.time_ms-p.time_ms)<1e-5 and math.abs(q.value-p.value)<1e-5
        and p.shape==q.shape and math.abs(p.tension-q.tension)<1e-5
        and (not x.byDisplay or p.display==q.display),"POINT_READBACK_FAILED")
    end
    -- A later operation can invalidate the first readback on any lane.
    if not x.observed then
      x.observed=state
      if x.blank and x.node.parent.idx~=-1 then x.maps=mappedDial(x.t,x.node,x.k,x.env) end
    end
    local row={op=step.action,target=x.row,active=active}
    if x.dense and #actual>256 then row.curve=curve(actual) else row.points=actual end
    return row
  end
  local function write(step)
    local x=step.x
    x.current={table.unpack(x.inside)}
    if not x.env then
      x.env=r.GetFXEnvelope(x.t,x.idx,x.k,true)
      requireThat(x.env,"ENVELOPE_CREATE_FAILED")
      x.mode=r.GetEnvelopeScalingMode(x.env)
      x.blank=chunk(x.env):gsub("\nPT [^\n]*",""):gsub("\nARM 1","\nARM 0")
    end
    local e=x.env
    if #step.after>0 and (x.blank or not x.row.active) then
      local s=(x.blank or x.state):gsub("\nACT 0","\nACT 1"):gsub("\nVIS 0","\nVIS 1")
      requireThat(r.SetEnvelopeStateChunk(e,s,false),"ENVELOPE_ACTIVATION_FAILED")
    end
    if x.same then return verify(step) end
    -- Recheck the next deletion against its original index AND full sample.
    -- One read per deletion also catches an intervening edit after success.
    local count=x.total
    for i=#x.indices,1,-1 do
      local index=x.indices[i]
      requireThat(r.CountEnvelopePoints(e)==count and get(e,index)==x.current[i],"PLAN_CHANGED")
      requireThat(r.DeleteEnvelopePointEx(e,-1,index),"POINT_DELETE_FAILED")
      count,x.current[i]=count-1,nil
    end
    requireThat(r.CountEnvelopePoints(e)==count,"ENVELOPE_READBACK_FAILED")
    for i,pt in ipairs(step.after) do
      local t,v,s,b=native(x,pt)
      requireThat(r.InsertEnvelopePoint(e,t,v,s,b,false,true),"POINT_INSERT_FAILED")
      x.current[i]=sample(t,v,s,b,false)
    end
    r.Envelope_SortPoints(e)
    if #step.after>0 and not chunk(e):find("\nACT 1",1,true) then
      -- An empty dormant lane ignores ACT until its first points exist.
      -- The host's printed PT rows round times, values and tension. While
      -- activating this new lane, retain the exact times and tensions.
      requireThat(x.total==0 and matches(x,x.current),"ENVELOPE_READBACK_FAILED")
      local enabled=chunk(e):gsub("\nACT 0","\nACT 1")
      local i=0
      enabled=enabled:gsub("\nPT %S+ (%S+) [^\n]*",function(saved)
        i=i+1
        local p=step.after[i]
        requireThat(p,"ENVELOPE_READBACK_FAILED")
        local t,_,s,b=native(x,p)
        local raw=linear(x,p)
        -- Keep the ordinary dB/display conversion stable over native undo
        -- when its stored value still gives the requested reading. Predict
        -- the exact sample *before* the setter, never adopt a later edit.
        if not x.dense and (x.byDisplay or x.row.unit=="db") then
          local printed=tonumber(saved)
          if printed and ((x.byDisplay and x.format(printed)==p.display)
              or (x.row.unit=="db" and printed>0 and math.abs(20*math.log(printed,10)-p.value)<1e-5)) then
            raw=printed
            x.current[i]=sample(t,r.ScaleToEnvelopeMode(x.mode,raw),s,b,false)
          end
        end
        return string.format("\nPT %.17g %.17g %d 1 0 0 %.17g",t,raw,s,b)
      end)
      requireThat(i==#step.after and r.SetEnvelopeStateChunk(e,enabled,false),"ENVELOPE_ACTIVATION_FAILED")
    end
    return verify(step)
  end
  local function restore(x)
    if not x.env then return true end
    -- Both restore paths replace the whole lane, including out-of-window points.
    if not x.current or not matches(x,x.current) then return false end
    local state=chunk(x.env)
    if x.observed then
      if state~=x.observed then return false end
    else
      -- A failed call with a visible effect is ambiguous, even when the
      -- effect is identical to the request. Only known successes are owned.
      if state==x.state and table.concat(x.current)==table.concat(x.inside) then return true end
      if x.node or state:gsub("\nPT [^\n]*","")~=x.state:gsub("\nPT [^\n]*","") then return false end
    end
    if x.blank then
      local t,n,k=x.t,x.node,x.k
      if x.maps then
        -- Only the newly exposed, unmodulated outer dial carries the latch.
        -- Its value may already follow this batch's lane at the edit cursor.
        local path,owner,param=mappedDial(t,n,k,x.env)
        if path~=x.maps or not plainLane(t,owner,param) then return false end
        n,k=owner,param
        local v,lo,hi=r.TrackFX_GetParam(t,n.idx,k)
        if lo~=x.row.min or hi~=x.row.max or v~=r.TrackFX_GetParam(t,x.idx,x.k) then return false end
        if v~=x.base then
          local ok,value=r.Envelope_Evaluate(x.env,r.GetCursorPositionEx(proj),0,1)
          if not ok or ok==0 or v~=r.ScaleFromEnvelopeMode(x.mode,value) then return false end
        end
      end
      local empty=x.blank:gsub("\nACT 1","\nACT 0"):gsub("\nVIS 1","\nVIS 0")
      if not r.SetEnvelopeStateChunk(x.env,empty,false) or r.GetFXEnvelope(x.t,x.idx,x.k,false) then return false end
      if x.maps and (mappedDial(t,x.node,x.k,nil)~=x.maps or not plainLane(t,n,k)) then return false end
      -- Creating the first envelope on a free dial can leave mod.active
      -- latched even after removing every point and the envelope itself.
      local key="param."..k..".mod.active"
      if reader.fxGet(t,n.idx,key)=="1" then
        r.TrackFX_SetNamedConfigParm(t,n.idx,key,"0")
      end
      if not reader.fxParamSafe(t,n,k) then return false end
      if r.TrackFX_GetParam(t,n.idx,k)~=x.base then
        r.TrackFX_SetParam(t,n.idx,k,x.base)
        if x.maps then r.TrackFX_EndParamEdit(t,n.idx,k) end
      end
      -- The mapping itself remains even when the original value is restored.
      return not x.maps and r.TrackFX_GetParam(t,n.idx,k)==x.base
    end
    return r.SetEnvelopeStateChunk(x.env,x.state,false) and chunk(x.env)==x.state and matches(x,x.inside)
  end
  local function active(env) return chunk(env):find("\nACT 1",1,true)~=nil end
  return {resolve=resolve,points=points,parse=parse,write=write,restore=restore,active=active,
          rebind=rebind,verify=verify,guard=guard,same=same,curve=curve,present=present}
end)()
if op=="envelope" then
  local offset,limit,version=tonumber(a[5]),tonumber(a[6]),a[7]
  requireThat(a[4] and offset and offset>=0 and offset%1==0 and limit and limit%1==0 and
    limit>=1 and limit<=256 and version and not a[8],"BAD_QUERY")
  local x=envIO.resolve(a[4])
  result.points,result.total=envIO.points(x,offset,limit)
  local token="i"..string.format("%016x",fold(fold(fold(5381,a[4]),x.state),table.concat(x.inside)))
  requireThat(version==token or (offset==0 and version=="-"),"STALE_CURSOR")
  result.tracks,result.target=nil,x.row
  if offset+#result.points<result.total then result.next_offset=offset+#result.points;result.page_version=token end
  return result
end
