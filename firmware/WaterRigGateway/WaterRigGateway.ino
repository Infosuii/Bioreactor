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

namespace {
WiFiClientSecure transport;
PubSubClient mqtt(transport);
char clientId[32];
uint32_t lastConnectAttempt = 0;
uint32_t lastPoll = 0;
uint32_t lastSequence = 0;
time_t lastPublishedAt = 0;
bool published = false;
bool attempted = false;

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
  if (!rig_config::enabled) {
    return;
  }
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
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(rig_config::wifiSsid, rig_config::wifiPassword);
  configTime(0, 0, rig_config::timeServer);
}

void loop() {
  delay(5);
  if (!rig_config::enabled || WiFi.status() != WL_CONNECTED) {
    return;
  }
  const time_t now = time(nullptr);
  if (now < 1704067200) {  // Wait for a usable UTC clock for TLS and telemetry.
    return;
  }
  const uint32_t tick = millis();
  if (!mqtt.connected()) {
    if (attempted && tick - lastConnectAttempt < 5000) {
      return;
    }
    attempted = true;
    mqtt.connect(clientId, rig_config::brokerUser, rig_config::brokerPassword);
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
