// Standalone host tests for gestures, the idle timeline and voice detection.
#include <cassert>
#include "../firmware/src/pet.h"
#include "../firmware/src/senses.h"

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

    Light light;
    for (int i = 0; i < 25; ++i) light.sample(0);
    assert(light.brightness() == 24);
    for (int i = 0; i < 25; ++i) light.sample(5000);
    assert(light.brightness() == 248);
    Light flicker;
    for (int i = 0; i < 20; ++i) assert(!flicker.sample(i % 2 ? 43 : 40));

    Body body;
    for (int i = 1; i < 40; ++i)
        assert(body.sample(i*50, .01f, .98f, 0, .7f) == steady);
    for (int i = 0; i < 8; ++i) body.sample(2000+i*50, .8f, .6f, 0, 80);
    assert(body.visible(2400) == lifted && body.lean > .5f);
    for (int i = 0; i < 3; ++i) body.sample(2500+i*160, 0, 1.7f, 0, 0);
    assert(body.visible(3000) == shaken && body.visible(5300) == steady);

    Presence presence;
    assert(!presence.sample(10, true, 10));
    assert(!presence.sample(460, false, 0));
    assert(!presence.sample(910, true, 10));
    assert(presence.sample(1360, true, 18));
    assert(presence.watching(1500) && presence.gaze == 14);
    assert(!presence.sample(1800, true, 10));
    assert(!presence.sample(2250, false, 0));
    assert(!presence.watching(4000));
    for (int i = 2700; i <= 18000; i += 450) presence.sample(i, false, 0);
    assert(!presence.present);
    assert(!presence.sample(19000, true, 0) && !presence.sample(19500, true, 0));
    assert(!presence.sample(95000, true, 0));  // Still in view.
    presence.sample(96000, false, 0);
    presence.sample(111500, false, 0);
    assert(presence.present); // A paused camera can't infer a departure.
    for (int i = 112000; i <= 127000; i += 500) presence.sample(i, false, 0);
    assert(!presence.sample(128000, true, 0) && presence.sample(128500, true, 0));
}
