import json

import numpy as np
import pytest

from checks.check_sfx import check_one
from render.master import CEILING_DBTP, true_peak_db
from sfx import export, presets, synth
from sfx.finish import MAX_SECONDS, finish
from sfx.make_sfx import build_one

SEEDS = range(1, 26)
SR = synth.SAMPLE_RATE


@pytest.mark.parametrize("kind", list(presets.KINDS))
def test_kind_invariants(kind):
    for seed in SEEDS:
        sound = presets.make(kind, seed)
        assert sound.length < MAX_SECONDS - 0.2, (kind, seed, sound.length)
        audio, report = finish(synth.render(sound), SR)
        assert not report["truncated"], (kind, seed)
        assert 0.01 < len(audio) / SR < MAX_SECONDS, (kind, seed, len(audio) / SR)
        assert true_peak_db(audio) <= CEILING_DBTP, (kind, seed)
        assert np.all(np.isfinite(audio)), (kind, seed)
        assert abs(audio[-1]) < 1e-3, (kind, seed)


@pytest.mark.parametrize("kind", list(presets.KINDS))
def test_kind_deterministic_and_varied(kind):
    assert np.array_equal(synth.render(presets.make(kind, 4)), synth.render(presets.make(kind, 4)))
    assert len({presets.make(kind, s) for s in range(1, 13)}) == 12


def test_envelope_has_no_step():
    """Punch must not make the level jump at the end of the attack."""
    layer = synth.Layer("sine", 200, attack=0.002, hold=0.05, decay=0.05, punch=1.0)
    env = synth._envelope(layer, int(layer.length * SR), SR)
    assert np.max(np.abs(np.diff(env))) < 0.05


def test_square_is_band_limited():
    """PolyBLEP keeps a high square wave's aliasing well below the fundamental."""
    tone = synth.render(synth.Sound((synth.Layer("square", 3_137.0, attack=0.0, hold=0.5, decay=0.0),)))
    spectrum = np.abs(np.fft.rfft(tone[:SR // 2] * np.hanning(SR // 2)))
    freqs = np.fft.rfftfreq(SR // 2, 1 / SR)
    harmonics = np.zeros_like(freqs, dtype=bool)
    for h in range(1, 8):
        harmonics |= np.abs(freqs - 3_137.0 * h) < 60
    fundamental = spectrum[np.abs(freqs - 3_137.0) < 60].max()
    assert spectrum[~harmonics & (freqs > 100)].max() < fundamental * 10 ** (-30 / 20)


def test_build_check_and_export(tmp_path):
    for seed in (1, 2):
        build_one("coin", seed, tmp_path / "sounds")
    results = check_one(tmp_path / "sounds" / "coin" / "coin_seed1.wav")
    assert all(r.ok for r in results), [r.line() for r in results if not r.ok]

    out = tmp_path / "export"
    assert export.main(["coin:1,2", "--sounds", str(tmp_path / "sounds"), "--out", str(out)]) == 0
    assert sorted(p.name for p in out.glob("*.ogg")) == ["coin_1.ogg", "coin_2.ogg"]
    assert export.main(["coin:2", "--sounds", str(tmp_path / "sounds"), "--out", str(out)]) == 0
    assert sorted(p.name for p in out.glob("*.ogg")) == ["coin.ogg"]  # old variants replaced
    assert json.loads((out / "selection.json").read_text())["coin"]["seeds"] == [2]


def test_export_parse_pick():
    assert export.parse_pick("hit:2,7") == ("hit", [2, 7])
    with pytest.raises(Exception):
        export.parse_pick("hit")
