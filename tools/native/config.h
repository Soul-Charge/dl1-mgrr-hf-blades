#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdio>
#include <cstdarg>
#include <cstdlib>
#include <cstring>
#include <string>

struct ModConfig {
    // [Speed]
    bool enableSpeedOverride = false; // Must have BOTH enableTuningMenu && enableSpeedOverride for custom speeds
    float hfBladeSpeedMul = 1.00f;
    float murasamaSpeedMul = 1.00f;
    bool accelerateDraw = true;
    bool fixVanillaSpeedGlitch = true;

    // [Damage]
    float hfBladeDamageMul = 1.00f;
    float murasamaDamageMul = 1.00f;

    // [WeaponPanel] Absorbed raw base damage (<= 0 means use .scr default)
    float hfBladeAbsorbedDmg = 0.0f;
    float murasamaAbsorbedDmg = 0.0f;
    // Murasama Resonance extra panel multipliers by donor quality (vanilla inventory_gen.scr coefficients)
    float muraQualityMulGreen = 1.10f;
    float muraQualityMulBlue = 1.35f;
    float muraQualityMulViolet = 1.45f;
    float muraQualityMulOrange = 1.55f;
    float muraQualityMulPlatinum = 1.60f;

    // [Protection]
    bool infiniteDurability = true;
    bool disableUpgradeSlots = true;

    // [BladeMode]
    bool bladeModeEnabled = true;
    int bladeModeHotkeyVK = 0x58; // 'X'
    int bladeModeBatteryCost = 10;
    float bladeModeDurationSec = 10.0f;
    float bladeModeSpeedMul = 1.40f;
    float bladeModeDamageMul = 1.20f;
    bool bladeModeIgnoreArmor = true;
    float bladeModeSlowMoScale = 1.00f; // 1.00 = off by default
    bool compensateBladeSpeedInSlowMo = true;
    float bladeModeSfxVolume = 0.75f; // 0.00 = mute, 1.00 = full volume

    // [Overlay]
    bool enableOverlay = true;
    bool enableTuningMenu = false;
    int menuHotkeyVK = VK_F8;
    bool showHudWhenHoldingBlade = true;

    // [MurasamaIai]
    bool murasamaIaiEnabled = true;
    int murasamaIaiBatteryCost = 10;
    float murasamaIaiRadius = 6.0f;
    float murasamaIaiDamageMul = 2.20f;
    float murasamaIaiForce = 65.0f;
    float murasamaIaiUpLift = 0.00f;
    float murasamaIaiBurstSpeedMul = 1.85f;
    float murasamaIaiZanshinSpeedMul = 0.55f;
};

struct RuntimeState {
    bool hooksReady = false;
    bool hookAnimOk = false;
    bool hookWmcOk = false;
    bool hookDmgOk = false;
    bool hookArmorOk = false;
    bool hookDurabilityOk = false;
    bool hookPanelDmgOk = false;
    bool hookNoSlotsOk = false;
    bool hookCraftOk = false;
    bool hookOverlayOk = false;

    // Updated from game main thread
    int activeBladeType = 0; // 0=none, 1=MGR_HF_Blade, 2=MGR_HF_Murasama
    int cachedBatteries = -1;
    bool uiMenuActive = false; // true when inventory/crafting/map/pause UI cursor is shown
    bool bladeModeActive = false;
    float bladeModeRemaining = 0.0f;
    char statusMsg[128] = "";
    ULONGLONG statusMsgUntilMs = 0;
};

inline ModConfig g_cfg;
inline RuntimeState g_state;
inline char g_modDir[MAX_PATH] = "";
inline char g_iniPath[MAX_PATH] = "";
inline char g_logPath[MAX_PATH] = "";
inline CRITICAL_SECTION g_logCs;
inline bool g_logInit = false;
inline uint64_t g_lastIniMtime = 0;

// Safety guardrails to guarantee hit-window & animation-event stability across framerates
constexpr float kMinBaseSpeedMul = 0.50f;
constexpr float kMaxBaseSpeedMul = 2.20f;
constexpr float kMinBladeModeSpeedMul = 1.00f;
constexpr float kMaxBladeModeSpeedMul = 2.50f;
constexpr float kMaxTotalEffectiveSpeedMul = 3.00f;

inline float ClampFloat(float v, float lo, float hi) {
    if (!(v == v)) return lo; // NaN guard
    return (v < lo) ? lo : ((v > hi) ? hi : v);
}

inline int ClampInt(int v, int lo, int hi) {
    return (v < lo) ? lo : ((v > hi) ? hi : v);
}

inline uint64_t QueryIniMtime() {
    if (!g_iniPath[0]) return 0;
    WIN32_FILE_ATTRIBUTE_DATA fad{};
    if (!GetFileAttributesExA(g_iniPath, GetFileExInfoStandard, &fad)) return 0;
    return (static_cast<uint64_t>(fad.ftLastWriteTime.dwHighDateTime) << 32) |
           static_cast<uint64_t>(fad.ftLastWriteTime.dwLowDateTime);
}

inline void ClampConfig() {
    g_cfg.hfBladeSpeedMul = ClampFloat(g_cfg.hfBladeSpeedMul, kMinBaseSpeedMul, kMaxBaseSpeedMul);
    g_cfg.murasamaSpeedMul = ClampFloat(g_cfg.murasamaSpeedMul, kMinBaseSpeedMul, kMaxBaseSpeedMul);
    g_cfg.hfBladeDamageMul = ClampFloat(g_cfg.hfBladeDamageMul, 0.10f, 10.0f);
    g_cfg.murasamaDamageMul = ClampFloat(g_cfg.murasamaDamageMul, 0.10f, 10.0f);
    if (g_cfg.hfBladeAbsorbedDmg < 0.0f || !(g_cfg.hfBladeAbsorbedDmg == g_cfg.hfBladeAbsorbedDmg)) g_cfg.hfBladeAbsorbedDmg = 0.0f;
    if (g_cfg.murasamaAbsorbedDmg < 0.0f || !(g_cfg.murasamaAbsorbedDmg == g_cfg.murasamaAbsorbedDmg)) g_cfg.murasamaAbsorbedDmg = 0.0f;

    g_cfg.muraQualityMulGreen    = ClampFloat(g_cfg.muraQualityMulGreen, 0.50f, 5.00f);
    g_cfg.muraQualityMulBlue     = ClampFloat(g_cfg.muraQualityMulBlue, 0.50f, 5.00f);
    g_cfg.muraQualityMulViolet   = ClampFloat(g_cfg.muraQualityMulViolet, 0.50f, 5.00f);
    g_cfg.muraQualityMulOrange   = ClampFloat(g_cfg.muraQualityMulOrange, 0.50f, 5.00f);
    g_cfg.muraQualityMulPlatinum = ClampFloat(g_cfg.muraQualityMulPlatinum, 0.50f, 5.00f);

    g_cfg.bladeModeBatteryCost = ClampInt(g_cfg.bladeModeBatteryCost, 0, 99);
    g_cfg.bladeModeDurationSec = ClampFloat(g_cfg.bladeModeDurationSec, 1.0f, 60.0f);
    g_cfg.bladeModeSpeedMul    = ClampFloat(g_cfg.bladeModeSpeedMul, kMinBladeModeSpeedMul, kMaxBladeModeSpeedMul);
    g_cfg.bladeModeDamageMul   = ClampFloat(g_cfg.bladeModeDamageMul, 0.50f, 10.0f);
    g_cfg.bladeModeSlowMoScale = ClampFloat(g_cfg.bladeModeSlowMoScale, 0.20f, 1.00f);
    g_cfg.bladeModeSfxVolume   = ClampFloat(g_cfg.bladeModeSfxVolume, 0.00f, 1.00f);

    g_cfg.murasamaIaiBatteryCost     = ClampInt(g_cfg.murasamaIaiBatteryCost, 0, 99);
    g_cfg.murasamaIaiRadius          = ClampFloat(g_cfg.murasamaIaiRadius, 1.0f, 15.0f);
    g_cfg.murasamaIaiDamageMul       = ClampFloat(g_cfg.murasamaIaiDamageMul, 0.20f, 10.0f);
    g_cfg.murasamaIaiForce           = ClampFloat(g_cfg.murasamaIaiForce, 0.0f, 500.0f);
    g_cfg.murasamaIaiBurstSpeedMul   = ClampFloat(g_cfg.murasamaIaiBurstSpeedMul, 0.80f, 2.60f);
    g_cfg.murasamaIaiZanshinSpeedMul = ClampFloat(g_cfg.murasamaIaiZanshinSpeedMul, 0.25f, 1.50f);
}

inline void LogInit(const char* gameDir) {
    InitializeCriticalSection(&g_logCs);
    g_logInit = true;
    std::snprintf(g_modDir, sizeof(g_modDir), "%s\\mods\\MGRR_HF_Blades", gameDir);
    std::snprintf(g_iniPath, sizeof(g_iniPath), "%s\\mods\\MGRR_HF_Blades\\mgrr_blades.ini", gameDir);
    std::snprintf(g_logPath, sizeof(g_logPath), "%s\\mods\\MGRR_HF_Blades\\mgrr_blades.log", gameDir);
    FILE* f = std::fopen(g_logPath, "w");
    if (f) {
        std::fprintf(f, "=== MGRR HF Blades Native Plugin v1.6 (v0.1.1-beta) ===\n");
        std::fclose(f);
    }
}

inline void LogMsg(const char* fmt, ...) {
    if (!g_logInit) return;
    EnterCriticalSection(&g_logCs);
    FILE* f = std::fopen(g_logPath, "a");
    if (f) {
        SYSTEMTIME st;
        GetLocalTime(&st);
        std::fprintf(f, "[%02u:%02u:%02u.%03u] ", st.wHour, st.wMinute, st.wSecond, st.wMilliseconds);
        va_list ap;
        va_start(ap, fmt);
        std::vfprintf(f, fmt, ap);
        va_end(ap);
        std::fprintf(f, "\n");
        std::fclose(f);
    }
    LeaveCriticalSection(&g_logCs);
}

inline void SetStatusToast(const char* msg, DWORD durationMs = 2500) {
    std::snprintf(g_state.statusMsg, sizeof(g_state.statusMsg), "%s", msg);
    g_state.statusMsgUntilMs = GetTickCount64() + durationMs;
}

inline float ReadIniFloat(const char* sec, const char* key, float defVal) {
    char buf[64] = {};
    GetPrivateProfileStringA(sec, key, "", buf, sizeof(buf), g_iniPath);
    if (!buf[0]) return defVal;
    return static_cast<float>(std::atof(buf));
}

inline int ReadIniInt(const char* sec, const char* key, int defVal) {
    return static_cast<int>(GetPrivateProfileIntA(sec, key, defVal, g_iniPath));
}

inline void SaveConfig() {
    ClampConfig();
    FILE* f = std::fopen(g_iniPath, "w");
    if (!f) {
        LogMsg("SaveConfig failed: %s", g_iniPath);
        return;
    }
    std::fprintf(f,
        "; ============================================================\n"
        "; MGRR High-Frequency Blades - Native Plugin Configuration\n"
        "; Set EnableTuningMenu=1 below to allow opening the F8 tuning panel.\n"
        "; Press X in-game (while holding HF Blade/Murasama) for Blade Mode.\n"
        "; ============================================================\n\n"
        "[Speed]\n"
        "; Custom speed logic is active ONLY when BOTH EnableTuningMenu=1 AND EnableSpeedOverride=1\n"
        "EnableSpeedOverride=%d\n"
        "HFBladeSpeedMul=%.2f\n"
        "MurasamaSpeedMul=%.2f\n"
        "AccelerateDraw=%d\n"
        "FixVanillaSpeedGlitch=%d\n\n"
        "[Damage]\n"
        "HFBladeDamageMul=%.2f\n"
        "MurasamaDamageMul=%.2f\n\n"
        "[WeaponPanel]\n"
        "; Absorbed raw base damage (0.00 = use default .scr Damage)\n"
        "HFBladeAbsorbedDmg=%.2f\n"
        "MurasamaAbsorbedDmg=%.2f\n"
        "; Murasama Resonance extra panel multipliers by donor weapon quality (vanilla inventory_gen.scr)\n"
        "MurasamaQualityMulGreen=%.2f\n"
        "MurasamaQualityMulBlue=%.2f\n"
        "MurasamaQualityMulViolet=%.2f\n"
        "MurasamaQualityMulOrange=%.2f\n"
        "MurasamaQualityMulPlatinum=%.2f\n\n"
        "[Protection]\n"
        "InfiniteDurability=%d\n"
        "DisableUpgradeSlots=%d\n\n"
        "[BladeMode]\n"
        "Enabled=%d\n"
        "; Virtual-Key code in decimal (88=X, 67=C, 86=V, 66=B, 84=T)\n"
        "HotkeyVK=%d\n"
        "BatteryCost=%d\n"
        "DurationSec=%.1f\n"
        "SpeedMul=%.2f\n"
        "DamageMul=%.2f\n"
        "IgnoreArmor=%d\n"
        "; 1.00 = no slow-mo (default), 0.50 = 50%% world speed\n"
        "SlowMoScale=%.2f\n"
        "CompensateBladeSpeedInSlowMo=%d\n"
        "SfxVolume=%.2f\n\n"
        "[Overlay]\n"
        "EnableOverlay=%d\n"
        "; 0 = F8 in-game tuning menu disabled (default), 1 = allow F8 tuning menu\n"
        "EnableTuningMenu=%d\n"
        "; 119 = F8, 120 = F9\n"
        "MenuHotkeyVK=%d\n"
        "ShowHudWhenHoldingBlade=%d\n\n"
        "[MurasamaIai]\n"
        "Enabled=%d\n"
        "BatteryCost=%d\n"
        "Radius=%.2f\n"
        "DamageMul=%.2f\n"
        "Force=%.1f\n"
        "UpLift=%.2f\n"
        "BurstSpeedMul=%.2f\n"
        "ZanshinSpeedMul=%.2f\n",
        g_cfg.enableSpeedOverride ? 1 : 0,
        g_cfg.hfBladeSpeedMul,
        g_cfg.murasamaSpeedMul,
        g_cfg.accelerateDraw ? 1 : 0,
        g_cfg.fixVanillaSpeedGlitch ? 1 : 0,
        g_cfg.hfBladeDamageMul,
        g_cfg.murasamaDamageMul,
        g_cfg.hfBladeAbsorbedDmg,
        g_cfg.murasamaAbsorbedDmg,
        g_cfg.muraQualityMulGreen,
        g_cfg.muraQualityMulBlue,
        g_cfg.muraQualityMulViolet,
        g_cfg.muraQualityMulOrange,
        g_cfg.muraQualityMulPlatinum,
        g_cfg.infiniteDurability ? 1 : 0,
        g_cfg.disableUpgradeSlots ? 1 : 0,
        g_cfg.bladeModeEnabled ? 1 : 0,
        g_cfg.bladeModeHotkeyVK,
        g_cfg.bladeModeBatteryCost,
        g_cfg.bladeModeDurationSec,
        g_cfg.bladeModeSpeedMul,
        g_cfg.bladeModeDamageMul,
        g_cfg.bladeModeIgnoreArmor ? 1 : 0,
        g_cfg.bladeModeSlowMoScale,
        g_cfg.compensateBladeSpeedInSlowMo ? 1 : 0,
        g_cfg.bladeModeSfxVolume,
        g_cfg.enableOverlay ? 1 : 0,
        g_cfg.enableTuningMenu ? 1 : 0,
        g_cfg.menuHotkeyVK,
        g_cfg.showHudWhenHoldingBlade ? 1 : 0,
        g_cfg.murasamaIaiEnabled ? 1 : 0,
        g_cfg.murasamaIaiBatteryCost,
        g_cfg.murasamaIaiRadius,
        g_cfg.murasamaIaiDamageMul,
        g_cfg.murasamaIaiForce,
        g_cfg.murasamaIaiUpLift,
        g_cfg.murasamaIaiBurstSpeedMul,
        g_cfg.murasamaIaiZanshinSpeedMul
    );
    std::fclose(f);
    g_lastIniMtime = QueryIniMtime();
    LogMsg("Config saved to %s", g_iniPath);
}

inline void LoadConfig() {
    DWORD attr = GetFileAttributesA(g_iniPath);
    if (attr == INVALID_FILE_ATTRIBUTES) {
        SaveConfig();
        return;
    }
    g_cfg.enableSpeedOverride = ReadIniInt("Speed", "EnableSpeedOverride", 0) != 0;
    g_cfg.hfBladeSpeedMul = ReadIniFloat("Speed", "HFBladeSpeedMul", 1.00f);
    g_cfg.murasamaSpeedMul = ReadIniFloat("Speed", "MurasamaSpeedMul", 1.00f);
    g_cfg.accelerateDraw = ReadIniInt("Speed", "AccelerateDraw", 1) != 0;
    g_cfg.fixVanillaSpeedGlitch = ReadIniInt("Speed", "FixVanillaSpeedGlitch", 1) != 0;

    g_cfg.hfBladeDamageMul = ReadIniFloat("Damage", "HFBladeDamageMul", 1.00f);
    g_cfg.murasamaDamageMul = ReadIniFloat("Damage", "MurasamaDamageMul", 1.00f);

    g_cfg.hfBladeAbsorbedDmg = ReadIniFloat("WeaponPanel", "HFBladeAbsorbedDmg", 0.0f);
    g_cfg.murasamaAbsorbedDmg = ReadIniFloat("WeaponPanel", "MurasamaAbsorbedDmg", 0.0f);
    g_cfg.muraQualityMulGreen = ReadIniFloat("WeaponPanel", "MurasamaQualityMulGreen", 1.10f);
    g_cfg.muraQualityMulBlue = ReadIniFloat("WeaponPanel", "MurasamaQualityMulBlue", 1.35f);
    g_cfg.muraQualityMulViolet = ReadIniFloat("WeaponPanel", "MurasamaQualityMulViolet", 1.45f);
    g_cfg.muraQualityMulOrange = ReadIniFloat("WeaponPanel", "MurasamaQualityMulOrange", 1.55f);
    g_cfg.muraQualityMulPlatinum = ReadIniFloat("WeaponPanel", "MurasamaQualityMulPlatinum", 1.60f);

    g_cfg.infiniteDurability = ReadIniInt("Protection", "InfiniteDurability", 1) != 0;
    g_cfg.disableUpgradeSlots = ReadIniInt("Protection", "DisableUpgradeSlots", 1) != 0;

    g_cfg.bladeModeEnabled = ReadIniInt("BladeMode", "Enabled", 1) != 0;
    g_cfg.bladeModeHotkeyVK = ReadIniInt("BladeMode", "HotkeyVK", 0x58);
    g_cfg.bladeModeBatteryCost = ReadIniInt("BladeMode", "BatteryCost", 10);
    g_cfg.bladeModeDurationSec = ReadIniFloat("BladeMode", "DurationSec", 10.0f);
    g_cfg.bladeModeSpeedMul = ReadIniFloat("BladeMode", "SpeedMul", 1.40f);
    g_cfg.bladeModeDamageMul = ReadIniFloat("BladeMode", "DamageMul", 1.20f);
    g_cfg.bladeModeIgnoreArmor = ReadIniInt("BladeMode", "IgnoreArmor", 1) != 0;
    g_cfg.bladeModeSlowMoScale = ReadIniFloat("BladeMode", "SlowMoScale", 1.00f);
    g_cfg.compensateBladeSpeedInSlowMo = ReadIniInt("BladeMode", "CompensateBladeSpeedInSlowMo", 1) != 0;
    g_cfg.bladeModeSfxVolume = ReadIniFloat("BladeMode", "SfxVolume", 0.75f);

    g_cfg.enableOverlay = ReadIniInt("Overlay", "EnableOverlay", 1) != 0;
    g_cfg.enableTuningMenu = ReadIniInt("Overlay", "EnableTuningMenu", 0) != 0;
    g_cfg.menuHotkeyVK = ReadIniInt("Overlay", "MenuHotkeyVK", VK_F8);
    g_cfg.showHudWhenHoldingBlade = ReadIniInt("Overlay", "ShowHudWhenHoldingBlade", 1) != 0;

    g_cfg.murasamaIaiEnabled = ReadIniInt("MurasamaIai", "Enabled", 1) != 0;
    g_cfg.murasamaIaiBatteryCost = ReadIniInt("MurasamaIai", "BatteryCost", 10);
    g_cfg.murasamaIaiRadius = ReadIniFloat("MurasamaIai", "Radius", 6.0f);
    g_cfg.murasamaIaiDamageMul = ReadIniFloat("MurasamaIai", "DamageMul", 2.20f);
    g_cfg.murasamaIaiForce = ReadIniFloat("MurasamaIai", "Force", 65.0f);
    g_cfg.murasamaIaiUpLift = ReadIniFloat("MurasamaIai", "UpLift", 0.00f);
    g_cfg.murasamaIaiBurstSpeedMul = ReadIniFloat("MurasamaIai", "BurstSpeedMul", 1.85f);
    g_cfg.murasamaIaiZanshinSpeedMul = ReadIniFloat("MurasamaIai", "ZanshinSpeedMul", 0.55f);

    ClampConfig();
    g_lastIniMtime = QueryIniMtime();

    LogMsg("Config loaded: SpeedOvr=%d HF=%.2fx Mura=%.2fx Abs=(%.1f,%.1f) InfDur=%d NoSlot=%d TuningMenu=%d BM=(cost=%d dur=%.1fs spd=%.2fx dmg=%.2fx slow=%.2f) IaiCost=%d",
           g_cfg.enableSpeedOverride ? 1 : 0,
           g_cfg.hfBladeSpeedMul, g_cfg.murasamaSpeedMul,
           g_cfg.hfBladeAbsorbedDmg, g_cfg.murasamaAbsorbedDmg,
           g_cfg.infiniteDurability ? 1 : 0, g_cfg.disableUpgradeSlots ? 1 : 0,
           g_cfg.enableTuningMenu ? 1 : 0,
           g_cfg.bladeModeBatteryCost, g_cfg.bladeModeDurationSec,
           g_cfg.bladeModeSpeedMul, g_cfg.bladeModeDamageMul, g_cfg.bladeModeSlowMoScale,
           g_cfg.murasamaIaiBatteryCost);
}

inline bool PollExternalIniReload() {
    uint64_t cur = QueryIniMtime();
    if (cur != 0 && g_lastIniMtime != 0 && cur != g_lastIniMtime) {
        LoadConfig();
        return true;
    }
    if (g_lastIniMtime == 0 && cur != 0) {
        g_lastIniMtime = cur;
    }
    return false;
}
