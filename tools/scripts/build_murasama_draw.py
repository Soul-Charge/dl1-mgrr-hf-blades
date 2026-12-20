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
DRAW = "m_fpp_mgrmura_draw"
STAND = "m_fpp_baseball_stand"
SWING = "m_fpp_baseball_dwattacks"


def parts(pack, name):
    index = pack.find_logical(name)
    if index is None:
        raise ValueError("Missing " + name)
    return [pack.read_part(i) for i in pack.logical_part_indices(index)]


def make_saya(carrier):
    # Cross-sections in blade coordinates. Hollow mouth, chamfered rails,
    # raised throat, two retention bands and a sealed tapered shoe.
    vertices, uv, indices = [], [], []
    stations = [.168, .19, .25, .37, .485, .60, .70, .79, .87, .97, 1.04, 1.11, 1.134]
    centres = [.011, .011, .012, .014, .014, .010, .005, -.004, -.012, -.025, -.037, -.049, -.053]
    profile = [(1, .72), (.65, 1), (-.65, 1), (-1, .72),
               (-1, -.72), (-.65, -1), (.65, -1), (1, -.72)]

    def ring(y, x, z):
        c = np.interp(y, stations, centres)
        return [(a*x, y, c+b*z) for a, b in profile]

    def skin(rows, accent=False):
        for (y, x, z), (yy, xx, zz) in zip(rows, rows[1:]):
            p, q = ring(y, x, z), ring(yy, xx, zz)
            for i in range(8):
                j = (i+1) % 8
                k = len(vertices)
                vertices.extend((p[i], q[i], q[j], p[j]))
                indices.extend((k, k+1, k+2, k, k+2, k+3))
                # Sample small patches from installed Murasama grip, hardware and red edge.
                u, v = (.53, .491) if accent else ((.787, .34) if i % 2 == 0 else (.62, .25))
                uv.extend(((u,v), (u+.01,v), (u+.01,v+.006), (u,v+.006)))

    outer = [(y, .012 if y < .25 else .010, .030 if y < 1.11 else .026) for y in stations]
    inner = [(y, x-.003, z-.003) for y,x,z in outer]
    skin(outer)
    skin(inner[::-1])
    skin([inner[0], outer[0]])
    skin([outer[-1], (1.135,.0001,.0001)])
    for pos, width in [(.168,.031), (.23,.009), (.31,.013), (.485,.012), (1.11,.024)]:
        x, z = (.015 if pos < .25 else .013), (.034 if pos < 1.11 else .029)
        skin([(pos,x-.004,z-.005), (pos+.002,x,z),
              (pos+width-.002,x,z), (pos+width,x-.004,z-.005)])
        skin([(pos+.003,x+.0004,z+.0004), (pos+.005,x+.0004,z+.0004)], True)

    p = np.array(vertices)
    tex = np.array(uv)
    idx = np.array(indices, dtype='<u2')
    n, t, b, _, _ = bm.sanitize_normals_and_tangents(p, np.zeros_like(p), idx, tex)
    vb = bm.tr.build_vertex_stream(p, n, tex, t, b, weights_mode="carrier")
    check = bm.validate_dlvertex32_slice(vb, len(p))
    assert all(check[k] for k in ("pos_finite", "uv_finite", "nrm_unit_ok", "tan_unit_ok", "nt_orthogonal_ok"))
    p0, p1, p2, old_v, old_i = carrier
    blade = bm.validate_dlvertex32_slice(old_v, len(old_v)//32)["pos"]
    blade = blade[blade[:,1] >= stations[0]]
    assert blade[:,1].max() < stations[-1]
    assert np.all(np.abs(blade[:,0]) < np.interp(blade[:,1], stations, [row[1] for row in inner]))
    assert np.all(np.abs(blade[:,2]-np.interp(blade[:,1], stations, centres)) <
                  np.interp(blade[:,1], stations, [row[2] for row in inner]))
    img = bm.msh_io.parse_part(bm.msh_io.PART_MESH, p0)
    decl = bm.hq.parse_vdecls(p0, img)
    group, = bm.hq.parse_submeshes(p0, img, decl, len(old_v), len(old_i))
    assert group["stride"] == 32 and group["surf_cnt"] == 2
    buf = bytearray(p0)
    low, high = p.min(0), p.max(0)
    struct.pack_into("<6f", buf, group["node_off"]+0x60, *((high+low)/2), *((high-low)/2))
    struct.pack_into("<I", buf, group["rg_off"]+0x28, len(p))
    struct.pack_into("<2I", buf, group["icnt_off"], idx.size, idx.size)
    bm.hq.patch_unique_name(buf, img, SAYA+".msh")
    mesh = [bytes(buf), p1, p2, vb, idx.tobytes()*2]
    for i, part in enumerate(mesh):
        assert bm.msh_io.parse_part(i, part, 32).to_bytes() == part
    print("Scabbard:", len(p), "vertices,", len(blade), "blade vertices checked")
    return mesh


def edit_tracks(blobs):
    script = anim.parse_animscript(*blobs)
    assert list(anim.serialize_animscript(script)) == blobs
    count = 0
    for track in script.tracks:
        if not track.name.startswith(("fpp_mgrmura_melee_attack_ch_lr_", "fpp_mgrmura_melee_attack_ch_rl_")):
            continue
        f = list(track.fields)
        if track.name.endswith("_begin"):
            # Use the same guard for entry and hold. The native gate and
            # charge FX remain delayed until the 150 ms windup completes.
            track.anm_name = HOLD
            f[5:9] = [.15, 30., 0., 4.5]
            track.events = b""
            f[12] = 0
        elif track.name.endswith("_loop"):
            track.anm_name = HOLD
            f[5:9] = [.10, 30., 0., 10.]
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
            hold = poses.build_low_iaido_idle_anm2(parts(pack, STAND)[0])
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
