"""Run the assembled planner and worker against synthetic files and a Lua host."""
import json
import math
from pathlib import Path
import struct
import sys

from lupa import LuaRuntime

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src/mcp"))
from build_lab import assembled_actions

ROOT = b"Q:/MarineMCP/Render-0123/"
STAGE = ROOT + b"stems/"
KEY = b"0" * 32 + b" 0 "
RECORD = struct.Struct("<IIIddQ")
TRACKS = [8, 3, 6, 2, 7, 1, 4, 5]


def checksum(body):
    h = 5381
    for value, in struct.iter_unpack("<Q", body + bytes(-len(body) % 8)):
        h = ((h * 33) ^ value) & ((1 << 64) - 1)
    return h


def chunk(tag, data):
    return tag + struct.pack("<I", len(data)) + data + bytes(len(data) % 2)


def riff(*chunks):
    return chunk(b"RIFF", b"WAVE" + b"".join(chunks))


FMT = chunk(b"fmt ", struct.pack("<HHIIHH", 3, 2, 48000, 384000, 8, 32))


def bext(start):
    return chunk(b"bext", bytes(338) + struct.pack("<Q", start) + bytes(256))


def samples(number, frames):
    if number == 7:
        return bytes(8 * frames)
    return (struct.pack("<ff", (number+1) / 8, -.25) + bytes(8 * (frames-2))
            + struct.pack("<ff", 0, -(number+1) / 16))


def wave(number, start, frames):
    return riff(FMT, bext(start), chunk(b"junk", b"X" * number),
                chunk(b"data", samples(number, frames)), chunk(b"LIST", b"abc"))


def metrics(number, frames):
    data = [v for v, in struct.iter_unpack("<f", samples(number, frames))]
    return max(map(abs, data)), math.sqrt(math.fsum(v*v for v in data) / len(data))


def path(number, folder=STAGE):
    return folder + b"round0_%02d.wav" % number


def ref(number):
    return f"t_{'0'*12}_{200000000+number:032X}" if number else "-"


def operation(numbers, position, start, duration):
    targets = ",".join(f"s{i},{position if i else 'master'},{ref(i)}" for i in numbers)
    return f"y,stems,{start},{duration},{targets}".encode()


class Model:
    def __init__(self):
        self.lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        self.lua.execute((HERE / "fx_budget_model.lua").read_bytes())
        self.lua.execute((HERE / "check_mcp_stems_worker.lua").read_bytes())
        scripts = assembled_actions()
        self.read = self.lua.compile(scripts["Read.lua"].encode())
        self.worker = self.lua.compile(scripts["Render.lua"].encode())
        self.env = self.lua.globals()

    def prepare(self, op, *, nodes=4, phase=b"commit"):
        e = self.env
        e.reset(nodes)
        e.request = KEY + b"prepare " + op
        self.read()
        assert b"\n" in e.reply, (op[:20], json.loads(e.reply).get("error"))
        proof, raw, _ = e.reply.split(b"\n", 2)
        assert json.loads(raw)["state"] == "previewed"
        e.request = KEY + phase + b" " + proof + b" " + op
        e.copy = True
        return e

    def run(self):
        self.worker()
        e = self.env
        e.poll()
        assert e.largest <= 65536
        return e.files[ROOT+b"0.ready"]


def legacy(model):
    for position, number, mode, audition in [
        ("master", 0, 0, False), ("post_fx", 2, 8195, False),
        ("post_fader", 3, 3, False), ("master", 0, 0, True),
    ]:
        op = (b"q,0,60,0,125,20 r,master,-,25,0" if audition
              else f"y,render,Old,{position},{ref(number)},125,20".encode())
        e = model.prepare(op, phase=b"begin" if audition else b"commit")
        e.planned = path(number, ROOT)
        lead, length = (1200 if audition else 0), 960
        pcm = samples(number, length + lead)
        body = riff(FMT, chunk(b"data", pcm))
        e.generated[e.planned] = body
        actual = model.run()
        assert e.commands == 1 and e.config.RENDER_SETTINGS == mode
        if audition:
            assert actual == pcm[lead*8:] and e.files[e.planned] is None
        else:
            assert actual == b"levels" + struct.pack("<dd", *metrics(number, length))
            assert e.files[ROOT+b"output.wav"] == body
    print("旧主控、效果后、推子后各 22 字节电平回执、试听提前 25 ms 后只交 20 ms PCM 通过")


def success(model, numbers, mode, start=137, duration=251):
    e = model.prepare(operation(numbers, "post_fx" if mode == 8195 else "post_fader", start, duration),
                      nodes=513)
    e.planned = b";".join(map(path, sorted(numbers))).replace(b"/", b"\\")
    for number in numbers:
        e.generated[path(number)] = wave(number, start*48, duration*48)
    actual = model.run()
    assert actual.startswith(b"stems") and len(actual) == 5 + len(numbers)*RECORD.size, actual[:40]
    assert e.commands == 1 and e.moved == len(numbers)
    assert e.visited == 513 and e.pins == 1026
    c = e.config
    assert c.RENDER_SETTINGS == mode and c.RENDER_FILE == c.RENDER_EXTRAFILEDIR == STAGE
    assert c.RENDER_PATTERN == b"round0_$tracknumber" and c.RENDER_FORMAT2 == b""
    assert c.RENDER_SRATE == 48000 and c.RENDER_CHANNELS == 2 and c.RENDER_FORMAT == b"ZXZhdyAAAQ=="
    assert c.RENDER_STARTPOS == start/1000 and c.RENDER_ENDPOS == (start+duration)/1000 + 1e-9
    assert c.RENDER_TAILFLAG == c.RENDER_NORMALIZE == c.RENDER_ADDTOPROJ == 0
    assert [i for i in range(1, 9) if e.selected[i]] == sorted(set(numbers)-{0})
    for index, row in enumerate(RECORD.iter_unpack(actual[5:]), 1):
        number, first, frames, peak, rms, h = row
        assert (number, first, frames) == (numbers[index-1], start*48, duration*48)
        output = e.files[ROOT + b"output%d.wav" % index]
        assert output == e.generated[path(number)] and e.files[path(number)] is None
        assert (peak, rms) == metrics(number, frames) and h == checksum(output)
    print(f"模式 {mode} 请求顺序 {numbers} 首帧 {start*48} 长度 {duration*48} "
          f"命令 {e.commands} FX {e.visited} 两遍引脚读 {e.pins} 就绪字节 {len(actual)}")


def faults(model):
    op = operation([3, 2], "post_fader", 0, 20)
    for label, changed, code in [
        ("单独主控", operation([0], "post_fader", 0, 20), "BAD_RENDER_TARGET"),
        ("效果后与主控", operation([2, 0], "post_fx", 0, 20), "POST_FX_WITH_MASTER"),
        ("混合取点", op.replace(b"post_fader", b"post_fx", 1), "MIXED_RENDER_POSITIONS"),
        ("大小写重名", op.replace(b"s3", b"S2"), "DUPLICATE_OUTPUT"),
        ("重复引用", op.replace(ref(3).encode(), ref(2).encode()), "DUPLICATE_RENDER_TARGET"),
        ("偷换引用", op.replace(ref(3).encode(), ref(5).encode()), "PLAN_CHANGED"),
        ("调换顺序", operation([2, 3], "post_fader", 0, 20), "PLAN_CHANGED"),
    ]:
        e = model.prepare(op)
        e.request = e.request.removesuffix(op) + changed
        actual = model.run()
        assert actual == code.encode() and e.commands == e.moved == 0, (label, actual[:40])
        print(f"{label} {code} 命令 {e.commands} 副本已改名 {e.moved}")
    pcm = samples(2, 960)
    data, time = chunk(b"data", pcm), bext(0)
    valid = riff(FMT, time, data)
    p, q = path(2), path(3)
    planned = p+b";"+q

    def case(label, code, *, fault=b"", inject="", names=planned, body=valid, extra=False,
             occupied=None, commands=1, moved=0):
        e = model.prepare(op, nodes=513 if inject else 4)
        e.fault, e.planned = fault, names
        if inject:
            model.lua.execute(inject.encode())
        if occupied:
            e.files[occupied] = b"reserved"
        e.generated[p], e.generated[q] = body, wave(3, 0, 960)
        if extra:
            e.generated[STAGE+b"other"] = b"other"
        actual = model.run()
        assert actual == code.encode(), (label, code, actual[:40])
        assert e.commands == commands and e.moved == moved
        if occupied:
            assert e.files[occupied] == b"reserved"
        print(f"{label} {code} 命令 {e.commands} 副本已改名 {e.moved}")

    for label, change, code in [
        ("末节点离线", "voice.nodes[512].offline=true", "FX_OFFLINE"),
        ("末节点引脚", "voice.nodes[512].rightIn=1", "PLAN_CHANGED"),
        ("父槽",
         'voice.nodes[1].container_count=2;voice.nodes[1]["container_item.1"]=512;voice.nodes[2].container_count=509',
         "PLAN_CHANGED"),
        ("未选轨主输出", "reaper.GetTrack(0,7).B_MAINSEND=0", "PLAN_CHANGED"),
        ("未选轨推子", "reaper.GetTrack(0,7).D_VOL=.7", "PLAN_CHANGED"),
        ("发送增益", "voice.sends[1].D_VOL=.7", "PLAN_CHANGED"),
    ]:
        case(label, code, inject=change, commands=0)
    for fault in (b"selection", b"guid", b"number"):
        case(fault.decode(), "TRACK_CHANGED", fault=fault, commands=0)
    case("采样时钟", "RENDER_SETTINGS", fault=b"rate", commands=0)
    case("渲染后设置变化", "RENDER_SETTINGS", fault=b"mode")
    case("目标回读失败", "RENDER_TARGET_MISMATCH", fault=b"readback", commands=0)
    for label, names in [
        ("缺轨", p), ("重复轨", p+b";"+p), ("多主控", path(0)+b";"+planned),
        ("轨号错", planned.replace(b"03", b"99")), ("目录错", planned.replace(b"stems", b"else")),
        ("路径含上级目录", planned.replace(b"03", b"../03")),
    ]:
        case(label, "RENDER_TARGET_MISMATCH", names=names, commands=0)
    case("暂存目录占用", "UNEXPECTED_OUTPUT", occupied=p, commands=0)
    case("暂存改名占用", "OUTPUT_EXISTS", occupied=ROOT+b"output2.wav", commands=0)
    case("缺件", "NO_OUTPUT", body=None)
    case("多件", "UNEXPECTED_OUTPUT", extra=True)
    case("多目录", "UNEXPECTED_OUTPUT", fault=b"subdir")
    case("改名中止", "OUTPUT_FAILED", fault=b"rename", moved=1)
    for label, bad in [
        ("空文件", b""), ("损坏文件头", valid[1:]), ("截断", valid[:-1]), ("尾随字节", valid+b"X"),
        ("无数据", riff(FMT, time)), ("短数据", riff(FMT, time, chunk(b"data", b""))),
        ("无效块", riff(FMT, time, data, b"X")), ("文件超限", riff(FMT, time, data, chunk(b"junk", bytes(65536)))),
    ]:
        case(label, "BAD_WAVE", body=bad)
    for label, bad in [
        ("缺 BWF", riff(FMT, data)), ("迟一帧", riff(FMT, bext(1), data)),
        ("时间高位", riff(FMT, bext(1 << 32), data)), ("重复 BWF", riff(FMT, time, time, data)),
        ("短 BWF", riff(FMT, chunk(b"bext", bytes(345)), data)),
    ]:
        case(label, "BAD_WAVE_TIME", body=bad)
    for label, bad in [
        ("空数据等长", riff(FMT, time, chunk(b"junk", bytes(len(pcm))), chunk(b"data", b""))),
        ("少一帧", riff(FMT, time, chunk(b"data", pcm[8:]))), ("重复数据", riff(FMT, time, data, data)),
        ("重复格式", riff(FMT, time, FMT, data)), ("缺格式", riff(time, data)),
    ]:
        case(label, "BAD_WAVE_FORMAT", body=bad)
    for field, i in zip(("编码", "声道", "采样率", "字节率", "块对齐", "位深"), (8, 10, 12, 16, 20, 22)):
        case(field, "BAD_WAVE_FORMAT", body=riff(FMT[:i]+b"\x7f"+FMT[i+1:], time, data))
    for v in (math.nan, math.inf, -math.inf, 1.1e12):
        case(f"无效样本 {v}", "INVALID_SAMPLES", body=valid[:-4]+struct.pack("<f", v))


if __name__ == "__main__":
    assert __debug__
    m = Model()
    legacy(m)
    for n in (1, 2, 8):
        selected = TRACKS[:n]
        success(m, selected, 3)
        success(m, selected[::-1], 8195)
        success(m, selected[:1] + [0] + selected[1:], 1)
    success(m, [0, 2, 3], 1, 86400000-20, 20)
    success(m, [3, 2], 3, 0, 20)
    faults(m)
    legacy(m)
    print("离线工作进程通过。文件来自内存夹具，声音与交付另验。")
