# Safety

Each rule below names the test that checks it, in `tests/e2e.py` unless it says otherwise.
`scripts/check-arch` runs them in Hyprland sandboxes too when it has a graphics card. `scripts/check` runs those
about walls, sockets, hostile programs, stopping and letting go in i3 sandboxes as well.

| Rule | Test |
| --- | --- |
| Without `--allow-input`, every action is refused | `authority` |
| `--allow-input` without `--sandbox` does not start; your own desktop is never controlled | `authority` |
| One controller per sandbox | `authority` |
| BloodDive talks only to a compositor inside the named sandbox, as the kernel reports it | `swapped_socket` |
| An action is refused if windows, focus or layout changed, or after 30 seconds | `first_demo`, core tests |
| One request id runs at most once | `first_demo`; `core/order_tests.blood` tries every order of 6 events |
| `session_stop`, a cancel and `blooddive stop` end a running action within half a second and nothing stays pressed | `cancel_and_stop_mid_action`, `emergency_stop` |
| `blooddive stop` works when the server is frozen, by ending it | `emergency_stop` |
| Losing the agent leaves nothing pressed. Losing the server does not either; in an i3 sandbox, from the next `blooddive stop` or session with input on | `lost_agent_and_lost_server`, `stuck_key` |
| `blooddive stop` says so, and exits with 1, when an i3 sandbox does not confirm that everything is up | `stop_with_a_frozen_x_server` |
| Under i3, a key pressed after a click cannot go to a window the agent did not expect because i3 was slow | `i3_keeps_up` |
| Under i3, text is refused while a program holds or locked a modifier or switched the layout | `types_in_i3` |
| A Sway sandbox sees no graphics card; a Hyprland one sees one render device and no `card*` | `sandbox_walls` |
| An i3 sandbox ends when i3 or its X server does | `looks_at_i3` |
| A frozen or dead compositor gives a refusal within a deadline | `compositor_hangs`, `compositor_dies` |
| A sandboxed program that poses as the compositor gets a refusal within a deadline, and bounded memory | `hostile_compositor` |
| A program that poses as Hyprland gets the same | `hostile_hyprland` |
| BloodDive sends your own Hyprland two questions, about outputs and windows, and never a command | `looks_at_hyprland` |
| While Hyprland asks you to allow a capture, there is a refusal and no picture | `tests/hyprland.py` |
| Two agents working at once, each in its own sandbox, get only their own pictures, clicks, text, files, sockets and processes; ending one leaves the other at work | `two_desktops`; `two_desktops_can_fail` shows that a mix-up would be noticed. `tests/model.py --pair` does it with real models |
| A Pi session's desktop is gone within 5 seconds after Pi ends, also after `kill -9` of Pi and everything it started | `tests/pi.py` |
| Cancelling in Pi stops the action and lets go; after a lost server nothing is repeated | `tests/pi.py` |
| A sandbox reaches no network and none of your abstract sockets | `no_host_network` |
| Ending a sandbox removes its files, follows no links and cannot be blocked | `sandbox_walls`, `stubborn_files` |
| Discovery touches no desktop | `protocol` |
| A sandboxed program sees no home, display, D-Bus or BloodDive records of yours | `sandbox_walls` |

## What it does not protect

- **BloodDive limits only its own tools.** Most agents also have a shell, file editing and web access on
  your computer, outside the sandbox, and BloodDive cannot see or stop those. OpenCode 2 with `--auto`
  approves them without asking. [Two rules](../README.md#quick-start) take them away in OpenCode 2; in
  other agents, use their own permission settings.
- **The Pi extension does not limit Pi's shell.** The agent starts programs in its sandbox with that
  shell, and can run any other `blooddive` command there too, `resume` included. After `blooddive stop`,
  end the Pi or Orbi session as well.
- **Clicks have consequences inside the sandbox.** With `--share-rw`, the agent can change those files.
  BloodDive does not judge what a click means.
- **A sandboxed program can fill `$XDG_RUNTIME_DIR`**, which is in memory and which your other programs
  use too. Its home and `/tmp` are limited to 1 GB each; this directory is not.
- **Your desktop, once shown, is shown.** `--desktop` sends whole pictures to the agent and its
  model provider: notifications, passwords on screen, everything. Nothing is masked.
- **If you deny a capture, Hyprland still sends a picture:** black, with "Permission denied to share
  screen" on it. BloodDive passes it on as a normal picture, because nothing marks it. The agent also
  still gets the application names and places of your windows, which that permission does not cover.
- **A sandbox is a namespace, not a virtual machine.** It shares your kernel, and it can read
  system files that any program of yours can read outside `/home`, `/root`, `/run`, `/mnt`,
  `/media` and `/tmp`, such as `/etc`, `/var`, `/opt` and `/srv`.
- **A Hyprland sandbox has weaker walls than a Sway one.** Hyprland cannot draw without a graphics card,
  so programs inside can use one `/dev/dri/renderD*` device. A fault in your card's driver, or in how it
  keeps programs' memory apart, could let them out or let them read what others draw. They can also
  slow your desktop down or make the card reset. Use `--wm sway`, the default, for programs you do not
  trust.
- **In an i3 sandbox, programs can watch and disturb each other.** Every X11 program can read the whole screen and
  the keyboard, press keys, and change what a key means at the moment BloodDive types. That stays inside the
  sandbox.
- **In an i3 sandbox, a key or button can stay pressed after a crash.** X11 keeps it down when the server that
  pressed it is killed, until the next `blooddive stop` or the next session with input. Ending the sandbox also
  ends it. X11 does not report buttons above 5, which sideways scrolling uses; BloodDive releases them unseen.
- **`/mnt`, `/media` or `/root` created while a sandbox runs is not hidden from it.** Only those that
  existed when it started are. Arch has no `/media`; restart the sandbox if you make one.
- **Text on the screen can try to instruct the agent.** The server tells the agent to treat it as
  content. That is advice to a model, not a barrier.
- **A window can change between the check and the click.** The desktop is checked just before every
  step, but the gap is not zero.
- **`dispatched` means the window manager's side took the input.** Whether the application did what was wanted is for the
  next picture to show.

## Your data

BloodDive writes no pictures, typed text or window titles to disk, and it has no telemetry. The last
picture and the session's requests, typed text included, stay in memory until the session ends, to
report what changed and to recognise repeats. While a sandbox runs, its window manager's log is in
`$XDG_RUNTIME_DIR/blooddive/NAME/`; ending the sandbox deletes it. Window titles are dropped as soon
as the window manager answers. What the agent does with a picture is up to the agent.
