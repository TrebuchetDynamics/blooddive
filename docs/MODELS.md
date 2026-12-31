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
