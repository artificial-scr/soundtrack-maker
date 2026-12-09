"""Seed -> procedural sound effect -> trimmed, peak-normalised WAV and Ogg.

    python -m sfx.make_sfx --list                    # kinds of effect
    python -m sfx.make_sfx --kind coin --seeds 1-16
    python -m sfx.make_sfx --kind all --seeds 1-8

Output, per kind and seed:
    sounds/{kind}/{kind}_seed{N}.ogg    mono Ogg Vorbis, 48 kHz        <- for the game
    sounds/{kind}/{kind}_seed{N}.wav    24-bit WAV master
    sounds/{kind}/{kind}_seed{N}.json   synth parameters, levels, code hashes, tool versions

No samples, soundfonts or models: every sound is computed from the seed.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

import soundfile as sf

from render.make_stems import MANIFEST, ROOT, parse_seeds, sha256, write_ogg

from . import finish, presets, synth

SOUNDS_DIR = ROOT / "sounds"
CODE_FILES = [Path(m.__file__) for m in (synth, presets, finish)]


def sfx_name(kind: str, seed: int, ext: str) -> str:
    return f"{kind}_seed{seed}.{ext}"


def build_one(kind: str, seed: int, out_root: Path) -> dict:
    sound = presets.make(kind, seed)
    sr = synth.SAMPLE_RATE
    audio, report = finish.finish(synth.render(sound, sr), sr, loop=bool(sound.loop))
    out_dir = out_root / kind
    out_dir.mkdir(parents=True, exist_ok=True)
    sf.write(out_dir / sfx_name(kind, seed, "wav"), audio, sr, subtype="PCM_24")
    write_ogg(out_dir / sfx_name(kind, seed, "ogg"), audio[:, None], sr)
    meta = {
        "kind": kind,
        "seed": seed,
        "sample_rate": sr,
        "channels": 1,
        **report,
        "sound": asdict(sound),
        "code_sha256": {p.name: sha256(p) for p in [*CODE_FILES, presets.source_file(kind)]},
        "tools": {pkg: version(pkg) for pkg in ("numpy", "scipy", "pedalboard", "soundfile")},
    }
    (out_dir / sfx_name(kind, seed, "json")).write_text(json.dumps(meta, indent=2) + "\n")
    return meta


def log_manifest(kinds: list[str], seeds: list[int]) -> None:
    stamp = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    seed_text = f"{seeds[0]}-{seeds[-1]}" if seeds == list(range(seeds[0], seeds[-1] + 1)) else ",".join(map(str, seeds))
    code = ", ".join(f"{p.name} {sha256(p)[:12]}" for p in CODE_FILES)
    with MANIFEST.open("a") as f:
        f.write(f"- {stamp}: sfx {', '.join(kinds)}, seeds {seed_text}; {code}; procedural, no samples, no models.\n")


def list_kinds() -> int:
    width = max(map(len, presets.KINDS))
    for kind, fn in presets.KINDS.items():
        note = "  [local]" if kind in presets.LOCAL_KINDS else ""
        print(f"{kind:<{width}}  {(fn.__doc__ or '').strip().splitlines()[0]}{note}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", default="all", help="kind of effect, comma-separated list, or 'all'")
    ap.add_argument("--seeds", default="1-8")
    ap.add_argument("--out", type=Path, default=SOUNDS_DIR)
    ap.add_argument("--no-manifest", action="store_true")
    ap.add_argument("--list", action="store_true", help="list kinds of effect, then exit")
    args = ap.parse_args(argv)
    if args.list:
        return list_kinds()

    kinds = list(presets.KINDS) if args.kind == "all" else args.kind.split(",")
    unknown = [k for k in kinds if k not in presets.KINDS]
    if unknown:
        ap.error(f"unknown kind(s) {', '.join(unknown)}; choose from: {', '.join(presets.KINDS)} (or 'all')")
    seeds = parse_seeds(args.seeds)
    for kind in kinds:
        for seed in seeds:
            m = build_one(kind, seed, args.out)
            path = args.out / kind / sfx_name(kind, seed, "ogg")
            print(f"{kind:>10} seed{seed:<4} {m['seconds']:5.2f} s  {m['true_peak_dbtp']:6.2f} dBTP  "
                  f"-> {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    if not args.no_manifest:
        log_manifest(kinds, seeds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
