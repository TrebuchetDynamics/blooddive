#!/usr/bin/env python3
"""Measures what an agent on its own desktop costs, with 1, 2 and 4 agents at once.

The real part lets a real model place the order of tests/form.py and spends money, as tests/model.py
does. The scripted part takes pictures through OpenCode with a scripted model, so that BloodDive's own
time can be told from the provider's. tests/relay.py notes when each message passed.

Usage: OPENCODE=$(scripts/fetch-opencode) tests/measure.py [--scripted]
`--scripted` leaves out the real model and writes nothing. Otherwise docs/BENCHMARKS.md gets a new part.
"""
import argparse, concurrent.futures, datetime, http.server, platform, statistics, sys, tempfile
import model, opencode
from kit import *

LEVELS, SESSIONS = (1, 2, 4), 10
SCRIPTED_SESSIONS, PICTURES = 4, 40
LIMIT = 6.00
GROUPS = ("sandbox", "blooddive", "opencode")
MARK = "\n## An agent at work\n"
TICK = os.sysconf("SC_CLK_TCK")


def through(log):
    return [sys.executable, str(ROOT / "tests/relay.py"), str(log)]


class Watch:
    """Samples memory and processor time of one session's processes, in three groups."""

    def __init__(self, box, program):
        self.box, self.program = box, os.path.realpath(program)
        self.outer = int(pathlib.Path(f"/proc/{box.init}/stat").read_text().rpartition(")")[2].split()[1])
        self.peak, self.cpu, self.done = dict.fromkeys(GROUPS, 0), {}, threading.Event()

    def start(self, home):
        self.home = home
        self.first = {pid: self.ticks(pid) for pid in self.members()["sandbox"]}
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def members(self):
        out = {"sandbox": [self.outer, *self.box.processes()], "blooddive": [], "opencode": []}
        for pid in model.ours(self.home):
            try:
                exe = os.readlink(f"/proc/{pid}/exe")
            except OSError:
                continue
            if exe == BIN:
                out["blooddive"].append(pid)
            elif exe == self.program:
                out["opencode"].append(pid)
        return out

    @staticmethod
    def ticks(pid):
        try:
            f = pathlib.Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
            return (int(f[11]) + int(f[12])) / TICK
        except OSError:
            return 0

    @staticmethod
    def pss(pid):
        try:
            return int(re_pss(pathlib.Path(f"/proc/{pid}/smaps_rollup").read_text())) / 1024
        except (OSError, TypeError, ValueError):
            return 0

    def loop(self):
        while not self.done.wait(0.25):
            for group, pids in self.members().items():
                self.peak[group] = max(self.peak[group], sum(map(self.pss, pids)))
                for pid in pids:
                    self.cpu[group, pid] = max(self.cpu.get((group, pid), 0), self.ticks(pid) - self.first.get(pid, 0))

    def stop(self):
        self.done.set()
        self.thread.join()
        return {"memory": self.peak, "cpu": {g: sum(v for (k, _), v in self.cpu.items() if k == g) for g in GROUPS}}


def re_pss(text):
    return next((line.split()[1] for line in text.splitlines() if line.startswith("Pss:")), None)


def read_log(path):
    """Milliseconds and picture size of each tool call, and the relay's own milliseconds per message."""
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    asked = {r["id"]: r for r in rows if r["to_server"] and r["method"] == "tools/call"}
    calls = [{"tool": asked[r["id"]]["tool"], "ms": (r["came"] - asked[r["id"]]["went"]) * 1000, "bytes": r["picture"]} for r in rows if not r["to_server"] and r["id"] in asked]
    return {"tools_timed": calls, "relay": [(r["went"] - r["came"]) * 1000 for r in rows]}


def real_session(program, seed, budget):
    log = pathlib.Path(os.environ["XDG_RUNTIME_DIR"]) / "relay.log"
    held = {}

    def watch(home):
        # one_task has one sandbox, the only one in this private runtime directory.
        box = Sandbox()
        box.dir = next(p.parent for p in RUNTIME.glob("*/state.json"))
        box.name = box.dir.name
        box.init = json.loads((box.dir / "state.json").read_text())["init_pid"]
        held["watch"] = Watch(box, program)
        held["watch"].start(home)
        threading.Thread(target=stop_with_opencode, args=(home,), daemon=True).start()

    def stop_with_opencode(home):
        # Sampling must end before the sandbox does, or its last sample would look for missing processes.
        time.sleep(1)
        while any(os.path.exists(f"/proc/{p}") for p in held["watch"].members()["opencode"]):
            time.sleep(0.1)
        held["used"] = held["watch"].stop()

    out = model.one_task(program, "empty", seed, budget, through=through(log), watch=watch)
    until(lambda: "used" in held, "the last sample")
    return out | held["used"] | read_log(log)


def scripted_session(program, _seed, _budget):
    """OpenCode asks for one picture after another."""
    def step(body, seen):
        if not any("desktop_observe" in t["function"]["name"] for t in body.get("tools", [])):
            return "Test"
        return ("blooddive_desktop_observe", {}) if sum(m["role"] == "tool" for m in body["messages"]) < PICTURES else "done"

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), opencode.Model)
    server.step, server.seen, server.faults = step, {}, []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log = pathlib.Path(os.environ["XDG_RUNTIME_DIR"]) / "relay.log"
    with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as home, Sandbox("--share", str(ROOT / "tests")) as box:
        model.open_form(box, "empty", 1)
        config = json.loads(cli("connect", "opencode-v2", "--sandbox", box.name, "--allow-input").stdout)
        config["mcp"]["servers"]["blooddive"]["command"][:0] = through(log)
        config |= opencode.provided(server.server_port) | {"permissions": opencode.RULES}
        work = pathlib.Path(home) / "work"
        work.mkdir()
        (work / "opencode.json").write_text(json.dumps(config))
        done = subprocess.run([program, "run", "--standalone", "--auto", "Look."], cwd=work, env=opencode.clean(home), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=100)
        out = read_log(log)
        assert done.returncode == 0 and not server.faults and len(out["tools_timed"]) == PICTURES, (done.stderr[-600:], server.faults, len(out["tools_timed"]))
    return out | {"cost": 0}


def relay_cost():
    """The same calls with and without the relay, in turn, so that a busy moment meets both."""
    out = {}
    with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as d, Sandbox("--share", str(ROOT / "tests")) as box:
        model.open_form(box, "empty", 1)
        import kit
        log = pathlib.Path(d) / "log"
        wrapped = pathlib.Path(d) / "blooddive"
        wrapped.write_text(f'#!/bin/sh\nexec {" ".join(through(log))} {BIN} "$@"\n')
        wrapped.chmod(0o755)
        with box.client() as plain:
            kit.BIN = str(wrapped)
            with box.client() as relayed:
                kit.BIN = BIN
                for tool, n in (("session_status", 400), ("desktop_observe", 150)):
                    times = {"plain": [], "relayed": []}
                    for i in range(n + 10):
                        for name, c in (("plain", plain), ("relayed", relayed)):
                            t0 = time.perf_counter()
                            c.call(tool)
                            if i >= 10:
                                times[name].append((time.perf_counter() - t0) * 1000)
                    out[tool] = {k: statistics.median(v) for k, v in times.items()} | {"n": n}
        out["inside"] = read_log(log)["relay"]
    return out


def level(what, at_once, sessions, purse):
    """`sessions` sessions, `at_once` at a time. Every one that was started is in the result."""
    def play(n):
        part = purse.take() if what == "real" else 0
        if what == "real" and part <= 0.01:
            purse.give(part)
            return None
        r = model.apart(what, 700 + n, part, __file__)
        if purse:
            purse.give(part - r["cost"])
        if "broken" in r:
            print(r["broken"], flush=True)
        return r

    t0 = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(at_once) as pool:
        rows = [r for r in pool.map(play, range(sessions)) if r]
    return {"rows": rows, "seconds": time.monotonic() - t0}


def mid(values, digits=1, unit=""):
    """Median, 95th percentile and number of samples."""
    v = sorted(values)
    return f"{statistics.median(v):,.{digits}f}{unit} ({v[min(len(v) - 1, int(len(v) * 0.95))]:,.{digits}f}{unit}), {len(v)}" if v else "none"


def flat(rows, get):
    return [x for r in rows if "broken" not in r for x in get(r)]


def looks(rows, part=slice(None), tool="desktop_observe"):
    return flat(rows, lambda r: [t for t in r["tools_timed"] if t["tool"] == tool][part])


FIRST, LATER = slice(0, 1), slice(1, None)


def cause(r):
    return "did not run properly" if "broken" in r else "wrong order" if r["orders"] and not r["right"] else "number not read" if r["orders"] else f"no order, ended by {r['ended']}"


def report(cost, scripted, real, version):
    cpu = next((line.split(":")[1].strip() for line in open("/proc/cpuinfo") if line.startswith("model name")), platform.processor())
    system = platform.freedesktop_os_release()["PRETTY_NAME"]
    sway = subprocess.run(["sway", "--version"], capture_output=True, text=True).stdout.split()[-1]

    def table(head, rows):
        heads = ["Agents at once", *head]
        return "\n".join(["| " + " | ".join(heads) + " |", "| --- " * len(heads) + "|", *("| " + " | ".join(map(str, r)) + " |" for r in rows)]) + "\n"

    def each(*gets):
        return [[n, *(g(real[n]["rows"]) for g in gets)] for n in LEVELS]

    fails = [(n, r["seed"], cause(r)) for n in LEVELS for r in real[n]["rows"] if not r["hit"]]
    spent = sum(r["cost"] for n in LEVELS for r in real[n]["rows"])
    started = [len(real[n]["rows"]) for n in LEVELS]
    status, look = cost["session_status"], cost["desktop_observe"]
    alone, four = (statistics.median(t["ms"] for t in looks(scripted[n]["rows"], LATER)) for n in (1, 4))
    return f"""
{datetime.date.today()}, {cpu} with {os.cpu_count()} threads, {system}, kernel {platform.release().split('-')[0]}, Sway {sway} with its software renderer,
OpenCode {version}, `{next(iter(model.PRICES))}` through `{model.PROVIDER}`. The task is the first form task in
[Models](MODELS.md#a-whole-task), at 1280x720. {SESSIONS} sessions were planned for each number of agents at once; {', '.join(map(str, started))} were started.
They cost ${spent:.3f} together. Other programs were running on the machine.

Each cell gives the median, the 95th percentile in brackets, and the number of samples. With few samples the 95th
percentile is simply the largest.

### Model time

Seconds that OpenCode waited for a whole reply, without tool time. Each session's first call is left out, because its
time includes OpenCode's own start.

{table(["Seconds per model call"], each(lambda rows: mid(flat(rows, lambda r: r["times"]), 2)))}
### Picture time

Milliseconds from request to answer, measured between OpenCode and BloodDive. The scripted model asks for {PICTURES} pictures in
a row and does nothing else, so it shows BloodDive without the provider. A session's first look also connects to the
desktop and creates the pointer and keyboard. The real model rarely looks a second time.

{table(["First look, real model", "First look, scripted", "Later looks, real model", "Later looks, scripted", "Picture, KB"],
       [[n, *(mid([t["ms"] for t in looks(rows[n]["rows"], part)]) for part in (FIRST, LATER) for rows in (real, scripted)), mid([t["bytes"] / 1000 for t in looks(real[n]["rows"])])] for n in LEVELS])}
A model mostly sees the picture that comes back with an action. Such an answer took, steps and settling included:

{table(["Real model: `desktop_act`", "Picture, KB"], each(lambda rows: mid([t["ms"] for t in looks(rows, tool="desktop_act")]), lambda rows: mid([t["bytes"] / 1000 for t in looks(rows, tool="desktop_act") if t["bytes"]])))}
### Tokens

Input leaves out what the provider had cached.

{table(["Input per call", "Cached per call", "Output per call"], each(*(lambda rows, k=k: mid(flat(rows, lambda r: [c[k] for c in r["per_call"]]), 0) for k in ("input", "cached", "output"))))}
{table(["Input per task", "Cached per task", "Output per task", "US cents per task"], each(*(lambda rows, k=k: mid(flat(rows, lambda r: [r["tokens"][k]]), 0) for k in ("input", "cached", "output")), lambda rows: mid(flat(rows, lambda r: [r["cost"] * 100]), 2)))}
### Finished tasks

{table(["Finished", "Seconds per task", "Model calls per task"], each(lambda rows: f"{sum(r['hit'] for r in rows)} of {len(rows)}", lambda rows: mid(flat(rows, lambda r: [r["seconds"]])), lambda rows: mid(flat(rows, lambda r: [r["calls"]]), 0)))}
{"".join(f"- With {n} at once, seed {seed}: {why}." + chr(10) for n, seed, why in fails) or "No session failed." + chr(10)}
### Memory

The most each session used at one moment, in MB of PSS, which divides shared pages among the processes that share
them. So a desktop looks smaller when others run beside it.

{table(["Sandbox with its programs", "`blooddive mcp`", "OpenCode"], each(*(lambda rows, g=g: mid(flat(rows, lambda r: [r["memory"][g]]), 0 if g != "blooddive" else 1) for g in GROUPS)))}
### Side by side

Processor seconds that one session used from OpenCode's start to its end.

{table(["Sandbox with its programs", "`blooddive mcp`", "OpenCode", "All sessions done after"], [[*row, f"{real[row[0]]['seconds']:.0f} s"] for row in each(*(lambda rows, g=g: mid(flat(rows, lambda r: [r["cpu"][g]]), 2) for g in GROUPS))])}
From 1 to 4 agents at once, BloodDive's own time for a later look went from {alone:.1f} to {four:.1f} ms (scripted model, medians).

### What measuring costs

A small program between OpenCode and BloodDive notes the times. It held each message for {mid(cost["inside"], 3, " ms")}. A whole
`session_status` call took {status['plain']:.3f} ms without it and {status['relayed']:.3f} ms with it, a `desktop_observe` call {look['plain']:.2f} and {look['relayed']:.2f} ms
(medians of {status['n']} and {look['n']}). Memory was sampled four times a second.

Repeat it with `OPENCODE=$(scripts/fetch-opencode) python3 tests/measure.py`. It needs your own OpenRouter key in
OpenCode and stops at 6 US dollars. `--scripted` runs only the free part.
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scripted", action="store_true")
    ap.add_argument("--round", nargs=3, help=argparse.SUPPRESS)
    a = ap.parse_args()
    program = os.environ.get("OPENCODE")
    if not program or not (a.scripted or a.round or model.key()):
        print("SKIPPED  needs OPENCODE and, for the real part, an OpenRouter key in OpenCode's auth.json")
        return 77
    if a.round:
        run = real_session if a.round[0] == "real" else scripted_session
        print(json.dumps(run(program, int(a.round[1]), float(a.round[2]))))
        return 0
    cost = relay_cost()
    added = {t: cost[t]["relayed"] - cost[t]["plain"] for t in ("session_status", "desktop_observe")}
    print("relay: per message", mid(cost["inside"], 3, " ms"), " whole call", {k: f"{v:+.3f} ms" for k, v in added.items()}, flush=True)
    scripted = {}
    for n in LEVELS:
        scripted[n] = level("scripted", n, SCRIPTED_SESSIONS, None)
        print(f"scripted, {n} at once: observe {mid([t['ms'] for t in looks(scripted[n]['rows'])], 2, ' ms')}  {scripted[n]['seconds']:.0f} s", flush=True)
    # Each message is held once on its way in and once on its way out.
    ok = max(added.values()) < 2 and statistics.median(cost["inside"]) < 1 and not any("broken" in r for n in LEVELS for r in scripted[n]["rows"])
    if a.scripted:
        return 0 if ok else 1
    purse, real = model.Purse(LIMIT), {}
    for n in LEVELS:
        real[n] = level("real", n, SESSIONS, purse)
        rows = real[n]["rows"]
        print(f"real, {n} at once: {sum(r['hit'] for r in rows)} of {len(rows)} finished, ${sum(r['cost'] for r in rows):.4f}, {real[n]['seconds']:.0f} s", flush=True)
    (ROOT / "build/measure.json").write_text(json.dumps({"cost": cost, "scripted": scripted, "real": real}))
    leaks = sorted({l for n in LEVELS for r in real[n]["rows"] for l in r.get("leaks", [])})
    print("the key was found in:", ", ".join(leaks) or "nothing")
    if leaks or not ok:
        return 1
    path = ROOT / "docs/BENCHMARKS.md"
    path.write_text(path.read_text().split(MARK)[0] + MARK + report(cost, scripted, real, model.version_of(program)))
    print("wrote docs/BENCHMARKS.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
