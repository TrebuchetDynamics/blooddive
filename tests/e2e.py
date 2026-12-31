#!/usr/bin/env python3
"""End-to-end tests. Every desktop they touch is a sandbox they start and end themselves.

Usage: tests/e2e.py [NAME ...]
"""
import concurrent.futures, contextlib, errno, json, os, pathlib, random, signal, socket, struct, subprocess, sys, tempfile, threading, time
from kit import *

TESTS = []


def test(f):
    TESTS.append(f)
    return f


@test
def first_demo():
    """The whole path once: see, click, verify, replay, refuse stale, stop, clean up."""
    with Sandbox() as box:
        app = box.fixture()
        with box.client("--allow-input") as c:
            seen = c.observe()
            pic = seen.picture()
            assert (pic.w, pic.h) == (1280, 720) and pic.at(*PATCH) == app.marker, pic.at(*PATCH)
            assert [w["app_id"] for w in seen.data["windows"]] == ["blooddive-fixture"]

            done = c.act(seen, click(), request="one")
            assert not done.bad and done.data["receipt"]["outcome"] == "dispatched", done.data
            assert app.count() == 1
            assert done.data["change"]["pixels"] == "changed", done.data["change"]
            assert done.data["observation"]["observation_id"] > seen.data["observation_id"]

            again = c.act(seen, click(), request="one")
            assert again.data["repeated"] and again.data["receipt"]["outcome"] == "dispatched"
            time.sleep(0.2)
            assert app.count() == 1, "a repeated request clicked twice"
            other = c.act(seen, click(count=2), request="one")
            assert other.bad and other.data["code"] == "idempotency_conflict"

            fresh = c.observe()
            box.fixture() if WM == "i3" else box.run("foot")
            stale = c.act(fresh, click())
            assert stale.bad and stale.data["code"] == "stale_context", stale.data
            time.sleep(0.2)
            assert app.count() == 1
            assert c.close() == 0
        space = box.space
    assert not box.dir.exists()
    assert not [p for p in os.listdir("/proc") if p.isdigit() and ns(p) == space], "processes outlived the sandbox"


def ns(pid):
    try:
        return os.readlink(f"/proc/{pid}/ns/pid")
    except OSError:
        return None


@test
def form_quantity():
    """Save returns focus to invalid quantities; correcting one allows exactly one order."""
    # The minimal Arch test image does not include the model form's GTK bindings.
    if subprocess.run(["/usr/bin/python3", "-c", "import gi; gi.require_version('Gtk', '3.0')"], capture_output=True).returncode:
        print("Skipping form_quantity: GTK 3 Python bindings unavailable")
        return

    def key(keys):
        return {"action": "key", "keys": keys}

    with Sandbox("--share", str(ROOT / "tests")) as box:
        run = box.dir / "run"
        orders = run / "orders"
        box.run("/usr/bin/python3", str(ROOT / "tests/form.py"), str(run), "empty", "1")
        with box.client("--allow-input") as c:
            def act(*steps):
                got = c.act(c.observe(), *steps)
                assert not got.bad, got.data

            def message():
                return c.observe(region={"x": 500, "y": 80, "w": 300, "h": 90}).image

            act({"action": "type", "text": "Ann"}, key("tab"))
            blank = message()
            for value in ("abc", "0", "1000"):
                act(key("ctrl+a"), {"action": "type", "text": value}, click({"x": 200, "y": 237}))
                assert message() != blank, value
                assert len(box.windows()) == 1 and not orders.exists(), value
            act(key("ctrl+a"), {"action": "type", "text": "5"})
            assert message() == blank
            act(click({"x": 200, "y": 237}))
            until(lambda: len(box.windows()) == 2, "order confirmation")
            act(key("tab"), key("enter"))
            until(orders.exists, "confirmed order")
            assert json.loads(orders.read_text())["quantity"] == 5


@test
def pointer_steps():
    """Clicks, double clicks, drags and wheel notches arrive as asked."""
    with Sandbox() as box:
        app = box.fixture()
        with box.client("--allow-input") as c:
            seen = c.observe()
            got = c.act(seen, click(count=2), click({"x": 600, "y": 400}, button="right"), return_observation=False)
            assert not got.bad, got.data
            until(lambda: len(app.events("button")) == 6, "three clicks")
            assert app.count() == 2
            assert [(e["x"], e["y"], e["code"]) for e in app.events("button")[4:]] == [(600, 400, 273)] * 2

            got = c.act(c.observe(), {"action": "drag", "x": 600, "y": 400, "to": {"x": 700, "y": 300}}, return_observation=False)
            assert not got.bad, got.data
            until(lambda: len(app.events("button")) == 8, "the drag")
            down, up = app.events("button")[6:]
            assert (down["x"], down["y"], down["down"]) == (600, 400, True) and (up["x"], up["y"], up["down"]) == (700, 300, False)

            got = c.act(c.observe(), {"action": "scroll", "x": 600, "y": 400, "dy": 3, "dx": -2}, return_observation=False)
            assert not got.bad, got.data
            until(lambda: len(app.events("scroll")) >= 5, "five notches")
            assert sum(e["y"] for e in app.events("scroll")) == 3 and sum(e["x"] for e in app.events("scroll")) == -2
            assert app.held() == set()


@test
def typed_text_reaches_a_real_program():
    """Unicode text and an Enter chord run a command in foot, a terminal BloodDive did not write."""
    with Sandbox() as box:
        out = box.dir / "run" / "typed.txt"
        box.run("foot", "sh", "-c", f"read -r line; printf %s \"$line\" > {out}; sleep 60")
        time.sleep(0.3)
        text = "Señor Ünal owes 5€ (~10%) to O'Brien & Zoë; ok?"
        with box.client("--allow-input") as c:
            got = c.act(c.observe(), {"action": "type", "text": text}, {"action": "key", "keys": "enter"})
            assert not got.bad, got.data
        until(lambda: out.exists() and out.read_text(), "the program to read a line")
        assert out.read_text() == text, out.read_text()


@test
def keymap_stays():
    """Ordinary keys and text need no new keymap: GTK 3 ignores a Tab that is new in the last one."""
    with Sandbox() as box:
        app = box.fixture()
        with box.client("--allow-input") as c:
            assert not c.act(c.observe(), click(), {"action": "key", "keys": "tab"}).bad
            until(lambda: len(app.events("key")) == 2, "the tab")
            maps = len(app.events("keymap"))
            got = c.act(c.observe(), {"action": "type", "text": "Ann Lee, 12!"}, *[{"action": "key", "keys": k} for k in ("tab", "enter", "ctrl+a", "f5", "alt+left", "z")])
            assert not got.bad, got.data
            until(lambda: len(app.events("key")) == 2 + 2 * 12 + 2 * 6, "the keys")
            assert len(app.events("keymap")) == maps, "a new keymap"
            assert not c.act(c.observe(), {"action": "type", "text": "€"}).bad
            until(lambda: len(app.events("keymap")) > maps, "the test to notice a new keymap")


def slow(n=2):
    """Steps that take about `n` seconds, then a click that must never happen."""
    return [{"action": "wait", "ms": 1000}] * n + [click()]


@test
def cancel_and_stop_mid_action():
    """A cancel ends one action; session_stop ends the session. Neither lets the click through."""
    with Sandbox() as box:
        app = box.fixture()
        with box.client("--allow-input") as c:
            seen = c.observe()
            waiting = c.begin("desktop_act", request_id="a", observation_id=seen.data["observation_id"], steps=slow())
            until(lambda: c.call("session_status", request_id="a").data["receipt"], "the action to start")
            t0 = time.monotonic()
            c.cancel(waiting)
            until(lambda: not c.call("session_status").data["acting"], "the cancel")
            assert time.monotonic() - t0 < 0.5
            receipt = c.call("session_status", request_id="a").data["receipt"]
            assert receipt["outcome"] == "partial" and receipt["stopped_by"]["code"] == "cancelled", receipt

            seen = c.observe()
            waiting = c.begin("desktop_act", request_id="b", observation_id=seen.data["observation_id"], steps=slow())
            until(lambda: c.call("session_status", request_id="b").data["receipt"], "the action to start")
            t0 = time.monotonic()
            assert c.call("session_stop").data["stopped"]
            ended = Tool(c.wait(waiting))
            assert time.monotonic() - t0 < 0.5
            assert ended.bad and ended.data["receipt"]["stopped_by"]["code"] == "session_stopped", ended.data
            for name, args in (("desktop_observe", {}), ("desktop_act", dict(request_id="c", observation_id=1, steps=[click()]))):
                assert c.call(name, **args).data["code"] == "session_stopped"
        time.sleep(1.5)
        assert app.count() == 0 and app.held() == set()


@test
def emergency_stop():
    """`blooddive stop` works during a drag, and even when the server is frozen mid-press."""
    drag = [{"action": "drag", "x": 600, "y": 400, "to": {"x": 700, "y": 300}}] * 12
    with Sandbox() as box:
        app = box.fixture()
        try:
            for freeze in (False, True):
                with box.client("--allow-input") as c:
                    seen = c.observe()
                    old = len(app.events("button"))
                    waiting = c.begin("desktop_act", request_id="d", observation_id=seen.data["observation_id"], steps=drag)
                    until(lambda: len(app.events("button")) > old and app.held(), "a held button")
                    if freeze:
                        c.p.send_signal(signal.SIGSTOP)
                    t0 = time.monotonic()
                    out = json.loads(cli("stop", "--json").stdout)
                    took = time.monotonic() - t0
                    assert (box.name in out["ended_by_force"]) == freeze, out
                    until(lambda: not app.held(), "release", 1)
                    assert WM != "i3" or not box.x11().pressed()
                    assert took < (1.5 if freeze else 0.5), took
                    if not freeze:
                        ended = Tool(c.wait(waiting))
                        assert ended.data["receipt"]["stopped_by"]["code"] == "session_stopped", ended.data
                    n = len(app.events("button"))
                    # A person resuming does not revive a stopped session.
                    cli("resume")
                    if not freeze:
                        assert c.call("desktop_observe").data["code"] == "session_stopped"
                    time.sleep(0.4)
                    assert len(app.events("button")) == n, "input after the stop"
            cli("stop")
            with box.client("--allow-input") as c:
                assert c.call("desktop_observe").data["code"] == "session_stopped", "a new server ignored the stop"
        finally:
            cli("resume")


def let_go_after_a_crash(box, how):
    """X11 keeps what a killed server pressed. The next stop or session lets go of it."""
    x = box.x11()
    time.sleep(0.2)
    assert x.pressed(), "nothing was left pressed, so this shows nothing"
    t0 = time.monotonic()
    if how == "stop":
        out = json.loads(cli("stop", "--json").stdout)
        cli("resume")
        assert box.name not in out["ended_by_force"] and out["release_not_confirmed"] == [], out
    else:
        with box.client("--allow-input") as c:
            c.observe()
    assert not x.pressed() and time.monotonic() - t0 < 1, x.pressed()


@test
def stuck_key():
    """A server frozen or killed while it holds a key leaves no key pressed."""
    keys = [{"action": "key", "keys": "a"}] * 12
    def key_down(app):
        return any(kind == "key" for kind, _ in app.held())
    with Sandbox() as box:
        app = box.fixture()
        try:
            for end in ("stop", "kill"):
                with box.client("--allow-input") as c:
                    assert not c.act(c.observe(), click(), return_observation=False).bad
                    for _ in range(200):  # A key is down for 12 ms, so freeze until one is.
                        if not c.call("session_status").data["acting"]:
                            c.begin("desktop_act", request_id=f"k{random.getrandbits(40)}", observation_id=c.observe().data["observation_id"], steps=keys, return_observation=False)
                        time.sleep(random.random() * 0.03)
                        c.p.send_signal(signal.SIGSTOP)
                        time.sleep(0.05)
                        if key_down(app):
                            break
                        c.p.send_signal(signal.SIGCONT)
                    assert key_down(app), "never caught a key down"
                    if end == "stop":
                        assert box.name in json.loads(cli("stop", "--json").stdout)["ended_by_force"]
                        cli("resume")
                    else:
                        c.p.kill()
                        c.p.wait()
                        if WM == "i3":
                            let_go_after_a_crash(box, "stop")
                    # Losing the keyboard is not enough: a program may keep repeating a key it saw go down.
                    until(lambda: not app.events("key")[-1]["down"], f"a key-up after {end}", 1)
        finally:
            cli("resume")


@test
def lost_agent_and_lost_server():
    """Closing stdin or killing the server mid-drag leaves nothing pressed."""
    drag = [{"action": "drag", "x": 600, "y": 400, "to": {"x": 700, "y": 300}}] * 12
    with Sandbox() as box:
        app = box.fixture()
        for kill in (False, True):
            with box.client("--allow-input") as c:
                seen = c.observe()
                old = len(app.events("button"))
                c.begin("desktop_act", request_id="d", observation_id=seen.data["observation_id"], steps=drag)
                until(lambda: len(app.events("button")) > old and app.held(), "a held button")
                if kill:
                    c.p.kill()
                    c.p.wait()
                    if WM == "i3":
                        let_go_after_a_crash(box, "new session")
                else:
                    assert c.close() == 0
                until(lambda: not app.held(), "release", 1)
                assert WM != "i3" or not box.x11().pressed()


@test
def authority():
    """What the person did not grant, no tool call gets."""
    with Sandbox() as box:
        app = box.fixture()
        with box.client() as c:
            seen = c.observe()
            assert not seen.data["can_act"]
            assert c.act(seen, click()).data["code"] == "permission_denied"
        assert app.count() == 0
        with Client() as c:
            assert c.call("desktop_observe").data["code"] == "permission_denied"
            assert c.call("desktop_act", request_id="a", observation_id=1, steps=[click()]).data["code"] == "permission_denied"
            assert c.call("session_status").data["mode"] == "none"
        # Pose as a person's own desktop: visible when granted, never controllable. For Hyprland,
        # `looks_at_hyprland` does this.
        if WM == "sway":
            with Client("--desktop", env={**ENV, "SWAYSOCK": str(box.socket), "WAYLAND_DISPLAY": str(box.dir / "run/wayland-1")}) as c:
                seen = c.observe()
                assert seen.picture().at(*PATCH) == app.marker and not seen.data["can_act"]
                assert c.act(seen, click()).data["code"] == "permission_denied"
        assert app.events("button") == []
        for args in (["--allow-input"], ["--desktop", "--allow-input"]):
            done = cli("mcp", *args, ok=False)
            assert done.returncode != 0 and "never controls" in done.stderr and not done.stdout, done
        with box.client("--allow-input") as c:
            c.observe()
            second = cli("mcp", "--sandbox", box.name, "--allow-input", ok=False)
            assert second.returncode == 1 and "[busy]" in second.stderr, second
        with box.client("--allow-input") as c:  # The lock ended with its owner.
            c.observe()


@test
def bad_requests():
    """Malformed and hostile arguments are refused before anything is sent."""
    with Sandbox() as box:
        app = box.fixture()
        with box.client("--allow-input") as c:
            seen = c.observe()
            good = {"action": "wait", "ms": 1}
            for steps in ([], [good] * 13, [click({"x": 1280, "y": 5})], [click({"x": -1, "y": 5})], [click({"x": 1.5, "y": 5})],
                          [{"action": "exec", "text": "id"}], [{"action": "type", "text": "a\nb"}], [{"action": "type", "text": "a" * 257}],
                          [{"action": "key", "keys": "ctrl+nothing"}], [{"action": "wait", "ms": 99999}], [{**good, "sudo": True}], "x"):
                got = c.call("desktop_act", request_id="z", observation_id=seen.data["observation_id"], steps=steps)
                assert got.bad and got.data["code"] == "invalid_argument", (steps, got.data)
            assert c.call("desktop_act", request_id="z", observation_id=999, steps=[good]).data["code"] == "observation_unknown"
            for args in ({"region": {"x": 0, "y": 0, "w": 0, "h": 5}}, {"region": {"x": 1279, "y": 0, "w": 2, "h": 5}}, {"max_width": 0},
                         {"max_width": 99999}, {"format": "bmp"}, {"quality": 0}, {"path": "/etc/passwd"}):
                got = c.call("desktop_observe", **args)
                assert got.bad and got.data["code"] == "invalid_argument", (args, got.data)
            assert c.call("desktop_observe", output="../x").data["code"] == "output_missing"
            assert not c.act(seen, good, request="z").bad, "a refused request used up its id"
        assert app.events("button") == []


@test
def geometry():
    """Regions, scaling and every rotation: the pixel the agent points at is the one it hits."""
    for args in (["--size", "1200x720", "--scale", "1.5"], ["--transform", "90"], ["--transform", "270", "--scale", "1.25"], ["--transform", "180"], ["--size", "3840x2160", "--scale", "2"]):
        with Sandbox(*args) as box:
            app = box.fixture()
            with box.client("--allow-input") as c:
                for ask in ({}, {"max_width": 640, "max_height": 640}, {"region": "patch"}):
                    if ask.get("region"):
                        full, k = c.observe(max_width=4096, max_height=4096), None
                        out = full.data["output"]
                        k = out["scale"]
                        ask = {"region": {"x": int(90 * k), "y": int(90 * k), "w": int(420 * k), "h": int(200 * k)}, "max_width": 300}
                    seen = c.observe(**ask)
                    pic, size, crop, out = seen.picture(), seen.data["image"], seen.data["region"], seen.data["output"]
                    assert (pic.w, pic.h) == (size["width"], size["height"])

                    def place(x, y):  # logical window point to image pixel
                        return (int((x * out["scale"] - crop["x"] + 0.5) * pic.w / crop["w"]), int((y * out["scale"] - crop["y"] + 0.5) * pic.h / crop["h"]))
                    assert pic.at(*place(*PATCH)) == app.marker, (args, ask, place(*PATCH), pic.at(*place(*PATCH)))
                    x, y = place(200, 160)
                    before = app.count()
                    got = c.act(seen, click({"x": x, "y": y}), return_observation=False)
                    assert not got.bad, got.data
                    until(lambda: app.count() == before + 1, f"a click with {args} {ask}")
                    hit = app.events("button")[-1]
                    assert abs(hit["x"] - 200) <= 3 and abs(hit["y"] - 160) <= 3, (args, ask, hit)


@test
def matches_grim():
    """Our capture and grim's agree on every pixel."""
    with Sandbox("--size", "800x600") as box:
        box.fixture()
        box.run("foot")
        time.sleep(0.5)
        run = box.dir / "run"
        cli("sandbox", "run", "--name", box.name, "--", "sh", "-c", f"grim {run}/g.tmp && mv {run}/g.tmp {run}/g.png")
        until(lambda: (run / "g.png").exists(), "grim")
        theirs = Picture((run / "g.png").read_bytes())
        with box.client() as c:
            ours = c.observe().picture()
        assert (ours.w, ours.h) == (theirs.w, theirs.h)
        n, m = ours.n, theirs.n
        for y in range(ours.h):
            assert all(ours.rows[y][i::n] == theirs.rows[y][i::m] for i in range(3)), f"row {y} differs"


@test
def protocol():
    """Both MCP generations; discovery alone never touches a desktop."""
    names = ["desktop_observe", "desktop_act", "session_status", "session_stop"]
    for version in ("2025-06-18", "2025-11-25"):
        with Client(version=version) as c:
            assert c.hello["result"]["protocolVersion"] == version and c.hello["result"]["serverInfo"]["name"] == "blooddive"
            tools = c.ask("tools/list")["result"]["tools"]
            assert [t["name"] for t in tools] == names
            # Some model backends force fields into alphabetical order. What a step does must then come first.
            step = tools[1]["inputSchema"]["properties"]["steps"]["items"]
            assert step["required"] == [min(step["properties"])], step["required"]
            assert "error" in c.ask("no/such")
            assert c.close() == 0
    with Client(modern=True) as c:
        assert "2026-07-28" in json.dumps(c.ask("server/discover")["result"])
        assert [t["name"] for t in c.ask("tools/list")["result"]["tools"]] == names
        assert c.call("session_status").data["mode"] == "none"
    with Client() as c:
        c.p.stdin.write(b"this is not json\n")
        assert not c.call("session_status").bad, "one bad line ended the session"


@test
def modern_generation_controls():
    """The 2026-07-28 generation carries the same see-and-click path."""
    with Sandbox() as box:
        app = box.fixture()
        with box.client("--allow-input", modern=True) as c:
            seen = c.observe(format="jpeg", quality=80)
            assert seen.mime == "image/jpeg" and seen.image[:3] == b"\xff\xd8\xff"
            assert not c.act(seen, click()).bad
            assert app.count() == 1


@test
def compositor_dies():
    """Losing the compositor gives a refusal, not a hang, and voids old observations."""
    with Sandbox() as box:
        box.fixture()
        with box.client("--allow-input") as c:
            seen = c.observe()
            os.kill(box.init, signal.SIGKILL)
            t0 = time.monotonic()
            got = c.act(seen, click())
            # Refused, or, if it began before the kill took effect, reported as unknown.
            assert got.bad and (got.data.get("code") in ("desktop_lost", "no_desktop") or got.data["receipt"]["outcome"] == "uncertain"), got.data
            assert c.call("desktop_observe").bad and time.monotonic() - t0 < 5
            assert c.close() == 0
        until(lambda: not os.path.exists(f"/proc/{box.init}"), "the sandbox's end")
        again = cli("sandbox", "start", "--name", box.name, ok=False)
        assert again.returncode == 1 and "stop --name" in again.stderr


@test
def compositor_hangs():
    """A frozen compositor costs one deadline, never the session's ability to stop."""
    with Sandbox() as box:
        box.fixture()
        with box.client("--allow-input") as c:
            for comm in {"sway": ["sway"], "hyprland": ["Hyprland"], "i3": ["i3", "Xvfb"]}[WM]:
                c.observe()
                wm = box.one(comm)
                os.kill(wm, signal.SIGSTOP)
                try:
                    waiting = c.begin("desktop_observe")
                    t0 = time.monotonic()
                    assert c.call("session_status").data["can_observe"] and time.monotonic() - t0 < 0.5
                    got = Tool(c.wait(waiting))
                    assert got.data["code"] == "deadline_exceeded" and time.monotonic() - t0 < 4, got.data
                finally:
                    os.kill(wm, signal.SIGCONT)
                until(lambda: not c.call("desktop_observe").bad, "recovery")


@test
def sandbox_walls():
    """A sandboxed program finds no way back to the person's files, display or BloodDive's records."""
    with Sandbox() as box:
        out = box.dir / "run" / "probe.txt"
        script = ('{ env; echo ---; ls -A "$1"; echo ---; ls -A /run/user 2>&1; ls /tmp/.X11-unix 2>&1; echo ---; '
                  'ls /sys/class/net 2>/dev/null; cat /proc/net/dev | tail -n +3 | cut -d: -f1; echo ---; '
                  'ls "$3"; echo ---; uname -n; echo ---; '
                  'for d in /mnt /media /root; do [ ! -e $d ] || ls -A $d; done; echo ---; ls /dev/dri 2>/dev/null; } > "$XDG_RUNTIME_DIR/p" 2>&1; mv "$XDG_RUNTIME_DIR/p" "$2"')
        cli("sandbox", "run", "--name", box.name, "--", "sh", "-c", script, "sh", os.environ["HOME"], str(out), str(box.dir))
        until(out.exists, "the probe")
        env, home, run, net, beside, host, hidden, cards = out.read_text().split("---\n")
        assert "DBUS" not in env and "SSH" not in env and (WM == "i3" or "DISPLAY=:" not in env) and (WM != "i3" or "WAYLAND" not in env.upper()), env
        allowed = ROOT.relative_to(os.environ["HOME"]).parts[0] if ROOT.is_relative_to(os.environ["HOME"]) else ""
        assert home.split() in ([], [allowed]), home
        # labwc, which Hyprland runs in, makes an X socket of its own in the sandbox's empty /tmp. An i3
        # sandbox has its own X server there, and nothing else.
        x = {w for w in run.split() if w[0] == "X" and w[1:].isdigit()}
        assert (x == {"X0"} if WM == "i3" else "X0" not in run or WM == "hyprland") and beside.split() == ["run"], (run, beside)
        cards = cards.split()
        assert cards == [] if WM != "hyprland" else len(cards) == 1 and cards[0].startswith("renderD"), cards
        assert host.strip() == "sandbox"
        allowed = ROOT.parts[2] if ROOT.parts[1] in ("mnt", "media", "root") else ""
        assert hidden.split() in ([], [allowed]), hidden
        # Deleting the sandbox must not follow a link it planted.
        with tempfile.TemporaryDirectory() as d:
            keep = pathlib.Path(d) / "keep"
            keep.write_text("mine")
            cli("sandbox", "run", "--name", box.name, "--", "ln", "-s", d, str(box.dir / "run/link"))
            until(lambda: (box.dir / "run/link").is_symlink(), "the link")
            cli("sandbox", "stop", "--name", box.name)
            assert keep.read_text() == "mine" and not box.dir.exists()


@test
def hostile_compositor():
    """A program in the sandbox that takes over its sockets gets refusals, not a hang or a crash."""
    for trick, codes in {"globals": ["desktop_lost"], "events": ["desktop_lost", "deadline_exceeded"], "silence": ["deadline_exceeded"], "huge": ["desktop_lost"], "many": ["desktop_lost"], "junk": ["desktop_lost"], **({"garbage": ["desktop_lost"], "short": ["deadline_exceeded"]} if WM == "i3" else {})}.items():
        with Sandbox("--share", str(ROOT / "tests")) as box:
            cli("sandbox", "run", "--name", box.name, "--", "/usr/bin/python3", str(ROOT / "tests/evil.py"), trick)
            until((box.dir / "run/ready").exists, trick)
            with box.client("--allow-input") as c:
                t0 = time.monotonic()
                got = c.call("desktop_observe")
                took = time.monotonic() - t0
                assert got.bad and got.data["code"] in codes and took < 5, (trick, got.data, took)
                peak = int(next(l for l in open(f"/proc/{c.p.pid}/status") if l.startswith("VmHWM")).split()[1])
                assert peak < 300_000, f"{trick}: {peak} KB"
                assert c.close(5) == 0


class FakeHyprland:
    """Answers as Hyprland does, or as `reply` does, for a desktop whose pixels a sandbox draws."""

    def __init__(self, box, reply=None):
        self.asked, self.reply = [], reply or self.honest
        d = pathlib.Path(os.environ["XDG_RUNTIME_DIR"]) / "hypr/fake"
        d.mkdir(parents=True, exist_ok=True)
        path = d / ".socket.sock"
        path.unlink(missing_ok=True)
        self.env = {**ENV, "HYPRLAND_INSTANCE_SIGNATURE": "fake", "WAYLAND_DISPLAY": str(box.dir / "run/wayland-1")}
        self.s = socket.socket(socket.AF_UNIX)
        self.s.bind(str(path))
        self.s.listen(8)
        threading.Thread(target=self.serve, daemon=True).start()

    def honest(self, c, ask):
        space = {"address": "1", "id": 1, "type": "normal", "name": "1"}
        c.sendall(json.dumps({
            b"j/monitors": [{"id": 0, "name": "HEADLESS-1", "width": 1280, "height": 720, "x": 0, "y": 0, "scale": 1, "transform": 0, "focused": True, "activeWorkspace": space}],
            b"j/clients": [{"address": "0xabc", "stableId": "1f", "mapped": True, "hidden": False, "visible": True, "at": [0, 0], "size": [1280, 720], "workspace": space, "monitor": 0, "class": "it", "title": "secret", "focusHistoryID": 0}],
        }[ask]).encode())

    def serve(self):
        with contextlib.suppress(OSError):
            while True:
                threading.Thread(target=self.one, args=(self.s.accept()[0],), daemon=True).start()

    def one(self, c):
        with c, contextlib.suppress(OSError):
            self.asked.append(c.recv(4096))
            self.reply(c, self.asked[-1])

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.s.close()


@test
def looks_at_hyprland():
    """Every way to look works from Hyprland's facts, asking only the two harmless questions."""
    with Sandbox() as box, FakeHyprland(box) as hypr:
        app = box.fixture()
        def ask(*args):
            return subprocess.run([BIN, *args], env=hypr.env, capture_output=True, text=True, timeout=20)
        assert "Hyprland and Wayland answer" in ask("doctor").stdout
        assert json.loads(ask("outputs", "--json").stdout)[0]["name"] == "HEADLESS-1"
        (w,) = json.loads(ask("windows", "--json").stdout)
        assert w["app_id"] == "it" and w["id"] == 0x1f and "secret" not in str(w)
        shot = box.dir / "shot.png"
        assert ask("screenshot", str(shot)).returncode == 0
        assert Picture(shot.read_bytes()).at(*PATCH) == app.marker
        shot.unlink()
        with Client("--desktop", env=hypr.env) as c:
            seen = c.observe()
            assert seen.picture().at(*PATCH) == app.marker and seen.data["windows"][0]["focused"]
            assert c.act(seen, click()).data["code"] == "permission_denied"
        assert set(hypr.asked) == {b"j/monitors", b"j/clients"}, set(hypr.asked)
        for change in ({"SWAYSOCK": "/x"}, {"HYPRLAND_INSTANCE_SIGNATURE": ""}, {"HYPRLAND_INSTANCE_SIGNATURE": "../up"}, {"WAYLAND_DISPLAY": ""}):
            done = subprocess.run([BIN, "outputs"], env={**hypr.env, **change}, capture_output=True, text=True, timeout=20)
            assert done.returncode == 1 and "[no_desktop]" in done.stderr, (change, done)


@test
def hostile_hyprland():
    """A false Hyprland gets a refusal within the deadline, and bounded memory."""
    def endless(c, ask):
        while True:
            c.sendall(b" " * 65536)

    def drip(c, ask):
        while True:
            c.sendall(b"[")
            time.sleep(0.2)

    tricks = {
        "junk": (lambda c, ask: c.sendall(b"\xff" * 5000), "desktop_lost"),
        "closes": (lambda c, ask: None, "desktop_lost"),
        "deep": (lambda c, ask: c.sendall(b"[" * 1_000_000), "desktop_lost"),
        "many": (lambda c, ask: c.sendall(b"[" + b",".join([b'{"address":"0x1"}'] * 60_000) + b"]"), "desktop_lost"),
        "endless": (endless, "resource_limit"),
        "drip": (drip, "deadline_exceeded"),
        "silence": (lambda c, ask: c.recv(1), "deadline_exceeded"),
    }
    with Sandbox() as box:
        for trick, (reply, code) in tricks.items():
            with FakeHyprland(box, reply) as hypr, Client("--desktop", env=hypr.env) as c:
                t0 = time.monotonic()
                got = c.call("desktop_observe")
                took = time.monotonic() - t0
                assert got.bad and got.data["code"] == code and took < 5, (trick, got.data, took)
                peak = int(next(l for l in open(f"/proc/{c.p.pid}/status") if l.startswith("VmHWM")).split()[1])
                assert peak < 300_000, f"{trick}: {peak} KB"
                assert c.close(5) == 0


class Desk:
    """One of two desktops in `two_desktops`: a window that logs clicks beside a terminal that keeps
    every line it reads. Key codes would prove nothing, because each session numbers its own."""

    def __init__(self, box, name, marker):
        self.box, self.name, self.sent, self.spans = box, name, [], []
        self.app = box.fixture(marker)
        self.lines = box.dir / "run/lines"
        box.run("foot", "sh", "-c", f'while read -r line; do printf "%s\\n" "$line" >> {self.lines}; done')
        time.sleep(0.3)
        self.at = {w["app_id"]: w["logical"] for w in box.windows()}

    def play(self, client, rounds, other, together=None):
        """Looks, clicks and types. Returns the pictures that were not this desktop's."""
        window, terminal, wrong = self.at["blooddive-fixture"], self.at["foot"], []

        def look(got):
            assert not got.bad, got.data
            pic = got.picture()
            colours = {pic.at(x, y) for x in range(0, pic.w, 5) for y in range(0, pic.h, 5)}
            if self.app.marker not in colours or other in colours:
                wrong.append(got.data)
            got.data = got.data.get("observation", got.data)
            return got

        for n in range(rounds):
            if together:
                together.wait(20)
            t0 = time.monotonic()
            # A quarter of the size, to keep this reader of pictures fast. Pixel p is point 4p + 2.
            seen = look(client.observe(max_width=320, max_height=180))
            x, y = window["x"] // 4 + random.randint(2, 20), window["y"] // 4 + random.randint(2, window["height"] // 4 - 4)  # Left of the button.
            text = f"{self.name}-{n}-{random.getrandbits(32):08x}"
            self.sent.append(((4 * x + 2 - window["x"], 4 * y + 2 - window["y"]), text))
            seen = look(client.act(seen, click({"x": x, "y": y})))
            seen = look(client.act(seen, click({"x": (terminal["x"] + terminal["width"] // 2) // 4, "y": (terminal["y"] + terminal["height"] // 2) // 4})))
            look(client.act(seen, {"action": "type", "text": text}, {"action": "key", "keys": "enter"}))
            self.spans.append((t0, time.monotonic()))
        return wrong

    def got(self):
        """Every press and every line that arrived here, whoever sent it."""
        clicks = [(e["x"], e["y"]) for e in self.app.events("button") if e["down"]]
        return clicks, self.lines.read_text().split() if self.lines.exists() else []

    def as_sent(self):
        return [at for at, _ in self.sent], [text for _, text in self.sent]


# Runs in one sandbox and tries to reach the other. What it should look for comes in a file, because
# it also searches the command lines of every process it can see, its own among them.
REACH = """
import json, os, pathlib, socket
run = pathlib.Path(os.environ["XDG_RUNTIME_DIR"])
own, text, pids, theirs = json.loads((run / "ask").read_text())
mine = [pathlib.Path.home() / "two-desktops", pathlib.Path("/tmp/two-desktops")]
def opens(path):
    s = socket.socket(socket.AF_UNIX)
    try:
        s.connect(path)
        return True
    except OSError:
        return False
def signals(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False
before = [p.read_text() for p in mine if p.exists()]
for p in mine: p.write_text(text)
seen = [pathlib.Path("/proc", p, "cmdline").read_bytes().decode() for p in os.listdir("/proc") if p.isdigit()]
out = dict(own=opens(own), before=before, files=[p.read_text() for p in mine], sockets=[p for p in theirs if opens(p) or os.path.exists(p)],
           signalled=[p for p in pids if signals(p)], seen=" ".join(seen))
(run / "reach.part").write_text(json.dumps(out)); (run / "reach.part").rename(run / "reach")
"""


@test
def two_desktops():
    """Two agents at work at once see and reach only their own desktop."""
    rounds = 20
    with Sandbox() as one, Sandbox() as two:
        a, b = Desk(one, "A", "c02060"), Desk(two, "B", "20a040")
        with one.client("--allow-input") as ca, two.client("--allow-input") as cb:
            together = threading.Barrier(2)
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                jobs = [pool.submit(a.play, ca, rounds, b.app.marker, together), pool.submit(b.play, cb, rounds, a.app.marker, together)]
                assert [j.result() for j in jobs] == [[], []], "a picture showed the wrong desktop"
            assert all(x[0] < y[1] and y[0] < x[1] for x, y in zip(a.spans, b.spans)), "the two did not act at the same time"
            for d in (a, b):
                until(lambda: d.got() == d.as_sent(), f"{d.name}'s own clicks and lines, and no others: {d.got()} {d.as_sent()}")

            # The same number names a picture in each session. A number only A has is nothing to B.
            sa, sb = ca.observe(), cb.observe()
            assert sa.data["observation_id"] == sb.data["observation_id"]
            for _ in range(3):
                sa = ca.observe()
            quiet = b.got()
            assert cb.act(sa, click()).data["code"] == "observation_unknown"
            time.sleep(0.2)
            assert b.got() == quiet and a.got() == a.as_sent()

            # Programs. Both write the same two paths, so a shared one would show.
            for me, it in ((a, b), (b, a)):
                theirs = [str(it.box.socket), str(it.box.dir / "run/wayland-1")]
                (me.box.dir / "run/ask").write_text(json.dumps([str(me.box.dir / "run/wayland-1"), me.name, it.box.processes(), theirs]))
                cli("sandbox", "run", "--name", me.box.name, "--", "/usr/bin/python3", "-c", REACH)
                until((me.box.dir / "run/reach").exists, "the probe")
                r = json.loads((me.box.dir / "run/reach").read_text())
                assert r["own"] and r["files"] == [me.name] * 2 and me.box.name in r["seen"], r  # The probe can find what is there.
                assert r["before"] == [] and r["sockets"] == [] and r["signalled"] == [] and it.box.name not in r["seen"], r

            # Ending A leaves B at work.
            assert ca.call("session_stop").data["stopped"]
            ca.close()
            cli("sandbox", "stop", "--name", one.name)
            assert b.play(cb, 2, a.app.marker) == []
            until(lambda: b.got() == b.as_sent(), "B's work after A ended")


@test
def two_desktops_can_fail():
    """The comparisons in `two_desktops` notice when an agent has the wrong desktop."""
    with Sandbox() as one, Sandbox() as two:
        a, b = Desk(one, "A", "c02060"), Desk(two, "B", "20a040")
        with one.client("--allow-input") as wrong:
            assert len(b.play(wrong, 2, a.app.marker)) == 2 * 4  # Every picture of both rounds.
        time.sleep(0.3)
        clicks, lines = b.as_sent()
        assert b.got() == ([], []) and a.got() == (clicks, lines), (a.got(), b.got())


@test
def swapped_socket():
    """A sandbox that points its sockets at another desktop reaches neither it nor its programs."""
    with Sandbox() as box, Sandbox() as other:
        app, proof = other.fixture(), other.dir / "run/proof"
        for mine, theirs in ((box.screen, other.screen), (box.socket, other.socket)):
            cli("sandbox", "run", "--name", box.name, "--", "ln", "-sf", str(theirs), str(mine))
            until(mine.is_symlink, "the link")
            with box.client("--allow-input") as c:
                assert c.call("desktop_observe").data["code"] == "desktop_lost"
        done = cli("sandbox", "run", "--name", box.name, "--", "touch", str(proof), ok=False)
        assert done.returncode == 1 and "[desktop_lost]" in done.stderr, done
        time.sleep(0.3)
        assert not proof.exists() and app.events("button") == []


@test
def no_host_network():
    """Not even abstract sockets, which X11 and D-Bus use and no file permission guards."""
    with socket.socket(socket.AF_UNIX) as host, Sandbox() as box:
        name = f"\0bd-test-{box.name}"
        host.bind(name)
        host.listen(1)
        with socket.socket(socket.AF_UNIX) as probe:
            probe.connect(name)  # Reachable from out here.
        out = box.dir / "run/net"
        code = f"import socket, os; s = socket.socket(socket.AF_UNIX); r = s.connect_ex({name!r}); open({str(out)!r} + '.t', 'w').write(str(r)); os.rename({str(out)!r} + '.t', {str(out)!r})"
        cli("sandbox", "run", "--name", box.name, "--", "/usr/bin/python3", "-c", code)
        until(out.exists, "the probe")
        assert int(out.read_text()) == errno.ECONNREFUSED, out.read_text()


@test
def new_output():
    """An output plugged in during a session can be observed without starting over."""
    with Sandbox() as box, box.client() as c:
        c.observe()
        if WM == "sway":
            subprocess.run(["swaymsg", "create_output"], env={**ENV, "SWAYSOCK": str(box.socket)}, stdout=subprocess.DEVNULL, check=True)
        else:
            with socket.socket(socket.AF_UNIX) as s:
                s.connect(str(box.dir / "hypr/.socket.sock"))
                s.sendall(b"output create headless EXTRA")
                assert s.recv(99) == b"ok"
        until(lambda: c.observe().data["other_outputs"], "the new output")
        seen = c.observe()
        assert c.observe(output=seen.data["other_outputs"][0]).data["output"]["name"] != seen.data["output"]["name"]


def tell_i3(box, words):
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(box.socket))
        s.sendall(b"i3-ipc" + struct.pack("<II", len(words), 0) + words.encode())
        size = struct.unpack("<I", s.recv(14, socket.MSG_WAITALL)[6:10])[0]
        assert b'"success":true' in s.recv(size, socket.MSG_WAITALL)


@test
def looks_at_i3():
    """An i3 sandbox shows its real pixels and windows."""
    for args in (["--scale", "2"], ["--transform", "90"], ["--outputs", "2"]):
        assert "[invalid_argument]" in cli("sandbox", "start", "--wm", "i3", *args, ok=False).stderr
    with Sandbox("--size", "1366x768", wm="i3") as box:
        app = box.fixture()
        (w,) = box.windows()
        assert w["visible"] and w["focused"] and w["app_id"] == "blooddive-fixture" and "secret" not in json.dumps(w), w
        with box.client() as c:
            seen = c.observe(max_width=1366)
            pic = seen.picture()
            assert (pic.w, pic.h) == (1366, 768) and not seen.data["can_act"]
            # Every pixel, edges included.
            for x, y, want in ((400, 100, app.marker), (499, 199, app.marker), (399, 100, (0xE8,) * 3), (500, 199, (0xE8,) * 3), (*BUTTON.values(), (0x3F, 0x7F, 0xDF)), (1365, 767, (0xE8,) * 3)):
                assert pic.at(x, y) == want, (x, y, pic.at(x, y))
            assert [(w["app_id"], w["focused"]) for w in seen.data["windows"]] == [("blooddive-fixture", True)]
            assert c.act(seen, click()).data["code"] == "permission_denied"
            assert c.call("desktop_observe", cursor=True).data["code"] == "unsupported_capability"

            other = box.fixture()
            tell_i3(box, "layout tabbed")
            assert [w["visible"] for w in box.windows()] == [False, True]
            until(lambda: c.observe(max_width=1366).picture().at(450, 150 + box.windows()[1]["logical"]["y"]) == other.marker, "the tab in front")
            tell_i3(box, "layout splith")
            tell_i3(box, "[class=blooddive-fixture] move container to workspace 2")
            assert [(w["visible"], w["focused"], w["workspace"]) for w in box.windows()] == [(False, False, "2")] * 2
            seen = c.observe()
            assert seen.data["windows"] == [] and seen.picture().at(*PATCH) == (0, 0, 0)
        checks = {c["name"]: c["ok"] for c in json.loads(cli("doctor", "--sandbox", box.name, "--json").stdout)["checks"]}
        assert checks["Xvfb"] and checks["i3"] and checks[f"sandbox {box.name}"] and "zwlr_screencopy_manager_v1" not in checks, checks
        # The sandbox ends with either program, so none is left half alive.
    for comm in ("Xvfb", "i3"):
        with Sandbox(wm="i3") as box, box.client() as c:
            c.observe()
            cli("sandbox", "run", "--name", box.name, "--", "sleep", "600")  # Needs neither of them.
            os.kill(box.one(comm), signal.SIGKILL)
            until(lambda: not os.path.exists(f"/proc/{box.init}"), f"the sandbox's end without {comm}")
            assert c.call("desktop_observe").data["code"] in ("desktop_lost", "no_desktop")


@test
def types_in_i3():
    """Under i3 a program gets exactly the text asked for, and a wrong character is refused rather than typed."""
    def typed(c, app, text):
        old = len(app.text())
        got = c.act(c.observe(), {"action": "type", "text": text}, return_observation=False)
        assert not got.bad, got.data
        until(lambda: len(app.text()) >= old + len(text), text, 15)
        assert app.text()[old:] == text, app.text()[old:]

    with Sandbox(wm="i3") as box:
        app = box.fixture()
        x = box.x11()
        with box.client("--allow-input") as c:
            assert not c.act(c.observe(), click(), return_observation=False).bad
            usual = {code: syms for code, syms in x.keyboard().items() if 0x20 <= syms[0] < 0x7F or 0xFF50 <= syms[0] <= 0xFF57 or 0xFFBE <= syms[0] <= 0xFFC9 or syms[0] in (0xFF08, 0xFF09, 0xFF0D, 0xFF1B, 0xFF63, 0xFF67, 0xFFFF)}
            typed(c, app, "Grüße, 世界 🙂")
            typed(c, app, "".join(map(chr, range(0x20, 0x7F))))
            typed(c, app, "".join(chr(0x4E00 + i) for i in range(120)))
            typed(c, app, "".join(chr(0x5E00 + i) for i in range(120)) + "ÜüẞßÉé")
            assert {code: x.keyboard()[code] for code in usual} == usual, "a key an agent can name was changed"
            many = c.act(c.observe(), {"action": "type", "text": "".join(chr(0x6E00 + i) for i in range(250))})
            assert many.data["receipt"]["stopped_by"]["code"] == "unsupported_capability", many.data
            old = len(app.events("key"))
            assert not c.act(c.observe(), *[{"action": "key", "keys": k} for k in ("tab", "ctrl+a", "ctrl+shift+t", "alt+left", "super+plus", "f5")]).bad
            keys = [e for e in app.events("key")[old:] if e["down"] and x.keyboard()[e["code"]][0] not in (0xFFE1, 0xFFE3, 0xFFE9, 0xFFEB)]
            assert [(hex(x.keyboard()[e["code"]][e["state"] & 1]), e["state"]) for e in keys] == [
                ("0xff09", 0), ("0x61", 4), ("0x54", 5), ("0xff51", 8), ("0x2b", 65), ("0xffc2", 0)], keys

            # A modifier some program locked, or a switched layout, would change every character.
            x.send(100, 1, struct.pack("<BBxxIIII", 38, 4, 0x61, 0x41, 0x6C6, 0x6E6))  # The A key gets a second, Cyrillic layout.
            for lock in (dict(modifiers=2), dict(group=1), dict(modifiers=1)):
                x.lock(**lock)
                old = len(app.events("key"))
                for step in ({"action": "type", "text": "a"}, {"action": "key", "keys": "a"}):
                    got = c.act(c.observe(), step, return_observation=False)
                    assert got.bad and got.data["receipt"]["stopped_by"]["code"] == "unsupported_capability", (lock, got.data)
                assert len(app.events("key")) == old, lock
            x.lock()
            typed(c, app, "fine")
        assert not x.pressed()
    # A program that looks at its keys late still reads the characters that were typed.
    with Sandbox(wm="i3") as box:
        app = box.fixture(None, "0.01")
        with box.client("--allow-input") as c:
            typed(c, app, "Größe 世界 " * 4)


@contextlib.contextmanager
def starved(pid):
    """Leaves a process only what a busy one spares of a single processor, so that it loses races it usually wins."""
    cpu = {min(os.sched_getaffinity(0))}
    busy = subprocess.Popen([sys.executable, "-c", "import time\nwhile time.monotonic() < %f: pass" % (time.monotonic() + 30)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            preexec_fn=lambda: os.sched_setaffinity(0, cpu))
    try:
        os.sched_setaffinity(pid, cpu)
        os.sched_setscheduler(pid, os.SCHED_IDLE, os.sched_param(0))
        yield
    finally:
        busy.terminate()
        busy.wait()


@test
def i3_keeps_up():
    """Input goes to the window the agent saw: the check waits for i3, and knows a window from its successor."""
    with Sandbox(wm="i3") as box:
        apps = [box.fixture(), box.fixture()]
        with box.client("--allow-input") as c, starved(box.one("i3")):
            for n in range(20):
                seen = c.observe()
                there = next(w["area"] for w in seen.data["windows"] if not w["focused"])
                got = c.act(seen, click({"x": there["x"] + 20, "y": there["y"] + 20}), {"action": "type", "text": "a"}, return_observation=False)
                why = got.data["receipt"]
                assert why["outcome"] == "partial" and why["steps_done"] == 1 and why["stopped_by"]["code"] == "stale_context", (n, got.data)
            assert not apps[0].text() + apps[1].text()
    with Sandbox(wm="i3") as box:
        ids, reused = [], False
        while not reused and len(ids) < 20:  # X usually gives the next window the same number, but not always.
            box.fixture()
            ids.append(box.windows()[0]["id"])
            reused = len({i & 0xFFFFFFFF for i in ids}) < len(ids)
            for p in box.processes():
                with contextlib.suppress(OSError):
                    if b"xwindow" in pathlib.Path(f"/proc/{p}/cmdline").read_bytes():
                        os.kill(p, signal.SIGKILL)
            until(lambda: not box.windows(), "the window to close")
        assert reused and len(set(ids)) == len(ids), ids


@test
def stop_with_a_frozen_x_server():
    """A stop never claims a release that the X server did not confirm, and is not held up by it."""
    with Sandbox(wm="i3") as box, Sandbox(wm="i3") as other:
        app, x, y = box.fixture(), box.x11(), other.x11()
        y.fake(2, 38)
        y.fake(4, 1)
        assert y.pressed() == {("key", 38), ("button", 1)}
        x.fake(4, 1)
        server = box.one("Xvfb")
        try:
            os.kill(server, signal.SIGSTOP)
            t0 = time.monotonic()
            done = cli("stop", "--json", ok=False)
            assert time.monotonic() - t0 < 1.5
            assert done.returncode == 1 and json.loads(done.stdout)["release_not_confirmed"] == [box.name], done
            assert not y.pressed(), "a frozen sandbox kept another one from letting go"
            assert box.name in cli("stop", ok=False).stdout
            os.kill(server, signal.SIGCONT)
            assert json.loads(cli("stop", "--json").stdout)["release_not_confirmed"] == []
            assert not x.pressed()
        finally:
            with contextlib.suppress(OSError):
                os.kill(server, signal.SIGCONT)
            cli("resume")
        # With i3 frozen nobody can tell where a key would go, so the click is uncertain and nothing follows it.
        with box.client("--allow-input") as c:
            seen, wm = c.observe(), box.one("i3")
            try:
                os.kill(wm, signal.SIGSTOP)
                got = c.act(seen, click(), {"action": "type", "text": "a"}, return_observation=False)
                assert got.bad and got.data["code" if "code" in got.data else "receipt"], got.data
            finally:
                os.kill(wm, signal.SIGCONT)
            assert not app.text()
            until(lambda: not x.pressed(), "the release")
            fresh = c.observe()
            assert not c.act(fresh, click(), return_observation=False).bad


@test
def stubborn_files():
    """A locked directory cannot keep a sandbox from being removed."""
    with Sandbox() as box:
        run = box.dir / "run"
        cli("sandbox", "run", "--name", box.name, "--", "sh", "-c", f"mkdir -p {run}/a/b && chmod 0 {run}/a && touch {run}/done")
        until((run / "done").exists, "the locked directory")
        cli("sandbox", "stop", "--name", box.name)
        assert not box.dir.exists()


@test
def command_line():
    """Exit codes and JSON that scripts can rely on."""
    assert json.loads(cli("self-check", "--json").stdout)["ok"]
    assert json.loads(cli("sandbox", "status", "--json").stdout) is not None
    assert cli("nonsense", ok=False).returncode == 2
    assert "[invalid_argument]" in cli("sandbox", "start", "--wm", "i4", ok=False).stderr
    if not os.path.exists("/dev/dri"):
        assert "needs a graphics card" in cli("sandbox", "start", "--wm", "hyprland", ok=False).stderr
    for name in ("../x", "A", "", "-x", "a" * 33):
        assert cli("sandbox", "start", f"--name={name}", ok=False).returncode != 0
    assert cli("windows", "--sandbox", "nosuch", ok=False).returncode == 1
    doctor = cli("doctor", "--json", ok=False)
    assert {"sway", "bwrap"} <= {c["name"] for c in json.loads(doctor.stdout)["checks"]}
    for agent in ("opencode", "opencode-v2", "claude"):
        assert BIN in json.dumps(json.loads(cli("connect", agent).stdout)) and "--allow-input" not in cli("connect", agent).stdout
    import tomllib
    assert tomllib.loads(cli("connect", "codex", "--allow-input").stdout)["mcp_servers"]["blooddive"]["args"][-1] == "--allow-input"


def alone(t):
    """Runs one test in this process. The runner gave it a private runtime directory."""
    t()
    left = [p.name for p in RUNTIME.glob("*") if p.is_dir()] if RUNTIME.exists() else []
    assert not left, f"left behind: {left}"


def apart(t):
    """Runs one test in its own process and runtime directory, so tests cannot meet each other
    or the person's own sessions."""
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="bdt-", dir=os.environ["XDG_RUNTIME_DIR"]) as d:
        p = subprocess.run([sys.executable, __file__, "--alone", t.__name__], env={**os.environ, "XDG_RUNTIME_DIR": d}, capture_output=True, text=True)
    return t.__name__, p.returncode == 0, time.monotonic() - t0, p.stdout + p.stderr


if __name__ == "__main__":
    if sys.argv[1:2] == ["--alone"]:
        alone({t.__name__: t for t in TESTS}[sys.argv[2]])
        sys.exit()
    chosen = [t for t in TESTS if not sys.argv[1:] or t.__name__ in sys.argv[1:]]
    failed = 0
    with concurrent.futures.ThreadPoolExecutor(min(6, (os.cpu_count() or 2) // 2 or 1)) as pool:
        for name, ok, took, text in pool.map(apart, chosen):
            failed += not ok
            print(f"{'ok  ' if ok else 'FAIL'}  {name}  {took:.1f} s" + ("" if ok else f"\n{text}"), flush=True)
    print(f"{len(chosen) - failed} passed, {failed} failed")
    sys.exit(1 if failed or not chosen else 0)
