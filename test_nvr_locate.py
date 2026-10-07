"""An NVR whose address changes (office DHCP) -- offline.

NVR2 was .44, then .36, then .44 again; a camera took .36 meanwhile, and its 401
read as "NVR login failed" and paused NVR2 for 15 minutes. These tests pin what the
server does now on the CCTV LAN: the device at an NVR's address must have the NVR's
MAC; at startup and while running, a moved NVR is found again by its MAC and the
cameras follow it; a refusal from the wrong device is not blamed on the password; an
NVR that is not on the network is reported once, not every few seconds.

The ARP table, the port checks and the LAN sweep are faked -- nothing touches the
network, and the MACs and addresses are made up.

Run:  python test_nvr_locate.py        (exits non-zero on any failure)
"""
import io
import os
import sys
import time
import types
import contextlib

os.environ["CCTV_PREFLIGHT"] = "0"
os.environ["CCTV_PERSISTENT"] = "0"
os.environ["CCTV_LOG_EVENTS"] = "1"           # the events are part of what is tested

_fake = types.ModuleType("cv2")                 # no real video
for k, v in dict(CAP_FFMPEG=0, IMWRITE_JPEG_QUALITY=1, FONT_HERSHEY_SIMPLEX=0, LINE_AA=16).items():
    setattr(_fake, k, v)
_fake.VideoCapture = lambda *a, **k: None
sys.modules["cv2"] = _fake

import nvr_config as C   # noqa: E402
import server            # noqa: E402

MAC1, MAC2, CAMERA, PHONE = "aa-00-00-00-00-01", "aa-00-00-00-00-02", "cc-00-00-00-00-36", "dd-00-00-00-00-44"
ARP, OPEN, SWEEPS = [], set(), []
C.arp_entries = lambda: list(ARP)
C._port_open = lambda ip, port=554, timeout=0.4: ip in OPEN
C._sweep = lambda: SWEEPS.append(time.monotonic())
C._scan_subnets = lambda: ["192.168.1"]
LAN = {"on": True}
C.remote_mode = lambda: not LAN["on"]
server.remote_mode = C.remote_mode


class _Health:
    def __init__(self, up):
        self.checked, self.reachable = time.time(), up


HEALTH = {"nvr1": _Health(True), "nvr2": _Health(True)}
server.MONITOR.get = lambda k: HEALTH[k]

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    if not cond:
        FAILS.append(name)


def setup(nvr2_ip="192.168.1.36", arp=(), open_=(), nvr2_mac=MAC2):
    C.NVRS["nvr1"].update(ip="192.168.1.48", mac=MAC1, port=554)
    C.NVRS["nvr2"].update(ip=nvr2_ip, mac=nvr2_mac, port=554)
    ARP[:] = [("192.168.1.48", MAC1), *arp]
    OPEN.clear()
    OPEN.update({"192.168.1.48", *open_})
    SWEEPS.clear()
    HEALTH["nvr1"], HEALTH["nvr2"] = _Health(True), _Health(True)
    for st in server._LOCATE.values():
        st.update(at=float("-inf"), missing=False, wrong=False)
    for k in server._AUTH_PAUSED_TIL:
        server._AUTH_PAUSED_TIL[k] = 0.0


def run(fn, *a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        fn(*a)
    return out.getvalue()


# ── at startup ──────────────────────────────────────────────────────────────
def test_startup():
    setup(arp=[("192.168.1.36", CAMERA), ("192.168.1.44", MAC2)], open_={"192.168.1.36", "192.168.1.44"})
    out = run(C.resolve_nvr_ips, True)
    check("startup: NVR1 where it was -> unchanged, no search for it", "nvr1: 192.168.1.48 (unchanged)" in out, out)
    check("startup: NVR2's old address answers with a CAMERA's MAC -> not taken for NVR2",
          "192.168.1.36 now answers as ANOTHER device" in out, out)
    check("startup: NVR2 found by its MAC at its new address",
          C.NVRS["nvr2"]["ip"] == "192.168.1.44" and "nvr2: found at 192.168.1.44 (moved from 192.168.1.36)" in out, out)
    check("... and every connection now goes there (video URL, sound, playback all use endpoint())",
          C.endpoint("nvr2") == ("192.168.1.44", 554) and "@192.168.1.44:554/" in C.make_url("nvr2", 8)
          and server._audio_endpoint("nvr2") == ("192.168.1.44", 554))
    check("startup: one LAN sweep for both NVRs at most", len(SWEEPS) == 1, SWEEPS)

    setup(arp=[("192.168.1.36", CAMERA)], open_={"192.168.1.36"})
    out = run(C.resolve_nvr_ips, True)
    check("startup: NVR2 nowhere on the LAN -> said plainly, address left as configured",
          "nvr2: NOT FOUND on the local network" in out and C.NVRS["nvr2"]["ip"] == "192.168.1.36", out)

    setup(arp=[], open_=set(), nvr2_mac="")
    out = run(C.resolve_nvr_ips, True)
    check("startup: no NVR2_MAC configured -> no search, and it says why",
          "NVR2_MAC is not set" in out and not SWEEPS, out)

    setup(arp=[("192.168.1.36", MAC2)], open_={"192.168.1.36"})
    out = run(C.resolve_nvr_ips, True)
    check("startup: NVR2 still at its address (its own MAC) -> unchanged, no sweep",
          "nvr2: 192.168.1.36 (unchanged)" in out and not SWEEPS, out)


# ── while running ────────────────────────────────────────────────────────────
def test_running():
    setup(nvr2_ip="192.168.1.44", arp=[("192.168.1.44", MAC2)], open_={"192.168.1.44"})
    out = run(server.locate_nvrs_once)
    check("running: NVR2 where it should be -> nothing to do (no sweep, no event)", not SWEEPS and not out, out)

    # the router gave NVR2 a new address and .44 to somebody else
    ARP[:] = [("192.168.1.48", MAC1), ("192.168.1.44", PHONE), ("192.168.1.52", MAC2)]
    server._AUTH_PAUSED_TIL["nvr2"] = time.monotonic() + 900
    out = run(server.locate_nvrs_once)
    check("running: .44 now has another MAC -> NVR2 found by its MAC at .52, cameras follow",
          C.NVRS["nvr2"]["ip"] == "192.168.1.52" and C.endpoint("nvr2") == ("192.168.1.52", 554)
          and "[NVR2] moved: 192.168.1.44 -> 192.168.1.52" in out, out)
    check("... and a login pause from the wrong device is lifted at once", not server._nvr_auth_paused("nvr2"))
    check("running: NVR1 untouched throughout", C.NVRS["nvr1"]["ip"] == "192.168.1.48")

    # NVR2 switched off: the monitor says it is down, its MAC is nowhere
    ARP[:] = [("192.168.1.48", MAC1)]
    HEALTH["nvr2"] = _Health(False)
    server._LOCATE["nvr2"]["at"] = float("-inf")
    n = len(SWEEPS)
    out1 = run(server.locate_nvrs_once)
    out2 = run(server.locate_nvrs_once)
    check("running: NVR2 not on the network -> reported once, with what to check",
          out1.count("[NVR2] not on the network") == 1 and "check its power and cable" in out1 and not out2, out1 + out2)
    check("running: the search is limited to once a minute, not every 5 s", len(SWEEPS) == n + 1, len(SWEEPS) - n)

    # it comes back somewhere else
    ARP[:] = [("192.168.1.48", MAC1), ("192.168.1.61", MAC2)]
    server._LOCATE["nvr2"]["at"] = float("-inf")
    out = run(server.locate_nvrs_once)
    check("running: back on the network at .61 -> found and used",
          C.NVRS["nvr2"]["ip"] == "192.168.1.61" and "moved: 192.168.1.52 -> 192.168.1.61" in out, out)


def test_wrong_device_refusal():
    # a camera holds NVR2's configured address and refuses NVR2's login
    setup(arp=[("192.168.1.36", CAMERA)], open_={"192.168.1.36"})
    out = run(server._pause_nvr_auth, "nvr2")
    check("a refusal from a device that is NOT NVR2 is not blamed on the password",
          "is NOT NVR2" in out and "REJECTED THE CONFIGURED CREDENTIALS" not in out, out)
    check("... NVR2 stays paused (no more logins sent to that camera) and the search starts now",
          server._nvr_auth_paused("nvr2") and server._LOCATE["nvr2"]["wrong"]
          and server._LOCATE["nvr2"]["at"] == float("-inf"))
    # NVR2 gets .36 back (the camera moved on): only a positive MAC match counts
    ARP[:] = [("192.168.1.48", MAC1), ("192.168.1.36", MAC2)]
    out = run(server.locate_nvrs_once)
    check("NVR2 back at the same address -> pause lifted, cameras resume",
          not server._nvr_auth_paused("nvr2") and "[NVR2] back at 192.168.1.36" in out
          and not server._LOCATE["nvr2"]["wrong"], out)

    # the real NVR refusing is still the credentials' fault, and says so
    setup(arp=[("192.168.1.36", MAC2)], open_={"192.168.1.36"})
    out = run(server._pause_nvr_auth, "nvr2")
    check("the REAL NVR2 refusing -> the usual 'fix the credentials' message, paused",
          "REJECTED THE CONFIGURED CREDENTIALS" in out and server._nvr_auth_paused("nvr2")
          and not server._LOCATE["nvr2"]["wrong"], out)


def test_remote_mode():
    setup(arp=[("192.168.1.36", CAMERA)], open_={"192.168.1.36"})
    LAN["on"] = False
    try:
        HEALTH["nvr2"] = _Health(False)
        out = run(server.locate_nvrs_once)
        check("off the LAN (public IP + router ports): no sweep, nothing moved -- the router decides there",
              not SWEEPS and not out and C.NVRS["nvr2"]["ip"] == "192.168.1.36", out)
    finally:
        LAN["on"] = True


if __name__ == "__main__":
    t0 = time.time()
    for t in (test_startup, test_running, test_wrong_device_refusal, test_remote_mode):
        print(f"\n-- {t.__name__}")
        t()
    print(f"\n{'ALL PASSED' if not FAILS else f'{len(FAILS)} FAILED'}  ({time.time() - t0:.1f}s)")
    sys.exit(1 if FAILS else 0)
