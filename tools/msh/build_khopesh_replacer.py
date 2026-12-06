#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_khopesh_replacer.py -- Build & offline-verify cosmetic-only Chinese Khopesh
(wn_khopesh_a) replacement assets for DL1 Multiplayer / Be-the-Zombie (VAC-safe) branch.

Produces TWO independent self-contained blade variants (Plan A: single-slot 2-choice):
  1. hf_blade    : MGRR pl1012 (HF Blade)
  2. hf_murasama : MGRR pl3005 (HF Murasama, crimson anodized emissive)

For EACH blade variant, builds and verifies:
  - World/3P mesh replacement : common_meshes_PC.rpack -> wn_khopesh_a
  - 1P HQ + damaged meshes    : weapons_PC.rpack -> wn_khopesh_a_hq,
                                wn_khopesh_a_dm_a_hq, wn_khopesh_a_dm_b_hq
      * Replaces wn_khopesh_a body submesh with single-handed grip-aligned MGRR sword
      * Collapses all 9 blueprint attachment submeshes (acid..poison, stride 20) to
        zero-area degenerate triangles at origin (0 pixels, zero empty-buffer risk)
        while preserving all bone nodes (holder, dtrailstart1/end1, oh_box01..04, pierce)
        so vanilla elemental VFX still render cleanly.
      * Overwrites all 16 wn_khopesh_a_{leather,metal}{,_2}{,_hl,_blood,_blood_hl}.mat
        slots in-place (NUL-padded, zero fixup shifts) so both Default & wn_khopesh_a_hq_2
        skins resolve to the blade's custom material.
  - Per-blade 3-part textures : 2 textures for hf_blade / 4 textures for hf_murasama
  - Per-blade ABDM material   : patched optimized_dx11.mp (+4 materials for that blade only)
  - 256x256 BC3 shop preview  : replaces wn_khopesh_a#default & wn_khopesh_a#wn_khopesh_a_hq_2
  - Orthographic alignment comparison PNGs (full + zoomed grip around holder bone)

Never writes into the game directory; all source archives are read-only inputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import sys
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS_DIR = os.path.normpath(os.path.join(HERE, ".."))
for sub in (HERE, os.path.join(TOOLS_DIR, "rp6"), os.path.join(TOOLS_DIR, "tex"), os.path.join(TOOLS_DIR, "ui")):
    if sub not in sys.path:
        sys.path.insert(0, sub)

import msh_io  # noqa: E402
import transplant as tr  # noqa: E402
import transplant_hq as hq  # noqa: E402
import build_murasama as bm  # noqa: E402
import rpack  # noqa: E402
import build_blade_textures as btex  # noqa: E402
import mp_mat  # noqa: E402
import rp6_tex  # noqa: E402
import make_shop_preview as shop  # noqa: E402

KHOPESH_WORLD_NAME = "wn_khopesh_a"
KHOPESH_HQ_NAMES = ("wn_khopesh_a_hq", "wn_khopesh_a_dm_a_hq", "wn_khopesh_a_dm_b_hq")
KHOPESH_BODY_NODE = "wn_khopesh_a"
KHOPESH_ATTACHMENT_NODES = (
    "acid",
    "critical",
    "critical_damage",
    "damage",
    "duralibity",
    "electric",
    "fire",
    "freeze",
    "poison",
)
KHOPESH_MAT_RE = re.compile(
    r"^wn_khopesh_a_(?:leather|metal)(?:_2)?(?P<suf>|_hl|_blood|_blood_hl)\.mat$"
)

# Single-handed Chinese Khopesh grip calibration (measured against wn_khopesh_a_hq):
#   vanilla khopesh leather handle Y in [-0.0783, +0.1088], metal Y in [-0.0981, +0.8696]
#   holder bone at (0, 0, 0); near-holder (|Y|<0.04) handle center Z = +0.0074
BLADE_SPECS = {
    "hf_blade": {
        "mat_prefix": "mgr_hf_blade",
        "scale": 0.78,
        "target_guard_y": 0.115,  # guard_lo right above vanilla leather wrap top (+0.109)
        "rotate_deg": -57.0,
        "preview_span": 218,
        "tex_names": ("mgr_hf_blade_dif", "mgr_hf_blade_nrm"),
    },
    "hf_murasama": {
        "mat_prefix": "mgr_hf_murasama",
        "scale": 0.74,
        "target_guard_y": 0.118,  # elliptical tsuba median right above vanilla leather wrap
        "rotate_deg": -57.0,
        "preview_span": 218,
        "tex_names": (
            "mgr_hf_murasama_dif",
            "mgr_hf_murasama_nrm",
            "mgr_hf_murasama_spc",
            "mgr_hf_murasama_ems",
        ),
    },
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_bytes(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def make_degenerate_vdecl0_vertex() -> bytes:
    """Build 1 mathematically valid stride-20 (vdecl0) vertex at origin (0,0,0,1).

    Layout observed on wn_khopesh_a_hq vdecl[0] (20 B):
      +00 (8 B): FLOAT16_4 POSITION  (0, 0, 0, 1.0)
      +08 (4 B): BYTE4N    NORMAL    (0, 0, 127, 127)
      +12 (4 B): FLOAT16_2 TEXCOORD0 (0, 0)
      +16 (4 B): BYTE4N    TANGENT   (127, 0, 0, 127)
    """
    v = struct.pack(
        "<4ebbbB2ebbbB",
        0.0, 0.0, 0.0, 1.0,
        0, 0, 127, 127,
        0.0, 0.0,
        127, 0, 0, 127,
    )
    assert len(v) == 20
    return v


def measure_khopesh_grip_center(p3: bytes, body_g: dict) -> Tuple[np.ndarray, np.ndarray]:
    """Extract vanilla khopesh body positions and near-holder (|Y|<0.04) grip X/Z center."""
    pos = hq.extract_body_positions(p3, body_g)
    near_holder = np.abs(pos[:, 1]) < 0.04
    assert np.any(near_holder), "No vertices near holder bone on wn_khopesh_a_hq"
    grip_center = pos[near_holder].mean(axis=0)
    return pos, grip_center


def transform_mgrr_to_khopesh(
    blade_id: str,
    mgrr: dict,
    carrier_grip_center: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict]:
    """Rotate, scale, and single-hand grip-anchor MGRR blade to wn_khopesh_a_hq."""
    cfg = BLADE_SPECS[blade_id]
    scale = float(cfg["scale"])
    target_guard_y = float(cfg["target_guard_y"])

    R = tr.R_WORLD_TO_CARRIER
    V_rot = (R.dot(mgrr["verts"].T)).T

    if blade_id == "hf_murasama":
        tsuba_mask = np.abs(V_rot[:, 0]) > 0.035
        if not np.any(tsuba_mask):
            raise RuntimeError("Could not locate Murasama tsuba vertices (|x| > 0.035)")
        src_guard_y = float(np.median(V_rot[tsuba_mask, 1]))
        grip_mask = (V_rot[:, 1] >= src_guard_y - 0.18) & (V_rot[:, 1] <= src_guard_y - 0.025)
    else:
        feat = tr.features(V_rot, 1, (0, 2))
        assert feat["guard_lo"] is not None, "Could not locate pl1012 guard_lo"
        src_guard_y = float(feat["guard_lo"])
        grip_mask = (V_rot[:, 1] >= src_guard_y - 0.18) & (V_rot[:, 1] <= src_guard_y - 0.02)

    assert np.any(grip_mask), f"Empty hand-grip mask for {blade_id}"
    src_grip_x = float(np.median(V_rot[grip_mask, 0]))
    src_grip_z = float(np.median(V_rot[grip_mask, 2]))

    tx = float(carrier_grip_center[0]) - scale * src_grip_x
    ty = target_guard_y - scale * src_guard_y
    tz = float(carrier_grip_center[2]) - scale * src_grip_z
    t = np.array([tx, ty, tz], dtype=np.float64)

    new_P = scale * V_rot + t[None, :]
    N_rot = (R.dot(mgrr["normals"].T)).T
    new_I = mgrr["tris"].reshape(-1).astype(np.int64)
    new_N, new_T, new_B, fixed_n, fixed_t = bm.sanitize_normals_and_tangents(
        new_P, N_rot, new_I, mgrr["uv"]
    )

    info = {
        "blade_id": blade_id,
        "scale": scale,
        "translation": [round(float(x), 6) for x in t],
        "src_guard_y": round(src_guard_y, 6),
        "target_guard_y": round(target_guard_y, 6),
        "carrier_grip_center_xz": [round(float(carrier_grip_center[0]), 6), round(float(carrier_grip_center[2]), 6)],
        "new_bbox_min": [round(float(x), 6) for x in new_P.min(axis=0)],
        "new_bbox_max": [round(float(x), 6) for x in new_P.max(axis=0)],
        "new_total_length_m": round(float(new_P[:, 1].max() - new_P[:, 1].min()), 6),
        "sanitized_normals": fixed_n,
        "sanitized_tangents": fixed_t,
    }
    return new_P, new_N, new_T, new_B, info


def patch_khopesh_materials_inplace(p0_buf: bytearray, img: msh_io.MeshImage, mat_prefix: str) -> List[Tuple[int, str, str]]:
    """Overwrite all 16 wn_khopesh_a_{leather,metal}{,_2}{,_hl,_blood,_blood_hl}.mat slots in-place."""
    md_off = msh_io.ptr_target(img.header.p("m_MaterialsDatabase"))
    mm = msh_io.MeshMaterial(bytes(p0_buf[md_off:md_off + msh_io.MESHMATERIAL_SIZE]))
    slots_off = msh_io.ptr_target(mm.material_slot_raw)
    slots = msh_io.MaterialSlots(bytes(p0_buf[slots_off:slots_off + mm.material_count * msh_io.MATERIALSLOT_SIZE]))

    patched: List[Tuple[int, str, str]] = []
    seen_offsets = set()
    for idx, sl in enumerate(slots.items):
        noff = msh_io.ptr_target(sl.name_raw)
        if noff is None or noff in seen_offsets:
            continue
        end = p0_buf.index(b"\x00", noff)
        old_text = bytes(p0_buf[noff:end]).decode("ascii")
        m = KHOPESH_MAT_RE.match(old_text)
        if not m:
            continue
        seen_offsets.add(noff)
        suf = m.group("suf")
        new_text = f"{mat_prefix}{suf}.mat"
        old_cap = (end - noff) + 1  # incl. NUL
        new_raw = new_text.encode("ascii") + b"\x00"
        if len(new_raw) > old_cap:
            raise ValueError(
                f"Material {new_text!r} ({len(new_raw)} B) exceeds slot {old_text!r} ({old_cap} B)"
            )
        p0_buf[noff:noff + old_cap] = new_raw.ljust(old_cap, b"\x00")
        patched.append((idx, old_text, new_text))

    if len(patched) != 16:
        raise RuntimeError(f"Expected 16 khopesh material slots, patched {len(patched)}: {patched}")
    return patched


def verify_khopesh_materials(p0_new: bytes, mat_prefix: str) -> Tuple[bool, bool]:
    """Confirm all 16 khopesh slots map to mat_prefix*.mat and shadow_caster.mat is intact."""
    img = msh_io.parse_part(msh_io.PART_MESH, p0_new)
    md_off = msh_io.ptr_target(img.header.p("m_MaterialsDatabase"))
    mm = msh_io.MeshMaterial(p0_new[md_off:md_off + msh_io.MESHMATERIAL_SIZE])
    slots_off = msh_io.ptr_target(mm.material_slot_raw)
    slots = msh_io.MaterialSlots(p0_new[slots_off:slots_off + mm.material_count * msh_io.MATERIALSLOT_SIZE])

    names = []
    for sl in slots.items:
        noff = msh_io.ptr_target(sl.name_raw)
        end = p0_new.index(b"\x00", noff)
        names.append(p0_new[noff:end].decode("ascii"))

    valid_targets = {f"{mat_prefix}{suf}.mat" for suf in ("", "_hl", "_blood", "_blood_hl")}
    matched_new = sum(1 for n in names if n in valid_targets)
    leftover_old = sum(1 for n in names if KHOPESH_MAT_RE.match(n))
    has_shadow = ("shadow_caster.mat" in names)
    return (matched_new == 16 and leftover_old == 0), has_shadow


def build_world_mesh(
    orig_parts: Sequence[bytes],
    new_P: np.ndarray,
    new_N: np.ndarray,
    new_UV: np.ndarray,
    new_T: np.ndarray,
    new_B: np.ndarray,
    new_I: np.ndarray,
    mat_prefix: str,
) -> Tuple[List[bytes], dict]:
    """Replace wn_khopesh_a in common_meshes_PC.rpack (1 submesh, 3 surfaces)."""
    p0_o, p1_o, p2_o, p3_o, p4_o = orig_parts
    img_o = msh_io.parse_part(msh_io.PART_MESH, p0_o)
    decls_o = hq.parse_vdecls(p0_o, img_o)
    groups_o = hq.parse_submeshes(p0_o, img_o, decls_o, len(p3_o), len(p4_o))
    assert len(groups_o) == 1 and groups_o[0]["name"] == KHOPESH_BODY_NODE
    bg_o = groups_o[0]
    assert bg_o["stride"] == 32 and bg_o["surf_cnt"] == 3

    new_v_cnt = new_P.shape[0]
    p3_n = tr.build_vertex_stream(new_P, new_N, new_UV, new_T, new_B, weights_mode="carrier")
    assert len(p3_n) == new_v_cnt * 32

    degen_tri = struct.pack("<3H", 0, 0, 0)
    idx_bytes = struct.pack("<%dH" % new_I.size, *[int(x) for x in new_I])
    # surf0 (old leather) = 1 degenerate tri; surf1 (metal) & surf2 (shadow_caster) = full blade
    new_icnts = [3, int(new_I.size), int(new_I.size)]
    p4_raw = degen_tri + idx_bytes + idx_bytes
    p4_n = p4_raw + b"\x00" * (hq.align_up(len(p4_raw), 4) - len(p4_raw))

    p0_buf = bytearray(p0_o)
    pmin = new_P.min(axis=0)
    pmax = new_P.max(axis=0)
    b_org = 0.5 * (pmin + pmax)
    b_sp = 0.5 * (pmax - pmin)
    struct.pack_into(
        "<6f", p0_buf, bg_o["node_off"] + 0x60,
        float(b_org[0]), float(b_org[1]), float(b_org[2]),
        float(b_sp[0]), float(b_sp[1]), float(b_sp[2]),
    )
    struct.pack_into("<I", p0_buf, bg_o["rg_off"] + 0x28, new_v_cnt)
    struct.pack_into("<3I", p0_buf, bg_o["icnt_off"], new_icnts[0], new_icnts[1], new_icnts[2])
    patched_mats = patch_khopesh_materials_inplace(p0_buf, img_o, mat_prefix)

    p0_n = bytes(p0_buf)
    new_parts = [p0_n, p1_o, p2_o, p3_n, p4_n]

    # Verification
    fx = msh_io.parse_part(msh_io.PART_FIXUPS, p2_o)
    img_n = msh_io.parse_part(msh_io.PART_MESH, p0_n)
    decls_n = hq.parse_vdecls(p0_n, img_n)
    groups_n = hq.parse_submeshes(p0_n, img_n, decls_n, len(p3_n), len(p4_n))
    bg_n = groups_n[0]

    ptr_untouched = all(p0_n[po:po + 8] == p0_o[po:po + 8] for po in fx.pointer_resolve_offsets)
    rt = [msh_io.parse_part(i, d, 32).to_bytes() == d for i, d in enumerate(new_parts)]
    vcheck = bm.validate_dlvertex32_slice(p3_n, bg_n["v_cnt"])
    mats_ok, shadow_ok = verify_khopesh_materials(p0_n, mat_prefix)

    s0 = struct.unpack_from("<3H", p4_n, 0)
    s1 = np.array(struct.unpack_from("<%dH" % new_icnts[1], p4_n, 6), dtype=np.int64)
    s2 = np.array(struct.unpack_from("<%dH" % new_icnts[2], p4_n, 6 + new_icnts[1] * 2), dtype=np.int64)

    checks = {
        "part00_size_unchanged": (len(p0_n) == len(p0_o) == fx.memory_size),
        "part01_byte_identical": (p1_o == new_parts[1]),
        "part02_byte_identical": (p2_o == new_parts[2]),
        "all_pointer_slots_untouched": ptr_untouched,
        "msh_io_roundtrip_all_5": all(rt),
        "unique_name_preserved": (img_n.name == img_o.name),
        "part03_align_32": (len(p3_n) % 32 == 0),
        "part04_align_4": (len(p4_n) % 4 == 0),
        "vcount_exact": (bg_n["v_cnt"] == new_v_cnt),
        "icnts_exact": (bg_n["icnts"] == new_icnts),
        "surf0_degenerate_zero": (s0 == (0, 0, 0)),
        "surf1_surf2_indices_valid": bool(s1.min() >= 0 and s1.max() < new_v_cnt and np.array_equal(s1, s2)),
        "materials_16_patched": mats_ok,
        "shadow_caster_intact": shadow_ok,
        "pos_finite": vcheck["pos_finite"],
        "uv_finite": vcheck["uv_finite"],
        "nrm_unit_ok": vcheck["nrm_unit_ok"],
        "tan_unit_ok": vcheck["tan_unit_ok"],
        "nt_orthogonal_ok": vcheck["nt_orthogonal_ok"],
    }
    assert all(checks.values()), f"World mesh verification failed: {checks}"

    return new_parts, {
        "sizes_orig": [len(x) for x in orig_parts],
        "sizes_new": [len(x) for x in new_parts],
        "sha256_new": [sha256_bytes(x) for x in new_parts],
        "vertex_count": new_v_cnt,
        "icnts": new_icnts,
        "patched_materials_count": len(patched_mats),
        "checks": checks,
        "all_passed": all(checks.values()),
    }


def build_hq_mesh(
    mesh_name: str,
    orig_parts: Sequence[bytes],
    new_P: np.ndarray,
    new_N: np.ndarray,
    new_UV: np.ndarray,
    new_T: np.ndarray,
    new_B: np.ndarray,
    new_I: np.ndarray,
    mat_prefix: str,
) -> Tuple[List[bytes], dict]:
    """Replace wn_khopesh_a body and hide all 9 blueprint attachment submeshes on HQ/damaged meshes."""
    p0_o, p1_o, p2_o, p3_o, p4_o = orig_parts
    img_o = msh_io.parse_part(msh_io.PART_MESH, p0_o)
    decls_o = hq.parse_vdecls(p0_o, img_o)
    groups_o = hq.parse_submeshes(p0_o, img_o, decls_o, len(p3_o), len(p4_o))
    assert len(groups_o) == 10, f"Expected 10 submeshes in {mesh_name}, got {len(groups_o)}"

    body_idx = None
    for idx, g in enumerate(groups_o):
        if g["name"] == KHOPESH_BODY_NODE:
            body_idx = idx
        else:
            assert g["name"] in KHOPESH_ATTACHMENT_NODES, f"Unexpected submesh {g['name']!r}"
            assert g["stride"] == 20 and g["vdecl_idx"] == 0, g
    assert body_idx is not None
    body_g = groups_o[body_idx]
    assert body_g["stride"] == 32 and body_g["surf_cnt"] == 3

    # Build collapsed attachment vertex/index templates
    degen_v0 = make_degenerate_vdecl0_vertex()
    degen_v0_padded = degen_v0 + b"\x00" * (hq.SUBMESH_VBUF_ALIGN - len(degen_v0))
    assert len(degen_v0_padded) == hq.SUBMESH_VBUF_ALIGN

    # Build new body vertex/index buffers
    new_v_cnt = new_P.shape[0]
    body_v_raw = tr.build_vertex_stream(new_P, new_N, new_UV, new_T, new_B, weights_mode="carrier")
    assert len(body_v_raw) == new_v_cnt * 32
    body_v_padded = body_v_raw + b"\x00" * (hq.align_up(len(body_v_raw), hq.SUBMESH_VBUF_ALIGN) - len(body_v_raw))

    degen_tri = struct.pack("<3H", 0, 0, 0)
    idx_bytes = struct.pack("<%dH" % new_I.size, *[int(x) for x in new_I])
    body_icnts = [3, int(new_I.size), int(new_I.size)]
    body_i_raw = degen_tri + idx_bytes + idx_bytes
    body_i_padded = body_i_raw + b"\x00" * (hq.align_up(len(body_i_raw), hq.SUBMESH_IBUF_ALIGN) - len(body_i_raw))

    # Reassemble part03 and part04 across all 10 submeshes
    p3_chunks: List[bytes] = []
    p4_chunks: List[bytes] = []
    new_v_offsets: Dict[int, int] = {}
    new_i_offsets: Dict[int, int] = {}
    new_v_counts: Dict[int, int] = {}
    new_icnts_map: Dict[int, List[int]] = {}
    cur_v = 0
    cur_i = 0

    for idx, g in enumerate(groups_o):
        new_v_offsets[idx] = cur_v
        new_i_offsets[idx] = cur_i
        if idx == body_idx:
            p3_chunks.append(body_v_padded)
            cur_v += len(body_v_padded)
            p4_chunks.append(body_i_padded)
            cur_i += len(body_i_padded)
            new_v_counts[idx] = new_v_cnt
            new_icnts_map[idx] = list(body_icnts)
        else:
            # Collapse blueprint attachment submesh to 1 valid vertex + 1 degenerate tri per surface
            scnt = g["surf_cnt"]
            att_i_raw = degen_tri * scnt
            att_i_padded = att_i_raw + b"\x00" * (hq.align_up(len(att_i_raw), hq.SUBMESH_IBUF_ALIGN) - len(att_i_raw))
            p3_chunks.append(degen_v0_padded)
            cur_v += len(degen_v0_padded)
            p4_chunks.append(att_i_padded)
            cur_i += len(att_i_padded)
            new_v_counts[idx] = 1
            new_icnts_map[idx] = [3] * scnt

    p3_n = b"".join(p3_chunks)
    p4_n = b"".join(p4_chunks)

    # Patch part00 in-place (exact same byte length, zero pointer shifts)
    p0_buf = bytearray(p0_o)
    pmin = new_P.min(axis=0)
    pmax = new_P.max(axis=0)
    b_org = 0.5 * (pmin + pmax)
    b_sp = 0.5 * (pmax - pmin)

    for idx, g in enumerate(groups_o):
        rg_off = g["rg_off"]
        struct.pack_into("<I", p0_buf, rg_off + 0x18, new_v_offsets[idx])
        struct.pack_into("<I", p0_buf, rg_off + 0x28, new_v_counts[idx])
        struct.pack_into("<I", p0_buf, rg_off + 0x2C, new_i_offsets[idx])
        ic = new_icnts_map[idx]
        struct.pack_into("<%dI" % len(ic), p0_buf, g["icnt_off"], *ic)
        if idx == body_idx:
            struct.pack_into(
                "<6f", p0_buf, g["node_off"] + 0x60,
                float(b_org[0]), float(b_org[1]), float(b_org[2]),
                float(b_sp[0]), float(b_sp[1]), float(b_sp[2]),
            )
        else:
            struct.pack_into(
                "<6f", p0_buf, g["node_off"] + 0x60,
                0.0, 0.0, 0.0, 0.001, 0.001, 0.001,
            )

    patched_mats = patch_khopesh_materials_inplace(p0_buf, img_o, mat_prefix)
    p0_n = bytes(p0_buf)
    new_parts = [p0_n, p1_o, p2_o, p3_n, p4_n]

    # Comprehensive verification
    fx = msh_io.parse_part(msh_io.PART_FIXUPS, p2_o)
    img_n = msh_io.parse_part(msh_io.PART_MESH, p0_n)
    decls_n = hq.parse_vdecls(p0_n, img_n)
    groups_n = hq.parse_submeshes(p0_n, img_n, decls_n, len(p3_n), len(p4_n))

    ptr_untouched = all(p0_n[po:po + 8] == p0_o[po:po + 8] for po in fx.pointer_resolve_offsets)
    rt = [msh_io.parse_part(i, d, 32).to_bytes() == d for i, d in enumerate(new_parts)]
    mats_ok, shadow_ok = verify_khopesh_materials(p0_n, mat_prefix)

    bg_n = groups_n[body_idx]
    body_slice = p3_n[bg_n["v_byte_off"]:bg_n["v_byte_off"] + bg_n["v_cnt"] * 32]
    vcheck = bm.validate_dlvertex32_slice(body_slice, bg_n["v_cnt"])

    att_collapsed_ok = True
    for idx, gn in enumerate(groups_n):
        if idx == body_idx:
            continue
        if gn["v_cnt"] != 1 or any(c != 3 for c in gn["icnts"]):
            att_collapsed_ok = False
        tot_i = sum(gn["icnts"])
        raw_i = struct.unpack_from("<%dH" % tot_i, p4_n, gn["i_byte_off"])
        if any(x != 0 for x in raw_i):
            att_collapsed_ok = False

    bi_off = bg_n["i_byte_off"]
    s0 = struct.unpack_from("<3H", p4_n, bi_off)
    s1 = np.array(struct.unpack_from("<%dH" % body_icnts[1], p4_n, bi_off + 6), dtype=np.int64)
    s2 = np.array(struct.unpack_from("<%dH" % body_icnts[2], p4_n, bi_off + 6 + body_icnts[1] * 2), dtype=np.int64)

    checks = {
        "part00_size_unchanged": (len(p0_n) == len(p0_o) == fx.memory_size),
        "part01_byte_identical": (p1_o == new_parts[1]),
        "part02_byte_identical": (p2_o == new_parts[2]),
        "all_pointer_slots_untouched": ptr_untouched,
        "msh_io_roundtrip_all_5": all(rt),
        "unique_name_preserved": (img_n.name == img_o.name),
        "part03_align_160": (len(p3_n) % hq.SUBMESH_VBUF_ALIGN == 0),
        "part04_align_4": (len(p4_n) % hq.SUBMESH_IBUF_ALIGN == 0),
        "submesh_count_10": (len(groups_n) == 10),
        "attachments_9_collapsed": att_collapsed_ok,
        "body_vcount_exact": (bg_n["v_cnt"] == new_v_cnt),
        "body_icnts_exact": (bg_n["icnts"] == body_icnts),
        "surf0_degenerate_zero": (s0 == (0, 0, 0)),
        "surf1_surf2_indices_valid": bool(s1.min() >= 0 and s1.max() < new_v_cnt and np.array_equal(s1, s2)),
        "materials_16_patched": mats_ok,
        "shadow_caster_intact": shadow_ok,
        "pos_finite": vcheck["pos_finite"],
        "uv_finite": vcheck["uv_finite"],
        "nrm_unit_ok": vcheck["nrm_unit_ok"],
        "tan_unit_ok": vcheck["tan_unit_ok"],
        "nt_orthogonal_ok": vcheck["nt_orthogonal_ok"],
    }
    assert all(checks.values()), f"HQ mesh {mesh_name} verification failed: {checks}"

    return new_parts, {
        "mesh_name": mesh_name,
        "sizes_orig": [len(x) for x in orig_parts],
        "sizes_new": [len(x) for x in new_parts],
        "sha256_new": [sha256_bytes(x) for x in new_parts],
        "body_vertex_count": new_v_cnt,
        "body_icnts": body_icnts,
        "collapsed_attachments": len(KHOPESH_ATTACHMENT_NODES),
        "patched_materials_count": len(patched_mats),
        "checks": checks,
        "all_passed": all(checks.values()),
    }


def render_comparison_png(
    carrier_pos: np.ndarray,
    carrier_tris_s0: np.ndarray,
    carrier_tris_s1: np.ndarray,
    new_pos: np.ndarray,
    new_tris: np.ndarray,
    blade_label: str,
    xf_info: dict,
    out_png: str,
) -> None:
    """Render a 4-panel orthographic alignment verification PNG (Y-Z side views + zoomed grip).

    Panels:
      1. Carrier wn_khopesh_a_hq (leather grip orange, steel blade cyan)
      2. Transplanted blade (white/red)
      3. Full overlay (carrier + transplant + holder bone crosshair)
      4. Zoomed grip around holder bone Y in [-0.22, +0.24] (checks hand/guard fit)
    """
    W, H = 1600, 900
    img = Image.new("RGB", (W, H), (18, 20, 26))
    draw = ImageDraw.Draw(img)

    # Full-view bounds (Y horizontal, Z vertical; +Y right = tip, +Z up = cutting edge)
    y_min = min(float(carrier_pos[:, 1].min()), float(new_pos[:, 1].min())) - 0.06
    y_max = max(float(carrier_pos[:, 1].max()), float(new_pos[:, 1].max())) + 0.06
    z_min = min(float(carrier_pos[:, 2].min()), float(new_pos[:, 2].min())) - 0.06
    z_max = max(float(carrier_pos[:, 2].max()), float(new_pos[:, 2].max())) + 0.06

    def draw_wire(pts, tris, box, y0, y1, z0, z1, color, step=1):
        bx0, by0, bx1, by1 = box
        bw, bh = bx1 - bx0 - 24, by1 - by0 - 44
        sx = bw / max(1e-6, y1 - y0)
        sz = bh / max(1e-6, z1 - z0)
        sc = min(sx, sz)
        oy = bx0 + 12 + 0.5 * (bw - (y1 - y0) * sc)
        oz = by0 + 32 + 0.5 * (bh - (z1 - z0) * sc)

        def proj(p):
            px = oy + (p[1] - y0) * sc
            py = oz + (z1 - p[2]) * sc
            return (px, py)

        # Draw holder bone crosshair at (Y=0, Z=0)
        hx, hz = proj((0.0, 0.0, 0.0))
        if bx0 < hx < bx1 and by0 + 24 < hz < by1:
            draw.line([(hx - 14, hz), (hx + 14, hz)], fill=(80, 220, 120), width=1)
            draw.line([(hx, hz - 14), (hx, hz + 14)], fill=(80, 220, 120), width=1)

        tri = tris.reshape(-1, 3)
        for k in range(0, tri.shape[0], step):
            a, b, c = int(tri[k, 0]), int(tri[k, 1]), int(tri[k, 2])
            pa, pb, pc = proj(pts[a]), proj(pts[b]), proj(pts[c])
            draw.line([pa, pb, pc, pa], fill=color, width=1)

    panels = [
        ("1. Vanilla wn_khopesh_a_hq (orange=leather grip, cyan=blade, green+=holder)", (20, 48, 790, 448)),
        (f"2. Transplant: {blade_label} (len={xf_info['new_total_length_m']:.3f}m, scale={xf_info['scale']:.2f})", (810, 48, 1580, 448)),
        ("3. Full Y-Z Overlay (+Y=tip right, +Z=cutting edge up)", (20, 468, 790, 880)),
        ("4. Zoomed Grip Overlay around holder (Y in [-0.22, +0.24], Z in [-0.09, +0.09])", (810, 468, 1580, 880)),
    ]

    header = (
        f"wn_khopesh_a -> {blade_label}  |  guard_Y={xf_info['target_guard_y']:+.3f}m  "
        f"butt_Y={xf_info['new_bbox_min'][1]:+.3f}m  tip_Y={xf_info['new_bbox_max'][1]:+.3f}m  "
        f"(vanilla khopesh: butt=-0.098m, leather_top=+0.109m, tip=+0.870m)"
    )
    draw.text((24, 14), header, fill=(235, 240, 250))

    blade_col = (240, 85, 85) if "Murasama" in blade_label else (110, 210, 255)
    for idx, (title, box) in enumerate(panels):
        draw.rectangle(box, outline=(62, 70, 88), width=1)
        draw.text((box[0] + 10, box[1] + 6), title, fill=(210, 218, 232))
        if idx == 0:
            draw_wire(carrier_pos, carrier_tris_s1, box, y_min, y_max, z_min, z_max, (80, 185, 220))
            draw_wire(carrier_pos, carrier_tris_s0, box, y_min, y_max, z_min, z_max, (255, 165, 65))
        elif idx == 1:
            draw_wire(new_pos, new_tris, box, y_min, y_max, z_min, z_max, blade_col)
        elif idx == 2:
            draw_wire(carrier_pos, carrier_tris_s1, box, y_min, y_max, z_min, z_max, (65, 95, 120))
            draw_wire(carrier_pos, carrier_tris_s0, box, y_min, y_max, z_min, z_max, (220, 130, 45))
            draw_wire(new_pos, new_tris, box, y_min, y_max, z_min, z_max, blade_col)
        else:
            draw_wire(carrier_pos, carrier_tris_s1, box, -0.22, 0.24, -0.09, 0.09, (75, 110, 140))
            draw_wire(carrier_pos, carrier_tris_s0, box, -0.22, 0.24, -0.09, 0.09, (255, 165, 65))
            draw_wire(new_pos, new_tris, box, -0.22, 0.24, -0.09, 0.09, blade_col)

    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    img.save(out_png)


def build_variant_materials_and_textures(
    blade_id: str,
    pl1012_tex_dir: str,
    pl3005_tex_dir: str,
    mp_src: str,
    out_dir: str,
) -> dict:
    """Build per-blade 3-part textures and per-blade ABDM optimized_dx11.mp."""
    tex_dir = os.path.join(out_dir, "textures")
    mat_dir = os.path.join(out_dir, "materials")
    dec_dir = os.path.join(out_dir, "decoded_verify")
    for d in (tex_dir, mat_dir, dec_dir):
        os.makedirs(d, exist_ok=True)

    if blade_id == "hf_blade":
        maps = btex.prepare_hf_blade_maps(pl1012_tex_dir)
        all_specs = btex.build_material_specs()
        specs = [s for s in all_specs if s.new_name.startswith("mgr_hf_blade")]
    else:
        maps = btex.prepare_murasama_maps(pl3005_tex_dir)
        all_specs = btex.build_material_specs()
        specs = [s for s in all_specs if s.new_name.startswith("mgr_hf_murasama")]

    assert len(specs) == 4, specs
    tex_report = {}
    for name, (img, fmt, is_dxt5nm) in maps.items():
        p20, p21, p22 = rp6_tex.encode_image_to_3part(img, fmt=fmt, dxt5nm=is_dxt5nm)
        write_bytes(os.path.join(tex_dir, f"{name}.0x20.bin"), p20)
        write_bytes(os.path.join(tex_dir, f"{name}.0x21.bin"), p21)
        write_bytes(os.path.join(tex_dir, f"{name}.0x22.bin"), p22)
        dec, hdr = rp6_tex.decode_3part_to_image(p20, p21, p22)
        dec_arr = np.array(dec, dtype=np.uint8)
        Image.fromarray(dec_arr[:, :, :3], "RGB").save(os.path.join(dec_dir, f"{name}_rgb.png"))
        tex_report[name] = {
            "width": hdr.width,
            "height": hdr.height,
            "mips": hdr.mip_count,
            "sizes": [len(p20), len(p21), len(p22)],
            "p21_endswith_p22": p21.endswith(p22),
        }
        assert p21.endswith(p22)

    mp_out = os.path.join(mat_dir, "optimized_dx11.mp")
    abdm = mp_mat.AbdmFile(mp_src)
    patch_info = abdm.write_patched(mp_out, specs)

    verify_mp = mp_mat.AbdmFile(mp_out)
    assert [e[0] for e in verify_mp.string_entries] == sorted(e[0] for e in verify_mp.string_entries)
    assert [e[0] for e in verify_mp.material_entries] == sorted(e[0] for e in verify_mp.material_entries)
    verified_mats = {s.new_name: verify_mp.inspect_material(s.new_name) for s in specs}

    return {
        "textures": tex_report,
        "abdm_patch": patch_info,
        "abdm_verified_materials": verified_mats,
        "mp_out": mp_out,
    }


def build_variant_preview(
    blade_id: str,
    render_png: str,
    out_dir: str,
) -> dict:
    """Build 256x256 BC3 3-part shop preview & decoded verification PNG."""
    cfg = BLADE_SPECS[blade_id]
    prev_dir = os.path.join(out_dir, "shop_preview")
    os.makedirs(prev_dir, exist_ok=True)

    src_img = Image.open(render_png)
    matted = shop.matte_render(src_img)
    composed = shop.compose_preview(
        matted,
        rotate_deg=float(cfg["rotate_deg"]),
        target_span=int(cfg["preview_span"]),
    )
    p0, p1, p2 = shop.build_texture_parts(composed)
    write_bytes(os.path.join(prev_dir, "preview.0x20.bin"), p0)
    write_bytes(os.path.join(prev_dir, "preview.0x21.bin"), p1)
    write_bytes(os.path.join(prev_dir, "preview.0x22.bin"), p2)

    dec_rgba = shop.decode_bc3(p1, shop.TEX_SIZE, shop.TEX_SIZE)
    dec_png = os.path.join(prev_dir, f"{blade_id}_shop_decoded_256.png")
    Image.fromarray(dec_rgba, "RGBA").save(dec_png)

    # Also save dark-bg presentation composite for easy visual review
    bg = Image.new("RGBA", (shop.TEX_SIZE, shop.TEX_SIZE), (26, 30, 38, 255))
    comp = Image.alpha_composite(bg, Image.fromarray(dec_rgba, "RGBA")).convert("RGB")
    comp_png = os.path.join(prev_dir, f"{blade_id}_shop_preview_darkbg.png")
    comp.save(comp_png)

    assert len(p0) == shop.PART0_SIZE and len(p1) == shop.PART1_SIZE and len(p2) == shop.PART2_SIZE
    assert p1.endswith(p2)
    return {
        "sizes": [len(p0), len(p1), len(p2)],
        "sha256": [sha256_bytes(p0), sha256_bytes(p1), sha256_bytes(p2)],
        "decoded_png": dec_png,
        "darkbg_png": comp_png,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Chinese Khopesh MP cosmetic replacement assets (HF Blade + HF Murasama).")
    ap.add_argument("--common-rpack", required=True, help="Vanilla common_meshes_PC.rpack (read-only)")
    ap.add_argument("--weapons-rpack", required=True, help="Vanilla weapons_PC.rpack (read-only)")
    ap.add_argument("--mp-src", required=True, help="Vanilla optimized_dx11.mp (read-only)")
    ap.add_argument("--pl1012-json", required=True, help="Exported pl1012_ha.json")
    ap.add_argument("--pl3005-json", required=True, help="Exported pl3005_item.json")
    ap.add_argument("--pl1012-tex-dir", required=True, help="Unpacked pl1012 textures directory")
    ap.add_argument("--pl3005-tex-dir", required=True, help="Unpacked pl3005 textures directory")
    ap.add_argument("--pl1012-render", required=True, help="Render PNG for HF Blade shop preview")
    ap.add_argument("--pl3005-render", required=True, help="Render PNG for HF Murasama shop preview")
    ap.add_argument("--out-dir", required=True, help="Output build directory")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)

    # 1. Extract vanilla khopesh source parts (read-only)
    print("=== [1/4] Extracting vanilla wn_khopesh_a meshes (read-only) ===")
    with rpack.Rpack(args.common_rpack) as rp_cm:
        li_cm = rp_cm.find_logical(KHOPESH_WORLD_NAME)
        assert li_cm is not None, f"Missing {KHOPESH_WORLD_NAME} in {args.common_rpack}"
        orig_world = rp_cm.logical_parts(li_cm)
    print(f"  {KHOPESH_WORLD_NAME:24s} -> {[len(x) for x in orig_world]}")

    orig_hqs: Dict[str, List[bytes]] = {}
    with rpack.Rpack(args.weapons_rpack) as rp_wp:
        for nm in KHOPESH_HQ_NAMES:
            li = rp_wp.find_logical(nm)
            assert li is not None, f"Missing {nm} in {args.weapons_rpack}"
            orig_hqs[nm] = rp_wp.logical_parts(li)
            print(f"  {nm:24s} -> {[len(x) for x in orig_hqs[nm]]}")

    # Measure carrier geometry on wn_khopesh_a_hq
    p0_hq, _, _, p3_hq, p4_hq = orig_hqs["wn_khopesh_a_hq"]
    img_hq = msh_io.parse_part(msh_io.PART_MESH, p0_hq)
    decls_hq = hq.parse_vdecls(p0_hq, img_hq)
    groups_hq = hq.parse_submeshes(p0_hq, img_hq, decls_hq, len(p3_hq), len(p4_hq))
    body_hq = [g for g in groups_hq if g["name"] == KHOPESH_BODY_NODE][0]
    carrier_pos, carrier_grip_center = measure_khopesh_grip_center(p3_hq, body_hq)
    bi_off = body_hq["i_byte_off"]
    c_i0 = np.array(struct.unpack_from("<%dH" % body_hq["icnts"][0], p4_hq, bi_off), dtype=np.int64)
    c_i1 = np.array(struct.unpack_from("<%dH" % body_hq["icnts"][1], p4_hq, bi_off + body_hq["icnts"][0] * 2), dtype=np.int64)
    print(f"  Vanilla khopesh grip center near holder: {np.round(carrier_grip_center, 5).tolist()}")

    # 2. Build both variants
    mgrr_sources = {
        "hf_blade": ("HF Blade (pl1012)", args.pl1012_json, args.pl1012_render),
        "hf_murasama": ("HF Murasama (pl3005)", args.pl3005_json, args.pl3005_render),
    }

    summary = {
        "target_weapon": KHOPESH_WORLD_NAME,
        "hidden_attachments": list(KHOPESH_ATTACHMENT_NODES),
        "variants": {},
    }

    for blade_id, (label, json_path, render_path) in mgrr_sources.items():
        print(f"\n=== Building variant: {blade_id} ({label}) ===")
        vdir = os.path.join(args.out_dir, blade_id)
        mesh_dir = os.path.join(vdir, "meshes")
        os.makedirs(mesh_dir, exist_ok=True)
        mat_prefix = BLADE_SPECS[blade_id]["mat_prefix"]

        mgrr = tr.load_mgrr(json_path)
        new_P, new_N, new_T, new_B, xf_info = transform_mgrr_to_khopesh(blade_id, mgrr, carrier_grip_center)
        new_I = mgrr["tris"].reshape(-1).astype(np.int64)
        print(f"  Transform: scale={xf_info['scale']} len={xf_info['new_total_length_m']}m "
              f"Y=[{xf_info['new_bbox_min'][1]:+.3f}, {xf_info['new_bbox_max'][1]:+.3f}]")

        # 2a. World mesh
        world_parts, world_rep = build_world_mesh(
            orig_world, new_P, new_N, mgrr["uv"], new_T, new_B, new_I, mat_prefix
        )
        for pi, pdata in enumerate(world_parts):
            write_bytes(os.path.join(mesh_dir, f"{KHOPESH_WORLD_NAME}_part{pi:02d}.bin"), pdata)
        print(f"  [WORLD] {KHOPESH_WORLD_NAME}: sizes={world_rep['sizes_new']} all_passed={world_rep['all_passed']}")

        # 2b. 3 HQ meshes (normal + dm_a + dm_b)
        hq_reps = {}
        for nm in KHOPESH_HQ_NAMES:
            hq_parts, hq_rep = build_hq_mesh(
                nm, orig_hqs[nm], new_P, new_N, mgrr["uv"], new_T, new_B, new_I, mat_prefix
            )
            for pi, pdata in enumerate(hq_parts):
                write_bytes(os.path.join(mesh_dir, f"{nm}_part{pi:02d}.bin"), pdata)
            hq_reps[nm] = hq_rep
            print(f"  [HQ]    {nm:22s}: sizes={hq_rep['sizes_new']} all_passed={hq_rep['all_passed']}")

        # 2c. Comparison PNG
        cmp_png = os.path.join(vdir, f"{blade_id}_vs_khopesh_alignment.png")
        render_comparison_png(carrier_pos, c_i0, c_i1, new_P, new_I, label, xf_info, cmp_png)
        print(f"  [PLOT]  {cmp_png}")

        # 2d. Textures & ABDM
        tex_mat_rep = build_variant_materials_and_textures(
            blade_id, args.pl1012_tex_dir, args.pl3005_tex_dir, args.mp_src, vdir
        )
        print(f"  [TEX]   {list(tex_mat_rep['textures'].keys())}")
        print(f"  [ABDM]  +{len(tex_mat_rep['abdm_patch']['added_materials'])} mats, "
              f"+{len(tex_mat_rep['abdm_patch']['added_strings'])} strings")

        # 2e. Shop preview
        prev_rep = build_variant_preview(blade_id, render_path, vdir)
        print(f"  [SHOP]  sizes={prev_rep['sizes']} png={prev_rep['darkbg_png']}")

        summary["variants"][blade_id] = {
            "label": label,
            "mat_prefix": mat_prefix,
            "transform": xf_info,
            "world_mesh": world_rep,
            "hq_meshes": hq_reps,
            "alignment_png": cmp_png,
            "textures_and_abdm": tex_mat_rep,
            "shop_preview": prev_rep,
        }

    rep_path = os.path.join(args.out_dir, "build_report.json")
    with open(rep_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, ensure_ascii=False)
    print(f"\n=== ALL VARIANTS BUILT & VERIFIED -> {rep_path} ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
