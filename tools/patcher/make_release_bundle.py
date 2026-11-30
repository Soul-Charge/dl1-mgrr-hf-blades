#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_release_bundle.py -- Build zero-vanilla-payload .hfbp container patches
and assemble the standalone end-user release ZIP archive for DL1 x MGRR HF Blades.

Usage:
    python tools/patcher/make_release_bundle.py ^
        --game-root "<DYING_LIGHT_DIR>" ^
        --dist-dir "<DIST_DIR_WITH_BUILT_PAKS_WAVS_CSB_DLL>" ^
        --patcher-exe dist/hf_blades_patcher.exe ^
        --out-dir "<OUT_RELEASE_DIR>" ^
        --version 0.1.0-beta.1
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import os
import shutil
import struct
import sys
import tempfile
import zipfile
import zlib
from typing import List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
RP6_DIR = os.path.join(REPO_ROOT, "tools", "rp6")
if RP6_DIR not in sys.path:
    sys.path.insert(0, RP6_DIR)

import rpack  # noqa: E402

CONTAINER_TARGETS = [
    ("RP6", r"DW\Data\common_meshes_PC.rpack", "common_meshes_PC.rpack.hfbp"),
    ("RP6", r"DW\Data\weapons_PC.rpack", "weapons_PC.rpack.hfbp"),
    ("RAW", r"DW\Data\optimized_dx11.mp", "optimized_dx11.mp.hfbp"),
    ("RP6", r"DW\Data\menu_shop_items_PC.rpack", "menu_shop_items_PC.rpack.hfbp"),
    ("RP6", r"DW\Data\common_anims_PC.rpack", "common_anims_PC.rpack.hfbp"),
    ("RP6", r"DW\Data\slums_PC.rpack", "slums_PC.rpack.hfbp"),
    ("RP6", r"DW\Data\old_town_PC.rpack", "old_town_PC.rpack.hfbp"),
    ("RP6", r"DW_DLC17\Data\wasteland_PC.rpack", "wasteland_PC.rpack.hfbp"),
]

REQUIRED_DIST_FILES = [
    "avifil32.dll",
    "mgrr_hf_blades.csb",
    "MGRR_HF_Blades.pak",
    "MGRR_HF_Blades_text_cn.pak",
    "MGRR_HF_Blades_text_en.pak",
    "blade_mode_enter.wav",
    "blade_mode_exit.wav",
    "murasama_iai_charge.wav",
    "murasama_iai_slash.wav",
]


def compute_fast_sig_and_full_sha(path: str) -> Tuple[int, bytes, bytes]:
    sz = os.path.getsize(path)
    fast_h = hashlib.sha256()
    fast_h.update(struct.pack("<Q", sz))
    with open(path, "rb") as fh:
        head = fh.read(min(65536, sz))
        fast_h.update(head)
        if sz > 65536:
            fh.seek(sz - 65536)
            fast_h.update(fh.read(65536))
    full_h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(4 * 1024 * 1024)
            if not chunk:
                break
            full_h.update(chunk)
    return sz, fast_h.digest(), full_h.digest()


def find_vanilla_backup(patched_path: str) -> str:
    exact = patched_path + ".backup-vanilla"
    if os.path.isfile(exact):
        return exact
    cands = sorted(glob.glob(patched_path + ".backup*"))
    if not cands:
        raise FileNotFoundError(f"No vanilla backup found next to {patched_path}")
    # Pick earliest backup (guaranteed vanilla baseline)
    return cands[0]


def read_rp6_sec_uncompressed(rp: rpack.Rpack, si: int) -> bytes:
    th = rp.types[si]
    rp._fh.seek(th.data_file_offset)
    if th.compressed:
        return zlib.decompress(rp._fh.read(th.compressed_byte_size))
    return rp._fh.read(th.data_byte_size)


def build_rp6_hfbp(orig_path: str, patched_path: str, out_hfbp: str) -> None:
    orig_sz, orig_fast, orig_sha = compute_fast_sig_and_full_sha(orig_path)
    pat_sz, pat_fast, pat_sha = compute_fast_sig_and_full_sha(patched_path)

    hdr = struct.pack(
        "<4sHHQ32s32sQ32s32s",
        b"HFBP", 1, 1,
        orig_sz, orig_fast, orig_sha,
        pat_sz, pat_fast, pat_sha,
    )

    body = bytearray()
    with rpack.Rpack(orig_path) as ro, rpack.Rpack(patched_path) as rn:
        orig_ec = len(ro.entries)
        orig_nc = len(ro.logicals)
        orig_nb = len(ro.names_block)

        assert len(ro.types) == len(rn.types), "Type count mismatch"
        assert rn.logicals[:orig_nc] == ro.logicals, "Existing logicals mutated"
        assert rn.names_indices[:orig_nc] == ro.names_indices, "Existing name indices mutated"
        assert rn.names_block[:orig_nb] == ro.names_block, "Existing names_block mutated"

        body += rn.main.pack()
        for nt in rn.types:
            body += nt.pack()

        mods: List[Tuple[int, bytes]] = []
        for idx in range(orig_ec):
            if rn.entries[idx] != ro.entries[idx]:
                mods.append((idx, rn.entries[idx].pack()))
        body += struct.pack("<I", len(mods))
        for idx, packed_ent in mods:
            body += struct.pack("<I", idx) + packed_ent

        added_ents = rn.entries[orig_ec:]
        body += struct.pack("<I", len(added_ents))
        for e in added_ents:
            body += e.pack()

        added_logs = rn.logicals[orig_nc:]
        added_nidx = rn.names_indices[orig_nc:]
        assert len(added_logs) == len(added_nidx)
        body += struct.pack("<I", len(added_logs))
        for lg in added_logs:
            body += lg.pack()
        for ni in added_nidx:
            body += struct.pack("<I", ni)

        added_names = rn.names_block[orig_nb:]
        body += struct.pack("<I", len(added_names))
        body += added_names

        for si, (ot, nt) in enumerate(zip(ro.types, rn.types)):
            ot_raw = ot.compressed_byte_size if ot.compressed else ot.data_byte_size
            nt_raw = nt.compressed_byte_size if nt.compressed else nt.data_byte_size
            if ot_raw == nt_raw and ot.data_byte_size == nt.data_byte_size:
                # Verify untouched byte equality (sample head/tail for >64MB, full otherwise)
                ro._fh.seek(ot.data_file_offset)
                rn._fh.seek(nt.data_file_offset)
                if ot_raw <= (64 << 20):
                    same = (ro._fh.read(ot_raw) == rn._fh.read(nt_raw))
                else:
                    same = (ro._fh.read(65536) == rn._fh.read(65536))
                    if same:
                        ro._fh.seek(ot.data_file_offset + ot_raw - 65536)
                        rn._fh.seek(nt.data_file_offset + nt_raw - 65536)
                        same = (ro._fh.read(65536) == rn._fh.read(65536))
                if same:
                    body += struct.pack("<B", 0)
                    continue

            if not ot.compressed and not nt.compressed:
                assert nt.data_byte_size >= ot.data_byte_size
                delta_len = nt.data_byte_size - ot.data_byte_size
                rn._fh.seek(nt.data_file_offset + ot.data_byte_size)
                raw_tail = rn._fh.read(delta_len)
                assert len(raw_tail) == delta_len
                z_tail = zlib.compress(raw_tail, 9)
                body += struct.pack("<BII", 1, len(raw_tail), len(z_tail)) + z_tail
            elif ot.compressed and nt.compressed:
                bo = read_rp6_sec_uncompressed(ro, si)
                bn = read_rp6_sec_uncompressed(rn, si)
                assert len(bn) >= len(bo) and bn[:len(bo)] == bo, f"Section {si} is not a pure append"
                raw_tail = bn[len(bo):]
                z_tail = zlib.compress(raw_tail, 9)
                body += struct.pack("<BII", 2, len(raw_tail), len(z_tail)) + z_tail
            else:
                raise RuntimeError(f"Unsupported compression transition on section {si}")

    with open(out_hfbp, "wb") as fh:
        fh.write(hdr)
        fh.write(body)


def build_raw_hfbp(orig_path: str, patched_path: str, out_hfbp: str) -> None:
    orig_sz, orig_fast, orig_sha = compute_fast_sig_and_full_sha(orig_path)
    pat_sz, pat_fast, pat_sha = compute_fast_sig_and_full_sha(patched_path)

    with open(orig_path, "rb") as f1, open(patched_path, "rb") as f2:
        b1 = f1.read()
        b2 = f2.read()

    assert len(b2) >= len(b1), "Patched raw container smaller than vanilla"
    diffs = [i for i in range(len(b1)) if b1[i] != b2[i]]
    regions: List[Tuple[int, bytes]] = []
    if diffs:
        s = e = diffs[0]
        for x in diffs[1:]:
            if x <= e + 32:
                e = x
            else:
                regions.append((s, b2[s:e + 1]))
                s = e = x
        regions.append((s, b2[s:e + 1]))

    raw_tail = b2[len(b1):]
    z_tail = zlib.compress(raw_tail, 9)

    hdr = struct.pack(
        "<4sHHQ32s32sQ32s32s",
        b"HFBP", 1, 2,
        orig_sz, orig_fast, orig_sha,
        pat_sz, pat_fast, pat_sha,
    )
    body = bytearray()
    body += struct.pack("<I", len(regions))
    for off, chunk in regions:
        body += struct.pack("<QI", off, len(chunk)) + chunk
    body += struct.pack("<II", len(raw_tail), len(z_tail)) + z_tail

    with open(out_hfbp, "wb") as fh:
        fh.write(hdr)
        fh.write(body)


def build_merged_data3_pak(main_pak: str, text_pak: str, out_pak: str) -> None:
    tmp_dir = tempfile.mkdtemp(prefix="hf_merge_pak_")
    try:
        for p in (main_pak, text_pak):
            with zipfile.ZipFile(p, "r") as zf:
                zf.extractall(tmp_dir)
        entries: List[Tuple[str, str]] = []
        for root, _dirs, files in os.walk(tmp_dir):
            for fn in files:
                abs_p = os.path.join(root, fn)
                rel_p = os.path.relpath(abs_p, tmp_dir).replace("\\", "/")
                entries.append((rel_p, abs_p))
        entries.sort(key=lambda t: t[0])
        with zipfile.ZipFile(out_pak, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for arc, abs_p in entries:
                zout.write(abs_p, arc, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build DL1 x MGRR HF Blades standalone release ZIP.")
    ap.add_argument("--game-root", required=True, help="Path to Dying Light installation with patched files + vanilla backups")
    ap.add_argument("--dist-dir", required=True, help="Directory containing built .pak, .csb, .wav, and avifil32.dll")
    ap.add_argument("--patcher-exe", required=True, help="Compiled hf_blades_patcher.exe path")
    ap.add_argument("--out-dir", required=True, help="Output directory for staging and final release ZIP")
    ap.add_argument("--version", default="0.1.0-beta.1", help="Release version string (without leading v)")
    args = ap.parse_args()

    if not os.path.isfile(args.patcher_exe):
        raise SystemExit(f"Missing patcher executable: {args.patcher_exe}")

    for fn in REQUIRED_DIST_FILES:
        fp = os.path.join(args.dist_dir, fn)
        if not os.path.isfile(fp):
            raise SystemExit(f"Missing dist file: {fp}")

    stage_root = os.path.join(args.out_dir, f"stage-v{args.version}")
    if os.path.isdir(stage_root):
        shutil.rmtree(stage_root)

    inst_dir = os.path.join(stage_root, "installer")
    patches_dir = os.path.join(inst_dir, "patches")
    files_dir = os.path.join(inst_dir, "files")
    os.makedirs(patches_dir, exist_ok=True)
    os.makedirs(files_dir, exist_ok=True)

    # 1. Generate 8 .hfbp container patches
    print("=== [1/4] Generating incremental .hfbp container patches ===")
    for kind, rel, hfbp_name in CONTAINER_TARGETS:
        patched_p = os.path.join(args.game_root, rel)
        orig_p = find_vanilla_backup(patched_p)
        out_hfbp = os.path.join(patches_dir, hfbp_name)
        if kind == "RP6":
            build_rp6_hfbp(orig_p, patched_p, out_hfbp)
        else:
            build_raw_hfbp(orig_p, patched_p, out_hfbp)
        print(f"  {hfbp_name:32s} -> {os.path.getsize(out_hfbp)/1024:8.1f} KB  (src backup: {os.path.basename(orig_p)})")

    # 2. Copy prebuilt dist files & build merged Data3_{cn,en}.pak for non-DLMM users
    print("=== [2/4] Staging mod binaries, audio, paks, and standalone Data3 packs ===")
    shutil.copy2(args.patcher_exe, os.path.join(inst_dir, "hf_blades_patcher.exe"))
    for fn in REQUIRED_DIST_FILES:
        shutil.copy2(os.path.join(args.dist_dir, fn), os.path.join(files_dir, fn))

    build_merged_data3_pak(
        os.path.join(args.dist_dir, "MGRR_HF_Blades.pak"),
        os.path.join(args.dist_dir, "MGRR_HF_Blades_text_cn.pak"),
        os.path.join(files_dir, "Data3_cn.pak"),
    )
    build_merged_data3_pak(
        os.path.join(args.dist_dir, "MGRR_HF_Blades.pak"),
        os.path.join(args.dist_dir, "MGRR_HF_Blades_text_en.pak"),
        os.path.join(files_dir, "Data3_en.pak"),
    )

    # 3. Copy installer scripts, save backup tool, and offline README
    print("=== [3/4] Copying installer entrypoints and documentation ===")
    tpl_dir = os.path.join(HERE, "templates")
    shutil.copy2(os.path.join(tpl_dir, "Backup_Saves.bat"), os.path.join(stage_root, "Backup_Saves.bat"))
    shutil.copy2(os.path.join(tpl_dir, "Configure_Mod.bat"), os.path.join(stage_root, "Configure_Mod.bat"))
    shutil.copy2(os.path.join(tpl_dir, "Install_Mod.bat"), os.path.join(stage_root, "Install_Mod.bat"))
    shutil.copy2(os.path.join(tpl_dir, "Uninstall_Mod.bat"), os.path.join(stage_root, "Uninstall_Mod.bat"))
    shutil.copy2(os.path.join(tpl_dir, "README_EN.txt"), os.path.join(stage_root, "README_EN.txt"))
    shutil.copy2(os.path.join(tpl_dir, "README_INSTALL.txt"), os.path.join(stage_root, "安装说明_README.txt"))
    shutil.copy2(os.path.join(REPO_ROOT, "LICENSE"), os.path.join(stage_root, "LICENSE.txt"))
    shutil.copy2(os.path.join(tpl_dir, "backup_saves.ps1"), os.path.join(inst_dir, "backup_saves.ps1"))
    shutil.copy2(os.path.join(tpl_dir, "configure_mod.ps1"), os.path.join(inst_dir, "configure_mod.ps1"))
    shutil.copy2(os.path.join(tpl_dir, "install.ps1"), os.path.join(inst_dir, "install.ps1"))
    shutil.copy2(os.path.join(tpl_dir, "uninstall.ps1"), os.path.join(inst_dir, "uninstall.ps1"))

    # Verify encoding invariants
    for bat in ("Backup_Saves.bat", "Configure_Mod.bat", "Install_Mod.bat", "Uninstall_Mod.bat"):
        b = open(os.path.join(stage_root, bat), "rb").read()
        assert not b.startswith(b"\xef\xbb\xbf") and all(c < 128 for c in b), f"ASCII invariant failed on {bat}"
    for ps in ("backup_saves.ps1", "configure_mod.ps1", "install.ps1", "uninstall.ps1"):
        b = open(os.path.join(inst_dir, ps), "rb").read(3)
        assert b == b"\xef\xbb\xbf", f"UTF-8 BOM invariant failed on {ps}"

    # Also build standalone lightweight save-backup ZIP for players who only want the backup tool
    backup_zip_path = os.path.join(args.out_dir, "DL1-Save-Backup-Tool.zip")
    if os.path.isfile(backup_zip_path):
        os.remove(backup_zip_path)
    with zipfile.ZipFile(backup_zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bzf:
        bzf.write(os.path.join(tpl_dir, "Backup_Saves.bat"), "Backup_Saves.bat")
        bzf.write(os.path.join(tpl_dir, "backup_saves.ps1"), "backup_saves.ps1")

    # 4. Pack release ZIP
    zip_name = f"DL1-MGRR-HF-Blades-v{args.version}.zip"
    zip_path = os.path.join(args.out_dir, zip_name)
    if os.path.isfile(zip_path):
        os.remove(zip_path)
    print(f"=== [4/4] Packing {zip_name} ===")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for root, _dirs, files in os.walk(stage_root):
            for fn in sorted(files):
                abs_p = os.path.join(root, fn)
                rel_p = os.path.relpath(abs_p, stage_root).replace("\\", "/")
                zf.write(abs_p, rel_p)

    zip_sz = os.path.getsize(zip_path)
    zip_sha = hashlib.sha256(open(zip_path, "rb").read()).hexdigest()
    print(f"DONE: {zip_path}")
    print(f"  Size   : {zip_sz:,} bytes ({zip_sz / 1024 / 1024:.2f} MB)")
    print(f"  SHA256 : {zip_sha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
