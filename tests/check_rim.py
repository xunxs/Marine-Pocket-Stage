"""Compare every pixel of the 2px bezel while retaining time-based art."""
from pathlib import Path
import sys
import gfx_preview as gfx
base=gfx.MOCK_LUA
def check(path,night,dock):
    theme='MarinePocketStage'+('_Night' if night else '')+'.ReaperThemeZip'
    gfx.MOCK_LUA=base+'\nfunction reaper.GetLastColorThemeFile() return "'+theme+'" end\n'
    p=gfx.PanelPreview(str(path),scale=1,dock_size=(926,260) if dock else None,auto_dock=False)
    x,y,w,h=(27,47,170,170) if dock else (25,85,220,232)
    rims=set();poses=set();badges=set()
    still=set();clock=set()
    regions=([(672,32,916,75),(220,120,444,165),(560,122,666,162),(0,2,926,25),
              (675,143,687,148),(180,217,197,225)] if dock else
             [(270,250,640,290),(264,190,646,237),(0,2,660,26),(268,166,277,176),(220,305,240,311)])
    for i in range(25):
        p.set_state(ps=1 if i<21 else (2 if i<23 else 0),pos=60+i*.109,bpm=125,pkL=.3,pkR=.2,acc_amp=.5,tname='MARINE')
        p.step(.109)
        assert not p.H.err and not p.rt.globals()['__mv_err'],(p.H.err,p.rt.globals()['__mv_err'])
        assert p.img.size==((926,260) if dock else (660,462)),p.img.size
        rims.add(tuple(p.img.crop(rect).tobytes() for rect in [
            (x,y,x+w,y+2),(x,y+h-2,x+w,y+h),(x,y,x+2,y+h),(x+w-2,y,x+w,y+h)]))
        if i<21:
            still.add(tuple(p.img.crop(r).tobytes() for r in regions))
            clock.add(p.img.crop((235,50,352,75) if dock else (278,72,380,98)).tobytes())
        if night and dock:
            badges.add(p.img.crop((833,42,911,66)).tobytes())
            # The LCD texture must show through between each wing and the heart.
            for xx in (859,860,861,883,884,885):
                assert p.img.getpixel((xx,55))==p.img.getpixel((830,55))
            assert set(p.img.crop((865,48,880,54)).get_flattened_data())=={(149,137,172)}
        poses.add(p.img.crop((x+8,y+8,x+150,y+150)).tobytes())
    print(theme,p.img.size,'rim states:',len(rims),'poses:',len(poses),flush=True)
    assert len(still)==1 and len(clock)>3,(len(still),len(clock))
    assert len(badges)<=1
    assert len(rims)==1 and len(poses)>=10
if __name__=='__main__':
    panel=Path(sys.argv[1]) / "Profile/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua"
    for dock in (True,False):
        for night in (False,True):
            check(panel,night,dock)
