#!/usr/bin/env python3
"""Measures BloodDive in sandboxes showing a terminal full of text. Prints one JSON line per size.

`observe` is the whole round trip an agent waits for: request, two window queries, capture, scale,
PNG, base64 and reply. `grim` is one full-size PNG from a new process, for scale.
"""
import statistics, sys
from kit import *

SAMPLES, WARM_UP = 60, 5


def summary(ms):
    ms = sorted(ms[WARM_UP:])
    return {"p50_ms": round(statistics.median(ms), 2), "p95_ms": round(ms[int(len(ms) * 0.95)], 2)}


def timed(f, n=SAMPLES):
    out = []
    for _ in range(n + WARM_UP):
        t0 = time.monotonic()
        f()
        out.append((time.monotonic() - t0) * 1000)
    return summary(out)


for size in ("1280x720", "1920x1080", "3840x2160"):
    with Sandbox("--size", size) as box:
        box.run("foot", "sh", "-c", "ls -laR /usr/share/doc | head -400; sleep 600")
        time.sleep(1)
        with box.client("--allow-input") as c:
            row = {"size": size, "samples": SAMPLES, "observe": timed(c.observe), "observe_jpeg": timed(lambda: c.observe(format="jpeg")), "status": timed(lambda: c.call("session_status"))}
            row["picture_bytes"] = len(c.observe().image)
            move = {"action": "move", "x": 5, "y": 5}
            row["move"] = timed(lambda s=c.observe(): c.act(s, move, return_observation=False))
        env = {**ENV, "XDG_RUNTIME_DIR": str(box.dir / "run"), "WAYLAND_DISPLAY": "wayland-1"}
        row["grim"] = timed(lambda: subprocess.run(["grim", "-"], env=env, stdout=subprocess.DEVNULL, check=True), 20)
        row["parts"] = {t["name"]: t["p50_ms"] for t in json.loads(cli("bench", "--sandbox", box.name, "-n", "30").stdout)["timings"]}
        print(json.dumps(row), flush=True)
