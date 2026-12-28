"""Windows-only offline checks. --timing is optional and reserved for a serialized lab run."""
import argparse
import ctypes
from hashlib import sha256
from pathlib import Path
import re
import runpy
import shutil
import struct
import tempfile

ROOT = Path(__file__).resolve().parents[1]
# Compile the real extension in a disposable tree, with a test-only caller in
# that translation unit. Exercise invokeLua, its guards and registration. No DAW.
DRIVER = r"""
static std::string testPath;
static void (*checkSamples)();
extern "C" __declspec(dllexport) void moveProject(const char *p){testPath=p;}
extern "C" __declspec(dllexport) void expireClips(){sample::invocation->clipRemaining={};}
// Only inspect candidates. This driver has no window and cannot select one.
extern "C" __declspec(dllexport) int directory(const char *p){
    auto name=wide(p);
    sample::Folder checked;
    return sample::validFolder(name) && sample::folder(name,checked);
}
extern "C" __declspec(dllexport) const char *probe(const char *file){
    for(auto &api:apis)if(!strcmp(api.key,"APIvararg_MarineRead_Sample")){
        void *arg=(void*)file;
        return (const char*)((void*(*)(void**,int))api.value)(&arg,1);
    }
    return "MISSING_API";
}
extern "C" __declspec(dllexport) int simulate(const char *rpp,const char *cmd,void (*test)()){
    uiThread=GetCurrentThreadId();
    bound=&testPath;stale=false;testPath=rpp;
    stopEvent=CreateEventW(nullptr,TRUE,FALSE,nullptr);
    project=[](int i,char *out,int len)->void*{
        if(out && len>0)std::snprintf(out,len,"%s",testPath.c_str());
        return i==-1 ? bound : nullptr;
    };
    entryPath=L".";
    checkSamples=test;
    execute=[](int,int){
        if(strcmp(probe("a.wav"),"ERR SAMPLE_UNAVAILABLE") || !*claim())return;
        checkSamples();
        reply("ok");
        if(strcmp(probe("a.wav"),"ERR SAMPLE_UNAVAILABLE"))actionReply.clear();
    };
    bool ok=invokeLua(cmd)=="ok";
    CloseHandle(stopEvent);stopEvent=nullptr;
    return ok && !strcmp(probe("a.wav"),"ERR SAMPLE_UNAVAILABLE");
}
"""


def build(root):
    for name in ["src/mcp/build_lab.py", "src/mcp/host_win.cpp", "src/theme/pxfont.py", "src/theme/stage_art.py",
                 "src/panel/read_model.lua", "src/panel/fx_rack/engine.lua",
                 *(p.relative_to(ROOT) for p in (ROOT / "src/mcp").glob("*.inc"))]:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, root / name)
    with (root / "src/mcp/host_win.cpp").open("a", encoding="utf8") as out:
        out.write(DRIVER)
    return runpy.run_path(str(root / "src/mcp/build_lab.py"))["compile_host"]()


def chunk(tag, data):
    return tag + struct.pack("<I", len(data)) + data + bytes(len(data) % 2)


def riff(body):
    return b"RIFF" + struct.pack("<I", len(body)+4) + b"WAVE" + body


def wav(kind=1, bits=16, channels=2, frames=12000, rate=48000, extra=b"", ext=False):
    stride = channels * (bits // 8)
    fmt = struct.pack("<HHIIHH", 65534 if ext else kind, channels, rate, rate*stride, stride, bits)
    if ext:
        fmt += struct.pack("<HHII", 22, bits, 4 if channels == 1 else 3, kind)
        fmt += bytes.fromhex("00001000800000aa00389b71")
    return riff(chunk(b"fmt ", fmt) + extra + chunk(b"data", bytes(frames*stride)))


def exercise(lib, root, timing):
    import _winapi
    callback = ctypes.CFUNCTYPE(None)
    lib.simulate.argtypes = [ctypes.c_char_p, ctypes.c_char_p, callback]
    lib.probe.argtypes = lib.moveProject.argtypes = [ctypes.c_char_p]
    lib.directory.argtypes = [ctypes.c_char_p]
    lib.probe.restype = ctypes.c_char_p
    media = root / "合成工程" / "Media"
    media.mkdir(parents=True)
    project = media.parent / "测试.rpp"
    project.write_bytes(b'<REAPER_PROJECT 0.1 "7.86/x64" 0\n>\n')
    sample = media / "a.wav"
    first = wav()
    sample.write_bytes(first)

    def probe(name="a.wav"):
        return lib.probe(name.encode()).decode("ascii")

    def run(fn=probe, cmd="fx", rpp=project):
        # ctypes callbacks cannot propagate Python exceptions through C++.
        results = []
        @callback
        def invoke():
            try:
                results.append(fn())
            except BaseException as exc:
                results.append(exc)
        assert lib.simulate(str(rpp).encode(), (cmd+" fixture").encode(), invoke), "Action guard or registration"
        assert len(results) == 1
        if isinstance(results[0], BaseException):
            raise results[0]
        return results[0]

    def verify(value, blob, channels=2, rate=48000, frames=12000):
        fields = value.split(" ")
        assert fields[:2] == ["OK", sha256(blob).hexdigest()], value
        assert re.fullmatch("[0-9a-f]{64}", fields[2]), value
        assert fields[3:] == list(map(str, (len(blob), channels, rate, frames))), value
        return fields[2]

    def locked(op):
        try:
            op()
        except PermissionError:
            return
        raise AssertionError("Sample or parent escaped the action's read guard")

    assert run(rpp="") == "ERR SAVE_PROJECT_FIRST"
    assert run(rpp="test.rpp") == "ERR SAMPLE_UNSAFE"
    kit = media.parent / "Kit"
    (kit / "甲 组").mkdir(parents=True)
    (kit / "a.wav").write_bytes(first)
    link_to_kit = media.parent / "alias-kit"
    _winapi.CreateJunction(str(kit), str(link_to_kit))
    try:
        def check_folders():
            for name in ("Kit", "Kit/甲 组"):
                assert lib.directory(name.encode()) == 1
            for name in ("", ".", "..", "../Kit", str(kit), "Kit/../Kit", "Kit/", "Kit//甲 组",
                         "Media", "mEDiA", "Media/Kit", "alias-kit", "alias-kit/甲 组", "Kit/a.wav"):
                assert lib.directory(name.encode()) == 0
            for suffix in ("a.wav", "none.wav"):
                assert probe("sr_"+"a"*32+"|"+suffix) == "ERR SAMPLE_ROOT_UNAVAILABLE"
            assert probe("?") == probe("!") == "ERR SAMPLE_ROOT_UNAVAILABLE"
        run(check_folders)
        assert run(lambda: probe("?"), cmd="project") == "ERR SAMPLE_ROOT_UNAVAILABLE"
    finally:
        link_to_kit.rmdir()
    print("Local folder checks alone never enable a root or reveal a file")
    for cmd in ("project", "tracks", "routes", "measure", "begin", "trial", "choose", "fx_extra"):
        assert run(cmd=cmd) == "ERR SAMPLE_UNAVAILABLE"
    for cmd in ("fx", "preview", "batch", "prepare", "verify", "commit"):
        verify(run(cmd=cmd), first)
    def switch():
        probe()
        lib.moveProject(str(root / "other.rpp").encode())
        return probe()
    assert run(switch) == "ERR PROJECT_CHANGED"
    invalid = ["", ".wav", "x.WAV", "é.wav", "CON.wav", "lpt1.wav", "Aux.wav", "com0.wav", "x."*3+"wav",
               "a.wav:stream", "C:/x.wav", "../x.wav", r"sub\x.wav", "a .wav", "x"*81+".wav"]
    assert run(lambda: [probe(s) for s in invalid]) == ["ERR INVALID_MEDIA_NAME"]*len(invalid)
    longest = "A_9-"*20+".wav"
    (media / longest).write_bytes(first)
    verify(run(lambda: probe(longest)), first)
    assert run(lambda: probe("missing.wav")) == "ERR SAMPLE_MISSING"
    print("Action binding, phase, name guards and Unicode project OK")

    def pinned():
        value = probe()
        verify(value, first)
        assert sample.read_bytes() == first
        locked(lambda: sample.open("r+b"))
        for path in (sample, media, project, media.parent):
            locked(lambda: path.rename(path.with_name("moved")))
        assert probe() == value
        return value
    original = verify(run(pinned), first)
    pos = 44+6000*4+2
    second = first[:pos]+b"\x41"+first[pos+1:]
    assert first[:4096] == second[:4096] and first[-4096:] == second[-4096:]
    sample.write_bytes(second)
    middle = verify(run(), second)
    assert original == middle
    replacement = media / "copy.wav"
    replacement.write_bytes(second)
    replacement.replace(sample)
    assert verify(run(), second) != middle
    with sample.open("r+b"):
        assert run() == "ERR SAMPLE_UNREADABLE"
    link = media / "other.wav"
    def new_link():
        verify(probe(), second)
        try:
            link.hardlink_to(sample)
        except PermissionError:
            print("New link blocked during Action")
        else:
            assert probe() == "ERR SAMPLE_UNSAFE"
            print("New link detected before reuse")
    run(new_link)
    link.unlink(missing_ok=True)
    link.hardlink_to(sample)
    assert run() == "ERR SAMPLE_UNSAFE"
    link.unlink()
    link.mkdir()
    assert run(lambda: probe("other.wav")) == "ERR SAMPLE_UNSAFE"
    link.rmdir()
    try:
        link.symlink_to(sample)
    except OSError as exc:
        if exc.winerror != 1314:
            raise
        print("No symlink privilege, file symlink not tested")
    else:
        assert run(lambda: probe("other.wav")) == "ERR SAMPLE_UNSAFE"
        link.unlink()
    outside = root / "secondary"
    media.rename(outside)
    _winapi.CreateJunction(str(outside), str(media))
    try:
        assert run() == "ERR SAMPLE_UNSAFE"
    finally:
        media.rmdir()
        outside.rename(media)
    alias = root / "alias"
    _winapi.CreateJunction(str(project.parent), str(alias))
    try:
        assert run(rpp=alias / project.name) == "ERR SAMPLE_UNSAFE"
    finally:
        alias.rmdir()
    print("Read-sharing, write/delete exclusion, hard links, junctions, right-channel edit, replacement OK")

    names = ["Kick.wav", "底鼓 01.wav", "Drums/Kick.wav", "Drums/底鼓 01.wav",
             "鼓组/底鼓/底鼓 01.wav", "KitA/Kick.wav", "KitB/Kick.wav", "鼓 组/Room 02/C#4 (短) [02]+.wav",
             "a/"*8+"鼓"*78+"01.wav"]
    blobs = [first]*len(names)
    blobs[6] = second
    for n, data in zip(names, blobs, strict=True):
        (media/n).parent.mkdir(parents=True, exist_ok=True)
        (media/n).write_bytes(data)

    def nested():
        values = [probe(n) for n in names]
        for v, b in zip(values, blobs, strict=True):
            verify(v, b)
        for p in (media/"鼓组", media/"鼓组/底鼓", media/names[4]):
            locked(lambda: p.rename(p.with_name("moved")))
        assert probe(names[5]) == values[5]
        return values
    before = run(nested)
    tokens = [verify(v, b) for v, b in zip(before, blobs, strict=True)]
    assert len(set(tokens)) == len(names)
    # Only a timeline request can ask for a held Media clip. Its proof and
    # content agree with the independent sampler check for the same object.
    def clips():
        values = [probe("|"+name) for name in names]
        for v, token, blob in zip(values, tokens, blobs, strict=True):
            assert v == f"CLIP {sha256(blob).hexdigest()} {token} {len(blob)}", v
        locked(lambda: (media/names[4]).write_bytes(first))
        assert probe("|"+names[4]) == values[4]
    for op in ("batch", "prepare", "verify proof", "commit proof"):
        run(clips, op+" w,")
    assert not run(lambda: probe("|"+names[4])).startswith("CLIP ")
    def expired():
        prior = probe("|"+names[0])
        lib.expireClips()
        assert probe("|"+names[1]) == "ERR MEDIA_SCAN_LIMIT"
        assert probe("|"+names[0]) == prior and probe(names[1]) == before[1]
    run(expired, "batch w,")
    assert run(lambda: [probe(n) for n in reversed(names)]) == before[::-1]
    deep = media/names[4]
    old = deep.parent.with_name("previous")
    inode = deep.stat().st_ino
    deep.parent.rename(old)
    deep.parent.mkdir()
    (old/deep.name).rename(deep)
    assert deep.stat().st_ino == inode
    assert verify(run(lambda: probe(names[4])), first) != tokens[4]
    assert run(lambda: probe(names[5])) == before[5]
    assert run(lambda: probe("KitC/Kick.wav")) == "ERR SAMPLE_MISSING"
    with deep.open("r+b"):
        assert run(lambda: probe(names[4])) == "ERR SAMPLE_UNREADABLE"
    alias = media/"鼓组"/"redirect"
    _winapi.CreateJunction(str(media/"KitB"), str(alias))
    try:
        assert run(lambda: probe("鼓组/redirect/Kick.wav")) == "ERR SAMPLE_UNSAFE"
        assert run(lambda: probe("|鼓组/redirect/Kick.wav"), "batch w,") == "ERR SAMPLE_UNSAFE"
    finally:
        alias.rmdir()
    file_alias = media/"KitA/alias.wav"
    file_alias.hardlink_to(deep)
    assert run(lambda: probe("KitA/alias.wav")) == "ERR SAMPLE_UNSAFE"
    assert run(lambda: probe("|KitA/alias.wav"), "batch w,") == "ERR SAMPLE_UNSAFE"
    file_alias.unlink()
    invalid = ["../Kick.wav", "KitA/../Kick.wav", "/KitA/Kick.wav", "KitA//Kick.wav", "KitA/./Kick.wav",
               "KitA/ 来.wav", "鼓 /a.wav", "AUX/Kick.wav", "Drums/Com1.wav", "鼓组/鼓\u202e.wav",
               "a/"*9+"b.wav", "鼓"*81+"/A.wav", "aa/"+"a/"*7+"鼓"*78+"01.wav", "A/b.wav:tag"]
    assert run(lambda: [probe(n) for n in invalid]) == ["ERR INVALID_MEDIA_NAME"]*len(invalid)
    refused = invalid + ["sr_"+"a"*32+"|Kick.wav", "?", "!", "|Kick.wav"]
    assert run(lambda: [probe("|"+n) for n in refused], "batch w,") == ["ERR INVALID_MEDIA_NAME"]*len(refused)
    assert run(lambda: lib.probe(b"KitA/\xff.wav")) == b"ERR INVALID_MEDIA_NAME"
    print("Nested WAVs, distinct parents and objects, full content, exact limits and per-directory guards OK")

    for ext in (False, True):
        for channels in (1, 2):
            for kind, bits in ((1, 16), (1, 24), (1, 32), (3, 32)):
                data = wav(kind, bits, channels, 17, 44100, chunk(b"JUNK", b"abc"), ext)
                sample.write_bytes(data)
                verify(run(), data, channels, 44100, 17)
    fact = chunk(b"fact", struct.pack("<I", 12000))
    f32 = wav(3, 32, extra=fact)
    sample.write_bytes(f32)
    verify(run(), f32)
    trailing = riff(first[12:]+chunk(b"JUNK", b"x"*65537))
    sample.write_bytes(trailing)
    verify(run(), trailing)
    ext = wav(ext=True)
    bad = [first[:-1], first+b"x", b"RIFX"+first[4:], wav(1, 8), wav(2, 16), wav(3, 16),
           wav(channels=3), wav(rate=0), wav(frames=0), first[:28]+bytes(4)+first[32:],
           first[:32]+bytes(2)+first[34:], riff(first[12:36]+chunk(b"data", b"x")),
           riff(first[12:]+first[36:]), riff(first[12:36]+first[12:]),
           riff(first[36:]+first[12:36]), first[:40]+b"\xff"*4+first[44:],
           f32[:-4]+struct.pack("<f", float("nan")), f32[:-4]+struct.pack("<f", float("inf")),
           wav(extra=chunk(b"fact", struct.pack("<I", 42))), ext[:44]+b"\x02"+ext[45:],
           ext[:40]+struct.pack("<I", 4)+ext[44:]]
    for i, data in enumerate(bad):
        sample.write_bytes(data)
        value = run()
        assert value == "ERR INVALID_WAV", (i, value)
    for count in (1024, 1025):
        data = wav(extra=chunk(b"JUNK", b"")*(count-2))
        sample.write_bytes(data)
        if count == 1024:
            verify(run(), data)
        else:
            assert run() == "ERR SAMPLE_LIMIT"
    print("WAV format/geometry: 18 valid and", len(bad), "invalid, 1024-chunk bound OK")

    def series(names):
        if timing:
            from time import perf_counter
            start = perf_counter()
        values = [probe(n) for n in names]
        if timing:
            print("calls", len(names), "native plus Python loop ms", round(1000*(perf_counter()-start), 3))
        return values
    names = [f"slot{i}.wav" for i in range(129)]
    for name in names:
        (media / name).write_bytes(first)
    values = run(lambda: series(names + [names[0]]))
    for value in values[:128]:
        verify(value, first)
    assert values[128] == "ERR SAMPLE_LIMIT" and values[-1] == values[0]
    frames = ((16 << 20)-44)//4
    maximum = wav(frames=frames)
    sample.write_bytes(maximum)
    other = media / "b.wav"
    other.write_bytes(maximum)
    values = run(lambda: series(["a.wav"]*101 + ["b.wav", names[0], "a.wav"]))
    assert values[:101] == [values[0]]*101 and values[-1] == values[0]
    verify(values[0], maximum, frames=frames)
    verify(values[101], maximum, frames=frames)
    assert values[102] == "ERR SAMPLE_LIMIT"
    if (media / "A.wav").exists():
        values = run(lambda: series(["a.wav", "A.wav", "b.wav"]))
        assert values[0] == values[1]
        verify(values[2], maximum, frames=frames)
        print("Alias charged once by physical ID")
    sample.write_bytes(wav(frames=frames+1))
    assert run() == "ERR SAMPLE_LIMIT"
    # The insert budget is time-based. Repeated clips reuse a held file, and
    # a preceding clip can never turn a large or unusual WAV into a valid slot.
    for size in ([17, 64, 256] if timing else [17]):
        data = wav(frames=(size << 18)-11)
        sample.write_bytes(data)
        group = ["|a.wav"]*32+["a.wav"]
        if timing:
            print("Timeline clip MiB", size)
        values = run(lambda: series(group), "commit proof w,")
        assert values[:32] == [values[0]]*32 and values[32] == "ERR SAMPLE_LIMIT"
        if timing and values[0] == "ERR MEDIA_SCAN_LIMIT":
            print("Time budget reached")
            continue
        assert values[0].split()[:2] == ["CLIP", sha256(data).hexdigest()], values[0]
        with sample.open("r+b") as f:
            f.seek(len(data)//2)
            f.write(b"\x01")
        after = run(lambda: probe("|a.wav"), "batch w,")
        if timing and after == "ERR MEDIA_SCAN_LIMIT":
            print("Time budget reached on second read")
            continue
        assert after.split()[2] == values[0].split()[2] and after.split()[1] != values[0].split()[1]
    sample.write_bytes(wav(1, 8))
    clip, slot = run(lambda: series(["|a.wav", "a.wav"]), "prepare w,")
    assert clip.startswith("CLIP ") and slot == "ERR INVALID_WAV"
    sample.write_bytes(b"not WAV"*20)
    assert run(lambda: probe("|a.wav"), "batch w,") == "ERR INVALID_WAV"
    print("Timeline identity, full middle-byte check, large clips, repeat and separate slot policy OK")
    if timing:
        sample.write_bytes(maximum)
        for group in [["a.wav"], ["a.wav"]*101, ["a.wav", "b.wav"], names[:101], names[:128]]:
            print("bytes per distinct file", (media / group[0]).stat().st_size, "distinct", len(set(group)))
            for _ in range(3):
                assert all(v.startswith("OK ") for v in run(lambda: series(group)))
    print("128-file guard, 16 MiB/file, 32 MiB/action and 101 references OK")


if __name__ == "__main__":
    import _ctypes
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timing", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="MarineSample-") as temp:
        root = Path(temp)
        library = ctypes.CDLL(str(build(root)))
        try:
            exercise(library, root, args.timing)
        finally:
            _ctypes.FreeLibrary(library._handle)
