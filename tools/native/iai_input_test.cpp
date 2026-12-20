#include "iai_input.h"
#include <cassert>
#include <initializer_list>

int main() {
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
