"""escrimad: the USB LoRa sticks of this machine, each run as the radio its owner chose.

A MeshStick (and other CH341-based SX1262 sticks, USB 1a86:5512) has no firmware: a program on the computer drives it
over raw USB. For each stick plugged in, escrimad runs the program of the role chosen for it, bound to that stick by
its serial number, and keeps it running (again after a crash or when the stick is plugged in again):

  meshtastic   meshtasticd, a Meshtastic node; MeshFu connects to its API port (14403 upward)
  meshcore     openHop, a MeshCore repeater with one companion; MeshFu connects to the companion (15000 upward)
  reticulum    the LoRaHAM daemon owns the stick and Reticulum (rnsd) uses it as a LoRa interface; MeshFu's
               Reticulum connects to rnsd (14242 upward)
  none         nothing drives the stick: it cannot transmit

The choices, ports and keys live in /data. Dark: every program stops and none starts until dark is off again.

API (HTTP on ESCRIMA_PORT, default 8790; with ESCRIMA_TOKEN set every call but /api/health needs
"Authorization: Bearer <token>"):
  GET  /api/health                      {"ok": true, "version": ...}
  GET  /api/sticks                      {"sticks": [...], "dark": bool, "roles": [...]}
  PUT  /api/sticks/<serial>             {"role": "meshtastic|meshcore|reticulum|none", "name": "...", "region": "<id>"}
  GET  /api/sticks/<serial>/log         the last lines its program(s) wrote
  GET  /api/regions                     the regions for MeshCore and Reticulum sticks (regions.py)
  POST /api/dark                        {"on": true|false}
"""
import hmac, json, os, re, secrets, shutil, signal, subprocess, sys, threading, time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("ESCRIMA_DATA", "/data")
RUN = os.environ.get("ESCRIMA_RUN", "/run/escrima")
TOKEN = os.environ.get("ESCRIMA_TOKEN", "")
API_PORT = int(os.environ.get("ESCRIMA_PORT", "8790"))
STATE = os.path.join(DATA, "escrima.json")
STICK_IDS = {("1a86", "5512")}                 # CH341 in SPI mode: MeshStick and its relatives
ROLES = ("meshtastic", "meshcore", "reticulum", "none")
BASES = {"meshtastic": int(os.environ.get("ESCRIMA_MESHTASTIC_PORT", "14403")),
         "meshcore": int(os.environ.get("ESCRIMA_MESHCORE_PORT", "15000")),
         "reticulum": int(os.environ.get("ESCRIMA_RETICULUM_PORT", "14242"))}
SERIAL_RE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
OPENHOP_PY = "/opt/escrima/openhop/bin/python"
RNSD = "/opt/escrima/rns/bin/rnsd"
LORAHAM = "/opt/escrima/loraham"
LOCK = threading.RLock()
sys.path.insert(0, HERE)
import regions as R                                   # noqa: E402

MT_CONFIG = """# Written by escrimad; changes here are overwritten.
# MeshStick 1262: SX1262 behind a CH341 USB bridge. Pin map as shipped by Meshtastic
# (lora-usb-meshstick-1262.yaml), bound to one stick by its USB serial number.
Lora:
  Module: sx1262
  CS: 0
  IRQ: 6
  Reset: 2
  Busy: 4
  RXen: 1
  DIO2_AS_RF_SWITCH: true
  spidev: ch341
  DIO3_TCXO_VOLTAGE: true
  USB_Serialnum: {serial}
  USB_PID: 0x5512
  USB_VID: 0x1A86
  SX126X_MAX_POWER: 22
Logging:
  LogLevel: info
General:
  MaxNodes: 200
  MaxMessageQueue: 100
"""

RT_CONFIG = """# Written by escrimad; changes here are overwritten.
[reticulum]
  enable_transport = Yes
  share_instance = No
  panic_on_interface_error = No

[logging]
  loglevel = 4

[interfaces]
  # The stick, through the LoRaHAM daemon, with the region's settings (RNode community settings), RNode on-air
  # format, so RNodes on the same numbers hear it.
  [[LoRa stick]]
    type = LoRaDaemonInterface
    enabled = Yes
    band = {band}
    conf_socket = {sockets}/loraconf-rns.sock
    data_socket = {sockets}/loraf-rns.sock
    frequency = {frequency}
    bandwidth = {bandwidth}
    spreadingfactor = {spreadingfactor}
    codingrate = {codingrate}
    txpower = {txpower}
    syncword = 0x12
    crc = yes
    rnode_framing = yes
    airtime_limit_short = 33.0
    airtime_limit_long = 10.0
    state_dir = {state}
    rf_log = no

  # MeshFu's Reticulum connects here.
  [[MeshFu]]
    type = TCPServerInterface
    enabled = Yes
    listen_ip = 0.0.0.0
    listen_port = {port}
"""


def log(msg):
    print("%s escrimad: %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg), flush=True)


def load_state():
    try:
        s = json.load(open(STATE))
        if isinstance(s, dict) and isinstance(s.get("sticks"), dict):
            return s
    except (OSError, ValueError):
        pass
    return {"sticks": {}, "dark": False}


def save_state(s):
    os.makedirs(DATA, exist_ok=True)
    with open(STATE + ".new", "w") as f:
        json.dump(s, f, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(STATE + ".new", STATE)


def write_if(path, text, mode=0o640):
    try:
        if open(path).read() == text:
            return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w") as f:
        f.write(text)
    os.chmod(path + ".new", mode)
    os.replace(path + ".new", path)
    return True


def sticks_present():
    """serial -> {"usb": sysfs name, "product": ...} for every stick plugged in now"""
    out, root = {}, "/sys/bus/usb/devices"
    try:
        names = os.listdir(root)
    except OSError:
        return out

    def rd(d, f):
        try:
            return open(os.path.join(root, d, f)).read().strip()
        except OSError:
            return ""
    for d in names:
        if (rd(d, "idVendor").lower(), rd(d, "idProduct").lower()) not in STICK_IDS:
            continue
        serial = rd(d, "serial")
        if serial and SERIAL_RE.match(serial):
            out[serial] = {"usb": d, "product": rd(d, "product")}
    return out


class Proc:
    """one program: started, watched, restarted with a growing pause, its last output kept"""

    def __init__(self, name, argv, env=None, cwd=None, before=None):
        self.name, self.argv, self.env, self.cwd, self.before = name, argv, env, cwd, before
        self.p, self.lines, self.stopping = None, deque(maxlen=300), False
        self.started, self.restarts, self.pause = 0.0, 0, 5
        self.t = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.t.start()
        return self

    def _run(self):
        while not self.stopping:
            if self.before and not self.before():
                self._sleep(2)
                continue
            try:
                env = dict(os.environ, **(self.env or {}))
                self.p = subprocess.Popen(self.argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=self.cwd,
                                          text=True, errors="replace", start_new_session=True)
            except OSError as e:
                self.lines.append("could not start %s: %s" % (self.argv[0], e))
                self._sleep(30)
                continue
            self.started = time.time()
            for line in self.p.stdout:
                self.lines.append(line.rstrip()[:500])
            rc = self.p.wait()
            if self.stopping:
                break
            self.restarts += 1
            self.lines.append("-- %s ended (exit %s); starting again in %d s" % (self.name, rc, self.pause))
            self.pause = 5 if time.time() - self.started > 120 else min(60, self.pause * 2)
            self._sleep(self.pause)

    def _sleep(self, s):
        end = time.time() + s
        while time.time() < end and not self.stopping:
            time.sleep(0.5)

    def running(self):
        return self.p is not None and self.p.poll() is None

    def stop(self):
        self.stopping = True
        p = self.p
        if p and p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGTERM)
                p.wait(10)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except OSError:
                    pass
        self.t.join(12)


class Stick:
    """what runs for one stick in one role"""

    def __init__(self, serial, role, port, region=""):
        self.serial, self.role, self.port, self.procs, self.note = serial, role, port, [], ""
        self.region = R.find(role, region)

    def start(self):
        d = os.path.join(DATA, self.role, self.serial)
        os.makedirs(d, mode=0o700, exist_ok=True)
        if self.role == "meshtastic":
            write_if(os.path.join(d, "config.yaml"), MT_CONFIG.replace("{serial}", self.serial))
            os.makedirs(os.path.join(d, "fs"), exist_ok=True)
            self.procs = [Proc("meshtasticd", ["meshtasticd", "--config=" + os.path.join(d, "config.yaml"), "--fsdir=" + os.path.join(d, "fs"),
                                               "-p", str(self.port)], cwd=d).start()]
        elif self.role == "meshcore":
            http_port = 8120 + self.port - BASES["meshcore"]
            if self.region:                                  # the region's radio settings, kept beside the names
                sp = os.path.join(d, "settings.json")
                try:
                    cur = json.load(open(sp))
                except (OSError, ValueError):
                    cur = {}
                write_if(sp, json.dumps(dict(cur if isinstance(cur, dict) else {}, **self.region["settings"]), indent=1, sort_keys=True))
            p = subprocess.run([OPENHOP_PY, os.path.join(HERE, "meshcore_config.py"), d, self.serial, str(self.port), str(http_port)],
                               capture_output=True, text=True)
            if p.returncode != 0:
                self.note = "MeshCore settings could not be written: " + (p.stderr or p.stdout).strip()[-300:]
                log("%s: %s" % (self.serial, self.note))
                return
            os.makedirs(os.path.join(d, "data"), exist_ok=True)
            self.procs = [Proc("openHop", [OPENHOP_PY, "-m", "repeater.main", "--config", os.path.join(d, "config", "config.yaml")],
                               cwd=os.path.join(d, "data")).start()]
        elif self.role == "reticulum":
            sockets = os.path.join(RUN, "loraham-" + self.serial)
            os.makedirs(sockets, exist_ok=True)
            for sub in ("rns", "rns/interfaces", "state"):
                os.makedirs(os.path.join(d, sub), mode=0o700, exist_ok=True)
            rt = (self.region or R.RETICULUM[0])["settings"]
            write_if(os.path.join(d, "rns", "config"), RT_CONFIG.format(sockets=sockets, state=os.path.join(d, "state"), port=self.port, **rt))
            write_if(os.path.join(d, "rns", "interfaces", "LoRaDaemonInterface.py"), open(os.path.join(LORAHAM, "LoRaDaemonInterface.py")).read())
            ready = os.path.join(sockets, "loraconf-rns.sock")
            self.procs = [
                Proc("LoRaHAM daemon", [os.path.join(LORAHAM, "bin", "loraham_daemon"), "--radio", rt["band"], "--hw", "meshstick-1262", "--id", "rns",
                                        "--tx-mode", "managed", "--usb-serial", self.serial],
                     env={"LORAHAM_SOCKET_DIR": sockets, "LORAHAM_RUNTIME_DIR": sockets}, cwd=sockets).start(),
                Proc("rnsd", [RNSD, "--config", os.path.join(d, "rns")], env={"PYTHONPATH": os.path.join(LORAHAM, "py")}, cwd=d,
                     before=lambda: os.path.exists(ready)).start()]
        log("%s: %s started (port %s)" % (self.serial, self.role, self.port))

    def stop(self):
        for p in reversed(self.procs):
            p.stop()
        if self.procs:
            log("%s: %s stopped" % (self.serial, self.role))
        self.procs = []

    def state(self):
        if not self.procs:
            return "error" if self.note else "stopped"
        return "running" if all(p.running() for p in self.procs) else "starting"

    def lines(self):
        out = []
        for p in self.procs:
            out += ["[%s] %s" % (p.name, l) for l in p.lines]
        return out[-300:]


class Escrima:
    def __init__(self):
        self.state = load_state()
        self.running = {}                         # serial -> Stick
        self.present = {}

    def port_for(self, serial, role):
        used = {v.get("port") for s, v in self.state["sticks"].items() if s != serial and v.get("role") == role}
        cur = self.state["sticks"].get(serial, {})
        if cur.get("role") == role and cur.get("port"):
            return cur["port"]
        p = BASES[role]
        while p in used:
            p += 1
        return p

    def assign(self, serial, role, name=None, region=None):
        with LOCK:
            st = self.state["sticks"].setdefault(serial, {})
            if role is not None:
                if role != st.get("role"):
                    st.pop("region", None)               # a region belongs to a role's list
                st["role"] = role
                st["port"] = self.port_for(serial, role) if role in BASES else None
            if region is not None:
                if region and not R.find(st.get("role"), region):
                    raise ValueError("No such region for this stick's role.")
                st["region"] = region
            if name is not None:
                st["name"] = str(name)[:40]
            save_state(self.state)
            self.reconcile()

    def set_dark(self, on):
        with LOCK:
            self.state["dark"] = bool(on)
            save_state(self.state)
            self.reconcile()

    def reconcile(self):
        """make what runs match the choices, the sticks plugged in and dark"""
        with LOCK:
            self.present = sticks_present()
            want = {}
            if not self.state.get("dark"):
                for serial, st in self.state["sticks"].items():
                    if serial in self.present and st.get("role") in BASES:
                        want[serial] = (st["role"], st["port"], st.get("region") or "")
            for serial in list(self.running):
                r = self.running[serial]
                if want.get(serial) != (r.role, r.port, (r.region or {}).get("id", "")):
                    r.stop()                       # first stop, so two programs never hold one stick
                    del self.running[serial]
            for serial, (role, port, region) in want.items():
                if serial not in self.running:
                    s = Stick(serial, role, port, region)
                    self.running[serial] = s
                    s.start()

    def listing(self):
        with LOCK:
            out = []
            for serial in sorted(set(self.present) | set(self.state["sticks"])):
                st, r = self.state["sticks"].get(serial, {}), self.running.get(serial)
                role = st.get("role") or "none"
                out.append({"serial": serial, "plugged_in": serial in self.present, "product": (self.present.get(serial) or {}).get("product", ""),
                            "name": st.get("name", ""), "role": role, "port": st.get("port") if role in BASES else None,
                            "region": st.get("region", ""),
                            "state": r.state() if r else ("dark" if self.state.get("dark") and role in BASES else "stopped"),
                            "restarts": sum(p.restarts for p in r.procs) if r else 0, "note": r.note if r else ""})
            return {"sticks": out, "dark": bool(self.state.get("dark")), "roles": list(ROLES), "version": VERSION}

    def watch(self):
        while True:
            try:
                if set(sticks_present()) != set(self.present):
                    self.reconcile()
            except Exception as e:                # never let the watcher die
                log("watch: %s" % e)
            time.sleep(3)

    def stop_all(self):
        with LOCK:
            for r in self.running.values():
                r.stop()
            self.running = {}


ESC = None


class Api(BaseHTTPRequestHandler):
    server_version = "escrimad/" + VERSION

    def log_message(self, *a):
        pass

    def _send(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _authed(self):
        if not TOKEN:
            return True
        got = self.headers.get("Authorization", "")
        return hmac.compare_digest(got.encode(), ("Bearer " + TOKEN).encode())

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 65536:
            raise ValueError("too large")
        b = json.loads(self.rfile.read(n) or b"{}")
        if not isinstance(b, dict):
            raise ValueError("not an object")
        return b

    def do_GET(self):
        if self.path == "/api/health":
            return self._send(200, {"ok": True, "version": VERSION})
        if not self._authed():
            return self._send(401, {"detail": "A token is needed."})
        if self.path == "/api/sticks":
            return self._send(200, ESC.listing())
        if self.path == "/api/regions":
            return self._send(200, {"meshcore": [{k: r[k] for k in ("id", "name", "note")} for r in R.meshcore()], "meshcore_source": R.meshcore()[0]["source"],
                                    "reticulum": [{k: r[k] for k in ("id", "name", "note")} for r in R.RETICULUM], "reticulum_source": R.RETICULUM_SOURCE,
                                    "meshtastic": "Set a Meshtastic stick's region in MeshFu: the radio's settings, Region."})
        m = re.match(r"^/api/sticks/([A-Za-z0-9._-]{1,40})/log$", self.path)
        if m:
            r = ESC.running.get(m.group(1))
            return self._send(200, {"lines": r.lines() if r else []})
        self._send(404, {"detail": "Not found."})

    def do_PUT(self):
        if not self._authed():
            return self._send(401, {"detail": "A token is needed."})
        m = re.match(r"^/api/sticks/([A-Za-z0-9._-]{1,40})$", self.path)
        if not m:
            return self._send(404, {"detail": "Not found."})
        try:
            b = self._body()
        except ValueError:
            return self._send(400, {"detail": "The request is not JSON."})
        role = b.get("role")
        if role is not None and role not in ROLES:
            return self._send(400, {"detail": "role is one of %s." % ", ".join(ROLES)})
        serial = m.group(1)
        if serial not in ESC.present and serial not in ESC.state["sticks"]:
            return self._send(404, {"detail": "No stick with that serial number is plugged in."})
        try:
            ESC.assign(serial, role, b.get("name"), b.get("region"))
        except ValueError as e:
            return self._send(400, {"detail": str(e)})
        self._send(200, ESC.listing())

    def do_POST(self):
        if not self._authed():
            return self._send(401, {"detail": "A token is needed."})
        if self.path != "/api/dark":
            return self._send(404, {"detail": "Not found."})
        try:
            b = self._body()
        except ValueError:
            return self._send(400, {"detail": "The request is not JSON."})
        ESC.set_dark(bool(b.get("on")))
        self._send(200, ESC.listing())


def main():
    global ESC
    os.makedirs(RUN, exist_ok=True)
    ESC = Escrima()
    if not TOKEN:
        log("no ESCRIMA_TOKEN: the API answers anyone who can reach it (keep its port off other networks)")
    ESC.reconcile()
    threading.Thread(target=ESC.watch, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", API_PORT), Api)

    def bye(*_):
        log("stopping")
        ESC.stop_all()
        os._exit(0)
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    log("version %s, API on port %d, %d stick(s) plugged in" % (VERSION, API_PORT, len(ESC.present)))
    srv.serve_forever()


if __name__ == "__main__":
    main()
