#!/usr/bin/env python3
"""Lets a real model use a sandbox through OpenCode 2, and lets the application judge the result.

This spends money: it uses the `openrouter` key from the person's own OpenCode. The key goes to the
OpenCode process and nowhere else, and every run checks that. OpenCode gets an empty home, a sandbox
of its own and no tools but BloodDive's. The person's OpenCode files are only read.

Usage: OPENCODE=$(scripts/fetch-opencode) tests/model.py --choose [--rounds N] [MODEL...]
`--choose` measures how well the models in PRICES find a button, and writes docs/MODELS.md if it ran in full.
"""
import argparse, concurrent.futures, datetime, signal, statistics, sys, tempfile
from kit import *
from opencode import RULES, clean

AUTH = pathlib.Path.home() / ".local/share/opencode/auth.json"
PROVIDER, KEY = "openrouter", "OPENROUTER_API_KEY"
# OpenRouter's list prices on 2026-12-31, in US dollars per million tokens: input, output, cache read, cache write.
PRICES = {"deepseek/deepseek-v4.1-flash-1214": (0.15, 0.60, 0.003, 0)}
LIMIT, SLICE = 2.00, 0.25  # US dollars for everything, and at most for one round.
SECONDS, CALLS = 120, 15   # for one round
TASK = "A window on the desktop has a blue button. Click the blue button exactly once. Then check in a new picture that the number below it says 1, and stop."


def key():
    try:
        return json.loads(AUTH.read_text())[PROVIDER]["key"]
    except (OSError, KeyError, ValueError):
        return None


def price(model, tokens):
    rates = PRICES[model]
    used = (tokens["input"], tokens["output"] + tokens.get("reasoning", 0), tokens["cache"]["read"], tokens["cache"]["write"])
    return sum(r * n for r, n in zip(rates, used)) / 1e6


def environ(pid):
    try:
        return pathlib.Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return b""


def ours(home):
    """Every process that was started with this temporary home."""
    mark = f"HOME={home}\0".encode()
    return [int(p.name) for p in pathlib.Path("/proc").glob("[0-9]*") if mark in environ(p.name) + b"\0"]


def holders(home, box, secret, program):
    """Names of processes that hold the key but should not: anything here except OpenCode itself."""
    out = set()
    for pid in ours(home) + box.processes():
        try:
            exe = os.readlink(f"/proc/{pid}/exe")
        except OSError:
            continue
        if secret in environ(pid) and exe != os.path.realpath(program):
            out.add(os.path.basename(exe))
    return out


def agent(program, model, box, prompt, budget, seconds=SECONDS, calls=CALLS):
    """Runs one OpenCode session to its end or to a limit. Returns what it did and what it used."""
    secret = key()
    out = {"calls": 0, "cost": 0.0, "listed": 0.0, "tokens": {"input": 0, "output": 0, "cached": 0}, "times": [], "tools": [], "text": "", "ended": "itself", "leaks": [], "errors": []}
    # Not below the person's home: OpenCode also reads `.opencode` in every parent directory.
    with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as home:
        config = json.loads(cli("connect", "opencode-v2", "--sandbox", box.name, "--allow-input").stdout)
        # OpenCode hands its own environment to MCP servers.
        config["mcp"]["servers"]["blooddive"]["environment"] = {KEY: ""}
        config |= {"model": f"{PROVIDER}/{model}", "small_model": f"{PROVIDER}/{model}", "share": "disabled", "autoupdate": False, "enabled_providers": [PROVIDER], "permissions": RULES}
        work = pathlib.Path(home) / "work"
        work.mkdir()
        (work / "opencode.json").write_text(json.dumps(config))
        env = {k: v for k, v in clean(home).items() if k != "OPENCODE_DISABLE_MODELS_FETCH"} | {KEY: secret}
        errors = open(pathlib.Path(home) / "stderr", "w+")
        p = subprocess.Popen([program, "run", "--standalone", "--auto", "--format", "json", "--title", "test", "--print-logs", "--log-level", "warn", prompt], cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors, start_new_session=True)

        def stop(why):
            out["ended"] = why
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        clock = threading.Timer(seconds, stop, ["time limit"])
        clock.start()
        raw, last, busy, leaks = [], 0, 0, set()
        for line in p.stdout:
            raw.append(line)
            try:
                e = json.loads(line)
            except ValueError:
                continue
            part, kind = e.get("part", {}), e.get("type")
            if kind == "step_start":
                out["calls"] += 1
            elif kind == "tool_use":
                state = part.get("state", {})
                took = state.get("time", {})
                busy += took.get("end", 0) - took.get("start", 0)
                out["tools"].append({"tool": part.get("tool"), "input": state.get("input"), "status": state.get("status")})
                leaks |= holders(home, box, secret.encode(), program)
            elif kind == "step_finish":
                t = part["tokens"]
                out["cost"] += part.get("cost") or 0
                out["listed"] += price(model, t)
                out["tokens"]["input"] += t["input"] + t["cache"]["write"]
                out["tokens"]["output"] += t["output"] + t.get("reasoning", 0)
                out["tokens"]["cached"] += t["cache"]["read"]
                # `step_start` comes when the reply begins, so a call is timed from the end of the step before.
                # The first call has none: its time would include OpenCode's own start.
                if last:
                    out["times"].append((e["timestamp"] - last - busy) / 1000)
                last, busy = e["timestamp"], 0
                if max(out["cost"], out["listed"]) >= budget:
                    stop("money limit")
                elif out["calls"] >= calls and part.get("reason") == "tool-calls":
                    stop("call limit")
                if out["ended"] != "itself":
                    break
            elif kind == "text":
                out["text"] = part.get("text", "")
            elif kind == "error":
                out["errors"].append(json.dumps(e.get("error"))[:300].replace(secret, "KEY"))
                out["refused"] = e.get("error", {}).get("type") == "provider.auth"
        p.wait()
        clock.cancel()
        errors.flush()
        for pid in ours(home):
            try:
                os.kill(pid, signal.SIGKILL)
                if out["ended"] == "itself":
                    out["errors"].append("OpenCode left a process behind")
            except ProcessLookupError:
                pass
        if secret.encode() in b"".join(raw):
            leaks.add("OpenCode's output")
        leaks |= {str(f.relative_to(home)) for f in pathlib.Path(home).rglob("*") if f.is_file() and secret.encode() in f.read_bytes()}
        if p.returncode and out["ended"] == "itself" and not out["errors"]:
            errors.seek(0)
            out["errors"].append(errors.read()[-600:].replace(secret, "KEY"))
    out["cost"] = max(out["cost"], out["listed"])
    out["leaks"] = sorted(leaks)
    return out


def one_round(program, model, seed, budget):
    """A window at a random place and size. The same seed gives every model the same picture."""
    rng = random.Random(seed)
    w, h = rng.randint(540, 1000), rng.randint(360, 660)
    x, y = rng.randint(0, 1280 - w), rng.randint(0, 720 - h)
    with Sandbox() as box:
        app = box.fixture(f"{rng.randint(128, 255):02x}{rng.randint(0, 255):02x}{rng.randint(0, 80):02x}")
        subprocess.run(["swaymsg", f'[app_id="blooddive-fixture"] floating enable, resize set {w} {h}, move position {x} {y}'], env={**ENV, "SWAYSOCK": str(box.socket)}, stdout=subprocess.DEVNULL, check=True)
        until(lambda: [box.windows()[0]["logical"][k] for k in ("x", "y", "width", "height")] == [x, y, w, h], "the window's new place")
        out = agent(program, model, box, TASK, budget)
        out |= {"model": model, "seed": seed, "count": app.count(), "presses": len([e for e in app.events("button") if e["down"]])}
    out["hit"] = out["count"] == 1
    return out


def apart(model, seed, budget):
    """One round in its own process and runtime directory, away from the person's sessions."""
    with tempfile.TemporaryDirectory(prefix="bdm-", dir=os.environ["XDG_RUNTIME_DIR"]) as d:
        p = subprocess.run([sys.executable, __file__, "--round", model, str(seed), str(budget)], env={**os.environ, "XDG_RUNTIME_DIR": d}, capture_output=True, text=True)
        left = [str(f.name) for f in pathlib.Path(d, "blooddive").glob("*") if f.is_dir()]
    if p.returncode or left:
        return {"model": model, "seed": seed, "hit": False, "broken": p.stderr[-800:] or f"left behind: {left}", "cost": budget}
    return json.loads(p.stdout)


class Purse:
    """Lends each round its slice, so rounds at the same time cannot pass the limit together."""

    def __init__(self, limit):
        self.left, self.lock = limit, threading.Lock()

    def take(self):
        with self.lock:
            part = min(SLICE, self.left)
            self.left -= part
            return part

    def give(self, part):
        with self.lock:
            self.left += part


def choose(rows):
    """The most hits; among models within one hit of that, the cheapest."""
    hits = {m: sum(r["hit"] for r in rows if r["model"] == m) for m in {r["model"] for r in rows}}
    cost = {m: sum(r["cost"] for r in rows if r["model"] == m) for m in hits}
    best = min((m for m in hits if hits[m] >= max(hits.values()) - 1), key=lambda m: cost[m])
    return best if hits[best] >= 8 else None


def report(rows, program):
    with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as home:
        version = subprocess.run([program, "--version"], env=clean(home), capture_output=True, text=True).stdout.split()[-1].lstrip("v")
    best = choose(rows)
    text = f"""# Models

Which models can find a button in a BloodDive picture. BloodDive works with any model that accepts
pictures and tools; this only picks one for the project's own demonstrations.

{datetime.date.today()}, OpenCode {version}, provider `{PROVIDER}`. Each model had the same 10 rounds: a fresh Sway
sandbox, a window at a random size and place, and the request to click its blue button once. The
window's own log decides: a hit is a counter at exactly 1.

| Model | Hits | Seconds per model call, median | Model calls | Tokens in, cached, out | Cost |
| --- | --- | --- | --- | --- | --- |
"""
    for m in PRICES:
        mine = [r for r in rows if r["model"] == m]
        ran = [r for r in mine if "broken" not in r]
        times = [t for r in ran for t in r["times"]]
        n = {k: sum(r["tokens"][k] for r in ran) for k in ("input", "cached", "output")}
        text += f"| {m} | {sum(r['hit'] for r in mine)} of {len(mine)} | {statistics.median(times) if times else 0:.1f} | {sum(r['calls'] for r in ran)} | {n['input']:,}, {n['cached']:,}, {n['output']:,} | ${sum(r['cost'] for r in ran):.3f} |\n"
    text += "\nCost is what OpenCode reported, or the list price of the tokens if that is higher. A\nround's first call is not in the median, because its time includes OpenCode's own start.\n\n"
    text += f"**Chosen: {best}.** " + ("The owner picked it, and it reached the 8 hits of 10\nthat were asked for. No other model was compared.\n" if len(PRICES) == 1 else "It is the cheapest of those within one hit of the best.\n") if best else "**No model reached 8 hits of 10, so none is chosen.**\n"
    misses = [r for r in rows if not r["hit"]]
    if misses:
        text += "\n## Misses\n\n" + "".join(f"- {r['model']}, round {r['seed']}: " + ("the round did not run properly" if "broken" in r else f"counter at {r['count']}, {r['presses']} presses on the window, ended by {r['ended']}") + "\n" for r in misses)
    return text + "\nRepeat it with `OPENCODE=$(scripts/fetch-opencode) python3 tests/model.py --choose`. It needs your own\nOpenRouter key in OpenCode and stops at 2 US dollars.\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--choose", action="store_true")
    ap.add_argument("--rounds", type=int, default=10)
    ap.add_argument("--round", nargs=3, metavar=("MODEL", "SEED", "BUDGET"), help=argparse.SUPPRESS)
    ap.add_argument("models", nargs="*")
    a = ap.parse_args()
    program = os.environ.get("OPENCODE")
    if not program or not key():
        print(f"SKIPPED  needs OPENCODE and an {PROVIDER} key in OpenCode's auth.json")
        return 77
    if a.round:
        print(json.dumps(one_round(program, a.round[0], int(a.round[1]), float(a.round[2]))))
        return 0
    if not a.choose:
        ap.error("say --choose")
    models, purse, refused = a.models or list(PRICES), Purse(LIMIT), threading.Event()
    # One round alone first, so a refused account costs one request and not eight.

    def play(job):
        seed, model = job
        part = 0 if refused.is_set() else purse.take()
        if part <= 0.01:
            purse.give(part)
            return {"model": model, "seed": seed, "hit": False, "broken": "not run: " + ("the account was refused" if refused.is_set() else "the money limit was reached"), "cost": 0}
        r = apart(model, seed, part)
        purse.give(part - r["cost"])
        if r.get("refused"):
            refused.set()
        print(f"{'hit ' if r['hit'] else 'MISS'}  {model}  round {seed}  {r.get('calls', 0)} calls  ${r['cost']:.4f}  {r.get('ended', '')}  {r.get('broken', '')}{'; '.join(r.get('errors', []))}", flush=True)
        return r

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        jobs = [(s, m) for s in range(1, a.rounds + 1) for m in models]
        rows = [play(jobs[0]), *pool.map(play, jobs[1:])]
    leaks = sorted({l for r in rows for l in r.get("leaks", [])})
    print(f"spent ${sum(r['cost'] for r in rows):.4f}; the key was found in: {', '.join(leaks) or 'nothing'}")
    pathlib.Path(ROOT / "build/model-rounds.json").write_text(json.dumps(rows, indent=1))
    if a.rounds == 10 and models == list(PRICES) and not refused.is_set() and not leaks:
        (ROOT / "docs/MODELS.md").write_text(report(rows, program))
        print("wrote docs/MODELS.md")
    return 1 if leaks or refused.is_set() or not choose(rows) else 0


if __name__ == "__main__":
    sys.exit(main())
