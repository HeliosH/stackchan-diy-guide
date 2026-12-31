#pragma once
#include <Arduino.h>

// The UI loop alone owns the active transport. All existing protocol frames,
// including audio and status messages, go through this single route.
class PetLink : public Print {
public:
    void begin();
    bool service(bool idle, bool expired);
    bool wireless() const;
    bool configure(const String &line);
    size_t write(uint8_t b) override { return write(&b, 1); }
    size_t write(const uint8_t *data, size_t size) override;
    int available();
    int read();
    size_t readBytes(uint8_t *data, size_t size);
    void flush();
private:
    uint32_t switchedAt = 0;
};
