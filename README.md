# video-checks

Two command-line measurements for video files: whether a loop jumps from its last frame back to its first, and how much added film grain is still there after an export. Use it if you want a number a script or an agent can read; it is not a picture-quality score and it does not replace watching the clip.

| Question | Command | Files you need |
|---|---|---|
| Does this loop jump? | `loop` | the loop itself |
| How much of my grain survived? | `grain` | **three**: the picture without grain, the same picture with grain, and the export |

`grain` cannot answer from an exported file alone.

## Requirements

Python 3 and `ffmpeg` / `ffprobe` on your PATH. No Python packages. Nothing is uploaded and your files are not changed.

Tested on Windows 11 with Python 3.11 and ffmpeg 9.0.2. Other systems and versions have not been tried.

## Loop seam

```
python videocheck.py loop my_loop.mp4
python videocheck.py loop my_loop.mp4 --json
```

It plays the file twice in a row, measures the average brightness change between neighbouring frames, and compares the step from the last frame to the first with the six steps on each side of it. It does this for the whole picture and again for each quarter, so a jump in one corner is not averaged away.

| `verdict` | Meaning | Exit code |
|---|---|---|
| `jump` | in the whole picture or in one quarter, the seam step is more than 2× its neighbours | 1 |
| `hitch` | the seam step is under 0.2× its neighbours: the last frame is probably a copy of the first | 1 |
| `no_jump_found` | the seam step is about the size of its neighbours | 0 |
| `no_motion` | nothing moves around the seam | 0 |
| `not_testable` | random grain or noise (frames two apart differ as much as neighbours): a good loop and a cut one look the same to this check | 0 |

An error exits with code 2. Read `verdict`, not only the exit code: 0 also covers "could not tell".

The limit of 2× comes from trying a few loops. It is not a standard; change it with `--threshold` (1 or more).

The JSON also has `seam_vs_neighbours` (whole picture), `quarters` (one ratio each, `null` where nothing moves), `jump_in` (which of those crossed the limit) and `doubled_frame`.

It reads every frame twice and is not fast: a 10-second 1080p loop took between 16 and 70 seconds on our test machine.

**`no_jump_found` is not proof.** Only average brightness change is compared, so a small object that jumps can still be missed. In our own tests, a dust-and-scratches loop that had been cut short on purpose still scored 0.8×.

## Grain left after an export

```
python videocheck.py grain --clean clean.mov --master with_grain.mov --export upload.mp4
python videocheck.py grain --clean clean.mov --master with_grain.mov --export upload.mp4 --json
```

- `--clean`: your edit with the grain layer turned off.
- `--master`: the same edit with grain on.
- `--export`: the file you want to judge.

Export `--clean` and `--master` with the same lossless or very high quality setting. All three need the same frame size (as displayed, after any rotation flag) and the same frames in the same order; shifted by one frame, the result drops to about zero.

| Field | Meaning |
|---|---|
| `grain_kept_percent` | how much of the grain pattern you added is still in the export |
| `difference_strength_percent` | how strongly the export differs from the clean picture, compared with the grain. It can stay near or above 100 while little grain is left, because compression adds noise of its own |
| `match_percent` | how closely that difference follows your grain pattern |

It compares the first 120 frames (`--frames`) and every 17th pixel (`--stride 1` uses all of them and is much slower). Brightness only: colour grain is not measured. A platform that re-encodes your upload will keep less than this.

## For agents

`--json` prints one object on one line, with the numbers, the verdict (`loop`) and a `limits` list that says what the result does not show. Errors are an object with an `error` field.

## Tests

```
python -m unittest -v
```

The tests make their own small clips with ffmpeg.

## License

MIT, see [LICENSE](LICENSE).
