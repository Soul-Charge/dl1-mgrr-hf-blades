#!/usr/bin/env python
"""Build final zero-shift common_meshes_PC.rpack and weapons_PC.rpack with:
- Independent low-poly & HQ meshes for HF Blade (pl1012) and Murasama (pl3005)
- In-place material name patching inside part00 (zero offset/fixup shift)
- 6 custom 3-part textures appended into weapons_PC.rpack via streaming append
"""

from __future__ import annotations

import hashlib
import os
import sys
from typing import List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import rpack  # noqa: E402

ORIG_COMMON = r"<DYING_LIGHT_DIR>\DW\Data\common_meshes_PC.rpack.backup-20261122-220247"
ORIG_WEAPONS = r"<DYING_LIGHT_DIR>\DW\Data\weapons_PC.rpack.backup-20261124-225438"

BLADE_LOW_DIR = r"<WORK_DIR>\temp\20261124-append-test\parts"
BLADE_HQ_DIR = r"<WORK_DIR>\temp\20261124-hq-transplant\renamed_mgr_hf_blade_hq"
MURA_LOW_DIR = r"<WORK_DIR>\temp\20261124-murasama-mesh\low"
MURA_HQ_DIR = r"<WORK_DIR>\temp\20261124-murasama-mesh\hq"
TEX_DIR = r"<WORK_DIR>\temp\20261124-textures-materials\rpack_parts"
FX_TEX_DIR = r"<WORK_DIR>\temp\20261125-fx-stage3-mgrr-assets\rpack_parts"
OUT_DIR = r"<WORK_DIR>\temp\20261124-full-release"

MAT_SUFFIXES = ("", "_hl", "_blood", "_blood_hl")
TEX_NAMES = (
    "mgr_hf_blade_dif",
    "mgr_hf_blade_nrm",
    "mgr_hf_murasama_dif",
    "mgr_hf_murasama_nrm",
    "mgr_hf_murasama_spc",
    "mgr_hf_murasama_ems",
)
FX_TEX_NAMES = (
    "mgr_fx_hf_slash",
    "mgr_fx_crescent_wave",
    "mgr_fx_crescent_body",
    "mgr_fx_hf_lightning",
    "mgr_fx_mura_slash",
    "mgr_fx_mura_ink",
    "mgr_fx_needle_sparks",
    "mgr_fx_idle_arc",
)


def read_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def patch_part00_materials(part00: bytes, new_prefix: str) -> bytes:
    """In-place replace wn_short_sword_c{,_hl,_blood,_blood_hl}.mat in part00."""
    buf = bytearray(part00)
    for suf in MAT_SUFFIXES:
        old_s = ("wn_short_sword_c%s.mat\x00" % suf).encode("ascii")
        new_s = ("%s%s.mat\x00" % (new_prefix, suf)).encode("ascii")
        if len(new_s) > len(old_s):
            raise ValueError("material %r (%d B) exceeds slot %r (%d B)"
                             % (new_s, len(new_s), old_s, len(old_s)))
        idx = buf.find(old_s)
        if idx < 0:
            raise ValueError("material slot %r not found in part00" % old_s)
        # Ensure unique match
        if buf.find(old_s, idx + 1) >= 0:
            raise ValueError("material slot %r appears multiple times in part00" % old_s)
        padded = new_s + b"\x00" * (len(old_s) - len(new_s))
        buf[idx:idx + len(old_s)] = padded
    assert len(buf) == len(part00)
    return bytes(buf)


def load_5parts(directory: str, prefix: str) -> List[bytes]:
    return [read_bytes(os.path.join(directory, "%s_part%02d.bin" % (prefix, i))) for i in range(5)]


def load_tex_3parts(name: str, base_dir: str = TEX_DIR) -> Tuple[bytes, bytes, bytes]:
    return (
        read_bytes(os.path.join(base_dir, "%s.0x20.bin" % name)),
        read_bytes(os.path.join(base_dir, "%s.0x21.bin" % name)),
        read_bytes(os.path.join(base_dir, "%s.0x22.bin" % name)),
    )


def verify_pack(orig_path: str, new_path: str, expected_additions: List[Tuple[str, List[bytes]]],
                skip_sec4_full: bool = False) -> None:
    with rpack.Rpack(orig_path) as ro, rpack.Rpack(new_path) as rn:
        assert rn.main.log_res_count == ro.main.log_res_count + len(expected_additions)
        log_diffs = sum(
            1 for i in range(len(ro.logicals))
            if ro.logicals[i] != rn.logicals[i] or ro.logical_name(i) != rn.logical_name(i)
        )
        ent_diffs = sum(
            1 for i in range(len(ro.entries))
            if ro.entries[i] != rn.entries[i]
        )
        assert log_diffs == 0 and ent_diffs == 0, f"zero-shift broken: log={log_diffs} ent={ent_diffs}"
        # Contiguity check
        cur = rn.header_size()
        for si, th in enumerate(rn.types):
            raw = th.compressed_byte_size if th.compressed else th.data_byte_size
            assert th.data_file_offset == cur, f"sec {si} gap"
            cur += raw
        if skip_sec4_full:
            o4, n4 = ro.types[4], rn.types[4]
            ro._fh.seek(o4.data_file_offset)
            rn._fh.seek(n4.data_file_offset)
            assert ro._fh.read(65536) == rn._fh.read(65536)
            ro._fh.seek(o4.data_file_offset + o4.data_byte_size - 65536)
            rn._fh.seek(n4.data_file_offset + o4.data_byte_size - 65536)
            assert ro._fh.read(65536) == rn._fh.read(65536)
        # Verify each added logical resource byte-for-byte
        for name, exp_parts in expected_additions:
            li = rn.find_logical(name)
            assert li is not None, f"missing added logical {name}"
            pids = rn.logical_part_indices(li)
            assert len(pids) == len(exp_parts)
            for p_idx, (ei, exp) in enumerate(zip(pids, exp_parts)):
                e = rn.entries[ei]
                th = rn.types[e.section_index]
                if skip_sec4_full and e.section_index == 4:
                    # Direct seek read from uncompressed sec4 without loading 3.24 GB
                    rn._fh.seek(th.data_file_offset + e.data_offset)
                    got = rn._fh.read(e.data_byte_size)
                else:
                    got = rn.read_part(ei)
                assert got == exp, f"{name} part{p_idx} mismatch"
        print(f"VERIFIED {os.path.basename(new_path)}: 0 existing diffs, {len(expected_additions)} additions byte-identical!")


def main() -> int:
    os.makedirs(OUT_DIR, exist_ok=True)

    # 1. Prepare 4 meshes with patched material names
    blade_low = load_5parts(BLADE_LOW_DIR, "05081_wn_short_sword_c")
    blade_low[0] = rpack.patch_part00_unique_name(blade_low[0], "mgr_hf_blade.msh")
    blade_low[0] = patch_part00_materials(blade_low[0], "mgr_hf_blade")

    mura_low = load_5parts(MURA_LOW_DIR, "mgr_hf_murasama")
    mura_low[0] = patch_part00_materials(mura_low[0], "mgr_hf_murasama")

    blade_hq = load_5parts(BLADE_HQ_DIR, "mgr_hf_blade_hq")
    blade_hq[0] = patch_part00_materials(blade_hq[0], "mgr_hf_blade")

    mura_hq = load_5parts(MURA_HQ_DIR, "mgr_hf_murasama_hq")
    mura_hq[0] = patch_part00_materials(mura_hq[0], "mgr_hf_murasama")

    print("Patched material names in all 4 mesh part00 files successfully.")

    # 2. Build common_meshes_PC.rpack
    out_common = os.path.join(OUT_DIR, "common_meshes_PC.rpack")
    cm_adds = [
        rpack.LogicalAddition(name="mgr_hf_blade", parts=blade_low, template_name="wn_short_sword_c"),
        rpack.LogicalAddition(name="mgr_hf_murasama", parts=mura_low, template_name="wn_short_sword_c"),
    ]
    rep_cm = rpack.write_rpack(
        ORIG_COMMON, out_common,
        additions=cm_adds,
        stage_dir=os.path.join(OUT_DIR, "stage-cm"),
        append_replaced=True,
        stream_untouched=True,
    )
    print(f"common_meshes_PC.rpack -> size={rep_cm['size']} sha256={rep_cm['sha256']}")
    verify_pack(ORIG_COMMON, out_common, [
        ("mgr_hf_blade", blade_low),
        ("mgr_hf_murasama", mura_low),
    ])

    # 3. Build weapons_PC.rpack
    out_weapons = os.path.join(OUT_DIR, "weapons_PC.rpack")
    wp_adds = [
        rpack.LogicalAddition(name="mgr_hf_blade_hq", parts=blade_hq, template_name="wn_short_sword_c_hq"),
        rpack.LogicalAddition(name="mgr_hf_murasama_hq", parts=mura_hq, template_name="wn_short_sword_c_hq"),
    ]
    wp_expected = [
        ("mgr_hf_blade_hq", blade_hq),
        ("mgr_hf_murasama_hq", mura_hq),
    ]
    for tname in TEX_NAMES:
        tparts = list(load_tex_3parts(tname, TEX_DIR))
        wp_adds.append(rpack.LogicalAddition(name=tname, parts=tparts, template_name="wn_short_sword_c"))
        wp_expected.append((tname, tparts))
    for ftname in FX_TEX_NAMES:
        ftparts = list(load_tex_3parts(ftname, FX_TEX_DIR))
        wp_adds.append(rpack.LogicalAddition(name=ftname, parts=ftparts, template_name="wn_short_sword_c"))
        wp_expected.append((ftname, ftparts))

    rep_wp = rpack.write_rpack(
        ORIG_WEAPONS, out_weapons,
        additions=wp_adds,
        stage_dir=os.path.join(OUT_DIR, "stage-wp"),
        append_replaced=True,
        stream_untouched=True,
    )
    print(f"weapons_PC.rpack -> size={rep_wp['size']} sha256={rep_wp['sha256']}")
    verify_pack(ORIG_WEAPONS, out_weapons, wp_expected, skip_sec4_full=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
