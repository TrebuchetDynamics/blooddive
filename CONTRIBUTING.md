# Contributing

```sh
scripts/bootstrap   # the pinned compiler, into .toolchain/
scripts/check       # everything that must pass; about ten seconds after the first build
scripts/check-arch  # the same on Arch Linux, in a podman or docker container; with a graphics card also in Hyprland
OPENCODE=$(scripts/fetch-opencode) python3 tests/opencode.py  # OpenCode 2 with a scripted model; downloads 130 MB once
```

The tests need `sway`, `bubblewrap`, `foot`, `grim` and Python 3.11. Each one starts its own sandbox
in a private directory, so they never touch your desktop or your own BloodDive sessions.

- Rules about what an agent may do belong in `core`, with a test there.
- A new claim in `docs/SAFETY.md` needs a test that fails without it.
- Test input against what an application received, not against what BloodDive reports.
- Keep other languages out of the product. Tests are in Python so that they are independent.
