#pragma once
#include <cstring>
#include <string>
#include "deck_preview.h"
#include "deck_compare.h"
#include "deck_scope.h"
#ifdef _WIN32
#include "deck_wheel.h"
#endif

// Public REAPER SDK gaccel_register_t and Win32/SWELL ACCEL layout.
// Let the host handle user overrides, scope and text input. No keyboard polling.
namespace marine_deck {
struct Accel { unsigned char flags; unsigned short key, cmd; };
struct Action { Accel accel; const char *description; };
static Action action={{1|4|8,'P',0},"MARINE: Show/hide Pocket Stage"};
static char actionID[]="MARINEPOCKETSTAGE";
static int (*reg)(const char *,void *);
static const char *(*getState)(const char *,const char *);
static void (*setState)(const char *,const char *,const char *,bool);
static const char *(*getRoot)();
static bool (*exists)(const char *);
static int (*addScript)(bool,int,const char *,bool);
static void (*execute)(int,int);
static bool busy;
static bool command(int id,int) {
    if (!action.accel.cmd || id!=action.accel.cmd) return false;
    if (busy) return true;
    constexpr auto ns="MarinePocketStage";
    const char *active=getState(ns,"deckRunning");
    if (active && !strcmp(active,"1")) {
        setState(ns,"deckRequest","toggle",false);
        return true;
    }
    const char *root=getRoot();
    if (!root || !*root) return true;
    std::string path=std::string(root)+"/Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua";
    if (!exists(path.c_str())) return true;
    busy=true;
    int start=addScript(true,0,path.c_str(),true);
    if (start>0 && start!=id) execute(start,0);
    busy=false;
    return true;
}
static bool install(int (*registration)(const char *,void *),void *(*get)(const char *)) {
    if (!registration || !get || reg) return false;
#define MARINE_FN(name,api) if (!(name=reinterpret_cast<decltype(name)>(get(api)))) return false
    MARINE_FN(getState,"GetExtState");
    MARINE_FN(setState,"SetExtState");
    MARINE_FN(getRoot,"GetResourcePath");
    MARINE_FN(exists,"file_exists");
    MARINE_FN(addScript,"AddRemoveReaScript");
    MARINE_FN(execute,"Main_OnCommand");
#undef MARINE_FN
    int id=registration("command_id",actionID);
    if (id<=0 || id>65535) return false;
    action.accel.cmd=static_cast<unsigned short>(id);
    if (!registration("hookcommand",(void *)command)) return false;
    if (!registration("gaccel_global",&action)) {
        registration("-hookcommand",(void *)command);
        return false;
    }
    reg=registration;
    marine_preview::install(registration,get);
    marine_compare::setup(registration,get);
    marine_scope::setup(registration,get);
#ifdef _WIN32
    marine_wheel::setup(registration,get);
#endif
    return true;
}
static void unload() {
    if (!reg) return;
#ifdef _WIN32
    marine_wheel::shutdown();
#endif
    marine_scope::shutdown();
    marine_compare::shutdown();
    marine_preview::unload();
    reg("-gaccel_global",&action);
    reg("-hookcommand",(void *)command);
    action.accel.cmd=0;
    reg=nullptr;
}
}
