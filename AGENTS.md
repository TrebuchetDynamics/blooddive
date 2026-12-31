# For coding agents

Read `docs/STATUS.md` first, then `docs/ARCHITECTURE.md`. The language guide is in
`.toolchain/blood-0.0.28/share/skill/SKILL.md` after `scripts/bootstrap`; look signatures up in
`std.sig` and `pkg.sig` beside it instead of guessing.

- Build with `scripts/blood`, never with another `blood` on the machine.
- Finish with `scripts/check`. For one test: `python3 tests/e2e.py NAME`.
- Never test input or capture on the desktop you are running in. Use `tests/kit.py`'s `Sandbox`.
- Never add a tool that widens what the agent may do, runs a Sway command, or resumes a session.
- `core` has `caps: []`. Keep it that way.
- Put `Input` changes through `emergency_stop` and `lost_agent_and_lost_server` several times.
