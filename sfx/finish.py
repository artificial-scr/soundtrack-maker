"""Turn raw synth output into a game-ready one-shot (DC removal, trim, fades, peak level) or,
for looping ambiences, a seamless loop at the same peak level."""

from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfilt

from render.master import CEILING_DBTP, true_peak_db

MAX_SECONDS = 3.0
MAX_LOOP_SECONDS = 30.0            # looping ambiences (a Sound with `loop` set)
TARGET_DBTP = CEILING_DBTP - 0.1   # a hair under the ceiling, so 24-bit rounding cannot cross it
TRIM_DB = -60.0                    # relative to the peak: quieter head and tail is cut
TAIL_MS = 10.0                     # kept after the last sample above TRIM_DB
FADE_IN_MS = 0.5
FADE_OUT_MS = 10.0
DC_HIGHPASS_HZ = 20.0


def _fade(n: int) -> np.ndarray:
    return 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, n))


def finish_loop(audio: np.ndarray, sr: int) -> tuple[np.ndarray, dict]:
    """A seamless loop: DC removal and peak level computed around the loop point; no trim, no fades."""
    if len(audio) > MAX_LOOP_SECONDS * sr:
        raise ValueError(f"loop is longer than {MAX_LOOP_SECONDS} s")
    n = len(audio)
    tiled = sosfilt(butter(2, DC_HIGHPASS_HZ, btype="highpass", fs=sr, output="sos"), np.tile(audio, 3))
    audio = tiled[n : 2 * n].copy()
    if np.max(np.abs(audio)) <= 0:
        raise ValueError("sound is silent")
    gain_db = TARGET_DBTP - true_peak_db(np.tile(audio, 2))
    audio *= 10 ** (gain_db / 20)
    return audio, {
        "frames": n,
        "seconds": round(n / sr, 4),
        "loop": True,
        "gain_db": round(gain_db, 2),
        "true_peak_dbtp": round(true_peak_db(np.tile(audio, 2)), 2),
        "truncated": False,
    }


def finish(audio: np.ndarray, sr: int, loop: bool = False) -> tuple[np.ndarray, dict]:
    """Return (frames,) float64 audio peaking at TARGET_DBTP, and a report."""
    if loop:
        return finish_loop(audio, sr)
    audio = sosfilt(butter(2, DC_HIGHPASS_HZ, btype="highpass", fs=sr, output="sos"), audio)
    peak = float(np.max(np.abs(audio)))
    if peak <= 0:
        raise ValueError("sound is silent")
    loud = np.flatnonzero(np.abs(audio) >= peak * 10 ** (TRIM_DB / 20))
    start, end = int(loud[0]), min(len(audio), int(loud[-1]) + 1 + int(sr * TAIL_MS / 1000))
    audio = audio[start:end].copy()

    max_frames = int(MAX_SECONDS * sr) - 1
    truncated = len(audio) > max_frames
    if truncated:
        audio = audio[:max_frames]

    n_in = min(len(audio), max(1, int(sr * FADE_IN_MS / 1000)))
    n_out = min(len(audio), max(1, int(sr * FADE_OUT_MS / 1000)))
    audio[:n_in] *= _fade(n_in)
    audio[-n_out:] *= _fade(n_out)[::-1]

    gain_db = TARGET_DBTP - true_peak_db(audio)
    audio *= 10 ** (gain_db / 20)
    return audio, {
        "frames": len(audio),
        "seconds": round(len(audio) / sr, 4),
        "trimmed_head_ms": round(1000 * start / sr, 2),
        "gain_db": round(gain_db, 2),
        "true_peak_dbtp": round(true_peak_db(audio), 2),
        "truncated": truncated,
    }
