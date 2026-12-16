# MeshFu Escrima: USB LoRa sticks (MeshStick 1262 and other CH341-based SX1262 sticks) as Meshtastic, MeshCore or
# Reticulum radios for MeshFu. A companion container: it runs beside MeshFu, owns the sticks over raw USB, and MeshFu
# reaches each stick's program over the compose network. Build:
#   docker build -t meshfu-escrima .
# Every outside piece is either in vendor/ (source, as released) or fetched at a pinned version and checked against a
# hash (meshtasticd); see NOTICE.md for what each is and its licence.

# ---- the LoRaHAM daemon and its CH341 library, built from the vendored sources
FROM debian:trixie-slim AS daemon
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake ca-certificates libusb-1.0-0-dev pkg-config \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY vendor/radiolib-72be77daf.tar.gz vendor/loraham-daemon-5da6ab7-git.tar.gz vendor/libch341-745bd06-git.tar.gz ./
COPY build/daemon.sh /usr/local/bin/build-daemon
RUN build-daemon

# ---- the container
FROM debian:trixie-slim
LABEL org.opencontainers.image.source="https://github.com/meshfu-hq/meshfu-escrima" \
      org.opencontainers.image.description="MeshFu Escrima: USB LoRa sticks as Meshtastic, MeshCore or Reticulum radios for MeshFu" \
      org.opencontainers.image.licenses="GPL-3.0-only"
ARG TARGETARCH
# meshtasticd 2.7.26.61 from the Meshtastic project's package repository, checked against these hashes
ARG MESHTASTICD_VERSION=2.7.26.61~obs54e0d8d~beta
ARG MESHTASTICD_SHA256_amd64=e4638e200c7d9e8be042209c7002c5d732f9fbfb46b9b5b62ac52da53fb9ba3e
ARG MESHTASTICD_SHA256_arm64=8a5377ffeb89d98f11f64562f519aa000a536abbf0f40ac44bc2892607855a72
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl python3 python3-venv python3-yaml libusb-1.0-0 tini \
    && A="${TARGETARCH:-amd64}" && eval "SUM=\$MESHTASTICD_SHA256_${A}" \
    && curl -fsSL -o /tmp/meshtasticd.deb "https://download.opensuse.org/repositories/network:/Meshtastic:/beta/Debian_13/${A}/meshtasticd_${MESHTASTICD_VERSION}_${A}.deb" \
    && echo "${SUM}  /tmp/meshtasticd.deb" | sha256sum -c - \
    && apt-get install -y --no-install-recommends /tmp/meshtasticd.deb && rm -f /tmp/meshtasticd.deb \
    && apt-get purge -y curl && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* /etc/meshtasticd/config.d/* \
    && meshtasticd --version >/dev/null 2>&1 || true
# openHop (MeshCore) and Reticulum, each in its own Python environment, at the versions RadioHead pins
COPY vendor/openhop-repeater-1.1.4-src.tar.gz vendor/openhop-1.1.4-constraints.txt vendor/reticulum-1.6.1-constraints.txt /tmp/v/
RUN apt-get update && apt-get install -y --no-install-recommends build-essential python3-dev libffi-dev \
    && mkdir -p /opt/escrima /tmp/v/oh && tar -xzf /tmp/v/openhop-repeater-1.1.4-src.tar.gz -C /tmp/v/oh \
    && python3 -m venv /opt/escrima/openhop && /opt/escrima/openhop/bin/pip install -q --no-cache-dir -c /tmp/v/openhop-1.1.4-constraints.txt /tmp/v/oh/src \
    && /opt/escrima/openhop/bin/python -c "import repeater, openhop_core" \
    && python3 -m venv /opt/escrima/rns && /opt/escrima/rns/bin/pip install -q --no-cache-dir -c /tmp/v/reticulum-1.6.1-constraints.txt rns==1.6.1 \
    && apt-get purge -y build-essential python3-dev libffi-dev && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* /tmp/v
COPY --from=daemon /out/bin /opt/escrima/loraham/bin
COPY vendor/loraham-rns/py /opt/escrima/loraham/py
COPY vendor/loraham-rns/LoRaDaemonInterface.py /opt/escrima/loraham/LoRaDaemonInterface.py
RUN PYTHONPATH=/opt/escrima/loraham/py /opt/escrima/rns/bin/python -c "import RNS, loraham_rns.daemon"
COPY escrima /opt/escrima/app
COPY LICENSES /usr/share/doc/meshfu-escrima/LICENSES
COPY NOTICE.md LICENSE /usr/share/doc/meshfu-escrima/
ENV ESCRIMA_DATA=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8790
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8790/api/health', timeout=4)"
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python3", "-I", "/opt/escrima/app/escrimad.py"]
