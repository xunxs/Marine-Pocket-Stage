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
#include <cstdint>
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
static bool localOK=true,playing=false;
bool PlaySoundW(LPCWSTR data,void*,int options){
    if(data){
        assert((options & SND_MEMORY) && std::memcmp(data,"RIFF",4)==0);
        int16_t v;std::memcpy(&v,(const char*)data+44,2);assert(v==14000);
    }
    playing=data && localOK;
    return localOK;
}
struct Host {void *(*get)(const char*);};
void *bound=nullptr;
static bool boundHere=true,connected=true;
static int transport=0,revision=1;
bool current(){return boundHere;}
int playState(){return transport;}
ULONGLONG ticks;
ULONGLONG audioMicros(){return ticks*1000;}
bool measureLive(uint64_t id){assert(id==17);return connected;}
static bool audioTrackMatches(void *t,const std::string &id);
#include "audio_win.inc"

static std::string mode;
static int opened,closed,reads;
static bool live;
static int tracks[4];
static bool audioTrackMatches(void *t,const std::string &id){
    return id=="t"+std::to_string(static_cast<int*>(t)-tracks);
}
int main(){
    audioRevision=[](void*){return revision;};
    trackAt=[](void *,int i)->void*{
        if(mode=="stale")return nullptr;
        return &tracks[mode=="replace" && i==1 ? 2 : i];
    };
    createAccessor=[](void *t)->void*{
        assert(!live);
        if(mode=="missing")return nullptr;
        if(mode=="slow_open")ticks+=300;
        if(mode=="cancel_open")connected=false;
        ++opened;live=true;return t;
    };
    destroyAccessor=[](void*){assert(live);live=false;++closed;if(mode=="slow_close")ticks+=300;};
    accessorChanged=[](void*){assert(live);if(mode=="slow_check")ticks+=300;return mode=="changed";};
    getSamples=[](void *t,int sr,int channels,double start,int frames,double *dst){
        assert(live && sr==48000 && channels==2 && start==.25);
        ++reads;
        if(mode=="failed")return -1;
        if(mode=="unavailable")return 0;
        if(mode=="slow")ticks+=300;
        if(mode=="shared" || mode=="shared_begin")ticks+=150;
        if(mode=="last" || mode=="first" || mode=="single" || mode=="again")ticks+=t==&tracks[3]?270:20;
        if(mode=="local_timeout" && t==&tracks[0])ticks+=301;
        if(mode=="middle" && t==&tracks[1])ticks+=270;
        if(mode=="bad_middle" && t==&tracks[1])return -1;
        if(mode=="last_edit")++revision;
        if(mode=="cancel_read")connected=false;
        if(mode=="queue" || mode=="tab" || mode=="edit" || mode=="record" ||
           mode=="play" || mode=="cancel" || mode=="replace")ticks+=25;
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
        boundHere=connected=true;transport=0;revision=1;
        audioReady=mode!="disabled";
        auto query="@pcm 250 "+std::to_string(ms);
        for(int i=0;i<count;++i){
            int j=(mode=="first" || mode=="single" || mode=="again")?(i+3)%4:i;
            std::string reason="ok";
            if(mode=="mixed")reason=std::vector<std::string>{"ok","MIDI_BEFORE_INSTRUMENT",
                "NO_MEDIA_IN_WINDOW","SOURCE_UNAVAILABLE"}[i];
            query+=" "+std::to_string(j+1)+" t"+std::to_string(j)+" 1 .5 "+reason;
        }
        Measurement batch;
        batch.id=17;batch.revision=revision;batch.stopAt=2450000;
        std::string response;
        for(int turn=0;response.empty();++turn){
            assert(turn<4);
            if(turn){
                assert(cmd=="measure" && !live && opened==closed);
                assert(batch.done==(mode=="middle" ? 2u : size_t(turn)));
                if(mode=="queue")ticks=2200;
                if(mode=="tab")boundHere=false;
                if(mode=="edit")++revision;
                if(mode=="record")transport=5;
                if(mode=="play")transport=1;
                if(mode=="cancel")connected=false;
            }
            response=audioReply(cmd+" test",query+"\n{\"ok\":true}",cmd=="measure"?&batch:nullptr,mode=="replay");
        }
        assert(opened==closed && !live);
        std::cout<<name<<" "<<opened<<" "<<reads<<" "<<response<<std::endl;
    };
    run("normal");run("minimum","measure",20);run("over","measure",4001);
    for(auto fault:{"disabled","stale","missing","short","unavailable","failed","bad_status",
                    "nan","inf","excess","changed","slow_open","slow","slow_check","slow_close","silent"})run(fault);
    run("shared","measure",4000,4);
    run("single","measure",20);
    for(auto m:{"last","first","middle","local_timeout","bad_middle","mixed","queue","tab","edit",
                "record","play","cancel","cancel_read","cancel_open","replace"})run(m,"measure",20,4);
    run("again","measure",20);run("last_edit");
    run("shared_begin","begin",4000,4);
    audition.stems.clear();
    run("failed","begin");run("baseline","begin");run("proposal","trial");
    run("different","trial");run("slow","trial");
    auto before=audition.summary;
    run("replay","begin");
    assert(audition.stems.size()==1 && audition.summary==before);
    mode="different";
    auto stale=audioReply("begin test","@pcm 250 4000 1 t0 1 .5 ok\n{\"ok\":true}",nullptr,true);
    assert(stale.find("SOURCE_CHANGED")!=stale.npos && audition.summary==before);
    assert(audition.listen(audition.candidate,1) && playing);
    audition.stop();assert(!playing);
    localOK=false;assert(!audition.listen(audition.baseline,2) && !playing && audition.wav.empty());
    localOK=true;transport=1;assert(!audition.listen(audition.baseline,2) && !playing);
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
        "slow": "READ_TIMEOUT", "slow_check": "READ_TIMEOUT", "slow_close": "READ_TIMEOUT",
    }.items():
        opened, reads, result = rows[name]
        assert opened == int(name not in ("disabled", "stale", "missing"))
        assert reads == int(opened and name != "slow_open")
        stem, = result["audio"]["stems"]
        assert not stem["valid"] and stem["reason"] == reason and "rms_dbfs" not in stem
        if reason == "NO_AUDIO":
            assert stem["state"] == "unavailable" and result["audio"]["failed_count"] == 0
        else:
            assert stem["state"] == "read_error" and result["audio"]["failed_count"] == 1
            assert stem["failure_stage"] and result["audio"]["partial"]
    for fault, phase in (("slow_open", "accessor"), ("slow", "samples"),
                         ("slow_check", "validate"), ("slow_close", "cleanup")):
        stem, = rows[fault][2]["audio"]["stems"]
        assert stem["failure_stage"] == phase and stem["elapsed_ms"] == 300
    assert rows["over_rejected"][:2] == (0, 0)
    for name, code in (("over", "BAD_WINDOW"), ("failed", "READ_FAILED"),
                       ("different", "SOURCE_CHANGED"), ("slow", "READ_TIMEOUT")):
        assert rows[name+"_rejected"][2]["error"] == code
    silent, = rows["silent"][2]["audio"]["stems"]
    assert silent["valid"] and silent["state"] == "silent" and silent["rms_dbfs"] is None
    opened, reads, result = rows["shared"]
    assert opened == reads == 4
    assert all(s["valid"] and s["elapsed_ms"] == 150 for s in result["audio"]["stems"])
    assert rows["shared_begin_rejected"][:2] == (2, 2)
    assert rows["shared_begin_rejected"][2]["error"] == "READ_TIMEOUT"
    single, = rows["single"][2]["audio"]["stems"]
    opened, reads, result = rows["middle"]
    assert opened == reads == 4
    assert [(s["track_ref"], s["elapsed_ms"]) for s in result["audio"]["stems"]] == [
        ("t0", 0), ("t1", 270), ("t2", 0), ("t3", 0)]
    for name, order in (("last", "0123"), ("first", "3012"), ("again", "3")):
        opened, reads, result = rows[name]
        assert opened == reads == len(order)
        audio = result["audio"]
        assert not audio["partial"] and audio["failed_count"] == 0 and not audio["retryable_track_refs"]
        assert [s["track_ref"] for s in audio["stems"]] == ["t"+i for i in order]
        assert all(s["valid"] and s["elapsed_ms"] == (270 if i=="3" else 20)
                   for i, s in zip(order, audio["stems"]))
        assert audio["stems"][order.index("3")] == single
    for name, idx, code in (("local_timeout", 0, "READ_TIMEOUT"), ("bad_middle", 1, "READ_FAILED")):
        opened, reads, result = rows[name]
        audio = result["audio"]
        assert opened == reads == 4 and audio["partial"] and audio["failed_count"] == 1
        assert audio["retryable_track_refs"] == [f"t{idx}"]
        assert [s.get("reason") for s in audio["stems"]] == [code if i==idx else None for i in range(4)]
        assert all(s["valid"] == (i!=idx) for i, s in enumerate(audio["stems"]))
    mixed = rows["mixed"][2]["audio"]
    assert rows["mixed"][:2] == (1, 1) and mixed["failed_count"] == 1 and not mixed["retryable_track_refs"]
    assert [s["state"] for s in mixed["stems"]] == ["measured", "unavailable", "unavailable", "read_error"]
    assert mixed["stems"][-1]["failure_stage"] == "media"
    assert rows["queue"][:2] == (1, 1)
    queued = rows["queue"][2]["audio"]
    assert queued["failed_count"] == 3 and queued["retryable_track_refs"] == ["t1", "t2", "t3"]
    assert all(s["reason"] == "BATCH_BUDGET_EXHAUSTED" and s["failure_stage"] == "queue"
               and s["elapsed_ms"] == 0 for s in queued["stems"][1:])
    for name, code in (("tab", "PROJECT_CHANGED"), ("edit", "SNAPSHOT_CHANGED"), ("last_edit", "SNAPSHOT_CHANGED"),
                       ("record", "TRANSPORT_CHANGED"), ("play", "TRANSPORT_CHANGED"),
                       ("cancel", "CANCELLED"), ("cancel_read", "CANCELLED"), ("replace", "STALE_TARGET")):
        opened, reads, result = rows[name+"_rejected"]
        assert opened == reads == 1 and result["error"] == code and "audio" not in result
    opened, reads, result = rows["cancel_open_rejected"]
    assert (opened, reads) == (1, 0) and result["error"] == "CANCELLED" and "audio" not in result
    baseline = rows["baseline"][2]["audio"]["baseline"]
    pair = rows["proposal"][2]["audio"]
    assert pair["baseline"] == baseline and pair["candidate"]["frames"] == baseline["frames"] == 192000
    assert abs(pair["candidate"]["rms_dbfs"] - baseline["rms_dbfs"] - 20*math.log10(.5)) < 1e-6
    print("PASS", len(rows), "native windows, track budgets, releases, cancellation, snapshot guards and trials")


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
