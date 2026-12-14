# Inert controller and gateway

[WaterRigController](WaterRigController/WaterRigController.ino) generates synthetic readings on the Nano ESP32 at one-second intervals from boot. The loop runs independently of I²C requests, USB and the network. It uses no sensors or actuators. [WaterRigGateway](WaterRigGateway/WaterRigGateway.ino) polls snapshots as the I²C controller and publishes telemetry only. The [synthetic command demo](#synthetic-command-demo) is a separate opt-in build of both sketches. The laptop-only simulations of both paths are in the [Python dashboard](../dashboard/README.md).

[Compile](#compile) · [USB first](#usb-first) · [Wi-Fi after USB](#wi-fi-after-usb) · [Synthetic command demo](#synthetic-command-demo) · [Next bench check](#next-bench-check) · [Project overview](../README.md)

| Interface | Contract |
| --- | --- |
| I²C | 3.3 V, 100 kHz, seven-bit address `0x42`, with board-default SDA/SCL. The fitted pinout and pull-ups need to be checked on the actual boards. |
| Snapshot v1 | 18 bytes. Version byte, little-endian 32-bit sequence, three little-endian 16-bit readings, three targets in the same format, then CRC-8 (polynomial `0x07`, initial value 0). The channel order is temperature in hundredths of °C, stirring in RPM and pH in hundredths. |
| MQTT | MQTT 3.1.1 over TLS to a configured host and one exact telemetry topic. The gateway publishes at QoS 0 with retain off. The laptop subscriber requests QoS 1, so these samples still arrive at QoS 0. |
| JSON | `readings` and `targets` are documented in the [dashboard guide](../dashboard/README.md). The additional fields are `source: "synthetic-i2c"` and the controller's `sequence`. `sampled_at` is the gateway's UTC poll time. |

The gateway drops bad frames, skips the same sequence on later polls, and waits for UTC before connecting to the broker. During a connection loss it discards missed snapshots. It resumes with the current sample after reconnecting. The sequence restarts with the controller, so a gap can indicate loss and a backward jump can indicate a controller restart.

## Compile

Install the Espressif Arduino core with Nano ESP32 and DevKitC support and PubSubClient 2.8. From the repository root, use these targets for the Nano ESP32 and a classic ESP32 DevKitC respectively. Confirm the DevKitC chip variant before selecting its target.

```sh
arduino-cli compile --fqbn esp32:esp32:nano_nora --libraries firmware/libraries firmware/WaterRigController
arduino-cli compile --fqbn esp32:esp32:nano_nora --libraries firmware/libraries firmware/WaterRigGateway
arduino-cli compile --fqbn esp32:esp32:esp32 --libraries firmware/libraries firmware/WaterRigGateway
```

The gateway ships with networking disabled. For an approved read-only telemetry test, keep the settings in an ignored `firmware/WaterRigGateway/LocalConfig.h` derived from [DisabledConfig.h](WaterRigGateway/DisabledConfig.h). Confirm the broker hostname, the CA in PEM format and one exact telemetry topic. If the broker requires authentication, use publish-only access on the gateway and subscribe-only access on the laptop. Confirm that a separate device can supply compatible synthetic I²C snapshots before testing the gateway path.

The wire-format test runs on a laptop without the Arduino core.

```sh
c++ -std=c++11 -Wall -Wextra -Werror -I firmware/libraries/WaterRigSnapshot/src \
  firmware/test_snapshot.cpp -o /tmp/water-rig-snapshot-test
/tmp/water-rig-snapshot-test
```

## USB first

Build the Nano gateway with networking disabled and add `-DWATER_RIG_USB_SMOKE` to the compile flags. This test build emits one line of synthetic readings per second on USB serial at 115200 baud. It uses the sequence number to show that the stream is updating and runs without an I²C producer.

```sh
arduino-cli compile --fqbn esp32:esp32:nano_nora --libraries firmware/libraries \
  --build-property 'compiler.cpp.extra_flags=-DWATER_RIG_USB_SMOKE' firmware/WaterRigGateway
```

USB enumeration confirms the board is attached. To verify data, a serial reader needs permission to open the Nano's device node and a build that emits samples. This command only compiles.

## Wi-Fi after USB

### ENGF0001 starter mode

The [Moodle eduroam sketch](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105531) supplies the PEAP/MSCHAPv2 login used by this mode. In the ignored `LocalConfig.h`, set `enabled`, use `eduroam` as `wifiSsid`, and fill in `eapUsername` and `eapPassword` locally. This mode sends the login without verifying the eduroam authentication server, so an impersonating access point could capture the login exchange.

Compile with `WATER_RIG_WIFI_CHECK` to test Wi-Fi alone. The board reports `Wi-Fi connected` on USB serial once it has an IP address. This build needs neither a broker nor an I²C producer.

```sh
arduino-cli compile --fqbn esp32:esp32:nano_nora --libraries firmware/libraries \
  --build-property 'compiler.cpp.extra_flags=-DWATER_RIG_UCL_STARTER -DWATER_RIG_WIFI_CHECK' \
  firmware/WaterRigGateway
```

For telemetry, replace `WATER_RIG_WIFI_CHECK` with `WATER_RIG_DIAGNOSTICS` and supply `timeServer`, the broker hostname and CA, and the exact topic in the local configuration. The gateway gets UTC after joining Wi-Fi and uses broker TLS for telemetry. An attached synthetic I²C producer supplies the readings.

### Personal Wi-Fi and verified eduroam

The personal-network build uses `wifiSsid`, `wifiPassword` and `timeServer` from the local configuration. Confirm the network with the lab before testing. An enterprise build uses UCL's `eduroam` SSID and requires separate `eapIdentity`, `eapUsername`, `eapPassword` and `eapCa` values. Supply the current EAP server CA in PEM format from the official UCL profile. UCL renewed its eduroam certificate on 19 November 2026. [UCL certificate notice](https://www.ucl.ac.uk/isd/news/2026/nov/new-eduroam-public-certificate-introduced-19-november-2026)

The enterprise build uses PEAP with MSCHAPv2 and requires a literal `eduroam.ucl.ac.uk` DNS SAN as well as CA-chain and certificate-date validation. Add the linker option alongside the opt-in define so ESP-IDF's EAP hostname check installs the exact-name verifier. `WATER_RIG_DIAGNOSTICS` optionally prints Wi-Fi and MQTT state changes over serial without printing credentials.

```sh
arduino-cli compile --fqbn esp32:esp32:nano_nora --libraries firmware/libraries \
  --build-property 'compiler.cpp.extra_flags=-DWATER_RIG_UCL_EDUROAM -DWATER_RIG_DIAGNOSTICS' \
  --build-property 'compiler.c.elf.extra_flags=-Wl,--wrap=mbedtls_ssl_set_hostname' \
  firmware/WaterRigGateway
```

The stock Arduino-ESP32 3.3.5 SDK lacks certificate-date checks, so this build refuses to start eduroam on it. A compatible ESP-IDF 5.5.1 SDK rebuilt with `CONFIG_MBEDTLS_HAVE_TIME_DATE` and a trusted UTC clock before authentication are both required. A cold Nano has no configured pre-authentication time source. If either prerequisite is missing, the gateway stays offline. Ask UCL EEE IT about the teaching IoT network if eduroam cannot meet these prerequisites. [EEE network support](https://intranet.ee.ucl.ac.uk/it/networks)

Once the gateway publishes a synthetic sample to the agreed broker topic, start the laptop in [dashboard live mode](../dashboard/README.md#connect-an-mqtt-broker) and check the timestamp and sequence. The GUI remains read-only.

## Synthetic command demo

Compile both sketches with `WATER_RIG_COMMAND_DEMO` to add a two-way path. The laptop sends a target over the gateway's USB serial port, the gateway relays it over I²C, and the controller's acknowledgement and telemetry return the same way. The controller changes numbers in an integer model ([WaterRigCommand.h](libraries/WaterRigSnapshot/src/WaterRigCommand.h)). It reads no sensor and drives no pin. The gateway build requires networking disabled and refuses Wi-Fi, eduroam, diagnostic or smoke flags, so commands never reach MQTT. Without the flag, both sketches behave as described above. A default controller ignores I²C writes and the gateway reports that it does not answer the command register.

| Layer | Contract |
| --- | --- |
| I²C registers | A one-byte write selects `0x00` v1 snapshot (default), `0x01` acknowledgement or `0x02` state. Each read returns to `0x00`, so the read-only gateway is unaffected. |
| Command, 9 bytes | `0xC1`, LE u32 command sequence, channel (0 temperature, 1 stirring, 2 pH), LE u16 value in snapshot units, CRC-8. Writing it also selects the acknowledgement register. |
| Acknowledgement, 11 bytes | `0xA1`, LE u32 sequence, channel, status (1 accepted, 2 rejected), reason (1 out of range, 2 stale sequence, 3 invalid channel), LE u16 applied value, CRC-8. |
| State v2, 30 bytes | Snapshot v1 layout with version `2`, then three LE u32 command sequences that set each reported target (0 = boot default), CRC-8. |
| Controller rules | It applies one command per loop, outside the I²C callback. Sequences must increase. The demo ranges are 25–35 °C, 500–1000 RPM and pH 3–7. The gateway resumes from the sequence in the acknowledgement register, so a gateway restart cannot reuse one. |
| USB serial, 115200 baud | Laptop → `HELLO?` or `CMD <32-hex id> <channel> <value>`. Gateway → `HELLO water-rig-gateway command-demo synthetic v1`, `ACK <id> <i2c seq> <channel> accepted <value>`, `… rejected <reason>`, `… unconfirmed no_ack`, `TEL {json}` once per new controller sample, `LOG …` when controller health changes, or `ERR malformed`. |

[CommandDemo.h](WaterRigGateway/CommandDemo.h) holds the gateway relay without Arduino headers. The host test runs it against the controller register file through a fake I²C bus:

```sh
c++ -std=c++11 -Wall -Wextra -Werror -I firmware/libraries/WaterRigSnapshot/src \
  firmware/test_command.cpp -o /tmp/water-rig-command-test
/tmp/water-rig-command-test
```

The Nano controller and both Nano and classic ESP32 gateway targets compiled with Espressif core 4.0.0 and PubSubClient 2.8.0 on 14 December 2026, in default and synthetic command modes. Flashing, I²C timing and network operation remain unverified.

```sh
arduino-cli compile --fqbn esp32:esp32:nano_nora --libraries firmware/libraries \
  --build-property 'compiler.cpp.extra_flags=-DWATER_RIG_COMMAND_DEMO' firmware/WaterRigController
arduino-cli compile --fqbn esp32:esp32:esp32 --libraries firmware/libraries \
  --build-property 'compiler.cpp.extra_flags=-DWATER_RIG_COMMAND_DEMO' firmware/WaterRigGateway
```

Use `esp32:esp32:nano_nora` for the gateway if it is a second Nano ESP32. Run the laptop side with [`--demo-link two-board-sim`](../dashboard/README.md#two-board-gateway-demo) without hardware or with `--demo-link serial` for the boards.

## Next bench check

Ask the demonstrator to confirm the gateway variant and 3.3 V I²C pinout. With sensors and actuators disconnected, capture synthetic samples from the two boards on the agreed telemetry topic. Power-cycle the gateway while the controller stays powered. Save the JSON Lines log showing the sequence gap, stale indication and recovery.

For the command demo, flash both command-demo builds with nothing attached except the I²C wires, common ground and USB. Open the gateway port in a serial monitor and send `HELLO?` to confirm the identity line and `TEL` output. Close the monitor and run the dashboard with `--demo-link serial`. Request one in-range and one out-of-range target per channel. Then power-cycle each board in turn and save the log. Check that ESP32-S3 target mode answers a register-select write followed by a separate read with the selected register. The simulation assumes this and it has not been verified on hardware.
