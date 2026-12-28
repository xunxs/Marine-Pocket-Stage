-- In-memory worker profile. Neither files nor host calls leave this model.
local r=reaper
local root="Q:/MarineMCP/Render-0123/"
local dir=root.."stems/"
local enum,get,ioSize=r.EnumProjects,r.TrackFX_GetFXName,r.TrackFX_GetIOSize
function reset(n)
  setup({0,0,n,0,0,0,0,0,0},2,1,3,8,true,"indirect",0,4,"","")
  voice=r.GetTrack(0,1)
  voice.name,voice.D_VOL="Twin",.25
  r.GetTrack(0,2).name="Twin"
  r.GetTrack(0,6).selected=true
  config,files,generated,selected={},{},{},{}
  visited,pins,commands,moved,largest=0,0,0,0,0
  copy,fault,reply,poll=false,"",nil,nil
end
function r.EnumProjects() return enum(),copy and root.."snapshot.rpp" or "Q:/model/lab.rpp" end
function r.GetResourcePath() return root:sub(1,-2) end
function r.GetMediaItemInfo_Value() return 0 end
function r.GetMediaItemTakeInfo_Value() return 0 end
function r.GetMediaSourceFileName() return "Q:/model/source.wav" end
function r.GetProjectTimeOffset() return 0 end
function r.time_precise() return 1 end
function r.defer(fn) poll=fn end
function r.TrackFX_GetFXName(...)
  if copy then visited=visited+1 end
  return get(...)
end
function r.TrackFX_GetIOSize(...)
  if copy then pins=pins+1 end
  return ioSize(...)
end
function r.SetTrackSelected(t,v)
  if t==voice and fault=="guid" then t.guid="{AB}" end
  if t==voice and fault=="number" then t.IP_TRACKNUMBER=8 end
  if t~=voice or fault~="selection" then t.selected=v end
end
function r.IsTrackSelected(t) return t.selected end
function r.SetOnlyTrackSelected(t)
  for i=0,r.CountTracks(0)-1 do
    local tr=r.GetTrack(0,i)
    tr.selected=tr==t
  end
end
function r.GetSelectedTrack(_,index)
  assert(index==0)
  for i=0,r.CountTracks(0)-1 do
    local tr=r.GetTrack(0,i)
    if tr.selected then return tr end
  end
end
function r.CountSelectedTracks()
  local total=0
  for i=0,r.CountTracks(0)-1 do if r.GetTrack(0,i).selected then total=total+1 end end
  return total
end
function r.GetSetProjectInfo(_,k,v,set)
  if set then config[k]=v end
  if k=="PROJECT_SRATE" and fault=="rate" then return 44100 end
  return config[k]
end
function r.GetSetProjectInfo_String(_,k,v,set)
  if set then config[k]=v;return true end
  assert(k=="RENDER_TARGETS")
  return fault~="readback",planned
end
function r.Main_OnCommand(id)
  commands=commands+1
  assert(id==42230 and commands==1)
  for i=1,r.CountTracks(0) do selected[i]=r.GetTrack(0,i-1).selected or false end
  if fault=="mode" then config.RENDER_SETTINGS=8193 end
  for name,body in pairs(generated) do files[name]=body end
end
function r.EnumerateSubdirectories(path,i)
  assert(path==dir)
  if i==0 and commands>0 and fault=="subdir" then return "extra" end
end
function r.EnumerateFiles(path,i)
  assert(path==dir)
  if i<0 then return end
  local names={}
  for file in pairs(files) do
    if file:sub(1,#dir)==dir then names[#names+1]=file:sub(#dir+1) end
  end
  table.sort(names)
  return names[#names-i]
end
function r.file_exists(path) return files[path]~=nil end
os={date=os.date,time=function() return 1700000000 end}
function os.remove(path)
  if path==root.."0.request" then return true end
  assert(files[path] and path==root.."round0_00.wav")
  files[path]=nil
  return true
end
function os.rename(src,dst)
  assert(files[src] and not files[dst])
  if src:sub(1,#dir)==dir then
    if fault=="rename" and moved==1 then return nil end
    moved=moved+1
  end
  files[src],files[dst]=nil,files[src]
  return true
end
io={}
function io.open(path,mode)
  local empty=function() end
  if mode=="wb" then
    assert(path==root.."0.tmp")
    return {write=function(_,data) files[path]=data;return true end,close=empty}
  end
  assert(mode=="rb")
  if path==root.."0.request" then return {read=function() return request end,close=empty} end
  local body,pos=files[path],0
  if not body then return nil end
  local f={close=empty}
  function f:seek(k,v)
    assert(k=="end" or k=="set")
    pos=k=="end" and #body or v
    return pos
  end
  function f:read(n)
    largest=math.max(largest,n)
    local s=body:sub(pos+1,pos+n)
    pos=pos+#s
    if #s>0 then return s end
  end
  return setmetatable(f,{__close=empty})
end
