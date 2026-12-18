"""Build a small local review reel and a source-to-preview time map."""
import argparse
import json

from _media import clock, decode_check, describe, folder, run, seconds


def span(value):
    pair = value.split("-")
    if len(pair) != 2:
        raise argparse.ArgumentTypeError("Use START-END, for example 00:04.5-00:10")
    a, b = map(seconds, pair)
    if b <= a:
        raise argparse.ArgumentTypeError("The end must follow the start.")
    return a, b


def make_plan(spans, rate, duration):
    rows, total = [], 0
    for a, b in spans:
        if duration is not None and b > duration + .005:
            raise ValueError(f"Range ends beyond the file at {clock(b)}")
        count = round((b - a) * rate)
        if count < 2:
            raise ValueError("A preview range must contain at least two output frames.")
        rows.append({"source_start": a, "source_end": b, "preview_start": total / rate,
                     "preview_end": (total + count) / rate, "frames": count})
        total += count
    return rows, total


def render(src, dest, rows, fps, audio):
    args, filters, labels = ["-filter_complex_threads", "3"], [], []
    for i, row in enumerate(rows):
        a, b, n = row["source_start"], row["source_end"], row["frames"]
        length = n / fps
        args += ["-threads", "2", "-ss", f"{a:.9f}", "-t", f"{b-a:.9f}", "-i", src]
        # Preserve the source aperture. Use short fades only on audio at reel boundaries.
        filters.append(
            f"[{i}:V:0]fps=fps={fps}:start_time=0,scale=w='trunc(ih*dar/2)*2':h=ih,"
            "setsar=1,scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            "pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,"
            f"tpad=stop_mode=clone:stop_duration=0.1,trim=end_frame={n},setpts=N/({fps}*TB)[v{i}]")
        labels.append(f"[v{i}]")
        if audio:
            fade = min(.025, length / 4)
            samples = round(length * 48000)
            filters.append(
                f"[{i}:a:0]aresample=48000:async=1:first_pts=0,apad=whole_len={samples},"
                f"atrim=end_sample={samples},asetpts=N/SR/TB,afade=t=in:d={fade:.8f},"
                f"afade=t=out:st={length-fade:.8f}:d={fade:.8f}[a{i}]")
            labels.append(f"[a{i}]")
    filters.append("".join(labels) + f"concat=n={len(rows)}:v=1:a={int(audio)}[v]" +
                   ("[a]" if audio else ""))
    args += ["-filter_complex", ";".join(filters), "-map", "[v]"]
    if audio:
        args += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"]
    run([*args, "-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "libx264",
         "-crf", "18", "-preset", "veryfast", "-r", fps, "-movflags", "+faststart", dest])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file")
    p.add_argument("--range", action="append", required=True, type=span, dest="ranges")
    p.add_argument("--fps", type=int, default=24, help="Integer preview rate from 1 to 60")
    p.add_argument("--out", required=True, help="New output directory")
    cfg = p.parse_args()
    if not 1 <= cfg.fps <= 60 or len(cfg.ranges) > 12:
        p.error("Use 1 to 60 fps and up to 12 ranges per reel.")
    src, duration, audio = describe(cfg.file)
    rows, total = make_plan(cfg.ranges, cfg.fps, duration)
    dest = folder(cfg.out)
    reel = dest / "preview.mp4"
    render(src, reel, rows, cfg.fps, audio)
    actual = decode_check(reel, audio)
    _, length, has_sound = describe(reel)
    if actual != total or has_sound != audio or length is None or abs(length - total/cfg.fps) > .06:
        raise ValueError("Unexpected output frame count, audio stream or duration. Inspect the ranges.")
    report = {"fps": cfg.fps, "frames": total, "audio": audio, "ranges": rows}
    (dest / "map.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n",
                                  encoding="utf-8")
    for row in rows:
        print(clock(row["preview_start"]), "<-", clock(row["source_start"]), "to",
              clock(row["source_end"]))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
