# -*- coding: utf-8 -*-
"""
roundtrip.py -- byte exactness gate for the DL1 RP6 mesh parts.

usage:
    python roundtrip.py <part_dir> <name_prefix> [--dump]

Reads <part_dir>/<name_prefix>_part00.bin .. _part04.bin, parses every part,
re-serialises it and compares the SHA256 of the original and the re-serialised
bytes.  Exit code 0 means every part round-tripped byte for byte.

--dump additionally prints the structure map of the mesh (nodes / bone names,
material table, vertex and index segments).
"""

from __future__ import absolute_import, print_function

import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import msh_io


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_parts(part_dir, prefix):
    parts = []
    for i in range(5):
        fn = os.path.join(part_dir, "%s_part%02d.bin" % (prefix, i))
        if not os.path.isfile(fn):
            parts.append(None)
            continue
        with open(fn, "rb") as fh:
            parts.append(fh.read())
    return parts


def check(parts):
    # returns (all_ok, [(index, obj, rewritten_bytes), ...])
    vdata = parts[msh_io.PART_VERTEX] or b""
    idata = parts[msh_io.PART_INDEX] or b""
    stride = msh_io.infer_vertex_stride(vdata, idata)
    results = []
    all_ok = True
    for i, data in enumerate(parts):
        if data is None:
            results.append((i, None, None, stride))
            continue
        obj = msh_io.parse_part(i, data, stride)
        out = obj.to_bytes()
        if out != data:
            all_ok = False
        results.append((i, obj, out, stride))
    return all_ok, results


def main(argv):
    dump = "--dump" in argv
    args = [a for a in argv[1:] if a != "--dump"]
    if len(args) < 2:
        print(__doc__)
        return 2
    part_dir, prefix = args[0], args[1]
    parts = read_parts(part_dir, prefix)
    all_ok, results = check(parts)
    for (i, obj, out, stride) in results:
        data = parts[i]
        if data is None:
            print("%-46s %-28s (part not present in this resource)" % ("%s_part%02d.bin" % (prefix, i), msh_io.PART_TYPE_NAMES[i]))
            continue
        ok = (out == data)
        print("%-46s %-28s bytes=%-7d orig=%s re=%s  %s" % (
            "%s_part%02d.bin" % (prefix, i), msh_io.PART_TYPE_NAMES[i], len(data),
            sha256(data), sha256(out), "OK" if ok else "MISMATCH"))
        if not dump:
            continue
        if i == msh_io.PART_MESH:
            s = obj.summary()
            print("    mesh name      : %r" % (obj.name.split(b"\x00")[0].decode("latin-1"),))
            print("    nodes          : %d  bone names=%s" % (s["nodes"], s["bone_names"]))
            print("    materials      : %d  names=%s" % (s["materials"], s["material_names"]))
            print("    surface types  : %d  surface ids=%s" % (s["surface_types"], s["surfaces"]))
        elif i == msh_io.PART_FIXUPS:
            print("    memory_size    : %d  resolves=%d (visible %d)  pointer slots=%d" % (
                obj.memory_size, obj.num_resolves, obj.num_visible_resolves, obj.num_pointer_resolves))
        elif i == msh_io.PART_VERTEX:
            print("    vertex stride  : %d  vertices=%d" % (stride, obj.count))
        elif i == msh_io.PART_INDEX:
            print("    indices        : %d  triangles=%d" % (obj.count, obj.triangle_count))
    print("RESULT: %s" % ("ALL PARTS BYTE-IDENTICAL" if all_ok else "FAILURE"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
