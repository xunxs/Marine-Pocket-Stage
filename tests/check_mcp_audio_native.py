"""Compile the native pre-FX reader with deterministic accessor and clock doubles. No REAPER."""
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstring>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>
#include <vector>
using ULONGLONG=unsigned long long;
using DWORD=unsigned int;
using LPCWSTR=const wchar_t *;
constexpr int SND_MEMORY=1,SND_ASYNC=2,SND_NODEFAULT=4;
void PlaySoundW(LPCWSTR,void*,int){assert(false);}
struct Host {void *(*get)(const char*);};
void *bound=nullptr;
bool current(){return true;}
int playState(){return 0;}
ULONGLONG ticks;
ULONGLONG GetTickCount64(){return ticks;}
#include "audio_win.inc"

static std::string mode;
static int opened,closed,reads;
static bool live;
static int tracks[4];
int main(){
    trackAt=[](void *,int i)->void*{return mode=="stale" ? nullptr : &tracks[i];};
    createAccessor=[](void *t)->void*{
        assert(!live);
        if(mode=="missing")return nullptr;
        if(mode=="slow_open")ticks+=300;
        ++opened;live=true;return t;
    };
    destroyAccessor=[](void*){assert(live);live=false;++closed;};
    accessorChanged=[](void*){assert(live);return mode=="changed";};
    getSamples=[](void*,int sr,int channels,double start,int frames,double *dst){
        assert(live && sr==48000 && channels==2 && start==.25);
        ++reads;
        if(mode=="failed")return -1;
        if(mode=="unavailable")return 0;
        if(mode=="slow")ticks+=300;
        if(mode=="shared")ticks+=150;
        // A successful status cannot establish that the last channel was filled.
        std::fill_n(dst,frames*2-(mode=="short"),0.);
        if(mode=="silent" || mode=="short")return 1;
        if(mode=="bad_status")return 2;
        dst[0]=1.;
        dst[frames*2-1]=-.5;
        if(frames>4096){
            dst[2*4095]=.25;
            dst[2*4096+1]=mode=="different" ? -.125 : .125;
        }
        if(mode=="nan")dst[9]=std::nan("");
        if(mode=="inf")dst[9]=INFINITY;
        if(mode=="excess")dst[9]=1.1e12;
        return 1;
    };
    auto run=[](std::string name,std::string cmd="measure",int ms=4000,int count=1){
        mode=name;ticks=opened=closed=reads=0;
        audioReady=mode!="disabled";
        auto query="@pcm 250 "+std::to_string(ms);
        for(int i=0;i<count;++i)query+=" "+std::to_string(i+1)+" t"+std::to_string(i)+" 1 .5 ok";
        auto response=audioReply(cmd+" test",query+"\n{\"ok\":true}");
        assert(opened==closed && !live);
        std::cout<<name<<" "<<opened<<" "<<reads<<" "<<response<<std::endl;
    };
    run("normal");run("minimum","measure",20);run("over","measure",4001);
    for(auto fault:{"disabled","stale","missing","short","unavailable","failed","bad_status",
                    "nan","inf","excess","changed","slow_open","slow","silent"})run(fault);
    run("shared","measure",4000,4);
    run("failed","begin");run("baseline","begin");run("proposal","trial");
    run("different","trial");run("slow","trial");
}
"""


def check(lines):
    rows = {}
    for line in lines:
        name, opened, reads, payload = line.split(" ", 3)
        data = json.loads(payload)
        assert "error" not in data or data["state"] == "rejected" and data["writes_performed"] == 0
        if "error" in data:
            name += "_rejected"
        assert name not in rows
        rows[name] = int(opened), int(reads), data
    for name, frames in (("normal", 192000), ("minimum", 960)):
        opened, reads, result = rows[name]
        assert opened == reads == 1
        stem, = result["audio"]["stems"]
        energy = 1.25 + (.25**2 + .125**2 if frames > 4096 else 0)
        assert stem["frames"] == frames and stem["sample_peak_dbfs"] == stem["lr_correlation"] == 0
        assert abs(stem["rms_dbfs"] - 10*math.log10(energy/(2*frames))) < 1e-6
    for name, reason in {
        "disabled": "ACCESSOR_UNAVAILABLE", "stale": "STALE_TARGET", "missing": "ACCESSOR_UNAVAILABLE",
        "short": "INVALID_SAMPLES", "unavailable": "NO_AUDIO", "failed": "READ_FAILED",
        "bad_status": "READ_FAILED", "nan": "INVALID_SAMPLES", "inf": "INVALID_SAMPLES",
        "excess": "INVALID_SAMPLES", "changed": "SOURCE_CHANGED", "slow_open": "READ_TIMEOUT",
        "slow": "READ_TIMEOUT",
    }.items():
        opened, reads, result = rows[name]
        assert opened == int(name not in ("disabled", "stale", "missing"))
        assert reads == int(opened and name != "slow_open")
        stem, = result["audio"]["stems"]
        assert not stem["valid"] and stem["reason"] == reason and "rms_dbfs" not in stem
    assert rows["over_rejected"][:2] == (0, 0)
    for name, code in (("over", "BAD_WINDOW"), ("failed", "READ_FAILED"),
                       ("different", "SOURCE_CHANGED"), ("slow", "READ_TIMEOUT")):
        assert rows[name+"_rejected"][2]["error"] == code
    silent, = rows["silent"][2]["audio"]["stems"]
    assert silent["valid"] and silent["state"] == "silent" and silent["rms_dbfs"] is None
    opened, reads, result = rows["shared"]
    assert opened == reads == 2
    first, *rest = result["audio"]["stems"]
    assert first["valid"] and [s["reason"] for s in rest] == ["READ_TIMEOUT"]*3
    baseline = rows["baseline"][2]["audio"]["baseline"]
    pair = rows["proposal"][2]["audio"]
    assert pair["baseline"] == baseline and pair["candidate"]["frames"] == baseline["frames"] == 192000
    assert abs(pair["candidate"]["rms_dbfs"] - baseline["rms_dbfs"] - 20*math.log10(.5)) < 1e-6
    print("PASS", len(rows), "native windows, accessor releases, shared deadline and trials")


if __name__ == "__main__":
    assert __debug__
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)
        shutil.copyfile(ROOT/"src/mcp/audio_win.inc", path/"audio_win.inc")
        (path/"driver.cpp").write_text(DRIVER, encoding="utf8")
        subprocess.run(["g++", "-std=c++17", "-O2", "-static", "driver.cpp", "-o", "probe.exe"],
                       cwd=path, check=True)
        result = subprocess.run([str(path/"probe.exe")], cwd=path, capture_output=True, text=True, check=True)
        check(result.stdout.splitlines())
