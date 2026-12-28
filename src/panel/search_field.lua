-- Shared inline search editor for the rack browsers. One editor is active
-- at a time, and its text is applied to the owning browser on every edit.
-- The editor consumes the whole keyboard stream until Enter, Esc or a click
-- elsewhere, so typing can never reach transport or page shortcuts.
do
local r=reaper
local MAX=400
local function clampPos(v,hi) if v<0 then return 0 elseif v>hi then return hi end return v end

local function clean(text)
  if type(text)~="string" then return "" end
  text=text:gsub("[\r\n\t]+"," "):gsub("[\1-\31\127]","")
  if #text>MAX then
    local cut=utf8.offset(text,MAX+1)
    text=text:sub(1,(cut or (#text+1))-1)
  end
  return text
end

local function prevStart(s,pos)
  local i=pos
  while i>1 do
    local b=s:byte(i)
    if b>=0x80 and b<0xC0 then i=i-1 else break end
  end
  return i
end

local function nextEnd(s,pos)
  local n=#s
  if pos>=n then return n end
  local i=pos+1
  while i<n do
    local b=s:byte(i+1)
    if b>=0x80 and b<0xC0 then i=i+1 else break end
  end
  return i
end

-- REAPER 6.65+ marks Unicode gfx.getchar values with ('u'):byte()<<24 and
-- returns the code point as a second value. Older hosts and mocks pass the
-- plain code point, while ASCII stays a single byte.
local function keyChar(ch,cp)
  if type(ch)=="string" then return ch end
  if type(ch)~="number" then return nil end
  local v
  if ch>=0x75000000 then
    v=tonumber(cp) or (ch & 0xFFFFFF)
  elseif ch>126 then
    if ch>0x10FFFF then return nil end
    v=tonumber(cp) or ch
  elseif ch>=32 and ch<=126 then
    return string.char(ch)
  else
    return nil
  end
  if not v or v<32 or v>0x10FFFF or (v>=0xD800 and v<=0xDFFF) then return nil end
  local ok,res=pcall(utf8.char,v)
  if ok then return res end
  return nil
end

local function clipboard()
  if r.CF_GetClipboard then
    local ok,s=pcall(r.CF_GetClipboard,"")
    if ok and type(s)=="string" then return s end
  end
  if r.GetClipboard then
    local ok,s=pcall(r.GetClipboard)
    if ok and type(s)=="string" then return s end
  end
  return nil
end

function work:searchEditing(target)
  local ed=self.search
  return ed~=nil and (target==nil or ed.target==target)
end

-- Return the label text for a field, including a caret while it is active.
function work:searchDisplay(target,value,placeholder)
  local ed=self.search
  local base=value and value~="" and value or placeholder
  if not ed or ed.target~=target then return base end
  local s=ed.text
  if s=="" then return "|"..(placeholder or "") end
  local pos=clampPos(ed.pos or #s,#s)
  return s:sub(1,pos).."|"..s:sub(pos+1)
end

function work:searchStart(target,value,opts)
  assert(type(target)=="string" and type(opts)=="table" and type(opts.apply)=="function",
    "searchStart needs a target and apply callback")
  if self.edit then self:clearTempo() end
  local text=clean(value or "")
  -- Clicking a field with text selects it all, so the next typed character
  -- replaces the previous query; arrows or a second click can edit inside.
  self.search={target=target,text=text,pos=#text,seed=text,sel=text~="",
               apply=opts.apply,commit=opts.commit,move=opts.move,cancel=opts.cancel}
  self.rackNext=nil
end

function work:searchStop()
  if self.search then self.search=nil;self.rackNext=nil;return true end
  return false
end

local function change(self,ed,text,pos)
  ed.text,ed.pos=text,clampPos(pos,#text)
  ed.apply(text)
  self.rackNext=nil
end

local function insert(self,ed,text)
  text=clean(text)
  if text=="" then return end
  if ed.sel then
    ed.text,ed.sel="",false
    change(self,ed,text,#text)
    return
  end
  local pos=clampPos(ed.pos,#ed.text)
  if #ed.text+#text>MAX then return end
  change(self,ed,ed.text:sub(1,pos)..text..ed.text:sub(pos+1),pos+#text)
end

-- Paste is also usable by tests and by a host that delivers pasted text.
function work:searchPaste(text)
  local ed=self.search
  if not ed or type(text)~="string" then return false end
  insert(self,ed,text)
  return true
end

function work:searchKey(ch,cp)
  local ed=self.search
  if not ed then return false end
  if not self:same() then self.search=nil;return true end
  if ch==27 then
    -- Ordinary filters stay applied. A temporary chooser may return to
    -- the preview it came from, without cancelling the underlying plan.
    self.search=nil;self.rackNext=nil
    if ed.cancel then ed.cancel() end
    return true
  end
  if ch==13 or ch==10 then
    -- A chooser with several matches can keep focus for the next keystroke.
    if ed.commit and ed.commit(ed.text,ed)==false then return true end
    if self.search==ed then self.search=nil end
    self.rackNext=nil
    return true
  end
  if type(ch)=="string" then
    insert(self,ed,ch)
    return true
  end
  if type(ch)~="number" then return true end
  if ch==0 then return true end
  local text=ed.text
  if ch==1 then
    ed.sel=ed.text~=""
    return true
  end
  if ch==8 then
    if ed.sel then
      ed.sel=false
      if ed.text~="" then change(self,ed,"",0) end
      return true
    end
    local pos=clampPos(ed.pos,#text)
    if pos>0 then
      local start=prevStart(text,pos)
      change(self,ed,text:sub(1,start-1)..text:sub(pos+1),start-1)
    end
    return true
  end
  if ch==127 or ch==6579564 then
    if ed.sel then
      ed.sel=false
      if ed.text~="" then change(self,ed,"",0) end
      return true
    end
    local pos=clampPos(ed.pos,#text)
    if pos<#text then
      local last=nextEnd(text,pos)
      change(self,ed,text:sub(1,pos)..text:sub(last+1),pos)
    end
    return true
  end
  if ch==1818584692 then
    if ed.sel then ed.sel=false;ed.pos=0;return true end
    ed.pos=clampPos(ed.pos,#text)
    if ed.pos>0 then ed.pos=prevStart(text,ed.pos)-1 end
    return true
  end
  if ch==1919379572 then
    if ed.sel then ed.sel=false;ed.pos=#text;return true end
    ed.pos=clampPos(ed.pos,#text)
    if ed.pos<#text then ed.pos=nextEnd(text,ed.pos) end
    return true
  end
  if ch==30064 or ch==1685026670 then
    if ed.move then ed.move(ch==30064 and -1 or 1) end
    return true
  end
  if ch==22 then
    local s=clipboard()
    if s and s~="" then insert(self,ed,s)
    else self:notice("PASTE UNAVAILABLE / SHIFT+CLICK FIELD") end
    return true
  end
  if ch<32 or ch==127 then return true end
  local s=keyChar(ch,cp)
  if s then insert(self,ed,s) end
  return true
end
end
