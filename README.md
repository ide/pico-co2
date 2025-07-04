# Pico CO2 Monitor

A CircuitPython-based CO2 monitoring device using a Raspberry Pi Pico 2 W and Sensiron SCD41 sensor that publishes data to MQTT with Home Assistant integration.

## Features

- Real-time CO2, temperature, and humidity monitoring
- Wi-Fi
- MQTT integration with Home Assistant auto-discovery
- Automatic averaging of sensor readings (published every 60 seconds)
- mDNS hostname advertising
- Automatic restart on failure
- Optional file logging

## Hardware Requirements

- **Raspberry Pi Pico 2 W** (running CircuitPython 9.x)
- **Sensiron SCD41 CO2 sensor**
- wires for connections
- macOS computer for development

### Wiring

Connect the SCD41 sensor to the Raspberry Pi Pico 2 W:

| SCD41 pin | Pico 2 W pin |
|-----------|--------------|
| VCC       | 3.3V         |
| GND       | GND          |
| SDA       | GP2          |
| SCL       | GP3          |

## Software Requirements

### On your computer (macOS):
- `rsync` for file transfer
- `circup` for CircuitPython dependency management
- `screen` for REPL access

## Configuration

Create a `settings.toml` file in the root of your Pico's file system with the following configuration:

```toml
# Wi-Fi settings
CIRCUITPY_WIFI_SSID = "your-wifi-ssid"
CIRCUITPY_WIFI_PASSWORD = "your-wifi-password"
WIFI_HOSTNAME = "pico-co2-for-example"

# MQTT settings
MQTT_HOSTNAME = "your-mqtt-broker.local"
MQTT_USERNAME = "your-mqtt-username"
MQTT_PASSWORD = "your-mqtt-password"

# Optional logging settings
LOG_FILE = "log.txt"
LOG_LEVEL = "INFO"
```

## Usage

### Deployment

Deploy the program to your Pico. It must already have CircuitPython flashed:
```bash
# Deploy code and install dependencies only if there are none installed
./scripts/deploy

# Deploy code and install/update dependencies
./scripts/deploy -d
```

### Monitoring

Access the device's CircuitPython REPL for debugging:
```bash
./scripts/repl
```

### Home Assistant integration

The device automatically publishes MQTT discovery messages for Home Assistant. Three sensors will be automatically discovered:

- **CO² Concentration** (ppm)
- **Temperature** (°C) 
- **Relative Humidity** (%)
