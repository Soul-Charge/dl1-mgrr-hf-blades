#pragma once
#include <cstdint>

// A missed cursor HideScreen can survive the loading screen. Require a new
// first-person windup that actually advances, never a frozen pose or old loop.
struct IaiMenuRecovery {
    const void* track = nullptr;
    std::uint64_t began = 0;
    float frame = 0;
    bool mouse = false;

    bool observe(const void* current, float position, bool begin, bool loop,
                 std::uint64_t now, std::uint64_t shown, bool gameplay, bool held) {
        if (!gameplay || now < shown || now - shown < 250 || (track && mouse && !held)) {
            track = nullptr;
            return false;
        }
        if (shown > began || now < began || now - began > 250) track = nullptr;
        if (track && ((loop && now > began) || (begin && current == track && position > frame))) {
            track = nullptr;
            return true;
        }
        if (begin && position >= 0 && position <= 0.5f && current != track) {
            track = current;
            began = now;
            frame = position;
            mouse = held;
        }
        return false;
    }
};

// The first attack can reach the hit frame before its local controller is known.
// Only consume the one-shot when the caller can dispatch it.
inline bool ClaimIaiShockwave(std::uint32_t swing, std::uint32_t& fired,
                              float frame, bool controllerReady) {
    if (swing == fired || !(frame >= 5.2f) || !controllerReady) return false;
    fired = swing;
    return true;
}

// A fading begin/loop may be evaluated after the attack that replaced it.
// Only a fresh press (or a new controller windup) can start another draw.
struct IaiInput {
    using Time = std::uint64_t;
    static constexpr Time threshold = 150;
    enum Phase { Idle, Pending, Armed, Released, Cancelled };
    Phase phase = Idle;
    Time start = 0, lastWindup = 0, press = 0;
    bool down = false, mouse = false;
    void resumeWindup(Time began, bool held) {
        *this = {};
        poll(began, held);
        windup(began, true);
    }
    void poll(Time now, bool held) {
        if (held && !down) {
            press = now;
            if (phase != Armed) phase = Idle;
        }
        // A key-up sample cannot prove the button was held at the threshold.
        if (!held && down && mouse && phase == Pending)
            phase = Cancelled;
        down = held;
    }
    bool windup(Time now, bool firstFrame) {
        if (!down && firstFrame && now - lastWindup > 250 && phase != Armed)
            phase = Idle;
        lastWindup = now;
        if (phase == Idle) {
            mouse = down;
            start = mouse ? press : now;
            phase = Pending;
        }
        if (phase != Pending || now - start < threshold) return false;
        phase = Armed;
        return true;
    }
    bool release() {
        if (phase != Armed) return false;
        phase = Released;
        return true;
    }
    void cancel() { phase = Cancelled; }
};
