#!/usr/bin/env python3
"""
patch_anims_rpack.py - 在 common_anims_PC.rpack 的预编译二进制动画表 (anims_player /
anims_player_man_all) 中克隆 Stick2Close 轨迹为独立 AnimPrefix 并按倍率加速攻击 FPS。

原理:
  DL1 运行时直接读取 common_anims_PC.rpack 中预编译的二进制 anims_player /
  anims_player_man_all（type 0x42 part0 + type 0x43 part1），不读取 Data3.pak 中的
  明文 animscripts/*.scr。
  - part0: num_tracks * 56B 排序记录 + total_events * 12B 事件表 + NUL 结尾小写轨迹名表
  - part1: u32 num_tracks + u32 num_actions + 序列化动作块 + num_tracks 条 NUL 结尾 .anm2 名
  因事件记录中的 action_idx 为随机访问索引，克隆轨迹可直接复用原动作块与 .anm2，
  仅需把克隆轨迹合并按名排序、重算 name_off，并将攻击/命中/收刀/蓄力出招轨迹的
  f32 fps 等比放大即可实现「动画 + 伤害判定频率同步加速」且零污染原版武士刀。

用法:
  python tools/scripts/patch_anims_rpack.py --src <vanilla common_anims_PC.rpack> --out <out.rpack> --prefix MGRBlade --speed 1.40
"""
from __future__ import annotations

import argparse
import os
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools" / "rp6"))
import rpack  # noqa: E402

REC_FMT = "<5I4f5I"
REC_SIZE = 56
EV_SIZE = 12


@dataclass
class TrackEntry:
    name: str
    fields: Tuple  # 14 elements matching REC_FMT (fields[0] is name_off, recomputed on serialize)
    events: bytes  # len == fields[12] * 12
    anm_name: str


@dataclass
class CompiledAnimScript:
    tracks: List[TrackEntry]
    num_actions: int
    actions_blob: bytes  # exact bytes from offset 8 to start of anm_names in part1


def parse_actions_end(d1: bytes) -> Tuple[int, int, int]:
    num_tracks, num_actions = struct.unpack_from("<II", d1, 0)
    pos = 8
    for ai in range(num_actions):
        ncalls = struct.unpack_from("<I", d1, pos)[0]
        pos += 4
        for _ in range(ncalls):
            end = d1.index(b"\x00", pos)
            fn = d1[pos:end].decode("ascii")
            pos = end + 1
            nargs = struct.unpack_from("<I", d1, pos)[0]
            pos += 4
            for _ in range(nargs):
                tag = chr(d1[pos])
                pos += 1
                if tag == "i":
                    pos += 4
                elif tag == "f":
                    pos += 4
                elif tag == "s":
                    pos = d1.index(b"\x00", pos) + 1
                elif tag == "v":
                    pos += 12
                elif tag == "b":
                    pos += 1
                else:
                    raise ValueError(f"Unknown action arg tag {tag!r} at {pos - 1} (action {ai}, fn={fn})")
    return num_tracks, num_actions, pos


def parse_animscript(d0: bytes, d1: bytes) -> CompiledAnimScript:
    num_tracks, num_actions, anm_start = parse_actions_end(d1)
    actions_blob = d1[8:anm_start]

    anm_names: List[str] = []
    pos = anm_start
    for _ in range(num_tracks):
        end = d1.index(b"\x00", pos)
        anm_names.append(d1[pos:end].decode("ascii"))
        pos = end + 1
    if pos != len(d1):
        raise ValueError(f"part1 trailing bytes: parsed {pos} != len {len(d1)}")

    t_end = num_tracks * REC_SIZE
    raw_recs = [struct.unpack_from(REC_FMT, d0, i * REC_SIZE) for i in range(num_tracks)]
    total_events = sum(r[12] for r in raw_recs)
    ev_end = t_end + total_events * EV_SIZE
    strtab = d0[ev_end:]

    tracks: List[TrackEntry] = []
    ev_cursor = 0
    for i, r in enumerate(raw_recs):
        soff = r[0]
        send = strtab.index(b"\x00", soff)
        name = strtab[soff:send].decode("ascii")
        n_ev = r[12]
        ev_bytes = d0[t_end + ev_cursor * EV_SIZE : t_end + (ev_cursor + n_ev) * EV_SIZE]
        ev_cursor += n_ev
        tracks.append(TrackEntry(name=name, fields=r, events=ev_bytes, anm_name=anm_names[i]))

    # Verify string table ends cleanly with no unexpected trailing bytes
    if tracks:
        last_off = tracks[-1].fields[0]
        last_end = strtab.index(b"\x00", last_off)
        if last_end + 1 != len(strtab):
            raise ValueError(f"part0 string table mismatch: last_end+1={last_end + 1} != {len(strtab)}")

    return CompiledAnimScript(tracks=tracks, num_actions=num_actions, actions_blob=actions_blob)


def serialize_animscript(script: CompiledAnimScript) -> Tuple[bytes, bytes]:
    # Sort strictly by ASCII track name ascending (engine binary-searches this table)
    sorted_tracks = sorted(script.tracks, key=lambda t: t.name)
    # Check uniqueness
    for i in range(len(sorted_tracks) - 1):
        if sorted_tracks[i].name == sorted_tracks[i + 1].name:
            raise ValueError(f"Duplicate track name: {sorted_tracks[i].name}")

    str_parts: List[bytes] = []
    rec_parts: List[bytes] = []
    ev_parts: List[bytes] = []
    anm_parts: List[bytes] = []
    str_off = 0

    for t in sorted_tracks:
        name_b = t.name.encode("ascii") + b"\x00"
        fields = list(t.fields)
        fields[0] = str_off
        if len(t.events) != fields[12] * EV_SIZE:
            raise ValueError(f"Event byte size mismatch on {t.name}")
        rec_parts.append(struct.pack(REC_FMT, *fields))
        ev_parts.append(t.events)
        str_parts.append(name_b)
        anm_parts.append(t.anm_name.encode("ascii") + b"\x00")
        str_off += len(name_b)

    d0 = b"".join(rec_parts) + b"".join(ev_parts) + b"".join(str_parts)
    d1 = struct.pack("<II", len(sorted_tracks), script.num_actions) + script.actions_blob + b"".join(anm_parts)
    return d0, d1


def should_accelerate(track_name: str) -> bool:
    if "_melee_attack_" not in track_name:
        return False
    if track_name.endswith("_loop"):
        return False
    return True


# 精确裁剪 Stick2Close 攻击与后摇轨迹的离屏死帧（保留原版 fps，平移非零事件帧号使绝对伤害判定帧 100% 不变）
# 格式: 后缀 -> (start_delta, new_len_frames, clamp_end_events)
#   clamp_end_events=True 时，对 _rest 轨迹将 CAN_START_CUSTOM_IDLE(609)/END_ANIMATION(612) 等收刀事件压缩进新长度内
TRIM_RULES: Dict[str, Tuple[float, float, bool]] = {
    "melee_attack_rl_begin": (0.0, 4.0, False),           # 0..9 (9f) -> 0..4 (4f)
    "melee_attack_rl_empty": (2.0, 12.0, False),          # 11..33 (22f=0.733s) -> 13..25 (12f=0.400s), 伤害绝对帧 19..22.4 保留
    "melee_attack_lr_empty": (2.0, 13.0, False),          # 98..120 (22f=0.733s) -> 100..113 (13f=0.433s), 伤害绝对帧 105..111 保留
    "melee_attack_rl_empty_rest": (0.0, 12.0, True),      # 33..95 (62f, END@25) -> 33..45 (12f, IDLE@3 / END@7)
    "melee_attack_lr_empty_rest": (0.0, 12.0, True),      # 120..182 (62f, END@25) -> 120..132 (12f, IDLE@3 / END@7)
    "melee_attack_rl_hit_middle": (0.0, 7.0, False),      # 201..214 (13f) -> 201..208 (7f), ev@3.0 保留
    "melee_attack_lr_hit_middle": (0.0, 7.0, False),      # 249..263 (14f) -> 249..256 (7f), ev@3.0 保留
    "melee_attack_rl_hit_middle_rest": (0.0, 10.0, True), # 125..182 (57f, END@15) -> 125..135 (10f, IDLE@0 / END@6)
    "melee_attack_lr_hit_middle_rest": (0.0, 10.0, True), # 263..280 (17f, END@15) -> 263..273 (10f, IDLE@0 / END@6)
    "melee_attack_ud_begin": (0.0, 4.0, False),           # 0..9 -> 0..4
    "melee_attack_ud_empty": (0.0, 12.0, False),          # 9..34 (25f) -> 9..21 (12f), 伤害帧 3.4..8.0 保留
    "melee_attack_ud_empty1": (0.0, 12.0, False),         # 9..34 (25f) -> 9..21 (12f), 伤害帧 3.4..8.0 保留
    "melee_attack_ch_rl_empty": (0.0, 40.0, False),       # 186..245 (59f) -> 186..226 (40f), 伤害帧 29..34 保留
    "melee_attack_ch_lr_empty": (0.0, 40.0, False),       # 437..496 (59f) -> 437..477 (40f), 伤害帧 29..33 保留
    "melee_attack_ch_rl_empty_rest": (0.0, 12.0, True),   # 33..95 (62f, END@25) -> 33..45 (12f, IDLE@3 / END@7)
    "melee_attack_ch_lr_empty_rest": (0.0, 12.0, True),   # 120..182 (62f, END@25) -> 120..132 (12f, IDLE@3 / END@7)
}


def shift_events(ev_bytes: bytes, delta_frames: float, new_len: float, clamp_rest: bool = False) -> bytes:
    if not ev_bytes or (delta_frames == 0.0 and not clamp_rest):
        return ev_bytes
    delta_x5 = int(round(delta_frames * 5.0))
    max_x5 = int(round(new_len * 5.0))
    out = bytearray()
    n_ev = len(ev_bytes) // EV_SIZE
    for j in range(n_ev):
        fx5, eid, aidx, p3, pad = struct.unpack_from("<HHiHH", ev_bytes, j * EV_SIZE)
        if clamp_rest:
            if eid == 609 and fx5 > 15:       # CAN_START_CUSTOM_IDLE -> 提前到第 3 帧
                fx5 = 15
            elif eid == 612 and fx5 > 35:     # END_ANIMATION -> 提前到第 7 帧 (hit_middle_rest 压到第 6 帧)
                fx5 = min(35, max_x5 - 15) if max_x5 > 20 else max_x5
            elif fx5 > max_x5:
                fx5 = max_x5
        else:
            if fx5 > 0:
                fx5 = max(0, fx5 - delta_x5)
            if fx5 > max_x5:
                raise ValueError(f"Event {j} frame {fx5/5.0} exceeds trimmed len {new_len}")
        out += struct.pack("<HHiHH", fx5, eid, aidx, p3, pad)
    return bytes(out)


def clone_prefix_tracks(
    script: CompiledAnimScript,
    src_prefix: str,
    dst_prefix: str,
    speed: float,
    trim: bool = False,
) -> Tuple[int, int, List[Tuple[str, float, float]]]:
    src_tok = f"_{src_prefix.lower()}_"
    dst_tok = f"_{dst_prefix.lower()}_"
    existing = {t.name for t in script.tracks}

    added: List[TrackEntry] = []
    modified: List[Tuple[str, float, float]] = []

    for t in script.tracks:
        if src_tok not in t.name:
            continue
        new_name = t.name.replace(src_tok, dst_tok, 1)
        if new_name in existing:
            raise ValueError(f"Target track already exists: {new_name}")
        existing.add(new_name)

        fields = list(t.fields)
        ev_bytes = t.events
        if speed != 1.0 and should_accelerate(new_name):
            old_fps = float(fields[6])
            new_fps = round(old_fps * speed, 2)
            fields[6] = new_fps
            modified.append((new_name, old_fps, new_fps))

        if trim and new_name.startswith(f"fpp_{dst_prefix.lower()}_"):
            suffix = new_name[len(f"fpp_{dst_prefix.lower()}_"):]
            if suffix in TRIM_RULES:
                s_delta, new_len, clamp_rest = TRIM_RULES[suffix]
                old_s, old_e = float(fields[7]), float(fields[8])
                new_s = old_s + s_delta
                new_e = new_s + new_len
                if new_e > old_e:
                    raise ValueError(f"Trimmed end {new_e} > orig end {old_e} on {new_name}")
                ev_bytes = shift_events(ev_bytes, s_delta, new_len, clamp_rest=clamp_rest)
                fields[7] = new_s
                fields[8] = new_e
                modified.append((f"{new_name}[len]", old_e - old_s, new_len))

        added.append(TrackEntry(
            name=new_name,
            fields=tuple(fields),
            events=ev_bytes,
            anm_name=t.anm_name,
        ))

    script.tracks.extend(added)
    return len(added), len(modified), modified


def apply_murasama_iai_tracks(script: CompiledAnimScript, dst_prefix: str) -> int:
    """Rewrite Murasama FPP charge-attack tracks into lower-left waist sheathe -> flash horizontal iai draw.

    - ch_{rl,lr}_begin: m_fpp_baseball_dwattacks [25.0..37.0] (fps=26, blend=0.35) -> sweeps katana down-left
      across body and tucks it off-screen at the lower-left waist (sheath position).
    - ch_{rl,lr}_loop : m_fpp_baseball_dwattacks [36.5..40.5] (fps=6, blend=0.25) -> holds katana hidden at
      lower-left waist instead of cocked high on the left shoulder like a baseball bat.
    - ch_{rl,lr}_empty: m_fpp_baseball_dwattacks [98.0..120.0] (fps=30, blend=0.06) -> draws explosively from
      lower-left waist across center screen (START_GIVE_DAMAGE at 7.0, END_GIVE_DAMAGE at 13.0), matching the
      Stage-9-verified r_handholder katana cut plane!
    - ch_{rl,lr}_empty_rest: m_fpp_baseball_dwattacks [120.0..136.0] (fps=20, blend=0.10) -> crisp recovery.
    """
    pl = dst_prefix.lower()
    if pl != "mgrmura":
        return 0

    by_name: Dict[str, TrackEntry] = {t.name: t for t in script.tracks}
    lr_norm_name = f"fpp_{pl}_melee_attack_lr_empty"
    lr_rest_name = f"fpp_{pl}_melee_attack_ch_lr_empty_rest"
    if lr_norm_name not in by_name or lr_rest_name not in by_name:
        return 0

    t_norm = by_name[lr_norm_name]  # m_fpp_baseball_dwattacks [98.0..120.0]
    changed = 0

    # 1. Configure ch_lr_begin: direct diagonal tuck straight into bottom-left sheath [31.5..35.2]
    lr_begin_name = f"fpp_{pl}_melee_attack_ch_lr_begin"
    if lr_begin_name in by_name:
        tb = by_name[lr_begin_name]
        fb = list(tb.fields)
        fb[5] = 0.24   # crisp diagonal tuck straight from right idle down into bottom-left sheath (no upright pause)
        fb[6] = 12.0   # ~0.31s smooth descent
        fb[7] = 31.5   # already tilted low-left
        fb[8] = 35.2   # fully tucked at bottom-left sheath edge (x<3%, y>92%)
        fb[12] = 0
        tb.fields = tuple(fb)
        tb.events = b""
        tb.anm_name = "m_fpp_baseball_dwattacks"
        changed += 1

    # 2. Configure ch_lr_loop: advance 0.3f to fire loop FX at fx5=1, then Native freezes at 0.002x!
    lr_loop_name = f"fpp_{pl}_melee_attack_ch_lr_loop"
    if lr_loop_name in by_name:
        tl = by_name[lr_loop_name]
        fl = list(tl.fields)
        fl[5] = 0.12   # seamless lock from 35.2
        fl[6] = 10.0   # reaches rel=0.30 in 30ms to trigger fx5=1, then Native locks speedMul=0.002x!
        fl[7] = 35.0
        fl[8] = 35.8
        fl[12] = 0
        tl.fields = tuple(fl)
        tl.events = b""
        tl.anm_name = "m_fpp_baseball_dwattacks"
        changed += 1

    # 3. Configure ch_lr_empty: draw from lower-left waist across center [98.0..120.0]
    lr_empty_name = f"fpp_{pl}_melee_attack_ch_lr_empty"
    if lr_empty_name in by_name:
        te = by_name[lr_empty_name]
        fe = list(t_norm.fields)
        fe[0] = te.fields[0]
        fe[5] = 0.06   # crisp instant draw from lower-left waist
        fe[6] = 30.0
        fe[7] = 98.0
        fe[8] = 120.0
        # Shift any fx5==0 sound/swing event to fx5=5 (1.0f) so blend never skips it
        norm_evs = [struct.unpack_from("<HHiHH", t_norm.events, j * EV_SIZE) for j in range(len(t_norm.events) // EV_SIZE)]
        fixed_evs = [(5 if e[0] == 0 else e[0], e[1], e[2], e[3], e[4]) for e in norm_evs]
        fixed_evs.sort(key=lambda x: (x[0], x[1]))
        te.events = b"".join(struct.pack("<HHiHH", *e) for e in fixed_evs)
        fe[12] = len(fixed_evs)
        te.fields = tuple(fe)
        te.anm_name = "m_fpp_baseball_dwattacks"
        changed += 1

    # 4. Trim ch_lr_empty_rest: [120..182] -> [120..136] (new_len=16.0, clamp_rest=True)
    t_rest = by_name[lr_rest_name]
    f_rest = list(t_rest.fields)
    rest_s = float(f_rest[7])
    rest_e = float(f_rest[8])
    if rest_e - rest_s > 16.0:
        new_len = 16.0
        t_rest.events = shift_events(t_rest.events, 0.0, new_len, clamp_rest=True)
        f_rest[8] = rest_s + new_len
        f_rest[12] = len(t_rest.events) // EV_SIZE
        t_rest.fields = tuple(f_rest)
        changed += 1

    # 5. Redirect ch_rl_{begin,loop,empty,empty_rest} -> ch_lr_*
    for sub in ("begin", "loop", "empty", "empty_rest"):
        src_name = f"fpp_{pl}_melee_attack_ch_lr_{sub}"
        dst_name = f"fpp_{pl}_melee_attack_ch_rl_{sub}"
        if src_name in by_name and dst_name in by_name:
            src_t = by_name[src_name]
            dst_t = by_name[dst_name]
            new_fields = list(src_t.fields)
            new_fields[0] = dst_t.fields[0]
            dst_t.fields = tuple(new_fields)
            dst_t.events = src_t.events
            dst_t.anm_name = src_t.anm_name
            changed += 1

    return changed


def serialize_playfx_and_rumble_action(
    fx_name: str,
    direction: Tuple[float, float, float],
    bone: str,
    attach: int,
    offset: Tuple[float, float, float],
    stop_on_anim_end: int,
    ff_name: str = "Zombie_Player_Land_Medium",
    ff_mag: float = 0.90,
) -> bytes:
    """Serialize a 2-call PlayFx + PlayForceFeedback action block."""
    out = bytearray()
    out += struct.pack("<I", 2)  # ncalls = 2
    out += b"playfx\x00"
    out += struct.pack("<I", 6)
    out += b"s" + fx_name.encode("ascii") + b"\x00"
    out += b"v" + struct.pack("<3f", *direction)
    out += b"s" + bone.encode("ascii") + b"\x00"
    out += b"i" + struct.pack("<i", attach)
    out += b"v" + struct.pack("<3f", *offset)
    out += b"i" + struct.pack("<i", stop_on_anim_end)
    out += b"playforcefeedback\x00"
    out += struct.pack("<I", 4)
    out += b"s" + ff_name.encode("ascii") + b"\x00"
    out += b"f" + struct.pack("<f", ff_mag)
    out += b"f" + struct.pack("<f", ff_mag)
    out += b"i" + struct.pack("<i", 1)
    return bytes(out)


def serialize_playfx_action(
    fx_name: str,
    direction: Tuple[float, float, float],
    bone: str,
    attach: int,
    offset: Tuple[float, float, float],
    stop_on_anim_end: int,
) -> bytes:
    """Serialize a 1-call PlayFx action block matching vanilla anims_player part1 binary layout.

    Verified from gamedll_x64_rwdi.dll AnimActionPlayFx (0x1811996d0) & engine CFXInstance::Init (0x1801d6ac0):
      arg0: m_SequenceName, arg1: m_LocalNormal (-> FX local +Y), arg2: m_ElemName,
      arg3: m_Attach, arg4: m_LocalPosition (bone-local), arg5: m_StopOnAnimEnd.
    """
    out = bytearray()
    out += struct.pack("<I", 1)  # ncalls = 1
    out += b"playfx\x00"
    out += struct.pack("<I", 6)  # nargs = 6
    out += b"s" + fx_name.encode("ascii") + b"\x00"
    out += b"v" + struct.pack("<3f", *direction)
    out += b"s" + bone.encode("ascii") + b"\x00"
    out += b"i" + struct.pack("<i", attach)
    out += b"v" + struct.pack("<3f", *offset)
    out += b"i" + struct.pack("<i", stop_on_anim_end)
    return bytes(out)


def append_action(script: CompiledAnimScript, action_bytes: bytes) -> int:
    idx = script.num_actions
    script.actions_blob = script.actions_blob + action_bytes
    script.num_actions += 1
    return idx


def insert_sorted_events(ev_bytes: bytes, new_events: Sequence[Tuple[int, int, int, int, int]]) -> bytes:
    """Merge new 12-byte events into existing track event bytes sorted ascending by frame_x5."""
    evs = [struct.unpack_from("<HHiHH", ev_bytes, j * EV_SIZE) for j in range(len(ev_bytes) // EV_SIZE)]
    evs.extend(new_events)
    evs.sort(key=lambda e: (e[0], e[1]))
    return b"".join(struct.pack("<HHiHH", *e) for e in evs)


SWING_FX_PREFIX_MAP: Dict[str, str] = {
    "mgrblade": "mgr_hf_blade",
    "mgrmura": "mgr_hf_murasama",
}

# suffix -> (dir_tag, blade_offset_vs_dmg_frames, arc_offset_vs_dmg_frames)
#   Measured directly from 60fps Test 9 contact sheets (hf_blade_normal1, hf_blade_normal3, hf_blade_charge):
#     - RL razor-thin slice window is [dmg - 0.2 .. dmg + 2.8] (90ms direct Standard() rides razor-thin blade, vanishes before follow-through!)
#     - LR razor-thin slice window is [dmg - 0.8 .. dmg + 3.0] (11px edge-on across center, vanishes before exit!)
#     - Charge RL/LR dead-horizontal razor slice is [dmg - 2.0 .. dmg + 1.5] (f=20.0..23.5, vanishes before f=24 left wrist roll!)
#     - UD active cut is [dmg - 0.8 .. dmg + 2.5]
SWING_FX_TRACK_DIR: Dict[str, Tuple[str, float, float]] = {
    "melee_attack_rl_empty": ("rl", -0.8, -0.1),
    "melee_attack_lr_empty": ("lr", -0.8, 0.0),
    "melee_attack_ch_rl_empty": ("rl", -2.2, -1.6),
    "melee_attack_ch_lr_empty": ("lr", -2.2, -1.6),
    "melee_attack_ud_empty": ("ud", -0.8, -0.1),
    "melee_attack_ud_empty1": ("ud", -0.8, -0.1),
}


def inject_swing_fx_events(script: CompiledAnimScript, dst_prefix: str) -> int:
    """Attach world-space cut-plane afterglow ribbon + direct r_handholder-locked 3D blade-plane crescent to FPP attack tracks.

    - Blade afterglow ribbon: r_handholder, m_Attach=1, m_StopOnAnimEnd=0 (sleek world-space afterglow along cut wake).
    - 3D katana-plane crescent (Direct SequenceDef->Standard()): r_handholder, m_Attach=1, m_LocalNormal=(1,0,0),
      m_LocalPosition=(0, +0.56, -0.18) (distal-biased so inner hollow clears center crosshair while outer rim wraps tip),
      m_StopOnAnimEnd=1 + 90ms razor lifetime (vanishes cleanly before follow-through wrist supination!).
    """
    pl = dst_prefix.lower()
    fx_base = SWING_FX_PREFIX_MAP.get(pl)
    if not fx_base:
        return 0

    blade_act_idx = append_action(
        script,
        serialize_playfx_action(
            f"{fx_base}_swing_blade_sequence.fx",
            (0.0, 1.0, 0.0),
            "r_handholder",
            1,
            (0.0, 0.0, 0.0),
            0,  # m_StopOnAnimEnd=0: world-space afterglow ribbon lingers smoothly along the cut plane!
        ),
    )
    arc_act_by_dir: Dict[str, int] = {}
    for dtag in ("rl", "lr", "ud"):
        arc_act_by_dir[dtag] = append_action(
            script,
            serialize_playfx_action(
                f"{fx_base}_swing_{dtag}_arc_sequence.fx",
                (1.0, 0.0, 0.0),       # r_handholder +X == katana blade flat normal (direct Standard() inherits full 3x4 basis!)
                "r_handholder",        # Viewmodel weapon bone: 1:1 with camera pitch and exact RL/LR/Charge/UD blade plane!
                1,                     # m_Attach=1: full 3x4 bone matrix, zero world-compass (0,0,1) twist!
                (0.0, 0.56, -0.18),    # Distal upper-blade anchor -> outer rim wraps tip, inner cutout clears center crosshair!
                1,                     # m_StopOnAnimEnd=1: shuts off cleanly if anim cancels into next 3.00x combo windup!
            ),
        )

    iai_charge_act_idx: int = -1
    iai_charge_pulse_act_idx: int = -1
    iai_blade_act_idx: int = -1
    iai_arc_act_idx: int = -1
    iai_cam_act_idx: int = -1
    if pl == "mgrmura":
        iai_charge_act_idx = append_action(
            script,
            serialize_playfx_action(
                "mgr_hf_murasama_iai_charge_sequence.fx",
                (1.0, 0.0, 0.0),       # pelvis +X_bone == (0,+1,0) World Up -> horizontal 360-deg radial aura!
                "pelvis",
                1,                     # m_Attach=1: moves smoothly with player torso, zero left-hand torch!
                (0.30, 0.0, 0.0),      # Y = 1.233m torso center (0.43m below eyecamera)
                1,                     # m_StopOnAnimEnd=1: stops spawning cleanly on release or cancel
            ),
        )
        iai_charge_pulse_act_idx = append_action(
            script,
            serialize_playfx_action(
                "mgr_hf_murasama_iai_chg_pulse_sequence.fx",
                (1.0, 0.0, 0.0),       # pelvis +X_bone == (0,+1,0) World Up
                "pelvis",
                1,
                (0.30, 0.0, 0.0),
                0,                     # m_StopOnAnimEnd=0: 1-shot full-charge inward crimson ring fades smoothly!
            ),
        )
        iai_blade_act_idx = append_action(
            script,
            serialize_playfx_action(
                "mgr_hf_murasama_iai_blade_sequence.fx",
                (0.0, 1.0, 0.0),
                "r_handholder",
                1,
                (0.0, 0.0, 0.0),
                0,
            ),
        )
        iai_arc_act_idx = append_action(
            script,
            serialize_playfx_action(
                "mgr_hf_murasama_iai_slash_arc_sequence.fx",
                (1.0, 0.0, 0.0),       # Exact Stage 9 r_handholder +X katana blade normal!
                "r_handholder",
                1,                     # m_Attach=1: full 3x4 bone matrix, zero world-compass twist!
                (0.0, 0.56, -0.18),    # Exact Stage 9 distal upper-blade anchor!
                1,                     # m_StopOnAnimEnd=1: shuts off cleanly on anim end/cancel!
            ),
        )
        iai_cam_act_idx = append_action(
            script,
            serialize_playfx_and_rumble_action(
                "mgr_hf_murasama_iai_cam_sequence.fx",
                (1.0, 0.0, 0.0),      # Verified from common_cod_1_PC.rpack!player_1_fpp: pelvis +X_bone == (0,+1,0) World Up!
                "pelvis",
                0,                    # m_Attach=0: stationary world-horizontal 3D multi-wave burst at slash release!
                (0.38, 0.0, -0.15),   # World pos = (0.0, 1.313m, +0.176m): chest/slash height (0.35m below eyecamera)!
                0,
                ff_name="Zombie_Player_GroundPound",
                ff_mag=0.95,
            ),
        )

    injected = 0
    head_tok = f"fpp_{pl}_"
    for t in script.tracks:
        if not t.name.startswith(head_tok):
            continue
        suffix = t.name[len(head_tok):]
        if pl == "mgrmura" and suffix in ("melee_attack_ch_rl_begin", "melee_attack_ch_lr_begin") and iai_charge_act_idx >= 0:
            new_evs = [
                (4, 0, iai_charge_act_idx, 1, 0),     # frame 0.8f inside [31.5..35.2]: 360-deg torso radial aura
            ]
            t.events = insert_sorted_events(t.events, new_evs)
            fields = list(t.fields)
            fields[12] = len(t.events) // EV_SIZE
            t.fields = tuple(fields)
            injected += 1
            continue
        if pl == "mgrmura" and suffix in ("melee_attack_ch_rl_loop", "melee_attack_ch_lr_loop") and iai_charge_act_idx >= 0:
            new_evs = [
                (1, 0, iai_charge_act_idx, 1, 0),       # frame 0.2f inside [35.0..35.8] (fires before 0.30f freeze!)
                (1, 0, iai_charge_pulse_act_idx, 1, 0), # 1-shot MGRR full-charge inward crimson pulse!
            ]
            t.events = insert_sorted_events(t.events, new_evs)
            fields = list(t.fields)
            fields[12] = len(t.events) // EV_SIZE
            t.fields = tuple(fields)
            injected += 1
            continue
        if suffix not in SWING_FX_TRACK_DIR:
            continue
        dtag, blade_off_f, arc_off_f = SWING_FX_TRACK_DIR[suffix]
        # Locate START_GIVE_DAMAGE (eid == 548) dynamically
        evs = [struct.unpack_from("<HHiHH", t.events, j * EV_SIZE) for j in range(len(t.events) // EV_SIZE)]
        dmg_fx5 = None
        for e in evs:
            if e[1] == 548:
                dmg_fx5 = e[0]
                break
        if dmg_fx5 is None:
            dmg_fx5 = max(0, int(round((float(t.fields[8]) - float(t.fields[7])) * 0.4 * 5.0)))

        max_fx5 = max(0, int(round((float(t.fields[8]) - float(t.fields[7])) * 5.0)) - 2)
        if pl == "mgrmura" and suffix in ("melee_attack_ch_rl_empty", "melee_attack_ch_lr_empty") and iai_arc_act_idx >= 0:
            # 0.55x heavy slice window across center screen [98..120]: blade=-0.8f, arc=-0.4f, multi-wave burst=-0.2f
            blade_fx5 = max(5, min(max_fx5, dmg_fx5 + int(round(-0.8 * 5.0))))
            arc_fx5 = max(5, min(max_fx5, dmg_fx5 + int(round(-0.4 * 5.0))))
            ring_fx5 = max(5, min(max_fx5, dmg_fx5 + int(round(-0.2 * 5.0))))
            new_evs = [
                (blade_fx5, 0, iai_blade_act_idx, 1, 0),
                (arc_fx5, 0, iai_arc_act_idx, 1, 0),
                (ring_fx5, 0, iai_cam_act_idx, 1, 0),
            ]
        else:
            blade_fx5 = max(0, min(max_fx5, dmg_fx5 + int(round(blade_off_f * 5.0))))
            arc_fx5 = max(0, min(max_fx5, dmg_fx5 + int(round(arc_off_f * 5.0))))
            new_evs = [
                (blade_fx5, 0, blade_act_idx, 1, 0),
                (arc_fx5, 0, arc_act_by_dir[dtag], 1, 0),
            ]
        t.events = insert_sorted_events(t.events, new_evs)
        fields = list(t.fields)
        fields[12] = len(t.events) // EV_SIZE
        t.fields = tuple(fields)
        injected += 1
    return injected


def patch_common_anims(
    src_rpack: str,
    out_rpack: str,
    specs: Sequence[Tuple[str, float, bool]],
    stage_dir: str,
    swing_fx: bool = False,
) -> Dict[str, object]:
    rp = rpack.Rpack(src_rpack)
    try:
        replacements: Dict[int, bytes] = {}
        summary: Dict[str, object] = {}

        for lname in ("anims_player", "anims_player_man_all"):
            li = rp.find_logical(lname)
            if li is None:
                raise RuntimeError(f"Logical {lname!r} not found in {src_rpack}")
            p0_idx, p1_idx = rp.logical_part_indices(li)
            orig_d0 = rp.read_part(p0_idx)
            orig_d1 = rp.read_part(p1_idx)

            # 1. Verify 100% byte-exact lossless roundtrip on original
            parsed = parse_animscript(orig_d0, orig_d1)
            rt_d0, rt_d1 = serialize_animscript(parsed)
            if rt_d0 != orig_d0 or rt_d1 != orig_d1:
                raise RuntimeError(f"Lossless roundtrip FAILED on {lname}: d0_eq={rt_d0 == orig_d0}, d1_eq={rt_d1 == orig_d1}")

            orig_count = len(parsed.tracks)
            spec_reports = []
            for dst_prefix, speed, do_trim in specs:
                n_added, n_accel, accel_list = clone_prefix_tracks(parsed, "stick2close", dst_prefix, speed, trim=do_trim)
                n_iai = apply_murasama_iai_tracks(parsed, dst_prefix)
                n_swing_fx = inject_swing_fx_events(parsed, dst_prefix) if swing_fx else 0
                spec_reports.append({
                    "prefix": dst_prefix,
                    "speed": speed,
                    "trim": do_trim,
                    "cloned": n_added,
                    "accelerated": n_accel,
                    "iai_tracks": n_iai,
                    "swing_fx_tracks": n_swing_fx,
                    "samples": accel_list[:10],
                })

            new_d0, new_d1 = serialize_animscript(parsed)

            # 2. Verify modified binary re-parses cleanly and roundtrips byte-identically
            reparsed = parse_animscript(new_d0, new_d1)
            rt2_d0, rt2_d1 = serialize_animscript(reparsed)
            if rt2_d0 != new_d0 or rt2_d1 != new_d1:
                raise RuntimeError(f"Modified roundtrip FAILED on {lname}")

            replacements[p0_idx] = new_d0
            replacements[p1_idx] = new_d1
            summary[lname] = {
                "parts": [p0_idx, p1_idx],
                "orig_tracks": orig_count,
                "new_tracks": len(reparsed.tracks),
                "orig_bytes": [len(orig_d0), len(orig_d1)],
                "new_bytes": [len(new_d0), len(new_d1)],
                "specs": spec_reports,
            }
    finally:
        rp.close()

    os.makedirs(os.path.dirname(os.path.abspath(out_rpack)), exist_ok=True)
    write_rep = rpack.write_rpack(
        src_rpack,
        out_rpack,
        replacements=replacements,
        stage_dir=stage_dir,
        append_replaced=True,
        stream_untouched=True,
    )

    # 3. Readback verification: zero shift on untouched entries + exact readback on replaced parts
    rp_orig = rpack.Rpack(src_rpack)
    rp_new = rpack.Rpack(out_rpack)
    try:
        assert len(rp_orig.entries) == len(rp_new.entries), "entry count changed"
        shifted = 0
        for ei in range(len(rp_orig.entries)):
            if ei in replacements:
                got = rp_new.read_part(ei)
                assert got == replacements[ei], f"part {ei} readback mismatch"
            else:
                eo = rp_orig.entries[ei]
                en = rp_new.entries[ei]
                if eo.data_offset != en.data_offset or eo.data_byte_size != en.data_byte_size:
                    shifted += 1
        assert shifted == 0, f"{shifted} untouched entries shifted!"
        # Verify section 0 (221MB raw anm2 clips) compressed blob is byte-identical
        assert rp_orig.section_blob(0) == rp_new.section_blob(0), "Section 0 modified!"
    finally:
        rp_orig.close()
        rp_new.close()

    return {
        "write": write_rep,
        "logicals": summary,
        "zero_shift_ok": True,
        "section0_identical": True,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="source vanilla common_anims_PC.rpack")
    ap.add_argument("--out", required=True, help="output patched common_anims_PC.rpack")
    ap.add_argument(
        "--spec",
        action="append",
        required=True,
        help="prefix:speed[:trim|notrim] spec, e.g. MGRBlade:1.0:trim or MGRMura:1.0:notrim (repeatable)",
    )
    ap.add_argument("--trim", action="store_true", help="默认裁剪 FPP 攻击轨迹离屏死帧并同步平移事件帧号")
    ap.add_argument("--swing-fx", action="store_true", help="为 MGRBlade / MGRMura 挥砍轨道注入 PlayFx 刀光与单发弯月事件")
    ap.add_argument("--stage-dir", default=None)
    args = ap.parse_args()

    specs: List[Tuple[str, float, bool]] = []
    for s in args.spec:
        parts = [x.strip() for x in s.split(":")]
        prefix = parts[0]
        spd = float(parts[1])
        do_trim = args.trim
        if len(parts) >= 3:
            mode = parts[2].lower()
            if mode == "trim":
                do_trim = True
            elif mode in ("notrim", "raw", "none"):
                do_trim = False
            else:
                raise ValueError(f"Unknown spec trim mode: {parts[2]!r}")
        specs.append((prefix, spd, do_trim))

    stage_dir = args.stage_dir or str(Path(args.out).resolve().parent / "stage")
    rep = patch_common_anims(args.src, args.out, specs, stage_dir, swing_fx=args.swing_fx)

    print("\n=== PATCH COMMON_ANIMS_PC.RPACK SUMMARY ===")
    print(f"  output            : {args.out} ({rep['write']['size']:,} B)")
    print(f"  sha256            : {rep['write']['sha256']}")
    print(f"  zero_shift_ok     : {rep['zero_shift_ok']}")
    print(f"  section0_identical: {rep['section0_identical']}")
    for lname, info in rep["logicals"].items():
        print(f"  {lname}: tracks {info['orig_tracks']} -> {info['new_tracks']}, bytes {info['orig_bytes']} -> {info['new_bytes']}")
        for sp in info["specs"]:
            print(f"    +{sp['prefix']} ({sp['speed']}x, trim={sp['trim']}): cloned={sp['cloned']}, accelerated={sp['accelerated']}, swing_fx_tracks={sp['swing_fx_tracks']}")
            for n, old_f, new_f in sp["samples"][:5]:
                print(f"      {n}: {old_f:g} -> {new_f:g} fps")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
