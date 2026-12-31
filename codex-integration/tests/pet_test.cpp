// Standalone host tests for gestures, the idle timeline and voice detection.
#include <cassert>
#include "../firmware/src/pet.h"

using namespace pet;

int main() {
    Pet p;
    assert(p.mood(0) == calm && p.mood(6000) == curious);
    assert(p.mood(13000) == daydream && p.mood(58000) == yawning);
    assert(p.mood(60000) == sleeping);
    for (unsigned i = 0; i < 3; ++i) {
        auto now = 65000 + i*230;
        assert(p.touch(now, true, true, 100) == none);
        assert(p.touch(now+100, false, false, 0) == petting);
        assert(p.mood(now+110) == (i == 2 ? grumpy : happy));
    }
    assert(p.mood(68000) == calm);
    p.touch(70000, true, true, 100);
    assert(p.touch(70100, false, true, 130) == petting);
    assert(p.touch(70900, false, true, 100) == petting);
    assert(p.touch(71000, false, false, 0) == petting);
    assert(p.mood(71010) == happy);
    p.touch(72000, true, true, 100);
    assert(p.touch(72300, false, true, 100) == hold);
    assert(p.touch(72500, false, false, 0) == none);

    Speech silent;
    for (int i = 1; i <= 250; ++i)
        assert(silent.update(i%20 == 0, true) == (i == 250));
    assert(!silent.heard);
    Speech first;
    for (int i = 1; i <= 125; ++i)
        assert(first.update(i <= 2, false) == (i == 125));
    assert(!first.heard);
    Speech late;
    for (int i = 0; i < 240; ++i) assert(!late.update(false, true));
    for (int i = 0; i < 5; ++i) assert(!late.update(i != 2, true));
    assert(late.heard && late.first >= 230 && late.first <= 232);
    for (int i = 1; i <= 25; ++i) assert(late.update(false, true) == (i == 25));
}
