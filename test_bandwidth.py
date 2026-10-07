"""Bandwidth tests -- offline (the test_quality.py harness: cv2 and the RTSP pre-flight
are stubbed, nothing connects to an NVR).

Covers the 2026-10 bandwidth settings:
  * idle release (CCTV_POOL_IDLE_S): no background stream while nobody watches; the pool
    wakes with the first viewer and lets everything go again after the idle time;
  * Original is fullscreen-only by default (CCTV_ORIGINAL_GRID): a grid tile asking for
    Original gets Standard;
  * remote viewers (Cf-Connecting-Ip / Cf-Ray, as cloudflared sends them): lower frame
    rates, and an Original picture capped at CCTV_REMOTE_ORIGINAL_MAX_W while every
    fullscreen viewer is remote -- a local fullscreen viewer still gets the source size;
  * the page: Original is not remembered, grid tiles are Standard, Original falls back
    to Standard after inactivity or when the page is hidden.

Run:  python test_bandwidth.py        (exits non-zero on any failure)
"""
import os
import re
import socket
import sys
import threading
import time

os.environ.update({"CCTV_ORIGINAL_GRID": "0", "CCTV_POOL_IDLE_S": "1.5", "CCTV_REMOTE_FPS": "2", "CCTV_REMOTE_ORIGINAL_FPS": "2",
                   "CCTV_REMOTE_ORIGINAL_MAX_W": "1280"})

import test_quality as h                              # noqa: E402  (stubs cv2, imports server)

server, S, O, check, wait, url = h.server, h.S, h.O, h.check, h.wait, h.url


class RemoteViewer(h.Viewer):
    """A browser behind the Cloudflare tunnel: the request carries cloudflared's headers."""

    def run(self):
        try:
            s = socket.create_connection(("127.0.0.1", self.port), timeout=10)
            self.sock = s
            t0 = time.monotonic()
            s.sendall((f"GET {self.path} HTTP/1.1\r\nHost: t\r\nCf-Connecting-Ip: 203.0.113.7\r\n"
                       f"Cf-Ray: 8a1b2c3d4e5f-BOM\r\n\r\n").encode())
            buf = b""
            while not self.stop:
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
                while True:
                    m = re.search(rb"--frame\r\n(.*?)\r\n\r\n", buf, re.S)
                    if not m:
                        break
                    hdr = m.group(1).decode("latin-1")
                    n = int(re.search(r"Content-Length: (\d+)", hdr).group(1))
                    if len(buf) < m.end() + n:
                        break
                    st = re.search(r"X-Frame-State: (\w+)", hdr)
                    self.parts.append((round((time.monotonic() - t0) * 1000), st.group(1) if st else None,
                                       buf[m.end():m.end() + n]))
                    buf = buf[m.end() + n:]
        except OSError:
            pass


def hot_background():
    return [s for s in S if s._bg and s._running and s.viewers == 0]


def running():
    return [w for w in S + O if w._running]


def live_bodies(v):
    return [p[2] for p in v.parts if p[1] == "live"]


def test_idle_release(port):
    time.sleep(1.0)
    check("start-up: the pool is IDLE without a viewer", server.POOL.idle())
    check("start-up: no background stream runs for nobody", not hot_background(), [s.label for s in hot_background()])
    i = h.NVR1[0]
    v = h.Viewer(port, url(i))
    check("a viewer wakes the pool", wait(lambda: not server.POOL.idle(), 3))
    check("... and its camera goes live", wait(lambda: v.first("live") is not None, 5), v.states()[:5])
    check("... and the background warms up again", wait(lambda: len(hot_background()) > 0, 6))
    v.close()
    check("the last viewer left: after the idle time every background stream is released",
          wait(lambda: server.POOL.idle() and not hot_background(), 8), [s.label for s in hot_background()])
    check("... and no worker keeps pulling", wait(lambda: not running(), 8), [w.label for w in running()])
    pool = server.system_status()["pool"]
    check("status reports the idle pool and the bandwidth settings",
          pool["idle"] is True and pool["idleReleaseS"] == 1.5 and pool["bandwidth"]["originalGrid"] is False
          and pool["bandwidth"]["remoteFps"] == 2, pool)


def test_grid_original_is_served_standard(port):
    i = h.NVR1[1]
    v = h.Viewer(port, url(i, "original"))                       # a grid tile (no prio=full)
    ok = wait(lambda: v.first("live") is not None, 6)
    check("grid tile asking for Original: served by the Standard worker", ok and S[i].viewers == 1 and O[i].viewers == 0,
          (S[i].viewers, O[i].viewers, v.states()[:4]))
    check("... with the Standard picture", ok and live_bodies(v)[0].startswith(b"jpeg-640x360"), live_bodies(v)[:1])
    v.close()
    wait(lambda: S[i].viewers == 0, 3)


def test_fullscreen_original_and_remote_cap(port):
    i = h.NVR1[2]
    r = RemoteViewer(port, url(i, "original", "prio=full"))
    ok = wait(lambda: any(b.startswith(b"jpeg-1280x") for b in live_bodies(r)), 8)
    check("remote fullscreen Original: the picture is capped at 1280 px wide", ok, live_bodies(r)[-1:])
    check("... from the Original worker", O[i].viewers == 1 and O[i].viewers_full_remote == 1)
    loc = h.Viewer(port, url(i, "original", "prio=full"))
    ok = wait(lambda: any(b.startswith(b"jpeg-1920x1080") for b in live_bodies(loc)), 8)
    check("a LOCAL fullscreen viewer joins: the source size again (1920x1080)", ok, live_bodies(loc)[-1:])
    r.close(); loc.close()
    check("both left: no fullscreen viewer counted", wait(lambda: O[i].viewers == 0 and O[i].viewers_full_remote == 0, 4),
          (O[i].viewers, O[i].viewers_full, O[i].viewers_full_remote))


def test_remote_standard_frame_rate(port):
    i = h.NVR1[3]
    loc = h.Viewer(port, url(i))
    rem = RemoteViewer(port, url(i))
    wait(lambda: loc.first("live") is not None and rem.first("live") is not None, 6)
    n0l, n0r = len(loc.parts), len(rem.parts)
    time.sleep(3.0)
    nl, nr = len(loc.parts) - n0l, len(rem.parts) - n0r
    check("remote Standard viewer: about CCTV_REMOTE_FPS (2) frames per second", 3 <= nr <= 9, nr)
    check("... a local viewer of the same camera keeps the full rate", nl >= 2 * nr, (nl, nr))
    loc.close(); rem.close()


def test_page():
    page = server.GRID_PAGE if hasattr(server, "GRID_PAGE") else open(os.path.join(os.path.dirname(__file__), "grid_page.py"), encoding="utf-8").read()
    check("page: the quality choice is not restored from localStorage", "localStorage.getItem(QKEY)" not in page)
    check("page: grid tiles always request Standard", "function cellUrl(i){ return '/stream/'+i+q; }" in page)
    check("page: Original falls back after inactivity and when the page is hidden",
          "ORIG_IDLE_MS" in page and "visibilitychange" in page)


if __name__ == "__main__":
    t0 = time.time()
    srv = server.QuietServer(("127.0.0.1", 0), server.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    server.POOL.start()
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            print(f"\n-- {name}")
            fn() if name == "test_page" else fn(port)
    srv.shutdown()
    print(f"\n{'ALL PASSED' if not h.FAILS else f'{len(h.FAILS)} FAILED: {h.FAILS}'}  ({time.time() - t0:.1f}s)")
    sys.exit(1 if h.FAILS else 0)
