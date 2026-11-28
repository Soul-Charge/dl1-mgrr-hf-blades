# -*- coding: utf-8 -*-
"""
export_pl1012.py -- Export the MGRR pl1012 blade mesh (object "0-ha-0") to
OBJ / JSON / FBX so it can be rebuilt into a DL1 ".msh" later.

Only "0-ha-0" is exported.  The shell overlay "0-_shl000-0" is deliberately
NOT exported (see tasks/mgr-model-extraction/README.md: it is a 1 mm thick,
16x16 pure-white / alpha=0 placeholder cover that is invisible in-game).

The MGR importer is the stock MGR2Blender2MGR addon; nothing in this script
decodes a game file format by hand.

Usage (PowerShell, note Start-Process + redirect -- piped capture is EPERM
under the DSH sandbox):

    $env:BLENDER_USER_SCRIPTS = '<WORK_DIR>/temp/20261123-blender'
    $out = '<WORK_DIR>/temp/20261123-logs/export-pl1012.out'
    $err = '<WORK_DIR>/temp/20261123-logs/export-pl1012.err'
    $args = @('--background','--factory-startup','--python',
        '<REPO_ROOT>/tools/model/export_pl1012.py','--',
        '--dat','<WORK_DIR>/temp/20261123-pl1012-src/pl1012.dat',
        '--out','<WORK_DIR>/temp/20261123-pl1012-export',
        '--obj','0-ha-0')
    $p = Start-Process -FilePath 'D:/Blender453LTSC/blender.exe' -ArgumentList $args -NoNewWindow -Wait -PassThru -RedirectStandardOutput $out -RedirectStandardError $err
    Get-Content $out

The "--dat" path must sit next to the matching ".dtt"; the importer writes its
unpack tree ("nier2blender_extracted/") next to the source file, so a copy
under "temp/" keeps the pristine "extract/" tree clean.
"""

import bpy
import bmesh
import math
import os
import sys
import json
import time
import addon_utils

LOG_PREFIX = "[EXP]"


def log(*args):
    print(LOG_PREFIX, *args)
    sys.stdout.flush()


def parse_args():
    """Parse the argv that follows the blender "--" separator."""
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []

    opts = {"dat": None, "out": None, "obj": "0-ha-0"}
    i = 0
    while i < len(argv):
        token = argv[i]
        if not token.startswith("--"):
            i += 1
            continue
        body = token[2:]
        if "=" in body:
            key, value = body.split("=", 1)
            opts[key] = value
            i += 1
            continue
        if i + 1 < len(argv) and not argv[i + 1].startswith("--"):
            opts[body] = argv[i + 1]
            i += 2
        else:
            opts[body] = "1"
            i += 1
    return opts


def filter_kwargs(op, desired):
    """Keep only kwargs the operator actually supports (Blender API drift)."""
    try:
        props = set(op.get_rna_type().properties.keys())
    except Exception:
        return dict(desired)
    dropped = sorted(set(desired.keys()) - props)
    if dropped:
        log("operator kwargs dropped (unsupported):", dropped)
    return {k: v for k, v in desired.items() if k in props}


def r6(value):
    return round(float(value), 6)


def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for block in (bpy.data.meshes, bpy.data.armatures, bpy.data.materials,
                  bpy.data.images, bpy.data.textures):
        for item in list(block):
            if item.users == 0:
                try:
                    block.remove(item)
                except Exception:
                    pass


def enable_addon(module_name):
    """Enable an addon the way the plugin expects.

    default_set=True is REQUIRED: the plugin's utils/util.py::getPreferences()
    does bpy.context.preferences.addons["MGR2Blender2MGR"].preferences, and
    addon_utils.enable() only creates that preferences entry when
    default_set=True (it calls _addon_ensure()).  With default_set=False the
    import dies with KeyError inside construct_armature().
    """
    try:
        addon_utils.enable(module_name, default_set=True, persistent=False)
        log("addon enabled:", module_name)
    except Exception as exc:
        log("FAILED to enable addon", module_name, repr(exc))
        return False
    addons = bpy.context.preferences.addons
    if addons.get(module_name) is None:
        log("preferences entry missing after enable, creating it")
        addons.new().module = module_name
    log("preferences addons:", sorted(a.module for a in addons))
    if addons.get(module_name) is None:
        return False
    return True


def import_dat(dat_path):
    log("importing", dat_path)
    result = bpy.ops.import_scene.dat_data(filepath=dat_path, reset_blend=False)
    log("import result:", result)
    log("scene objects:", sorted(o.name for o in bpy.data.objects))


def mesh_stats(obj):
    mesh = obj.data
    tris = 0
    ngons = 0
    for poly in mesh.polygons:
        n = poly.loop_total
        if n == 3:
            tris += 1
        else:
            ngons += 1
    return {
        "verts": len(mesh.vertices),
        "edges": len(mesh.edges),
        "polys": len(mesh.polygons),
        "tris": tris,
        "ngons": ngons,
        "uv_layers": [lay.name for lay in mesh.uv_layers],
        "materials": [m.name if m else None for m in mesh.materials],
        "has_shape_keys": bool(mesh.shape_keys),
        "modifiers": [(m.type, m.name) for m in obj.modifiers],
    }


def triangulate_if_needed(obj):
    """Make the mesh triangle-only in place (no-op when already triangles)."""
    mesh = obj.data
    before = len(mesh.polygons)
    if all(poly.loop_total == 3 for poly in mesh.polygons):
        log("mesh already triangle-only, skipping triangulation")
        return before, 0
    bm = bmesh.new()
    bm.from_mesh(mesh)
    result = bmesh.ops.triangulate(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    after = len(mesh.polygons)
    log("triangulated: faces", before, "->", after, "result:", result)
    return before, after - before


def collect_geometry(obj):
    mesh = obj.data
    mesh.calc_loop_triangles()

    vertices = [[r6(v.co.x), r6(v.co.y), r6(v.co.z)] for v in mesh.vertices]

    normals = []
    try:
        vnormals = mesh.vertex_normals
        for i in range(len(mesh.vertices)):
            n = vnormals[i].vector
            normals.append([r6(n.x), r6(n.y), r6(n.z)])
        log("per-vertex normals from mesh.vertex_normals:", len(normals))
    except Exception as exc:
        log("mesh.vertex_normals unavailable, falling back to bmesh: " + repr(exc))
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.normal_update()
        for v in bm.verts:
            n = v.normal
            normals.append([r6(n.x), r6(n.y), r6(n.z)])
        bm.free()

    triangles = []
    corner_loop = []
    for lt in mesh.loop_triangles:
        triangles.append([int(lt.vertices[0]), int(lt.vertices[1]),
                          int(lt.vertices[2])])
        corner_loop.append([int(lt.loops[0]), int(lt.loops[1]), int(lt.loops[2])])

    corner_normals = None
    try:
        cn = mesh.corner_normals
        corner_normals = []
        for li in range(len(mesh.loops)):
            n = cn[li].vector
            corner_normals.append([r6(n.x), r6(n.y), r6(n.z)])
        log("per-corner normals from mesh.corner_normals:", len(corner_normals))
    except Exception as exc:
        log("mesh.corner_normals unavailable: " + repr(exc))

    if corner_normals is None:
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.normal_update()
        bm.loops.ensure_lookup_table()
        corner_normals = []
        for loop in bm.loops:
            n = loop.normal
            corner_normals.append([r6(n.x), r6(n.y), r6(n.z)])
        bm.free()

    uv_per_layer = {}
    uv_bounds = {}
    for lay in mesh.uv_layers:
        vals = []
        umin = vmin = 1e30
        umax = vmax = -1e30
        for li in range(len(mesh.loops)):
            uv = lay.data[li].uv
            u = r6(uv[0])
            v = r6(uv[1])
            vals.append([u, v])
            umin = min(umin, u)
            umax = max(umax, u)
            vmin = min(vmin, v)
            vmax = max(vmax, v)
        uv_per_layer[lay.name] = vals
        uv_bounds[lay.name] = {"u_min": umin, "u_max": umax,
                               "v_min": vmin, "v_max": vmax,
                               "active": bool(lay.active)}
        log("uv layer", lay.name, "loops", len(vals),
            "range u[", umin, umax, "] v[", vmin, vmax, "]")

    active_layer = mesh.uv_layers.active.name if mesh.uv_layers else None
    uvs = uv_per_layer.get(active_layer, [])

    corner_uv_indices = []
    if uvs:
        for tri in range(len(triangles)):
            corner_uv_indices.append([corner_loop[tri][0],
                                      corner_loop[tri][1],
                                      corner_loop[tri][2]])

    if vertices:
        xs = [v[0] for v in vertices]
        ys = [v[1] for v in vertices]
        zs = [v[2] for v in vertices]
        bbox_min = [min(xs), min(ys), min(zs)]
        bbox_max = [max(xs), max(ys), max(zs)]
    else:
        bbox_min = [0.0, 0.0, 0.0]
        bbox_max = [0.0, 0.0, 0.0]
    bbox_size = [round(bbox_max[i] - bbox_min[i], 6) for i in range(3)]

    return {
        "vertices": vertices,
        "normals": normals,
        "uvs": uvs,
        "triangles": triangles,
        "corner_normals": corner_normals,
        "corner_uv_indices": corner_uv_indices,
        "uv_per_layer": uv_per_layer,
        "uv_bounds": uv_bounds,
        "active_uv_layer": active_layer,
        "bbox_min": bbox_min,
        "bbox_max": bbox_max,
        "bbox_size": bbox_size,
    }


def collect_vertex_groups(obj):
    # NOTE: bpy.types.VertexGroup has no __len__ in Blender 4.x, so the
    # membership count is derived from the per-vertex weight table.
    weights = {vg.index: [] for vg in obj.vertex_groups}
    for vi, vert in enumerate(obj.data.vertices):
        for g in vert.groups:
            if g.group in weights:
                weights[g.group].append([vi, r6(g.weight)])
    groups = []
    for vg in obj.vertex_groups:
        w = weights.get(vg.index, [])
        groups.append({
            "index": vg.index,
            "name": vg.name,
            "vertex_count": len(w),
            "max_weight": max((x[1] for x in w), default=0.0),
            "weights": w,
        })
    return groups


def transform_points(points, mw):
    """Apply a 4x4 matrix to a list of 3-tuples."""
    out = []
    for p in points:
        x, y, z = p
        out.append([r6(mw[0][0] * x + mw[0][1] * y + mw[0][2] * z + mw[0][3]),
                    r6(mw[1][0] * x + mw[1][1] * y + mw[1][2] * z + mw[1][3]),
                    r6(mw[2][0] * x + mw[2][1] * y + mw[2][2] * z + mw[2][3])])
    return out


def transform_normals(normals, mw):
    """Rotate normals by the matrix' 3x3 part (no translation)."""
    rot = [[mw[i][j] for j in range(3)] for i in range(3)]
    out = []
    for n in normals:
        x, y, z = n
        nx = rot[0][0] * x + rot[0][1] * y + rot[0][2] * z
        ny = rot[1][0] * x + rot[1][1] * y + rot[1][2] * z
        nz = rot[2][0] * x + rot[2][1] * y + rot[2][2] * z
        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
        if ln > 0.0:
            nx, ny, nz = nx / ln, ny / ln, nz / ln
        out.append([r6(nx), r6(ny), r6(nz)])
    return out


def bbox_of(points):
    if not points:
        return [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    lo = [r6(min(xs)), r6(min(ys)), r6(min(zs))]
    hi = [r6(max(xs)), r6(max(ys)), r6(max(zs))]
    return lo, hi, [r6(hi[i] - lo[i]) for i in range(3)]


def collect_transform(obj):
    """Local mesh coords vs. world placement (the importer may add a transform)."""
    mw = obj.matrix_world
    rows = [[r6(mw[i][j]) for j in range(4)] for i in range(4)]
    loc = [r6(v) for v in obj.location]
    rot = [r6(v) for v in obj.rotation_euler]
    scl = [r6(v) for v in obj.scale]
    # world-space bbox of the mesh vertices
    coords = [mw @ v.co for v in obj.data.vertices]
    if coords:
        xs = [c.x for c in coords]
        ys = [c.y for c in coords]
        zs = [c.z for c in coords]
        wmin = [r6(min(xs)), r6(min(ys)), r6(min(zs))]
        wmax = [r6(max(xs)), r6(max(ys)), r6(max(zs))]
        wsize = [r6(wmax[i] - wmin[i]) for i in range(3)]
    else:
        wmin = wmax = wsize = [0.0, 0.0, 0.0]
    return {
        "location": loc,
        "rotation_euler_rad": rot,
        "rotation_euler_deg": [r6(math.degrees(a)) for a in obj.rotation_euler],
        "scale": scl,
        "matrix_world": rows,
        "world_bbox_min": wmin,
        "world_bbox_max": wmax,
        "world_bbox_size": wsize,
        "note": ("vertices/normals/uvs/triangles below are MESH-LOCAL "
                 "(object space). matrix_world is what the MGR importer "
                 "applied; world_bbox_* shows the same mesh in world space."),
    }


def collect_armature(obj):
    info = {"objects": [], "parent": None, "modifiers": []}
    for other in bpy.data.objects:
        if other.type == "ARMATURE":
            bones = [b.name for b in other.data.bones]
            info["objects"].append({"name": other.name,
                                    "bone_count": len(bones),
                                    "bones": bones})
    if obj.parent is not None:
        info["parent"] = obj.parent.name
    for mod in obj.modifiers:
        if mod.type == "ARMATURE":
            entry = {"name": mod.name, "object": None,
                     "use_vertex_groups": bool(mod.use_vertex_groups)}
            if mod.object is not None:
                entry["object"] = mod.object.name
            info["modifiers"].append(entry)
    return info


def write_json(path, payload):
    def default(obj):
        # bpy.app.build_hash is bytes in Blender 4.x
        if isinstance(obj, (bytes, bytearray)):
            return obj.decode("utf-8", "replace")
        return str(obj)

    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1, default=default)
        fh.write("\n")


def export_obj(obj, path):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    desired = {
        "filepath": path,
        "export_selected_objects": True,
        "export_uv": True,
        "export_normals": True,
        "export_colors": False,
        "export_materials": True,
        "export_object_groups": False,
        "export_material_groups": False,
        "export_triangulated_mesh": True,
        "apply_modifiers": False,
        "global_scale": 1.0,
        "forward_axis": "Y",
        "up_axis": "Z",
        "path_mode": "AUTO",
    }
    kwargs = filter_kwargs(bpy.ops.wm.obj_export, desired)
    log("obj_export kwargs:", sorted(kwargs.keys()))
    result = bpy.ops.wm.obj_export(**kwargs)
    log("obj_export result:", result)
    return result


def export_fbx(obj, path):
    enable_addon("io_scene_fbx")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    desired = {
        "filepath": path,
        "use_selection": True,
        "object_types": {"MESH"},
        "use_mesh_modifiers": False,
        "mesh_smooth_type": "FACE",
        "use_tspace": True,
        "use_custom_props": False,
        "add_leaf_bones": False,
        "primary_bone_axis": "Y",
        "secondary_bone_axis": "X",
        "global_scale": 1.0,
        "apply_unit_scale": True,
        "bake_space_transform": True,
        "axis_forward": "Y",
        "axis_up": "Z",
        "path_mode": "AUTO",
        "embed_textures": False,
        "batch_mode": "OFF",
        "ascii_format": False,
    }
    kwargs = filter_kwargs(bpy.ops.export_scene.fbx, desired)
    log("fbx_export kwargs:", sorted(kwargs.keys()))
    result = bpy.ops.export_scene.fbx(**kwargs)
    log("fbx_export result:", result)
    return result


def file_size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def main():
    t0 = time.time()
    opts = parse_args()
    dat_path = opts.get("dat")
    out_dir = opts.get("out")
    obj_name = opts.get("obj") or "0-ha-0"
    if not dat_path or not out_dir:
        log("FATAL: --dat and --out are required")
        sys.exit(2)
    os.makedirs(out_dir, exist_ok=True)

    log("blender", bpy.app.version_string, "| build", bpy.app.build_hash)
    log("dat  =", dat_path)
    log("out  =", out_dir)
    log("obj  =", obj_name)

    clear_scene()
    if not enable_addon("MGR2Blender2MGR"):
        log("FATAL: MGR2Blender2MGR addon could not be enabled")
        sys.exit(3)

    import_dat(dat_path)

    obj = bpy.data.objects.get(obj_name)
    if obj is None or obj.type != "MESH":
        log("FATAL: mesh object %r not found; scene has %r"
            % (obj_name, sorted(o.name for o in bpy.data.objects)))
        sys.exit(4)

    stats = mesh_stats(obj)
    log("pre-triangulation stats:", stats)

    triangulate_if_needed(obj)
    stats_after = mesh_stats(obj)
    log("post-triangulation stats:", stats_after)

    geom = collect_geometry(obj)
    mw = obj.matrix_world
    world_vertices = transform_points(geom["vertices"], mw)
    world_normals = transform_normals(geom["normals"], mw)
    world_corner_normals = transform_normals(geom["corner_normals"], mw)
    wmin, wmax, wsize = bbox_of(world_vertices)
    lmin, lmax, lsize = bbox_of(geom["vertices"])
    log("local bbox :", lmin, lmax, lsize)
    log("world bbox :", wmin, wmax, wsize)

    mats = [m.name if m else None for m in obj.data.materials]
    vgroups = collect_vertex_groups(obj)
    arm = collect_armature(obj)
    transform = collect_transform(obj)
    log("object transform:", transform)

    scene_objects = []
    for o in sorted(bpy.data.objects, key=lambda x: x.name):
        entry = {"name": o.name, "type": o.type}
        if o.type == "MESH":
            entry["verts"] = len(o.data.vertices)
            entry["polys"] = len(o.data.polygons)
            entry["materials"] = [m.name if m else None
                                  for m in o.data.materials]
        scene_objects.append(entry)

    payload = {
        "schema": {
            "note": ("Two index spaces. VERTEX space: 'vertices' (N) and "
                     "'normals' (N) are indexed by vertex. CORNER space: "
                     "'uvs' (M) and 'corner_normals' (M) are indexed by mesh "
                     "loop / triangle corner (M = 3 * triangle_count). "
                     "'triangles' holds VERTEX indices; "
                     "'corner_uv_indices' holds CORNER indices parallel to "
                     "'triangles'."),
            "vertex_space": ["vertices", "normals"],
            "corner_space": ["uvs", "corner_normals"],
            "triangle_space": ["triangles", "corner_uv_indices"],
        },
        "generated_by": "mods/dl1-mgrr-hf-blades/tools/model/export_pl1012.py",
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "blender_version": bpy.app.version_string,
        "blender_build": (bpy.app.build_hash.decode("utf-8", "replace")
                          if isinstance(bpy.app.build_hash, (bytes, bytearray))
                          else bpy.app.build_hash),
        "source_dat": os.path.abspath(dat_path),
        "source_object": obj_name,
        "coordinate_system": {
            "name": "Blender",
            "up_axis": "Z",
            "forward_axis": "+Y",
            "units": "meters",
            "note": ("Blender 坐标，Z-up，单位米。主数组为世界坐标"
                     "（含导入器施加的 object matrix，即 +90°X 旋转），"
                     "OBJ / FBX 与之逐点一致；local_* 字段保留未经变换的"
                     "原始 WMB 顶点数据，object_transform 给出精确变换矩阵。"
                     "导出过程未做任何额外轴变换 / 缩放 / 平移"),
        },
        "vertex_count": len(geom["vertices"]),
        "triangle_count": len(geom["triangles"]),
        "material": mats[0] if mats else None,
        "materials": mats,
        "uv_layers": stats_after["uv_layers"],
        "uv_layer_count": len(stats_after["uv_layers"]),
        "active_uv_layer": geom["active_uv_layer"],
        "uv_bounds": geom["uv_bounds"],
        "vertex_groups": vgroups,
        "vertex_group_count": len(vgroups),
        "armature": arm,
        "bbox": {
            "min": wmin,
            "max": wmax,
            "size": wsize,
            "axes": ["X", "Y", "Z"],
            "space": "world space (Blender, after the importer's object matrix)",
        },
        "local_bbox": {
            "min": lmin,
            "max": lmax,
            "size": lsize,
            "axes": ["X", "Y", "Z"],
            "space": "mesh-local / object space (raw WMB vertex data)",
        },
        "object_transform": transform,
        "scene_objects": scene_objects,
        "mesh_stats_before_triangulation": stats,
        "mesh_stats_after_triangulation": stats_after,
        "vertices": world_vertices,
        "normals": world_normals,
        "uvs": geom["uvs"],
        "triangles": geom["triangles"],
        "corner_normals": world_corner_normals,
        "local_vertices": geom["vertices"],
        "local_normals": geom["normals"],
        "local_corner_normals": geom["corner_normals"],
        "corner_uv_indices": geom["corner_uv_indices"],
        "uv_per_layer": geom["uv_per_layer"],
    }

    json_path = os.path.join(out_dir, "pl1012_ha.json")
    write_json(json_path, payload)
    log("wrote", json_path, file_size(json_path), "bytes")

    obj_path = os.path.join(out_dir, "pl1012_ha.obj")
    export_obj(obj, obj_path)
    log("wrote", obj_path, file_size(obj_path), "bytes")

    fbx_path = os.path.join(out_dir, "pl1012_ha.fbx")
    export_fbx(obj, fbx_path)
    log("wrote", fbx_path, file_size(fbx_path), "bytes")

    summary = {
        "object": obj_name,
        "vertices": len(geom["vertices"]),
        "triangles": len(geom["triangles"]),
        "uv_layers": stats_after["uv_layers"],
        "materials": mats,
        "bbox_min": wmin,
        "bbox_max": wmax,
        "bbox_size": wsize,
        "local_bbox_min": lmin,
        "local_bbox_max": lmax,
        "local_bbox_size": lsize,
        "vertex_groups": [g["name"] for g in vgroups],
        "armature_objects": [a["name"] for a in arm["objects"]],
        "files": {
            "pl1012_ha.obj": file_size(obj_path),
            "pl1012_ha.json": file_size(json_path),
            "pl1012_ha.fbx": file_size(fbx_path),
        },
        "elapsed_sec": round(time.time() - t0, 2),
    }
    summary_path = os.path.join(out_dir, "export_summary.json")
    write_json(summary_path, summary)
    log("SUMMARY " + json.dumps(summary, ensure_ascii=False))
    log("DONE in", summary["elapsed_sec"], "s")


if __name__ == "__main__":
    main()
