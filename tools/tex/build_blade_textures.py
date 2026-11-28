"""Build & offline-verify DL1 3-part textures and ABDM materials for HF Blade & Murasama.

Usage:
    python tools/tex/build_blade_textures.py --out-dir <WORK_DIR>\\temp\\20261124-textures-materials
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if THIS_DIR not in sys.path:
    sys.path.insert(0, THIS_DIR)

from mp_mat import AbdmFile, MaterialSpec, abdm_hash, format_reference_mat_script
from rp6_tex import (
    FMT_DXT1,
    FMT_DXT5,
    FMT_NAMES,
    decode_3part_to_image,
    encode_image_to_3part,
    parse_header_0x20,
)

DEFAULT_PL1012_DIR = r"<WORK_DIR>\extract\unpacked\pl1012\pl1012.dat\textures"
DEFAULT_PL3005_DIR = r"<WORK_DIR>\extract\unpacked\pl3005\pl3005.dat\textures"
DEFAULT_MP_PATH = r"<DYING_LIGHT_DIR>\DW\Data\optimized_dx11.mp"


def prepare_hf_blade_maps(pl1012_dir: str) -> Dict[str, Tuple[Image.Image, int, bool]]:
    """Build diffuse (with metallic spec in alpha) and DXT5nm normal for HF Blade."""
    alb_src = Image.open(os.path.join(pl1012_dir, "420208578.dds")).convert("RGBA")
    nrm_src = Image.open(os.path.join(pl1012_dir, "749052303.dds")).convert("RGBA")

    alb = np.array(alb_src, dtype=np.float32)
    # MGRR pl1012 albedo is dark (~32/255) relying on strong env reflection.
    # Lift steel tones moderately for DL1 lighting while preserving dark grip contrast.
    rgb = np.clip(alb[:, :, :3] * 1.9 + 14.0, 0.0, 235.0)
    # Map original alpha (highlights edge & rivets) into DL1 wn_short_sword_c_2 spec range [55..235]
    a_norm = alb[:, :, 3] / 255.0
    spec_a = np.clip(55.0 + a_norm * 180.0, 55.0, 235.0)

    dif_rgba = np.empty_like(alb, dtype=np.uint8)
    dif_rgba[:, :, :3] = np.round(rgb).astype(np.uint8)
    dif_rgba[:, :, 3] = np.round(spec_a).astype(np.uint8)

    return {
        "mgr_hf_blade_dif": (Image.fromarray(dif_rgba, "RGBA"), FMT_DXT5, False),
        "mgr_hf_blade_nrm": (nrm_src, FMT_DXT5, True),
    }


def prepare_murasama_maps(pl3005_dir: str) -> Dict[str, Tuple[Image.Image, int, bool]]:
    """Build anodized ruby-steel diffuse (+cubemap alpha), DXT5nm normal, colored conductor specular,
    and UV-isolated hamon-edge emissive for HF Murasama (Stage 9 anti-plastic upgrade)."""
    alb_src = Image.open(os.path.join(pl3005_dir, "280460370.dds")).convert("RGBA")
    nrm_src = Image.open(os.path.join(pl3005_dir, "622395935.dds")).convert("RGBA")

    alb = np.array(alb_src, dtype=np.float32)
    r, g, b, a = alb[:, :, 0], alb[:, :, 1], alb[:, :, 2], alb[:, :, 3]
    a_norm = a / 255.0

    # Raw crimson chromaticity on MGRR pl3005 512x512 atlas
    raw_red = np.clip((r - np.maximum(g, b) - 20.0) / 85.0, 0.0, 1.0)

    # Exact UV island masks verified against pl3005 3D triangles (y_carrier > 0.194m):
    #   - Curved blade side island: y in [212..328], excluding red handle-trigger island x in [150..264], y in [290..344]
    #   - Straight mune spine strip: y in [342..368], x in [40..506]
    #   - Excludes square habaki collar (x>=460, y>=410) & handle trigger -> ZERO nighttime plastic leak!
    side_box = np.zeros(r.shape, dtype=bool)
    side_box[212:329, :502] = True
    side_box[290:345, 150:265] = False
    side_box[284:345, 315:375] = False
    spine_box = np.zeros(r.shape, dtype=bool)
    spine_box[342:369, 40:507] = True

    true_blade = (raw_red > 0.08) & (side_box | spine_box)
    red_fitting = (raw_red > 0.12) & (~true_blade)

    # Compute per-column cross-blade coordinate edge_t in [0..1]:
    #   0.0 = mune spine / shinogi-ji back edge (-Z), 0.48 = shinogi ridge, 1.0 = razor cutting edge ha (+Z)
    edge_t = np.zeros(r.shape, dtype=np.float32)
    for x in range(r.shape[1]):
        ys = np.where(true_blade[:, x] & side_box[:, x])[0]
        if ys.size >= 3:
            y_edge = float(ys.min())
            y_flat = float(ys.max())
            span = max(4.0, y_flat - y_edge)
            col_rows = np.arange(r.shape[0], dtype=np.float32)
            col_t = np.clip((y_flat - col_rows) / span, 0.0, 1.0)
            mask_col = true_blade[:, x] & side_box[:, x]
            edge_t[mask_col, x] = col_t[mask_col]

    # Combine MGRR authentic wavy hamon intensity with geometric yakiba/shinogi bevel profile
    hamon_wave = np.clip((r - 92.0) / 108.0, 0.0, 1.0)
    yakiba = np.clip((edge_t - 0.40) / 0.60, 0.0, 1.0) * (0.42 + 0.58 * hamon_wave)
    razor_rim = np.clip((edge_t - 0.72) / 0.28, 0.0, 1.0) * (0.55 + 0.45 * hamon_wave)
    shinogi_ridge = np.exp(-((edge_t - 0.48) / 0.11) ** 2).astype(np.float32) * true_blade

    # 1. Diffuse (RGB = deep blood-steel conductor base + vivid crimson hamon; A = env cubemap reflection mask)
    dif_r = np.clip(r * 1.08 + 4.0, 0.0, 245.0)
    dif_g = np.clip(g * 1.08 + 4.0, 0.0, 245.0)
    dif_b = np.clip(b * 1.08 + 4.0, 0.0, 245.0)

    # Darken anodized red handle-trigger & habaki fittings so they look like dark crimson-bronze metal
    dif_r = np.where(red_fitting, np.clip(r * 0.56 + 6.0, 0.0, 130.0), dif_r)
    dif_g = np.where(red_fitting, np.clip(g * 0.42 + 3.0, 0.0, 40.0), dif_g)
    dif_b = np.where(red_fitting, np.clip(b * 0.42 + 3.0, 0.0, 40.0), dif_b)

    # Blade: deep tempered blood-steel on shinogi-ji flat (~38..72) + rich ruby crimson on yakiba/ha (~115..178)
    blade_dif_r = 38.0 + 34.0 * hamon_wave + 82.0 * yakiba + 24.0 * razor_rim
    blade_dif_g = 3.0 + 4.0 * hamon_wave + 7.0 * yakiba + 4.0 * razor_rim
    blade_dif_b = 4.0 + 4.0 * hamon_wave + 6.0 * yakiba + 3.0 * razor_rim
    dif_r = np.where(true_blade, blade_dif_r, dif_r)
    dif_g = np.where(true_blade, blade_dif_g, dif_g)
    dif_b = np.where(true_blade, blade_dif_b, dif_b)

    # Environment cubemap reflection mask in dif.A (matches vanilla wn_sword_scifi_dif mean A ~150):
    #   - Matte tsuka cord wrap (upper-right UV block): low env reflection (~42..68)
    #   - Tsuba / habaki / metal fittings: crisp steel reflection (~110..210)
    #   - Polished crimson blade: strong chrome-ruby sky reflection (~182..242)
    cord_box = np.zeros(r.shape, dtype=bool)
    cord_box[:210, 285:] = True
    is_cord = cord_box & (a < 32.0) & (~red_fitting)
    dif_a = np.clip(105.0 + a_norm * 115.0, 40.0, 220.0)
    dif_a = np.where(is_cord, np.clip(38.0 + a_norm * 60.0, 34.0, 72.0), dif_a)
    dif_a = np.where(red_fitting, 168.0, dif_a)
    blade_dif_a = np.clip(182.0 + 32.0 * yakiba + 22.0 * shinogi_ridge + 12.0 * a_norm, 178.0, 242.0)
    dif_a = np.where(true_blade, blade_dif_a, dif_a)

    dif = np.empty_like(alb, dtype=np.uint8)
    dif[:, :, 0] = np.round(np.clip(dif_r, 0.0, 255.0)).astype(np.uint8)
    dif[:, :, 1] = np.round(np.clip(dif_g, 0.0, 255.0)).astype(np.uint8)
    dif[:, :, 2] = np.round(np.clip(dif_b, 0.0, 255.0)).astype(np.uint8)
    dif[:, :, 3] = np.round(np.clip(dif_a, 0.0, 255.0)).astype(np.uint8)

    # 2. Specular (RGB = colored metallic conductor F0, A = mirror glossiness)
    base_spec = np.clip(54.0 + a_norm * 172.0, 44.0, 228.0)
    base_spec = np.where(is_cord, np.clip(38.0 + a_norm * 45.0, 34.0, 68.0), base_spec)
    spc_r = np.where(red_fitting, 165.0, base_spec)
    spc_g = np.where(red_fitting, 58.0, base_spec)
    spc_b = np.where(red_fitting, 56.0, base_spec)
    gloss = np.clip(95.0 + a_norm * 125.0, 78.0, 225.0)
    gloss = np.where(is_cord, 82.0, gloss)
    gloss = np.where(red_fitting, 204.0, gloss)

    # Blade: saturated crimson-rose conductor specular + mirror-sharp steel gloss (218..244)
    # Prevents noon skylight from washing the flat face into grey-salmon PVC plastic!
    spc_r = np.where(true_blade, 198.0 + 34.0 * yakiba + 16.0 * shinogi_ridge, spc_r)
    spc_g = np.where(true_blade, 40.0 + 26.0 * yakiba + 18.0 * razor_rim, spc_g)
    spc_b = np.where(true_blade, 44.0 + 26.0 * yakiba + 16.0 * razor_rim, spc_b)
    gloss = np.where(true_blade, 218.0 + 16.0 * yakiba + 10.0 * shinogi_ridge, gloss)

    spc = np.empty_like(alb, dtype=np.uint8)
    spc[:, :, 0] = np.round(np.clip(spc_r, 0.0, 255.0)).astype(np.uint8)
    spc[:, :, 1] = np.round(np.clip(spc_g, 0.0, 255.0)).astype(np.uint8)
    spc[:, :, 2] = np.round(np.clip(spc_b, 0.0, 255.0)).astype(np.uint8)
    spc[:, :, 3] = np.round(np.clip(gloss, 0.0, 255.0)).astype(np.uint8)

    # 3. Emissive: strictly isolated to true_blade (habaki/trigger/tsuba/handle = 0).
    # Dark smoldering blood-steel spine (~12..26) + crisp glowing ruby hamon/cutting edge (~90..156)
    # -> preserves 3D bevel contrast at night (zero flat orange plastic rod, zero neon blowout)!
    ems = np.zeros_like(alb, dtype=np.uint8)
    ems_r = np.where(
        true_blade,
        12.0 + 14.0 * hamon_wave + 88.0 * (yakiba ** 1.15) + 42.0 * razor_rim,
        0.0,
    )
    ems_g = np.where(true_blade, 14.0 * (razor_rim ** 1.6), 0.0)
    ems_b = np.where(true_blade, 5.0 * (razor_rim ** 1.8), 0.0)
    ems[:, :, 0] = np.round(np.clip(ems_r, 0.0, 255.0)).astype(np.uint8)
    ems[:, :, 1] = np.round(np.clip(ems_g, 0.0, 255.0)).astype(np.uint8)
    ems[:, :, 2] = np.round(np.clip(ems_b, 0.0, 255.0)).astype(np.uint8)
    ems[:, :, 3] = 255

    return {
        "mgr_hf_murasama_dif": (Image.fromarray(dif, "RGBA"), FMT_DXT5, False),
        "mgr_hf_murasama_nrm": (nrm_src, FMT_DXT5, True),
        "mgr_hf_murasama_spc": (Image.fromarray(spc, "RGBA"), FMT_DXT5, False),
        "mgr_hf_murasama_ems": (Image.fromarray(ems, "RGBA"), FMT_DXT5, False),
    }


def build_material_specs() -> List[MaterialSpec]:
    specs: List[MaterialSpec] = []
    # HF Blade -> clone wn_short_sword_c_2 family (2-tex melee metallic, no emission)
    for suf in ("", "_hl", "_blood", "_blood_hl"):
        specs.append(
            MaterialSpec(
                new_name=f"mgr_hf_blade{suf}.mat",
                template_name=f"wn_short_sword_c_2{suf}.mat",
                tex_map={
                    "wn_short_sword_c_2.dds": "mgr_hf_blade_dif.dds",
                    "wn_short_sword_c_nrm.dds": "mgr_hf_blade_nrm.dds",
                },
            )
        )
    # HF Murasama -> clone wn_sword_scifi family (4-tex melee metallic + emissive)
    for suf in ("", "_hl", "_blood", "_blood_hl"):
        specs.append(
            MaterialSpec(
                new_name=f"mgr_hf_murasama{suf}.mat",
                template_name=f"wn_sword_scifi{suf}.mat",
                tex_map={
                    "wn_sword_scifi_ems.dds": "mgr_hf_murasama_ems.dds",
                    "wn_sword_scifi_dif.dds": "mgr_hf_murasama_dif.dds",
                    "wn_sword_scifi_nrm.dds": "mgr_hf_murasama_nrm.dds",
                    "wn_sword_scifi_spc.dds": "mgr_hf_murasama_spc.dds",
                },
            )
        )
    return specs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pl1012-dir", default=DEFAULT_PL1012_DIR)
    ap.add_argument("--pl3005-dir", default=DEFAULT_PL3005_DIR)
    ap.add_argument("--mp-src", default=DEFAULT_MP_PATH)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    parts_dir = os.path.join(args.out_dir, "rpack_parts")
    verify_dir = os.path.join(args.out_dir, "decoded_verify")
    mats_dir = os.path.join(args.out_dir, "materials")
    for d in (parts_dir, verify_dir, mats_dir):
        os.makedirs(d, exist_ok=True)

    all_maps: Dict[str, Tuple[Image.Image, int, bool]] = {}
    all_maps.update(prepare_hf_blade_maps(args.pl1012_dir))
    all_maps.update(prepare_murasama_maps(args.pl3005_dir))

    tex_reports = {}
    for name, (img, fmt, is_dxt5nm) in all_maps.items():
        p20, p21, p22 = encode_image_to_3part(img, fmt=fmt, dxt5nm=is_dxt5nm)
        with open(os.path.join(parts_dir, f"{name}.0x20.bin"), "wb") as f:
            f.write(p20)
        with open(os.path.join(parts_dir, f"{name}.0x21.bin"), "wb") as f:
            f.write(p21)
        with open(os.path.join(parts_dir, f"{name}.0x22.bin"), "wb") as f:
            f.write(p22)

        dec, hdr = decode_3part_to_image(p20, p21, p22)
        dec_arr = np.array(dec, dtype=np.uint8)
        Image.fromarray(dec_arr[:, :, :3], "RGB").save(
            os.path.join(verify_dir, f"{name}_decoded_rgb.png")
        )
        Image.fromarray(dec_arr[:, :, 3], "L").save(
            os.path.join(verify_dir, f"{name}_decoded_alpha.png")
        )

        # Compute PSNR against expected pre-compression target
        ref_arr = np.array(img.convert("RGBA"), dtype=np.uint8)
        if is_dxt5nm:
            from rp6_tex import swizzle_normal_to_dxt5nm
            ref_arr = swizzle_normal_to_dxt5nm(ref_arr)
        mse_rgb = float(np.mean((ref_arr[:, :, :3].astype(np.float32) - dec_arr[:, :, :3].astype(np.float32)) ** 2))
        mse_a = float(np.mean((ref_arr[:, :, 3].astype(np.float32) - dec_arr[:, :, 3].astype(np.float32)) ** 2))
        psnr_rgb = 99.99 if mse_rgb < 1e-6 else round(10.0 * float(np.log10(255.0 ** 2 / mse_rgb)), 2)
        psnr_a = 99.99 if mse_a < 1e-6 else round(10.0 * float(np.log10(255.0 ** 2 / mse_a)), 2)

        tex_reports[name] = {
            "width": hdr.width,
            "height": hdr.height,
            "mip_count": hdr.mip_count,
            "fmt": FMT_NAMES.get(hdr.fmt, hex(hdr.fmt)),
            "dxt5nm": is_dxt5nm,
            "mip_tail_bf": hex(hdr.mip_tail_bf),
            "tail_start": hdr.tail_start,
            "len_0x20": len(p20),
            "len_0x21": len(p21),
            "len_0x22": len(p22),
            "p21_endswith_p22": p21.endswith(p22),
            "decoded_rgba_mean": [round(float(dec_arr[:, :, c].mean()), 1) for c in range(4)],
            "decoded_rgba_min": [int(dec_arr[:, :, c].min()) for c in range(4)],
            "decoded_rgba_max": [int(dec_arr[:, :, c].max()) for c in range(4)],
            "psnr_rgb_db": psnr_rgb,
            "psnr_alpha_db": psnr_a,
        }
        print(
            f"[TEX] {name}: {hdr.width}x{hdr.height} {FMT_NAMES[hdr.fmt]} "
            f"{'(DXT5nm) ' if is_dxt5nm else ''}mips={hdr.mip_count} "
            f"parts=({len(p20)},{len(p21)},{len(p22)}) "
            f"PSNR=({psnr_rgb}/{psnr_a} dB) mean={tex_reports[name]['decoded_rgba_mean']}"
        )

    # Patch optimized_dx11.mp prototype & verify binary-search lookup
    specs = build_material_specs()
    mp_out = os.path.join(mats_dir, "optimized_dx11.mp")
    abdm = AbdmFile(args.mp_src)
    patch_info = abdm.write_patched(mp_out, specs)

    # Re-open patched mp and verify every added material + vanilla anchor
    verify_mp = AbdmFile(mp_out)
    # Check strict ascending sort order
    str_hashes = [e[0] for e in verify_mp.string_entries]
    mat_hashes = [e[0] for e in verify_mp.material_entries]
    assert str_hashes == sorted(str_hashes), "strings table not sorted!"
    assert mat_hashes == sorted(mat_hashes), "materials table not sorted!"

    mat_verifications = {}
    for check_name in ["wn_short_sword_c.mat", "wn_sword_scifi.mat"] + [s.new_name for s in specs]:
        mat_verifications[check_name] = verify_mp.inspect_material(check_name)
    print(
        f"[MP] Patched {mp_out}: {patch_info['orig_size']} -> {patch_info['new_size']} B "
        f"(+{len(patch_info['added_materials'])} mats, +{len(patch_info['added_strings'])} strings, sorted OK)"
    )

    # Emit reference text .mat files
    ref_mats = {
        "mgr_hf_blade.mat": format_reference_mat_script(
            "mgr_hf_blade.mat",
            "wn_short_sword_c_2.mat",
            {"s_clr": "mgr_hf_blade_dif.dds", "s_nrm": "mgr_hf_blade_nrm.dds"},
        ),
        "mgr_hf_murasama.mat": format_reference_mat_script(
            "mgr_hf_murasama.mat",
            "wn_sword_scifi.mat",
            {
                "s_ems": "mgr_hf_murasama_ems.dds",
                "s_clr": "mgr_hf_murasama_dif.dds",
                "s_nrm": "mgr_hf_murasama_nrm.dds",
                "s_spc": "mgr_hf_murasama_spc.dds",
            },
        ),
    }
    for fn, content in ref_mats.items():
        with open(os.path.join(mats_dir, fn), "w", encoding="utf-8") as f:
            f.write(content)

    report = {
        "textures": tex_reports,
        "abdm_patch": patch_info,
        "abdm_verified_materials": mat_verifications,
    }
    report_path = os.path.join(args.out_dir, "verification_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"[DONE] Report saved to {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
