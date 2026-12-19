import storage

# Allow CircuitPython to write to its flash storage. Disabled by default so USB deploys do not
# risk CIRCUITPY FAT filesystem corruption; uncomment only when debugging headless with file logs.
# https://learn.adafruit.com/circuitpython-essentials/circuitpython-storage
# storage.remount("/", readonly=False, disable_concurrent_write_protection=True)
