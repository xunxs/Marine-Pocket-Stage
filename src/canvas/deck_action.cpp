// Tiny host-loaded action. The graphics library can still unload independently.
#include "deck_action.h"
struct Host {
    int version;
    void *window;
    int (*reg)(const char *,void *);
    void *(*function)(const char *);
};
extern "C" __declspec(dllexport) int ReaperPluginEntry(void *,Host *host) {
    if (!host) { marine_deck::unload(); return 0; }
    return host->version==0x20e && marine_deck::install(host->reg,host->function);
}
