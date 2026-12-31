# Status

**Early prototype**, 2026-12-31. The see, click and verify path works end to end in sandboxes.

## Tested

On Ubuntu 24.04.5, kernel 7.0, Sway 1.9 with software rendering, x86_64:

- 34 core tests and 29 end-to-end tests. The end-to-end client is Python, so protocol and pixels are
  checked by code that shares nothing with BloodDive.
- The same tests on Arch Linux (2026-12-31, Sway 1.12, i3 4.25.1, Xvfb 26.1, bubblewrap 0.13.1, Clang 23.1.7), as a normal
  user in a podman container on that Ubuntu machine: `scripts/check-arch`.
- Looking at Hyprland 0.57.2 with a graphics card, inside headless labwc in that container:
  `tests/hyprland.py`. Pictures equal `grim`'s on every pixel in all four rotations and at scales 1,
  1.25 and 1.5. CI has no graphics card, so it tests with a stand-in for Hyprland and skips this.
- The same 27 end-to-end tests in Hyprland 0.57.2 sandboxes, in that container, on an AMD card.
- Looking at i3 4.23 sandboxes on Xvfb 21.1: `looks_at_i3` compares pixels and windows with a test window that
  speaks X11 itself, and six other tests run again in i3 sandboxes. A GTK 3 program was looked at by hand.
- OpenCode 2.7.0 on every change, and 1.19.6 by hand, through `tests/opencode.py`: discovery, tool
  calls, the picture arriving in the model's input, one real click, and the picture after it. With the
  rules in the README, OpenCode 2 offers the model no other tools. The model was a script.
- One real vision model, DeepSeek V4.1 Flash 1214, through OpenCode 2.7.0. It filled in, saved and confirmed an
  order form and read the order number from the screen in 15 of 15 runs, without help. It clicked a button at a
  random place exactly once in 10 of 10. `blooddive stop` in the middle of a task ended it.
  [Numbers, and an earlier failure](MODELS.md). `tests/model.py` repeats this by hand and costs money.
- Two of these agents at the same time, each on its own desktop, with different orders: 10 of 10 sessions
  finished, and no form ever held a value meant for the other.
- The same agent with 1, 2 and 4 at once: 30 of 30 sessions finished, and a
  look took 12.3 ms beside three others and 10.8 ms alone.
  [Time, tokens, memory and processor use](BENCHMARKS.md#an-agent-at-work).
- Pi 1.10.0 and Pi-Bolt 1.7.3 with `integrations/pi/blooddive.ts`, by hand, through `tests/pi.py`: two sessions at once,
  one real click, cancelling, a lost server, `kill -9`, and no `blooddive`. The model was a script. CI
  does not run this, because it has no Pi.
- Orbi with the Pi extension and GPT-6.3 Astra: an implementer tested the quantity fix and an
  independent reviewer repeated it on a fresh desktop. Both logs matched their comments and both
  sandboxes were gone. [Form check and how to repeat the comparison](ORBI.md#form-check).
- Two scripted agents at work at the same time in two sandboxes, 20 rounds each: nothing meant for one
  reached the other (`two_desktops`).
- MCP versions 2025-06-18, 2025-11-25 and 2026-07-28.

## Not tested

- Any other vision model, and any task longer than one small form.
- Claude Code and Codex. `connect` prints their settings; only the format was checked.
- Hyprland 0.55 and 0.56. They store turned captures differently; that was read in their source.
- Hyprland sandboxes on Intel or NVIDIA cards. NVIDIA's own driver needs devices a sandbox does not get.
- Arch or Omarchy installed on a real machine, and `scripts/check-arch` with docker.
- Ubuntu 26.04 and Sway 1.11, ARM, Sway on a graphics card, or a physical screen.
- `--desktop` on a person's real session. It was tested on private Sway and Hyprland desktops.
- Sustained input longer than a minute. `tests/soak.py` clicks without pause for 40 seconds: 246 clicks, each
  received once, with no growth in open files.

## Known limits

- An i3 sandbox can be looked at, but takes no input
  ([#20](https://github.com/TrebuchetDynamics/blooddive/issues/20)). It has one output without scale or
  rotation, and pictures never show the pointer. X11 does not wait for programs, so a window that has just
  opened or changed may be in the list before it has drawn itself.
- Sandboxes have no network. Sharing the host's would also expose X11 and D-Bus to them.
- Mirrored (`flipped`) outputs are left out: Sway's software renderer draws no windows on them, so
  the geometry could not be checked.
- Capture needs `zwlr_screencopy_manager_v1`. The newer `ext-image-copy-capture` is not used.
- A session refuses new actions after 4,096 of them, because forgetting an old request could let a
  repeat click twice.
- On Hyprland, a program or bar that takes the keyboard without being a window is not reported.
- Sway may draw the pointer into a picture that did not ask for it.
- Restarting a sandbox ends its agent session.

Next steps are in the [issues](https://github.com/TrebuchetDynamics/blooddive/issues).
