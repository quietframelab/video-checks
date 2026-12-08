#!/usr/bin/env python3
"""Two measurements on video files. Needs Python 3.9+ and ffmpeg/ffprobe on PATH; no packages.

  videocheck.py loop  FILE                                  does the last frame jump back to the first?
  videocheck.py grain --clean A --master B --export C       how much of the added grain is left?

Brightness only. Nothing is uploaded and no file is changed.
"""

import argparse
import json
import math
import operator
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

WINDOW = 6          # steps taken on each side of the seam
JUMP_RATIO = 2.0    # rule of thumb from a few loops, not a standard
HITCH_RATIO = 0.2   # below this the last frame is probably a copy of the first
STILL = 0.01        # mean change (8-bit levels) below which nothing is moving
FLOOR = 0.05        # a quarter's seam step below this is too small to call a jump
QUARTERS = {"top_left": "0:0", "top_right": "trunc(iw/2):0",
            "bottom_left": "0:trunc(ih/2)", "bottom_right": "trunc(iw/2):trunc(ih/2)"}


class CheckError(Exception):
    pass


def tool(name):
    exe = shutil.which(name)
    if not exe:
        raise CheckError("%s was not found on PATH" % name)
    return exe


def existing(path):
    p = Path(path)
    if not p.is_file():
        raise CheckError("file not found: %s" % path)
    return p.resolve()


def size_of(path):
    """Frame size as it is shown: ffmpeg turns the picture when the file carries a rotation."""
    r = subprocess.run([tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:stream_side_data=rotation", "-of", "json", str(path)],
                       capture_output=True, encoding="utf-8", errors="replace")
    try:
        stream = json.loads(r.stdout)["streams"][0]
        width, height = int(stream["width"]), int(stream["height"])
        turn = next((float(d["rotation"]) for d in stream.get("side_data_list", []) if "rotation" in d), 0)
    except (IndexError, KeyError, TypeError, ValueError):
        raise CheckError("no video stream could be read in %s" % path.name) from None
    return (height, width) if round(turn) % 180 == 90 else (width, height)


# ---------------------------------------------------------------- loop seam

def frame_steps(path):
    """Mean brightness change between neighbouring frames of the file played twice in a row,
    for the whole picture and for each quarter of it."""
    regions = ["whole"] + list(QUARTERS)
    chains = ["[0:v:0]format=gray,split=2[next][skip]",
              "[next]tblend=all_mode=difference,split=%d%s" % (len(regions), "".join("[in_%s]" % r for r in regions)),
              "[skip]select='not(mod(n,2))',tblend=all_mode=difference,signalstats,"
              "metadata=print:key=lavfi.signalstats.YAVG:file=apart.txt[out_apart]"]
    for r in regions:
        crop = "crop=trunc(iw/2):trunc(ih/2):%s," % QUARTERS[r] if r in QUARTERS else ""
        chains.append("[in_%s]%ssignalstats,metadata=print:key=lavfi.signalstats.YAVG:file=%s.txt[out_%s]"
                      % (r, crop, r, r))
    regions.append("apart")
    maps = [arg for r in regions for arg in ("-map", "[out_%s]" % r)]
    with tempfile.TemporaryDirectory(prefix="videocheck_") as tmp:  # bare file names avoid filter escaping
        r = subprocess.run([tool("ffmpeg"), "-v", "error", "-stream_loop", "1", "-i", str(path),
                            "-filter_complex", ";".join(chains), *maps, "-fps_mode", "passthrough", "-f", "null", "-"],
                           cwd=tmp, capture_output=True, encoding="utf-8", errors="replace")
        if r.returncode:
            raise CheckError("ffmpeg failed: %s" % r.stderr.strip()[-300:])
        found = {}
        for region in regions:
            out = Path(tmp) / (region + ".txt")
            lines = out.read_text().splitlines() if out.exists() else []
            found[region] = [float(line.split("=")[1]) for line in lines if "YAVG=" in line]
    return found


def seam_of(steps):
    frames = (len(steps) + 1) // 2
    inside, seam = steps[:frames - 1], steps[frames - 1]
    near = statistics.median(inside[-WINDOW:] + inside[:WINDOW])
    return frames, inside, seam, near, seam / near if near >= STILL else None


def loop_report(regions, threshold=JUMP_RATIO):
    steps = regions["whole"]
    if len(steps) % 2 == 0 or len(steps) < 2 * WINDOW + 1:
        raise CheckError("need a clip of at least %d frames that ffmpeg can play twice (got %d steps)"
                         % (WINDOW + 1, len(steps)))
    frames, inside, seam, near, ratio = seam_of(steps)
    typical, largest = statistics.median(inside), max(inside)
    quarters, jumping = {}, []
    for name in QUARTERS:
        _, _, q_seam, _, q_ratio = seam_of(regions[name])
        quarters[name] = None if q_ratio is None else round(q_ratio, 2)
        sudden = q_seam >= 0.5 if q_ratio is None else q_ratio > threshold and q_seam >= FLOOR
        if sudden:
            jumping.append(name)
    whole_jumps = seam >= 0.5 if ratio is None else ratio > threshold
    doubled = ratio is not None and ratio < HITCH_RATIO
    notes = ["The picture is compared as a whole and in four quarters, by average brightness change: "
             "a small object that jumps can still be missed.",
             "A low ratio is not proof of a clean loop; a broken slow loop can score low. Watch it a few times."]
    if whole_jumps or jumping:
        verdict = "jump"
    elif doubled:
        verdict = "hitch"
    elif ratio is None:
        verdict = "no_motion"
    else:
        verdict = "no_jump_found"
    apart = statistics.median(regions["apart"]) if regions.get("apart") else 0
    if typical > 5 and largest < typical * 1.05 and 0.9 < apart / typical < 1.1:
        notes.insert(0, "Frames two apart differ as much as neighbouring frames (random grain or noise). There is no "
                        "continuity to break, so this check cannot tell a good loop from a cut one.")
        if verdict == "no_jump_found":
            verdict = "not_testable"
    return {"check": "loop", "verdict": verdict, "seam_vs_neighbours": None if ratio is None else round(ratio, 2),
            "doubled_frame": doubled, "quarters": quarters, "jump_in": (["whole"] if whole_jumps else []) + jumping,
            "seam_step": round(seam, 3), "neighbour_step": round(near, 3), "typical_step": round(typical, 3),
            "largest_step": round(largest, 3), "frames": frames, "threshold": threshold, "limits": notes}


MEANING = {"jump": "The step from the last frame to the first is much bigger than its neighbours: look for a jump.",
           "hitch": "The last frame is nearly the same as the first while the picture moves: expect a short stall.",
           "no_jump_found": "The seam step is about the size of its neighbours.",
           "no_motion": "Nothing moves around the seam, so there is nothing to compare.",
           "not_testable": "This kind of picture cannot be checked this way."}


# ---------------------------------------------------------------- grain

def gray_frames(path, width, height, limit, errors):
    p = subprocess.Popen([tool("ffmpeg"), "-v", "error", "-i", str(path), "-map", "0:v:0",
                          "-fps_mode", "passthrough", "-frames:v", str(limit), "-f", "rawvideo", "-pix_fmt", "gray",
                          "-"], stdout=subprocess.PIPE, stderr=errors)
    try:
        while True:
            buf = p.stdout.read(width * height)
            if len(buf) < width * height:
                break
            yield buf
        if p.wait():
            raise CheckError("ffmpeg failed on %s" % path.name)
    finally:
        p.stdout.close()
        if p.poll() is None:
            p.kill()
            p.wait()


def grain_report(clean, master, export, frames=120, stride=17):
    paths = [existing(p) for p in (clean, master, export)]
    sizes = [size_of(p) for p in paths]
    if len(set(sizes)) != 1:
        raise CheckError("the three files must have the same frame size, got %s"
                         % ", ".join("%dx%d" % s for s in sizes))
    width, height = sizes[0]
    if stride > 1 and width * height // stride < 1000:
        raise CheckError("--stride %d leaves too few pixels of a %dx%d frame to measure; use %d or less"
                         % (stride, width, height, max(1, width * height // 1000)))
    sg = sx = sgx = 0.0
    count = 0
    with tempfile.TemporaryFile() as errors:
        streams = [gray_frames(p, width, height, frames, errors) for p in paths]
        try:
            while True:
                got = [next(s, None) for s in streams]
                if all(g is None for g in got):
                    break
                if any(g is None for g in got):
                    raise CheckError("the three files do not have the same number of frames; trim them to match")
                b, m, e = (g[::stride] for g in got)
                grain = list(map(operator.sub, m, b))   # what was added
                left = list(map(operator.sub, e, b))    # how the export differs from the clean picture
                n, mg, mx = len(grain), sum(grain), sum(left)
                sg += sum(map(operator.mul, grain, grain)) - mg * mg / n
                sx += sum(map(operator.mul, left, left)) - mx * mx / n
                sgx += sum(map(operator.mul, grain, left)) - mg * mx / n
                count += 1
        finally:
            for s in streams:
                s.close()
    if not count:
        raise CheckError("no frames could be decoded")
    if sg <= 0:
        raise CheckError("--clean and --master look identical: there is no grain to measure")
    kept = 100 * sgx / sg
    match = 100 * sgx / math.sqrt(sg * sx) if sx > 0 else 0.0
    notes = ["Brightness only; colour grain is not measured.",
             "The three files must show the same frames in the same order. A one-frame offset gives a number "
             "near zero.",
             "This is what is left in the file you give. A platform that re-encodes it will keep less."]
    if match < 10:
        notes.insert(0, "Very little of the export matches the grain. Check that the files are aligned and that "
                        "--clean is the same picture without grain.")
    return {"check": "grain", "grain_kept_percent": round(kept, 1),
            "difference_strength_percent": round(100 * math.sqrt(sx / sg), 1),
            "match_percent": round(match, 1), "frames": count, "frame_size": [width, height],
            "pixel_stride": stride, "limits": notes}


# ---------------------------------------------------------------- command line

def show(report):
    if report["check"] == "loop":
        ratio = report["seam_vs_neighbours"]
        print("%s: %s" % (report["verdict"], MEANING[report["verdict"]]))
        print("seam vs neighbours: %s   (seam %s, neighbours %s, %d frames; above %g counts as a jump)"
              % ("n/a" if ratio is None else "%sx" % ratio, report["seam_step"], report["neighbour_step"],
                 report["frames"], report["threshold"]))
        print("quarters: %s" % ", ".join("%s %s" % (k, "still" if v is None else "%sx" % v)
                                         for k, v in report["quarters"].items()))
    else:
        print("grain kept: %s%%   (%d frames, %dx%d)"
              % (report["grain_kept_percent"], report["frames"], *report["frame_size"]))
        print("difference from the clean picture: %s%% of the grain's strength; match with the grain pattern: %s%%"
              % (report["difference_strength_percent"], report["match_percent"]))
    for note in report["limits"]:
        print("- " + note)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise CheckError(message)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = Parser(prog="videocheck.py", description="Loop seam and film grain checks.")
    sub = parser.add_subparsers(dest="command", required=True)
    loop = sub.add_parser("loop", help="does the loop jump from its last frame to its first?")
    loop.add_argument("file")
    loop.add_argument("--threshold", type=float, default=JUMP_RATIO)
    grain = sub.add_parser("grain", help="how much added grain survived an export? Needs three files.")
    grain.add_argument("--clean", required=True, help="the picture without grain")
    grain.add_argument("--master", required=True, help="the same picture with grain, before the export (lossless)")
    grain.add_argument("--export", required=True, help="the exported file to judge")
    grain.add_argument("--frames", type=int, default=120, help="frames to compare from the start (default 120)")
    grain.add_argument("--stride", type=int, default=17, help="use every Nth pixel; 1 = all (slow). Default 17")
    for p in (loop, grain):
        p.add_argument("--json", action="store_true", help="print one JSON object")
    args = None
    try:
        args = parser.parse_args(argv)
        if args.command == "loop":
            if not 1 <= args.threshold < math.inf:
                raise CheckError("--threshold must be a number, 1 or more")
            report = loop_report(frame_steps(existing(args.file)), args.threshold)
        else:
            if args.frames < 1 or args.stride < 1:
                raise CheckError("--frames and --stride must be 1 or more")
            report = grain_report(args.clean, args.master, args.export, args.frames, args.stride)
    except CheckError as e:
        if "--json" in argv:
            print(json.dumps({"check": args.command if args else None, "error": str(e)}))
        else:
            print("error: %s" % e, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report))
    else:
        show(report)
    return 1 if report.get("verdict") in ("jump", "hitch") else 0


if __name__ == "__main__":
    sys.exit(main())
