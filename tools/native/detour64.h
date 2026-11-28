#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdint>
#include <cstring>

// Minimal, signature-verified x86_64 inline detour engine (zero external deps).
// Uses absolute indirect jump (FF 25 00 00 00 00 <64-bit addr>, 14 bytes).
// Caller MUST verify the stolenLen (>= 14) contains NO RIP-relative instructions.
class Detour64 {
public:
    bool Install(void* target, void* detour, size_t stolenLen,
                 const uint8_t* expectedSig = nullptr, size_t sigLen = 0) {
        if (installed_ || !target || !detour || stolenLen < 14 || stolenLen > 32)
            return false;

        if (expectedSig && sigLen > 0) {
            if (std::memcmp(target, expectedSig, sigLen) != 0)
                return false;
        }

        target_ = reinterpret_cast<uint8_t*>(target);
        stolenLen_ = stolenLen;
        std::memcpy(origBytes_, target_, stolenLen_);

        trampoline_ = reinterpret_cast<uint8_t*>(
            VirtualAlloc(nullptr, 64, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE));
        if (!trampoline_)
            return false;

        // Trampoline: [stolen bytes] + [FF 25 00 00 00 00 <target + stolenLen>]
        std::memcpy(trampoline_, origBytes_, stolenLen_);
        uint8_t* jmpBack = trampoline_ + stolenLen_;
        jmpBack[0] = 0xFF;
        jmpBack[1] = 0x25;
        uint32_t zero = 0;
        std::memcpy(jmpBack + 2, &zero, 4);
        uint64_t backAddr = reinterpret_cast<uint64_t>(target_ + stolenLen_);
        std::memcpy(jmpBack + 6, &backAddr, 8);
        FlushInstructionCache(GetCurrentProcess(), trampoline_, 64);

        // Patch target: [FF 25 00 00 00 00 <detour>] + [NOPs]
        DWORD oldProt = 0;
        if (!VirtualProtect(target_, stolenLen_, PAGE_EXECUTE_READWRITE, &oldProt)) {
            VirtualFree(trampoline_, 0, MEM_RELEASE);
            trampoline_ = nullptr;
            return false;
        }

        uint8_t patch[32];
        std::memset(patch, 0x90, stolenLen_);
        patch[0] = 0xFF;
        patch[1] = 0x25;
        std::memcpy(patch + 2, &zero, 4);
        uint64_t dstAddr = reinterpret_cast<uint64_t>(detour);
        std::memcpy(patch + 6, &dstAddr, 8);

        std::memcpy(target_, patch, stolenLen_);
        VirtualProtect(target_, stolenLen_, oldProt, &oldProt);
        FlushInstructionCache(GetCurrentProcess(), target_, stolenLen_);

        installed_ = true;
        return true;
    }

    void Uninstall() {
        if (!installed_ || !target_) return;
        DWORD oldProt = 0;
        if (VirtualProtect(target_, stolenLen_, PAGE_EXECUTE_READWRITE, &oldProt)) {
            std::memcpy(target_, origBytes_, stolenLen_);
            VirtualProtect(target_, stolenLen_, oldProt, &oldProt);
            FlushInstructionCache(GetCurrentProcess(), target_, stolenLen_);
        }
        if (trampoline_) {
            VirtualFree(trampoline_, 0, MEM_RELEASE);
            trampoline_ = nullptr;
        }
        installed_ = false;
    }

    template <typename Fn>
    Fn Original() const {
        return reinterpret_cast<Fn>(trampoline_);
    }

    bool IsInstalled() const { return installed_; }

private:
    uint8_t* target_ = nullptr;
    uint8_t* trampoline_ = nullptr;
    uint8_t origBytes_[32] = {};
    size_t stolenLen_ = 0;
    bool installed_ = false;
};
