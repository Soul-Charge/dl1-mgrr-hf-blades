#!/usr/bin/env python3
"""Build a Dying Light 1 *.msh_obj (RP6L container) from the five RP6 parts
of a compact mesh resource.

The five parts of a DL1 "_MESH_" logical resource always appear in this
order (verified against the game's own common_meshes_PC.rpack):

    part00  type 0x10  _MESH_             object heap image (MeshFileInFile)
    part01  type 0x12  _SKIN_             variant / skin table
    part02  type 0x11  _MESH_FIXUPS_     relocation table for part00
    part03  type 0xF0  _VERTEX_DATA_     vertex stream
    part04  type 0xF1  _INDEX_DATA_      uint16 index stream

Example
-------
    python build_msh_obj.py \
        --mesh-name MGR_HF_Blade \
        --part00 MGR_HF_Blade_part00.bin \
        --part01 MGR_HF_Blade_part01.bin \
        --part02 MGR_HF_Blade_part02.bin \
        --part03 MGR_HF_Blade_part03.bin \
        --part04 MGR_HF_Blade_part04.bin \
        --out-dir <WORK_DIR>/temp/20261123-mshobj
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import msh_obj

#: RP6 type id of each part, in the canonical order used by every shipped
#: .msh_obj and by the game's .rpack files.
PART_TYPES = [
    ("part00", msh_obj.T_MESH),
    ("part01", msh_obj.T_SKIN),
    ("part02", msh_obj.T_MESH_FIXUPS),
    ("part03", msh_obj.T_VERTEX_DATA),
    ("part04", msh_obj.T_INDEX_DATA),
]

#: part file name -> RP6 type name used in the .dep ResVersion() lines.
DEP_TYPE_ORDER = [
    (msh_obj.T_SKIN, "_SKIN_"),
    (msh_obj.T_MESH, "_MESH_"),
    (msh_obj.T_MESH_FIXUPS, "_MESH_FIXUPS_"),
    (msh_obj.T_VERTEX_DATA, "_VERTEX_DATA_"),
    (msh_obj.T_INDEX_DATA, "_INDEX_DATA_"),
    (msh_obj.T_BUILDER_INFORMATION, "_BUILDER_INFORMATION_"),
]


def read_parts(args):
    parts = []
    for name, _type in PART_TYPES:
        path = getattr(args, name)
        with open(path, "rb") as fh:
            parts.append(fh.read())
    return parts


def node_count(part00: bytes):
    """m_NodesCount out of the MeshFileInFile header (offset 0x64)."""
    if len(part00) < 0x68:
        return 0
    import struct
    return struct.unpack_from("<I", part00, 0x64)[0]


def build_dep(mesh_name, source, sizes, nodes, lods):
    """Write the companion *.msh_obj_dep text file."""
    lines = []
    lines.append("Version(106)")
    lines.append("ResPackVersion(1)")
    lines.append('Source("%s", "0")  // 1601-01-01, 0:0:00:000' % source)
    for type_id, type_name in DEP_TYPE_ORDER:
        version = msh_obj.TYPE_VERSIONS.get(type_id, 1)
        lines.append('ResVersion("%s", %d, %d)' % (type_name, version, sizes[type_id]))
    lines.append('Meta("nodes","%d")' % nodes)
    lines.append('Meta("lods","%d")' % lods)
    lines.append('Meta("vertices_bytes","%d")' % sizes[msh_obj.T_VERTEX_DATA])
    lines.append('Meta("indices_bytes","%d")' % sizes[msh_obj.T_INDEX_DATA])
    lines.append('Meta("mesh_bytes","%d")' % sizes[msh_obj.T_MESH])
    lines.append('Meta("skins_bytes","%d")' % sizes[msh_obj.T_SKIN])
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build a DL1 *.msh_obj from 5 RP6 parts.")
    for name, _t in PART_TYPES:
        ap.add_argument("--" + name, required=True, help="path to the %s file" % name)
    ap.add_argument("--mesh-name", required=True, help="logical resource name")
    ap.add_argument("--out-dir", required=True, help="directory to write into")
    ap.add_argument("--source", default=None,
                    help="source .msh path recorded in the .dep (default: data/mesh/<name>.msh)")
    ap.add_argument("--flags", type=lambda s: int(s, 0), default=0,
                    help="MainHeader.Flags (0 for the PC build, 0x60000000 for Linux)")
    ap.add_argument("--lods", type=int, default=1, help="Meta lods value")
    ap.add_argument("--no-dep", action="store_true", help="do not write the .dep sidecar")
    args = ap.parse_args(argv)

    parts = read_parts(args)
    type_ids = [t for _n, t in PART_TYPES]

    builder_blob, builder_size = msh_obj.make_builder_information(args.mesh_name)

    lr = msh_obj.LogicalResource(
        msh_obj.T_MESH,
        args.mesh_name,
        parts,
        type_ids,
    )
    blob = msh_obj.build(
        [lr],
        builder_information=builder_blob,
        builder_declared_size=builder_size,
        builder_name="_MESH_",
        flags=args.flags,
    )

    out_dir = args.out_dir
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    out_path = os.path.join(out_dir, args.mesh_name + ".msh_obj")
    with open(out_path, "wb") as fh:
        fh.write(blob)

    print("wrote %s" % out_path)
    print("  size   = %d bytes" % len(blob))
    print("  sha256 = %s" % hashlib.sha256(blob).hexdigest().upper())

    if not args.no_dep:
        sizes = {}
        for tid, payload in zip(type_ids, parts):
            sizes[tid] = len(payload)
        sizes[msh_obj.T_BUILDER_INFORMATION] = len(builder_blob)
        source = args.source or ("data/mesh/%s.msh" % args.mesh_name)
        dep = build_dep(args.mesh_name, source, sizes, node_count(parts[0]), args.lods)
        dep_path = out_path + "_dep"
        with open(dep_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(dep)
        print("wrote %s" % dep_path)

    return 0


if __name__ == "__main__":
    sys.exit(main())
