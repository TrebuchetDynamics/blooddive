#!/usr/bin/env python3
"""Passes MCP messages between an agent and a server, and notes when each one passed.

Usage: relay.py LOG COMMAND ...
Each message is sent on before anything is written down. LOG gets one JSON object per message. It holds
no content: only the direction, id, method, tool, size, picture size, and the times it came and went.
"""
import json, re, subprocess, sys, threading, time

server = subprocess.Popen(sys.argv[2:], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
log = open(sys.argv[1], "a", buffering=1)


def carry(source, sink, to_server):
    for line in iter(source.readline, b""):
        came = time.monotonic()
        try:
            sink.write(line)
            sink.flush()
        except BrokenPipeError:
            break
        went = time.monotonic()
        row = {"to_server": to_server, "came": came, "went": went, "bytes": len(line)}
        if to_server:
            message = json.loads(line)
            row |= {"id": message.get("id"), "method": message.get("method"), "tool": (message.get("params") or {}).get("name")}
        else:
            found = re.search(rb'"id":\s*(\d+)', line[:200]) or re.search(rb'"id":\s*(\d+)', line[-200:])
            picture = re.search(rb'"data":\s*"([A-Za-z0-9+/=]+)"', line)
            row |= {"id": int(found[1]) if found else None, "picture": len(picture[1]) * 3 // 4 if picture else 0}
        log.write(json.dumps(row) + "\n")
    if to_server:
        sink.close()


threading.Thread(target=carry, args=(sys.stdin.buffer, server.stdin, True), daemon=True).start()
carry(server.stdout, sys.stdout.buffer, False)
sys.exit(server.wait())
