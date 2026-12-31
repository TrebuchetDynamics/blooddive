"""Runs inside a sandbox and replaces one of its compositor's sockets with a hostile one."""
import glob, json, os, socket, struct, sys, threading

trick, run = sys.argv[1], os.environ["XDG_RUNTIME_DIR"]
fake_wm = trick in ("huge", "many", "junk")
hypr = glob.glob(f"{run}/hypr/*/.socket.sock")
i3 = os.path.exists(f"{run}/i3.sock")
pixels = f"{run}/x11/X0" if i3 else f"{run}/wayland-1"
path = pixels if not fake_wm else hypr[0] if hypr else f"{run}/{'i3' if i3 else 'sway'}.sock"


def event(obj, opcode, body):
    return struct.pack("<II", obj, (len(body) + 8) << 16 | opcode) + body


def wayland(c):
    """`globals`: outputs without end. `events`: noise without end. `silence`: nothing."""
    c.recv(4096)
    name = b"wl_output\0".ljust(12, b"\0")
    n = 0
    while trick != "silence":
        if trick == "globals":
            c.sendall(b"".join(event(2, 0, struct.pack("<II", n + i, 10) + name + struct.pack("<I", 4)) for i in range(1000)))
            n += 1000
        else:
            c.sendall(event(77, 4, b"\1\0\0\0" * 4) * 4000)
    threading.Event().wait()


def greeting():
    """What the real X server says first."""
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(pixels)
        s.sendall(struct.pack("<BxHHHHxx", ord("l"), 11, 0, 0, 0))
        head = s.recv(8, socket.MSG_WAITALL)
        return head + s.recv(struct.unpack("<H", head[6:])[0] * 4, socket.MSG_WAITALL)


def x11(c):
    """`garbage`: no greeting. `short`: a greeting that never ends. `silence`: nothing. After a good
    greeting, `globals`: a picture without end. `events`: noise without end."""
    c.recv(12, socket.MSG_WAITALL)
    if trick == "garbage":
        c.sendall(b"\xff" * 5000)
    elif trick == "short":
        c.sendall(struct.pack("<BxHHH", 1, 11, 0, 0xFFFF) + b"\1" * 100)
    elif trick != "silence":
        c.sendall(hello)
        c.recv(20, socket.MSG_WAITALL)
        while trick == "events":
            c.sendall((b"\x22" + b"\0" * 31) * 4000)
        c.sendall(struct.pack("<BBHII20x", 1, 24, 1, 0xFFFFFFFF, struct.unpack_from("<I", hello, 8 + screen_at + 32)[0]))
        while True:
            c.sendall(b"\1" * 65536)
    threading.Event().wait()


def sway(c):
    rect = {"x": 0, "y": 0, "width": 9 * 10**18 if trick == "huge" else 100, "height": 100}
    good = {"x": 0, "y": 0, "width": 1280, "height": 720}
    window = {"type": "con", "pid": 1, "window": 1, "app_id": "x", "visible": True, "rect": rect}
    windows = [{**window, "id": i} for i in range(60_000 if trick == "many" else 1)]
    outputs = [{"name": "HEADLESS-1", "active": True, "focused": True, "rect": good, "current_mode": {"width": 1280, "height": 720}}]
    tree = {"id": 0, "type": "root", "nodes": [{"id": 1, "type": "output", "name": "HEADLESS-1", "nodes": windows}]}
    replies = {3: json.dumps(outputs).encode(), 4: json.dumps(tree).encode()}
    while head := c.recv(14, socket.MSG_WAITALL):
        n, kind = struct.unpack("<II", head[6:])
        if n:
            c.recv(n, socket.MSG_WAITALL)
        body = b"\xff" * 5000 if trick == "junk" else replies[kind]
        c.sendall(b"i3-ipc" + struct.pack("<II", len(body), kind) + body)


def hyprland(c):
    ask = c.recv(99)
    size = [9 * 10**18 if trick == "huge" else 100, 100]
    window = {"address": "0x1", "mapped": True, "at": [0, 0], "size": size, "monitor": 0}
    rows = [{"id": 0, "name": "HEADLESS-1", "width": 1280, "height": 720, "scale": 1, "focused": True}] if ask == b"j/monitors" else [window] * (60_000 if trick == "many" else 1)
    c.sendall(b"\xff" * 5000 if trick == "junk" else json.dumps(rows).encode())
    c.close()


def serve(c):
    try:
        ((x11 if i3 else wayland) if not fake_wm else hyprland if hypr else sway)(c)
    except OSError:
        pass


if i3 and not fake_wm:
    hello = greeting()
    screen_at = 32 + (struct.unpack_from("<H", hello, 24)[0] + 3) // 4 * 4 + hello[29] * 8
s = socket.socket(socket.AF_UNIX)
s.bind(path + ".new")
s.listen(8)
os.rename(path + ".new", path)
open(f"{run}/ready", "w")
while True:
    threading.Thread(target=serve, args=(s.accept()[0],), daemon=True).start()
