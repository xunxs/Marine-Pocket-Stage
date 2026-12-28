// Exercise the shipped canvas against a hidden, same-thread Win32 test ruler.
// No REAPER installation, project or display settings are required.
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cwchar>
#include <cstring>
#include <initializer_list>

static int lanes;
static bool dark;

static COLORREF header() { return dark ? RGB(33,58,81) : RGB(247,189,211); }
static COLORREF bars() { return dark ? RGB(48,54,83) : RGB(119,103,174); }
static constexpr COLORREF caption = RGB(110,50,78), tick = RGB(253,248,252);
static COLORREF selection() { return dark ? RGB(97,83,122) : RGB(172,117,173); }

static LRESULT CALLBACK timeline(HWND hwnd, UINT m, WPARAM w, LPARAM l) {
    if (m != WM_PRINTCLIENT) return DefWindowProcW(hwnd,m,w,l);
    HDC dc = reinterpret_cast<HDC>(w);
    RECT rect{};
    GetClientRect(hwnd,&rect);
    auto fill = [&](int x, int y, int r, int b, COLORREF c) {
        RECT rc{x,y,r,b};
        HBRUSH brush = CreateSolidBrush(c);
        FillRect(dc,&rc,brush);
        DeleteObject(brush);
    };
    fill(0,0,rect.right,lanes,header());
    if (lanes >= 13)
        fill(0,12,rect.right,13,dark ? RGB(54,48,77) : RGB(255,212,226));
    if (lanes > 26)
        fill(0,26,rect.right,lanes,dark ? RGB(73,55,89) : RGB(251,201,220));
    fill(0,lanes,rect.right,rect.bottom,bars());
    fill(100,0,156,std::min(11,lanes),caption);
    fill(205,lanes,206,rect.bottom,tick);
    fill(269,lanes,345,rect.bottom-1,selection());
    return 0;
}

int wmain(int argc, wchar_t** argv) {
    if (argc != 2) return 2;
    WNDCLASSW wc{};
    wc.hInstance = GetModuleHandleW(nullptr);
    auto create = [&](const wchar_t* name, HWND parent, UINT_PTR id, WNDPROC proc) {
        wc.lpfnWndProc = proc;
        wc.lpszClassName = name;
        if (!RegisterClassW(&wc)) {
            std::fwprintf(stderr,L"%ls registration failed (%lu)\n",name,GetLastError());
            std::abort();
        }
        HWND child = CreateWindowW(name,L"Ruler QA",parent ? WS_CHILD : WS_OVERLAPPED,
                     0,0,3460,300,parent,reinterpret_cast<HMENU>(id),wc.hInstance,nullptr);
        assert(child);
        return child;
    };
    HWND main = create(L"REAPERwnd",nullptr,0,DefWindowProcW);
    create(L"REAPERTrackListWindow",main,1000,DefWindowProcW);
    HWND time = create(L"REAPERTimeDisplay",main,1005,timeline);
    HMODULE dll = LoadLibraryW(argv[1]);
    assert(dll);
    auto call = [&](const char* name) {
        auto proc = GetProcAddress(dll,name);
        int (*fn)(void*) = nullptr;
        static_assert(sizeof(fn) == sizeof(proc));
        std::memcpy(&fn,&proc,sizeof(fn));
        assert(fn);
        fn(&wc);
    };
    HDC screen = GetDC(nullptr), dc = CreateCompatibleDC(screen);
    HBITMAP bitmap = CreateCompatibleBitmap(screen,3460,134);
    assert(bitmap && dc);
    auto original = SelectObject(dc,bitmap);
    int cases = 0;
    for (int width : {391,820,1540,2180,3460}) {
        for (int edge : {2,14,26,38,50,69}) {
            lanes = edge;
            int height = lanes < 60 ? 76 : 134;
            assert(SetWindowPos(time,nullptr,0,0,width,height,SWP_NOZORDER));
            for (bool night : {false,true}) {
                dark = night;
                auto frame = [&](bool enabled) {
                    SendMessageW(time,WM_PRINTCLIENT,reinterpret_cast<WPARAM>(dc),PRF_CLIENT);
                    assert(GetPixel(dc,121,1) == caption);
                    assert(GetPixel(dc,205,height-4) == tick);
                    assert(GetPixel(dc,283,height-4) == selection());
                    assert((GetPixel(dc,23,height-4) != bars()) == enabled);
                    COLORREF top = GetPixel(dc,6,1);
                    assert((top != header()) == enabled);
                    return top;
                };
                call("Ruler");
                auto first = frame(true);
                call("RulerQuiet");
                assert(frame(true) != first);
                call("Ruler");
                assert(frame(true) == first);
                call("RulerOff");
                frame(false);
                ++cases;
            }
        }
    }
    assert(FreeLibrary(dll));
    SelectObject(dc,original);
    DeleteObject(bitmap);
    DeleteDC(dc);
    ReleaseDC(nullptr,screen);
    DestroyWindow(main);
    std::printf("%d day/night ruler configurations passed\n",cases);
    return 0;
}
