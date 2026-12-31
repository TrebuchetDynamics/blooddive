#!/usr/bin/env python3
"""An X11 window for tests, as the fixture is for Wayland. It shares no code with BloodDive.

Usage: xwindow.py LOG MARKER [SLOW]. LOG gets the events the fixture logs, and `text` with each key press.
MARKER, an RRGGBB colour, fills the same patch as in the fixture. SLOW is how many seconds it waits before
it looks at each key.
"""
import json, os, struct, sys, time
from x11 import X11

log, marker, slow = sys.argv[1], int(sys.argv[2], 16), float(sys.argv[3]) if sys.argv[3:] else 0
x = X11(f"/tmp/.X11-unix/X{os.environ['DISPLAY'].strip(':')}")
window, gc = x.base + 1, x.base + 2
BUTTONS = {1: 272, 2: 274, 3: 273}  # As Linux numbers them, and so the fixture.
WHEEL = {4: (0, -1), 5: (0, 1), 6: (-1, 0), 7: (1, 0)}


def note(event, **more):
    with open(log, "a") as f:
        f.write(json.dumps({"event": event, **more}) + "\n")


def text(atom, value):  # ChangeProperty, 8-bit STRING
    x.send(18, 0, struct.pack("<IIIBxxxI", window, atom, 31, 8, len(value)) + value)


def fill(colour, *rect):
    x.send(56, 0, struct.pack("<III", gc, 1 << 2, colour))  # ChangeGC: foreground
    x.send(70, 0, struct.pack("<IIhhHH", window, gc, *rect))  # PolyFillRectangle


def draw():
    fill(0x3F7FDF, 100, 100, 200, 120)
    fill(marker, 400, 100, 100, 100)
    for i in range(count):
        fill(0x101010, 100 + i % 40 * 6, 260 + i // 40 * 8, 4, 6)


def meaning(code, state):
    sym = keys[code][state & 1]
    return chr(sym) if 0x20 <= sym < 0x100 else chr(sym - 0x1000000) if sym >= 0x1000000 else ""


# Wants keys, buttons and Expose.
x.send(1, 0, struct.pack("<IIhhHHHHIIII", window, x.root, 0, 0, 640, 480, 0, 1, 0, 1 << 1 | 1 << 11, 0xE8E8E8, 1 << 15 | 15))
text(39, b"secret title")
text(67, b"fixture\0blooddive-fixture\0")
x.send(55, 0, struct.pack("<III", gc, window, 0))  # CreateGC
x.send(8, 0, struct.pack("<I", window))  # MapWindow
keys, count, armed, shown = x.keyboard(), 0, False, False
while True:
    event = x.event()
    kind, code = event[0] & 127, event[1]
    if kind in (2, 3, 4, 5):
        at_x, at_y, state = struct.unpack_from("<hhH", event, 24)
        down = kind in (2, 4)
    if kind in (2, 3):
        time.sleep(slow)
        note("key", code=code, down=down, state=state, text=meaning(code, state) if down else "")
    elif kind in (4, 5) and code in WHEEL:
        if down:
            note("scroll", x=WHEEL[code][0], y=WHEEL[code][1])
    elif kind in (4, 5):
        over = 100 <= at_x < 300 and 100 <= at_y < 220
        if code == 1:
            count += not down and armed and over
            armed = down and over
        note("button", x=at_x, y=at_y, code=BUTTONS[code], down=down, count=count)
        draw()
    elif kind == 34:  # MappingNotify. As real programs do, it asks for the keyboard as it is by now.
        keys = x.keyboard()
        note("keymap")
    elif kind == 12 and struct.unpack_from("<H", event, 16)[0] == 0:  # the last Expose of a group
        draw()
        if not shown:
            shown = True
            note("shown")
