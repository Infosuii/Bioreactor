#pragma once

// Copy to LocalConfig.h and set enabled only for an approved telemetry test.
namespace rig_config {
constexpr bool enabled = false;
constexpr char wifiSsid[] = "";
constexpr char wifiPassword[] = "";
constexpr char eapIdentity[] = "";
constexpr char eapUsername[] = "";
constexpr char eapPassword[] = "";
constexpr char eapCa[] = "";
constexpr char brokerHost[] = "";
constexpr unsigned brokerPort = 8883;
constexpr const char* brokerUser = nullptr;
constexpr const char* brokerPassword = nullptr;
constexpr char brokerCa[] = "";
constexpr char telemetryTopic[] = "";
constexpr char timeServer[] = "";
}
