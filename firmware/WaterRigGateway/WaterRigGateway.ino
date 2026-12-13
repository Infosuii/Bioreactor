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

#ifdef WATER_RIG_COMMAND_DEMO
#include "CommandDemo.h"
static_assert(!rig_config::enabled, "The command demo must have networking disabled.");
#if defined(WATER_RIG_USB_SMOKE) || defined(WATER_RIG_WIFI_CHECK) || \
    defined(WATER_RIG_DIAGNOSTICS) || defined(WATER_RIG_UCL_EDUROAM) || \
    defined(WATER_RIG_UCL_STARTER)
#error "The command demo runs alone, offline, over USB serial."
#endif
#endif

#if defined(WATER_RIG_UCL_EDUROAM) && defined(WATER_RIG_UCL_STARTER)
#error "Select one eduroam mode."
#elif defined(WATER_RIG_UCL_EDUROAM)
#include "Eduroam.h"
#elif defined(WATER_RIG_UCL_STARTER)
#include <esp_eap_client.h>
#include <esp_wifi.h>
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
#if defined(WATER_RIG_DIAGNOSTICS) || defined(WATER_RIG_WIFI_CHECK)
  static const char* last = nullptr;
  const bool changed = !last || strcmp(last, state) != 0;
#ifdef WATER_RIG_WIFI_CHECK
  static uint32_t lastReportedAt = 0;
  const uint32_t now = millis();
  if (changed || now - lastReportedAt >= 3000) {
    lastReportedAt = now;
#else
  if (changed) {
#endif
    Serial.println(state);
    last = state;
  }
#endif
}

#if defined(WATER_RIG_UCL_EDUROAM) || defined(WATER_RIG_UCL_STARTER)
bool configureEnterprise() {
#ifdef WATER_RIG_UCL_EDUROAM
  return eduroam::configure(rig_config::eapIdentity, rig_config::eapUsername,
                            rig_config::eapPassword, rig_config::eapCa);
#else
  // The ENGF0001 Moodle starter uses the UCL username for both EAP identities.
  const auto* user = reinterpret_cast<const unsigned char*>(rig_config::eapUsername);
  const auto* password = reinterpret_cast<const unsigned char*>(rig_config::eapPassword);
  const size_t userLength = strlen(rig_config::eapUsername);
  return esp_eap_client_set_eap_methods(ESP_EAP_TYPE_PEAP) == ESP_OK &&
         esp_eap_client_set_ttls_phase2_method(ESP_EAP_TTLS_PHASE2_MSCHAPV2) == ESP_OK &&
         esp_eap_client_set_identity(user, userLength) == ESP_OK &&
         esp_eap_client_set_username(user, userLength) == ESP_OK &&
         esp_eap_client_set_password(password, strlen(rig_config::eapPassword)) == ESP_OK &&
         esp_wifi_sta_enterprise_enable() == ESP_OK;
#endif
}
#endif

bool startWifi() {
#if defined(WATER_RIG_UCL_EDUROAM) || defined(WATER_RIG_UCL_STARTER)
  if (strcmp(rig_config::wifiSsid, "eduroam") != 0 ||
      !rig_config::eapUsername[0] || !rig_config::eapPassword[0]) {
    report("Eduroam blocked: missing SSID or EAP credentials");
    return false;
  }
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
  if (!rig_config::eapIdentity[0] || !rig_config::eapCa[0] ||
      !eduroam::exactVerifierAvailable()) {
    report("Eduroam blocked: incomplete configuration or verifier");
    return false;
  }
#endif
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
#if defined(WATER_RIG_UCL_EDUROAM) || defined(WATER_RIG_UCL_STARTER)
  wifi_config_t station{};
  memcpy(station.sta.ssid, "eduroam", sizeof("eduroam") - 1);
  station.sta.threshold.authmode = WIFI_AUTH_WPA2_ENTERPRISE;
  if (esp_wifi_set_config(WIFI_IF_STA, &station) != ESP_OK ||
      !configureEnterprise() ||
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

#ifdef WATER_RIG_COMMAND_DEMO
class WireBus : public command_demo::Bus {
 public:
  bool write(const uint8_t* bytes, size_t size) override {
    Wire.beginTransmission(water_rig::kAddress);
    Wire.write(bytes, size);
    return Wire.endTransmission() == 0;
  }

  size_t read(uint8_t* bytes, size_t size) override {
    const size_t count = Wire.requestFrom(water_rig::kAddress, size);
    size_t received = 0;
    while (Wire.available() && received < size) {
      bytes[received++] = static_cast<uint8_t>(Wire.read());
    }
    return count == received ? received : 0;
  }

  void wait(uint32_t ms) override { delay(ms); }
};

class SerialSink : public command_demo::Sink {
 public:
  void line(const char* text) override { Serial.println(text); }
};

WireBus wireBus;
SerialSink serialSink;
command_demo::Gateway commandDemo(wireBus, serialSink);
char commandLine[command_demo::kMaxLine + 1];
size_t commandLength = 0;
bool commandOverflow = false;
uint32_t lastDemoPoll = 0;

void serviceCommandDemo() {
  while (Serial.available()) {
    const char c = static_cast<char>(Serial.read());
    if (c == '\r') {
      continue;
    }
    if (c != '\n') {
      if (commandLength < command_demo::kMaxLine) {
        commandLine[commandLength++] = c;
      } else {
        commandOverflow = true;
      }
      continue;
    }
    commandLine[commandLength] = '\0';
    if (commandOverflow) {
      serialSink.line("ERR malformed");
    } else if (commandLength) {
      commandDemo.handleLine(commandLine);
    }
    commandLength = 0;
    commandOverflow = false;
  }
  const uint32_t now = millis();
  if (now - lastDemoPoll >= 250) {
    lastDemoPoll = now;
    commandDemo.poll();
  }
}
#endif
}

void setup() {
#ifdef WATER_RIG_COMMAND_DEMO
  Serial.begin(115200);
  Wire.begin();
  Wire.setClock(100000);
  Wire.setTimeOut(50);
  commandDemo.hello();
  return;
#endif
#if defined(WATER_RIG_DIAGNOSTICS) || defined(WATER_RIG_USB_SMOKE) || defined(WATER_RIG_WIFI_CHECK)
  Serial.begin(115200);
#endif
  if (!rig_config::enabled) {
    report("Gateway networking disabled");
    return;
  }
#ifdef WATER_RIG_WIFI_CHECK
  networkStarted = startWifi();
#else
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
#endif
}

void loop() {
  delay(5);
#ifdef WATER_RIG_COMMAND_DEMO
  serviceCommandDemo();
  return;
#endif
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
#ifdef WATER_RIG_WIFI_CHECK
  report("Wi-Fi connected");
#else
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
#endif
}
