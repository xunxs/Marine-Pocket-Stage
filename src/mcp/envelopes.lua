-- One representation for queries, approval evidence and post-write checks.
-- Base envelopes only. Automation items and modulated parameters stay intact.
local envIO=(function()
  local shapes={[0]="linear","square","slow_start_end","fast_start","fast_end","bezier"}
  local function chunk(env)
    local ok,s=r.GetEnvelopeStateChunk(env,"",false)
    requireThat(ok and #s<=4*1024*1024,"ENVELOPE_UNAVAILABLE")
    return s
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
      local n=resolveFx(t,id)
      fxAvailable(t,n)
      local k=tonumber(param:match("^k(%d+)_"))
      requireThat(k and k<r.TrackFX_GetNumParams(t,n.idx),"STALE_PARAM")
      local p=parameter(t,n,k)
      requireThat(p.param_ref==param,"STALE_PARAM")
      if (p.blocked_reason and p.blocked_reason~="PARAM_CONTROLLED") or p.discrete
        or not reader.fxParamSafe(t,n,k,true) then row.blocked_reason="PARAM_CONTROLLED" end
      x.idx,x.k,x.node=n.idx,k,n
      x.env=r.GetFXEnvelope(t,x.idx,k,false)
      row.fx_ref,row.param_ref,row.name,row.parameter=id,param,label(n.name),p.name
      row.unit="fx_raw"
      x.base,row.min,row.max=r.TrackFX_GetParam(t,n.idx,k)
      x.format=function(value)
        local ok,s=r.TrackFX_FormatParamValue(t,n.idx,k,value)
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
  local function points(x,offset,limit)
    local e,row=x.env,x.row
    local out,n,outside=array(),0,5381
    local total=e and r.CountEnvelopePoints(e) or 0
    requireThat(total<=65536,"ENVELOPE_TOO_LARGE")
    local lo,hi=row.start_ms/1000,row.end_ms/1000
    local indices={}
    for i=0,total-1 do
      local ok,t,v,s,b=r.GetEnvelopePoint(e,i)
      requireThat(ok and shapes[s],"ENVELOPE_UNAVAILABLE")
      if t>=lo and t<hi then
        if n>=offset and n<offset+limit then
          local value=r.ScaleFromEnvelopeMode(x.mode,v)
          if row.unit=="db" then value=value<=0 and -150 or 20*math.log(value,10) end
          out[#out+1]={time_ms=t*1000,value=value,shape=shapes[s],tension=b,
                       display=x.format and x.format(value)}
        end
        n=n+1
        indices[n]=i
      else
        outside=fold(outside,string.pack("ddid",t,v,s,b))
      end
    end
    return out,n,outside,indices,total
  end
  local function parse(x,unit,data,unpackValue,decode)
    local pts,row=array(),x.row
    x.byDisplay=unit=="display"
    if unit=="clear" then requireThat(data=="-","BAD_POINTS");return pts end
    requireThat(unit==row.unit or (unit=="display" and row.lane=="fx"),"BAD_ENVELOPE_UNIT")
    local last=-1
    requireThat(not data:find("__") and data:sub(1,1)~="_" and data:sub(-1)~="_","BAD_POINTS")
    for bits in data:gmatch("[^_]+") do
      local ms=unpackValue(bits:sub(1,16))
      local shape=tonumber(bits:sub(17,17))
      local b=unpackValue(bits:sub(18,33))
      requireThat(ms>=row.start_ms and ms<row.end_ms and ms>last and #pts<256 and shapes[shape]
        and math.abs(b)<=1 and (shape==5 or b==0),"INVALID_POINT")
      local raw=bits:sub(34)
      local v=unit=="display" and resolveNumeric(decode(raw),x.format,row.min,row.max) or unpackValue(raw)
      requireThat(v>=row.min and v<=row.max,"ENVELOPE_VALUE_RANGE")
      pts[#pts+1]={time_ms=ms,value=v,shape=shapes[shape],tension=b,display=x.format and x.format(v)}
      last=ms
    end
    requireThat(#pts>0,"BAD_POINTS")
    return pts
  end
  local function write(step)
    local x=step.x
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
    -- Exact indices give half-open intervals even at an existing boundary.
    for i=#x.indices,1,-1 do
      requireThat(r.DeleteEnvelopePointEx(e,-1,x.indices[i]),"POINT_DELETE_FAILED")
    end
    if #x.indices>0 and #x.indices==x.total and r.CountEnvelopePoints(e)>0 then
      local s=chunk(e):gsub("\nPT [^\n]*","")
      requireThat(r.SetEnvelopeStateChunk(e,s,false),"POINT_DELETE_FAILED")
    end
    for _,pt in ipairs(step.after) do
      local shape=0
      while shapes[shape]~=pt.shape do shape=shape+1 end
      local v=pt.value
      if x.row.unit=="db" then v=v<=-150 and 0 or 10^(v/20) end
      requireThat(r.InsertEnvelopePoint(e,pt.time_ms/1000,r.ScaleToEnvelopeMode(x.mode,v),
        shape,pt.tension,false,true),"POINT_INSERT_FAILED")
    end
    r.Envelope_SortPoints(e)
    if #step.after>0 and not chunk(e):find("\nACT 1",1,true) then
      local enabled=chunk(e):gsub("\nACT 0","\nACT 1")
      requireThat(r.SetEnvelopeStateChunk(e,enabled,false),"ENVELOPE_ACTIVATION_FAILED")
    end
    local actual,n,outside=points(x,0,256)
    local active=chunk(e):find("\nACT 1",1,true)~=nil
    requireThat(n==#step.after and outside==x.outside and (#step.after==0 or active),"ENVELOPE_READBACK_FAILED")
    for i,p in ipairs(step.after) do
      local q=actual[i]
      requireThat(math.abs(q.time_ms-p.time_ms)<1e-5 and math.abs(q.value-p.value)<1e-5
        and p.shape==q.shape and math.abs(p.tension-q.tension)<1e-5
        and (not x.byDisplay or p.display==q.display),"POINT_READBACK_FAILED")
    end
    return {op=step.action,target=x.row,active=active,points=actual}
  end
  local function restore(x)
    if not x.env then return true end
    if x.blank then
      local empty=x.blank:gsub("\nACT 1","\nACT 0"):gsub("\nVIS 1","\nVIS 0")
      if not r.SetEnvelopeStateChunk(x.env,empty,false) or r.GetFXEnvelope(x.t,x.idx,x.k,false) then return false end
      -- Creating the first envelope on a free dial can leave mod.active
      -- latched even after removing every point and the envelope itself.
      local key="param."..x.k..".mod.active"
      if reader.fxGet(x.t,x.idx,key)=="1" then
        r.TrackFX_SetNamedConfigParm(x.t,x.idx,key,"0")
      end
      if not reader.fxParamSafe(x.t,x.node,x.k) then return false end
      if r.TrackFX_GetParam(x.t,x.idx,x.k)~=x.base then
        r.TrackFX_SetParam(x.t,x.idx,x.k,x.base)
      end
      return r.TrackFX_GetParam(x.t,x.idx,x.k)==x.base
    end
    return r.SetEnvelopeStateChunk(x.env,x.state,false) and chunk(x.env)==x.state
  end
  local function active(env) return chunk(env):find("\nACT 1",1,true)~=nil end
  return {resolve=resolve,points=points,parse=parse,write=write,restore=restore,active=active}
end)()
if op=="envelope" then
  local offset,limit,version=tonumber(a[5]),tonumber(a[6]),a[7]
  requireThat(a[4] and offset and offset>=0 and offset%1==0 and limit and limit%1==0 and
    limit>=1 and limit<=256 and version and not a[8],"BAD_QUERY")
  local x=envIO.resolve(a[4])
  local token="i"..string.format("%016x",fold(fold(5381,a[4]),x.state))
  requireThat(version==token or (offset==0 and version=="-"),"STALE_CURSOR")
  result.tracks,result.target=nil,x.row
  result.points,result.total=envIO.points(x,offset,limit)
  if offset+#result.points<result.total then result.next_offset=offset+#result.points;result.page_version=token end
  return result
end
