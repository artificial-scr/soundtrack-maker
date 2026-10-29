"""Make smaller Ogg Vorbis copies of built sounds, at a chosen Vorbis quality.

    python -m render.compress                              # every stem under stems/, quality 2
    python -m render.compress --area volcano,meadow -q 3
    python -m render.compress sounds/coin export/sfx/hit.wav

Each source gets a new file next to it with the quality in its name; the originals are never
touched:
    stems/volcano/calm/seed3/volcano_calm_pads_seed3.wav  ->  volcano_calm_pads_seed3_q2.ogg

Sources are the 24-bit WAV masters, so nothing is encoded twice. An .ogg passed explicitly
with no WAV beside it is decoded and re-encoded (lossy to lossy: avoid it if you can).
Directories are searched recursively for WAV files. Existing outputs newer than their source
are skipped unless --force is given.
"""

from __future__ import annotations

import argparse
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import soundfile as sf

from generators import AREAS
from render.make_stems import STEMS_DIR, default_jobs, write_ogg

DEFAULT_QUALITY = 2.0
_COMPRESSED = re.compile(r"_q\d+(\.\d+)?$")


def vorbis_compression(quality: float) -> float:
    """Vorbis quality (0 = smallest .. 10 = best) -> libsndfile compression level (1 .. 0)."""
    if not 0 <= quality <= 10:
        raise ValueError(f"Vorbis quality must be between 0 and 10, got {quality}")
    return 1.0 - quality / 10.0


def quality_tag(quality: float) -> str:
    return f"q{quality:g}"


def output_path(source: Path, quality: float) -> Path:
    return source.with_name(f"{source.stem}_{quality_tag(quality)}.ogg")


def find_sources(paths: list[Path]) -> list[Path]:
    """WAV files under directories, plus files named explicitly. Never earlier compressed copies."""
    found: list[Path] = []
    for p in paths:
        if p.is_dir():
            found += sorted(p.rglob("*.wav"))
        elif p.suffix == ".ogg" and p.with_suffix(".wav").exists():
            found.append(p.with_suffix(".wav"))
        elif p.suffix in (".wav", ".ogg"):
            found.append(p)
        else:
            raise FileNotFoundError(f"not a directory, .wav or .ogg file: {p}")
    return [p for p in dict.fromkeys(found) if not _COMPRESSED.search(p.stem)]


def compress_one(source: Path, quality: float, force: bool = False) -> tuple[Path, str]:
    """Write the compressed copy of one file. Returns (output, status)."""
    out = output_path(source, quality)
    if not force and out.exists() and out.stat().st_mtime >= source.stat().st_mtime:
        return out, "skipped"
    audio, sample_rate = sf.read(source, dtype="float32", always_2d=True)
    tmp = out.with_name(out.name + ".part")
    write_ogg(tmp, audio, sample_rate, vorbis_compression(quality))
    frames = sf.info(tmp).frames
    if frames != len(audio):
        tmp.unlink()
        raise RuntimeError(f"{out}: encoded {frames} frames, source has {len(audio)}")
    tmp.replace(out)
    return out, "written"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", type=Path, help="files or directories (default: the levels under --stems)")
    ap.add_argument("--area", default="all", help="level name, comma-separated list, or 'all' (when no paths are given)")
    ap.add_argument("-q", "--quality", type=float, default=DEFAULT_QUALITY, help="Vorbis quality 0-10 (default 2)")
    ap.add_argument("--stems", type=Path, default=STEMS_DIR)
    ap.add_argument("--force", action="store_true", help="re-encode even if the output is up to date")
    ap.add_argument("--jobs", type=int, default=None, help="worker processes (default: limited by CPUs and free memory)")
    args = ap.parse_args(argv)
    try:
        vorbis_compression(args.quality)
    except ValueError as e:
        ap.error(str(e))

    paths = args.paths
    if not paths:
        areas = AREAS if args.area == "all" else args.area.split(",")
        unknown = [a for a in areas if a not in AREAS]
        if unknown:
            ap.error(f"unknown level(s) {', '.join(unknown)}; choose from: {', '.join(AREAS)} (or 'all')")
        paths = [args.stems / a for a in areas if (args.stems / a).is_dir()]
    try:
        sources = find_sources(paths)
    except FileNotFoundError as e:
        ap.error(str(e))
    if not sources:
        print("nothing to compress", file=sys.stderr)
        return 1

    counts = {"written": 0, "skipped": 0}
    before = after = 0
    with ProcessPoolExecutor(max_workers=args.jobs or default_jobs()) as pool:
        futures = [pool.submit(compress_one, s, args.quality, args.force) for s in sources]
        for source, fut in zip(sources, futures):
            out, status = fut.result()
            counts[status] += 1
            original = source.with_suffix(".ogg")
            before += (original if original.exists() else source).stat().st_size
            after += out.stat().st_size
            if status == "written":
                print(f"{quality_tag(args.quality)}  {out}")
    print(f"{counts['written']} written, {counts['skipped']} up to date; "
          f"{before / 1e6:.1f} MB of originals -> {after / 1e6:.1f} MB at {quality_tag(args.quality)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
