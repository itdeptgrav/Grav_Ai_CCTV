"""data/audio-detected.json: saved safely -- offline.

The file remembers which camera streams have an audio track (learned from every
pre-flight's SDP), so the speaker button is right before anyone listens. It was found
corrupted: two detections at the same moment both wrote the same "<file>.tmp" (bytes
interleaved; an older snapshot could also replace a newer one), and a detection made
within 5 s of the previous write was only written if some LATER detection came along --
new cameras are detected together, so most of them were never saved.

Pinned here: one writer at a time with the newest state; a burst is written once, quietly
after the last detection, with nothing left behind; no stray temporary files; a damaged
file is kept aside and detection restarts instead of failing silently.

Run:  python test_audio_detect_file.py        (exits non-zero on any failure)
"""
import os
import sys
import json
import time
import types
import tempfile
import threading

TMP = tempfile.mkdtemp()
os.environ.update({"CCTV_PREFLIGHT": "0", "CCTV_PERSISTENT": "0", "CCTV_LOG_EVENTS": "0",
                   "CCTV_SETTINGS_FILE": os.path.join(TMP, "camera-settings.json")})
_fake = types.ModuleType("cv2")
for k, v in dict(CAP_FFMPEG=0, IMWRITE_JPEG_QUALITY=1, FONT_HERSHEY_SIMPLEX=0, LINE_AA=16).items():
    setattr(_fake, k, v)
_fake.VideoCapture = lambda *a, **k: None
sys.modules["cv2"] = _fake

import server   # noqa: E402

FAILS = []
server.AUDIO_DETECT_SAVE_S = 0.3        # the quiet period, shortened for the test
PCMU = {"codec": "PCMU", "rate": 8000, "channels": 1, "playable": True}
PCMA = {"codec": "PCMA", "rate": 8000, "channels": 1, "playable": True}
AAC = {"codec": "MPEG4-GENERIC", "rate": 16000, "channels": 1, "playable": False}


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    if not cond:
        FAILS.append(name)


def on_disk():
    with open(server.AUDIO_DETECT_FILE, encoding="utf-8") as f:
        return json.load(f)


def idle(clean=True, timeout=5.0):
    """No save pending AND none in progress (a save clears the timer when it STARTS
    writing -- checking the flags alone read the file mid-write). clean: nothing unsaved."""
    s = server._AUDIO_DETECT_SAVED
    deadline = time.time() + timeout
    while time.time() < deadline:
        if s["timer"] is None and not (clean and s["dirty"]):
            with server._AUDIO_SAVE_LOCK:
                if s["timer"] is None and not (clean and s["dirty"]):
                    return True
        time.sleep(0.05)
    return False


def settle():
    idle(clean=True)


def strays():
    return [f for f in os.listdir(TMP) if f.endswith(".tmp")]


def test_concurrent_detections():
    n = len(server.CAMERAS)
    barrier = threading.Barrier(16)

    def worker(w):
        barrier.wait()                          # everybody at the same moment, like new cameras
        for j in range(40):
            i = (w * 7 + j) % n
            server._note_audio(i, j % 2, PCMU if (w + j) % 3 else (PCMA if j % 2 else None))
            if j % 5 == 0:
                server._save_audio_detect()    # and saves racing the scheduled one
    ts = [threading.Thread(target=worker, args=(w,)) for w in range(16)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    settle()
    try:
        disk = on_disk()
        ok = True
    except ValueError as e:
        disk, ok = {}, False
        print("   file:", e)
    with server._AUDIO_DETECT_LOCK:
        mem = json.loads(json.dumps(server._AUDIO_DETECT))
    check("16 threads detecting at once (+ racing saves): the file is valid JSON", ok)
    check("... and holds exactly the newest state (no older snapshot won)", disk == mem,
          (len(disk), len(mem)))
    check("... and no temporary file is left behind", not strays(), strays())


def test_burst_inside_the_quiet_period_is_saved():
    server._note_audio(0, 1, PCMA)              # writes (soon)
    settle()
    t0 = time.time()
    server._note_audio(1, 1, None)              # two more within the quiet period ...
    server._note_audio(2, 0, PCMU)              # ... and then NOTHING else happens
    settle()
    disk = on_disk()
    k1, k2 = server.camera_key(server.CAMERAS[1]), server.camera_key(server.CAMERAS[2])
    check("detections made right after a write are saved without any later detection",
          disk.get(k1, {}).get("1", "missing") is None and disk.get(k2, {}).get("0") == PCMU, (disk.get(k1), disk.get(k2)))
    check(f"... once, after the quiet period ({time.time() - t0:.2f} s)", time.time() - t0 < 3.0)


def test_failed_write_is_retried():
    keep = server.AUDIO_DETECT_FILE
    blocker = os.path.join(TMP, "a-file-not-a-folder")
    open(blocker, "w").close()                  # the "folder" is a file: the write must fail
    server.AUDIO_DETECT_FILE = os.path.join(blocker, "audio-detected.json")
    try:
        server._note_audio(3, 1, AAC)            # a value nothing wrote before: a real change
        idle(clean=False, timeout=2.0)           # the scheduled write ran (and failed)
        check("a write that fails keeps the change for the next write (not dropped)", server._AUDIO_DETECT_SAVED["dirty"])
    finally:
        server.AUDIO_DETECT_FILE = keep
    server._note_audio(4, 1, PCMA)
    settle()
    k3 = server.camera_key(server.CAMERAS[3])
    check("... and the next write carries it", on_disk().get(k3, {}).get("1") == AAC, on_disk().get(k3))


def test_damaged_file_is_kept_aside():
    with open(server.AUDIO_DETECT_FILE, "w", encoding="utf-8") as f:
        f.write('{"nvr1:3": {"1": {"codec": "PCMU"')       # cut off mid-write
    got = server._load_audio_detect()
    kept = [f for f in os.listdir(TMP) if ".corrupt-" in f]
    check("a damaged file at start: detection restarts empty, the file is kept as .corrupt-<time>",
          got == {} and len(kept) == 1 and not os.path.exists(server.AUDIO_DETECT_FILE), (got, kept))


if __name__ == "__main__":
    t0 = time.time()
    for t in (test_concurrent_detections, test_burst_inside_the_quiet_period_is_saved,
              test_failed_write_is_retried, test_damaged_file_is_kept_aside):
        print(f"\n-- {t.__name__}")
        t()
    print(f"\n{'ALL PASSED' if not FAILS else f'{len(FAILS)} FAILED'}  ({time.time() - t0:.1f}s)")
    sys.exit(1 if FAILS else 0)
