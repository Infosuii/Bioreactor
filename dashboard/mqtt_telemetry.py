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
            LOGGER.error("Telemetry broker refused the connection (%s).", reason_code)
            return
        status, _ = client.subscribe(self.topic, qos=1)
        if status:
            LOGGER.error("Could not send the telemetry subscription (%s).", status)

    def on_subscribe(self, client, userdata, mid, reason_codes, properties):
        if any(code.is_failure for code in reason_codes):
            LOGGER.error("Broker rejected the telemetry subscription.")
        else:
            LOGGER.info("Subscribed to the rig telemetry topic.")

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
    from paho.mqtt.client import CallbackAPIVersion, Client

    subscriber = TelemetrySubscriber(dashboard, topic)
    client = Client(CallbackAPIVersion.VERSION2)
    client.tls_set(ca_certs=ca)
    if username:
        client.username_pw_set(username, password)
    client.on_connect = subscriber.on_connect
    client.on_subscribe = subscriber.on_subscribe
    client.on_message = subscriber.on_message
    client.connect_async(host, port)
    client.loop_start()
    return client
