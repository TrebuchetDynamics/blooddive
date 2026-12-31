# Architecture

```
agent ── MCP over stdio ── app ── desk ── Sway, Hyprland or i3 in a bwrap sandbox
                            │      │
                            └─ core ┘   (rules; no access to anything)
```

| Package | Holds | May use |
| --- | --- | --- |
| `core` | Coordinates, session rules, request checks, Sway, Hyprland, i3, Wayland and X11 message formats | Nothing: the compiler rejects any clock, file or socket |
| `desk` | Sway, Hyprland and i3 IPC clients, Wayland client, small X11 client, capture, virtual input, sandbox, emergency stop | Files, sockets, processes, a few libc functions |
| `app` | Command line and MCP server | Everything |
| `fixture` | The test window | Not shipped |

One file is not Blood: `integrations/pi/blooddive.ts`, because Pi loads extensions in TypeScript. It
starts a sandbox and `blooddive mcp` for each Pi session, passes calls through, and decides nothing.
[How to use it](ORBI.md).

## An action, step by step

1. The main thread checks the arguments and queues one action. A second is refused as `busy`.
2. The worker asks Sway for the windows and gives them to `Session.admit`, which decides.
3. The request id is recorded **before** anything is sent, so no failure can make it run again.
4. Before each step the worker checks for a stop and that the desktop still matches the picture.
5. After each step it releases what is held and waits for the compositor to confirm.
6. It takes a new picture and reports whether pixels changed.

Whatever a sandbox sends is treated as hostile: counts, sizes and coordinates are checked before use,
and every wait has a deadline.

The main thread never touches the desktop, so it can always answer `session_stop`.

## The emergency stop

`stop.json` holds a count, and each server remembers the count it started with. A running action
rereads the file between events, at most a few milliseconds apart. `blooddive stop` raises the count,
then waits for the lock that a server holds while anything may be pressed. If the lock is not free
within a second it kills that server; Sway then removes its virtual devices.

X11 has no such devices: the X server keeps a key pressed when the program that pressed it dies. So
`blooddive stop` also connects to every i3 sandbox, releases all that is down, and asks whether it is up. A session
with input does the same when it connects.

## Window managers

Pixels come from Wayland, or for i3 from X11; where outputs and windows are does not, so each window manager needs its own
source. `Facts` in `desk/desk.blood` names it, a parser in `core` turns its replies into a `Snapshot`,
and nothing above `Desk.snapshot` knows the difference. A person's own
Hyprland is only ever asked questions.

A Hyprland sandbox (`desk/hyprbox.blood`) starts headless labwc, because Hyprland needs a display to
open on, and makes headless outputs inside Hyprland. Its runtime directory appears a second time at
`/run/bd`, because Hyprland's socket name is long and a socket path holds 107 characters. Hyprland would
keep a dead program's key pressed; the setting `release_pressed_on_close` makes it send a key-up.

An i3 sandbox (`desk/i3box.blood`) starts Xvfb and then i3. `desk/x11.blood` asks the X server for the pixels of
the screen, and presses keys and buttons through the XTEST extension. i3 does not say which windows are visible, so `core/i3.blood` works it out from
workspaces, tabs and fullscreen windows.

i3 and the X server are two programs. After each step BloodDive uses i3's own sync message to wait until i3 has
handled it; otherwise the check before the next step could still see the old focus. The X server gives a closed
window's id to the next program, so a window counts as the same only if its process is the same too.

## Keys

BloodDive brings its own keymap, so the person's layout never matters. It holds every key an agent can name and
all of ASCII from the start. Other characters are added when needed. GTK 3 ignores a shortcut key, such as Tab,
that is new in the keymap it received last.

On X11 there is one keyboard for everybody, so BloodDive reads it before every step that types and uses the keys it
has. A character it lacks goes on a spare key, one no agent can name, and stays there: a slow program looks a key up only when it
handles it, and would read the wrong character if the key had been put back.

## Coordinates

An agent points at pixels of the picture it was given. `View` maps the centre of that pixel to an
exact fraction of the output, in integers. Two facts about Sway 1.9 were found by test: it names
rotations clockwise where Wayland counts anticlockwise, and it expects virtual pointer positions in
the output's unrotated orientation.
Hyprland 0.57 delivers captures already upright, while 0.55 and 0.56 do not according to their source;
`core/hyprland.blood` tells them apart by the reply's format.
