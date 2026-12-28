"""Exercise Rack menus, native-style container addresses and undo without REAPER."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_focus import HOST, RACK, build_panel, gfx


TREE = r"""
local r=reaper
local function copy(t)
  if type(t)~="table" then return t end
  local a={}
  for k,v in pairs(t) do a[k]=copy(v) end
  return a
end
local nodes,slots,ids
local function refresh()
  nodes,slots,ids={},{},{}
  local function visit(parent,base,step)
    local children=parent.kids
    if not children then return end
    for i=1,#children+1 do
      local encoded=base+step*i
      local addr=parent==H.tree and i-1 or encoded
      slots[addr]={children,i}
      local n=children[i]
      if n then
        n.idx=addr
        nodes[addr],ids[n.id]=n,n
        visit(n,encoded,step*(#children+1))
      end
    end
  end
  visit(H.tree,0x2000000,1)
  H.version=H.version+1
end
local function fx(id) return {id=id} end
local function lane(id,...)
  return {id=id,alias="MPS Chain - "..id,kids={...}}
end
local function rack(id,...)
  return {id=id,alias="MPS Rack - "..id,kids={...}}
end
function H.reset(serial)
  local sub=rack("Sub",lane("Low",fx("EQ"),fx("Drive")))
  sub.wet,sub.kids[1].wet=.75,.6
  local root=rack("Root",lane("Main",fx("Pre"),sub,fx("Post")))
  if not serial then
    root.kids[2]=lane("Wet",fx("Verb"))
    root.kids[2].parallel=1
  end
  H.tree={kids={fx("First"),root,fx("Last")}}
  H.tracks[1].I_NCHAN,H.redirect=2,nil
  H.choice,H.prompt,H.reply,H.menu,H.history,H.failDelete=0,nil,6,nil,{},nil
  H.edits,H.undos,H.rollbacks=0,0,0
  refresh()
end
function H.list(id)
  local names={}
  for _,n in ipairs((id and ids[id] or H.tree).kids) do names[#names+1]=n.id end
  return table.concat(names,",")
end
function r.TrackFX_GetCount(tr) return tr==H.tracks[1] and #H.tree.kids or 0 end
function r.TrackFX_GetFXGUID(_,i) return nodes[i] and nodes[i].id end
function r.TrackFX_GetFXName(_,i) return true,nodes[i].alias or nodes[i].id end
function r.TrackFX_GetParamNormalized(_,i) return nodes[i].wet or 1 end
local defaults={container_nch_in=2,container_nch=2,container_nch_out=2,container_nch_feedback=0}
function H.node(id) return assert(ids[id]) end
function H.pin(id,out,pin,a,b,c,d)
  local n=H.node(id)
  n.pins=n.pins or {}
  n.pins[out*256+pin]={a,b or 0,c or 0,d or 0}
end
function r.TrackFX_GetIOSize(_,i)
  local n=assert(nodes[i])
  return n.kids and 8 or 3,n.ins or 2,n.outs or 2
end
function r.TrackFX_GetPinMappings(_,i,out,pin)
  local n=assert(nodes[i])
  local index=pin&0xffff
  assert(index<(out==0 and n.ins or n.outs or 2))
  local m=n.pins and n.pins[out*256+index] or {1<<index,0,0,0}
  if pin>=0x1000000 then return m[3],m[4] end
  return m[1],m[2]
end
function r.TrackFX_GetNamedConfigParm(_,i,k)
  local n=nodes[i]
  if not n then return false,"" end
  if k=="renamed_name" then return true,n.alias or "" end
  if k=="parallel" then return true,tostring(n.parallel or 0) end
  if n.kids and k=="container_count" then return true,tostring(#n.kids) end
  if n.kids and defaults[k] then return true,tostring(n[k] or defaults[k]) end
  local j=tonumber(k:match("^container_item%.(%d+)$"))
  if j and n.kids and n.kids[j+1] then return true,tostring(n.kids[j+1].idx) end
  return false,""
end
function r.TrackFX_SetNamedConfigParm(_,i,k,v)
  if k=="renamed_name" then nodes[i].alias=v
  elseif k=="parallel" then nodes[i].parallel=tonumber(v)
  else error(k) end
  refresh()
  return true
end
function r.TrackFX_AddByName(_,name,rec,mode)
  assert(name=="Container" and not rec)
  local dest=slots[-1000-mode]
  H.serial=(H.serial or 0)+1
  local item={id="new"..H.serial,kids={}}
  table.insert(dest[1],dest[2],item)
  refresh()
  return item.idx
end
function r.TrackFX_CopyToTrack(_,i,_,j,move)
  local from,to=slots[i],slots[j]
  local n=nodes[i]
  if move then table.remove(from[1],from[2])
  else n=copy(n);n.id=n.id.." copy" end
  table.insert(to[1],to[2],n)
  refresh()
  if n.id==H.redirect then H.pin(n.id,0,0,4) end
end
function r.TrackFX_Delete(_,i)
  if H.failDelete then return false end
  local from=slots[i]
  table.remove(from[1],from[2])
  refresh()
  return true
end
function r.MB(msg)
  H.prompt=msg
  if H.mutate then H.mutate=nil;refresh() end
  return H.reply
end
function r.Undo_BeginBlock2()
  assert(not H.pending)
  H.pending=copy(H.tree)
  H.edits=H.edits+1
end
function r.Undo_EndBlock2(_,label)
  table.insert(H.history,{before=assert(H.pending),after=copy(H.tree),label=label})
  H.pending=nil
  H.undos=H.undos+1
end
function r.Undo_CanUndo2() return H.history[#H.history].label end
function r.Undo_DoUndo2()
  H.redo=table.remove(H.history)
  H.tree=copy(H.redo.before)
  H.rollbacks=H.rollbacks+1
  refresh()
end
function r.Undo_DoRedo2()
  H.tree=copy(H.redo.after)
  table.insert(H.history,H.redo)
  refresh()
end
H.reset()
"""


ROUTING = r"""
local R,tr=H.work.fxRack,H.tracks[1]
local function attempt(reason,fn)
  local s=R.new(tr)
  s.root="Root"
  assert(not R.change(s,"Route guard",function() fn(s) end))
  assert(s.message==reason,tostring(s.message))
  assert(H.edits==0 and H.undos==0 and not H.pending)
  assert(H.list()=="First,Root,Last" and H.list("Main")=="Pre,Sub,Post")
end
local function top(reason)
  assert(R.groupBlock(tr,0,1)==reason)
  attempt(reason,function(s) R.group(s,"",{"First"},"Test") end)
end
local function roundTrip(channels,ins)
  H.reset()
  tr.I_NCHAN,H.node("First").ins=channels,ins
  assert(not R.groupBlock(tr,0,1))
  local s=R.new(tr)
  assert(R.change(s,"Group",function() s.root=R.group(s,"",{"First"},"Test") end),s.message)
  assert(R.change(s,"Ungroup",function() R.dissolve(s,s.root) end),s.message)
  assert(H.list()=="First,Root,Last" and H.edits==2 and H.undos==2)
end
roundTrip(2,4) -- default ReaComp auxiliary inputs are dormant
roundTrip(8,2) -- ReaEQ on a multichannel track still uses only 1/2
roundTrip(2,0) -- ReaSynth

for _,standalone in ipairs({false,true}) do
  local reader=H.work.fxPinChannel
  if standalone then H.work.fxPinChannel=nil end
  H.reset()
  assert(not R.groupBlock(tr,0,1))
  H.pin("First",0,0,4)
  H.pin("First",0,1,8)
  top("CHECK FX PINS")
  H.reset()
  H.pin("First",1,1,2,0,0,-2147483648) -- channel 2 plus 128
  top("CHECK FX PINS")
  H.work.fxPinChannel=reader
end
H.reset()
tr.I_NCHAN,H.node("First").ins=4,4
top("CHECK FX PINS")
H.pin("First",0,2,0)
H.pin("First",0,3,0)
assert(not R.groupBlock(tr,0,1))
H.reset()
H.node("Root").parallel=2
top("PARALLEL BOUNDARY")
assert(R.groupBlock(tr,1,1)=="SELECT SERIAL FX")

-- Block before creating a Container, removing either shell or crossing a bus.
local function nested(s) R.group(s,"Main",{"Pre","Sub"},"Layer") end
local function flatten(s) R.dissolve(s,"Sub") end
local function transfer(s) R.move(s,"Pre","Low",1,false) end
H.reset()
H.pin("Pre",1,0,1,-2147483648) -- 1 plus 64
attempt("CHECK FX PINS",nested)
attempt("CHECK FX PINS",transfer)
H.reset()
H.pin("Drive",0,1,2,0,1) -- 2 plus 65
attempt("CHECK FX PINS",flatten)
attempt("CHECK FX PINS",function(s) R.move(s,"Drive","Wet",1,true) end)
for key,v in pairs({container_nch_in=4,container_nch=8,container_nch_out=6,container_nch_feedback=2}) do
  H.reset()
  H.node("Sub")[key]=v
  attempt("CHECK RACK BUS",nested)
  attempt("CHECK RACK BUS",flatten)
  attempt("CHECK RACK BUS",transfer)
end
H.reset()
H.pin("Low",0,1,8)
attempt("CHECK RACK BUS",flatten)
attempt("CHECK RACK BUS",transfer)
H.reset()
H.node("Root").container_nch=4
assert(R.groupBlock(tr,1,2)=="CHECK RACK BUS")
attempt("CHECK RACK BUS",nested)
attempt("CHECK RACK BUS",transfer)
H.reset(true)
tr.I_NCHAN,H.node("Post").ins=4,4
attempt("CHECK FX PINS",function(s) R.dissolve(s,"Root") end)

-- No bus change for a reorder. A standard insert can also change lanes.
local s=R.new(tr)
s.root="Root"
H.reset()
H.pin("Pre",0,0,4)
assert(R.change(s,"Reorder",function() R.move(s,"Pre","Main",4,false) end),s.message)
assert(H.list("Main")=="Sub,Post,Pre" and H.node("Pre").pins[0][1]==4)
H.reset()
assert(R.change(s,"Transfer",function() transfer(s) end),s.message)
assert(H.list("Main")=="Sub,Post" and H.list("Low")=="Pre,EQ,Drive")

-- A host can accept a move but change a pin. Undo the entire transaction.
H.reset()
H.redirect="Pre"
assert(not R.change(s,"Transfer",function() transfer(s) end))
assert(s.message=="CHECK FX PINS" and H.rollbacks==1 and #H.history==0)
assert(H.list("Main")=="Pre,Sub,Post" and not H.node("Pre").pins)
"""


PRESETS = r"""
local R,tr,r=H.work.fxRack,H.tracks[1],reaper
local add,open=r.TrackFX_AddByName,io.open
local preset,loaded
function io.open(path,mode)
  -- REAPER owns deserialization. Supply only the file scan here.
  if path:find("Test.RfxChain",1,true) then
    return {lines=function() return function() end end,close=function() end}
  end
  if path:find("Test.mps",1,true) then return nil end
  return open(path,mode)
end
function r.TrackFX_AddByName(t,name,rec,mode)
  if name~="MarinePocketStage/Test.RfxChain" then return add(t,name,rec,mode) end
  local i=add(t,"Container",rec,mode)
  loaded=r.TrackFX_GetFXGUID(t,i)
  local n=H.node(loaded)
  for k,v in pairs(preset) do n[k]=v end
  r.TrackFX_SetNamedConfigParm(t,i,"renamed_name","MPS Rack - Loaded")
  return i
end
function r.GetFXEnvelope() end
function r.TrackFX_SetParamNormalized(t,i,k,v)
  H.node(r.TrackFX_GetFXGUID(t,i)).wet=v
  return true
end
local function setup()
  if H.work.activeRack then R.close(H.work.activeRack) end
  H.reset(true)
  -- Low protect keeps the high pair of a six-output stock splitter on 1/2.
  local split={id="Splitter",outs=6,pins={[260]={1,0,0,0},[261]={2,0,0,0}}}
  preset={kids={{id="Dry",alias="MPS Chain - Dry",kids={}},
                {id="Body",alias="MPS Chain - Body",parallel=1,kids={split}}}}
  local s=R.new(tr)
  R.open(s,"Root")
  return s
end
local function rejected(s,pid,why)
  assert(not R.restore(s,"Test",pid))
  assert(s.message==why and s.root=="Root" and s.sel=="Pre",s.message)
  assert(H.edits==1 and H.rollbacks==1 and #H.history==0 and not H.pending)
  assert(H.list()=="First,Root,Last" and H.list("Main")=="Pre,Sub,Post")
end
local s=setup()
preset.parallel=1
rejected(s,nil,"PARALLEL BOUNDARY")
s=setup()
preset.container_nch=8
rejected(s,"Main","CHECK RACK BUS")
s=setup()
preset.kids[2].pins={[1]={2,0,0,-2147483648}}
rejected(s,nil,"CHECK RACK BUS")
s=setup()
H.node("Main").container_nch_feedback=2
assert(not R.restore(s,"Test","Main") and s.message=="CHECK RACK BUS")
assert(not R.recipe(s,3) and not R.structure(s,2))
assert(H.edits==0 and H.rollbacks==0)
s=setup()
H.reset()
H.pin("Wet",1,1,8)
assert(not R.structure(s,2) and s.message=="CHECK RACK BUS")
assert(not R.change(s,"Split",function() R.lane(s,"Root","Air",true) end))
assert(H.edits==0 and H.list("Root")=="Main,Wet")
s=setup()
R.open(s,"Sub")
assert(not R.restore(s,"Test","Main") and s.message=="Choose a chain" and H.edits==0)

for _,nested in ipairs({false,true}) do
  s=setup()
  assert(R.restore(s,"Test",nested and "Main" or nil),s.message)
  assert((nested and s.sel or s.root)==loaded and H.edits==1 and H.undos==1)
  assert(H.node("Body").parallel==1 and H.node("Splitter").pins[261][1]==2)
  r.Undo_DoUndo2()
  assert(H.list()=="First,Root,Last" and H.list("Main")=="Pre,Sub,Post")
end
s=setup()
local reader=H.work.fxPinChannel
H.work.fxPinChannel=nil
assert(R.recipe(s,3),s.message)
assert(H.edits==1 and #s.nodes[s.rid].kids==2 and H.node(s.lid).wet==.5)
H.work.fxPinChannel=reader
io.open,r.TrackFX_AddByName=open,add
R.close(s)
"""


def exercise(root):
    script = root / build_panel.SCRIPT
    entry = "last_draw = reaper.time_precise()\nloop()"
    code = build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry)
    script.write_text(code, encoding="utf8")
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + HOST + RACK + TREE):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1580, 880), auto_dock=False)
    h, work, fit = p.H, p.H.work, p.H.fit
    h.root = str(root)
    R = work.fxRack

    def step(x=-10, y=-10, cap=0, dt=.09):
        p.set_state(mx=x, my=y, cap=cap)
        p.step(dt)
        assert not h.err, h.err

    def start(selection="EQ", serial=False, mode="map"):
        if work.activeRack:
            R.close(work.activeRack)
        h.reset(serial)
        s = R.new(h.tracks[1])
        R.open(s, "Root")
        R.focus(s, selection)
        s.mode = mode
        step()
        step()
        return s

    def point(name, dx=None, dy=None):
        key = next(a for a in work.rackText.values() if a[1] == name)
        return fit.point(fit, key[2] + (dx if dx is not None else key[4]/2),
                         key[3] + (dy if dy is not None else key[5]/2))

    def menu(name, choice):
        h.choice, h.prompt, h.menu = choice, None, None
        step(*point(name), 1 if name == "..." else 2)
        step()
        step()
        assert h.menu and not h.pending

    def undo(redo=False):
        p.rt.execute("reaper.Undo_DoRedo2()" if redo else "reaper.Undo_DoUndo2()")
        step(dt=.5)

    step()
    # Delete the group being inspected, its parent lane, or an unrelated lane.
    for item, expected in (("Sub", ("Main", "Post")), ("Main", ("Wet", "Verb")),
                           ("Wet", ("Low", "EQ")), ("EQ", ("Low", "Drive"))):
        s = start()
        menu(item, 3)
        assert h.edits == h.undos == 1 and (s.lid, s.sel) == expected, (item, s.lid, s.sel)
        undo()
        assert (s.lid, s.sel) == expected and s.nodes[item]
        undo(True)
        assert (s.lid, s.sel) == expected and not s.nodes[item]

    # Deleting the only insert keeps the empty lane. Undo brings back the insert.
    s = start("Verb")
    menu("Verb", 3)
    assert s.lid == "Wet" and s.sel is None and h.list("Wet") == ""
    undo()
    assert (s.lid, s.sel) == ("Wet", "Verb")
    undo(True)
    assert s.lid == "Wet" and s.sel is None

    # Reject a parallel rack or a linked subtree without a warning dialog or an undo.
    s = start()
    menu("...", 4)
    assert "needs one chain" in h.menu and not h.prompt and h.edits == 0
    p.rt.execute('H.work.activeRack.macros[1]={link=true,targets={{id="EQ"}}}')
    menu("Sub", 4)
    assert "Unlink" in h.menu and not h.prompt and h.edits == 0
    s = start(serial=True)
    p.rt.execute('reaper.TrackFX_SetNamedConfigParm(nil,2,"parallel","1")')
    menu("...", 4)
    assert "parallel" in h.menu and not h.prompt and h.edits == 0
    s = start()
    h.pin("Drive", 0, 0, 4)
    menu("Sub", 4)
    assert "CHECK FX PINS" in h.menu and not h.prompt and h.edits == 0

    # Declining a lossy ungroup and changing the project during confirmation are safe.
    s = start("Drive")
    h.reply = 7
    menu("Sub", 4)
    assert "75.0%" in h.prompt and "60.0%" in h.prompt and "映射" in h.prompt and h.edits == 0
    h.reply, h.mutate = 6, True
    menu("Sub", 4)
    assert h.edits == 0 and h.list("Low") == "EQ,Drive"
    menu("Sub", 4)
    assert h.list("Main") == "Pre,EQ,Drive,Post" and h.undos == 1
    assert (s.rid, s.lid, s.sel) == ("Root", "Main", "Drive")
    undo()
    assert (s.rid, s.lid, s.sel) == ("Sub", "Low", "Drive")
    undo(True)
    assert (s.rid, s.lid, s.sel) == ("Root", "Main", "Drive")

    # Stop after both children moved but before the old container was deleted.
    s = start("Drive")
    h.failDelete = True
    menu("Sub", 4)
    assert h.rollbacks == 1 and len(h.history) == 0
    assert h.list("Main") == "Pre,Sub,Post" and h.list("Low") == "EQ,Drive"
    assert (s.rid, s.sel) == ("Sub", "Drive")

    # A range can end on an existing group. Undo follows the first restored insert.
    s = start("Pre", mode="mix")
    menu("Sub", 7)
    assert "Group 2 FX" in h.menu and h.undos == 1
    group = s.sel
    assert h.list("Main") == group + ",Post" and h.list(s.nodes[group].kids[1].id) == "Pre,Sub"
    undo()
    assert s.sel == "Pre" and h.list("Main") == "Pre,Sub,Post"
    undo(True)
    assert s.sel == "Pre" and s.rid == group

    # Ctrl can be released mid-drag. The preview and the drop must still agree.
    for cap, action, expected, focused in ((5, "COPY", "Pre,Sub,Post,Pre copy", "Pre copy"),
                                           (1, "MOVE", "Sub,Post,Pre", "Pre")):
        s = start("Pre", mode="mix")
        step(*point("Pre", -41, 15), cap)
        step(*point("Post", 5, 28), 1)
        assert s.message.startswith(action), s.message
        step(*point("Post", 5, 28))
        step()
        assert h.edits == 1 and h.list("Main") == expected and s.sel == focused
        undo()
        assert h.list("Main") == "Pre,Sub,Post" and s.sel == ("Post" if cap == 5 else "Pre")

    # The root disappears on ungroup. Return to the real insert, never a checked row.
    s = start("Post", serial=True)
    menu("...", 4)
    chain = work.pageStates.CHAIN
    assert not work.activeRack and h.undos == 1 and h.list() == "First,Pre,Sub,Post,Last"
    assert chain.highlight == "Post" and not len(chain.selected)
    undo()
    assert h.list() == "First,Root,Last"
    R.open(s, "Root")
    R.focus(s, "Post")
    step()
    undo(True)
    step()
    assert not work.activeRack and chain.highlight == "Post"
    s = start()
    menu("...", 3)
    assert not work.activeRack and h.list() == "First,Last" and chain.highlight == "Last"
    p.rt.execute(ROUTING)
    p.rt.execute(PRESETS)
    print("OK Rack: nested delete, group, ungroup, move/copy, routing, presets, templates, rollback, undo/redo and selection")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        exercise(Path(tmp))
