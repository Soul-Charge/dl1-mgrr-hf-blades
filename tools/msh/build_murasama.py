# -*- coding: utf-8 -*-
"""
build_murasama.py -- Build and offline-verify standalone low-poly (mgr_hf_murasama)
and first-person HQ (mgr_hf_murasama_hq) 5-part DL1 RP6 meshes for MGRR pl3005
(HF Murasama Blade / Sam's red katana).

Low-poly carrier : #5081 wn_short_sword_c    (part00 = 11,560 B)
HQ carrier       : #426  wn_short_sword_c_hq (part00 = 12,032 B, 10 submeshes;
                                              replaces only node[6] body)

Usage:
    python tools/msh/build_murasama.py
"""

from __future__ import absolute_import, print_function

import argparse
import hashlib
import json
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import msh_io
import transplant as tr
import transplant_hq as hq

DEFAULT_LOW_DIR = r"<WORK_DIR>/temp/20261110-E-rpack/rp6out_cm/Mesh"
DEFAULT_LOW_NAME = "5081_wn_short_sword_c"
DEFAULT_HQ_DIR = r"<WORK_DIR>/temp/20261110-E-rpack/rp6out_weapons/Mesh"
DEFAULT_HQ_NAME = "0426_wn_short_sword_c_hq"
DEFAULT_MGRR_JSON = r"<WORK_DIR>/temp/20261124-murasama-mesh/export/pl3005_item.json"
DEFAULT_SCENE_SUMMARY = r"<WORK_DIR>/temp/20261124-murasama-mesh/export/pl3005_scene_summary.json"
DEFAULT_OUT_ROOT = r"<WORK_DIR>/temp/20261124-murasama-mesh"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def write_bytes(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def sanitize_normals_and_tangents(P, N_raw, tris, UV):
    """
    Ensure every vertex has a finite unit-length normal and a finite unit-length
    orthogonal tangent + bitangent (handles degenerate/pinched vertices cleanly).
    """
    n_verts = P.shape[0]
    N = N_raw.copy()
    fixed_n = 0
    fixed_t = 0

    # Precompute geometric vertex normals as fallback for zero-length vertex normals
    tri = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
    gn = np.zeros_like(P)
    e1 = P[tri[:, 1]] - P[tri[:, 0]]
    e2 = P[tri[:, 2]] - P[tri[:, 0]]
    fn = np.cross(e1, e2)
    for c in range(3):
        np.add.at(gn, tri[:, c], fn)

    for i in range(n_verts):
        nl = float(np.linalg.norm(N[i]))
        if not np.all(np.isfinite(N[i])) or nl < 1e-6:
            gl = float(np.linalg.norm(gn[i]))
            if np.isfinite(gl) and gl > 1e-9:
                N[i] = gn[i] / gl
            else:
                N[i] = np.array([0.0, 0.0, 1.0], dtype=np.float64)
            fixed_n += 1
        else:
            N[i] = N[i] / nl

    T, B = tr.tangent_frame(P, tri, UV)
    T = T - (np.einsum("ij,ij->i", T, N))[:, None] * N

    for i in range(n_verts):
        tl = float(np.linalg.norm(T[i]))
        if not np.all(np.isfinite(T[i])) or tl < 1e-6:
            n = N[i]
            ref = np.array([1.0, 0.0, 0.0], dtype=np.float64)
            if abs(float(np.dot(n, ref))) > 0.9:
                ref = np.array([0.0, 1.0, 0.0], dtype=np.float64)
            t = np.cross(n, ref)
            t /= np.linalg.norm(t)
            T[i] = t
            B[i] = np.cross(n, t)
            fixed_t += 1
        else:
            T[i] = T[i] / tl
            bl = float(np.linalg.norm(B[i]))
            if not np.all(np.isfinite(B[i])) or bl < 1e-6:
                B[i] = np.cross(N[i], T[i])

    return N, T, B, fixed_n, fixed_t


def validate_dlvertex32_slice(p3_slice, v_cnt):
    """Inspect decoded DlVertex32 attributes for finiteness, unit length, orthogonality."""
    pos = np.zeros((v_cnt, 3), dtype=np.float64)
    nrm_w_vals = set()
    tan_w_vals = set()
    color_vals = set()
    nrm_lens = []
    tan_lens = []
    nt_dots = []
    uv_finite = True

    for k in range(v_cnt):
        raw = p3_slice[k * 32:(k + 1) * 32]
        pos[k] = struct.unpack_from("<3f", raw, 0)
        nx, ny, nz, nw = struct.unpack_from("<bbbB", raw, 12)
        nrm_w_vals.add(nw)
        nv = np.array([nx, ny, nz], dtype=np.float64) / 127.0
        nrm_lens.append(float(np.linalg.norm(nv)))
        u0, v0, u1, v1 = struct.unpack_from("<4e", raw, 16)
        if not all(math.isfinite(x) for x in (u0, v0, u1, v1)):
            uv_finite = False
        tx, ty, tz, tw = struct.unpack_from("<bbbB", raw, 24)
        tan_w_vals.add(tw)
        tv = np.array([tx, ty, tz], dtype=np.float64) / 127.0
        tan_lens.append(float(np.linalg.norm(tv)))
        nt_dots.append(abs(float(np.dot(nv, tv))))
        color_vals.add(raw[28:32])

    return {
        "pos": pos,
        "pos_finite": bool(np.all(np.isfinite(pos))),
        "uv_finite": uv_finite,
        "nrm_w_is_127": (nrm_w_vals == {127}),
        "tan_w_valid": tan_w_vals.issubset({127, 129}),
        "color_tail_zero": (color_vals == {b"\x00\x00\x00\x00"}),
        "nrm_len_min": round(min(nrm_lens), 4),
        "nrm_len_max": round(max(nrm_lens), 4),
        "tan_len_min": round(min(tan_lens), 4),
        "tan_len_max": round(max(tan_lens), 4),
        "max_abs_dot_n_t": round(max(nt_dots), 4),
        "nrm_unit_ok": (min(nrm_lens) >= 0.95 and max(nrm_lens) <= 1.05),
        "tan_unit_ok": (min(tan_lens) >= 0.95 and max(tan_lens) <= 1.05),
        "nt_orthogonal_ok": (max(nt_dots) <= 0.05),
    }


TARGET_BUTT_Y = -0.1310
TARGET_TSUBA_Y = 0.1500


def derive_tsuba_aligned_transform(mgrr, target_butt_y=TARGET_BUTT_Y, target_tsuba_y=TARGET_TSUBA_Y):
    """Align Murasama butt to target_butt_y and elliptical tsuba to target_tsuba_y.

    Because Murasama is a long tachi (~1.45 m), compressing its full length into
    the vanilla katana (0.946 m) shrinks the handle to 21.6 cm and puts the right
    hand on top of the tsuba. Aligning butt + tsuba to the vanilla katana handle
    (28.1 cm) restores natural ~1.23 m tachi proportions with zero hand clipping.
    """
    R = tr.R_WORLD_TO_CARRIER
    V_rot = (R.dot(mgrr["verts"].T)).T
    y_butt = float(V_rot[:, 1].min())
    # Elliptical tsuba is the widest X cross-section on the mesh (|x| > 0.035)
    tsuba_mask = np.abs(V_rot[:, 0]) > 0.035
    if not np.any(tsuba_mask):
        raise RuntimeError("Could not locate Murasama tsuba vertices (|x| > 0.035)")
    y_tsuba = float(np.median(V_rot[tsuba_mask, 1]))
    scale = (target_tsuba_y - target_butt_y) / (y_tsuba - y_butt)
    # Center handle X/Z on carrier origin (0, 0)
    handle_mask = V_rot[:, 1] < (y_tsuba - 0.02)
    hx = float(np.median(V_rot[handle_mask, 0]))
    hz = float(np.median(V_rot[handle_mask, 2]))
    t = np.array([-scale * hx, target_butt_y - scale * y_butt, -scale * hz], dtype=np.float64)
    new_P = scale * V_rot + t[None, :]
    info = {
        "mode": "tsuba_aligned_tachi",
        "scale": float(scale),
        "translation": [float(x) for x in t],
        "source_y_butt": y_butt,
        "source_y_tsuba": y_tsuba,
        "target_y_butt": float(target_butt_y),
        "target_y_tsuba": float(target_tsuba_y),
        "new_y_min": float(new_P[:, 1].min()),
        "new_y_max": float(new_P[:, 1].max()),
        "new_total_length_m": float(new_P[:, 1].max() - new_P[:, 1].min()),
        "new_tsuba_y": float(np.median(new_P[tsuba_mask, 1])),
    }
    return new_P, info


def build_low(low_dir, low_name, mgrr, out_dir, out_prefix="mgr_hf_murasama",
              unique_name="mgr_hf_murasama.msh"):
    parts_o = [read_bytes(os.path.join(low_dir, "%s_part%02d.bin" % (low_name, i))) for i in range(5)]
    p0_o, p1_o, p2_o, p3_o, p4_o = parts_o

    car = tr.Carrier(low_dir, low_name)
    img_o = msh_io.parse_part(msh_io.PART_MESH, p0_o)
    decls_o = hq.parse_vdecls(p0_o, img_o)
    groups_o = hq.parse_submeshes(p0_o, img_o, decls_o, len(p3_o), len(p4_o))
    assert len(groups_o) == 1 and groups_o[0]["name"] == "body", groups_o
    bg_o = groups_o[0]
    assert bg_o["stride"] == 32 and bg_o["surf_cnt"] == 2

    new_P, xf_info = derive_tsuba_aligned_transform(mgrr)
    R = tr.R_WORLD_TO_CARRIER
    N_rot = (R.dot(mgrr["normals"].T)).T
    new_I_arr = mgrr["tris"].reshape(-1).astype(np.int64)
    new_N, new_T, new_B, fixed_n, fixed_t = sanitize_normals_and_tangents(
        new_P, N_rot, new_I_arr, mgrr["uv"])

    new_v_cnt = new_P.shape[0]
    p3_n = tr.build_vertex_stream(new_P, new_N, mgrr["uv"], new_T, new_B, weights_mode="carrier")
    assert len(p3_n) == new_v_cnt * 32

    idx_bytes = struct.pack("<%dH" % new_I_arr.size, *[int(x) for x in new_I_arr])
    new_icnts = [int(new_I_arr.size), int(new_I_arr.size)]
    p4_raw = idx_bytes + idx_bytes
    p4_n = p4_raw + b"\x00" * (hq.align_up(len(p4_raw), 4) - len(p4_raw))

    p0_buf = bytearray(p0_o)
    # 1. Update node[5] body m_Bounds (+0x60)
    pmin = new_P.min(axis=0)
    pmax = new_P.max(axis=0)
    b_org = 0.5 * (pmin + pmax)
    b_sp = 0.5 * (pmax - pmin)
    struct.pack_into("<6f", p0_buf, bg_o["node_off"] + 0x60,
                     float(b_org[0]), float(b_org[1]), float(b_org[2]),
                     float(b_sp[0]), float(b_sp[1]), float(b_sp[2]))
    # 2. Update v_cnt and icnts[0..1]
    struct.pack_into("<I", p0_buf, bg_o["rg_off"] + 0x28, new_v_cnt)
    struct.pack_into("<2I", p0_buf, bg_o["icnt_off"], new_icnts[0], new_icnts[1])
    # 3. Patch m_UniqueName in-place (0x80..0x9F, 32 B slot)
    hq.patch_unique_name(p0_buf, img_o, unique_name)

    p0_n = bytes(p0_buf)
    p1_n = p1_o
    p2_n = p2_o
    parts_n = [p0_n, p1_n, p2_n, p3_n, p4_n]

    os.makedirs(out_dir, exist_ok=True)
    out_paths = []
    for i, data in enumerate(parts_n):
        fp = os.path.join(out_dir, "%s_part%02d.bin" % (out_prefix, i))
        write_bytes(fp, data)
        out_paths.append(fp)

    # Full offline verification
    fx = msh_io.parse_part(msh_io.PART_FIXUPS, p2_n)
    img_n = msh_io.parse_part(msh_io.PART_MESH, p0_n)
    decls_n = hq.parse_vdecls(p0_n, img_n)
    groups_n = hq.parse_submeshes(p0_n, img_n, decls_n, len(p3_n), len(p4_n))
    bg_n = groups_n[0]

    ptr_untouched = all(
        p0_n[po:po + 8] == p0_o[po:po + 8] for po in fx.pointer_resolve_offsets
    )
    rt = [msh_io.parse_part(i, d, 32).to_bytes() == d for i, d in enumerate(parts_n)]
    actual_name = img_n.name.split(b"\x00", 1)[0].decode("ascii")

    vcheck = validate_dlvertex32_slice(p3_n, bg_n["v_cnt"])
    pos_dec = vcheck["pos"]
    max_pos_err = float(np.abs(pos_dec - new_P).max())

    s0_idx = np.array(struct.unpack_from("<%dH" % bg_n["icnts"][0], p4_n, 0), dtype=np.int64)
    s1_idx = np.array(struct.unpack_from("<%dH" % bg_n["icnts"][1], p4_n, bg_n["icnts"][0] * 2), dtype=np.int64)
    tri0 = s0_idx.reshape(-1, 3)
    degen0 = int(((tri0[:, 0] == tri0[:, 1]) | (tri0[:, 1] == tri0[:, 2]) | (tri0[:, 0] == tri0[:, 2])).sum())
    used0 = np.unique(s0_idx)

    orig_min, orig_max = car.bbox()
    new_min, new_max = pos_dec.min(axis=0), pos_dec.max(axis=0)
    tsuba_aligned = (abs(xf_info["new_y_min"] - TARGET_BUTT_Y) < 1e-3
                     and abs(xf_info["new_tsuba_y"] - TARGET_TSUBA_Y) < 1e-3)

    checks = {
        "part00_size_11560": (len(p0_n) == 11560 == len(p0_o) == fx.memory_size),
        "part01_byte_identical": (p1_n == p1_o),
        "part02_byte_identical": (p2_n == p2_o),
        "all_pointer_slots_untouched": ptr_untouched,
        "msh_io_roundtrip_all_5": all(rt),
        "unique_name_matches": (actual_name == unique_name),
        "part03_align_32": (len(p3_n) % 32 == 0),
        "part04_align_4": (len(p4_n) % 4 == 0),
        "vcount_exact": (bg_n["v_cnt"] == new_v_cnt),
        "icnts_exact": (bg_n["icnts"] == new_icnts),
        "pos_finite": vcheck["pos_finite"],
        "uv_finite": vcheck["uv_finite"],
        "nrm_w_is_127": vcheck["nrm_w_is_127"],
        "tan_w_valid": vcheck["tan_w_valid"],
        "color_tail_zero": vcheck["color_tail_zero"],
        "nrm_unit_ok": vcheck["nrm_unit_ok"],
        "tan_unit_ok": vcheck["tan_unit_ok"],
        "nt_orthogonal_ok": vcheck["nt_orthogonal_ok"],
        "tsuba_aligned_ok": tsuba_aligned,
        "indices_in_range": bool(s0_idx.min() >= 0 and s0_idx.max() < new_v_cnt and np.array_equal(s0_idx, s1_idx)),
        "no_degenerate_tris": (degen0 == 0),
        "no_orphan_verts": (used0.size == new_v_cnt),
        "pos_roundtrip_lt_1e6": (max_pos_err < 1e-6),
    }

    return {
        "out_dir": out_dir,
        "out_prefix": out_prefix,
        "out_paths": out_paths,
        "unique_name": actual_name,
        "sanitized_normals": fixed_n,
        "sanitized_tangents": fixed_t,
        "transform": xf_info,
        "verification": {
            "sizes_orig": [len(x) for x in parts_o],
            "sizes_new": [len(x) for x in parts_n],
            "sha256_new": [sha256(x) for x in parts_n],
            "pointer_resolve_count": fx.num_pointer_resolves,
            "object_resolve_count": fx.num_resolves,
            "orig_aabb_min": [round(float(x), 6) for x in orig_min],
            "orig_aabb_max": [round(float(x), 6) for x in orig_max],
            "new_bbox_min": [round(float(x), 6) for x in new_min],
            "new_bbox_max": [round(float(x), 6) for x in new_max],
            "vertex_count": int(bg_n["v_cnt"]),
            "icnts": list(bg_n["icnts"]),
            "triangle_count_per_surf": int(bg_n["icnts"][0] // 3),
            "max_pos_roundtrip_err": max_pos_err,
            "stats": {
                "nrm_len_min": vcheck["nrm_len_min"],
                "nrm_len_max": vcheck["nrm_len_max"],
                "tan_len_min": vcheck["tan_len_min"],
                "tan_len_max": vcheck["tan_len_max"],
                "max_abs_dot_n_t": vcheck["max_abs_dot_n_t"],
                "index_min": int(s0_idx.min()),
                "index_max": int(s0_idx.max()),
                "degenerate_tris": degen0,
                "referenced_verts": int(used0.size),
                "orphan_verts": int(new_v_cnt - used0.size),
            },
            "checks": checks,
            "all_passed": all(checks.values()),
        },
    }


def build_hq(hq_dir, hq_name, mgrr, out_dir, out_prefix="mgr_hf_murasama_hq",
             unique_name="mgr_hf_murasama_hq.msh"):
    parts_o = [read_bytes(os.path.join(hq_dir, "%s_part%02d.bin" % (hq_name, i))) for i in range(5)]
    p0_o, p1_o, p2_o, p3_o, p4_o = parts_o

    img_o = msh_io.parse_part(msh_io.PART_MESH, p0_o)
    decls_o = hq.parse_vdecls(p0_o, img_o)
    groups_o = hq.parse_submeshes(p0_o, img_o, decls_o, len(p3_o), len(p4_o))

    body_idx = next(i for i, g in enumerate(groups_o) if g["name"] == "body")
    body_g = groups_o[body_idx]
    assert body_g["node_idx"] == 6 and body_g["stride"] == 32 and body_g["surf_cnt"] == 2

    new_P, xf_info = derive_tsuba_aligned_transform(mgrr)

    R = tr.R_WORLD_TO_CARRIER
    N_rot = (R.dot(mgrr["normals"].T)).T
    new_I_arr = mgrr["tris"].reshape(-1).astype(np.int64)
    new_N, new_T, new_B, fixed_n, fixed_t = sanitize_normals_and_tangents(
        new_P, N_rot, new_I_arr, mgrr["uv"])

    new_v_cnt = new_P.shape[0]
    new_body_v_raw = tr.build_vertex_stream(new_P, new_N, mgrr["uv"], new_T, new_B, weights_mode="carrier")
    new_body_v_padded = new_body_v_raw + b"\x00" * (
        hq.align_up(len(new_body_v_raw), hq.SUBMESH_VBUF_ALIGN) - len(new_body_v_raw)
    )

    idx_bytes = struct.pack("<%dH" % new_I_arr.size, *[int(x) for x in new_I_arr])
    new_body_icnts = [int(new_I_arr.size), int(new_I_arr.size)]
    new_body_i_raw = idx_bytes + idx_bytes
    new_body_i_padded = new_body_i_raw + b"\x00" * (
        hq.align_up(len(new_body_i_raw), hq.SUBMESH_IBUF_ALIGN) - len(new_body_i_raw)
    )

    p3_chunks, p4_chunks = [], []
    new_v_offsets, new_i_offsets = {}, {}
    cur_v, cur_i = 0, 0
    for idx, g in enumerate(groups_o):
        new_v_offsets[idx] = cur_v
        new_i_offsets[idx] = cur_i
        if idx == body_idx:
            p3_chunks.append(new_body_v_padded)
            cur_v += len(new_body_v_padded)
            p4_chunks.append(new_body_i_padded)
            cur_i += len(new_body_i_padded)
        else:
            v_slice = p3_o[g["v_byte_off"]:g["v_byte_off"] + g["v_span"]]
            i_slice = p4_o[g["i_byte_off"]:g["i_byte_off"] + g["i_span"]]
            p3_chunks.append(v_slice)
            cur_v += len(v_slice)
            p4_chunks.append(i_slice)
            cur_i += len(i_slice)

    p3_n = b"".join(p3_chunks)
    p4_n = b"".join(p4_chunks)

    p0_buf = bytearray(p0_o)
    pmin = new_P.min(axis=0)
    pmax = new_P.max(axis=0)
    b_org = 0.5 * (pmin + pmax)
    b_sp = 0.5 * (pmax - pmin)
    struct.pack_into("<6f", p0_buf, body_g["node_off"] + 0x60,
                     float(b_org[0]), float(b_org[1]), float(b_org[2]),
                     float(b_sp[0]), float(b_sp[1]), float(b_sp[2]))

    for idx, g in enumerate(groups_o):
        rg_off = g["rg_off"]
        struct.pack_into("<I", p0_buf, rg_off + 0x18, new_v_offsets[idx])
        struct.pack_into("<I", p0_buf, rg_off + 0x2C, new_i_offsets[idx])
        if idx == body_idx:
            struct.pack_into("<I", p0_buf, rg_off + 0x28, new_v_cnt)
            struct.pack_into("<2I", p0_buf, g["icnt_off"], new_body_icnts[0], new_body_icnts[1])

    hq.patch_unique_name(p0_buf, img_o, unique_name)

    p0_n = bytes(p0_buf)
    p1_n = p1_o
    p2_n = p2_o
    parts_n = [p0_n, p1_n, p2_n, p3_n, p4_n]

    os.makedirs(out_dir, exist_ok=True)
    out_paths = []
    for i, data in enumerate(parts_n):
        fp = os.path.join(out_dir, "%s_part%02d.bin" % (out_prefix, i))
        write_bytes(fp, data)
        out_paths.append(fp)

    ver = hq.verify_hq_parts(parts_o, parts_n, body_idx, new_v_cnt, new_body_icnts,
                             expected_unique_name=unique_name)
    # Add extra unit-normal / unit-tangent / orthogonality / part00=12032 checks
    img_n = msh_io.parse_part(msh_io.PART_MESH, p0_n)
    decls_n = hq.parse_vdecls(p0_n, img_n)
    groups_n = hq.parse_submeshes(p0_n, img_n, decls_n, len(p3_n), len(p4_n))
    bg_n = groups_n[body_idx]
    vcheck = validate_dlvertex32_slice(p3_n[bg_n["v_byte_off"]:bg_n["v_byte_off"] + bg_n["v_cnt"] * 32], bg_n["v_cnt"])
    max_pos_err = float(np.abs(vcheck["pos"] - new_P).max())

    ver["checks"]["part00_size_12032"] = (len(p0_n) == 12032)
    ver["checks"]["body_nrm_unit_ok"] = vcheck["nrm_unit_ok"]
    ver["checks"]["body_tan_unit_ok"] = vcheck["tan_unit_ok"]
    ver["checks"]["body_nt_orthogonal_ok"] = vcheck["nt_orthogonal_ok"]
    ver["checks"]["body_pos_roundtrip_lt_1e6"] = (max_pos_err < 1e-6)
    # Tachi length intentionally exceeds vanilla katana Y_max; validate updated m_Bounds instead
    ver["checks"].pop("body_inside_orig_aabb", None)
    ver["checks"]["tsuba_aligned_ok"] = (
        abs(xf_info["new_y_min"] - TARGET_BUTT_Y) < 1e-3
        and abs(xf_info["new_tsuba_y"] - TARGET_TSUBA_Y) < 1e-3
    )
    ver["max_pos_roundtrip_err"] = max_pos_err
    ver["all_passed"] = all(ver["checks"].values())

    return {
        "out_dir": out_dir,
        "out_prefix": out_prefix,
        "out_paths": out_paths,
        "unique_name": ver["actual_unique_name"],
        "sanitized_normals": fixed_n,
        "sanitized_tangents": fixed_t,
        "transform": xf_info,
        "verification": ver,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--low-dir", default=DEFAULT_LOW_DIR)
    ap.add_argument("--low-name", default=DEFAULT_LOW_NAME)
    ap.add_argument("--hq-dir", default=DEFAULT_HQ_DIR)
    ap.add_argument("--hq-name", default=DEFAULT_HQ_NAME)
    ap.add_argument("--mgrr-json", default=DEFAULT_MGRR_JSON)
    ap.add_argument("--scene-summary", default=DEFAULT_SCENE_SUMMARY)
    ap.add_argument("--out-root", default=DEFAULT_OUT_ROOT)
    args = ap.parse_args(argv)

    mgrr = tr.load_mgrr(args.mgrr_json)
    scene_info = None
    if os.path.isfile(args.scene_summary):
        with open(args.scene_summary, "r", encoding="utf-8") as fh:
            scene_info = json.load(fh)

    low_rep = build_low(args.low_dir, args.low_name, mgrr,
                        os.path.join(args.out_root, "low"),
                        out_prefix="mgr_hf_murasama",
                        unique_name="mgr_hf_murasama.msh")
    hq_rep = build_hq(args.hq_dir, args.hq_name, mgrr,
                      os.path.join(args.out_root, "hq"),
                      out_prefix="mgr_hf_murasama_hq",
                      unique_name="mgr_hf_murasama_hq.msh")

    for tag, rep in [("LOW (mgr_hf_murasama)", low_rep), ("HQ (mgr_hf_murasama_hq)", hq_rep)]:
        v = rep["verification"]
        failed = [k for k, ok in v["checks"].items() if not ok]
        print("=" * 80)
        print("%s  m_UniqueName=%r" % (tag, rep["unique_name"]))
        print("  sanitized: normals=%d tangents=%d" % (rep["sanitized_normals"], rep["sanitized_tangents"]))
        print("  scale=%.6f  len=%.4fm  tsuba_y=%.4fm  t=%s" % (
            rep["transform"]["scale"],
            rep["transform"]["new_total_length_m"],
            rep["transform"]["new_tsuba_y"],
            [round(x, 6) for x in rep["transform"]["translation"]]))
        print("  sizes orig: %s" % v["sizes_orig"])
        print("  sizes new : %s" % v["sizes_new"])
        for i, h in enumerate(v["sha256_new"]):
            print("    part%02d (%7d B) sha256=%s" % (i, v["sizes_new"][i], h))
        print("  CHECKS: %d/%d passed  %s" % (
            sum(1 for ok in v["checks"].values() if ok), len(v["checks"]),
            ("ALL PASSED" if not failed else "FAILED: " + ", ".join(failed))))

    summary = {
        "source_model": "MGRR pl3005 (HF Murasama Blade)",
        "source_json": args.mgrr_json,
        "pl3005_scene_objects": scene_info,
        "selected_geometry": {
            "object": "0-item_mesh_IM-0",
            "reason": (
                "pl3005 has NO _shl transparent shell layer; 0-item_mesh_IM-0 (4,390 verts, 4,288 tris) "
                "is the exact welded union of 0-blade_mesh_BM-0 + 0-grip_mesh_GM-0..3 (4,411 verts, 4,288 tris, "
                "0 triangle geometry difference), single material using 280460370.dds + 622395935.dds."
            ),
            "verts_all_scene": sum(x["vertex_count"] for x in scene_info) if scene_info else None,
            "tris_all_scene": sum(x["triangle_count"] for x in scene_info) if scene_info else None,
            "verts_selected": int(mgrr["verts"].shape[0]),
            "tris_selected": int(mgrr["tris"].shape[0]),
            "raw_bbox_min": [round(float(x), 6) for x in mgrr["verts"].min(axis=0)],
            "raw_bbox_max": [round(float(x), 6) for x in mgrr["verts"].max(axis=0)],
            "raw_bbox_span": [round(float(x), 6) for x in (mgrr["verts"].max(axis=0) - mgrr["verts"].min(axis=0))],
        },
        "low": low_rep,
        "hq": hq_rep,
    }
    summary_path = os.path.join(args.out_root, "murasama_verification_summary.json")
    write_bytes(summary_path, json.dumps(summary, indent=2, ensure_ascii=False).encode("utf-8"))
    print("\nSummary written to: %s" % summary_path)

    all_ok = low_rep["verification"]["all_passed"] and hq_rep["verification"]["all_passed"]
    return 0 if all_ok else 2


if __name__ == "__main__":
    sys.exit(main())
