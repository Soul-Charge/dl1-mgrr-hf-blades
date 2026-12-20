#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Build the formal Murasama scabbard (MGRR pl1404 saya) for Dying Light 1.

The temporary v2 scabbard (an 8-sided procedural tube borrowing the Murasama
grip UVs) is replaced by Sam's real MGRR scabbard mesh: pl1404 objects
saya-0..3 (2535 verts / 2976 tris, 4 material slots, original UVMap1), with
its own albedo-derived DL1 texture set and its own ABDM material family.

Inputs (local only, never committed):
  * pl1404 mesh JSON exported by tools/model/export_pl1404.py (Blender 4.5.3)
  * pl1404 albedo / normal PNG (decoded from the DDT textures)
  * the currently deployed data packs used as the zero-shift base:
        DW/Data/common_meshes_PC.rpack
        DW/Data/weapons_PC.rpack
        DW/Data/optimized_dx11.mp

Outputs (out-dir):
  * mesh/mgr_mura_saya_part00..04.bin   (replaces the mgr_mura_saya logical)
  * tex/mgr_mura_saya_{dif,nrm,spc,ems}.0x20/21/22.bin
  * optimized_dx11.mp                   (+4 ABDM materials)
  * weapons_PC.rpack                    (+4 texture logicals)
  * common_meshes_PC.rpack              (mgr_mura_saya parts replaced)
  * saya_build_report.json              (all verification evidence)

Usage:
  python tools/scripts/build_mura_scabbard.py \
      --saya-json <work>/out/pl1404_meshes.json \
      --albedo <work>/out/713219493.png --normal <work>/out/523019240.png \
      --common-meshes "<game>/DW/Data/common_meshes_PC.rpack" \
      --weapons "<game>/DW/Data/weapons_PC.rpack" \
      --mp "<game>/DW/Data/optimized_dx11.mp" \
      --out-dir <work>/build
"""
from __future__ import absolute_import, print_function

import argparse
import hashlib
import json
import os
import struct
import sys
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
for _sub in ("msh", "rp6", "tex"):
    _p = os.path.join(TOOLS, _sub)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import rpack  # noqa: E402
import msh_io  # noqa: E402
import transplant as tr  # noqa: E402
import transplant_hq as hq  # noqa: E402
import build_murasama as bm  # noqa: E402
from mp_mat import AbdmFile, MaterialSpec  # noqa: E402
from rp6_tex import (  # noqa: E402
    FMT_DXT5,
    encode_image_to_3part,
    decode_3part_to_image,
)

SAYA = "mgr_mura_saya"
TEMPLATE_LOGICAL = "mgr_hf_murasama"   # blade logical: same 5-part layout, mgr_hf_murasama*.mat names
SRC_OBJECTS = ("0-saya-0", "0-saya-1", "0-saya-2", "0-saya-3")

# --- pl1404 (source, Blender world metres) -> DL1 blade-local (metres) ------
# pl3005 (base game Murasama) is scaled by 0.8555335667529306 in
# build_murasama.py (tsuba-aligned tachi).  pl1403 (DLC Murasama) is the
# same sword at 0.9522923129955189 scale (bbox ratio 1.3813/1.4505), and
# pl1404 is its scabbard (1.0737 m long vs 1.0686 m blade proper).
SCALE = 0.8555335667529306 / 0.9522923129955189   # 0.89839...
SRC_MOUTH_Y = -0.2944      # pl1404 mouth rim (saya-0..3 min y)
SRC_TAIL_Y = 0.7793        # pl1404 tail cap
SRC_MOUTH_X = 0.1551       # mouth inner-ring centre x
SRC_MOUTH_Z = 0.0255       # mouth inner-ring centre z
DL1_TSUBA_Y = 0.15         # DL1 blade tsuba plane (build_murasama.TARGET_TSUBA_Y)
Z_OFFSET = 0.010           # blade centre-line z at the mouth (measured on mgr_hf_murasama)

MAT_SUFFIXES = ("", "_hl", "_blood", "_blood_hl")
TEX_SLOTS = ("ems", "dif", "nrm", "spc")
TEX_TEMPLATE = {
    "dif": "mgr_hf_murasama_dif",
    "nrm": "mgr_hf_murasama_nrm",
    "spc": "mgr_hf_murasama_spc",
    "ems": "mgr_hf_murasama_ems",
}


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 24), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# 1. source geometry: merge 4 saya parts, clean, transform
# --------------------------------------------------------------------------- #
def load_scabbard_source(json_path):
    with open(json_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    by = {o["name"]: o for o in data["objects"]}
    missing = [n for n in SRC_OBJECTS if n not in by]
    if missing:
        raise ValueError("source JSON is missing objects: %r" % missing)

    P, UV, T, obj = [], [], [], []
    off = 0
    for oi, name in enumerate(SRC_OBJECTS):
        o = by[name]
        V = np.asarray(o["vertices"], dtype=np.float64)
        uvc = np.asarray(o["uvs"], dtype=np.float64).reshape(-1, 2)
        tl = np.asarray(o["triangle_loops"], dtype=np.int64).reshape(-1, 3)
        tri = np.asarray(o["triangles"], dtype=np.int64)
        if tri.shape[1] != 3:
            raise ValueError("%s: non-triangle polygons are not supported" % name)
        # MGRR pl1404 has no UV seams: one UV per vertex (asserted below).
        vuv = np.zeros((len(V), 2), dtype=np.float64)
        for k in range(3):
            vuv[tri[:, k]] = uvc[tl[:, k]]
        # verify the per-vertex collapse is lossless
        recon = vuv[tri]
        if not np.array_equal(recon, uvc[tl]):
            raise ValueError("%s: per-corner UVs differ from per-vertex UVs" % name)
        # Blender (OpenGL) UV -> DL1/DirectX UV: V = 1 - V.
        # The MGR2Blender2MGR importer does v_blender = 1 - v_wmb, so the
        # exported uvs are GL-style; DL1 samples with row = v*H (same as
        # transplant.load_mgrr(): UV[:, 1] = 1.0 - UV[:, 1]).  Missing this
        # flip mirrors the texture vertically (the 2026-12-20 first build bug).
        vuv[:, 1] = 1.0 - vuv[:, 1]
        P.append(V); UV.append(vuv); T.append(tri + off)
        obj.append(np.full(len(tri), oi, dtype=np.int32))
        off += len(V)

    P = np.concatenate(P); UV = np.concatenate(UV)
    T = np.concatenate(T); obj = np.concatenate(obj)
    stats = {"source_vertices": int(len(P)), "source_triangles": int(len(T))}

    # Drop zero-area / repeated-index triangles (saya-2 has 4 zero-area faces).
    e1 = P[T[:, 1]] - P[T[:, 0]]
    e2 = P[T[:, 2]] - P[T[:, 0]]
    area = 0.5 * np.linalg.norm(np.cross(e1, e2), axis=1)
    bad = (area < 1e-10) | (T[:, 0] == T[:, 1]) | (T[:, 1] == T[:, 2]) | (T[:, 0] == T[:, 2])
    stats["dropped_degenerate_triangles"] = int(bad.sum())
    # Preserve source winding. Imported split normals disagree with adjacent
    # faces on the grip and must never determine individual face order.
    T = T[~bad]; obj = obj[~bad]
    stats["flipped_winding_triangles"] = 0

    # Compacting: drop vertices that are no longer referenced (none expected).
    used = np.unique(T)
    if len(used) != len(P):
        remap = np.full(len(P), -1, dtype=np.int64)
        remap[used] = np.arange(len(used))
        P = P[used]; UV = UV[used]; T = remap[T]
    stats["clean_vertices"] = int(len(P)); stats["clean_triangles"] = int(len(T))
    stats["dropped_orphan_vertices"] = int(stats["source_vertices"] - len(P))

    # Transform pl1404 world -> DL1 blade-local.
    #   x' = -SCALE * (x - SRC_MOUTH_X)      (180 deg turn about the blade axis)
    #   y' = DL1_TSUBA_Y + (y - SRC_MOUTH_Y) * SCALE
    #   z' = Z_OFFSET - (z - SRC_MOUTH_Z) * SCALE
    P2 = np.empty_like(P)
    P2[:, 0] = -SCALE * (P[:, 0] - SRC_MOUTH_X)
    P2[:, 1] = DL1_TSUBA_Y + (P[:, 1] - SRC_MOUTH_Y) * SCALE
    P2[:, 2] = Z_OFFSET - (P[:, 2] - SRC_MOUTH_Z) * SCALE

    # Roll cross sections about the curved centreline, keeping the blade
    # and its cutting edge unchanged. Midpoints of measured blade and tube
    # sections, in mm. Continue the curve past the bevel at the tip.
    stations = [150, 250, 400, 500, 585, 600, 650, 700, 750, 800, 850,
                900, 950, 1000, 1050, 1080, 1100, 1115]
    centres = [12, 13, 14, 14, 13.7, 13.1, 10.3, 7.1, 2.8, -2, -7.5,
               -13.7, -21.1, -30.2, -40.8, -47.8, -52.6, -56.2]
    y = P2[:, 1] * 1000
    axis = np.interp(y, stations, centres)
    P2[:, 0] *= -1
    P2[:, 2] = 0.002 * axis - P2[:, 2]
    # Allow for the reversed rake of the closed end.
    P2[:, 1] += .009 * np.clip((y - 1000) / 100, 0, 1)
    # Area-weighted normals on final geometry. Keep split vertices for hard edges.
    face = np.cross(P2[T[:, 1]] - P2[T[:, 0]], P2[T[:, 2]] - P2[T[:, 0]])
    N2 = np.zeros_like(P2)
    for corner in T.T:
        np.add.at(N2, corner, face)
    N2 /= np.maximum(np.linalg.norm(N2, axis=1, keepdims=True), 1e-12)

    stats["transform"] = {
        "scale": SCALE,
        "src_mouth_y": SRC_MOUTH_Y, "src_tail_y": SRC_TAIL_Y,
        "src_mouth_x": SRC_MOUTH_X, "src_mouth_z": SRC_MOUTH_Z,
        "dl1_tsuba_y": DL1_TSUBA_Y, "z_offset": Z_OFFSET,
        "bbox_min": [round(float(v), 6) for v in P2.min(0)],
        "bbox_max": [round(float(v), 6) for v in P2.max(0)],
        "length_m": round(float(P2[:, 1].max() - P2[:, 1].min()), 6),
    }
    return {"P": P2, "N": N2, "UV": UV, "T": T, "obj": obj, "stats": stats}


# --------------------------------------------------------------------------- #
# 2. DL1 5-part mesh
# --------------------------------------------------------------------------- #
def patch_part00_materials(part00, prefix):
    """In-place rename of the four main material variants in part00."""
    buf = bytearray(part00)
    for suf in MAT_SUFFIXES:
        old_s = ("mgr_hf_murasama%s.mat\x00" % suf).encode("ascii")
        new_s = ("%s%s.mat\x00" % (prefix, suf)).encode("ascii")
        if len(new_s) > len(old_s):
            raise ValueError("material %r exceeds slot %r" % (new_s, old_s))
        idx = buf.find(old_s)
        if idx < 0:
            raise ValueError("material slot %r not found in part00" % old_s)
        if buf.find(old_s, idx + 1) >= 0:
            raise ValueError("material slot %r appears more than once" % old_s)
        buf[idx:idx + len(old_s)] = new_s + b"\x00" * (len(old_s) - len(new_s))
    if len(buf) != len(part00):
        raise AssertionError("part00 length changed")
    return bytes(buf)


def build_mesh_parts(template_parts, geom):
    p0_o, p1_o, p2_o, p3_o, p4_o = template_parts
    img_o = msh_io.parse_part(msh_io.PART_MESH, p0_o)
    decls = hq.parse_vdecls(p0_o, img_o)
    groups = hq.parse_submeshes(p0_o, img_o, decls, len(p3_o), len(p4_o))
    if len(groups) != 1:
        raise ValueError("expected one render group in template, got %d" % len(groups))
    g = groups[0]
    if g["name"] != "body" or g["stride"] != 32 or g["surf_cnt"] != 2:
        raise ValueError("unexpected template group: %r" % {k: g[k] for k in ("name", "stride", "surf_cnt")})

    P, N0, UV, T = geom["P"], geom["N"], geom["UV"], geom["T"]
    n_v = len(P)
    Tflat = T.reshape(-1).astype(np.int64)

    N, Tn, B, fixed_n, fixed_t = bm.sanitize_normals_and_tangents(P, N0, Tflat, UV)
    p3_n = tr.build_vertex_stream(P, N, UV, Tn, B, weights_mode="carrier")
    if len(p3_n) != n_v * 32:
        raise AssertionError("vertex stream size")

    idx_bytes = struct.pack("<%dH" % Tflat.size, *[int(x) for x in Tflat])
    p4_raw = idx_bytes + idx_bytes
    p4_n = p4_raw + b"\x00" * (hq.align_up(len(p4_raw), 4) - len(p4_raw))

    buf = bytearray(p0_o)
    lo, hi = P.min(0), P.max(0)
    org = 0.5 * (hi + lo); half = 0.5 * (hi - lo)
    struct.pack_into("<6f", buf, g["node_off"] + 0x60,
                     float(org[0]), float(org[1]), float(org[2]),
                     float(half[0]), float(half[1]), float(half[2]))
    struct.pack_into("<I", buf, g["rg_off"] + 0x28, n_v)
    struct.pack_into("<2I", buf, g["icnt_off"], Tflat.size, Tflat.size)
    hq.patch_unique_name(buf, img_o, SAYA + ".msh")
    buf = bytearray(patch_part00_materials(bytes(buf), SAYA))

    parts = [bytes(buf), p1_o, p2_o, p3_n, p4_n]
    info = {
        "vertex_count": int(n_v), "index_count": int(Tflat.size),
        "triangle_count": int(len(T)), "fixed_normals": int(fixed_n),
        "fixed_tangents": int(fixed_t),
        "part_sizes": [len(x) for x in parts],
        "sha256": [sha256_bytes(x) for x in parts],
    }
    return parts, info


def winding_conflicts(pos, tri):
    # Weld only for validation (10 micrometre grid). A two-face edge
    # must be traversed once in each direction, including across UV seams.
    _, ids = np.unique(pos.astype(np.float64).round(5), axis=0, return_inverse=True)
    faces = ids.reshape(-1)[tri]
    edges = np.column_stack((faces.ravel(), np.roll(faces, -1, axis=1).ravel()))
    _, groups, counts = np.unique(np.sort(edges, axis=1), axis=0,
                                  return_inverse=True, return_counts=True)
    forward = np.bincount(groups.reshape(-1), weights=edges[:, 0] < edges[:, 1])
    return int(np.count_nonzero((counts == 2) & (forward != 1)))


def verify_mesh(parts, geom):
    p0, p1, p2, p3, p4 = parts
    img = msh_io.parse_part(msh_io.PART_MESH, p0)
    decls = hq.parse_vdecls(p0, img)
    gs = hq.parse_submeshes(p0, img, decls, len(p3), len(p4))
    g, = gs
    vc = bm.validate_dlvertex32_slice(p3, g["v_cnt"])
    P_dec = vc["pos"]
    s0 = np.frombuffer(p4, dtype="<u2", count=g["icnts"][0]).astype(np.int64)
    s1 = np.frombuffer(p4, dtype="<u2", count=g["icnts"][1], offset=g["icnts"][0] * 2).astype(np.int64)
    tri = s0.reshape(-1, 3)
    conflicts = winding_conflicts(P_dec, tri)
    used = np.unique(s0)
    e1 = P_dec[tri[:, 1]] - P_dec[tri[:, 0]]
    e2 = P_dec[tri[:, 2]] - P_dec[tri[:, 0]]
    area = 0.5 * np.linalg.norm(np.cross(e1, e2), axis=1)
    name = img.name.split(b"\x00", 1)[0].decode("ascii")
    mats = [n for _, n in img.material_names]
    org = np.array(g["bounds"][:3]); half = np.array(g["bounds"][3:6])
    checks = {
        "consistent_winding": conflicts == 0,
        "source_indices_both_surfaces": np.array_equal(s0, s1) and np.array_equal(tri, geom["T"]),
        "name_is_mgr_mura_saya_msh": name == SAYA + ".msh",
        "material_names_renamed": all((SAYA + s + ".mat") in mats for s in MAT_SUFFIXES),
        "old_blade_material_names_absent": all(("mgr_hf_murasama" + s + ".mat") not in mats for s in MAT_SUFFIXES),
        "part00_size_unchanged_11560": len(p0) == 11560,
        "part01_unchanged_2084": len(p1) == 2084,
        "part02_unchanged_652": len(p2) == 652,
        "part03_stride32_exact": len(p3) == g["v_cnt"] * 32,
        "part04_aligned": len(p4) % 4 == 0,
        "icnts_equal_and_cover_all": g["icnts"][0] == g["icnts"][1] == s0.size == s1.size,
        "indices_in_range": bool(s0.min() >= 0 and s0.max() < g["v_cnt"]),
        "no_degenerate_tris": bool((area > 1e-10).all()),
        "no_orphan_verts": bool(used.size == g["v_cnt"]),
        "pos_finite": vc["pos_finite"], "uv_finite": vc["uv_finite"],
        "nrm_unit_ok": vc["nrm_unit_ok"], "tan_unit_ok": vc["tan_unit_ok"],
        "nt_orthogonal_ok": vc["nt_orthogonal_ok"],
        "nrm_w_is_127": vc["nrm_w_is_127"], "tan_w_valid": vc["tan_w_valid"],
        "color_tail_zero": vc["color_tail_zero"],
        "bounds_contain_geometry": bool(np.all(P_dec >= org - half - 1e-5) and np.all(P_dec <= org + half + 1e-5)),
        "pos_roundtrip_lt_1e6": bool(np.abs(P_dec - geom["P"]).max() < 1e-6),
        "uv_range_0_1": bool(geom["UV"].min() >= 0.0 and geom["UV"].max() <= 1.0),
        "roundtrip_5parts": all(
            msh_io.parse_part(i, d, 32).to_bytes() == d for i, d in enumerate(parts)
        ),
    }
    return {
        "checks": checks, "all_passed": bool(all(checks.values())),
        "winding_conflicts": conflicts,
        "vertex_count": int(g["v_cnt"]), "index_count": int(g["icnts"][0]),
        "triangle_count": int(len(tri)), "material_names": mats,
        "bbox_min": [round(float(x), 6) for x in P_dec.min(0)],
        "bbox_max": [round(float(x), 6) for x in P_dec.max(0)],
        "stats": {k: vc[k] for k in ("nrm_len_min", "nrm_len_max", "tan_len_min", "tan_len_max",
                                     "max_abs_dot_n_t")},
    }


# --------------------------------------------------------------------------- #
# 3. DL1 texture set built from the pl1404 albedo / normal
# --------------------------------------------------------------------------- #
def build_texture_images(albedo_path, normal_path):
    """Create the four DL1 RGBA maps for the scabbard from the MGRR textures.

    MGRR pl1404 albedo (713219493.dds): mean RGB 34/35/33 (near-black sheath),
    alpha = edge/AO mask (mean 30).  MGRR normal (523019240.dds): standard
    tangent-space RGB.  DL1 wn_sword_scifi template channels:
        dif RGB = albedo, A = environment reflection mask
        spc RGB = metallic F0 colour, A = gloss
        ems RGB = emissive (kept subtle: ivory light strip + amber segments)
        nrm = DXT5nm swizzled normal
    """
    alb = np.asarray(Image.open(albedo_path).convert("RGBA"), dtype=np.float32)
    nrm = Image.open(normal_path).convert("RGBA")
    if alb.shape[:2] != (512, 512) or nrm.size != (512, 512):
        raise ValueError("expected 512x512 pl1404 textures")
    rgb = alb[:, :, :3]
    a = alb[:, :, 3]
    lum = rgb.mean(axis=2)
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    warm = (r > b + 18.0) & (r > 55.0)
    olive = (g > b + 8.0) & (~warm) & (lum > 42.0)

    # ---- diffuse: lift the 34/255 MGRR base slightly for DL1 lighting ------
    dif_rgb = np.clip(rgb * 1.18 + 5.0, 0.0, 232.0)
    # environment reflection mask: matte body low, bright metal + alpha edges high
    metal = np.clip((lum - 38.0) / 78.0, 0.0, 1.0)
    metal = metal * metal * (3 - 2 * metal)
    dif_a = np.clip(10 + a * .16 + 95 * metal, 10, 145)

    # ---- specular: cool steel F0, warm/olive zones tinted -------------------
    base = np.clip(19 + .24 * lum + 107 * metal, 19, 176)
    spc = np.empty_like(rgb)
    spc[:, :, 0] = base * 0.98
    spc[:, :, 1] = base
    spc[:, :, 2] = base * 1.03
    spc[warm] = np.stack([np.clip(base[warm] * 1.28, 0, 238), base[warm] * 0.80, base[warm] * 0.45], 1)
    spc[olive] = np.stack([base[olive] * 0.84, base[olive] * 0.90, base[olive] * 0.68], 1)
    gloss = np.clip(42 + 94 * metal + a * .14, 42, 174)

    # ---- emissive: only the two light-strip zones ---------------------------
    ems = np.zeros((512, 512, 4), dtype=np.float32)
    ems[:, :, 3] = 255.0
    # ivory "white" bar: connected strip at UV x 224..235, y 185..372
    ys, xs = np.mgrid[0:512, 0:512]
    strip = (xs >= 224) & (xs <= 235) & (ys >= 185) & (ys <= 372) & (lum > 62.0)
    amber = warm & (lum > 40.0)
    ems[strip, 0] = 232.0 * 0.38; ems[strip, 1] = 228.0 * 0.38; ems[strip, 2] = 206.0 * 0.38
    ems[amber, 0] = 255.0 * 0.40; ems[amber, 1] = 152.0 * 0.40; ems[amber, 2] = 42.0 * 0.40

    def rgba(rgb_, a_):
        out = np.empty((512, 512, 4), dtype=np.uint8)
        out[:, :, :3] = np.clip(np.round(rgb_), 0, 255).astype(np.uint8)
        out[:, :, 3] = np.clip(np.round(a_), 0, 255).astype(np.uint8)
        return Image.fromarray(out, "RGBA")

    imgs = {
        "mgr_mura_saya_dif": rgba(dif_rgb, dif_a),
        "mgr_mura_saya_nrm": nrm,
        "mgr_mura_saya_spc": rgba(spc, gloss),
        "mgr_mura_saya_ems": Image.fromarray(np.clip(np.round(ems), 0, 255).astype(np.uint8), "RGBA"),
    }
    stats = {
        "dif_rgb_mean": [round(float(v), 1) for v in dif_rgb.reshape(-1, 3).mean(0)],
        "dif_alpha_mean": round(float(dif_a.mean()), 1),
        "spc_rgb_mean": [round(float(v), 1) for v in spc.reshape(-1, 3).mean(0)],
        "gloss_mean": round(float(gloss.mean()), 1),
        "emissive_pixels": int((ems[:, :, :3].max(2) > 0).sum()),
        "emissive_peak": int(ems[:, :, :3].max()),
    }
    return imgs, stats


def encode_textures(imgs, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    parts = {}
    for name, img in imgs.items():
        dxt5nm = name.endswith("_nrm")
        p20, p21, p22 = encode_image_to_3part(img, fmt=FMT_DXT5, dxt5nm=dxt5nm)
        parts[name] = (p20, p21, p22)
        for i, data in enumerate((p20, p21, p22)):
            with open(os.path.join(out_dir, "%s.0x%02x.bin" % (name, 0x20 + i)), "wb") as fh:
                fh.write(data)
        dec, hdr = decode_3part_to_image(p20, p21, p22)
        dec.save(os.path.join(out_dir, "%s_decoded.png" % name))
        print("[TEX] %s %dx%d fmt=0x%x mips=%d parts=%s" % (
            name, hdr.width, hdr.height, hdr.fmt, hdr.mip_count, (len(p20), len(p21), len(p22))))
    return parts


# --------------------------------------------------------------------------- #
# 4. ABDM material family + rpack staging
# --------------------------------------------------------------------------- #
def build_material_specs():
    specs = []
    for suf in MAT_SUFFIXES:
        specs.append(MaterialSpec(
            new_name="%s%s.mat" % (SAYA, suf),
            template_name="wn_sword_scifi%s.mat" % suf,
            tex_map={
                "wn_sword_scifi_ems.dds": "mgr_mura_saya_ems.dds",
                "wn_sword_scifi_dif.dds": "mgr_mura_saya_dif.dds",
                "wn_sword_scifi_nrm.dds": "mgr_mura_saya_nrm.dds",
                "wn_sword_scifi_spc.dds": "mgr_mura_saya_spc.dds",
            },
        ))
    return specs


def stage_materials(mp_src, mp_out, specs):
    abdm = AbdmFile(mp_src)
    for sp in specs:
        if abdm.lookup_material_binary(sp.new_name) is not None:
            raise ValueError("material %s already exists in %s" % (sp.new_name, mp_src))
        if abdm.lookup_material_binary(sp.template_name) is None:
            raise ValueError("material template %s missing" % sp.template_name)
    info = abdm.write_patched(mp_out, specs)
    check = AbdmFile(mp_out)
    verified = {}
    for sp in specs:
        m = check.inspect_material(sp.new_name)
        verified[sp.new_name] = m
        tnames = [t["tex_name"] for t in m["textures"]]
        for want in ("mgr_mura_saya_dif.dds", "mgr_mura_saya_nrm.dds",
                     "mgr_mura_saya_spc.dds", "mgr_mura_saya_ems.dds"):
            if want not in tnames:
                raise ValueError("%s is missing texture %s" % (sp.new_name, want))
    # binary search still resolves a known vanilla material
    if check.lookup_material_binary("wn_sword_scifi.mat") is None:
        raise ValueError("vanilla material lookup broke after patch")
    return info, verified


def stage_common_meshes(src, out, parts):
    """Replace the existing mgr_mura_saya logical, or append it on a pre-v2 base."""
    with rpack.Rpack(src) as pack:
        if pack.find_logical(TEMPLATE_LOGICAL) is None:
            raise ValueError("template logical %s not found" % TEMPLATE_LOGICAL)
        li = pack.find_logical(SAYA)
        replacements = {}
        additions = []
        if li is None:
            additions.append(rpack.LogicalAddition(name=SAYA, parts=list(parts),
                                                   template_name=TEMPLATE_LOGICAL))
        else:
            ids = pack.logical_part_indices(li)
            if len(ids) != 5:
                raise ValueError("existing mgr_mura_saya has %d parts" % len(ids))
            replacements = dict(zip(ids, parts))
    info = rpack.write_rpack(str(src), str(out), replacements=replacements,
                             additions=additions,
                             stage_dir=str(out) + "_stage", append_replaced=True,
                             stream_untouched=True)
    return info


def verify_common(before, after, expected_parts):
    with rpack.Rpack(before) as a, rpack.Rpack(after) as b:
        added = 1 if a.find_logical(SAYA) is None else 0
        if len(b.logicals) != len(a.logicals) + added:
            raise ValueError("common_meshes logical count changed")
        if len(b.entries) != len(a.entries) + added * 5:
            raise ValueError("common_meshes entry count changed")
        for i in range(len(a.logicals)):
            if a.logicals[i] != b.logicals[i]:
                raise ValueError("common_meshes logical header changed at %d" % i)
        li = b.find_logical(SAYA)
        ids = b.logical_part_indices(li)
        for i, ei in enumerate(ids):
            if b.read_part(ei) != expected_parts[i]:
                raise ValueError("mgr_mura_saya part%d mismatch after write" % i)
        # every other logical must keep its exact entry metadata + name
        changed_names = []
        for i in range(len(a.logicals)):
            if a.logical_name(i) != b.logical_name(i):
                raise ValueError("logical name changed at %d" % i)
        # confirm the replacement did not touch any other entry's metadata
        allowed = set(ids) | set(range(len(a.entries), len(b.entries)))
        ent_diffs = [i for i in range(len(a.entries)) if a.entries[i] != b.entries[i] and i not in allowed]
        if ent_diffs:
            raise ValueError("other entries changed: %r" % ent_diffs[:10])
        return {"logical_count": len(b.logicals), "entry_count": len(b.entries),
                "saya_entry_ids": ids, "untouched_entry_count": len(a.entries) - len(ids)}


def stage_weapons(src, out, tex_parts):
    adds = []
    for name in ("mgr_mura_saya_dif", "mgr_mura_saya_nrm", "mgr_mura_saya_spc", "mgr_mura_saya_ems"):
        slot = name.rsplit("_", 1)[1]
        adds.append(rpack.LogicalAddition(name=name, parts=list(tex_parts[name]),
                                           template_name=TEX_TEMPLATE[slot]))
    info = rpack.write_rpack(str(src), str(out), additions=adds,
                             stage_dir=str(out) + "_stage", append_replaced=True,
                             stream_untouched=True)
    return info


def verify_weapons(before, after, tex_parts):
    with rpack.Rpack(before) as a, rpack.Rpack(after) as b:
        if len(b.logicals) != len(a.logicals) + 4:
            raise ValueError("weapons logical count unexpected")
        if len(b.entries) != len(a.entries) + 12:
            raise ValueError("weapons entry count unexpected")
        for i in range(len(a.logicals)):
            if a.logicals[i] != b.logicals[i]:
                raise ValueError("existing weapons logical changed at %d" % i)
        for i in range(len(a.entries)):
            if a.entries[i] != b.entries[i]:
                raise ValueError("existing weapons entry changed at %d" % i)
        for name in ("mgr_mura_saya_dif", "mgr_mura_saya_nrm", "mgr_mura_saya_spc", "mgr_mura_saya_ems"):
            li = b.find_logical(name)
            if li is None:
                raise ValueError("missing added texture %s" % name)
            ids = b.logical_part_indices(li)
            got = [b.read_part(e) for e in ids]
            if got != list(tex_parts[name]):
                raise ValueError("texture %s parts mismatch" % name)
        return {"logical_count": len(b.logicals), "entry_count": len(b.entries)}


# --------------------------------------------------------------------------- #
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--saya-json", required=True)
    ap.add_argument("--albedo", required=True)
    ap.add_argument("--normal", required=True)
    ap.add_argument("--common-meshes", required=True)
    ap.add_argument("--weapons", required=True)
    ap.add_argument("--mp", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--no-rpack", action="store_true",
                    help="only build mesh/texture/material artifacts (no 3.3 GB rpack stage)")
    args = ap.parse_args(argv)

    out = os.path.abspath(args.out_dir)
    mesh_dir = os.path.join(out, "mesh"); tex_dir = os.path.join(out, "tex")
    os.makedirs(mesh_dir, exist_ok=True); os.makedirs(tex_dir, exist_ok=True)
    report = {"saya": SAYA, "scale": SCALE}

    t0 = time.time()
    geom = load_scabbard_source(args.saya_json)
    report["source"] = geom["stats"]
    print("[SRC] %d verts %d tris; flipped %d, dropped %d" % (
        geom["stats"]["clean_vertices"], geom["stats"]["clean_triangles"],
        geom["stats"]["flipped_winding_triangles"], geom["stats"]["dropped_degenerate_triangles"]))

    with rpack.Rpack(args.common_meshes) as pack:
        li = pack.find_logical(TEMPLATE_LOGICAL)
        if li is None:
            raise ValueError("template logical %s not found" % TEMPLATE_LOGICAL)
        tids = pack.logical_part_indices(li)
        template_parts = [pack.read_part(e) for e in tids]
    parts, info = build_mesh_parts(template_parts, geom)
    report["mesh"] = info
    for i, data in enumerate(parts):
        with open(os.path.join(mesh_dir, "%s_part%02d.bin" % (SAYA, i)), "wb") as fh:
            fh.write(data)
    vm = verify_mesh(parts, geom)
    report["mesh_verification"] = vm
    print("[MESH] %d verts %d tris; all_passed=%s" % (
        vm["vertex_count"], vm["triangle_count"], vm["all_passed"]))
    if not vm["all_passed"]:
        raise SystemExit("mesh verification failed: %s" % [k for k, v in vm["checks"].items() if not v])

    imgs, tstats = build_texture_images(args.albedo, args.normal)
    tex_parts = encode_textures(imgs, tex_dir)
    report["textures"] = tstats

    specs = build_material_specs()
    mp_out = os.path.join(out, "optimized_dx11.mp")
    minfo, mverified = stage_materials(args.mp, mp_out, specs)
    report["materials"] = {"patch": minfo, "verified": mverified}
    print("[MP] +%d materials, %d -> %d B" % (
        len(minfo["added_materials"]), minfo["orig_size"], minfo["new_size"]))

    if not args.no_rpack:
        cm_out = os.path.join(out, "common_meshes_PC.rpack")
        t1 = time.time()
        cinfo = stage_common_meshes(args.common_meshes, cm_out, parts)
        report["common_meshes"] = {"write": {k: v for k, v in cinfo.items() if k != "sections"},
                                    "verify": verify_common(args.common_meshes, cm_out, parts)}
        print("[RPACK] common_meshes %d B (%.1fs)" % (os.path.getsize(cm_out), time.time() - t1))

        wp_out = os.path.join(out, "weapons_PC.rpack")
        t1 = time.time()
        winfo = stage_weapons(args.weapons, wp_out, tex_parts)
        report["weapons"] = {"write": {k: v for k, v in winfo.items() if k != "sections"},
                              "verify": verify_weapons(args.weapons, wp_out, tex_parts)}
        print("[RPACK] weapons %d B (%.1fs)" % (os.path.getsize(wp_out), time.time() - t1))

    report["outputs"] = {}
    for fn in ("common_meshes_PC.rpack", "weapons_PC.rpack", "optimized_dx11.mp"):
        p = os.path.join(out, fn)
        if os.path.isfile(p):
            report["outputs"][fn] = {"bytes": os.path.getsize(p), "sha256": sha256_file(p)}
    report["elapsed_s"] = round(time.time() - t0, 1)
    rp = os.path.join(out, "saya_build_report.json")
    with open(rp, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    print("[DONE]", rp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
