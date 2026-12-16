# MeshFu Escrima

A companion container for [MeshFu](https://meshfu.com/): it drives USB LoRa sticks (MeshStick 1262 and other
CH341-based SX1262 sticks) and offers each one to MeshFu as a Meshtastic, MeshCore or Reticulum radio.

These sticks have no firmware of their own: a program on the computer drives the radio chip over raw USB. Escrima
holds those programs (meshtasticd, openHop, the LoRaHAM daemon with Reticulum), runs the one you choose for each
stick, bound to that stick by its serial number, and keeps it running. MeshFu talks to it over the compose network;
the USB LoRa sticks plugin in MeshFu lists the sticks and sets each one's role.

| Role | Program | MeshFu connects to |
|---|---|---|
| Meshtastic | meshtasticd 2.7.26 | `escrima:14403` (the next stick 14404, ...) |
| MeshCore | openHop 1.1.4 (a MeshCore repeater with one companion) | `escrima:15000` |
| Reticulum | LoRaHAM daemon 1.7.3 + Reticulum 1.6.1 (915 MHz, 125 kHz, SF8) | `escrima:14242` |

## Running it

Add to MeshFu's `compose.yaml` (beside the `meshfu` service), with a token of your own in `escrima.env`
(`ESCRIMA_TOKEN=...`):

```yaml
  escrima:
    image: ghcr.io/meshfu-hq/meshfu-escrima:0.1
    restart: unless-stopped
    env_file: [escrima.env]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    device_cgroup_rules:
      - "c 189:* rmw"            # raw USB devices
    volumes:
      - ./escrima:/data
      - /dev/bus/usb:/dev/bus/usb
      - /run/udev:/run/udev:ro
```

Not privileged: the container reaches USB devices (major 189) and nothing else of the machine. Its ports answer on
the compose network only unless you publish them.

## API

See `escrima/escrimad.py`: `GET /api/sticks`, `PUT /api/sticks/<serial>` `{"role": ...}`, `GET
/api/sticks/<serial>/log`, `POST /api/dark` `{"on": true}` (every program stops until dark is off). With
`ESCRIMA_TOKEN` set, every call but `/api/health` needs `Authorization: Bearer <token>`.

## Licences

GPL-3.0 (`LICENSE`); the programs inside are listed with their licences in `NOTICE.md`.
