# BloodDive

**Lets an AI agent see and use a Linux desktop, inside limits you set. Written in Blood.**

BloodDive is an MCP server for coding agents such as OpenCode, Claude Code and Codex. It gives them
a disposable Sway, Hyprland or i3 desktop to look at, click and type in. It can also show them your own Sway
or Hyprland desktop, but it will never control that one.

> **Early prototype.** It is tested on Ubuntu 24.04 with Sway 1.9, and in a container on Arch Linux
> with Sway 1.12 and Hyprland 0.57.2. [What works and what does not](docs/STATUS.md).

## Quick start

You need `sway`, `bubblewrap` and Clang 16 or newer. The build downloads its own pinned Blood
compiler into the checkout and changes nothing else.

```sh
sudo apt install sway bubblewrap clang lld   # Arch: sudo pacman -S --needed, same names
git clone https://github.com/TrebuchetDynamics/blooddive && cd blooddive
scripts/bootstrap
scripts/blood build --release app -o build/blooddive
build/blooddive doctor
```

Start a desktop, put a program in it, and look:

```sh
build/blooddive sandbox start
build/blooddive sandbox run -- foot
build/blooddive screenshot desk.png --sandbox main
```

Then print the settings for your agent and paste them in:

```sh
build/blooddive connect opencode --allow-input
```

[A desktop for each Pi or Orbi session](docs/ORBI.md) needs no setup per sandbox.
[Setup for each agent](docs/SETUP.md), including a bug to know about in OpenCode 1.14.48.

**Your agent keeps its other tools, such as a shell on your computer.** For an OpenCode 2 session that
should have the desktop and nothing else, add this to the same `opencode.json`:

```json
"permissions": [
  { "action": "*", "resource": "*", "effect": "deny" },
  { "action": "blooddive_*", "resource": "*", "effect": "allow" }
]
```

## What the agent gets

| Tool | Does |
| --- | --- |
| `desktop_observe` | Takes a picture of an output or part of it, and lists the windows on it |
| `desktop_act` | Up to 12 steps: move, click, drag, scroll, key, type, wait |
| `session_status` | Says what this session may do, and what became of an action |
| `session_stop` | Ends the session and lets go of every key and button |

Every action names the picture it was planned on. If windows, focus or layout changed since, it is
refused. A repeated request returns the first result and does nothing.

## Who decides

You do, when you start the server. No tool can add to it.

| You run | The agent can |
| --- | --- |
| `blooddive mcp` | Ask for status only |
| `blooddive mcp --desktop` | See your desktop |
| `blooddive mcp --sandbox main` | See that sandbox |
| `blooddive mcp --sandbox main --allow-input` | See and control that sandbox |

`blooddive stop` ends every agent session at once, even if a server has frozen.
[How that works, and what it does not protect](docs/SAFETY.md).

## More

[Architecture](docs/ARCHITECTURE.md) · [Models](docs/MODELS.md) · [Benchmarks](docs/BENCHMARKS.md) ·
[Compared with DeskDive](docs/PARITY.md) · [Notes on Blood](docs/BLOOD.md) ·
[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

MIT licensed, by Trebuchet Dynamics. BloodDive is independent: it is not affiliated with DeskDive,
OpenCode or anomalyco, and contains no DeskDive code.
