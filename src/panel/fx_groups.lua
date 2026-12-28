-- Collections live in the local profile. Store the exact registration string,
-- never a displayed name or a position in the host's mutable plug-in index.
local fxGroups={}
do
local ns="MarinePocketStage4"
local function read(key)
  local list={}
  local n=tonumber(r.GetExtState(ns,key)) or 0
  for i=1,n do
    for s in r.GetExtState(ns,key.."."..i):gmatch("[^\t]+") do
      list[#list+1]=(s:sub(2):gsub("%%(%x%x)",function(h) return string.char(tonumber(h,16)) end))
    end
  end
  return list
end
local function write(key,list)
  local pages={}
  for _,s in ipairs(list) do
    local v=":"..s:gsub("[%%\r\n\t]",function(c) return string.format("%%%02x",c:byte()) end)
    local n=#pages
    if n==0 or #pages[n]+#v>=1800 then pages[n+1]=v else pages[n]=pages[n].."\t"..v end
  end
  for i,v in ipairs(pages) do
    local k=key.."."..i
    if r.GetExtState(ns,k)~=v then r.SetExtState(ns,k,v,true) end
  end
  for i=#pages+1,tonumber(r.GetExtState(ns,key)) or 0 do r.DeleteExtState(ns,key.."."..i,true) end
  r.SetExtState(ns,key,tostring(#pages),true)
end
local function setOf(list)
  local set={}
  for _,v in ipairs(list) do set[v]=true end
  return set
end
local function load(self)
  if self.fxCollections then return self.fxCollections end
  local col={names=read("fxGroups"),members={},recent=read("fxRecent")}
  for i in ipairs(col.names) do col.members[i]=setOf(read("fxGroup"..i)) end
  self.fxCollections=col
  return col
end
local function saveGroup(col,i)
  local list={}
  for s in pairs(col.members[i] or {}) do list[#list+1]=s end
  table.sort(list)
  write("fxGroup"..i,list)
end

function work:rememberFX(name)
  local col=load(self)
  local list={name}
  for _,s in ipairs(col.recent) do
    if s~=name and #list<24 then list[#list+1]=s end
  end
  col.recent=list
  write("fxRecent",list)
end

local function askName(self,col,i)
  local s=self:ask(i and "RENAME FX GROUP" or "NEW FX GROUP","分组名称 / Group name",col.names[i])
  if not s then return end
  if s=="" or s:find("[%c]") or #s>128 then return self:notice("INVALID GROUP NAME") end
  for j,v in ipairs(col.names) do
    if i~=j and s:lower()==v:lower() then return self:notice("GROUP EXISTS") end
  end
  i=i or #col.names+1
  col.names[i],col.members[i]=s,col.members[i] or {}
  write("fxGroups",col.names)
  return i
end

-- Clicking the group selector browses. The menu on each row edits membership.
function fxGroups.menu(self,state,name)
  local col=load(self)
  local options={"+  新建分组 / New group"}
  for i,title in ipairs(col.names) do
    local prefix=name and (col.members[i][name] and "−  " or "+  ") or (state.group==i and "•  " or "")
    options[#options+1]=prefix..title
  end
  if not name and state.group then
    options[#options+1]="重命名当前分组 / Rename"
    options[#options+1]="删除当前分组 / Delete group"
  end
  local i=self:menu(options)-1
  if i<0 then return end
  if i==0 then
    i=askName(self,col)
    if not i then return end
  elseif not name and i>#col.names then
    if i==#col.names+1 then askName(self,col,state.group);return end
    local old=state.group
    if r.MB("仅删除分组 / Delete group only?\n"..col.names[old],"MARINE / FX LIBRARY",4)~=6 or not self:same() then return end
    table.remove(col.names,old)
    table.remove(col.members,old)
    for j=old,#col.names+1 do saveGroup(col,j) end
    write("fxGroups",col.names)
    state.group=nil
    return
  end
  if name then
    local members=col.members[i]
    members[name]=not members[name] or nil
    saveGroup(col,i)
    self:notice((members[name] and "ADDED TO " or "REMOVED FROM ")..col.names[i])
  else
    state.mode,state.group="ALL",state.group~=i and i or nil
  end
end

-- Classification is a convenience. Do not probe or instantiate a plug-in to
-- guess what it does. Ignore the vendor suffix when looking for keywords.
local rules={
  {"INST","synth","sampler","reasamplomatic","kontakt","piano","乐器","合成器"},
  {"EQ","equaliz","equalis","pro-q","均衡"},
  {"DYNAMICS","comp","limit","dynam","de-ess","deess","gate","expander","transient","pro-l","pro-c","pro-mb","pro-ds","pro-g","压缩","限幅"},
  {"REVERB","verb","room","hall","plate","space","convol","pro-r","混响"},
  {"DELAY","delay","echo","replika","timeless","延迟"},
  {"DRIVE","distort","satur","drive","amp sim","clipper","bitcrush","tape","失真","饱和"},
  {"MOD","chorus","flang","phas","tremolo","vibrato","modulat","调制"},
  {"FILTER","filter","wah","volcano","滤波"},
  {"PITCH","pitch","tune","formant","vocoder","调音","变调"},
  {"STEREO","stereo","width","pan ","panner","imager","mid/side","立体声"},
  {"METER","meter","loudness","scope","spectr","analy","lufs","电平","频谱"},
  {"OTHER"},
}
fxGroups.rules=rules
local categories={
  synth="INST",instrument="INST",sampler="INST",drum="INST",eq="EQ",
  dynamics="DYNAMICS",gate="DYNAMICS",compressor="DYNAMICS",limiter="DYNAMICS",
  reverb="REVERB",delay="DELAY",distortion="DRIVE",modulation="MOD",
  filter="FILTER",["pitch correction"]="PITCH",tuner="PITCH",pitch="PITCH",
  stereo="STEREO",surround="STEREO",analyzer="METER",meter="METER",
}
-- Optional host metadata, read once per index. Some formats use literal IDs,
-- while VST paths are saved as sanitized file names in reaper-fxtags.ini.
local function readTags()
  local tags={}
  local root=r.GetResourcePath and r.GetResourcePath()
  local file=root and io.open(root.."/reaper-fxtags.ini","r")
  if not file then return tags end
  local inside=false
  for line in file:lines() do
    local section=line:match("^%[([^%]]+)%]")
    if section then inside=section:lower()=="category"
    elseif inside then
      local key,values=line:match("^([^=]+)=(.+)")
      if key then
        for value in values:lower():gmatch("[^|]+") do
          local kind=categories[value:match("^%s*(.-)%s*$")]
          if kind then tags[key]=kind; break end
        end
      end
    end
  end
  file:close()
  return tags
end
local function classify(item,tags)
  if item.inst then return "INST" end
  local id=item.ident or ""
  local file=id:gsub(".*[/\\]",""):gsub("[^%w%.]","_")
  local kind=tags[id] or tags[file]
  if kind then return kind end
  local text=item.display:lower()
  -- Match ReaEQ and EQ-1 without treating Sequencer or Frequency as EQ.
  if text:find("eq%f[%A]") and not text:find("freq%f[%A]") then return "EQ" end
  for _,rule in ipairs(rules) do
    for i=2,#rule do if text:find(rule[i],1,true) then return rule[1] end end
  end
  return "OTHER"
end
function fxGroups.displayName(item)
  local display=item.name
  if item.maker~="OTHER" then
    if item.format=="AU" and display:sub(1,#item.maker+1)==item.maker..":" then
      display=display:sub(#item.maker+2):gsub("^%s*","")
    else
      local suffix=" ("..item.maker..")"
      if display:sub(-#suffix)==suffix then display=display:sub(1,-#suffix-1) end
    end
  end
  return display~="" and display or item.name
end

local function identity(item)
  local name=item.display or fxGroups.displayName(item)
  local maker=item.maker~="OTHER" and item.maker or ""
  local fmt=item.format
  if fmt=="JS" and maker=="" and name:match("^<Project>[/\\]") then
    -- A slash in a plug-in name (Reader/Meter) needn't be a path.
    local dir,leaf=name:match("^(.+)[/\\]([^/\\]+)$")
    if leaf then name,maker=leaf,dir end
  end
  if item.inst and not fmt:match("[iI]$") then fmt=fmt.."i" end
  return name,maker,fmt
end

-- A controller may change the selection between painting a target name
-- and the next mouse-down. A carried FX has its own drop preview guards.
function fxGroups.targetChanged(self,s,c)
  if self.cargo or c.dropList then return end
  local id=self.readModel.guid(c.tr)
  local changed=s.drawnProject~=self.proj or s.drawnTrack~=c.tr or s.drawnID~=id
  s.drawnProject,s.drawnTrack,s.drawnID=self.proj,c.tr,id
  if (self.left or self.right) and self:hit(c.x,260,c.w,c.height) and
      (changed or not self:same() or self:target()~=c.tr) then
    self.rackNext=nil
    self:notice("TRACK CHANGED")
    return true
  end
end

-- Both FX pages address the same track. A pin replaces the picker, but
-- the original field still explains how to resume following selection.
function fxGroups.targetField(self,tr,x,y,w,h,title,sz,tag,allowRight)
  local key
  local pad,tail=17,20
  local tint=tr and focus.fxTint
  if self.lock then
    local hot=not self.cargo and self:hit(x,y,w,h,"UNPIN TO SWITCH")
    key=hot and (self.left or allowRight and self.right)
    focus.inlay(x,y,w,h)
    if tint then tint(x+1,y+1,w-2,h-2) end
    local u,v=x+7,y+h//2
    local ink=hot and focus.primary() or focus.accent()
    rect(u+3,v-7,6,2,ink)
    rect(u+2,v-5,2,4,ink);rect(u+8,v-5,2,4,ink)
    rect(u,v-1,12,8,ink)
    rect(u+5,v+1,2,4,night.on and DEEP or WHITE)
    pad,tail=25,6
    if not tr then title="PIN MISSING" end
  else
    key=focus.picker(self,x,y,w,h,"CHOOSE TARGET TRACK",allowRight,tint)
    rect(x+6,y+5,4,h-10,tr and get_track_color_rgb(tr) or focus.accent())
    if tag then
      pad=tag=="TO" and 53 or 74
      focus.label(self,tag,x+17,y,pad-18,h,13,focus.soft(),.5,true,"lcd")
    end
  end
  focus.label(self,title,x+pad,y,w-pad-tail,h,sz,focus.primary(),0,true)
  return key
end

-- A short list normally omits the maker. Compare the complete source,
-- not just today's visible page. Keep only the ambiguous labels afterwards.
function fxGroups.variants(self,catalog,tr)
  local first,variants={},{}
  local n=catalog and #catalog or r.TrackFX_GetCount(tr)
  for i=1,n do
    local item=catalog and catalog[i]
    if not catalog then
      local _,name=r.TrackFX_GetFXName(tr,i-1,"")
      item=self:chainInfo(name or "")
    end
    if item then
      local name,_,fmt=identity(item)
      local key=fmt:lower().."\t"..name:lower()
      local other=first[key]
      if not other then first[key]=item.label
      elseif other~=item.label then
        variants[item.label],variants[other]=true,true
      end
    end
  end
  return variants
end

-- Track instances and library entries use the same reading order. Keep
-- the format at the action edge, even when the maker moves below the name.
local makerDay,makerNight=C(87,96,137),C(163,177,207)
function fxGroups.row(self,item,x,y,w,h,sz,ink,bold,stacked,kind,short,variants)
  local name,maker,fmt=identity(item)
  local dim=night.on and makerNight or makerDay
  local label=focus.label
  local right=x+w
  local ambiguous=short and w<305 and variants and variants[item.label] and maker~=""
  if ambiguous then
    local p=fit.parts[#fit.parts]
    if h*p[8]/p[4]>=30*fit.ratio then
      short,stacked,sz=false,true,min(sz,(h+2)//2)
    end
  end
  if short then
    -- On one baseline the format distinguishes plug-in variants. Give
    -- manufacturers a column only if the name can still have most of it.
    local mw=ambiguous and w*38//100 or w>=305 and min(135,w//4) or 0
    local fw=ambiguous and 43 or 64
    label(self,name,x,y,w-fw-5-mw,h,sz,ink,0,bold)
    if mw>0 then label(self,maker,right-fw-mw,y,mw-6,h,ambiguous and 14 or max(14,sz-4),dim) end
    return label(self,fmt,right-fw,y,fw,h,14,dim,1,true,"lcd")
  elseif stacked then
    local top=h-min(19,(h-4)//2)
    -- Keep the two baselines closer to one another than to the next FX.
    local inset=clamp((h-29)//3,1,4)
    label(self,name,x,y+inset,w,top-inset,sz,ink,0,bold)
    label(self,maker,x,y+top,w-70,h-top-inset,14,dim)
    y,h=y+top,h-top-inset
  else
    local kindW=kind and 104 or 0
    local mw=min(228,w//4)
    local mx=right-76-kindW-mw
    label(self,name,x,y,mx-x-10,h,sz,ink,0,bold)
    label(self,maker,mx,y,mw-4,h,math.max(14,sz-4),dim)
    if kind then label(self,kind,mx+mw,y,kindW,h,0,dim,.5) end
  end
  label(self,fmt,right-64,y,64,h,14,dim,1,true,"lcd")
end

local function prepare(item,tags)
  if item.kind then return end
  item.display=fxGroups.displayName(item)
  item.kind=classify(item,tags)
  local fields={item.label,item.kind}
  if item.format~="OTHER" then fields[#fields+1]=item.format end
  if item.maker~="OTHER" then fields[#fields+1]=item.maker end
  item.search=table.concat(fields," "):lower()
end

-- Shared by the compact Library and the expanded FX Library: case-insensitive,
-- order-independent words separated by any whitespace (including full-width).
function work:fxWords(query)
  local words={}
  local s=tostring(query or ""):gsub("\227\128\128"," "):gsub("\194\160"," ")
  for word in s:lower():gmatch("%S+") do words[#words+1]=word end
  return words
end

function work:fxTags()
  if self.fxTagCatalog~=self.catalog then
    self.fxTagCatalog,self.fxTagSet=self.catalog,readTags()
  end
  return self.fxTagSet
end

function work:fxMatch(item,words,tags)
  prepare(item,tags)
  for _,word in ipairs(words) do
    if not item.search:find(word,1,true) then return false end
  end
  return true
end

function fxGroups.results(self,s)
  local col=load(self)
  local stars=table.concat(self.fxStars,"\t")
  if s.results and s.catalog==self.catalog and s.stars==stars and s.recent==col.recent then return end
  local tags=self:fxTags()
  if s.catalog~=self.catalog then s.tags,s.variants=tags,nil end
  s.catalog,s.stars,s.recent=self.catalog,stars,col.recent
  s.starred,s.formats,s.makers,s.counts=setOf(self.fxStars),{},{},{}
  s.results,s.names={},col.names
  local words=self:fxWords(s.query)
  local group=col.members[s.group]
  s.emptyGroup=group and not next(group)
  local function match(item)
    if not item or (group and not group[item.label]) or (s.mode=="FAV" and not s.starred[item.label]) then return end
    if not self:fxMatch(item,words,tags) then return end
    local format=not s.format or item.format==s.format
    local maker=not s.maker or item.maker==s.maker
    if format and maker then s.counts[item.kind]=(s.counts[item.kind] or 0)+1 end
    if s.kind and item.kind~=s.kind then return end
    if maker then s.formats[item.format]=(s.formats[item.format] or 0)+1 end
    if format then s.makers[item.maker]=(s.makers[item.maker] or 0)+1 end
    if format and maker then s.results[#s.results+1]=item end
  end
  if s.mode=="RECENT" then
    for _,name in ipairs(col.recent) do match(self.fxLookup[name]) end
  else
    for _,item in ipairs(self.catalog) do match(item) end
  end
end

-- F02: saved whole-chain presets. They live in this machine's ExtState (the
-- same paged format as groups), never in the project or the sample library.
-- Each item keeps the exact registration name returned by TrackFX_GetFXName,
-- the chain order, the enabled/bypass state, and named normalized parameter
-- values. Applying adds new instances (resolved by FX GUID after every add)
-- and only writes template state to those new instances; existing plug-ins on
-- a target track are never toggled or rewritten. REPLACE deletes the original
-- chain only after every new instance was added and verified, and the whole
-- batch is one undo block.
do
local PARAM_CAP=128
local function clean(s) return (tostring(s):gsub("[%c]"," ")) end
local function encodeItem(it)
  local names,vals={},{}
  for i,p in ipairs(it.params or {}) do
    names[i]=clean(p.name)
    vals[i]=string.format("%.12g",p.value)
  end
  return table.concat({clean(it.name),it.enabled and "1" or "0",it.offline and "1" or "0",
    table.concat(names,"\30"),table.concat(vals,"\30")},"\31")
end
local function decodeItem(s)
  local f={}
  for part in (s.."\31"):gmatch("(.-)\31") do f[#f+1]=part end
  local name=f[1] or ""
  if name=="" then return nil end
  local params={}
  local names,vals=f[4] or "",f[5] or ""
  if names~="" and vals~="" then
    local nl,vl={},{}
    for part in (names.."\30"):gmatch("(.-)\30") do nl[#nl+1]=part end
    for part in (vals.."\30"):gmatch("(.-)\30") do vl[#vl+1]=part end
    for i=1,min(#nl,#vl) do
      local v=tonumber(vl[i])
      if v then params[#params+1]={name=nl[i],value=v} end
    end
  end
  return {name=name,enabled=f[2]~="0",offline=f[3]=="1",params=#params>0 and params or nil}
end
local function encodeItems(items)
  local list={}
  for i,it in ipairs(items) do list[i]=encodeItem(it) end
  return list
end
local function decodeItems(list)
  local items={}
  for _,s in ipairs(list) do
    local it=decodeItem(s)
    if it then items[#items+1]=it end
  end
  return items
end
local function lib(self)
  local cache=self.fxChainLib
  if cache then return cache end
  cache={names=read("fxChains"),items={}}
  for i=1,#cache.names do cache.items[i]=decodeItems(read("fxChain"..i)) end
  self.fxChainLib=cache
  return cache
end
function work:fxApplyChain(index) return fxGroups.applyChain(self,index) end
function work:fxChains() return fxGroups.chains(self) end
function fxGroups.chains(self)
  local l=lib(self)
  return l.names,l.items
end
local function captureParams(tr,i)
  if not (r.TrackFX_GetNumParams and r.TrackFX_GetParamName and r.TrackFX_GetParamNormalized) then return nil end
  local ok,n=pcall(r.TrackFX_GetNumParams,tr,i)
  if not ok or type(n)~="number" or n<=0 then return nil end
  local list={}
  for p=0,min(n,PARAM_CAP)-1 do
    local ok1,a,b=pcall(r.TrackFX_GetParamName,tr,i,p,"")
    local name=type(a)=="string" and a or type(b)=="string" and b or nil
    local ok2,v=pcall(r.TrackFX_GetParamNormalized,tr,i,p)
    if ok1 and ok2 and name and name~="" and type(v)=="number" then
      list[#list+1]={name=name,value=v}
    end
  end
  return #list>0 and list or nil
end
local function applyInstance(tr,idx,item)
  if r.TrackFX_GetEnabled and r.TrackFX_SetEnabled then
    local ok,cur=pcall(r.TrackFX_GetEnabled,tr,idx)
    local want=item.enabled and true or false
    if ok and (cur and true or false)~=want then pcall(r.TrackFX_SetEnabled,tr,idx,want) end
  end
  if item.params and r.TrackFX_SetParamNormalized and r.TrackFX_GetParamName then
    local n=0
    if r.TrackFX_GetNumParams then
      local ok,v=pcall(r.TrackFX_GetNumParams,tr,idx)
      if ok and type(v)=="number" then n=v end
    end
    for k,p in ipairs(item.params) do
      local pos=k-1
      if pos>=0 and pos<n then
        local ok1,a,b=pcall(r.TrackFX_GetParamName,tr,idx,pos,"")
        local name=type(a)=="string" and a or type(b)=="string" and b or nil
        if ok1 and name==p.name then pcall(r.TrackFX_SetParamNormalized,tr,idx,pos,p.value) end
      end
    end
  end
end
-- Read-only availability check. The installed FX index is only enumerated when
-- the library has not cached it yet; an unknown host is optimistic and relies
-- on TrackFX_AddByName reporting failure at apply time.
local function available(self,targets,name)
  -- instantiate=0 only queries an existing instance on the track and never
  -- creates one, so a preview can check targets without touching the project.
  if r.TrackFX_AddByName then
    for _,tr in ipairs(targets) do
      local ok,idx=pcall(r.TrackFX_AddByName,tr,name,false,0)
      if ok and type(idx)=="number" and idx>=0 then return true end
    end
  end
  if self.fxLookup then return self.fxLookup[name]~=nil end
  local set=self.fxInstalledSet
  if not set then
    if not r.EnumInstalledFX then return true end
    set={}
    local any=false
    for i=0,20000 do
      local ok,a=r.EnumInstalledFX(i)
      if not ok then break end
      if type(a)=="string" then set[a]=true;any=true end
    end
    if not any then return true end
    self.fxInstalledSet=set
  end
  return set[name]~=nil
end
function fxGroups.saveChain(self,tr,name)
  if not self:validTrack(tr) then return self:notice(self.lock and "PIN TRACK MISSING" or "SELECT A TRACK") end
  local count=r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  if count<=0 then return self:notice("NO FX TO SAVE") end
  if name==nil then
    name=self:ask("SAVE FX CHAIN","效果链名称 / Chain name","")
    if name==nil then return end
  end
  name=tostring(name)
  if name=="" or name:find("[%c]") or #name>128 then return self:notice("INVALID CHAIN NAME") end
  local l=lib(self)
  for _,v in ipairs(l.names) do
    if v:lower()==name:lower() then return self:notice("CHAIN EXISTS") end
  end
  local items={}
  for i=0,count-1 do
    local _,fxname=r.TrackFX_GetFXName(tr,i,"")
    if type(fxname)~="string" or fxname=="" then return self:notice("FX NAME UNAVAILABLE") end
    local enabled=true
    if r.TrackFX_GetEnabled then
      local ok,v=pcall(r.TrackFX_GetEnabled,tr,i)
      if ok then enabled=v and true or false end
    end
    local offline=false
    if r.TrackFX_GetOffline then
      local ok,v=pcall(r.TrackFX_GetOffline,tr,i)
      if ok then offline=v and true or false end
    end
    items[#items+1]={name=fxname,enabled=enabled,offline=offline,params=captureParams(tr,i)}
  end
  local idx=#l.names+1
  l.names[idx]=name
  l.items[idx]=items
  write("fxChains",l.names)
  write("fxChain"..idx,encodeItems(items))
  self:notice("CHAIN SAVED  "..#items.." FX")
  return idx
end
local function snapshotTrack(self,tr)
  local n=r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
  local guids={}
  for i=0,n-1 do guids[i+1]=self:fxGUID(tr,i) end
  return {count=n,guids=guids}
end
-- Delete instances added by this attempt, newest first, verifying each GUID so
-- a concurrent chain edit can never remove the wrong plug-in.
local function removeAdded(self,list,trOnly)
  local ok=true
  for i=#list,1,-1 do
    local a=list[i]
    if not a.removed and (not trOnly or a.tr==trOnly) then
      if not self:validTrack(a.tr) then
        ok=false
      else
        local idx=a.guid and self:fxFind(a.tr,a.guid) or a.index
        if idx and (r.TrackFX_GetCount(a.tr)>idx) then
          local g=self:fxGUID(a.tr,idx)
          if (not a.guid) or g==a.guid then
            local before=r.TrackFX_GetCount(a.tr)
            if r.TrackFX_Delete then pcall(r.TrackFX_Delete,a.tr,idx) end
            if r.TrackFX_GetCount(a.tr)<before then a.removed=true else ok=false end
          else ok=false end
        else
          a.removed=true
        end
      end
    end
  end
  return ok
end
local function runChain(self,name,mode,targets,items,usable,missing,skipped)
  if not self:same() then return end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  local plans={}
  for _,tr in ipairs(targets) do
    if not self:validTrack(tr) then return self:notice("TRACK CHANGED") end
    local snap=snapshotTrack(self,tr)
    plans[#plans+1]={tr=tr,num=get_tr_num(tr,"IP_TRACKNUMBER",0),label=self:trackLabel(tr),
      orig=snap.count,guids=snap.guids,added={},removed=0,status="OK",error=nil}
  end
  local added={}
  local undoOpen=false
  local function beginUndo()
    if undoOpen then return end
    undoOpen=true
    if r.Undo_BeginBlock2 then r.Undo_BeginBlock2(0) end
  end
  local function endUndo(desc)
    if not undoOpen then return end
    undoOpen=false
    if r.Undo_EndBlock2 then
      r.Undo_EndBlock2(0,"MARINE - "..desc,-1)
    elseif r.Undo_OnStateChangeEx2 then
      r.Undo_OnStateChangeEx2(0,"MARINE - "..desc,-1,-1)
    end
  end
  local function failAll(reason)
    local rolled=removeAdded(self,added)
    local lost=false
    for _,p in ipairs(plans) do
      if p.removed>0 then lost=true end
      if p.status=="OK" then
        p.status=rolled and "ROLLED BACK" or "PARTIAL"
        p.error=reason
      end
    end
    local clean=rolled and not lost
    self.fxChainResult={ok=false,preset=name,mode=mode,reason=reason,rolledBack=clean,missing=missing,
      skipped=skipped,tracks=plans}
    if undoOpen then endUndo(mode=="REPLACE" and "Replace FX Chain" or "Append FX Chain") end
    self.rackNext=nil
    self:notice(clean and ((mode=="REPLACE" and "REPLACE FAILED / ROLLED BACK") or "APPEND FAILED / ROLLED BACK")
      or "PARTIAL / SEE REPORT")
    return false
  end
  -- Phase 1: add every usable instance to every target; originals stay intact.
  for _,p in ipairs(plans) do
    local tr=p.tr
    for _,it in ipairs(usable) do
      beginUndo()
      local before=r.TrackFX_GetCount(tr)
      local ok,idx=pcall(r.TrackFX_AddByName,tr,it.name,false,-1)
      local after=r.TrackFX_GetCount(tr)
      if not ok or type(idx)~="number" or idx<0 or after~=before+1 then
        p.status,p.error="FAILED","ADD FAILED: "..it.name
        return failAll("ADD FAILED: "..it.name)
      end
      local g=self:fxGUID(tr,idx)
      local rec={tr=tr,guid=g,index=idx,item=it}
      added[#added+1]=rec
      p.added[#p.added+1]=rec
      applyInstance(tr,idx,it)
      if g and self:fxFind(tr,g)~=idx then
        p.status,p.error="FAILED","VERIFY FAILED: "..it.name
        return failAll("VERIFY FAILED: "..it.name)
      end
    end
  end
  -- Phase 2: only after every add succeeded, remove the original chain for
  -- REPLACE. Original instances are re-checked by GUID right before deletion.
  if mode=="REPLACE" then
    for _,p in ipairs(plans) do
      local tr=p.tr
      if p.orig>0 then
        local intact=true
        for i=0,p.orig-1 do
          local want=p.guids[i+1]
          if want and self:fxGUID(tr,i)~=want then intact=false;break end
        end
        if not intact then
          p.status,p.error="FAILED","CHAIN CHANGED"
          return failAll("CHAIN CHANGED")
        end
        for k=1,p.orig do
          local want=p.guids[k]
          local before=r.TrackFX_GetCount(tr)
          if (want and self:fxGUID(tr,0)~=want) or not r.TrackFX_Delete then
            p.status,p.error="FAILED","DELETE FAILED"
            removeAdded(self,added,tr)
            return failAll("DELETE FAILED")
          end
          pcall(r.TrackFX_Delete,tr,0)
          if r.TrackFX_GetCount(tr)~=before-1 then
            p.status,p.error="FAILED","DELETE FAILED"
            removeAdded(self,added,tr)
            return failAll("DELETE FAILED")
          end
          p.removed=p.removed+1
        end
      end
    end
  end
  for _,p in ipairs(plans) do
    for _,rec in ipairs(p.added) do
      if rec.guid and not rec.removed and self:fxFind(p.tr,rec.guid)==nil then
        p.status,p.error="FAILED","VERIFY FAILED"
        return failAll("VERIFY FAILED")
      end
    end
    p.status="OK"
  end
  endUndo(mode=="REPLACE" and "Replace FX Chain" or "Append FX Chain")
  self.fxChainResult={ok=true,preset=name,mode=mode,missing=missing,skipped=skipped,tracks=plans}
  self.rackNext=nil
  local note=mode=="REPLACE" and "REPLACE OK" or "APPEND OK"
  note=note.."  "..#plans.." TR"
  if missing>0 then note=note.."  /  "..missing.." MISSING" end
  self:notice(note)
  return true
end
-- Preview first, then ask for APPEND or REPLACE explicitly. Missing plug-ins
-- are skipped (never guessed); REPLACE needs a second native confirmation.
function fxGroups.applyChain(self,index)
  local l=lib(self)
  local name=l.names[index]
  local items=l.items[index]
  if not name or not items then return self:notice("CHAIN PRESET MISSING") end
  if not self:same() then return end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  local targets=self:fxTargets()
  if self.lock and #targets==0 then return self:notice("PIN TRACK MISSING") end
  if #targets==0 then return self:notice("SELECT A TRACK") end
  if #items==0 then return self:notice("EMPTY CHAIN") end
  local missing,skipped,usable,shown=0,{},{},{}
  for i,it in ipairs(items) do
    local have=available(self,targets,it.name)
    shown[i]={name=it.name,enabled=it.enabled,offline=it.offline,missing=not have}
    if have then usable[#usable+1]=it
    else missing=missing+1;skipped[#skipped+1]=it.name end
  end
  if #usable==0 then return self:notice("PLUGINS MISSING") end
  local labels,keyOf,ordinal={},{},0
  local function row(text,key)
    labels[#labels+1]=text
    ordinal=ordinal+1
    keyOf[ordinal]=key
  end
  local function sep() labels[#labels+1]="" end
  row(string.format("PRESET: %s   %d FX%s",name,#items,missing>0 and ("   "..missing.." MISSING") or ""),nil)
  for i,s in ipairs(shown) do
    local state=s.missing and "MISSING / SKIP" or (s.offline and "OFFLINE" or (s.enabled and "ON" or "BYPASS"))
    row(string.format("  %02d  %s   [%s]",i,s.name,state),nil)
  end
  sep()
  row(string.format("TARGETS / %d TRACK(S)",#targets),nil)
  for _,tr in ipairs(targets) do
    local have=r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
    local tail=have>0 and string.format("   (%d EXISTING FX)",have) or "   (EMPTY)"
    row(string.format("  %02d  %s   +%d FX%s",get_tr_num(tr,"IP_TRACKNUMBER",0),self:trackLabel(tr),#usable,tail),nil)
  end
  sep()
  row(string.format("追加到 %d 轨 / APPEND  (%d FX%s)",#targets,#usable,missing>0 and (", "..missing.." SKIPPED") or ""),"APPEND")
  row(string.format("替换 %d 轨原有效果链 / REPLACE  (%d FX)",#targets,#usable),"REPLACE")
  row("取消 / CANCEL","CANCEL")
  local pick=self:menu(labels)
  local choice=pick and pick>0 and keyOf[pick] or nil
  if not choice or (choice~="APPEND" and choice~="REPLACE") then return self:notice("CANCEL") end
  if not self:same() then return end
  if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  local mode=choice
  if mode=="REPLACE" then
    local lines={}
    for _,tr in ipairs(targets) do
      local n=r.TrackFX_GetCount and r.TrackFX_GetCount(tr) or 0
      lines[#lines+1]=string.format("%02d %s: %d -> %d FX",get_tr_num(tr,"IP_TRACKNUMBER",0),self:trackLabel(tr),n,#usable)
    end
    local msg="将移除以下轨道原有的全部插件，改为模板效果链。\n可用一次撤销还原。\n\n"..table.concat(lines,"\n")
    if r.MB(msg,"MARINE / REPLACE FX CHAINS",4)~=6 then return self:notice("CANCEL") end
    if not self:same() then return end
    if (r.GetPlayState()&4)~=0 then return self:notice("RECORDING") end
  end
  -- Re-resolve targets right before writing so a selection or PIN change cancels.
  local now=self:fxTargets()
  local sameSet=#now==#targets
  if sameSet then
    for i=1,#targets do if now[i]~=targets[i] then sameSet=false;break end end
  end
  if not sameSet then return self:notice("TRACK CHANGED") end
  return runChain(self,name,mode,targets,items,usable,missing,skipped)
end
function fxGroups.chainMenu(self,state,index)
  local l=lib(self)
  local name=l.names[index]
  if not name then return self:notice("CHAIN PRESET MISSING") end
  local k=self:menu({"应用到选中轨道 / Apply chain","重命名 / Rename","删除 / Delete"})
  if k==0 then return end
  if k==1 then return fxGroups.applyChain(self,index) end
  if k==2 then
    local s=self:ask("RENAME FX CHAIN","效果链名称 / Chain name",name)
    if s==nil then return end
    if s=="" or s:find("[%c]") or #s>128 then return self:notice("INVALID CHAIN NAME") end
    l=lib(self)
    if l.names[index]~=name then return self:notice("CHAIN CHANGED") end
    for j,v in ipairs(l.names) do
      if j~=index and v:lower()==s:lower() then return self:notice("CHAIN EXISTS") end
    end
    if s==name then return end
    l.names[index]=s
    write("fxChains",l.names)
    if state and state.selected==name then state.selected=s end
    self:notice("CHAIN RENAMED")
  elseif k==3 then
    if r.MB("仅删除效果链预设，不会改动工程轨道。\n\n"..name,"MARINE / FX CHAINS",4)~=6 then return end
    if not self:same() then return end
    l=lib(self)
    if l.names[index]~=name then return self:notice("CHAIN CHANGED") end
    table.remove(l.names,index)
    table.remove(l.items,index)
    for j=index,#l.names do write("fxChain"..j,encodeItems(l.items[j])) end
    write("fxChain"..#l.names+1,{})
    write("fxChains",l.names)
    if state and state.selected==name then state.selected=nil end
    self:notice("CHAIN DELETED")
  end
end
function fxGroups.chainListMenu(self,tr)
  local l=lib(self)
  local labels={"保存当前效果链 / Save current chain..."}
  for i,name in ipairs(l.names) do
    labels[#labels+1]=string.format("%s  (%d FX)",name,#(l.items[i] or {}))
  end
  local k=self:menu(labels)
  if k==0 then return end
  if k==1 then return fxGroups.saveChain(self,tr) end
  local idx=k-1
  if l.names[idx] then return fxGroups.applyChain(self,idx) end
end
end
end
