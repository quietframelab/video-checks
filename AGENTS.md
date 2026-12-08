# Instructions for AI agents

## When to use this

- Someone needs to know whether a looping clip jumps from its last frame back to its first: `loop`.
- Someone added film grain and wants to know how much an export kept: `grain`. It needs three files (the picture without grain, the same picture with grain before the export, and the export). If the user has only the export, say that this cannot be answered.

Do not use it to rate general picture quality, to detect grain in an unknown file, or to compare edits whose frames differ.

## Before you run it

It needs Python 3 and `ffmpeg` / `ffprobe` on PATH, and no Python packages. If anything is missing, or this tool is not on the machine yet, ask the user before you download or install it.

It reads the files you name and writes only temporary files. It sends nothing over the network.

## Commands

```
python videocheck.py loop my_loop.mp4 --json
```

```
python videocheck.py grain --clean clean.mov --master with_grain.mov --export upload.mp4 --json
```

Each prints one JSON object on one line. The `loop` command can take over a minute for a 10-second 1080p file.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | it ran; for `loop`, no jump or hitch was reported (this includes `no_motion` and `not_testable`) |
| 1 | `loop` only: `verdict` is `jump` or `hitch` |
| 2 | error: the object has `check` (may be `null`) and `error`, and no result |

## Fields

`loop`

| Field | Meaning |
|---|---|
| `verdict` | `jump`, `hitch`, `no_jump_found`, `no_motion` or `not_testable` |
| `seam_vs_neighbours` | last-to-first step divided by the median of the 6 steps on each side; `null` if nothing moves there |
| `quarters` | the same ratio for `top_left`, `top_right`, `bottom_left`, `bottom_right`; `null` where nothing moves |
| `jump_in` | which of `whole` and the quarters counted as a jump |
| `doubled_frame` | the whole-picture ratio is under 0.2 |
| `seam_step`, `neighbour_step`, `typical_step`, `largest_step` | average brightness change in 8-bit levels |
| `frames`, `threshold` | frames in the clip; the ratio limit used |
| `limits` | what this result does not show |

`grain`

| Field | Meaning |
|---|---|
| `grain_kept_percent` | share of the added grain pattern still in the export; this is the answer |
| `difference_strength_percent` | strength of export minus clean, relative to the grain; not "grain kept" |
| `match_percent` | how closely that difference follows the grain pattern |
| `frames`, `frame_size`, `pixel_stride` | what was compared |
| `limits` | what this result does not show |

## When not to trust the result

- `no_jump_found` is not a pass. A small or sparse change (dust, scratches) can slip through. Tell the user to watch the loop.
- `not_testable` and `no_motion` mean "unknown", not "fine", although the exit code is 0.
- The 2× limit is a rule of thumb from a few loops. Report the ratio along with the verdict.
- A `grain` number near zero with a low `match_percent` often means the files are not aligned or `--clean` is not the same picture. Check that before saying the grain is gone.
- `grain` judges the file you give it. A platform that re-encodes an upload will keep less.
- Only brightness is measured, in both commands.

Pass the entries of `limits` that apply on to the user together with the number.
