# Contributing

```sh
scripts/bootstrap   # the pinned compiler, into .toolchain/
scripts/check       # everything that must pass; about 20 seconds after the first build
scripts/check-arch  # the same on Arch Linux, in a podman or docker container; with a graphics card also in Hyprland
OPENCODE=$(scripts/fetch-opencode) python3 tests/opencode.py  # OpenCode 2 with a scripted model; downloads 130 MB once
python3 tests/pi.py  # the installed Pi with a scripted model; exits with 77 if there is none
```

The tests need `sway`, `bubblewrap`, `foot`, `grim` and Python 3.11. Each one starts its own sandbox
in a private directory, so they never touch your desktop or your own BloodDive sessions.

`OPENCODE=$(scripts/fetch-opencode) python3 tests/model.py --choose` measures a real model, `--tasks` lets it
fill in a form, and `--pair` lets two do so at once. They use your own OpenRouter key from OpenCode and spend real
money: 1, 4 and 3 US cents on 2026-12-31, and never more than 2, 3 and 3 US dollars.

`tests/measure.py` measures time, tokens, memory and processor use with 1, 2 and 4 agents at once. It cost 7 US
cents on 2026-12-31, and never more than 6 US dollars. `--scripted` runs only its free part.

- Rules about what an agent may do belong in `core`, with a test there.
- A new claim in `docs/SAFETY.md` needs a test that fails without it.
- Test input against what an application received, not against what BloodDive reports.
- Keep other languages out of the product. Tests are in Python so that they are independent. The one
  exception is the Pi extension, which must be TypeScript and must not decide anything.
