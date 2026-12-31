#!/usr/bin/env python3
"""Sees and clicks without pause, and checks that nothing is lost, doubled or leaked.

Usage: tests/soak.py [SECONDS]   (default 40)
"""
import sys
from kit import *

seconds = float(sys.argv[1]) if sys.argv[1:] else 40


def cost(pid):
    rss = int(next(l for l in open(f"/proc/{pid}/status") if l.startswith("VmRSS")).split()[1])
    return rss, len(os.listdir(f"/proc/{pid}/fd"))


with Sandbox() as box:
    app = box.fixture()
    with box.client("--allow-input") as c:
        seen, clicks, early, end = c.observe(), 0, None, time.monotonic() + seconds
        while time.monotonic() < end:
            done = c.act(seen, click())
            assert not done.bad and not done.data["repeated"], done.data
            clicks += 1
            assert done.data["change"]["pixels"] == "changed", done.data
            if clicks % 40 == 0:
                assert done.picture().at(*PATCH) == app.marker
            if clicks % 10 == 0:  # A new size makes the server replace its picture, and this one its keymap.
                assert not c.act(c.observe(max_width=500 + clicks), {"action": "type", "text": chr(0x400 + clicks % 256)}).bad
            seen = c.observe()
            if clicks == 80:  # Past the 64 observations it remembers.
                early = cost(c.p.pid)
        late = cost(c.p.pid)
        until(lambda: app.count() == clicks, f"{clicks} clicks, not {app.count()}")
    print(f"{clicks} clicks in {seconds:.0f} s, each received once; memory {early[0]} -> {late[0]} KB, open files {early[1]} -> {late[1]}")
    # Each request it remembers costs about 2 KB, up to 4096 of them; pictures are reused.
    assert late[1] <= early[1] and late[0] < 60_000, "something leaks"
