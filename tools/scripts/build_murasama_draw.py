"""Stage Murasama draw on installed HF packs. Requires sibling Yamato pose tools at build time only."""
from pathlib import Path
import argparse
import struct
import sys
import numpy as np

TOOLS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOLS / sub) for sub in ("rp6", "msh", "scripts")]
import rpack
import build_murasama as bm
import patch_anims_rpack as anim
sys.path.append(str(TOOLS.parents[1] / "dl1-dmc5-yamato/tools/scripts"))
import build_yamato_anims as poses

SAYA = "mgr_mura_saya"
HOLD = "m_fpp_mgrmura_hold"
READY = "m_fpp_mgrmura_ready"
DRAW = "m_fpp_mgrmura_draw"
STAND = "m_fpp_baseball_stand"
SWING = "m_fpp_baseball_dwattacks"


def parts(pack, name):
    index = pack.find_logical(name)
    if index is None:
        raise ValueError("Missing " + name)
    return [pack.read_part(i) for i in pack.logical_part_indices(index)]


# Default location of the pl1404 export produced by tools/model/export_pl1404.py.
# (Workspace temp; copyright geometry stays local and is never committed.)
DEFAULT_SAYA_JSON = TOOLS.parents[2] / "temp/20261220-saya-rebuild/out/pl1404_meshes.json"


def make_saya(carrier, saya_json=None):
    """Formal Murasama scabbard: MGRR pl1404 saya-0..3 (replaces the v2 octagon tube).

    Geometry conversion, UV/normal/tangent rebuild and the material-name patch
    live in tools/scripts/build_mura_scabbard.py; the full texture/ABDM/rpack
    staging is done by that script.  This wrapper keeps stage() usable on a
    pre-v2 base (mgr_mura_saya absent) and returns the 5 DL1 mesh parts.
    """
    import build_mura_scabbard as bs

    src = str(saya_json or DEFAULT_SAYA_JSON)
    if not Path(src).is_file():
        raise FileNotFoundError(
            "pl1404 export JSON not found: %s (run tools/model/export_pl1404.py)" % src)
    geom = bs.load_scabbard_source(src)
    parts, info = bs.build_mesh_parts(list(carrier), geom)
    vm = bs.verify_mesh(parts, geom)
    if not vm["all_passed"]:
        raise AssertionError([k for k, v in vm["checks"].items() if not v])
    print("Scabbard (pl1404):", info["vertex_count"], "vertices,",
          info["triangle_count"], "triangles;", info["fixed_tangents"], "tangents sanitized")
    return parts



# Left grip solved in the FPP skeleton's local rotations. The palm centre
# is 218 mm along the blade, just behind the mouth. Keep the same grip
# throughout the transition so the sheath never chases the right hand.
LEFT_GRIP = {
    "l_clavicle": (.42344396, .62904320, -.15821755),
    "l_upperarm": (-.16746643, -.06909957, -.19283259),
    "l_forearm": (-.18026514, -.51873425, -.03339034),
    "l_hand": (-.46261120, -.07546011, -.13102243),
    "l_handholder": (.62719791, -.11403016, .59418375, .08417921, .19623179, -.02600663),
}


def grip_pose(source):
    # Same static ANM2 layout checked by the shared stand reader.
    poses._parse_stand_reference(source)
    hashes = struct.unpack_from("<80I", source, 0x20)
    out = bytearray(source)
    for name, values in LEFT_GRIP.items():
        idx = hashes.index(poses._bone_hash41(name))
        struct.pack_into(f"<{len(values)}f", out, 0x190 + idx * 36, *values)
    return bytes(out)


def edit_tracks(blobs):
    script = anim.parse_animscript(*blobs)
    assert list(anim.serialize_animscript(script)) == blobs
    count = 0
    for track in script.tracks:
        if not track.name.startswith(("fpp_mgrmura_melee_attack_ch_lr_", "fpp_mgrmura_melee_attack_ch_rl_")):
            continue
        f = list(track.fields)
        if track.name.endswith("_begin"):
            # Taps also enter ch_*_begin and fade it over the normal swing.
            # Keep the standing grip for the 150 ms decision window so the
            # blade cannot start moving toward the left hip before a tap.
            # The sustained loop owns the guard pose and charge FX.
            track.anm_name = READY
            f[5:9] = [.15, 30., 0., 4.5]
            track.events = b""
            f[12] = 0
        elif track.name.endswith("_loop"):
            track.anm_name = HOLD
            # Six frames for the right arm to settle, before parking at 8.
            f[5:9] = [.20, 30., 0., 10.]
        elif track.name.endswith("_empty"):
            track.anm_name = DRAW
        else:
            continue
        track.fields = tuple(f)
        count += 1
    assert count == 6
    result = list(anim.serialize_animscript(script))
    assert list(anim.serialize_animscript(anim.parse_animscript(*result))) == result
    return result


def stage(src, out, is_mesh):
    new, replacements = {}, {}
    with rpack.Rpack(str(src)) as pack:
        if is_mesh:
            new[SAYA] = ("mgr_hf_murasama", make_saya(parts(pack, "mgr_hf_murasama")))
        else:
            stand = parts(pack, STAND)[0]
            new[READY] = (STAND, [grip_pose(stand)])
            hold = grip_pose(poses.build_low_iaido_idle_anm2(stand))
            draw = poses.strip_anm2_camera_bones(parts(pack, SWING)[0], poses._parse_stand_reference(hold))
            new[HOLD], new[DRAW] = (STAND, [hold]), (SWING, [draw])
            for table in ("anims_player", "anims_player_man_all"):
                ids = pack.logical_part_indices(pack.find_logical(table))
                replacements.update(zip(ids, edit_tracks(parts(pack, table))))
        additions = []
        for name, (template, blobs) in new.items():
            existing = pack.find_logical(name)
            if existing is None:
                additions.append(rpack.LogicalAddition(name=name, parts=blobs, template_name=template))
            else:
                ids = pack.logical_part_indices(existing)
                assert len(ids) == len(blobs)
                if parts(pack, name) != blobs:
                    replacements.update(zip(ids, blobs))
    target = out / src.name
    if target.exists() or src.resolve() == target.resolve():
        raise FileExistsError(target)
    rpack.write_rpack(str(src), str(target), replacements=replacements, additions=additions,
                      stage_dir=str(out / src.stem))
    with rpack.Rpack(str(src)) as old, rpack.Rpack(str(target)) as check:
        for name, (_, blobs) in new.items():
            assert parts(check, name) == blobs
        for i in range(len(old.logicals)):
            name = old.logical_name(i)
            assert check.logical_name(i) == name
            if name not in new and name not in ("anims_player", "anims_player_man_all"):
                assert old.logicals[i] == check.logicals[i]
        for section in range(len(old.types)):
            before = memoryview(old.section_payload(section))
            after = memoryview(check.section_payload(section))
            for i in old.section_entry_indices(section):
                a, b = old.entries[i], check.entries[i]
                assert b.section_index == section
                original = before[a.data_offset:a.data_offset+a.data_byte_size]
                assert after[b.data_offset:b.data_offset+b.data_byte_size] == replacements.get(i, original), i
            del before, after
        print("Verified", src.name, len(old.entries), "existing parts,", len(additions), "new resources")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("data", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--animations-only", action="store_true")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name in ("common_anims_PC.rpack", "common_meshes_PC.rpack"):
        if not args.animations_only or name.startswith("common_anims"):
            stage(args.data/name, args.out, name.startswith("common_meshes"))
