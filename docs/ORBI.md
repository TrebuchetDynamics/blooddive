# A desktop for each Pi or Orbi session

`integrations/pi/blooddive.ts` is an extension for [Pi](https://github.com/earendil-works/pi). Each Pi
session that loads it gets its own Sway sandbox, which is gone within seconds after the session ends,
however it ends. [Orbi](https://github.com/orbi-build/orbi) starts a new Pi session for each
implementer and each reviewer, so each of them gets a fresh desktop.

Tested with Pi 1.10.0 and a scripted model. Orbi 0.7.41 accepts the settings below; no Orbi delivery has
used them yet.

## Try it in Pi

```sh
BLOODDIVE=/path/to/blooddive/build/blooddive pi --extension /path/to/blooddive/integrations/pi/blooddive.ts
```

Without `BLOODDIVE`, the extension uses the `blooddive` on your `PATH`.

## Add it to Orbi

Add this to the `orbi.toml` of your own deployment, with your paths. Orbi refuses it in a repository's
`.github/orbi.toml`.

```toml
[[pi_extensions]]
source = "/path/to/blooddive/integrations/pi/blooddive.ts"
env = { BLOODDIVE = "/path/to/blooddive/build/blooddive" }
```

Orbi must run with your `XDG_RUNTIME_DIR` set, as it is in a systemd user service.

## What the agent gets

- The four tools in the [README](../README.md#what-the-agent-gets), with input allowed.
- In the description of `desktop_observe`, the sandbox's name and the command that starts a program in
  it. The agent runs that command in its own shell.
- A sandbox that sees the session's directory read-only. If that directory is your home or contains it,
  the sandbox sees none of it.

If the desktop is not ready within 10 seconds, the session goes on without one, and the tools say why.
If BloodDive's server ends during a session, the tools say so and the session gets no second desktop.
Orbi can cause that when it clears away the processes of a session that stalled.

The extension limits only its own tools, not the agent's shell:
[what is not protected](SAFETY.md#what-it-does-not-protect).
