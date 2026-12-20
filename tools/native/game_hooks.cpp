#include "game_hooks.h"
#include "config.h"
#include "detour64.h"
#include "overlay_dx11.h"

#include <algorithm>
#include <atomic>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>
#include <mmsystem.h>

namespace {

// Verified RVAs for Dying Light 1.55 (Steam x64)
constexpr uintptr_t RVA_ENGINE_ANIM_UPDATE     = 0x000DF280; // AnimTrackInstance::Update(self, dt)
constexpr uintptr_t RVA_GAME_WMC_REFRESH_TIME  = 0x00DAE1A0; // WeaponMeleeController::RefreshHitReactionTimings(wmc) [+0x1B0..+0x25C]
constexpr uintptr_t RVA_GAME_WMC_REBUILD_ANIMS = 0x00DB2E10; // WeaponMeleeController::RebuildAttackAnimTimings(wmc)  [+0x32C/+0x3E4/+0x440]
constexpr uintptr_t RVA_GAME_WMC_ATTACK_DUR    = 0x00DB89F0; // WeaponMeleeController::GetAttackDuration
constexpr uintptr_t RVA_GAME_WMC_NEXT_DELAY    = 0x00DB8B00; // WeaponMeleeController::GetNextSwingDelay
constexpr uintptr_t RVA_GAME_WMC_EVENT_DUR     = 0x00DB8B60; // WeaponMeleeController::GetEventDuration
constexpr uintptr_t RVA_GAME_WMC_SETUP_HITWIN  = 0x00DC9320; // WeaponMeleeController::SetupHitWindow
constexpr uintptr_t RVA_GAME_WMC_HIT_SWEEP     = 0x00DC2000; // WeaponMeleeController::ComputeHitSweepContacts
constexpr uintptr_t RVA_GAME_GET_MELEE_DMG     = 0x00BB8330; // PlayerDI::GetMeleeDamage
constexpr uintptr_t RVA_GAME_IS_IGNORE_ARMOR   = 0x0074E870; // TrickyWeaponManager::IsIgnoreArmor
constexpr uintptr_t RVA_GAME_DECREASE_COND     = 0x006EAEF0; // InventoryItem::DecreaseCondition
constexpr uintptr_t RVA_GAME_DURABILITY_LOSS   = 0x00BB93A0; // PlayerDI::GetWeaponDurabilityLoss
constexpr uintptr_t RVA_GAME_CRAFTING_SLOTS0   = 0x007472C0; // ItemDescWithContext::GetCraftingSlots0
constexpr uintptr_t RVA_GAME_ITEM_GET_DAMAGE   = 0x00743EE0; // ItemDescWithContext::GetDamage
constexpr uintptr_t RVA_GAME_ITEM_GET_COLOR    = 0x00743E10; // ItemDescWithContext::GetColor
constexpr uintptr_t RVA_GAME_CTX_VTABLE        = 0x01563750; // ItemDescWithContext vtable
constexpr uintptr_t RVA_GAME_CTX_GET_NAME      = 0x0074AA60; // ItemDescWithContext::GetName (derefs [this+8] without null check!)
constexpr uintptr_t RVA_GAME_GET_SKILL_MODS    = 0x004298A0; // GetItemSkillMultipliers(desc) -> float[3]
constexpr uintptr_t RVA_GAME_GLOBAL_GAMEDI     = 0x01C16348; // GameDI*
constexpr uintptr_t RVA_GAME_GET_EQUIPPED_ITEM = 0x00BA7BF0; // PlayerDI::GetEquippedItem(player, slot)
constexpr uintptr_t RVA_GAME_FIND_ITEM_DESC    = 0x006F9250; // FindItemDesc(&ttlStr, 1, defaultFloat, 0)
constexpr uintptr_t RVA_GAME_FIND_DESC_FLOAT   = 0x01927B24; // float constant passed in xmm2
constexpr uintptr_t RVA_GAME_IAT_FREE          = 0x0137A3D0; // engine allocator free
constexpr uintptr_t RVA_GAME_SET_TIME_SCALE    = 0x01113410; // SetGlobalTimeScale(unused, float scale)
constexpr uintptr_t RVA_GAME_CRAFT_ITEM        = 0x0037BDC0; // CraftItem(ctx, baseItem, craftPlanDesc, player, outCreated)

struct TtlString {
    const char* ptr;
    uint32_t len;
    uint32_t cap;
};

struct TtlPtrVec {
    void** data;
    uint32_t count;
    uint32_t cap;
    uint64_t pad;
};

struct SeqTrack {
    const char* name;     // +0x00
    void*       anmRes;   // +0x08
    uint32_t    priority; // +0x10
    float       blend;    // +0x14
    float       fps;      // +0x18
    float       startF;   // +0x1C
    float       endF;     // +0x20
    void*       events;   // +0x28
    uint32_t    evCount;  // +0x30
};

struct AnimTrackInstance {
    void*     unk0;     // +0x00
    void*     layer;    // +0x08
    SeqTrack* seqTrack; // +0x10
    void*     unk18;    // +0x18
    uint32_t  evCursor; // +0x20
    int32_t   loops;    // +0x24
    float     curFrame; // +0x28
    float     speedMul; // +0x2C
};

uintptr_t g_engineBase = 0;
uintptr_t g_gameBase = 0;

Detour64 g_detourAnimUpdate;
Detour64 g_detourWmcAttackDur;
Detour64 g_detourWmcNextDelay;
Detour64 g_detourWmcEventDur;
Detour64 g_detourWmcSetupHitWin;
Detour64 g_detourWmcHitSweep;
Detour64 g_detourMeleeDmg;
Detour64 g_detourIgnoreArmor;
Detour64 g_detourDecreaseCond;
Detour64 g_detourDurabilityLoss;
Detour64 g_detourCraftingSlots0;
Detour64 g_detourItemGetDamage;
Detour64 g_detourCraftItem;

using FnItemGetColor = int (__fastcall*)(void*);
void** g_ctxVtbl = nullptr;
FnItemGetColor g_origItemGetColor = nullptr;
bool g_colorVtblHooked = false;

using FnUiCursorShow = void (__fastcall*)(void*, void*);
using FnUiCursorHideB = void (__fastcall*)(void*, bool);
using FnUiCursorHide = void (__fastcall*)(void*);
void** g_uiCursorVtbl = nullptr;
FnUiCursorShow g_origUiCursorShow = nullptr;
FnUiCursorHideB g_origUiCursorHideB = nullptr;
FnUiCursorHide g_origUiCursorHide = nullptr;
FnUiCursorHide g_origUiCursorBaseHide = nullptr;
bool g_uiCursorVtblHooked = false;

void SetUiMenuState(bool active, const char* src) {
    if (g_state.uiMenuActive != active) {
        g_state.uiMenuActive = active;
        LogMsg("UI Menu state -> %s (%s)", active ? "OPEN" : "CLOSED", src);
    }
}

void __fastcall Hook_UICursor_ShowScreen(void* self, void* uiData) {
    SetUiMenuState(true, "ShowScreen");
    if (g_origUiCursorShow) g_origUiCursorShow(self, uiData);
}

void __fastcall Hook_UICursor_HideScreenB(void* self, bool arg) {
    SetUiMenuState(false, "HideScreen(bool)");
    if (g_origUiCursorHideB) g_origUiCursorHideB(self, arg);
}

void __fastcall Hook_UICursor_HideScreen(void* self) {
    SetUiMenuState(false, "HideScreen()");
    if (g_origUiCursorHide) g_origUiCursorHide(self);
}

void __fastcall Hook_UICursor_BaseHide(void* self) {
    SetUiMenuState(false, "BaseHide(+0x460)");
    if (g_origUiCursorBaseHide) g_origUiCursorBaseHide(self);
}

bool IsInAnyGameMenu() {
    if (g_state.uiMenuActive) return true;
    if (OverlayDX11::IsMenuOpen()) return true;
    return false;
}

std::atomic<bool> g_pendingToggleBladeMode{false};
std::atomic<bool> g_pendingReapplySlowMo{false};
std::atomic<int>  g_pendingResetTarget{0};
bool g_needRebuildWmcTimings = true;
int  g_prevEquippedBladeType = 0;

uint32_t g_batteryItemId = 0;
bool g_batteryIdResolved = false;
ULONGLONG g_bladeModeEndMs = 0;
float g_appliedWorldScale = 1.0f;
bool g_hotkeyWasDown = false;
ULONGLONG g_lastTickMs = 0;
ULONGLONG g_lastBatQueryMs = 0;
bool g_loggedFirstAnimHit = false;
bool g_loggedFirstWmcHit = false;

inline bool IsValidPtr(const void* p) {
    uintptr_t v = reinterpret_cast<uintptr_t>(p);
    return v >= 0x10000ULL && v < 0x00007FFFFFFFFFFFULL;
}

inline bool ContainsCI(const char* haystack, const char* needle) {
    if (!haystack || !needle || !*needle) return false;
    size_t nlen = std::strlen(needle);
    for (const char* p = haystack; *p; ++p) {
        size_t i = 0;
        while (i < nlen && p[i] &&
               std::tolower(static_cast<unsigned char>(p[i])) ==
               std::tolower(static_cast<unsigned char>(needle[i]))) {
            ++i;
        }
        if (i == nlen) return true;
    }
    return false;
}

inline bool StartsWithCI(const char* str, const char* prefix) {
    if (!str || !prefix) return false;
    while (*prefix) {
        if (!*str) return false;
        if (std::tolower(static_cast<unsigned char>(*str)) !=
            std::tolower(static_cast<unsigned char>(*prefix))) return false;
        ++str;
        ++prefix;
    }
    return true;
}

const TtlString* GetItemDescName(void* desc) {
    if (!IsValidPtr(desc)) return nullptr;
    void** vtbl = *reinterpret_cast<void***>(desc);
    if (!IsValidPtr(vtbl)) return nullptr;
    void* fnPtr = vtbl[0x198 / 8];
    if (!IsValidPtr(fnPtr)) return nullptr;
    // Guard against empty ItemDescWithContext (m_InnerDesc at +0x8 can be nullptr during init/empty slots)
    if (g_gameBase && reinterpret_cast<uintptr_t>(fnPtr) == (g_gameBase + RVA_GAME_CTX_GET_NAME)) {
        void* inner = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(desc) + 0x8);
        if (!IsValidPtr(inner)) return nullptr;
    }
    using FnGetName = const TtlString* (__fastcall*)(void*);
    auto fnGetName = reinterpret_cast<FnGetName>(fnPtr);
    const TtlString* s = fnGetName(desc);
    if (!IsValidPtr(s) || !IsValidPtr(s->ptr) || s->len == 0 || s->len > 256) return nullptr;
    return s;
}

// Returns 1 for MGR_HF_Blade, 2 for MGR_HF_Murasama, 0 otherwise
int GetWeaponBladeType(void* weapon) {
    const TtlString* s = GetItemDescName(weapon);
    if (!s) return 0;
    if (s->len == 12 && std::strncmp(s->ptr, "MGR_HF_Blade", 12) == 0) return 1;
    if (s->len == 15 && std::strncmp(s->ptr, "MGR_HF_Murasama", 15) == 0) return 2;
    return 0;
}

// Exact replica of UIItemInfo damage calculation (0x006FD1A8..0x006FD22D)
float ComputeWeaponUiDamage(void* desc, float* outSkillMul = nullptr) {
    if (outSkillMul) *outSkillMul = 1.0f;
    if (!IsValidPtr(desc) || !g_gameBase) return 0.0f;
    void** vtbl = *reinterpret_cast<void***>(desc);
    if (!IsValidPtr(vtbl)) return 0.0f;

    using FnGetDmg = float (__fastcall*)(void*);
    using FnGetSkillMods = float* (__fastcall*)(void*);
    using FnHasElem = uint8_t (__fastcall*)(void*, int);
    using FnElemMul = float (__fastcall*)(void*, int);

    auto fnGetDmg = reinterpret_cast<FnGetDmg>(vtbl[0x990 / 8]);
    auto fnGetSkillMods = reinterpret_cast<FnGetSkillMods>(g_gameBase + RVA_GAME_GET_SKILL_MODS);
    auto fnHasElem = reinterpret_cast<FnHasElem>(vtbl[0]);
    auto fnElemMul = reinterpret_cast<FnElemMul>(vtbl[0x18 / 8]);
    if (!IsValidPtr(reinterpret_cast<void*>(fnGetDmg))) return 0.0f;

    float dmg = fnGetDmg(desc);
    if (dmg <= 0.0f || !std::isfinite(dmg)) return 0.0f;

    float skillMul = 1.0f;
    if (float* mods = fnGetSkillMods(desc); IsValidPtr(mods) && std::isfinite(mods[0]) && mods[0] > 0.01f && mods[0] < 1000.0f) {
        skillMul = mods[0];
        dmg *= skillMul;
    }
    if (outSkillMul) *outSkillMul = skillMul;

    if (IsValidPtr(reinterpret_cast<void*>(fnHasElem)) && IsValidPtr(reinterpret_cast<void*>(fnElemMul))) {
        for (int e = 0; e < 17; ++e) {
            if (fnHasElem(desc, e)) {
                float em = fnElemMul(desc, e);
                if (std::isfinite(em) && em > -0.9f && em < 50.0f) {
                    dmg *= (1.0f + em);
                }
            }
        }
    }
    return dmg;
}

void FormatShortWeaponLabel(const char* rawId, uint32_t rawLen, char* outBuf, size_t outSize) {
    char tmp[128] = {};
    size_t n = (rawLen < sizeof(tmp) - 1) ? rawLen : (sizeof(tmp) - 1);
    std::memcpy(tmp, rawId, n);
    tmp[n] = '\0';

    const char* p = tmp;
    // Strip repetitive DL1 prefixes so names stay readable in ASCII UI
    for (int pass = 0; pass < 3; ++pass) {
        if (StartsWithCI(p, "zzzzz_")) p += 6;
        else if (StartsWithCI(p, "zzzz3_")) p += 6;
        else if (StartsWithCI(p, "zzzz_")) p += 5;
        else if (StartsWithCI(p, "zzz_")) p += 4;
        else if (StartsWithCI(p, "melee_")) p += 6;
        else if (StartsWithCI(p, "gaas_")) p += 5;
        else break;
    }

    size_t dst = 0;
    for (; *p && dst + 1 < outSize; ++p) {
        char c = *p;
        if (c == '_') c = ' ';
        else c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
        outBuf[dst++] = c;
    }
    outBuf[dst] = '\0';
    if (dst == 0) std::snprintf(outBuf, outSize, "WEAPON");
}

void* GetLocalPlayer() {
    if (!g_gameBase) return nullptr;
    void* gGame = *reinterpret_cast<void**>(g_gameBase + RVA_GAME_GLOBAL_GAMEDI);
    if (!IsValidPtr(gGame)) return nullptr;
    void* session = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(gGame) + 0x540);
    if (!IsValidPtr(session)) return nullptr;
    void* mgr = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(session) + 0xB8);
    if (!IsValidPtr(mgr)) return nullptr;
    void* sentinel = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(mgr) + 0x50);
    if (!sentinel) return nullptr;
    void* player = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(mgr) + 0x58);
    return IsValidPtr(player) ? player : nullptr;
}

void* GetEquippedWeapon(void* player) {
    if (!IsValidPtr(player) || !g_gameBase) return nullptr;
    using FnGetEquip = void* (__fastcall*)(void*, int);
    auto fn = reinterpret_cast<FnGetEquip>(g_gameBase + RVA_GAME_GET_EQUIPPED_ITEM);
    void* w = fn(player, 0);
    return IsValidPtr(w) ? w : nullptr;
}

bool EnsureBatteryItemId() {
    if (g_batteryIdResolved) return g_batteryItemId != 0;
    if (!g_gameBase) return false;
    static const char kBatName[] = "Craft_Batteries";
    TtlString nameStr{ kBatName, static_cast<uint32_t>(sizeof(kBatName) - 1), static_cast<uint32_t>(sizeof(kBatName) - 1) };
    using FnFindDesc = void* (__fastcall*)(TtlString*, int, float, int);
    auto fnFind = reinterpret_cast<FnFindDesc>(g_gameBase + RVA_GAME_FIND_ITEM_DESC);
    float defFloat = *reinterpret_cast<const float*>(g_gameBase + RVA_GAME_FIND_DESC_FLOAT);
    void* desc = fnFind(&nameStr, 1, defFloat, 0);
    if (!IsValidPtr(desc)) return false;
    void** vtbl = *reinterpret_cast<void***>(desc);
    if (!IsValidPtr(vtbl)) return false;
    using FnGetId = const uint32_t* (__fastcall*)(void*);
    auto fnGetId = reinterpret_cast<FnGetId>(vtbl[0x1B0 / 8]);
    const uint32_t* pId = fnGetId(desc);
    if (!IsValidPtr(pId)) return false;
    g_batteryItemId = *pId;
    g_batteryIdResolved = true;
    LogMsg("Resolved Craft_Batteries ItemId = 0x%08X (%u)", g_batteryItemId, g_batteryItemId);
    return g_batteryItemId != 0;
}

int QueryBatteryCount(void* player) {
    if (!IsValidPtr(player) || !EnsureBatteryItemId()) return -1;
    void* inv = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(player) + 0x938);
    if (!IsValidPtr(inv)) return -1;
    void** vtbl = *reinterpret_cast<void***>(inv);
    if (!IsValidPtr(vtbl)) return -1;

    using FnGetById = void (__fastcall*)(void*, TtlPtrVec*, uint32_t*);
    auto fnGetById = reinterpret_cast<FnGetById>(vtbl[0x68 / 8]);

    TtlPtrVec vec{};
    uint32_t id = g_batteryItemId;
    fnGetById(inv, &vec, &id);

    int total = 0;
    if (IsValidPtr(vec.data) && vec.count > 0 && vec.count < 4096) {
        for (uint32_t i = 0; i < vec.count; ++i) {
            void* item = vec.data[i];
            if (IsValidPtr(item)) {
                int cnt = *reinterpret_cast<const int*>(reinterpret_cast<const uint8_t*>(item) + 0x40);
                if (cnt > 0) total += cnt;
            }
        }
    }

    auto engineFree = *reinterpret_cast<void(__fastcall**)(void*)>(g_gameBase + RVA_GAME_IAT_FREE);
    if (vec.data && IsValidPtr(reinterpret_cast<void*>(engineFree))) {
        engineFree(vec.data);
    }
    return total;
}

bool ConsumeBatteries(void* player, int cost) {
    if (cost <= 0) return true;
    int avail = QueryBatteryCount(player);
    if (avail < cost) return false;

    void* inv = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(player) + 0x938);
    if (!IsValidPtr(inv)) return false;
    void** vtbl = *reinterpret_cast<void***>(inv);
    if (!IsValidPtr(vtbl)) return false;

    using FnGetById = void (__fastcall*)(void*, TtlPtrVec*, uint32_t*);
    using FnRemoveOne = uint8_t (__fastcall*)(void*, void*, int);
    auto fnGetById = reinterpret_cast<FnGetById>(vtbl[0x68 / 8]);
    auto fnRemoveOne = reinterpret_cast<FnRemoveOne>(vtbl[0x48 / 8]);
    auto engineFree = *reinterpret_cast<void(__fastcall**)(void*)>(g_gameBase + RVA_GAME_IAT_FREE);

    int remaining = cost;
    int guard = 0;
    while (remaining > 0 && guard++ < 64) {
        TtlPtrVec vec{};
        uint32_t id = g_batteryItemId;
        fnGetById(inv, &vec, &id);

        void* targetItem = nullptr;
        int stackCnt = 0;
        if (IsValidPtr(vec.data) && vec.count > 0) {
            targetItem = vec.data[0];
            if (IsValidPtr(targetItem)) {
                stackCnt = *reinterpret_cast<const int*>(reinterpret_cast<const uint8_t*>(targetItem) + 0x40);
            }
        }
        if (vec.data && IsValidPtr(reinterpret_cast<void*>(engineFree))) {
            engineFree(vec.data);
        }

        if (!IsValidPtr(targetItem) || stackCnt <= 0) break;
        int take = (remaining < stackCnt) ? remaining : stackCnt;
        for (int k = 0; k < take; ++k) {
            fnRemoveOne(inv, targetItem, 0);
        }
        remaining -= take;
    }

    g_state.cachedBatteries = QueryBatteryCount(player);
    return remaining == 0;
}

// Returns: 1 = HF Blade Resonance, 2 = Murasama Resonance, 3 = Craftplan_MGR_HF_Murasama (inherit Tahir's Weapon panel)
int GetCraftSyncMode(void* craftPlanDesc) {
    const TtlString* s = GetItemDescName(craftPlanDesc);
    if (!s) return 0;
    if (s->len == 32 && std::strncmp(s->ptr, "Craftplan_MGR_HF_Blade_Resonance", 32) == 0) return 1;
    if (s->len == 35 && std::strncmp(s->ptr, "Craftplan_MGR_HF_Murasama_Resonance", 35) == 0) return 2;
    if (s->len == 25 && std::strncmp(s->ptr, "Craftplan_MGR_HF_Murasama", 25) == 0) return 3;
    return 0;
}

// Snapshot existing copies of targetBladeType in inventory and query its skill multiplier
int CollectExistingTargetBlades(void* player, int targetBladeType, void** outPtrs, int maxPtrs, float* outSkillMul) {
    int count = 0;
    if (outSkillMul) *outSkillMul = 0.0f;
    if (!IsValidPtr(player) || !g_gameBase) return 0;
    void* inv = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(player) + 0x938);
    if (!IsValidPtr(inv)) return 0;
    void** vtbl = *reinterpret_cast<void***>(inv);
    if (!IsValidPtr(vtbl)) return 0;

    using FnGetAllItems = TtlPtrVec* (__fastcall*)(void*, TtlPtrVec*, int);
    auto fnGetAll = reinterpret_cast<FnGetAllItems>(vtbl[0x78 / 8]);
    auto engineFree = *reinterpret_cast<void(__fastcall**)(void*)>(g_gameBase + RVA_GAME_IAT_FREE);
    if (!IsValidPtr(reinterpret_cast<void*>(fnGetAll))) return 0;

    TtlPtrVec vec{};
    fnGetAll(inv, &vec, 10);
    if (IsValidPtr(vec.data) && vec.count > 0 && vec.count < 8192) {
        for (uint32_t i = 0; i < vec.count; ++i) {
            void* item = vec.data[i];
            if (!IsValidPtr(item)) continue;
            void* desc = reinterpret_cast<uint8_t*>(item) + 0x58;
            if (GetWeaponBladeType(desc) == targetBladeType) {
                if (count < maxPtrs && outPtrs) {
                    outPtrs[count] = item;
                }
                ++count;
                if (outSkillMul && *outSkillMul <= 0.01f) {
                    float sm = 1.0f;
                    ComputeWeaponUiDamage(desc, &sm);
                    if (sm > 0.01f) *outSkillMul = sm;
                }
            }
        }
    }
    if (vec.data && IsValidPtr(reinterpret_cast<void*>(engineFree))) {
        engineFree(vec.data);
    }
    return count;
}

void RemoveDuplicateCraftedBlade(void* player, int targetBladeType, void* const* prevPtrs, int prevCount, void* hintedNewItem) {
    if (!IsValidPtr(player) || !g_gameBase || prevCount <= 0) return;
    void* inv = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(player) + 0x938);
    if (!IsValidPtr(inv)) return;
    void** vtbl = *reinterpret_cast<void***>(inv);
    if (!IsValidPtr(vtbl)) return;

    using FnRemoveOne = uint8_t (__fastcall*)(void*, void*, int);
    auto fnRemoveOne = reinterpret_cast<FnRemoveOne>(vtbl[0x48 / 8]);
    if (!IsValidPtr(reinterpret_cast<void*>(fnRemoveOne))) return;

    auto wasPresentBefore = [&](void* ptr) {
        for (int i = 0; i < prevCount; ++i) {
            if (prevPtrs[i] == ptr) return true;
        }
        return false;
    };

    if (IsValidPtr(hintedNewItem) && !wasPresentBefore(hintedNewItem)) {
        if (fnRemoveOne(inv, hintedNewItem, 0)) {
            LogMsg("Resonance sync: removed duplicate crafted blade via outCreated (%p)", hintedNewItem);
            return;
        }
    }

    // Fallback: scan inventory for any newly added copy of targetBladeType
    void* afterPtrs[32] = {};
    int afterCount = CollectExistingTargetBlades(player, targetBladeType, afterPtrs, 32, nullptr);
    for (int i = 0; i < afterCount && i < 32; ++i) {
        if (!wasPresentBefore(afterPtrs[i])) {
            if (fnRemoveOne(inv, afterPtrs[i], 0)) {
                LogMsg("Resonance sync: removed duplicate crafted blade via scan (%p)", afterPtrs[i]);
                return;
            }
        }
    }
}

void ApplyWorldTimeScale(float scale) {
    if (!g_gameBase) return;
    if (scale < 0.15f) scale = 0.15f;
    if (scale > 1.0f) scale = 1.0f;
    if (std::fabs(scale - g_appliedWorldScale) < 0.001f) return;
    using FnSetScale = void (__fastcall*)(void*, float);
    auto fn = reinterpret_cast<FnSetScale>(g_gameBase + RVA_GAME_SET_TIME_SCALE);
    fn(nullptr, scale);
    g_appliedWorldScale = scale;
    LogMsg("Applied world time scale = %.2f", scale);
}

std::vector<uint8_t> g_sfxEnterWav;
std::vector<uint8_t> g_sfxExitWav;

bool LoadScaledWavFile(const char* path, float vol, std::vector<uint8_t>& outBuf) {
    outBuf.clear();
    if (!path || !*path || vol <= 0.001f) return false;
    FILE* f = std::fopen(path, "rb");
    if (!f) return false;
    std::fseek(f, 0, SEEK_END);
    long sz = std::ftell(f);
    std::fseek(f, 0, SEEK_SET);
    if (sz <= 44 || sz > 4 * 1024 * 1024) {
        std::fclose(f);
        return false;
    }
    outBuf.resize(static_cast<size_t>(sz));
    size_t got = std::fread(outBuf.data(), 1, static_cast<size_t>(sz), f);
    std::fclose(f);
    if (got != static_cast<size_t>(sz)) {
        outBuf.clear();
        return false;
    }
    if (std::memcmp(outBuf.data(), "RIFF", 4) != 0 || std::memcmp(outBuf.data() + 8, "WAVE", 4) != 0) {
        outBuf.clear();
        return false;
    }
    float gain = std::max(0.0f, std::min(1.5f, vol));
    if (std::fabs(gain - 1.0f) > 0.01f) {
        // Locate PCM 'data' chunk and scale 16-bit samples in-place
        size_t pos = 12;
        while (pos + 8 <= outBuf.size()) {
            uint32_t csz = 0;
            std::memcpy(&csz, outBuf.data() + pos + 4, 4);
            if (std::memcmp(outBuf.data() + pos, "data", 4) == 0 && pos + 8 + csz <= outBuf.size()) {
                int16_t* samples = reinterpret_cast<int16_t*>(outBuf.data() + pos + 8);
                size_t nSamp = csz / 2;
                for (size_t i = 0; i < nSamp; ++i) {
                    float v = static_cast<float>(samples[i]) * gain;
                    if (v > 32767.0f) v = 32767.0f;
                    else if (v < -32768.0f) v = -32768.0f;
                    samples[i] = static_cast<int16_t>(v);
                }
                break;
            }
            pos += 8 + csz + (csz & 1u);
        }
    }
    return true;
}

void LoadBladeModeSfx() {
    if (!g_modDir[0]) return;
    char enterPath[MAX_PATH] = {};
    char exitPath[MAX_PATH] = {};
    std::snprintf(enterPath, sizeof(enterPath), "%s\\blade_mode_enter.wav", g_modDir);
    std::snprintf(exitPath, sizeof(exitPath), "%s\\blade_mode_exit.wav", g_modDir);
    bool okIn = LoadScaledWavFile(enterPath, g_cfg.bladeModeSfxVolume, g_sfxEnterWav);
    bool okOut = LoadScaledWavFile(exitPath, g_cfg.bladeModeSfxVolume, g_sfxExitWav);
    LogMsg("Blade Mode SFX loaded: enter=%s (%zu B) exit=%s (%zu B) vol=%.2f",
           okIn ? "OK" : "MISSING", g_sfxEnterWav.size(),
           okOut ? "OK" : "MISSING", g_sfxExitWav.size(),
           g_cfg.bladeModeSfxVolume);
}

void PlayBladeModeSfx(bool entering) {
    if (g_cfg.bladeModeSfxVolume <= 0.001f) return;
    const auto& buf = entering ? g_sfxEnterWav : g_sfxExitWav;
    if (buf.empty()) return;
    PlaySoundA(reinterpret_cast<LPCSTR>(buf.data()), nullptr, SND_MEMORY | SND_ASYNC | SND_NODEFAULT);
}

void EndBladeMode(const char* reason) {
    if (!g_state.bladeModeActive) return;
    g_state.bladeModeActive = false;
    g_state.bladeModeRemaining = 0.0f;
    g_bladeModeEndMs = 0;
    ApplyWorldTimeScale(1.0f);
    if (reason && std::strcmp(reason, "no local player") != 0) {
        PlayBladeModeSfx(false);
    }
    LogMsg("Blade Mode ended (%s)", reason);
    SetStatusToast("BLADE MODE OFF", 1500);
}

void TryStartBladeMode(void* player) {
    if (!g_cfg.bladeModeEnabled) return;
    if (g_state.activeBladeType == 0) {
        SetStatusToast("EQUIP HF BLADE OR MURASAMA FIRST", 2000);
        return;
    }
    if (g_cfg.bladeModeBatteryCost > 0) {
        int bat = QueryBatteryCount(player);
        g_state.cachedBatteries = bat;
        if (bat < g_cfg.bladeModeBatteryCost) {
            char buf[96];
            std::snprintf(buf, sizeof(buf), "NEED %d BATTERIES (HAVE %d)", g_cfg.bladeModeBatteryCost, bat < 0 ? 0 : bat);
            SetStatusToast(buf, 2200);
            LogMsg("Blade Mode denied: batteries %d < %d", bat, g_cfg.bladeModeBatteryCost);
            return;
        }
        if (!ConsumeBatteries(player, g_cfg.bladeModeBatteryCost)) {
            SetStatusToast("BATTERY CONSUME FAILED", 2000);
            return;
        }
    }

    ULONGLONG durMs = static_cast<ULONGLONG>(g_cfg.bladeModeDurationSec * 1000.0f);
    if (durMs < 1000) durMs = 1000;
    g_bladeModeEndMs = GetTickCount64() + durMs;
    g_state.bladeModeActive = true;
    g_state.bladeModeRemaining = g_cfg.bladeModeDurationSec;

    if (g_cfg.bladeModeSlowMoScale < 0.99f) {
        ApplyWorldTimeScale(g_cfg.bladeModeSlowMoScale);
    }
    PlayBladeModeSfx(true);

    LogMsg("Blade Mode ACTIVATED (dur=%.1fs, cost=%d, slow=%.2f, dmg=%.2fx, armorPierce=%d)",
           g_cfg.bladeModeDurationSec, g_cfg.bladeModeBatteryCost,
           g_cfg.bladeModeSlowMoScale, g_cfg.bladeModeDamageMul,
           g_cfg.bladeModeIgnoreArmor ? 1 : 0);
    SetStatusToast("BLADE MODE ACTIVATED [ARMOR PIERCE]", 2000);
}

// Temporary swing diagnostics. Buffer during attacks so file I/O cannot stall a swing.
struct SwingTrace {
    SRWLOCK lock = SRWLOCK_INIT;
    char rows[65536]{};
    size_t used = 0;
    ULONGLONG last = 0, pressed = 0;
    bool enabled = false, full = false;
    struct Sample { const SeqTrack* track; ULONGLONG time; float frame; } recent[8]{};

    template<class... Args>
    void add(ULONGLONG now, const char* fmt, Args... args) {
        last = now;
        if (full) return;
        const size_t room = sizeof(rows) - used;
        const int n = std::snprintf(rows + used, room, fmt, args...);
        if (n < 0 || static_cast<size_t>(n) >= room) {
            rows[used] = 0;
            full = true;
        } else {
            used += n;
        }
    }

    void tick(ULONGLONG now, int blade) {
        DWORD pid = 0;
        if (blade) GetWindowThreadProcessId(GetForegroundWindow(), &pid);
        const bool active = blade && pid == GetCurrentProcessId() && !IsInAnyGameMenu();
        const bool down = active && (GetAsyncKeyState(VK_LBUTTON) & 0x8000);
        if (!TryAcquireSRWLockExclusive(&lock)) return;
        enabled = active;
        if (down && !pressed) {
            pressed = now;
            add(now, "%llu LMB down blade=%d\n", now, blade);
        } else if (!down && pressed) {
            add(now, "%llu LMB %s sampled_ms=%llu\n", now, active ? "up" : "cancel", now - pressed);
            pressed = 0;
        }
        if (used && !pressed && now >= last + 650) {
            LogMsg("SWING TRACE (ms, pre-update frame)%s\n%s", full ? " TRUNCATED" : "", rows);
            used = 0;
            full = false;
        }
        ReleaseSRWLockExclusive(&lock);
    }

    void sample(const AnimTrackInstance* a, float dt) {
        const auto* seq = a->seqTrack;
        if (!ContainsCI(seq->name, "fpp_") || !ContainsCI(seq->name, "melee_attack")) return;
        if (!TryAcquireSRWLockExclusive(&lock)) return;
        if (enabled) {
            const auto now = GetTickCount64();
            auto* slot = &recent[0];
            for (auto& entry : recent) {
                if (entry.track == seq) { slot = &entry; break; }
                if (entry.time < slot->time) slot = &entry;
            }
            if (slot->track != seq || now >= slot->time + 15 || a->curFrame < slot->frame) {
                *slot = {seq, now, a->curFrame};
                add(now, "%llu %.96s f=%.3f [%.2f..%.2f] fps=%.1f mul=%.3f dt=%.4f\n",
                    now, seq->name, a->curFrame, seq->startF, seq->endF, seq->fps, a->speedMul, dt);
            }
        }
        ReleaseSRWLockExclusive(&lock);
    }
};
SwingTrace g_swingTrace;


void TickMainThread() {
    static thread_local bool inTick = false;
    if (inTick) return;
    ULONGLONG now = GetTickCount64();
    if (now - g_lastTickMs < 16) return;
    g_lastTickMs = now;
    inTick = true;

    void* player = GetLocalPlayer();
    if (!player) {
        g_state.activeBladeType = 0;
        g_swingTrace.tick(now, 0);
        if (g_state.bladeModeActive) EndBladeMode("no local player");
        inTick = false;
        return;
    }

    void* weapon = GetEquippedWeapon(player);
    int btype = GetWeaponBladeType(weapon);
    if (btype != g_prevEquippedBladeType) {
        if (btype != 0) {
            // Newly switched to HF Blade / Murasama: schedule clean WMC timing table rebuild once anims settle
            g_needRebuildWmcTimings = true;
        }
        g_prevEquippedBladeType = btype;
    }
    g_state.activeBladeType = btype;
    g_swingTrace.tick(now, btype);

    // Refresh battery display periodically when holding our blades
    if (btype != 0 && (now - g_lastBatQueryMs >= 300 || g_state.cachedBatteries < 0)) {
        g_lastBatQueryMs = now;
        g_state.cachedBatteries = QueryBatteryCount(player);
    }

    // Poll external mgrr_blades.ini changes every 1500ms for live hot-reload from Configure_Mod.bat
    static ULONGLONG s_lastIniPollMs = 0;
    if (now - s_lastIniPollMs >= 1500) {
        s_lastIniPollMs = now;
        if (PollExternalIniReload()) {
            if (g_state.bladeModeActive) {
                ApplyWorldTimeScale(g_cfg.bladeModeSlowMoScale);
            }
            SetStatusToast("CONFIG RELOADED FROM INI", 2000);
        }
    }

    // Handle pending weapon panel reset
    int resetTarget = g_pendingResetTarget.exchange(0);
    if (resetTarget == 1 || resetTarget == 2) {
        if (resetTarget == 1) g_cfg.hfBladeAbsorbedDmg = 0.0f;
        else g_cfg.murasamaAbsorbedDmg = 0.0f;
        SaveConfig();
        SetStatusToast((resetTarget == 1) ? "HF BLADE PANEL RESET TO DEFAULT" : "MURASAMA PANEL RESET TO DEFAULT", 2200);
        LogMsg("Reset absorbed panel for blade=%d", resetTarget);
    }

    // Check Blade Mode hotkey (rising edge) only when game window is focused and NOT in inventory/menus
    bool toggleReq = g_pendingToggleBladeMode.exchange(false);
    if (g_cfg.bladeModeEnabled && g_cfg.bladeModeHotkeyVK > 0) {
        HWND fg = GetForegroundWindow();
        DWORD fgPid = 0;
        if (fg) GetWindowThreadProcessId(fg, &fgPid);
        bool down = (fgPid == GetCurrentProcessId()) && ((GetAsyncKeyState(g_cfg.bladeModeHotkeyVK) & 0x8000) != 0);
        bool inMenu = IsInAnyGameMenu();
        if (down && !g_hotkeyWasDown && btype != 0 && !inMenu) {
            toggleReq = true;
        }
        g_hotkeyWasDown = down;
    }

    if (toggleReq) {
        if (g_state.bladeModeActive) {
            EndBladeMode("manual cancel");
        } else {
            TryStartBladeMode(player);
        }
    }

    if (g_state.bladeModeActive) {
        if (btype == 0) {
            EndBladeMode("holstered/switched weapon");
        } else if (now >= g_bladeModeEndMs) {
            EndBladeMode("timer expired");
        } else {
            g_state.bladeModeRemaining = static_cast<float>(g_bladeModeEndMs - now) / 1000.0f;
            if (g_pendingReapplySlowMo.exchange(false)) {
                ApplyWorldTimeScale(g_cfg.bladeModeSlowMoScale);
            }
        }
    }

    inTick = false;
}

float GetEffectiveSpeedMul(int bladeType) {
    if (bladeType != 1 && bladeType != 2) return 1.0f;

    // Dual stability gate: custom speed modification is ONLY active when the external
    // configurator enabled the F8 speed panel (enableTuningMenu) AND the in-game
    // SPEED OVERRIDE switch (enableSpeedOverride) is turned ON.
    const bool allowSpeedMod = g_cfg.enableTuningMenu && g_cfg.enableSpeedOverride;

    float baseMul = 1.00f;
    if (allowSpeedMod) {
        baseMul = (bladeType == 1) ? g_cfg.hfBladeSpeedMul : g_cfg.murasamaSpeedMul;
        baseMul = ClampFloat(baseMul, kMinBaseSpeedMul, kMaxBaseSpeedMul);
    }

    float mul = baseMul;
    if (g_state.bladeModeActive) {
        float bmMul = allowSpeedMod
            ? ClampFloat(g_cfg.bladeModeSpeedMul, kMinBladeModeSpeedMul, kMaxBladeModeSpeedMul)
            : 1.40f;
        mul *= bmMul;
    }
    if (mul < kMinBaseSpeedMul) mul = kMinBaseSpeedMul;
    if (mul > kMaxTotalEffectiveSpeedMul) mul = kMaxTotalEffectiveSpeedMul;

    if (g_state.bladeModeActive && g_cfg.compensateBladeSpeedInSlowMo &&
        g_appliedWorldScale > 0.14f && g_appliedWorldScale < 0.99f) {
        mul /= g_appliedWorldScale;
    }
    return mul;
}

// Keep Murasama Iai quick-draw timing isolated from extreme normal light-swing speed multipliers
float GetIaiIsolatedSpeedMul() {
    const bool allowSpeedMod = g_cfg.enableTuningMenu && g_cfg.enableSpeedOverride;
    float bmSpd = allowSpeedMod ? ClampFloat(g_cfg.bladeModeSpeedMul, 1.00f, 1.60f) : 1.40f;
    float mul = g_state.bladeModeActive ? bmSpd : 1.00f;
    if (g_state.bladeModeActive && g_cfg.compensateBladeSpeedInSlowMo &&
        g_appliedWorldScale > 0.14f && g_appliedWorldScale < 0.99f) {
        mul /= g_appliedWorldScale;
    }
    return mul;
}

// Clear DL1's one-handed weapon-swap timing table contamination & day/night scale drift
// so katana swings never stick at ~0.40s and always match vanilla Stick2Close (22f @ 30fps = 0.733s).
void SanitizeVanillaWmcTimings(void* wmc) {
    if (!g_cfg.fixVanillaSpeedGlitch || !IsValidPtr(wmc) || !g_gameBase) return;
    auto* base = reinterpret_cast<uint8_t*>(wmc);
    float& scale0 = *reinterpret_cast<float*>(base + 0x2FC);
    float& scale1 = *reinterpret_cast<float*>(base + 0x300);
    if (std::fabs(scale0 - 1.0f) > 0.001f) scale0 = 1.0f;
    if (std::fabs(scale1 - 1.0f) > 0.001f) scale1 = 1.0f;

    // Only call RebuildAttackAnimTimings (0x00DB2E10) while BOTH normal & charge states are idle (-1)!
    // NOTE: Do NOT call 0x00DAE1A0 (CWeaponHitReactionController, which expects int slotIdx at +0x158,
    // whereas WeaponMeleeController stores float chargeTimestamp at +0x158 -> caused 0x009FB377 crash!).
    int curAtk = *reinterpret_cast<const int*>(base + 0x110);
    int chgAtk = *reinterpret_cast<const int*>(base + 0x114);
    if (curAtk != -1 || chgAtk != -1) return;

    float d0 = *reinterpret_cast<const float*>(base + 0x32C); // lr_empty (vanilla katana = 0.733s)
    float d1 = *reinterpret_cast<const float*>(base + 0x330); // rl_empty (vanilla katana = 0.733s)
    bool contaminated = (d0 > 0.05f && d0 < 0.65f) || (d1 > 0.05f && d1 < 0.65f);
    if (!g_needRebuildWmcTimings && !contaminated) return;

    static ULONGLONG s_lastRebuildMs = 0;
    ULONGLONG now = GetTickCount64();
    if (now - s_lastRebuildMs < 250) return;
    s_lastRebuildMs = now;

    using FnWmcVoid = void (__fastcall*)(void*);
    auto fnRebuildAnims = reinterpret_cast<FnWmcVoid>(g_gameBase + RVA_GAME_WMC_REBUILD_ANIMS);
    fnRebuildAnims(wmc);
    scale0 = 1.0f;
    scale1 = 1.0f;

    float newD0 = *reinterpret_cast<const float*>(base + 0x32C);
    float newD1 = *reinterpret_cast<const float*>(base + 0x330);
    if (newD0 >= 0.65f && newD1 >= 0.65f) {
        g_needRebuildWmcTimings = false;
        LogMsg("Rebuilt WMC katana timings cleanly (prev=%.3f/%.3fs -> %.3f/%.3fs)", d0, d1, newD0, newD1);
    }
}

int GetWmcLocalBladeType(void* wmc) {
    if (!IsValidPtr(wmc)) return 0;
    void* localPlayer = GetLocalPlayer();
    if (!localPlayer) return 0;
    void** vtbl = *reinterpret_cast<void***>(wmc);
    if (!IsValidPtr(vtbl)) return 0;
    using FnGetOwner = void* (__fastcall*)(void*);
    auto fnGetOwner = reinterpret_cast<FnGetOwner>(vtbl[0x20 / 8]);
    if (!IsValidPtr(reinterpret_cast<void*>(fnGetOwner))) return 0;
    if (fnGetOwner(wmc) != localPlayer) return 0;
    return g_state.activeBladeType;
}

#include "murasama_iai.h"

// =========================================================================
// HOOK 1: engine_x64_rwdi.dll!AnimTrackInstance::Update(self, dt)
// =========================================================================
using FnAnimUpdate = void (__fastcall*)(AnimTrackInstance*, float);
void __fastcall Hook_AnimTrackInstance_Update(AnimTrackInstance* self, float dt) {
    TickMainThread();

    if (IsValidPtr(self) && IsValidPtr(self->seqTrack) && IsValidPtr(self->seqTrack->name)) {
        const char* name = self->seqTrack->name;
        int bladeTrackType = 0;
        if (ContainsCI(name, "mgrblade")) {
            bladeTrackType = 1;
        } else if (ContainsCI(name, "mgrmura")) {
            bladeTrackType = 2;
        }

        if (bladeTrackType != 0) {
            if (bladeTrackType == 2 && HandleMurasamaIaiChargeLoop(self, name)) {
                g_swingTrace.sample(self, dt);
                g_detourAnimUpdate.Original<FnAnimUpdate>()(self, dt);
                return;
            }
            bool isAttack = ContainsCI(name, "melee_attack") && !ContainsCI(name, "_loop");
            bool isDraw = g_cfg.accelerateDraw && ContainsCI(name, "_prepare");
            if (isAttack || isDraw) {
                float mul = GetEffectiveSpeedMul(bladeTrackType);
                if (bladeTrackType == 2 && isAttack && HandleMurasamaIaiAnimUpdate(self, name, GetIaiIsolatedSpeedMul())) {
                    // Speed curve and radial shockwave handled by murasama_iai.h
                } else {
                    if (!g_loggedFirstAnimHit) {
                        g_loggedFirstAnimHit = true;
                        LogMsg("AnimUpdate hook active on '%s' (targetMul=%.2fx, origSpeedMul=%.2f)", name, mul, self->speedMul);
                    }
                    if (g_cfg.fixVanillaSpeedGlitch || std::fabs(self->speedMul - mul) > 0.001f) {
                        self->speedMul = mul;
                    }
                }
            }
            g_swingTrace.sample(self, dt);
        }
    }

    g_detourAnimUpdate.Original<FnAnimUpdate>()(self, dt);
}

// =========================================================================
// HOOK 1B..1E: WeaponMeleeController swing-interval & hit-window scaling
// =========================================================================
using FnWmcGetFloat = float (__fastcall*)(void*);
using FnWmcSetupHit = void (__fastcall*)(void*, int);

float __fastcall Hook_WMC_GetAttackDuration(void* wmc) {
    int btype = GetWmcLocalBladeType(wmc);
    NoteMurasamaWmc(wmc, btype);
    if (btype != 0) {
        SanitizeVanillaWmcTimings(wmc);
    }
    float dur = g_detourWmcAttackDur.Original<FnWmcGetFloat>()(wmc);
    if (btype != 0 && dur > 0.0f) {
        if (g_cfg.fixVanillaSpeedGlitch) {
            auto* base = reinterpret_cast<const uint8_t*>(wmc);
            int curAtk = *reinterpret_cast<const int*>(base + 0x110);
            int hitType = *reinterpret_cast<const int*>(base + 0x278);
            // Mid-swing failsafe: if first slash fired before AnimPrefix finished switching from a 1H stick (~0.40s)
            if ((curAtk == 0 || curAtk == 1) && hitType == -1 && dur > 0.05f && dur < 0.65f) {
                g_needRebuildWmcTimings = true;
                dur = 22.0f / 30.0f; // 0.733333s exact vanilla Stick2Close horizontal slash duration
            }
        }
        // Real melee swing proves player is in active gameplay, not in a menu (failsafe against missed Hide)
        if (g_state.uiMenuActive) SetUiMenuState(false, "WMC swing failsafe");
        dur = AdjustMurasamaIaiAttackDuration(wmc, btype, dur);
        float mul = (btype == 2 && g_iaiSwingActive) ? GetIaiIsolatedSpeedMul() : GetEffectiveSpeedMul(btype);
        if (!g_loggedFirstWmcHit) {
            g_loggedFirstWmcHit = true;
            LogMsg("WMC timing hook active: blade=%d origDur=%.3fs -> %.3fs (mul=%.2fx)", btype, dur, dur / mul, mul);
        }
        return dur / mul;
    }
    return dur;
}

float __fastcall Hook_WMC_GetNextSwingDelay(void* wmc) {
    int btype = GetWmcLocalBladeType(wmc);
    if (btype != 0) {
        SanitizeVanillaWmcTimings(wmc);
    }
    float dur = g_detourWmcNextDelay.Original<FnWmcGetFloat>()(wmc);
    if (btype != 0 && dur > 0.0f) {
        float mul = (btype == 2 && g_iaiSwingActive) ? GetIaiIsolatedSpeedMul() : GetEffectiveSpeedMul(btype);
        return dur / mul;
    }
    return dur;
}

float __fastcall Hook_WMC_GetEventDuration(void* wmc) {
    int btype = GetWmcLocalBladeType(wmc);
    if (btype != 0) {
        SanitizeVanillaWmcTimings(wmc);
    }
    float dur = g_detourWmcEventDur.Original<FnWmcGetFloat>()(wmc);
    if (btype != 0 && dur > 0.0f) {
        float mul = (btype == 2 && g_iaiSwingActive) ? GetIaiIsolatedSpeedMul() : GetEffectiveSpeedMul(btype);
        return dur / mul;
    }
    return dur;
}

void __fastcall Hook_WMC_SetupHitWindow(void* wmc, int attackType) {
    g_detourWmcSetupHitWin.Original<FnWmcSetupHit>()(wmc, attackType);
    int btype = GetWmcLocalBladeType(wmc);
    OnMurasamaSetupHitWindow(wmc, btype, attackType);
    if (btype != 0) {
        float mul = (btype == 2 && g_iaiSwingActive) ? GetIaiIsolatedSpeedMul() : GetEffectiveSpeedMul(btype);
        if (mul > 0.24f && std::fabs(mul - 1.0f) > 0.001f) {
            auto* base = reinterpret_cast<uint8_t*>(wmc);
            float& hitStart1 = *reinterpret_cast<float*>(base + 0x2A8);
            float& hitEnd1   = *reinterpret_cast<float*>(base + 0x2AC);
            float& hitStart2 = *reinterpret_cast<float*>(base + 0x720);
            float& hitEnd2   = *reinterpret_cast<float*>(base + 0x724);
            if (hitStart1 > 0.0f) hitStart1 /= mul;
            if (hitEnd1   > 0.0f) hitEnd1   /= mul;
            if (hitStart2 > 0.0f) hitStart2 /= mul;
            if (hitEnd2   > 0.0f) hitEnd2   /= mul;
        }
    }
}

using FnWmcHitSweep = uint8_t (__fastcall*)(void*, void*, void*, void*, int);
uint8_t __fastcall Hook_WMC_ComputeHitSweepContacts(void* wmc, void* outContacts, void* weapon, void* hitCtx, int handIdx) {
    int btype = GetWmcLocalBladeType(wmc);
    if (btype != 0 && IsValidPtr(hitCtx)) {
        float mul = (btype == 2 && g_iaiSwingActive) ? GetIaiIsolatedSpeedMul() : GetEffectiveSpeedMul(btype);
        if (mul > 0.24f && std::fabs(mul - 1.0f) > 0.001f) {
            auto* hc = reinterpret_cast<uint8_t*>(hitCtx);
            float& sTime = *reinterpret_cast<float*>(hc + 0x30);
            float& eTime = *reinterpret_cast<float*>(hc + 0x34);
            float savedS = sTime;
            float savedE = eTime;
            if (sTime > 0.0f) sTime *= mul;
            if (eTime > 0.0f) eTime *= mul;
            uint8_t res = g_detourWmcHitSweep.Original<FnWmcHitSweep>()(wmc, outContacts, weapon, hitCtx, handIdx);
            sTime = savedS;
            eTime = savedE;
            return res;
        }
    }
    return g_detourWmcHitSweep.Original<FnWmcHitSweep>()(wmc, outContacts, weapon, hitCtx, handIdx);
}

// =========================================================================
// HOOK 2: gamedll_x64_rwdi.dll!PlayerDI::GetMeleeDamage
// =========================================================================
using FnGetMeleeDmg = float (__fastcall*)(void*, float, void*, void*, float);
float __fastcall Hook_PlayerDI_GetMeleeDamage(void* player, float baseDmg, void* weapon, void* unk3, float unk4) {
    float dmg = g_detourMeleeDmg.Original<FnGetMeleeDmg>()(player, baseDmg, weapon, unk3, unk4);
    int btype = GetWeaponBladeType(weapon);
    if (btype == 1) {
        dmg *= g_cfg.hfBladeDamageMul;
    } else if (btype == 2) {
        dmg *= g_cfg.murasamaDamageMul;
    }
    if (btype != 0 && g_state.bladeModeActive) {
        dmg *= g_cfg.bladeModeDamageMul;
    }
    return dmg;
}

// =========================================================================
// HOOK 3: gamedll_x64_rwdi.dll!TrickyWeaponManager::IsIgnoreArmor
// =========================================================================
using FnIsIgnoreArmor = uint8_t (__fastcall*)(void*, void*);
uint8_t __fastcall Hook_TrickyWeaponManager_IsIgnoreArmor(void* mgr, void* weapon) {
    if (g_state.bladeModeActive && g_cfg.bladeModeIgnoreArmor) {
        if (GetWeaponBladeType(weapon) != 0) {
            return 1;
        }
    }
    return g_detourIgnoreArmor.Original<FnIsIgnoreArmor>()(mgr, weapon);
}

// =========================================================================
// HOOK 4A & 4B: Infinite Durability (0 durability loss on melee & throws)
// =========================================================================
using FnDecreaseCond = void (__fastcall*)(void*, float);
void __fastcall Hook_InventoryItem_DecreaseCondition(void* item, float amount) {
    if (g_cfg.infiniteDurability && IsValidPtr(item)) {
        if (GetWeaponBladeType(reinterpret_cast<uint8_t*>(item) + 0x58) != 0) {
            return;
        }
    }
    g_detourDecreaseCond.Original<FnDecreaseCond>()(item, amount);
}

using FnDurabilityLoss = float (__fastcall*)(void*, void*, float);
float __fastcall Hook_PlayerDI_GetWeaponDurabilityLoss(void* player, void* itemInfo, float baseLoss) {
    if (g_cfg.infiniteDurability && IsValidPtr(itemInfo)) {
        if (GetWeaponBladeType(reinterpret_cast<uint8_t*>(itemInfo) + 0x18) != 0) {
            return 0.0f;
        }
    }
    return g_detourDurabilityLoss.Original<FnDurabilityLoss>()(player, itemInfo, baseLoss);
}

// =========================================================================
// HOOK 5: Strictly 0 upgrade slots for both HF Blade & Murasama
// =========================================================================
using FnGetCraftingSlots0 = uint32_t (__fastcall*)(void*);
uint32_t __fastcall Hook_ItemDesc_GetCraftingSlots0(void* self) {
    if (g_cfg.disableUpgradeSlots && IsValidPtr(self)) {
        void* inner = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(self) + 0x8);
        if (IsValidPtr(inner) && GetWeaponBladeType(self) != 0) {
            return 0;
        }
    }
    return g_detourCraftingSlots0.Original<FnGetCraftingSlots0>()(self);
}

// =========================================================================
// HOOK 6: ItemDescWithContext::GetDamage (syncs BOTH UI panel & real combat)
// =========================================================================
using FnItemGetDamage = float (__fastcall*)(void*);
float __fastcall Hook_ItemDesc_GetDamage(void* self) {
    if (IsValidPtr(self)) {
        void* inner = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(self) + 0x8);
        if (IsValidPtr(inner)) {
            int btype = GetWeaponBladeType(self);
            if (btype == 1 && g_cfg.hfBladeAbsorbedDmg > 0.0f) {
                return g_cfg.hfBladeAbsorbedDmg;
            }
            if (btype == 2 && g_cfg.murasamaAbsorbedDmg > 0.0f) {
                return g_cfg.murasamaAbsorbedDmg;
            }
        }
    }
    return g_detourItemGetDamage.Original<FnItemGetDamage>()(self);
}

// =========================================================================
// HOOK 6B: ItemDescWithContext::GetColor (VTable hook: keep script Color_Orange / Color_Platinum)
// =========================================================================
int __fastcall Hook_ItemDesc_GetColor(void* self) {
    if (IsValidPtr(self)) {
        void* inner = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(self) + 0x8);
        if (IsValidPtr(inner) && GetWeaponBladeType(self) != 0) {
            void** innerVtbl = *reinterpret_cast<void***>(inner);
            if (IsValidPtr(innerVtbl)) {
                auto fnInnerColor = reinterpret_cast<FnItemGetColor>(innerVtbl[0x150 / 8]);
                if (IsValidPtr(reinterpret_cast<void*>(fnInnerColor))) {
                    return fnInnerColor(inner);
                }
            }
        }
    }
    return g_origItemGetColor ? g_origItemGetColor(self) : 0;
}

int GetDonorWeaponColor(void* baseDesc) {
    if (!IsValidPtr(baseDesc)) return 0;
    int col = 0;
    if (g_origItemGetColor) {
        col = g_origItemGetColor(baseDesc);
    } else {
        void** vtbl = *reinterpret_cast<void***>(baseDesc);
        if (IsValidPtr(vtbl)) {
            auto fn = reinterpret_cast<FnItemGetColor>(vtbl[0x150 / 8]);
            if (IsValidPtr(reinterpret_cast<void*>(fn))) col = fn(baseDesc);
        }
    }
    if (col < 0 || col > 5) col = 0;
    return col;
}

float GetMurasamaResonanceQualityMul(int color, const char** outTierName) {
    const char* name = "WHITE";
    float mul = 1.00f;
    switch (color) {
        case 1: name = "GREEN";    mul = g_cfg.muraQualityMulGreen;    break;
        case 2: name = "BLUE";     mul = g_cfg.muraQualityMulBlue;     break;
        case 3: name = "VIOLET";   mul = g_cfg.muraQualityMulViolet;   break;
        case 4: name = "ORANGE";   mul = g_cfg.muraQualityMulOrange;   break;
        case 5: name = "PLATINUM"; mul = g_cfg.muraQualityMulPlatinum; break;
        default: break;
    }
    if (mul < 0.10f) mul = 1.00f;
    if (outTierName) *outTierName = name;
    return mul;
}

// =========================================================================
// HOOK 7: CraftItem (in-game Resonance Sync blueprints consume base weapon)
// Full 7-arg signature verified from gamedll_x64_rwdi.dll @ 0x0037BDC0:
//   [rbp+0xE0] = RSP0+0x28 (arg5), [rbp+0xE8] = RSP0+0x30 (arg6), [rbp+0xF0] = RSP0+0x38 (arg7/outCreated)
// =========================================================================
using FnCraftItem = int (__fastcall*)(void*, void*, void*, void*, void*, uint64_t, void**);
int __fastcall Hook_CraftItem(void* ctx, void* baseItem, void* craftPlanDesc, void* player,
                              void* arg5, uint64_t arg6, void** outCreated) {
    int syncMode = GetCraftSyncMode(craftPlanDesc);
    if (syncMode == 0 || !IsValidPtr(baseItem) || !IsValidPtr(player)) {
        return g_detourCraftItem.Original<FnCraftItem>()(ctx, baseItem, craftPlanDesc, player, arg5, arg6, outCreated);
    }
    const bool isResonance = (syncMode == 1 || syncMode == 2);
    const int targetBlade = (syncMode == 1) ? 1 : 2;

    // Read donor weapon full UI damage & quality BEFORE original CraftItem consumes & destroys baseItem
    void* baseDesc = reinterpret_cast<uint8_t*>(baseItem) + 0x58;
    float donorSkill = 1.0f;
    float donorUiDmg = ComputeWeaponUiDamage(baseDesc, &donorSkill);
    int donorColor = GetDonorWeaponColor(baseDesc);
    char donorLabel[32] = "WEAPON";
    if (const TtlString* dn = GetItemDescName(baseDesc)) {
        FormatShortWeaponLabel(dn->ptr, dn->len, donorLabel, sizeof(donorLabel));
    }

    // Snapshot existing copies of target blade (used for Resonance de-duplication)
    void* prevBlades[32] = {};
    float targetSkillMul = 0.0f;
    int prevCount = CollectExistingTargetBlades(player, targetBlade, prevBlades, 32, &targetSkillMul);

    int ret = g_detourCraftItem.Original<FnCraftItem>()(ctx, baseItem, craftPlanDesc, player, arg5, arg6, outCreated);
    if (ret == 0 && donorUiDmg >= 1.0f) {
        if (targetSkillMul <= 0.01f) {
            CollectExistingTargetBlades(player, targetBlade, nullptr, 0, &targetSkillMul);
        }
        if (targetSkillMul <= 0.01f) targetSkillMul = (donorSkill > 0.01f) ? donorSkill : 1.0f;

        const char* tierName = "WHITE";
        float qualityMul = (syncMode == 2) ? GetMurasamaResonanceQualityMul(donorColor, &tierName) : 1.00f;
        float finalUiDmg = donorUiDmg * qualityMul;

        float newRawBaseDmg = finalUiDmg / targetSkillMul;
        if (newRawBaseDmg < 1.0f) newRawBaseDmg = 1.0f;

        if (targetBlade == 1) {
            g_cfg.hfBladeAbsorbedDmg = newRawBaseDmg;
        } else {
            // syncMode == 2 applies donor quality bonus; syncMode == 3 (initial Murasama craft) inherits 1.00x
            g_cfg.murasamaAbsorbedDmg = newRawBaseDmg;
        }
        SaveConfig();

        // Only de-duplicate for Resonance Sync blueprints; normal Murasama craft keeps the crafted blade
        if (isResonance && prevCount > 0) {
            void* hinted = (outCreated && IsValidPtr(outCreated)) ? *outCreated : nullptr;
            RemoveDuplicateCraftedBlade(player, targetBlade, prevBlades, prevCount, hinted);
        }

        char msg[128];
        if (syncMode == 2 && qualityMul > 1.001f) {
            std::snprintf(msg, sizeof(msg), "MURASAMA RESONANCE: %s [%s x%.2f] -> %.0f DMG",
                          donorLabel, tierName, qualityMul, finalUiDmg);
        } else {
            std::snprintf(msg, sizeof(msg), "%s %s: %s (%.0f DMG)",
                          (targetBlade == 1) ? "HF BLADE" : "MURASAMA",
                          isResonance ? "RESONANCE" : "FORGED",
                          donorLabel, finalUiDmg);
        }
        SetStatusToast(msg, 3200);
        LogMsg("Craft Sync OK (mode=%d): donor='%s' color=%d(%s) uiDmg=%.1f qMul=%.2fx finalUi=%.1f donorSkill=%.3f targetSkill=%.3f -> blade=%d rawBase=%.2f (prevCount=%d)",
               syncMode, donorLabel, donorColor, tierName, donorUiDmg, qualityMul, finalUiDmg, donorSkill, targetSkillMul, targetBlade, newRawBaseDmg, prevCount);
    }
    return ret;
}

} // namespace

namespace GameHooks {

bool Install() {
    HMODULE hEng = GetModuleHandleA("engine_x64_rwdi.dll");
    HMODULE hGame = GetModuleHandleA("gamedll_x64_rwdi.dll");
    if (!hEng || !hGame) {
        LogMsg("Waiting for engine/gamedll failed: eng=%p game=%p", hEng, hGame);
        return false;
    }
    g_engineBase = reinterpret_cast<uintptr_t>(hEng);
    g_gameBase = reinterpret_cast<uintptr_t>(hGame);
    LogMsg("Modules found: engine=0x%llX gamedll=0x%llX",
           static_cast<unsigned long long>(g_engineBase),
           static_cast<unsigned long long>(g_gameBase));

    // Exact verified prologues (zero RIP-relative bytes)
    static const uint8_t sigAnimUpdate[16] = {
        0x40, 0x53, 0x48, 0x83, 0xEC, 0x70, 0x48, 0x8B,
        0x41, 0x10, 0x48, 0x8B, 0xD9, 0x48, 0x85, 0xC0
    };
    static const uint8_t sigWmcAttackDur[17] = {
        0x48, 0x89, 0x5C, 0x24, 0x08, 0x57, 0x48, 0x83, 0xEC, 0x20,
        0x48, 0x63, 0xB9, 0x10, 0x01, 0x00, 0x00
    };
    static const uint8_t sigWmcNextDelay[17] = {
        0x48, 0x63, 0x81, 0x14, 0x01, 0x00, 0x00, 0x48, 0x8B, 0xD1,
        0x48, 0x63, 0x89, 0x78, 0x02, 0x00, 0x00
    };
    static const uint8_t sigWmcEventDur[15] = {
        0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x74, 0x24, 0x10,
        0x57, 0x48, 0x83, 0xEC, 0x20
    };
    static const uint8_t sigWmcSetupHit[15] = {
        0x40, 0x55, 0x56, 0x48, 0x8D, 0x6C, 0x24, 0xF8,
        0x48, 0x81, 0xEC, 0x08, 0x01, 0x00, 0x00
    };
    static const uint8_t sigWmcHitSweep[15] = {
        0x48, 0x8B, 0xC4, 0x4C, 0x89, 0x40, 0x18, 0x48,
        0x89, 0x50, 0x10, 0x55, 0x53, 0x56, 0x57
    };
    static const uint8_t sigMeleeDmg[18] = {
        0x40, 0x53, 0x55, 0x41, 0x57, 0x48, 0x81, 0xEC, 0x80, 0x00, 0x00, 0x00,
        0x44, 0x0F, 0x29, 0x4C, 0x24, 0x40
    };
    static const uint8_t sigIgnoreArmor[15] = {
        0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x74, 0x24, 0x10,
        0x57, 0x48, 0x83, 0xEC, 0x20
    };
    static const uint8_t sigDecreaseCond[17] = {
        0x48, 0x8B, 0xC4, 0x55, 0x41, 0x55, 0x48, 0x8D,
        0x68, 0xA1, 0x48, 0x81, 0xEC, 0xB8, 0x00, 0x00, 0x00
    };
    static const uint8_t sigDurabilityLoss[19] = {
        0x48, 0x89, 0x5C, 0x24, 0x10, 0x56, 0x48, 0x83,
        0xEC, 0x50, 0x48, 0x8D, 0x5A, 0x18, 0x0F, 0x29,
        0x74, 0x24, 0x40
    };
    static const uint8_t sigCraftingSlots0[16] = {
        0x40, 0x53, 0x48, 0x83, 0xEC, 0x20, 0x48, 0x8B,
        0xD9, 0x48, 0x8B, 0x49, 0x08, 0x48, 0x85, 0xC9
    };
    static const uint8_t sigItemGetDamage[16] = {
        0x48, 0x89, 0x5C, 0x24, 0x08, 0x57, 0x48, 0x83,
        0xEC, 0x40, 0x48, 0x8B, 0x01, 0x48, 0x8B, 0xD9
    };
    static const uint8_t sigCraftItem[19] = {
        0x48, 0x89, 0x4C, 0x24, 0x08, 0x55, 0x56, 0x41,
        0x54, 0x41, 0x56, 0x48, 0x8D, 0xAC, 0x24, 0x68,
        0xFF, 0xFF, 0xFF
    };

    g_state.hookAnimOk = g_detourAnimUpdate.Install(
        reinterpret_cast<void*>(g_engineBase + RVA_ENGINE_ANIM_UPDATE),
        reinterpret_cast<void*>(&Hook_AnimTrackInstance_Update),
        16, sigAnimUpdate, sizeof(sigAnimUpdate));
    LogMsg("Hook AnimTrackInstance::Update -> %s", g_state.hookAnimOk ? "OK" : "SIG MISMATCH / FAIL");

    bool wmc1 = g_detourWmcAttackDur.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_WMC_ATTACK_DUR),
        reinterpret_cast<void*>(&Hook_WMC_GetAttackDuration),
        17, sigWmcAttackDur, sizeof(sigWmcAttackDur));
    bool wmc2 = g_detourWmcNextDelay.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_WMC_NEXT_DELAY),
        reinterpret_cast<void*>(&Hook_WMC_GetNextSwingDelay),
        17, sigWmcNextDelay, sizeof(sigWmcNextDelay));
    bool wmc3 = g_detourWmcEventDur.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_WMC_EVENT_DUR),
        reinterpret_cast<void*>(&Hook_WMC_GetEventDuration),
        15, sigWmcEventDur, sizeof(sigWmcEventDur));
    bool wmc4 = g_detourWmcSetupHitWin.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_WMC_SETUP_HITWIN),
        reinterpret_cast<void*>(&Hook_WMC_SetupHitWindow),
        15, sigWmcSetupHit, sizeof(sigWmcSetupHit));
    bool wmc5 = g_detourWmcHitSweep.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_WMC_HIT_SWEEP),
        reinterpret_cast<void*>(&Hook_WMC_ComputeHitSweepContacts),
        15, sigWmcHitSweep, sizeof(sigWmcHitSweep));
    g_state.hookWmcOk = (wmc1 && wmc2 && wmc3 && wmc4 && wmc5);
    LogMsg("Hook WMC timing (dur=%d next=%d ev=%d hit=%d sweep=%d) -> %s",
           wmc1 ? 1 : 0, wmc2 ? 1 : 0, wmc3 ? 1 : 0, wmc4 ? 1 : 0, wmc5 ? 1 : 0,
           g_state.hookWmcOk ? "OK" : "PARTIAL/FAIL");

    g_state.hookDmgOk = g_detourMeleeDmg.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_GET_MELEE_DMG),
        reinterpret_cast<void*>(&Hook_PlayerDI_GetMeleeDamage),
        18, sigMeleeDmg, sizeof(sigMeleeDmg));
    LogMsg("Hook PlayerDI::GetMeleeDamage -> %s", g_state.hookDmgOk ? "OK" : "SIG MISMATCH / FAIL");

    g_state.hookArmorOk = g_detourIgnoreArmor.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_IS_IGNORE_ARMOR),
        reinterpret_cast<void*>(&Hook_TrickyWeaponManager_IsIgnoreArmor),
        15, sigIgnoreArmor, sizeof(sigIgnoreArmor));
    LogMsg("Hook TrickyWeaponManager::IsIgnoreArmor -> %s", g_state.hookArmorOk ? "OK" : "SIG MISMATCH / FAIL");

    bool dur1 = g_detourDecreaseCond.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_DECREASE_COND),
        reinterpret_cast<void*>(&Hook_InventoryItem_DecreaseCondition),
        17, sigDecreaseCond, sizeof(sigDecreaseCond));
    bool dur2 = g_detourDurabilityLoss.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_DURABILITY_LOSS),
        reinterpret_cast<void*>(&Hook_PlayerDI_GetWeaponDurabilityLoss),
        19, sigDurabilityLoss, sizeof(sigDurabilityLoss));
    g_state.hookDurabilityOk = (dur1 && dur2);
    LogMsg("Hook Durability (dec=%d loss=%d) -> %s", dur1 ? 1 : 0, dur2 ? 1 : 0, g_state.hookDurabilityOk ? "OK" : "FAIL");

    g_state.hookNoSlotsOk = g_detourCraftingSlots0.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_CRAFTING_SLOTS0),
        reinterpret_cast<void*>(&Hook_ItemDesc_GetCraftingSlots0),
        16, sigCraftingSlots0, sizeof(sigCraftingSlots0));
    LogMsg("Hook ItemDescWithContext::GetCraftingSlots0 -> %s", g_state.hookNoSlotsOk ? "OK" : "FAIL");

    g_state.hookPanelDmgOk = g_detourItemGetDamage.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_ITEM_GET_DAMAGE),
        reinterpret_cast<void*>(&Hook_ItemDesc_GetDamage),
        16, sigItemGetDamage, sizeof(sigItemGetDamage));
    LogMsg("Hook ItemDescWithContext::GetDamage -> %s", g_state.hookPanelDmgOk ? "OK" : "FAIL");

    g_state.hookCraftOk = g_detourCraftItem.Install(
        reinterpret_cast<void*>(g_gameBase + RVA_GAME_CRAFT_ITEM),
        reinterpret_cast<void*>(&Hook_CraftItem),
        19, sigCraftItem, sizeof(sigCraftItem));
    LogMsg("Hook CraftItem (Resonance Sync) -> %s", g_state.hookCraftOk ? "OK" : "FAIL");

    // VTable hook for ItemDescWithContext::GetColor (slot +0x150)
    g_ctxVtbl = reinterpret_cast<void**>(g_gameBase + RVA_GAME_CTX_VTABLE);
    void* expectedColorFn = reinterpret_cast<void*>(g_gameBase + RVA_GAME_ITEM_GET_COLOR);
    if (g_ctxVtbl[0x150 / 8] == expectedColorFn) {
        DWORD oldProt = 0;
        if (VirtualProtect(&g_ctxVtbl[0x150 / 8], sizeof(void*), PAGE_READWRITE, &oldProt)) {
            g_origItemGetColor = reinterpret_cast<FnItemGetColor>(g_ctxVtbl[0x150 / 8]);
            g_ctxVtbl[0x150 / 8] = reinterpret_cast<void*>(&Hook_ItemDesc_GetColor);
            VirtualProtect(&g_ctxVtbl[0x150 / 8], sizeof(void*), oldProt, &oldProt);
            g_colorVtblHooked = true;
        }
    }
    LogMsg("Hook ItemDescWithContext::GetColor (VTable) -> %s", g_colorVtblHooked ? "OK" : "FAIL");

    InstallMurasamaIai();

    // VTable hook for engine IUICursor Show/Hide (slots 140=+0x460 BaseHide, 167=ShowScreen, 168/169=HideScreen)
    void** cursorVtbl = reinterpret_cast<void**>(GetProcAddress(hEng, "??_7IUICursor@@6B@"));
    void* fnShowExp = reinterpret_cast<void*>(GetProcAddress(hEng, "?ShowScreen@IUICursor@@UEAAXPEAVIUIData@@@Z"));
    void* fnHideBExp = reinterpret_cast<void*>(GetProcAddress(hEng, "?HideScreen@IUICursor@@UEAAX_N@Z"));
    void* fnHideExp = reinterpret_cast<void*>(GetProcAddress(hEng, "?HideScreen@IUICursor@@UEAAXXZ"));
    if (IsValidPtr(cursorVtbl) && fnShowExp && fnHideBExp && fnHideExp &&
        cursorVtbl[167] == fnShowExp && cursorVtbl[168] == fnHideBExp && cursorVtbl[169] == fnHideExp) {
        DWORD oldProt = 0;
        if (VirtualProtect(&cursorVtbl[140], sizeof(void*) * 30, PAGE_READWRITE, &oldProt)) {
            g_uiCursorVtbl = cursorVtbl;
            g_origUiCursorBaseHide = reinterpret_cast<FnUiCursorHide>(cursorVtbl[140]);
            g_origUiCursorShow = reinterpret_cast<FnUiCursorShow>(cursorVtbl[167]);
            g_origUiCursorHideB = reinterpret_cast<FnUiCursorHideB>(cursorVtbl[168]);
            g_origUiCursorHide = reinterpret_cast<FnUiCursorHide>(cursorVtbl[169]);
            cursorVtbl[140] = reinterpret_cast<void*>(&Hook_UICursor_BaseHide);
            cursorVtbl[167] = reinterpret_cast<void*>(&Hook_UICursor_ShowScreen);
            cursorVtbl[168] = reinterpret_cast<void*>(&Hook_UICursor_HideScreenB);
            cursorVtbl[169] = reinterpret_cast<void*>(&Hook_UICursor_HideScreen);
            VirtualProtect(&cursorVtbl[140], sizeof(void*) * 30, oldProt, &oldProt);
            g_uiCursorVtblHooked = true;
        }
    }
    LogMsg("Hook IUICursor Show/Hide (VTable+BaseHide) -> %s", g_uiCursorVtblHooked ? "OK" : "FAIL");

    LoadBladeModeSfx();

    g_state.hooksReady = g_state.hookAnimOk;
    return g_state.hooksReady;
}

void Uninstall() {
    PlaySoundA(nullptr, nullptr, 0);
    g_sfxEnterWav.clear();
    g_sfxExitWav.clear();
    if (g_state.bladeModeActive) {
        ApplyWorldTimeScale(1.0f);
        g_state.bladeModeActive = false;
    }
    if (g_uiCursorVtblHooked && g_uiCursorVtbl) {
        DWORD oldProt = 0;
        if (VirtualProtect(&g_uiCursorVtbl[140], sizeof(void*) * 30, PAGE_READWRITE, &oldProt)) {
            g_uiCursorVtbl[140] = reinterpret_cast<void*>(g_origUiCursorBaseHide);
            g_uiCursorVtbl[167] = reinterpret_cast<void*>(g_origUiCursorShow);
            g_uiCursorVtbl[168] = reinterpret_cast<void*>(g_origUiCursorHideB);
            g_uiCursorVtbl[169] = reinterpret_cast<void*>(g_origUiCursorHide);
            VirtualProtect(&g_uiCursorVtbl[140], sizeof(void*) * 30, oldProt, &oldProt);
        }
        g_uiCursorVtblHooked = false;
    }
    UninstallMurasamaIai();
    if (g_colorVtblHooked && g_ctxVtbl && g_origItemGetColor) {
        DWORD oldProt = 0;
        if (VirtualProtect(&g_ctxVtbl[0x150 / 8], sizeof(void*), PAGE_READWRITE, &oldProt)) {
            g_ctxVtbl[0x150 / 8] = reinterpret_cast<void*>(g_origItemGetColor);
            VirtualProtect(&g_ctxVtbl[0x150 / 8], sizeof(void*), oldProt, &oldProt);
        }
        g_colorVtblHooked = false;
    }
    g_detourCraftItem.Uninstall();
    g_detourItemGetDamage.Uninstall();
    g_detourCraftingSlots0.Uninstall();
    g_detourDurabilityLoss.Uninstall();
    g_detourDecreaseCond.Uninstall();
    g_detourIgnoreArmor.Uninstall();
    g_detourMeleeDmg.Uninstall();
    g_detourWmcHitSweep.Uninstall();
    g_detourWmcSetupHitWin.Uninstall();
    g_detourWmcEventDur.Uninstall();
    g_detourWmcNextDelay.Uninstall();
    g_detourWmcAttackDur.Uninstall();
    g_detourAnimUpdate.Uninstall();
}

void RequestToggleBladeMode() {
    g_pendingToggleBladeMode.store(true);
}

void ApplyLiveSlowMoIfActive() {
    g_pendingReapplySlowMo.store(true);
}

void RequestResetBladePanel(int targetBladeType) {
    if (targetBladeType == 1 || targetBladeType == 2) {
        g_pendingResetTarget.store(targetBladeType);
    }
}

} // namespace GameHooks
