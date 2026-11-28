#!/usr/bin/env python3
"""Acceptance / verification tool for DL1 *.msh_obj packages.

It answers two questions:

1. Does the container parse the way the official RP6.dll expects it to?
   The header/table fields are printed field by field.

2. Does the _MESH_ logical resource inside carry the expected geometry?
   The five parts are decoded with the compact-mesh reader in
   ../msh/msh_io.py, giving node (bone) count, bone names, material names,
   surfaces, vertex count, index count and triangle count.

Exit code is 0 when every requested expectation holds, 1 otherwise.

Example
-------
    python verify_msh_obj.py MGR_HF_Blade.msh_obj \
        --expect-nodes 7 --expect-vertices 1886 --expect-indices 4662 \
        --expect-triangles 1554 --expect-bone holder
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "msh")))

import msh_obj

try:
    import msh_io
except Exception as exc:                              # pragma: no cover
    msh_io = None
    _MSH_IO_ERROR = exc


TYPE_ROLE = {
    msh_obj.T_MESH: "mesh image",
    msh_obj.T_SKIN: "variant / skin table",
    msh_obj.T_MESH_FIXUPS: "relocation table",
    msh_obj.T_VERTEX_DATA: "vertex stream",
    msh_obj.T_INDEX_DATA: "index stream",
    msh_obj.T_BUILDER_INFORMATION: "builder sidecar",
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def dump_container(data, w):
    rp6 = msh_obj.Rp6lFile.parse(data)
    m = rp6.main
    w("### container header")
    w("  Magic                  = %r" % m.magic)
    w("  Version                = %d" % m.version)
    w("  Flags                  = 0x%08X" % m.flags)
    w("  PhysResCount           = %d" % m.phys_res_count)
    w("  PhysResTypeCount       = %d" % m.phys_res_type_count)
    w("  ResourceNamesCount     = %d" % m.resource_names_count)
    w("  ResourceNamesBlockSize = %d" % m.resource_names_block_size)
    w("  LogResCount            = %d" % m.log_res_count)
    w("  SectorAlignment        = %d" % m.sector_alignment)
    w("  header block ends at   = 0x%X" % (
        msh_obj.MAIN_HEADER_SIZE
        + m.phys_res_type_count * msh_obj.TYPE_HEADER_SIZE
        + m.phys_res_count * msh_obj.ENTRY_HEADER_SIZE
        + m.resource_names_count * msh_obj.LOGICAL_HEADER_SIZE
        + m.resource_names_count * 4
        + m.resource_names_block_size))
    w("")
    w("### ResourceTypeHeader[]")
    for i, t in enumerate(rp6.types):
        w("  [%d] type=0x%02X %-20s Bitfields=0x%08X version=%d entries=%d fileOffset=0x%X size=%d compressed=%d" % (
            i, t.type_id, msh_obj.TYPE_NAMES.get(t.type_id, "?"), t.bitfields,
            t.version, t.entry_count, t.data_file_offset, t.data_byte_size,
            t.compressed_byte_size))
    w("")
    w("### ResourceEntryHeader[]")
    for i, e in enumerate(rp6.entries):
        t = rp6.types[e.section_index]
        w("  [%d] section=%d type=0x%02X flags=0x%04X sectionOffset=%d dataByteSize=%d" % (
            i, e.section_index, t.type_id, e.flags, e.data_offset, e.data_byte_size))
    w("")
    w("### LogicalResourceEntryHeader[]")
    for i, lg in enumerate(rp6.logicals):
        w("  [%d] type=%d (%s) parts=%d nameIndex=%d firstResource=%d name=%r" % (
            i, lg.type_id, msh_obj.TYPE_NAMES.get(lg.type_id, "?"), lg.entry_count,
            lg.first_name_index, lg.first_resource, rp6.name_at(rp6.names_indices[i])))
    w("")
    w("### namesBlock")
    w("  %r" % rp6.names_block)
    return rp6


def describe_mesh(w, part00, part01, part02, part03, part04):
    out = {
        "nodes": 0, "bones": [], "materials": [], "surfaces": [],
        "vertices": 0, "stride": 0, "indices": 0, "triangles": 0,
    }

    if msh_io is not None:
        img = msh_io.MeshImage.parse(part00)
        out["nodes"] = img.header.c("m_NodesCount")
        out["roots"] = img.header.c("m_RootsCount")
        out["surfaces_count"] = img.header.c("m_SurfacesCount")
        out["mesh_name"] = img.name
        out["bones"] = sorted({t for _o, t in img.strings})
        out["materials"] = [t for _o, t in img.material_names]
        if img.surfaces is not None:
            out["surfaces"] = list(img.surfaces.items)
        fix = msh_io.MeshFixups(part02)
        out["fixups_memory_size"] = fix.memory_size
        out["fixups_num_resolves"] = fix.num_resolves
        out["fixups_num_pointer_resolves"] = fix.num_pointer_resolves
        stride = msh_io.infer_vertex_stride(part03, part04)
        out["stride"] = stride
        vd = msh_io.VertexData(part03, stride)
        out["vertices"] = vd.count
        idd = msh_io.IndexData(part04)
        out["indices"] = idd.count
        out["triangles"] = idd.triangle_count
    else:
        out["error"] = "msh_io unavailable: %s" % _MSH_IO_ERROR

    w("")
    w("### _MESH_ content")
    w("  object heap image (part00, type 0x10) : %d bytes" % len(part00))
    w("  variant / skin table (part01, 0x12)   : %d bytes" % len(part01))
    w("  relocation table     (part02, 0x11)   : %d bytes" % len(part02))
    w("  vertex stream        (part03, 0xF0)   : %d bytes" % len(part03))
    w("  index stream         (part04, 0xF1)   : %d bytes" % len(part04))
    if msh_io is not None:
        w("  mesh name            = %r" % out.get("mesh_name"))
        w("  nodes (m_NodesCount) = %d   roots=%s surfaces=%s" % (
            out["nodes"], out.get("roots"), out.get("surfaces_count")))
        w("  bones                = %s" % out["bones"])
        w("  materials (%d)       = %s" % (len(out["materials"]), out["materials"]))
        w("  surface ids          = %s" % out["surfaces"])
        w("  fixups: memorySize=%s numResolves=%s numPointerResolves=%s" % (
            out.get("fixups_memory_size"), out.get("fixups_num_resolves"),
            out.get("fixups_num_pointer_resolves")))
        w("  vertex stride        = %d" % out["stride"])
        w("  vertices             = %d" % out["vertices"])
        w("  indices              = %d" % out["indices"])
        w("  triangles            = %d" % out["triangles"])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Verify a DL1 *.msh_obj package.")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--expect-nodes", type=int)
    ap.add_argument("--expect-vertices", type=int)
    ap.add_argument("--expect-indices", type=int)
    ap.add_argument("--expect-triangles", type=int)
    ap.add_argument("--expect-bone", action="append", default=[])
    ap.add_argument("--expect-material", action="append", default=[])
    ap.add_argument("--expect-part-sha", action="append", default=[],
                    help="part index:sha256 of a part that must match exactly")
    ap.add_argument("--out", default=None, help="write the report here as well")
    args = ap.parse_args(argv)

    failures = []
    report = []

    def emit(text):
        report.append(text)
        sys.stdout.write(text + "\n")

    for path in args.files:
        data = open(path, "rb").read()
        emit("=" * 78)
        emit("FILE %s" % path)
        emit("  size   = %d bytes" % len(data))
        emit("  sha256 = %s" % sha(data))
        emit("")
        rp6 = dump_container(data, emit)
        lrs = rp6.logical_resources()
        emit("")
        emit("### extracted logical resources")
        parts_by_index = {}
        for i, lr in enumerate(lrs):
            emit("  [%d] name=%r type=%d (%s) parts=%d" % (
                i, lr.name, lr.type_id,
                msh_obj.TYPE_NAMES.get(lr.type_id, "?"), len(lr.parts)))
            for p, (payload, tid) in enumerate(zip(lr.parts, lr.part_type_ids)):
                emit("      part[%d] type=0x%02X %-20s len=%d sha256=%s" % (
                    p, tid, TYPE_ROLE.get(tid, "?"), len(payload), sha(payload)))
            if lr.type_id == msh_obj.T_MESH:
                parts_by_index = {t: payload for t, payload in zip(lr.part_type_ids, lr.parts)}
        mesh_parts = []
        for t in (msh_obj.T_MESH, msh_obj.T_SKIN, msh_obj.T_MESH_FIXUPS,
                  msh_obj.T_VERTEX_DATA, msh_obj.T_INDEX_DATA):
            mesh_parts.append(parts_by_index.get(t, b""))
        stats = describe_mesh(emit, *mesh_parts)

        if args.expect_nodes is not None and stats.get("nodes") != args.expect_nodes:
            failures.append("%s: nodes %s != expected %s" % (path, stats.get("nodes"), args.expect_nodes))
        if args.expect_vertices is not None and stats.get("vertices") != args.expect_vertices:
            failures.append("%s: vertices %s != expected %s" % (path, stats.get("vertices"), args.expect_vertices))
        if args.expect_indices is not None and stats.get("indices") != args.expect_indices:
            failures.append("%s: indices %s != expected %s" % (path, stats.get("indices"), args.expect_indices))
        if args.expect_triangles is not None and stats.get("triangles") != args.expect_triangles:
            failures.append("%s: triangles %s != expected %s" % (path, stats.get("triangles"), args.expect_triangles))
        for bone in args.expect_bone:
            if bone not in stats.get("bones", []):
                failures.append("%s: bone %r not found (have %s)" % (path, bone, stats.get("bones")))
        for mat in args.expect_material:
            if mat not in stats.get("materials", []):
                failures.append("%s: material %r not found" % (path, mat))
        for spec in args.expect_part_sha:
            idx, want = spec.split(":", 1)
            idx = int(idx)
            got = sha(lrs[1].parts[idx]) if len(lrs) > 1 and idx < len(lrs[1].parts) else "?"
            if got != want.upper():
                failures.append("%s: part[%d] sha %s != expected %s" % (path, idx, got, want))

    emit("")
    emit("=" * 78)
    if failures:
        emit("RESULT: FAIL (%d problem(s))" % len(failures))
        for x in failures:
            emit("  - %s" % x)
    else:
        emit("RESULT: PASS (all expectations met)")

    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(report) + "\n")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
