#include <Arduino.h>
#include <M5Unified.h>
#include <Preferences.h>
#include <esp_rom_crc.h>

namespace {
constexpr uint32_t rate = 16000;
constexpr size_t recordLimit = rate * 15;
constexpr size_t capacity = rate * 45 * sizeof(int16_t);
constexpr size_t chunk = 2048;
constexpr size_t block = 640;
constexpr size_t wakeBlock = rate / 10;
constexpr uint16_t ink = 0x08E6, milk = 0xFF9B, mint = 0x6757, coral = 0xFC30;
M5Canvas face(&M5.Display);
int16_t *audio;
enum State { idle, listening, waiting, fetching, speaking, error };
State state = idle;
enum Phase { rest, recognizing, thinking, running, editing, done, stopped };
Phase phase = rest;
const char *const phaseNames[] = {"IDLE", "ASR", "THINK", "RUN", "EDIT", "DONE", "STOP"};
const char *const phaseLabels[] = {"按住说话", "正在识别语音", "让我想想", "正在执行命令",
                                   "正在修改文件", "完成啦", "任务已停止"};
uint32_t lastStatus, smileAt;
bool liveStatus, smiling;
uint32_t since, lastReady, lastHello, turn, lastFrame;
size_t recorded, playSamples;
bool paired, touched, testingSpeaker;
Preferences prefs;
bool wakeEnabled, muted, streaming, handsFree, triggered;
unsigned sequence, head, sentFrames;
float noise = 30;
String line;
const char *problem;

bool online() { return paired && millis() - lastReady < 4500; }
bool canWake() { return online() && wakeEnabled && !muted; }

void stopStream() {
    if (!streaming) return;
    while (M5.Mic.isRecording()) delay(1);
    M5.Mic.end();
    streaming = false;
    sentFrames = 0;
}

void enter(State next) {
    if (next == idle && state == speaking && !testingSpeaker && phase == done) {
        smileAt = millis();
        smiling = true;
    }
    if (next == waiting) {
        lastStatus = millis();
        phase = recognizing;
    } else if (next == idle || next == listening) {
        phase = rest;
    }
    if (next == listening) smiling = false;
    state = next;
    since = millis();
    lastFrame = since - 100;
}

void fail(const char *msg) {
    stopStream();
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
    if (now - smileAt > 1800) smiling = false;
    Phase visible = state == waiting ? phase : rest;
    if (state == idle && online()) visible = smiling ? done : phase;
    const bool busy = visible == running || visible == editing;
    const int look = visible == thinking ? 9 : roundf(4 * sinf(now * .0012f));
    const int y = 98 + bob - (state == waiting ? 9 : 0);
    const bool blink = state == error || visible == stopped || (now % 3890 < 125 && state != listening);
    const uint16_t accent = state == error || visible == stopped ? coral :
                            visible == editing ? 0xFE68 : visible == running ? 0x6E7F : mint;
    face.fillScreen(ink);
    face.setTextDatum(middle_center);
    face.setTextColor(accent);
    face.setFont(&fonts::Font0);
    if (state == idle && online() && wakeEnabled) {
        face.setFont(&fonts::efontCN_16);
        face.setTextColor(muted ? coral : mint);
        face.drawString(muted ? "唤醒已关 · 点此开启" : "监听中 · 点此关闭", 160, 24);
    } else {
        face.drawString("S T A C K  /  0 1", 160, 24);
    }
    for (int side : {-1, 1}) {
        const int x = 160 + side * 66 + look;
        face.fillRoundRect(x - 15, y + 29, 30, 7, 3, 0xB30C);
        if (visible == done) {
            for (int i = -16; i <= 16; ++i)
                face.fillCircle(x+i, y-6+i*i/18, 3, milk);
        } else if (visible == editing) {
            // A pair of animated angle brackets.
            for (int i = -14; i <= 14; ++i)
                face.fillCircle(x+side*(8-abs(i)), y+i, 3, accent);
        } else if (visible == running) {
            face.fillRoundRect(x-17, y-10, 34, 20, 9, milk);
            face.fillCircle(x+roundf(9*sinf(now*.009f)), y, 6, ink);
        } else if (blink) {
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
    } else if (visible == done) {
        face.fillRoundRect(144, mouth-6, 32, 17, 8, coral);
    } else if (busy || visible == thinking || state == waiting || state == fetching) {
        for (int i = 0; i < 3; ++i)
            face.fillCircle(146 + i*14, mouth - (elapsed / 250 % 3 == i ? 6 : 0), 4, accent);
    } else {
        for (int i = -17; i <= 17; ++i)
            face.fillCircle(160 + i, mouth + (state == error ? 1 : -1) * i*i/40, 2, milk);
    }
    const char *label = online() ? phaseLabels[visible] : "请连接电脑并启动助手";
    if (state == idle && canWake() && visible == rest) label = "叫小墙或按住说话";
    if (state == listening) {
        label = handsFree ? "我在听，轻点取消" : "松开发送";
        face.fillRoundRect(50, 177, 220, 4, 2, 0x31CA);
        face.fillRect(50, 177, recorded * 220 / recordLimit, 4, mint);
    } else if (state == waiting) label = phaseLabels[visible];
    else if (state == fetching) label = "准备回答";
    else if (state == speaking) label = "轻点停止播报";
    else if (state == error) label = problem;
    face.setFont(&fonts::efontCN_24);
    face.drawString(label, 160, 207);
    face.pushSprite(0, 0);
}

float rms(const int16_t *samples, size_t n) {
    float sum = 0, squares = 0;
    for (size_t i = 0; i < n; ++i) {
        float x = samples[i];
        sum += x;
        squares += x * x;
    }
    float mean = sum / n;
    return sqrtf(std::max(0.f, squares / n - mean * mean));
}

// Two alternating 100 ms buffers in PSRAM. Only send completed buffers.
void streamWake() {
    if (!streaming) {
        if (!M5.Mic.begin()) return fail("麦克风异常");
        streaming = true;
        head = 0;
        ++sequence;  // A gap tells the host to discard partial keywords.
        if (!M5.Mic.record(audio, wakeBlock, rate) ||
            !M5.Mic.record(audio + wakeBlock, wakeBlock, rate)) return fail("麦克风异常");
    }
    if (M5.Mic.isRecording() == 2) return;
    int16_t *samples = audio + head * wakeBlock;
    float level = rms(samples, wakeBlock);
    noise += (level < noise ? .15f : .02f) * (std::min(level, 2 * noise + 10) - noise);
    auto data = reinterpret_cast<uint8_t *>(samples);
    constexpr size_t bytes = wakeBlock * 2;
    Serial.printf("MIC %u %u %u\n", ++sequence, unsigned(bytes), esp_rom_crc32_le(0, data, bytes));
    if (Serial.write(data, bytes) != bytes) return fail("监听传输失败");
    Serial.flush();
    if (sentFrames < 5) ++sentFrames;
    if (!M5.Mic.record(samples, wakeBlock, rate)) return fail("麦克风异常");
    head ^= 1;
}

void recordTurn(bool automatic) {
    stopStream();
    handsFree = automatic;
    recorded = 0;
    enter(listening);
    drawFace();
    if (!M5.Mic.begin()) return fail("麦克风异常");
    bool ok = true;
    size_t voiced = 0, quiet = 0;
    bool heard = false, cancelled = false;
    const float threshold = std::max(65.f, noise * 2.8f);
    while (recorded + block <= recordLimit) {
        // record() queues up to two buffers. Keep them alive in PSRAM.
        if (!M5.Mic.record(audio + recorded, block, rate)) {
            ok = false;
            break;
        }
        recorded += block;
        M5.update();
        drawFace();
        bool down = M5.Touch.getDetail().isPressed();
        if (!automatic) {
            if (!down) break;
        } else if (down) {
            touched = cancelled = true;
            break;
        } else if (recorded >= 3 * block) {
            // At most the two newest blocks can still be in flight.
            if (rms(audio + recorded - 3 * block, block) > threshold) {
                if (++voiced >= 3) heard = true;
                quiet = 0;
            } else {
                voiced = 0;
                ++quiet;
            }
            if (heard ? quiet >= 25 : recorded >= 5 * rate) break;
        }
    }
    while (M5.Mic.isRecording()) delay(1);
    M5.Mic.end();
    if (!ok) return fail("麦克风异常");
    if (cancelled || (automatic && !heard) || recorded < rate / 3) return enter(idle);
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
    stopStream();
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
    char name[10];
    if (sscanf(line.c_str(), "STATE %u %9s", &id, name) == 2) {
        // Zero is idle desktop activity. A voice turn always has priority.
        const bool desktop = id == 0 && state == idle && online();
        if (!desktop && !(state == waiting && id == turn)) return;
        for (unsigned i = 0; i < sizeof(phaseNames)/sizeof(*phaseNames); ++i) {
            if (strcmp(name, phaseNames[i]) != 0) continue;
            phase = static_cast<Phase>(i);
            lastStatus = millis();
            liveStatus = true;
            break;
        }
    } else if (line == "READY 1" || line == "READY 1 WAKE") {
        paired = true;
        wakeEnabled = line == "READY 1 WAKE";
        lastReady = millis();
    } else if (state == idle && canWake() && streaming &&
               sscanf(line.c_str(), "LISTEN %u", &id) == 1 && sequence - id < sentFrames) {
        triggered = true;
    } else if (state == idle && online() && line == "INFO") {
        Serial.printf("INFO psram=%u touch=%d mic=%d speaker=%d phase=%s\n",
                      unsigned(ESP.getPsramSize()), M5.Touch.isEnabled(),
                      M5.Mic.isEnabled(), M5.Speaker.isEnabled(), phaseNames[phase]);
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
    if (prefs.begin("stackchan")) muted = prefs.getBool("muted", false);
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
        if (millis() - lastStatus > 4500) {
            phase = rest;
            liveStatus = false;
        }
        if (millis() - lastHello >= 1000) {
            Serial.print("STACKCHAN 1\n");
            Serial.flush();
            lastHello = millis();
        }
        if (online() && pressed && wakeEnabled && M5.Touch.getDetail().y < 48) {
            muted = !muted;
            prefs.putBool("muted", muted);
        } else if (online() && pressed) {
            recordTurn(false);
        } else if (triggered && canWake()) {
            recordTurn(true);
        }
        if (state == idle && canWake()) streamWake();
        else stopStream();
    } else if (state == speaking && (pressed || !M5.Speaker.isPlaying())) {
        if (testingSpeaker) {
            Serial.println(pressed ? "TEST STOP" : "TEST DONE");
            testingSpeaker = false;
        }
        M5.Speaker.stop();
        M5.Speaker.end();
        enter(idle);
    } else if (state == waiting && liveStatus && millis() - lastStatus > 9000) {
        paired = false;
        enter(idle);
    } else if (state == waiting && millis() - since > 195000) {
        fail("等待回复超时");
    } else if (state == error && millis() - since > 3000) {
        enter(idle);
    }
    triggered = false;
    drawFace();
    delay(2);
}
