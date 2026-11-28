#!/usr/bin/env python3
"""
gen_anim_speed.py - 从 Data0.pak 生成独立 AnimPrefix 的加速近战动画脚本

用法:
  python tools/scripts/gen_anim_speed.py --prefix MGRBlade --speed 1.35

原理:
  1. 克隆原版 Stick2Close 的 FPP/TPP 动画脚本为独立前缀（不污染原版武士刀/龙戟）。
  2. 仅保留原版 .anm2 文件名不动，仅重命名 SeqTrack / SeqTrackAlias / SeqTracksBlend 轨迹名。
  3. 仅对 Melee_Attack_ 攻击/命中/收刀/蓄力出招轨迹（跳过蓄力保持 Loop）等比提升播放 FPS。
     因 START_GIVE_DAMAGE / PUNCH_HIT / END_GIVE_DAMAGE / END_ANIMATION 均按帧号绑定，
     提速 FPS 会同步加速挥刀动画与伤害判定/连招频率。
  4. 为 Jump / Ballance / HitReactions / Mimic / W_TPP 补齐 SeqTrackAlias 回落到 Stick2Close。
"""
from __future__ import annotations

import argparse
import re
import zipfile
from pathlib import Path

GAME_DATA0 = Path(r"<DYING_LIGHT_DIR>\DW\Data0.pak")
REPO_ROOT = Path(__file__).resolve().parents[2]
ORIG_ROOT = REPO_ROOT / "build" / "orig"
PAK_ROOT = REPO_ROOT / "build" / "pak"
ANIM_REL = "data/characters/animations/animscripts"

SEQTRACK_RE = re.compile(
    r'^(\s*SeqTrack\s*\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*'
    r'(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*)'
    r'(\d+(?:\.\d+)?)'
    r'(\s*,\s*.*)$'
)


def read_pak_text(zf: zipfile.ZipFile, rel: str) -> str:
    return zf.read(rel).decode("utf-8", errors="replace")


def write_orig_if_missing(rel: str, raw: bytes) -> None:
    p = ORIG_ROOT / rel
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)


def should_accelerate(track_name: str) -> bool:
    if "Melee_Attack_" not in track_name:
        return False
    # 蓄力按住等待循环不加速，避免呼吸/晃动鬼畜
    if track_name.endswith("_Loop"):
        return False
    return True


def transform_anim_script(src: str, prefix: str, speed: float, is_tpp: bool) -> tuple[str, list[tuple[str, float, float]]]:
    out_lines: list[str] = []
    changed: list[tuple[str, float, float]] = []
    in_block_comment = False

    for line in src.splitlines():
        stripped = line.strip()

        # M_TPP_Stick2Close.scr 第 2 行 !include("W_TPP_Stick2Close.scr") 不能重复 include，改用 Alias 补齐
        if is_tpp and stripped.lower().startswith('!include("w_tpp_stick2close.scr")'):
            out_lines.append(f'// [gen_anim_speed] removed duplicate W_TPP_Stick2Close.scr include; aliased below')
            continue

        # 简单跟踪块注释，不对注释内轨迹改动
        if "/*" in stripped and "*/" not in stripped:
            in_block_comment = True
        if in_block_comment:
            out_lines.append(line)
            if "*/" in stripped:
                in_block_comment = False
            continue
        if stripped.startswith("//"):
            out_lines.append(line)
            continue

        # 仅替换非 .anm2 的轨迹名称前缀（严禁修改 .anm2 资源文件名）
        def _rename_quoted(m_q: re.Match) -> str:
            s = m_q.group(0)
            if s.lower().endswith('.anm2"'):
                return s
            for tag in ("FPP", "TPP", "W_TPP"):
                old_p = f'"{tag}_Stick2Close_'
                if s.startswith(old_p):
                    return f'"{tag}_{prefix}_' + s[len(old_p):]
            return s

        new_line = re.sub(r'"[^"]*"', _rename_quoted, line)

        m = SEQTRACK_RE.match(new_line)
        if m:
            head, track_name, anm_file, f_start, f_end, fps_str, tail = m.groups()
            assert "anm2" in anm_file.lower(), f"unexpected anm file: {anm_file}"
            if should_accelerate(track_name):
                old_fps = float(fps_str)
                new_fps = max(1, int(round(old_fps * speed)))
                new_line = f"{head}{new_fps}{tail}"
                changed.append((track_name, old_fps, float(new_fps)))

        out_lines.append(new_line)

    return "\r\n".join(out_lines) + "\r\n", changed


def collect_extra_aliases(zf: zipfile.ZipFile, files: list[str], prefix: str) -> list[str]:
    seen: set[str] = set()
    aliases: list[str] = []
    for rel in files:
        txt = read_pak_text(zf, rel)
        for line in txt.splitlines():
            s = line.strip()
            if s.startswith("//") or s.startswith("/*"):
                continue
            m = re.match(r'SeqTrack(?:Alias)?\s*\(\s*"((?:FPP|TPP|W_TPP)_Stick2Close_[^"]+)"', s)
            if m:
                orig_name = m.group(1)
                if orig_name in seen:
                    continue
                seen.add(orig_name)
                new_name = orig_name.replace("_Stick2Close_", f"_{prefix}_", 1)
                aliases.append(f'SeqTrackAlias("{new_name}", "{orig_name}")')
    return aliases


def patch_include_file(raw_text: str, include_name: str) -> str:
    inc_line = f'!include("{include_name}")'
    if include_name.lower() in raw_text.lower():
        return raw_text
    sep = "\r\n" if "\r\n" in raw_text else "\n"
    return raw_text.rstrip("\r\n") + sep + inc_line + sep


def patch_blend_params(raw_text: str, prefix: str) -> str:
    token = f'"{prefix}"'
    if token in raw_text:
        return raw_text
    lines = []
    for line in raw_text.splitlines():
        if "Weapon(" in line and '"Stick2Close"' in line and token not in line:
            line = line.replace('"Stick2Close"', f'"Stick2Close", "{prefix}"', 1)
        lines.append(line)
    sep = "\r\n" if "\r\n" in raw_text else "\n"
    return sep.join(lines) + sep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default="MGRBlade", help="独立 AnimPrefix 名称")
    ap.add_argument("--speed", type=float, default=1.35, help="攻击/后摇/蓄力 FPS 加速倍率")
    ap.add_argument("--data0", type=Path, default=GAME_DATA0)
    args = ap.parse_args()

    prefix = args.prefix
    speed = args.speed
    fpp_file_name = f"M_FPP_{prefix}.scr"
    tpp_file_name = f"M_TPP_{prefix}.scr"

    with zipfile.ZipFile(args.data0, "r") as zf:
        # 1. 留存未修改原版副本到 build/orig
        orig_files = [
            f"{ANIM_REL}/m_fpp.scr",
            f"{ANIM_REL}/m_tpp.scr",
            f"{ANIM_REL}/playerblendparams.scr",
            f"{ANIM_REL}/m_fpp_stick2close.scr",
            f"{ANIM_REL}/m_tpp_stick2close.scr",
        ]
        for rel in orig_files:
            write_orig_if_missing(rel, zf.read(rel))

        # 2. 生成 M_FPP_<prefix>.scr
        fpp_src = read_pak_text(zf, f"{ANIM_REL}/m_fpp_stick2close.scr")
        fpp_body, fpp_changed = transform_anim_script(fpp_src, prefix, speed, is_tpp=False)
        fpp_aliases = collect_extra_aliases(
            zf,
            [
                f"{ANIM_REL}/m_fpp_nm_jump.scr",
                f"{ANIM_REL}/m_fpp_nm_ballance.scr",
                f"{ANIM_REL}/m_fpp_hitreactions.scr",
            ],
            prefix,
        )
        fpp_out = (
            f"// Auto-generated by gen_anim_speed.py: prefix={prefix}, speed={speed}x\r\n"
            + fpp_body
            + "\r\n// Auxiliary aliases (Jump / Ballance / HitReactions)\r\n"
            + "\r\n".join(fpp_aliases)
            + "\r\n"
        )

        # 3. 生成 M_TPP_<prefix>.scr
        tpp_src = read_pak_text(zf, f"{ANIM_REL}/m_tpp_stick2close.scr")
        tpp_body, tpp_changed = transform_anim_script(tpp_src, prefix, speed, is_tpp=True)
        tpp_aliases = collect_extra_aliases(
            zf,
            [
                f"{ANIM_REL}/w_tpp_stick2close.scr",
                f"{ANIM_REL}/m_tpp_hitreactions.scr",
                f"{ANIM_REL}/m_tpp_mimic.scr",
            ],
            prefix,
        )
        tpp_out = (
            f"// Auto-generated by gen_anim_speed.py: prefix={prefix}, speed={speed}x\r\n"
            + tpp_body
            + "\r\n// Auxiliary aliases (W_TPP / HitReactions / Mimic)\r\n"
            + "\r\n".join(tpp_aliases)
            + "\r\n"
        )

        # 4. 更新 m_fpp.scr, m_tpp.scr, playerblendparams.scr（基于 orig 增量打补丁）
        m_fpp_patched = patch_include_file(read_pak_text(zf, f"{ANIM_REL}/m_fpp.scr"), fpp_file_name)
        m_tpp_patched = patch_include_file(read_pak_text(zf, f"{ANIM_REL}/m_tpp.scr"), tpp_file_name)
        blend_patched = patch_blend_params(read_pak_text(zf, f"{ANIM_REL}/playerblendparams.scr"), prefix)

    # 5. 写入 build/pak（注意 DL1 VFS 路径规范用小写文件名，与 Data0.pak 一致）
    out_dir = PAK_ROOT / ANIM_REL
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / fpp_file_name.lower()).write_bytes(fpp_out.encode("utf-8"))
    (out_dir / tpp_file_name.lower()).write_bytes(tpp_out.encode("utf-8"))
    (out_dir / "m_fpp.scr").write_bytes(m_fpp_patched.encode("utf-8"))
    (out_dir / "m_tpp.scr").write_bytes(m_tpp_patched.encode("utf-8"))
    (out_dir / "playerblendparams.scr").write_bytes(blend_patched.encode("utf-8"))

    print(f"[OK] Generated {fpp_file_name.lower()}: {len(fpp_changed)} attack tracks accelerated ({speed}x), {len(fpp_aliases)} aliases")
    for name, old_fps, new_fps in fpp_changed:
        print(f"  FPP {name}: {old_fps:g} -> {new_fps:g} fps")
    print(f"[OK] Generated {tpp_file_name.lower()}: {len(tpp_changed)} attack tracks accelerated ({speed}x), {len(tpp_aliases)} aliases")


if __name__ == "__main__":
    main()
