# Compared with DeskDive

[DeskDive](https://github.com/lymvista/DeskDive) is the larger project that showed the way. This
compares its development commit `68349a8` (its release is 0.5.2), read rather than run, with BloodDive
0.1.0. DeskDive's own notes call its Sway support capture-only.

| Area | DeskDive | BloodDive |
| --- | --- | --- |
| Systems | Linux, macOS, Windows | Linux with Sway or Hyprland; i3 sandboxes, to look at |
| Pictures on Sway | Runs `grim` | Speaks Wayland itself |
| Input on native Wayland | Reported unavailable | Pointer and keyboard, in sandboxes only |
| Disposable desktops | Headless mode on an existing display | Built in |
| Observe, act, status, stop | Yes | Yes |
| Resume by the agent (`session_resume`) | Yes | No: only a person can |
| Marks on screen (`overlay_annotate`), HUD, tray | Yes | No |
| Accessibility tree | Yes, optional | No |
| Hiding chosen applications | Yes, refuses when unsure | No |
| Asking a person to confirm an action | X11 | No |
| Yielding when a person uses the mouse | X11 | Not needed yet: sandboxes have no person in them |
| Background service, terminal interface | Yes | No |
| Own model connections, voice, recording | Yes | No |
| Portal capture for GNOME and KDE | Yes | No |
