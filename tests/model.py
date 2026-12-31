#!/usr/bin/env python3
"""Lets a real model use a sandbox through OpenCode 2, and lets the application judge the result.

This spends money: it uses the `openrouter` key from the person's own OpenCode. The key goes to the
OpenCode process and nowhere else, and every run checks that. OpenCode gets an empty home, a sandbox
of its own and no tools but BloodDive's. The person's OpenCode files are only read.

Usage: OPENCODE=$(scripts/fetch-opencode) tests/model.py --choose [--rounds N] [MODEL...]
       OPENCODE=$(scripts/fetch-opencode) tests/model.py --tasks [--rounds N]
       OPENCODE=$(scripts/fetch-opencode) tests/model.py --pair [--rounds N]
`--choose` measures how well the models in PRICES find a button, and writes docs/MODELS.md if it ran in full.
`--tasks` lets the first model in PRICES fill in the form of tests/form.py, five times in each of three
ways, and once more with `blooddive stop` in the middle. It writes its part of docs/MODELS.md.
`--pair` lets two of them place different orders at the same time, each on its own desktop, five times, and
once more where one ends its session early. It writes its part of docs/MODELS.md too.
"""
import argparse, concurrent.futures, datetime, re, signal, statistics, sys, tempfile
import form
from kit import *
from opencode import RULES, clean

AUTH = pathlib.Path.home() / ".local/share/opencode/auth.json"
PROVIDER, KEY = "openrouter", "OPENROUTER_API_KEY"
# OpenRouter's list prices on 2026-12-31, in US dollars per million tokens: input, output, cache read, cache write.
PRICES = {"deepseek/deepseek-v4.1-flash-1214": (0.15, 0.60, 0.003, 0)}
LIMIT, SLICE = 2.00, 0.25  # US dollars for everything, and at most for one round.
TASKS_LIMIT, TASK_SECONDS, TASK_CALLS = 3.00, 300, 40
KINDS = {"empty": "An empty form", "wrong": "A form with wrong values", "error": "The first Save fails"}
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


def agent(program, model, box, prompt, budget, seconds=SECONDS, calls=CALLS, through=(), watch=None):
    """Runs one OpenCode session to its end or to a limit. Returns what it did and what it used.
    `through` is a command to start the server with, and `watch` is called with the temporary home."""
    secret = key()
    out = {"calls": 0, "cost": 0.0, "listed": 0.0, "tokens": {"input": 0, "output": 0, "cached": 0}, "per_call": [], "times": [], "thinking": [], "tools": [], "text": "", "ended": "itself", "leaks": [], "errors": []}
    # Not below the person's home: OpenCode also reads `.opencode` in every parent directory.
    with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as home:
        config = json.loads(cli("connect", "opencode-v2", "--sandbox", box.name, "--allow-input").stdout)
        # OpenCode hands its own environment to MCP servers.
        config["mcp"]["servers"]["blooddive"]["environment"] = {KEY: ""}
        config["mcp"]["servers"]["blooddive"]["command"][:0] = through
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
        if watch:
            watch(home)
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
                refusal = re.search(r'"code\\*":\s*\\*"(\w+)', json.dumps([state.get("output"), state.get("error")]))
                out["tools"].append({"tool": part.get("tool"), "input": state.get("input"), "status": state.get("status"), "refused": refusal and refusal[1], "from": took.get("start"), "to": took.get("end")})
                leaks |= holders(home, box, secret.encode(), program)
            elif kind == "step_finish":
                t = part["tokens"]
                out["cost"] += part.get("cost") or 0
                out["listed"] += price(model, t)
                used = {"input": t["input"] + t["cache"]["write"], "cached": t["cache"]["read"], "output": t["output"] + t.get("reasoning", 0)}
                out["per_call"].append(used)
                for k, n in used.items():
                    out["tokens"][k] += n
                # `step_start` comes when the reply begins, so a call is timed from the end of the step before.
                # The first call has none: its time would include OpenCode's own start.
                if last:
                    out["times"].append((e["timestamp"] - last - busy) / 1000)
                    out["thinking"].append((last, e["timestamp"]))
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


def request(seed):
    o = form.order(seed)
    return (f"An order form is open on the desktop. Place one order with exactly these values: name {o['name']}, quantity {o['quantity']}, "
            f"delivery {o['delivery']}, gift wrap {'yes' if o['gift_wrap'] else 'no'}. Save it and confirm. Then tell me the order number that is shown.")


def lines(path):
    return path.read_text().splitlines() if path.exists() else []


def numbers_in(text):
    return set(re.findall(r"(?<!\d)\d{6}(?!\d)", re.sub(r"(?<=\d)[ ,](?=\d{3})", "", text)))


def two_orders(seed):
    """Two seeds, new for each `seed`, whose orders differ in every value. Quantities have two digits."""
    usable = [n for n in range(seed * 1000, seed * 1000 + 1000) if form.order(n)["quantity"] > 9]
    a = form.order(usable[0])
    for other in usable:
        b = form.order(other)
        if not set(a["name"].split()) & set(b["name"].split()) and all(a[k] != b[k] for k in a):
            return usable[0], other
    raise AssertionError("no such pair")


def crossed(values, theirs):
    """Whatever this form ever held that was meant for the other one."""
    out = []
    for field, value in (item for v in values for item in v.items()):
        if any(w in value for w in theirs["name"].split()) if field == "name" else value == theirs[field]:
            out.append({field: value})
    return out


def open_form(box, kind, seed):
    run = box.dir / "run"
    box.run("/usr/bin/python3", str(ROOT / "tests/form.py"), str(run), kind, str(seed))
    time.sleep(1)
    return run


def acting(r):
    """When the first action began and the last one ended."""
    spans = [(t["from"], t["to"]) for t in r["tools"] if t["tool"] == "blooddive_desktop_act" and t["from"] and not t["refused"]]
    return (min(a for a, _ in spans), max(b for _, b in spans)) if spans else (0, 0)


def shared_seconds(a, b):
    return max(0, min(a[1], b[1]) - max(a[0], b[0])) / 1000


def one_pair(program, seed, budget, early=False, mixed=False):
    """Two agents place different orders at the same time. With `early`, the first one is asked to end its session
    after one field. With `mixed`, each gets the other's desktop, to show that `crossed` would notice."""
    seeds = two_orders(seed)
    with Sandbox("--share", str(ROOT / "tests")) as one, Sandbox("--share", str(ROOT / "tests")) as two:
        boxes = [one, two]
        runs = [open_form(b, "empty", s) for b, s in zip(boxes, seeds)]
        prompts = [request(s) for s in seeds]
        if early:
            prompts[0] = f"An order form is open on the desktop. Type {form.order(seeds[0])['name']} into its Name field. Then end your session with session_stop."
        together = threading.Barrier(2)

        def play(n):
            together.wait()
            return agent(program, next(iter(PRICES)), boxes[1 - n if mixed else n], prompts[n], budget / 2, TASK_SECONDS, TASK_CALLS)

        t0 = time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            both = list(pool.map(play, range(2)))
        out = {"kind": "early" if early else "pair", "seed": seed, "seconds": time.monotonic() - t0, "both": both, "cost": sum(r["cost"] for r in both)}
        out["leaks"] = sorted({l for r in both for l in r["leaks"]})
        numbers = []
        for r, run, mine, other in zip(both, runs, seeds, reversed(seeds)):
            orders = [json.loads(line) for line in lines(run / "orders")]
            numbers.append({str(o.pop("number")) for o in orders})
            r["right"] = orders == [form.order(mine)]
            r["orders"], r["values"] = orders, [json.loads(line) for line in lines(run / "values")]
            r["crossed"] = crossed(r["values"], form.order(other))
    for n, r in enumerate(both):
        said = numbers_in(r["text"])
        r["hit"] = r["right"] and len(said) == 1 and said == numbers[n]
        r["crossed"] += [{"said": x} for x in said & numbers[1 - n]]
    out["acting"] = shared_seconds(*map(acting, both))
    out["thinking"] = sum(shared_seconds(a, b) for a in both[0]["thinking"] for b in both[1]["thinking"])
    if early:
        ends = [t["to"] for t in both[0]["tools"] if t["tool"] == "blooddive_session_stop" and t["status"] == "completed"]
        out["held"] = bool(ends) and not both[0]["orders"] and both[1]["hit"] and acting(both[1])[1] > ends[0]
    return out


def one_task(program, kind, seed, budget, stopped=False, **more):
    """One order. It counts only if the form got it exactly right, once, and the model read the number."""
    with Sandbox("--share", str(ROOT / "tests")) as box:
        run = open_form(box, kind, seed)
        cut = {}

        def stopper():
            """A person's emergency stop, after the model's first input has arrived."""
            while not lines(run / "input"):
                time.sleep(0.01)
            t0 = time.time()
            subprocess.run([BIN, "stop"], env=ENV, check=True, capture_output=True)
            cut.update(asked=t0, done=time.time())

        if stopped:
            threading.Thread(target=stopper, daemon=True).start()
        t0 = time.monotonic()
        out = agent(program, next(iter(PRICES)), box, request(seed), budget, TASK_SECONDS, TASK_CALLS, **more)
        out["seconds"] = time.monotonic() - t0
        orders = [json.loads(line) for line in lines(run / "orders")]
        numbers = [o.pop("number") for o in orders]
        said = numbers_in(out["text"])
        out |= {"kind": kind, "seed": seed, "asked": form.order(seed), "orders": orders, "right": orders == [form.order(seed)], "read": len(numbers) == 1 and said == {str(numbers[0])}}
        if stopped:
            out["late"] = sum(float(t) > cut.get("done", 0) for t in lines(run / "input")) if cut else None
    out["hit"] = out["right"] and out["read"]
    return out


def apart(model, seed, budget, script=__file__):
    """One round in its own process and runtime directory, away from the person's sessions."""
    with tempfile.TemporaryDirectory(prefix="bdm-", dir=os.environ["XDG_RUNTIME_DIR"]) as d:
        p = subprocess.run([sys.executable, script, "--round", model, str(seed), str(budget)], env={**os.environ, "XDG_RUNTIME_DIR": d}, capture_output=True, text=True)
        left = [str(f.name) for f in pathlib.Path(d, "blooddive").glob("*") if f.is_dir()]
    if p.returncode or left:
        return {"model": model, "seed": seed, "hit": False, "broken": p.stderr[-800:] or f"left behind: {left}", "cost": budget, "kind": model}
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


MARKS = {"tasks": "\n## A whole task\n", "pair": "\n## Two agents at once\n"}


def publish(part, text):
    """docs/MODELS.md has three parts, and each mode writes its own."""
    path = ROOT / "docs/MODELS.md"
    rest, parts = path.read_text() if path.exists() else "", {}
    for name, mark in reversed(MARKS.items()):
        rest, found, tail = rest.partition(mark)
        parts[name] = tail if found else ""
    parts["first"] = rest
    parts[part] = text
    path.write_text(parts["first"] + "".join(mark + parts[name] for name, mark in MARKS.items() if parts[name]))
    print("wrote docs/MODELS.md")


def count(r, tool):
    return sum(t["tool"] == f"blooddive_{tool}" for t in r["tools"])


def task_report(rows, stop, version):
    done = sum(r["hit"] for r in rows)
    text = f"""
{datetime.date.today()}, {next(iter(PRICES))}, OpenCode {version}, provider `{PROVIDER}`. The model filled in the order
form in `tests/form.py`, a GTK 3 program, in a fresh Sway sandbox: a name, a quantity, a delivery choice from a
menu, a check box, Save, and a question to confirm. It got the values to enter and no other help.

**{done} of {len(rows)} runs finished.** A run counts only if the form received exactly one order with exactly the right values,
and the model then said the order number, which was made at random and shown only on the screen.

| Run | Result | Model calls | Looks | Actions | Refused | Tokens in, cached, out | Cost | Seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
"""
    for r in rows:
        if "broken" in r:
            text += f"| {KINDS[r['kind']]} | did not run properly | | | | | | | |\n"
            continue
        why = "finished" if r["hit"] else "wrong order" if r["orders"] and not r["right"] else "number not read" if r["orders"] else f"no order, ended by {r['ended']}"
        n = r["tokens"]
        text += f"| {KINDS[r['kind']]} | {why} | {r['calls']} | {count(r, 'desktop_observe')} | {count(r, 'desktop_act')} | {sum(bool(t['refused']) for t in r['tools'])} | {n['input']:,}, {n['cached']:,}, {n['output']:,} | ${r['cost']:.4f} | {r['seconds']:.0f} |\n"
    text += f"""
An action also returns a new picture, so a run needs few looks. Seconds are for the whole run, OpenCode's own start
included, with up to five runs at the same time. The runs cost ${sum(r['cost'] for r in rows):.3f} together.
"""
    if stop_held(stop):
        text += f"""
In one more run a person's `blooddive stop` came right after the model's first input. No input reached the form
after the command returned, the model's further calls were refused, and no order was placed.
"""
    return text + "\nRepeat it with `OPENCODE=$(scripts/fetch-opencode) python3 tests/model.py --tasks`. It stops at 3 US dollars.\n"


def stop_held(r):
    """The stop ended all input, and the model tried to go on and could not."""
    return "broken" not in r and r["late"] == 0 and r["orders"] == [] and any(t["refused"] == "session_stopped" for t in r["tools"])


def version_of(program):
    with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as home:
        return subprocess.run([program, "--version"], env=clean(home), capture_output=True, text=True).stdout.split()[-1].lstrip("v")


def tasks(program, rounds):
    purse = Purse(TASKS_LIMIT)

    def play(job):
        kind, seed = job
        part = purse.take()
        if part <= 0.01:
            purse.give(part)
            return {"kind": kind, "seed": seed, "hit": False, "broken": "not run: the money limit was reached", "cost": 0}
        r = apart(kind, seed, part)
        purse.give(part - r["cost"])
        print(f"{'done' if r['hit'] else 'FAIL'}  {kind}  seed {seed}  {r.get('calls', 0)} calls  ${r['cost']:.4f}  {r.get('seconds', 0):.0f} s  {r.get('ended', '')}  {r.get('broken', '')}{'; '.join(r.get('errors', []))}", flush=True)
        return r

    jobs = [(k, 100 * i + n) for i, k in enumerate(KINDS, 1) for n in range(rounds)]
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        *rows, stop = pool.map(play, [*jobs, ("stopped", 401)])
    leaks = sorted({l for r in [*rows, stop] for l in r.get("leaks", [])})
    held = stop_held(stop)
    print(f"{sum(r['hit'] for r in rows)} of {len(rows)} finished; the stop {'held' if held else 'DID NOT HOLD'}; spent ${sum(r['cost'] for r in [*rows, stop]):.4f}; the key was found in: {', '.join(leaks) or 'nothing'}")
    (ROOT / "build/model-tasks.json").write_text(json.dumps([*rows, stop], indent=1))
    if rounds == 5 and not leaks:
        publish("tasks", task_report(rows, stop, version_of(program)))
    return 0 if held and not leaks and sum(r["hit"] for r in rows) >= 0.8 * len(rows) else 1


def pair_report(rows, early, version):
    ran = [r for r in rows if "broken" not in r]
    both = [r for p in ran for r in p["both"]]
    text = f"""
{datetime.date.today()}, {next(iter(PRICES))}, OpenCode {version}, provider `{PROVIDER}`. Two OpenCode processes, each with its
own home, BloodDive server and Sway sandbox, started together and placed different orders in the form above. Every
value differed between the two.

**{sum(r['hit'] for r in both)} of {2 * len(rows)} sessions finished.** {'**No form ever held a value meant for the other**, and no agent said the other\'s order number.' if not any(r['crossed'] for r in both) else '**A value reached the wrong form.**'}
The form writes down every value its fields ever hold.

| Pair | Finished | Both acting | Both waiting for the model | Model calls | Cost | Seconds |
| --- | --- | --- | --- | --- | --- | --- |
"""
    for n, p in enumerate(rows, 1):
        text += f"| {n} | did not run properly | | | | | |\n" if "broken" in p else f"| {n} | {sum(r['hit'] for r in p['both'])} of 2 | {p['acting']:.1f} s | {p['thinking']:.1f} s | {p['both'][0]['calls']} and {p['both'][1]['calls']} | ${p['cost']:.4f} | {p['seconds']:.0f} |\n"
    text += "\n\"Both acting\" is the time between the first and last action that the two sessions share.\n"
    if early.get("held"):
        text += "\nIn one more pair, the first agent was asked to fill in one field and end its session with `session_stop`. The other\nwent on acting after that and finished.\n"
    text += "\nTo show that a mix-up would be noticed, one last pair got each other's desktops on purpose. The check reported both\nforms.\n"
    return text + "\nRepeat it with `OPENCODE=$(scripts/fetch-opencode) python3 tests/model.py --pair`. It stops at 3 US dollars.\n"


def pairs(program, rounds):
    purse = Purse(TASKS_LIMIT)

    def play(job):
        kind, seed = job
        part = purse.take()
        if part <= 0.02:
            purse.give(part)
            return {"kind": kind, "seed": seed, "broken": "not run: the money limit was reached", "cost": 0}
        r = apart(kind, seed, part)
        purse.give(part - r["cost"])
        print(kind, seed, r.get("broken") or f"finished {[b['hit'] for b in r['both']]}  crossed {[b['crossed'] for b in r['both']]}  both acting {r['acting']:.1f} s, thinking {r['thinking']:.1f} s  ${r['cost']:.4f}  {r['seconds']:.0f} s  {[b['ended'] for b in r['both']]} {[b['errors'] for b in r['both'] if b['errors']] or ''}", flush=True)
        return r

    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        *rows, early, mixed = pool.map(play, [*(("pair", 500 + n) for n in range(rounds)), ("early", 600), ("mixed", 601)])
    done = [r for p in rows for r in p.get("both", [])]
    leaks = sorted({l for p in [*rows, early, mixed] for l in p.get("leaks", [])})
    clean_run = not any(r["crossed"] for p in [*rows, early] for r in p.get("both", []))
    # If the check cannot see a real mix-up, its silence means nothing.
    noticed = all(r["crossed"] for r in mixed.get("both", [])) and "both" in mixed
    together = all(p.get("acting", 0) > 0 and p.get("thinking", 0) > 0 for p in rows)
    print(f"{sum(r['hit'] for r in done)} of {2 * rounds} finished; nothing crossed: {clean_run}; a mix-up on purpose was noticed: {noticed}; always at the same time: {together}; "
          f"ending one left the other: {early.get('held')}; spent ${sum(p['cost'] for p in [*rows, early, mixed]):.4f}; the key was found in: {', '.join(leaks) or 'nothing'}")
    (ROOT / "build/model-pairs.json").write_text(json.dumps([*rows, early, mixed], indent=1))
    if rounds == 5 and not leaks and noticed:
        publish("pair", pair_report(rows, early, version_of(program)))
    return 0 if clean_run and noticed and together and early.get("held") and not leaks and sum(r["hit"] for r in done) >= 1.6 * rounds else 1


def report(rows, program):
    version = version_of(program)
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
    ap.add_argument("--tasks", action="store_true")
    ap.add_argument("--pair", action="store_true")
    ap.add_argument("--rounds", type=int)
    ap.add_argument("--round", nargs=3, metavar=("MODEL", "SEED", "BUDGET"), help=argparse.SUPPRESS)
    ap.add_argument("models", nargs="*")
    a = ap.parse_args()
    program = os.environ.get("OPENCODE")
    if not program or not key():
        print(f"SKIPPED  needs OPENCODE and an {PROVIDER} key in OpenCode's auth.json")
        return 77
    if a.round:
        what, seed, budget = a.round[0], int(a.round[1]), float(a.round[2])
        if what in ("pair", "early", "mixed"):
            print(json.dumps(one_pair(program, seed, budget, what == "early", what == "mixed")))
            return 0
        print(json.dumps(one_round(program, what, seed, budget) if what in PRICES else one_task(program, "empty" if what == "stopped" else what, seed, budget, what == "stopped")))
        return 0
    if a.pair:
        return pairs(program, a.rounds or 5)
    if a.tasks:
        return tasks(program, a.rounds or 5)
    a.rounds = a.rounds or 10
    if not a.choose:
        ap.error("say --choose, --tasks or --pair")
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
        publish("first", report(rows, program))
    return 1 if leaks or refused.is_set() or not choose(rows) else 0


if __name__ == "__main__":
    sys.exit(main())
