#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_release_bundle.py -- Build zero-vanilla-payload dynamic .hfbp (v2) container patches
and assemble the standalone end-user release ZIP archive for DL1 x MGRR HF Blades.

HFBP v2 performs structure-aware dynamic injection on RP6L (.rpack) and ABDM (.mp) archives,
making the installer 100% compatible across all Steam regional depots and retail CDKeys
(Global ROW, Store direct, JP Depot 302108, Low-Violence builds, Definitive/Enhanced editions)
without redistributing a single byte of vanilla game assets.

Usage:
    python tools/patcher/make_release_bundle.py ^
        --game-root "<DYING_LIGHT_DIR>" ^
        --dist-dir "<DIST_DIR_WITH_BUILT_PAKS_WAVS_CSB_DLL>" ^
        --patcher-exe dist/hf_blades_patcher.exe ^
        --out-dir "<OUT_RELEASE_DIR>" ^
        --version 0.2.2
"""

from __future__ import annotations

import argparse
import datetime
import glob
import hashlib
import json
import os
import shutil
import struct
import sys
import zipfile
import zlib
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
WORKSPACE_ROOT = os.path.abspath(os.path.join(REPO_ROOT, "..", ".."))
RP6_DIR = os.path.join(REPO_ROOT, "tools", "rp6")
FX_DIR = os.path.join(REPO_ROOT, "tools", "fx")
SCRIPTS_DIR = os.path.join(REPO_ROOT, "tools", "scripts")
TEX_DIR = os.path.join(REPO_ROOT, "tools", "tex")
for _d in (RP6_DIR, FX_DIR, SCRIPTS_DIR, TEX_DIR):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import rpack  # noqa: E402
import fx_pack  # noqa: E402
import patch_anims_rpack as anim_mod  # noqa: E402
import mp_mat  # noqa: E402

CONTAINER_TARGETS = [
    ("RP6", r"DW\Data\common_meshes_PC.rpack", "common_meshes_PC.rpack.hfbp"),
    ("RP6", r"DW\Data\weapons_PC.rpack", "weapons_PC.rpack.hfbp"),
    ("ABDM", r"DW\Data\optimized_dx11.mp", "optimized_dx11.mp.hfbp"),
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
    "blade_mode_enter.wav",
    "blade_mode_exit.wav",
    "murasama_iai_charge.wav",
    "murasama_iai_slash.wav",
]

# Localization entry files: repo patches/texts/*.json -> installer/files/*.json
# (injected in-place into the installed language packs by lib_textsbin.ps1;
#  the prebuilt whole-table text paks are no longer needed).
NEWTEXTS_FILES = [
    ("newtexts_cn.json", "cn"),
    ("newtexts_en.json", "en"),
]
NEWTEXTS_ENTRY_COUNT = 14
NEWTEXTS_SRC_DIR = os.path.join("patches", "texts")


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


def compute_fast_sig(path: str) -> Tuple[int, bytes]:
    sz = os.path.getsize(path)
    fast_h = hashlib.sha256()
    fast_h.update(struct.pack("<Q", sz))
    with open(path, "rb") as fh:
        head = fh.read(min(65536, sz))
        fast_h.update(head)
        if sz > 65536:
            fh.seek(sz - 65536)
            fast_h.update(fh.read(65536))
    return sz, fast_h.digest()


def find_vanilla_backup(patched_path: str) -> str:
    exact = patched_path + ".backup-vanilla"
    if os.path.isfile(exact):
        return exact
    cands = sorted(glob.glob(patched_path + ".backup*"))
    if not cands:
        raise FileNotFoundError(f"No vanilla backup found next to {patched_path}")
    return cands[0]


def split_anim_actions(d1: bytes) -> List[bytes]:
    _, num_actions = struct.unpack_from("<II", d1, 0)
    pos = 8
    acts: List[bytes] = []
    for _ in range(num_actions):
        start = pos
        ncalls = struct.unpack_from("<I", d1, pos)[0]
        pos += 4
        for _c in range(ncalls):
            pos = d1.index(b"\x00", pos) + 1
            nargs = struct.unpack_from("<I", d1, pos)[0]
            pos += 4
            for _a in range(nargs):
                tag = chr(d1[pos])
                pos += 1
                if tag in ("i", "f"):
                    pos += 4
                elif tag == "s":
                    pos = d1.index(b"\x00", pos) + 1
                elif tag == "v":
                    pos += 12
                elif tag == "b":
                    pos += 1
                else:
                    raise ValueError(f"Unsupported anim action arg tag: {tag!r}")
        acts.append(d1[start:pos])
    return acts


def pack_u16_ascii(text: str) -> bytes:
    raw = text.encode("ascii")
    return struct.pack("<H", len(raw)) + raw


def upgrade_iai_patch(data: bytes) -> bytes:
    """Migrate only the four exact begin records of the pinned v0.2.0 patch."""
    header = struct.Struct("<4sHH32sQ32sQ32s")
    magic, version, kind, digest, size, sig, _, _ = header.unpack_from(data)
    body = data[header.size:]
    if (magic, version, kind) != (b"HFBP", 2, 1) or hashlib.sha256(body).digest() != digest:
        raise ValueError("Invalid RP6 patch")
    fx, anim, length, packed = struct.unpack_from("<BBII", body)
    raw = zlib.decompress(body[10:10 + packed])
    if (fx, anim, len(raw)) != (0, 1, length):
        raise ValueError("Expected animation merge block")

    for direction in ("lr", "rl"):
        name = pack_u16_ascii(f"fpp_mgrmura_melee_attack_ch_{direction}_begin")

        def record(blend, end, pose):
            fields = struct.pack(anim_mod.REC_FMT, 0, 588, 0, 0, 1, blend, 30., 0., end,
                                 0, 0, 0, 0, 32761)
            return name + fields + struct.pack("<I", 0) + pack_u16_ascii(pose)

        old = record(.15, 4.5, "m_fpp_mgrmura_ready")
        if raw.count(old) != 2:
            raise ValueError(f"Unexpected {direction} windup in HF patch")
        raw = raw.replace(old, record(.40, 12., "m_fpp_mgrmura_hold"))

    compressed = zlib.compress(raw, 9)
    body = struct.pack("<BBII", fx, anim, len(raw), len(compressed)) + compressed + body[10 + packed:]
    # Old output signature must never short-circuit structural checks.
    return header.pack(magic, version, kind, hashlib.sha256(body).digest(), size, sig, 0, bytes(32)) + body


def build_anim_merge_spec(ro: rpack.Rpack, rn: rpack.Rpack, lname: str) -> bytes:
    li_o = ro.find_logical(lname)
    li_n = rn.find_logical(lname)
    if li_o is None or li_n is None:
        raise RuntimeError(f"Missing anim logical resource {lname!r}")
    o_d0, o_d1 = ro.logical_parts(li_o)
    n_d0, n_d1 = rn.logical_parts(li_n)

    so = anim_mod.parse_animscript(o_d0, o_d1)
    sn = anim_mod.parse_animscript(n_d0, n_d1)
    acts_o = split_anim_actions(o_d1)
    acts_n = split_anim_actions(n_d1)
    assert acts_n[: len(acts_o)] == acts_o, f"{lname}: existing actions mutated"

    orig_by_name = {t.name: t for t in so.tracks}
    for t in sn.tracks:
        if t.name in orig_by_name:
            ot = orig_by_name[t.name]
            assert (t.fields[1:], t.events, t.anm_name) == (
                ot.fields[1:],
                ot.events,
                ot.anm_name,
            ), f"{lname}: existing track {t.name} mutated"

    added_tracks = [t for t in sn.tracks if t.name not in orig_by_name]
    assert added_tracks, f"{lname}: no added tracks found"

    # Collect referenced actions in deterministic order:
    # 1) referenced vanilla actions (preferred_orig_idx >= 0)
    # 2) newly appended actions [len(acts_o) .. len(acts_n)-1] (preferred_orig_idx = -1, preserving exact order)
    used_orig_act_indices: List[int] = []
    seen_orig = set()
    for t in added_tracks:
        ev_cnt = len(t.events) // 12
        for j in range(ev_cnt):
            _, _, aidx, _, _ = struct.unpack_from("<HHiHH", t.events, j * 12)
            if 0 <= aidx < len(acts_o) and aidx not in seen_orig:
                seen_orig.add(aidx)
                used_orig_act_indices.append(aidx)

    action_refs: List[Tuple[int, bytes]] = []
    orig_to_ref_slot: Dict[int, int] = {}
    for aidx in used_orig_act_indices:
        orig_to_ref_slot[aidx] = len(action_refs)
        action_refs.append((aidx, acts_o[aidx]))

    for new_aidx in range(len(acts_o), len(acts_n)):
        orig_to_ref_slot[new_aidx] = len(action_refs)
        action_refs.append((-1, acts_n[new_aidx]))

    out = bytearray()
    out += pack_u16_ascii(lname)
    out += struct.pack("<I", len(action_refs))
    for pref_idx, abytes in action_refs:
        out += struct.pack("<iI", pref_idx, len(abytes)) + abytes

    out += struct.pack("<I", len(added_tracks))
    for t in added_tracks:
        out += pack_u16_ascii(t.name)
        fields_zero = list(t.fields)
        fields_zero[0] = 0
        out += struct.pack(anim_mod.REC_FMT, *fields_zero)
        ev_cnt = len(t.events) // 12
        out += struct.pack("<I", ev_cnt)
        for j in range(ev_cnt):
            fx5, eid, aidx, p3, pad = struct.unpack_from("<HHiHH", t.events, j * 12)
            mapped_slot = orig_to_ref_slot[aidx] if aidx >= 0 else aidx
            out += struct.pack("<HHiHH", fx5, eid, mapped_slot, p3, pad)
        out += pack_u16_ascii(t.anm_name)
    return bytes(out)


def read_part_fast(rp: rpack.Rpack, ei: int, sec_cache: Dict[int, bytes]) -> bytes:
    e = rp.entries[ei]
    th = rp.types[e.section_index]
    if not th.compressed:
        rp._fh.seek(th.data_file_offset + e.data_offset)
        data = rp._fh.read(e.data_byte_size)
        assert len(data) == e.data_byte_size
        return data
    if e.section_index not in sec_cache:
        sec_cache[e.section_index] = rp.section_payload(e.section_index)
    payload = sec_cache[e.section_index]
    return payload[e.data_offset : e.data_offset + e.data_byte_size]


def build_rp6_v2_hfbp(orig_path: str, patched_path: str, out_hfbp: str) -> None:
    orig_sz, orig_fast = compute_fast_sig(orig_path)
    pat_sz, pat_fast = compute_fast_sig(patched_path)

    body = bytearray()
    with rpack.Rpack(orig_path) as ro, rpack.Rpack(patched_path) as rn:
        orig_ec = len(ro.entries)
        orig_nc = len(ro.logicals)
        assert len(ro.types) == len(rn.types), "Section count changed"
        assert rn.logicals[:orig_nc] == ro.logicals, "Existing logicals mutated"

        mod_eis = [i for i in range(orig_ec) if rn.entries[i] != ro.entries[i]]
        mod_logical_names = sorted({ro.logical_name(ro.entries[ei].logical_index) for ei in mod_eis})

        # 1. Optional FX (0x50) record append block
        if mod_logical_names == ["FX"]:
            _, fx_ei_o = fx_pack.find_fx_entry(ro)
            _, fx_ei_n = fx_pack.find_fx_entry(rn)
            bo = ro.read_part(fx_ei_o)
            bn = rn.read_part(fx_ei_n)
            fo = fx_pack.parse_fx_blob(bo)
            fn = fx_pack.parse_fx_blob(bn)
            assert fo.trailer == fn.trailer, "FX trailer mismatch"
            assert fn.records[: len(fo.records)] == fo.records, "FX was not a pure record append"
            added_recs = fn.records[len(fo.records) :]
            assert added_recs, "No added FX records"
            fx_append_raw = fx_pack.serialize_fx_blob(fx_pack.FxBlob(records=added_recs, trailer=b""))
            prefix_len = len(bo) - len(fo.trailer)
            assert bn == bo[:prefix_len] + fx_append_raw + fo.trailer, "FX binary concatenation mismatch"
            z_fx = zlib.compress(fx_append_raw, 9)
            body += struct.pack("<B", 1)
            body += pack_u16_ascii(added_recs[0].name)
            body += struct.pack("<II", len(fx_append_raw), len(z_fx)) + z_fx
            anim_logicals: List[str] = []
        elif mod_logical_names == ["anims_player", "anims_player_man_all"]:
            body += struct.pack("<B", 0)
            anim_logicals = ["anims_player", "anims_player_man_all"]
        elif not mod_logical_names:
            body += struct.pack("<B", 0)
            anim_logicals = []
        else:
            raise RuntimeError(f"Unsupported modified logicals in {patched_path}: {mod_logical_names}")

        # 2. Optional AnimScript dynamic track/action merge block
        if anim_logicals:
            anim_raw = bytearray()
            anim_raw += struct.pack("<I", len(anim_logicals))
            for lname in anim_logicals:
                anim_raw += build_anim_merge_spec(ro, rn, lname)
            z_anim = zlib.compress(bytes(anim_raw), 9)
            body += struct.pack("<BII", 1, len(anim_raw), len(z_anim)) + z_anim
        else:
            body += struct.pack("<B", 0)

        # 3. Added Logical Resources (type_id-addressed, zero shift)
        added_count = len(rn.logicals) - orig_nc
        body += struct.pack("<I", added_count)
        sec_cache: Dict[int, bytes] = {}
        for li in range(orig_nc, len(rn.logicals)):
            lname = rn.logical_name(li)
            lh = rn.logicals[li]
            pids = rn.logical_part_indices(li)
            body += pack_u16_ascii(lname)
            body += struct.pack("<II", lh.bitfields, len(pids))
            for ei in pids:
                e = rn.entries[ei]
                sec_type_id = rn.types[e.section_index].type_id & 0xFF
                mid8 = (e.bitfields >> 8) & 0xFF
                pdata = read_part_fast(rn, ei, sec_cache)
                z_part = zlib.compress(pdata, 9)
                body += struct.pack("<BBII", sec_type_id, mid8, len(pdata), len(z_part)) + z_part

    spec_sha = hashlib.sha256(body).digest()
    hdr = struct.pack(
        "<4sHH32sQ32sQ32s",
        b"HFBP",
        2,
        1,
        spec_sha,
        orig_sz,
        orig_fast,
        pat_sz,
        pat_fast,
    )
    with open(out_hfbp, "wb") as fh:
        fh.write(hdr)
        fh.write(body)


def build_abdm_v2_hfbp(orig_path: str, patched_path: str, out_hfbp: str) -> None:
    orig_sz, orig_fast = compute_fast_sig(orig_path)
    pat_sz, pat_fast = compute_fast_sig(patched_path)

    orig_mp = mp_mat.AbdmFile(orig_path)
    pat_mp = mp_mat.AbdmFile(patched_path)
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
    assert ops, "No added ABDM materials/strings found"

    raw_ops = bytearray()
    raw_ops += struct.pack("<I", len(ops))
    for _off, kind, h, payload in ops:
        op_code = 1 if kind == "S" else 2
        raw_ops += struct.pack("<BII", op_code, h, len(payload)) + payload

    z_ops = zlib.compress(bytes(raw_ops), 9)
    body = struct.pack("<II", len(raw_ops), len(z_ops)) + z_ops
    spec_sha = hashlib.sha256(body).digest()
    hdr = struct.pack(
        "<4sHH32sQ32sQ32s",
        b"HFBP",
        2,
        2,
        spec_sha,
        orig_sz,
        orig_fast,
        pat_sz,
        pat_fast,
    )
    with open(out_hfbp, "wb") as fh:
        fh.write(hdr)
        fh.write(body)


def validate_newtexts_json(path: str, expected_entries: int = NEWTEXTS_ENTRY_COUNT) -> Dict[str, str]:
    """Validate a localization entries JSON (object of key -> non-empty string).

    Raises SystemExit with an explicit message when the file is missing, is not
    valid JSON, is not a flat object, or does not carry exactly
    ``expected_entries`` non-empty key/value pairs.
    """
    if not os.path.isfile(path):
        raise SystemExit(f"Missing localization entries file: {path}")

    def _no_duplicate_keys(pairs):
        table = {}
        for k, v in pairs:
            if k in table:
                raise ValueError(f"duplicate key {k!r}")
            table[k] = v
        return table

    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh, object_pairs_hook=_no_duplicate_keys)
    except (ValueError, UnicodeDecodeError) as exc:
        raise SystemExit(f"Invalid localization entries JSON: {path} ({exc})")

    if not isinstance(data, dict):
        raise SystemExit(f"Localization entries JSON must be a JSON object: {path}")
    if len(data) != expected_entries:
        raise SystemExit(
            f"Localization entries JSON must contain {expected_entries} entries, "
            f"got {len(data)}: {path}"
        )
    for k, v in data.items():
        if not isinstance(k, str) or not k.strip():
            raise SystemExit(f"Localization entries JSON has an empty key: {path}")
        if not isinstance(v, str) or not v.strip():
            raise SystemExit(
                f"Localization entries JSON has an empty value for key {k!r}: {path}"
            )
    return data


def main() -> int:
    ap = argparse.ArgumentParser(description="Build DL1 x MGRR HF Blades standalone release ZIP.")
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--game-root", help="Isolated HF-only installation with matching vanilla backups")
    source.add_argument("--reuse-v020", help="Verified v0.2.0 installer ZIP for HF-only patches with the Iai update")
    ap.add_argument("--dist-dir", required=True, help="Directory containing built .pak, .csb, .wav, and avifil32.dll")
    ap.add_argument("--patcher-exe", required=True, help="Compiled hf_blades_patcher.exe path")
    ap.add_argument("--out-dir", required=True, help="Output directory for staging and final release ZIP")
    ap.add_argument("--version", default="0.2.2", help="Release version string (without leading v)")
    args = ap.parse_args()

    if not os.path.isfile(args.patcher_exe):
        raise SystemExit(f"Missing patcher executable: {args.patcher_exe}")

    for fn in REQUIRED_DIST_FILES:
        fp = os.path.join(args.dist_dir, fn)
        if not os.path.isfile(fp):
            raise SystemExit(f"Missing dist file: {fp}")

    os.makedirs(args.out_dir, exist_ok=True)
    stage_root = os.path.join(args.out_dir, f"stage-v{args.version}")
    quarantine_existing(stage_root)

    inst_dir = os.path.join(stage_root, "installer")
    patches_dir = os.path.join(inst_dir, "patches")
    files_dir = os.path.join(inst_dir, "files")
    os.makedirs(patches_dir, exist_ok=True)
    os.makedirs(files_dir, exist_ok=True)

    # 1. Generate 8 dynamic HFBP v2 container patches
    print("=== [1/4] Generating dynamic cross-CDK .hfbp (v2) container patches ===")
    if args.reuse_v020:
        # Never infer HF ownership from differences in a multi-mod game folder.
        with open(args.reuse_v020, "rb") as src:
            digest = hashlib.sha256(src.read()).hexdigest()
            if digest != "2a48fb5532bfd4d980ca15efe1cc9ee60163719e9c61c6df673c3372071ed66b":
                raise SystemExit("Expected the published HF-only v0.2.0 archive")
            with zipfile.ZipFile(src) as bundle:
                for _, _, name in CONTAINER_TARGETS:
                    data = bundle.read("installer/patches/" + name)
                    if name == "common_anims_PC.rpack.hfbp":
                        with open(os.path.join(patches_dir, name + ".v020"), "xb") as legacy:
                            legacy.write(data)
                        data = upgrade_iai_patch(data)
                    with open(os.path.join(patches_dir, name), "xb") as out:
                        out.write(data)
    else:
        for kind, rel, hfbp_name in CONTAINER_TARGETS:
            patched_p = os.path.join(args.game_root, rel)
            orig_p = find_vanilla_backup(patched_p)
            out_hfbp = os.path.join(patches_dir, hfbp_name)
            if kind == "RP6":
                build_rp6_v2_hfbp(orig_p, patched_p, out_hfbp)
            else:
                build_abdm_v2_hfbp(orig_p, patched_p, out_hfbp)
            print(f"  {hfbp_name:32s} -> {os.path.getsize(out_hfbp)/1024:8.1f} KB  (src backup: {os.path.basename(orig_p)})")

    # 2. Copy prebuilt dist files (script pak, native plugin, audio bank, wavs)
    print("=== [2/4] Staging mod binaries, audio, and the script package ===")
    shutil.copy2(args.patcher_exe, os.path.join(inst_dir, "hf_blades_patcher.exe"))
    for fn in REQUIRED_DIST_FILES:
        shutil.copy2(os.path.join(args.dist_dir, fn), os.path.join(files_dir, fn))

    # 2.1 Stage the localization entry files consumed by install.ps1 / lib_textsbin.ps1
    for jname, _lang in NEWTEXTS_FILES:
        src = os.path.join(REPO_ROOT, NEWTEXTS_SRC_DIR, jname)
        entries = validate_newtexts_json(src)
        shutil.copy2(src, os.path.join(files_dir, jname))
        print(f"  {jname:22s} -> installer/files/  ({len(entries)} non-empty entries)")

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
    shutil.copy2(os.path.join(tpl_dir, "lib_textsbin.ps1"), os.path.join(inst_dir, "lib_textsbin.ps1"))
    shutil.copy2(os.path.join(tpl_dir, "lib_hf_containers.ps1"), os.path.join(inst_dir, "lib_hf_containers.ps1"))
    shutil.copy2(os.path.join(tpl_dir, "uninstall.ps1"), os.path.join(inst_dir, "uninstall.ps1"))

    # Verify encoding invariants
    for bat in ("Backup_Saves.bat", "Configure_Mod.bat", "Install_Mod.bat", "Uninstall_Mod.bat"):
        b = open(os.path.join(stage_root, bat), "rb").read()
        assert not b.startswith(b"\xef\xbb\xbf") and all(c < 128 for c in b), f"ASCII invariant failed on {bat}"
    for ps in ("backup_saves.ps1", "configure_mod.ps1", "install.ps1", "lib_textsbin.ps1", "uninstall.ps1"):
        b = open(os.path.join(inst_dir, ps), "rb").read(3)
        assert b == b"\xef\xbb\xbf", f"UTF-8 BOM invariant failed on {ps}"

    # Also build standalone lightweight save-backup ZIP for players who only want the backup tool
    backup_zip_path = os.path.join(args.out_dir, "DL1-Save-Backup-Tool.zip")
    quarantine_existing(backup_zip_path)
    with zipfile.ZipFile(backup_zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bzf:
        bzf.write(os.path.join(tpl_dir, "Backup_Saves.bat"), "Backup_Saves.bat")
        bzf.write(os.path.join(tpl_dir, "backup_saves.ps1"), "backup_saves.ps1")

    # 4. Pack release ZIP
    zip_name = f"DL1-MGRR-HF-Blades-v{args.version}.zip"
    zip_path = os.path.join(args.out_dir, zip_name)
    quarantine_existing(zip_path)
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
