# Setup

## Packages

Ubuntu: `sudo apt install sway bubblewrap clang lld`

Arch and Omarchy: `sudo pacman -S --needed sway bubblewrap clang lld`. This installs Sway beside your
window manager, because a sandbox runs Sway inside unless you ask for Hyprland; it does not change the
desktop you log in to. For Hyprland sandboxes add `labwc`.

For i3 sandboxes, and for `scripts/check`, add `i3-wm xvfb` on Ubuntu or `i3-wm xorg-server-xvfb` on Arch.

`tests/model.py --tasks` also needs GTK 3 for the system's Python. Ubuntu: `sudo apt install python3-gi
gir1.2-gtk-3.0`. Arch: `sudo pacman -S --needed python-gobject gtk3`. BloodDive itself does not need it.

## If `doctor` says `bwrap` cannot create a sandbox

Ubuntu 24.04 and later stop ordinary programs from creating user namespaces. Ubuntu ships a profile
that allows it for `bwrap` alone, switched off. This turns it on; it needs root and affects every
program that uses `bwrap`:

```sh
sudo apt install apparmor-profiles
sudo cp /usr/share/apparmor/extra-profiles/bwrap-userns-restrict /etc/apparmor.d/
sudo apparmor_parser -r /etc/apparmor.d/bwrap-userns-restrict
```

## A desktop for the agent

```sh
blooddive sandbox start --name main --size 1280x720 --share ~/git/my-app
blooddive sandbox run --name main -- ~/git/my-app/build/my-app
blooddive sandbox stop --name main
```

A sandbox sees the system read-only, has an empty home, and has no network. To test a local server,
run the server inside the sandbox too. `--share` shows it a directory read-only; `--share-rw` lets it
write there. What programs print goes to `~/programs.log` inside the sandbox.
`--scale`, `--transform` and `--outputs` imitate other screens.

`blooddive sandbox start --wm hyprland` runs Hyprland instead, for example to see how a program behaves
on Omarchy. It needs Hyprland 0.57 or newer, `labwc`, and a graphics card that `/dev/dri/renderD*`
offers. It uses BloodDive's own settings, not yours. Hyprland accepts only sizes that the scale divides
into whole numbers, such as 1200x720 at 1.5. Its [walls are weaker](SAFETY.md#what-it-does-not-protect).

`blooddive sandbox start --wm i3` runs i3 on an X server of its own, for programs that need X11 or to see how one
behaves there. It has one output, without scale or rotation.

## Connect an agent

`blooddive connect AGENT` prints settings and changes no files. Add `--allow-input` to let the agent
click and type.

| Agent | Command | Where it goes |
| --- | --- | --- |
| OpenCode 1 | `blooddive connect opencode` | `opencode.json` |
| OpenCode 2 | `blooddive connect opencode-v2` | `opencode.json` |
| Claude Code | `blooddive connect claude` | `.mcp.json` in your project |
| Codex | `blooddive connect codex` | `~/.codex/config.toml` |

For Pi and Orbi there is an extension that also starts and ends the sandbox: [Pi and Orbi](ORBI.md).

Use OpenCode 1.14.49 or newer. Version 1.14.48 drops every picture on Linux and says it "could not be
resized" ([its issue 27109](https://github.com/anomalyco/opencode/issues/27109)).

The agent keeps its other tools, such as a shell. For OpenCode 2, the [README](../README.md#quick-start)
has rules that leave it only the desktop.

Start the sandbox before the agent. If the sandbox restarts, restart the agent's server too.

## Let an agent see your own desktop

`blooddive mcp --desktop` shows the agent the Sway or Hyprland desktop it is started in. It can look
and never click or type. Read [what is not protected](SAFETY.md#what-it-does-not-protect) first. Check
that it works with `blooddive screenshot desk.png`.

If Hyprland's `enforce_permissions` is on, Hyprland asks you on the first picture. Until you answer,
BloodDive reports that no picture came in time.

## Stop

```sh
blooddive stop      # ends every agent session now
blooddive resume    # lets new sessions start
```

Bind `blooddive stop` to a key in your own window manager if you want it one press away.
