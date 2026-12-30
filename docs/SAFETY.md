# Safety

Each rule below names the test that checks it, in `tests/e2e.py` unless it says otherwise.

| Rule | Test |
| --- | --- |
| Without `--allow-input`, every action is refused | `authority` |
| `--allow-input` without `--sandbox` does not start; your own desktop is never controlled | `authority` |
| One controller per sandbox | `authority` |
| The compositor must be a process inside the named sandbox, as the kernel reports it | `compositor_dies` covers loss; a swapped socket is untested |
| An action is refused if windows, focus or layout changed, or after 30 seconds | `first_demo`, core tests |
| One request id runs at most once | `first_demo`; `core/order_tests.blood` tries every order of 6 events |
| `session_stop`, a cancel and `blooddive stop` end a running action within half a second and nothing stays pressed | `cancel_and_stop_mid_action`, `emergency_stop` |
| `blooddive stop` works when the server is frozen, by ending it | `emergency_stop` |
| Losing the agent or the server leaves nothing pressed | `lost_agent_and_lost_server` |
| A frozen or dead compositor gives a refusal within a deadline | `compositor_hangs`, `compositor_dies` |
| Discovery touches no desktop | `protocol` |
| A sandboxed program sees no home, display, D-Bus or BloodDive records of yours | `sandbox_walls` |

## What it does not protect

- **Clicks have consequences inside the sandbox.** With `--network` or `--share-rw`, the agent can
  reach the network or change those files. BloodDive does not judge what a click means.
- **Your desktop, once shown, is shown.** `--desktop` sends whole pictures to the agent and its
  model provider: notifications, passwords on screen, everything. Nothing is masked.
- **A sandbox is a namespace, not a virtual machine.** It shares your kernel, and it can read
  system files that any program of yours can read outside `/home`, `/root`, `/run`, `/mnt`,
  `/media` and `/tmp`, such as `/etc`, `/var`, `/opt` and `/srv`.
- **Text on the screen can try to instruct the agent.** The server tells the agent to treat it as
  content. That is advice to a model, not a barrier.
- **A window can change between the check and the click.** The desktop is checked just before every
  step, but the gap is not zero.
- **`dispatched` means Sway took the input.** Whether the application did what was wanted is for the
  next picture to show.

## Your data

BloodDive writes no pictures, typed text or window titles to disk, and it has no telemetry. The last
picture and the session's requests, typed text included, stay in memory until the session ends, to
report what changed and to recognise repeats. While a sandbox runs, its Sway log is in
`$XDG_RUNTIME_DIR/blooddive/NAME/`; ending the sandbox deletes it. Window titles are dropped as soon
as Sway answers. What the agent does with a picture is up to the agent.
