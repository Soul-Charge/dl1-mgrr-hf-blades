#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

namespace OverlayDX11 {
    void IgniteIai();
    bool Install();
    void Uninstall();
    bool IsMenuOpen();
}
