"""Stand-in for libgpiod's Python module (RadioHead, 2026-11-30, local).

loraham_rns imports gpiod and spidev at the top of its Raspberry Pi SPI driver, which a PC with a USB
stick never uses (the stick goes through the LoRaHAM daemon). This stand-in lets the package import
without those Pi libraries; any real use raises."""


def _no(*_a, **_k):
    raise RuntimeError("gpiod stand-in: the direct SPI driver is not available on this PC")


request_lines = _no
LineSettings = _no
