#!/usr/bin/env python3
"""A small X11 window for tests, as the fixture is for Wayland. It speaks the protocol itself, so it
shares no code with BloodDive.

Usage: xwindow.py LOG MARKER. LOG gets a JSON line once the window is drawn. MARKER, an RRGGBB colour,
fills the same patch as in the fixture.
"""
import json, os, socket, struct, sys

log, marker = sys.argv[1], int(sys.argv[2], 16)
s = socket.socket(socket.AF_UNIX)
s.connect(f"/tmp/.X11-unix/X{os.environ['DISPLAY'].strip(':')}")


def read(n):
    out = s.recv(n, socket.MSG_WAITALL)
    if len(out) < n:
        sys.exit("the X server closed the connection")
    return out


def request(code, small, body):
    body += b"\0" * (-len(body) % 4)
    s.sendall(struct.pack("<BBH", code, small, 1 + len(body) // 4) + body)


def text(atom, value):  # ChangeProperty, 8-bit STRING
    request(18, 0, struct.pack("<IIIBxxxI", window, atom, 31, 8, len(value)) + value)


def fill(colour, *rect):
    request(56, 0, struct.pack("<III", gc, 1 << 2, colour))  # ChangeGC: foreground
    request(70, 0, struct.pack("<IIhhHH", window, gc, *rect))  # PolyFillRectangle


s.sendall(struct.pack("<BxHHHHxx", ord("l"), 11, 0, 0, 0))
ok, length = struct.unpack("<B5xH", read(8))
setup = read(length * 4)
assert ok == 1, setup
base, vendor, formats = struct.unpack_from("<4xI8xH3xB", setup)
root = struct.unpack_from("<I", setup, 32 + (vendor + 3) // 4 * 4 + formats * 8)[0]
window, gc = base + 1, base + 2
request(1, 0, struct.pack("<IIhhHHHHIIII", window, root, 0, 0, 640, 480, 0, 1, 0, 1 << 1 | 1 << 11, 0xE8E8E8, 1 << 15))  # CreateWindow, wants Expose
text(39, b"secret title")
text(67, b"fixture\0blooddive-fixture\0")
request(55, 0, struct.pack("<III", gc, window, 0))  # CreateGC
request(8, 0, struct.pack("<I", window))  # MapWindow
while True:
    event = read(32)
    assert event[0], f"X error {event[1]}"
    if event[0] & 127 == 12 and struct.unpack_from("<H", event, 16)[0] == 0:  # the last Expose of a group
        fill(0x3F7FDF, 100, 100, 200, 120)
        fill(marker, 400, 100, 100, 100)
        with open(log, "a") as f:
            f.write(json.dumps({"event": "shown"}) + "\n")
