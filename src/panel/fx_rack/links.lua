-- Optional host automation. Project-local, direct macros support arbitrary
-- curves. LINEAR links can instead be driven by the outer container itself.
local R=work.fxRack
local function mapped(s,n,k,create)
  while n and n.id~=s.root do
    local p=n.parent
    if not p or p==s.tree then return end
    local suffix="."..n.idx.."."..k
    local index=R.get(s.tr,p.idx,"container_map.get"..suffix)
    if not index and create then
      R.beginWrite(s)
      index=R.get(s.tr,p.idx,"container_map.add"..suffix)
    end
    k=tonumber(index)
    if not k or k<0 then return end
    n=p
  end
  if n then return k end
end
function R.sourcePin(s,i)
  local rack=s.nodes[s.root]
  if rack and rack.kids[1] and rack.kids[1].trim then
    local b=R.binding(s,rack.kids[1].trim,4+i)
    if b and b.name=="Macro "..i then return b end
  end
end
function R.owner(s,b)
  for i,m in ipairs(s.macros) do
    if m.link then
      for _,t in ipairs(m.targets) do if t.id==b.id and t.key==b.key then return i end end
    end
  end
end
local function route(s,b,create)
  local n,k=R.resolve(s,b)
  assert(n,"Missing macro target")
  local out=mapped(s,n,k,create)
  assert(out,"Parameter no longer mapped")
  return out
end
local function owns(s,dest,src)
  local root=s.nodes[s.root]
  local function read(key)
    return tonumber(R.get(s.tr,root.idx,"param."..dest.."."..key))
  end
  return read("plink.active")==1 and read("plink.effect")==root.idx and read("plink.param")==src
end
function R.checkLinks(s)
  for i,m in ipairs(s.macros) do
    if m.link then
      local src=route(s,assert(R.sourcePin(s,i),"Macro source changed"),false)
      for _,b in ipairs(m.targets) do
        assert(owns(s,route(s,b,false),src),"Unlink native macro first")
      end
    end
  end
end
function R.link(s,i)
  local m=s.macros[i]
  if #m.targets==0 then return R.note(s,"Map a parameter first") end
  local enable=not m.link
  if enable and not R.sourcePin(s,i) then return R.note(s,"LINK needs MIX+ on the root rack") end
  for _,b in ipairs(m.targets) do
    local n=R.resolve(s,b)
    if enable and (not n or r.TrackFX_GetIOSize(s.tr,n.idx)~=3) then
      return R.note(s,"LINK: VST targets only / use direct macro")
    end
    if enable and ((b.curve or "linear")~="linear" or abs(b.lo-b.hi)<.00001) then
      return R.note(s,"LINK needs linear, non-flat ranges")
    end
    for j,other in ipairs(s.macros) do
      if j~=i and enable then
        for _,t in ipairs(other.targets) do
          if t.id==b.id and t.key==b.key then return R.note(s,"Shared with "..other.name) end
        end
      end
    end
  end
  local ok=R.change(s,enable and "Link macro" or "Unlink macro",function()
    local root=s.nodes[s.root]
    local src=route(s,assert(R.sourcePin(s,i),"Missing macro source"),enable)
    local function put(k,v)
      R.beginWrite(s)
      assert(r.TrackFX_SetNamedConfigParm(s.tr,root.idx,k,tostring(v)),"Could not write link")
    end
    if enable then
      put("param."..src..".container_map.aliased_name","MPS "..i.." / "..m.name)
      assert(r.TrackFX_SetParamNormalized(s.tr,root.idx,src,m.val))
    end
    for _,b in ipairs(m.targets) do
      local dest=route(s,b,enable)
      local p="param."..dest.."."
      local function set(k,v) put(p..k,v) end
      if enable then
        local n,k=R.resolve(s,b)
        while true do
          local a="param."..k.."."
          for _,key in ipairs({"mod.active","plink.active","lfo.active","acs.active"}) do
            assert(R.get(s.tr,n.idx,a..key)~="1","Existing modulation / use another parameter")
          end
          assert(not r.GetFXEnvelope(s.tr,n.idx,k,false),"Existing automation / use another parameter")
          if n==root then break end
          k=assert(tonumber(R.get(s.tr,n.parent.idx,"container_map.get."..n.idx.."."..k)))
          n=n.parent
        end
        set("mod.active",1);set("mod.baseline",0)
        set("plink.effect",root.idx);set("plink.param",src)
        set("plink.scale",b.hi-b.lo);set("plink.offset",b.lo/(b.hi-b.lo))
        set("plink.active",1)
        assert(owns(s,dest,src),"Link unavailable")
      else
        assert(owns(s,dest,src),"Host mapping has changed")
        local val=r.TrackFX_GetParamNormalized(s.tr,root.idx,dest)
        set("plink.active",0);set("mod.active",0)
        r.TrackFX_SetParamNormalized(s.tr,root.idx,dest,val)
      end
    end
    m.link=enable
    R.persist(s)
  end)
  if ok then R.note(s,enable and "Linked / automate on root container" or "Unlinked / direct controls")
  else m.link=not enable end
  return ok
end
