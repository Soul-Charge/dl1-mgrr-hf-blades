#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_release_bundle.py -- Build zero-vanilla-payload dynamic .hfbp (v2) patches
and assemble the standalone Multiplayer / Invasion (VAC-safe) Chinese Khopesh cosmetic
replacer Release ZIP for DL1 x MGRR HF Blades.

Plan A (Single-slot 2-choice):
  - Replaces ONLY the vanilla Chinese Khopesh (wn_khopesh_a) model, textures, materials,
    and 256x256 inventory/shop preview icons.
  - Hides all 9 vanilla blueprint attachment submeshes (pipes/tape/mods) while keeping
    elemental VFX attachment bones intact.
  - Zero .pak modifications, zero native proxy DLLs, zero animation/FX/audio edits.
  - Supports lossless switching between HF Blade and HF Murasama on re-install.

Reads strictly from --build-dir (output of build_khopesh_replacer.py) and read-only
vanilla backup containers; NEVER modifies the game directory.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import os
import shutil
import struct
import sys
import zipfile
import zlib
from typing import Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
WORKSPACE_ROOT = os.path.abspath(os.path.join(REPO_ROOT, "..", ".."))
for sub in (os.path.join(REPO_ROOT, "tools", "rp6"), os.path.join(REPO_ROOT, "tools", "tex")):
    if sub not in sys.path:
        sys.path.insert(0, sub)

import rpack  # noqa: E402
import mp_mat  # noqa: E402

VARIANTS = ("hf_blade", "hf_murasama")
VARIANT_OTHER = {"hf_blade": "hf_murasama", "hf_murasama": "hf_blade"}
VARIANT_TEX_NAMES = {
    "hf_blade": ("mgr_hf_blade_dif", "mgr_hf_blade_nrm"),
    "hf_murasama": (
        "mgr_hf_murasama_dif",
        "mgr_hf_murasama_nrm",
        "mgr_hf_murasama_spc",
        "mgr_hf_murasama_ems",
    ),
}
VARIANT_MAT_NAMES = {
    "hf_blade": (
        "mgr_hf_blade.mat",
        "mgr_hf_blade_hl.mat",
        "mgr_hf_blade_blood.mat",
        "mgr_hf_blade_blood_hl.mat",
    ),
    "hf_murasama": (
        "mgr_hf_murasama.mat",
        "mgr_hf_murasama_hl.mat",
        "mgr_hf_murasama_blood.mat",
        "mgr_hf_murasama_blood_hl.mat",
    ),
}
KHOPESH_HQ_NAMES = ("wn_khopesh_a_hq", "wn_khopesh_a_dm_a_hq", "wn_khopesh_a_dm_b_hq")
KHOPESH_SHOP_NAMES = ("wn_khopesh_a#default", "wn_khopesh_a#wn_khopesh_a_hq_2")


def quarantine_existing(path: str) -> None:
    """Move pre-existing build output to workspace Trash/ instead of deleting."""
    if not os.path.exists(path):
        return
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    trash_dir = os.path.join(WORKSPACE_ROOT, "Trash", f"build-cache-{stamp}")
    os.makedirs(trash_dir, exist_ok=True)
    dst = os.path.join(trash_dir, os.path.basename(path))
    idx = 1
    while os.path.exists(dst):
        dst = os.path.join(trash_dir, f"{os.path.basename(path)}.{idx}")
        idx += 1
    shutil.move(path, dst)


def read_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def sha256_bytes(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def pack_u16_ascii(text: str) -> bytes:
    raw = text.encode("ascii")
    return struct.pack("<H", len(raw)) + raw


def write_hfbp_v2(out_path: str, fmt: int, body: bytes) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    spec_sha = sha256_bytes(body)
    hdr = struct.pack(
        "<4sHH32sQ32sQ32s",
        b"HFBP",
        2,
        fmt,
        spec_sha,
        0,
        b"\x00" * 32,
        0,
        b"\x00" * 32,
    )
    with open(out_path, "wb") as fh:
        fh.write(hdr)
        fh.write(body)


def serialize_rp6_spec(
    added_logicals: Sequence[Tuple[str, int, Sequence[Tuple[int, int, bytes]]]],
    replaced_logicals: Sequence[Tuple[str, Sequence[Optional[Tuple[int, bytes, Sequence[bytes]]]]]],
) -> bytes:
    """Serialize HFBP v2 RP6 body (with optional trailing replaced_logicals block)."""
    body = bytearray()
    body += struct.pack("<BB", 0, 0)  # has_fx=0, has_anim=0

    # Added logicals
    body += struct.pack("<I", len(added_logicals))
    for lname, lg_bf, parts in added_logicals:
        body += pack_u16_ascii(lname)
        body += struct.pack("<II", lg_bf, len(parts))
        for type_id, mid8, raw in parts:
            z = zlib.compress(raw, 9)
            body += struct.pack("<BBII", type_id & 0xFF, mid8 & 0xFF, len(raw), len(z)) + z

    # Replaced logicals (trailing optional extension)
    if replaced_logicals:
        body += struct.pack("<I", len(replaced_logicals))
        for lname, rparts in replaced_logicals:
            body += pack_u16_ascii(lname)
            body += struct.pack("<I", len(rparts))
            for rp_item in rparts:
                if rp_item is None:
                    body += struct.pack("<B", 0)
                else:
                    exp_tid, raw, alt_shas = rp_item
                    z = zlib.compress(raw, 9)
                    tsha = sha256_bytes(raw)
                    body += struct.pack("<BBII", 1, exp_tid & 0xFF, len(raw), len(z)) + z
                    body += tsha
                    body += struct.pack("<B", len(alt_shas))
                    for asha in alt_shas:
                        assert len(asha) == 32
                        body += asha
    return bytes(body)


def build_abdm_hfbp_from_pair(
    orig_mp_path: str,
    patched_mp_path: str,
    stale_mat_names: Sequence[str],
    out_hfbp: str,
) -> None:
    orig_mp = mp_mat.AbdmFile(orig_mp_path)
    pat_mp = mp_mat.AbdmFile(patched_mp_path)
    orig_sh = {e[0] for e in orig_mp.string_entries}
    orig_mh = {e[0] for e in orig_mp.material_entries}

    ops: List[Tuple[int, str, int, bytes]] = []
    for h, off, l1, _ in pat_mp.string_entries:
        if h not in orig_sh:
            s_bytes = pat_mp.raw[off : off + l1]
            assert s_bytes.endswith(b"\x00"), "ABDM string missing NUL"
            ops.append((off, "S", h, s_bytes))
    for h, off, l1, _ in pat_mp.material_entries:
        if h not in orig_mh:
            m_bytes = pat_mp.raw[off : off + l1]
            ops.append((off, "M", h, m_bytes))

    ops.sort(key=lambda x: x[0])
    assert ops, f"No added ABDM ops in {patched_mp_path}"

    raw_ops = bytearray()
    raw_ops += struct.pack("<I", len(ops))
    for _off, kind, h, payload in ops:
        op_code = 1 if kind == "S" else 2
        raw_ops += struct.pack("<BII", op_code, h, len(payload)) + payload

    z_ops = zlib.compress(bytes(raw_ops), 9)
    body = bytearray()
    body += struct.pack("<II", len(raw_ops), len(z_ops)) + z_ops

    # Trailing optional stale opposite-blade material hashes (enables clean Blade <-> Murasama switch detection)
    stale_hashes = [mp_mat.abdm_hash(nm) for nm in stale_mat_names]
    body += struct.pack("<I", len(stale_hashes))
    for sh in stale_hashes:
        body += struct.pack("<I", sh)

    write_hfbp_v2(out_hfbp, 2, bytes(body))


def inspect_tex_template(weapons_rpack_path: str, template_name: str = "wn_short_sword_c") -> Tuple[int, List[Tuple[int, int]]]:
    """Read logical bitfields and per-part (type_id, entry_mid8) for a vanilla 3-part texture."""
    with rpack.Rpack(weapons_rpack_path) as rp:
        li = rp.find_logical(template_name)
        assert li is not None, f"Template texture {template_name!r} not found in {weapons_rpack_path}"
        lh = rp.logicals[li]
        pids = rp.logical_part_indices(li)
        assert len(pids) == 3, f"Expected 3-part texture template, got {len(pids)}"
        part_meta = []
        for ei in pids:
            e = rp.entries[ei]
            tid = rp.types[e.section_index].type_id & 0xFF
            mid8 = (e.bitfields >> 8) & 0xFF
            part_meta.append((tid, mid8))
        return lh.bitfields, part_meta


def load_mesh_5parts(build_dir: str, variant: str, mesh_name: str) -> List[bytes]:
    mdir = os.path.join(build_dir, variant, "meshes")
    return [read_bytes(os.path.join(mdir, f"{mesh_name}_part{i:02d}.bin")) for i in range(5)]


def load_tex_3parts(build_dir: str, variant: str, tex_name: str) -> Tuple[bytes, bytes, bytes]:
    tdir = os.path.join(build_dir, variant, "textures")
    return (
        read_bytes(os.path.join(tdir, f"{tex_name}.0x20.bin")),
        read_bytes(os.path.join(tdir, f"{tex_name}.0x21.bin")),
        read_bytes(os.path.join(tdir, f"{tex_name}.0x22.bin")),
    )


def load_preview_3parts(build_dir: str, variant: str) -> Tuple[bytes, bytes, bytes]:
    pdir = os.path.join(build_dir, variant, "shop_preview")
    return (
        read_bytes(os.path.join(pdir, "preview.0x20.bin")),
        read_bytes(os.path.join(pdir, "preview.0x21.bin")),
        read_bytes(os.path.join(pdir, "preview.0x22.bin")),
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Build DL1 x MGRR Khopesh MP Cosmetic Release ZIP.")
    ap.add_argument("--build-dir", required=True, help="Output directory of build_khopesh_replacer.py")
    ap.add_argument("--weapons-rpack", required=True, help="Read-only vanilla weapons_PC.rpack (for texture template metadata)")
    ap.add_argument("--mp-src", required=True, help="Read-only vanilla optimized_dx11.mp")
    ap.add_argument("--patcher-exe", required=True, help="Compiled hf_blades_patcher.exe path")
    ap.add_argument("--out-dir", required=True, help="Output directory for staging and final release ZIP")
    ap.add_argument("--version", default="0.1.0", help="Release version string (without leading v)")
    args = ap.parse_args()

    if not os.path.isfile(args.patcher_exe):
        raise SystemExit(f"Missing patcher executable: {args.patcher_exe}")

    os.makedirs(args.out_dir, exist_ok=True)
    stage_root = os.path.join(args.out_dir, f"stage-khopesh-mp-v{args.version}")
    quarantine_existing(stage_root)

    inst_dir = os.path.join(stage_root, "installer")
    patches_root = os.path.join(inst_dir, "patches")
    os.makedirs(patches_root, exist_ok=True)

    # Read 3-part texture metadata once from read-only vanilla weapons_PC.rpack
    tex_lg_bf, tex_part_meta = inspect_tex_template(args.weapons_rpack, "wn_short_sword_c")
    assert [m[0] for m in tex_part_meta] == [0x20, 0x21, 0x22], tex_part_meta

    # Preload both variants' parts so each variant can embed the opposite variant's SHA-256 as alt_sha256
    world_parts = {v: load_mesh_5parts(args.build_dir, v, "wn_khopesh_a") for v in VARIANTS}
    hq_parts = {
        v: {nm: load_mesh_5parts(args.build_dir, v, nm) for nm in KHOPESH_HQ_NAMES}
        for v in VARIANTS
    }
    prev_parts = {v: load_preview_3parts(args.build_dir, v) for v in VARIANTS}

    print("=== [1/3] Generating 8 zero-vanilla-payload HFBP v2 patches (4 per blade) ===")
    for v in VARIANTS:
        other = VARIANT_OTHER[v]
        v_pdir = os.path.join(patches_root, v)
        os.makedirs(v_pdir, exist_ok=True)

        # 1a. common_meshes_PC.rpack.hfbp (replace wn_khopesh_a parts 0, 3, 4; keep 1, 2 verbatim)
        wp_cur = world_parts[v]
        wp_alt = world_parts[other]
        cm_body = serialize_rp6_spec(
            added_logicals=[],
            replaced_logicals=[
                (
                    "wn_khopesh_a",
                    [
                        (0x10, wp_cur[0], [sha256_bytes(wp_alt[0])]),
                        None,
                        None,
                        (0xF0, wp_cur[3], [sha256_bytes(wp_alt[3])]),
                        (0xF1, wp_cur[4], [sha256_bytes(wp_alt[4])]),
                    ],
                )
            ],
        )
        cm_out = os.path.join(v_pdir, "common_meshes_PC.rpack.hfbp")
        write_hfbp_v2(cm_out, 1, cm_body)

        # 1b. weapons_PC.rpack.hfbp (add per-blade textures + replace 3 khopesh HQ meshes parts 0, 3, 4)
        wp_added = []
        for tname in VARIANT_TEX_NAMES[v]:
            t3 = load_tex_3parts(args.build_dir, v, tname)
            wp_added.append(
                (
                    tname,
                    tex_lg_bf,
                    [(tex_part_meta[i][0], tex_part_meta[i][1], t3[i]) for i in range(3)],
                )
            )
        wp_replaced = []
        for nm in KHOPESH_HQ_NAMES:
            cur5 = hq_parts[v][nm]
            alt5 = hq_parts[other][nm]
            wp_replaced.append(
                (
                    nm,
                    [
                        (0x10, cur5[0], [sha256_bytes(alt5[0])]),
                        None,
                        None,
                        (0xF0, cur5[3], [sha256_bytes(alt5[3])]),
                        (0xF1, cur5[4], [sha256_bytes(alt5[4])]),
                    ],
                )
            )
        wp_body = serialize_rp6_spec(added_logicals=wp_added, replaced_logicals=wp_replaced)
        wp_out = os.path.join(v_pdir, "weapons_PC.rpack.hfbp")
        write_hfbp_v2(wp_out, 1, wp_body)

        # 1c. optimized_dx11.mp.hfbp (per-blade 4 ABDM materials + opposite blade stale hashes)
        mp_patched = os.path.join(args.build_dir, v, "materials", "optimized_dx11.mp")
        mp_out = os.path.join(v_pdir, "optimized_dx11.mp.hfbp")
        build_abdm_hfbp_from_pair(args.mp_src, mp_patched, VARIANT_MAT_NAMES[other], mp_out)

        # 1d. menu_shop_items_PC.rpack.hfbp (replace parts 1 & 2 on both khopesh skins; keep part 0)
        pr_cur = prev_parts[v]
        pr_alt = prev_parts[other]
        shop_replaced = [
            (
                sname,
                [
                    None,
                    (0x21, pr_cur[1], [sha256_bytes(pr_alt[1])]),
                    (0x22, pr_cur[2], [sha256_bytes(pr_alt[2])]),
                ],
            )
            for sname in KHOPESH_SHOP_NAMES
        ]
        shop_body = serialize_rp6_spec(added_logicals=[], replaced_logicals=shop_replaced)
        shop_out = os.path.join(v_pdir, "menu_shop_items_PC.rpack.hfbp")
        write_hfbp_v2(shop_out, 1, shop_body)

        for fp in (cm_out, wp_out, mp_out, shop_out):
            print(f"  {v}/{os.path.basename(fp):32s} -> {os.path.getsize(fp)/1024:8.1f} KB")

    print("=== [2/3] Staging patcher, installer scripts, and bilingual documentation ===")
    shutil.copy2(args.patcher_exe, os.path.join(inst_dir, "hf_blades_patcher.exe"))
    tpl_dir = os.path.join(HERE, "templates")
    for bat in ("Backup_Saves.bat", "Install_Mod.bat", "Uninstall_Mod.bat"):
        shutil.copy2(os.path.join(tpl_dir, bat), os.path.join(stage_root, bat))
    shutil.copy2(os.path.join(tpl_dir, "README_EN.txt"), os.path.join(stage_root, "README_EN.txt"))
    shutil.copy2(os.path.join(tpl_dir, "README_INSTALL.txt"), os.path.join(stage_root, "安装说明_README.txt"))
    shutil.copy2(os.path.join(REPO_ROOT, "LICENSE"), os.path.join(stage_root, "LICENSE.txt"))
    for ps in ("backup_saves.ps1", "install.ps1", "uninstall.ps1"):
        shutil.copy2(os.path.join(tpl_dir, ps), os.path.join(inst_dir, ps))

    # Strict encoding invariants (.bat = pure ASCII no BOM; .ps1 = UTF-8 with BOM)
    for bat in ("Backup_Saves.bat", "Install_Mod.bat", "Uninstall_Mod.bat"):
        b = read_bytes(os.path.join(stage_root, bat))
        assert not b.startswith(b"\xef\xbb\xbf") and all(c < 128 for c in b), f"ASCII invariant failed on {bat}"
    for ps in ("backup_saves.ps1", "install.ps1", "uninstall.ps1"):
        b = read_bytes(os.path.join(inst_dir, ps))[:3]
        assert b == b"\xef\xbb\xbf", f"UTF-8 BOM invariant failed on {ps}"

    zip_name = f"DL1-MGRR-HF-Blades-Khopesh-MP-v{args.version}.zip"
    zip_path = os.path.join(args.out_dir, zip_name)
    quarantine_existing(zip_path)
    print(f"=== [3/3] Packing {zip_name} ===")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for root, _dirs, files in os.walk(stage_root):
            for fn in sorted(files):
                abs_p = os.path.join(root, fn)
                rel_p = os.path.relpath(abs_p, stage_root).replace("\\", "/")
                zf.write(abs_p, rel_p)

    zip_sz = os.path.getsize(zip_path)
    zip_sha = hashlib.sha256(read_bytes(zip_path)).hexdigest()
    print(f"DONE: {zip_path}")
    print(f"  Size   : {zip_sz:,} bytes ({zip_sz / 1024 / 1024:.2f} MB)")
    print(f"  SHA256 : {zip_sha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
