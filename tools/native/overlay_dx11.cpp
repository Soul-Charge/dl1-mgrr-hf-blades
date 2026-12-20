#include "overlay_dx11.h"
#include "config.h"
#include "game_hooks.h"
#include "iai_fx.h"
#include <atomic>

#include <d3d11.h>
#include <dxgi.h>
#include <d3dcompiler.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <vector>

namespace {

struct Vertex2D {
    float x, y;
    float r, g, b, a;
};

constexpr size_t MAX_VERTS = 65536;

// Minimal 5x7 uppercase/digits/symbols bitmap font (5 columns x 7 rows, bit 4=left .. bit 0=right)
struct Glyph5x7 {
    char ch;
    uint8_t rows[7];
};

const uint8_t* LookupGlyph(char c) {
    if (c >= 'a' && c <= 'z') c = static_cast<char>(c - 'a' + 'A');
    static const Glyph5x7 kFont[] = {
        {' ', {0x00,0x00,0x00,0x00,0x00,0x00,0x00}},
        {'0', {0x0E,0x11,0x13,0x15,0x19,0x11,0x0E}},
        {'1', {0x04,0x0C,0x04,0x04,0x04,0x04,0x0E}},
        {'2', {0x0E,0x11,0x01,0x06,0x08,0x10,0x1F}},
        {'3', {0x1F,0x02,0x04,0x02,0x01,0x11,0x0E}},
        {'4', {0x02,0x06,0x0A,0x12,0x1F,0x02,0x02}},
        {'5', {0x1F,0x10,0x1E,0x01,0x01,0x11,0x0E}},
        {'6', {0x06,0x08,0x10,0x1E,0x11,0x11,0x0E}},
        {'7', {0x1F,0x01,0x02,0x04,0x08,0x08,0x08}},
        {'8', {0x0E,0x11,0x11,0x0E,0x11,0x11,0x0E}},
        {'9', {0x0E,0x11,0x11,0x0F,0x01,0x02,0x0C}},
        {'A', {0x0E,0x11,0x11,0x1F,0x11,0x11,0x11}},
        {'B', {0x1E,0x11,0x11,0x1E,0x11,0x11,0x1E}},
        {'C', {0x0E,0x11,0x10,0x10,0x10,0x11,0x0E}},
        {'D', {0x1C,0x12,0x11,0x11,0x11,0x12,0x1C}},
        {'E', {0x1F,0x10,0x10,0x1E,0x10,0x10,0x1F}},
        {'F', {0x1F,0x10,0x10,0x1E,0x10,0x10,0x10}},
        {'G', {0x0E,0x11,0x10,0x17,0x11,0x11,0x0F}},
        {'H', {0x11,0x11,0x11,0x1F,0x11,0x11,0x11}},
        {'I', {0x0E,0x04,0x04,0x04,0x04,0x04,0x0E}},
        {'J', {0x07,0x02,0x02,0x02,0x02,0x12,0x0C}},
        {'K', {0x11,0x12,0x14,0x18,0x14,0x12,0x11}},
        {'L', {0x10,0x10,0x10,0x10,0x10,0x10,0x1F}},
        {'M', {0x11,0x1B,0x15,0x15,0x11,0x11,0x11}},
        {'N', {0x11,0x11,0x19,0x15,0x13,0x11,0x11}},
        {'O', {0x0E,0x11,0x11,0x11,0x11,0x11,0x0E}},
        {'P', {0x1E,0x11,0x11,0x1E,0x10,0x10,0x10}},
        {'Q', {0x0E,0x11,0x11,0x11,0x15,0x12,0x0D}},
        {'R', {0x1E,0x11,0x11,0x1E,0x14,0x12,0x11}},
        {'S', {0x0F,0x10,0x10,0x0E,0x01,0x01,0x1E}},
        {'T', {0x1F,0x04,0x04,0x04,0x04,0x04,0x04}},
        {'U', {0x11,0x11,0x11,0x11,0x11,0x11,0x0E}},
        {'V', {0x11,0x11,0x11,0x11,0x11,0x0A,0x04}},
        {'W', {0x11,0x11,0x11,0x15,0x15,0x1B,0x11}},
        {'X', {0x11,0x11,0x0A,0x04,0x0A,0x11,0x11}},
        {'Y', {0x11,0x11,0x0A,0x04,0x04,0x04,0x04}},
        {'Z', {0x1F,0x01,0x02,0x04,0x08,0x10,0x1F}},
        {'.', {0x00,0x00,0x00,0x00,0x00,0x0C,0x0C}},
        {':', {0x00,0x0C,0x0C,0x00,0x0C,0x0C,0x00}},
        {'-', {0x00,0x00,0x00,0x1F,0x00,0x00,0x00}},
        {'+', {0x00,0x04,0x04,0x1F,0x04,0x04,0x00}},
        {'*', {0x00,0x15,0x0E,0x1F,0x0E,0x15,0x00}},
        {'/', {0x01,0x02,0x02,0x04,0x08,0x08,0x10}},
        {'[', {0x0E,0x08,0x08,0x08,0x08,0x08,0x0E}},
        {']', {0x0E,0x02,0x02,0x02,0x02,0x02,0x0E}},
        {'(', {0x02,0x04,0x08,0x08,0x08,0x04,0x02}},
        {')', {0x08,0x04,0x02,0x02,0x02,0x04,0x08}},
        {'|', {0x04,0x04,0x04,0x04,0x04,0x04,0x04}},
        {'%', {0x18,0x19,0x02,0x04,0x08,0x13,0x03}},
        {'=', {0x00,0x00,0x1F,0x00,0x1F,0x00,0x00}},
        {'<', {0x02,0x04,0x08,0x10,0x08,0x04,0x02}},
        {'>', {0x08,0x04,0x02,0x01,0x02,0x04,0x08}},
        {'!', {0x04,0x04,0x04,0x04,0x04,0x00,0x04}},
        {'?', {0x0E,0x11,0x01,0x06,0x04,0x00,0x04}},
        {'_', {0x00,0x00,0x00,0x00,0x00,0x00,0x1F}},
        {',', {0x00,0x00,0x00,0x00,0x00,0x04,0x08}},
    };
    for (const auto& g : kFont) {
        if (g.ch == c) return g.rows;
    }
    return kFont[0].rows;
}

using FnPresent = HRESULT (STDMETHODCALLTYPE*)(IDXGISwapChain*, UINT, UINT);
using FnResizeBuffers = HRESULT (STDMETHODCALLTYPE*)(IDXGISwapChain*, UINT, UINT, UINT, DXGI_FORMAT, UINT);

void** g_swapVtbl = nullptr;
FnPresent g_origPresent = nullptr;
FnResizeBuffers g_origResize = nullptr;
bool g_vtableHooked = false;
thread_local bool g_inPresent = false;
thread_local bool g_inResize = false;

// Process-wide DXGI vtable coordination across sibling DL1 mods (winmm.dll,
// msacm32.dll, avifil32.dll). Guarantees dummy D3D11CreateDeviceAndSwapChain
// runs at most once per process before vtable[8]/[13] are patched, preventing
// Steam GameOverlayRenderer64 from capturing a mod hook as its original Present
// and forming a Present cycle that turns into a 0-frame black screen.
void** TryReadSharedSwapChainVTable() {
    char buf[64] = {};
    DWORD n = GetEnvironmentVariableA("DL1_MOD_DXGI_VTBL", buf, static_cast<DWORD>(sizeof(buf)));
    if (n == 0 || n >= sizeof(buf)) return nullptr;
    unsigned long pid = 0;
    unsigned long long ptr = 0;
    if (std::sscanf(buf, "%lu:%llx", &pid, &ptr) != 2) return nullptr;
    if (pid != GetCurrentProcessId() || ptr == 0) return nullptr;
    void* raw = reinterpret_cast<void*>(static_cast<uintptr_t>(ptr));
    MEMORY_BASIC_INFORMATION mbi = {};
    if (!VirtualQuery(raw, &mbi, sizeof(mbi))) return nullptr;
    if (mbi.State != MEM_COMMIT) return nullptr;
    DWORD prot = mbi.Protect & 0xFFu;
    if (prot != PAGE_READONLY && prot != PAGE_READWRITE &&
        prot != PAGE_EXECUTE_READ && prot != PAGE_EXECUTE_READWRITE) {
        return nullptr;
    }
    return reinterpret_cast<void**>(raw);
}

void PublishSharedSwapChainVTable(void** vtbl) {
    if (!vtbl) return;
    char buf[64] = {};
    std::snprintf(buf, sizeof(buf), "%lu:%llx",
                  static_cast<unsigned long>(GetCurrentProcessId()),
                  static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(vtbl)));
    SetEnvironmentVariableA("DL1_MOD_DXGI_VTBL", buf);
}

ID3D11Device* g_dev = nullptr;
ID3D11DeviceContext* g_ctx = nullptr;
ID3D11RenderTargetView* g_rtv = nullptr;
ID3D11VertexShader* g_vs = nullptr;
ID3D11PixelShader* g_ps = nullptr;
ID3D11InputLayout* g_il = nullptr;
ID3D11Buffer* g_vb = nullptr;
ID3D11BlendState* g_blend = nullptr;
ID3D11RasterizerState* g_rs = nullptr;
ID3D11DepthStencilState* g_dss = nullptr;

HWND g_hwnd = nullptr;
WNDPROC g_origWndProc = nullptr;
float g_screenW = 1920.0f;
float g_screenH = 1080.0f;

bool g_menuOpen = false;
int g_selectedRow = 0;
int g_draggingRow = -1;
float g_mouseX = 400.0f;
float g_mouseY = 300.0f;
bool g_mouseDown = false;
bool g_mouseJustPressed = false;
bool g_menuKeyWasDown = false;

std::vector<Vertex2D> g_verts;
std::atomic<ULONGLONG> g_ignition{0};

void PushQuad(float x, float y, float w, float h, float r, float g, float b, float a) {
    if (g_verts.size() + 6 > MAX_VERTS) return;
    float x0 = (x / g_screenW) * 2.0f - 1.0f;
    float x1 = ((x + w) / g_screenW) * 2.0f - 1.0f;
    float y0 = 1.0f - (y / g_screenH) * 2.0f;
    float y1 = 1.0f - ((y + h) / g_screenH) * 2.0f;
    g_verts.push_back({x0, y0, r, g, b, a});
    g_verts.push_back({x1, y0, r, g, b, a});
    g_verts.push_back({x1, y1, r, g, b, a});
    g_verts.push_back({x0, y0, r, g, b, a});
    g_verts.push_back({x1, y1, r, g, b, a});
    g_verts.push_back({x0, y1, r, g, b, a});
}

void PushQuadAlphaGrad(float x, float y, float w, float h, float r, float g, float b,
                       float aTL, float aTR, float aBR, float aBL) {
    if (g_verts.size() + 6 > MAX_VERTS) return;
    float x0 = (x / g_screenW) * 2.0f - 1.0f;
    float x1 = ((x + w) / g_screenW) * 2.0f - 1.0f;
    float y0 = 1.0f - (y / g_screenH) * 2.0f;
    float y1 = 1.0f - ((y + h) / g_screenH) * 2.0f;
    g_verts.push_back({x0, y0, r, g, b, aTL});
    g_verts.push_back({x1, y0, r, g, b, aTR});
    g_verts.push_back({x1, y1, r, g, b, aBR});
    g_verts.push_back({x0, y0, r, g, b, aTL});
    g_verts.push_back({x1, y1, r, g, b, aBR});
    g_verts.push_back({x0, y1, r, g, b, aBL});
}

void PushRectOutline(float x, float y, float w, float h, float t, float r, float g, float b, float a) {
    PushQuad(x, y, w, t, r, g, b, a);
    PushQuad(x, y + h - t, w, t, r, g, b, a);
    PushQuad(x, y, t, h, r, g, b, a);
    PushQuad(x + w - t, y, t, h, r, g, b, a);
}

void PushText(float x, float y, float scale, const char* text, float r, float g, float b, float a) {
    if (!text) return;
    float cx = x;
    for (const char* p = text; *p; ++p) {
        const uint8_t* rows = LookupGlyph(*p);
        for (int row = 0; row < 7; ++row) {
            uint8_t bits = rows[row];
            if (!bits) continue;
            for (int col = 0; col < 5; ++col) {
                if (bits & (1u << (4 - col))) {
                    PushQuad(cx + col * scale, y + row * scale, scale, scale, r, g, b, a);
                }
            }
        }
        cx += 6.0f * scale;
    }
}

bool PointInRect(float px, float py, float x, float y, float w, float h) {
    return px >= x && px <= x + w && py >= y && py <= y + h;
}

// Menu panel layout
constexpr float PANEL_X = 32.0f;
constexpr float PANEL_Y = 36.0f;
constexpr float PANEL_W = 600.0f;
constexpr float PANEL_H = 620.0f;

int g_confirmResetBlade = 0; // 0=none, 1=HF, 2=Murasama
ULONGLONG g_confirmResetUntilMs = 0;

enum RowKind { ROW_SLIDER_F, ROW_SLIDER_I, ROW_BOOL, ROW_ACTION };

struct MenuRow {
    const char* label;
    RowKind kind;
    float* fPtr;
    int* iPtr;
    bool* bPtr;
    float minV, maxV, stepV;
    const char* unit;
    int actionId;
};

void CancelConfirmations() {
    g_confirmResetBlade = 0;
}

void ResetDefaults() {
    float keepHfAbs = g_cfg.hfBladeAbsorbedDmg;
    float keepMuraAbs = g_cfg.murasamaAbsorbedDmg;
    bool keepMenu = g_cfg.enableTuningMenu;
    ModConfig def;
    g_cfg = def;
    g_cfg.hfBladeAbsorbedDmg = keepHfAbs;
    g_cfg.murasamaAbsorbedDmg = keepMuraAbs;
    g_cfg.enableTuningMenu = keepMenu;
    GameHooks::ApplyLiveSlowMoIfActive();
    SetStatusToast("TUNING DEFAULTS RESTORED", 1800);
}

void TriggerMenuAction(int actionId) {
    ULONGLONG now = GetTickCount64();
    if (actionId == 1) {
        SaveConfig();
        SetStatusToast("SAVED TO MGRR_BLADES.INI", 2000);
    } else if (actionId == 2) {
        ResetDefaults();
    } else if (actionId == 3) {
        GameHooks::RequestToggleBladeMode();
    } else if (actionId == 5 || actionId == 6) {
        int targetBlade = (actionId == 5) ? 1 : 2;
        if (g_confirmResetBlade != targetBlade || now > g_confirmResetUntilMs) {
            g_confirmResetBlade = targetBlade;
            g_confirmResetUntilMs = now + 4000;
            SetStatusToast((targetBlade == 1)
                ? "CLICK AGAIN TO RESET HF BLADE DMG"
                : "CLICK AGAIN TO RESET MURASAMA DMG", 2200);
        } else {
            CancelConfirmations();
            GameHooks::RequestResetBladePanel(targetBlade);
        }
    }
}

LRESULT CALLBACK Hook_WndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (g_menuOpen) {
        if (msg == WM_MOUSEMOVE) {
            g_mouseX = static_cast<float>(static_cast<short>(LOWORD(lp)));
            g_mouseY = static_cast<float>(static_cast<short>(HIWORD(lp)));
        } else if (msg == WM_LBUTTONDOWN) {
            g_mouseX = static_cast<float>(static_cast<short>(LOWORD(lp)));
            g_mouseY = static_cast<float>(static_cast<short>(HIWORD(lp)));
            g_mouseDown = true;
            g_mouseJustPressed = true;
            if (PointInRect(g_mouseX, g_mouseY, PANEL_X, PANEL_Y, PANEL_W, PANEL_H)) {
                return 0; // Swallow click inside tuning panel
            }
        } else if (msg == WM_LBUTTONUP) {
            g_mouseDown = false;
            g_draggingRow = -1;
            if (PointInRect(g_mouseX, g_mouseY, PANEL_X, PANEL_Y, PANEL_W, PANEL_H)) {
                return 0;
            }
        } else if (msg == WM_KEYDOWN || msg == WM_KEYUP || msg == WM_CHAR) {
            if (msg == WM_KEYDOWN && wp == VK_ESCAPE) {
                g_menuOpen = false;
                g_draggingRow = -1;
                CancelConfirmations();
                return 0;
            }
            if (wp == VK_RETURN || wp == VK_UP || wp == VK_DOWN || wp == VK_LEFT || wp == VK_RIGHT ||
                (msg == WM_CHAR && (wp == '\r' || wp == '\n'))) {
                return 0; // Prevent Enter/Arrows inside F8 menu from opening game chat
            }
        }
    }
    return CallWindowProcW(g_origWndProc, hwnd, msg, wp, lp);
}

void ReleaseRenderTarget() {
    if (g_rtv) { g_rtv->Release(); g_rtv = nullptr; }
}

void ReleaseResources() {
    ReleaseRenderTarget();
    if (g_vb) { g_vb->Release(); g_vb = nullptr; }
    if (g_il) { g_il->Release(); g_il = nullptr; }
    if (g_vs) { g_vs->Release(); g_vs = nullptr; }
    if (g_ps) { g_ps->Release(); g_ps = nullptr; }
    if (g_blend) { g_blend->Release(); g_blend = nullptr; }
    if (g_rs) { g_rs->Release(); g_rs = nullptr; }
    if (g_dss) { g_dss->Release(); g_dss = nullptr; }
    if (g_ctx) { g_ctx->Release(); g_ctx = nullptr; }
    if (g_dev) { g_dev->Release(); g_dev = nullptr; }
}

bool InitD3DResources(IDXGISwapChain* sc) {
    if (!g_dev) {
        if (FAILED(sc->GetDevice(__uuidof(ID3D11Device), reinterpret_cast<void**>(&g_dev))) || !g_dev)
            return false;
        g_dev->GetImmediateContext(&g_ctx);
        if (!g_ctx) return false;
    }

    DXGI_SWAP_CHAIN_DESC desc{};
    if (SUCCEEDED(sc->GetDesc(&desc))) {
        g_screenW = static_cast<float>(desc.BufferDesc.Width > 0 ? desc.BufferDesc.Width : 1920);
        g_screenH = static_cast<float>(desc.BufferDesc.Height > 0 ? desc.BufferDesc.Height : 1080);
        if (!g_hwnd && desc.OutputWindow) {
            g_hwnd = desc.OutputWindow;
            g_origWndProc = reinterpret_cast<WNDPROC>(
                SetWindowLongPtrW(g_hwnd, GWLP_WNDPROC, reinterpret_cast<LONG_PTR>(&Hook_WndProc)));
            LogMsg("DX11 Overlay bound to HWND=%p (%.0fx%.0f)", g_hwnd, g_screenW, g_screenH);
        }
    }

    if (!g_rtv) {
        ID3D11Texture2D* bb = nullptr;
        if (SUCCEEDED(sc->GetBuffer(0, __uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&bb))) && bb) {
            g_dev->CreateRenderTargetView(bb, nullptr, &g_rtv);
            bb->Release();
        }
    }

    if (!g_vs) {
        HMODULE hComp = LoadLibraryA("d3dcompiler_47.dll");
        if (!hComp) hComp = LoadLibraryA("d3dcompiler_43.dll");
        if (!hComp) {
            LogMsg("d3dcompiler DLL not found; overlay disabled");
            return false;
        }
        using FnD3DCompile = HRESULT (WINAPI*)(LPCVOID, SIZE_T, LPCSTR, const D3D_SHADER_MACRO*,
                                               ID3DInclude*, LPCSTR, LPCSTR, UINT, UINT, ID3DBlob**, ID3DBlob**);
        auto fnCompile = reinterpret_cast<FnD3DCompile>(GetProcAddress(hComp, "D3DCompile"));
        if (!fnCompile) return false;

        static const char kShaderSrc[] =
            "struct VSIn { float2 pos : POSITION; float4 col : COLOR; };\n"
            "struct PSIn { float4 pos : SV_POSITION; float4 col : COLOR; };\n"
            "PSIn VSMain(VSIn i) { PSIn o; o.pos = float4(i.pos, 0.0, 1.0); o.col = i.col; return o; }\n"
            "float4 PSMain(PSIn i) : SV_TARGET { return i.col; }\n";

        ID3DBlob* vsBlob = nullptr;
        ID3DBlob* psBlob = nullptr;
        if (FAILED(fnCompile(kShaderSrc, sizeof(kShaderSrc) - 1, nullptr, nullptr, nullptr,
                             "VSMain", "vs_4_0", 0, 0, &vsBlob, nullptr)))
            return false;
        if (FAILED(fnCompile(kShaderSrc, sizeof(kShaderSrc) - 1, nullptr, nullptr, nullptr,
                             "PSMain", "ps_4_0", 0, 0, &psBlob, nullptr))) {
            vsBlob->Release();
            return false;
        }

        g_dev->CreateVertexShader(vsBlob->GetBufferPointer(), vsBlob->GetBufferSize(), nullptr, &g_vs);
        g_dev->CreatePixelShader(psBlob->GetBufferPointer(), psBlob->GetBufferSize(), nullptr, &g_ps);

        D3D11_INPUT_ELEMENT_DESC ied[2] = {
            {"POSITION", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 0, D3D11_INPUT_PER_VERTEX_DATA, 0},
            {"COLOR", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 8, D3D11_INPUT_PER_VERTEX_DATA, 0},
        };
        g_dev->CreateInputLayout(ied, 2, vsBlob->GetBufferPointer(), vsBlob->GetBufferSize(), &g_il);
        vsBlob->Release();
        psBlob->Release();

        D3D11_BUFFER_DESC bd{};
        bd.Usage = D3D11_USAGE_DYNAMIC;
        bd.ByteWidth = static_cast<UINT>(MAX_VERTS * sizeof(Vertex2D));
        bd.BindFlags = D3D11_BIND_VERTEX_BUFFER;
        bd.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
        g_dev->CreateBuffer(&bd, nullptr, &g_vb);

        D3D11_BLEND_DESC bld{};
        bld.RenderTarget[0].BlendEnable = TRUE;
        bld.RenderTarget[0].SrcBlend = D3D11_BLEND_SRC_ALPHA;
        bld.RenderTarget[0].DestBlend = D3D11_BLEND_INV_SRC_ALPHA;
        bld.RenderTarget[0].BlendOp = D3D11_BLEND_OP_ADD;
        bld.RenderTarget[0].SrcBlendAlpha = D3D11_BLEND_ONE;
        bld.RenderTarget[0].DestBlendAlpha = D3D11_BLEND_INV_SRC_ALPHA;
        bld.RenderTarget[0].BlendOpAlpha = D3D11_BLEND_OP_ADD;
        bld.RenderTarget[0].RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_ALL;
        g_dev->CreateBlendState(&bld, &g_blend);

        D3D11_RASTERIZER_DESC rsd{};
        rsd.FillMode = D3D11_FILL_SOLID;
        rsd.CullMode = D3D11_CULL_NONE;
        rsd.ScissorEnable = FALSE;
        rsd.DepthClipEnable = FALSE;
        g_dev->CreateRasterizerState(&rsd, &g_rs);

        D3D11_DEPTH_STENCIL_DESC dsd{};
        dsd.DepthEnable = FALSE;
        dsd.DepthWriteMask = D3D11_DEPTH_WRITE_MASK_ZERO;
        dsd.StencilEnable = FALSE;
        g_dev->CreateDepthStencilState(&dsd, &g_dss);
    }

    return g_rtv && g_vs && g_ps && g_il && g_vb && g_blend && g_rs && g_dss;
}

void HandleKeyboardMenuNav(MenuRow* rows, int rowCount) {
    static bool prevUp = false, prevDown = false, prevLeft = false, prevRight = false, prevEnter = false;
    bool up = (GetAsyncKeyState(VK_UP) & 0x8000) != 0;
    bool down = (GetAsyncKeyState(VK_DOWN) & 0x8000) != 0;
    bool left = (GetAsyncKeyState(VK_LEFT) & 0x8000) != 0;
    bool right = (GetAsyncKeyState(VK_RIGHT) & 0x8000) != 0;
    bool enter = (GetAsyncKeyState(VK_RETURN) & 0x8000) != 0;

    if (up && !prevUp) g_selectedRow = (g_selectedRow + rowCount - 1) % rowCount;
    if (down && !prevDown) g_selectedRow = (g_selectedRow + 1) % rowCount;

    auto isSpeedRow = [](const MenuRow& row) {
        return row.fPtr == &g_cfg.hfBladeSpeedMul ||
               row.fPtr == &g_cfg.murasamaSpeedMul ||
               row.fPtr == &g_cfg.bladeModeSpeedMul;
    };

    MenuRow& r = rows[g_selectedRow];
    if ((left && !prevLeft) || (right && !prevRight)) {
        float dir = (right && !prevRight) ? 1.0f : -1.0f;
        if (isSpeedRow(r) && !g_cfg.enableSpeedOverride) {
            SetStatusToast("TURN ON [SPEED OVERRIDE] FIRST", 1800);
        } else if (r.kind == ROW_SLIDER_F && r.fPtr) {
            *r.fPtr = std::max(r.minV, std::min(r.maxV, *r.fPtr + dir * r.stepV));
            if (r.fPtr == &g_cfg.bladeModeSlowMoScale) GameHooks::ApplyLiveSlowMoIfActive();
        } else if (r.kind == ROW_SLIDER_I && r.iPtr) {
            *r.iPtr = std::max(static_cast<int>(r.minV), std::min(static_cast<int>(r.maxV), *r.iPtr + static_cast<int>(dir * r.stepV)));
        } else if (r.kind == ROW_BOOL && r.bPtr) {
            *r.bPtr = !(*r.bPtr);
        }
    }
    if (enter && !prevEnter) {
        if (r.kind == ROW_BOOL && r.bPtr) {
            *r.bPtr = !(*r.bPtr);
        } else if (r.kind == ROW_ACTION) {
            TriggerMenuAction(r.actionId);
        }
    }

    prevUp = up; prevDown = down; prevLeft = left; prevRight = right; prevEnter = enter;
}

void BuildUI(ULONGLONG ignition) {
    g_verts.clear();
    ULONGLONG nowMs = GetTickCount64();
    if (ignition && nowMs - ignition < IaiFx::duration) {
        IaiFx::draw(unsigned(nowMs-ignition), g_screenW, g_screenH, unsigned(ignition),
            [](float x,float y,float r,float g,float b,float a) {
                g_verts.push_back({x,y,r,g,b,a});
            });
    }

    // Update live mouse cursor coords & click state from Win32 when menu open
    if (g_menuOpen && g_hwnd) {
        POINT pt{};
        if (GetCursorPos(&pt) && ScreenToClient(g_hwnd, &pt)) {
            g_mouseX = static_cast<float>(pt.x);
            g_mouseY = static_cast<float>(pt.y);
        }
        static bool prevAsyncLmb = false;
        HWND fg = GetForegroundWindow();
        DWORD fgPid = 0;
        if (fg) GetWindowThreadProcessId(fg, &fgPid);
        bool asyncLmb = (fgPid == GetCurrentProcessId()) && ((GetAsyncKeyState(VK_LBUTTON) & 0x8000) != 0);
        if (asyncLmb && !prevAsyncLmb) {
            g_mouseJustPressed = true;
        }
        g_mouseDown = asyncLmb;
        if (!asyncLmb) g_draggingRow = -1;
        prevAsyncLmb = asyncLmb;
    }

    // -----------------------------------------------------------------
    // 1A. Compact Battery Counter beside bottom-right weapon UI (when holding blade & not in UI menu)
    // -----------------------------------------------------------------
    if (g_cfg.showHudWhenHoldingBlade && g_state.activeBladeType != 0 && !g_state.uiMenuActive) {
        const bool isMura = (g_state.activeBladeType == 2);
        const float ar = isMura ? 1.00f : 0.14f;
        const float ag = isMura ? 0.22f : 0.88f;
        const float ab = isMura ? 0.24f : 1.00f;

        int bat = g_state.cachedBatteries < 0 ? 0 : g_state.cachedBatteries;
        bool enough = (bat >= g_cfg.bladeModeBatteryCost);

        // Scale smoothly with viewport height (1080p baseline), sit cleanly beside bottom-right weapon icon
        float uiScale = std::max(0.75f, std::min(1.8f, g_screenH / 1080.0f));
        char batBuf[16];
        std::snprintf(batBuf, sizeof(batBuf), "%d", bat);

        float textScale = 1.95f * uiScale;
        float textW = static_cast<float>(std::strlen(batBuf)) * 6.0f * textScale;
        float iconW = 11.0f * uiScale;
        float iconH = 17.0f * uiScale;
        float gap = 7.0f * uiScale;
        float padX = 10.0f * uiScale;
        float boxW = padX * 2.0f + iconW + gap + textW;
        float boxH = 26.0f * uiScale;

        // Positioned just left/above the DL1 bottom-right active weapon slot
        float bx = g_screenW - 256.0f * uiScale - boxW;
        float by = g_screenH - 54.0f * uiScale - boxH * 0.5f;

        // Subtle feathered dark pill backdrop (no hard neon box)
        float wing = 10.0f * uiScale;
        PushQuadAlphaGrad(bx - wing, by, wing, boxH, 0.02f, 0.03f, 0.05f, 0.0f, 0.46f, 0.46f, 0.0f);
        PushQuad(bx, by, boxW, boxH, 0.02f, 0.03f, 0.05f, 0.46f);
        PushQuadAlphaGrad(bx + boxW, by, wing, boxH, 0.02f, 0.03f, 0.05f, 0.46f, 0.0f, 0.0f, 0.46f);

        // Minimalist battery icon (positive terminal cap + body outline + inner charge cells)
        float ix = bx + padX;
        float iy = by + (boxH - iconH) * 0.5f;
        float capW = 5.0f * uiScale;
        float capH = 2.5f * uiScale;
        float bodyY = iy + capH;
        float bodyH = iconH - capH;
        float cr = enough ? ar : 0.92f;
        float cg = enough ? ag : 0.46f;
        float cb = enough ? ab : 0.16f;
        float ca = enough ? 0.92f : 0.72f;

        PushQuad(ix + (iconW - capW) * 0.5f, iy, capW, capH, cr, cg, cb, ca);
        PushRectOutline(ix, bodyY, iconW, bodyH, std::max(1.2f, 1.5f * uiScale), cr, cg, cb, ca);
        if (enough) {
            float inset = 2.5f * uiScale;
            float cellW = iconW - inset * 2.0f;
            float cellH = (bodyH - inset * 2.0f - 2.0f * uiScale) * 0.5f;
            PushQuad(ix + inset, bodyY + inset, cellW, cellH, cr, cg, cb, 0.85f);
            PushQuad(ix + inset, bodyY + inset + cellH + 2.0f * uiScale, cellW, cellH, cr, cg, cb, 0.85f);
        } else if (bat > 0) {
            float inset = 2.5f * uiScale;
            float cellW = iconW - inset * 2.0f;
            float cellH = (bodyH - inset * 2.0f) * 0.35f;
            PushQuad(ix + inset, bodyY + bodyH - inset - cellH, cellW, cellH, cr, cg, cb, 0.75f);
        }

        // Clean battery count text
        float tx = ix + iconW + gap;
        float ty = by + (boxH - 7.0f * textScale) * 0.5f;
        PushText(tx, ty, textScale, batBuf,
                 enough ? 0.94f : 0.96f,
                 enough ? 0.97f : 0.62f,
                 enough ? 1.00f : 0.36f,
                 enough ? 0.94f : 0.82f);
    }

    // -----------------------------------------------------------------
    // 1B. Minimalist Blade Mode HUD (Plan A: subtle screen-edge vignette
    //     glow + frameless micro-bar, shown only while Blade Mode is active)
    // -----------------------------------------------------------------
    if (g_cfg.showHudWhenHoldingBlade && g_state.bladeModeActive) {
        const bool isMura = (g_state.activeBladeType == 2);
        const float ar = isMura ? 1.00f : 0.12f;
        const float ag = isMura ? 0.16f : 0.88f;
        const float ab = isMura ? 0.20f : 1.00f;

        float rem = g_state.bladeModeRemaining;
        float ratio = (g_cfg.bladeModeDurationSec > 0.1f)
            ? std::max(0.0f, std::min(1.0f, rem / g_cfg.bladeModeDurationSec))
            : 0.0f;

        // Gentle breathing pulse; faster warning shimmer during final 2.0s
        float pulse = (rem <= 2.0f)
            ? (0.48f + 0.52f * std::sin(rem * 14.0f))
            : (0.86f + 0.14f * std::sin(static_cast<float>(nowMs) * 0.0045f));

        // Soft screen-edge glow (4 gradient bands fading to 0 inward)
        float vEdgeH = std::max(28.0f, g_screenH * 0.036f);
        float vEdgeW = std::max(36.0f, g_screenW * 0.028f);
        float aTB = 0.16f * pulse;
        float aLR = 0.13f * pulse;
        PushQuadAlphaGrad(0.0f, 0.0f, g_screenW, vEdgeH, ar, ag, ab, aTB, aTB, 0.0f, 0.0f);
        PushQuadAlphaGrad(0.0f, g_screenH - vEdgeH, g_screenW, vEdgeH, ar, ag, ab, 0.0f, 0.0f, aTB, aTB);
        PushQuadAlphaGrad(0.0f, 0.0f, vEdgeW, g_screenH, ar, ag, ab, aLR, 0.0f, 0.0f, aLR);
        PushQuadAlphaGrad(g_screenW - vEdgeW, 0.0f, vEdgeW, g_screenH, ar, ag, ab, 0.0f, aLR, aLR, 0.0f);

        // Frameless center-shrinking micro energy bar below crosshair
        float barW = 108.0f;
        float barH = 3.0f;
        float barX = (g_screenW - barW) * 0.5f;
        float barY = g_screenH * 0.5f + 44.0f;

        // Subtle dark track (no border)
        PushQuad(barX, barY, barW, barH, 0.02f, 0.03f, 0.05f, 0.34f);

        // Centered energy core + soft halo
        float fillW = barW * ratio;
        float fillX = barX + (barW - fillW) * 0.5f;
        if (fillW > 0.5f) {
            PushQuad(fillX - 2.0f, barY - 2.0f, fillW + 4.0f, barH + 4.0f, ar, ag, ab, 0.16f * pulse);
            PushQuad(fillX, barY, fillW, barH, ar, ag, ab, 0.92f * pulse);
        }

        // Tiny clean countdown right under the bar (e.g. "8.4S")
        char secBuf[16];
        std::snprintf(secBuf, sizeof(secBuf), "%.1FS", std::max(0.0f, rem));
        float textScale = 1.15f;
        float textW = static_cast<float>(std::strlen(secBuf)) * 6.0f * textScale;
        PushText((g_screenW - textW) * 0.5f, barY + 7.0f, textScale, secBuf,
                 0.88f + 0.12f * ar, 0.90f + 0.10f * ag, 0.92f + 0.08f * ab, 0.72f * pulse);
    }

    // Minimalist frameless toast notification (soft horizontal fade + thin accent underline)
    if (g_state.statusMsg[0] && nowMs < g_state.statusMsgUntilMs) {
        ULONGLONG leftMs = g_state.statusMsgUntilMs - nowMs;
        float fade = (leftMs < 400) ? (static_cast<float>(leftMs) / 400.0f) : 1.0f;
        const bool isMura = (g_state.activeBladeType == 2);
        const float ar = isMura ? 1.00f : 0.14f;
        const float ag = isMura ? 0.24f : 0.88f;
        const float ab = isMura ? 0.26f : 1.00f;

        float textScale = 1.65f;
        float textW = static_cast<float>(std::strlen(g_state.statusMsg)) * 6.0f * textScale;
        float tw = textW + 48.0f;
        float th = 26.0f;
        float tx = (g_screenW - tw) * 0.5f;
        float ty = 30.0f;
        float wing = 24.0f;

        // Soft feathered backdrop
        PushQuadAlphaGrad(tx, ty, wing, th, 0.03f, 0.05f, 0.08f, 0.0f, 0.62f * fade, 0.62f * fade, 0.0f);
        PushQuad(tx + wing, ty, tw - wing * 2.0f, th, 0.03f, 0.05f, 0.08f, 0.62f * fade);
        PushQuadAlphaGrad(tx + tw - wing, ty, wing, th, 0.03f, 0.05f, 0.08f, 0.62f * fade, 0.0f, 0.0f, 0.62f * fade);

        // Thin 1.5px accent line at bottom
        PushQuadAlphaGrad(tx, ty + th - 1.5f, wing, 1.5f, ar, ag, ab, 0.0f, 0.85f * fade, 0.85f * fade, 0.0f);
        PushQuad(tx + wing, ty + th - 1.5f, tw - wing * 2.0f, 1.5f, ar, ag, ab, 0.85f * fade);
        PushQuadAlphaGrad(tx + tw - wing, ty + th - 1.5f, wing, 1.5f, ar, ag, ab, 0.85f * fade, 0.0f, 0.0f, 0.85f * fade);

        PushText((g_screenW - textW) * 0.5f, ty + 7.0f, textScale, g_state.statusMsg, 0.95f, 0.98f, 1.0f, 0.96f * fade);
    }

    // -----------------------------------------------------------------
    // 2. Optional Live Tuning Panel (F8, gated by EnableTuningMenu in INI)
    // -----------------------------------------------------------------
    if (!g_cfg.enableTuningMenu || !g_menuOpen) {
        g_mouseJustPressed = false;
        return;
    }

    if (g_confirmResetBlade != 0 && nowMs > g_confirmResetUntilMs) g_confirmResetBlade = 0;

    const char* resetHfLabel = (g_confirmResetBlade == 1)
        ? "[! CONFIRM: RESET HF BLADE DMG ? !]"
        : "[RESET HF BLADE ABSORBED DMG]";
    const char* resetMuraLabel = (g_confirmResetBlade == 2)
        ? "[! CONFIRM: RESET MURASAMA DMG ? !]"
        : "[RESET MURASAMA ABSORBED DMG]";

    MenuRow rows[] = {
        {"SPEED OVERRIDE",      ROW_BOOL,     nullptr, nullptr, &g_cfg.enableSpeedOverride, 0, 1, 1, "", 0},
        {"HF BLADE SPEED",      ROW_SLIDER_F, &g_cfg.hfBladeSpeedMul, nullptr, nullptr, 0.50f, 2.20f, 0.05f, "X", 0},
        {"MURASAMA SPEED",      ROW_SLIDER_F, &g_cfg.murasamaSpeedMul, nullptr, nullptr, 0.50f, 2.20f, 0.05f, "X", 0},
        {"BLADE MODE SPEED",    ROW_SLIDER_F, &g_cfg.bladeModeSpeedMul, nullptr, nullptr, 1.00f, 2.50f, 0.05f, "X", 0},
        {"HF BLADE DMG MUL",    ROW_SLIDER_F, &g_cfg.hfBladeDamageMul, nullptr, nullptr, 0.20f, 5.00f, 0.05f, "X", 0},
        {"MURASAMA DMG MUL",    ROW_SLIDER_F, &g_cfg.murasamaDamageMul, nullptr, nullptr, 0.20f, 5.00f, 0.05f, "X", 0},
        {"BM DURATION",         ROW_SLIDER_F, &g_cfg.bladeModeDurationSec, nullptr, nullptr, 2.0f, 30.0f, 1.0f, "S", 0},
        {"BM BATTERY COST",     ROW_SLIDER_I, nullptr, &g_cfg.bladeModeBatteryCost, nullptr, 0.0f, 30.0f, 1.0f, "", 0},
        {"IAI BATTERY COST",    ROW_SLIDER_I, nullptr, &g_cfg.murasamaIaiBatteryCost, nullptr, 0.0f, 30.0f, 1.0f, "", 0},
        {"BM DAMAGE MUL",       ROW_SLIDER_F, &g_cfg.bladeModeDamageMul, nullptr, nullptr, 1.00f, 5.00f, 0.10f, "X", 0},
        {"BM SLOW-MO SCALE",    ROW_SLIDER_F, &g_cfg.bladeModeSlowMoScale, nullptr, nullptr, 0.25f, 1.00f, 0.05f, "X", 0},
        {"BM IGNORE ARMOR",     ROW_BOOL,     nullptr, nullptr, &g_cfg.bladeModeIgnoreArmor, 0, 1, 1, "", 0},
        {"BM FAST SLASH COMP",  ROW_BOOL,     nullptr, nullptr, &g_cfg.compensateBladeSpeedInSlowMo, 0, 1, 1, "", 0},
        {"BLADE MODE HUD",      ROW_BOOL,     nullptr, nullptr, &g_cfg.showHudWhenHoldingBlade, 0, 1, 1, "", 0},
        {"INFINITE DURABILITY", ROW_BOOL,     nullptr, nullptr, &g_cfg.infiniteDurability, 0, 1, 1, "", 0},
        {"NO UPGRADE SLOTS",    ROW_BOOL,     nullptr, nullptr, &g_cfg.disableUpgradeSlots, 0, 1, 1, "", 0},
        {resetHfLabel,          ROW_ACTION,   nullptr, nullptr, nullptr, 0, 0, 0, "", 5},
        {resetMuraLabel,        ROW_ACTION,   nullptr, nullptr, nullptr, 0, 0, 0, "", 6},
        {"[SAVE INI]",          ROW_ACTION,   nullptr, nullptr, nullptr, 0, 0, 0, "", 1},
        {"[RESET TUNING]",      ROW_ACTION,   nullptr, nullptr, nullptr, 0, 0, 0, "", 2},
    };
    const int rowCount = static_cast<int>(sizeof(rows) / sizeof(rows[0]));

    HandleKeyboardMenuNav(rows, rowCount);

    // Panel backdrop & header
    PushQuad(PANEL_X, PANEL_Y, PANEL_W, PANEL_H, 0.04f, 0.06f, 0.09f, 0.90f);
    PushRectOutline(PANEL_X, PANEL_Y, PANEL_W, PANEL_H, 1.5f, 0.12f, 0.88f, 1.00f, 0.85f);
    PushQuad(PANEL_X, PANEL_Y, PANEL_W, 34.0f, 0.06f, 0.15f, 0.22f, 0.94f);
    PushText(PANEL_X + 14.0f, PANEL_Y + 9.0f, 2.0f, "MGRR HF BLADES - SPEED & TUNING [F8]", 0.18f, 0.94f, 1.0f, 1.0f);

    float rowY = PANEL_Y + 42.0f;
    const float rowH = 25.5f;
    const float sliderX = PANEL_X + 240.0f;
    const float sliderW = 240.0f;

    for (int i = 0; i < rowCount; ++i) {
        if (i == 16) {
            PushQuad(PANEL_X + 12.0f, rowY + 2.0f, PANEL_W - 24.0f, 1.5f, 0.14f, 0.72f, 0.88f, 0.60f);
            rowY += 7.0f;
        }
        MenuRow& r = rows[i];
        bool isSpdSlider = (r.fPtr == &g_cfg.hfBladeSpeedMul || r.fPtr == &g_cfg.murasamaSpeedMul || r.fPtr == &g_cfg.bladeModeSpeedMul);
        bool spdLocked = isSpdSlider && !g_cfg.enableSpeedOverride;
        bool hovered = PointInRect(g_mouseX, g_mouseY, PANEL_X + 8.0f, rowY, PANEL_W - 16.0f, rowH - 2.0f);
        if (hovered) g_selectedRow = i;
        bool sel = (g_selectedRow == i);

        bool isDangerBtn = (r.kind == ROW_ACTION && ((r.actionId == 5 && g_confirmResetBlade == 1) || (r.actionId == 6 && g_confirmResetBlade == 2)));
        if (isDangerBtn) {
            PushQuad(PANEL_X + 8.0f, rowY, PANEL_W - 16.0f, rowH - 2.0f, 0.52f, 0.12f, 0.08f, 0.92f);
        } else if (sel) {
            PushQuad(PANEL_X + 8.0f, rowY, PANEL_W - 16.0f, rowH - 2.0f, 0.10f, 0.24f, 0.34f, 0.82f);
        }

        float lr = isDangerBtn ? 1.0f : (spdLocked ? 0.50f : (sel ? 1.0f : 0.82f));
        float lg = isDangerBtn ? 0.85f : (spdLocked ? 0.54f : (sel ? 1.0f : 0.88f));
        float lb = isDangerBtn ? 0.25f : (spdLocked ? 0.58f : (sel ? 1.0f : 0.94f));
        PushText(PANEL_X + 16.0f, rowY + 6.0f, 1.60f, r.label, lr, lg, lb, 1.0f);

        if (r.kind == ROW_SLIDER_F || r.kind == ROW_SLIDER_I) {
            float curVal = (r.kind == ROW_SLIDER_F) ? *r.fPtr : static_cast<float>(*r.iPtr);
            float t = (curVal - r.minV) / (r.maxV - r.minV);
            t = std::max(0.0f, std::min(1.0f, t));

            // Mouse click/drag on slider bar
            if (g_mouseJustPressed && PointInRect(g_mouseX, g_mouseY, sliderX - 6.0f, rowY, sliderW + 12.0f, rowH)) {
                if (spdLocked) {
                    SetStatusToast("TURN ON [SPEED OVERRIDE] FIRST", 1800);
                } else {
                    g_draggingRow = i;
                }
            }
            if (!spdLocked && g_draggingRow == i && g_mouseDown) {
                float nt = std::max(0.0f, std::min(1.0f, (g_mouseX - sliderX) / sliderW));
                float raw = r.minV + nt * (r.maxV - r.minV);
                float snapped = std::round(raw / r.stepV) * r.stepV;
                snapped = std::max(r.minV, std::min(r.maxV, snapped));
                if (r.kind == ROW_SLIDER_F) {
                    *r.fPtr = snapped;
                    if (r.fPtr == &g_cfg.bladeModeSlowMoScale) GameHooks::ApplyLiveSlowMoIfActive();
                } else {
                    *r.iPtr = static_cast<int>(std::round(snapped));
                }
                curVal = snapped;
                t = (curVal - r.minV) / (r.maxV - r.minV);
            }

            // Track + fill + knob
            float barY = rowY + 8.0f;
            PushQuad(sliderX, barY, sliderW, 7.0f, 0.16f, 0.20f, 0.25f, 0.95f);
            bool isMuraRow = (r.fPtr == &g_cfg.murasamaSpeedMul || r.fPtr == &g_cfg.murasamaDamageMul);
            float fr = spdLocked ? 0.34f : (isMuraRow ? 0.96f : 0.14f);
            float fg = spdLocked ? 0.38f : (isMuraRow ? 0.24f : 0.86f);
            float fb = spdLocked ? 0.42f : (isMuraRow ? 0.24f : 1.00f);
            PushQuad(sliderX, barY, sliderW * t, 7.0f, fr, fg, fb, 0.95f);
            PushQuad(sliderX + sliderW * t - 4.0f, rowY + 4.0f, 8.0f, 15.0f,
                     spdLocked ? 0.55f : 0.95f, spdLocked ? 0.58f : 0.98f, spdLocked ? 0.62f : 1.0f, 1.0f);

            char valBuf[32];
            if (spdLocked) {
                std::snprintf(valBuf, sizeof(valBuf), "LOCKED");
            } else if (r.kind == ROW_SLIDER_F) {
                std::snprintf(valBuf, sizeof(valBuf), "%.2f%s", curVal, r.unit);
            } else {
                std::snprintf(valBuf, sizeof(valBuf), "%d%s", static_cast<int>(curVal), r.unit);
            }
            PushText(sliderX + sliderW + 14.0f, rowY + 6.0f, 1.60f, valBuf,
                     spdLocked ? 0.55f : 0.95f, spdLocked ? 0.58f : 0.98f, spdLocked ? 0.62f : 1.0f, 1.0f);
        } else if (r.kind == ROW_BOOL && r.bPtr) {
            if (g_mouseJustPressed && hovered) {
                *r.bPtr = !(*r.bPtr);
            }
            bool on = *r.bPtr;
            PushQuad(sliderX, rowY + 3.0f, 64.0f, 18.0f, on ? 0.10f : 0.22f, on ? 0.65f : 0.22f, on ? 0.35f : 0.25f, 0.95f);
            PushText(sliderX + 16.0f, rowY + 6.0f, 1.60f, on ? "ON" : "OFF", 1.0f, 1.0f, 1.0f, 1.0f);
        } else if (r.kind == ROW_ACTION) {
            if (g_mouseJustPressed && hovered) {
                TriggerMenuAction(r.actionId);
            }
        }

        rowY += rowH;
    }

    // Footer status line
    char foot[128];
    std::snprintf(foot, sizeof(foot), "HOOKS: ANM=%s WMC=%s DMG=%s ARM=%s DUR=%s PNL=%s SLT=%s CRF=%s",
                  g_state.hookAnimOk ? "OK" : "NO",
                  g_state.hookWmcOk ? "OK" : "NO",
                  g_state.hookDmgOk ? "OK" : "NO",
                  g_state.hookArmorOk ? "OK" : "NO",
                  g_state.hookDurabilityOk ? "OK" : "NO",
                  g_state.hookPanelDmgOk ? "OK" : "NO",
                  g_state.hookNoSlotsOk ? "OK" : "NO",
                  g_state.hookCraftOk ? "OK" : "NO");
    PushText(PANEL_X + 14.0f, PANEL_Y + PANEL_H - 22.0f, 1.35f, foot, 0.55f, 0.72f, 0.82f, 0.95f);

    // Software cursor so user always sees mouse pointer even if DL1 hides OS cursor
    PushQuad(g_mouseX - 6.0f, g_mouseY - 1.0f, 13.0f, 2.0f, 1.0f, 0.95f, 0.2f, 1.0f);
    PushQuad(g_mouseX - 1.0f, g_mouseY - 6.0f, 2.0f, 13.0f, 1.0f, 0.95f, 0.2f, 1.0f);

    g_mouseJustPressed = false;
}

void RenderOverlay(IDXGISwapChain* sc) {
    // Check menu hotkey F8 (rising edge) only when EnableTuningMenu=1 in INI
    if (!g_cfg.enableTuningMenu) {
        g_menuOpen = false;
        g_draggingRow = -1;
    } else if (g_cfg.menuHotkeyVK > 0) {
        HWND fg = GetForegroundWindow();
        DWORD fgPid = 0;
        if (fg) GetWindowThreadProcessId(fg, &fgPid);
        bool down = (fgPid == GetCurrentProcessId()) && ((GetAsyncKeyState(g_cfg.menuHotkeyVK) & 0x8000) != 0);
        if (down && !g_menuKeyWasDown) {
            g_menuOpen = !g_menuOpen;
            g_draggingRow = -1;
            CancelConfirmations();
        }
        g_menuKeyWasDown = down;
    }

    bool hasToast = g_state.statusMsg[0] && GetTickCount64() < g_state.statusMsgUntilMs;
    bool hasHud = g_cfg.showHudWhenHoldingBlade && (g_state.activeBladeType != 0 || g_state.bladeModeActive);
    auto ignition = g_ignition.load(std::memory_order_relaxed);
    if (g_menuOpen || g_state.uiMenuActive || g_state.activeBladeType != 2 ||
        GetTickCount64()-ignition >= IaiFx::duration) ignition = 0;
    if (!g_menuOpen && !hasHud && !hasToast && !ignition) return;

    if (!InitD3DResources(sc)) return;

    BuildUI(ignition);
    if (g_verts.empty()) return;

    // Backup minimal DX11 state
    ID3D11RenderTargetView* oldRTV = nullptr;
    ID3D11DepthStencilView* oldDSV = nullptr;
    g_ctx->OMGetRenderTargets(1, &oldRTV, &oldDSV);

    UINT numVP = 1;
    D3D11_VIEWPORT oldVP{};
    g_ctx->RSGetViewports(&numVP, &oldVP);

    ID3D11VertexShader* oldVS = nullptr;
    ID3D11PixelShader* oldPS = nullptr;
    ID3D11InputLayout* oldIL = nullptr;
    D3D11_PRIMITIVE_TOPOLOGY oldTopo = D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST;
    ID3D11Buffer* oldVB = nullptr;
    UINT oldStride = 0, oldOffset = 0;
    ID3D11BlendState* oldBlend = nullptr;
    FLOAT oldBlendFactor[4] = {};
    UINT oldSampleMask = 0xFFFFFFFF;
    ID3D11RasterizerState* oldRS = nullptr;
    ID3D11DepthStencilState* oldDSS = nullptr;
    UINT oldStencilRef = 0;

    g_ctx->VSGetShader(&oldVS, nullptr, nullptr);
    g_ctx->PSGetShader(&oldPS, nullptr, nullptr);
    g_ctx->IAGetInputLayout(&oldIL);
    g_ctx->IAGetPrimitiveTopology(&oldTopo);
    g_ctx->IAGetVertexBuffers(0, 1, &oldVB, &oldStride, &oldOffset);
    g_ctx->OMGetBlendState(&oldBlend, oldBlendFactor, &oldSampleMask);
    g_ctx->RSGetState(&oldRS);
    g_ctx->OMGetDepthStencilState(&oldDSS, &oldStencilRef);

    // Upload vertices
    D3D11_MAPPED_SUBRESOURCE mapped{};
    if (SUCCEEDED(g_ctx->Map(g_vb, 0, D3D11_MAP_WRITE_DISCARD, 0, &mapped))) {
        std::memcpy(mapped.pData, g_verts.data(), g_verts.size() * sizeof(Vertex2D));
        g_ctx->Unmap(g_vb, 0);

        D3D11_VIEWPORT vp{0.0f, 0.0f, g_screenW, g_screenH, 0.0f, 1.0f};
        g_ctx->RSSetViewports(1, &vp);
        g_ctx->OMSetRenderTargets(1, &g_rtv, nullptr);
        g_ctx->VSSetShader(g_vs, nullptr, 0);
        g_ctx->PSSetShader(g_ps, nullptr, 0);
        g_ctx->IASetInputLayout(g_il);
        g_ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        UINT stride = sizeof(Vertex2D), offset = 0;
        g_ctx->IASetVertexBuffers(0, 1, &g_vb, &stride, &offset);
        FLOAT bf[4] = {0, 0, 0, 0};
        g_ctx->OMSetBlendState(g_blend, bf, 0xFFFFFFFF);
        g_ctx->RSSetState(g_rs);
        g_ctx->OMSetDepthStencilState(g_dss, 0);

        g_ctx->Draw(static_cast<UINT>(g_verts.size()), 0);
    }

    // Restore DX11 state
    g_ctx->OMSetRenderTargets(1, &oldRTV, oldDSV);
    if (oldRTV) oldRTV->Release();
    if (oldDSV) oldDSV->Release();
    if (numVP > 0) g_ctx->RSSetViewports(numVP, &oldVP);
    g_ctx->VSSetShader(oldVS, nullptr, 0);
    if (oldVS) oldVS->Release();
    g_ctx->PSSetShader(oldPS, nullptr, 0);
    if (oldPS) oldPS->Release();
    g_ctx->IASetInputLayout(oldIL);
    if (oldIL) oldIL->Release();
    g_ctx->IASetPrimitiveTopology(oldTopo);
    g_ctx->IASetVertexBuffers(0, 1, &oldVB, &oldStride, &oldOffset);
    if (oldVB) oldVB->Release();
    g_ctx->OMSetBlendState(oldBlend, oldBlendFactor, oldSampleMask);
    if (oldBlend) oldBlend->Release();
    g_ctx->RSSetState(oldRS);
    if (oldRS) oldRS->Release();
    g_ctx->OMSetDepthStencilState(oldDSS, oldStencilRef);
    if (oldDSS) oldDSS->Release();
}

HRESULT STDMETHODCALLTYPE Hook_Present(IDXGISwapChain* sc, UINT sync, UINT flags) {
    if (!g_origPresent || g_origPresent == &Hook_Present) return E_FAIL;
    if (g_inPresent) return S_OK;
    g_inPresent = true;
    if (g_cfg.enableOverlay) {
        RenderOverlay(sc);
    }
    HRESULT hr = g_origPresent(sc, sync, flags);
    g_inPresent = false;
    return hr;
}

HRESULT STDMETHODCALLTYPE Hook_ResizeBuffers(IDXGISwapChain* sc, UINT count, UINT w, UINT h, DXGI_FORMAT fmt, UINT flags) {
    if (!g_origResize || g_origResize == &Hook_ResizeBuffers) return E_FAIL;
    if (g_inResize) return S_OK;
    g_inResize = true;
    ReleaseRenderTarget();
    HRESULT hr = g_origResize(sc, count, w, h, fmt, flags);
    g_inResize = false;
    return hr;
}

} // namespace

namespace OverlayDX11 {
void IgniteIai() {
    g_ignition.store(GetTickCount64(), std::memory_order_relaxed);
}

bool Install() {
    if (!g_cfg.enableOverlay) {
        LogMsg("Overlay disabled in INI.");
        return true;
    }

    // Wait for renderer & D3D11/DXGI (and let ReShade/DLMM finish initializing)
    for (int i = 0; i < 120; ++i) {
        if (GetModuleHandleA("rd3d11_x64_rwdi.dll") && GetModuleHandleA("d3d11.dll"))
            break;
        Sleep(250);
    }
    Sleep(2500);

    HMODULE hD3D11 = GetModuleHandleA("d3d11.dll");
    if (!hD3D11) {
        LogMsg("d3d11.dll not loaded; skipping overlay");
        return false;
    }

    char mtxName[64] = {};
    std::snprintf(mtxName, sizeof(mtxName), "Local\\DL1_Mod_DXGI_VTable_Init_%lu",
                  static_cast<unsigned long>(GetCurrentProcessId()));
    HANDLE hMtx = CreateMutexA(nullptr, FALSE, mtxName);
    if (hMtx) WaitForSingleObject(hMtx, 15000);

    bool reusedShared = false;
    g_swapVtbl = TryReadSharedSwapChainVTable();
    if (g_swapVtbl) {
        reusedShared = true;
        LogMsg("DX11 SwapChain vtable reused from shared DL1_MOD_DXGI_VTBL=%p (skipped dummy CreateSwapChain)",
               g_swapVtbl);
    } else {
        using FnCreateDevSC = HRESULT (WINAPI*)(
            IDXGIAdapter*, D3D_DRIVER_TYPE, HMODULE, UINT,
            const D3D_FEATURE_LEVEL*, UINT, UINT,
            const DXGI_SWAP_CHAIN_DESC*, IDXGISwapChain**, ID3D11Device**,
            D3D_FEATURE_LEVEL*, ID3D11DeviceContext**);
        auto fnCreate = reinterpret_cast<FnCreateDevSC>(GetProcAddress(hD3D11, "D3D11CreateDeviceAndSwapChain"));
        if (!fnCreate) {
            LogMsg("D3D11CreateDeviceAndSwapChain not found");
            if (hMtx) { ReleaseMutex(hMtx); CloseHandle(hMtx); }
            return false;
        }

        WNDCLASSEXA wc{};
        wc.cbSize = sizeof(wc);
        wc.lpfnWndProc = DefWindowProcA;
        wc.hInstance = GetModuleHandleA(nullptr);
        wc.lpszClassName = "MGRR_DummyDX11Wnd";
        RegisterClassExA(&wc);
        HWND dummyWnd = CreateWindowExA(0, wc.lpszClassName, "", WS_OVERLAPPEDWINDOW,
                                        0, 0, 100, 100, nullptr, nullptr, wc.hInstance, nullptr);
        if (!dummyWnd) {
            LogMsg("Failed to create dummy window for DX11 vtable probe");
            UnregisterClassA(wc.lpszClassName, wc.hInstance);
            if (hMtx) { ReleaseMutex(hMtx); CloseHandle(hMtx); }
            return false;
        }

        DXGI_SWAP_CHAIN_DESC scd{};
        scd.BufferCount = 1;
        scd.BufferDesc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
        scd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
        scd.OutputWindow = dummyWnd;
        scd.SampleDesc.Count = 1;
        scd.Windowed = TRUE;
        scd.SwapEffect = DXGI_SWAP_EFFECT_DISCARD;

        IDXGISwapChain* dummySC = nullptr;
        ID3D11Device* dummyDev = nullptr;
        ID3D11DeviceContext* dummyCtx = nullptr;
        D3D_FEATURE_LEVEL fl = D3D_FEATURE_LEVEL_11_0;
        HRESULT hr = fnCreate(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0,
                              &fl, 1, D3D11_SDK_VERSION, &scd, &dummySC, &dummyDev, nullptr, &dummyCtx);
        if (FAILED(hr) || !dummySC) {
            LogMsg("Dummy D3D11CreateDeviceAndSwapChain failed: hr=0x%08X", static_cast<unsigned>(hr));
            DestroyWindow(dummyWnd);
            UnregisterClassA(wc.lpszClassName, wc.hInstance);
            if (hMtx) { ReleaseMutex(hMtx); CloseHandle(hMtx); }
            return false;
        }

        g_swapVtbl = *reinterpret_cast<void***>(dummySC);
        dummySC->Release();
        if (dummyCtx) dummyCtx->Release();
        if (dummyDev) dummyDev->Release();
        DestroyWindow(dummyWnd);
        UnregisterClassA(wc.lpszClassName, wc.hInstance);

        if (g_swapVtbl) {
            PublishSharedSwapChainVTable(g_swapVtbl);
        }
    }

    // Pure vtable pointer swap: touches ZERO code bytes, 100% composable with sibling DL1 mods!
    DWORD oldProt = 0;
    if (g_swapVtbl && VirtualProtect(&g_swapVtbl[8], sizeof(void*) * 8, PAGE_READWRITE, &oldProt)) {
        void* curPresent = g_swapVtbl[8];
        void* curResize = g_swapVtbl[13];
        if (curPresent != reinterpret_cast<void*>(&Hook_Present)) {
            g_origPresent = reinterpret_cast<FnPresent>(curPresent);
            g_swapVtbl[8] = reinterpret_cast<void*>(&Hook_Present);
        }
        if (curResize != reinterpret_cast<void*>(&Hook_ResizeBuffers)) {
            g_origResize = reinterpret_cast<FnResizeBuffers>(curResize);
            g_swapVtbl[13] = reinterpret_cast<void*>(&Hook_ResizeBuffers);
        }
        VirtualProtect(&g_swapVtbl[8], sizeof(void*) * 8, oldProt, &oldProt);
        g_vtableHooked = true;
        g_state.hookOverlayOk = true;
        LogMsg("DX11 SwapChain vtable hooked cleanly (shared=%d): Present=%p ResizeBuffers=%p",
               reusedShared ? 1 : 0,
               reinterpret_cast<void*>(g_origPresent), reinterpret_cast<void*>(g_origResize));
    } else {
        LogMsg("VirtualProtect on SwapChain vtable failed");
    }

    if (hMtx) { ReleaseMutex(hMtx); CloseHandle(hMtx); }

    return g_vtableHooked;
}

void Uninstall() {
    if (g_hwnd && g_origWndProc) {
        SetWindowLongPtrW(g_hwnd, GWLP_WNDPROC, reinterpret_cast<LONG_PTR>(g_origWndProc));
        g_origWndProc = nullptr;
    }
    if (g_vtableHooked && g_swapVtbl) {
        DWORD oldProt = 0;
        if (VirtualProtect(&g_swapVtbl[8], sizeof(void*) * 8, PAGE_READWRITE, &oldProt)) {
            g_swapVtbl[8] = reinterpret_cast<void*>(g_origPresent);
            g_swapVtbl[13] = reinterpret_cast<void*>(g_origResize);
            VirtualProtect(&g_swapVtbl[8], sizeof(void*) * 8, oldProt, &oldProt);
        }
        g_vtableHooked = false;
    }
    ReleaseResources();
}

bool IsMenuOpen() {
    return g_menuOpen;
}

} // namespace OverlayDX11
