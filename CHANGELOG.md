# Changelog

## Unreleased (0.1.0)

First working version: disposable Sway desktops, native Wayland capture, pointer and keyboard input
in sandboxes, an MCP server with four tools, and an emergency stop.

Sandboxes start on Arch Linux, which has no `/media`.

`--desktop`, `screenshot`, `windows`, `outputs` and `doctor` also work on Hyprland.

`sandbox start --wm hyprland` gives an agent a disposable Hyprland desktop.

`sandbox start --wm i3` runs i3 on its own X server. An agent can look at it; input comes later.

A real vision model has finished a task in a sandbox: DeepSeek V4.1 Flash 1214 through OpenCode 2 placed an
order in a form in 15 of 15 runs. Two of them at once, each on its own desktop, finished 10 of 10.

The benchmarks show what an agent at work costs, with 1, 2 and 4 at once.

Tab and other keys work in GTK 3 programs right after new text. A refused step says which field is wrong.

A step of `desktop_act` says what it does in `action`, which was called `kind`. Some model backends could not send
key presses with the old name.

`integrations/pi/blooddive.ts` gives each Pi session, and so each Orbi agent, its own desktop.

The README has rules that leave an OpenCode 2 agent the desktop and no shell on your computer.
