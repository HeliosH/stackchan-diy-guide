#include <Arduino.h>
#include <M5Unified.h>
#include <Preferences.h>
#include <esp_rom_crc.h>
#include "pet.h"
#include "senses.h"
#include "vision.h"
#include "link.h"

namespace {
constexpr uint32_t rate = 16000;
constexpr size_t recordLimit = rate * 15;
constexpr size_t capacity = rate * 45 * sizeof(int16_t);
constexpr size_t chunk = 2048;
constexpr size_t block = 640;
static_assert(block * 1000 == rate * pet::Speech::blockMs, "VAD block duration");
static_assert((recordLimit + 11 * rate) * sizeof(int16_t) <= capacity, "follow-up buffer");
constexpr size_t wakeBlock = rate / 10;
constexpr uint16_t ink = 0x08E6, milk = 0xFF9B, mint = 0x6757, coral = 0xFC30;
PetLink channel;
M5Canvas face(&M5.Display);
int16_t *audio;
enum State { idle, prompting, continuing, listening, waiting, fetching, speaking, error };
pet::Pet companion;
pet::Light light;
pet::Body body;
pet::Presence presence;
uint32_t imuAt, lightAt, helloAt;
unsigned imuSamples, lightSamples, ambient;
bool lightReady, hello, welcomeEnabled;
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
bool greeting, followAfterReply, requestCue;
enum Notice { none, completed, failed, approval, welcome };
Notice notice, offered;
const char *const noticeNames[] = {"", "DONE", "FAIL", "APPROVE", "HELLO"};
const char *const noticeLabels[] = {"", "任务完成", "任务执行失败", "请在电脑上审批", "你好呀"};
unsigned triggerId;
unsigned sequence, head, sentFrames;
float noise = 30;
String line;
const char *problem;

bool online() { return paired && millis() - lastReady < 4500; }
bool canWake() { return online() && wakeEnabled && !muted; }

void sense(bool available) {
    const auto now = millis();
    if (lightReady && now - lightAt >= 400) {
        lightAt = now;
        // LTR-553 ALS CH1 then CH0, low byte first. Relative light, not lux.
        uint8_t b[4];
        if (M5.In_I2C.readRegister(0x23, 0x88, b, 4, 400000)) {
            ++lightSamples;
            ambient = (b[0] + (b[1]<<8) + b[2] + (b[3]<<8)) / 2;
            if (light.sample(ambient)) M5.Display.setBrightness(light.brightness());
        }
    }
    if (available && M5.Imu.isEnabled() && now - imuAt >= 25) {
        imuAt = now;
        if (M5.Imu.update() & m5::IMU_Class::sensor_mask_accel) {
            const auto &d = M5.Imu.getImuData();
            auto &g = d.gyro;
            ++imuSamples;
            float speed = sqrtf(g.x*g.x + g.y*g.y + g.z*g.z);
            if (body.sample(now, d.accel.x, d.accel.y, d.accel.z, speed) != pet::steady)
                companion.wake(now);
        }
    }
    int x;
    if (vision::poll(now, available, x)) {
        bool arrived = presence.sample(now, x >= 0, (160-x)/8);
        if (arrived) {
            companion.wake(now);
            hello = true;
            helloAt = now;
        }
    }
    // The Mac can take longer to start than the camera. Only announce a
    // pending arrival while the person is still visible and the host opted in.
    if (hello && (!vision::enabled() || !presence.watching(now))) hello = false;
    if (hello && available && online() && welcomeEnabled) {
        channel.print("SEEN\n");
        channel.flush();
        hello = false;
    }
}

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
    if (next != idle || state != idle) companion.wake(millis());
    if (next == listening || next == continuing) smiling = false;
    state = next;
    since = millis();
    lastFrame = since - 100;
}

void fail(const char *msg) {
    stopStream();
    notice = none;
    greeting = followAfterReply = false;
    if (testingSpeaker) {
        channel.println("TEST ERROR");
        testingSpeaker = false;
    }
    problem = msg;
    enter(error);
}

// Draw the little details above the eyes, keeping the top switch clear.
void decoration(pet::Mood mood, uint32_t age, int y) {
    if (mood == pet::happy) {
        for (int side : {-1, 1}) {
            int x = 160 + 113 * side;
            int h = y - 23 - int((age + (side > 0 ? 360 : 0)) % 950) / 40;
            face.fillCircle(x-5, h, 6, coral);
            face.fillCircle(x+5, h, 6, coral);
            face.fillTriangle(x-10, h+3, x+10, h+3, x, h+14, coral);
        }
    } else if (mood == pet::grumpy) {
        for (int i : {-1, 1}) for (int j : {-1, 1}) {
            face.drawLine(265+3*i, 64+10*j, 265+4*i, 64+4*j, coral);
            face.drawLine(265+4*i, 64+4*j, 265+10*i, 64+3*j, coral);
        }
    } else if (mood == pet::sleeping) {
        face.setFont(&fonts::Font2);
        face.setTextColor(mint);
        for (int i = 0; i < 3; ++i) {
            int rise = (age / 65 + i * 14) % 42;
            face.drawString(rise < 20 ? "z" : "Z", 260+rise/2, 95-rise);
        }
    } else if (mood == pet::daydream) {
        for (int i = 0; i < 3; ++i) {
            int r = 3 + roundf(2*sinf(age*.006f+i*2));
            face.fillCircle(154+13*i, 64-i*5, r, mint);
        }
    }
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
    if (notice == completed || notice == welcome) visible = done;
    if (notice == failed) visible = stopped;
    const bool busy = visible == running || visible == editing;
    const bool resting = state == idle && visible == rest;
    const auto motion = resting ? body.visible(now) : pet::steady;
    const bool tracking = resting && vision::enabled() && presence.watching(now);
    auto mood = resting ? companion.mood(now) : pet::calm;
    if (motion != pet::steady || (tracking && mood != pet::happy && mood != pet::grumpy))
        mood = pet::calm;
    const auto age = now - companion.activeAt;
    const bool asleep = mood == pet::sleeping;
    const bool angry = mood == pet::grumpy;
    float yawn = mood == pet::yawning ? sinf((age >= 57000 ? age-57000 : age-27500) * PI/3000) : 0;
    int look = visible == thinking ? 9 : roundf(4 * sinf(now * .0012f));
    if (mood == pet::curious) look = roundf(20 * sinf((age%18000 - 4500) * PI/2200));
    if (angry) look = roundf(3*sinf(age*.035f));
    if (tracking && mood == pet::calm) look = presence.gaze;
    int roll = resting && !asleep ? roundf(14 * std::max(-1.f, std::min(1.f, body.lean))) : 0;
    if (resting) look += roll;
    int y = 98 + bob - (state == waiting ? 9 : 0);
    if (asleep) y = 108 + roundf(5 * sinf(age*.0017f));
    if (mood == pet::happy) y -= roundf(9 * fabsf(sinf(age*.009f)));
    const bool blink = state == error || visible == stopped || (now % 3890 < 125 && state != listening);
    const uint16_t accent = state == error || visible == stopped ? coral :
                            visible == editing ? 0xFE68 : visible == running ? 0x6E7F : mint;
    face.fillScreen(ink);
    face.setTextDatum(middle_center);
    face.setTextColor(accent);
    face.setFont(&fonts::Font0);
    if (state == idle) {
        face.setFont(&fonts::efontCN_16);
        face.setTextColor(vision::enabled() ? mint : coral);
        face.fillCircle(18, 24, 4, vision::enabled() ? mint : coral);
        face.drawString(vision::enabled() ? "相机开" : vision::failed() ? "相机异常" : "相机关", 64, 24);
        if (online() && wakeEnabled) {
            face.setTextColor(muted ? coral : mint);
            face.drawString(muted ? "唤醒已关 · 点此开启" : "监听中 · 点此关闭", 214, 24);
        }
    } else {
        face.drawString("S T A C K  /  0 1", 160, 24);
    }
    if (state == idle && online()) {
        face.setFont(&fonts::Font0);
        face.setTextColor(channel.wireless() ? mint : milk);
        face.drawString(channel.wireless() ? "WiFi" : "USB", 112, 24);
    }
    decoration(mood, age, y);
    for (int side : {-1, 1}) {
        const int x = 160 + side * 66 + look;
        const int eye = y + side * roll;
        face.fillRoundRect(x - 15, eye + 29, 30, 7, 3, mood == pet::happy ? coral : 0xB30C);
        if (motion == pet::shaken) {
            for (int i = 0; i < 100; ++i) {
                float a = i*.14f + now*.009f;
                face.fillCircle(x + roundf(i*.21f*cosf(a)), eye + roundf(i*.21f*sinf(a)), 2, milk);
            }
        } else if (motion == pet::lifted) {
            face.fillEllipse(x, eye, 19, 23, milk);
            face.fillCircle(x+3, eye-4, 9, ink);
            face.fillCircle(x, eye-7, 3, mint);
        } else if (notice == approval) {
            face.fillRoundRect(x-5, y-23, 10, 29, 5, 0xFE68);
            face.fillCircle(x, y+18, 6, 0xFE68);
        } else if (asleep || yawn > .25f) {
            for (int i = -16; i <= 16; ++i)
                face.fillCircle(x+i, eye+5-i*i/42, 2, milk);
        } else if (angry) {
            face.fillRoundRect(x-9, eye-3, 18, 21, 8, milk);
            for (int i = -19; i <= 19; ++i)
                face.fillCircle(x+i, eye-10-side*i/3, 3, coral);
        } else if (visible == done || mood == pet::happy) {
            for (int i = -16; i <= 16; ++i)
                face.fillCircle(x+i, eye-6+i*i/18, 3, milk);
        } else if (visible == editing) {
            // A pair of animated angle brackets.
            for (int i = -14; i <= 14; ++i)
                face.fillCircle(x+side*(8-abs(i)), y+i, 3, accent);
        } else if (visible == running) {
            face.fillRoundRect(x-17, y-10, 34, 20, 9, milk);
            face.fillCircle(x+roundf(9*sinf(now*.009f)), y, 6, ink);
        } else if (blink) {
            face.fillRoundRect(x - 17, eye, 34, 5, 2, milk);
        } else {
            int h = state == listening ? 47 : 38;
            int eyeY = mood == pet::daydream ? eye - 9 : eye;
            face.fillRoundRect(x - 14, eyeY - h/2, 28, h, 14, milk);
            face.fillCircle(x + 4 + look/4, eyeY - 6, 4, ink);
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
    } else if (motion != pet::steady) {
        face.fillEllipse(160, mouth, 8, 10, coral);
    } else if (asleep || mood == pet::daydream || yawn > 0) {
        int r = asleep ? 5 + roundf(2*sinf(age*.0017f)) : 5 + roundf(13*yawn);
        face.fillEllipse(160, mouth, 4+r/2, r, asleep ? milk : coral);
    } else if (visible == done || mood == pet::happy) {
        face.fillRoundRect(144, mouth-6, 32, 17, 8, coral);
    } else if (busy || visible == thinking || state == waiting || state == fetching) {
        for (int i = 0; i < 3; ++i)
            face.fillCircle(146 + i*14, mouth - (elapsed / 250 % 3 == i ? 6 : 0), 4, accent);
    } else {
        for (int i = -17; i <= 17; ++i)
            face.fillCircle(160 + i + look/2, mouth + (state == error || angry ? 1 : -1) * i*i/40, 2, milk);
    }
    const char *label = online() ? phaseLabels[visible] : "请连接电脑并启动助手";
    if (state == idle && canWake() && visible == rest) label = "叫小墙或按住说话";
    if (mood == pet::happy) label = "再摸摸嘛";
    if (angry) label = "别戳啦";
    if (asleep) label = canWake() ? "叫小墙就醒" : "摸摸我就醒";
    if (tracking && now - helloAt < 2600) label = "你好呀";
    if (motion == pet::lifted) label = "带我去哪儿呀";
    if (motion == pet::shaken) label = "哎呀，头好晕";
    if (state == continuing) {
        label = "可以追问，轻点结束";
        int left = std::max(0, 10000 - int(elapsed));
        face.fillRoundRect(50, 177, 220, 4, 2, 0x31CA);
        face.fillRect(50, 177, left * 220 / 10000, 4, mint);
    }
    if (state == listening) {
        label = handsFree ? "我在听，轻点取消" : "松开发送";
        face.fillRoundRect(50, 177, 220, 4, 2, 0x31CA);
        face.fillRect(50, 177, recorded * 220 / recordLimit, 4, mint);
    } else if (state == waiting) label = phaseLabels[visible];
    else if (notice != none) label = noticeLabels[notice];
    else if (state == prompting || greeting) label = "我在";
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
    channel.printf("MIC %u %u %u\n", ++sequence, unsigned(bytes), esp_rom_crc32_le(0, data, bytes));
    if (channel.write(data, bytes) != bytes) return fail("监听传输失败");
    channel.flush();
    if (sentFrames < 5) ++sentFrames;
    if (!M5.Mic.record(samples, wakeBlock, rate)) return fail("麦克风异常");
    head ^= 1;
}

void pollSerial();

void heartbeat() {
    if (millis() - lastHello >= 1000) {
        channel.print("STACKCHAN 1\n");
        channel.flush();
        lastHello = millis();
    }
}

void recordTurn(bool automatic, bool follow = false) {
    stopStream();
    handsFree = automatic;
    recorded = 0;
    if (follow) {
        // Require a fresh lease after playback, which can outlast the old one.
        paired = false;
        channel.print("FOLLOW OPEN\n");
        lastHello = millis() - 1000;
        heartbeat();
    }
    enter(follow ? continuing : listening);
    drawFace();
    if (!M5.Mic.begin()) return fail("麦克风异常");
    bool ok = true;
    pet::Speech speech;
    size_t offset = 0;
    bool cancelled = false;
    const float threshold = std::max(65.f, noise * 2.8f);
    while (recorded + block <= recordLimit) {
        // record() queues up to two buffers. Keep them alive in PSRAM.
        if (!M5.Mic.record(audio + offset + recorded, block, rate)) {
            ok = false;
            break;
        }
        recorded += block;
        if (state == continuing) {
            heartbeat();
            pollSerial();
            if ((paired && !canWake()) || (!paired && millis() - since > 2000)) {
                cancelled = true;
                break;
            }
        }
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
            float level = rms(audio + offset + recorded - 3 * block, block);
            if (speech.update(level > threshold, follow)) break;
            if (speech.heard && state == continuing) {
                if (!canWake()) {
                    cancelled = true;
                    break;
                }
                enter(listening);
            }
            if (speech.heard && !offset) {
                offset = speech.first * block;
                recorded -= offset;
            }
        }
    }
    while (M5.Mic.isRecording()) delay(1);
    M5.Mic.end();
    if (follow) {
        channel.println(cancelled || !ok ? "FOLLOW CANCEL" : speech.heard ? "FOLLOW VOICE" : "FOLLOW TIMEOUT");
        channel.flush();
    }
    if (!ok) return fail("麦克风异常");
    if (cancelled || (automatic && !speech.heard) || recorded < rate / 3) return enter(idle);
    enter(waiting);
    drawFace();
    if (++turn == 0) ++turn;  // Turn 0 is reserved for speaker checks.
    auto data = reinterpret_cast<uint8_t *>(audio + offset);
    size_t bytes = recorded * 2;
    uint32_t crc = esp_rom_crc32_le(0, data, bytes);
    channel.printf("REC %u %u %u\n", turn, unsigned(bytes), crc);
    for (size_t offset = 0; offset < bytes;) {
        size_t n = channel.write(data + offset, std::min(chunk, bytes - offset));
        if (!n) return fail("录音传输失败");
        offset += n;
    }
    channel.flush();
}

void playReply(unsigned id, uint32_t bytes, uint32_t crc) {
    stopStream();
    if (bytes == 0 || bytes > capacity || bytes % 2) return fail("音频长度异常");
    auto data = reinterpret_cast<uint8_t *>(audio);
    enter(fetching);
    drawFace();
    for (size_t offset = 0; offset < bytes;) {
        channel.printf("NEXT %u %u\n", id, unsigned(offset));
        // Finish sending the request before blocking on the matching payload.
        channel.flush();
        size_t count = std::min(chunk, size_t(bytes - offset));
        if (channel.readBytes(data + offset, count) != count) return fail("传输超时");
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
    char name[10] = {};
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
        welcomeEnabled = false;
        wakeEnabled = line == "READY 1 WAKE";
        lastReady = millis();
    } else if (line == "PRESENCE 1" && online()) {
        welcomeEnabled = true;
    } else if (state == idle && canWake() && streaming &&
               sscanf(line.c_str(), "LISTEN %u %9s", &id, name) >= 1 && sequence - id < sentFrames) {
        triggered = true;
        requestCue = strcmp(name, "CUE") == 0;
        triggerId = id;
    } else if (state == idle && online() && sscanf(line.c_str(), "NOTICE %9s", name) == 1) {
        for (Notice kind : {completed, failed, approval, welcome}) {
            if (strcmp(name, noticeNames[kind]) == 0) offered = kind;
        }
    } else if (state == prompting &&
               sscanf(line.c_str(), "PLAY %u %u %u", &id, &bytes, &crc) == 3 && id == 0) {
        if (bytes > (notice == none ? 4u : 16u) * rate) return fail("提示音过长");
        greeting = notice == none;
        playReply(id, bytes, crc);
    } else if (state == idle && online() && line.startsWith("NET") && !channel.wireless()) {
        stopStream();
        channel.configure(line);
    } else if (state == idle && online() && line == "SENSORS") {
        channel.printf("SENSORS cam=%d frames=%u imu=%u als=%u raw=%u brightness=%d tilt=%d heap=%u\n",
                      vision::enabled(), vision::frames(), imuSamples, lightSamples, ambient,
                      light.brightness(), int(body.lean*100), ESP.getFreeHeap());
        channel.flush();
    } else if (state == idle && online() && line == "INFO") {
        channel.printf("INFO psram=%u touch=%d mic=%d speaker=%d phase=%s\n",
                      unsigned(ESP.getPsramSize()), M5.Touch.isEnabled(),
                      M5.Mic.isEnabled(), M5.Speaker.isEnabled(), phaseNames[phase]);
        channel.flush();
    } else if (state == idle && online() &&
               sscanf(line.c_str(), "PLAY %u %u %u", &id, &bytes, &crc) == 3 && id == 0) {
        testingSpeaker = true;
        playReply(id, bytes, crc);
    } else if (state == waiting && sscanf(line.c_str(), "ERROR %u", &id) == 1 && id == turn) {
        fail("请查看电脑终端");
    } else if (state == waiting &&
               sscanf(line.c_str(), "PLAY %u %u %u %9s", &id, &bytes, &crc, name) >= 3 && id == turn) {
        followAfterReply = handsFree && wakeEnabled && !muted && strcmp(name, "FOLLOW") == 0;
        playReply(id, bytes, crc);
    }
}

void pollSerial() {
    while (channel.available() > 0) {
        int c = channel.read();
        if (c == '\n') {
            command();
            line = "";
        } else if (c >= 32 && c < 127 && line.length() < 80) {
            line += char(c);
        }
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
    if (M5.Speaker.isRunning()) M5.Speaker.end();
    if (M5.Mic.isRunning()) M5.Mic.end();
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
    if (prefs.getBool("camera", true)) vision::start();
    else vision::stop();
    lightReady = M5.In_I2C.writeRegister8(0x23, 0x80, 0x01, 400000);
    channel.begin();
    turn = esp_random();
    enter(idle);
}

void loop() {
    M5.update();
    bool down = M5.Touch.getDetail().isPressed();
    bool pressed = down && !touched;
    touched = down;
    // Recording, playback and waiting intentionally suspend idle heartbeats.
    // Allow a new handshake after returning to idle, even after a long reply.
    bool expired = (state == idle && !online() && millis() - since > 5000) ||
                   (state == waiting && millis() - lastStatus > 9000);
    if (channel.service(state == idle && !down, expired)) {
        stopStream();
        paired = triggered = welcomeEnabled = false;
        greeting = followAfterReply = false;
        line = "";
        lastHello = millis() - 1000;
        if (state == waiting || state == prompting) {
            notice = none;
            enter(idle);
        }
    }
    pollSerial();
    sense(state == idle && phase == rest && !down && !triggered && offered == none);
    if (state == idle) {
        if (millis() - lastStatus > 4500) {
            phase = rest;
            liveStatus = false;
        }
        heartbeat();
        const auto &touch = M5.Touch.getDetail();
        const bool cameraHit = pressed && touch.y < 48 && touch.x < 112;
        const bool switchHit = !cameraHit && online() && pressed && wakeEnabled && touch.y < 48;
        const bool talkHit = online() && pressed && touch.y >= 172;
        const auto gesture = companion.touch(millis(), pressed && !cameraHit && !switchHit && !talkHit, down, touch.x);
        if (cameraHit) {
            stopStream();
            companion.wake(millis());
            hello = false;
            presence = {};
            if (vision::enabled()) vision::stop();
            else vision::start();
            prefs.putBool("camera", vision::enabled());
        } else if (switchHit) {
            companion.wake(millis());
            muted = !muted;
            prefs.putBool("muted", muted);
        } else if (talkHit || (online() && gesture == pet::hold)) {
            recordTurn(false);
        } else if (gesture == pet::petting) {
            smiling = false;
            lastFrame = millis() - 100;
        } else if (triggered && canWake() && !down) {
            if (requestCue) {
                stopStream();
                enter(prompting);
                channel.printf("CUE %u\n", triggerId);
                channel.flush();
            } else recordTurn(true);
        } else if (offered != none && !down && online() &&
                   (offered != welcome || (vision::enabled() && welcomeEnabled && phase == rest))) {
            stopStream();
            notice = offered;
            enter(prompting);
            channel.printf("NOTICE %s\n", noticeNames[notice]);
            channel.flush();
        }
        if (state == idle && canWake()) streamWake();
        else stopStream();
    } else if (state == speaking && (pressed || !M5.Speaker.isPlaying())) {
        if (testingSpeaker) {
            channel.println(pressed ? "TEST STOP" : "TEST DONE");
            testingSpeaker = false;
        }
        M5.Speaker.stop();
        M5.Speaker.end();
        if (notice != none) {
            channel.println(pressed ? "NOTICE STOP" : "NOTICE END");
            channel.flush();
            notice = none;
        }
        const bool listen = !pressed && (greeting || followAfterReply);
        const bool follow = followAfterReply;
        greeting = followAfterReply = false;
        if (listen) recordTurn(true, follow);
        else enter(idle);
    } else if (state == prompting && millis() - since > 3000) {
        notice = none;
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
    offered = none;
    drawFace();
    delay(2);
}
