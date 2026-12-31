#!/usr/bin/env python3
"""Drives the installed Pi with integrations/pi/blooddive.ts and a scripted model.

Pi gets an empty home, a clean environment and the flags Orbi uses. The script starts the test window
with the command the tool description gives it, and "sees" by decoding the picture Pi sends. It says
nothing about how well a real model sees.

Usage: [PI=/path/to/pi] tests/pi.py [NAME ...]
"""
import concurrent.futures, contextlib, http.server, re, shutil, signal, sys, tempfile
from kit import *
from opencode import Model, pictures

EXTENSION = ROOT / "integrations/pi/blooddive.ts"
OURS = ["desktop_act", "desktop_observe", "session_status", "session_stop"]
PI = os.environ.get("PI") or shutil.which("pi")
# The real `node`, not a version manager's wrapper, which may set itself up again in each empty home.
NODE = shutil.which("node") and subprocess.run(["node", "-p", "process.execPath"], capture_output=True, text=True).stdout.strip()
DRAG = {"action": "drag", "x": 600, "y": 400, "to": {"x": 700, "y": 300}}


class Session:
    """One Pi, its home and its model. `script` is a list of steps; each gets this session and the last
    tool's text, and returns (tool, arguments). After the last step the model says "Done"."""

    def __init__(self, script, *flags, blooddive=BIN):
        self.script, self.flags, self.blooddive = script, flags or ("--print",), blooddive
        self.box = self.app = None
        self.results, self.tools, self.shots = [], {}, []

    def __enter__(self):
        # Not below the person's home: Pi also reads AGENTS.md in every parent directory.
        self.home = pathlib.Path(tempfile.mkdtemp(prefix="pi-", dir=os.environ["XDG_RUNTIME_DIR"]))
        self.work = self.home / "work"
        self.work.mkdir()
        shutil.copy(FIXTURE, self.work / "fixture")
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
        self.server.handle_error = lambda *_: None  # Pi is killed in the middle of a reply; `faults` holds what matters.
        self.server.step, self.server.seen, self.server.faults = self.step, None, []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        agent = self.home / ".pi/agent"
        agent.mkdir(parents=True)
        (agent / "models.json").write_text(json.dumps({"providers": {"scripted": {
            "baseUrl": f"http://127.0.0.1:{self.server.server_port}/v1", "api": "openai-completions", "apiKey": "none",
            "models": [{"id": "scripted", "input": ["text", "image"], "contextWindow": 200000, "maxTokens": 4096}]}}}))
        (self.home / "prompt.md").write_text("You test programs.")
        env = {"PATH": f"{pathlib.Path(NODE).parent}:{os.environ['PATH']}", "HOME": str(self.home), "XDG_RUNTIME_DIR": os.environ["XDG_RUNTIME_DIR"], "PI_OFFLINE": "1", "BLOODDIVE": self.blooddive}
        self.p = subprocess.Popen(
            [PI, "--no-extensions", "--extension", str(EXTENSION), "--provider", "scripted", "--model", "scripted", *self.flags,
             "--session-dir", str(self.home / "session"), "--system-prompt", str(self.home / "prompt.md"), *(["Click the blue button."] if "--print" in self.flags else [])],
            cwd=self.work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if "--print" in self.flags:
            self.p.stdin.close()
            self.p.stdin = None
        return self

    def __exit__(self, kind, error, _):
        if self.p.poll() is None:
            self.p.kill()
        out, err = self.p.communicate()
        if error:
            error.add_note(f"faults {self.server.faults}\nresults {str(self.results)[-1500:]}\nstdout {out[-1500:]}\nstderr {err[-3000:]}")
        self.server.shutdown()
        with contextlib.suppress(AssertionError):
            if self.box:
                until(lambda: not self.box.dir.exists(), "the keeper")
        shutil.rmtree(self.home, ignore_errors=True)

    def step(self, body, _):
        self.tools = {t["function"]["name"]: t["function"] for t in body.get("tools", [])}
        self.results = [json.dumps(m["content"]) if not isinstance(m["content"], str) else m["content"] for m in body["messages"] if m["role"] == "tool"]
        self.shots = pictures(body["messages"])
        self.system = json.dumps(body["messages"][0])
        n = len(self.results)
        return self.script[n](self, self.results[-1] if n else "") if n < len(self.script) else "Done"

    def attach(self):
        """Finds the sandbox the way the model does: from the description."""
        found = re.search(r"(\S+ sandbox run --name (\S+) -- )PROGRAM$", self.tools["desktop_observe"]["description"])
        assert found, self.tools["desktop_observe"]["description"]
        self.command, name = found.groups()
        self.box = Sandbox()
        self.box.name, self.box.dir = name, RUNTIME / name
        self.box.init = json.loads((self.box.dir / "state.json").read_text())["init_pid"]
        assert self.box.space and self.box.processes()

    def servers(self):
        """Every `blooddive mcp` for this session's sandbox."""
        out = []
        for p in pathlib.Path("/proc").glob("[0-9]*"):
            with contextlib.suppress(OSError):
                words = (p / "cmdline").read_bytes().decode().split("\0")
                if "mcp" in words and self.box.name in words:
                    out.append(int(p.name))
        return out

    def gone(self):
        """The sandbox, its processes and its server are gone within 5 seconds."""
        until(lambda: not self.box.dir.exists() and not self.box.processes() and not self.servers(), "the sandbox to go")

    def end(self):
        assert self.p.wait(40) == 0, self.p.returncode
        assert not self.server.faults, self.server.faults


def descendants(root):
    parents = {}
    for p in pathlib.Path("/proc").glob("[0-9]*"):
        with contextlib.suppress(OSError):
            parents[int(p.name)] = int((p / "stat").read_text().rpartition(")")[2].split()[1])
    out = [root]
    for pid in out:
        out += [c for c, p in parents.items() if p == pid]
    return out[1:]


def start_app(s, _):
    """Runs the test window with Pi's own shell and the command from the description."""
    s.attach()
    s.app = object.__new__(Fixture)
    s.app.log, s.app.marker = s.box.dir / "run/fixture.log", tuple(random.randbytes(3))
    return "bash", {"command": f"{s.command}{s.work}/fixture {s.app.log} {bytes(s.app.marker).hex()}"}


def look(s, _):
    until(lambda: s.app.events("shown"), "the fixture's first frame")
    time.sleep(0.2)
    return "desktop_observe", {}


def observation(text):
    return int(re.search(r'observation_id\D+(\d+)', text).group(1))


def act(*steps):
    return lambda s, last: ("desktop_act", {"request_id": "pi-1", "observation_id": observation(last), "steps": list(steps)})


def click_the_button(s, last):
    p = Picture(s.shots[-1])
    assert p.at(*PATCH) == s.app.marker, "the picture is not of this session's desktop"
    blue = [(x, y) for y in range(0, p.h, 4) for x in range(0, p.w, 4) if p.at(x, y) == (0x3f, 0x7f, 0xdf)]
    x, y = (sum(v) // len(blue) for v in zip(*blue))
    return act(click({"x": x, "y": y}))(s, last)


def two_sessions():
    """Two sessions at once each start a program, see it, click once, and leave nothing."""
    together = threading.Barrier(2, timeout=20)

    def meet(s, last):
        step = start_app(s, last)
        together.wait()
        return step

    script = [meet, look, click_the_button]
    with Session(script) as a, Session(script) as b:
        for s in (a, b):
            s.end()
            s.gone()
            assert set(OURS) <= set(s.tools) and "bash" in s.tools, list(s.tools)
            assert "You test programs." in s.system
            assert "Observe first" in s.tools["desktop_observe"]["description"], "the server's instructions are missing"
            assert s.tools["desktop_act"]["parameters"]["required"] == ["request_id", "observation_id", "steps"]
            assert len(s.results) == 3 and len(s.shots) == 2, "a picture after the click"
        assert a.box.name != b.box.name


def one_click():
    """The application counts exactly one click, and the shared directory is read-only."""
    seen = {}

    def count(s, _):
        until(lambda: s.app.count() == 1, "the click")
        seen["events"] = len(s.app.events("button"))
        return "bash", {"command": f"{s.command}/bin/touch {s.work}/written; {s.command}/bin/touch {s.box.dir}/run/ran"}

    def check(s, _):
        until((s.box.dir / "run/ran").exists, "the second program")
        return "session_status", {"request_id": "pi-1"}

    with Session([start_app, look, click_the_button, count, check]) as s:
        s.end()
        assert seen["events"] == 2 and not (s.work / "written").exists()
        assert '"outcome":"dispatched"' in s.results[-1], s.results[-1]
        s.gone()


def killed():
    """After `kill -9` of Pi and all it started, in the middle of an action, nothing is left."""
    with Session([start_app, look, act(*[DRAG] * 12)]) as s:
        until(lambda: s.app and s.app.held(), "a held button", 30)
        below = descendants(s.p.pid)
        assert set(s.servers()) <= set(below), "the search misses descendants"
        for pid in below:  # Orbi does this to a session that stalls.
            os.kill(pid, signal.SIGKILL)
        s.p.kill()
        s.p.wait()
        s.gone()


def killed_while_starting():
    """A Pi killed before its desktop is ready leaves none behind."""
    before = set(RUNTIME.glob("pi-*")) if RUNTIME.exists() else set()
    with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as d:
        # The same program, but it says which sandbox it starts and then takes a second longer.
        slow = pathlib.Path(d) / "blooddive"
        slow.write_text(f'#!/bin/sh\necho "$2 $4" >>{d}/calls\n[ "$2" = start ] && sleep 1\nexec {BIN} "$@"\n')
        slow.chmod(0o755)
        calls = pathlib.Path(d) / "calls"
        with Session([], blooddive=str(slow)) as s:
            until(calls.exists, "the start", 20)
            s.p.kill()
            until(lambda: "stop" in calls.read_text(), "the keeper to end it")
            name = calls.read_text().split()[1]
            until(lambda: not (RUNTIME / name).exists(), "the sandbox to go")


def server_dies():
    """When `blooddive mcp` ends during an action, the tools say so and nothing is repeated."""
    def observe_again(s, _):
        time.sleep(1.5)
        assert not s.servers(), "a new server was started"
        return "desktop_observe", {}

    with Session([start_app, look, act({"action": "wait", "ms": 1000}, {"action": "wait", "ms": 1000}, click()), observe_again]) as s:
        until(lambda: len(s.results) == 2, "the action", 30)
        time.sleep(0.4)
        for pid in s.servers():
            os.kill(pid, signal.SIGKILL)
        s.end()
        assert all("BloodDive is gone" in r for r in s.results[2:]) and len(s.results) == 4, s.results[2:]
        assert not s.app.events("button")
        s.gone()


def cancelled():
    """Cancelling in Pi during a drag stops it and lets go of the button; the session goes on."""
    with Session([start_app, look, act(*[DRAG] * 12), lambda s, _: ("session_status", {"request_id": "pi-1"})], "--mode", "rpc") as s:
        def say(**message):
            s.p.stdin.write(json.dumps(message) + "\n")
            s.p.stdin.flush()
        threading.Thread(target=lambda: [None for _ in s.p.stdout], daemon=True).start()
        say(type="prompt", message="Click the blue button.")
        until(lambda: s.app and s.app.held(), "a held button", 30)
        say(type="abort")
        until(lambda: not s.app.held(), "release", 1)
        n = len(s.app.events("button"))
        time.sleep(0.6)
        assert len(s.app.events("button")) == n < 24, "input after the cancel"
        say(type="prompt", message="What happened?")
        until(lambda: len(s.results) == 4, "the status", 10)
        assert '"outcome":"partial"' in s.results[3] and '"code":"cancelled"' in s.results[3], s.results[3]
        s.p.stdin.close()
        s.p.stdin = None
        s.p.wait(10)
        s.gone()


def no_desktop(blooddive, reason):
    script = [lambda s, _, t=t: (t, {}) for t in OURS]
    with Session(script, blooddive=blooddive) as s:
        s.end()
        assert set(OURS) <= set(s.tools) and "bash" in s.tools
        for t in OURS:
            assert s.tools[t]["parameters"]["properties"] == {}, s.tools[t]
        assert len(s.results) == 4 and all("no desktop" in r and reason in r for r in s.results), s.results


def missing():
    """Without `blooddive`, the session goes on and each tool gives the reason."""
    no_desktop("/nonexistent/blooddive", "not found")


def too_slow():
    """A desktop that is not ready in 10 seconds is given up."""
    with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as d:
        stuck = pathlib.Path(d) / "blooddive"
        stuck.write_text("#!/bin/sh\nexec sleep 20\n")
        stuck.chmod(0o755)
        t0 = time.monotonic()
        no_desktop(str(stuck), "within 10 seconds")
        assert 10 <= time.monotonic() - t0 < 17, "Pi waited for the stuck program"


TESTS = [too_slow, two_sessions, one_click, cancelled, server_dies, killed, killed_while_starting, missing]


def attempt(t):
    t0 = time.monotonic()
    try:
        t()
        return t, "", time.monotonic() - t0
    except Exception:
        import traceback
        return t, traceback.format_exc(), time.monotonic() - t0


def main():
    if not PI or not NODE:
        print("SKIPPED  pi or node is not installed")
        return 77
    print("Pi", subprocess.run([PI, "--version"], capture_output=True, text=True).stdout.strip() + ", scripted model")
    chosen = [t for t in TESTS if not sys.argv[1:] or t.__name__ in sys.argv[1:]]
    failed = 0
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for t, trouble, took in pool.map(attempt, chosen):
            failed += bool(trouble)
            print(f"{'FAIL' if trouble else 'ok  '}  {t.__name__}  {took:.1f} s" + (f"\n{trouble}" if trouble else ""), flush=True)
    return 1 if failed or not chosen else 0


if __name__ == "__main__":
    sys.exit(main())
