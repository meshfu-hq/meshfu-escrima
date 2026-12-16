"""Writes openHop's config for one stick (from MeshFu RadioHead). Run with openHop's own Python:

    python meshcore_config.py <stick folder> <serial> <companion port> <dashboard port>

The stick folder holds config/config.yaml, config/identity.key, secrets.json (identity keys and the
dashboard passwords, made here on first use, mode 600, never printed) and optional settings.json
(names and radio values that replace the defaults below). Prints "changed" or "same".

The layout follows openHop 1.1.4: the stick is a
MeshCore node that listens and serves one companion; it forwards nothing unless "repeat" is on.
"""
import base64
import json
import os
import secrets
import sys

import yaml

DEFAULTS = {
    # names: settings.json in the stick folder (the MeshFu Escrima plugin writes it)
    "repeater_name": "MeshFu Escrima",
    "companion_name": "MeshFu Escrima",
    "owner_info": "",
    # MeshCore's "USA/Canada (Recommended)" preset; every MeshCore radio that should hear this one
    # needs the same four values
    "frequency_hz": 910525000,
    "bandwidth_hz": 62500,
    "spreading_factor": 7,
    "coding_rate": 5,
    "tx_power_dbm": 22,
    "repeat": False,           # True = forward other people's traffic (a full repeater)
    "advert_every_hours": 1,   # 0 = never advertise by itself
}


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_private(path, data):
    fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".new", path)


def new_key(taken):
    from repeater.keygen import generate_meshcore_keypair
    for _ in range(2000):
        pub, priv = generate_meshcore_keypair()
        if pub[0] not in taken:
            return priv.hex(), pub.hex()
    raise SystemExit("could not find a free identity prefix")


def main():
    folder, serial, comp_port, http_port = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    cfg_dir, data_dir = os.path.join(folder, "config"), os.path.join(folder, "data")
    for d in (cfg_dir, data_dir):
        os.makedirs(d, exist_ok=True)
    s = dict(DEFAULTS)
    s.update({k: v for k, v in load_json(os.path.join(folder, "settings.json"), {}).items() if k in DEFAULTS})
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from regions import in_band
    if not in_band(s["frequency_hz"]):
        raise SystemExit("frequency %s Hz is outside the 433, 868 and 902-928 MHz LoRa bands; nothing written" % s["frequency_hz"])
    if not 0 <= int(s["tx_power_dbm"]) <= 22:
        raise SystemExit("transmit power must be 0 to 22 dBm; nothing written")

    sec_path = os.path.join(folder, "secrets.json")
    store = load_json(sec_path, {})
    store.setdefault("secrets", {})
    store.setdefault("keys", {})
    before = json.dumps(store, sort_keys=True)
    for name in ("dashboard_admin", "dashboard_guest"):
        store["secrets"].setdefault(name, secrets.token_urlsafe(12))
    store["secrets"].setdefault("dashboard_jwt", secrets.token_hex(32))
    for name in ("server.repeater", "companion.meshfu"):
        if name not in store["keys"]:
            cls = name.split(".", 1)[0]
            taken = {bytes.fromhex(v["public"])[0] for k, v in store["keys"].items() if k.split(".", 1)[0] == cls}
            priv, pub = new_key(taken)
            store["keys"][name] = {"private": priv, "public": pub}
    if json.dumps(store, sort_keys=True) != before:
        write_private(sec_path, (json.dumps(store, indent=1, sort_keys=True) + "\n").encode())

    key_file = os.path.join(cfg_dir, "identity.key")
    want = base64.b64encode(bytes.fromhex(store["keys"]["server.repeater"]["private"]))
    try:
        have = open(key_file, "rb").read().strip()
    except OSError:
        have = b""
    if have != want:
        write_private(key_file, want)

    cfg = {
        "repeater": {
            "node_name": str(s["repeater_name"]),
            "mode": "forward" if s["repeat"] else "monitor",
            "latitude": 0.0, "longitude": 0.0,
            "owner_info": str(s["owner_info"]),
            "cache_ttl": 3600, "max_flood_hops": 64, "use_score_for_tx": False, "multi_acks": 0,
            "score_threshold": 0.3, "neighbour_link_metrics_enabled": True,
            "send_advert_interval_hours": int(s["advert_every_hours"]),
            "direct_advert_interval_hours": 0, "allow_discovery": True,
            "security": {
                "max_clients": 5,
                "admin_password": store["secrets"]["dashboard_admin"],
                "guest_password": store["secrets"]["dashboard_guest"],
                "allow_read_only": False,
                "jwt_secret": store["secrets"]["dashboard_jwt"],
                "jwt_expiry_minutes": 720,
            },
            "identity_file": key_file,
        },
        "policy": {"policy_file": "policy.yaml"},
        "metrics": {"rrd_enabled": False},
        "gps": {"enabled": False},
        "sensors": {"enabled": False, "poll_interval_seconds": 30.0, "auto_install_packages": False, "definitions": []},
        "mesh": {"unscoped_flood_allow": True, "global_flood_allow": True, "path_hash_mode": 0,
                 "loop_detect": "minimal", "default_region": None},
        "radio_type": "sx1262_ch341",
        "ch341": {"vid": 6790, "pid": 21778, "serial_number": serial},
        "radio": {"frequency": int(s["frequency_hz"]), "tx_power": int(s["tx_power_dbm"]),
                  "bandwidth": int(s["bandwidth_hz"]), "spreading_factor": int(s["spreading_factor"]),
                  "coding_rate": int(s["coding_rate"]), "preamble_length": 32, "implicit_header": False,
                  "sync_word": 0x12},
        # MeshStick wiring: CH341 pin numbers, the same as Meshtastic's lora-usb-meshstick-1262.yaml
        "sx1262": {"bus_id": 0, "cs_id": 0, "cs_pin": 0, "reset_pin": 2, "busy_pin": 4, "irq_pin": 6,
                   "txen_pin": -1, "rxen_pin": 1, "txled_pin": -1, "rxled_pin": -1, "use_dio3_tcxo": True,
                   "dio3_tcxo_voltage": 1.8, "use_dio2_rf": True, "is_waveshare": False},
        "delays": {"tx_delay_factor": 1.0, "direct_tx_delay_factor": 0.5},
        "duty_cycle": {"enforcement_enabled": False, "max_airtime_per_minute": 3600},
        "storage": {"retention": {"sqlite_cleanup_days": 31, "companion_events_days": 31}, "storage_dir": data_dir},
        "plugins": {"enabled": False},
        "mqtt_brokers": {"iata_code": "", "status_interval": 300, "owner": "", "email": "", "brokers": []},
        "glass": {"enabled": False},
        "logging": {"level": "INFO", "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s"},
        # the dashboard answers inside this container only; the companion port is the way in for MeshFu
        "http": {"enabled": True, "host": "127.0.0.1", "port": http_port, "thread_pool": 8, "thread_pool_max": 16,
                 "socket_timeout": 65, "socket_queue_size": 100},
        "web": {"cors_enabled": False, "carto_api_key": ""},
        "identities": {"room_servers": [], "companions": [{
            "name": "meshfu",
            "identity_key": store["keys"]["companion.meshfu"]["private"],
            "settings": {"node_name": str(s["companion_name"]), "tcp_port": comp_port,
                         "bind_address": "0.0.0.0", "tcp_timeout": 0},
        }]},
    }
    text = "# Written by escrimad (meshcore_config.py); changes here are overwritten.\n" + \
        yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True)
    path = os.path.join(cfg_dir, "config.yaml")
    try:
        same = open(path, encoding="utf-8").read() == text
    except OSError:
        same = False
    if not same:
        write_private(path, text.encode())
    print("same" if same else "changed")


if __name__ == "__main__":
    main()
