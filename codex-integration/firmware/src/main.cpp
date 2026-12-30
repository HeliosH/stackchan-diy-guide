#include <Arduino.h>
#include <M5Unified.h>
#include <esp_rom_crc.h>

namespace {
constexpr uint32_t rate = 16000;
constexpr size_t recordLimit = rate * 15;
constexpr size_t capacity = rate * 45 * sizeof(int16_t);
constexpr size_t chunk = 2048;
constexpr size_t block = 640;
constexpr uint16_t ink = 0x08E6, milk = 0xFF9B, mint = 0x6757, coral = 0xFC30;
M5Canvas face(&M5.Display);
int16_t *audio;
enum State { idle, listening, waiting, fetching, speaking, error };
State state = idle;
uint32_t since, lastReady, lastHello, turn, lastFrame;
size_t recorded, playSamples;
bool paired, touched, testingSpeaker;
String line;
const char *problem;

bool online() { return paired && millis() - lastReady < 4500; }

void enter(State next) {
    state = next;
    since = millis();
    lastFrame = since - 100;
}

void fail(const char *msg) {
    if (testingSpeaker) {
        Serial.println("TEST ERROR");
        testingSpeaker = false;
    }
    problem = msg;
    enter(error);
}

void drawFace() {
    const uint32_t now = millis();
    if (now - lastFrame < 55) return;
    lastFrame = now;
    const uint32_t elapsed = now - since;
    const int bob = roundf(3 * sinf(now * .0026f));
    const int look = state == waiting ? 9 : roundf(4 * sinf(now * .0012f));
    const int y = 98 + bob - (state == waiting ? 9 : 0);
    const bool blink = state == error || (now % 3890 < 125 && state != listening);
    const uint16_t accent = state == error ? coral : mint;
    face.fillScreen(ink);
    face.setTextDatum(middle_center);
    face.setTextColor(accent);
    face.setFont(&fonts::Font0);
    face.drawString("S T A C K  /  0 1", 160, 24);
    for (int side : {-1, 1}) {
        const int x = 160 + side * 66 + look;
        face.fillRoundRect(x - 15, y + 29, 30, 7, 3, 0xB30C);
        if (blink) {
            face.fillRoundRect(x - 17, y, 34, 5, 2, milk);
        } else {
            int h = state == listening ? 47 : 38;
            face.fillRoundRect(x - 14, y - h/2, 28, h, 14, milk);
            face.fillCircle(x + 4, y - 6, 4, ink);
        }
    }
    const int mouth = y + 34;
    if (state == speaking) {
        size_t pos = elapsed * rate / 1000;
        int peak = 0;
        for (size_t i = pos; i < pos + 640 && i < playSamples; i += 4)
            peak = std::max(peak, abs(int(audio[i])));
        int h = std::min(16, 3 + peak / 850);
        face.fillEllipse(160, mouth, 17, h, coral);
    } else if (state == waiting || state == fetching) {
        for (int i = 0; i < 3; ++i)
            face.fillCircle(146 + i*14, mouth - (elapsed / 250 % 3 == i ? 6 : 0), 4, mint);
    } else {
        for (int i = -17; i <= 17; ++i)
            face.fillCircle(160 + i, mouth + (state == error ? 1 : -1) * i*i/40, 2, milk);
    }
    const char *label = online() ? "按住说话" : "请连接电脑并启动助手";
    if (state == listening) {
        label = "松开发送";
        face.fillRoundRect(50, 177, 220, 4, 2, 0x31CA);
        face.fillRect(50, 177, recorded * 220 / recordLimit, 4, mint);
    } else if (state == waiting) label = "让我想想";
    else if (state == fetching) label = "准备回答";
    else if (state == speaking) label = "轻点停止播报";
    else if (state == error) label = problem;
    face.setFont(&fonts::efontCN_24);
    face.drawString(label, 160, 207);
    face.pushSprite(0, 0);
}

void recordTurn() {
    recorded = 0;
    enter(listening);
    drawFace();
    if (!M5.Mic.begin()) return fail("麦克风异常");
    bool ok = true;
    while (recorded + block <= recordLimit) {
        // record() queues up to two buffers. Keep them alive in PSRAM.
        if (!M5.Mic.record(audio + recorded, block, rate)) {
            ok = false;
            break;
        }
        recorded += block;
        M5.update();
        drawFace();
        if (!M5.Touch.getDetail().isPressed()) break;
    }
    while (M5.Mic.isRecording()) delay(1);
    M5.Mic.end();
    if (!ok) return fail("麦克风异常");
    if (recorded < rate / 3) return enter(idle);
    enter(waiting);
    drawFace();
    if (++turn == 0) ++turn;  // Turn 0 is reserved for speaker checks.
    auto data = reinterpret_cast<uint8_t *>(audio);
    size_t bytes = recorded * 2;
    uint32_t crc = esp_rom_crc32_le(0, data, bytes);
    Serial.printf("REC %u %u %u\n", turn, unsigned(bytes), crc);
    for (size_t offset = 0; offset < bytes;) {
        size_t n = Serial.write(data + offset, std::min(chunk, bytes - offset));
        if (!n) return fail("录音传输失败");
        offset += n;
    }
    Serial.flush();
}

void playReply(unsigned id, uint32_t bytes, uint32_t crc) {
    if (bytes == 0 || bytes > capacity || bytes % 2) return fail("音频长度异常");
    auto data = reinterpret_cast<uint8_t *>(audio);
    enter(fetching);
    drawFace();
    for (size_t offset = 0; offset < bytes;) {
        Serial.printf("NEXT %u %u\n", id, unsigned(offset));
        // Finish sending the request before blocking on the matching payload.
        Serial.flush();
        size_t count = std::min(chunk, size_t(bytes - offset));
        if (Serial.readBytes(data + offset, count) != count) return fail("传输超时");
        offset += count;
    }
    if (esp_rom_crc32_le(0, data, bytes) != crc) return fail("音频校验失败");
    if (!M5.Speaker.begin()) return fail("扬声器异常");
    M5.Speaker.setVolume(110);
    playSamples = bytes / 2;
    if (!M5.Speaker.playRaw(audio, playSamples, rate, false, 1, 0)) {
        M5.Speaker.end();
        return fail("扬声器异常");
    }
    enter(speaking);
}

void command() {
    unsigned id, bytes, crc;
    if (line == "READY 1") {
        paired = true;
        lastReady = millis();
    } else if (state == idle && online() && line == "INFO") {
        Serial.printf("INFO psram=%u touch=%d mic=%d speaker=%d\n",
                      unsigned(ESP.getPsramSize()), M5.Touch.isEnabled(),
                      M5.Mic.isEnabled(), M5.Speaker.isEnabled());
        Serial.flush();
    } else if (state == idle && online() &&
               sscanf(line.c_str(), "PLAY %u %u %u", &id, &bytes, &crc) == 3 && id == 0) {
        testingSpeaker = true;
        playReply(id, bytes, crc);
    } else if (state == waiting && sscanf(line.c_str(), "ERROR %u", &id) == 1 && id == turn) {
        fail("请查看电脑终端");
    } else if (state == waiting &&
               sscanf(line.c_str(), "PLAY %u %u %u", &id, &bytes, &crc) == 3 && id == turn) {
        playReply(id, bytes, crc);
    }
}
} // namespace

void setup() {
    auto cfg = M5.config();
    cfg.serial_baudrate = 0;
    M5.begin(cfg);
    Serial.setRxBufferSize(8192);
    Serial.setTxBufferSize(4096);
    Serial.setTxTimeoutMs(500);
    Serial.begin(115200);
    Serial.setTimeout(3000);
    M5.Speaker.end();
    M5.Mic.end();
    M5.Display.setBrightness(120);
    face.setPsram(true);
    audio = static_cast<int16_t *>(ps_malloc(capacity));
    if (!audio || !face.createSprite(320, 240)) {
        Serial.println("PSRAM unavailable");
        M5.Display.println("PSRAM unavailable");
        while (true) delay(1000);
    }
    line.reserve(80);
    turn = esp_random();
    enter(idle);
}

void loop() {
    M5.update();
    bool down = M5.Touch.getDetail().isPressed();
    bool pressed = down && !touched;
    touched = down;
    while (Serial.available() > 0) {
        int c = Serial.read();
        if (c == '\n') {
            command();
            line = "";
        } else if (c >= 32 && c < 127 && line.length() < 80) {
            line += char(c);
        }
    }
    if (state == idle) {
        if (millis() - lastHello >= 1000) {
            Serial.print("STACKCHAN 1\n");
            Serial.flush();
            lastHello = millis();
        }
        if (online() && pressed) recordTurn();
    } else if (state == speaking && (pressed || !M5.Speaker.isPlaying())) {
        if (testingSpeaker) {
            Serial.println(pressed ? "TEST STOP" : "TEST DONE");
            testingSpeaker = false;
        }
        M5.Speaker.stop();
        M5.Speaker.end();
        enter(idle);
    } else if (state == waiting && millis() - since > 195000) {
        fail("等待回复超时");
    } else if (state == error && millis() - since > 3000) {
        enter(idle);
    }
    drawFace();
    delay(2);
}
