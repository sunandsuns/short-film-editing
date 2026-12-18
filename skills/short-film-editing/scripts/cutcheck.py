"""Inspect presentation times, adjacent luma differences and audio gaps around edit notes."""
import argparse
import json
import math
import re

import numpy as np
from PIL import Image, ImageDraw
from _media import clock, decode_check, describe, folder, run, seconds

WIDTH, HEIGHT = 192, 108
NUM = r"(-?[\d.]+(?:e[+-]?\d+)?)"


def frame_stats(pts, frames, threshold):
    if not len(pts) or len(pts) != len(frames):
        raise ValueError(f"Cannot match {len(pts)} frame times to {len(frames)} pictures.")
    steps = np.diff(pts)
    positive = steps[steps > 0]
    cadence = float(np.median(positive)) if len(positive) else None
    rows, flags = [], []
    for i, t in enumerate(pts):
        mad = None
        if i:
            delta = float(steps[i - 1])
            mad = float(np.abs(frames[i].astype(np.int16) - frames[i - 1]).mean())
            if delta <= 0 or (cadence and delta > cadence * 1.65):
                flags.append({"kind": "pts_step", "time": t, "seconds": round(delta, 6)})
            if mad <= threshold:
                flags.append({"kind": "low_motion", "time": t, "mad": round(mad, 5)})
        rows.append({"time": t, "mad": None if mad is None else round(mad, 5)})
    return cadence, rows, flags


def audio_stats(log, start, end, silence):
    blocks = re.findall(r"ashowinfo[^\n]*?\bpts:\s*(-?\d+)" +
                        r"[^\n]*?\brate:(\d+)\s+nb_samples:(\d+)", log)
    if not blocks:
        return [{"kind": "no_audio_samples", "start": start, "end": end}]
    flags = []
    last = start
    for pts, rate, size in blocks:
        pts = int(pts) / 1_000_000
        if abs(pts - last) > .012:
            flags.append({"kind": "audio_pts_step", "time": pts, "seconds": round(pts - last, 6)})
        last = pts + int(size) / int(rate)
    if end - last > .03:
        flags.append({"kind": "audio_ends_early", "start": round(last, 6), "end": end})
    opened = None
    for event, when in re.findall(r"silence_(start|end):\s*" + NUM, log):
        if event == "start":
            opened = max(start, float(when))
        elif opened is not None:
            flags.append({"kind": "quiet", "start": opened, "end": min(end, float(when))})
            opened = None
    if opened is not None and end - opened >= silence - .001:
        flags.append({"kind": "quiet", "start": opened, "end": end})
    return flags


def sheet(dest, pts, frames, events, center):
    # A survey row plus near-frame detail at the requested time, with media time labels.
    i = min(range(len(pts)), key=lambda j: abs(pts[j] - center))
    selected = list(np.linspace(0, len(pts) - 1, 5).round().astype(int))
    selected += [min(max(0, i + n), len(pts) - 1) for n in range(-2, 3)]
    canvas = Image.new("RGB", (5 * WIDTH, 2 * (HEIGHT + 22)), "#10151b")
    draw = ImageDraw.Draw(canvas)
    flagged = {x["time"] for x in events if "time" in x}
    for j, k in enumerate(selected):
        x, y = j % 5 * WIDTH, j // 5 * (HEIGHT + 22)
        canvas.paste(Image.fromarray(frames[k]), (x, y))
        mark = pts[k] in flagged
        draw.text((x + 6, y + HEIGHT + 3), clock(pts[k]) + ("  *" if mark else ""),
                  fill="#ffc364" if mark else "#e8ecec")
    canvas.save(dest)


def examine(src, center, start, end, audio, cfg, dest):
    # With copyts + start_at_zero, showinfo keeps source-relative presentation time after seek.
    seek = max(0, start - 1.0)
    args = ["-copyts", "-start_at_zero", "-ss", f"{seek:.6f}", "-i", src]
    filt = (f"trim=start={start:.6f}:end={end:.6f},settb=AVTB,"
            f"scale={WIDTH}:{HEIGHT}:flags=area:force_original_aspect_ratio=decrease,"
            f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,format=gray,showinfo=checksum=0")
    raw, log = run([*args, "-map", "0:V:0", "-vf", filt, "-fps_mode", "passthrough",
                    "-f", "rawvideo", "-pix_fmt", "gray", "-"], raw=True)
    pts = [int(t) / 1_000_000 for t in re.findall(
        r"showinfo[^\n]*?\bn:\s*\d+\s+pts:\s*(-?\d+)", log)]
    frames = np.frombuffer(raw, np.uint8).reshape(-1, HEIGHT, WIDTH)
    cadence, rows, flags = frame_stats(pts, frames, cfg.mad)
    if pts[0] < start - .01 or pts[-1] > end + .01:
        raise ValueError("Unexpected seek origin. Inspect source timestamps manually.")
    if pts[0] - start > max(.08, (cadence or 0) * 1.7):
        flags.append({"kind": "video_starts_late", "time": pts[0]})
    if end - pts[-1] > max(.08, (cadence or 0) * 1.7):
        flags.append({"kind": "video_ends_early", "time": pts[-1]})
    if audio:
        af = (f"atrim=start={start:.6f}:end={end:.6f},"
              f"silencedetect=noise={cfg.db}dB:duration={cfg.quiet},asettb=1/1000000,ashowinfo")
        _, log = run([*args, "-map", "0:a:0", "-af", af, "-f", "null", "-"])
        flags += audio_stats(log, start, end, cfg.quiet)
    else:
        flags.append({"kind": "no_audio_stream"})
    sheet(dest, pts, frames, flags, center)
    return {"center": center, "start": start, "end": end, "sheet": dest.name,
            "median_step_seconds": cadence, "flags": flags, "frames": rows}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file")
    p.add_argument("--at", type=seconds, required=True, action="append", help="Repeat for more notes.")
    p.add_argument("--out", required=True, help="New output directory")
    p.add_argument("--radius", type=float, default=2, help="Seconds on each side (0.1 to 15)")
    p.add_argument("--mad", type=float, default=.20, help="Low-motion threshold in 8-bit luma levels")
    p.add_argument("--db", type=float, default=-48, help="Silence threshold in dBFS")
    p.add_argument("--quiet", type=float, default=.12, help="Minimum quiet span in seconds")
    p.add_argument("--decode", action="store_true", help="Also run a full decode with -xerror")
    cfg = p.parse_args()
    if not (.1 <= cfg.radius <= 15 and 0 <= cfg.mad <= 255 and -120 <= cfg.db <= 0
            and 0 < cfg.quiet <= 30 and all(map(math.isfinite, cfg.at))):
        p.error("Invalid threshold or window.")
    src, duration, audio = describe(cfg.file)
    if duration is not None and max(cfg.at) >= duration:
        p.error("Requested time outside the file.")
    dest = folder(cfg.out)
    report = {"duration_hint": duration, "has_audio": audio, "thresholds":
              {"mad": cfg.mad, "dbfs": cfg.db, "quiet_seconds": cfg.quiet},
              "decoded_frames": None, "windows": []}
    for i, t in enumerate(cfg.at, 1):
        start, end = max(0, t - cfg.radius), min(duration or math.inf, t + cfg.radius)
        result = examine(src, t, start, end, audio, cfg, dest / f"window-{i:02}.png")
        report["windows"].append(result)
        print(clock(t), len(result["frames"]), "frames,", len(result["flags"]), "review flags")
    if cfg.decode:
        report["decoded_frames"] = decode_check(src, audio)
    (dest / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n",
                                      encoding="utf-8")
    print("Review candidates only. Inspect the actual picture and sound before editing.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
