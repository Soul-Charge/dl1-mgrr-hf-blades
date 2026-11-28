#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_blade_trails.py -- Generate authentic MGRR dual-blade FX trails (Stage 3) and pack into DL1 .rpack.

Stage 3 authentic MGRR asset upgrade (extracted from local MGRR coreeff.dat/dtt + pl1400.dat/dtt):
  * Replaces generic Gaussian-dot Flare_DI.dds ribbons with 6 authentic MGRR textures
    built by tools/fx/build_mgrr_fx_assets.py (zero-border guarded 3-part DXT5 + cloned ABDM mats):
      - mgr_fx_hf_slash.mat       (MGRR core.eft 006_9 Raiden #1 brushed sword strip + 006_7)
      - mgr_fx_crescent_wave.mat  (MGRR core.eft 007_16 512x512 razor crescent + 007_17 wind arc)
      - mgr_fx_hf_lightning.mat   (MGRR core.eft 011_0..3 crisp 2x2 branching lightning bolts)
      - mgr_fx_mura_slash.mat     (MGRR core.eft 006_17 + Sam pl1400 006_23 fiery fluid ribbon)
      - mgr_fx_mura_ink.mat       (MGRR Sam pl1400.eft 196_0/1 torn charred-crimson AlphaBlend 2x2)
      - mgr_fx_needle_sparks.mat  (MGRR core.eft 057_0/4/8/13 multi-needle spark clusters 2x2)
    plus vanilla flare_di_particleadd.mat (hair-thin leading tip edge) & venthotairstrong.mat (refract).
  * Fixes all 5 Test 3 day/night video issues:
      1. Day/Night exposure control: drops Additive ribbon density/alpha (180..220, alpha 0.34..0.45)
         with richer saturated blue/crimson so nighttime swings stay vibrant neon blue/crimson
         instead of blowing out into solid white flashlight bars.
      2. Seamless MGRR crescent expansion: replaces disconnected high-speed single-point blobs
         with along-blade GenArea("box") core + expanding mgr_fx_crescent_wave (0.40m -> 0.85m
         size growth + controlled 2.1..2.3 m/s radial glide => ~0.70m outward reach with ZERO gap).
      3. Crisp visible MGRR branching lightning (011_0..3) and multi-needle spark clusters (057).
      4. Authentic Murasama charred-ink silhouette (sam_196) + matching sweeping crimson presence.
      5. Removes idle-persistent LightDef on normal Murasama trail (zero idle red wall reflection).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional, Sequence, Tuple

_FX_DIR = os.path.dirname(os.path.abspath(__file__))
_RP6_DIR = os.path.normpath(os.path.join(_FX_DIR, "..", "rp6"))
for _d in (_FX_DIR, _RP6_DIR):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import fx_pack  # noqa: E402
from fx_pack import FxRecord, make_record  # noqa: E402
import rpack  # noqa: E402

DEFAULT_SLUMS = r"<DYING_LIGHT_DIR>\DW\Data\slums_PC.rpack.backup-20261125-020005"
DEFAULT_MP = r"<WORK_DIR>\temp\20261125-fx-stage3-mgrr-assets\optimized_dx11.mp"
DEFAULT_FX_TEX_DIR = r"<WORK_DIR>\temp\20261125-fx-stage3-mgrr-assets\rpack_parts"
DEFAULT_OUT = r"<WORK_DIR>\temp\20261125-fx-stage3\slums_PC.rpack.add-fx-v8"

MGRR_FX_TEX_NAMES = (
    "mgr_fx_hf_slash",
    "mgr_fx_crescent_wave",
    "mgr_fx_crescent_body",
    "mgr_fx_hf_lightning",
    "mgr_fx_mura_slash",
    "mgr_fx_mura_ink",
    "mgr_fx_needle_sparks",
    "mgr_fx_idle_arc",
)


# ---------------------------------------------------------------------------
# Color & formatting helpers
# ---------------------------------------------------------------------------

def hex_rgb(hex_str: str, scale: float = 1.0) -> Tuple[float, float, float]:
    """Convert ``#RRGGBB`` to float RGB tuple (optionally scaled for HDR peak)."""
    s = hex_str.lstrip("#")
    if len(s) != 6:
        raise ValueError("expected #RRGGBB, got %r" % hex_str)
    r = int(s[0:2], 16) / 255.0 * scale
    g = int(s[2:4], 16) / 255.0 * scale
    b = int(s[4:6], 16) / 255.0 * scale
    return (r, g, b)


def _fmt_keyf(t: float, v: float) -> str:
    return "keyf(%.6f, %.6f)" % (t, v)


def _fmt_randf(t: float, lo: float, hi: float) -> str:
    return "randf(%.6f, %.6f, %.6f)" % (t, lo, hi)


def _fmt_keyv(t: float, x: float, y: float, z: float) -> str:
    return "keyv(%.6f, %.6f, %.6f, %.6f)" % (t, x, y, z)


def _fmt_keyv4(t: float, r: float, g: float, b: float, a: float) -> str:
    return "keyv4(%.6f, %.6f, %.6f, %.6f, %.6f)" % (t, r, g, b, a)


def _block(title: str, lines: Sequence[str]) -> str:
    body = "\n".join(lines)
    return "%s()\n{\n%s\n}" % (title, body)


# ---------------------------------------------------------------------------
# FX record builders (vanilla CE6 LF syntax)
# ---------------------------------------------------------------------------

def build_emiter(
    name: str,
    *,
    density: float,
    lifetime: float = 0.0,
    gen_area: str = "point",
    span_xyz: Optional[Tuple[float, float, float]] = None,
    start_vel: float = 0.08,
    start_vel_rand: Tuple[float, float, float] = (0.02, 0.02, 0.02),
    from_emiter_vel: Tuple[float, float] = (0.30, 0.40),
    pos_xyz: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    direction: Tuple[float, float, float] = (0.0, 1.0, 0.0),
    turn_off_dist: float = 49.0,
) -> FxRecord:
    """Build a world-space, zero-idle-rate, distance-density EmiterDef."""
    fev_lines = (
        [_fmt_keyf(0.0, from_emiter_vel[0])]
        if from_emiter_vel[0] == from_emiter_vel[1]
        else [_fmt_randf(0.0, from_emiter_vel[0], from_emiter_vel[1])]
    )
    lines = [
        "EmiterDef()",
        "{",
        "Meter()",
        'Space("world")',
        'GenType("continous")',
        'GenArea("%s")' % gen_area,
        _block("LifeTime", [_fmt_keyf(0.0, lifetime)]),
        _block("ParticleRate", [_fmt_keyf(0.0, 0.0)]),
        _block("ParticleDensity", [_fmt_keyf(0.0, density)]),
        _block("StartVelocity", [_fmt_keyf(0.0, start_vel)]),
        _block("StartVelocityRand", [_fmt_keyv(0.0, *start_vel_rand)]),
        _block("FromEmiterVelocity", fev_lines),
        _block("Position", [_fmt_keyv(0.0, *pos_xyz)]),
        _block("Direction", [_fmt_keyv(0.0, *direction)]),
    ]
    if gen_area == "box" and span_xyz is not None:
        lines.append(_block("Span", [_fmt_keyv(0.0, *span_xyz)]))
    lines.append(_block("TurnOffDistance", [_fmt_keyf(0.0, turn_off_dist)]))
    lines.append("}")
    return make_record(name, "\n".join(lines) + "\n", tag=0x00)


def build_onetime_emiter(
    name: str,
    *,
    num_particles: int = 1,
    space: str = "world",
    gen_area: str = "point",
    span_xyz: Optional[Tuple[float, float, float]] = None,
    radius: Optional[float] = None,
    start_vel: float = 0.0,
    start_vel_rand: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    pos_xyz: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    direction: Tuple[float, float, float] = (0.0, 1.0, 0.0),
    turn_off_dist: float = 49.0,
) -> FxRecord:
    """Build a GenType('one_time') EmiterDef for crisp single-shot MGRR crescent waves or radial bursts."""
    lines = [
        "EmiterDef()",
        "{",
        "Meter()",
        'Space("%s")' % space,
        'GenType("one_time")',
        'GenArea("%s")' % gen_area,
        _block("LifeTime", [_fmt_keyf(0.0, 0.0)]),
        _block("NumParticles", [_fmt_keyf(0.0, float(num_particles))]),
        _block("StartVelocity", [_fmt_keyf(0.0, start_vel)]),
        _block("StartVelocityRand", [_fmt_keyv(0.0, *start_vel_rand)]),
        _block("Position", [_fmt_keyv(0.0, *pos_xyz)]),
        _block("Direction", [_fmt_keyv(0.0, *direction)]),
    ]
    if gen_area == "box" and span_xyz is not None:
        lines.append(_block("Span", [_fmt_keyv(0.0, *span_xyz)]))
    elif gen_area == "radial" and radius is not None:
        lines.append(_block("Radius", [_fmt_keyf(0.0, radius)]))
    lines.append(_block("TurnOffDistance", [_fmt_keyf(0.0, turn_off_dist)]))
    lines.append("}")
    return make_record(name, "\n".join(lines) + "\n", tag=0x00)


def build_continuous_emiter(
    name: str,
    *,
    rate_keys: Sequence[Tuple[float, float]],
    space: str = "local",
    gen_area: str = "box",
    span_xyz: Optional[Tuple[float, float, float]] = None,
    radius: Optional[float] = None,
    start_vel: float = 0.08,
    start_vel_rand: Tuple[float, float, float] = (0.004, 0.015, 0.004),
    from_emiter_vel: float = 0.0,
    pos_xyz: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    direction: Tuple[float, float, float] = (0.0, 1.0, 0.0),
    turn_off_dist: float = 49.0,
) -> FxRecord:
    """Build a time-driven looping EmiterDef (used for restrained idle-held blade arcs or radial charge auras)."""
    rate_lines = ['mode("loop")'] + [_fmt_keyf(t, v) for t, v in rate_keys]
    lines = [
        "EmiterDef()",
        "{",
        "Meter()",
        'Space("%s")' % space,
        'GenType("continous")',
        'GenArea("%s")' % gen_area,
        _block("LifeTime", [_fmt_keyf(0.0, 0.0)]),
        _block("ParticleRate", rate_lines),
        _block("StartVelocity", [_fmt_keyf(0.0, start_vel)]),
        _block("StartVelocityRand", [_fmt_keyv(0.0, *start_vel_rand)]),
        _block("FromEmiterVelocity", [_fmt_keyf(0.0, from_emiter_vel)]),
        _block("Position", [_fmt_keyv(0.0, *pos_xyz)]),
        _block("Direction", [_fmt_keyv(0.0, *direction)]),
    ]
    if gen_area == "box" and span_xyz is not None:
        lines.append(_block("Span", [_fmt_keyv(0.0, *span_xyz)]))
    elif gen_area == "radial" and radius is not None:
        lines.append(_block("Radius", [_fmt_keyf(0.0, radius)]))
    lines.extend([
        'AlphaFadeIn("worst", 0.4, 0.2)',
        'AlphaFadeIn("best", 0.4, 0.2)',
        _block("TurnOffDistance", [_fmt_keyf(0.0, turn_off_dist)]),
        "}",
    ])
    return make_record(name, "\n".join(lines) + "\n", tag=0x00)


def build_particle(
    name: str,
    *,
    lifetime: Tuple[float, float],
    color_keys: Sequence[Tuple[float, Tuple[float, float, float], float]],
    size_keys: Sequence[Tuple[float, float, float]],
    material: str,
    gravity: Tuple[float, float] = (0.0, 0.0),
    drag: Tuple[float, float] = (14.0, 18.0),
    wind: Tuple[float, float] = (0.0, 0.0),
    align: Optional[str] = "always",
    rotation: Optional[Tuple[float, float]] = None,
    aspect_ratio: Optional[Tuple[float, float]] = None,
    tex_multi_rect: Optional[Tuple[int, int, int]] = None,
    tex_play_mode: Optional[Tuple[str, float]] = None,
    tex_start_mode: Optional[str] = None,
) -> FxRecord:
    """Build a ParticleDef with absolute-second Color/Size keyframes."""
    lt_lines = (
        [_fmt_keyf(0.0, lifetime[0])]
        if lifetime[0] == lifetime[1]
        else [_fmt_randf(0.0, lifetime[0], lifetime[1])]
    )
    grav_lines = (
        [_fmt_keyf(0.0, gravity[0])]
        if gravity[0] == gravity[1]
        else [_fmt_randf(0.0, gravity[0], gravity[1])]
    )
    drag_lines = (
        [_fmt_keyf(0.0, drag[0])]
        if drag[0] == drag[1]
        else [_fmt_randf(0.0, drag[0], drag[1])]
    )
    wind_lines = (
        [_fmt_keyf(0.0, wind[0])]
        if wind[0] == wind[1]
        else [_fmt_randf(0.0, wind[0], wind[1])]
    )
    color_lines = [
        _fmt_keyv4(t, rgb[0], rgb[1], rgb[2], alpha)
        for t, rgb, alpha in color_keys
    ]
    size_lines = [
        _fmt_keyf(t, lo) if lo == hi else _fmt_randf(t, lo, hi)
        for t, lo, hi in size_keys
    ]

    lines = [
        "ParticleDef()",
        "{",
        "Meter()",
        _block("LifeTime", lt_lines),
        _block("GravityMul", grav_lines),
        _block("Drag", drag_lines),
        _block("WindInfluence", wind_lines),
        _block("Color", color_lines),
        _block("Size", size_lines),
    ]
    if align is not None:
        lines.append('Align("%s")' % align)
    if rotation is not None:
        lines.append(_block("Rotation", [_fmt_randf(0.0, rotation[0], rotation[1])]))
    if aspect_ratio is not None:
        if aspect_ratio[0] == aspect_ratio[1]:
            lines.append(_block("AspectRatio", [_fmt_keyf(0.0, aspect_ratio[0])]))
        else:
            lines.append(_block("AspectRatio", [_fmt_randf(0.0, aspect_ratio[0], aspect_ratio[1])]))
    lines.append('Material("%s", "%s")' % (material, material))
    if tex_multi_rect is not None:
        lines.append("TexMultiRect(%d, %d, %d)" % tex_multi_rect)
    if tex_play_mode is not None:
        lines.append('TexPlayMode("%s", %.6f)' % tex_play_mode)
    if tex_start_mode is not None:
        lines.append('TexStartMode("%s")' % tex_start_mode)
    lines.append("}")
    return make_record(name, "\n".join(lines) + "\n", tag=0x02)


def build_standard_plane(
    name: str,
    *,
    material: str,
    lifetime: float,
    scale_keys: Sequence[Tuple[float, float, float, float]],
    rot_keys: Sequence[Tuple[float, float, float, float]],
    pos_keys: Sequence[Tuple[float, float, float, float]],
    color_keys: Sequence[Tuple[float, Tuple[float, float, float], float]],
    orientation: str = "arbitrary",
) -> FxRecord:
    """Build a 3D world-oriented StandardDef (tag 0x01) quad lying in the sword cut plane.

    Verified from engine_x64_rwdi.dll!CFXStandard::Update (0x18021e327 -> 0x18066f7b0):
      - Orientation("arbitrary") renders a double-sided 3D quad transformed by ParentFX * R_x(rx) * R_y(ry) * R_z(rz).
      - When ParentFX +Y == aim_forward, +X == right, +Z == up, the quad's local XY plane IS the horizontal 3D cut plane.
    """
    lines = [
        "StandardDef()",
        "{",
        "Meter()",
        _block("LifeTime", [_fmt_keyf(0.0, lifetime)]),
        'Material("%s")' % material,
        _block("LocalScale", [_fmt_keyv(t, sx, sy, sz) for t, sx, sy, sz in scale_keys]),
        _block("LocalRotation", [_fmt_keyv(t, rx, ry, rz) for t, rx, ry, rz in rot_keys]),
        _block("LocalPosition", [_fmt_keyv(t, px, py, pz) for t, px, py, pz in pos_keys]),
        _block("Color", [_fmt_keyv4(t, rgb[0], rgb[1], rgb[2], a) for t, rgb, a in color_keys]),
        'Orientation("%s")' % orientation,
        "}",
    ]
    return make_record(name, "\n".join(lines) + "\n", tag=0x01)


def build_standard_wrapper_particle(
    name: str,
    *,
    standard_name: str,
    lifetime: float,
) -> FxRecord:
    """Build a vanilla-pattern ParticleDef wrapper (matching hunter_gp_stamp_particle) that spawns a StandardDef."""
    lines = [
        "ParticleDef()",
        "{",
        "Meter()",
        _block("LifeTime", [_fmt_keyf(0.0, lifetime)]),
        _block("GravityMul", [_fmt_keyf(0.0, 0.0)]),
        _block("Drag", [_fmt_keyf(0.0, 0.0)]),
        _block("WindInfluence", [_fmt_keyf(0.0, 0.0)]),
        _block("SpawnDelay", [_fmt_keyf(0.0, 0.0)]),
        'Standard("%s.fx")' % standard_name,
        "}",
    ]
    return make_record(name, "\n".join(lines) + "\n", tag=0x02)


def build_light(
    name: str,
    *,
    radius: float,
    rgb: Tuple[float, float, float],
    intensity_flicker: Sequence[Tuple[float, float, float]],
    lifetime: float = 0.0,
    loop: bool = True,
    turn_off_dist: float = 49.0,
) -> FxRecord:
    """Build a dynamic point LightDef (looping aura light or one-shot flash light)."""
    kf_lines = [
        _fmt_keyf(t, lo) if lo == hi else _fmt_randf(t, lo, hi)
        for t, lo, hi in intensity_flicker
    ]
    int_lines = (['mode("loop")'] + kf_lines) if loop else kf_lines
    lines = [
        "LightDef()",
        "{",
        "Meter()",
        _block("LifeTime", [_fmt_keyf(0.0, lifetime)]),
        _block("Position", [_fmt_keyv(0.0, 0.0, 0.0, 0.0)]),
        _block("Scale", [_fmt_keyv(0.0, radius, radius, radius)]),
        _block("Colour", [_fmt_keyv(0.0, rgb[0], rgb[1], rgb[2])]),
        _block("Intensity", int_lines),
        _block("TurnOffDistance", [_fmt_keyf(0.0, turn_off_dist)]),
        "}",
    ]
    return make_record(name, "\n".join(lines) + "\n", tag=0x09)


def build_camerashake(
    name: str,
    *,
    lifetime: float = 0.24,
    radius: float = 6.0,
    amplitude: Tuple[float, float, float] = (0.42, 0.32, 0.35),
    frequency: Tuple[float, float, float] = (58.0, 58.0, 58.0),
) -> FxRecord:
    """Build a CameraShakeDef (tag 0x0B) for punchy melee/iai release feedback."""
    lines = [
        "CameraShakeDef()",
        "{",
        _block("LifeTime", [_fmt_keyf(0.0, lifetime)]),
        _block("Radius", [_fmt_keyf(0.0, radius)]),
        _block("Amplitude", [_fmt_keyv(0.0, *amplitude)]),
        _block("Frequency", [_fmt_keyv(0.0, *frequency)]),
        "}",
    ]
    return make_record(name, "\n".join(lines) + "\n", tag=0x0B)


def build_sequence(
    name: str,
    spawns: Sequence[Dict[str, object]],
    *,
    pos_xyz: Optional[Tuple[float, float, float]] = None,
    lifetime: float = 0.0,
    repeat: int = 1,
    turn_off_dist: float = 49.0,
) -> FxRecord:
    """Build a SequenceDef matching vanilla weapon FX positioning (Sequence Position + Spawn Position)."""
    lines = [
        "SequenceDef()",
        "{",
        "Meter()",
        _block("LifeTime", [_fmt_keyf(0.0, lifetime)]),
    ]
    if pos_xyz is not None:
        lines.append(_block("Position", [_fmt_keyv(0.0, *pos_xyz)]))
    lines.extend([
        _block("Color", [_fmt_keyv4(0.0, 1.0, 1.0, 1.0, 1.0)]),
        "Repeat(%d)" % repeat,
        _block("TurnOffDistance", [_fmt_keyf(0.0, turn_off_dist)]),
    ])
    for sp in spawns:
        delay = float(sp.get("delay", 0.0))
        lines.append("Delay(%.6f)" % delay)
        lines.append("Spawn()")
        lines.append("{")
        if "pos" in sp and sp["pos"] is not None:
            px, py, pz = sp["pos"]  # type: ignore[misc]
            lines.append(_block("Position", [_fmt_keyv(0.0, px, py, pz)]))
        if "scale" in sp and sp["scale"] is not None:
            sx, sy, sz = sp["scale"]  # type: ignore[misc]
            lines.append(_block("Scale", [_fmt_keyv(0.0, sx, sy, sz)]))
        kind = sp["kind"]
        if kind == "emiter":
            lines.append('ParticleEmiter("%s.fx", "%s.fx")' % (sp["emiter"], sp["particle"]))
        elif kind == "light":
            lines.append('Light("%s.fx")' % sp["light"])
        elif kind == "standard":
            lines.append('Standard("%s.fx")' % sp["standard"])
        elif kind == "sequence":
            lines.append('Sequence("%s.fx")' % sp["sequence"])
        elif kind == "camerashake":
            lines.append('CameraShake("%s.fx")' % sp["camerashake"])
        else:
            raise ValueError("unknown spawn kind %r" % (kind,))
        lines.append("}")
    lines.append("}")
    return make_record(name, "\n".join(lines) + "\n", tag=0x06)


# ---------------------------------------------------------------------------
# Stage 3: Authentic MGRR Assets + Day/Night Exposure Control + Crescent Wave
# ---------------------------------------------------------------------------

def generate_all_blade_fx() -> List[FxRecord]:
    """Generate all Stage 3 custom FX records using authentic MGRR textures."""
    recs: List[FxRecord] = []

    # -- HF Blade (pl1012) high-saturation cold electric blue palette --
    # Low-white / high-chroma so nighttime HDR bloom stays vivid electric blue, NOT white!
    hf_tip_white = hex_rgb("#E8FCFF")
    hf_core_ice = hex_rgb("#B8F8FF")
    hf_cyan = hex_rgb("#54ECFF")
    hf_elec_blue = hex_rgb("#2498FF")
    hf_wave_blue = hex_rgb("#1B78F0")
    hf_cobalt = hex_rgb("#1248B8")
    hf_deep = hex_rgb("#0A2E80")
    hf_tail = hex_rgb("#061C58")

    # -- HF Murasama (pl3005) deep blood-crimson + molten-orange + Sam charred ink --
    mu_tip_gold = hex_rgb("#FFE698")
    mu_flash_orange = hex_rgb("#FF9C38")
    mu_molten = hex_rgb("#FF5010")
    mu_wave_orange = hex_rgb("#FF4A0C")
    mu_crimson = hex_rgb("#D81204")
    mu_blood = hex_rgb("#8A0602")
    mu_dark_crimson = hex_rgb("#3A0201")
    mu_char_ink = hex_rgb("#160201")
    mu_char_ink_mid = hex_rgb("#240302")
    mu_light_rgb = hex_rgb("#E03210")

    white = (1.0, 1.0, 1.0)

    # =======================================================================
    # 1. HF BLADE NORMAL: mgr_hf_blade_trail_sequence
    #    Base SequenceDef Position=(0, 0.72, 0)
    #      * Core brushed ribbon : MGRR 006_9 (mgr_fx_hf_slash.mat), box along blade Y=0.70..0.94m
    #      * Hair-thin razor tip : flare_di_particleadd.mat at Y=1.02m (brief, alpha=0.45)
    #      * Expanding crescent  : MGRR 007_16+17 (mgr_fx_crescent_wave.mat), 0.40->0.80m seamless!
    #      * Branching lightning : MGRR 011_0..3 (mgr_fx_hf_lightning.mat, 2x2)
    #      * Needle-spark burst  : MGRR 057 (mgr_fx_needle_sparks.mat, 2x2)
    #      * Air refraction wake : venthotairstrong.mat
    # =======================================================================
    recs.append(build_emiter(
        "mgr_hf_blade_ribbon_emiter",
        density=210.0,
        gen_area="box",
        span_xyz=(0.012, 0.240, 0.012),
        start_vel=0.55,
        start_vel_rand=(0.06, 0.12, 0.06),
        from_emiter_vel=(0.32, 0.44),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_ribbon_particle",
        lifetime=(0.180, 0.200),
        drag=(14.0, 18.0),
        color_keys=[
            (0.000, hf_core_ice, 0.000),
            (0.012, hf_cyan, 0.340),
            (0.060, hf_elec_blue, 0.300),
            (0.130, hf_cobalt, 0.180),
            (0.200, hf_deep, 0.000),
        ],
        size_keys=[
            (0.000, 0.340, 0.380),
            (0.060, 0.280, 0.320),
            (0.140, 0.140, 0.180),
            (0.200, 0.030, 0.045),
        ],
        align="always",
        aspect_ratio=(0.300, 0.380),
        material="mgr_fx_hf_slash.mat",
    ))

    recs.append(build_emiter(
        "mgr_hf_blade_tip_emiter",
        density=220.0,
        gen_area="point",
        start_vel=0.65,
        start_vel_rand=(0.04, 0.06, 0.04),
        from_emiter_vel=(0.38, 0.48),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_tip_particle",
        lifetime=(0.085, 0.085),
        drag=(18.0, 22.0),
        color_keys=[
            (0.000, hf_tip_white, 0.000),
            (0.008, hf_tip_white, 0.450),
            (0.040, hf_cyan, 0.300),
            (0.085, hf_cobalt, 0.000),
        ],
        size_keys=[
            (0.000, 0.240, 0.280),
            (0.045, 0.140, 0.170),
            (0.085, 0.020, 0.030),
        ],
        align="always",
        aspect_ratio=(0.065, 0.085),
        material="flare_di_particleadd.mat",
    ))

    # MGRR 007_16+17 expanding crescent slash wave (expands seamlessly ~0.70m past tip!)
    recs.append(build_emiter(
        "mgr_hf_blade_wave_emiter",
        density=62.0,
        gen_area="point",
        start_vel=2.10,
        start_vel_rand=(0.14, 0.30, 0.14),
        from_emiter_vel=(0.40, 0.56),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_wave_particle",
        lifetime=(0.240, 0.270),
        drag=(7.0, 9.0),
        color_keys=[
            (0.000, hf_core_ice, 0.000),
            (0.018, hf_cyan, 0.360),
            (0.095, hf_wave_blue, 0.300),
            (0.185, hf_cobalt, 0.150),
            (0.270, hf_tail, 0.000),
        ],
        size_keys=[
            (0.000, 0.380, 0.440),
            (0.065, 0.620, 0.720),
            (0.170, 0.720, 0.820),
            (0.270, 0.480, 0.560),
        ],
        align="always",
        aspect_ratio=(0.680, 0.820),
        material="mgr_fx_crescent_wave.mat",
    ))

    # MGRR 011_0..3 crisp branching lightning bolts
    recs.append(build_emiter(
        "mgr_hf_blade_arc_emiter",
        density=60.0,
        gen_area="box",
        span_xyz=(0.020, 0.320, 0.020),
        start_vel=1.90,
        start_vel_rand=(0.45, 0.65, 0.45),
        from_emiter_vel=(0.26, 0.44),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_arc_particle",
        lifetime=(0.140, 0.220),
        drag=(5.5, 7.5),
        color_keys=[
            (0.000, hf_tip_white, 0.000),
            (0.014, hf_core_ice, 0.720),
            (0.080, hf_cyan, 0.580),
            (0.155, hf_elec_blue, 0.260),
            (0.220, hf_tail, 0.000),
        ],
        size_keys=[
            (0.000, 0.260, 0.380),
            (0.110, 0.320, 0.440),
            (0.220, 0.160, 0.240),
        ],
        align="always",
        aspect_ratio=(0.750, 0.950),
        material="mgr_fx_hf_lightning.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
    ))

    # MGRR 057 multi-needle spark clusters
    recs.append(build_emiter(
        "mgr_hf_blade_sparks_emiter",
        density=46.0,
        gen_area="box",
        span_xyz=(0.020, 0.260, 0.020),
        start_vel=2.40,
        start_vel_rand=(0.90, 0.90, 0.90),
        from_emiter_vel=(0.24, 0.46),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_sparks_particle",
        lifetime=(0.140, 0.220),
        gravity=(0.08, 0.14),
        drag=(4.0, 5.8),
        color_keys=[
            (0.000, hf_cyan, 0.420),
            (0.070, hf_elec_blue, 0.320),
            (0.160, hf_cobalt, 0.140),
            (0.220, hf_tail, 0.000),
        ],
        size_keys=[
            (0.000, 0.095, 0.145),
            (0.110, 0.110, 0.160),
            (0.220, 0.050, 0.090),
        ],
        align="always",
        aspect_ratio=(0.600, 0.850),
        material="mgr_fx_needle_sparks.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
    ))

    recs.append(build_emiter(
        "mgr_hf_blade_refract_emiter",
        density=115.0,
        gen_area="point",
        start_vel=1.80,
        start_vel_rand=(0.14, 0.22, 0.14),
        from_emiter_vel=(0.32, 0.48),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_refract_particle",
        lifetime=(0.280, 0.280),
        drag=(6.5, 8.5),
        color_keys=[
            (0.000, white, 0.000),
            (0.025, white, 0.155),
            (0.175, white, 0.105),
            (0.280, white, 0.000),
        ],
        size_keys=[
            (0.000, 0.240, 0.280),
            (0.280, 0.340, 0.400),
        ],
        align="always",
        aspect_ratio=(0.450, 0.580),
        material="venthotairstrong.mat",
    ))

    # Stage 4: Tight-fit blade-hugging idle arcs with DL1 _sun day/night balance!
    # HF Blade metal blade Y in [0.18, 1.00]m, center Y=0.59m => local offset -0.130m.
    # Zero world-space/ParticleDensity emitters in trail_sequence => ZERO idle/walk fire-drift!
    hf_idle_arc_rates = [
        (0.000, 3.0), (0.520, 3.0),
        (0.560, 9.2), (0.800, 9.2), (0.850, 2.8),
        (1.920, 2.8),
        (1.960, 10.5), (2.240, 10.5), (2.290, 3.0),
        (3.460, 3.0),
        (3.500, 8.2), (3.680, 8.2), (3.730, 2.6),
        (4.800, 2.6),
        (4.840, 9.8), (5.120, 9.8), (5.170, 3.0),
        (6.000, 3.0),
    ]
    hf_idle_spark_rates = [
        (0.000, 0.8), (0.540, 0.8),
        (0.580, 7.5), (0.760, 7.5), (0.810, 0.6),
        (1.940, 0.6),
        (1.980, 8.5), (2.200, 8.5), (2.250, 0.8),
        (3.480, 0.8),
        (3.520, 6.5), (3.650, 6.5), (3.700, 0.6),
        (4.820, 0.6),
        (4.860, 8.0), (5.080, 8.0), (5.130, 0.8),
        (6.000, 0.8),
    ]
    recs.append(build_continuous_emiter(
        "mgr_hf_blade_idle_arc_emiter",
        rate_keys=hf_idle_arc_rates,
        space="local",
        gen_area="box",
        span_xyz=(0.004, 0.220, 0.004),
        start_vel=0.08,
        start_vel_rand=(0.002, 0.012, 0.002),
        from_emiter_vel=0.0,
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_idle_arc_particle",
        lifetime=(0.130, 0.200),
        drag=(18.0, 22.0),
        color_keys=[
            (0.000, hf_core_ice, 0.000),
            (0.020, hf_cyan, 0.220),
            (0.110, hf_elec_blue, 0.145),
            (0.200, hf_cobalt, 0.000),
        ],
        size_keys=[
            (0.000, 0.340, 0.450),
            (0.200, 0.350, 0.460),
        ],
        align="always",
        aspect_ratio=(0.105, 0.150),
        material="mgr_fx_idle_arc.mat",
        tex_multi_rect=(8, 2, 16),
        tex_play_mode=("forward_loop", 30.0),
        tex_start_mode="random",
    ))
    # Sun-compensated daytime boost layer (electric_bolt_sun.mat template 0xd4f3ddec)
    recs.append(build_continuous_emiter(
        "mgr_hf_blade_idle_arc_sun_emiter",
        rate_keys=hf_idle_arc_rates,
        space="local",
        gen_area="box",
        span_xyz=(0.004, 0.220, 0.004),
        start_vel=0.08,
        start_vel_rand=(0.002, 0.012, 0.002),
        from_emiter_vel=0.0,
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_idle_arc_sun_particle",
        lifetime=(0.130, 0.200),
        drag=(18.0, 22.0),
        color_keys=[
            (0.000, hf_cyan, 0.000),
            (0.020, hf_elec_blue, 0.720),
            (0.110, hf_cobalt, 0.480),
            (0.200, hf_deep, 0.000),
        ],
        size_keys=[
            (0.000, 0.340, 0.450),
            (0.200, 0.350, 0.460),
        ],
        align="always",
        aspect_ratio=(0.110, 0.158),
        material="mgr_fx_idle_arc_sun.mat",
        tex_multi_rect=(8, 2, 16),
        tex_play_mode=("forward_loop", 30.0),
        tex_start_mode="random",
    ))
    recs.append(build_continuous_emiter(
        "mgr_hf_blade_idle_spark_emiter",
        rate_keys=hf_idle_spark_rates,
        space="local",
        gen_area="box",
        span_xyz=(0.008, 0.340, 0.008),
        start_vel=0.02,
        start_vel_rand=(0.012, 0.015, 0.012),
        from_emiter_vel=0.0,
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_idle_spark_particle",
        lifetime=(0.055, 0.090),
        drag=(16.0, 20.0),
        color_keys=[
            (0.000, hf_tip_white, 0.000),
            (0.012, hf_cyan, 0.680),
            (0.055, hf_elec_blue, 0.340),
            (0.090, hf_deep, 0.000),
        ],
        size_keys=[
            (0.000, 0.055, 0.090),
            (0.090, 0.065, 0.100),
        ],
        align=None,
        rotation=(-180.0, 180.0),
        material="mgr_fx_hf_lightning_sun.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
        tex_start_mode="random",
    ))

    # Held-state Trick("Hold") sequence: ONLY tight local-space idle arcs (ZERO idle trail drift!)
    recs.append(build_sequence(
        "mgr_hf_blade_trail_sequence",
        pos_xyz=(0.0, 0.720, 0.0),
        spawns=[
            {"kind": "emiter", "pos": (0.0, -0.130, 0.0), "emiter": "mgr_hf_blade_idle_arc_emiter", "particle": "mgr_hf_blade_idle_arc_particle"},
            {"kind": "emiter", "pos": (0.0, -0.130, 0.0), "emiter": "mgr_hf_blade_idle_arc_sun_emiter", "particle": "mgr_hf_blade_idle_arc_sun_particle"},
            {"kind": "emiter", "pos": (0.0, -0.130, 0.0), "emiter": "mgr_hf_blade_idle_spark_emiter", "particle": "mgr_hf_blade_idle_spark_particle"},
        ],
    ))

    # Stage 9 Animation-Event Swing FX: Direct SequenceDef->Standard("...") cut-plane lock + zero crosshair glare!
    # A. Sleek, razor-thin blade-edge 3D afterglow ribbon on r_handholder (distal-biased, non-obtrusive day & night)
    hf_body_indigo = hex_rgb("#0A3E96")
    hf_body_dark = hex_rgb("#062666")
    recs.append(build_emiter(
        "mgr_hf_blade_sw_ribbon_emiter",
        density=280.0,
        lifetime=0.14,
        gen_area="box",
        span_xyz=(0.004, 0.340, 0.004),
        start_vel=0.06,
        start_vel_rand=(0.01, 0.02, 0.01),
        from_emiter_vel=(0.04, 0.08),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_sw_ribbon_particle",
        lifetime=(0.140, 0.175),
        drag=(22.0, 28.0),
        color_keys=[
            (0.000, hf_core_ice, 0.000),
            (0.010, hf_cyan, 0.360),
            (0.070, hf_elec_blue, 0.260),
            (0.130, hf_cobalt, 0.110),
            (0.175, hf_deep, 0.000),
        ],
        size_keys=[
            (0.000, 0.220, 0.270),
            (0.065, 0.190, 0.240),
            (0.130, 0.100, 0.140),
            (0.175, 0.025, 0.040),
        ],
        align="always",
        aspect_ratio=(0.560, 0.700),
        material="mgr_fx_hf_slash.mat",
    ))
    recs.append(build_emiter(
        "mgr_hf_blade_sw_tip_emiter",
        density=220.0,
        lifetime=0.14,
        gen_area="point",
        start_vel=0.08,
        start_vel_rand=(0.01, 0.02, 0.01),
        from_emiter_vel=(0.05, 0.10),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_emiter(
        "mgr_hf_blade_sw_arc_emiter",
        density=18.0,
        lifetime=0.13,
        gen_area="box",
        span_xyz=(0.010, 0.180, 0.010),
        start_vel=0.28,
        start_vel_rand=(0.12, 0.18, 0.12),
        from_emiter_vel=(0.05, 0.10),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_sw_arc_particle",
        lifetime=(0.080, 0.125),
        drag=(12.0, 16.0),
        color_keys=[
            (0.000, hf_cyan, 0.000),
            (0.010, hf_cyan, 0.420),
            (0.065, hf_elec_blue, 0.240),
            (0.125, hf_deep, 0.000),
        ],
        size_keys=[
            (0.000, 0.110, 0.160),
            (0.065, 0.125, 0.175),
            (0.125, 0.060, 0.095),
        ],
        align="always",
        aspect_ratio=(0.340, 0.460),
        material="mgr_fx_hf_lightning_sun.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
        tex_start_mode="random",
    ))
    recs.append(build_emiter(
        "mgr_hf_blade_sw_sparks_emiter",
        density=16.0,
        lifetime=0.13,
        gen_area="box",
        span_xyz=(0.010, 0.180, 0.010),
        start_vel=1.35,
        start_vel_rand=(0.45, 0.45, 0.45),
        from_emiter_vel=(0.10, 0.20),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_sequence(
        "mgr_hf_blade_swing_blade_sequence",
        pos_xyz=(0.0, 0.760, 0.0),
        lifetime=0.18,
        repeat=0,
        spawns=[
            {"kind": "emiter", "pos": (0.0, 0.080, 0.0), "emiter": "mgr_hf_blade_sw_ribbon_emiter", "particle": "mgr_hf_blade_sw_ribbon_particle"},
            {"kind": "emiter", "pos": (0.0, 0.290, 0.0), "emiter": "mgr_hf_blade_sw_tip_emiter", "particle": "mgr_hf_blade_tip_particle"},
            {"kind": "emiter", "pos": (0.0, 0.240, 0.0), "emiter": "mgr_hf_blade_sw_arc_emiter", "particle": "mgr_hf_blade_sw_arc_particle"},
            {"kind": "emiter", "pos": (0.0, 0.260, 0.0), "emiter": "mgr_hf_blade_sw_sparks_emiter", "particle": "mgr_hf_blade_sparks_particle"},
        ],
    ))

    # B. STAGE 9: DIRECT SequenceDef -> Standard("..._standard.fx") 3D KATANA-PLANE CRESCENT
    #    Proven in engine_x64_rwdi.dll (0x1801db1e3 + 0x1801db7a7): direct Standard() child inherits r_handholder
    #    m_Attach=1 + full 3x4 basis (X_fx=+Z_edge, Y_fx=+X_normal, Z_fx=-Y_tip) with ZERO Space("world") particle
    #    rotation loss, ZERO (0,0,1) compass twist, and crisp 90ms razor lifetime so it never blocks the crosshair!
    recs.append(build_onetime_emiter(
        "mgr_hf_blade_cres_sparks_emiter",
        num_particles=2,
        space="world",
        gen_area="box",
        span_xyz=(0.24, 0.04, 0.22),
        start_vel=1.20,
        start_vel_rand=(0.45, 0.15, 0.45),
        direction=(-1.0, 0.0, 0.0),
    ))
    recs.append(build_onetime_emiter(
        "mgr_hf_blade_cres_bolt_emiter",
        num_particles=1,
        space="world",
        gen_area="box",
        span_xyz=(0.24, 0.04, 0.22),
        start_vel=0.45,
        start_vel_rand=(0.20, 0.10, 0.20),
        direction=(-1.0, 0.0, 0.0),
    ))
    hf_3d_scale_keys = [
        (0.000, 1.080, 1.080, 1.000),
        (0.030, 1.320, 1.320, 1.000),
        (0.090, 1.400, 1.400, 1.000),
    ]
    hf_3d_pos_keys = [
        (0.000, 0.000, 0.000, 0.000),
        (0.090, -0.090, 0.000, -0.060),
    ]
    def _hf_plane_rot(bevel_deg: float):
        return [
            (0.000, 90.0, bevel_deg, 156.0),
            (0.035, 90.0, bevel_deg, 165.0),
            (0.090, 90.0, bevel_deg, 173.0),
        ]
    for dir_tag in ("rl", "lr", "ud"):
        recs.append(build_standard_plane(
            f"mgr_hf_blade_cres_{dir_tag}_body_standard",
            material="mgr_fx_crescent_body.mat",
            lifetime=0.090,
            scale_keys=hf_3d_scale_keys,
            rot_keys=_hf_plane_rot(3.5),
            pos_keys=hf_3d_pos_keys,
            color_keys=[
                (0.000, hf_body_indigo, 0.000),
                (0.010, hf_body_indigo, 0.300),
                (0.055, hf_body_dark, 0.200),
                (0.090, hf_body_dark, 0.000),
            ],
        ))
        recs.append(build_standard_plane(
            f"mgr_hf_blade_cres_{dir_tag}_sun_standard",
            material="mgr_fx_crescent_sun.mat",
            lifetime=0.090,
            scale_keys=hf_3d_scale_keys,
            rot_keys=_hf_plane_rot(0.0),
            pos_keys=hf_3d_pos_keys,
            color_keys=[
                (0.000, hf_cyan, 0.000),
                (0.010, hf_cyan, 0.420),
                (0.055, hf_elec_blue, 0.260),
                (0.090, hf_cobalt, 0.000),
            ],
        ))
        recs.append(build_standard_plane(
            f"mgr_hf_blade_cres_{dir_tag}_glow_standard",
            material="mgr_fx_crescent_wave.mat",
            lifetime=0.085,
            scale_keys=hf_3d_scale_keys,
            rot_keys=_hf_plane_rot(-3.5),
            pos_keys=hf_3d_pos_keys,
            color_keys=[
                (0.000, hf_core_ice, 0.000),
                (0.010, hf_cyan, 0.220),
                (0.050, hf_wave_blue, 0.140),
                (0.085, hf_tail, 0.000),
            ],
        ))
        recs.append(build_sequence(
            f"mgr_hf_blade_swing_{dir_tag}_arc_sequence",
            pos_xyz=(0.0, 0.0, 0.0),
            lifetime=0.12,
            repeat=0,
            spawns=[
                {"kind": "standard", "standard": f"mgr_hf_blade_cres_{dir_tag}_body_standard"},
                {"kind": "standard", "standard": f"mgr_hf_blade_cres_{dir_tag}_sun_standard"},
                {"kind": "standard", "standard": f"mgr_hf_blade_cres_{dir_tag}_glow_standard"},
                {"kind": "emiter", "pos": (-0.180, 0.000, -0.350), "emiter": "mgr_hf_blade_cres_bolt_emiter", "particle": "mgr_hf_blade_sw_arc_particle"},
                {"kind": "emiter", "pos": (-0.180, 0.000, -0.350), "emiter": "mgr_hf_blade_cres_sparks_emiter", "particle": "mgr_hf_blade_sparks_particle"},
            ],
        ))

    # =======================================================================
    # 2. HF BLADE HEAVY (reserved / backwards-compatible sequence)
    # =======================================================================
    recs.append(build_emiter(
        "mgr_hf_blade_heavy_ribbon_emiter",
        density=260.0,
        gen_area="box",
        span_xyz=(0.014, 0.260, 0.014),
        start_vel=0.70,
        start_vel_rand=(0.08, 0.14, 0.08),
        from_emiter_vel=(0.35, 0.48),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_heavy_ribbon_particle",
        lifetime=(0.220, 0.240),
        drag=(13.0, 17.0),
        color_keys=[
            (0.000, hf_tip_white, 0.000),
            (0.014, hf_cyan, 0.400),
            (0.075, hf_elec_blue, 0.340),
            (0.160, hf_cobalt, 0.200),
            (0.240, hf_deep, 0.000),
        ],
        size_keys=[
            (0.000, 0.400, 0.450),
            (0.075, 0.330, 0.380),
            (0.170, 0.170, 0.210),
            (0.240, 0.035, 0.050),
        ],
        align="always",
        aspect_ratio=(0.320, 0.400),
        material="mgr_fx_hf_slash.mat",
    ))

    recs.append(build_emiter(
        "mgr_hf_blade_heavy_tip_emiter",
        density=260.0,
        gen_area="point",
        start_vel=0.80,
        start_vel_rand=(0.04, 0.06, 0.04),
        from_emiter_vel=(0.42, 0.52),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_heavy_tip_particle",
        lifetime=(0.105, 0.105),
        drag=(17.0, 21.0),
        color_keys=[
            (0.000, hf_tip_white, 0.000),
            (0.010, hf_tip_white, 0.520),
            (0.050, hf_cyan, 0.340),
            (0.105, hf_cobalt, 0.000),
        ],
        size_keys=[
            (0.000, 0.280, 0.320),
            (0.055, 0.170, 0.200),
            (0.105, 0.022, 0.032),
        ],
        align="always",
        aspect_ratio=(0.075, 0.095),
        material="flare_di_particleadd.mat",
    ))

    recs.append(build_emiter(
        "mgr_hf_blade_heavy_wave_emiter",
        density=78.0,
        gen_area="point",
        start_vel=2.60,
        start_vel_rand=(0.18, 0.38, 0.18),
        from_emiter_vel=(0.44, 0.62),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_heavy_wave_particle",
        lifetime=(0.280, 0.320),
        drag=(6.4, 8.2),
        color_keys=[
            (0.000, hf_tip_white, 0.000),
            (0.020, hf_cyan, 0.420),
            (0.115, hf_wave_blue, 0.340),
            (0.220, hf_cobalt, 0.180),
            (0.320, hf_tail, 0.000),
        ],
        size_keys=[
            (0.000, 0.440, 0.520),
            (0.080, 0.720, 0.840),
            (0.205, 0.840, 0.960),
            (0.320, 0.560, 0.660),
        ],
        align="always",
        aspect_ratio=(0.700, 0.860),
        material="mgr_fx_crescent_wave.mat",
    ))

    recs.append(build_emiter(
        "mgr_hf_blade_heavy_arc_emiter",
        density=80.0,
        gen_area="box",
        span_xyz=(0.024, 0.360, 0.024),
        start_vel=2.40,
        start_vel_rand=(0.55, 0.80, 0.55),
        from_emiter_vel=(0.30, 0.50),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_heavy_arc_particle",
        lifetime=(0.160, 0.250),
        drag=(5.0, 6.8),
        color_keys=[
            (0.000, hf_tip_white, 0.000),
            (0.015, hf_core_ice, 0.780),
            (0.095, hf_cyan, 0.640),
            (0.180, hf_elec_blue, 0.300),
            (0.250, hf_tail, 0.000),
        ],
        size_keys=[
            (0.000, 0.300, 0.440),
            (0.130, 0.380, 0.520),
            (0.250, 0.180, 0.280),
        ],
        align="always",
        aspect_ratio=(0.750, 0.950),
        material="mgr_fx_hf_lightning.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
    ))

    recs.append(build_emiter(
        "mgr_hf_blade_heavy_sparks_emiter",
        density=62.0,
        gen_area="box",
        span_xyz=(0.024, 0.300, 0.024),
        start_vel=2.90,
        start_vel_rand=(1.10, 1.10, 1.10),
        from_emiter_vel=(0.28, 0.52),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_heavy_sparks_particle",
        lifetime=(0.200, 0.320),
        gravity=(0.08, 0.16),
        drag=(2.6, 4.0),
        color_keys=[
            (0.000, hf_tip_white, 0.740),
            (0.100, hf_cyan, 0.620),
            (0.220, hf_cobalt, 0.280),
            (0.320, hf_tail, 0.000),
        ],
        size_keys=[
            (0.000, 0.180, 0.280),
            (0.160, 0.240, 0.340),
            (0.320, 0.100, 0.160),
        ],
        align="always",
        aspect_ratio=(0.600, 0.850),
        material="mgr_fx_needle_sparks.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
    ))

    recs.append(build_emiter(
        "mgr_hf_blade_heavy_refract_emiter",
        density=145.0,
        gen_area="point",
        start_vel=2.20,
        start_vel_rand=(0.18, 0.28, 0.18),
        from_emiter_vel=(0.35, 0.52),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_blade_heavy_refract_particle",
        lifetime=(0.330, 0.330),
        drag=(6.0, 7.8),
        color_keys=[
            (0.000, white, 0.000),
            (0.030, white, 0.185),
            (0.210, white, 0.130),
            (0.330, white, 0.000),
        ],
        size_keys=[
            (0.000, 0.280, 0.340),
            (0.330, 0.400, 0.460),
        ],
        align="always",
        aspect_ratio=(0.450, 0.580),
        material="venthotairstrong.mat",
    ))

    recs.append(build_light(
        "mgr_hf_blade_heavy_light",
        radius=1.80,
        rgb=hf_cyan,
        intensity_flicker=[
            (0.000, 0.50, 0.62),
            (0.080, 0.60, 0.72),
            (0.170, 0.48, 0.58),
            (0.250, 0.54, 0.66),
        ],
    ))

    recs.append(build_sequence(
        "mgr_hf_blade_heavy_sequence",
        pos_xyz=(0.0, 0.720, 0.0),
        spawns=[
            {"kind": "emiter", "pos": (0.0, 0.100, 0.0), "emiter": "mgr_hf_blade_heavy_ribbon_emiter", "particle": "mgr_hf_blade_heavy_ribbon_particle"},
            {"kind": "emiter", "pos": (0.0, 0.300, 0.0), "emiter": "mgr_hf_blade_heavy_tip_emiter", "particle": "mgr_hf_blade_heavy_tip_particle"},
            {"kind": "emiter", "pos": (0.0, 0.260, 0.0), "emiter": "mgr_hf_blade_heavy_wave_emiter", "particle": "mgr_hf_blade_heavy_wave_particle"},
            {"kind": "emiter", "pos": (0.0, 0.220, 0.0), "emiter": "mgr_hf_blade_heavy_arc_emiter", "particle": "mgr_hf_blade_heavy_arc_particle"},
            {"kind": "emiter", "pos": (0.0, 0.260, 0.0), "emiter": "mgr_hf_blade_heavy_sparks_emiter", "particle": "mgr_hf_blade_heavy_sparks_particle"},
            {"kind": "emiter", "pos": (0.0, 0.160, 0.0), "emiter": "mgr_hf_blade_heavy_refract_emiter", "particle": "mgr_hf_blade_heavy_refract_particle"},
            {"kind": "light", "pos": (0.0, 0.160, 0.0), "light": "mgr_hf_blade_heavy_light"},
        ],
    ))

    # =======================================================================
    # 3. HF MURASAMA NORMAL: mgr_hf_murasama_trail_sequence
    #    Base SequenceDef Position=(0, 0.78, 0) -- NO idle LightDef!
    #      * Charred ink backdrop : MGRR Sam pl1400/196_0+1 (mgr_fx_mura_ink.mat, AlphaBlend 2x2)
    #      * Fiery crimson ribbon : MGRR 006_17+23 (mgr_fx_mura_slash.mat), box along blade
    #      * Razor white-gold tip : flare_di_particleadd.mat at Y=1.12m (brief, alpha=0.45)
    #      * Expanding crescent   : MGRR 007_16+17 (mgr_fx_crescent_wave.mat), 0.42->0.90m!
    #      * Needle-spark burst   : MGRR 057 (mgr_fx_needle_sparks.mat, 2x2)
    #      * Heat refraction wake : venthotairstrong.mat
    # =======================================================================
    recs.append(build_emiter(
        "mgr_hf_murasama_ink_emiter",
        density=115.0,
        gen_area="box",
        span_xyz=(0.015, 0.280, 0.015),
        start_vel=1.35,
        start_vel_rand=(0.16, 0.30, 0.16),
        from_emiter_vel=(0.30, 0.44),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_ink_particle",
        lifetime=(0.150, 0.190),
        drag=(10.0, 13.5),
        color_keys=[
            (0.000, hex_rgb("#6E0704"), 0.000),
            (0.018, hex_rgb("#6E0704"), 0.240),
            (0.105, hex_rgb("#480402"), 0.150),
            (0.190, hex_rgb("#2E0201"), 0.000),
        ],
        size_keys=[
            (0.000, 0.180, 0.240),
            (0.080, 0.200, 0.260),
            (0.190, 0.050, 0.080),
        ],
        align="always",
        aspect_ratio=(0.300, 0.420),
        material="mgr_fx_mura_ink.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
    ))

    recs.append(build_emiter(
        "mgr_hf_murasama_ribbon_emiter",
        density=220.0,
        gen_area="box",
        span_xyz=(0.014, 0.260, 0.014),
        start_vel=0.65,
        start_vel_rand=(0.08, 0.14, 0.08),
        from_emiter_vel=(0.34, 0.46),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_ribbon_particle",
        lifetime=(0.145, 0.185),
        drag=(22.0, 28.0),
        color_keys=[
            (0.000, mu_flash_orange, 0.000),
            (0.010, mu_molten, 0.360),
            (0.070, mu_crimson, 0.280),
            (0.135, mu_blood, 0.140),
            (0.185, mu_dark_crimson, 0.000),
        ],
        size_keys=[
            (0.000, 0.220, 0.275),
            (0.065, 0.195, 0.245),
            (0.135, 0.105, 0.145),
            (0.185, 0.025, 0.040),
        ],
        align="always",
        aspect_ratio=(0.520, 0.660),
        material="mgr_fx_mura_slash.mat",
    ))

    recs.append(build_emiter(
        "mgr_hf_murasama_tip_emiter",
        density=220.0,
        gen_area="point",
        start_vel=0.70,
        start_vel_rand=(0.04, 0.06, 0.04),
        from_emiter_vel=(0.40, 0.50),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_tip_particle",
        lifetime=(0.085, 0.085),
        drag=(18.0, 22.0),
        color_keys=[
            (0.000, mu_tip_gold, 0.000),
            (0.008, mu_tip_gold, 0.450),
            (0.040, mu_molten, 0.320),
            (0.085, mu_blood, 0.000),
        ],
        size_keys=[
            (0.000, 0.250, 0.290),
            (0.045, 0.140, 0.170),
            (0.085, 0.020, 0.030),
        ],
        align="always",
        aspect_ratio=(0.065, 0.085),
        material="flare_di_particleadd.mat",
    ))

    # MGRR 007_16+17 expanding crimson crescent slash wave (~0.75m past 1.24m tip!)
    recs.append(build_emiter(
        "mgr_hf_murasama_wave_emiter",
        density=68.0,
        gen_area="point",
        start_vel=2.30,
        start_vel_rand=(0.16, 0.35, 0.16),
        from_emiter_vel=(0.42, 0.58),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_wave_particle",
        lifetime=(0.260, 0.300),
        drag=(6.8, 8.8),
        color_keys=[
            (0.000, mu_flash_orange, 0.000),
            (0.018, mu_wave_orange, 0.400),
            (0.100, mu_crimson, 0.360),
            (0.205, mu_blood, 0.180),
            (0.300, mu_dark_crimson, 0.000),
        ],
        size_keys=[
            (0.000, 0.420, 0.480),
            (0.075, 0.680, 0.780),
            (0.190, 0.780, 0.900),
            (0.300, 0.520, 0.620),
        ],
        align="always",
        aspect_ratio=(0.700, 0.850),
        material="mgr_fx_crescent_wave.mat",
    ))

    # MGRR 057 multi-needle golden-orange spark clusters
    recs.append(build_emiter(
        "mgr_hf_murasama_sparks_emiter",
        density=55.0,
        gen_area="box",
        span_xyz=(0.020, 0.280, 0.020),
        start_vel=2.60,
        start_vel_rand=(1.05, 1.05, 1.05),
        from_emiter_vel=(0.28, 0.52),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_sparks_particle",
        lifetime=(0.150, 0.230),
        gravity=(0.14, 0.24),
        drag=(3.8, 5.4),
        color_keys=[
            (0.000, hex_rgb("#FF3A16"), 0.440),
            (0.075, mu_crimson, 0.280),
            (0.165, mu_blood, 0.140),
            (0.230, mu_dark_crimson, 0.000),
        ],
        size_keys=[
            (0.000, 0.100, 0.150),
            (0.115, 0.115, 0.165),
            (0.230, 0.055, 0.095),
        ],
        align="always",
        aspect_ratio=(0.600, 0.850),
        material="mgr_fx_needle_sparks.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
    ))

    recs.append(build_emiter(
        "mgr_hf_murasama_refract_emiter",
        density=120.0,
        gen_area="point",
        start_vel=1.90,
        start_vel_rand=(0.15, 0.24, 0.15),
        from_emiter_vel=(0.34, 0.50),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_refract_particle",
        lifetime=(0.310, 0.310),
        drag=(6.2, 8.2),
        color_keys=[
            (0.000, white, 0.000),
            (0.030, white, 0.165),
            (0.195, white, 0.110),
            (0.310, white, 0.000),
        ],
        size_keys=[
            (0.000, 0.260, 0.310),
            (0.310, 0.360, 0.420),
        ],
        align="always",
        aspect_ratio=(0.450, 0.580),
        material="venthotairstrong.mat",
    ))

    # Keep LightDef record defined for backwards compatibility, NOT spawned on normal idle-held trail!
    recs.append(build_light(
        "mgr_hf_murasama_light",
        radius=2.00,
        rgb=mu_light_rgb,
        intensity_flicker=[
            (0.000, 0.45, 0.55),
            (0.075, 0.52, 0.62),
            (0.160, 0.42, 0.52),
            (0.240, 0.48, 0.58),
        ],
    ))

    # Stage 4: Tight-fit Murasama crimson idle arcs with DL1 _sun day/night balance!
    # Murasama metal blade Y in [0.18, 1.09]m, center Y=0.635m => local offset -0.145m.
    # Zero world-space/ParticleDensity emitters in trail_sequence => ZERO idle red ball or black smoke drift!
    mu_idle_arc_hot = hex_rgb("#FF2810")
    mu_pure_crimson = (1.0, 0.03, 0.01)
    mu_body_crimson = hex_rgb("#880804")
    mu_body_dark = hex_rgb("#4A0302")
    mu_idle_arc_rates = [
        (0.000, 2.8), (0.850, 2.8),
        (0.890, 8.8), (1.140, 8.8), (1.190, 2.6),
        (2.360, 2.6),
        (2.400, 10.0), (2.680, 10.0), (2.730, 2.8),
        (3.860, 2.8),
        (3.900, 7.8), (4.090, 7.8), (4.140, 2.5),
        (5.160, 2.5),
        (5.200, 9.4), (5.480, 9.4), (5.530, 2.8),
        (6.000, 2.8),
    ]
    mu_idle_spark_rates = [
        (0.000, 0.7), (0.870, 0.7),
        (0.910, 7.0), (1.100, 7.0), (1.150, 0.6),
        (2.380, 0.6),
        (2.420, 8.0), (2.640, 8.0), (2.690, 0.7),
        (3.880, 0.7),
        (3.920, 6.0), (4.050, 6.0), (4.100, 0.6),
        (5.180, 0.6),
        (5.220, 7.5), (5.440, 7.5), (5.490, 0.7),
        (6.000, 0.7),
    ]
    recs.append(build_continuous_emiter(
        "mgr_hf_murasama_idle_arc_emiter",
        rate_keys=mu_idle_arc_rates,
        space="local",
        gen_area="box",
        span_xyz=(0.004, 0.260, 0.004),
        start_vel=0.08,
        start_vel_rand=(0.002, 0.012, 0.002),
        from_emiter_vel=0.0,
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_idle_arc_particle",
        lifetime=(0.130, 0.200),
        drag=(18.0, 22.0),
        color_keys=[
            (0.000, mu_molten, 0.000),
            (0.020, mu_idle_arc_hot, 0.310),
            (0.110, mu_crimson, 0.200),
            (0.200, mu_blood, 0.000),
        ],
        size_keys=[
            (0.000, 0.390, 0.510),
            (0.200, 0.400, 0.520),
        ],
        align="always",
        aspect_ratio=(0.105, 0.150),
        material="mgr_fx_idle_arc.mat",
        tex_multi_rect=(8, 2, 16),
        tex_play_mode=("forward_loop", 30.0),
        tex_start_mode="random",
    ))
    # Sun-compensated daytime boost layer: pure saturated crimson (minimal G/B) to avoid pale-pink washout
    recs.append(build_continuous_emiter(
        "mgr_hf_murasama_idle_arc_sun_emiter",
        rate_keys=mu_idle_arc_rates,
        space="local",
        gen_area="box",
        span_xyz=(0.004, 0.260, 0.004),
        start_vel=0.08,
        start_vel_rand=(0.002, 0.012, 0.002),
        from_emiter_vel=0.0,
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_idle_arc_sun_particle",
        lifetime=(0.130, 0.200),
        drag=(18.0, 22.0),
        color_keys=[
            (0.000, mu_pure_crimson, 0.000),
            (0.020, mu_pure_crimson, 0.880),
            (0.110, mu_crimson, 0.620),
            (0.200, mu_blood, 0.000),
        ],
        size_keys=[
            (0.000, 0.390, 0.510),
            (0.200, 0.400, 0.520),
        ],
        align="always",
        aspect_ratio=(0.110, 0.158),
        material="mgr_fx_idle_arc_sun.mat",
        tex_multi_rect=(8, 2, 16),
        tex_play_mode=("forward_loop", 30.0),
        tex_start_mode="random",
    ))
    recs.append(build_continuous_emiter(
        "mgr_hf_murasama_idle_spark_emiter",
        rate_keys=mu_idle_spark_rates,
        space="local",
        gen_area="box",
        span_xyz=(0.008, 0.400, 0.008),
        start_vel=0.02,
        start_vel_rand=(0.012, 0.015, 0.012),
        from_emiter_vel=0.0,
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_idle_spark_particle",
        lifetime=(0.055, 0.090),
        drag=(16.0, 20.0),
        color_keys=[
            (0.000, mu_flash_orange, 0.000),
            (0.012, mu_idle_arc_hot, 0.720),
            (0.055, mu_crimson, 0.360),
            (0.090, mu_dark_crimson, 0.000),
        ],
        size_keys=[
            (0.000, 0.060, 0.095),
            (0.090, 0.070, 0.105),
        ],
        align=None,
        rotation=(-180.0, 180.0),
        material="mgr_fx_hf_lightning_sun.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
        tex_start_mode="random",
    ))

    # Held-state Trick("Hold") sequence: ONLY tight local-space crimson idle arcs (ZERO idle fog/light!)
    recs.append(build_sequence(
        "mgr_hf_murasama_trail_sequence",
        pos_xyz=(0.0, 0.780, 0.0),
        spawns=[
            {"kind": "emiter", "pos": (0.0, -0.145, 0.0), "emiter": "mgr_hf_murasama_idle_arc_emiter", "particle": "mgr_hf_murasama_idle_arc_particle"},
            {"kind": "emiter", "pos": (0.0, -0.145, 0.0), "emiter": "mgr_hf_murasama_idle_arc_sun_emiter", "particle": "mgr_hf_murasama_idle_arc_sun_particle"},
            {"kind": "emiter", "pos": (0.0, -0.145, 0.0), "emiter": "mgr_hf_murasama_idle_spark_emiter", "particle": "mgr_hf_murasama_idle_spark_particle"},
        ],
    ))

    # Stage 9 Animation-Event Swing FX for Murasama: Direct SequenceDef->Standard("...") cut-plane lock + zero glare!
    recs.append(build_emiter(
        "mgr_hf_murasama_sw_ink_emiter",
        density=85.0,
        lifetime=0.14,
        gen_area="box",
        span_xyz=(0.006, 0.340, 0.006),
        start_vel=0.06,
        start_vel_rand=(0.01, 0.02, 0.01),
        from_emiter_vel=(0.04, 0.08),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_emiter(
        "mgr_hf_murasama_sw_ribbon_emiter",
        density=280.0,
        lifetime=0.14,
        gen_area="box",
        span_xyz=(0.004, 0.360, 0.004),
        start_vel=0.06,
        start_vel_rand=(0.01, 0.02, 0.01),
        from_emiter_vel=(0.04, 0.08),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_emiter(
        "mgr_hf_murasama_sw_tip_emiter",
        density=220.0,
        lifetime=0.14,
        gen_area="point",
        start_vel=0.08,
        start_vel_rand=(0.01, 0.02, 0.01),
        from_emiter_vel=(0.05, 0.10),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_emiter(
        "mgr_hf_murasama_sw_arc_emiter",
        density=18.0,
        lifetime=0.13,
        gen_area="box",
        span_xyz=(0.010, 0.180, 0.010),
        start_vel=0.28,
        start_vel_rand=(0.12, 0.18, 0.12),
        from_emiter_vel=(0.05, 0.10),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_sw_arc_particle",
        lifetime=(0.080, 0.125),
        drag=(12.0, 16.0),
        color_keys=[
            (0.000, mu_pure_crimson, 0.000),
            (0.010, mu_idle_arc_hot, 0.440),
            (0.065, mu_crimson, 0.260),
            (0.125, mu_dark_crimson, 0.000),
        ],
        size_keys=[
            (0.000, 0.115, 0.165),
            (0.065, 0.130, 0.180),
            (0.125, 0.060, 0.095),
        ],
        align="always",
        aspect_ratio=(0.350, 0.480),
        material="mgr_fx_hf_lightning_sun.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
        tex_start_mode="random",
    ))
    recs.append(build_emiter(
        "mgr_hf_murasama_sw_sparks_emiter",
        density=16.0,
        lifetime=0.13,
        gen_area="box",
        span_xyz=(0.010, 0.180, 0.010),
        start_vel=1.35,
        start_vel_rand=(0.45, 0.45, 0.45),
        from_emiter_vel=(0.10, 0.20),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_sequence(
        "mgr_hf_murasama_swing_blade_sequence",
        pos_xyz=(0.0, 0.800, 0.0),
        lifetime=0.18,
        repeat=0,
        spawns=[
            {"kind": "emiter", "pos": (0.0, 0.060, 0.0), "emiter": "mgr_hf_murasama_sw_ink_emiter", "particle": "mgr_hf_murasama_ink_particle"},
            {"kind": "emiter", "pos": (0.0, 0.060, 0.0), "emiter": "mgr_hf_murasama_sw_ribbon_emiter", "particle": "mgr_hf_murasama_ribbon_particle"},
            {"kind": "emiter", "pos": (0.0, 0.330, 0.0), "emiter": "mgr_hf_murasama_sw_tip_emiter", "particle": "mgr_hf_murasama_tip_particle"},
            {"kind": "emiter", "pos": (0.0, 0.260, 0.0), "emiter": "mgr_hf_murasama_sw_arc_emiter", "particle": "mgr_hf_murasama_sw_arc_particle"},
            {"kind": "emiter", "pos": (0.0, 0.280, 0.0), "emiter": "mgr_hf_murasama_sw_sparks_emiter", "particle": "mgr_hf_murasama_sparks_particle"},
        ],
    ))

    # STAGE 9: DIRECT SequenceDef -> Standard("..._standard.fx") 3D KATANA-PLANE Murasama crescent
    recs.append(build_onetime_emiter(
        "mgr_hf_murasama_cres_sparks_emiter",
        num_particles=2,
        space="world",
        gen_area="box",
        span_xyz=(0.24, 0.04, 0.22),
        start_vel=1.20,
        start_vel_rand=(0.45, 0.15, 0.45),
        direction=(-1.0, 0.0, 0.0),
    ))
    recs.append(build_onetime_emiter(
        "mgr_hf_murasama_cres_bolt_emiter",
        num_particles=1,
        space="world",
        gen_area="box",
        span_xyz=(0.24, 0.04, 0.22),
        start_vel=0.45,
        start_vel_rand=(0.20, 0.10, 0.20),
        direction=(-1.0, 0.0, 0.0),
    ))
    mu_3d_scale_keys = [
        (0.000, 1.120, 1.120, 1.000),
        (0.030, 1.360, 1.360, 1.000),
        (0.095, 1.440, 1.440, 1.000),
    ]
    mu_3d_pos_keys = [
        (0.000, 0.000, 0.000, 0.000),
        (0.095, -0.095, 0.000, -0.065),
    ]
    def _mura_plane_rot(bevel_deg: float):
        return [
            (0.000, 90.0, bevel_deg, 156.0),
            (0.035, 90.0, bevel_deg, 165.0),
            (0.095, 90.0, bevel_deg, 173.0),
        ]
    for dir_tag in ("rl", "lr", "ud"):
        recs.append(build_standard_plane(
            f"mgr_hf_murasama_cres_{dir_tag}_body_standard",
            material="mgr_fx_crescent_body.mat",
            lifetime=0.095,
            scale_keys=mu_3d_scale_keys,
            rot_keys=_mura_plane_rot(3.5),
            pos_keys=mu_3d_pos_keys,
            color_keys=[
                (0.000, mu_body_crimson, 0.000),
                (0.010, mu_body_crimson, 0.340),
                (0.060, mu_body_dark, 0.220),
                (0.095, mu_body_dark, 0.000),
            ],
        ))
        recs.append(build_standard_plane(
            f"mgr_hf_murasama_cres_{dir_tag}_sun_standard",
            material="mgr_fx_crescent_sun.mat",
            lifetime=0.095,
            scale_keys=mu_3d_scale_keys,
            rot_keys=_mura_plane_rot(0.0),
            pos_keys=mu_3d_pos_keys,
            color_keys=[
                (0.000, mu_pure_crimson, 0.000),
                (0.010, mu_pure_crimson, 0.460),
                (0.060, mu_crimson, 0.280),
                (0.095, mu_blood, 0.000),
            ],
        ))
        recs.append(build_standard_plane(
            f"mgr_hf_murasama_cres_{dir_tag}_glow_standard",
            material="mgr_fx_crescent_wave.mat",
            lifetime=0.088,
            scale_keys=mu_3d_scale_keys,
            rot_keys=_mura_plane_rot(-3.5),
            pos_keys=mu_3d_pos_keys,
            color_keys=[
                (0.000, mu_molten, 0.000),
                (0.010, mu_idle_arc_hot, 0.240),
                (0.055, mu_crimson, 0.150),
                (0.088, mu_dark_crimson, 0.000),
            ],
        ))
        recs.append(build_sequence(
            f"mgr_hf_murasama_swing_{dir_tag}_arc_sequence",
            pos_xyz=(0.0, 0.0, 0.0),
            lifetime=0.12,
            repeat=0,
            spawns=[
                {"kind": "standard", "standard": f"mgr_hf_murasama_cres_{dir_tag}_body_standard"},
                {"kind": "standard", "standard": f"mgr_hf_murasama_cres_{dir_tag}_sun_standard"},
                {"kind": "standard", "standard": f"mgr_hf_murasama_cres_{dir_tag}_glow_standard"},
                {"kind": "emiter", "pos": (-0.180, 0.000, -0.360), "emiter": "mgr_hf_murasama_cres_bolt_emiter", "particle": "mgr_hf_murasama_sw_arc_particle"},
                {"kind": "emiter", "pos": (-0.180, 0.000, -0.360), "emiter": "mgr_hf_murasama_cres_sparks_emiter", "particle": "mgr_hf_murasama_sparks_particle"},
            ],
        ))

    # =======================================================================
    # 3B. HF MURASAMA IAI SLASH (360-DEG RADIAL TORSO AURA + 4-TIER MULTI-ANGLE 3D SLASH WAVES)
    # =======================================================================
    # (1) 360-deg body-surrounding crimson HF aura on pelvis (direction=(1,0,0) == World Up, m_Attach=1):
    #     Verified from engine_x64_rwdi.dll!CFXEmiter GenArea("radial") (0x1801f2250..0x1801f248e):
    #       - Spawns strictly on a hollow 360-deg horizontal ring at r == Radius (center crosshair 100% clear!).
    #       - StartVelocity < 0 + GravityMul(0.0) converges fine crimson HF arcs & motes horizontally inward
    #         around the player's torso with ZERO left-side torch or upward smoke plume!
    recs.append(build_onetime_emiter(
        "mgr_hf_murasama_iai_chg_bolt_emiter",
        num_particles=16,
        space="world",
        gen_area="radial",
        radius=1.16,
        start_vel=-2.55,
        start_vel_rand=(0.14, 0.16, 0.14),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_iai_chg_bolt_particle",
        lifetime=(0.240, 0.340),
        gravity=(0.0, 0.0),
        drag=(1.8, 2.8),
        color_keys=[
            (0.000, mu_pure_crimson, 0.000),
            (0.030, mu_idle_arc_hot, 0.360),
            (0.180, mu_pure_crimson, 0.260),
            (0.340, mu_dark_crimson, 0.000),
        ],
        size_keys=[
            (0.000, 0.085, 0.130),
            (0.150, 0.125, 0.185),
            (0.340, 0.055, 0.090),
        ],
        align="always",
        aspect_ratio=(0.350, 0.520),
        material="mgr_fx_hf_lightning.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
        tex_start_mode="random",
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_iai_chg_ember_particle",
        lifetime=(0.260, 0.380),
        gravity=(0.0, 0.0),
        drag=(1.6, 2.5),
        color_keys=[
            (0.000, mu_pure_crimson, 0.000),
            (0.035, mu_idle_arc_hot, 0.340),
            (0.200, mu_pure_crimson, 0.240),
            (0.380, mu_blood, 0.000),
        ],
        size_keys=[
            (0.000, 0.050, 0.080),
            (0.180, 0.075, 0.115),
            (0.380, 0.030, 0.055),
        ],
        align="always",
        rotation=(0.0, 360.0),
        material="mgr_fx_needle_sparks.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
        tex_start_mode="random",
    ))
    recs.append(build_continuous_emiter(
        "mgr_hf_murasama_iai_chg_loop_arc_emiter",
        rate_keys=[(0.0, 20.0), (0.40, 28.0), (0.80, 20.0)],
        space="world",
        gen_area="radial",
        radius=1.12,
        start_vel=-1.15,
        start_vel_rand=(0.12, 0.16, 0.12),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_continuous_emiter(
        "mgr_hf_murasama_iai_chg_loop_spark_emiter",
        rate_keys=[(0.0, 18.0), (0.40, 26.0), (0.80, 18.0)],
        space="world",
        gen_area="radial",
        radius=1.24,
        start_vel=-1.45,
        start_vel_rand=(0.14, 0.18, 0.14),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_light(
        "mgr_hf_murasama_iai_chg_light",
        radius=4.2,
        rgb=mu_pure_crimson,
        intensity_flicker=[
            (0.000, 1.50, 1.90),
            (0.220, 2.15, 2.60),
            (0.450, 1.50, 1.90),
        ],
    ))
    recs.append(build_light(
        "mgr_hf_murasama_iai_chg_pulse_light",
        radius=4.8,
        rgb=mu_pure_crimson,
        lifetime=0.18,
        loop=False,
        intensity_flicker=[
            (0.000, 2.65, 3.05),
            (0.060, 1.65, 1.95),
            (0.180, 0.00, 0.00),
        ],
    ))
    recs.append(build_sequence(
        "mgr_hf_murasama_iai_charge_sequence",
        pos_xyz=(0.0, 0.0, 0.0),
        lifetime=0.0,
        repeat=1,
        spawns=[
            {"kind": "emiter", "pos": (0.0, 0.040, 0.0), "emiter": "mgr_hf_murasama_iai_chg_loop_arc_emiter", "particle": "mgr_hf_murasama_iai_chg_bolt_particle"},
            {"kind": "emiter", "pos": (0.0, 0.140, 0.0), "emiter": "mgr_hf_murasama_iai_chg_loop_spark_emiter", "particle": "mgr_hf_murasama_iai_chg_ember_particle"},
            {"kind": "light", "pos": (0.0, 0.100, 0.0), "light": "mgr_hf_murasama_iai_chg_light"},
        ],
    ))
    recs.append(build_sequence(
        "mgr_hf_murasama_iai_chg_pulse_sequence",
        pos_xyz=(0.0, 0.0, 0.0),
        lifetime=0.36,
        repeat=1,
        spawns=[
            {"kind": "emiter", "pos": (0.0, 0.080, 0.0), "emiter": "mgr_hf_murasama_iai_chg_bolt_emiter", "particle": "mgr_hf_murasama_iai_chg_bolt_particle"},
            {"kind": "light", "pos": (0.0, 0.100, 0.0), "light": "mgr_hf_murasama_iai_chg_pulse_light"},
        ],
    ))

    # (2) Stage 9 world-space crimson cut-plane afterglow ribbon (0.21s covers full 0.55x horizontal draw!)
    recs.append(build_emiter(
        "mgr_hf_murasama_iai_ink_emiter",
        density=125.0,
        lifetime=0.21,
        gen_area="box",
        span_xyz=(0.006, 0.400, 0.006),
        start_vel=0.06,
        start_vel_rand=(0.01, 0.02, 0.01),
        from_emiter_vel=(0.04, 0.08),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_emiter(
        "mgr_hf_murasama_iai_ribbon_emiter",
        density=360.0,
        lifetime=0.21,
        gen_area="box",
        span_xyz=(0.004, 0.420, 0.004),
        start_vel=0.06,
        start_vel_rand=(0.01, 0.02, 0.01),
        from_emiter_vel=(0.04, 0.08),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_emiter(
        "mgr_hf_murasama_iai_tip_emiter",
        density=280.0,
        lifetime=0.21,
        gen_area="point",
        start_vel=0.08,
        start_vel_rand=(0.01, 0.02, 0.01),
        from_emiter_vel=(0.05, 0.10),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_emiter(
        "mgr_hf_murasama_iai_arc_emiter",
        density=24.0,
        lifetime=0.19,
        gen_area="box",
        span_xyz=(0.010, 0.220, 0.010),
        start_vel=0.28,
        start_vel_rand=(0.12, 0.18, 0.12),
        from_emiter_vel=(0.05, 0.10),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_emiter(
        "mgr_hf_murasama_iai_sparks_emiter",
        density=22.0,
        lifetime=0.19,
        gen_area="box",
        span_xyz=(0.010, 0.220, 0.010),
        start_vel=1.45,
        start_vel_rand=(0.45, 0.45, 0.45),
        from_emiter_vel=(0.10, 0.20),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_sequence(
        "mgr_hf_murasama_iai_blade_sequence",
        pos_xyz=(0.0, 0.800, 0.0),
        lifetime=0.26,
        repeat=1,
        spawns=[
            {"kind": "emiter", "pos": (0.0, 0.060, 0.0), "emiter": "mgr_hf_murasama_iai_ink_emiter", "particle": "mgr_hf_murasama_ink_particle"},
            {"kind": "emiter", "pos": (0.0, 0.060, 0.0), "emiter": "mgr_hf_murasama_iai_ribbon_emiter", "particle": "mgr_hf_murasama_ribbon_particle"},
            {"kind": "emiter", "pos": (0.0, 0.330, 0.0), "emiter": "mgr_hf_murasama_iai_tip_emiter", "particle": "mgr_hf_murasama_tip_particle"},
            {"kind": "emiter", "pos": (0.0, 0.260, 0.0), "emiter": "mgr_hf_murasama_iai_arc_emiter", "particle": "mgr_hf_murasama_sw_arc_particle"},
            {"kind": "emiter", "pos": (0.0, 0.280, 0.0), "emiter": "mgr_hf_murasama_iai_sparks_emiter", "particle": "mgr_hf_murasama_sparks_particle"},
        ],
    ))

    # (3) MGRR 4-TIER MULTI-ANGLE STAGGERED 3D CRIMSON SLASH BURST
    #     Verified from engine_x64_rwdi.dll!CFXSequence::Update (0x180209A90) & CFXSequenceDef::Parse (0x18020AF80):
    #       - Repeat(1) is REQUIRED whenever totalDelay > 0.001 (Repeat(0) = 0 iterations!).
    #       - Top-level Delay(x) accumulates sequentially (addss xmm8, xmm0), so ONLY the first Spawn() of each
    #         tier carries delta_delay = (t_abs - prev_t_abs), while sibling spawns in that tier use delay=0.0!
    #       - Triple-layer material stack (crescent_body AlphaBlend + crescent_sun daytime additive + crescent_wave
    #         unattenuated nighttime additive) guarantees rich crimson contrast in BOTH midday sun and midnight dark!
    recs.append(build_camerashake(
        "mgr_hf_murasama_iai_camshake",
        lifetime=0.22,
        radius=14.0,
        amplitude=(1.85, 1.40, 1.45),
        frequency=(66.0, 66.0, 66.0),
    ))
    recs.append(build_light(
        "mgr_hf_murasama_iai_slash_light",
        radius=6.5,
        rgb=mu_pure_crimson,
        lifetime=0.15,
        loop=False,
        intensity_flicker=[
            (0.000, 3.00, 3.40),
            (0.045, 2.00, 2.35),
            (0.150, 0.00, 0.00),
        ],
    ))
    recs.append(build_onetime_emiter(
        "mgr_hf_murasama_iai_ring_sparks_emiter",
        num_particles=28,
        space="world",
        gen_area="radial",
        radius=0.85,
        start_vel=14.5,
        start_vel_rand=(2.5, 0.85, 2.5),
        direction=(0.0, 1.0, 0.0),
    ))

    cam_spawns: List[Dict[str, object]] = [
        {"delay": 0.0, "kind": "camerashake", "camerashake": "mgr_hf_murasama_iai_camshake"},
        {"delay": 0.0, "kind": "light", "pos": (0.0, 0.05, 0.0), "light": "mgr_hf_murasama_iai_slash_light"},
        {"delay": 0.0, "kind": "emiter", "pos": (0.0, 0.0, 0.0), "emiter": "mgr_hf_murasama_iai_ring_sparks_emiter", "particle": "mgr_hf_murasama_sparks_particle"},
    ]

    # (tier_tag, abs_delay_s, n_arcs, yaw_phase, rx_deg, ry_deg, yaw_spin, pos_xyz, s0, s1, s2, dur_s, body_a, sun_a, wave_a)
    iai_wave_tiers = [
        # Tier 0 (0ms): Primary chest-waist sweeping MGRR crimson-gold slash wave (+11.5/-6.5 deg katana plane)
        ("t0", 0.000, 4,  0.0, -78.5, -6.5, 175.0, ( 0.00,  0.02,  0.00), 1.35, 4.20, 6.85, 0.280, 0.88, 0.88, 0.74),
        # Tier 1 (+22ms): Upper diagonal X-cross slash wave (+16cm higher, opposite -12.5/+10.5 deg cant, +22.5 deg phase)
        ("t1", 0.022, 4, 22.5, -102.5, 10.5, 185.0, ( 0.12,  0.16, -0.10), 1.24, 3.95, 6.45, 0.275, 0.84, 0.85, 0.70),
        # Tier 2 (+46ms): Lower-waist wide sweeping slash wave (-13cm lower, +8.0/+11.0 deg cross cant, +45.0 deg phase)
        ("t2", 0.046, 4, 45.0, -82.0, 11.0, 168.0, (-0.12, -0.13,  0.10), 1.16, 3.70, 6.10, 0.285, 0.80, 0.82, 0.66),
        # Tier 3 (+72ms): Fast-spinning razor-crimson lingering MGRR wake filaments (-25cm lower, -5.5/-8.5 deg cant)
        ("t3", 0.072, 4, 67.5, -95.5, -8.5, 225.0, ( 0.05, -0.25, -0.05), 1.48, 4.75, 7.30, 0.300, 0.52, 0.80, 0.68),
    ]

    prev_abs_delay = 0.0
    for t_tag, t_abs_delay, n_arcs, yaw_off, rx_d, ry_d, yaw_spin, t_pos, s0, s1, s2, dur, body_a, sun_a, wave_a in iai_wave_tiers:
        tier_delta = round(t_abs_delay - prev_abs_delay, 6)
        if tier_delta < 0.0:
            raise ValueError(f"Non-monotonic tier delay on {t_tag}: {t_abs_delay} < {prev_abs_delay}")
        prev_abs_delay = t_abs_delay
        first_in_tier = True

        def _consume_tier_delay() -> float:
            nonlocal first_in_tier
            if first_in_tier:
                first_in_tier = False
                return tier_delta
            return 0.0

        t_mid1 = round(dur * 0.27, 3)
        t_mid2 = round(dur * 0.64, 3)
        t_scale = [
            (0.000, s0, s0, 1.000),
            (t_mid1, s1, s1, 1.000),
            (t_mid2, round((s1 + s2) * 0.52, 3), round((s1 + s2) * 0.52, 3), 1.000),
            (dur,   s2, s2, 1.000),
        ]
        step_deg = 360.0 / float(n_arcs)
        for ai in range(n_arcs):
            byaw = yaw_off + ai * step_deg
            a_rot = [
                (0.000,  rx_d, ry_d, byaw),
                (t_mid1, rx_d, ry_d, byaw + yaw_spin * 0.45),
                (dur,    rx_d, ry_d, byaw + yaw_spin),
            ]
            px, py, pz = t_pos
            if body_a > 0.01:
                b_name = f"mgr_hf_murasama_iai_{t_tag}_q{ai}_body_standard"
                recs.append(build_standard_plane(
                    b_name,
                    material="mgr_fx_crescent_body.mat",
                    lifetime=dur,
                    scale_keys=t_scale,
                    rot_keys=a_rot,
                    pos_keys=[(0.0, px, py, pz)],
                    color_keys=[
                        (0.000,  mu_body_crimson, 0.000),
                        (0.016,  mu_body_crimson, body_a),
                        (t_mid1, mu_body_crimson, round(body_a * 0.82, 3)),
                        (t_mid2, mu_body_dark,    round(body_a * 0.48, 3)),
                        (dur,    mu_body_dark,    0.000),
                    ],
                ))
                cam_spawns.append({"delay": _consume_tier_delay(), "kind": "standard", "standard": b_name})

            s_name = f"mgr_hf_murasama_iai_{t_tag}_q{ai}_sun_standard"
            recs.append(build_standard_plane(
                s_name,
                material="mgr_fx_crescent_sun.mat",
                lifetime=dur,
                scale_keys=t_scale,
                rot_keys=a_rot,
                pos_keys=[(0.0, px, py + 0.006, pz)],
                color_keys=[
                    (0.000,  mu_tip_gold,     0.000),
                    (0.015,  mu_flash_orange, sun_a),
                    (t_mid1, mu_pure_crimson, round(sun_a * 0.85, 3)),
                    (t_mid2, mu_crimson,      round(sun_a * 0.50, 3)),
                    (dur,    mu_blood,        0.000),
                ],
            ))
            cam_spawns.append({"delay": _consume_tier_delay(), "kind": "standard", "standard": s_name})

            if wave_a > 0.01:
                g_dur = round(dur - 0.012, 3)
                g_name = f"mgr_hf_murasama_iai_{t_tag}_q{ai}_glow_standard"
                recs.append(build_standard_plane(
                    g_name,
                    material="mgr_fx_crescent_wave.mat",
                    lifetime=g_dur,
                    scale_keys=t_scale[:-1] + [(g_dur, s2, s2, 1.000)],
                    rot_keys=[(0.0, rx_d, ry_d, byaw), (g_dur, rx_d, ry_d, byaw + yaw_spin)],
                    pos_keys=[(0.0, px, py - 0.006, pz)],
                    color_keys=[
                        (0.000,  mu_tip_gold,     0.000),
                        (0.015,  mu_flash_orange, wave_a),
                        (t_mid1, mu_idle_arc_hot, round(wave_a * 0.84, 3)),
                        (t_mid2, mu_pure_crimson, round(wave_a * 0.48, 3)),
                        (g_dur,  mu_dark_crimson, 0.000),
                    ],
                ))
                cam_spawns.append({"delay": _consume_tier_delay(), "kind": "standard", "standard": g_name})

    total_cam_delay = round(sum(float(sp.get("delay", 0.0)) for sp in cam_spawns), 6)
    if abs(total_cam_delay - iai_wave_tiers[-1][1]) > 1e-5:
        raise AssertionError(f"Cumulative cam_spawns delay {total_cam_delay} != {iai_wave_tiers[-1][1]}")

    recs.append(build_sequence(
        "mgr_hf_murasama_iai_cam_sequence",
        pos_xyz=(0.0, 0.0, 0.0),
        lifetime=0.48,
        repeat=1,
        spawns=cam_spawns,
    ))

    # (4) STAGE 9 DIRECT SequenceDef -> Standard("..._standard.fx") 3D KATANA BLADE CRESCENT
    #     Locked 1:1 to r_handholder (m_Attach=1, direction=(1,0,0), offset=(0, 0.56, -0.18), m_StopOnAnimEnd=1)
    #     0.195s lifetime spans the entire 0.55x horizontal center-screen slice (7.0f..11.2f) before recovery!
    recs.append(build_onetime_emiter(
        "mgr_hf_murasama_iai_slash_sparks_emiter",
        num_particles=5,
        space="world",
        gen_area="box",
        span_xyz=(0.30, 0.04, 0.28),
        start_vel=1.60,
        start_vel_rand=(0.55, 0.18, 0.55),
        direction=(-1.0, 0.0, 0.0),
    ))
    recs.append(build_onetime_emiter(
        "mgr_hf_murasama_iai_slash_bolt_emiter",
        num_particles=3,
        space="world",
        gen_area="box",
        span_xyz=(0.30, 0.04, 0.28),
        start_vel=0.60,
        start_vel_rand=(0.22, 0.10, 0.22),
        direction=(-1.0, 0.0, 0.0),
    ))

    iai_w1_scale = [
        (0.000, 1.240, 1.240, 1.000),
        (0.065, 1.560, 1.560, 1.000),
        (0.195, 1.680, 1.680, 1.000),
    ]
    iai_w1_pos = [
        (0.000, 0.000, 0.000, 0.000),
        (0.195, -0.120, 0.000, -0.085),
    ]
    def _iai_w1_rot(bevel_deg: float):
        return [
            (0.000, 90.0, bevel_deg, 152.0),
            (0.075, 90.0, bevel_deg, 165.0),
            (0.195, 90.0, bevel_deg, 176.0),
        ]
    recs.append(build_standard_plane(
        "mgr_hf_murasama_iai_cres_body_standard",
        material="mgr_fx_crescent_body.mat",
        lifetime=0.195,
        scale_keys=iai_w1_scale,
        rot_keys=_iai_w1_rot(3.5),
        pos_keys=iai_w1_pos,
        color_keys=[
            (0.000, mu_body_crimson, 0.000),
            (0.015, mu_body_crimson, 0.580),
            (0.125, mu_body_dark, 0.380),
            (0.195, mu_body_dark, 0.000),
        ],
    ))
    recs.append(build_standard_plane(
        "mgr_hf_murasama_iai_cres_sun_standard",
        material="mgr_fx_crescent_sun.mat",
        lifetime=0.195,
        scale_keys=iai_w1_scale,
        rot_keys=_iai_w1_rot(0.0),
        pos_keys=iai_w1_pos,
        color_keys=[
            (0.000, mu_pure_crimson, 0.000),
            (0.015, mu_flash_orange, 0.680),
            (0.125, mu_pure_crimson, 0.440),
            (0.195, mu_blood, 0.000),
        ],
    ))
    recs.append(build_standard_plane(
        "mgr_hf_murasama_iai_cres_glow_standard",
        material="mgr_fx_crescent_wave.mat",
        lifetime=0.185,
        scale_keys=iai_w1_scale[:-1] + [(0.185, 1.680, 1.680, 1.000)],
        rot_keys=[(0.0, 90.0, -3.5, 152.0), (0.075, 90.0, -3.5, 165.0), (0.185, 90.0, -3.5, 176.0)],
        pos_keys=[(0.0, 0.0, 0.0, 0.0), (0.185, -0.120, 0.0, -0.085)],
        color_keys=[
            (0.000, mu_molten, 0.000),
            (0.015, mu_idle_arc_hot, 0.520),
            (0.115, mu_pure_crimson, 0.320),
            (0.185, mu_dark_crimson, 0.000),
        ],
    ))

    recs.append(build_sequence(
        "mgr_hf_murasama_iai_slash_arc_sequence",
        pos_xyz=(0.0, 0.0, 0.0),
        lifetime=0.23,
        repeat=1,
        spawns=[
            {"kind": "standard", "standard": "mgr_hf_murasama_iai_cres_body_standard"},
            {"kind": "standard", "standard": "mgr_hf_murasama_iai_cres_sun_standard"},
            {"kind": "standard", "standard": "mgr_hf_murasama_iai_cres_glow_standard"},
            {"kind": "emiter", "pos": (-0.180, 0.000, -0.360), "emiter": "mgr_hf_murasama_iai_slash_bolt_emiter", "particle": "mgr_hf_murasama_sw_arc_particle"},
            {"kind": "emiter", "pos": (-0.180, 0.000, -0.360), "emiter": "mgr_hf_murasama_iai_slash_sparks_emiter", "particle": "mgr_hf_murasama_sparks_particle"},
        ],
    ))

    # =======================================================================
    # 4. HF MURASAMA HEAVY (reserved / backwards-compatible sequence)
    # =======================================================================
    recs.append(build_emiter(
        "mgr_hf_murasama_heavy_ink_emiter",
        density=145.0,
        gen_area="box",
        span_xyz=(0.018, 0.320, 0.018),
        start_vel=1.70,
        start_vel_rand=(0.20, 0.38, 0.20),
        from_emiter_vel=(0.34, 0.50),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_heavy_ink_particle",
        lifetime=(0.280, 0.340),
        drag=(7.2, 9.5),
        color_keys=[
            (0.000, mu_char_ink, 0.000),
            (0.025, mu_char_ink, 0.780),
            (0.180, mu_char_ink_mid, 0.540),
            (0.340, mu_char_ink, 0.000),
        ],
        size_keys=[
            (0.000, 0.400, 0.520),
            (0.115, 0.440, 0.560),
            (0.250, 0.260, 0.340),
            (0.340, 0.070, 0.110),
        ],
        align="always",
        aspect_ratio=(0.400, 0.550),
        material="mgr_fx_mura_ink.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
    ))

    recs.append(build_emiter(
        "mgr_hf_murasama_heavy_ribbon_emiter",
        density=270.0,
        gen_area="box",
        span_xyz=(0.016, 0.280, 0.016),
        start_vel=0.80,
        start_vel_rand=(0.10, 0.16, 0.10),
        from_emiter_vel=(0.38, 0.50),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_heavy_ribbon_particle",
        lifetime=(0.240, 0.270),
        drag=(12.5, 16.5),
        color_keys=[
            (0.000, mu_flash_orange, 0.000),
            (0.016, mu_molten, 0.440),
            (0.080, mu_crimson, 0.400),
            (0.175, mu_blood, 0.240),
            (0.270, mu_dark_crimson, 0.000),
        ],
        size_keys=[
            (0.000, 0.420, 0.490),
            (0.085, 0.350, 0.420),
            (0.190, 0.190, 0.240),
            (0.270, 0.035, 0.055),
        ],
        align="always",
        aspect_ratio=(0.340, 0.450),
        material="mgr_fx_mura_slash.mat",
    ))

    recs.append(build_emiter(
        "mgr_hf_murasama_heavy_tip_emiter",
        density=260.0,
        gen_area="point",
        start_vel=0.85,
        start_vel_rand=(0.04, 0.06, 0.04),
        from_emiter_vel=(0.44, 0.54),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_heavy_tip_particle",
        lifetime=(0.105, 0.105),
        drag=(17.0, 21.0),
        color_keys=[
            (0.000, mu_tip_gold, 0.000),
            (0.010, mu_tip_gold, 0.520),
            (0.050, mu_molten, 0.360),
            (0.105, mu_blood, 0.000),
        ],
        size_keys=[
            (0.000, 0.290, 0.330),
            (0.055, 0.170, 0.200),
            (0.105, 0.022, 0.032),
        ],
        align="always",
        aspect_ratio=(0.075, 0.095),
        material="flare_di_particleadd.mat",
    ))

    recs.append(build_emiter(
        "mgr_hf_murasama_heavy_wave_emiter",
        density=85.0,
        gen_area="point",
        start_vel=2.80,
        start_vel_rand=(0.20, 0.42, 0.20),
        from_emiter_vel=(0.46, 0.64),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_heavy_wave_particle",
        lifetime=(0.300, 0.350),
        drag=(6.2, 8.0),
        color_keys=[
            (0.000, mu_tip_gold, 0.000),
            (0.020, mu_wave_orange, 0.460),
            (0.120, mu_crimson, 0.420),
            (0.240, mu_blood, 0.220),
            (0.350, mu_dark_crimson, 0.000),
        ],
        size_keys=[
            (0.000, 0.480, 0.560),
            (0.090, 0.780, 0.900),
            (0.225, 0.900, 1.040),
            (0.350, 0.600, 0.720),
        ],
        align="always",
        aspect_ratio=(0.720, 0.880),
        material="mgr_fx_crescent_wave.mat",
    ))

    recs.append(build_emiter(
        "mgr_hf_murasama_heavy_sparks_emiter",
        density=72.0,
        gen_area="box",
        span_xyz=(0.024, 0.320, 0.024),
        start_vel=3.20,
        start_vel_rand=(1.25, 1.25, 1.25),
        from_emiter_vel=(0.32, 0.58),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_heavy_sparks_particle",
        lifetime=(0.260, 0.400),
        gravity=(0.16, 0.28),
        drag=(2.2, 3.4),
        color_keys=[
            (0.000, mu_tip_gold, 0.780),
            (0.110, mu_molten, 0.660),
            (0.260, mu_crimson, 0.360),
            (0.400, mu_dark_crimson, 0.000),
        ],
        size_keys=[
            (0.000, 0.200, 0.320),
            (0.190, 0.260, 0.380),
            (0.400, 0.100, 0.180),
        ],
        align="always",
        aspect_ratio=(0.600, 0.850),
        material="mgr_fx_needle_sparks.mat",
        tex_multi_rect=(2, 2, 4),
        tex_play_mode=("random_once", 1.0),
    ))

    recs.append(build_emiter(
        "mgr_hf_murasama_heavy_refract_emiter",
        density=150.0,
        gen_area="point",
        start_vel=2.40,
        start_vel_rand=(0.18, 0.28, 0.18),
        from_emiter_vel=(0.36, 0.54),
        direction=(0.0, 1.0, 0.0),
    ))
    recs.append(build_particle(
        "mgr_hf_murasama_heavy_refract_particle",
        lifetime=(0.350, 0.350),
        drag=(5.8, 7.6),
        color_keys=[
            (0.000, white, 0.000),
            (0.035, white, 0.195),
            (0.225, white, 0.135),
            (0.350, white, 0.000),
        ],
        size_keys=[
            (0.000, 0.300, 0.360),
            (0.350, 0.420, 0.480),
        ],
        align="always",
        aspect_ratio=(0.450, 0.580),
        material="venthotairstrong.mat",
    ))

    recs.append(build_light(
        "mgr_hf_murasama_heavy_light",
        radius=2.30,
        rgb=mu_light_rgb,
        intensity_flicker=[
            (0.000, 0.60, 0.72),
            (0.080, 0.70, 0.82),
            (0.170, 0.58, 0.68),
            (0.270, 0.64, 0.76),
        ],
    ))

    recs.append(build_sequence(
        "mgr_hf_murasama_heavy_sequence",
        pos_xyz=(0.0, 0.780, 0.0),
        spawns=[
            {"kind": "emiter", "pos": (0.0, 0.140, 0.0), "emiter": "mgr_hf_murasama_heavy_ink_emiter", "particle": "mgr_hf_murasama_heavy_ink_particle"},
            {"kind": "emiter", "pos": (0.0, 0.120, 0.0), "emiter": "mgr_hf_murasama_heavy_ribbon_emiter", "particle": "mgr_hf_murasama_heavy_ribbon_particle"},
            {"kind": "emiter", "pos": (0.0, 0.340, 0.0), "emiter": "mgr_hf_murasama_heavy_tip_emiter", "particle": "mgr_hf_murasama_heavy_tip_particle"},
            {"kind": "emiter", "pos": (0.0, 0.280, 0.0), "emiter": "mgr_hf_murasama_heavy_wave_emiter", "particle": "mgr_hf_murasama_heavy_wave_particle"},
            {"kind": "emiter", "pos": (0.0, 0.280, 0.0), "emiter": "mgr_hf_murasama_heavy_sparks_emiter", "particle": "mgr_hf_murasama_heavy_sparks_particle"},
            {"kind": "emiter", "pos": (0.0, 0.160, 0.0), "emiter": "mgr_hf_murasama_heavy_refract_emiter", "particle": "mgr_hf_murasama_heavy_refract_particle"},
            {"kind": "light", "pos": (0.0, 0.160, 0.0), "light": "mgr_hf_murasama_heavy_light"},
        ],
    ))

    # =======================================================================
    # 5. Alias forwarder sequences for UniqueFxNameBase fallback channel
    # =======================================================================
    recs.append(build_sequence(
        "electric_mgr_hf_blade_sequence",
        spawns=[
            {"kind": "sequence", "sequence": "mgr_hf_blade_trail_sequence"},
        ],
    ))
    recs.append(build_sequence(
        "fire_mgr_hf_murasama_sequence",
        spawns=[
            {"kind": "sequence", "sequence": "mgr_hf_murasama_trail_sequence"},
        ],
    ))

    return recs


def load_fx_texture_additions(tex_dir: str, template_name: str = "moon_a") -> List[rpack.LogicalAddition]:
    """Load the 6 MGRR FX 3-part textures (0x20, 0x21, 0x22) for zero-shift rpack injection."""
    adds: List[rpack.LogicalAddition] = []
    for name in MGRR_FX_TEX_NAMES:
        parts = []
        for suf in ("0x20", "0x21", "0x22"):
            p = os.path.join(tex_dir, f"{name}.{suf}.bin")
            if not os.path.isfile(p):
                raise FileNotFoundError(f"Missing FX texture part: {p}")
            with open(p, "rb") as fh:
                parts.append(fh.read())
        adds.append(rpack.LogicalAddition(name=name, parts=parts, template_name=template_name))
    return adds


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Build authentic MGRR dual-blade FX trails (Stage 3) and inject into a DL1 map .rpack."
    )
    ap.add_argument("--src", default=DEFAULT_SLUMS, help="source vanilla map .rpack (read-only)")
    ap.add_argument("--out", default=DEFAULT_OUT, help="output patched .rpack path")
    ap.add_argument("--mp", default=DEFAULT_MP, help="optimized_dx11.mp path for material check")
    ap.add_argument("--fx-tex-dir", default=DEFAULT_FX_TEX_DIR, help="directory containing MGRR FX 3-part .bin textures (set empty '' to skip texture injection)")
    ap.add_argument("--tex-template", default="moon_a", help="3-part texture logical template in source rpack")
    ap.add_argument("--stage-dir", default=None, help="staging directory for rpack.write_rpack")
    ap.add_argument("--dump-dir", default=None, help="optional directory to dump generated .fx texts")
    ap.add_argument("--report", default=None, help="optional JSON report output path")
    ap.add_argument("--allow-overwrite", action="store_true", help="allow overwriting existing FX names")
    ap.add_argument("--in-place-fx", action="store_true", help="pass append_replaced=False to write_rpack")
    args = ap.parse_args(argv)

    records = generate_all_blade_fx()
    print(f"Generated {len(records)} custom FX records (Stage 3 authentic MGRR textures + crescent waves):")
    for rec in records:
        print(f"  0x{rec.tag:02x} ({fx_pack.TAG_TO_DEF[rec.tag]:11s}) {rec.name} ({len(rec.body)} B)")

    if args.dump_dir:
        os.makedirs(args.dump_dir, exist_ok=True)
        for rec in records:
            out_fx = os.path.join(args.dump_dir, rec.name + ".fx")
            with open(out_fx, "w", encoding="ascii", newline="\n") as fh:
                fh.write(rec.body)
        print(f"Dumped {len(records)} .fx previews to {args.dump_dir}")

    additions: Optional[List[rpack.LogicalAddition]] = None
    if args.fx_tex_dir:
        additions = load_fx_texture_additions(args.fx_tex_dir, template_name=args.tex_template)
        print(f"Loaded {len(additions)} MGRR FX 3-part textures from {args.fx_tex_dir} (template={args.tex_template})")

    stage_dir = args.stage_dir
    if stage_dir is None:
        stage_dir = os.path.join(os.path.dirname(os.path.abspath(args.out)), "stage")

    report = fx_pack.patch_rpack_fx(
        args.src,
        args.out,
        records,
        allow_overwrite=args.allow_overwrite,
        mp_path=args.mp,
        stage_dir=stage_dir,
        append_replaced=(not args.in_place_fx),
        stream_untouched=True,
        additions=additions,
    )

    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=False)
        print(f"Wrote build report to {args.report}")

    v = report["verify"]
    m = report["merge"]
    mc = report["materials_check"]
    print("\n=== BUILD & OFFLINE VERIFICATION SUMMARY ===")
    print(f"  source              : {report['source']}")
    print(f"  output              : {report['output']} ({report['write']['size']:,} B)")
    print(f"  output sha256       : {report['write']['sha256']}")
    print(f"  orig FX roundtrip   : {report['orig_roundtrip']}")
    print(f"  records             : {m['orig_count']} -> {m['new_count']} (+{len(m['added'])}, overwritten={len(m['overwritten'])})")
    print(f"  FX bytes            : {report['orig_fx_bytes']:,} -> {report['new_fx_bytes']:,} (+{report['new_fx_bytes'] - report['orig_fx_bytes']:,} B)")
    print(f"  materials checked   : {len(mc['present'])} present, {len(mc['missing'])} missing ({mc['present']})")
    print(f"  added logicals      : {v['added_logicals_verified']} byte-identical")
    print(f"  non-FX entries      : {v['non_fx_entries_checked']} checked, {v['shifted_entries']} shifted")
    print(f"  untouched sections  : {v['untouched_sections_checked']} checked, {v['untouched_section_diffs']} diffs")
    print(f"  FX readback exact   : {v['fx_readback_exact']} (mod roundtrip={v['fx_mod_roundtrip']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
