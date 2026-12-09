"""Level 11, Back Alley: lo-fi boom-bap under streetlights; the hip-hop example.

E Dorian, seventh and ninth chords. Rhodes, vibes and muted guitar over a swung, dusty kit
(snare and kick a little behind the beat), upright or synth bass, a chiptune or sax lead.
Shows the hip-hop tools: `swing`, chord suffixes ("ii7", "i9"), drum `shift` and
`humanize`, a `drums` part as an extra percussion layer in the danger stem, and the lo-fi
stem effects (bitcrush, resample, saturation, wow, crackle).
"""

from .common.arranger import (BACKBEAT, BASS_BOOMBAP, BOOMBAP_KICKS, GHOSTS, HATS_GAPPED, OFFBEATS, CueSpec, Kit, LevelSpec,
                              P, V, arrange, module_exports)

DUSTY = Kit(V(36, *BOOMBAP_KICKS, vel=96, shift=6), V(38, BACKBEAT, vel=92, shift=18),
            V(38, GHOSTS, vel=34, prob=0.45, accent=0), V(42, *HATS_GAPPED, vel=58, accent=10, shift=-4),
            kit=8, humanize=6)
SIDESTICK = Kit(V(36, *BOOMBAP_KICKS, vel=90, shift=6), V(37, BACKBEAT, vel=84, shift=14),
                V(42, *HATS_GAPPED, vel=52, accent=10), V(46, (3.5,), (1.5, 3.5), vel=44, prob=0.6), humanize=8)
HYPE = Kit(V(54, OFFBEATS, (0.5, 1.5, 2.5, 3.25, 3.5), vel=52), V(39, BACKBEAT, vel=70, shift=12),
           V(70, tuple(i * 0.25 for i in range(16)), vel=34, prob=0.8, accent=12), humanize=5)

LEVEL = LevelSpec(
    area="alley",
    key="E dorian",
    progressions=[("i7", "iv7", "vii7", "iii7"), ("i9", "iv9", "i9", "v7"), ("iv7", "iii7", "ii7", "i7"),
                  ("i7", "vi7", "iv7", "v7")],
    cues={
        "calm": CueSpec(
            bpm=80,
            swing=0.58,
            pads=[
                P("sustain", 4, 52, 76, vel=58, name="rhodes", size=4, split=[0.0, 0.25]),
                P("stabs", 4, 52, 76, vel=62, name="rhodes_stabs", size=4, rhythms=[[(0, 1.75, 2.5), (0, 0.75, 2.5)]], length=0.6),
                (P("sustain", 89, 52, 74, vel=50, name="warm_pad", size=4),
                 P("sparkle", 11, 72, 91, vel=52, name="vibes", density=[0.08, 0.12], figure=["single", "fall"])),
            ],
            bass=[P("roots", 32, 28, 52, vel=82, name="upright_bass", patterns=[BASS_BOOMBAP], artic=0.85),
                  P("roots", 38, 28, 50, vel=84, name="synth_bass", patterns=[BASS_BOOMBAP], artic=0.7)],
            percussion=[DUSTY, SIDESTICK],
            lead=[
                P("melody", 80, 64, 84, vel=70, volume=72, name="chip_square", plan=["sparse", "call"], cells=["sparse", "medium"], artic=0.7),
                P("melody", 66, 52, 76, vel=72, volume=80, name="tenor_sax", plan=["breath", "answer"], cells=["sparse", "medium"]),
                P("melody", 11, 64, 86, vel=74, volume=85, name="vibes_lead", plan=["call", "sparse"], cells=["medium"], echo=[0, 0.75]),
            ],
            danger=[
                (P("drums", 0, 27, 87, name="hype_perc", kit=HYPE),
                 P("arp", 81, 64, 88, vel=46, volume=70, name="chip_arp", shape=["up", "pendulum"], rate=0.25, artic=0.5)),
                (P("drums", 0, 27, 87, name="hype_perc", kit=HYPE),
                 P("tremolo", 48, 60, 84, vel=44, name="soft_strings")),
            ],
        ),
        "action": CueSpec(
            bpm=96,
            swing=0.56,
            pads=[
                P("stabs", 4, 52, 76, vel=72, name="rhodes_stabs", size=4, rhythms=[[(0, 0.75, 2.5), (0, 1.5, 2.25, 3.5)]], length=0.4),
                P("stabs", 61, 52, 74, vel=70, name="horn_stabs", rhythms=[[(0, 1.75), (0.5, 2.5)]], length=0.35),
            ],
            bass=[P("roots", 38, 28, 50, vel=90, name="synth_bass", patterns=[BASS_BOOMBAP], artic=0.7)],
            percussion=[Kit(V(36, *BOOMBAP_KICKS, vel=104, shift=4), V(38, BACKBEAT, vel=100, shift=12),
                            V(38, GHOSTS, vel=38, prob=0.5, accent=0), V(42, *HATS_GAPPED, vel=64, accent=12), kit=8, humanize=5)],
            lead=[
                P("melody", 80, 64, 86, vel=80, volume=78, name="chip_square", plan=["drive", "call"], cells=["medium", "busy"], artic=0.6),
                P("melody", 56, 58, 82, vel=82, volume=84, name="trumpet", plan=["drive", "answer"], cells=["medium"]),
            ],
            danger=[(P("drums", 0, 27, 87, name="hype_perc", kit=HYPE),
                     P("arp", 81, 64, 88, vel=52, volume=74, name="chip_arp", shape=["up", "updown"], rate=0.25, artic=0.5))],
        ),
    },
    fx={
        "pads": {"lowpass": 6500, "wow": (0.5, 1.5), "crackle": 0.04, "saturation": 4},
        "percussion": {"resample": 26040, "bitcrush": 12, "lowpass": 10000, "saturation": 3, "reverb": (0.2, 0.05)},
        "bass": {"lowpass": 2500, "saturation": 3},
        "lead": {"bitcrush": 10, "lowpass": 7000, "delay": (0.75, 0.25, 0.18)},
        "danger": {"lowpass": 9000},
    },
)

_e = module_exports(LEVEL)
AREA, KEY, BARS, CUES, STEMS, FX = _e["AREA"], _e["KEY"], _e["BARS"], _e["CUES"], _e["STEMS"], _e["FX"]


def generate(seed, bpm=None, key=None, bars=None, cue=None, motif=None):
    return arrange(LEVEL, seed, bpm, key, bars, cue, motif)
