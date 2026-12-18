"""Shared local FFmpeg helpers. No media leaves this process tree."""
import argparse
import math
from pathlib import Path
import re
import shutil
import subprocess


def seconds(value):
    """Accept decimal seconds, MM:SS.s or HH:MM:SS.s; never guess frame timecode."""
    text = str(value).strip()
    if not re.fullmatch(r"(?:\d+:){0,2}\d+(?:\.\d+)?", text):
        raise argparse.ArgumentTypeError(f"Invalid time {text!r}. Use MM:SS.s or seconds.")
    values = [float(s) for s in text.split(":")]
    if any(x >= 60 for x in values[1:]) or not all(map(math.isfinite, values)):
        raise argparse.ArgumentTypeError(f"Invalid clock component in {text!r}")
    return sum(v * 60**i for i, v in enumerate(reversed(values)))


def clock(t):
    ms = round(t * 1000)
    return f"{ms // 60000:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"


def executable():
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
    except ImportError as exc:
        raise SystemExit("Install FFmpeg or run python -m pip install imageio-ffmpeg") from exc
    return get_ffmpeg_exe()


def run(args, *, raw=False):
    proc = subprocess.run([executable(), "-hide_banner", "-nostdin", "-nostats", "-n",
                           *map(str, args)], stdout=subprocess.PIPE if raw else subprocess.DEVNULL,
                          stderr=subprocess.PIPE)
    log = proc.stderr.decode("utf-8", errors="replace")
    if proc.returncode:
        raise RuntimeError("FFmpeg failed\n" + "\n".join(log.splitlines()[-14:]))
    return proc.stdout, log


def describe(source):
    """Inspect the streams selected by the helpers, without requiring ffprobe."""
    source = Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("Expected a local video file.")
    _, log = run(["-i", source, "-map", "0:V:0", "-frames:v", "1", "-f", "null", "-"])
    header = log.split("Stream mapping:")[0]
    match = re.search(r"Duration: (\d+:\d+:\d+(?:\.\d+)?)", header)
    duration = seconds(match[1]) if match else None
    return source, duration, bool(re.search(r"Stream #0:\d+.*?: Audio:", header))


def folder(path):
    dest = Path(path).resolve()
    if dest.exists():
        raise ValueError(f"Choose a new output folder. Already exists: {dest}")
    dest.mkdir(parents=True)
    return dest


def decode_check(source, audio):
    args = ["-xerror", "-i", source, "-map", "0:V:0"]
    if audio:
        args += ["-map", "0:a:0"]
    _, log = run([*args, "-f", "null", "-"])
    counts = re.findall(r"frame=\s*(\d+)", log)
    if not counts or int(counts[-1]) < 1:
        raise RuntimeError("No video frames were decoded.")
    return int(counts[-1])
