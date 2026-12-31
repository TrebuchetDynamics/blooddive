# Benchmarks

2026-12-30, Ryzen 9 5900X, Ubuntu 24.04, Sway 1.9 with its software renderer, a terminal full of
text on screen. Median milliseconds, with the 95th percentile in brackets. One machine, one run:
treat small differences as noise.

| Output | Observe, PNG | Observe, JPEG | `grim`, full PNG | Pointer move |
| --- | --- | --- | --- | --- |
| 1280x720 | 16 (21) | 16 (20) | 26 (30) | 0.2 (0.2) |
| 1920x1080 | 26 (30) | 16 (21) | 56 (60) | 0.2 (0.2) |
| 3840x2160 | 64 (70) | 53 (57) | 204 (212) | 0.2 (0.3) |

*Observe* is the round trip an agent waits for: two window queries, capture, scaling to at most 1280
pixels, encoding and reply. `grim` is a new process writing a full-size PNG, so at the larger sizes it
encodes far more pixels. It is here for scale, not as a contest.

At 4K the capture itself takes 23 ms, most of it waiting for Sway and converting pixels. PNG
encoding of the scaled picture takes 9 to 12 ms.

Not measured: hardware rendering, a busy desktop, memory over long sessions, or DeskDive. What an agent at work
costs is [below](#an-agent-at-work).

Run it again with `python3 tests/bench.py` after building both programs, or measure one sandbox with
`blooddive bench`.

## An agent at work

2026-12-31, AMD Ryzen 9 5900X 12-Core Processor with 24 threads, Ubuntu 24.04.5 LTS, kernel 7.0.0, Sway 1.9 with its software renderer,
OpenCode 2.7.0, `deepseek/deepseek-v4.1-flash-1214` through `openrouter`. The task is the first form task in
[Models](MODELS.md#a-whole-task), at 1280x720. 10 sessions were planned for each number of agents at once; 10, 10, 10 were started.
They cost $0.065 together. Other programs were running on the machine.

Each cell gives the median, the 95th percentile in brackets, and the number of samples. With few samples the 95th
percentile is simply the largest.

### Model time

Seconds that OpenCode waited for a whole reply, without tool time. Each session's first call is left out, because its
time includes OpenCode's own start.

| Agents at once | Seconds per model call |
| --- | --- |
| 1 | 0.90 (2.48), 66 |
| 2 | 0.79 (1.80), 77 |
| 4 | 0.92 (2.35), 62 |

### Picture time

Milliseconds from request to answer, measured between OpenCode and BloodDive. The scripted model asks for 40 pictures in
a row and does nothing else, so it shows BloodDive without the provider. A session's first look also connects to the
desktop and creates the pointer and keyboard. The real model rarely looks a second time.

| Agents at once | First look, real model | First look, scripted | Later looks, real model | Later looks, scripted | Picture, KB |
| --- | --- | --- | --- | --- | --- |
| 1 | 82.5 (84.0), 10 | 82.4 (82.7), 4 | none | 10.8 (20.8), 156 | 13.1 (13.1), 10 |
| 2 | 83.3 (90.4), 10 | 82.6 (83.5), 4 | 8.2 (15.9), 4 | 11.4 (20.3), 156 | 13.1 (16.8), 14 |
| 4 | 84.0 (89.0), 10 | 85.6 (87.4), 4 | 5.4 (5.4), 1 | 12.3 (20.3), 156 | 13.1 (13.1), 11 |

A model mostly sees the picture that comes back with an action. Such an answer took, steps and settling included:

| Agents at once | Real model: `desktop_act` | Picture, KB |
| --- | --- | --- |
| 1 | 326.6 (518.1), 56 | 14.8 (20.4), 56 |
| 2 | 298.4 (384.6), 63 | 14.8 (20.4), 63 |
| 4 | 327.2 (382.4), 51 | 14.7 (20.3), 51 |

### Tokens

Input leaves out what the provider had cached.

| Agents at once | Input per call | Cached per call | Output per call |
| --- | --- | --- | --- |
| 1 | 1,020 (2,067), 76 | 3,584 (7,424), 76 | 122 (252), 76 |
| 2 | 901 (2,416), 87 | 4,608 (8,960), 87 | 124 (252), 87 |
| 4 | 1,080 (2,801), 72 | 3,584 (7,296), 72 | 126 (281), 72 |

| Agents at once | Input per task | Cached per task | Output per task | US cents per task |
| --- | --- | --- | --- | --- |
| 1 | 8,270 (14,264), 10 | 25,664 (48,768), 10 | 898 (1,170), 10 | 0.19 (0.29), 10 |
| 2 | 8,818 (18,904), 10 | 32,384 (76,416), 10 | 1,050 (2,099), 10 | 0.20 (0.37), 10 |
| 4 | 8,663 (18,552), 10 | 22,464 (40,704), 10 | 880 (1,245), 10 | 0.19 (0.34), 10 |

### Finished tasks

| Agents at once | Finished | Seconds per task | Model calls per task |
| --- | --- | --- | --- |
| 1 | 10 of 10 | 11.2 (14.8), 10 | 8 (10), 10 |
| 2 | 10 of 10 | 10.5 (24.4), 10 | 8 (12), 10 |
| 4 | 10 of 10 | 11.1 (23.5), 10 | 7 (9), 10 |

No session failed.

### Memory

The most each session used at one moment, in MB of PSS, which divides shared pages among the processes that share
them. So a desktop looks smaller when others run beside it.

| Agents at once | Sandbox with its programs | `blooddive mcp` | OpenCode |
| --- | --- | --- | --- |
| 1 | 48 (50), 10 | 20.8 (20.8), 10 | 542 (582), 10 |
| 2 | 46 (50), 10 | 19.4 (20.8), 10 | 506 (549), 10 |
| 4 | 39 (47), 10 | 18.7 (20.8), 10 | 486 (525), 10 |

### Side by side

Processor seconds that one session used from OpenCode's start to its end.

| Agents at once | Sandbox with its programs | `blooddive mcp` | OpenCode | All sessions done after |
| --- | --- | --- | --- | --- |
| 1 | 0.29 (0.36), 10 | 0.14 (0.20), 10 | 3.33 (4.08), 10 | 124 s |
| 2 | 0.34 (0.43), 10 | 0.17 (0.26), 10 | 3.83 (4.37), 10 | 70 s |
| 4 | 0.30 (0.35), 10 | 0.15 (0.16), 10 | 3.69 (4.19), 10 | 38 s |

From 1 to 4 agents at once, BloodDive's own time for a later look went from 10.8 to 12.3 ms (scripted model, medians).

### What measuring costs

A small program between OpenCode and BloodDive notes the times. It held each message for 0.002 ms (0.008 ms), 1143. A whole
`session_status` call took 0.050 ms without it and 0.060 ms with it, a `desktop_observe` call 15.89 and 16.14 ms
(medians of 400 and 150). Memory was sampled four times a second.

Repeat it with `OPENCODE=$(scripts/fetch-opencode) python3 tests/measure.py`. It needs your own OpenRouter key in
OpenCode and stops at 6 US dollars. `--scripted` runs only the free part.
