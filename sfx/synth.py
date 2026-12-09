"""Procedural sound-effect synthesis: oscillators, envelopes, sweeps and filters in numpy.

A `Sound` is a plain description (layers plus global effects) and `render` is a pure
function of it: the same Sound always gives the same samples. All randomness lives in the
presets, which build Sounds from a seeded RNG; noise uses the Sound's own `noise_seed`.

Three kinds of layer:
- `Layer`: an oscillator (sfxr style) with pitch, amplitude and filter envelopes.
- `Modes`: a struck object (ball, rim, board): a bank of exponentially decaying partials,
  i.e. modal synthesis, the usual way to synthesise impacts in games.
- `Voice`: a vowel sung or shouted by one person: glottal pulses through formant
  resonators (source-filter synthesis). Many of them, unsynchronised, make a crowd.

A Sound with `loop` set renders a seamless loop of that length (ambiences) instead of a
one-shot: everything that rings past the loop end is folded back onto its start.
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
    bandpass: float | None = None             # resonant band-pass centre, Hz (after low/high-pass)
    bandpass_end: float | None = None
    band_q: float = 4.0                       # centre / bandwidth: higher is narrower and more tonal
    jitter: float = 0.0                       # random pitch wander, semitones (stick-slip, voices)
    jitter_rate: float = 30.0                 # new random target this many times per second

    @property
    def length(self) -> float:
        return self.attack + self.hold + self.decay


@dataclass(frozen=True)
class Modes:
    """A struck object: decaying sine partials at `freq * ratio`, one per mode.

    `decays` are the times (s) each mode takes to fall by 60 dB. With `drop`, every partial
    starts that many semitones high and falls to its resting pitch over `drop_time`, as a
    hard-struck drum head or a squashed ball does.
    """

    freq: float = 200.0
    ratios: tuple[float, ...] = (1.0,)
    decays: tuple[float, ...] = (0.2,)
    gains: tuple[float, ...] = (1.0,)
    drop: float = 0.0
    drop_time: float = 0.02
    attack: float = 0.0005
    start: float = 0.0
    gain: float = 1.0

    @property
    def length(self) -> float:
        return self.attack + max(self.decays)


# Formants (Hz) of sung or shouted vowels, adult average (after Peterson & Barney, 1952),
# with their bandwidths and relative levels. `formant_shift` scales them for smaller voices.
VOWELS: dict[str, tuple[tuple[float, float, float], ...]] = {
    #        (F1, bandwidth, gain), (F2, ...), (F3, ...)
    "oo": ((300, 70, 1.0), (870, 90, 0.35), (2240, 140, 0.12)),
    "oh": ((500, 80, 1.0), (850, 90, 0.5), (2450, 150, 0.15)),
    "aw": ((590, 90, 1.0), (880, 100, 0.55), (2540, 160, 0.15)),
    "ah": ((730, 100, 1.0), (1090, 110, 0.5), (2440, 160, 0.2)),
    "uh": ((520, 90, 1.0), (1190, 110, 0.4), (2390, 160, 0.15)),
    "ae": ((660, 100, 1.0), (1720, 130, 0.45), (2410, 170, 0.25)),
    "eh": ((530, 90, 1.0), (1840, 130, 0.4), (2480, 170, 0.25)),
    "ee": ((270, 60, 1.0), (2290, 150, 0.3), (3010, 200, 0.2)),
}


@dataclass(frozen=True)
class Voice:
    """One voice holding a vowel: a band-limited glottal pulse plus breath noise, filtered by
    three formant resonators. The vowel can morph (`vowel` to `vowel_end`) and the pitch glide
    (`pitch` to `pitch_end`), so "oooh", "aww" and "yeah" are contours of the same thing."""

    pitch: float = 180.0
    pitch_end: float | None = None
    glide: float | None = None                # default: the whole voice
    vowel: str = "oo"
    vowel_end: str | None = None
    formant_shift: float = 1.0                # 1 adult male, ~1.15 adult female, ~1.3 child
    breath: float = 0.15                      # share of noise in the source, 0-1
    vibrato: tuple[float, float] = (0.0, 0.0)  # rate Hz, depth semitones
    jitter: float = 0.0                       # random pitch wander, semitones
    jitter_rate: float = 6.0
    attack: float = 0.05
    hold: float = 0.3
    decay: float = 0.3
    curve: float = 1.5
    start: float = 0.0
    gain: float = 1.0

    @property
    def length(self) -> float:
        return self.attack + self.hold + self.decay


AnyLayer = Layer | Modes | Voice


@dataclass(frozen=True)
class Sound:
    layers: tuple[AnyLayer, ...]
    drive: float = 0.0                        # tanh saturation, 0 = clean
    crush_bits: int | None = None             # bit depth reduction
    crush_hold: int | None = None             # sample-rate reduction: hold each value N samples
    echo: tuple[float, float, int] | None = None  # delay s, feedback, repeats
    reverb: tuple[float, float] | None = None  # room size, wet
    noise_seed: int = 0
    loop: float | None = None                 # seconds: render a seamless loop of this length

    @property
    def length(self) -> float:
        if self.loop:
            return self.loop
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
    punch = getattr(layer, "punch", 0.0)
    if a > 0:
        m = t < a
        env[m] = (1.0 + punch) * t[m] / a
    m = (t >= a) & (t < a + h)
    env[m] = 1.0 + punch * (1 - (t[m] - a) / max(h, 1e-9))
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


def _band_sos(centres: np.ndarray, qs: np.ndarray, sr: int) -> np.ndarray:
    """RBJ-cookbook band-pass biquads (0 dB at the centre), one (6,) sos row per centre."""
    w0 = 2 * np.pi * np.clip(centres, 20.0, 0.45 * sr) / sr
    alpha = np.sin(w0) / (2 * np.maximum(qs, 0.1))
    a0 = 1 + alpha
    zeros = np.zeros_like(w0)
    return np.stack([alpha / a0, zeros, -alpha / a0, np.ones_like(w0), -2 * np.cos(w0) / a0, (1 - alpha) / a0], axis=-1)


def _band_filter(audio: np.ndarray, centres: np.ndarray, qs: np.ndarray | float, sr: int) -> np.ndarray:
    """Resonant band-pass whose centre (and q) may change, updated every FILTER_BLOCK samples."""
    qs = np.broadcast_to(np.asarray(qs, dtype=float), centres.shape)
    if np.all(centres == centres[0]) and np.all(qs == qs[0]):
        return sosfilt(_band_sos(centres[:1], qs[:1], sr), audio)
    starts = np.arange(0, len(audio), FILTER_BLOCK)
    sos = _band_sos(centres[starts], qs[starts], sr)
    out = np.empty_like(audio)
    zi = np.zeros((1, 2))
    for k, i in enumerate(starts):
        out[i : i + FILTER_BLOCK], zi = sosfilt(sos[k : k + 1], audio[i : i + FILTER_BLOCK], zi=zi)
    return out


def _wander(n: int, sr: int, rate: float, depth: float, noise: np.random.Generator) -> np.ndarray:
    """Pitch ratio that wanders randomly by up to `depth` semitones, `rate` targets per second."""
    points = noise.uniform(-1.0, 1.0, int(n / sr * rate) + 2)
    curve = np.interp(np.arange(n) * rate / sr, np.arange(len(points)), points)
    return 2 ** (depth / 12 * curve)


def render_layer(layer: AnyLayer, sr: int, noise: np.random.Generator) -> np.ndarray:
    if isinstance(layer, Modes):
        return render_modes(layer, sr)
    if isinstance(layer, Voice):
        return render_voice(layer, sr, noise)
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
    if layer.jitter:
        freq = freq * _wander(n, sr, layer.jitter_rate, layer.jitter, noise)
    out = _oscillator(layer, np.clip(freq, 1.0, 0.49 * sr), sr, noise) * _envelope(layer, n, sr)
    rate, depth = layer.tremolo
    if rate and depth:
        out *= 1 - depth * (0.5 - 0.5 * np.cos(2 * np.pi * rate * np.arange(n) / sr))
    if layer.lowpass:
        out = _swept_filter(out, "lowpass", layer.lowpass, layer.lowpass_end, sr)
    if layer.highpass:
        out = _swept_filter(out, "highpass", layer.highpass, layer.highpass_end, sr)
    if layer.bandpass:
        out = _band_filter(out, _sweep(layer.bandpass, layer.bandpass_end, n), layer.band_q, sr)
    return out * layer.gain


def render_modes(m: Modes, sr: int) -> np.ndarray:
    """Sum of decaying sines. `drop`: each partial starts that many semitones high and settles."""
    n = max(1, int(round(m.length * sr)))
    t = np.arange(n) / sr
    bend = 2 ** (m.drop / 12 * np.exp(-t / max(m.drop_time, 1e-4))) if m.drop else 1.0
    out = np.zeros(n)
    for ratio, decay, gain in zip(m.ratios, m.decays, m.gains):
        f = np.clip(m.freq * ratio * bend, 1.0, 0.49 * sr) * np.ones(n)
        phase = 2 * np.pi * np.cumsum(f) / sr
        out += gain * np.sin(phase) * np.exp(-6.91 * t / max(decay, 1e-4))  # -60 dB at `decay`
    if m.attack > 0:
        a = min(n, int(m.attack * sr))
        out[:a] *= np.linspace(0.0, 1.0, a, endpoint=False)
    return out * m.gain


def render_voice(v: Voice, sr: int, noise: np.random.Generator) -> np.ndarray:
    n = max(1, int(round(v.length * sr)))
    glide = int(v.glide * sr) if v.glide else None
    freq = _sweep(v.pitch, v.pitch_end, n, glide)
    rate, depth = v.vibrato
    if rate and depth:
        freq = freq * 2 ** (depth / 12 * np.sin(2 * np.pi * rate * np.arange(n) / sr))
    if v.jitter:
        freq = freq * _wander(n, sr, v.jitter_rate, v.jitter, noise)
    freq = np.clip(freq, 30.0, 0.2 * sr)
    t = (np.cumsum(freq) / sr) % 1.0
    pulse = 2 * t - 1 - _poly_blep(t, freq / sr)            # band-limited saw...
    pulse = sosfilt(butter(1, 1200, fs=sr, output="sos"), pulse) * 4  # ...tilted to -12 dB/oct
    source = (1 - v.breath) * pulse + v.breath * noise.uniform(-1.0, 1.0, n)

    start, end = VOWELS[v.vowel], VOWELS[v.vowel_end or v.vowel]
    out = np.zeros(n)
    for (f0, bw0, g0), (f1, bw1, g1) in zip(start, end):
        centres = _sweep(f0 * v.formant_shift, f1 * v.formant_shift, n, glide)
        bws = np.linspace(bw0, bw1, n) if bw0 != bw1 else np.full(n, float(bw0))
        gains = np.linspace(g0, g1, n) if g0 != g1 else g0
        out += gains * _band_filter(source, centres, centres / bws, sr)
    return out * _envelope(v, n, sr) * v.gain


def _place(out: np.ndarray, layers: tuple[AnyLayer, ...], sr: int, noise: np.random.Generator) -> None:
    for layer in layers:
        audio = render_layer(layer, sr, noise)
        at = int(round(layer.start * sr))
        out[at : at + len(audio)] += audio[: len(out) - at]


def render(sound: Sound, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Mono float64 samples. Not normalised and not trimmed: see `sfx.finish`.

    A looping Sound comes back exactly `loop` seconds long and periodic: layers that ring past
    the end are wrapped onto the start, and effects are run over three copies of the loop of
    which the middle one is kept (as for the music stems)."""
    noise = np.random.default_rng(sound.noise_seed)
    if sound.loop:
        loop_n = int(round(sound.loop * sr))
        span = max(loop_n, max(int(round((layer.start + layer.length) * sr)) + 1 for layer in sound.layers))
        long = np.zeros(-(-span // loop_n) * loop_n)
        _place(long, sound.layers, sr, noise)
        out = np.tile(long.reshape(-1, loop_n).sum(axis=0), 3)
    else:
        out = np.zeros(int(round(sound.length * sr)) + 1)
        _place(out, sound.layers, sr, noise)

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
    if sound.loop:
        out = out[loop_n : 2 * loop_n].copy()
    return out
