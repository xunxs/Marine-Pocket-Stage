-- Fixed startup script for a disposable offline instance. No bridge, no
-- arbitrary actions. Use the host planner and writer on a fresh copy per round.
local r=reaper
local root=r.GetResourcePath():gsub("\\","/").."/"
if not root:match("/MarineMCP/Render%-%x+/$") then return end
local project=root.."snapshot.rpp"
local function evaluate(request)
  local renderCopy=true
--@@PLANNER@@
  return read()
end

local function requireOK(value,code)
  if not value then error(code,0) end
  return value
end

-- Scan long exports in the disposable process. Only the two scalar
-- measurements cross the handoff; the real-time host never scans the file.
local function samples(file,length,export)
  local f <close> = requireOK(io.open(file,"rb"),"NO_OUTPUT")
  local s=f:read(65536)
  requireOK(s and s:sub(1,4)=="RIFF" and s:sub(9,12)=="WAVE","BAD_WAVE")
  local offset,ok=13,false
  while offset+7<=#s do
    local tag,n,i=string.unpack("<c4I4",s,offset)
    if tag=="fmt " then
      local format,ch,sr,_,block,bits=string.unpack("<I2I2I4I4I2I2",s,i)
      ok=n>=16 and format==3 and ch==2 and sr==48000 and block==8 and bits==32
    elseif tag=="data" then
      requireOK(ok and n==length*8 and i+n-1<=f:seek("end"),"BAD_WAVE_FORMAT")
      requireOK(f:seek("set",i-1),"BAD_WAVE")
      if not export then return requireOK(f:read(n),"BAD_WAVE") end
      local peak,sum=0,0
      while n>0 do
        local size=math.min(n,65536)
        local block=f:read(size)
        requireOK(block and #block==size,"BAD_WAVE")
        for j=1,size,8 do
          local l,r=string.unpack("<ff",block,j)
          peak=math.max(peak,math.abs(l),math.abs(r))
          sum=sum+l*l+r*r
        end
        n=n-size
      end
      requireOK(peak<=1e12 and sum<math.huge,"INVALID_SAMPLES")
      return "levels"..string.pack("<dd",peak,math.sqrt(sum/(2*length)))
    end
    offset=i+n+(n%2)
  end
  error("BAD_WAVE",0)
end

-- Short source material is generated in the disposable worker. No samples,
-- file handles or floating-point arrays cross the host's control channel.
local function synth(w,index)
  local frames=w.duration_ms*48
  local file=requireOK(io.open(root.."output"..index..".wav","wb"),"NO_OUTPUT")
  local bytes=frames*8
  file:write(string.pack("<c4I4c4c4I4I2I2I4I4I2I2c4I4",
    "RIFF",bytes+36,"WAVE","fmt ",16,3,2,48000,384000,8,32,"data",bytes))
  local block,noise={},1337
  for _,v in ipairs(w.layers) do
    local amp=10^(v.gain_db/20)
    v.l,v.r=amp*math.sqrt(1-v.pan),amp*math.sqrt(1+v.pan)
    v.phase,v.memory=0,0
  end
  for i=0,frames-1 do
    local ms,l,r=i/48,0,0
    for _,v in ipairs(w.layers) do
      local hz=v.end_hz+(v.hz-v.end_hz)*math.exp(-ms/v.sweep_ms)
      local phase,dt=v.phase,hz/48000
      local z
      if v.wave=="sine" then z=math.sin(2*math.pi*phase)
      elseif v.wave=="triangle" then z=1-4*math.abs(phase-.5)
      elseif v.wave=="noise" then
        noise=(noise*1664525+1013904223)&0xffffffff
        v.memory=v.memory+(noise/2147483648-1-v.memory)*(1-math.exp(-2*math.pi*dt))
        z=v.memory
      else
        local function edge(p)
          return math.max(0,1-p/dt)^2-math.max(0,1-(1-p)/dt)^2
        end
        if v.wave=="saw" then z=2*phase-1+edge(phase)
        else z=(phase<.5 and 1 or -1)-edge(phase)+edge((phase+.5)%1) end
      end
      v.phase=(phase+dt)%1
      z=z*math.min(1,ms/math.max(v.attack_ms,.05),(frames-1-i)/240)*math.exp(-ms/v.decay_ms)
      l,r=l+z*v.l,r+z*v.r
    end
    local peak=math.max(1,math.abs(l),math.abs(r))
    block[#block+1]=string.pack("<ff",l/peak,r/peak)
    if #block==2048 or i==frames-1 then
      requireOK(file:write(table.concat(block)),"OUTPUT_FAILED")
      block={}
    end
  end
  requireOK(file:close(),"OUTPUT_FAILED")
end

local function run(n,request)
  if n>0 then r.Main_openProject("noprompt:"..project) end
  local _,path=r.EnumProjects(-1,"")
  requireOK(path:gsub("\\","/")==project and r.GetPlayState()==0,"COPY_NOT_READY")
  -- The host watches this file only until the snapshot opens, including
  -- subsequent A/B rounds. Normal render progress dialogs are modal too.
  requireOK(os.remove(root..n..".request"),"COPY_NOT_READY")
  local phase=request:match("^%S+ %S+ (%S+) ")
  local output=n==0 and phase=="commit" and request:find(" y,",1,true)
  requireOK(output or phase==(n==0 and "begin" or "trial"),"BAD_JOB")
  local data=evaluate(request)
  requireOK(not data.error,data.error)
  requireOK((output and data.state=="file_ready") or data.state=="authorized" or data.state=="applied" or
    data.state=="already_satisfied","COPY_WRITE_FAILED")
  local w=data.window
  if output and data.changes[1].op=="media.synthesize" then
    for index,row in ipairs(data.changes) do synth(row,index) end
    return "published"
  end
  local mode=({master=0,post_fx=8195,post_fader=3})[w.position]
  requireOK(mode,"BAD_RENDER_TARGET")
  if w.track_ref then
    local t=r.GetTrack(0,w.track_number-1)
    requireOK(t and r.GetTrackGUID(t):gsub("[{}%-]","")==w.track_ref:sub(-32),"TRACK_CHANGED")
    r.SetOnlyTrackSelected(t)
    requireOK(r.CountSelectedTracks(0)==1 and r.GetSelectedTrack(0,0)==t,"TRACK_CHANGED")
  end
  local function field(name,value)
    local key="RENDER_"..name
    r.GetSetProjectInfo(0,key,value,true)
    requireOK(math.abs(r.GetSetProjectInfo(0,key,0,false)-value)<1e-7,"RENDER_SETTINGS")
  end
  local function text(name,s)
    requireOK(r.GetSetProjectInfo_String(0,"RENDER_"..name,s,true),"RENDER_SETTINGS")
  end
  -- Match the offline engine clock to the WAV grid in this copy only.
  r.GetSetProjectInfo(0,"PROJECT_SRATE",48000,true)
  r.GetSetProjectInfo(0,"PROJECT_SRATE_USE",1,true)
  field("SETTINGS",mode)
  field("BOUNDSFLAG",0)
  field("STARTPOS",w.start_ms/1000)
  -- Keep a decimal millisecond boundary from truncating one sample short.
  field("ENDPOS",w.end_ms/1000+1e-9)
  field("SRATE",48000)
  field("CHANNELS",2)
  field("TAILFLAG",0)
  field("NORMALIZE",0)
  field("DITHER",16)
  field("ADDTOPROJ",0)
  local stem="round"..n
  text("FILE",root)
  text("EXTRAFILEDIR",root)
  text("PATTERN",stem.."_$tracknumber")
  text("FORMAT","ZXZhdyAAAQ==") -- 32-bit floating point WAV
  text("FORMAT2","")
  local _,target=r.GetSetProjectInfo_String(0,"RENDER_TARGETS","",false)
  target=target:gsub("\\","/")
  local suffix=target:sub(#root+1):match("^"..stem.."_(%d+)%.wav$")
  requireOK(target:sub(1,#root)==root and tonumber(suffix)==(w.track_number or 0),"RENDER_TARGET_MISMATCH")
  requireOK(not r.file_exists(target),"OUTPUT_EXISTS")
  r.Main_OnCommand(42230,0)
  if output then
    local levels=samples(target,w.duration_ms*48,true)
    requireOK(os.rename(target,root.."output.wav"),"OUTPUT_FAILED")
    return levels
  end
  local pcm=samples(target,w.duration_ms*48)
  os.remove(target)
  return pcm
end

local round,last=0,0
local function poll()
  if r.time_precise()-last<.08 then r.defer(poll);return end
  last=r.time_precise()
  local file=root..round
  local f=io.open(file..".request","rb")
  if not f then r.defer(poll);return end
  local request=f:read("*a")
  f:close()
  local ok,res=pcall(run,round,request)
  if not ok then
    local code=type(res)=="table" and res.error or res
    res=type(code)=="string" and code:match("^[A-Z0-9_]+$") or "RENDER_FAILED"
  end
  local out=assert(io.open(file..".tmp","wb"))
  assert(out:write(res));out:close()
  assert(os.rename(file..".tmp",file..".ready"))
  round=round+1
  if ok then r.defer(poll) end
end
r.defer(poll)
