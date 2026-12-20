#pragma once
#include <cstdint>

// A fading begin/loop may be evaluated after the attack that replaced it.
// Only a fresh press (or a new controller windup) can start another draw.
struct IaiInput {
    using Time = std::uint64_t;
    static constexpr Time threshold = 150;
    enum Phase { Idle, Pending, Armed, Released, Cancelled };
    Phase phase = Idle;
    Time start = 0, lastWindup = 0, press = 0;
    bool down = false, mouse = false;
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
