import json


def publish_homeassistant_discovery_messages(
    mqtt, device_id: str, base_state_topic: str
) -> None:
    """Publish Home Assistant MQTT discovery messages for CO2, temperature, and humidity sensors."""

    # Common device information
    device_info = {
        "name": "CO² Sensor",
        "identifiers": [device_id],
        "model": "Raspberry Pi Pico 2 W with SCD41",
        "manufacturer": "Raspberry Pi",
    }

    # CO2 sensor discovery
    mqtt.publish(
        f"homeassistant/sensor/{device_id}_co2/config",
        json.dumps(
            {
                "unique_id": f"{device_id}_co2",
                "name": "CO² Concentration",
                "object_id": "co2_concentration",
                "device": device_info,
                "device_class": "carbon_dioxide",
                "state_topic": f"{base_state_topic}/co2",
                "unit_of_measurement": "ppm",
                "state_class": "measurement",
                "icon": "mdi:molecule-co2",
                "suggested_display_precision": 0,
            }
        ),
        retain=True,
        qos=1,
    )

    # Temperature sensor discovery
    mqtt.publish(
        f"homeassistant/sensor/{device_id}_temperature/config",
        json.dumps(
            {
                "unique_id": f"{device_id}_temperature",
                "name": "Temperature",
                "object_id": "temperature",
                "device": device_info,
                "device_class": "temperature",
                "state_topic": f"{base_state_topic}/temperature",
                "unit_of_measurement": "°C",
                "state_class": "measurement",
                "icon": "mdi:thermometer",
                "suggested_display_precision": 1,
            }
        ),
        retain=True,
        qos=1,
    )

    # Humidity sensor discovery
    mqtt.publish(
        f"homeassistant/sensor/{device_id}_humidity/config",
        json.dumps(
            {
                "unique_id": f"{device_id}_humidity",
                "name": "Relative Humidity",
                "object_id": "relative_humidity",
                "device": device_info,
                "device_class": "humidity",
                "state_topic": f"{base_state_topic}/humidity",
                "unit_of_measurement": "%",
                "state_class": "measurement",
                "icon": "mdi:water-percent",
                "suggested_display_precision": 0,
            }
        ),
        retain=True,
        qos=1,
    )


def publish_sensor_data(
    mqtt, base_state_topic: str, co2: float, temperature: float, humidity: float
) -> None:
    """Publish sensor readings to their respective MQTT topics."""

    # Publish CO2 concentration in ppm
    mqtt.publish(f"{base_state_topic}/co2", str(round(co2, 1)))
    # Publish temperature in Celsius
    mqtt.publish(f"{base_state_topic}/temperature", str(round(temperature, 1)))
    # Publish relative humidity as percentage
    mqtt.publish(f"{base_state_topic}/humidity", str(round(humidity, 1)))
