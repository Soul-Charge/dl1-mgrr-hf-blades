#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_mgrr_fx_assets.py -- Extract authentic MGRR blade-trail textures from
local MGRR archives (coreeff.dat/dtt + pl1400.dat/dtt), adapt them cleanly for
DL1 CFXAlignedEmiter (vertical V = swing velocity axis, strict zero-pixel border
guards), encode to DL1 3-part DXT5, and rebuild optimized_dx11.mp from the
untouched vanilla backup with BOTH the 8 blade model materials and 6 MGRR FX
particle materials.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
TEX_DIR = os.path.normpath(os.path.join(HERE, "..", "tex"))
if TEX_DIR not in sys.path:
    sys.path.insert(0, TEX_DIR)

from build_blade_textures import build_material_specs as build_blade_model_material_specs  # noqa: E402
from mp_mat import AbdmFile, MaterialSpec  # noqa: E402
from rp6_tex import FMT_DXT5, decode_3part_to_image, encode_image_to_3part  # noqa: E402

DEFAULT_COREEFF_DAT = r"<WORK_DIR>\temp\mgrr_fx_study\coreeff.dat"
DEFAULT_COREEFF_DTT = r"<WORK_DIR>\temp\mgrr_fx_study\coreeff.dtt"
DEFAULT_PL1400_DAT = r"<WORK_DIR>\extract\data107\pl\pl1400.dat"
DEFAULT_PL1400_DTT = r"<WORK_DIR>\extract\data107\pl\pl1400.dtt"
DEFAULT_MP_BACKUP = r"<DYING_LIGHT_DIR>\DW\Data\optimized_dx11.mp.backup-20261124-234145"
DEFAULT_OUT_DIR = r"<WORK_DIR>\temp\20261125-fx-stage3-mgrr-assets"


# ---------------------------------------------------------------------------
# Minimal PlatinumGames DAT / WTA+WTP / DDS readers
# ---------------------------------------------------------------------------

def _parse_dat(data: bytes) -> Dict[str, bytes]:
    if len(data) < 28 or data[:4] != b"DAT\x00":
        return {}
    cnt, off_tbl, _ext, name_tbl, size_tbl, _hash = struct.unpack_from("<6I", data, 4)
    stride = struct.unpack_from("<I", data, name_tbl)[0]
    out: Dict[str, bytes] = {}
    for i in range(cnt):
        nm = data[name_tbl + 4 + i * stride : name_tbl + 4 + (i + 1) * stride].split(b"\0")[0].decode("latin1")
        off = struct.unpack_from("<I", data, off_tbl + i * 4)[0]
        sz = struct.unpack_from("<I", data, size_tbl + i * 4)[0]
        out[nm] = data[off : off + sz]
    return out


def _parse_wta_wtp(wta_blob: bytes, wtp_blob: bytes) -> List[bytes]:
    if len(wta_blob) < 32 or wta_blob[:4] != b"WTB\x00":
        return []
    _u1, count, off_tbl, sz_tbl, _flg, _id, _info = struct.unpack_from("<7I", wta_blob, 4)
    res: List[bytes] = []
    for i in range(count):
        off = struct.unpack_from("<I", wta_blob, off_tbl + i * 4)[0]
        sz = struct.unpack_from("<I", wta_blob, sz_tbl + i * 4)[0]
        res.append(wtp_blob[off : off + sz])
    return res


def _decode_dds_rgba(dds: bytes) -> Image.Image:
    if len(dds) < 128 or dds[:4] != b"DDS ":
        raise ValueError("Not a DDS buffer")
    h, w = struct.unpack_from("<II", dds, 12)
    fourcc = dds[84:88]
    bpp, = struct.unpack_from("<I", dds, 88)
    data = dds[128:]

    if fourcc == b"DXT5":
        out = np.zeros((h, w, 4), dtype=np.uint8)
        off = 0
        for by in range(0, h, 4):
            for bx in range(0, w, 4):
                a0, a1 = data[off], data[off + 1]
                abits = int.from_bytes(data[off + 2 : off + 8], "little")
                if a0 > a1:
                    apal = [a0, a1] + [((7 - k) * a0 + k * a1) // 7 for k in range(1, 7)]
                else:
                    apal = [a0, a1] + [((5 - k) * a0 + k * a1) // 5 for k in range(1, 5)] + [0, 255]
                c0, c1, cbits = struct.unpack_from("<HHI", data, off + 8)
                r0, g0, b0 = ((c0 >> 11) & 31) * 255 // 31, ((c0 >> 5) & 63) * 255 // 63, (c0 & 31) * 255 // 31
                r1, g1, b1 = ((c1 >> 11) & 31) * 255 // 31, ((c1 >> 5) & 63) * 255 // 63, (c1 & 31) * 255 // 31
                cpal = [
                    (r0, g0, b0),
                    (r1, g1, b1),
                    ((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3),
                    ((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3),
                ]
                for py in range(4):
                    for px in range(4):
                        idx = py * 4 + px
                        if by + py < h and bx + px < w:
                            out[by + py, bx + px, :3] = cpal[(cbits >> (2 * idx)) & 3]
                            out[by + py, bx + px, 3] = apal[(abits >> (3 * idx)) & 7]
                off += 16
        return Image.fromarray(out, "RGBA")

    if fourcc == b"DXT1":
        out = np.zeros((h, w, 4), dtype=np.uint8)
        off = 0
        for by in range(0, h, 4):
            for bx in range(0, w, 4):
                c0, c1, cbits = struct.unpack_from("<HHI", data, off)
                r0, g0, b0 = ((c0 >> 11) & 31) * 255 // 31, ((c0 >> 5) & 63) * 255 // 63, (c0 & 31) * 255 // 31
                r1, g1, b1 = ((c1 >> 11) & 31) * 255 // 31, ((c1 >> 5) & 63) * 255 // 63, (c1 & 31) * 255 // 31
                if c0 > c1:
                    cpal = [
                        (r0, g0, b0, 255),
                        (r1, g1, b1, 255),
                        ((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3, 255),
                        ((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3, 255),
                    ]
                else:
                    cpal = [
                        (r0, g0, b0, 255),
                        (r1, g1, b1, 255),
                        ((r0 + r1) // 2, (g0 + g1) // 2, (b0 + b1) // 2, 255),
                        (0, 0, 0, 0),
                    ]
                for py in range(4):
                    for px in range(4):
                        idx = py * 4 + px
                        if by + py < h and bx + px < w:
                            out[by + py, bx + px] = cpal[(cbits >> (2 * idx)) & 3]
                off += 8
        return Image.fromarray(out, "RGBA")

    if fourcc == b"\x00\x00\x00\x00" and bpp == 32:
        arr = np.frombuffer(data[: w * h * 4], dtype=np.uint8).reshape((h, w, 4))
        return Image.fromarray(arr[:, :, [2, 1, 0, 3]].copy(), "RGBA")

    raise ValueError(f"Unsupported DDS fourcc={fourcc!r} bpp={bpp}")


# ---------------------------------------------------------------------------
# Image conditioning helpers (strict zero-border guards for DL1 Additive/Blend)
# ---------------------------------------------------------------------------

def _edge_mask(h: int, w: int, pad: int = 8, zero_guard: int = 4) -> np.ndarray:
    """Smooth feather mask that is strictly 0.0 on the outer `zero_guard` pixels."""
    y = np.arange(h, dtype=np.float32)
    x = np.arange(w, dtype=np.float32)
    dy = np.minimum(y, h - 1 - y)
    dx = np.minimum(x, w - 1 - x)
    my = np.clip((dy - zero_guard) / max(1.0, float(pad)), 0.0, 1.0)
    mx = np.clip((dx - zero_guard) / max(1.0, float(pad)), 0.0, 1.0)
    # Smoothstep
    my = my * my * (3.0 - 2.0 * my)
    mx = mx * mx * (3.0 - 2.0 * mx)
    return my[:, None] * mx[None, :]


def _to_neutral_additive(img: Image.Image, size: Tuple[int, int], *, pad: int = 10, zero_guard: int = 4, gamma: float = 1.0, boost: float = 1.0) -> Image.Image:
    """Convert MGRR RGBA texture to neutral white-on-black DL1 Additive texture (A=255, RGB=premul lum)."""
    im = img.convert("RGBA").resize(size, Image.LANCZOS)
    arr = np.array(im, dtype=np.float32) / 255.0
    lum = np.max(arr[:, :, :3], axis=2) * arr[:, :, 3]
    lum = np.clip((lum ** gamma) * boost, 0.0, 1.0)
    mask = _edge_mask(size[1], size[0], pad=pad, zero_guard=zero_guard)
    lum = lum * mask
    # Suppress tiny noise (< 2/255) so DXT5 encodes clean 0 blocks at borders
    lum = np.where(lum < (2.0 / 255.0), 0.0, lum)
    v = np.clip(np.round(lum * 255.0), 0, 255).astype(np.uint8)
    out = np.empty((size[1], size[0], 4), dtype=np.uint8)
    out[:, :, 0] = v
    out[:, :, 1] = v
    out[:, :, 2] = v
    out[:, :, 3] = 255
    return Image.fromarray(out, "RGBA")


def _to_alphablend_ink(img: Image.Image, size: Tuple[int, int], *, pad: int = 8, zero_guard: int = 4, alpha_boost: float = 1.15) -> Image.Image:
    """Convert MGRR torn crimson/black ink texture to neutral-gray DXT5 AlphaBlend texture (strict 0 border alpha)."""
    im = img.convert("RGBA").resize(size, Image.LANCZOS)
    arr = np.array(im, dtype=np.float32) / 255.0
    # Use original alpha; if texture uses luminance-as-mask, combine cleanly
    a = arr[:, :, 3]
    mask = _edge_mask(size[1], size[0], pad=pad, zero_guard=zero_guard)
    a = np.clip(a * alpha_boost, 0.0, 1.0) * mask
    a = np.where(a < (3.0 / 255.0), 0.0, a)
    # Keep subtle internal tonal variation (0.55..1.0) so charred ink streaks keep MGRR brushstroke depth
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    tone = np.clip(0.60 + 0.40 * lum, 0.0, 1.0)
    rgb_v = np.clip(np.round(tone * 255.0), 0, 255).astype(np.uint8)
    a_v = np.clip(np.round(a * 255.0), 0, 255).astype(np.uint8)
    out = np.empty((size[1], size[0], 4), dtype=np.uint8)
    out[:, :, 0] = rgb_v
    out[:, :, 1] = rgb_v
    out[:, :, 2] = rgb_v
    out[:, :, 3] = a_v
    return Image.fromarray(out, "RGBA")


def _pack_atlas_2x2(tiles: List[Image.Image], tile_size: int) -> Image.Image:
    assert len(tiles) == 4
    atlas = Image.new("RGBA", (tile_size * 2, tile_size * 2), (0, 0, 0, 255))
    coords = [(0, 0), (tile_size, 0), (0, tile_size), (tile_size, tile_size)]
    for t, (x, y) in zip(tiles, coords):
        atlas.paste(t, (x, y))
    return atlas


# ---------------------------------------------------------------------------
# Extract & build the 6 authentic MGRR FX textures
# ---------------------------------------------------------------------------

def build_mgrr_fx_textures(
    coreeff_dat: str = DEFAULT_COREEFF_DAT,
    coreeff_dtt: str = DEFAULT_COREEFF_DTT,
    pl1400_dat: str = DEFAULT_PL1400_DAT,
    pl1400_dtt: str = DEFAULT_PL1400_DTT,
) -> Dict[str, Image.Image]:
    with open(coreeff_dat, "rb") as f:
        core_eff = _parse_dat(_parse_dat(f.read())["core.eff"])
    with open(coreeff_dtt, "rb") as f:
        core_eft = _parse_dat(_parse_dat(f.read())["core.eft"])
    with open(pl1400_dat, "rb") as f:
        p14_eff = _parse_dat(_parse_dat(f.read())["pl1400.eff"])
    with open(pl1400_dtt, "rb") as f:
        p14_eft = _parse_dat(_parse_dat(f.read())["pl1400.eft"])

    def core_tex(pack: str, idx: int) -> Image.Image:
        items = _parse_wta_wtp(core_eff[pack + ".wta"], core_eft[pack + ".wtp"])
        return _decode_dds_rgba(items[idx])

    def sam_tex(pack: str, idx: int) -> Image.Image:
        items = _parse_wta_wtp(p14_eff[pack + ".wta"], p14_eft[pack + ".wtp"])
        return _decode_dds_rgba(items[idx])

    textures: Dict[str, Image.Image] = {}

    # 1. mgr_fx_hf_slash (256x256 Additive 1x1):
    #    MGRR Raiden's #1 sword ribbon texture core.eft 006_9 (256x128) kept unrotated
    #    so its fine brushed speed-streaks flow VERTICALLY along DL1 Align("always") V axis,
    #    boosted to match Murasama ribbon body coverage (mean ~42 instead of 18) while keeping sharp streaks!
    im_006_9 = core_tex("006", 9)
    im_006_9_pad = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    im_006_9_fit = im_006_9.resize((226, 228), Image.LANCZOS)
    im_006_9_pad.paste(im_006_9_fit, (15, 14))
    im_006_7 = core_tex("006", 7)
    im_006_17_hf = core_tex("006", 17)
    a1 = np.array(_to_neutral_additive(im_006_9_pad, (256, 256), pad=14, zero_guard=4, gamma=0.68, boost=1.45), dtype=np.float32)
    a2 = np.array(_to_neutral_additive(im_006_7, (256, 256), pad=12, zero_guard=4, gamma=0.78, boost=0.85), dtype=np.float32)
    a3 = np.array(_to_neutral_additive(im_006_17_hf, (256, 256), pad=14, zero_guard=4, gamma=0.85, boost=0.62), dtype=np.float32)
    comb_hf = np.clip(a1[:, :, 0] * 0.92 + a2[:, :, 0] * 0.58 + a3[:, :, 0] * 0.42, 0, 255)
    comb_hf = comb_hf * _edge_mask(256, 256, pad=12, zero_guard=4)
    comb_hf = np.where(comb_hf < 2.0, 0.0, comb_hf).astype(np.uint8)
    out_hf = np.full((256, 256, 4), 255, dtype=np.uint8)
    out_hf[:, :, :3] = comb_hf[:, :, None]
    textures["mgr_fx_hf_slash"] = Image.fromarray(out_hf, "RGBA")

    # 2. mgr_fx_crescent_wave (512x512 Additive 1x1) & mgr_fx_crescent_body (512x512 AlphaBlend 1x1):
    #    MGRR expanding crescent slash arc: 007_16 (512x512 razor outer crescent) +
    #    007_17 (256x256 wide brushed wind-slash crescent), rotated +90 deg CCW so the
    #    razor crescent apex points UP (+V), fitted with 6% safety margin so outer apex is 100% intact!
    def _fit_margin(im: Image.Image, target: int = 512, inner: int = 456) -> Image.Image:
        canvas = Image.new("RGBA", (target, target), (0, 0, 0, 0))
        rz = im.convert("RGBA").resize((inner, inner), Image.LANCZOS)
        off = (target - inner) // 2
        canvas.paste(rz, (off, off))
        return canvas

    im_007_16 = _fit_margin(core_tex("007", 16).rotate(90, expand=True), 512, 456)
    im_007_17 = _fit_margin(core_tex("007", 17).rotate(35, resample=Image.BICUBIC), 512, 456)
    c16 = np.array(_to_neutral_additive(im_007_16, (512, 512), pad=12, zero_guard=6, gamma=0.62, boost=1.65), dtype=np.float32)
    c17 = np.array(_to_neutral_additive(im_007_17, (512, 512), pad=12, zero_guard=6, gamma=0.72, boost=1.18), dtype=np.float32)
    comb_cr = np.clip(np.maximum(c16[:, :, 0], c17[:, :, 0] * 0.85) * 0.72 + (c16[:, :, 0] * 0.62 + c17[:, :, 0] * 0.45), 0, 255)
    comb_cr = comb_cr * _edge_mask(512, 512, pad=12, zero_guard=6)
    comb_cr = np.where(comb_cr < 2.0, 0.0, comb_cr).astype(np.uint8)
    out_cr = np.full((512, 512, 4), 255, dtype=np.uint8)
    out_cr[:, :, :3] = comb_cr[:, :, None]
    textures["mgr_fx_crescent_wave"] = Image.fromarray(out_cr, "RGBA")

    # AlphaBlend solid crescent body (guarantees razor-sharp daytime readability even against bright blue sky!)
    cr_norm = comb_cr.astype(np.float32) / 255.0
    cr_alpha = np.clip((cr_norm ** 0.72) * 1.45, 0.0, 1.0) * _edge_mask(512, 512, pad=12, zero_guard=6)
    cr_alpha = np.where(cr_alpha < (4.0 / 255.0), 0.0, cr_alpha)
    cr_tone = np.clip(0.55 + 0.45 * cr_norm, 0.0, 1.0)
    out_cb = np.empty((512, 512, 4), dtype=np.uint8)
    tone_u8 = np.clip(np.round(cr_tone * 255.0), 0, 255).astype(np.uint8)
    out_cb[:, :, 0] = tone_u8
    out_cb[:, :, 1] = tone_u8
    out_cb[:, :, 2] = tone_u8
    out_cb[:, :, 3] = np.clip(np.round(cr_alpha * 255.0), 0, 255).astype(np.uint8)
    textures["mgr_fx_crescent_body"] = Image.fromarray(out_cb, "RGBA")

    # 3. mgr_fx_hf_lightning (512x512 Additive 2x2 atlas):
    #    MGRR crisp branching lightning bolts core.eft 011_0, 011_1, 011_2, 011_3
    bolt_tiles = [
        _to_neutral_additive(core_tex("011", k), (256, 256), pad=8, zero_guard=4, gamma=0.85, boost=1.35)
        for k in range(4)
    ]
    textures["mgr_fx_hf_lightning"] = _pack_atlas_2x2(bolt_tiles, 256)

    # 4. mgr_fx_mura_slash (256x256 Additive 1x1):
    #    MGRR Sam/Murasama fiery fluid ribbon: core.eft 006_17 (256x512 vertical fiery fluid)
    #    + 006_23 (128x128 Sam pl1400/000.est actual blade strip) + vertical 006_9 speed-streaks!
    im_006_17 = core_tex("006", 17)
    im_006_23 = core_tex("006", 23)
    m17 = np.array(_to_neutral_additive(im_006_17, (256, 256), pad=12, zero_guard=4, gamma=0.88, boost=1.20), dtype=np.float32)
    m23 = np.array(_to_neutral_additive(im_006_23, (256, 256), pad=12, zero_guard=4, gamma=0.95, boost=0.85), dtype=np.float32)
    comb_mu = np.clip(m17[:, :, 0] * 0.80 + m23[:, :, 0] * 0.48 + a1[:, :, 0] * 0.30, 0, 255)
    comb_mu = comb_mu * _edge_mask(256, 256, pad=12, zero_guard=4)
    comb_mu = np.where(comb_mu < 2.0, 0.0, comb_mu).astype(np.uint8)
    out_mu = np.full((256, 256, 4), 255, dtype=np.uint8)
    out_mu[:, :, :3] = comb_mu[:, :, None]
    textures["mgr_fx_mura_slash"] = Image.fromarray(out_mu, "RGBA")

    # 5. mgr_fx_mura_ink (256x256 AlphaBlend 2x2 atlas):
    #    MGRR Sam Murasama torn charred-crimson ink streaks pl1400.eft 196_0 & 196_1
    #    (+ flipped variants in 2x2 so TexMultiRect(2,2,4) gives 4 varied ink slashes!)
    im_196_0 = sam_tex("196", 0)
    im_196_1 = sam_tex("196", 1)
    def _center_vertical_streak(src: Image.Image, tile_sz: int = 128, width_px: int = 76) -> Image.Image:
        canvas = Image.new("RGBA", (tile_sz, tile_sz), (0, 0, 0, 0))
        resized = src.convert("RGBA").resize((width_px, tile_sz - 12), Image.LANCZOS)
        canvas.paste(resized, ((tile_sz - width_px) // 2, 6))
        return _to_alphablend_ink(canvas, (tile_sz, tile_sz), pad=6, zero_guard=4, alpha_boost=1.35)

    ink_tiles = [
        _center_vertical_streak(im_196_0, 128, 82),
        _center_vertical_streak(im_196_1, 128, 76),
        _center_vertical_streak(im_196_0.transpose(Image.FLIP_LEFT_RIGHT), 128, 82),
        _center_vertical_streak(im_196_1.transpose(Image.FLIP_TOP_BOTTOM), 128, 76),
    ]
    atlas_ink = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    for t, (x, y) in zip(ink_tiles, [(0, 0), (128, 0), (0, 128), (128, 128)]):
        atlas_ink.paste(t, (x, y))
    textures["mgr_fx_mura_ink"] = atlas_ink

    # 6. mgr_fx_needle_sparks (256x256 Additive 2x2 atlas):
    #    4 distinct spread frames from MGRR multi-needle spark clusters core.eft 057 (0, 4, 8, 13)
    spark_tiles = [
        _to_neutral_additive(core_tex("057", k), (128, 128), pad=6, zero_guard=4, gamma=0.80, boost=1.45)
        for k in (0, 4, 8, 13)
    ]
    textures["mgr_fx_needle_sparks"] = _pack_atlas_2x2(spark_tiles, 128)

    # 7. mgr_fx_idle_arc (1024x512 Additive 8x2 = 16-frame animated atlas, 128x256 per cell):
    #    MGRR authentic idle/active HF blade lightning animation core.eft 051_0..29 (from pl0010/pl1400 201.est).
    #    16 evenly spaced frames at native 1:1 128x256 resolution; shared by both blades via color tinting.
    idle_frames = (0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 29)
    atlas_idle = Image.new("RGBA", (1024, 512), (0, 0, 0, 255))
    for idx, frame_id in enumerate(idle_frames):
        tile = _to_neutral_additive(
            core_tex("051", frame_id),
            (128, 256),
            pad=10,
            zero_guard=4,
            gamma=0.90,
            boost=1.22,
        )
        col = idx % 8
        row = idx // 8
        atlas_idle.paste(tile, (col * 128, row * 256))
    textures["mgr_fx_idle_arc"] = atlas_idle

    return textures


def build_fx_material_specs() -> List[MaterialSpec]:
    """Build ABDM MaterialSpec list for all Stage 4 MGRR FX particle materials (Add + Sun + AlphaBlend)."""
    return [
        MaterialSpec(
            new_name="mgr_fx_hf_slash.mat",
            template_name="flare_di_particleadd.mat",
            tex_map={"Flare_DI.dds": "mgr_fx_hf_slash.dds"},
        ),
        MaterialSpec(
            new_name="mgr_fx_crescent_wave.mat",
            template_name="flare_di_particleadd.mat",
            tex_map={"Flare_DI.dds": "mgr_fx_crescent_wave.dds"},
        ),
        MaterialSpec(
            new_name="mgr_fx_crescent_sun.mat",
            template_name="electric_bolt_sun.mat",
            tex_map={"electric_bolt.dds": "mgr_fx_crescent_wave.dds"},
        ),
        MaterialSpec(
            new_name="mgr_fx_crescent_body.mat",
            template_name="anim_smoke64_lowblend_hc.mat",
            tex_map={"anim_smoke_64.dds": "mgr_fx_crescent_body.dds"},
        ),
        MaterialSpec(
            new_name="mgr_fx_hf_lightning.mat",
            template_name="flare_di_particleadd.mat",
            tex_map={"Flare_DI.dds": "mgr_fx_hf_lightning.dds"},
        ),
        MaterialSpec(
            new_name="mgr_fx_hf_lightning_sun.mat",
            template_name="electric_bolt_sun.mat",
            tex_map={"electric_bolt.dds": "mgr_fx_hf_lightning.dds"},
        ),
        MaterialSpec(
            new_name="mgr_fx_mura_slash.mat",
            template_name="flare_di_particleadd.mat",
            tex_map={"Flare_DI.dds": "mgr_fx_mura_slash.dds"},
        ),
        MaterialSpec(
            new_name="mgr_fx_mura_ink.mat",
            template_name="anim_smoke64_lowblend_hc.mat",
            tex_map={"anim_smoke_64.dds": "mgr_fx_mura_ink.dds"},
        ),
        MaterialSpec(
            new_name="mgr_fx_needle_sparks.mat",
            template_name="flare_di_particleadd.mat",
            tex_map={"Flare_DI.dds": "mgr_fx_needle_sparks.dds"},
        ),
        MaterialSpec(
            new_name="mgr_fx_idle_arc.mat",
            template_name="flare_di_particleadd.mat",
            tex_map={"Flare_DI.dds": "mgr_fx_idle_arc.dds"},
        ),
        MaterialSpec(
            new_name="mgr_fx_idle_arc_sun.mat",
            template_name="electric_bolt_sun.mat",
            tex_map={"electric_bolt.dds": "mgr_fx_idle_arc.dds"},
        ),
    ]


def main() -> int:
    ap = argparse.ArgumentParser(description="Build authentic MGRR FX 3-part textures and patched optimized_dx11.mp.")
    ap.add_argument("--mp-src", default=DEFAULT_MP_BACKUP, help="untouched vanilla optimized_dx11.mp backup")
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="output directory for 3-part bins, previews, and patched .mp")
    args = ap.parse_args()

    parts_dir = os.path.join(args.out_dir, "rpack_parts")
    prev_dir = os.path.join(args.out_dir, "previews")
    os.makedirs(parts_dir, exist_ok=True)
    os.makedirs(prev_dir, exist_ok=True)

    textures = build_mgrr_fx_textures()
    tex_report = {}

    for name, img in textures.items():
        p20, p21, p22 = encode_image_to_3part(img, fmt=FMT_DXT5, dxt5nm=False)
        for suf, blob in (("0x20", p20), ("0x21", p21), ("0x22", p22)):
            with open(os.path.join(parts_dir, f"{name}.{suf}.bin"), "wb") as f:
                f.write(blob)

        dec, hdr = decode_3part_to_image(p20, p21, p22)
        arr = np.array(dec, dtype=np.uint8)
        border_rgb = np.concatenate([arr[0, :, :3], arr[-1, :, :3], arr[:, 0, :3], arr[:, -1, :3]])
        border_a = np.concatenate([arr[0, :, 3], arr[-1, :, 3], arr[:, 0, 3], arr[:, -1, 3]])
        is_blend = name in ("mgr_fx_mura_ink", "mgr_fx_crescent_body")
        is_model_tex = name == "mgr_hf_murasama_ems_dim"
        if is_blend:
            assert int(border_a.max()) == 0, f"{name} AlphaBlend border alpha non-zero: {border_a.max()}"
            bg = np.array([120, 170, 220], dtype=np.float32)
            af = arr[:, :, 3:4].astype(np.float32) / 255.0
            tint = np.array([10, 56, 138], dtype=np.float32) if name == "mgr_fx_crescent_body" else np.array([28, 4, 3], dtype=np.float32)
            comp = (bg * (1.0 - af) + tint * af).astype(np.uint8)
            Image.fromarray(comp, "RGB").save(os.path.join(prev_dir, f"{name}_preview.png"))
        elif is_model_tex:
            Image.fromarray(arr[:, :, :3], "RGB").save(os.path.join(prev_dir, f"{name}_preview.png"))
        else:
            assert int(border_rgb.max()) == 0, f"{name} Additive border RGB non-zero: {border_rgb.max()}"
            Image.fromarray(arr[:, :, :3], "RGB").save(os.path.join(prev_dir, f"{name}_preview.png"))

        tex_report[name] = {
            "width": hdr.width,
            "height": hdr.height,
            "mip_count": hdr.mip_count,
            "len_0x20": len(p20),
            "len_0x21": len(p21),
            "len_0x22": len(p22),
            "border_rgb_max": int(border_rgb.max()),
            "border_alpha_max": int(border_a.max()),
            "rgb_max": int(arr[:, :, :3].max()),
            "alpha_max": int(arr[:, :, 3].max()),
        }
        print(
            f"[FX-TEX] {name:22s} {hdr.width}x{hdr.height} DXT5 mips={hdr.mip_count} "
            f"parts=({len(p20)},{len(p21)},{len(p22)}) "
            f"border_rgb_max={int(border_rgb.max())} border_a_max={int(border_a.max())}"
        )

    # Rebuild optimized_dx11.mp from UNTOUCHED vanilla backup with BOTH:
    #   * 8 blade model materials (HF Blade x4 + Murasama x4 pointing to weapons_PC.rpack mgr_hf_murasama_ems.dds)
    #   * 11 MGRR FX particle materials (Add + Sun + AlphaBlend)
    all_specs = build_blade_model_material_specs() + build_fx_material_specs()
    mp_out = os.path.join(args.out_dir, "optimized_dx11.mp")
    abdm = AbdmFile(args.mp_src)
    patch_info = abdm.write_patched(mp_out, all_specs)

    verify_mp = AbdmFile(mp_out)
    assert [e[0] for e in verify_mp.string_entries] == sorted(e[0] for e in verify_mp.string_entries)
    assert [e[0] for e in verify_mp.material_entries] == sorted(e[0] for e in verify_mp.material_entries)

    verified_mats = {}
    for sp in all_specs:
        verified_mats[sp.new_name] = verify_mp.inspect_material(sp.new_name)

    print(
        f"[MP] Rebuilt {mp_out} from vanilla backup: "
        f"{patch_info['orig_size']:,} -> {patch_info['new_size']:,} B "
        f"(+{len(patch_info['added_materials'])} mats, +{len(patch_info['added_strings'])} strings, sorted OK)"
    )

    rep = {
        "textures": tex_report,
        "abdm_patch": patch_info,
        "verified_materials": verified_mats,
    }
    with open(os.path.join(args.out_dir, "fx_assets_report.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=2, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
