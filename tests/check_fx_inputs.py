"""Use the real chain gesture and menu with a fault-injecting REAPER mock."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_focus import HOST, RACK, build_panel, gfx


PINS = r"""
local r,t=reaper,H.tracks[1]
local function reset()
  H.project,H.sel,H.ps,H.override="A",1,0,-1
  H.tracks[2].name="Snare Top"
  t.ID,t.I_NCHAN,t.I_AUTOMODE="tr1",8,0
  H.pins={{1,0,0,0},{2,0,0,0},{4,0,0,0},{8,0,0,0}}
  H.out={{1,0,0,0},{2,0,0,0}}
  H.conf={in_pin_2="Auxiliary Input L",in_pin_3="Auxiliary Input R",parallel="0"}
  H.guids,H.io={"a","b","c"},{3,4,2}
  H.rcv={{2,0,2},{3,0,4},{4,0,4},{5,-1,6}}
  H.choice,H.reply,H.starts,H.ends,H.sets,H.cache=4,6,0,0,0,0
  H.offline,H.shown,H.fault,H.atMenu,H.atMB,H.prompt,H.menu,H.sequence=nil,nil,nil,nil,nil,nil,nil,nil
  if H.work then H.work.msg,H.work.activeRack=nil,nil end
end
H.reset=reset
reset()
function r.TrackFX_GetFXGUID(tr,i) return H.guids[i+1] or "fx"..i end
function r.TrackFX_GetOffline(tr,i) return H.offline==true end
function r.TrackFX_GetIOSize(tr,i) return table.unpack(H.io) end
function r.TrackFX_GetNamedConfigParm(tr,i,key)
  local v=H.conf[key]
  if key=="parallel" and i~=0 then v="0" end
  if key=="parallel" and i==0 and H.fault=="stale" and H.cache>0 then v="1" end
  if i==10 or i==3 then
    v=({container_nch_in="2",container_nch=i==10 and "4" or "8",container_nch_out="2"})[key]
  end
  return v~=nil,v or ""
end
function r.TrackFX_SetNamedConfigParm(tr,i,key,value)
  assert(H.pending and H.sets==2*H.starts and tr==t and i==0)
  assert(key=="parallel" and H.conf.parallel=="0" and value==H.conf.parallel)
  H.cache=H.cache+1
  if H.fault=="cache-throw" then error("cache write") end
  if H.fault=="output" then H.out[1][1]=2 end
  if H.fault=="main" then H.pins[1][3]=1 end
  return H.fault~="cache"
end
function r.TrackFX_GetPinMappings(tr,i,out,pin)
  local m=(out==0 and H.pins or H.out)[(pin&0xffff)+1]
  if pin>=0x1000000 then return m[3],m[4] end
  return m[1],m[2]
end
function r.TrackFX_SetPinMappings(tr,i,out,pin,lo,hi)
  assert(H.pending and tr==t and i==0 and out==0 and (pin==2 or pin==3))
  H.sets=H.sets+1
  if H.fault=="blocked" and H.sets>1 then return false end
  if H.fault=="silent" and H.sets==2 then return true end
  if H.fault=="throw" and H.sets==2 then error("host failure") end
  local m=H.pins[pin+1]
  m[1],m[2]=lo,hi
  if H.fault=="coupled" and H.sets==4 then H.pins[4][1]=32 end
  H.version=H.version+1
  return not ((H.fault=="partial" or H.fault=="coupled") and H.sets==2)
end
function r.GetGlobalAutomationOverride() return H.override end
function r.GetTrackNumSends(tr,kind) return tr==t and kind==-1 and #H.rcv or 0 end
function r.GetTrackSendInfo_Value(tr,kind,i,key)
  local a=H.rcv[i+1]
  return ({P_SRCTRACK=H.tracks[a[1]],I_SRCCHAN=a[2],I_DSTCHAN=a[3],B_MUTE=a[4]})[key] or 0
end
function r.Undo_BeginBlock2()
  assert(not H.pending)
  H.starts,H.pending=H.starts+1,true
end
function r.Undo_EndBlock2()
  assert(H.pending)
  H.ends,H.pending=H.ends+1,nil
end
function r.TrackFX_Show(tr,i,mode) assert(tr==t and mode==3);H.shown=i end
function gfx.showmenu(text)
  H.menu=text
  if H.atMenu then H.atMenu() end
  if H.sequence then return table.remove(H.sequence,1) end
  return H.choice
end
function r.MB(msg,title,flags)
  assert(flags==4)
  H.prompt=msg
  if H.atMB then H.atMB() end
  return H.reply
end
function H.run(rack)
  local w=H.work
  local before=H.starts
  local id,s="a",nil
  if rack then
    s=w.fxRack.new(t)
    local root={id="fx3",idx=3,name="Rack"}
    local lane={id="fx10",idx=10,name="Main",parent=root}
    id="fx11"
    s.nodes={[id]={id=id,idx=11,parent=lane}}
    w.activeRack=s
  end
  w:fxInputMenu(t,id,s)
  assert(not H.pending and H.ends==H.starts and H.starts<=before+1)
end
"""


def exercise(root):
    entry = "last_draw = reaper.time_precise()\nloop()"
    code = build_panel.assemble()
    assert entry in code and "function work:fxInputMenu" in code
    script = root / build_panel.SCRIPT
    script.write_text(code.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry), encoding="utf8")
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + HOST + RACK + PINS):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    h, work, fit = p.H, p.H.work, p.H.fit
    h.root = str(root)

    def run(setup="", rack=False):
        h.reset()
        p.rt.execute(setup)
        h.run(rack)
        assert not h.writes and not h.adds
        return h.menu or ""

    def untouched():
        assert h.starts == h.sets == h.cache == 0, (h.menu, h.prompt, work.msg)

    # Use the actual first plug-in name, not its maker, grip or status.
    p.step(.15)
    assert not h.err, h.err
    box = next(a for a in work.rackText.values() if a[1] == "ReaEQ")
    x, y = fit.point(fit, box[2]+box[4]/2, box[3]+box[5]/2)
    p.set_state(mx=x, my=y, cap=2)
    p.step(.15)
    assert not h.err, h.err
    lines = h.menu.split("|")
    assert "4 入 2 出" in lines[0] and "轨道 8 声道" in lines[0]
    assert "轨道 3/4" in lines[1] and "Snare Top" in lines[1]
    assert "REAPER" in lines[2] and "5/6" in lines[3] and "Bass DI" in lines[3] and "2 源" in lines[3]
    assert "7/8" in lines[4] and "无轨道接收" in lines[4]
    assert "3/4 → 5/6" in h.prompt and "检测源" in h.prompt
    assert "03 Bass DI、04 Vox Lead" in h.prompt and h.prompt.startswith("01 ")
    assert h.starts == h.ends == h.cache == 1 and h.sets == 2
    assert work.fxPinChannel(work, h.tracks[1], 0, 0, 2) == 5
    assert (h.pins[3][1], h.pins[4][1]) == (16, 32)
    h.run(False)
    assert "5/6 → 3/4" in h.prompt and (h.pins[3][1], h.pins[4][1]) == (4, 8)
    assert h.starts == h.ends == h.cache == 2 and h.sets == 4
    run("H.choice=5")
    assert (h.pins[3][1], h.pins[4][1]) == (64, 128)
    print("OK name right-click, source labels, explicit 3/4 → 5/6 → 3/4, 7/8, one undo per edit")

    for setup in ("H.choice=0", "H.choice=1", "H.choice=2", "H.reply=7", "H.reply=2"):
        run(setup)
        untouched()
    run("H.choice=3")
    assert h.shown == 0
    untouched()
    assert "超出轨道声道" in run("H.tracks[1].I_NCHAN=2")
    untouched()
    assert "没有其他" in run("H.tracks[1].I_NCHAN=4")
    untouched()
    assert "轨道 · 入 1/2 → FX → 出 1/2" in run("H.io={3,2,2}")
    assert "入 3/4 → FX → 出 2/1" in run("H.io={3,2,2}; H.pins[1][1],H.pins[2][1]=4,8; H.out[1][1],H.out[2][1]=2,1")
    assert "本层 · 入 65/未接" in run("H.io={3,2,2}; H.pins[1]={0,0,1,0}; H.pins[2][1]=0", True)
    assert "入 无 → FX → 出 1/2" in run("H.io={3,0,2}")
    assert "入 多路 → FX → 出 无" in run("H.io={3,1,0}; H.pins[1][1]=3")
    untouched()
    menu = run('H.rcv={{2,0,1026,1}}; H.tracks[2].name="A|#B"; H.choice=0')
    assert "仅 3" in menu and "静音" in menu and len(menu.split("|")) == 5
    menu = run('H.rcv={{4,2048,2}}; H.choice=0')
    assert menu.count("Vox Lead") == 2
    menu = run('H.rcv={{4,1024,2},{4,1024,3}}; H.choice=0')
    assert "Vox Lead" in menu and "仅 " not in menu and "2 源" not in menu
    menu = run('H.rcv={{2,0,4,1},{3,0,4}}; H.reply=7')
    assert "Bass DI 等 2 源" in menu and "03 Bass DI、02 Snare Top (静音)" in h.prompt
    untouched()
    run('H.rcv={{2,0,4},{3,0,4}}; H.tracks[2].name="Bass DI"; H.reply=7')
    assert "02 Bass DI、03 Bass DI" in h.prompt
    untouched()
    menu = run('H.rcv={{2,0,3}}; H.choice=0')
    assert "Snare Top (仅 4)" in menu and "Snare Top (仅 5)" in menu and "改接 4/5" not in menu
    untouched()
    for left, right, ch in ((1, 0, 3), (0, 1, 4)):
        menu = run(f'H.rcv={{{{4,1024,2,{left}}},{{4,1024,3,{right}}}}}; H.choice=0')
        assert f"{ch} 静音" in menu and "仅 " not in menu
    menu = run('H.tracks[1].I_NCHAN=64; H.sequence={12,12,12,9}')
    assert len(menu.split("|")) <= 12 and "63/64" in menu and "3/4 → 63/64" in h.prompt
    assert (h.pins[3][2], h.pins[4][2]) == (1 << 30, -(1 << 31))
    h.sequence = None
    h.run(False)
    assert "63/64 → 3/4" in h.prompt and h.pins[3][2] == h.pins[4][2] == 0
    menu = run("", True)
    assert "非轨道直连" in menu and "内部 4" in menu and "内部 8" in menu and "Snare Top" not in menu
    untouched()
    run("H.choice=3", True)
    assert h.shown == 11
    untouched()
    assert not run("H.guids[12]='replaced'; H.choice=3", True)
    assert h.shown is None
    untouched()
    run("H.choice=3; H.atMenu=function() H.guids[12]='replaced' end", True)
    assert h.shown is None
    untouched()
    for setup in (
        "H.guids[1]='changed'", "H.guids[2]='a'", "H.sel=2", "H.project='B'",
        "H.ps=5", "H.override=3", "H.tracks[1].I_AUTOMODE=4", "H.offline=true",
        "H.io={-1,4,2}", "H.io={}", "H.io={3,2,2}", "H.io={3,6,4}", "H.conf.container_count='2'",
        "H.conf.parallel='1'", "H.conf.parallel=nil", "H.conf.in_pin_3='Input 4'", "H.conf.in_pin_2='Main L'",
        "H.pins[3][1]=0", "H.pins[3][1]=5", "H.pins[4][1]=4", "H.pins[3][2]=1",
        "H.pins[4][3]=1", "H.pins[3][4]=nil", "H.pins[4][4]=-2147483648", "H.pins[2][3]=4", "H.out[1][1]=2",
        "H.pins[3][1],H.pins[4][1]=1,2", "H.pins[3][1],H.pins[4][1]=8,4",
        "H.tracks[1].I_NCHAN=128; H.pins[3]={0,0,1,0}; H.pins[4]={0,0,2,0}",
    ):
        run(setup)
        assert not h.prompt, (setup, h.menu)
        untouched()
    print("OK cancel, REAPER editor, local container buses, mono/multichannel receives and unsafe mappings")

    for phase in ("atMenu", "atMB"):
        for change in (
            "H.version=H.version+1", "H.project='B'", "H.sel=2", "H.tracks[1].ID='X'",
            "H.guids[1],H.guids[2]='b','a'", "H.tracks[1].I_NCHAN=4", "H.ps=5",
            "H.override=2", "H.offline=true", "H.pins[3][3]=1", "H.conf.in_pin_3='R'",
            "H.rcv[2][1]=5", "H.rcv[2][3]=6", "H.rcv[3][4]=1", "H.conf.parallel='1'",
        ):
            run(f"H.{phase}=function() {change} end")
            assert bool(h.prompt) == (phase == "atMB")
            untouched()
    for fault in ("partial", "throw", "silent", "blocked", "cache", "cache-throw", "stale", "coupled", "output", "main"):
        run(f'H.fault="{fault}"')
        assert h.starts == h.ends == 1
        if fault in ("blocked", "stale", "coupled", "output", "main"):
            assert work.msg == "CHECK FX PINS IN REAPER"
            if fault == "coupled":
                assert (h.pins[3][1], h.pins[4][1]) == (4, 32)
            if fault in ("output", "main"):
                assert (h.pins[3][1], h.pins[4][1]) == (4, 8)
        else:
            assert work.msg == "FX PINS RESTORED"
            assert (h.pins[3][1], h.pins[4][1]) == (4, 8)
    run("reaper.TrackFX_SetNamedConfigParm=nil")
    untouched()
    work.sampleIndexClose(work)
    print("OK project/selection revalidation, partial failure, exception, readback mismatch and rollback failure")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        exercise(Path(tmp))
