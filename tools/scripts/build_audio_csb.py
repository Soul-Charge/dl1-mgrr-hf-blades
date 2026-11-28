#!/usr/bin/env python3
"""
build_audio_csb.py - 混音 MGRR 挥刀音效并编译 DL1 自定义音库 mgrr_hf_blades.csb

流程:
  1. 从 <WORK_DIR>/temp/20261125-mgrr-audio/catalog/ 读取已解包的 MGRR WAV:
     - 高频刀 (mgrhfblade):
       * 普通挥刀 (empty_mgrhfblade_{right,left,}_00..03):
         A2 (pl1012 swish_m ×4) + A5 (pl0010 swipe_m ×4) 1:1 原味双轨叠加，峰值归一 -1.0 dB，44100 Hz 立体声
       * 蓄力重斩 (charge_mgrhfblade_00..03):
         A3 (pl1012 swish_l ×4)，峰值归一 -1.0 dB，44100 Hz 立体声
       * 投掷挥出 (mgrhfblade_throw):
         A1 (pl1012 swish_s #1)
     - 高频村正 (mgrmurasama):
       * 普通挥刀 (empty_mgrmurasama_{right,left,}_00..03):
         B2 (pl3005 swish_m ×4) + A5 (pl0010 swipe_m ×4) 1:1 原味双轨叠加，峰值归一 -1.0 dB，44100 Hz 立体声
       * 蓄力重斩 (charge_mgrmurasama_00):
         C4 (pl1400 山姆 DLC charge_swish)，峰值归一 -1.0 dB，44100 Hz 立体声
       * 投掷挥出 (mgrmurasama_throw):
         B1 (pl3005 swish_s #1)
  2. 从游戏原版 DW/Data/all_in_maps_persistant.csb 提取原版 hit_machete_00..05 / hit_head_machete_00..02 /
     hit_machete_finisher_back，解码后再以 mgrhfblade / mgrmurasama 命名重编入库，避免切换 AiHitSound 后命中静音。
  3. 调用官方 Dying Light Developer Tools/FSB/FSBCompiler.exe (-format OGG -quality 85) 编译全部 .fsb。
  4. 调用官方 FSBLinker.exe (-bank_flags memory|override) 链接输出 dist/mgrr_hf_blades.csb，并校验 CSB TOC。
"""
from __future__ import annotations

import math
import os
import shutil
import struct
import subprocess
import wave
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
CAT_DIR = Path(r"<WORK_DIR>\temp\20261125-mgrr-audio\catalog")
WORK_DIR = Path(r"<WORK_DIR>\temp\20261125-mgrr-audio\csb_build")
FSB_DIR = Path(r"<DL1_DEV_TOOLS_DIR>\FSB")
FSB_COMP = FSB_DIR / "FSBCompiler.exe"
FSB_LINK = FSB_DIR / "FSBLinker.exe"
VGM = Path(r"D:\Tools\vgmstream-win64\vgmstream-cli.exe")
VANILLA_PERSIST_CSB = Path(r"<DYING_LIGHT_DIR>\DW\Data\all_in_maps_persistant.csb")
OUT_CSB = REPO_ROOT / "dist" / "mgrr_hf_blades.csb"

TARGET_SR = 44100


def read_wav_float(path: Path) -> tuple[int, np.ndarray]:
    """Return (sr, float32 array shape [N, ch])."""
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        sw = w.getsampwidth()
        n = w.getnframes()
        raw = w.readframes(n)
    if sw != 2:
        raise ValueError(f"Unsupported sample width {sw} in {path}")
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return sr, arr.reshape(-1, ch)


def resample_linear(arr: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr:
        return arr
    n_in = arr.shape[0]
    n_out = int(round(n_in * dst_sr / src_sr))
    t_in = np.linspace(0.0, n_in - 1, n_in, dtype=np.float64)
    t_out = np.linspace(0.0, n_in - 1, n_out, dtype=np.float64)
    cols = [np.interp(t_out, t_in, arr[:, c]).astype(np.float32) for c in range(arr.shape[1])]
    return np.stack(cols, axis=1)


def to_stereo(arr: np.ndarray) -> np.ndarray:
    if arr.shape[1] == 2:
        return arr
    mono = arr.mean(axis=1, keepdims=True)
    return np.concatenate([mono, mono], axis=1)


def normalize_peak(arr: np.ndarray, peak_db: float = -1.0) -> np.ndarray:
    pk = float(np.max(np.abs(arr))) if arr.size else 0.0
    if pk < 1e-6:
        return arr
    target = 10.0 ** (peak_db / 20.0)
    return np.clip(arr * (target / pk), -1.0, 1.0)


def write_wav_stereo_44k(path: Path, arr: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.round(arr * 32767.0), -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(TARGET_SR)
        w.writeframes(pcm.tobytes())


def mix_two(main_p: Path, layer_p: Path | None, peak_db: float = -1.0) -> np.ndarray:
    sr1, a1 = read_wav_float(main_p)
    a1 = to_stereo(resample_linear(a1, sr1, TARGET_SR))
    if layer_p is not None:
        sr2, a2 = read_wav_float(layer_p)
        a2 = to_stereo(resample_linear(a2, sr2, TARGET_SR))
        n = max(a1.shape[0], a2.shape[0])
        out = np.zeros((n, 2), dtype=np.float32)
        out[: a1.shape[0]] += a1
        out[: a2.shape[0]] += a2
    else:
        out = a1
    return normalize_peak(out, peak_db=peak_db)


def extract_vanilla_machete_hits(dst_wav_dir: Path) -> dict[str, Path]:
    """Decode vanilla hit_machete_* / hit_head_machete_* / hit_machete_finisher_back from all_in_maps_persistant.csb."""
    want = {
        "hit_machete_00", "hit_machete_01", "hit_machete_02",
        "hit_machete_03", "hit_machete_04", "hit_machete_05",
        "hit_head_machete_00", "hit_head_machete_01", "hit_head_machete_02",
        "hit_machete_finisher_back",
    }
    raw_dir = WORK_DIR / "vanilla_fsb"
    raw_dir.mkdir(parents=True, exist_ok=True)
    dst_wav_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    with open(VANILLA_PERSIST_CSB, "rb") as f:
        f.seek(0x40)
        _, count, _ = struct.unpack("<III", f.read(12))
        entries = []
        for _ in range(count):
            rec = f.read(88)
            name = rec[:64].split(b"\x00", 1)[0].decode("ascii", errors="replace")
            off, sz = struct.unpack("<II", rec[64:72])
            if name in want:
                entries.append((name, off, sz))
        for name, off, sz in entries:
            f.seek(off)
            fsb_p = raw_dir / f"{name}.fsb"
            fsb_p.write_bytes(f.read(sz))
            wav_p = dst_wav_dir / f"{name}.wav"
            r = subprocess.run([str(VGM), "-o", str(wav_p), str(fsb_p)], capture_output=True, text=True, timeout=15)
            if r.returncode != 0 or not wav_p.exists():
                raise RuntimeError(f"Failed decoding vanilla {name}: {r.stdout} {r.stderr}")
            out[name] = wav_p
    missing = want - set(out.keys())
    if missing:
        raise RuntimeError(f"Missing vanilla machete hit sounds: {missing}")
    return out


def verify_csb(csb_path: Path, expected_names: list[str]) -> None:
    with open(csb_path, "rb") as f:
        f.seek(0x40)
        hdr_off, count, flags = struct.unpack("<III", f.read(12))
        names = []
        for _ in range(count):
            rec = f.read(88)
            name = rec[:64].split(b"\x00", 1)[0].decode("ascii", errors="replace")
            off, sz, ch, samples, dur_ms, _ = struct.unpack("<6I", rec[64:88])
            if sz <= 0 or samples <= 0:
                raise RuntimeError(f"Invalid CSB entry {name}: sz={sz} samples={samples}")
            names.append((name, off, sz, ch, samples, dur_ms))
        # Verify each entry points to FSB5 header
        for name, off, sz, ch, samples, dur_ms in names:
            f.seek(off)
            magic = f.read(4)
            if magic != b"FSB5":
                raise RuntimeError(f"CSB entry {name} @ {off} bad magic: {magic!r}")
    got_set = {x[0] for x in names}
    exp_set = set(expected_names)
    if got_set != exp_set:
        raise RuntimeError(f"CSB name mismatch! missing={exp_set - got_set}, extra={got_set - exp_set}")
    if flags != 0x00000006:
        raise RuntimeError(f"Unexpected CSB flags={flags:#010x}, expected 0x00000006 (preload|override)")
    print(f"[OK] Verified {csb_path.name}: {count} entries, flags={flags:#010x}, size={csb_path.stat().st_size:,} B, all FSB5 headers valid")


def main() -> None:
    wav_dir = WORK_DIR / "wav_44k"
    fsb_out = WORK_DIR / "fsb"
    if wav_dir.exists():
        shutil.rmtree(wav_dir)
    if fsb_out.exists():
        shutil.rmtree(fsb_out)
    wav_dir.mkdir(parents=True, exist_ok=True)
    fsb_out.mkdir(parents=True, exist_ok=True)

    # Source MGRR WAVs
    hf_med = sorted((CAT_DIR / "A_Raiden_HF_Blade" / "02_swish_medium").glob("*.wav"))
    hf_hvy = sorted((CAT_DIR / "A_Raiden_HF_Blade" / "03_swish_heavy").glob("*.wav"))
    hf_lgt = sorted((CAT_DIR / "A_Raiden_HF_Blade" / "01_swish_light").glob("*.wav"))
    swipe_m = sorted((CAT_DIR / "A_Raiden_HF_Blade" / "05_swipe_air_layer").glob("raiden_swipe_swipe_m_*.wav"))
    mura_med = sorted((CAT_DIR / "B_Raiden_Murasama" / "02_swish_medium").glob("*.wav"))
    mura_lgt = sorted((CAT_DIR / "B_Raiden_Murasama" / "01_swish_light").glob("*.wav"))
    sam_charge = CAT_DIR / "C_Sam_DLC_Murasama" / "04_charge_and_sonic" / "sam_special_charge_swish_wem191244140.wav"

    assert len(hf_med) == 4 and len(hf_hvy) == 4 and len(swipe_m) == 4 and len(mura_med) == 4
    assert sam_charge.exists()

    sound_names: list[str] = []

    def emit(name: str, arr: np.ndarray) -> None:
        write_wav_stereo_44k(wav_dir / f"{name}.wav", arr)
        sound_names.append(name)

    # 1. HF Blade (mgrhfblade)
    for i in range(4):
        arr_r = mix_two(hf_med[i], swipe_m[i], peak_db=-1.0)
        emit(f"empty_mgrhfblade_right_{i:02d}", arr_r)
        emit(f"empty_mgrhfblade_{i:02d}", arr_r)
        # Left swings pair with shifted swipe_m for extra natural variation
        arr_l = mix_two(hf_med[(i + 2) % 4], swipe_m[(i + 1) % 4], peak_db=-1.0)
        emit(f"empty_mgrhfblade_left_{i:02d}", arr_l)
    for i in range(4):
        emit(f"charge_mgrhfblade_{i:02d}", mix_two(hf_hvy[i], None, peak_db=-0.5))
    emit("mgrhfblade_throw", mix_two(hf_lgt[0], None, peak_db=-1.0))

    # 2. HF Murasama (mgrmurasama)
    for i in range(4):
        arr_r = mix_two(mura_med[i], swipe_m[i], peak_db=-1.0)
        emit(f"empty_mgrmurasama_right_{i:02d}", arr_r)
        emit(f"empty_mgrmurasama_{i:02d}", arr_r)
        arr_l = mix_two(mura_med[(i + 2) % 4], swipe_m[(i + 1) % 4], peak_db=-1.0)
        emit(f"empty_mgrmurasama_left_{i:02d}", arr_l)
    # Charge heavy attack = Sam DLC C4 charge_swish!
    emit("charge_mgrmurasama_00", mix_two(sam_charge, None, peak_db=-0.5))
    emit("mgrmurasama_throw", mix_two(mura_lgt[0], None, peak_db=-1.0))

    # 3. Vanilla machete hit / head-hit / finisher sounds mirrored under mgrhfblade & mgrmurasama
    vanilla_hits = extract_vanilla_machete_hits(WORK_DIR / "vanilla_wav")
    for prefix in ("mgrhfblade", "mgrmurasama"):
        for orig_name, v_wav in sorted(vanilla_hits.items()):
            new_name = orig_name.replace("machete", prefix, 1)
            sr, arr = read_wav_float(v_wav)
            arr = to_stereo(resample_linear(arr, sr, TARGET_SR))
            emit(new_name, arr)

    print(f"[1/3] Prepared {len(sound_names)} stereo 44.1kHz WAVs in {wav_dir}")

    # 4. Compile each WAV -> FSB via official FSBCompiler.exe
    fsb_paths: list[Path] = []
    for name in sound_names:
        in_wav = wav_dir / f"{name}.wav"
        out_f = fsb_out / f"{name}.fsb"
        r = subprocess.run(
            [str(FSB_COMP), "-input", str(in_wav), "-output", str(out_f), "-format", "OGG", "-quality", "85"],
            capture_output=True, text=True, cwd=str(FSB_DIR), timeout=15,
        )
        if r.returncode != 0 or not out_f.exists():
            raise RuntimeError(f"FSBCompiler failed on {name}: rc={r.returncode}\n{r.stdout}\n{r.stderr}")
        fsb_paths.append(out_f)
    print(f"[2/3] Compiled {len(fsb_paths)} FSB5 banks via FSBCompiler.exe")

    # 5. Link all FSBs -> dist/mgrr_hf_blades.csb via official FSBLinker.exe
    list_txt = WORK_DIR / "sound_list.txt"
    list_txt.write_text("\n".join(str(p) for p in fsb_paths) + "\n", encoding="ascii")
    OUT_CSB.parent.mkdir(parents=True, exist_ok=True)
    if OUT_CSB.exists():
        OUT_CSB.unlink()
    r = subprocess.run(
        [str(FSB_LINK), str(list_txt), "-bank_flags", "preload|override", "-output", str(OUT_CSB)],
        capture_output=True, text=True, cwd=str(FSB_DIR), timeout=30,
    )
    if r.returncode != 0 or not OUT_CSB.exists():
        raise RuntimeError(f"FSBLinker failed: rc={r.returncode}\n{r.stdout}\n{r.stderr}")
    print(f"[3/3] Linked {OUT_CSB}")
    verify_csb(OUT_CSB, sound_names)


if __name__ == "__main__":
    main()
