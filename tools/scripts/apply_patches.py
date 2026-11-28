#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
apply_patches.py - Reconstruct mod build trees from a local Dying Light install.

Reads vanilla scripts and localization tables (read-only) from the user's own
Dying Light installation (DW/Data0.pak, DW/DataCn.pak, DW/DataEn.pak), applies
the incremental unified-diff patches and custom text deltas stored in patches/,
and writes:
  - build/pak/              (patched gameplay scripts + custom mgrr_snd_groups.scr)
  - build/pak-text-cn/      (patched Simplified Chinese common_texts_all.bin)
  - build/pak-text-en/      (patched English common_texts_all.bin)

Optionally invokes make_pak.py (--pack) to produce dist/*.pak directly.

Usage:
    python tools/scripts/apply_patches.py --game-root "<DYING_LIGHT_DIR>" [--pack]
"""

import argparse
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import zipfile

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
sys.path.insert(0, str(SCRIPT_DIR))
import textsbin  # noqa: E402


HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def apply_unified_diff(orig_bytes: bytes, patch_bytes: bytes, label: str) -> bytes:
    """Apply a standard unified diff strictly, preserving exact line endings."""
    orig_lines = orig_bytes.decode("latin-1").splitlines(keepends=True)
    patch_lines = patch_bytes.decode("latin-1").splitlines(keepends=True)

    out = []
    orig_idx = 0  # 0-based index into orig_lines
    i = 0
    n = len(patch_lines)

    while i < n:
        line = patch_lines[i]
        if line.startswith("--- ") or line.startswith("+++ "):
            i += 1
            continue
        m = HUNK_RE.match(line)
        if not m:
            i += 1
            continue

        old_start = int(m.group(1))
        old_count = int(m.group(2)) if m.group(2) is not None else 1
        target_idx = old_start - 1 if old_count > 0 else old_start

        if target_idx < orig_idx:
            raise ValueError(f"{label}: overlapping hunk at line {old_start}")
        out.extend(orig_lines[orig_idx:target_idx])
        orig_idx = target_idx
        i += 1

        consumed_old = 0
        while i < n and not patch_lines[i].startswith("@@ "):
            pline = patch_lines[i]
            if pline.startswith("\\ No newline at end of file"):
                i += 1
                continue
            has_no_eol = (i + 1 < n and patch_lines[i + 1].startswith("\\ No newline at end of file"))
            tag = pline[:1]
            body = pline[1:]
            if has_no_eol and body.endswith("\n"):
                body = body[:-1]
            if tag == " ":
                if orig_idx >= len(orig_lines) or orig_lines[orig_idx] != body:
                    got = orig_lines[orig_idx] if orig_idx < len(orig_lines) else "<EOF>"
                    raise ValueError(
                        f"{label}: context mismatch at line {orig_idx + 1}\n"
                        f"  expected: {body!r}\n  got:      {got!r}"
                    )
                out.append(orig_lines[orig_idx])
                orig_idx += 1
                consumed_old += 1
            elif tag == "-":
                if orig_idx >= len(orig_lines) or orig_lines[orig_idx] != body:
                    got = orig_lines[orig_idx] if orig_idx < len(orig_lines) else "<EOF>"
                    raise ValueError(
                        f"{label}: deletion mismatch at line {orig_idx + 1}\n"
                        f"  expected: {body!r}\n  got:      {got!r}"
                    )
                orig_idx += 1
                consumed_old += 1
            elif tag == "+":
                out.append(body)
            else:
                break
            i += 1

        if consumed_old != old_count:
            raise ValueError(
                f"{label}: hunk old_count mismatch (expected {old_count}, got {consumed_old})"
            )

    out.extend(orig_lines[orig_idx:])
    return "".join(out).encode("latin-1")


def build_scripts(game_root: pathlib.Path, out_build: pathlib.Path) -> None:
    manifest_path = REPO_ROOT / "patches" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    base_pak = game_root / manifest["base_pak"]
    if not base_pak.is_file():
        raise FileNotFoundError(f"Vanilla pak not found: {base_pak}")

    pak_out = out_build / "pak"
    if pak_out.exists():
        shutil.rmtree(pak_out)
    pak_out.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(base_pak, "r") as z:
        zmap = {name.lower(): name for name in z.namelist()}
        for entry in manifest["patches"]:
            rel = entry["target"]
            key = rel.lower()
            if key not in zmap:
                raise KeyError(f"Entry {rel!r} not found in {base_pak}")

            orig_bytes = z.read(zmap[key])
            orig_sha = hashlib.sha256(orig_bytes).hexdigest()
            if orig_sha != entry["orig_sha256"]:
                print(
                    f"[WARN] {rel}: vanilla sha256 differs from reference "
                    f"({orig_sha[:12]} vs {entry['orig_sha256'][:12]}), attempting patch anyway..."
                )

            patch_bytes = (REPO_ROOT / entry["patch"]).read_bytes()
            patched_bytes = apply_unified_diff(orig_bytes, patch_bytes, rel)
            patched_sha = hashlib.sha256(patched_bytes).hexdigest()

            dst = pak_out / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(patched_bytes)

            ok = "EXACT" if patched_sha == entry["expected_sha256"] else "PATCHED"
            print(f"  [SCR] {rel:58s} {ok} ({len(patched_bytes)} B)")

    new_root = REPO_ROOT / "patches" / "new_files"
    for rel in manifest.get("new_files", []):
        src = new_root / rel
        dst = pak_out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        print(f"  [NEW] {rel:58s} COPIED ({dst.stat().st_size} B)")


def build_texts(game_root: pathlib.Path, out_build: pathlib.Path) -> list:
    built = []
    lang_specs = [
        ("cn", "DW/DataCn.pak", "patches/texts/newtexts_cn.json", "pak-text-cn"),
        ("en", "DW/DataEn.pak", "patches/texts/newtexts_en.json", "pak-text-en"),
    ]
    for lang, pak_rel, delta_rel, out_name in lang_specs:
        lang_pak = game_root / pak_rel
        if not lang_pak.is_file():
            print(f"  [TXT] Skip {lang}: {lang_pak} not found")
            continue

        with zipfile.ZipFile(lang_pak, "r") as z:
            zmap = {name.lower(): name for name in z.namelist()}
            target_key = "data/maps/common_texts_all.bin"
            if target_key not in zmap:
                raise KeyError(f"{target_key} not found in {lang_pak}")
            raw_bin = z.read(zmap[target_key])

        delta_obj = json.loads((REPO_ROOT / delta_rel).read_text(encoding="utf-8"))
        entries = textsbin.parse_bytes(raw_bin)
        merged = textsbin.upsert(entries, delta_obj)
        patched_bin = textsbin.serialize(merged)

        dst = out_build / out_name / "data" / "maps" / "common_texts_all.bin"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(patched_bin)
        print(
            f"  [TXT] {lang.upper()}: {len(entries)} -> {len(merged)} entries "
            f"({len(patched_bin)} B) -> {dst.relative_to(out_build)}"
        )
        built.append((lang, out_build / out_name))
    return built


def pack_outputs(out_build: pathlib.Path, dist_dir: pathlib.Path, built_langs: list) -> None:
    make_pak = SCRIPT_DIR / "make_pak.py"
    dist_dir.mkdir(parents=True, exist_ok=True)

    jobs = [(out_build / "pak", dist_dir / "MGRR_HF_Blades.pak")]
    for lang, folder in built_langs:
        jobs.append((folder, dist_dir / f"MGRR_HF_Blades_text_{lang}.pak"))

    for src_dir, dst_pak in jobs:
        cmd = [sys.executable, str(make_pak), str(src_dir), str(dst_pak)]
        subprocess.run(cmd, check=True)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Apply incremental MGRR HF Blades patches using your local Dying Light install."
    )
    ap.add_argument(
        "--game-root",
        required=True,
        help="Path to your local Dying Light installation directory (containing DW/Data0.pak).",
    )
    ap.add_argument(
        "--out-build",
        default=str(REPO_ROOT / "build"),
        help="Output build root directory (default: <repo>/build).",
    )
    ap.add_argument(
        "--pack",
        action="store_true",
        help="Also run make_pak.py to generate dist/*.pak after patching.",
    )
    ap.add_argument(
        "--dist-dir",
        default=str(REPO_ROOT / "dist"),
        help="Output dist directory when --pack is set (default: <repo>/dist).",
    )
    args = ap.parse_args()

    game_root = pathlib.Path(args.game_root)
    out_build = pathlib.Path(args.out_build)

    print(f"[1/2] Applying script patches from {game_root / 'DW' / 'Data0.pak'} ...")
    build_scripts(game_root, out_build)

    print("[2/2] Applying localization deltas ...")
    built_langs = build_texts(game_root, out_build)

    if args.pack:
        print("[PACK] Building .pak archives ...")
        pack_outputs(out_build, pathlib.Path(args.dist_dir), built_langs)

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
