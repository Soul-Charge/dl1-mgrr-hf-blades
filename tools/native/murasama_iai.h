#pragma once
// Confirm a hold once before applying Iai effects.
// - 360-deg live Ragdoll knockdown (2-pass DamageType_Push=20 + DamageType_Cut=1, preserving exact Force=240.0 & UpLift=0.0)

struct IaiVec3 {
    float x;
    float y;
    float z;
};

constexpr uintptr_t RVA_GAME_SPATIAL_SPHERE      = 0x00121E90;
constexpr uintptr_t RVA_GAME_APPLY_SHOCKWAVE_HIT = 0x00DC7190;
constexpr uintptr_t RVA_GAME_ITEM_GET_FORCE      = 0x007497E0; // ItemDescWithContext::GetForce (+0x9D8)
constexpr uintptr_t RVA_GAME_ITEM_GET_DMG_TYPE   = 0x00749860; // ItemDescWithContext::GetDamageType (+0x988)
constexpr uintptr_t RVA_GAME_SLOT_BOUNDS_LOOP1   = 0x00BB5811; // PlayerDI save quickslot restore loop 1 (off-by-one jg -> jae vec.count)
constexpr uintptr_t RVA_GAME_SLOT_BOUNDS_LOOP2   = 0x00BB5961; // PlayerDI save quickslot restore loop 2 (off-by-one jg -> jae vec.count)

using FnSpatialSphere     = void (__fastcall*)(void*, int, const float*, TtlPtrVec*);
using FnApplyShockwaveHit = void (__fastcall*)(void*, void*, void*, float, const IaiVec3*);
using FnItemGetForce      = float (__fastcall*)(void*);
using FnItemGetDmgType    = int (__fastcall*)(void*);

FnSpatialSphere      g_fnSpatialSphere = nullptr;
FnApplyShockwaveHit  g_fnApplyShockwaveHit = nullptr;
bool                 g_iaiProcsOk = false;

FnItemGetForce       g_origItemGetForce = nullptr;
FnItemGetDmgType     g_origItemGetDmgType = nullptr;
bool                 g_iaiVtblHooked = false;
bool                 g_slotBoundsLoop1Patched = false;
bool                 g_slotBoundsLoop2Patched = false;

static const uint8_t kOrigSlotBounds1[11] = {
    0x66, 0x41, 0x3B, 0x7D, 0x20, 0x0F, 0x8F, 0xA2, 0x00, 0x00, 0x00
};
// cmp edi, dword ptr [rbp-0x10]; nop2; jae +0xA2 (0x00BB58BE)
static const uint8_t kPatchSlotBounds1[11] = {
    0x3B, 0x7D, 0xF0, 0x66, 0x90, 0x0F, 0x83, 0xA2, 0x00, 0x00, 0x00
};

static const uint8_t kOrigSlotBounds2[14] = {
    0x66, 0x41, 0x3B, 0xBD, 0x00, 0x02, 0x00, 0x00, 0x0F, 0x8F, 0x83, 0x00, 0x00, 0x00
};
// cmp edi, dword ptr [rbp-0x10]; nop5; jae +0x83 (0x00BB59F2)
static const uint8_t kPatchSlotBounds2[14] = {
    0x3B, 0x7D, 0xF0, 0x0F, 0x1F, 0x44, 0x00, 0x00, 0x0F, 0x83, 0x83, 0x00, 0x00, 0x00
};

std::vector<uint8_t> g_sfxIaiChargeWav;
std::vector<uint8_t> g_sfxIaiSlashWav;
bool                 g_iaiChargeSfxPlaying = false;

void*                g_lastMuraWmc = nullptr;
int                  g_iaiShockwavePass = 0;       // 0=inactive, 1=Ragdoll Push (0 dmg), 2=Cut Damage
bool                 g_iaiTargetInRagdoll = false; // prevents double Force impulse in Pass 2

bool                 g_iaiSwingActive = false;
uint32_t             g_iaiSwingId = 0;
uint32_t             g_iaiShockwaveFiredId = 0;
ULONGLONG            g_iaiLastDenyToastMs = 0;
bool                 g_loggedFirstIai = false;

float __fastcall Hook_ItemDesc_GetForce(void* self) {
    if (g_iaiShockwavePass == 1) {
        return g_cfg.murasamaIaiForce; // Exact 1x Force (240.0f) during Ragdoll activation pass
    }
    if (g_iaiShockwavePass == 2) {
        // If Pass 1 already activated Ragdoll & queued 1x Force, return 0.0f to prevent double impulse!
        return g_iaiTargetInRagdoll ? 0.0f : g_cfg.murasamaIaiForce;
    }
    return g_origItemGetForce ? g_origItemGetForce(self) : 0.0f;
}

int __fastcall Hook_ItemDesc_GetDamageType(void* self) {
    if (g_iaiShockwavePass == 1) {
        // DamageType_Push (20): triggers HumanLogicModule::OnTakeDamage (0x002ABE70 -> 0x005E9BA0)
        // live Ragdoll knockdown without altering Force or UpLift!
        return 20;
    }
    // Pass 2 & normal play: preserve original DamageType_Cut (1) for authentic katana dismemberment!
    return g_origItemGetDmgType ? g_origItemGetDmgType(self) : 1;
}

bool VerifyPrologueBytes(uintptr_t addr, const uint8_t* expected, size_t len) {
    if (!IsValidPtr(reinterpret_cast<const void*>(addr))) return false;
    return std::memcmp(reinterpret_cast<const void*>(addr), expected, len) == 0;
}

bool ApplyCodeBytesChecked(uintptr_t addr, const uint8_t* expected, const uint8_t* patch, size_t len) {
    if (!VerifyPrologueBytes(addr, expected, len)) return false;
    DWORD oldProt = 0;
    void* p = reinterpret_cast<void*>(addr);
    if (!VirtualProtect(p, len, PAGE_EXECUTE_READWRITE, &oldProt)) return false;
    std::memcpy(p, patch, len);
    VirtualProtect(p, len, oldProt, &oldProt);
    FlushInstructionCache(GetCurrentProcess(), p, len);
    return true;
}

// Mirrors engine_x64_rwdi.dll!IControlObject::TakeDamage (0x0013E3AD..0x0013E3C4):
//   mov rax, [rdi+0x08]; mov rcx, [rax+0x48]; test rcx, rcx; mov rdx, [rcx+0x770]; test rdx, rdx
bool IsTargetRagdollActive(const void* target) {
    if (!IsValidPtr(target)) return false;
    const void* comp = *reinterpret_cast<const void* const*>(reinterpret_cast<const uint8_t*>(target) + 0x08);
    if (!IsValidPtr(comp)) return false;
    const void* ragCtrl = *reinterpret_cast<const void* const*>(reinterpret_cast<const uint8_t*>(comp) + 0x48);
    if (!IsValidPtr(ragCtrl)) return false;
    const void* ragBody = *reinterpret_cast<const void* const*>(reinterpret_cast<const uint8_t*>(ragCtrl) + 0x770);
    return ragBody != nullptr;
}

void LoadMurasamaIaiSfx() {
    if (!g_modDir[0]) return;
    char chgPath[MAX_PATH] = {};
    char slsPath[MAX_PATH] = {};
    std::snprintf(chgPath, sizeof(chgPath), "%s\\murasama_iai_charge.wav", g_modDir);
    std::snprintf(slsPath, sizeof(slsPath), "%s\\murasama_iai_slash.wav", g_modDir);
    float vol = (g_cfg.bladeModeSfxVolume > 0.05f) ? g_cfg.bladeModeSfxVolume : 0.75f;
    bool okChg = LoadScaledWavFile(chgPath, vol, g_sfxIaiChargeWav);
    bool okSls = LoadScaledWavFile(slsPath, vol, g_sfxIaiSlashWav);
    bool mixed = okSls && IaiAudio::mix(g_sfxIaiSlashWav, vol);
    LogMsg("Iai ignition mix: %s", mixed ? "ready" : "use original");
    LogMsg("Murasama Iai SFX loaded: charge=%s (%zu B) slash=%s (%zu B)",
           okChg ? "OK" : "MISSING", g_sfxIaiChargeWav.size(),
           okSls ? "OK" : "MISSING", g_sfxIaiSlashWav.size());
}

void PlayMurasamaIaiSfx(bool isCharge) {
    if (!isCharge) OverlayDX11::IgniteIai();
    if (g_cfg.bladeModeSfxVolume <= 0.001f) return;
    const auto& buf = isCharge ? g_sfxIaiChargeWav : g_sfxIaiSlashWav;
    if (buf.empty()) return;
    PlaySoundA(reinterpret_cast<LPCSTR>(buf.data()), nullptr, SND_MEMORY | SND_ASYNC | SND_NODEFAULT);
}

void InstallMurasamaIai() {
    static const uint8_t sigSpatialSphere[10] = {
        0x48, 0x89, 0x6C, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18
    };
    static const uint8_t sigApplyShockwave[16] = {
        0x48, 0x89, 0x74, 0x24, 0x18, 0x55, 0x57, 0x41,
        0x56, 0x48, 0x8D, 0xAC, 0x24, 0x70, 0xFF, 0xFF
    };

    uintptr_t addrSpatial = g_gameBase + RVA_GAME_SPATIAL_SPHERE;
    uintptr_t addrShock   = g_gameBase + RVA_GAME_APPLY_SHOCKWAVE_HIT;
    bool okSpatial = VerifyPrologueBytes(addrSpatial, sigSpatialSphere, sizeof(sigSpatialSphere));
    bool okShock   = VerifyPrologueBytes(addrShock, sigApplyShockwave, sizeof(sigApplyShockwave));

    if (okSpatial && okShock) {
        g_fnSpatialSphere     = reinterpret_cast<FnSpatialSphere>(addrSpatial);
        g_fnApplyShockwaveHit = reinterpret_cast<FnApplyShockwaveHit>(addrShock);
        g_iaiProcsOk = true;
    }
    LogMsg("Murasama Iai procs (spatial=%d shockwave=%d) -> %s",
           okSpatial ? 1 : 0, okShock ? 1 : 0, g_iaiProcsOk ? "OK" : "SIG MISMATCH");

    if (IsValidPtr(g_ctxVtbl)) {
        void* expForce   = reinterpret_cast<void*>(g_gameBase + RVA_GAME_ITEM_GET_FORCE);
        void* expDmgType = reinterpret_cast<void*>(g_gameBase + RVA_GAME_ITEM_GET_DMG_TYPE);
        if (g_ctxVtbl[0x9D8 / 8] == expForce && g_ctxVtbl[0x988 / 8] == expDmgType) {
            DWORD oldProt = 0;
            void* startAddr = &g_ctxVtbl[0x988 / 8];
            size_t spanBytes = (0x9D8 - 0x988) + sizeof(void*);
            if (VirtualProtect(startAddr, spanBytes, PAGE_READWRITE, &oldProt)) {
                g_origItemGetForce   = reinterpret_cast<FnItemGetForce>(g_ctxVtbl[0x9D8 / 8]);
                g_origItemGetDmgType = reinterpret_cast<FnItemGetDmgType>(g_ctxVtbl[0x988 / 8]);
                g_ctxVtbl[0x9D8 / 8] = reinterpret_cast<void*>(&Hook_ItemDesc_GetForce);
                g_ctxVtbl[0x988 / 8] = reinterpret_cast<void*>(&Hook_ItemDesc_GetDamageType);
                VirtualProtect(startAddr, spanBytes, oldProt, &oldProt);
                g_iaiVtblHooked = true;
            }
        }
    }
    LogMsg("Murasama Iai VTable (GetForce/GetDamageType) -> %s", g_iaiVtblHooked ? "OK" : "FAIL");

    g_slotBoundsLoop1Patched = ApplyCodeBytesChecked(
        g_gameBase + RVA_GAME_SLOT_BOUNDS_LOOP1, kOrigSlotBounds1, kPatchSlotBounds1, sizeof(kOrigSlotBounds1));
    g_slotBoundsLoop2Patched = ApplyCodeBytesChecked(
        g_gameBase + RVA_GAME_SLOT_BOUNDS_LOOP2, kOrigSlotBounds2, kPatchSlotBounds2, sizeof(kOrigSlotBounds2));
    LogMsg("Save Quickslot OOB Guard (loop1=%d loop2=%d) -> %s",
           g_slotBoundsLoop1Patched ? 1 : 0, g_slotBoundsLoop2Patched ? 1 : 0,
           (g_slotBoundsLoop1Patched && g_slotBoundsLoop2Patched) ? "OK" : "PARTIAL/SKIP");

    LoadMurasamaIaiSfx();
}

void UninstallMurasamaIai() {
    g_iaiShockwavePass = 0;
    g_iaiTargetInRagdoll = false;
    g_iaiSwingActive = false;
    g_iaiChargeSfxPlaying = false;
    g_sfxIaiChargeWav.clear();
    g_sfxIaiSlashWav.clear();
    if (g_slotBoundsLoop2Patched && g_gameBase) {
        ApplyCodeBytesChecked(
            g_gameBase + RVA_GAME_SLOT_BOUNDS_LOOP2, kPatchSlotBounds2, kOrigSlotBounds2, sizeof(kOrigSlotBounds2));
        g_slotBoundsLoop2Patched = false;
    }
    if (g_slotBoundsLoop1Patched && g_gameBase) {
        ApplyCodeBytesChecked(
            g_gameBase + RVA_GAME_SLOT_BOUNDS_LOOP1, kPatchSlotBounds1, kOrigSlotBounds1, sizeof(kOrigSlotBounds1));
        g_slotBoundsLoop1Patched = false;
    }
    if (g_iaiVtblHooked && g_ctxVtbl && g_origItemGetForce && g_origItemGetDmgType) {
        DWORD oldProt = 0;
        void* startAddr = &g_ctxVtbl[0x988 / 8];
        size_t spanBytes = (0x9D8 - 0x988) + sizeof(void*);
        if (VirtualProtect(startAddr, spanBytes, PAGE_READWRITE, &oldProt)) {
            g_ctxVtbl[0x9D8 / 8] = reinterpret_cast<void*>(g_origItemGetForce);
            g_ctxVtbl[0x988 / 8] = reinterpret_cast<void*>(g_origItemGetDmgType);
            VirtualProtect(startAddr, spanBytes, oldProt, &oldProt);
        }
        g_iaiVtblHooked = false;
    }
}

void NoteMurasamaWmc(void* wmc, int btype) {
    if (btype == 2 && IsValidPtr(wmc)) {
        g_lastMuraWmc = wmc;
    }
}

void OnMurasamaSetupHitWindow(void* wmc, int btype, int attackType) {
    NoteMurasamaWmc(wmc, btype);
    if (btype == 2 && (attackType < 10 || attackType > 15)) {
        g_iaiSwingActive = false;
    }
}

void FireMurasamaIaiShockwave(void* wmc, void* player) {
    if (!g_iaiProcsOk || !IsValidPtr(wmc) || !IsValidPtr(player)) {
        LogMsg("Murasama Iai shockwave skipped: procs=%d wmc=%p player=%p",
               g_iaiProcsOk ? 1 : 0, wmc, player);
        return;
    }

    void* murasamaDesc = GetEquippedWeapon(player);
    if (GetWeaponBladeType(murasamaDesc) != 2) {
        return;
    }

    void** playerVtbl = *reinterpret_cast<void***>(player);
    if (!IsValidPtr(playerVtbl)) return;
    using FnGetPos    = IaiVec3* (__fastcall*)(void*, IaiVec3*);
    using FnIsHostile = uint8_t (__fastcall*)(void*, void*);
    auto fnGetPlayerPos = reinterpret_cast<FnGetPos>(playerVtbl[0x270 / 8]);
    auto fnIsHostile    = reinterpret_cast<FnIsHostile>(playerVtbl[0x150 / 8]);
    if (!IsValidPtr(reinterpret_cast<void*>(fnGetPlayerPos)) ||
        !IsValidPtr(reinterpret_cast<void*>(fnIsHostile))) {
        return;
    }

    IaiVec3 playerPos{};
    fnGetPlayerPos(player, &playerPos);

    void* gGame = *reinterpret_cast<void**>(g_gameBase + RVA_GAME_GLOBAL_GAMEDI);
    if (!IsValidPtr(gGame)) return;
    void* session = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(gGame) + 0x540);
    if (!IsValidPtr(session)) return;
    void** sessionVtbl = *reinterpret_cast<void***>(session);
    if (!IsValidPtr(sessionVtbl)) return;
    using FnGetWorld = void* (__fastcall*)(void*);
    auto fnGetWorld = reinterpret_cast<FnGetWorld>(sessionVtbl[0x7A0 / 8]);
    if (!IsValidPtr(reinterpret_cast<void*>(fnGetWorld))) return;
    void* world = fnGetWorld(session);
    if (!IsValidPtr(world)) return;
    void* spatialMgr = *reinterpret_cast<void**>(reinterpret_cast<uint8_t*>(world) + 0x9F0);
    if (!IsValidPtr(spatialMgr)) return;

    float radius = (g_cfg.murasamaIaiRadius > 0.5f) ? g_cfg.murasamaIaiRadius : 6.0f;
    float querySphere[4] = { playerPos.x, playerPos.y, playerPos.z, radius * radius };
    TtlPtrVec hits{};
    g_fnSpatialSphere(spatialMgr, 0, querySphere, &hits);

    float dmgScale = (g_cfg.murasamaIaiDamageMul > 0.05f) ? g_cfg.murasamaIaiDamageMul : 2.20f;
    int affected = 0;

    if (IsValidPtr(hits.data) && hits.count > 0 && hits.count < 4096) {
        for (uint32_t i = 0; i < hits.count; ++i) {
            void* target = hits.data[i];
            if (!IsValidPtr(target) || target == player) continue;
            if (!fnIsHostile(player, target)) continue;

            void** tVtbl = *reinterpret_cast<void***>(target);
            if (!IsValidPtr(tVtbl)) continue;
            auto fnGetTargetPos = reinterpret_cast<FnGetPos>(tVtbl[0x270 / 8]);
            if (!IsValidPtr(reinterpret_cast<void*>(fnGetTargetPos))) continue;
            IaiVec3 enemyPos{};
            fnGetTargetPos(target, &enemyPos);
            if (std::fabs(enemyPos.y - playerPos.y) > 2.2f) continue;

            // Keep exact UpLift=0.0 & Force=240.0 unmodified!
            IaiVec3 launchOrigin = {
                playerPos.x,
                enemyPos.y - g_cfg.murasamaIaiUpLift,
                playerPos.z
            };

            // Pass 1: DamageType_Push (20) with 0.0f damage => activates live Ragdoll + queues exact 1x Force (240.0f)
            g_iaiShockwavePass = 1;
            g_iaiTargetInRagdoll = false;
            g_fnApplyShockwaveHit(wmc, target, murasamaDesc, 0.0f, &launchOrigin);

            // Pass 2: DamageType_Cut (1) with 2.20x Murasama damage & dismemberment (0 extra Force if already in Ragdoll)
            g_iaiTargetInRagdoll = IsTargetRagdollActive(target);
            g_iaiShockwavePass = 2;
            g_fnApplyShockwaveHit(wmc, target, murasamaDesc, dmgScale, &launchOrigin);

            ++affected;
        }
        g_iaiShockwavePass = 0;
        g_iaiTargetInRagdoll = false;
    }

    auto engineFree = *reinterpret_cast<void(__fastcall**)(void*)>(g_gameBase + RVA_GAME_IAT_FREE);
    if (hits.data && IsValidPtr(reinterpret_cast<void*>(engineFree))) {
        engineFree(hits.data);
    }

    LogMsg("Murasama Iai Shockwave FIRED [#%u]: radius=%.1fm scale=%.2fx force=%.1f candidates=%u hits=%d",
           g_iaiSwingId, radius, dmgScale, g_cfg.murasamaIaiForce, hits.count, affected);
}

IaiInput g_iaiInput;
bool g_iaiAllowed = false;
ULONGLONG g_iaiLastAttack = 0;
bool g_iaiLoopSeen = false;
void CancelIai() {
    if (g_iaiChargeSfxPlaying) PlaySoundA(nullptr, nullptr, 0);
    g_iaiChargeSfxPlaying = false;
    g_iaiSwingActive = false;
    g_iaiInput.cancel();
}

void TickIaiInput(void* player, int blade, ULONGLONG now) {
    DWORD pid = 0;
    if (blade == 2) GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    g_iaiAllowed = player && blade == 2 && g_cfg.murasamaIaiEnabled &&
                   pid == GetCurrentProcessId() && !IsInAnyGameMenu();
    if (!g_iaiAllowed) {
        CancelIai();
        g_iaiInput = {};
        MuraScabbard::Tick(player, blade == 2, false);
        return;
    }
    if (now - g_iaiLastAttack > 250 && (g_iaiInput.phase == IaiInput::Armed ||
            g_iaiInput.phase == IaiInput::Pending || g_iaiInput.phase == IaiInput::Released || g_iaiSwingActive)) CancelIai();
    g_iaiInput.poll(now, (GetAsyncKeyState(VK_LBUTTON) & 0x8000) != 0);
    const bool holding = g_iaiInput.phase == IaiInput::Armed;

    // Only prepare during active gameplay, never from menu or release callbacks.
    MuraScabbard::Tick(player, true, holding, true);
}

void RecoverIaiMenuOnWindup(AnimTrackInstance* self, const char* name, float dt) {
    if (!ContainsCI(name, "fpp_mgrmura_melee_attack_ch_")) return;
    const bool begin = ContainsCI(name, "_begin");
    const bool loop = ContainsCI(name, "_loop");
    if (!begin && !loop) return;
    DWORD pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    const bool gameplay = dt > 0 && g_cfg.murasamaIaiEnabled &&
        pid == GetCurrentProcessId() && !OverlayDX11::IsMenuOpen();
    const auto now = GetTickCount64();
    const bool held = (GetAsyncKeyState(VK_LBUTTON) & 0x8000) != 0;
    if (!g_iaiMenuRecovery.observe(self, self->curFrame, begin, loop, now,
                                  g_lastCursorShow, gameplay, held)) return;
    void* player = GetLocalPlayer();
    if (!player || GetWeaponBladeType(GetEquippedWeapon(player)) != 2) return;

    // Keep the original threshold even when the main input poll was throttled
    // or cancelled while waiting for proof of animation progress.
    const auto began = g_iaiMenuRecovery.began;
    SetUiMenuState(false, "Iai windup advanced");
    TickIaiInput(player, 2, now);
    if (!g_iaiAllowed) return;
    g_iaiInput.resumeWindup(began, held);
}

void ObserveIaiWindup(AnimTrackInstance* self, bool loop) {
    const auto now = GetTickCount64();
    g_iaiLastAttack = now;
    // Animation callbacks can fall between the 16 ms input polls.
    if (g_iaiInput.mouse && g_iaiInput.phase == IaiInput::Pending &&
        now - g_iaiInput.start >= IaiInput::threshold && !(GetAsyncKeyState(VK_LBUTTON) & 0x8000))
        g_iaiInput.poll(now, false);
    if (!g_iaiInput.windup(now, !loop && self->curFrame <= 0.001f)) return;
    g_iaiSwingActive = false;
    // Show the sheath before the first guard update, not a poll later.
    MuraScabbard::Tick(GetLocalPlayer(), true, true);
    g_iaiLoopSeen = false;
    g_iaiChargeSfxPlaying = true;
    PlayMurasamaIaiSfx(true);
    LogMsg("Murasama Iai Charge confirmed (%llu ms)", now - g_iaiInput.start);
}

bool HandleMurasamaIaiChargeLoop(AnimTrackInstance* self, const char* name) {
    if (!g_iaiAllowed || !ContainsCI(name, "fpp_mgrmura_melee_attack_ch_") ||
        !ContainsCI(name, "_loop")) return false;
    ObserveIaiWindup(self, true);
    if (g_iaiInput.phase != IaiInput::Armed) return false;
    if (!g_iaiLoopSeen) {
        g_iaiLoopSeen = true;
        LogMsg("Iai guard loop %s fps=%.1f end=%.1f", name, self->seqTrack->fps, self->seqTrack->endF);
    }
    // Allow the full blend before parking a static pose. Keep the two FX one-shot.
    self->speedMul = self->curFrame < 8.0f ? 1.0f : 0.002f;
    return true;
}

bool HandleMurasamaIaiAnimUpdate(AnimTrackInstance* self, const char* trackName, float baseMul) {
    if (!g_iaiAllowed || !ContainsCI(trackName, "fpp_mgrmura_melee_attack_")) return false;
    // Outgoing recovery tracks overlap the next attack. Never let them reset a new hold.
    if (ContainsCI(trackName, "_rest")) return false;
    if (!ContainsCI(trackName, "melee_attack_ch_")) {
        if (ContainsCI(trackName, "_empty") && self->curFrame <= 0.001f) CancelIai();
        return false;
    }
    if (ContainsCI(trackName, "_begin")) {
        ObserveIaiWindup(self, false);
        // The 4.5-frame decision window follows the real input threshold.
        // Never accelerate into the guard on a tap, even in blade mode.
        self->speedMul = 1.0f;
        return true;
    }
    if (!ContainsCI(trackName, "_empty")) return false;
    const auto now = GetTickCount64();
    g_iaiLastAttack = now;

    if (g_iaiInput.release()) {
        MuraScabbard::Tick(GetLocalPlayer(), true, false);
        LogMsg("Iai release start loopSeen=%d", int(g_iaiLoopSeen));

        g_iaiChargeSfxPlaying = false;
        ++g_iaiSwingId;
        g_iaiSwingActive = false;

        void* player = GetLocalPlayer();
        if (IsValidPtr(player)) {
            int cost = g_cfg.murasamaIaiBatteryCost;
            if (cost <= 0) {
                g_iaiSwingActive = true;
                PlayMurasamaIaiSfx(false);
            } else {
                int bat = QueryBatteryCount(player);
                g_state.cachedBatteries = bat;
                if (bat >= cost && ConsumeBatteries(player, cost)) {
                    g_iaiSwingActive = true;
                    PlayMurasamaIaiSfx(false);
                    LogMsg("Murasama Iai Slash RELEASE [#%u]: -%d batteries (rem=%d)",
                           g_iaiSwingId, cost, g_state.cachedBatteries);
                } else {
                    PlaySoundA(nullptr, nullptr, 0);
                    if (now - g_iaiLastDenyToastMs > 1200) {
                        g_iaiLastDenyToastMs = now;
                        char msg[96];
                        std::snprintf(msg, sizeof(msg), "IAI SLASH: NEED %d BATTERIES (HAVE %d)",
                                      cost, (bat < 0 ? 0 : bat));
                        SetStatusToast(msg, 2000);
                    }
                    LogMsg("Murasama Iai Slash denied: batteries %d < %d", bat, cost);
                }
            }
        }
    }

    if (!g_iaiSwingActive) {
        return false;
    }

    float startF = self->seqTrack->startF;
    float relFrame = (self->curFrame >= startF - 0.5f) ? (self->curFrame - startF) : self->curFrame;
    if (relFrame < 0.0f) relFrame = 0.0f;

    if (!g_loggedFirstIai) {
        g_loggedFirstIai = true;
        LogMsg("Murasama Iai Slash track '%s' active (curFrame=%.2f startF=%.2f rel=%.2f)",
               trackName, self->curFrame, startF, relFrame);
    }

    // Fire 360-deg horizontal stagger+damage shockwave STRICTLY ONCE per g_iaiSwingId
    if (ClaimIaiShockwave(g_iaiSwingId, g_iaiShockwaveFiredId, relFrame,
                          IsValidPtr(g_lastMuraWmc))) {
        LogMsg("Iai shockwave enter #%u", g_iaiSwingId);
        void* player = GetLocalPlayer();
        FireMurasamaIaiShockwave(g_lastMuraWmc, player);
    }

    // 3-stage speed curve on [98..120]:
    //   0.0..8.5  : 1.85x fast visible draw across screen
    //   8.5..11.0 : 0.55x brief poised zanshin while blade exits right edge
    //   11.0..22.0: 2.20x skip dead off-screen frames so zero 0.35s empty screen!
    float targetMul = baseMul;
    if (relFrame < 8.5f) {
        targetMul = baseMul * g_cfg.murasamaIaiBurstSpeedMul;
    } else if (relFrame < 11.0f) {
        targetMul = baseMul * g_cfg.murasamaIaiZanshinSpeedMul;
    } else {
        targetMul = baseMul * 2.20f;
    }
    self->speedMul = targetMul;
    return true;
}

float AdjustMurasamaIaiAttackDuration(void* wmc, int btype, float dur) {
    if (btype != 2 || !g_cfg.murasamaIaiEnabled || !g_iaiSwingActive || dur <= 0.0f) {
        return dur;
    }
    auto* base = reinterpret_cast<const uint8_t*>(wmc);
    int curAtk = *reinterpret_cast<const int*>(base + 0x110);
    if (curAtk >= 10 && curAtk <= 15) {
        return dur * 0.62f;
    }
    return dur;
}
