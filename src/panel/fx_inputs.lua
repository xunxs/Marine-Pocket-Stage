-- Plug-in input inspection. Only an ordinary top-level stereo auxiliary
-- pair is editable. Container channels refer to the local bus, not the track.
do
local r=reaper
local function short(s)
  s=tostring(s):gsub("[|<>!#%c]"," ")
  local cut=utf8.offset(s,29)
  return cut and cut<=#s and s:sub(1,cut-1).."…" or s
end

local function pair(first)
  return first.."/"..(first+1)
end

local function trackName(tr)
  local n=math.tointeger(r.GetMediaTrackInfo_Value(tr,"IP_TRACKNUMBER"))
  return (n and n>0 and string.format("%02d ",n) or "")..short(work:trackLabel(tr))
end

-- Read both banks, including the sign bit of each signed 32-bit word.
-- A single channel is the only numeric result. Never silently drop a tap.
local function channel(tr,idx,out,pin)
  if not r.TrackFX_GetPinMappings then return "未知" end
  local a,b=r.TrackFX_GetPinMappings(tr,idx,out,pin)
  local c,d=r.TrackFX_GetPinMappings(tr,idx,out,0x1000000+pin)
  local words={a,b,c,d}
  local ch
  for i=1,4 do
    local v=math.tointeger(words[i])
    if not v then return "未知" end
    v=v&0xffffffff
    if v~=0 then
      if ch or v&(v-1)~=0 then return "多路" end
      ch=(i-1)*32+1
      while v>1 do ch,v=ch+1,v>>1 end
    end
  end
  return ch or "未接"
end
function work:fxPinChannel(tr,idx,out,pin)
  return channel(tr,idx,out,pin)
end

local function get(tr,idx,key)
  if r.TrackFX_GetNamedConfigParm then return work.readModel.fxGet(tr,idx,key) end
end

local function auxPair(tr,idx)
  local function name(pin)
    return (get(tr,idx,"in_pin_"..pin) or ""):lower():gsub("[%s%p]",""):gsub("left$","l"):gsub("right$","r")
  end
  local stem=name(2):match("^(.*)l$")
  local known={aux=true,auxinput=true,auxiliary=true,auxiliaryinput=true,sidechain=true,sidechaininput=true,sc=true}
  return known[stem] and name(3)==stem.."r"
end

-- Describe actual track receives, not the presence of audio or the
-- plug-in's detector setting. Include partial and muted receives explicitly.
local function receives(tr)
  if not r.GetTrackNumSends or not r.GetTrackSendInfo_Value then return end
  local rows,signature={},{}
  for i=0,r.GetTrackNumSends(tr,-1)-1 do
    local function value(key) return r.GetTrackSendInfo_Value(tr,-1,i,key) end
    local a,b=math.tointeger(value("I_SRCCHAN")),math.tointeger(value("I_DSTCHAN"))
    if a and b and a>=0 and b>=0 then
      local _,_,start,width=work.readModel.channels(a,b)
      local src,mute=value("P_SRCTRACK"),value("B_MUTE")==1
      if src and src~=0 and work:validTrack(src) then
        local name=trackName(src)
        rows[#rows+1]={src=src,name=name,first=start,last=start+width-1,mute=mute}
        signature[#signature+1]=table.concat({r.GetTrackGUID(src) or "",name,a,b,mute and 1 or 0},"/")
      end
    end
  end
  return rows,table.concat(signature,"|")
end

local function sourceName(src,first)
  local note=""
  if src.left==nil or src.right==nil then
    note="仅 "..(src.left==nil and first+1 or first)..((src.left or src.right) and "" or " 静音")
  elseif src.left~=src.right then note=(src.left and first+1 or first).." 静音"
  elseif not src.left then note="静音" end
  return src.name..(note~="" and " ("..note..")" or "")
end

local function sources(s,first,detail)
  if not s.receives then return "接收未知" end
  local found,seen={},{}
  for _,a in ipairs(s.receives) do
    if a.first<=first+1 and a.last>=first then
      local src=seen[a.src]
      if not src then
        src={name=a.name}
        seen[a.src],found[#found+1]=src,src
      end
      -- Each side is absent, muted, or has at least one unmuted receive.
      if a.first<=first then src.left=src.left or not a.mute end
      if a.last>first then src.right=src.right or not a.mute end
    end
  end
  if #found==0 then return "无轨道接收" end
  -- A muted receive listed first is a poor summary of an active mix.
  -- Keep both names and channel qualifications in the confirmation.
  local active,muted={},{}
  for _,src in ipairs(found) do
    local list=(src.left or src.right) and active or muted
    list[#list+1]=sourceName(src,first)
  end
  if not detail then
    return (active[1] or muted[1])..(#found>1 and (" 等 "..#found.." 源") or "")
  end
  for _,name in ipairs(muted) do active[#active+1]=name end
  return table.concat(active,"、",1,math.min(12,#active))..(#active>12 and ("… 共 "..#active.." 源") or "")
end

local function resolve(tr,id,rack)
  if not work:same() or not work:validTrack(tr) or type(id)~="string" or id=="" then return end
  if rack then
    local n=rack.nodes and rack.nodes[id]
    if work.activeRack==rack and rack.tr==tr and n and n.id==id and work.fxRack.live(rack,n) then return n.idx,n end
  elseif not work.activeRack and work:target()==tr then return work:fxFind(tr,id) end
end

local function block(s)
  local tr,i=s.tr,s.idx
  if s.offline then return "插件离线" end
  if s.rack then return "本层声道非轨道直连，请在 REAPER 接线" end
  if not s.ins then return "无法核对插件输入" end
  if s.ins~=4 or s.outs~=2 or not auxPair(tr,i) or get(tr,i,"container_count") then
    return "仅支持明确的立体声辅助输入"
  end
  if not s.channels or s.channels<4 or s.channels>128 or s.channels%2~=0 then return "轨道没有可用的辅助声道对" end
  if not s.first or s.first<3 or s.first>63 or s.first>=s.channels then return "非标准引脚映射，请在 REAPER 核对" end
  for out=0,1 do
    for pin=0,1 do
      if channel(tr,i,out,pin)~=pin+1 then return "自定义主输入或输出，请在 REAPER 核对" end
    end
  end
  if get(tr,i,"parallel")~="0" or
     (i+1<r.TrackFX_GetCount(tr) and get(tr,i+1,"parallel")~="0") then return "仅可改接已核对的串联插件" end
  local guard=work:routeWriteBlocked(tr)
  if guard then return guard=="RECORDING" and "录音中，只读" or "自动化写入中，只读" end
  if not (s.version and s.track and s.track~="" and r.TrackFX_GetOffline and r.TrackFX_SetPinMappings and
          r.TrackFX_SetNamedConfigParm and r.Undo_BeginBlock2 and r.Undo_EndBlock2 and r.MB) then return "当前只能核对输入" end
end

local function inspect(tr,id,rack)
  local idx,node=resolve(tr,id,rack)
  if not idx then return end
  local _,name=r.TrackFX_GetFXName(tr,idx,"")
  local s={tr=tr,id=id,idx=idx,rack=rack,node=node,project=work.proj,track=r.GetTrackGUID(tr),
    version=r.GetProjectStateChangeCount and r.GetProjectStateChangeCount(0),
    name=short(name or "FX"),channels=math.tointeger(r.GetMediaTrackInfo_Value(tr,"I_NCHAN")),
    offline=r.TrackFX_GetOffline and r.TrackFX_GetOffline(tr,idx)}
  if not s.offline and r.TrackFX_GetIOSize then
    local kind,ins,outs=r.TrackFX_GetIOSize(tr,idx)
    if kind and kind>=0 and ins and ins>=0 and outs and outs>=0 then s.ins,s.outs=ins,outs end
  end
  if s.ins and s.ins>=4 then
    s.left,s.right=channel(tr,idx,0,2),channel(tr,idx,0,3)
    if type(s.left)=="number" and s.left%2==1 and s.right==s.left+1 then s.first=s.left end
    if not rack then s.receives,s.signature=receives(tr) end
  end
  s.reason=block(s)
  return s
end

local function live(s)
  return work.proj==s.project and resolve(s.tr,s.id,s.rack)==s.idx and r.GetTrackGUID(s.tr)==s.track
end

-- Verify the full input and output layout together, including after the
-- last rollback write. A setter may affect more than the requested pin.
local function matches(s,first)
  if not live(s) then return false end
  local now=inspect(s.tr,s.id)
  return now and not now.reason and now.first==first and now.channels==s.channels and
    now.name==s.name and now.signature==s.signature
end

local function unchanged(s,dest)
  return work:same() and r.GetProjectStateChangeCount(0)==s.version and matches(s,s.first) and
    dest~=s.first and dest>=3 and dest<s.channels and dest<65 and dest%2==1
end

local function set(s,pin,ch)
  local mask=1<<((ch-1)%32)
  if mask>=0x80000000 then mask=mask-0x100000000 end
  return r.TrackFX_SetPinMappings(s.tr,s.idx,0,pin,ch<=32 and mask or 0,ch>32 and mask or 0)
end

-- No yield or dialog inside this block. A failed setter can still have
-- changed its pin. Restore only the attempted pins on the original FX.
local function apply(s,dest)
  local attempted=1
  r.Undo_BeginBlock2(0)
  local ok=pcall(function()
    for pin=2,3 do
      assert(live(s) and not work:routeWriteBlocked(s.tr))
      assert(get(s.tr,s.idx,"parallel")=="0")
      attempted=pin
      assert(set(s,pin,dest+pin-2))
    end
    -- On REAPER 7.86 pin writes alone can leave the FX undo cache stale.
    -- Reapply the verified serial value without changing the routing mode.
    assert(live(s) and not work:routeWriteBlocked(s.tr))
    local serial=get(s.tr,s.idx,"parallel")
    assert(serial=="0" and r.TrackFX_SetNamedConfigParm(s.tr,s.idx,"parallel",serial))
    assert(matches(s,dest))
  end)
  local restored=true
  if not ok then
    for pin=attempted,2,-1 do
      local checked=pcall(function()
        assert(live(s))
        local ch=s.first+pin-2
        if channel(s.tr,s.idx,0,pin)~=ch then set(s,pin,ch) end
        assert(channel(s.tr,s.idx,0,pin)==ch)
      end)
      if not checked then restored=false end
    end
    if not pcall(function() assert(matches(s,s.first)) end) then restored=false end
  end
  r.Undo_EndBlock2(0,ok and "MARINE - FX inputs 3/4 from "..pair(dest) or "MARINE - FX input recovery",-1)
  work.rackNext=nil
  if ok then return work:notice("FX IN 3/4 FROM "..pair(dest)) end
  work:notice(restored and "FX PINS RESTORED" or "CHECK FX PINS IN REAPER")
end

local function mainPins(s)
  local function pins(out,count)
    if count==0 then return "无" end
    local labels={}
    for pin=0,math.min(count,4)-1 do
      labels[#labels+1]=channel(s.tr,s.idx,out,pin)
    end
    return table.concat(labels,"/")..(count>4 and "…" or "")
  end
  return (s.rack and "本层" or "轨道").." · 入 "..pins(0,s.ins).." → FX → 出 "..pins(1,s.outs)
end

local function mapping(s)
  if s.offline then return "插件离线" end
  if not s.ins then return "输入引脚未知" end
  if s.ins<4 then return mainPins(s) end
  local bus=s.rack and "本层" or "轨道"
  if not s.first then return "输入 3 ← "..s.left.."    输入 4 ← "..s.right end
  local info="输入 3/4 ← "..bus.." "..pair(s.first)
  if s.rack then return info.."（非轨道直连）" end
  if not s.channels or s.first>=s.channels then return info.."（超出轨道声道）" end
  return info.." · "..sources(s,s.first)
end

local function container(tr,n,title)
  local function count(key) return get(tr,n.idx,"container_nch"..key) or "?" end
  return "#"..title.." "..short(n.name).." · "..count("_in").." 入 / 内部 "..count("").." / "..count("_out").." 出"
end

-- Large multichannel tracks still fit a short popup. The first three
-- entries keep their positions, including the native editor action.
local function popup(labels)
  local offset=0
  while true do
    local rows={labels[1],labels[2],labels[3]}
    for i=4+offset,math.min(#labels,11+offset) do rows[#rows+1]=labels[i] end
    local more=#labels>11+offset
    if more then rows[12]="更多辅助声道…" end
    GFX.x,GFX.y=GFX.mouse_x,GFX.mouse_y
    local pick=GFX.showmenu(table.concat(rows,"|"))
    if not pick or pick<=3 then return pick end
    if not more or pick~=12 then return pick+offset end
    offset=offset+8
  end
end

function work:fxInputMenu(tr,guid,rack)
  local function note(msg)
    if rack then return self.fxRack.note(rack,msg) end
    self:notice(msg)
  end
  local s=inspect(tr,guid,rack)
  if not s then return note("FX CHANGED") end
  local io=s.ins and (s.ins.." 入 "..s.outs.." 出") or "I/O 未知"
  local labels={"#"..s.name.." · "..io.." · 轨道 "..(s.channels or "?").." 声道","#"..mapping(s),
    (s.offline or not r.TrackFX_Show) and "#打开 REAPER 插件" or "打开 REAPER 插件"}
  local choices={}
  if rack then
    local p=s.node.parent
    for _,title in ipairs({"本层","父组"}) do
      if not p or p.idx==-1 or not self.fxRack.live(rack,p) then break end
      labels[#labels+1]=container(tr,p,title)
      p=p.parent
    end
  end
  if s.reason then
    if rack or (s.ins and s.ins>=4) then labels[#labels+1]="#"..s.reason end
  else
    for first=3,math.min(s.channels,64)-1,2 do
      if first~=s.first then
        labels[#labels+1]="输入 3/4 改接 "..pair(first).." · "..sources(s,first)
        choices[#labels]=first
      end
    end
    if #labels==3 then labels[4]="#没有其他可选辅助声道对" end
  end
  local pick=popup(labels)
  if pick==3 then
    if not live(s) then return note("FX CHANGED") end
    if s.offline or r.TrackFX_GetOffline and r.TrackFX_GetOffline(tr,s.idx) then return note("FX OFFLINE") end
    if r.TrackFX_Show then r.TrackFX_Show(tr,s.idx,3) end
    return
  end
  local dest=choices[pick]
  if not dest then return end
  if not unchanged(s,dest) then return note("FX ROUTING CHANGED") end
  local prompt=trackName(tr).." · "..s.name.."\n\n输入 3/4 的轨道声道  "..pair(s.first).." → "..pair(dest)..
    "\n接收来源  "..sources(s,dest,true).."\n\n只改这两个输入引脚。请在插件内自行核对检测源。"
  if r.MB(prompt,"MARINE / 插件输入",4)~=6 then return end
  if not unchanged(s,dest) then return note("FX ROUTING CHANGED") end
  apply(s,dest)
end
end
