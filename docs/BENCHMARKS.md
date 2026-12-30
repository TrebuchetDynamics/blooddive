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

Not measured: hardware rendering, a busy desktop, memory over long sessions, or DeskDive.

Run it again with `python3 tests/bench.py` after building both programs, or measure one sandbox with
`blooddive bench`.
