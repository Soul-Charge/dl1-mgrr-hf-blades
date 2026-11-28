#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdio>
#include <cstring>

#include "config.h"
#include "game_hooks.h"
#include "overlay_dx11.h"

namespace {

HMODULE g_realAvi = nullptr;
HMODULE g_selfMod = nullptr;
HANDLE g_initThread = nullptr;

HMODULE EnsureRealAvi() {
    if (g_realAvi) return g_realAvi;
    wchar_t sysDir[MAX_PATH] = {};
    UINT n = GetSystemDirectoryW(sysDir, MAX_PATH);
    if (n > 0 && n < MAX_PATH - 16) {
        wcscat(sysDir, L"\\avifil32.dll");
        g_realAvi = LoadLibraryW(sysDir);
    }
    return g_realAvi;
}

template <typename Fn>
Fn GetRealProc(const char* name) {
    HMODULE h = EnsureRealAvi();
    return h ? reinterpret_cast<Fn>(GetProcAddress(h, name)) : nullptr;
}

DWORD WINAPI InitThreadProc(LPVOID) {
    char gameDir[MAX_PATH] = {};
    GetModuleFileNameA(nullptr, gameDir, MAX_PATH);
    char* slash = std::strrchr(gameDir, '\\');
    if (slash) *slash = '\0';

    LogInit(gameDir);
    LogMsg("Loaded via avifil32.dll proxy in: %s", gameDir);
    LoadConfig();

    // Wait for engine_x64_rwdi.dll and gamedll_x64_rwdi.dll to be mapped
    for (int i = 0; i < 120; ++i) {
        if (GetModuleHandleA("engine_x64_rwdi.dll") && GetModuleHandleA("gamedll_x64_rwdi.dll")) {
            break;
        }
        Sleep(100);
    }
    Sleep(500);

    GameHooks::Install();
    OverlayDX11::Install();

    LogMsg("Init complete: anim=%d wmc=%d dmg=%d armor=%d dur=%d pnl=%d slt=%d overlay=%d",
           g_state.hookAnimOk ? 1 : 0,
           g_state.hookWmcOk ? 1 : 0,
           g_state.hookDmgOk ? 1 : 0,
           g_state.hookArmorOk ? 1 : 0,
           g_state.hookDurabilityOk ? 1 : 0,
           g_state.hookPanelDmgOk ? 1 : 0,
           g_state.hookNoSlotsOk ? 1 : 0,
           g_state.hookOverlayOk ? 1 : 0);
    return 0;
}

} // namespace

// =========================================================================
// Clean Proxy Exports -> System32\avifil32.dll
// =========================================================================
extern "C" {

void WINAPI Proxy_AVIFileInit() {
    if (auto fn = GetRealProc<void(WINAPI*)()>("AVIFileInit")) fn();
}

void WINAPI Proxy_AVIFileExit() {
    if (auto fn = GetRealProc<void(WINAPI*)()>("AVIFileExit")) fn();
}

HRESULT WINAPI Proxy_AVIFileOpenA(void* ppfile, const char* szFile, UINT uMode, void* lpHandler) {
    if (auto fn = GetRealProc<HRESULT(WINAPI*)(void*, const char*, UINT, void*)>("AVIFileOpenA"))
        return fn(ppfile, szFile, uMode, lpHandler);
    return E_FAIL;
}

ULONG WINAPI Proxy_AVIFileRelease(void* pfile) {
    if (auto fn = GetRealProc<ULONG(WINAPI*)(void*)>("AVIFileRelease"))
        return fn(pfile);
    return 0;
}

HRESULT WINAPI Proxy_AVIFileCreateStreamA(void* pfile, void* ppavi, void* psi) {
    if (auto fn = GetRealProc<HRESULT(WINAPI*)(void*, void*, void*)>("AVIFileCreateStreamA"))
        return fn(pfile, ppavi, psi);
    return E_FAIL;
}

HRESULT WINAPI Proxy_AVIStreamSetFormat(void* pavi, LONG lPos, void* lpFormat, LONG cbFormat) {
    if (auto fn = GetRealProc<HRESULT(WINAPI*)(void*, LONG, void*, LONG)>("AVIStreamSetFormat"))
        return fn(pavi, lPos, lpFormat, cbFormat);
    return E_FAIL;
}

HRESULT WINAPI Proxy_AVIStreamWrite(void* pavi, LONG lStart, LONG lSamples, void* lpBuffer,
                                    LONG cbBuffer, DWORD dwFlags, LONG* plSampWritten, LONG* plBytesWritten) {
    if (auto fn = GetRealProc<HRESULT(WINAPI*)(void*, LONG, LONG, void*, LONG, DWORD, LONG*, LONG*)>("AVIStreamWrite"))
        return fn(pavi, lStart, lSamples, lpBuffer, cbBuffer, dwFlags, plSampWritten, plBytesWritten);
    return E_FAIL;
}

ULONG WINAPI Proxy_AVIStreamRelease(void* pavi) {
    if (auto fn = GetRealProc<ULONG(WINAPI*)(void*)>("AVIStreamRelease"))
        return fn(pavi);
    return 0;
}

} // extern "C"

BOOL WINAPI DllMain(HINSTANCE hinst, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        g_selfMod = hinst;
        DisableThreadLibraryCalls(hinst);
        g_initThread = CreateThread(nullptr, 0, InitThreadProc, nullptr, 0, nullptr);
    } else if (reason == DLL_PROCESS_DETACH) {
        OverlayDX11::Uninstall();
        GameHooks::Uninstall();
        if (g_realAvi) {
            FreeLibrary(g_realAvi);
            g_realAvi = nullptr;
        }
    }
    return TRUE;
}
