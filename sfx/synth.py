"""Procedural sound-effect synthesis: oscillators, envelopes, sweeps and filters in numpy.

A `Sound` is a plain description (layers plus global effects) and `render` is a pure
function of it: the same Sound always gives the same samples. All randomness lives in the
presets, which build Sounds from a seeded RNG; noise uses the Sound's own `noise_seed`.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pedalboard import Pedalboard, Reverb
from scipy.signal import butter, sosfilt, sosfilt_zi

SAMPLE_RATE = 48_000
WAVES = ("sine", "triangle", "saw", "square", "noise")
FILTER_BLOCK = 128  # samples per coefficient update for swept filters
NOISE_STEPS_PER_CYCLE = 32  # sample-and-hold noise: new value 32 times per cycle, as in sfxr


@dataclass(frozen=True)
class Layer:
    """One oscillator with its own pitch, amplitude and filter envelopes. Times in seconds."""

    wave: str = "square"
    freq: float = 440.0                       # start frequency, Hz (for noise: brightness)
    freq_end: float | None = None             # glide target, exponential
    glide: float | None = None                # glide time; default: the whole layer
    steps: tuple[tuple[float, float], ...] = ()  # (time, ratio): pitch jumps, ratio to `freq`
    vibrato: tuple[float, float] = (0.0, 0.0)  # rate Hz, depth semitones
    tremolo: tuple[float, float] = (0.0, 0.0)  # rate Hz, depth 0-1 (amplitude dips by up to depth)
    duty: float = 0.5                         # square wave pulse width
    duty_end: float | None = None
    attack: float = 0.002
    hold: float = 0.05
    decay: float = 0.2
    curve: float = 2.0                        # decay shape: 1 linear, higher drops faster
    punch: float = 0.0                        # extra level at the end of attack, fading over hold
    lowpass: float | None = None
    lowpass_end: float | None = None
    highpass: float | None = None
    highpass_end: float | None = None
    start: float = 0.0                        # offset from the start of the sound
    gain: float = 1.0

    @property
    def length(self) -> float:
        return self.attack + self.hold + self.decay


@dataclass(frozen=True)
class Sound:
    layers: tuple[Layer, ...]
    drive: float = 0.0                        # tanh saturation, 0 = clean
    crush_bits: int | None = None             # bit depth reduction
    crush_hold: int | None = None             # sample-rate reduction: hold each value N samples
    echo: tuple[float, float, int] | None = None  # delay s, feedback, repeats
    reverb: tuple[float, float] | None = None  # room size, wet
    noise_seed: int = 0

    @property
    def length(self) -> float:
        dry = max(layer.start + layer.length for layer in self.layers)
        if self.echo:
            dry += self.echo[0] * self.echo[2]
        return dry + (0.6 if self.reverb else 0.0)


def _sweep(start: float, end: float | None, n: int, frames: int | None = None) -> np.ndarray:
    """Exponential sweep from start to end over `frames` samples, then held, length n."""
    if end is None or end == start:
        return np.full(n, float(start))
    frames = max(1, min(n, frames if frames is not None else n))
    x = np.minimum(np.arange(n) / frames, 1.0)
    return start * (end / start) ** x


def _poly_blep(t: np.ndarray, dt: np.ndarray) -> np.ndarray:
    """Band-limited step correction for a discontinuity at phase 0 (t in [0, 1))."""
    out = np.zeros_like(t)
    lo = t < dt
    x = t[lo] / dt[lo]
    out[lo] = 2 * x - x * x - 1
    hi = t > 1 - dt
    x = (t[hi] - 1) / dt[hi]
    out[hi] = x * x + 2 * x + 1
    return out


def _oscillator(layer: Layer, freq: np.ndarray, sr: int, noise: np.random.Generator) -> np.ndarray:
    cycles = np.cumsum(freq) / sr
    if layer.wave == "noise":
        index = np.floor(cycles * NOISE_STEPS_PER_CYCLE).astype(np.int64)
        table = noise.uniform(-1.0, 1.0, int(index[-1]) + 1)
        return table[index]
    t = cycles % 1.0
    dt = np.clip(freq / sr, 1e-9, 0.5)
    if layer.wave == "sine":
        return np.sin(2 * np.pi * t)
    if layer.wave == "triangle":
        return 2 * np.abs(2 * t - 1) - 1
    if layer.wave == "saw":
        return 2 * t - 1 - _poly_blep(t, dt)
    if layer.wave == "square":
        duty = np.clip(_sweep(layer.duty, layer.duty_end, len(t)), 0.05, 0.95)
        naive = np.where(t < duty, 1.0, -1.0)
        return naive + _poly_blep(t, dt) - _poly_blep((t - duty) % 1.0, dt)
    raise ValueError(f"unknown wave {layer.wave!r}; choose from {WAVES}")


def _envelope(layer: Layer, n: int, sr: int) -> np.ndarray:
    t = np.arange(n) / sr
    env = np.zeros(n)
    a, h, d = layer.attack, layer.hold, layer.decay
    if a > 0:
        m = t < a
        env[m] = (1.0 + layer.punch) * t[m] / a
    m = (t >= a) & (t < a + h)
    env[m] = 1.0 + layer.punch * (1 - (t[m] - a) / max(h, 1e-9))
    m = t >= a + h
    x = np.clip((t[m] - a - h) / max(d, 1e-9), 0.0, 1.0)
    env[m] = (1 - x) ** layer.curve
    return env


def _swept_filter(audio: np.ndarray, kind: str, start: float, end: float | None, sr: int) -> np.ndarray:
    """2nd-order Butterworth whose cutoff sweeps exponentially, updated every FILTER_BLOCK samples."""
    nyquist_safe = 0.45 * sr
    cutoffs = np.clip(_sweep(start, end, len(audio)), 20.0, nyquist_safe)
    if end is None or end == start:
        return sosfilt(butter(2, cutoffs[0], btype=kind, fs=sr, output="sos"), audio)
    out = np.empty_like(audio)
    zi = None
    for i in range(0, len(audio), FILTER_BLOCK):
        sos = butter(2, cutoffs[i], btype=kind, fs=sr, output="sos")
        if zi is None:
            zi = sosfilt_zi(sos) * 0.0
        out[i : i + FILTER_BLOCK], zi = sosfilt(sos, audio[i : i + FILTER_BLOCK], zi=zi)
    return out


def render_layer(layer: Layer, sr: int, noise: np.random.Generator) -> np.ndarray:
    n = max(1, int(round(layer.length * sr)))
    freq = _sweep(layer.freq, layer.freq_end, n, int(layer.glide * sr) if layer.glide else None)
    if layer.steps:
        ratio = np.ones(n)
        for at, r in sorted(layer.steps):
            ratio[int(at * sr):] = r
        freq = freq * ratio
    rate, depth = layer.vibrato
    if rate and depth:
        freq = freq * 2 ** (depth / 12 * np.sin(2 * np.pi * rate * np.arange(n) / sr))
    out = _oscillator(layer, np.clip(freq, 1.0, 0.49 * sr), sr, noise) * _envelope(layer, n, sr)
    rate, depth = layer.tremolo
    if rate and depth:
        out *= 1 - depth * (0.5 - 0.5 * np.cos(2 * np.pi * rate * np.arange(n) / sr))
    if layer.lowpass:
        out = _swept_filter(out, "lowpass", layer.lowpass, layer.lowpass_end, sr)
    if layer.highpass:
        out = _swept_filter(out, "highpass", layer.highpass, layer.highpass_end, sr)
    return out * layer.gain


def render(sound: Sound, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Mono float64 samples. Not normalised and not trimmed: see `sfx.finish`."""
    noise = np.random.default_rng(sound.noise_seed)
    out = np.zeros(int(round(sound.length * sr)) + 1)
    for layer in sound.layers:
        audio = render_layer(layer, sr, noise)
        at = int(round(layer.start * sr))
        out[at : at + len(audio)] += audio[: len(out) - at]

    if sound.drive:
        g = 1 + 9 * sound.drive
        out = np.tanh(out * g) / np.tanh(g)
    if sound.crush_hold and sound.crush_hold > 1:
        out = np.repeat(out[:: sound.crush_hold], sound.crush_hold)[: len(out)]
    if sound.crush_bits:
        q = 2 ** (sound.crush_bits - 1)
        out = np.round(out * q) / q
    if sound.echo:
        delay, feedback, repeats = sound.echo
        step = int(round(delay * sr))
        dry = out.copy()
        for k in range(1, repeats + 1):
            out[k * step :] += dry[: len(out) - k * step] * feedback**k
    if sound.reverb:
        room, wet = sound.reverb
        board = Pedalboard([Reverb(room_size=room, wet_level=wet, dry_level=1.0, damping=0.5, width=0.0)])
        out = board(out[None, :].astype(np.float32), sr, reset=True)[0].astype(np.float64)
    return out
