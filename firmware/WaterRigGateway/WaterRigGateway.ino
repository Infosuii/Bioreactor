#include <PubSubClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <Wire.h>
#include <WaterRigSnapshot.h>
#include <time.h>
#include "TelemetryJson.h"

#if __has_include("LocalConfig.h")
#include "LocalConfig.h"
#else
#include "DisabledConfig.h"
#endif

#ifdef WATER_RIG_UCL_EDUROAM
#include "Eduroam.h"
#endif

namespace {
#ifdef WATER_RIG_USB_SMOKE
static_assert(!rig_config::enabled, "The USB smoke test must have networking disabled.");
uint32_t usbSequence = 0;
uint32_t lastUsbSample = 0;
#endif
constexpr time_t kMinimumUtc = 1704067200;
WiFiClientSecure transport;
PubSubClient mqtt(transport);
char clientId[32];
uint32_t lastConnectAttempt = 0;
uint32_t lastPoll = 0;
uint32_t lastSequence = 0;
time_t lastPublishedAt = 0;
bool published = false;
bool attempted = false;
bool networkStarted = false;

void report(const char* state) {
#ifdef WATER_RIG_DIAGNOSTICS
  static const char* last = nullptr;
  if (!last || strcmp(last, state) != 0) {
    Serial.println(state);
    last = state;
  }
#endif
}

bool startWifi() {
#ifdef WATER_RIG_UCL_EDUROAM
  if (!eduroam::kReviewedBackend) {
    report("Eduroam blocked: SDK EAP verifier has not been checked");
    return false;
  }
  if (!eduroam::kCertificateDatesSupported) {
    report("Eduroam blocked: SDK lacks certificate date checks");
    return false;
  }
  if (time(nullptr) < kMinimumUtc) {
    report("Eduroam blocked: set trusted UTC before authentication");
    return false;
  }
  if (strcmp(rig_config::wifiSsid, "eduroam") != 0 ||
      !rig_config::eapIdentity[0] || !rig_config::eapUsername[0] ||
      !rig_config::eapPassword[0] || !rig_config::eapCa[0] ||
      !eduroam::exactVerifierAvailable()) {
    report("Eduroam blocked: incomplete configuration or verifier");
    return false;
  }
#else
  if (!rig_config::wifiSsid[0] || strcmp(rig_config::wifiSsid, "eduroam") == 0) {
    report("Wi-Fi blocked: select a personal network or use enterprise mode");
    return false;
  }
#endif

  WiFi.persistent(false);
  if (!WiFi.mode(WIFI_STA)) {
    report("Wi-Fi station start failed");
    return false;
  }
#ifdef WATER_RIG_UCL_EDUROAM
  wifi_config_t station{};
  memcpy(station.sta.ssid, "eduroam", sizeof("eduroam") - 1);
  station.sta.threshold.authmode = WIFI_AUTH_WPA2_ENTERPRISE;
  if (esp_wifi_set_config(WIFI_IF_STA, &station) != ESP_OK ||
      !eduroam::configure(rig_config::eapIdentity, rig_config::eapUsername,
                          rig_config::eapPassword, rig_config::eapCa) ||
      !WiFi.STA.connect()) {
    WiFi.mode(WIFI_OFF);
    report("Eduroam setup failed");
    return false;
  }
#else
  WiFi.begin(rig_config::wifiSsid, rig_config::wifiPassword);
#endif
  WiFi.setAutoReconnect(true);
  return true;
}

bool readSnapshot(water_rig::Snapshot& sample) {
  uint8_t bytes[water_rig::kFrameSize];
  const size_t count = Wire.requestFrom(water_rig::kAddress, sizeof(bytes));
  size_t received = 0;
  while (Wire.available() && received < sizeof(bytes)) {
    bytes[received++] = static_cast<uint8_t>(Wire.read());
  }
  return count == received && water_rig::decode(bytes, received, sample);
}

bool publishSnapshot(const water_rig::Snapshot& sample, time_t now) {
  struct tm utc;
  char timestamp[25];
  if (!gmtime_r(&now, &utc) ||
      !strftime(timestamp, sizeof(timestamp), "%Y-%m-%dT%H:%M:%SZ", &utc)) {
    return false;
  }

  char payload[320];
  return formatTelemetry(sample, timestamp, payload, sizeof(payload)) &&
         mqtt.publish(rig_config::telemetryTopic, payload, false);
}
}

void setup() {
#if defined(WATER_RIG_DIAGNOSTICS) || defined(WATER_RIG_USB_SMOKE)
  Serial.begin(115200);
#endif
  if (!rig_config::enabled) {
    report("Gateway networking disabled");
    return;
  }
  if (!rig_config::brokerHost[0] || !rig_config::brokerCa[0] ||
      !rig_config::telemetryTopic[0] || strpbrk(rig_config::telemetryTopic, "+#")) {
    report("Gateway blocked: incomplete telemetry configuration");
    return;
  }
#ifndef WATER_RIG_UCL_EDUROAM
  if (!rig_config::timeServer[0]) {
    report("Gateway blocked: select a UTC time server");
    return;
  }
#endif
  Wire.begin();
  Wire.setClock(100000);
  Wire.setTimeOut(50);
  transport.setCACert(rig_config::brokerCa);
  transport.setHandshakeTimeout(3);
  mqtt.setServer(rig_config::brokerHost, rig_config::brokerPort);
  mqtt.setSocketTimeout(3);
  if (!mqtt.setBufferSize(768)) {
    return;
  }
  snprintf(clientId, sizeof(clientId), "water-rig-%012llx",
           static_cast<unsigned long long>(ESP.getEfuseMac()));
  networkStarted = startWifi();
  if (networkStarted) {
    report("Waiting for Wi-Fi");
#ifndef WATER_RIG_UCL_EDUROAM
    configTime(0, 0, rig_config::timeServer);
#endif
  }
}

void loop() {
  delay(5);
#ifdef WATER_RIG_USB_SMOKE
  const uint32_t usbTick = millis();
  if (usbTick - lastUsbSample >= 1000) {
    lastUsbSample = usbTick;
    const auto sample = water_rig::syntheticSample(usbSequence++);
    Serial.printf("USB synthetic seq=%lu temperature=%.2f C stirring=%u RPM ph=%.2f\n",
                  static_cast<unsigned long>(sample.sequence), sample.readings[0] / 100.0,
                  unsigned(sample.readings[1]), sample.readings[2] / 100.0);
  }
#endif
  if (!networkStarted) {
    return;
  }
  if (WiFi.status() != WL_CONNECTED) {
    report("Waiting for Wi-Fi");
    return;
  }
  const time_t now = time(nullptr);
  if (now < kMinimumUtc) {
    report("Wi-Fi connected: waiting for UTC");
    return;
  }
  const uint32_t tick = millis();
  if (!mqtt.connected()) {
    if (attempted && tick - lastConnectAttempt < 5000) {
      return;
    }
    attempted = true;
    report("Wi-Fi connected: connecting to MQTT");
    if (mqtt.connect(clientId, rig_config::brokerUser, rig_config::brokerPassword)) {
      report("MQTT connected");
    } else {
      report("MQTT connection failed");
    }
    lastConnectAttempt = millis();
    return;
  }
  if (!mqtt.loop() || tick - lastPoll < 1000 || now <= lastPublishedAt) {
    return;
  }
  lastPoll = tick;
  water_rig::Snapshot sample;
  if (readSnapshot(sample) && (!published || sample.sequence != lastSequence) &&
      publishSnapshot(sample, now)) {
    lastSequence = sample.sequence;
    lastPublishedAt = now;
    published = true;
  }
}
