"""Stand-in for the spidev module (RadioHead, 2026-11-30, local). See gpiod/__init__.py."""


class SpiDev:
    def __init__(self, *_a, **_k):
        raise RuntimeError("spidev stand-in: the direct SPI driver is not available on this PC")
