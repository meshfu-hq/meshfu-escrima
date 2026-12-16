"""Regional radio settings for the sticks: MeshCore's suggested presets (meshcore_presets.json, the list MeshCore's
config tool offers) and RNode community settings for Reticulum (not an official Reticulum list)."""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
# the LoRa bands the presets use; a frequency outside them is refused before anything is written
BANDS = ((433_050_000, 434_790_000), (863_000_000, 870_000_000), (902_000_000, 928_000_000))


def meshcore():
    with open(os.path.join(HERE, "meshcore_presets.json")) as fh:
        doc = json.load(fh)
    return [{"id": p["id"], "name": p["name"], "note": "%.3f MHz, %g kHz, SF%d, CR%d" % (p["frequency_mhz"], p["bandwidth_khz"], p["spreading_factor"], p["coding_rate"]),
             "settings": {"frequency_hz": int(round(p["frequency_mhz"] * 1_000_000)), "bandwidth_hz": int(round(p["bandwidth_khz"] * 1000)),
                          "spreading_factor": p["spreading_factor"], "coding_rate": p["coding_rate"]}, "source": doc["source"]}
            for p in doc["presets"]]


RETICULUM = [
    {"id": "us", "name": "United States, Canada (915 MHz)", "note": "915.000 MHz, 125 kHz, SF8, CR5, 14 dBm",
     "settings": {"band": "915", "frequency": 915_000_000, "bandwidth": 125000, "spreadingfactor": 8, "codingrate": 5, "txpower": 14}},
    {"id": "eu868", "name": "Europe 868 MHz", "note": "867.200 MHz, 125 kHz, SF8, CR5, 7 dBm; Europe limits how long a radio may transmit",
     "settings": {"band": "868", "frequency": 867_200_000, "bandwidth": 125000, "spreadingfactor": 8, "codingrate": 5, "txpower": 7}},
]
RETICULUM_SOURCE = "RNode community settings, not an official Reticulum list."


def find(role, rid):
    if not rid:
        return None
    pool = meshcore() if role == "meshcore" else RETICULUM if role == "reticulum" else []
    return next((r for r in pool if r["id"] == rid), None)


def in_band(hz):
    return any(lo <= int(hz) <= hi for lo, hi in BANDS)
