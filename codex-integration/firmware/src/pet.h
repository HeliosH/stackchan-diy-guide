#pragma once
#include <stdint.h>

namespace pet {
enum Mood { calm, curious, daydream, yawning, sleeping, happy, grumpy };
enum Gesture { none, petting, hold };

struct Pet {
    uint32_t activeAt = 0, tappedAt = 0, downAt = 0;
    unsigned taps = 0;
    int startX = 0;
    bool tracking = false, rubbing = false;

    void wake(uint32_t now) {
        activeAt = now;
        taps = 0;
        tracking = false;
    }

    Gesture touch(uint32_t now, bool pressed, bool down, int x) {
        if (pressed) {
            tracking = true;
            rubbing = false;
            startX = x;
            downAt = now;
        }
        if (!tracking) return none;
        if (down && (x - startX > 20 || startX - x > 20)) rubbing = true;
        if (!down || rubbing) {
            activeAt = now;
            taps = rubbing || now - tappedAt > 550 ? 1 : taps + 1;
            tappedAt = now;
            tracking = down;
            return petting;
        }
        if (now - downAt >= 300) {
            wake(now);
            return hold;
        }
        return none;
    }

    Mood mood(uint32_t now) const {
        uint32_t age = now - activeAt;
        if (taps && age < 1900) return taps >= 3 ? grumpy : happy;
        if (age >= 60000) return sleeping;
        if (age >= 57000 || (age >= 27500 && age < 30500)) return yawning;
        unsigned cycle = age % 18000;
        if (cycle >= 12500 && cycle < 15100) return daydream;
        if (cycle >= 4500 && cycle < 8900) return curious;
        return calm;
    }
};

// Process complete 40 ms blocks. Discard long lead-in silence, retaining
// 400 ms before the onset. Two more blocks may still be in the DMA queue.
struct Speech {
    static constexpr unsigned blockMs = 40;
    unsigned voiced = 0, quiet = 0, processed = 0, first = 0;
    bool heard = false;

    bool update(bool loud, bool follow) {
        ++processed;
        if (loud && processed > 2) {
            ++voiced;
            quiet = 0;
            if (!heard && voiced >= (follow ? 4u : 3u)) {
                heard = true;
                first = processed > voiced + 10 ? processed - voiced - 10 : 0;
            }
        } else {
            ++quiet;
            // Allow a one-block dip between syllables, but reject isolated taps.
            if (!follow || quiet > 1) voiced = 0;
        }
        if (!heard) return processed * blockMs >= (follow ? 10000u : 5000u);
        return quiet * blockMs >= 1000;
    }
};
} // namespace pet
