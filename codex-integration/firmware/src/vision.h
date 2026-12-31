#pragma once
#include <stdint.h>

namespace vision {
bool start();
void stop();
bool enabled();
bool failed();
bool poll(uint32_t now, bool idle, int &x);
unsigned frames();
}
