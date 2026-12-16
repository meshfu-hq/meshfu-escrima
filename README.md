# MeshFu Escrima

A companion container for [MeshFu](https://meshfu.com/). It drives USB LoRa sticks (MeshStick 1262 and other
CH341-based SX1262 sticks, USB ID `1a86:5512`) and offers each one to MeshFu as a Meshtastic, MeshCore or Reticulum
radio.

It is named for the Filipino martial art because it handles several sticks at once, moving fast.

## How it works

These sticks have no firmware of their own: a program on the computer drives the radio chip over raw USB. Escrima
carries those programs (meshtasticd, openHop, the LoRaHAM daemon with Reticulum). For each stick that is plugged in,
the supervisor `escrima/escrimad.py` runs the program of the role chosen for it, bound to that stick by its USB serial
number. It restarts a program that ends (with a growing pause), notices sticks plugged in or pulled out within a few
seconds, and starts a stick's program again when the stick comes back. Two programs never hold one stick: the old one
is stopped before a new one starts.

Choices, ports, keys and each program's data are kept in `/data` (`/data/escrima.json` and one folder per role and
stick).

## Running it

MeshFu runs from a `compose.yaml`. Add the `escrima` service beside the `meshfu` service, and put a token of your own
in `escrima.env`:

```
ESCRIMA_TOKEN=<a long random word>
```

```yaml
services:
  meshfu:
    # ... MeshFu's own settings ...
    env_file: [escrima.env]           # MeshFu reads ESCRIMA_TOKEN from here

  escrima:
    image: ghcr.io/meshfu-hq/meshfu-escrima:0.1
    restart: unless-stopped
    env_file: [escrima.env]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    device_cgroup_rules:
      - "c 189:* rmw"                 # raw USB devices
    volumes:
      - ./escrima:/data
      - /dev/bus/usb:/dev/bus/usb     # USB devices, also ones plugged in later
      - /run/udev:/run/udev:ro        # so a stick plugged in or pulled out is noticed
```

The container is not privileged: it reaches USB devices (character major 189) and nothing else of the machine. Its
ports answer on the compose network only, unless you publish them.

With MeshFu on the host network (`network_mode: host`, as in MeshFu's standard `compose.yaml`), MeshFu is not on the
compose network. Publish Escrima's ports on this machine only, and give MeshFu the address `http://127.0.0.1:8790`:

```yaml
  escrima:
    # ... as above ...
    ports:
      - "127.0.0.1:8790:8790"
      - "127.0.0.1:14403-14406:14403-14406"
      - "127.0.0.1:15000-15003:15000-15003"
      - "127.0.0.1:14242-14245:14242-14245"
```

Without `ESCRIMA_TOKEN` the API answers anyone who can reach it; Escrima logs a warning at start.

### Environment

| Variable | Default | Meaning |
|---|---|---|
| `ESCRIMA_TOKEN` | (none) | Bearer token for the API |
| `ESCRIMA_PORT` | `8790` | API port |
| `ESCRIMA_MESHTASTIC_PORT` | `14403` | First Meshtastic API port |
| `ESCRIMA_MESHCORE_PORT` | `15000` | First MeshCore companion port |
| `ESCRIMA_RETICULUM_PORT` | `14242` | First Reticulum (rnsd) TCP port |
| `ESCRIMA_DATA` | `/data` | Folder for choices, keys and program data |

## In MeshFu

Turn on the **USB LoRa sticks (Escrima)** plugin (MeshFu 0.99.3.4 or later). Under Plugins, USB LoRa sticks,
Companion container, check the address (`http://escrima:8790`, or `http://127.0.0.1:8790` on the host network) and
enter the token, unless MeshFu already has it from `escrima.env`.

The plugin's page lists the sticks Escrima sees. For each stick, choose a role and, for MeshCore and Reticulum, a
region; then add it as a radio. MeshFu connects to the stick's port as a Meshtastic (`tcp:`), MeshCore (`tcp:`) or
Reticulum (`rns:`) radio.

## Roles and ports

| Role | Program | Port MeshFu connects to |
|---|---|---|
| `meshtastic` | meshtasticd 2.7.26, a Meshtastic node | Meshtastic API, `14403` (the next stick `14404`, ...) |
| `meshcore` | openHop 1.1.4, a MeshCore repeater with one companion | MeshCore companion, `15000` upward |
| `reticulum` | LoRaHAM daemon 1.7.3 owns the stick; Reticulum 1.6.1 (`rnsd`) uses it as a LoRa interface | rnsd TCP server, `14242` upward |
| `none` | nothing; the stick cannot transmit | |

The API listens on `8790`. A stick keeps its port while it keeps its role.

## Regions

- **Meshtastic**: set the region in MeshFu, in the radio's settings (Region).
- **MeshCore**: MeshCore's suggested presets (`escrima/meshcore_presets.json`, the list MeshCore's config tool
  offers). Without a region a stick uses the USA preset (910.525 MHz, 62.5 kHz, SF7, CR5). A frequency outside the 433,
  868 and 902-928 MHz LoRa bands is refused before anything is written.
- **Reticulum**: RNode community settings (not an official Reticulum list), in `escrima/regions.py`:
  - `us`: United States, Canada; 915.000 MHz, 125 kHz, SF8, CR5, 14 dBm (the default)
  - `eu868`: Europe; 867.200 MHz, 125 kHz, SF8, CR5, 7 dBm

  The interface uses the RNode on-air format, so RNodes on the same settings hear the stick.

Changing a stick's role clears its region. `GET /api/regions` lists the regions for each role.

## API

HTTP on port `8790` (`ESCRIMA_PORT`), JSON in and out. With `ESCRIMA_TOKEN` set, every call except `/api/health` needs
`Authorization: Bearer <token>`.

| Call | Body | Answer |
|---|---|---|
| `GET /api/health` | | `{"ok": true, "version": "0.1.0"}` |
| `GET /api/sticks` | | `{"sticks": [...], "dark": bool, "roles": [...], "version": ...}` |
| `PUT /api/sticks/<serial>` | any of `{"role": "meshtastic\|meshcore\|reticulum\|none", "name": "...", "region": "<id>"}` | the sticks listing |
| `GET /api/sticks/<serial>/log` | | `{"lines": [...]}`, the last lines the stick's programs wrote |
| `GET /api/regions` | | `{"meshcore": [...], "reticulum": [...], ...}`, each region with `id`, `name`, `note` |
| `POST /api/dark` | `{"on": true\|false}` | the sticks listing |

Each stick in the listing has `serial`, `plugged_in`, `product`, `name`, `role`, `port`, `region`, `state`
(`running`, `starting`, `stopped`, `dark` or `error`), `restarts` and `note`.

A stick can be set while it is plugged in or once Escrima knows it; any other serial gets `404`. A region that does
not belong to the stick's role gets `400`.

## Going dark

`POST /api/dark {"on": true}` stops every program, so no stick transmits, and none starts again until dark is turned
off. The setting is kept across restarts. MeshFu sends it to Escrima when MeshFu goes dark.

## Building the image

```sh
docker build -t meshfu-escrima .
```

The image is based on Debian 13 (trixie) slim. The LoRaHAM daemon, RadioLib and the CH341 library are built from the
sources in `vendor/`; openHop and Reticulum are installed in their own Python environments at the versions pinned in
`vendor/*-constraints.txt`; meshtasticd is downloaded from the Meshtastic package repository and checked against a
pinned SHA-256 hash for each architecture.

Pushing a version tag `v*` runs `.github/workflows/image.yml`, which builds for x86-64 and 64-bit ARM and publishes
`ghcr.io/meshfu-hq/meshfu-escrima:<version>` and `:<major.minor>` (for example `0.1.0` and `0.1`).

## Licenses

Escrima's own code is GPL-3.0 only ([LICENSE](LICENSE)). The programs in the image are listed with their licenses in
[NOTICE.md](NOTICE.md); the license texts are in [LICENSES/](LICENSES/).
