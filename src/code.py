import board
import busio
import displayio
import fourwire

import adafruit_st7789

# Release any resources currently in use for the displays
displayio.release_displays()

tft_cs = board.GP17
tft_dc = board.GP16
spi_mosi = board.GP19
spi_clk = board.GP18
spi = busio.SPI(spi_clk, spi_mosi)
backlight = board.GP20

display_bus = fourwire.FourWire(spi, command=tft_dc, chip_select=tft_cs)

display = adafruit_st7789.ST7789(
    display_bus,
    rotation=270,
    width=320,
    height=240,
    backlight_pin=backlight,
)

# Set the backlight
display.brightness = 0.8
