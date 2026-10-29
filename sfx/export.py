"""Copy the sound effects you chose into a clean folder with stable file names.

    python -m sfx.export coin:3 jump:5                 # one seed per kind -> coin.ogg, jump.ogg
    python -m sfx.export hit:2,7,11                    # variants -> hit_1.ogg, hit_2.ogg, hit_3.ogg
    python -m sfx.export coin:3 --wav --out ~/mygame/assets/sfx

Result:
    export/sfx/coin.ogg, export/sfx/hit_1.ogg ...
    export/sfx/selection.json        per kind: seeds, files, seconds

Exporting a kind again replaces its previous files in the destination.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

from render.make_stems import ROOT

from . import presets
from .make_sfx import SOUNDS_DIR, sfx_name

DEFAULT_OUT = ROOT / "export" / "sfx"


def parse_pick(text: str) -> tuple[str, list[int]]:
    """'coin:3' -> ('coin', [3]); 'hit:2,7' -> ('hit', [2, 7])."""
    kind, _, seeds = text.partition(":")
    if not re.fullmatch(r"\d+(,\d+)*", seeds):
        raise argparse.ArgumentTypeError(f"expected KIND:SEED or KIND:SEED,SEED,..., got {text!r}")
    return kind, [int(s) for s in seeds.split(",")]


def export_kind(kind: str, seeds: list[int], sounds: Path, out: Path, wav: bool) -> dict:
    exts = ["ogg", "wav"] if wav else ["ogg"]
    sources = [sounds / kind / sfx_name(kind, seed, "json") for seed in seeds]
    for src, seed in zip(sources, seeds):
        if not src.exists():
            raise FileNotFoundError(f"{kind} seed {seed} has not been built (missing {src}). "
                                    f"Run: make sfx KIND={kind} SEEDS={seed}")
    out.mkdir(parents=True, exist_ok=True)
    for old in out.iterdir():
        if re.fullmatch(rf"{re.escape(kind)}(_\d+)?\.(ogg|wav)", old.name):
            old.unlink()
    names = [kind] if len(seeds) == 1 else [f"{kind}_{i}" for i in range(1, len(seeds) + 1)]
    files, seconds = [], []
    for src, seed, name in zip(sources, seeds, names):
        for ext in exts:
            shutil.copy2(src.with_suffix(f".{ext}"), out / f"{name}.{ext}")
        files.append(f"{name}.ogg")
        seconds.append(json.loads(src.read_text())["seconds"])
    return {"seeds": seeds, "files": files, "seconds": seconds}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("picks", nargs="+", type=parse_pick, metavar="KIND:SEED[,SEED...]")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--sounds", type=Path, default=SOUNDS_DIR)
    ap.add_argument("--wav", action="store_true", help="also copy the 24-bit WAV masters")
    args = ap.parse_args(argv)

    selections: dict[str, dict] = {}
    for kind, seeds in args.picks:
        if kind not in presets.KINDS:
            ap.error(f"unknown kind {kind!r}; choose from: {', '.join(presets.KINDS)}")
        try:
            selections[kind] = export_kind(kind, seeds, args.sounds, args.out, args.wav)
        except FileNotFoundError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(f"{kind}: seeds {', '.join(map(str, seeds))} -> {args.out}: {', '.join(selections[kind]['files'])}")

    path = args.out / "selection.json"
    existing = json.loads(path.read_text()) if path.exists() else {}
    existing.update(selections)
    path.write_text(json.dumps(existing, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
