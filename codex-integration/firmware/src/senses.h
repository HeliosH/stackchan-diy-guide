#pragma once
#include <cmath>
#include <stdint.h>

namespace pet {

// DLDO1 on CoreS3 has eight visible levels. Smooth the LTR-553's channel
// counts and apply hysteresis before moving by one level per reading.
struct Light {
    float filtered = -1;
    int step = 3;
    int brightness() const { return 24 + 32 * step; }
    bool sample(unsigned raw) {
        const float boundaries[] = {4, 14, 42, 110, 300, 850, 2400};
        filtered = filtered < 0 ? raw : filtered * .75f + raw * .25f;
        if (step < 7 && filtered > boundaries[step] * 1.18f) ++step;
        else if (step > 0 && filtered < boundaries[step-1] * .82f) --step;
        else return false;
        return true;
    }
};

enum Motion { steady, lifted, shaken };

struct Body {
    float lean = 0;
    uint32_t last = 0, impulseAt = 0, effectAt = 0;
    unsigned impulses = 0, moving = 0;
    Motion effect = steady;

    Motion sample(uint32_t now, float x, float y, float z, float rotation) {
        float impact = fabsf(sqrtf(x*x+y*y+z*z) - 1.f);
        if (!last || now - last > 250) {
            impulses = moving = 0;
            lean = x;
        }
        last = now;
        lean += (x - lean) * .15f;
        if (now - impulseAt > 450) impulses = 0;
        if (impact > .38f && now - impulseAt >= 115) {
            impulseAt = now;
            ++impulses;
        }
        if (impact > .11f || rotation > 38) ++moving;
        else moving = 0;
        Motion next = steady;
        if (impulses >= 3 && (effect != shaken || now - effectAt > 3200)) {
            next = shaken;
            impulses = 0;
        } else if (moving == 3 && (!effectAt || now - effectAt > 3500)) {
            next = lifted;
        }
        if (next != steady) {
            effect = next;
            effectAt = now;
        }
        return next;
    }

    Motion visible(uint32_t now) const {
        return now - effectAt < (effect == shaken ? 2400u : 1500u) ? effect : steady;
    }
};

struct Presence {
    bool present = false, greeted = false;
    int gaze = 0;
    unsigned hits = 0;
    uint32_t lastSeen = 0, greetedAt = 0, missingSince = 0, sampledAt = 0;
    bool missing = false;

    // Only observed absence counts. A long voice turn isn't a departure.
    bool sample(uint32_t now, bool detected, int x) {
        if (now - sampledAt > 1600) {
            hits = 0;
            missing = false;
        }
        sampledAt = now;
        if (!detected) {
            hits = 0;
            if (!missing) { missingSince = now; missing = true; }
            if (now - missingSince >= 15000) present = false;
            return false;
        }
        missing = false;
        gaze = hits ? (gaze + x) / 2 : x;
        lastSeen = now;
        if (hits < 2) ++hits;
        if (hits < 2 || present) return false;
        present = true;
        if (greeted && now - greetedAt < 90000) return false;
        greeted = true;
        greetedAt = now;
        return true;
    }
    bool watching(uint32_t now) const { return present && now - lastSeen < 1400; }
};
} // namespace pet
