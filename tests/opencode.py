#!/usr/bin/env python3
"""Drives the installed OpenCode against a sandbox, with a scripted model in place of a real one.

OpenCode gets an empty home, a clean environment and one provider: a server in this file. The
script "sees" by decoding the picture OpenCode sends it. So this proves discovery, tool calls and
that the picture reaches the model's input. It says nothing about how well a real model sees.

OpenCode 2 runs twice at once: as `connect` sets it up, and with RULES, which leave the model
nothing but BloodDive's tools.

Usage: [OPENCODE=/path/to/opencode] tests/opencode.py
CI uses the version that scripts/fetch-opencode downloads.
OpenCode 1.14.48 fails here: it drops every picture (its issue 27109, fixed in 1.14.49).
"""
import concurrent.futures, http.server, os, re, shutil, sys, tempfile
from kit import *

OURS = ["blooddive_desktop_act", "blooddive_desktop_observe", "blooddive_session_status", "blooddive_session_stop"]
# README.md shows these rules. OpenCode uses the last one that matches.
RULES = [{"action": "*", "resource": "*", "effect": "deny"}, {"action": "blooddive_*", "resource": "*", "effect": "allow"}]


def pictures(messages):
    """Every image in a chat request, wherever OpenCode put it."""
    return [base64.b64decode(m) for m in re.findall(r"data:image/png;base64,([A-Za-z0-9+/=]+)", json.dumps(messages))]


def next_step(body, seen):
    """Returns (tool name, arguments) or final text."""
    messages = body["messages"]
    tools = [t["function"]["name"] for t in body.get("tools", [])]
    if not any("desktop_observe" in t for t in tools):
        return "Test"  # OpenCode also asks for a session title.
    seen["tools"] = sorted(tools)
    results = [m for m in messages if m["role"] == "tool"]
    if not results:
        return "blooddive_desktop_observe", {}
    if len(results) == 1:
        shots = pictures(messages)
        assert shots, "the picture did not reach the model"
        p = Picture(shots[-1])
        blue = [(x, y) for y in range(0, p.h, 4) for x in range(0, p.w, 4) if p.at(x, y) == (0x3f, 0x7f, 0xdf)]
        assert blue, "the button is not in the picture"
        seen["marker"] = p.at(*PATCH)
        x, y = (sum(v) // len(blue) for v in zip(*blue))
        text = json.dumps(results[0])
        which = int(re.search(r'observation_id\D+(\d+)', text).group(1))
        return "blooddive_desktop_act", {"request_id": "opencode-1", "observation_id": which, "steps": [click({"x": x, "y": y})]}
    seen["after"] = len(pictures(messages))
    return "The button was clicked."


class Model(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        try:
            step = self.server.step(body, self.server.seen)
        except Exception as e:
            self.server.faults.append(repr(e))
            step = "failed"
        if isinstance(step, str):
            delta, why = {"role": "assistant", "content": step}, "stop"
        else:
            call = {"index": 0, "id": f"call_{len(body['messages'])}", "type": "function", "function": {"name": step[0], "arguments": json.dumps(step[1])}}
            delta, why = {"role": "assistant", "tool_calls": [call]}, "tool_calls"
        base = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "scripted"}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for d, f in ((delta, None), ({}, why)):
            self.wfile.write(f"data: {json.dumps({**base, 'choices': [{'index': 0, 'delta': d, 'finish_reason': f}]})}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *_):
        pass


def provided(port):
    """Settings that make this file's server OpenCode's only model."""
    return {
        "model": "scripted/scripted", "small_model": "scripted/scripted", "share": "disabled", "autoupdate": False, "enabled_providers": ["scripted"],
        "provider": {"scripted": {"npm": "@ai-sdk/openai-compatible", "name": "Scripted", "options": {"baseURL": f"http://127.0.0.1:{port}/v1", "apiKey": "none"},
                     "models": {"scripted": {"name": "Scripted", "tool_call": True, "attachment": True, "limit": {"context": 200000, "output": 4096},
                                             "modalities": {"input": ["text", "image"], "output": ["text"]}}}}},
    }


def run(program, version, rules):
    """One task in a fresh home and sandbox. Returns the lines to print and whether all is well."""
    old = version.startswith("1.")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
    server.step, server.seen, server.faults = next_step, {}, []
    seen = server.seen
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # Not below the person's home: OpenCode also reads `.opencode` in every parent directory.
    with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as home, Sandbox() as box:
        app = box.fixture()
        config = json.loads(cli("connect", "opencode" if old else "opencode-v2", "--sandbox", box.name, "--allow-input").stdout)
        config |= provided(server.server_port)
        if rules:
            config["permissions"] = RULES
        work = pathlib.Path(home) / "work"
        work.mkdir()
        (work / "opencode.json").write_text(json.dumps(config))
        flags = ["--log-level", "INFO"] if old else ["--standalone", "--auto", "--log-level", "info"]
        done = subprocess.run([program, "run", *flags, "--print-logs", "Click the blue button."], cwd=work, env=clean(home), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=50)
        tools = seen.get("tools", [])
        others = [t for t in tools if t not in OURS]
        checks = {
            "discovery": [t for t in tools if t in OURS] == OURS,
            "tool call": done.returncode == 0 and "after" in seen,
            "picture reached the model's input": seen.get("marker") == app.marker,
            "one real click": app.count() == 1,
            "new picture after the click": seen.get("after", 0) >= 2,
        }
        if rules:
            checks["no tools but BloodDive's"] = not others
        elif not old:
            checks["the shell is noticed without the rules"] = "shell" in others
        lines = [f"OpenCode {version}, scripted model, {'with' if rules else 'without'} the rules", f"      other tools: {', '.join(others) or 'none'}"]
        lines += [f"{'ok  ' if ok else 'FAIL'}  {name}" for name, ok in checks.items()]
        if not all(checks.values()):
            lines += [str(server.faults), str(seen), done.stdout[-1500:], done.stderr[-5000:]]
    server.shutdown()
    return lines, all(checks.values())


def clean(home):
    return {"PATH": os.environ["PATH"], "HOME": home, "XDG_RUNTIME_DIR": os.environ["XDG_RUNTIME_DIR"], "OPENCODE_DISABLE_MODELS_FETCH": "1", "OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_LSP_DOWNLOAD": "1"}


def main():
    program = os.environ.get("OPENCODE") or shutil.which("opencode")
    if not program:
        print("SKIPPED  opencode is not installed")
        return 77
    with tempfile.TemporaryDirectory() as home:
        version = subprocess.run([program, "--version"], env=clean(home), capture_output=True, text=True).stdout.split()[-1].lstrip("v")
    ways = [False] if version.startswith("1.") else [False, True]
    with concurrent.futures.ThreadPoolExecutor() as pool:
        results = list(pool.map(lambda rules: run(program, version, rules), ways))
    for lines, _ in results:
        print(*lines, sep="\n")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
