import json


_AVAILABILITY_ONLINE_PAYLOAD = "online"
_AVAILABILITY_OFFLINE_PAYLOAD = "offline"


def publish_homeassistant_discovery_messages(
    mqtt, device_id: str, base_state_topic: str, availability_topic: str
) -> None:
    """Publish Home Assistant MQTT discovery messages for CO2, temperature, and humidity sensors."""
    device_info = {
        "name": "CO² Sensor",
        "identifiers": [device_id],
        "model": "Raspberry Pi Pico 2 W with SCD41",
        "manufacturer": "Raspberry Pi",
    }

    sensors = (
        {
            "key": "co2",
            "name": "CO² Concentration",
            "default_entity_id": "sensor.co2_concentration",
            "device_class": "carbon_dioxide",
            "unit_of_measurement": "ppm",
            "icon": "mdi:molecule-co2",
            "suggested_display_precision": 0,
        },
        {
            "key": "temperature",
            "name": "Temperature",
            "default_entity_id": "sensor.temperature",
            "device_class": "temperature",
            "unit_of_measurement": "°C",
            "icon": "mdi:thermometer",
            "suggested_display_precision": 1,
        },
        {
            "key": "humidity",
            "name": "Relative Humidity",
            "default_entity_id": "sensor.relative_humidity",
            "device_class": "humidity",
            "unit_of_measurement": "%",
            "icon": "mdi:water-percent",
            "suggested_display_precision": 0,
        },
    )

    for sensor in sensors:
        sensor_key = sensor["key"]
        mqtt.publish(
            f"homeassistant/sensor/{device_id}_{sensor_key}/config",
            json.dumps(
                {
                    "unique_id": f"{device_id}_{sensor_key}",
                    "name": sensor["name"],
                    "default_entity_id": sensor["default_entity_id"],
                    "device": device_info,
                    "device_class": sensor["device_class"],
                    "state_topic": f"{base_state_topic}/{sensor_key}",
                    "availability_topic": availability_topic,
                    "payload_available": _AVAILABILITY_ONLINE_PAYLOAD,
                    "payload_not_available": _AVAILABILITY_OFFLINE_PAYLOAD,
                    "unit_of_measurement": sensor["unit_of_measurement"],
                    "state_class": "measurement",
                    "icon": sensor["icon"],
                    "suggested_display_precision": sensor[
                        "suggested_display_precision"
                    ],
                }
            ),
            retain=True,
            qos=1,
        )


def publish_sensor_data(
    mqtt, base_state_topic: str, co2: float, temperature: float, humidity: float
) -> None:
    """Publish sensor readings to their respective MQTT topics."""
    # Publish telemetry without retain so Home Assistant never replays stale readings after a
    # reconnect
    mqtt.publish(f"{base_state_topic}/co2", str(round(co2, 1)), retain=False)
    mqtt.publish(
        f"{base_state_topic}/temperature", str(round(temperature, 1)), retain=False
    )
    mqtt.publish(
        f"{base_state_topic}/humidity", str(round(humidity, 1)), retain=False
    )


def publish_availability_online_message(mqtt, availability_topic: str) -> None:
    mqtt.publish(
        availability_topic, _AVAILABILITY_ONLINE_PAYLOAD, retain=True, qos=1
    )


def set_availability_offline_will(mqtt, availability_topic: str) -> None:
    mqtt.will_set(
        availability_topic, _AVAILABILITY_OFFLINE_PAYLOAD, retain=True, qos=1
    )
