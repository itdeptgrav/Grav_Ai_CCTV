"""Who refused the login? -- offline.

7 Oct 2026: tiles said "NVR login failed" for NVR2, but the refusal (a real RTSP 401)
came from a CAMERA: the office router still sent NVR2's port to an address the camera
then held ("Surveillance Server"), while NVR2 had moved. The credentials were fine.

Pinned here, with two fake NVRs on 127.0.0.1 speaking real RTSP digest auth:
  - the pre-flight records who sent the login challenge (realm, Server header);
  - an ACCEPTED login teaches the server how the NVR names itself, saved across restarts;
  - a 401 from a device that names itself differently is reported as a WRONG DEVICE --
    not "fix the credentials" -- and no more logins are sent to it;
  - the server re-checks WITHOUT a password and resumes by itself once the NVR answers;
  - a 401 from the real NVR is still a credentials problem, and says so;
  - with nothing learned yet, the refusal names the device that sent it.

Run:  python test_nvr_identity.py        (exits non-zero on any failure)
"""
import io
import os
import sys
import json
import time
import types
import socket
import tempfile
import threading
import contextlib

TMP = tempfile.mkdtemp()
os.environ.update({
    "CCTV_PREFLIGHT": "0", "CCTV_PERSISTENT": "0", "CCTV_LOG_EVENTS": "1",
    "CCTV_SETTINGS_FILE": os.path.join(TMP, "camera-settings.json"),     # identity file goes here too
    "NVR2_USERNAME": "test-user", "NVR2_PASSWORD": "test-pass-2",          # made up; never the real ones
})
_fake = types.ModuleType("cv2")
for k, v in dict(CAP_FFMPEG=0, IMWRITE_JPEG_QUALITY=1, FONT_HERSHEY_SIMPLEX=0, LINE_AA=16).items():
    setattr(_fake, k, v)
_fake.VideoCapture = lambda *a, **k: None
sys.modules["cv2"] = _fake

import nvr_config as C          # noqa: E402
import server                   # noqa: E402
import rtsp_preflight as rp     # noqa: E402
from fake_nvr import FakeNvr    # noqa: E402

NVR2 = FakeNvr("test-user", "test-pass-2", realm="Login to NVR2SERIAL0042")
CAMERA = FakeNvr("cam-user", "cam-pass", realm="Surveillance Server")      # our login is not its login
AT = {"nvr2": NVR2}
server.endpoint = lambda nvr: ("127.0.0.1", AT.get(nvr, NVR2).port)   # nvr1 only for /api/status
server.remote_mode = C.remote_mode = lambda: True    # the laptop outside the office: router ports only
FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    if not cond:
        FAILS.append(name)


def run(fn, *a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        r = fn(*a)
    return out.getvalue(), r


def login():
    pf = server._new_preflight("nvr2", 1, lambda: True)
    res = pf.run()
    pf.close()
    return pf, res


def reset():
    server._WRONG.clear()
    server._AUTH_PAUSED_TIL["nvr2"] = 0.0
    server._AUTH_OK["nvr2"] = False
    server._LOCATE["nvr2"].update(wrong=False, at=float("-inf"))


class Recorder:
    """A raw RTSP 'device' that records what it was sent and answers 401 + a realm."""
    def __init__(self, realm):
        self.got, self.realm = [], realm
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = c.recv(4096)
                if not chunk:
                    break
                data += chunk
            self.got.append(data.decode("latin-1"))
            c.sendall(("RTSP/1.0 401 Unauthorized\r\nCSeq: 1\r\nServer: Rtsp Server 2560*1440*25*2048\r\n"
                       f'WWW-Authenticate: Digest realm="{self.realm}", nonce="abc"\r\n\r\n').encode())
            c.close()


def test_preflight_records_who_challenged():
    pf, res = login()
    check("pre-flight: the NVR's login challenge is recorded (realm)", res == rp.OK and pf.realm == "Login to NVR2SERIAL0042",
          (res, pf.realm))
    rec = Recorder("Surveillance Server")
    realm, server_hdr = rp.identify("127.0.0.1", rec.port, f"rtsp://127.0.0.1:{rec.port}/cam/realmonitor?channel=1&subtype=1")
    check("identify(): who answers, from ONE request", realm == "Surveillance Server"
          and server_hdr == "Rtsp Server 2560*1440*25*2048" and len(rec.got) == 1, (realm, server_hdr, len(rec.got)))
    check("... and it sends NO credentials (nothing that could count toward a lockout)",
          rec.got and "authorization" not in rec.got[0].lower(), rec.got)


def test_learn_then_wrong_device_then_back():
    reset()
    AT["nvr2"] = NVR2
    pf, res = login()
    out, _ = run(server._learn_identity, "nvr2", pf)
    saved = json.load(open(server.NVR_ID_FILE, encoding="utf-8"))
    check("an ACCEPTED login teaches how NVR2 names itself, saved for the next start",
          res == rp.OK and saved == {"nvr2": "Login to NVR2SERIAL0042"} and "identity learned" in out, (res, saved, out))
    check("... the log masks the serial", "Login to NVR2...0042" in out and "NVR2SERIAL0042" not in out, out)

    # the router now sends NVR2's port to a camera
    AT["nvr2"] = CAMERA
    pf, res = login()
    out, _ = run(server._pause_nvr_auth, "nvr2", pf)
    check("a camera at NVR2's address refuses the login: a real RTSP 401", res == rp.AUTH_FAIL and pf.code == 401, res)
    check("... reported as a WRONG DEVICE (names the device and what NVR2 is), NOT 'fix the credentials'",
          "is NOT NVR2" in out and "it names itself 'Surveillance Server'" in out
          and "NVR2 names itself 'Login to NVR2...0042'" in out and "REJECTED THE CONFIGURED CREDENTIALS" not in out, out)
    check("... NVR2 paused: no more logins are sent to that camera", server._nvr_auth_paused("nvr2") and "nvr2" in server._WRONG)
    st = server.system_status()["nvrs"]["nvr2"]
    check("/api/status says it: endpoint, mode, NVR2's identity, the device answering instead",
          st["wrongDevice"] and st["wrongDevice"]["namesItself"] == "Surveillance Server"
          and st["identity"] == "Login to NVR2...0042" and st["endpointMode"].startswith("public")
          and st["endpoint"] == f"127.0.0.1:{CAMERA.port}", st)

    # still the camera: the password-free re-check keeps NVR2 paused
    server._WRONG["nvr2"]["checked"] = 0.0
    out, _ = run(server.locate_nvrs_once)
    check("re-check while the camera still answers: still paused, nothing logged", server._nvr_auth_paused("nvr2") and not out, out)

    # the router is fixed: NVR2 answers at its address again
    AT["nvr2"] = NVR2
    server._WRONG["nvr2"]["checked"] = 0.0
    out, _ = run(server.locate_nvrs_once)
    check("router fixed -> the password-free re-check sees NVR2 and its cameras resume by themselves",
          not server._nvr_auth_paused("nvr2") and "nvr2" not in server._WRONG and "[NVR2] answers again" in out, out)
    pf, res = login()
    check("... and the next login goes through", res == rp.OK, res)


def test_real_refusal_and_unknown():
    reset()
    AT["nvr2"] = NVR2
    keep = C.NVRS["nvr2"]["pass"]
    C.NVRS["nvr2"]["pass"] = "wrong-password"
    try:
        pf, res = login()
        out, _ = run(server._pause_nvr_auth, "nvr2", pf)
    finally:
        C.NVRS["nvr2"]["pass"] = keep
    check("NVR2 ITSELF refuses (wrong password): still a credentials problem, and says so",
          res == rp.AUTH_FAIL and "REJECTED THE CONFIGURED CREDENTIALS" in out and "nvr2" not in server._WRONG, out)

    reset()
    learned = dict(server._NVR_ID)
    server._NVR_ID.clear()                       # a fresh install: nothing learned yet
    try:
        AT["nvr2"] = CAMERA
        pf, res = login()
        out, _ = run(server._pause_nvr_auth, "nvr2", pf)
    finally:
        server._NVR_ID.update(learned)
        AT["nvr2"] = NVR2
    check("nothing learned yet: cannot prove it is another device, but the message names who refused",
          "REJECTED THE CONFIGURED CREDENTIALS (the device at" in out and "names itself 'Surveillance Server'" in out, out)


def test_wired_in():
    src = open(server.__file__, encoding="utf-8").read()
    check("every login path learns from an accepted login and passes the refusal on",
          src.count("_learn_identity(nvr, pf)") >= 2 and src.count("_pause_nvr_auth(nvr, pf)") >= 2)
    check("a tile shows 'Wrong device at NVR address' in red while it lasts",
          server._PH_COLOURS.get(server.S_WRONG) == server._PH_BAD and "S_WRONG if nvr in _WRONG" in src)


if __name__ == "__main__":
    t0 = time.time()
    for t in (test_preflight_records_who_challenged, test_learn_then_wrong_device_then_back,
              test_real_refusal_and_unknown, test_wired_in):
        print(f"\n-- {t.__name__}")
        t()
    print(f"\n{'ALL PASSED' if not FAILS else f'{len(FAILS)} FAILED'}  ({time.time() - t0:.1f}s)")
    sys.exit(1 if FAILS else 0)
