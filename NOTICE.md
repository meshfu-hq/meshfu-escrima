# Third-party software in MeshFu Escrima

Escrima's own code (`escrima/`, the `Dockerfile`) is licensed under the GNU General Public License,
version 3 only (`LICENSE`); `escrima/meshcore_config.py` comes from MeshFu RadioHead under the same
license. The container image also carries the programs below, each under its own license. The
license texts are in `LICENSES/`, and the image keeps a copy in `/usr/share/doc/meshfu-escrima/`.

| Program | Version | License | Upstream | In this repository |
|---|---|---|---|---|
| Debian 13 "trixie" slim (base image) | trixie-slim | Debian packages, each under its own license (`/usr/share/doc/*/copyright` in the image) | hub.docker.com/_/debian | pulled at build time |
| meshtasticd | 2.7.26.61 | GPL-3.0 | github.com/meshtastic/firmware | downloaded from the Meshtastic package repository at build time, checked against a pinned hash for each machine |
| openHop Repeater | 1.1.4 | MIT (`LICENSES/MIT-openHop-repeater.txt`) | github.com/openhop-dev/openhop_repeater | source: `vendor/openhop-repeater-1.1.4-src.tar.gz`; its libraries at the versions in `vendor/openhop-1.1.4-constraints.txt` |
| openhop_core | 1.1.3 | MIT (`LICENSES/MIT-openhop_core.txt`) | github.com/openhop-dev/openhop_core | installed from PyPI at the pinned version |
| LoRaHAM daemon | 1.7.3 (5da6ab7) | GPL-3.0 (`LICENSES/GPL-3.0.txt`) | github.com/makrohard/LoRaHAM_Daemon | source: `vendor/loraham-daemon-5da6ab7-git.tar.gz`, built in the image |
| RadioLib | 72be77d | MIT (`LICENSES/MIT-RadioLib.txt`) | github.com/jgromes/RadioLib | source: `vendor/radiolib-72be77daf.tar.gz` (built into the LoRaHAM daemon) |
| libch341-spi-userspace | 745bd06 | GPL-2.0-or-later (`LICENSES/GPL-2.0.txt`) | github.com/makrohard/libch341-spi-userspace | source: `vendor/libch341-745bd06-git.tar.gz` (built into the LoRaHAM daemon) |
| LoRaHAM Reticulum interface (loraham-rns-interface) | 0.4.2, with the local changes in `vendor/loraham-rns/local.patch` (the US 915 MHz band) | MIT (`LICENSES/MIT-loraham-rns-interface.txt`) | the LoRaHAM project (makrohard) | `vendor/loraham-rns/` |
| Reticulum (RNS) | 1.6.1 | Reticulum License (`LICENSES/Reticulum-License.txt`) | github.com/markqvist/Reticulum | installed from PyPI at the pinned version (`vendor/reticulum-1.6.1-constraints.txt`) |

The Python environments also contain the libraries those programs depend on; each library's own
license file is inside the environment, beside the library (`*.dist-info/`).

The Reticulum License allows use and redistribution with conditions of its own, among them that
the software is not used in systems designed to harm people, and not used to train AI or machine
learning systems. Read it before you redistribute the image.

The source of every GPL program built here is in `vendor/`, at the version that was built.
