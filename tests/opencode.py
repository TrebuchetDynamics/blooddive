#!/usr/bin/env python3
"""Drives the installed OpenCode against a sandbox, with a scripted model in place of a real one.

OpenCode gets an empty home, a clean environment and one provider: a server in this file. The
script "sees" by decoding the picture OpenCode sends it. So this proves discovery, tool calls and
that the picture reaches the model's input. It says nothing about how well a real model sees.

Usage: [OPENCODE=/path/to/opencode] tests/opencode.py
OpenCode 1.14.48 fails here: it drops every picture (its issue 27109, fixed in 1.14.49).
"""
import http.server, os, re, shutil, sys, tempfile
from kit import *

seen, faults = {}, []


def pictures(messages):
    """Every image in a chat request, wherever OpenCode put it."""
    return [base64.b64decode(m) for m in re.findall(r"data:image/png;base64,([A-Za-z0-9+/=]+)", json.dumps(messages))]


def next_step(body):
    """Returns (tool name, arguments) or final text."""
    messages = body["messages"]
    tools = [t["function"]["name"] for t in body.get("tools", [])]
    if not any("desktop_observe" in t for t in tools):
        return "Test"  # OpenCode also asks for a session title.
    seen["tools"] = sorted(t for t in tools if t.startswith("blooddive_"))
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
            step = next_step(body)
        except Exception as e:
            faults.append(repr(e))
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


def main():
    program = os.environ.get("OPENCODE") or shutil.which("opencode")
    if not program:
        print("SKIPPED  opencode is not installed")
        return 77
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory() as home, Sandbox() as box:
        app = box.fixture()
        env = {"PATH": os.environ["PATH"], "HOME": home, "XDG_RUNTIME_DIR": os.environ["XDG_RUNTIME_DIR"], "OPENCODE_DISABLE_MODELS_FETCH": "1", "OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_LSP_DOWNLOAD": "1"}
        version = subprocess.run([program, "--version"], env=env, capture_output=True, text=True).stdout.split()[-1].lstrip("v")
        shape = "opencode" if version.startswith("1.") else "opencode-v2"
        config = json.loads(cli("connect", shape, "--sandbox", box.name, "--allow-input").stdout)
        config |= {
            "model": "scripted/scripted", "small_model": "scripted/scripted", "share": "disabled", "autoupdate": False, "enabled_providers": ["scripted"],
            "provider": {"scripted": {"npm": "@ai-sdk/openai-compatible", "name": "Scripted", "options": {"baseURL": f"http://127.0.0.1:{server.server_port}/v1", "apiKey": "none"},
                         "models": {"scripted": {"name": "Scripted", "tool_call": True, "attachment": True, "limit": {"context": 200000, "output": 4096},
                                                 "modalities": {"input": ["text", "image"], "output": ["text"]}}}}},
        }
        work = pathlib.Path(home) / "work"
        work.mkdir()
        (work / "opencode.json").write_text(json.dumps(config))
        done = subprocess.run([program, "run", *([] if version.startswith("1.") else ["--standalone", "--auto"]), "--print-logs", "--log-level", "INFO" if version.startswith("1.") else "info", "Click the blue button."], cwd=work, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=50)
        checks = {
            "discovery": seen.get("tools") == ["blooddive_desktop_act", "blooddive_desktop_observe", "blooddive_session_status", "blooddive_session_stop"],
            "tool call": done.returncode == 0 and "after" in seen,
            "picture reached the model's input": seen.get("marker") == app.marker,
            "one real click": app.count() == 1,
            "new picture after the click": seen.get("after", 0) >= 2,
        }
        print(f"OpenCode {version}, scripted model")
        for name, ok in checks.items():
            print(f"{'ok  ' if ok else 'FAIL'}  {name}")
        if not all(checks.values()):
            print(faults, seen, done.stdout[-1500:], done.stderr[-5000:], sep="\n")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
