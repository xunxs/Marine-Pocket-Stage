// Tiny host-loaded action. The graphics library can still unload independently.
#include "deck_action.h"
#include <string_view>
struct Host {
    int version;
    void *window;
    int (*reg)(const char *,void *);
    void *(*function)(const char *);
};
// The isolated MCP worker installs this binary under its own name, in its
// private profile. It has no panel or hotkeys. Render.lua owns the Trial for
// one synchronous render and verifies and releases it before accepting PCM.
static bool worker;
static bool renderProfile(void *module,Host *host) {
    wchar_t name[32768];
    const auto n=GetModuleFileNameW(static_cast<HMODULE>(module),name,32768);
    if (!n || n>=32768) return false;
    std::wstring_view dll(name,n);
    constexpr std::wstring_view suffix=L"\\UserPlugins\\reaper_marine_in_mix.dll";
    if (dll.size()<=suffix.size() || dll.substr(dll.size()-suffix.size())!=suffix) return false;
    auto root=reinterpret_cast<const char *(*)()>(host->function("GetResourcePath"));
    const char *path=root ? root() : nullptr;
    if (!path || !std::strstr(path,"\\MarineMCP\\Render-")) return false;
    wchar_t profile[32768];
    return MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,path,-1,profile,32768)>0 &&
           dll.substr(0,dll.size()-suffix.size())==profile;
}
extern "C" __declspec(dllexport) int ReaperPluginEntry(void *module,Host *host) {
    if (!host) {
        if (worker) { marine_compare::shutdown(); marine_preview::unload(); }
        else marine_deck::unload();
        return 0;
    }
    if (host->version==0x20e && renderProfile(module,host)) {
        worker=true;
        marine_preview::install(host->reg,host->function);
        marine_compare::setup(host->reg,host->function,true);
        if (marine_compare::registration) return 1;
        marine_preview::unload();
        return 0;
    }
    return host->version==0x20e && marine_deck::install(host->reg,host->function);
}
