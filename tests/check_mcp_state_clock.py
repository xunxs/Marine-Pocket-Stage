"""Offline, synthetic ZIP records. Exercise the actual audition fingerprint."""
import base64
import datetime
import io
from pathlib import Path
import random
import struct
import sys
import zipfile

from lupa.lua54 import LuaRuntime

MCP = Path(__file__).resolve().parents[1]/"src/mcp"
sys.path.insert(0, str(MCP))
from build_lab import _insert

lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
audio = _insert((MCP/"audio.lua").read_text("utf8"), "STATE_CLOCK", (MCP/"state_clock.lua").read_text("utf8"))
stamp = lua.execute(('''
return function(chunk,now,previous,revision,vol,finish)
  local os={date=os.date,time=function() return now end}
  local proj,count=0,1
  local r={
    TimeMap_GetTimeSigAtTime=function() return 4,4,120 end,
    CountTempoTimeSigMarkers=function() return 0 end,
    CountProjectMarkers=function() return 0 end,
    GetMasterTrack=function() return -1 end,
    GetTrack=function() return 0 end,
    GetTrackStateChunk=function(t)
      if t==-1 then return true,"master" end
      now=finish or now
      return true,chunk
    end
  }
  local function number() return vol end
  local function fold(hash,value)
    for j=1,#value do hash=hash*33+value:byte(j) end
    return hash*33+255
  end
  local requireThat=assert
''' + audio + '''
  return renderStamp(false,previous)
end
''').encode())


class Streaming(io.BytesIO):
    def seek(self, *args):
        raise io.UnsupportedOperation()


def state(time, payload=b"fixture", prefix=b"wrapper", streaming=False):
    buf = Streaming() if streaming else io.BytesIO()
    info = zipfile.ZipInfo("parameters", datetime.datetime.fromtimestamp(time).timetuple()[:6])
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED)
    return prefix + buf.getvalue() + b"trailer"


def record(data, size=None):
    header = b"opaque"+struct.pack("<III", len(data) if size is None else size, 1, 65535)
    text = base64.b64encode(data)
    parts = [text[i:i+280] for i in range(0, len(text), 280)]
    return b'\n<VST "VST3: fixture" test.vst3\n'+base64.b64encode(header)+b'\n'+b'\n'.join(parts)+b'\n>\n'


def check():
    first = int(datetime.datetime(2026, 2, 2, 23, 59, 58).timestamp())
    later = first+8
    rev = b"r9"
    payload = random.Random(22).randbytes(453)
    for streaming in (False, True):
        for length in (0, 1, 2, 55, 198, 199, 200):
            a = state(first, payload, b"x"*length, streaming)
            b = state(later, payload, b"x"*length, streaming)
            proof = stamp(record(a), first, b"", rev, 1)
            assert b"z" in proof, (length, streaming, proof)
            assert stamp(record(b), later, proof, rev, 1) == proof
            # A byte-identical state keeps the established selection-independent guard.
            assert stamp(record(a), later, proof, b"r10", 1) == proof
            assert stamp(record(b), later, proof, b"r10", 1) != proof
            assert stamp(record(b), later, proof, rev, .99) != proof
            assert stamp(record(b), later+2, proof, rev, 1) != proof
            assert stamp(record(b), later, proof, rev, 1, later+2) != proof
            assert stamp(record(a), first, None, rev, 1) != stamp(record(b), later, None, rev, 1)
            assert stamp(record(a), first, None, rev, 1) == proof.split(b"z")[0]

    # A real payload change, even with a matching current clock and an unchanged
    # project counter, must invalidate. Every single-byte mutation is checked.
    a = state(first, payload, streaming=True)
    b = state(later, payload, streaming=True)
    proof = stamp(record(a), first, b"", rev, 1)
    assert stamp(record(state(later, payload+b"edit", streaming=True)), later, proof, rev, 1) != proof
    for i in range(len(b)):
        changed = b[:i]+bytes([b[i]^1])+b[i+1:]
        assert stamp(record(changed), later, proof, rev, 1) != proof, i
    invalid = record(b).replace(base64.b64encode(b)[:20], b"!"+base64.b64encode(b)[1:20], 1)
    for malformed in (record(b, 0), record(b).replace(b"VST3:", b"OTHER:"),
                      invalid, record(b[:-40]),
                      record(b+b"PK\x05\x06"), record(b"PK\x03\x04"+b)):
        assert malformed != record(b)
        assert b"z" not in stamp(malformed, later, b"", rev, 1)
        assert stamp(malformed, later, proof, rev, 1) != proof
    assert b"z" not in stamp(record(a), later, b"", rev, 1)
    assert b"z" not in stamp(record(a), first, b"", rev, 1, later)
    future = stamp(record(b), later, b"", rev, 1)
    assert stamp(record(a), first, future, rev, 1) != future
    for pos in (b.index(b"PK\x03\x04")+10,b.index(b"PK\x01\x02")+12):
        single = a[:pos]+b[pos:pos+4]+a[pos+4:]
        assert b"z" not in stamp(record(single), later, b"", rev, 1)
    both = stamp(record(a)*2, first, b"", rev, 1)
    assert stamp(record(b)*2, later, both, rev, 1) == both
    assert stamp(record(b)+record(a), later, both, rev, 1) != both
    assert stamp(record(b)*2+b"edit", later, both, rev, 1) != both
    assert b"z" not in stamp(record(state(first, random.Random(10).randbytes(65536))), first, b"", rev, 1)
    print("Clock pair, date rollover, wrapped base64, strict fallback and", len(b), "single-byte mutations OK")


if __name__ == "__main__":
    check()
