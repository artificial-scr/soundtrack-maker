"""Seeded sound-effect presets, in the spirit of sfxr: each kind turns an RNG into a Sound.

The seed picks the waveform, pitches, sweep amounts, envelope times and effects within
ranges that keep the result recognisable as that kind. Add a kind by writing a function
`(rng) -> Sound` and registering it in KINDS. Every preset must stay well under
`finish.MAX_SECONDS`; `make test` fuzzes 25 seeds of each kind to make sure.
"""

from __future__ import annotations

import importlib.util
import random
from pathlib import Path
from typing import Callable

from generators.common.rng import sub_rng

from .synth import VOWELS, Layer, Modes, Sound, Voice

# Pleasant pitch-step ratios (just intervals) for chimes and arpeggios.
THIRD, FOURTH, FIFTH, SIXTH, OCTAVE = 5 / 4, 4 / 3, 3 / 2, 5 / 3, 2.0


def _u(rng: random.Random, lo: float, hi: float) -> float:
    return rng.uniform(lo, hi)


def _noise_seed(rng: random.Random) -> int:
    return rng.getrandbits(32)


def blip(rng: random.Random) -> Sound:
    """UI hover / select: a very short tone, sometimes two-tone."""
    wave = rng.choice(["square", "square", "triangle", "sine"])
    note = _u(rng, 0.012, 0.03)
    steps = ((note + 0.005, rng.choice([FOURTH, FIFTH, OCTAVE])),) if rng.random() < 0.4 else ()
    return Sound((Layer(wave, _u(rng, 600, 1500), duty=_u(rng, 0.2, 0.5), attack=0.001,
                        hold=note * (2 if steps else 1), decay=_u(rng, 0.02, 0.07), steps=steps,
                        lowpass=rng.choice([None, 6000, 9000])),),
                 noise_seed=_noise_seed(rng))


def confirm(rng: random.Random) -> Sound:
    """UI accept / success: two or three rising notes."""
    wave = rng.choice(["square", "triangle", "sine"])
    note = _u(rng, 0.045, 0.08)
    ladder = rng.choice([(THIRD, FIFTH), (FIFTH, OCTAVE), (FOURTH, OCTAVE), (THIRD, FIFTH, OCTAVE)])
    steps = tuple(((i + 1) * note, r) for i, r in enumerate(ladder))
    echo = (_u(rng, 0.08, 0.14), _u(rng, 0.2, 0.35), 2) if rng.random() < 0.5 else None
    return Sound((Layer(wave, _u(rng, 500, 900), steps=steps, duty=_u(rng, 0.25, 0.5), attack=0.002,
                        hold=note * len(ladder), decay=_u(rng, 0.12, 0.25), punch=_u(rng, 0, 0.3),
                        lowpass=7000 if wave == "square" else None),),
                 echo=echo, noise_seed=_noise_seed(rng))


def deny(rng: random.Random) -> Sound:
    """UI cancel / error: a falling pair of notes, or a double buzz."""
    wave = rng.choice(["square", "saw"])
    freq = _u(rng, 160, 380)
    if rng.random() < 0.5:
        note = _u(rng, 0.06, 0.1)
        layers = (Layer(wave, freq, steps=((note, rng.choice([0.75, 2 / 3, 0.5])),), duty=_u(rng, 0.3, 0.5),
                        hold=note * 2, decay=_u(rng, 0.06, 0.12), lowpass=_u(rng, 2500, 5000)),)
    else:
        buzz = _u(rng, 0.06, 0.09)
        gap = buzz + _u(rng, 0.03, 0.06)
        layers = tuple(Layer(wave, freq, duty=0.5, hold=buzz, decay=0.03, start=i * gap, lowpass=_u(rng, 2000, 4000))
                       for i in range(2))
    return Sound(layers, drive=_u(rng, 0.0, 0.3), noise_seed=_noise_seed(rng))


def coin(rng: random.Random) -> Sound:
    """Pickup: a bright tone that jumps up once, the classic coin."""
    wave = rng.choice(["square", "square", "saw", "sine"])
    jump = _u(rng, 0.04, 0.09)
    return Sound((Layer(wave, _u(rng, 800, 1700), steps=((jump, rng.choice([FOURTH, FIFTH, SIXTH])),),
                        duty=_u(rng, 0.2, 0.5), attack=0.001, hold=jump + _u(rng, 0.03, 0.08),
                        decay=_u(rng, 0.12, 0.35), punch=_u(rng, 0.3, 0.7),
                        lowpass=8000 if wave != "sine" else None),),
                 echo=(_u(rng, 0.06, 0.1), 0.25, 1) if rng.random() < 0.3 else None,
                 noise_seed=_noise_seed(rng))


def jump(rng: random.Random) -> Sound:
    """Jump: a short upward pitch sweep."""
    wave = rng.choice(["square", "square", "triangle"])
    freq = _u(rng, 220, 480)
    rise = _u(rng, 0.12, 0.25)
    return Sound((Layer(wave, freq, freq_end=freq * _u(rng, 1.6, 2.8), glide=rise, duty=_u(rng, 0.2, 0.5),
                        duty_end=_u(rng, 0.2, 0.5), attack=0.001, hold=_u(rng, 0.03, 0.08), decay=_u(rng, 0.12, 0.22),
                        lowpass=_u(rng, 3000, 7000)),),
                 noise_seed=_noise_seed(rng))


def laser(rng: random.Random) -> Sound:
    """Shot / laser: a fast downward sweep, sometimes with a noise burst."""
    wave = rng.choice(["square", "saw", "sine"])
    freq = _u(rng, 700, 2200)
    sweep = _u(rng, 0.08, 0.25)
    layers = [Layer(wave, freq, freq_end=freq * _u(rng, 0.08, 0.35), glide=sweep, duty=_u(rng, 0.1, 0.5),
                    duty_end=_u(rng, 0.3, 0.6), attack=0.0, hold=_u(rng, 0.01, 0.05), decay=sweep + _u(rng, 0.0, 0.1),
                    punch=_u(rng, 0.2, 0.6),
                    vibrato=(_u(rng, 20, 45), _u(rng, 0.5, 2.0)) if rng.random() < 0.3 else (0.0, 0.0))]
    if rng.random() < 0.4:
        layers.append(Layer("noise", _u(rng, 3000, 9000), attack=0.0, hold=0.005, decay=_u(rng, 0.03, 0.08),
                            gain=_u(rng, 0.2, 0.4)))
    return Sound(tuple(layers), noise_seed=_noise_seed(rng))


def hit(rng: random.Random) -> Sound:
    """Hit / hurt: a noise crack over a falling low tone."""
    freq = _u(rng, 140, 400)
    return Sound((
        Layer("noise", _u(rng, 1500, 6000), freq_end=_u(rng, 400, 1200), attack=0.0, hold=_u(rng, 0.005, 0.02),
              decay=_u(rng, 0.06, 0.16), punch=_u(rng, 0.3, 0.8), gain=_u(rng, 0.6, 1.0)),
        Layer(rng.choice(["square", "saw", "triangle"]), freq, freq_end=freq * _u(rng, 0.35, 0.6), attack=0.0,
              hold=_u(rng, 0.01, 0.03), decay=_u(rng, 0.08, 0.2), duty=_u(rng, 0.3, 0.5), lowpass=_u(rng, 1500, 4000),
              gain=_u(rng, 0.5, 0.9)),
    ), drive=_u(rng, 0.2, 0.6), noise_seed=_noise_seed(rng))


def explosion(rng: random.Random) -> Sound:
    """Explosion: crunchy noise falling in pitch and brightness, with a sub thump."""
    body = _u(rng, 0.5, 1.2)
    sub = _u(rng, 45, 75)
    return Sound((
        Layer("noise", _u(rng, 800, 2500), freq_end=_u(rng, 60, 200), glide=body, attack=0.002,
              hold=_u(rng, 0.04, 0.12), decay=body, curve=_u(rng, 1.8, 3.0), punch=_u(rng, 0.4, 1.0),
              lowpass=_u(rng, 5000, 9000), lowpass_end=_u(rng, 300, 900)),
        Layer("sine", sub * 2, freq_end=sub, glide=0.08, attack=0.002, hold=0.03, decay=_u(rng, 0.3, 0.7),
              gain=_u(rng, 0.5, 0.9)),
    ), drive=_u(rng, 0.2, 0.6), crush_hold=rng.choice([None, None, 2, 3]),
        reverb=(_u(rng, 0.4, 0.8), _u(rng, 0.1, 0.25)) if rng.random() < 0.5 else None,
        noise_seed=_noise_seed(rng))


def powerup(rng: random.Random) -> Sound:
    """Power-up: a rising sweep with vibrato, or a fast rising arpeggio."""
    wave = rng.choice(["square", "triangle", "saw"])
    freq = _u(rng, 250, 550)
    length = _u(rng, 0.35, 0.7)
    if rng.random() < 0.5:
        layer = Layer(wave, freq, freq_end=freq * _u(rng, 2.0, 3.5), glide=length, vibrato=(_u(rng, 8, 18), _u(rng, 0.5, 1.5)),
                      duty=_u(rng, 0.2, 0.5), attack=0.005, hold=length, decay=_u(rng, 0.1, 0.25), lowpass=6000)
    else:
        note = _u(rng, 0.04, 0.07)
        ratios = [1.0, THIRD, FIFTH, OCTAVE, OCTAVE * THIRD, OCTAVE * FIFTH, 2 * OCTAVE]
        count = rng.randint(4, 7)
        steps = tuple((i * note, ratios[i]) for i in range(1, count))
        layer = Layer(wave, freq, steps=steps, duty=_u(rng, 0.25, 0.5), attack=0.002, hold=note * count,
                      decay=_u(rng, 0.12, 0.3), lowpass=6000)
    return Sound((layer,), echo=(_u(rng, 0.07, 0.12), 0.3, 2) if rng.random() < 0.5 else None,
                 noise_seed=_noise_seed(rng))


def whoosh(rng: random.Random) -> Sound:
    """Whoosh / swing / dash: filtered noise that swells and opens up."""
    rise, fall = _u(rng, 0.08, 0.3), _u(rng, 0.15, 0.45)
    return Sound((Layer("noise", 20_000, attack=rise, hold=0.0, decay=fall, curve=1.5,
                        lowpass=_u(rng, 300, 900), lowpass_end=_u(rng, 2500, 7000),
                        highpass=_u(rng, 120, 400), highpass_end=_u(rng, 600, 1500)),),
                 reverb=(_u(rng, 0.2, 0.5), _u(rng, 0.05, 0.15)) if rng.random() < 0.5 else None,
                 noise_seed=_noise_seed(rng))


# ---- building blocks for impacts and crowds (also used by game-specific kinds in local/sfx) ----

# Mode ratios of a few struck objects. A ring's in-plane bending modes go as
# n(n^2-1)/sqrt(n^2+1) (n = 2, 3, 4, 5); a free bar's as (2n+1)^2 / 9; the hollow shell
# and wood block are by ear.
RING_RATIOS = (1.0, 2.83, 5.43, 8.8)
BAR_RATIOS = (1.0, 2.76, 5.40, 8.93)
SHELL_RATIOS = (1.0, 1.52, 2.13, 2.71)
WOOD_RATIOS = (1.0, 2.57, 4.21, 6.3)


def modes(rng: random.Random, freq: float, ratios: tuple[float, ...], decay: float, *, tilt: float = 0.6,
          damping: float = 0.65, drop: float = 0.0, start: float = 0.0, gain: float = 1.0) -> Modes:
    """A struck object: each higher mode is `tilt` times as loud and decays `damping` times as fast,
    with a little seeded detuning so no two strikes are identical."""
    ratios = tuple(r * _u(rng, 0.985, 1.015) if i else r for i, r in enumerate(ratios))
    return Modes(freq, ratios, tuple(decay * damping**i for i in range(len(ratios))),
                 tuple(tilt**i * _u(rng, 0.7, 1.0) for i in range(len(ratios))),
                 drop=drop, drop_time=0.012, start=start, gain=gain)


def tick(rng: random.Random, centre: tuple[float, float], decay: tuple[float, float], *, q: float = 1.5,
         start: float = 0.0, gain: float = 1.0, punch: float = 0.6) -> Layer:
    """A contact click: a very short burst of band-passed noise."""
    return Layer("noise", 20_000, attack=0.0, hold=0.002, decay=_u(rng, *decay), punch=punch,
                 bandpass=_u(rng, *centre), band_q=q, start=start, gain=gain)


def crowd_voices(rng: random.Random, count: int, vowel: str, vowel_end: str | None = None, *, rise: float = 0.0,
                 length: tuple[float, float] = (0.8, 1.2), spread: float = 0.12, attack: tuple[float, float] = (0.06, 0.14),
                 shout: float = 0.0, start: float = 0.0, level: float = 1.0) -> list[Voice]:
    """`count` people voicing the same reaction, deliberately out of step: each has their own
    pitch, voice size, onset, length, vibrato and wander. `rise` is the pitch contour in
    semitones (negative falls); `shout` (0-1) raises pitch and breathiness."""
    out = []
    for _ in range(count):
        female = rng.random() < 0.5
        pitch = (_u(rng, 185, 290) if female else _u(rng, 95, 155)) * (1 + 0.45 * shout * _u(rng, 0.6, 1.2))
        dur = _u(rng, *length)
        a = _u(rng, *attack)
        out.append(Voice(pitch, pitch * 2 ** (rise * _u(rng, 0.6, 1.3) / 12) if rise else None, glide=dur * _u(rng, 0.5, 0.9),
                         vowel=vowel, vowel_end=vowel_end, formant_shift=_u(rng, 1.1, 1.22) if female else _u(rng, 0.94, 1.05),
                         breath=min(0.8, _u(rng, 0.1, 0.25) + 0.3 * shout), vibrato=(_u(rng, 4.0, 6.5), _u(rng, 0.1, 0.35)),
                         jitter=_u(rng, 0.2, 0.6), attack=a, hold=max(0.0, dur * 0.45 - a), decay=dur * 0.55, curve=1.3,
                         start=start + _u(rng, 0.0, spread), gain=level * _u(rng, 0.55, 1.0)))
    return out


def claps(rng: random.Random, count: int, span: float, *, start: float = 0.0, level: float = 0.5,
          fade: bool = True) -> list[Layer]:
    """Applause: `count` hand claps (band-passed noise bursts) scattered over `span` seconds,
    thinning out towards the end when `fade` is set."""
    out = []
    for _ in range(count):
        at = span * (rng.random() ** (1.6 if fade else 1.0))
        g = level * _u(rng, 0.4, 1.0) * ((1 - 0.7 * at / span) if fade else 1.0)
        out.append(Layer("noise", 20_000, attack=0.0, hold=0.0015, decay=_u(rng, 0.018, 0.05), curve=2.5,
                         bandpass=_u(rng, 900, 2600), band_q=_u(rng, 1.2, 2.5), start=start + at, gain=g))
    return out


def babble(rng: random.Random, count: int, span: float, *, level: float = 0.5) -> list[Voice]:
    """Indistinct chatter: `count` short syllables from many people, at random times within `span`."""
    vowels = list(VOWELS)
    out = []
    for _ in range(count):
        female = rng.random() < 0.5
        pitch = _u(rng, 180, 280) if female else _u(rng, 95, 150)
        dur = _u(rng, 0.1, 0.32)
        out.append(Voice(pitch, pitch * _u(rng, 0.8, 1.25), vowel=rng.choice(vowels), vowel_end=rng.choice(vowels),
                         formant_shift=_u(rng, 1.1, 1.22) if female else _u(rng, 0.94, 1.05), breath=_u(rng, 0.2, 0.45),
                         jitter=_u(rng, 0.3, 0.8), attack=_u(rng, 0.015, 0.04), hold=dur * 0.4, decay=dur * 0.6,
                         start=_u(rng, 0.0, span), gain=level * _u(rng, 0.3, 1.0)))
    return out


def knock(rng: random.Random) -> Sound:
    """Struck object: a wood block, a metal bar or a hollow shell, by modal synthesis."""
    material = rng.choice(["wood", "metal", "shell"])
    if material == "wood":
        body = modes(rng, _u(rng, 350, 900), WOOD_RATIOS, _u(rng, 0.06, 0.14), tilt=0.5, damping=0.5)
    elif material == "metal":
        body = modes(rng, _u(rng, 500, 1400), BAR_RATIOS, _u(rng, 0.5, 1.2), tilt=0.7, damping=0.75)
    else:
        body = modes(rng, _u(rng, 140, 320), SHELL_RATIOS, _u(rng, 0.08, 0.2), tilt=0.6, damping=0.7, drop=_u(rng, 1, 4))
    return Sound((body, tick(rng, (2000, 6000), (0.004, 0.012), gain=_u(rng, 0.2, 0.5))), noise_seed=_noise_seed(rng))


def crowd(rng: random.Random) -> Sound:
    """Crowd reaction: a rising "oooh", a falling "aww", or a cheer with applause."""
    reaction = rng.choice(["ooh", "aww", "cheer"])
    if reaction == "ooh":
        layers = crowd_voices(rng, rng.randint(12, 20), "oo", "oh", rise=_u(rng, 3, 6), length=(0.9, 1.2))
    elif reaction == "aww":
        layers = crowd_voices(rng, rng.randint(12, 20), "aw", "oh", rise=-_u(rng, 4, 7), length=(0.8, 1.1))
    else:
        layers = crowd_voices(rng, rng.randint(16, 24), "ae", rng.choice(["ee", "oh"]), rise=_u(rng, 2, 5),
                              length=(1.0, 1.5), shout=1.0, spread=0.2) + claps(rng, rng.randint(30, 50), 1.5)
    return Sound(tuple(layers), reverb=(_u(rng, 0.4, 0.7), _u(rng, 0.1, 0.2)), noise_seed=_noise_seed(rng))


KINDS: dict[str, Callable[[random.Random], Sound]] = {
    "blip": blip, "confirm": confirm, "deny": deny, "coin": coin, "jump": jump,
    "laser": laser, "hit": hit, "explosion": explosion, "powerup": powerup, "whoosh": whoosh,
    "knock": knock, "crowd": crowd,
}

# Game-specific kinds live in local/sfx/*.py (git-ignored), each defining its own KINDS dict.
# They are added here and may replace a bundled kind of the same name.
_LOCAL = Path(__file__).resolve().parent.parent / "local" / "sfx"
LOCAL_KINDS: dict[str, Path] = {}
for _path in sorted(_LOCAL.glob("*.py")) if _LOCAL.is_dir() else []:
    if _path.stem.startswith("_"):
        continue
    _spec = importlib.util.spec_from_file_location(f"sfx_local_{_path.stem}", _path)
    _module = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_module)
    KINDS.update(_module.KINDS)
    LOCAL_KINDS.update(dict.fromkeys(_module.KINDS, _path))


def source_file(kind: str) -> Path:
    """The file that defines a kind, for the code hash in each effect's JSON."""
    return LOCAL_KINDS.get(kind, Path(__file__))


def make(kind: str, seed: int) -> Sound:
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}; choose from: {', '.join(KINDS)}")
    return KINDS[kind](sub_rng(seed, "sfx", kind))
