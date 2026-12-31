"""Test helpers: an MCP client, a PNG reader and a sandbox, using only Python's standard library.

They are written in another language on purpose. BloodDive's own code cannot vouch for its own
protocol and pixels.
"""
import base64, json, os, pathlib, queue, random, struct, subprocess, threading, time, zlib
from x11 import X11

ROOT = pathlib.Path(__file__).resolve().parent.parent
BIN = str(ROOT / "build/blooddive")
FIXTURE = str(ROOT / "build/fixture")
RUNTIME = pathlib.Path(os.environ["XDG_RUNTIME_DIR"]) / "blooddive"

# `TEST_WM=hyprland` runs the same tests in sandboxes of that kind. With `i3`, only some apply.
WM = os.environ.get("TEST_WM", "sway")

# Everything the programs under test may know about this machine.
ENV = {k: os.environ[k] for k in ("PATH", "XDG_RUNTIME_DIR", "HOME") if k in os.environ}


def cli(*args, ok=True, timeout=30):
    done = subprocess.run([BIN, *args], env=ENV, capture_output=True, text=True, timeout=timeout)
    if ok:
        assert done.returncode == 0, f"{args}: exit {done.returncode}: {done.stderr}"
    return done


class Picture:
    """An 8-bit RGB or RGBA PNG."""

    def __init__(self, png):
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        at, data = 8, b""
        while at < len(png):
            n, kind = struct.unpack(">I4s", png[at:at + 8])
            body = png[at + 8:at + 8 + n]
            if kind == b"IHDR":
                self.w, self.h, depth, color, _, _, lace = struct.unpack(">IIBBBBB", body)
                assert depth == 8 and color in (2, 6) and lace == 0, (depth, color, lace)
                self.n = 3 if color == 2 else 4
            if kind == b"IDAT":
                data += body
            at += n + 12
        raw, n, stride = zlib.decompress(data), self.n, self.w * self.n
        self.rows, prev = [], bytearray(stride)
        for y in range(self.h):
            mode, row = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
            if mode:
                for i in range(stride):
                    a, b, c = (row[i - n] if i >= n else 0), prev[i], (prev[i - n] if i >= n else 0)
                    if mode == 4:
                        p = a + b - c
                        pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                        add = a if pa <= pb and pa <= pc else b if pb <= pc else c
                    else:
                        add = (0, a, b, (a + b) // 2)[mode]
                    row[i] = (row[i] + add) & 255
            self.rows.append(row)
            prev = row

    def at(self, x, y):
        return tuple(self.rows[y][x * self.n:x * self.n + 3])


class Tool:
    """One tool result."""

    def __init__(self, reply):
        assert "result" in reply, reply
        r = reply["result"]
        self.bad = r.get("isError", False)
        self.data = json.loads(r["content"][0]["text"])
        assert r.get("structuredContent", self.data) == self.data
        self.image = None
        for c in r["content"][1:]:
            assert c["type"] == "image"
            self.mime, self.image = c["mimeType"], base64.b64decode(c["data"])

    def picture(self):
        return Picture(self.image)


class Client:
    """An MCP client over stdio. `modern` uses 2026-07-28; otherwise the handshake of `version`."""

    def __init__(self, *args, modern=False, version="2025-11-25", env=None):
        self.modern, self.next_id, self.early = modern, 0, {}
        self.p = subprocess.Popen([BIN, "mcp", *args], env=env or ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.lines = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        if not modern:
            self.hello = self.ask("initialize", {"protocolVersion": version, "capabilities": {}, "clientInfo": {"name": "kit", "version": "1"}})
            self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _read(self):
        for line in self.p.stdout:
            self.lines.put(json.loads(line))  # Anything but protocol on stdout is a failure.
        self.lines.put(None)

    def send(self, message):
        self.p.stdin.write(json.dumps(message).encode() + b"\n")
        self.p.stdin.flush()

    def start(self, method, params=None):
        self.next_id += 1
        params = dict(params or {})
        if self.modern:
            params["_meta"] = {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": {},
                "io.modelcontextprotocol/clientInfo": {"name": "kit", "version": "1"},
            }
        self.send({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params})
        return self.next_id

    def wait(self, want, timeout=15):
        end = time.monotonic() + timeout
        while want not in self.early:
            got = self.lines.get(timeout=max(0.01, end - time.monotonic()))
            assert got is not None, f"server ended: {self.p.stderr.read().decode()}"
            if "id" in got:
                self.early[got["id"]] = got
        return self.early.pop(want)

    def ask(self, method, params=None, timeout=15):
        return self.wait(self.start(method, params), timeout)

    def begin(self, name, **args):
        return self.start("tools/call", {"name": name, "arguments": args})

    def call(self, name, **args):
        return Tool(self.wait(self.begin(name, **args)))

    def observe(self, **args):
        got = self.call("desktop_observe", **args)
        assert not got.bad, got.data
        return got

    def act(self, seen, *steps, request=None, **more):
        request = request or f"r{random.getrandbits(48):x}"
        return self.call("desktop_act", request_id=request, observation_id=seen.data["observation_id"], steps=list(steps), **more)

    def cancel(self, request):
        self.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": request, "reason": "test"}})

    def close(self, timeout=10):
        """Closes stdin, as a host does, and returns the exit code."""
        self.p.stdin.close()
        return self.p.wait(timeout)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait()


class Sandbox:
    def __init__(self, *args, wm=WM):
        self.name, self.args, self.n, self.wm = f"t{random.getrandbits(40):x}", args, 0, wm
        if wm == "i3" and str(ROOT / "tests") not in args:
            self.args += ("--share", str(ROOT / "tests"))
        self.dir = RUNTIME / self.name

    def __enter__(self):
        cli("sandbox", "start", "--name", self.name, "--wm", self.wm, "--share", str(ROOT / "build"), *self.args)
        self.init = json.loads((self.dir / "state.json").read_text())["init_pid"]
        return self

    def __exit__(self, *_):
        if self.dir.exists():
            cli("sandbox", "stop", "--name", self.name)

    @property
    def socket(self):
        """Where the window manager answers. It sits in the part the sandbox can write."""
        return self.dir / f"run/{self.wm}.sock" if self.wm != "hyprland" else (self.dir / "hypr").resolve() / ".socket.sock"

    @property
    def screen(self):
        """Where its pixels come from."""
        return self.dir / ("run/x11/X0" if self.wm == "i3" else "run/wayland-1")

    def one(self, comm):
        """The sandbox's only process of that name."""
        (pid,) = [p for p in self.processes() if open(f"/proc/{p}/comm").read().strip() == comm]
        return pid

    def windows(self):
        return json.loads(cli("windows", "--sandbox", self.name, "--json").stdout)

    def run(self, *argv):
        """Starts a program and waits for its window."""
        before = len(self.windows())
        cli("sandbox", "run", "--name", self.name, "--", *argv)
        until(lambda: len(self.windows()) > before, f"a window from {argv}")

    def fixture(self, marker=None, *more):
        self.n += 1
        return Fixture(self, self.dir / "run" / f"fixture-{self.n}.log", marker or f"{random.getrandbits(24):06x}", *more)

    def x11(self):
        """A connection of the test's own to an i3 sandbox's X server."""
        return X11(self.screen, 5)

    def client(self, *args, **more):
        return Client("--sandbox", self.name, *args, **more)

    def processes(self):
        """Every process on this machine that lives in the sandbox's PID namespace."""
        out = []
        for p in pathlib.Path("/proc").glob("[0-9]*"):
            try:
                if os.readlink(p / "ns/pid") == self.space:
                    out.append(int(p.name))
            except OSError:
                pass
        return out

    @property
    def space(self):
        if not hasattr(self, "_space"):
            self._space = os.readlink(f"/proc/{self.init}/ns/pid")
        return self._space


class Fixture:
    """The test window, and what it says it received."""

    def __init__(self, box, log, marker, *more):
        self.log, self.marker = log, tuple(bytes.fromhex(marker))
        box.run(*([FIXTURE] if box.wm != "i3" else ["/usr/bin/python3", str(ROOT / "tests/xwindow.py")]), str(log), marker, *more)
        until(lambda: self.events("shown"), "the fixture's first frame")
        time.sleep(0.2)

    def events(self, kind=None):
        text = self.log.read_text() if self.log.exists() else ""
        rows = [json.loads(line) for line in text.splitlines(keepends=True) if line.endswith("\n")]
        return [r for r in rows if kind is None or r["event"] == kind]

    def count(self):
        return max([r["count"] for r in self.events("button")], default=0)

    def text(self):
        """What was typed, as an X11 program read it."""
        return "".join(r.get("text", "") for r in self.events("key"))

    def held(self):
        """Buttons and keys the application believes are down."""
        down = set()
        for r in self.events():
            if r["event"] in ("button", "key"):
                (down.add if r["down"] else down.discard)((r["event"], r["code"]))
            if r["event"] in ("leave", "gone"):  # In Wayland, losing the pointer or keyboard ends every press.
                down.clear()
        return down


def until(test, what, seconds=5):
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, f"timed out waiting for {what}"
        time.sleep(0.02)


BUTTON = {"x": 200, "y": 160}   # the middle of the fixture's button
PATCH = (450, 150)              # the middle of its colour patch


def click(at=BUTTON, **more):
    return {"action": "click", **at, **more}
