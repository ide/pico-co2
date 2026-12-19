import binascii
from collections import namedtuple
import os
import time
import traceback

import board
import busio
import digitalio
import mdns
import microcontroller
import socketpool
import supervisor
import watchdog
import wifi

import adafruit_logging
import adafruit_minimqtt.adafruit_minimqtt as adafruit_minimqtt
import adafruit_scd4x

from logging import create_logger
from mqtt import (
    publish_availability_online_message,
    publish_homeassistant_discovery_messages,
    publish_sensor_data,
    set_availability_offline_will,
)


_MQTT_KEEP_ALIVE_S = 20
_MQTT_RECV_TIMEOUT_S = 5
# Keep the watchdog timeout above _MQTT_RECV_TIMEOUT_S; CircuitPython's raspberrypi port caps it
# at 8 s
_WATCHDOG_TIMEOUT_S = 8
_PUBLISH_INTERVAL_NS = 60 * 1_000_000_000
_CRASH_RECOVERY_DELAY_S = 10

SensorReading = namedtuple("SensorReading", ["co2", "temperature", "humidity"])


def main(logger: adafruit_logging.Logger) -> None:
    led = digitalio.DigitalInOut(board.LED)
    led.switch_to_output(value=True)

    scd4x = adafruit_scd4x.SCD4X(busio.I2C(scl=board.GP3, sda=board.GP2))
    scd4x.start_periodic_measurement()
    logger.info("Started periodic CO2 measurement")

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

    mdns_server = mdns.Server(wifi.radio)
    mdns_server.hostname = wifi.radio.hostname
    logger.info("Advertised mDNS hostname: %s", mdns_server.hostname)

    mqtt_device_id = binascii.hexlify(microcontroller.cpu.uid).decode("utf-8")
    mqtt_base_state_topic = f"sensor/{mqtt_device_id}/state"
    mqtt_availability_topic = f"sensor/{mqtt_device_id}/availability"

    # Register the will before connecting so the broker delivers "offline" availability when this
    # device disappears without a clean disconnect (loss of Wi-Fi, power, or keep-alive timeout).
    # Home Assistant uses the will to mark the sensor entities unavailable.
    logger.info("Connecting to the MQTT broker...")
    # Use a stable client ID derived from the CPU UID so that when the device reconnects after a
    # crash, the broker takes over the previous session as a normal disconnect [MQTT-3.1.4-2] rather
    # than firing the prior session's will. Without this, adafruit_minimqtt picks a new random
    # client ID each boot and the broker eventually times out the orphaned session and publishes
    # "offline" to the availability topic, overwriting the new session's "online".
    mqtt = adafruit_minimqtt.MQTT(
        broker=os.getenv("MQTT_HOSTNAME"),
        username=os.getenv("MQTT_USERNAME"),
        password=os.getenv("MQTT_PASSWORD"),
        is_ssl=False,
        keep_alive=_MQTT_KEEP_ALIVE_S,
        recv_timeout=_MQTT_RECV_TIMEOUT_S,
        socket_pool=pool,
        client_id=mqtt_device_id,
    )
    mqtt.logger = logger
    set_availability_offline_will(mqtt, mqtt_availability_topic)
    mqtt.connect()
    logger.info("Connected to the MQTT broker")

    # Announce online before publishing discovery so Home Assistant sees the retained "online"
    # payload as soon as it subscribes to the availability topic. These messages are retained so
    # Home Assistant picks them up on its next subscribe even if the device restarts while Home
    # Assistant is reconnecting.
    publish_availability_online_message(mqtt, mqtt_availability_topic)
    publish_homeassistant_discovery_messages(
        mqtt, mqtt_device_id, mqtt_base_state_topic, mqtt_availability_topic
    )
    logger.info(
        "Advertised Home Assistant MQTT discovery messages (device ID: %s)",
        mqtt_device_id,
    )

    if not supervisor.runtime.usb_connected:
        microcontroller.watchdog.timeout = _WATCHDOG_TIMEOUT_S
        microcontroller.watchdog.mode = watchdog.WatchDogMode.RESET

    logger.info("Monitoring CO2 sensor...")
    readings: list[SensorReading] = []
    # Use integer nanoseconds instead of float time.monotonic() so multi-week uptimes never lose
    # timer precision on CircuitPython's 30-bit floats
    last_publish_ns = time.monotonic_ns()
    led.value = False

    while True:
        _feed_watchdog()
        mqtt.loop()

        reading = _read_sensor(scd4x, logger)
        if reading is not None:
            readings.append(reading)
            logger.info(
                "CO2 %d ppm, %.1f°C, RH %.1f%%",
                reading.co2,
                reading.temperature,
                reading.humidity,
            )

        now_ns = time.monotonic_ns()
        if readings and now_ns - last_publish_ns >= _PUBLISH_INTERVAL_NS:
            reading_count = len(readings)
            avg_co2, avg_temperature, avg_humidity = _average_readings(readings)
            logger.info(
                "Publishing average: CO2 %.1f ppm, %.1f°C, RH %.1f%% (%d %s)",
                avg_co2,
                avg_temperature,
                avg_humidity,
                reading_count,
                "readings" if reading_count > 1 else "reading",
            )
            led.value = True
            try:
                publish_sensor_data(
                    mqtt,
                    mqtt_base_state_topic,
                    avg_co2,
                    avg_temperature,
                    avg_humidity,
                )
            finally:
                led.value = False

            last_publish_ns = now_ns
            readings.clear()


def _read_sensor(scd4x, logger: adafruit_logging.Logger):
    if not scd4x.data_ready:
        return None

    co2 = scd4x.CO2
    temperature = scd4x.temperature
    humidity = scd4x.relative_humidity
    # Skip incomplete readings: Sensirion SCD4x outputs CO2 == 0 for an invalid sample, and
    # adafruit_scd4x initializes cached properties to None before the first measurement completes
    if co2 is None or co2 <= 0 or temperature is None or humidity is None:
        logger.warning(
            "Skipping invalid SCD41 reading: CO2=%s, temperature=%s, humidity=%s",
            co2,
            temperature,
            humidity,
        )
        return None

    return SensorReading(co2, temperature, humidity)


def _average_readings(readings: list[SensorReading]) -> SensorReading:
    count = len(readings)
    return SensorReading(
        sum(reading.co2 for reading in readings) / count,
        sum(reading.temperature for reading in readings) / count,
        sum(reading.humidity for reading in readings) / count,
    )


def _feed_watchdog() -> None:
    if microcontroller.watchdog.mode == watchdog.WatchDogMode.RESET:
        microcontroller.watchdog.feed()


def _run() -> None:
    logger = create_logger()
    try:
        main(logger)
    except Exception as exception:
        logger.critical(
            "%s", "".join(traceback.format_exception(exception, limit=8))
        )
        for _ in range(_CRASH_RECOVERY_DELAY_S):
            _feed_watchdog()
            time.sleep(1)
        if supervisor.runtime.usb_connected:
            supervisor.reload()
        else:
            microcontroller.reset()


if __name__ == "__main__":
    _run()
