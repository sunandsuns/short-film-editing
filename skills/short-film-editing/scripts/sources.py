"""Freeze and verify a local, relative-path SHA-256 inventory of a video source folder."""
import argparse
import hashlib
import json
from pathlib import Path

VIDEO = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".m2ts", ".webm", ".mxf",
         ".r3d", ".braw", ".insv", ".mpg", ".mpeg", ".ts", ".wmv"}


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(2**20), b""):
            h.update(chunk)
    return h.hexdigest()


def inventory(root, recursive):
    if not root.is_dir():
        raise ValueError("Choose a folder containing original footage.")
    result = {}
    for f in sorted(root.rglob("*") if recursive else root.iterdir()):
        if f.suffix.lower() not in VIDEO or not f.is_file():
            continue
        if f.is_symlink() or not f.resolve(strict=True).is_relative_to(root):
            raise ValueError(f"Unverified link or out-of-scope path: {f.name}")
        before = f.stat()
        signature = digest(f)
        after = f.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError(f"Source changed while reading: {f.name}")
        result[f.relative_to(root).as_posix()] = signature
    if not result:
        raise ValueError("No supported video files found.")
    return result


def compare(old, current):
    return {"added": sorted(current.keys() - old.keys()),
            "missing": sorted(old.keys() - current.keys()),
            "changed": sorted(k for k in current.keys() & old.keys() if old[k] != current[k])}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["freeze", "verify"])
    p.add_argument("root", type=Path)
    p.add_argument("manifest", type=Path)
    p.add_argument("--recursive", action="store_true", help="Include subfolders on freeze")
    args = p.parse_args()
    root = args.root.resolve(strict=True)
    if args.mode == "freeze":
        if args.manifest.resolve().is_relative_to(root):
            p.error("Keep the manifest outside the source folder.")
        files = inventory(root, args.recursive)
        with args.manifest.open("x", encoding="utf-8") as stream:
            json.dump({"schema": 1, "recursive": args.recursive, "sha256": files},
                      stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        print("Recorded", len(files), "video files.")
    else:
        data = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
        if data.get("schema") != 1 or not isinstance(data.get("sha256"), dict):
            p.error("Unsupported inventory format.")
        delta = compare(data["sha256"], inventory(root, data["recursive"]))
        print(json.dumps(delta, ensure_ascii=False, indent=2))
        if any(delta.values()):
            raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
