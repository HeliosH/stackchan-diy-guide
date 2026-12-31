#include "vision.h"
#include <Arduino.h>
#include <M5Unified.h>
#include <atomic>
#include <esp_camera.h>
#include <human_face_detect_msr01.hpp>
#include <human_face_detect_mnp01.hpp>

namespace vision {
namespace {
TaskHandle_t worker = nullptr;
std::atomic<bool> busy{false};
bool running, fault, stopping, pending;
int result;
unsigned count, errors;
uint32_t scheduled;

// Only this task sees pixels. Release/acquire on busy publishes one result
// (horizontal position, no face, or camera error) to the main loop.
void detect(void *) {
    HumanFaceDetectMSR01 coarse(.12f, .5f, 6, .25f);
    HumanFaceDetectMNP01 refine(.65f, .3f, 1);
    while (true) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        result = -2;
        camera_fb_t *frame = esp_camera_fb_get();
        if (frame && frame->format == PIXFORMAT_RGB565 && frame->width == 320 &&
            frame->height == 240 && frame->len >= 320 * 240 * 2) {
            auto pixels = reinterpret_cast<uint16_t *>(frame->buf);
            auto &boxes = coarse.infer(pixels, {240, 320, 3});
            auto &faces = refine.infer(pixels, {240, 320, 3}, boxes);
            result = -1;
            if (!faces.empty() && faces.front().box.size() >= 4) {
                const auto &box = faces.front().box;
                result = (box[0] + box[2]) / 2;
            }
        }
        if (frame) esp_camera_fb_return(frame);
        busy.store(false);
    }
}

void resetPin(bool reset) {
    // AW9523B P1_0 controls only CAM_RST. Preserve LCD and audio outputs.
    if (reset) M5.In_I2C.bitOff(0x58, 0x03, 1, 400000);
    else M5.In_I2C.bitOn(0x58, 0x03, 1, 400000);
}

void shutdown() {
    if (running) {
        esp_camera_deinit();
    }
    resetPin(true);
    pending = running = stopping = false;
}
} // namespace

bool start() {
    if (running || stopping) return enabled();
    resetPin(false);
    delay(15);
    camera_config_t c = {};
    c.pin_pwdn = c.pin_reset = c.pin_xclk = -1;
    // Use the existing Wire1 driver on SDA 12 / SCL 11. Letting SCCB
    // install its own driver conflicts with the touch, IMU and audio bus.
    c.pin_sccb_sda = c.pin_sccb_scl = -1;
    c.sccb_i2c_port = M5.In_I2C.getPort();
    c.pin_d0 = 39; c.pin_d1 = 40; c.pin_d2 = 41; c.pin_d3 = 42;
    c.pin_d4 = 15; c.pin_d5 = 16; c.pin_d6 = 48; c.pin_d7 = 47;
    c.pin_vsync = 46; c.pin_href = 38; c.pin_pclk = 45;
    c.xclk_freq_hz = 20000000;
    c.pixel_format = PIXFORMAT_RGB565;
    c.frame_size = FRAMESIZE_QVGA;
    c.fb_count = 1;
    c.fb_location = CAMERA_FB_IN_PSRAM;
    c.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
    esp_err_t err = esp_camera_init(&c);
    running = err == ESP_OK;
    if (running && !worker)
        xTaskCreatePinnedToCore(detect, "face", 12288, nullptr, 1, &worker, 0);
    fault = !running || !worker;
    if (fault) shutdown();
    errors = 0;
    scheduled = millis();
    return enabled();
}

void stop() {
    stopping = true;
    fault = false;
    if (!busy.load()) shutdown();
}

bool enabled() { return running && !stopping; }
bool failed() { return fault; }
unsigned frames() { return count; }

bool poll(uint32_t now, bool idle, int &x) {
    if (busy.load()) return false;
    if (stopping) shutdown();
    if (!running) return false;
    bool available = false;
    if (pending) {
        pending = false;
        if (result == -2) {
            if (++errors >= 3) { fault = true; shutdown(); return false; }
        } else {
            ++count;
            errors = 0;
            x = result;
            available = idle && now - scheduled < 1500;
        }
    }
    if (idle && now - scheduled >= 450) {
        scheduled = now;
        pending = true;
        busy.store(true);
        xTaskNotifyGive(worker);
    }
    return available;
}
} // namespace vision
