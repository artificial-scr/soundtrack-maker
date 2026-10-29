import numpy as np
import pytest
import soundfile as sf

from render import compress

SR = 48_000


def _tone(seconds: float = 2.5) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    left = 0.3 * np.sin(2 * np.pi * 440 * t)
    return np.stack([left, np.roll(left, 100)], axis=1)


def test_quality_mapping():
    assert compress.vorbis_compression(2) == pytest.approx(0.8)
    assert compress.vorbis_compression(10) == 0.0
    with pytest.raises(ValueError):
        compress.vorbis_compression(11)


def test_compress_keeps_original_and_length(tmp_path):
    wav, ogg = tmp_path / "a_seed1.wav", tmp_path / "a_seed1.ogg"
    sf.write(wav, _tone(), SR, subtype="PCM_24")
    ogg.write_bytes(b"original")

    out, status = compress.compress_one(wav, 2)
    assert (out.name, status) == ("a_seed1_q2.ogg", "written")
    assert sf.info(out).frames == len(_tone())
    assert ogg.read_bytes() == b"original" and wav.exists()
    assert compress.compress_one(wav, 2)[1] == "skipped"
    assert compress.compress_one(wav, 2, force=True)[1] == "written"


def test_find_sources_prefers_wav_and_skips_copies(tmp_path):
    sf.write(tmp_path / "x.wav", _tone(0.1), SR)
    sf.write(tmp_path / "y.ogg", _tone(0.1), SR)
    sf.write(tmp_path / "x_q2.ogg", _tone(0.1), SR)
    assert compress.find_sources([tmp_path]) == [tmp_path / "x.wav"]
    assert compress.find_sources([tmp_path / "y.ogg", tmp_path / "x_q2.ogg"]) == [tmp_path / "y.ogg"]
