import board
import busio
import digitalio
import displayio
import fourwire
import os
import time
import traceback
import binascii
import microcontroller
import supervisor
import wifi
import socketpool
import adafruit_logging
import adafruit_minimqtt.adafruit_minimqtt as MQTT
import adafruit_scd4x
import adafruit_st7789
from collections import namedtuple

from logging import create_logger
from mqtt import publish_homeassistant_discovery_messages, publish_sensor_data


SensorReading = namedtuple("SensorReading", ["co2", "temperature", "humidity"])


def main(logger: adafruit_logging.Logger) -> None:
    led = digitalio.DigitalInOut(board.LED)
    led.switch_to_output()
    led.value = True

    init_display(logger)

    logger.info("Initializing CO2 sensor...")
    scd4x = adafruit_scd4x.SCD4X(busio.I2C(scl=board.GP5, sda=board.GP4))
    scd4x.start_periodic_measurement()
    logger.info("CO2 sensor initialized and started periodic measurement")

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
    mqtt_state_topic = f"sensor/{mqtt_device_id}/state"
    publish_homeassistant_discovery_messages(mqtt, mqtt_device_id, mqtt_state_topic)
    logger.info("Advertised Home Assistant discovery messages")

    logger.info("Starting CO2 monitoring...")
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
        logger.info("CO2 %dppm, %.1fC, RH %.1f%%", co2, temperature, humidity)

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
                "Publishing average: CO2 %.1fppm, %.1fC, RH %.1f%% (%d %s)",
                avg_co2,
                avg_temperature,
                avg_humidity,
                reading_count,
                "readings" if reading_count > 1 else "reading",
            )
            led.value = True
            publish_sensor_data(
                mqtt,
                mqtt_state_topic,
                avg_co2,
                avg_temperature,
                avg_humidity,
            )
            led.value = False

            last_publish_time = current_time
            readings.clear()
            logger.info("Published sensor data to MQTT")


def init_display(logger: adafruit_logging.Logger) -> adafruit_st7789.ST7789:
    displayio.release_displays()

    logger.info("Initializing display...")
    spi = busio.SPI(clock=board.GP18, MOSI=board.GP19)
    display_bus = fourwire.FourWire(spi, command=board.GP16, chip_select=board.GP17)
    display = adafruit_st7789.ST7789(
        display_bus,
        rotation=270,
        width=320,
        height=240,
        backlight_pin=board.GP20,
    )
    display.brightness = 0.15
    return display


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
