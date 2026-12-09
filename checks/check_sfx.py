"""Checks for procedural sound effects: length, levels, clean start and end, determinism.

    python -m checks.check_sfx                       # every kind and seed found in sounds/
    python -m checks.check_sfx --kind coin,jump --seeds 1-8 --determinism

Exits non-zero on any failure and writes sounds/report.json. Technical checks only: listen
and choose which seeds to keep.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

import numpy as np
import soundfile as sf

from render.master import CEILING_DBTP, true_peak_db
from render.make_stems import parse_seeds
from sfx import presets
from sfx.finish import MAX_LOOP_SECONDS, MAX_SECONDS

from .check_audio import SEAM_MAX_RATIO, seam_ratio
from sfx.make_sfx import SOUNDS_DIR, build_one, sfx_name
from sfx.synth import SAMPLE_RATE

from .common import Result

SILENCE_DBFS = -40.0     # whole-file RMS below this counts as silent
ONSET_MS = 5.0           # no leading silence: the sound must pass ONSET_DBFS within this time
ONSET_DBFS = -60.0       # low enough that slow swells (whoosh) still count as started
END_SAMPLE_MAX = 1e-3    # last sample, so cutting playback at the end cannot click


def check_one(path: Path) -> list[Result]:
    meta = json.loads(path.with_suffix(".json").read_text())
    label = f"{meta['kind']}/seed{meta['seed']}"
    wav, ogg = path.with_suffix(".wav"), path.with_suffix(".ogg")
    results: list[Result] = []
    for p in (wav, ogg):
        if not p.exists():
            results.append(Result("audio exists", label, False, str(p)))
    if not wav.exists():
        return results

    audio, sr = sf.read(wav, dtype="float64")
    seconds = len(audio) / sr
    results.append(Result("format", label, sr == SAMPLE_RATE and audio.ndim == 1,
                          f"{sr} Hz, {'mono' if audio.ndim == 1 else 'multichannel'}"))
    looping = bool(meta.get("loop"))
    limit = MAX_LOOP_SECONDS if looping else MAX_SECONDS
    results.append(Result("duration", label, 0 < seconds <= limit and not meta.get("truncated"),
                          f"{seconds:.3f} s (max {limit})"))
    if ogg.exists():
        frames = sf.info(ogg).frames
        results.append(Result("ogg length = wav", label, frames == len(audio), f"{frames} vs {len(audio)} frames"))

    rms = 20 * np.log10(max(np.sqrt(np.mean(audio**2)), 1e-12))
    results.append(Result("not silent", label, rms > SILENCE_DBFS, f"RMS {rms:.1f} dBFS"))
    clipped = int(np.sum(np.abs(audio) >= 0.999))
    results.append(Result("not clipped", label, clipped == 0, f"{clipped} samples at full scale"))
    tp = true_peak_db(audio)
    results.append(Result("true peak", label, tp <= CEILING_DBTP, f"{tp:.2f} dBTP (ceiling {CEILING_DBTP})"))
    if looping:
        ratio = seam_ratio(audio[:, None])
        results.append(Result("loop seam", label, ratio < SEAM_MAX_RATIO, f"seam jump {ratio:.2f}x the 99.5th pct of nearby jumps"))
        return results
    loud = np.flatnonzero(np.abs(audio) >= 10 ** (ONSET_DBFS / 20))
    onset_ms = 1000 * loud[0] / sr if len(loud) else float("inf")
    results.append(Result("no leading silence", label, onset_ms <= ONSET_MS, f"reaches {ONSET_DBFS:.0f} dBFS at {onset_ms:.1f} ms"))
    results.append(Result("clean end", label, abs(audio[-1]) <= END_SAMPLE_MAX, f"last sample {abs(audio[-1]):.1e}"))
    return results


def check_determinism(path: Path) -> Result:
    meta = json.loads(path.with_suffix(".json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        build_one(meta["kind"], meta["seed"], Path(tmp))
        rebuilt = Path(tmp) / meta["kind"] / sfx_name(meta["kind"], meta["seed"], "wav")
        same = rebuilt.read_bytes() == path.with_suffix(".wav").read_bytes()
    return Result("determinism", f"{meta['kind']}/seed{meta['seed']}", same,
                  "rebuilt WAV is byte-identical" if same else "rebuilt WAV differs (code changed since the build?)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", default="all", help="kind, comma-separated list, or 'all'")
    ap.add_argument("--seeds", default=None, help="default: every seed found")
    ap.add_argument("--sounds", type=Path, default=SOUNDS_DIR)
    ap.add_argument("--determinism", action="store_true", help="rebuild the first seed of each kind and compare")
    ap.add_argument("--verbose", "-v", action="store_true", help="print passing checks too")
    args = ap.parse_args(argv)

    kinds = list(presets.KINDS) if args.kind == "all" else args.kind.split(",")
    unknown = [k for k in kinds if k not in presets.KINDS]
    if unknown:
        ap.error(f"unknown kind(s) {', '.join(unknown)}; choose from: {', '.join(presets.KINDS)} (or 'all')")
    wanted = set(parse_seeds(args.seeds)) if args.seeds else None
    results: list[Result] = []
    for kind in kinds:
        files = sorted((args.sounds / kind).glob(f"{kind}_seed*.json"), key=lambda p: int(p.stem.rsplit("seed", 1)[1]))
        files = [f for f in files if wanted is None or int(f.stem.rsplit("seed", 1)[1]) in wanted]
        if not files:
            if args.kind != "all":
                results.append(Result("seeds found", kind, False, f"nothing built in {args.sounds / kind}"))
            continue
        for f in files:
            results += check_one(f.with_suffix(".wav"))
        if args.determinism:
            results.append(check_determinism(files[0].with_suffix(".wav")))
    if not results:
        results.append(Result("seeds found", "sfx", False, f"nothing built in {args.sounds}"))

    for r in results:
        if args.verbose or not r.ok:
            print(r.line())
    failed = [r for r in results if not r.ok]
    by_check: dict[str, list[int]] = {}
    for r in results:
        by_check.setdefault(r.check, [0, 0])[0 if r.ok else 1] += 1
    print("\nSummary:")
    for check, (ok, bad) in by_check.items():
        print(f"  {check:<22} {ok:>5} pass  {bad:>3} fail")
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed.")
    print("These checks cover technical correctness only. Listen to every effect and choose which seeds to keep.")

    if args.sounds.is_dir():
        (args.sounds / "report.json").write_text(json.dumps([asdict(r) for r in results], indent=2) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
