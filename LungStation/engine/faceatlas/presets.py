"""Volume-rendering transfer-function presets.

Two sources:

* **Hand-tuned** (``overview`` … ``edge``) — written for the microCT face
  pipeline; node positions in HU, tuned on resin-embedded specimens.
* **Imported** (``ct-*`` / ``cvrt-*`` / ``mr-*``) — carried over from the
  SSD+VR render page (``presets.xml``, Slicer/VTK ``VolumeProperty``) by
  ``scripts/import_slicer_presets.py``.  They keep the original colour ramp,
  opacity ramp **and lighting**, so they look like they do there.

The microCT pipeline converts attenuation to HU with ``value * slope - 1000``;
typical ranges::

    air / background      -1000 .. -400
    fat                    -300 ..  -50
    muscle / soft tissue     10 ..  300
    bone / teeth            500 .. 2600

MR volumes are rescaled the same way, so the ``mr-*`` presets are the sensible
ones there; the CT presets assume air = -1000 and will look like a solid block.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Sequence

from .presets_slicer import SLICER_PRESETS


@dataclass
class Preset:
    """Colour + opacity ramps plus the lighting they were designed with."""

    label: str
    colors: List[List[float]] = field(default_factory=list)     # [hu, r, g, b]
    opacity: List[List[float]] = field(default_factory=list)    # [hu, alpha]
    ambient: float = 0.26
    diffuse: float = 0.74
    specular: float = 0.22
    specular_power: float = 18.0
    shade: bool = True
    source: str = ""        # original SSD+VR / Slicer preset name


def _p(label: str, colors, opacity) -> Preset:
    return Preset(label=label, colors=[list(c) for c in colors],
                  opacity=[list(o) for o in opacity])


# --------------------------------------------------------------------- hand-tuned
_HAND_TUNED: Dict[str, Preset] = {
    "overview": _p(
        "全组织",
        [
            [-1000, 0.02, 0.03, 0.05],
            [-350, 0.42, 0.26, 0.22],
            [-50, 0.66, 0.44, 0.36],
            [150, 0.80, 0.62, 0.52],
            [600, 0.90, 0.82, 0.74],
            [1400, 0.97, 0.94, 0.90],
            [2600, 1.00, 1.00, 1.00],
        ],
        [
            [-1000, 0.0],
            [-380, 0.0],
            [-120, 0.02],
            [40, 0.12],
            [220, 0.38],
            [600, 0.68],
            [1200, 0.90],
            [2400, 1.0],
        ],
    ),
    "skin": _p(
        "皮肤/软组织",
        [
            [-200, 0.40, 0.22, 0.18],
            [0, 0.72, 0.48, 0.38],
            [120, 0.84, 0.64, 0.53],
            [400, 0.92, 0.83, 0.74],
            [1200, 0.98, 0.96, 0.92],
        ],
        [
            [-1000, 0.0],
            [-260, 0.0],
            [-40, 0.03],
            [60, 0.26],
            [180, 0.60],
            [450, 0.90],
            [1400, 1.0],
        ],
    ),
    "muscle": _p(
        "肌肉",
        [
            [-120, 0.34, 0.14, 0.12],
            [40, 0.58, 0.20, 0.18],
            [220, 0.80, 0.38, 0.32],
            [600, 0.93, 0.80, 0.72],
            [1500, 0.99, 0.97, 0.94],
        ],
        [
            [-400, 0.0],
            [-120, 0.0],
            [-10, 0.05],
            [70, 0.34],
            [220, 0.72],
            [650, 0.94],
            [1800, 1.0],
        ],
    ),
    "fat": _p(
        "脂肪",
        [
            [-420, 0.62, 0.44, 0.18],
            [-260, 0.92, 0.74, 0.30],
            [-140, 0.98, 0.88, 0.48],
            [40, 0.99, 0.95, 0.72],
            [300, 0.99, 0.97, 0.86],
        ],
        [
            [-520, 0.0],
            [-400, 0.03],
            [-250, 0.22],
            [-120, 0.52],
            [-10, 0.40],
            [160, 0.06],
            [380, 0.0],
        ],
    ),
    "bone": _p(
        "骨/牙",
        [
            [120, 0.32, 0.27, 0.22],
            [420, 0.62, 0.55, 0.44],
            [820, 0.86, 0.79, 0.66],
            [1400, 0.96, 0.93, 0.86],
            [2600, 1.00, 1.00, 1.00],
        ],
        [
            [80, 0.0],
            [280, 0.0],
            [460, 0.12],
            [780, 0.52],
            [1300, 0.88],
            [2200, 1.0],
        ],
    ),
    "reveal": _p(
        "内部结构(去树脂)",
        [
            [150, 0.42, 0.24, 0.20],
            [260, 0.66, 0.34, 0.28],
            [420, 0.82, 0.55, 0.42],
            [800, 0.92, 0.82, 0.72],
            [1600, 0.99, 0.97, 0.94],
            [2600, 1.00, 1.00, 1.00],
        ],
        [
            [-400, 0.0],
            [140, 0.0],
            [170, 0.0],
            [230, 0.08],
            [320, 0.26],
            [560, 0.55],
            [1000, 0.82],
            [2000, 1.0],
        ],
    ),
    "edge": _p(
        "轮廓/高光",
        [
            [-200, 0.25, 0.30, 0.36],
            [150, 0.55, 0.62, 0.70],
            [700, 0.90, 0.93, 0.96],
            [2000, 1.00, 1.00, 1.00],
        ],
        [
            [-200, 0.0],
            [60, 0.005],
            [300, 0.02],
            [900, 0.08],
            [2400, 0.22],
        ],
    ),
}


def _build() -> Dict[str, Preset]:
    out = dict(_HAND_TUNED)
    for key, data in SLICER_PRESETS.items():
        if key in out:                      # hand-tuned wins on a name clash
            continue
        out[key] = Preset(
            label=data["label"],
            colors=[list(c) for c in data["colors"]],
            opacity=[list(o) for o in data["opacity"]],
            ambient=float(data.get("ambient", 0.26)),
            diffuse=float(data.get("diffuse", 0.74)),
            specular=float(data.get("specular", 0.22)),
            specular_power=float(data.get("specular_power", 18.0)),
            shade=bool(data.get("shade", True)),
            source=str(data.get("source", "")),
        )
    return out


PRESETS: Dict[str, Preset] = _build()

DEFAULT_PRESET = "overview"


def list_presets() -> List[Dict[str, str]]:
    return [{"name": key, "label": val.label, "source": val.source}
            for key, val in PRESETS.items()]


def get_preset(name: str) -> Preset:
    return PRESETS.get(name) or PRESETS[DEFAULT_PRESET]
