"""B2 true playback tests. Called by the owning gate's exclusive REAPER launcher."""
from array import array
import math
from pathlib import Path
import re
import shutil
from uuid import uuid4
import wave

import win32process

import check_compare_match_host as lab

ROOT = Path(__file__).resolve().parents[1]
SR = 48000

# Aggregate statistics only. Observe the master at unity. No writes to spl0/spl1.
OBSERVER = """desc:Marine B2 pass-through observer
options:gmem=IDENT
@init
ext_noinit=1;
@block
active=play_state&1; pos=play_position; frames=samplesblock;
n=0; sum=0; peak=0; onset=-1; tail=-1;
crossings=0; first=-1; last=-1;
@sample
v=abs(spl0);
peak=max(peak,v);
sum+=v*v;
v>0.015 ? (
  onset<0 ? onset=n;
  tail=n;
);
spl0>0 && prev<=0 ? (
  crossings+=1;
  last=n-spl0/(spl0-prev);
  crossings==1 ? first=last;
);
prev=spl0;
n+=1;
n==frames && active ? (
  seq=gmem[1]+1;
  dst=16+10*seq;
  gmem[dst]=pos; gmem[dst+1]=frames; gmem[dst+2]=peak;
  gmem[dst+3]=sqrt(sum/frames); gmem[dst+4]=onset; gmem[dst+5]=tail;
  gmem[dst+6]=crossings; gmem[dst+7]=first; gmem[dst+8]=last;
  gmem[dst+9]=srate; gmem[1]=seq;
);
"""

# key, source, strategy, old length/rate/offset/pitch/preserve, requested PITCH, source loop, MATCH
CASES = [
    ("neutral", "tone", "sync", 2, 1, 0, 0, 1, 1, 0, 1),
    ("up", "tone", "sync", 1.6, .625, .25, 12, 1, 1, 0, 1),
    ("down", "tone", "sync", 1.6, .625, .25, -12, 1, 1, 0, 0),
    ("oldRate", "tone", "sync", 1.6, .625, .25, 0, 0, 1, 0, 0),
    ("speed", "tone", "sync", 1.6, .625, .25, 0, 1, 0, 0, 1),
    ("upSpeed", "tone", "sync", 1.6, .625, .25, 12, 0, 0, 0, 0),
    ("downSpeed", "tone", "sync", 1.6, .625, .25, -12, 0, 0, 0, 0),
    ("unity", "tone", "sync", 1.6, 1.25, .25, 12, 1, 1, 0, 0),
    ("offReference", "tone", "sync", 2, 1, 0, 0, 1, 1, 0, 0),
    ("fastTake", "tone", "sync", 1.6, 2, .25, -12, 0, 1, 0, 0),
]
CONTROLS = [
    ("keep", "trans", "keep", 1.6, 1, .25, 12, 1, 1, 0, 1),
    ("trans", "trans", "transient", 1.6, 1, .25, 0, 1, 1, 0, 1),
]
ZONES = [
    ("noSourceLoop", "zones", "sync", 1.6, .625, .2, 0, 1, 1, 0, 1),
    ("secondPass", "zones", "sync", 1.6, .625, .2, 0, 1, 1, 1, 1),
    ("fastOriginal", "zones", "sync", 1.6, 2, .2, 0, 1, 1, 1, 1),
]


def signals(folder):
    pcm = {}
    # Independent, integer-period pulses and tones in source time.
    for name, segments in {
        "A": [(6000, 660, 7200)],
        "trans": [(500, 0, 0), (1500, 440, 3600)],
        "tone": [(500, 0, 0), (25, 440, 11200), (3475, 440, 3600)],
        "zones": [(400, 400, 3000), (400, 600, 7400), (400, 800, 4800)],
    }.items():
        x = array("h")
        for ms, hz, amp in segments:
            x.extend(round(amp*math.sin(math.tau*hz*i/SR)) for i in range(ms*48))
        with wave.open(str(folder/(name+".wav")), "wb") as f:
            f.setparams((1, 2, SR, 0, "NONE", ""))
            f.writeframes(x.tobytes())
        with wave.open(str(folder/(name+".wav")), "rb") as f:
            pcm[name] = array("h", f.readframes(f.getnframes()))
    return pcm


def run(exe, lock, launch, suite):
    cases = {"smoke": CASES[:2], "pitch": CASES, "zones": ZONES, "controls": CONTROLS,
             "tempo": [], "fault": []}[suite]
    profile = lab.make_profile(lab.BUILD/"reaper_marine_read.dll", exe, qa=True, tracks=0)
    folder = profile.parent
    ini, project = profile/"reaper.ini", folder/"lab.rpp"
    assert folder.parent == ROOT/"build" and folder.name.startswith("MCP-qa-")
    (profile/"UserPlugins/reaper_marine_read.dll").unlink()
    shutil.copy(ROOT/"src/canvas/reaper_marine_deck.dll", profile/"UserPlugins")
    pcm = signals(folder)
    tag = "B2"+uuid4().hex
    (profile/"Effects").mkdir(exist_ok=True)
    (profile/"Effects/B2Probe.jsfx").write_text(OBSERVER.replace("IDENT", tag), "ascii")
    project.write_text("""<REAPER_PROJECT 0.1 "7.86/x64" 0
  TEMPO 150 4 4
  SAMPLERATE 48000 1 0
  <TRACK
    NAME B2
    <ITEM
      POSITION 2
      LENGTH 1
      LOOP 0
      SEL 1
      FADEIN 1 0
      FADEOUT 1 0
      NAME "B2 custom"
      <SOURCE WAVE
        FILE "A.wav"
      >
    >
  >
  <TRACK
    NAME Neighbor
    <ITEM
      POSITION 15
      LENGTH 1
      SEL 0
      <SOURCE WAVE
        FILE "A.wav"
      >
    >
  >
>
""", "utf8")
    panel = ROOT/"src/panel"
    template = (ROOT/"tests/compare_match_host.lua").read_text("utf8")
    probe = (ROOT/"tests/compare_sync_host.lua").read_text("utf8")
    checks = (ROOT/f"tests/compare_sync_{suite}.lua").read_text("utf8") if not cases else ""
    probe = probe.replace("@CHECKS@", checks)
    inputs = ",\n".join('{"%s","%s","%s",%g,%g,%g,%g,%g,%g,%g,%g}' % c for c in cases)
    script = template.replace("@RESIZE@", probe.replace("@IDENT@", tag).replace("@INPUT@", inputs))
    script = script.replace("@ROOT@", folder.as_posix()).replace("@CASES@", "")
    for module in ("read_model", "sample_sync", "workflow", "samples", "compare"):
        script = script.replace("@"+module+"@", (panel/(module+".lua")).read_text("utf8"))
    (profile/"Scripts/__startup.lua").write_text(script, "utf8")
    with launch(lock, [exe, "-newinst", "-nosplash", "-cfgfile", ini, project], profile) as proc:
        hwnd, version, resource, config, rpp = lab.wait(proc, profile/"ready").splitlines()
        handle = re.search(r"[0-9A-Fa-f]+$", hwnd)
        assert handle and win32process.GetWindowThreadProcessId(int(handle[0], 16))[1] == proc.pid
        assert Path(resource).samefile(profile) and Path(config).samefile(ini)
        assert Path(rpp).samefile(project) and proc.poll() is None
        print(version, "PID", proc.pid, "verified HWND, resource, config, RPP", resource, config, rpp, flush=True)
        (profile/"go").touch()
        result = lab.wait(proc, profile/"done", timeout=220)
    print(result)
    assert "ERROR" not in result
    for name, before in pcm.items():
        with wave.open(str(folder/(name+".wav")), "rb") as f:
            assert before.tobytes() == f.readframes(f.getnframes())
    print("source PCM unchanged")
    if cases:
        check(result, pcm, cases)
    else:
        observed = [s for s in result.splitlines() if s.startswith("verdict ")]
        assert observed and all(s.endswith(" OK") for s in observed), observed


def passes(rows, key, label):
    """Validate coverage in frames. A missing block is never a silent block."""
    laps = [[]]
    for tag, k, stage, *values in rows:
        if (tag,k,stage) != ("block", key, label):
            continue
        block = tuple(map(float, values))
        assert block[-1] == SR
        if laps[-1]:
            prev = laps[-1][-1]
            if block[0]<prev[0]-.3:
                laps.append([])
            else:
                gap = (block[0]-prev[0])*SR-prev[1]
                assert abs(gap)<1, (key,label,"gap",gap)
        laps[-1].append(block)
    n = 2 if label in ("raw","match") else 1
    assert len(laps)>=n and all(l and abs(l[0][0])<1/SR for l in laps[:n]), (key,label,"missing")
    return laps[:n]


def gain(a,b,start,stop):
    """Same B, same lap, compare only complete overlapping blocks in the stable tone."""
    def index(blocks):
        return {(round(t*SR),n):rms for t,n,_,rms,*_ in blocks if start<=t and t+n/SR<=stop}
    x,y = index(a),index(b)
    assert x and x.keys()==y.keys() and len(x)>=6
    diffs = [20*math.log10(y[p]/x[p]) for p in x]
    total = 10*math.log10(sum(y[p]**2*p[1] for p in x)/sum(x[p]**2*p[1] for p in x))
    return len(x),min(diffs),max(diffs),total


def check(result, pcm, cases):
    rows = [line.split() for line in result.splitlines()]
    errors = []
    def expect(key, condition, what):
        if not condition:
            errors.append((key,what))
    for key, name, mode, length, rate0, offset, old_pitch, old_ppitch, preserve, loop, match in cases:
        before, trial, after, undo = [r[3:9] for r in rows if r[:2]==["read", key]]
        old = [offset,rate0,old_pitch,old_ppitch,length]
        assert before==trial==undo and before[0]=="A.wav" and list(map(float,before[1:]))==old
        duration = len(pcm[name])/SR
        rate = 150/120 if mode=="sync" else rate0
        first_b = offset
        if mode=="transient":
            # The generated 660 and 440 Hz sines cross -40 dBFS on different
            # frames. Derive both crossings from the actual integer WAV data.
            a = next(i for i in range(round(offset*SR),round((offset+length*rate0)*SR))
                     if abs(pcm["A"][i]) >= 327.68)
            b = next(i for i, v in enumerate(pcm[name]) if abs(v) >= 327.68)
            first_b = b/SR - (a/SR-offset)
        seconds = (duration-first_b)/rate if mode=="sync" else length
        pitch = 0 if mode=="sync" else old_pitch
        target = [first_b,rate,pitch,preserve,seconds]
        plan = next(r[2:] for r in rows if r[:2]==["plan",key])
        print("oracle",key,"original",old,"expected",target,"plan",plan,"after",after)
        expect(key,after[0]==name+".wav" and list(map(float,after[1:]))==target,"host fields")
        expect(key,plan[0]==mode and list(map(float,plan[1:5]))==[first_b,rate,preserve,seconds],"plan")
        if mode=="sync":
            expect(key,float(plan[5])==seconds and plan[-1].endswith(f"_{seconds:.2f}S"),"effective")
        expect_hz = 440*(1 if preserve else rate)*2**(pitch/12)
        stages = ["raw","apply"]+(["match"] if match else [])+(["linear"] if name=="zones" else [])
        audio = {label:passes(rows,key,label) for label in stages}
        if match:
            common = min(length,(len(pcm["A"])/SR-offset)/rate0,(duration-first_b)/rate)
            wa = (round(offset*1000),round(common*rate0*1000))
            wb = (round(first_b*1000),round(common*rate*1000))
            if mode=="transient":
                # MATCH reads only whole milliseconds inside the microsecond
                # Trial mapping. Recompute this independently of plan/APPLY.
                live = offset + round((first_b-offset)*1e6)/1e6
                common = min(length,(len(pcm["A"])/SR-offset)/rate0,(duration-live)/rate)
                wa = (round(offset*1000),math.floor(common*rate0*1000))
                start = math.ceil(live*1000)
                wb = (start,math.floor((live+common*rate)*1000+1e-7)-start)
                common = math.floor(common*1000)/1000
            ar,br = lab.rms(pcm["A"],wa),lab.rms(pcm[name],wb)
            want = max(-48,min(12,ar-br))
            a,b,g,actual,trim,window,calls = next(r[2:] for r in rows if r[:2]==["match",key])
            print("independent",key,"A",wa,ar,"B",wb,br,"gain",want,"observed",actual,"calls",calls)
            expect(key,tuple(map(int,calls.split(",")))==wa+wb and float(window)==round(common*1000),"read window")
            expect(key,abs(float(a)-ar)<.02 and abs(float(b)-br)<.02,"source RMS")
            expect(key,all(abs(float(t)-want)<=.1 for t in (g,actual,trim)),"trim")
            for lap,(raw,on) in enumerate(zip(audio["raw"],audio["match"]),1):
                start,stop = (.21,.425) if name=="zones" else (.65,1.4)
                pairs,*ratios = gain(raw,on,start,stop)
                print("paired",key,lap,"blocks",pairs,"min/max/total",*ratios,"expected",want)
                expect(key,all(abs(v-want)<=.1 for v in ratios),("heard trim",lap))
        if name=="zones":
            check_zones(key,audio,errors)
            continue
        for label,laps in audio.items():
            for lap,blocks in enumerate(laps,1):
                hz = [(b[6]-1)*SR/(b[8]-b[7]) for b in blocks if .65<b[0]<1.4 and b[6]>=2]
                assert len(hz)>=10, (key,label,"missing frequency samples")
                center = sorted(hz)[len(hz)//2]
                first = min(b[0]+b[4]/SR for b in blocks if b[4]>=0)
                last = max(b[0]+(b[5]+1)/SR for b in blocks if b[5]>=0)
                attack = (.5-first_b)/rate
                end = min(seconds if label=="apply" else length,(duration-first_b)/rate)
                print("heard",key,label,lap,"Hz",center,"expected",expect_hz,"first",first,
                      "end",last,"duration",last-first,"expected",attack,end,end-attack)
                # Two cascaded pitch stages can spread the pulse by up to
                # two 1024-frame blocks. End gating is one block or less.
                expect(key,abs(center-expect_hz)<=2,(label,lap,"pitch"))
                expect(key,abs(first-attack)<=2048/SR,(label,lap,"attack"))
                expect(key,abs(last-end)<=1024/SR,(label,lap,"end"))
                expect(key,abs(last-first-end+attack)<=3072/SR,(label,lap,"duration"))
    if any(c[0]=="offReference" for c in cases):
        pairs,*delta = gain(passes(rows,"neutral","apply")[0],passes(rows,"offReference","apply")[0],.65,1.4)
        print("MATCH off vs on after APPLY",pairs,*delta)
        expect("offReference",all(abs(d)<=.1 for d in delta),"persistent trim")
    assert not errors,errors


def check_zones(key,audio,errors):
    for label,laps in audio.items():
        for lap,blocks in enumerate(laps,1):
            for left,right,frequency in [(.04,.125,400),(.20,.43,600),(.52,.61,800),(.68,.765,800),
                                         (.84,1.07,400),(1.18,1.40,600),(1.48,1.57,800)]:
                if left>.8 and label=="apply":
                    break
                band=[b for b in blocks if left <= b[0] and b[0]+b[1]/SR <= right]
                assert len(band)>=2, (key,label,"missing",left)
                if left>.8 and key=="noSourceLoop":
                    frequency=0
                hz=[(b[6]-1)*SR/(b[8]-b[7]) for b in band if b[6]>=2 and b[3]>.02]
                peak=max(b[2] for b in band)
                center=sorted(hz)[len(hz)//2] if hz else None
                print("zones",key,label,lap,left,right,"Hz",center,"expected",frequency,"peak",peak)
                if (frequency==0 and peak>.01) or (frequency and (len(hz)!=len(band) or abs(center-frequency)>4)):
                    errors.append((key,label,lap,left,center,frequency))
            first=min(b[0]+b[4]/SR for b in blocks if b[4]>=0)
            last=max(b[0]+(b[5]+1)/SR for b in blocks if b[5]>=0)
            end=.8 if label=="apply" or key=="noSourceLoop" else 1.6
            print("edges",key,label,lap,first,last,last-first,"expected",0,end)
            if first>1024/SR or abs(last-end)>1024/SR:
                errors.append((key,label,lap,"bounds",first,last))
