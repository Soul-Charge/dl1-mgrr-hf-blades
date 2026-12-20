# -*- coding: utf-8 -*-
# export_pl1404.py -- export MGRR pl1404 (Sam's campaign scabbard set) meshes to JSON
# for DL1. Uses only the stock MGR2Blender2MGR addon (Blender 4.5.3 LTS).
# Objects 0-saya-0..3 are the scabbard; 0-sword_arm-0..2 is Sam's mechanical arm
# and is deliberately NOT used by tools/scripts/build_mura_scabbard.py.
# Usage: blender --background --factory-startup --python export_pl1404.py -- \
#            --dat <...>/pl1404.dat --out <...>/out
# Writes <out>/pl1404_meshes.json (vertices, normals, corner UVs, triangles,
# triangle_material_index, triangle_loops, vertex_groups, matrix_world, bbox).
import bpy, sys, json, os
import addon_utils
def parse():
    argv = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    opts={}
    i=0
    while i < len(argv):
        if argv[i].startswith('--'):
            k=argv[i][2:]; v=argv[i+1] if i+1<len(argv) and not argv[i+1].startswith('--') else '1'
            opts[k]=v; i+=2
        else: i+=1
    return opts
o=parse()
print('[P] clear', flush=True)
for ob in list(bpy.data.objects): bpy.data.objects.remove(ob, do_unlink=True)
addon_utils.enable('MGR2Blender2MGR', default_set=True, persistent=False)
print('[P] importing', o['dat'], flush=True)
bpy.ops.import_scene.dat_data(filepath=o['dat'], reset_blend=False)
out={}
def r6(x): return round(float(x), 6)
payload={'objects':[], 'scene_objects': sorted(ob.name for ob in bpy.data.objects)}
for ob in sorted(bpy.data.objects, key=lambda x: x.name):
    if ob.type != 'MESH': continue
    me=ob.data; me.calc_loop_triangles(); mw=ob.matrix_world
    wv=[mw @ v.co for v in me.vertices]
    try:
        vn=me.vertex_normals; wn=[[r6(vn[i].vector.x), r6(vn[i].vector.y), r6(vn[i].vector.z)] for i in range(len(me.vertices))]
    except Exception: wn=[]
    try:
        cn=me.corner_normals; cnl=[[r6(cn[i].vector.x), r6(cn[i].vector.y), r6(cn[i].vector.z)] for i in range(len(me.loops))]
    except Exception: cnl=[]
    uv=[]
    if me.uv_layers:
        lay=me.uv_layers.active
        uv=[[r6(lay.data[i].uv[0]), r6(lay.data[i].uv[1])] for i in range(len(me.loops))]
    tris=[]; tmat=[]; tloops=[]
    for lt in me.loop_triangles:
        tris.append([int(lt.vertices[0]), int(lt.vertices[1]), int(lt.vertices[2])])
        tmat.append(int(lt.material_index))
        tloops.append([int(lt.loops[0]), int(lt.loops[1]), int(lt.loops[2])])
    vg={}
    for v in me.vertices:
        for g in v.groups:
            nm=ob.vertex_groups[g.group].name
            vg.setdefault(nm, []).append([v.index, r6(g.weight)])
    xs=[p.x for p in wv]; ys=[p.y for p in wv]; zs=[p.z for p in wv]
    rec={'name': ob.name,
         'vertices': [[r6(p.x), r6(p.y), r6(p.z)] for p in wv],
         'local_vertices': [[r6(c) for c in v.co] for v in me.vertices],
         'vertex_normals': wn, 'corner_normals': cnl, 'uvs': uv,
         'triangles': tris, 'triangle_material_index': tmat, 'triangle_loops': tloops,
         'materials': [m.name if m else None for m in me.materials],
         'vertex_groups': vg,
         'matrix_world': [[r6(mw[i][j]) for j in range(4)] for i in range(4)],
         'bbox_min': [r6(min(xs)), r6(min(ys)), r6(min(zs))],
         'bbox_max': [r6(max(xs)), r6(max(ys)), r6(max(zs))],
         'smooth_polys': sum(1 for p in me.polygons if p.use_smooth),
         'poly_count': len(me.polygons)}
    payload['objects'].append(rec)
    print('[P1404]', rec['name'], 'verts', len(rec['vertices']), 'tris', len(tris), 'mats', rec['materials'], flush=True)
json.dump(payload, open(os.path.join(o['out'], 'pl1404_meshes.json'), 'w', encoding='utf-8'), ensure_ascii=False)
print('[P1404] wrote meshes json', flush=True)