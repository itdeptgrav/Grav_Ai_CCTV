"""Run the REAL CCTV server (server.py) with SIMULATED cameras -- no NVR needed.

Every camera is replaced by a synthetic video source (moving person, camera name,
running clock), so you can check that the browser grid / fullscreen actually SHOWS
video when frames arrive. Nothing connects to an NVR; nothing is recorded.

Run:   .venv/bin/python simulate_cctv.py            -> http://127.0.0.1:8010/
Env:   SIM_PORT=8010        port to serve on
       SIM_DEAD=3,7         camera numbers (1-based) that act OFFLINE (to see that state)
       SIM_DROP=5           camera numbers that play ~4 s then drop (reconnect state)

If the simulated grid shows moving pictures but the real one does not, the problem
is the server's connection to the NVRs (network / .env credentials / port
forwarding), not the web page.
"""
import os
import re
import sys
import math
import time
import datetime

# ── environment BEFORE server.py is imported ───────────────────────────────
os.environ["CCTV_PORT"] = os.environ.get("SIM_PORT", "8010")
os.environ["CCTV_BIND"] = "127.0.0.1"
os.environ.setdefault("CCTV_PERSISTENT", "1")
os.environ.setdefault("CCTV_PREFLIGHT", "1")
os.environ["CCTV_ACCESS_MODE"] = "lan"
os.environ["CCTV_AUDIO"] = "0"
for k in ("CCTV_TOKEN", "CCTV_SSO_SECRET", "CCTV_SERVICE_KEY", "CCTV_CMS_API_URL"):
    os.environ[k] = ""                              # open, dev-only (localhost)
os.environ["CCTV_SETTINGS_FILE"] = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                "data", "sim-camera-settings.json")
os.environ["NVR1_HOST"], os.environ["NVR2_HOST"] = "127.0.0.11", "127.0.0.12"
for n in ("NVR1", "NVR2"):
    os.environ[f"{n}_USERNAME"], os.environ[f"{n}_PASSWORD"] = "sim", "sim"

import numpy as np                                  # noqa: E402
import cv2                                          # noqa: E402


def _nums(var):
    return {int(x) - 1 for x in os.environ.get(var, "").replace(" ", "").split(",") if x.strip().isdigit()}


DEAD, DROP = _nums("SIM_DEAD"), _nums("SIM_DROP")
_REAL_CAPTURE = cv2.VideoCapture
URL2IDX = {}                                        # (host:port, channel) -> camera index
NAMES = {}


class SimCapture:
    """Stands in for cv2.VideoCapture(rtsp_url): draws a frame per grab()."""

    def __init__(self, url, *a, **k):
        m = re.search(r"@?([\d.]+:\d+)/cam/(?:realmonitor|playback)\?channel=(\d+)(?:.*subtype=(\d))?", str(url))
        self.idx = URL2IDX.get((m.group(1), int(m.group(2)))) if m else None
        main = bool(m and m.group(3) == "0")
        self.w, self.h = (1280, 720) if main else (640, 360)
        self.t0 = time.monotonic()
        self.n = 0
        self.fps = 12.0
        self.next_t = self.t0
        self.opened = self.idx is not None and self.idx not in DEAD
        time.sleep(0.3 if self.opened else 1.0)     # RTSP open takes a moment

    def isOpened(self):
        return self.opened

    def grab(self):
        if not self.opened:
            return False
        if self.idx in DROP and time.monotonic() - self.t0 > 4:
            return False
        self.next_t += 1.0 / self.fps
        d = self.next_t - time.monotonic()
        if d > 0:
            time.sleep(d)
        self.n += 1
        return True

    def retrieve(self):
        return True, self._draw()

    def read(self):
        return (True, self._draw()) if self.grab() else (False, None)

    def get(self, prop):
        return (time.monotonic() - self.t0) * 1000.0 if prop == cv2.CAP_PROP_POS_MSEC else 0.0

    def set(self, *a):
        return False

    def release(self):
        self.opened = False

    def _draw(self):
        w, h, i = self.w, self.h, self.idx or 0
        s = w / 640.0
        t = time.monotonic() - self.t0 + i * 1.7
        img = np.zeros((h, w, 3), np.uint8)
        # room: wall + floor with perspective lines, tinted per camera
        tint = np.array([(i * 37) % 60, (i * 53) % 60, (i * 71) % 60], np.uint8)
        img[: h // 2] = np.array([70, 74, 78], np.uint8) + tint // 2
        for y in range(h // 2, h):
            v = 40 + int(50 * (y - h // 2) / (h // 2))
            img[y] = (v, v + 4, v + 8)
        for k in range(-6, 7):
            cv2.line(img, (w // 2 + int(k * 25 * s), h // 2), (w // 2 + int(k * 140 * s), h), (90, 95, 100), 1)
        cv2.rectangle(img, (int(40 * s), int(60 * s)), (int(160 * s), int(170 * s)), (120, 110, 90), -1)  # cabinet
        cv2.rectangle(img, (int(470 * s), int(150 * s)), (int(600 * s), int(230 * s)), (60, 80, 110), -1)  # desk
        # a person walking left <-> right
        x = int(w / 2 + (w * 0.38) * math.sin(t * 0.5))
        y = int(h * 0.62 + 10 * s * math.sin(t * 0.9))
        step = math.sin(t * 6)
        col = (40, 60, 180) if i % 2 else (160, 90, 40)
        cv2.ellipse(img, (x, y + int(78 * s)), (int(22 * s), int(6 * s)), 0, 0, 360, (25, 25, 25), -1)   # shadow
        cv2.line(img, (x, y + int(20 * s)), (x + int(14 * s * step), y + int(75 * s)), (30, 30, 40), int(7 * s))
        cv2.line(img, (x, y + int(20 * s)), (x - int(14 * s * step), y + int(75 * s)), (30, 30, 40), int(7 * s))
        cv2.rectangle(img, (x - int(13 * s), y - int(30 * s)), (x + int(13 * s), y + int(25 * s)), col, -1)
        cv2.line(img, (x - int(13 * s), y - int(25 * s)), (x - int(20 * s * step) - int(13 * s), y + int(15 * s)), col, int(6 * s))
        cv2.line(img, (x + int(13 * s), y - int(25 * s)), (x + int(20 * s * step) + int(13 * s), y + int(15 * s)), col, int(6 * s))
        cv2.circle(img, (x, y - int(42 * s)), int(12 * s), (150, 180, 210), -1)
        # overlay like a real DVR stamp
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        f = cv2.FONT_HERSHEY_SIMPLEX
        cv2.putText(img, now, (int(10 * s), int(24 * s)), f, 0.6 * s, (255, 255, 255), max(1, int(2 * s)), cv2.LINE_AA)
        cv2.putText(img, f"SIMULATED  {NAMES.get(i, '')}", (int(10 * s), h - int(12 * s)), f, 0.5 * s,
                    (0, 255, 255), max(1, int(s)), cv2.LINE_AA)
        cv2.putText(img, f"{w}x{h}", (w - int(95 * s), int(24 * s)), f, 0.5 * s, (200, 200, 200), 1, cv2.LINE_AA)
        return img


cv2.VideoCapture = SimCapture

import server                                       # noqa: E402
import rtsp_preflight as rp                         # noqa: E402
import nvr_config                                   # noqa: E402
from nvr_config import CAMERAS, endpoint            # noqa: E402

for _i, _c in enumerate(CAMERAS):
    _h, _p = endpoint(_c["nvr"])
    URL2IDX[(f"{_h}:{_p}", _c["channel"])] = _i
    NAMES[_i] = _c["name"]


class SimPreflight:
    """The RTSP check before opening: OK for live cameras, DEAD for SIM_DEAD ones."""

    def __init__(self, idx, alive):
        self.idx, self.alive, self.ms, self.detail = idx, alive, 40, ""
        self.realm, self.server, self.sdp = "SimNVR", "SimNVR", None

    def run(self):
        time.sleep(0.05)
        if self.idx in DEAD:
            self.detail = "no live video (simulated offline camera)"
            return rp.DEAD
        return rp.OK

    def close(self):
        pass


def _new_preflight(nvr, channel, alive, subtype=1):
    idx = next(i for i, c in enumerate(CAMERAS) if c["nvr"] == nvr and c["channel"] == channel)
    return SimPreflight(idx, alive)


class _Up:
    checked, reachable, label = time.time(), True, "NVR REACHABLE (simulated)"


server._new_preflight = _new_preflight
server.MONITOR.get = lambda nvr: _Up()
server.MONITOR.start = lambda: None
server.resolve_nvr_ips = lambda *a, **k: None
server._nvr_locator = lambda: None
server.confirm_credentials = lambda: None
server.pb.start_retention_watch = lambda: None
for _k in server.NVRS:
    server._AUTH_OK[_k] = True

if __name__ == "__main__":
    print(f"SIMULATION: {len(CAMERAS)} fake cameras"
          + (f", offline: {sorted(d + 1 for d in DEAD)}" if DEAD else "")
          + (f", dropping: {sorted(d + 1 for d in DROP)}" if DROP else "")
          + f"\nOpen http://127.0.0.1:{os.environ['CCTV_PORT']}/", flush=True)
    server.main()
