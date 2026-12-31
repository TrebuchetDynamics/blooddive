# A desktop for each Pi or Orbi session

`integrations/pi/blooddive.ts` is an extension for [Pi](https://github.com/earendil-works/pi). Each Pi
session that loads it gets its own Sway sandbox, which is gone within seconds after the session ends,
however it ends. [Orbi](https://github.com/orbi-build/orbi) starts a new Pi session for each
implementer and each reviewer, so each of them gets a fresh desktop.

Tested with Pi 1.10.0 and Pi-Bolt 1.7.3 (Pi 1.11.0) and a scripted model, and with
[a real Orbi delivery](#form-check) on Orbi 0.7.95 and that Pi-Bolt.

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

## Form check

On 2026-12-31 Orbi's implementer ran `tests/form.py` for issue #34. The independent reviewer
repeated the check on a fresh desktop for PR #48. Both Pi logs match the linked comments, including
all four quantities in order: `abc`, `0`, `1000`, `5`. Neither sandbox was still running at audit time.

| Session | Sandbox | Name | Looks | Actions | Order | Tokens | Seconds |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| [Implementer](https://github.com/TrebuchetDynamics/blooddive/issues/34#issuecomment-8262458896) | `pi-c721e369184a` | Ann | 7 | 6 | 351741 | 448,628 | 141.24 |
| [Reviewer](https://github.com/TrebuchetDynamics/blooddive/pull/48#issuecomment-8262544969) | `pi-be53c7d9fade` | Rob | 7 | 6 | 454286 | 242,093 | 45.25 |

Each session had one `desktop_observe` and six `desktop_act` calls. Each action returned a new
look, including picture 7 after Place order. Pictures 2–4 show the invalid quantity selected and
the full error beside it, 5 shows the error gone before Save, and 6 shows the confirmation.
The implementer's shell reported `No orders` after the three invalid attempts. The reviewer
checked the Linux `form_quantity` test result for that file check, not the review desktop's files.

### Repeat the comparison

1. On the Orbi host, open `.worktrees/orbi-TrebuchetDynamics-blooddive-issue-34-0e8ec9f6/.pi-session/`
   under the checkout. Use the two `*.jsonl` files starting at 18:36:24 and 18:41:25 UTC respectively.
   Orbi normally removes the worktree 72 hours after closure. If the logs are gone, the comments
   alone cannot verify the run: `blooddive mcp` keeps no action log.
2. Read one JSON object per line. In assistant `message.content` find the `bash` tool call launching
   `tests/form.py` with `sandbox run --name`. Match the name to the comment. For `desktop_act`,
   compare `arguments.steps` (especially `type` text and clicks) with that comment, not with a
   later shell command posting the comment.
3. Match each desktop call's `id` to the result's `message.toolCallId`. Parse the first content
   item's `text` as JSON. Check `receipt.outcome` is `dispatched` for actions and follow
   `observation_id` (under `observation` for actions). Decode the image item's base64 `data`
   locally to check the actual results, including the final order number. Check shell results for
   the file and test evidence above. Keep pictures and logs private.
4. For each whole session, subtract the first record's `timestamp` from the last and sum assistant
   `message.usage.totalTokens` across turns, including cached input. These are not desktop-only costs.
5. Run `blooddive sandbox status` as the same user with the same `XDG_RUNTIME_DIR`. Neither name
   should appear; other sessions may still be running.
