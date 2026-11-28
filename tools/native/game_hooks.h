#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

namespace GameHooks {
    bool Install();
    void Uninstall();
    // Called from Overlay menu (executed safely on game main thread)
    void RequestToggleBladeMode();
    void ApplyLiveSlowMoIfActive();
    void RequestResetBladePanel(int targetBladeType);
}
