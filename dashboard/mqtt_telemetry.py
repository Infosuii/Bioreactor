"""Subscribe to the water rig's telemetry topic."""

import json
import logging


LOGGER = logging.getLogger(__name__)
MAX_PAYLOAD_BYTES = 16 * 1024


class TelemetrySubscriber:
    def __init__(self, dashboard, topic):
        if not topic or any(char in topic for char in ("+", "#", "\0")):
            raise ValueError("Provide one exact MQTT telemetry topic.")
        self.dashboard = dashboard
        self.topic = topic

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            self.dashboard.set_mqtt_status("disconnected")
            LOGGER.error("Telemetry broker refused the connection (%s).", reason_code)
            return
        self.dashboard.set_mqtt_status("subscribing")
        status, _ = client.subscribe(self.topic, qos=1)
        if status:
            self.dashboard.set_mqtt_status("subscription failed")
            LOGGER.error("Could not send the telemetry subscription (%s).", status)

    def on_subscribe(self, client, userdata, mid, reason_codes, properties):
        if not reason_codes or any(code.is_failure for code in reason_codes):
            self.dashboard.set_mqtt_status("subscription failed")
            LOGGER.error("Broker rejected the telemetry subscription.")
        else:
            self.dashboard.set_mqtt_status("subscribed")
            LOGGER.info("Subscribed to the rig telemetry topic.")

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.dashboard.set_mqtt_status("disconnected")

    def on_connect_fail(self, client, userdata):
        self.dashboard.set_mqtt_status("disconnected")

    def on_message(self, client, userdata, message):
        if message.topic != self.topic or len(message.payload) > MAX_PAYLOAD_BYTES:
            return
        try:
            payload = json.loads(message.payload)
            if not isinstance(payload, dict):
                raise ValueError("Expected an object.")
            self.dashboard.ingest(payload)
        except (ValueError, OverflowError):
            LOGGER.warning("Discarded invalid or out-of-order MQTT telemetry.")
        except OSError:
            LOGGER.exception("Could not log MQTT telemetry.")


def start_mqtt(dashboard, host, port, topic, ca, username, password):
    from paho.mqtt.client import CallbackAPIVersion, Client, MQTTv311

    subscriber = TelemetrySubscriber(dashboard, topic)
    client = Client(CallbackAPIVersion.VERSION2, protocol=MQTTv311)
    client.tls_set(ca_certs=ca)
    if username:
        client.username_pw_set(username, password)
    client.on_connect = subscriber.on_connect
    client.on_subscribe = subscriber.on_subscribe
    client.on_message = subscriber.on_message
    client.on_disconnect = subscriber.on_disconnect
    client.on_connect_fail = subscriber.on_connect_fail
    dashboard.set_mqtt_status("connecting")
    client.connect_async(host, port)
    client.loop_start()
    return client
