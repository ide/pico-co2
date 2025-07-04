from collections import namedtuple
import os
import time
import traceback
import binascii

import board
import busio
import digitalio
import mdns
import microcontroller
import socketpool
import supervisor
import wifi

import adafruit_logging
import adafruit_minimqtt.adafruit_minimqtt as MQTT
import adafruit_scd4x

from logging import create_logger
from mqtt import publish_homeassistant_discovery_messages, publish_sensor_data


SensorReading = namedtuple("SensorReading", ["co2", "temperature", "humidity"])


def main(logger: adafruit_logging.Logger) -> None:
    led = digitalio.DigitalInOut(board.LED)
    led.switch_to_output()
    led.value = True

    # Activate the CO2 sensor
    scd4x = adafruit_scd4x.SCD4X(busio.I2C(scl=board.GP3, sda=board.GP2))
    scd4x.start_periodic_measurement()
    logger.info("Started periodic CO2 measurement")

    # Connect to the Wi-Fi network
    logger.info("Connecting to the local Wi-Fi network...")
    wifi.radio.hostname = os.getenv("WIFI_HOSTNAME")
    wifi.radio.connect(
        os.getenv("CIRCUITPY_WIFI_SSID"), os.getenv("CIRCUITPY_WIFI_PASSWORD")
    )
    logger.info(
        "Connected to the local network: IP address = %s, router = %s, DNS server %s",
        wifi.radio.ipv4_address,
        wifi.radio.ipv4_gateway,
        wifi.radio.ipv4_dns,
    )
    pool = socketpool.SocketPool(wifi.radio)

    # Advertise a local hostname with mDNS for pinging the device
    mdns_server = mdns.Server(wifi.radio)
    mdns_server.hostname = wifi.radio.hostname
    logger.info("Advertised mDNS hostname: %s", mdns_server.hostname)

    # Connect to the MQTT broker
    logger.info("Connecting to the MQTT broker...")
    mqtt = MQTT.MQTT(
        broker=os.getenv("MQTT_HOSTNAME"),
        username=os.getenv("MQTT_USERNAME"),
        password=os.getenv("MQTT_PASSWORD"),
        is_ssl=False,
        socket_pool=pool,
    )
    mqtt.logger = logger
    mqtt.connect()
    logger.info("Connected to the MQTT broker")

    mqtt_device_id = binascii.hexlify(microcontroller.cpu.uid).decode("utf-8")
    mqtt_base_state_topic = f"sensor/{mqtt_device_id}/state"
    publish_homeassistant_discovery_messages(mqtt, mqtt_device_id, mqtt_base_state_topic)
    logger.info("Advertised Home Assistant MQTT discovery messages (device ID: %s)", mqtt_device_id)

    logger.info("Monitoring CO2 sensor...")
    readings: list[SensorReading] = []
    last_publish_time = time.monotonic()
    publish_interval_seconds = 60
    led.value = False

    while True:
        mqtt.loop()

        if not scd4x.data_ready:
            continue

        # Read sensor data
        co2 = scd4x.CO2
        temperature = scd4x.temperature
        humidity = scd4x.relative_humidity

        # Add reading to buffer
        readings.append(SensorReading(co2, temperature, humidity))
        logger.info("CO2 %d ppm, %.1f°C, RH %.1f%%", co2, temperature, humidity)

        # Publish to MQTT every publishing interval
        current_time = time.monotonic()
        if readings and current_time - last_publish_time >= publish_interval_seconds:
            # Average all readings since last publish
            reading_count = len(readings)
            avg_co2 = sum(reading.co2 for reading in readings) / reading_count
            avg_temperature = (
                sum(reading.temperature for reading in readings) / reading_count
            )
            avg_humidity = sum(reading.humidity for reading in readings) / reading_count

            logger.info(
                "Publishing average: CO2 %.1f ppm, %.1f°C, RH %.1f%% (%d %s)",
                avg_co2,
                avg_temperature,
                avg_humidity,
                reading_count,
                "readings" if reading_count > 1 else "reading",
            )
            led.value = True
            publish_sensor_data(
                mqtt,
                mqtt_base_state_topic,
                avg_co2,
                avg_temperature,
                avg_humidity,
            )
            led.value = False

            last_publish_time = current_time
            readings.clear()


logger = create_logger()

try:
    main(logger)
except Exception as exception:
    logger.critical("%s", "".join(traceback.format_exception(exception, limit=8)))
    time.sleep(10)
    if supervisor.runtime.usb_connected:
        supervisor.reload()
    else:
        microcontroller.reset()
