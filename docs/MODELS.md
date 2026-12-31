# Models

Which models can find a button in a BloodDive picture. BloodDive works with any model that accepts
pictures and tools; this only picks one for the project's own demonstrations.

2026-12-31, OpenCode 2.7.0, provider `openrouter`. Each model had the same 10 rounds: a fresh Sway
sandbox, a window at a random size and place, and the request to click its blue button once. The
window's own log decides: a hit is a counter at exactly 1.

| Model | Hits | Seconds per model call, median | Model calls | Tokens in, cached, out | Cost |
| --- | --- | --- | --- | --- | --- |
| deepseek/deepseek-v4.1-flash-1214 | 10 of 10 | 0.9 | 32 | 42,605, 45,747, 3,711 | $0.009 |

Cost is what OpenCode reported, or the list price of the tokens if that is higher. A
round's first call is not in the median, because its time includes OpenCode's own start.

**Chosen: deepseek/deepseek-v4.1-flash-1214.** The owner picked it, and it reached the 8 hits of 10
that were asked for. No other model was compared.

Repeat it with `OPENCODE=$(scripts/fetch-opencode) python3 tests/model.py --choose`. It needs your own
OpenRouter key in OpenCode and stops at 2 US dollars.

## A whole task

2026-12-31, deepseek/deepseek-v4.1-flash-1214, OpenCode 2.7.0, provider `openrouter`. The model filled in the order
form in `tests/form.py`, a GTK 3 program, in a fresh Sway sandbox: a name, a quantity, a delivery choice from a
menu, a check box, Save, and a question to confirm. It got the values to enter and no other help.

**15 of 15 runs finished.** A run counts only if the form received exactly one order with exactly the right values,
and the model then said the order number, which was made at random and shown only on the screen.

| Run | Result | Model calls | Looks | Actions | Refused | Tokens in, cached, out | Cost | Seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| An empty form | finished | 7 | 1 | 5 | 0 | 7,578, 25,215, 919 | $0.0018 | 10 |
| An empty form | finished | 7 | 1 | 5 | 0 | 7,448, 24,960, 920 | $0.0017 | 15 |
| An empty form | finished | 8 | 1 | 6 | 0 | 7,640, 32,640, 883 | $0.0018 | 9 |
| An empty form | finished | 8 | 1 | 6 | 0 | 9,921, 30,720, 1,019 | $0.0022 | 10 |
| An empty form | finished | 8 | 1 | 6 | 0 | 9,393, 31,616, 1,026 | $0.0021 | 12 |
| A form with wrong values | finished | 7 | 1 | 5 | 0 | 9,011, 24,064, 1,042 | $0.0020 | 11 |
| A form with wrong values | finished | 14 | 3 | 10 | 1 | 23,714, 80,256, 4,151 | $0.0063 | 33 |
| A form with wrong values | finished | 6 | 1 | 4 | 0 | 5,844, 20,736, 1,165 | $0.0016 | 8 |
| A form with wrong values | finished | 8 | 1 | 6 | 0 | 7,407, 35,072, 1,425 | $0.0021 | 11 |
| A form with wrong values | finished | 7 | 1 | 5 | 0 | 7,551, 25,344, 999 | $0.0018 | 10 |
| The first Save fails | finished | 10 | 1 | 8 | 0 | 12,234, 47,360, 1,213 | $0.0027 | 11 |
| The first Save fails | finished | 8 | 1 | 6 | 0 | 20,295, 22,528, 1,746 | $0.0042 | 18 |
| The first Save fails | finished | 11 | 1 | 9 | 0 | 11,621, 60,116, 1,850 | $0.0030 | 17 |
| The first Save fails | finished | 10 | 1 | 8 | 0 | 28,884, 31,360, 1,410 | $0.0053 | 18 |
| The first Save fails | finished | 10 | 1 | 8 | 0 | 13,045, 48,640, 1,683 | $0.0031 | 13 |

An action also returns a new picture, so a run needs few looks. Seconds are for the whole run, OpenCode's own start
included, with up to five runs at the same time. The runs cost $0.042 together.

The one refused action pointed outside the picture the model had asked for. It corrected that itself.

**Earlier the same day**, with the same tasks and model, 14 of 15 finished. In 5 of those runs most `key` steps came
without their `keys`, 61 actions were refused, and one run reached its limit of 40 model calls. Every step in those
runs had its fields in alphabetical order. The field that says what a step does was called `kind` then, and `keys`
sorts before it, so it could not follow. Probably some of OpenRouter's backends force that order. The field is now
called `action`, which sorts first ([issue 43](https://github.com/TrebuchetDynamics/blooddive/issues/43)). Two other faults were found and fixed before that round:
GTK 3 ignored some Tab presses ([41](https://github.com/TrebuchetDynamics/blooddive/issues/41)), and a refused step did not say which field was wrong ([42](https://github.com/TrebuchetDynamics/blooddive/issues/42)).

In one more run a person's `blooddive stop` came right after the model's first input. No input reached the form
after the command returned, the model's further calls were refused, and no order was placed.

Repeat it with `OPENCODE=$(scripts/fetch-opencode) python3 tests/model.py --tasks`. It stops at 3 US dollars.

## Two agents at once

2026-12-31, deepseek/deepseek-v4.1-flash-1214, OpenCode 2.7.0, provider `openrouter`. Two OpenCode processes, each with its
own home, BloodDive server and Sway sandbox, started together and placed different orders in the form above. Every
value differed between the two.

**10 of 10 sessions finished.** **No form ever held a value meant for the other**, and no agent said the other's order number.
The form writes down every value its fields ever hold.

| Pair | Finished | Both acting | Both waiting for the model | Model calls | Cost | Seconds |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 2 of 2 | 4.0 s | 5.0 s | 7 and 7 | $0.0031 | 8 |
| 2 | 2 of 2 | 4.7 s | 6.9 s | 7 and 7 | $0.0034 | 11 |
| 3 | 2 of 2 | 5.8 s | 7.5 s | 9 and 7 | $0.0036 | 10 |
| 4 | 2 of 2 | 7.4 s | 9.4 s | 8 and 9 | $0.0043 | 14 |
| 5 | 2 of 2 | 6.9 s | 9.4 s | 9 and 9 | $0.0043 | 14 |

"Both acting" is the time between the first and last action that the two sessions share.

In one more pair, the first agent was asked to fill in one field and end its session with `session_stop`. The other
went on acting after that and finished.

To show that a mix-up would be noticed, one last pair got each other's desktops on purpose. The check reported both
forms.

Repeat it with `OPENCODE=$(scripts/fetch-opencode) python3 tests/model.py --pair`. It stops at 3 US dollars.
