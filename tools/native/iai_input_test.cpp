#include "iai_input.h"
#include <cassert>
#include <initializer_list>

int main() {
    // Loading left the cursor flag set. Recover before the first release,
    // preserving the threshold even if the second sample is late.
    int beginTrack = 0, loopTrack = 0;
    for (bool held : {true, false}) {
        for (bool jumpToLoop : {true, false}) {
            IaiMenuRecovery gate;
            assert(!gate.observe(&beginTrack, 0, true, false, 1000, 100, true, held));
            assert(!gate.observe(&beginTrack, 0, true, false, 1010, 100, true, held));
            assert(gate.observe(jumpToLoop ? &loopTrack : &beginTrack, 1, !jumpToLoop,
                                jumpToLoop, 1030, 100, true, held));
            IaiInput first;
            first.resumeWindup(gate.began, held);
            assert(!first.windup(1149, false));
            assert(first.windup(1150, false));
            assert(first.phase == IaiInput::Armed);
            first.poll(1500, false);
            assert(first.release() && !first.release());
            std::uint32_t fired = 0;
            assert(!ClaimIaiShockwave(1, fired, 5, true));
            assert(!ClaimIaiShockwave(1, fired, 5.2f, false));
            assert(ClaimIaiShockwave(1, fired, 6, true));
            assert(!ClaimIaiShockwave(1, fired, 7, true));
        }
    }
    IaiMenuRecovery gate;
    assert(!gate.observe(&loopTrack, 2, false, true, 900, 100, true, true));
    assert(!gate.observe(&beginTrack, 0, true, false, 1000, 100, true, true));
    assert(!gate.observe(&beginTrack, 1, true, false, 1020, 1010, true, true));
    assert(!gate.observe(&beginTrack, 0, true, false, 2000, 100, true, true));
    assert(!gate.observe(&beginTrack, 1, true, false, 2020, 100, false, true));
    assert(!gate.observe(&beginTrack, 2, true, false, 2040, 100, true, true));
    assert(!gate.observe(&beginTrack, 0, true, false, 3000, 100, true, true));
    assert(!gate.observe(&beginTrack, 1, true, false, 3020, 100, true, false));
    assert(!gate.observe(&beginTrack, 0, true, false, 4000, 100, true, true));
    assert(!gate.observe(&loopTrack, 1, false, true, 4300, 100, true, true));
    for (unsigned duration : {47u, 63u, 78u, 94u, 149u, 150u, 687u}) {
        IaiInput input;
        input.poll(1000, true);
        int confirmations = 0;
        for (unsigned i = 0; i <= duration; ++i)
            confirmations += input.windup(1000+i, !i);
        input.poll(1000+duration, false);
        assert(confirmations == (duration >= 150));
        if (duration < 150) input.cancel();
        assert(input.release() == (duration >= 150));
        for (unsigned j = 0; j < 120; ++j) {
            assert(!input.windup(1000+duration+j, false));
            assert(!input.release());
        }
        input.poll(2100, true);
        assert(!input.windup(2100, true));
        assert(input.windup(2250, false));
        input.cancel();
        assert(!input.release());
    }
    for (auto observedUp : {150u, 166u}) {
        IaiInput tap;
        tap.poll(1000,true);
        assert(!tap.windup(1000,true));
        tap.poll(1000+observedUp,false);
        assert(!tap.windup(1000+observedUp,false));
        assert(!tap.release());
    }
    IaiInput controller;
    assert(!controller.windup(1000, true));
    assert(controller.windup(1150, false));
    assert(controller.release());
    assert(!controller.release());
}
