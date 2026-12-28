local R=work.fxRack
local function base()
  return r.GetResourcePath().."/FXChains/MarinePocketStage/"
end
-- Keep the exact native FX state, including opaque VST/CLAP data. Read
-- only the requested top-level FX. Never rewrite the user's track chunk.
local function extract(s)
  local ok,chunk=r.GetTrackStateChunk(s.tr,"",false)
  if not ok then return end
  local depth,chain,start,slot=0,false,false,0
  local data={}
  for line in chunk:gmatch("[^\r\n]+") do
    if depth==1 and line:match("^<FXCHAIN$") then chain=true end
    if chain and depth==2 and line:match("^BYPASS ") then
      slot=slot+1
      start=slot==s.nodes[s.root].pos
    end
    if start then
      if not line:match("^FXID ") and not line:match("^FLOATPOS ") then data[#data+1]=line end
      if depth==2 and line:match("^WAK ") then
        if not data[2]:match("^<CONTAINER ") then return end
        return table.concat(data,"\n").."\n"
      end
    end
    if line:sub(1,1)=="<" then depth=depth+1
    elseif line==">" then depth=depth-1;if chain and depth==1 then return end end
  end
end
local function write(path,data)
  local f=io.open(path,"wb")
  if not f then return false end
  local ok=f:write(data)
  return f:close() and ok
end
function R.save(s,name)
  name=name or work:ask("SAVE RACK","Preset name",s.nodes[s.root].name)
  if not name or not R.valid(s) then return end
  if name=="" or name:find('[%c<>:"/\\|?*]') or name:find("[%. ]$") then return R.note(s,"Invalid preset name") end
  R.read(s)
  local data=extract(s)
  if not data then return R.note(s,"Could not extract rack state") end
  local stem=base()..name
  if r.file_exists(stem..".RfxChain") and r.MB("Replace "..name.."?","MARINE",4)~=6 then return end
  r.RecursiveCreateDirectory(base(),0)
  -- Only panel annotations, pins and macros need a sidecar. Reset an existing sidecar
  -- when replacing a mapped preset with a plain one.
  local sidecar=stem..".mps"
  local mapped=next(s.pins)~=nil or next(s.notes)~=nil or next(s.roles)~=nil
  for i,m in ipairs(s.macros) do
    if #m.targets>0 or m.link or m.name~="Macro "..i then mapped=true;break end
  end
  if not write(stem..".RfxChain",data) or
     ((mapped or r.file_exists(sidecar)) and not write(sidecar,mapped and R.encode(s,true) or "")) then
    return R.note(s,"Preset write failed")
  end
  R.note(s,"Saved / "..name)
  return true
end
function R.restore(s,name,pid)
  local path=base()..name
  local f=io.open(path..".RfxChain","rb")
  if not f then return R.note(s,"Missing rack preset") end
  local mixer=false
  for line in f:lines() do
    if line:find("^%s*<JS ") and line:gsub("\\","/"):find(R.file,1,true) then mixer=true;break end
  end
  f:close()
  if mixer and r.MB("This preset uses MARINE Rack Output (JSFX). Load it with MIX+?","MARINE",4)~=6 then return end
  f=io.open(path..".mps","rb")
  local meta=""
  if f then meta=f:read("a");f:close() end
  local new
  if R.change(s,"Insert preset",function()
    local target=R.at(s,pid or "")
    assert(not pid or target.kind=="chain" and R.inside(target,s.nodes[s.root]),"Choose a chain")
    local reason=R.busBlock(s.tr,target)
    assert(not reason,reason)
    if mixer then assert(R.install(),"Cannot install Rack Output") end
    local previous=s.nodes
    new=R.insert(s,target.id,R.size(target)+1,"MarinePocketStage/"..name..".RfxChain")
    -- REAPER resolves the saved pin masks on load. Check the actual result
    -- before merging any sidecar state, still inside the insertion undo block.
    assert(new.kind=="rack" and not previous[new.id],"Invalid preset")
    assert(new.parallel==0,"PARALLEL BOUNDARY")
    reason=R.busBlock(s.tr,new,true)
    assert(not reason,reason)
    if pid then
      local sub={root=new.id,order=s.order,nodes=s.nodes}
      R.decode(sub,meta,true)
      for id,note in pairs(sub.notes) do s.notes[id]=note end
      for id,role in pairs(sub.roles) do s.roles[id]=role end
      for id,pins in pairs(sub.pins) do s.pins[id]=pins end
      for _,m in ipairs(sub.macros) do
        assert(not m.link,"Unlink and save before nesting")
        if #m.targets>0 then
          local slot
          for i,v in ipairs(s.macros) do if #v.targets==0 then slot=i;break end end
          assert(slot,"No free macro slots")
          s.macros[slot]=m
        end
      end
    else
      s.root=new.id
      R.verify(s);R.decode(s,meta,true)
    end
    if meta~="" then R.persist(s) end
  end) then
    if pid then R.focus(s,new.id) else R.open(s,new.id) end
    return true
  end
end
function R.presets(s,pid)
  local opts={}
  for j=0,1023 do
    local file=r.EnumerateFiles(base(),j)
    if not file then break end
    local nm=file:match("^(.*)%.RfxChain$")
    if nm then opts[#opts+1]=nm end
  end
  if #opts==0 then return R.note(s,"No presets yet / SAVE a rack") end
  table.sort(opts)
  local ok,v=work:pick("Cancel",opts)
  if ok and v and r.MB((pid and "Insert rack into chain?\n" or "Append rack to track?\n")..v,"MARINE",4)==6 then R.restore(s,v,pid) end
end
