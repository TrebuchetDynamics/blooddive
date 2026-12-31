#!/usr/bin/env python3
"""Looks at a real Hyprland. It opens its own, inside a headless labwc, in a private directory, and
never the one you may be using. Hyprland needs a graphics card: without one this exits 77, a skip.

Usage: tests/hyprland.py
"""
import contextlib, glob, json, os, pathlib, shutil, signal, subprocess, sys, tempfile, time

nodes = [n for n in sorted(glob.glob("/dev/dri/renderD*")) if os.access(n, os.R_OK | os.W_OK)]
missing = [p for p in ("Hyprland", "labwc", "grim") if not shutil.which(p)]
if not nodes or missing:
    print(f"skipped: {'needs ' + ', '.join(missing) if missing else 'no graphics card to draw with'}")
    sys.exit(77)

# A socket path holds 107 characters and Hyprland's instance name takes 62, so this must be short.
HOME = pathlib.Path(tempfile.mkdtemp(prefix="h", dir="/tmp"))
os.environ["XDG_RUNTIME_DIR"] = str(HOME)
import kit
from kit import *

CONFIG = """
hl.monitor({ output = "", mode = "1200x720@60", position = "0x0", scale = 1.5 })
hl.monitor({ output = "TURNED", mode = "800x640@60", position = "800x0", scale = 1, transform = 1 })
hl.monitor({ output = "OVER", mode = "800x640@60", position = "1440x0", scale = 1, transform = 2 })
hl.monitor({ output = "LEFT", mode = "800x640@60", position = "2240x0", scale = 1.25, transform = 3 })
hl.config({
  general = { gaps_in = 0, gaps_out = 0, border_size = 0 }, animations = { enabled = false },
  misc = { disable_hyprland_logo = true, disable_splash_rendering = true, force_default_wallpaper = 0 },
  ecosystem = { enforce_permissions = true, no_update_news = true, no_donation_nag = true },
})
hl.permission("HERE/deny", "screencopy", "deny")
hl.permission("HERE/ask", "screencopy", "ask")
hl.permission("HERE/allow", "screencopy", "allow")
hl.permission("/usr/(bin|local/bin)/grim", "screencopy", "allow")
"""


@contextlib.contextmanager
def hyprland():
    """A running Hyprland; gives the environment its programs get."""
    base = {"PATH": os.environ["PATH"], "HOME": str(HOME), "XDG_RUNTIME_DIR": str(HOME)}
    (HOME / "hypr.lua").write_text(CONFIG.replace("HERE", str(HOME)))
    for name in ("deny", "ask", "allow"):
        shutil.copy(BIN, HOME / name)  # Hyprland's rules name the program's file.
    # A copy has no file capabilities, which a container may be unable to grant.
    shutil.copy(shutil.which("labwc"), HOME / "labwc")
    running = []

    def begin(name, argv, env):
        running.append(subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=open(HOME / f"{name}.log", "w"), stderr=subprocess.STDOUT, start_new_session=True))

    try:
        begin("labwc", [HOME / "labwc"], {**base, "WLR_BACKENDS": "headless", "WLR_LIBINPUT_NO_DEVICES": "1", "WLR_RENDER_DRM_DEVICE": nodes[0]})
        until((HOME / "wayland-0").exists, "labwc", 10)
        begin("hyprland", ["Hyprland", "--config", HOME / "hypr.lua"], {**base, "WAYLAND_DISPLAY": "wayland-0", "HYPRLAND_NO_SD_VARS": "1"})
        until(lambda: list(HOME.glob("hypr/*/.socket.sock")) and list(HOME.glob("wayland-[1-9]")), "Hyprland", 15)
        yield {**base, "HYPRLAND_INSTANCE_SIGNATURE": next(HOME.glob("hypr/*/.socket.sock")).parent.name, "WAYLAND_DISPLAY": next(HOME.glob("wayland-[1-9]")).name}
    except BaseException:
        for log in HOME.glob("*.log"):
            print(f"--- {log.name}\n{log.read_text(errors='replace')[-1500:]}")
        raise
    finally:
        for p in reversed(running):
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()
        shutil.rmtree(HOME, ignore_errors=True)


def same(ours, theirs):
    assert (ours.w, ours.h) == (theirs.w, theirs.h), ((ours.w, ours.h), (theirs.w, theirs.h))
    for y in range(ours.h):
        assert all(ours.rows[y][i::ours.n] == theirs.rows[y][i::theirs.n] for i in range(3)), f"row {y} differs"


def main():
    with hyprland() as env:
        def ctl(*args):
            return subprocess.run(["hyprctl", *args], env=env, capture_output=True, text=True, check=True).stdout

        def blood(name, *args, ok=True):
            done = subprocess.run([HOME / name, *args], env=env, capture_output=True, text=True, timeout=20)
            assert not ok or done.returncode == 0, done
            return done

        def windows():
            return json.loads(blood("allow", "windows", "--json").stdout)

        def show(n, marker):
            subprocess.Popen([FIXTURE, HOME / f"fixture-{n}.log", marker], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            until(lambda: len(windows()) == n, "the test window")
            time.sleep(0.5)

        first = json.loads(ctl("-j", "monitors"))[0]["name"]
        markers = {first: "c02040", "TURNED": "2060c0", "OVER": "20c060", "LEFT": "c0a020"}
        for name in list(markers)[1:]:
            ctl("output", "create", "headless", name)
        until(lambda: len(json.loads(ctl("-j", "monitors"))) == 4, "every output")
        for n, (output, marker) in enumerate(markers.items(), 1):
            ctl("dispatch", f'hl.dsp.focus({{ monitor = "{output}" }})')
            show(n, marker)
        ctl("dismissnotify")  # Hyprland's own notices move, so even grim's pictures would differ.
        time.sleep(1.5)
        if "--record" in sys.argv:
            print(ctl("-j", "monitors"), ctl("-j", "clients"), blood("allow", "windows", "--json").stdout, blood("allow", "outputs").stdout, blood("allow", "doctor", ok=False).stdout, sep="\n")

        assert "Hyprland and Wayland answer" in blood("allow", "doctor", ok=False).stdout
        for output, marker in markers.items():
            blood("allow", "screenshot", "--output", output, str(HOME / "ours.png"))
            subprocess.run(["grim", "-o", output, HOME / "grim.png"], env=env, check=True)
            ours = Picture((HOME / "ours.png").read_bytes())
            same(ours, Picture((HOME / "grim.png").read_bytes()))
            kit.BIN = str(HOME / "allow")
            with Client("--desktop", env=env) as c:
                seen = c.observe(output=output, max_width=4096, max_height=4096)
                (w,), k, pic = seen.data["windows"], seen.data["output"]["scale"], seen.picture()
                at = int(w["area"]["x"] + PATCH[0] * k), int(w["area"]["y"] + PATCH[1] * k)
                assert pic.at(*at) == tuple(bytes.fromhex(marker)), (output, w, pic.at(*at))
                assert c.act(seen, click({"x": 5, "y": 5})).data["code"] == "permission_denied"
        print("ok    pictures match grim and windows are where they say, at scale 1.5 and in every rotation")

        ctl("dispatch", "hl.dsp.focus({ workspace = 7 })")
        until(lambda: [w["visible"] for w in windows()].count(True) == 3, "a hidden window")
        assert not any(w["focused"] for w in windows()), windows()
        print("ok    a window on another workspace is hidden and has no focus")

        t0 = time.monotonic()
        asked = blood("ask", "screenshot", str(HOME / "ask.png"), ok=False)
        assert asked.returncode == 1 and "[deadline_exceeded]" in asked.stderr and time.monotonic() - t0 < 5, asked
        assert not (HOME / "ask.png").exists()
        print("ok    while Hyprland asks for permission there is a refusal and no picture")

        blood("deny", "screenshot", "--output", "TURNED", str(HOME / "deny.png"))
        denied = Picture((HOME / "deny.png").read_bytes())
        secret = bytes.fromhex(markers["TURNED"])
        assert not any(denied.at(x, y) == tuple(secret) for y in range(0, denied.h, 3) for x in range(0, denied.w, 3))
        if "--record" in sys.argv:
            shutil.copy(HOME / "deny.png", "/tmp/deny.png")
        print("ok    a denied capture is a picture without the desktop")


if __name__ == "__main__":
    main()
