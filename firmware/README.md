# Inert controller and gateway

[WaterRigController](WaterRigController/WaterRigController.ino) generates synthetic readings on the Nano ESP32 at one-second intervals from boot. The loop runs independently of I²C requests, USB and the network. It uses no sensors or actuators. [WaterRigGateway](WaterRigGateway/WaterRigGateway.ino) polls snapshots as the I²C controller and publishes telemetry only. The mock command path is in the [Python dashboard](../dashboard/README.md).

| Interface | Contract |
| --- | --- |
| I²C | 3.3 V, 100 kHz, seven-bit address `0x42`, with board-default SDA/SCL. The fitted pinout and pull-ups need to be checked on the actual boards. |
| Snapshot v1 | 18 bytes. Version byte, little-endian 32-bit sequence, three little-endian 16-bit readings, three targets in the same format, then CRC-8 (polynomial `0x07`, initial value 0). The channel order is temperature in hundredths of °C, stirring in RPM and pH in hundredths. |
| MQTT | MQTT 3.1.1 over TLS to a configured host and one exact telemetry topic. The gateway publishes at QoS 0 with retain off. The laptop subscriber requests QoS 1, so these samples still arrive at QoS 0. |
| JSON | `readings` and `targets` are documented in the [dashboard guide](../dashboard/README.md). The additional fields are `source: "synthetic-i2c"` and the controller's `sequence`. `sampled_at` is the gateway's UTC poll time. |

The gateway drops bad frames, skips the same sequence on later polls, and waits for UTC sync before connecting. During a connection loss it discards missed snapshots. It resumes with the current sample after reconnecting. The sequence restarts with the Nano, so a gap can indicate loss and a backward jump can indicate a Nano restart.

## Compile

Install the Espressif Arduino core with Nano ESP32 and DevKitC support and PubSubClient 2.8. From the repository root, use these targets for the Nano ESP32 and a classic ESP32 DevKitC respectively. Confirm the DevKitC chip variant before selecting its target.

```sh
arduino-cli compile --fqbn esp32:esp32:nano_nora --libraries firmware/libraries firmware/WaterRigController
arduino-cli compile --fqbn esp32:esp32:esp32 --libraries firmware/libraries firmware/WaterRigGateway
```

The gateway ships with networking disabled. For an approved read-only telemetry test, keep the broker details in an ignored `firmware/WaterRigGateway/LocalConfig.h` derived from [DisabledConfig.h](WaterRigGateway/DisabledConfig.h). The gateway needs a compatible Wi-Fi network, a UTC time server, a trusted broker CA in PEM format and separate publish-only and subscribe-only credentials for the gateway and laptop if the broker uses authentication.

The wire-format test runs on a laptop without the Arduino core.

```sh
c++ -std=c++11 -Wall -Wextra -Werror -I firmware/libraries/WaterRigSnapshot/src \
  firmware/test_snapshot.cpp -o /tmp/water-rig-snapshot-test
/tmp/water-rig-snapshot-test
```

## Next bench check

Ask the demonstrator to confirm the fitted DevKitC variant and 3.3 V I²C pinout. With sensors and actuators disconnected, capture a sequence of synthetic samples from the two boards on the agreed telemetry topic. Power-cycle the gateway while the Nano stays powered. Save the JSON Lines log showing the sequence gap, stale indication and recovery. Use that run to verify the independent controller and the read-only connection.
