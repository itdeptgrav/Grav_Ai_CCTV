"""NVR / camera configuration for the standalone CCTV server.

Host-ready: NVR credentials, hosts and ports are read from environment variables
(see .env.example), so no secrets are hardcoded. The values below are only
fallbacks. On a server that is NOT on the CCTV LAN, ACCESS_MODE=auto reaches the
NVRs through the public IP + forwarded ports.
"""
import os
import re
import time
import socket
import threading
import subprocess
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor

# Load .env (real credentials live there, never in this file). Optional dependency;
# if absent, values come from the OS environment. This runs on import so any script
# that imports nvr_config — not only server.py — picks up the .env values.
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

from netcheck import on_subnet, sanitize_url


def _env(name, default):
    v = os.getenv(name)
    return v if v not in (None, "") else default

def _envint(name, default):
    try:
        return int(os.getenv(name, ""))
    except (TypeError, ValueError):
        return default

def _envfloat(name, default):
    try:
        return float(os.getenv(name, ""))
    except (TypeError, ValueError):
        return default


# ── network settings ──────────────────────────────────────────────────
SUBNET      = _env("CCTV_SUBNET_PREFIX", "192.168.1")
CCTV_SUBNET = _env("CCTV_SUBNET_CIDR", "192.168.1.0/24")
RTSP_PORT   = _envint("CCTV_RTSP_PORT", 554)
NETWORK_CHECK_INTERVAL = 5.0
# TCP-connect timeout for the reachability check. 2 s (not 1 s) tolerates the
# latency/jitter of reaching the NVRs over the public internet, so healthy NVRs
# are not falsely flagged down. Combined with the monitor's failure hysteresis.
NETWORK_TIMEOUT        = _envfloat("CCTV_NETWORK_TIMEOUT", 2.0)

# The site's static public IP (used when the server is off the CCTV LAN).
# Real value comes from CCTV_PUBLIC_IP in .env; empty here on purpose.
PUBLIC_IP   = _env("CCTV_PUBLIC_IP", "")
# "auto" -> LAN when on-site, public IP when remote (default; correct for a
# hosted server, which is not on the CCTV LAN). "lan" / "remote" force it.
ACCESS_MODE = _env("CCTV_ACCESS_MODE", "auto")

# Per-NVR: private ip/port for on-LAN, public_port that the router forwards to
# that NVR's 554, credentials, and MAC (for on-LAN DHCP discovery). Credentials,
# MACs and the public IP are NOT hardcoded -- they come from .env (see
# .env.example). The defaults below are placeholders so no real secret is stored
# in source; the app reads the real values from the environment at runtime.
NVRS = {
    "nvr1": {
        "mac": _env("NVR1_MAC", ""),
        "ip": _env("NVR1_HOST", "192.168.1.48"),
        "port": _envint("NVR1_PORT", 554),
        "public_port": _envint("NVR1_PUBLIC_PORT", 10554),
        "user": _env("NVR1_USERNAME", ""),
        "pass": _env("NVR1_PASSWORD", ""),
    },
    "nvr2": {
        "mac": _env("NVR2_MAC", ""),
        "ip": _env("NVR2_HOST", "192.168.1.44"),
        "port": _envint("NVR2_PORT", 554),
        "public_port": _envint("NVR2_PUBLIC_PORT", 20554),
        "user": _env("NVR2_USERNAME", ""),
        "pass": _env("NVR2_PASSWORD", ""),
    },
}

CAMERAS = [
    {"name": "Floor 19 - Storage",   "nvr": "nvr2", "channel": 1},
    {"name": "NVR2 Cam 2",           "nvr": "nvr2", "channel": 2},
    {"name": "NVR2 Cam 3",           "nvr": "nvr2", "channel": 3},
    {"name": "Floor 9 - Cabin",      "nvr": "nvr2", "channel": 4},
    {"name": "NVR2 Cam 5",           "nvr": "nvr2", "channel": 5},
    {"name": "NVR2 Cam 6",           "nvr": "nvr2", "channel": 6},
    {"name": "NVR2 Cam 7",           "nvr": "nvr2", "channel": 7},
    {"name": "Floor 10 - Reception", "nvr": "nvr2", "channel": 8},
    {"name": "NVR2 Cam 9",           "nvr": "nvr2", "channel": 9},
    {"name": "NVR2 Cam 10",          "nvr": "nvr2", "channel": 10},
    {"name": "NVR2 Cam 11",          "nvr": "nvr2", "channel": 11},
    {"name": "NVR2 Cam 12",          "nvr": "nvr2", "channel": 12},
    {"name": "NVR2 Cam 13",          "nvr": "nvr2", "channel": 13},
    {"name": "NVR1 Cam 3",           "nvr": "nvr1", "channel": 3},
    {"name": "NVR1 Cam 4",           "nvr": "nvr1", "channel": 4},
    {"name": "NVR1 Cam 5",           "nvr": "nvr1", "channel": 5},
    {"name": "NVR1 Cam 6",           "nvr": "nvr1", "channel": 6},
    {"name": "NVR1 Cam 7",           "nvr": "nvr1", "channel": 7},
    {"name": "NVR1 Cam 8",           "nvr": "nvr1", "channel": 8},
    {"name": "NVR1 Cam 9",           "nvr": "nvr1", "channel": 9},
    {"name": "NVR1 Cam 10",          "nvr": "nvr1", "channel": 10},
    {"name": "NVR1 Cam 11",          "nvr": "nvr1", "channel": 11},
    {"name": "NVR1 Cam 12",          "nvr": "nvr1", "channel": 12},
    {"name": "NVR1 Cam 13",          "nvr": "nvr1", "channel": 13},
    {"name": "NVR1 Cam 14",          "nvr": "nvr1", "channel": 14},
    # Added 6 Oct 2026: cameras newly connected to NVR1 (a channel scan found channels
    # 17-23 answering; 1-2, 15-16 and 24-32 empty; NVR2 has nothing new). Appended
    # rather than inserted so every existing camera keeps its index.
    {"name": "NVR1 Cam 17",          "nvr": "nvr1", "channel": 17},
    {"name": "NVR1 Cam 18",          "nvr": "nvr1", "channel": 18},
    {"name": "NVR1 Cam 19",          "nvr": "nvr1", "channel": 19},
    {"name": "NVR1 Cam 20",          "nvr": "nvr1", "channel": 20},
    {"name": "NVR1 Cam 21",          "nvr": "nvr1", "channel": 21},
    {"name": "NVR1 Cam 22",          "nvr": "nvr1", "channel": 22},
    {"name": "NVR1 Cam 23",          "nvr": "nvr1", "channel": 23},
    # Added 8 Dec 2026: a channel scan (NVR1 + NVR2, every unmapped channel 1-32) found
    # NVR1 channels 1 and 2 newly live (both 2560x1440, production floor); every other
    # unmapped channel stays silent. Appended so existing indices do not move.
    {"name": "NVR1 Cam 1",           "nvr": "nvr1", "channel": 1},
    {"name": "NVR1 Cam 2",           "nvr": "nvr1", "channel": 2},
    # Added 8 Dec 2026: NVR1 channel 16 pointed at 192.168.1.83 (a CP-ENC-T41PL3C on the
    # LAN that no NVR recorded; ch16's old address .138 had been dead for 45+ days).
    {"name": "NVR1 Cam 16",          "nvr": "nvr1", "channel": 16},
]


def _port_open(ip, port=554, timeout=0.4):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        s.connect((ip, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def arp_entries():
    """(ip, mac) pairs the OS ARP table holds, MACs as aa-bb-cc-dd-ee-ff
    (Windows "ip  mac" lines and Linux "(ip) at mac" lines). [] if it cannot be read."""
    try:
        out = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=10).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return []
    pairs = []
    for line in out.splitlines():
        m = (re.match(r"\s*(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F-:]{17})", line)
             or re.search(r"\((\d+\.\d+\.\d+\.\d+)\) at ([0-9a-fA-F:]{17})", line))
        if m:
            pairs.append((m.group(1), m.group(2).lower().replace(":", "-")))
    return pairs


def _arp_table():
    return {mac: ip for ip, mac in arp_entries()}


def _scan_subnets():
    nets = []
    for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
        ip = info[4][0]
        if ip.startswith(("127.", "169.254.", "100.")):
            continue
        prefix = ip.rsplit(".", 1)[0]
        if prefix not in nets:
            nets.append(prefix)
    if SUBNET not in nets:
        nets.append(SUBNET)
    return nets


def remote_mode():
    if ACCESS_MODE == "remote":
        return True
    if ACCESS_MODE == "lan":
        return False
    return not on_subnet(CCTV_SUBNET)      # "auto"


def resolve_nvr_ips(verbose=True):
    """On the CCTV LAN, locate each NVR by MAC (DHCP-safe). Off the LAN (a hosted
    server), use the public IP + forwarded ports and just report reachability."""
    missing = [k.upper() + "_USERNAME" for k, n in NVRS.items() if not n["user"]]
    if verbose and missing:
        print(f"ERROR: {', '.join(missing)} not set (no .env?) -- the NVRs will refuse the login, "
              f"so no camera video. Copy .env.example to .env and fill in the NVR accounts.")
    if remote_mode():
        if verbose:
            print(f"Remote mode: using public IP {PUBLIC_IP or '(NOT SET)'} + forwarded ports.")
        if verbose and not PUBLIC_IP:
            # Without it every camera is "NVR unreachable": the page loads, no video.
            print("ERROR: this server is not on the CCTV LAN and CCTV_PUBLIC_IP is empty -- no camera "
                  "can be reached. Copy .env.example to .env and set CCTV_PUBLIC_IP, the NVR "
                  "usernames/passwords (and CCTV_TOKEN), or run it on the office LAN.")
        for key in NVRS:
            host, port = endpoint(key)
            # Over the internet one quick knock can miss (a Wi-Fi stall, a busy NVR)
            # and print a false "NOT reachable": as patient as the running monitor.
            ok = any(_port_open(host, port, NETWORK_TIMEOUT) for _ in range(2))
            if verbose:
                print(f"  {key}: {host}:{port} -> {'reachable' if ok else 'NOT reachable'}")
        return

    swept = False
    for key, n in NVRS.items():
        old = n["ip"]
        answers = _port_open(old, n["port"], NETWORK_TIMEOUT)
        if answers and is_nvr_at(key, old):
            if verbose:
                print(f"{key}: {old} (unchanged)")
            continue
        if not _mac(key):
            if verbose:
                print(f"{key}: {old} does not answer, and {key.upper()}_MAC is not set to look for it")
            continue
        if verbose and answers:
            print(f"{key}: {old} now answers as ANOTHER device (a different MAC) -- looking for {key} by its MAC")
        if verbose and not swept:
            print(f"scanning {', '.join(net + '.x' for net in _scan_subnets())} ...")
        moved = relocate(key, sweep=not swept)
        swept = True
        if moved:
            if verbose:
                print(f"{key}: found at {moved[1]}" + (f" (moved from {old})" if moved[1] != old else ""))
        elif verbose:
            print(f"{key}: NOT FOUND on the local network -- powered off, unplugged or restarting?")


# ── an NVR that moves (on the CCTV LAN) ─────────────────────────────────
# The NVRs take their address from the office router (DHCP), and it changes: NVR2
# was .44, then .36, then .44 again, and a camera took .36 meanwhile -- whose 401
# read as "NVR login failed". So "something answers on 554 at the old address" is
# not proof: the device's MAC is (when NVRx_MAC is set).
_SWEEP_LOCK = threading.Lock()


def _mac(key):
    return str(NVRS[key].get("mac") or "").lower().replace(":", "-")


def is_nvr_at(key, ip, arp=None, strict=False):
    """Is the device at `ip` this NVR? By MAC when one is configured: an address the
    router has since given to another device is NOT the NVR, whatever answers there.
    No MAC configured -> trust the port check. No ARP entry for `ip` (cannot tell) ->
    trusted too, unless `strict` (then only a positive MAC match counts).
    `arp`: (ip, mac) pairs already read, to read the table once for several NVRs."""
    want = _mac(key)
    if not want:
        return True
    have = dict(arp if arp is not None else arp_entries()).get(ip)
    return have == want or (have is None and not strict)


def _sweep():
    """Touch every address of the local /24s (TCP 554, short timeout) so the ARP
    table holds every live device, then give late replies a moment to land."""
    nets = _scan_subnets()
    targets = [f"{net}.{i}" for net in nets for i in range(1, 255)]
    with ThreadPoolExecutor(max_workers=128) as pool:
        list(pool.map(_port_open, targets))
    time.sleep(1.0)


def relocate(key, sweep=True):
    """On the LAN, look for this NVR by its MAC and point NVRS[key]["ip"] there.
    -> (old_ip, new_ip) when found (equal if it had not moved); None when its MAC is
    not on the network (powered off, unplugged, restarting) or no MAC is configured.
    Every connection reads the address through endpoint(), so the next one goes there."""
    want = _mac(key)
    if not want:
        return None
    if sweep:
        with _SWEEP_LOCK:
            _sweep()
    found = _arp_table().get(want)
    if not found:
        return None
    old = NVRS[key]["ip"]
    NVRS[key]["ip"] = found
    return old, found


def endpoint(nvr_key):
    """(host, port) to reach this NVR now — private on LAN, public when remote."""
    n = NVRS[nvr_key]
    if remote_mode():
        return PUBLIC_IP, n.get("public_port", n["port"])
    return n["ip"], n["port"]


def make_url(nvr_key, ch, subtype=1):
    n = NVRS[nvr_key]
    host, port = endpoint(nvr_key)
    user = quote(str(n["user"]), safe="")
    pw = quote(str(n["pass"]), safe="")
    return (f"rtsp://{user}:{pw}@{host}:{port}"
            f"/cam/realmonitor?channel={ch}&subtype={subtype}")


def safe_url(nvr_key, ch, subtype=1):
    return sanitize_url(make_url(nvr_key, ch, subtype))
