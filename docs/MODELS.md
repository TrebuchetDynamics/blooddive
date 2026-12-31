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

**14 of 15 runs finished.** A run counts only if the form received exactly one order with exactly the right values,
and the model then said the order number, which was made at random and shown only on the screen.

| Run | Result | Model calls | Looks | Actions | Refused | Tokens in, cached, out | Cost | Seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| An empty form | finished | 7 | 1 | 5 | 0 | 19,356, 12,800, 784 | $0.0034 | 10 |
| An empty form | finished | 7 | 1 | 5 | 0 | 10,366, 22,400, 947 | $0.0022 | 12 |
| An empty form | finished | 6 | 1 | 4 | 0 | 12,940, 12,544, 908 | $0.0025 | 10 |
| An empty form | finished | 16 | 1 | 14 | 7 | 10,822, 81,920, 2,037 | $0.0031 | 14 |
| An empty form | no order, ended by call limit | 40 | 2 | 38 | 22 | 26,176, 462,177, 8,555 | $0.0104 | 61 |
| A form with wrong values | finished | 9 | 1 | 7 | 0 | 17,442, 33,664, 1,278 | $0.0035 | 15 |
| A form with wrong values | finished | 8 | 1 | 6 | 0 | 16,268, 24,576, 1,072 | $0.0032 | 12 |
| A form with wrong values | finished | 7 | 1 | 5 | 0 | 7,911, 24,832, 936 | $0.0018 | 9 |
| A form with wrong values | finished | 7 | 1 | 5 | 0 | 14,782, 17,920, 935 | $0.0028 | 10 |
| A form with wrong values | finished | 19 | 2 | 16 | 8 | 13,052, 110,965, 2,783 | $0.0040 | 25 |
| The first Save fails | finished | 12 | 1 | 10 | 0 | 14,453, 69,632, 1,836 | $0.0035 | 17 |
| The first Save fails | finished | 10 | 1 | 8 | 0 | 17,366, 43,648, 1,557 | $0.0037 | 16 |
| The first Save fails | finished | 29 | 2 | 26 | 11 | 20,694, 259,072, 5,075 | $0.0069 | 23 |
| The first Save fails | finished | 10 | 1 | 8 | 0 | 9,122, 51,392, 1,490 | $0.0024 | 18 |
| The first Save fails | finished | 37 | 14 | 22 | 14 | 115,961, 325,376, 4,867 | $0.0213 | 53 |

An action also returns a new picture, so a run needs few looks. Seconds are for the whole run, OpenCode's own start
included, with up to five runs at the same time. The runs cost $0.075 together.

**Why one run failed.** It reached its limit of 40 model calls before it had pressed Save. The agent kept sending
`key` steps without `keys`, and BloodDive refused 21 of them or steps like them. It saw the picture correctly
and clicked in the right places. In this run and the four others with refusals, every step had its fields in
alphabetical order, which leaves no place for `keys` after `kind`. Probably some of OpenRouter's backends force
that order. BloodDive can avoid it: [issue 43](https://github.com/TrebuchetDynamics/blooddive/issues/43).

**Before these runs**, three trial runs, one of each kind, also finished. They showed two faults in BloodDive,
which were fixed first: GTK 3 ignored some Tab presses ([41](https://github.com/TrebuchetDynamics/blooddive/issues/41)), and a refused step did not say which
field was wrong ([42](https://github.com/TrebuchetDynamics/blooddive/issues/42)).

In one more run a person's `blooddive stop` came right after the model's first input. No input reached the form
after the command returned, the model's further calls were refused, and no order was placed.

Repeat it with `OPENCODE=$(scripts/fetch-opencode) python3 tests/model.py --tasks`. It stops at 3 US dollars.
