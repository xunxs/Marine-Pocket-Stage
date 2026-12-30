"""Win64, no DAW. Drive the real dispatcher, API registration and claim/reply gates."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.mcp import build_lab


DRIVER = r"""
#include "host_win.cpp"
#include <functional>
#define CHECK(x) do { if(!(x)){std::fprintf(stderr,"line %d: %s\n",__LINE__,#x);std::exit(1);} } while(false)
using std::string;
static const string denied="unavailable";
static const string track="t {AB00CAFE-1234-5678-90AB-000000000001}";
static const string target="f {AB00CAFE-1234-5678-90AB-000000000002} 0 -0.5 f_0123";
static auto api=[](const char *key){
    for(auto &entry:apis)if(!std::strcmp(entry.key,key))return entry.value;
    return (void*)nullptr;
};
static auto vararg=(void*(*)(void**,int))api("APIvararg_MarineRead_Point");
static string call(const string &command){
    void *arg=(void*)command.c_str();
    return (const char*)vararg(&arg,1);
}
static string openPanel(){
    auto token=call("open");
    CHECK(token.size()==32 && token.find_first_not_of("0123456789abcdef")==token.npos);
    CHECK(token!=session && token!=secret && call("ping "+token)=="ok 0");
    CHECK(call("get "+token)=="none");
    return token;
}
static void blocked(){
    CHECK(call("read")==denied && call("offer "+target)==denied);
}

static HANDLE peer;
static void *tab;
static std::function<void()> runAction;
static void bindHost(int mode=0){
    if(peer)CloseHandle(peer);
    disconnect();
    CHECK(call("open")==denied);
    uiThread=GetCurrentThreadId();
    bound=tab=&tab;
    stale=false;
    reviewed=mode!=0;
    autoApprove=mode==2;
    session=nonce();secret=nonce();
    stopEvent=CreateEventW(nullptr,TRUE,FALSE,nullptr);
    readyEvent=CreateEventW(nullptr,TRUE,FALSE,nullptr);
    CHECK(stopEvent && readyEvent && CreatePipe(&pipeHandle,&peer,nullptr,0));
    project=[](int i,char*,int)->void*{CHECK(i==-1);return tab;};
    entryPath=L".";
    execute=[](int,int){
        blocked();
        CHECK(*claim() && !*claim());
        dispatch(pending); // nested wake cannot deliver a second claim
        runAction();
        reply(R"({"ok":true})");
        blocked();
    };
}
static void invoke(const string &cmd,std::function<void()> script){
    question=cmd;answer.clear();pending=++nextId;
    started=GetTickCount64();
    runAction=script;
    dispatch(pending);
    CHECK(answer.find(R"("ok":true)")!=answer.npos);
    runAction={};pending=0;
    blocked();
}
static string action(const string &cmd,const string &op){
    string result;
    invoke(cmd,[&]{result=call(op);});
    return result;
}
static string readPoint(){return action("project point","read");}
static string offer(const string &value){return action("point fixture","offer "+value);}
static int transport,version;
static double heard,speedAt;
static int sampleCount;
static bool drift;
static double when(void *project){
    CHECK(project==tab);
    ++sampleCount;
    if(drift)++version;
    return heard;
}
static double speed(double seconds,void *project){
    CHECK(project==tab && seconds==heard);
    return speedAt;
}
static int loop(void *project,int query){
    CHECK(project==tab && query==-1);
    return 1;
}
static void pairsAndMoments(){
    bindHost();
    CHECK(call("features")=="p2");
    auto t=openPanel();
    const string left="p1 track "+string(32,'A'),right="p1 track "+string(32,'B');
    const string both=right+" with "+left;
    auto pair=[&](const string &v){return call("pair "+t+" "+v);};
    auto show=[&](const string &v){return action("point pair","offer_pair "+v);};
    CHECK(pair(both)=="ok" && readPoint()==both);
    CHECK(show(both)=="ok" && call("get "+t)=="1 "+both);
    CHECK(offer(both)==denied && call("share "+t+" "+both)==denied);
    CHECK(call("offer_pair "+both)==denied && action("project deck_point","offer_pair "+both)==denied);
    for(auto bad:{left,left+" with "+left,both+" with "+right,right+" with  "+left,
                  both+"%",string("p1 ")+string(4094,'a')+" with "+right}){
        CHECK(pair(bad)==denied && show(bad)==denied);
    }
    CHECK(call("get "+t)=="1 "+both && readPoint()==both);
    auto big="p1 tracks"+string(80*33,'a');
    CHECK(pair(big+" with "+big+"b")=="ok" && show(big+" with "+big+"b")=="ok");
    CHECK(call("share "+t+" "+left)=="ok" && readPoint()==left);
    CHECK(offer(right)=="ok" && call("get "+t)=="3 "+right);
    std::puts("Atomic target + reference, long pairs, old single replacement and invalid halves OK");

    auto moments=[](){return action("project deck_moments","moments");};
    auto tap=[&](){return call("tap "+t);};
    CHECK(moments()=="m1 0" && call("moments")==denied);
    CHECK(action("point fixture","moments")==denied && tap()=="changed");
    lookup=[](const char *s)->void*{
        if(!std::strcmp(s,"GetPlayPositionEx"))return (void*)when;
        if(!std::strcmp(s,"Master_GetPlayRateAtTime"))return (void*)speed;
        if(!std::strcmp(s,"GetSetRepeatEx"))return (void*)loop;
        return nullptr;
    };
    audioRevision=[](void *p){CHECK(p==tab);return version;};
    playState=[](){return transport;};
    for(int state:{0,2,3,4,5,6,7}){
        transport=state;
        CHECK(tap()==((state&4) ? "recording" : "stopped"));
    }
    CHECK(call("list "+t)=="m1 0" && !sampleCount);
    transport=1;version=12;speedAt=.75;
    heard=NAN;CHECK(tap()=="changed");
    heard=-.0123456;speedAt=0.;CHECK(tap()=="changed");
    speedAt=2.;drift=true;CHECK(tap()=="changed" && moments()=="m1 0");drift=false;
    CHECK(tap()=="ok 1 -12346 1 0");
    CHECK(moments().find("m1 0 1 -12346 13 2000000 1 ")==0);
    speedAt=.75;
    for(int i=2;i<=18;++i){
        heard=(i%3)*.5;
        CHECK(tap().find("ok "+std::to_string(i)+" ")==0);
    }
    transport=0;
    const int visits=sampleCount;
    auto records=moments();
    CHECK(records.find("m1 2 3 0 13 750000 1 ")==0 && std::count(records.begin(),records.end(),' ')==97);
    CHECK(call("pop "+t+" 17")=="changed" && call("wipe "+t+" 017")=="changed");
    CHECK(call("pop "+t+" 18")=="ok" && call("wipe "+t+" 18")=="changed");
    CHECK(call("wipe "+t+" 17")=="ok" && moments()=="m1 0" && sampleCount==visits);
    CHECK(readPoint()==left && call("get "+t)=="3 "+right);
    transport=1;CHECK(tap()=="ok 19 0 1 0");
    CHECK(call("clear "+t)=="ok" && moments().find("m1 0 19 ")==0);
    auto old=t;t=openPanel();
    CHECK(call("tap "+old)=="stale" && call("list "+old)=="stale" && moments()=="m1 0");
    CHECK(tap()=="ok 20 0 1 0");
    point::panel.heartbeat-=point::abandonedAfterMs;
    CHECK(moments()==denied && call("list "+t)==denied);
    t=openPanel();CHECK(moments()=="m1 0" && tap()=="ok 21 0 1 0");
    observer.begin(false,&observer);
    CHECK(call("list "+t)==denied && point::panel.moments.taps.empty());
    disconnect();CloseHandle(peer);peer=nullptr;
    std::puts("Playback-only cues, rate, loops, bounded overflow, stale menus, close and invalidation OK");
}
int main(){
    CHECK(vararg && api("API_MarineRead_Point") && api("APIdef_MarineRead_Point"));
    CHECK((const char*)vararg(nullptr,1)==denied && (const char*)vararg(nullptr,0)==denied);
    auto direct=(const char*(*)(const char*))api("API_MarineRead_Point");
    CHECK(direct(nullptr)==denied && call("open")==denied);
    for(int mode=0;mode<3;++mode){
        bindHost(mode);
        CHECK(offer(track)==denied && readPoint()==denied);
        auto t=openPanel();
        CHECK(readPoint()=="none");
        CHECK(call("share "+t+" "+track)=="ok" && readPoint()==track);
        CHECK(call("share "+t+" "+target)=="ok" && readPoint()==target);
        invoke("project point",[&]{
            auto policy=mode ? "reviewed" : "read";
            CHECK(payload==session+" 0 project "+policy+" - context point");
            CHECK(call("offer "+track)==denied);
        });
        CHECK(action("point fixture","read")==denied);
        CHECK(offer(track)=="ok" && call("get "+t)=="1 "+track);
        CHECK(offer(target)=="ok" && call("ping "+t)=="ok 2");
        for(string old:{"1","02","2 ","0"})CHECK(call("dismiss "+t+" "+old)=="stale");
        CHECK(call("get "+t)=="2 "+target);
        CHECK(call("clear "+t)=="ok" && readPoint()=="none" && call("get "+t)=="2 "+target);
        CHECK(call("share "+t+" "+track)=="ok");
        CHECK(call("dismiss "+t+" 2")=="ok" && call("ping "+t)=="ok 0");
        CHECK(readPoint()==track && call("get "+t)=="none");
        CHECK(offer(target)=="ok" && call("ping "+t)=="ok 3");
        CHECK(!task.active && plans.empty() && keys.empty() && waiting.empty());
        CHECK(call("close "+t)=="ok" && readPoint()==denied && offer(target)==denied);
    }
    std::puts("READ, ASK, AUTO: both directions, serial replacement, matching dismiss and independent clear OK");

    bindHost();
    auto t=openPanel();
    string full(4096,'1');
    CHECK(call("share "+t+" "+full)=="ok" && offer(full)=="ok");
    for(string bad:{""," x","x ","x  y","x\ny","x\ty","/tmp","_:","x,y","$","abc\\q","\xff"}){
        CHECK(call("share "+t+" "+bad)==denied && offer(bad)==denied);
    }
    CHECK(call("share "+t+" "+full+"1")==denied && offer(full+"1")==denied);
    CHECK(call("get "+t)=="1 "+full && readPoint()==full);
    for(string command:{"ping","clear","close","get"})CHECK(call(command+" "+t+" extra")==denied);
    for(auto cmd:{"tracks","routes","timeline","preview","fx","envelope"})invoke(cmd,blocked);
    for(auto cmd:{"point_extra","open","share","offer","project point extra"})
        CHECK(handle(cmd,0)==R"({"error":"BAD_QUERY"})");
    runAction=blocked; // A local Action without a live dispatch has no model privileges.
    CHECK(invokeLua("point fixture")==R"({"ok":true})");
    CHECK(invokeLua("project read - context point")==R"({"ok":true})");
    invoke("point fixture",[&]{
        std::thread worker([&]{blocked();CHECK(call("open")==denied && call("close "+t)==denied);});
        worker.join();
        ++pending;
        blocked();
        --pending;
        started-=deadline;
        blocked();
    });
    invoke("point fixture",[&]{CloseHandle(peer);peer=nullptr;blocked();});
    CHECK(call("get "+t)=="1 "+full);
    std::puts("Registration, claim/reply, verbs, malformed inputs, 4096 bytes, wrong thread, deadline and lost peer OK");

    bindHost();
    CHECK(call("get "+t)==denied);
    t=openPanel();
    CHECK(call("share "+t+" "+track)=="ok" && offer(track)=="ok");
    invoke("point fixture",[&]{
        auto old=t;
        t=openPanel();
        CHECK(old!=t);
        for(string cmd:{"ping","get","clear","close"})CHECK(call(cmd+" "+old)=="stale");
        CHECK(call("share "+old+" "+track)=="stale" && call("dismiss "+old+" 1")=="stale");
        blocked();
    });
    CHECK(readPoint()=="none" && call("get "+t)=="none");
    invoke("project point",[&]{
        CHECK(call("close "+t)=="ok");
        t=openPanel();
        CHECK(call("share "+t+" "+track)=="ok");
        blocked();
    });
    CHECK(readPoint()==track && offer(target)=="ok");
    // A synchronous menu holds REAPER's defer loop while a person reads.
    point::panel.heartbeat-=12000;
    CHECK(readPoint()==track && call("get "+t)=="1 "+target && call("ping "+t)=="ok 1");
    point::panel.heartbeat-=point::abandonedAfterMs;
    CHECK(call("ping "+t)==denied && readPoint()==denied && offer(target)==denied);
    t=openPanel();
    invoke("point fixture",[&]{point::panel.heartbeat-=point::abandonedAfterMs;blocked();});
    CHECK(call("get "+t)==denied);
    t=openPanel();
    CHECK(readPoint()=="none" && offer(track)=="ok");
    observer.begin(true,&observer);
    CHECK(call("get "+t)=="1 "+track);
    observer.begin(false,&observer);
    CHECK(call("get "+t)==denied && call("open")==denied);
    bindHost();
    t=openPanel();
    CHECK(call("share "+t+" "+track)=="ok" && offer(target)=="ok");
    tab=&t;
    CHECK(call("get "+t)==denied);
    tab=bound;
    CHECK(call("ping "+t)==denied && call("open")==denied);
    bindHost();
    auto fresh=openPanel();
    CHECK(fresh!=t && readPoint()=="none" && call("close "+t)=="stale");
    CHECK(call("share "+fresh+" "+track)=="ok");
    disconnect();CloseHandle(peer);
    CHECK(call("open")==denied && point::panel.shared.empty() && point::panel.token.empty());
    pairsAndMoments();
    std::puts("Reentrant replacement, stale panel, heartbeat, reload, observed tab switch, rebind and disconnect OK");
}
"""


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="MarinePoint-") as tmp:
        root = Path(tmp)
        build_lab.BUILD = root
        build_lab.bake_review_art()
        name, source = build_lab.rack_output()
        (root / "mcp_rack.h").write_text(
            f"static constexpr char rackPath[] = {json.dumps(name)};\n"
            f"static constexpr char rackSource[] = {json.dumps(source)};\n", "ascii")
        (root / "test.cpp").write_text(DRIVER, "ascii")
        subprocess.run(["g++", "-I", str(ROOT / "src/mcp"), "-I.", "-std=c++17", "-O2", "-Wall",
                        "-Wextra", "-static", "-DUNICODE", "-D_UNICODE", "test.cpp", "-o", "test.exe",
                        "-lgdi32", "-luser32", "-lwinmm", "-ladvapi32", "-lole32", "-lbcrypt"],
                       cwd=root, check=True)
        subprocess.run([str(root / "test.exe")], cwd=root, check=True, timeout=15)
