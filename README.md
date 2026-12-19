# Pico CO2 Monitor

A CircuitPython-based CO2 monitoring device using a Raspberry Pi Pico 2 W and Sensirion SCD41 sensor that publishes data to MQTT with Home Assistant discovery and availability tracking.

## Features

- Real-time CO2, temperature, and humidity monitoring with a Sensirion SCD41 sensor
- Wi-Fi and mDNS hostname advertising
- MQTT integration with Home Assistant discovery (`default_entity_id`) and Last Will and Testament (LWT) availability (`online`/`offline` with a 20-second keep-alive)
- Automatic averaging of sensor readings published every 60 seconds as non-retained telemetry so Home Assistant never replays stale readings after a reconnect
- Hardware watchdog (8-second timeout when running headless) and automatic restart on failure
- Optional file logging when flash storage is remounted writable in `src/boot.py`

## Hardware Requirements

- **Raspberry Pi Pico 2 W** running [CircuitPython 11](https://circuitpython.org/board/raspberry_pi_pico_2_w/)
- **Sensirion SCD41 CO2 sensor**
- Jumper wires for I2C and power connections
- USB data cable for flashing and deployment

### Wiring

Connect the SCD41 sensor to the Raspberry Pi Pico 2 W:

| SCD41 pin | Pico 2 W pin |
|-----------|--------------|
| VCC       | 3.3V         |
| GND       | GND          |
| SDA       | GP2          |
| SCL       | GP3          |

## Software Requirements

On your development computer (macOS or Linux):

- `rsync` for copying application code to `CIRCUITPY`
- `circup` for installing pinned CircuitPython libraries from `requirements.txt`
- `screen` for connecting to the CircuitPython REPL
- Python 3 and `shellcheck` for running the local test suite and script checks

## Configuration

Create a `settings.toml` file in `src/` (gitignored) or directly on the root of the `CIRCUITPY` drive:

```toml
# Wi-Fi settings
CIRCUITPY_WIFI_SSID = "your-wifi-ssid"
CIRCUITPY_WIFI_PASSWORD = "your-wifi-password"
WIFI_HOSTNAME = "pico-co2"

# MQTT settings
MQTT_HOSTNAME = "mqtt.example.com"
MQTT_USERNAME = "your-mqtt-username"
MQTT_PASSWORD = "your-mqtt-password"

# Optional file logging settings (requires uncommenting storage.remount in src/boot.py)
LOG_FILE = "log.txt"
LOG_LEVEL = "ERROR"
```

When `src/settings.toml` is absent from the repository, `./scripts/deploy` preserves the existing `settings.toml` on the Pico. When `src/settings.toml` is present, `./scripts/deploy` copies it to the Pico.

Flash writes from CircuitPython (`storage.remount` in `src/boot.py`) are disabled by default so USB deploys cannot cause concurrent FAT writes on `CIRCUITPY`. Uncomment `storage.remount(...)` in `src/boot.py` only when debugging headless with file logging.

## Usage

### Deployment

Deploy the program to your Pico after flashing CircuitPython 11:

```bash
# Deploy code and install dependencies only if /lib is missing or empty
./scripts/deploy

# Deploy code and install or update pinned dependencies from requirements.txt
./scripts/deploy -d

# Override automatic CIRCUITPY mount detection
CIRCUITPY_DEVICE_PATH=/Volumes/CIRCUITPY ./scripts/deploy
```

### Monitoring

Connect to the device's CircuitPython REPL:

```bash
./scripts/repl

# Choose a serial device explicitly
./scripts/repl /dev/tty.usbmodem101
CIRCUITPY_SERIAL_DEVICE=/dev/tty.usbmodem101 ./scripts/repl
```

### Testing

Run the unit tests and shell script checks locally:

```bash
python3 -m unittest discover -s tests -v
shellcheck scripts/deploy scripts/repl
bash -n scripts/deploy scripts/repl
```

### Home Assistant Integration

The device publishes retained MQTT discovery messages (`qos=1`) for Home Assistant and uses a retained LWT availability topic (`sensor/<device_id>/availability`) with `"online"` and `"offline"` payloads. Sensor state messages (`sensor/<device_id>/state/{co2,temperature,humidity}`) are published non-retained every 60 seconds.

The discovered entities are:

- **CO² Concentration** (`sensor.co2_concentration`, ppm)
- **Temperature** (`sensor.temperature`, °C)
- **Relative Humidity** (`sensor.relative_humidity`, %)
