import json
import unittest

from tests.support import load_src_module


class RecordingMQTT:
    def __init__(self) -> None:
        self.published = []
        self.wills = []

    def publish(self, topic: str, payload, *, retain: bool = False, qos: int = 0) -> None:
        self.published.append((topic, payload, retain, qos))

    def will_set(self, topic: str, payload, *, retain: bool = False, qos: int = 0) -> None:
        self.wills.append((topic, payload, retain, qos))


class TestMQTT(unittest.TestCase):
    def setUp(self) -> None:
        self.mqtt_module = load_src_module(self, "mqtt.py", module_name="pico_co2_mqtt")
        self.client = RecordingMQTT()

    def test_homeassistant_discovery_payloads(self) -> None:
        device_id = "deadbeef01020304"
        base_state_topic = f"sensor/{device_id}/state"
        availability_topic = f"sensor/{device_id}/availability"

        self.mqtt_module.publish_homeassistant_discovery_messages(
            self.client, device_id, base_state_topic, availability_topic
        )

        self.assertEqual(len(self.client.published), 3)
        expected_entities = [
            (
                f"homeassistant/sensor/{device_id}_co2/config",
                f"{device_id}_co2",
                "CO² Concentration",
                "sensor.co2_concentration",
                "carbon_dioxide",
                f"{base_state_topic}/co2",
                "ppm",
                "mdi:molecule-co2",
                0,
            ),
            (
                f"homeassistant/sensor/{device_id}_temperature/config",
                f"{device_id}_temperature",
                "Temperature",
                "sensor.temperature",
                "temperature",
                f"{base_state_topic}/temperature",
                "°C",
                "mdi:thermometer",
                1,
            ),
            (
                f"homeassistant/sensor/{device_id}_humidity/config",
                f"{device_id}_humidity",
                "Relative Humidity",
                "sensor.relative_humidity",
                "humidity",
                f"{base_state_topic}/humidity",
                "%",
                "mdi:water-percent",
                0,
            ),
        ]

        for (topic, raw_payload, retain, qos), expected in zip(
            self.client.published, expected_entities
        ):
            (
                expected_topic,
                expected_unique_id,
                expected_name,
                expected_entity_id,
                expected_device_class,
                expected_state_topic,
                expected_unit,
                expected_icon,
                expected_precision,
            ) = expected
            self.assertEqual(topic, expected_topic)
            self.assertTrue(retain)
            self.assertEqual(qos, 1)

            payload = json.loads(raw_payload)
            self.assertNotIn("object_id", payload)
            self.assertEqual(payload["unique_id"], expected_unique_id)
            self.assertEqual(payload["name"], expected_name)
            self.assertEqual(payload["default_entity_id"], expected_entity_id)
            self.assertEqual(payload["device_class"], expected_device_class)
            self.assertEqual(payload["state_topic"], expected_state_topic)
            self.assertEqual(payload["availability_topic"], availability_topic)
            self.assertEqual(payload["payload_available"], "online")
            self.assertEqual(payload["payload_not_available"], "offline")
            self.assertEqual(payload["unit_of_measurement"], expected_unit)
            self.assertEqual(payload["state_class"], "measurement")
            self.assertEqual(payload["icon"], expected_icon)
            self.assertEqual(payload["suggested_display_precision"], expected_precision)
            self.assertEqual(
                payload["device"],
                {
                    "name": "CO² Sensor",
                    "identifiers": [device_id],
                    "model": "Raspberry Pi Pico 2 W with SCD41",
                    "manufacturer": "Raspberry Pi",
                },
            )

    def test_availability_helpers_and_non_retained_telemetry(self) -> None:
        availability_topic = "sensor/abc123/availability"
        self.mqtt_module.set_availability_offline_will(self.client, availability_topic)
        self.mqtt_module.publish_availability_online_message(
            self.client, availability_topic
        )
        self.mqtt_module.publish_sensor_data(
            self.client, "sensor/abc123/state", 612.34, 21.46, 48.94
        )

        self.assertEqual(
            self.client.wills,
            [(availability_topic, "offline", True, 1)],
        )
        self.assertEqual(
            self.client.published,
            [
                (availability_topic, "online", True, 1),
                ("sensor/abc123/state/co2", "612.3", False, 0),
                ("sensor/abc123/state/temperature", "21.5", False, 0),
                ("sensor/abc123/state/humidity", "48.9", False, 0),
            ],
        )
