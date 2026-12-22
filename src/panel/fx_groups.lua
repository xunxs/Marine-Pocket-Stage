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
local function prepare(item,tags)
  if item.kind then return end
  local display=item.name
  if item.maker~="OTHER" then
    if item.format=="AU" and display:sub(1,#item.maker+1)==item.maker..":" then
      display=display:sub(#item.maker+2):gsub("^%s*","")
    else
      local suffix=" ("..item.maker..")"
      if display:sub(-#suffix)==suffix then display=display:sub(1,-#suffix-1) end
    end
  end
  item.display=display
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
  if s.catalog~=self.catalog then s.tags=tags end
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
end
