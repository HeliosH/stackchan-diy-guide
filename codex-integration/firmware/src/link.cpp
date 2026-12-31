#include "link.h"
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <ESPmDNS.h>
#include <esp_rom_crc.h>
#include <atomic>

namespace {
constexpr uint16_t port = 43821;
// Same zero-padded binary layout as pair_wifi.py. Never log the payload.
struct Profile {
    char ssid[33], password[65], hostname[64], address[16];
    char ca[1024], certificate[1024], key[384];
};
Profile profile;
enum Route { usb, pending, wifi, dropped };
std::atomic<Route> route{usb};
WiFiClientSecure client;
bool configured;
std::atomic<int> attempts{0};

bool valid(const Profile &p) {
    return p.ssid[0] && !p.ssid[32] && !p.password[64] && !p.hostname[63] &&
           !p.address[15] && !p.ca[1023] && !p.certificate[1023] && !p.key[383] &&
           !strncmp(p.ca, "-----BEGIN CERTIFICATE", 22) &&
           !strncmp(p.certificate, "-----BEGIN CERTIFICATE", 22) &&
           !strncmp(p.key, "-----BEGIN ", 11);
}

void connectTask(void *) {
    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false);
    WiFi.setAutoReconnect(true);
    WiFi.begin(profile.ssid, profile.password);
    IPAddress address;
    address.fromString(profile.address);
    uint32_t started = millis();
    bool mdns = false;
    bool resolve = false;
    client.setTimeout(3);
    client.setHandshakeTimeout(6);
    for (;;) {
        delay(250);
        // Never touch the socket while the main loop owns it.
        if (route == wifi || route == pending) continue;
        if (route == dropped) {
            client.stop();
            route = usb;
            delay(1500);
        }
        if (WiFi.status() != WL_CONNECTED) {
            if (millis() - started > 18000) {
                started = millis();
                WiFi.reconnect();
            }
            continue;
        }
        if (!mdns) mdns = MDNS.begin("stackchan-pet");
        if (resolve && mdns) {
            IPAddress next = MDNS.queryHost(profile.hostname, 1200);
            if (next != IPAddress()) address = next;
        }
        ++attempts;
        // The DNS/IP address is only a locator. Always verify the paired
        // server's name and chain, and present this board's client identity.
        if (client.connect(address, port, "stackchan.local", profile.ca,
                           profile.certificate, profile.key)) {
            route = pending;
            resolve = false;
        } else {
            resolve = true;
            client.stop();
            delay(3000);
        }
    }
}
} // namespace

void PetLink::begin() {
    Preferences nv;
    if (!nv.begin("petwifi", true)) return;
    configured = nv.getBytesLength("pair") == sizeof(profile) &&
                 nv.getBytes("pair", &profile, sizeof(profile)) == sizeof(profile) && valid(profile);
    nv.end();
    if (configured) xTaskCreatePinnedToCore(connectTask, "pet-link", 12288, nullptr, 1, nullptr, 0);
}

bool PetLink::wireless() const { return route == wifi; }

bool PetLink::service(bool idle, bool expired) {
    if (wireless()) {
        if (WiFi.status() != WL_CONNECTED || !client.connected() ||
            (expired && millis() - switchedAt > 5000)) {
            route = dropped;
            return true;
        }
    } else if (idle && route == pending) {
        if (!client.connected()) {
            route = dropped;
            return false;
        }
        switchedAt = millis();
        route = wifi;
        return true;
    }
    return false;
}

bool PetLink::configure(const String &line) {
    if (wireless()) return false;
    if (line == "NETINFO") {
        Serial.printf("NETINFO paired=%d status=%d attempts=%d\n",
                      configured, configured ? int(WiFi.status()) : -1, attempts.load());
        Serial.flush();
        return true;
    }
    unsigned size, crc;
    const bool forget = line == "NETFORGET";
    if (!forget && sscanf(line.c_str(), "NETSET %u %u", &size, &crc) != 2) return false;
    bool ok = false;
    Preferences nv;
    if (forget) {
        if (nv.begin("petwifi")) ok = nv.clear();
    } else if (size == sizeof(Profile)) {
        auto p = static_cast<Profile *>(calloc(1, size));
        if (p) {
            Serial.println("NET READY");
            Serial.flush();
            auto bytes = reinterpret_cast<uint8_t *>(p);
            if (Serial.readBytes(bytes, size) == size && esp_rom_crc32_le(0, bytes, size) == crc &&
                valid(*p) && nv.begin("petwifi")) {
                ok = nv.putBytes("pair", p, size) == size;
            }
            explicit_bzero(p, size);
            free(p);
        }
    }
    nv.end();
    Serial.println(ok ? "NET OK" : "NET ERROR");
    Serial.flush();
    if (ok) {
        delay(350);
        ESP.restart();
    }
    return true;
}

size_t PetLink::write(const uint8_t *data, size_t size) {
    if (!wireless()) return Serial.write(data, size);
    size_t n = 0;
    while (n < size) {
        size_t sent = client.write(data+n, size-n);
        if (!sent) break;
        n += sent;
    }
    return n;
}
int PetLink::available() { return wireless() ? client.available() : Serial.available(); }
int PetLink::read() { return wireless() ? client.read() : Serial.read(); }
void PetLink::flush() { if (!wireless()) Serial.flush(); }
size_t PetLink::readBytes(uint8_t *data, size_t size) {
    if (!wireless()) return Serial.readBytes(data, size);
    uint32_t start = millis();
    size_t n = 0;
    while (n < size && millis() - start < 3500 && client.connected()) {
        int received = client.read(data+n, size-n);
        if (received > 0) n += received;
        else delay(1);
    }
    return n;
}
