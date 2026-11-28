#!/usr/bin/env python
"""Replace one logical resource inside a big Dying Light 1 ``.rpack``.

Examples

    # dump the container structure
    python repack_common_meshes.py info --pack common_meshes_PC.rpack

    # extract the 5 parts of one logical resource
    python repack_common_meshes.py extract --pack common_meshes_PC.rpack \\
        --name wn_short_sword_c --outdir out/

    # lossless round trip (must reproduce the input byte for byte)
    python repack_common_meshes.py roundtrip --pack common_meshes_PC.rpack \\
        --out roundtrip.rpack

    # replace the 5 parts of a logical resource
    python repack_common_meshes.py replace --pack common_meshes_PC.rpack \\
        --out patched.rpack --name wn_short_sword_c \\
        --part00 p00.bin --part01 p01.bin --part02 p02.bin \\
        --part03 p03.bin --part04 p04.bin

    # add a new independent logical resource (zero shift for existing entries)
    python repack_common_meshes.py add --pack common_meshes_PC.rpack \\
        --out added.rpack --name mgr_hf_blade --template wn_short_sword_c \\
        --part00 p00.bin --part01 p01.bin --part02 p02.bin \\
        --part03 p03.bin --part04 p04.bin

The container layer (parse / zlib decompress / zlib recompress / write) lives in
``rpack.py`` next to this file.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import rpack  # noqa: E402

DEFAULT_PACK = r"<DYING_LIGHT_DIR>/DW/Data/common_meshes_PC.rpack"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def cmd_info(args) -> int:
    with rpack.Rpack(args.pack) as rp:
        print(rp.describe())
        for li in range(len(rp.logicals)):
            name = rp.logical_name(li)
            if args.name and name != args.name:
                continue
            lh = rp.logicals[li]
            print("logical[%d] name=%r type=0x%02x parts=%d firstResource=%d" % (
                li, name, lh.type_id, lh.part_count, lh.first_resource))
            for p, ei in enumerate(rp.logical_part_indices(li)):
                e = rp.entries[ei]
                th = rp.types[e.section_index]
                print("   part%d entry=%d section=%d type=0x%02x offset=%d size=%d" % (
                    p, ei, e.section_index, th.type_id, e.data_offset, e.data_byte_size))
    return 0


def cmd_extract(args) -> int:
    with rpack.Rpack(args.pack) as rp:
        li = rp.find_logical(args.name)
        if li is None:
            print("logical resource %r not found" % args.name)
            return 1
        if not os.path.isdir(args.outdir):
            os.makedirs(args.outdir)
        print("logical[%d] %r" % (li, args.name))
        for p, ei in enumerate(rp.logical_part_indices(li)):
            data = rp.read_part(ei)
            path = os.path.join(args.outdir, "%05d_%s_part%02d.bin" % (li, args.name, p))
            with open(path, "wb") as fh:
                fh.write(data)
            print("   part%d entry=%d size=%d sha256=%s -> %s" % (
                p, ei, len(data), sha256_bytes(data), path))
    return 0


def cmd_roundtrip(args) -> int:
    rep = rpack.write_rpack(args.pack, args.out, replacements={},
                            stage_dir=args.stage_dir, log=print,
                            stream_untouched=False)
    h_src = rpack.sha256_file(args.pack)
    h_out = rep["sha256"]
    print("source    size=%d sha256=%s" % (os.path.getsize(args.pack), h_src))
    print("roundtrip size=%d sha256=%s" % (rep["size"], h_out))
    print("SHA256 EQUAL: %s" % (h_src == h_out))
    return 0 if h_src == h_out else 2

def cmd_replace(args) -> int:
    with rpack.Rpack(args.pack) as rp:
        li = rp.find_logical(args.name)
        if li is None:
            print("logical resource %r not found" % args.name)
            return 1
        part_ids = rp.logical_part_indices(li)
        part_files = [args.part00, args.part01, args.part02, args.part03, args.part04]
        if len(part_ids) != len(part_files):
            print("logical %r has %d parts but 5 part files were given" % (
                args.name, len(part_ids)))
            return 1
        replacements = {}
        print("logical[%d] %r" % (li, args.name))
        for p, (ei, path) in enumerate(zip(part_ids, part_files)):
            with open(path, "rb") as fh:
                data = fh.read()
            old = rp.entries[ei]
            replacements[ei] = data
            print("   part%d entry=%d section=%d oldSize=%d newSize=%d sha256=%s" % (
                p, ei, old.section_index, old.data_byte_size, len(data),
                sha256_bytes(data)))

    rep = rpack.write_rpack(args.pack, args.out, replacements=replacements,
                            stage_dir=args.stage_dir, log=print,
                            append_replaced=not args.in_place)
    print()
    print("output: %s" % rep["output"])
    print("size:   %d" % rep["size"])
    print("sha256: %s" % rep["sha256"])
    return 0


def cmd_add(args) -> int:
    part_files = [args.part00, args.part01, args.part02, args.part03, args.part04]
    parts = []
    for path in part_files:
        with open(path, "rb") as fh:
            parts.append(fh.read())

    if not args.no_rename_part00:
        old_end = parts[0].find(b"\x00", 0x80)
        old_unique = parts[0][0x80:old_end].decode("ascii", "replace") if old_end >= 0x80 else "?"
        parts[0] = rpack.patch_part00_unique_name(parts[0], args.name)
        new_end = parts[0].find(b"\x00", 0x80)
        new_unique = parts[0][0x80:new_end].decode("ascii", "replace") if new_end >= 0x80 else "?"
        print("part00 m_UniqueName patched in-place: %r -> %r (size=%d unchanged)" % (
            old_unique, new_unique, len(parts[0])))

    addition = rpack.LogicalAddition(
        name=args.name,
        parts=parts,
        template_name=args.template,
    )
    rep = rpack.write_rpack(args.pack, args.out, additions=[addition],
                            stage_dir=args.stage_dir, log=print,
                            append_replaced=True)
    for info in rep["additions"]:
        print("added logical[%d] %r (firstResource=%d):" % (
            info["logical_index"], info["name"], info["first_resource"]))
        for p in info["parts"]:
            print("   part%d entry=%d section=%d offset=%d size=%d sha256=%s" % (
                p["part"], p["entry_index"], p["section_index"],
                p["offset"], p["size"], sha256_bytes(parts[p["part"]])))
    print()
    print("output: %s" % rep["output"])
    print("size:   %d" % rep["size"])
    print("sha256: %s" % rep["sha256"])
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")

    p_info = sub.add_parser("info", help="dump the container structure")
    p_info.add_argument("--pack", default=DEFAULT_PACK)
    p_info.add_argument("--name", default=None, help="only show this logical resource")
    p_info.set_defaults(func=cmd_info)

    p_ex = sub.add_parser("extract", help="extract the parts of one logical resource")
    p_ex.add_argument("--pack", default=DEFAULT_PACK)
    p_ex.add_argument("--name", required=True)
    p_ex.add_argument("--outdir", required=True)
    p_ex.set_defaults(func=cmd_extract)

    p_rt = sub.add_parser("roundtrip", help="lossless round trip (self check)")
    p_rt.add_argument("--pack", default=DEFAULT_PACK)
    p_rt.add_argument("--out", required=True)
    p_rt.add_argument("--stage-dir", default=None)
    p_rt.set_defaults(func=cmd_roundtrip)

    p_rp = sub.add_parser("replace", help="replace the 5 parts of a logical resource")
    p_rp.add_argument("--pack", default=DEFAULT_PACK)
    p_rp.add_argument("--out", required=True)
    p_rp.add_argument("--name", required=True)
    p_rp.add_argument("--part00", required=True)
    p_rp.add_argument("--part01", required=True)
    p_rp.add_argument("--part02", required=True)
    p_rp.add_argument("--part03", required=True)
    p_rp.add_argument("--part04", required=True)
    p_rp.add_argument("--stage-dir", default=None)
    p_rp.add_argument("--in-place", action="store_true",
                      help="allow in-place resizing (shifts subsequent blocks; default appends to section end)")
    p_rp.set_defaults(func=cmd_replace)

    p_add = sub.add_parser("add", help="add a new independent logical resource (zero shift)")
    p_add.add_argument("--pack", default=DEFAULT_PACK)
    p_add.add_argument("--out", required=True)
    p_add.add_argument("--name", required=True, help="new logical resource name (without .msh)")
    p_add.add_argument("--template", required=True,
                       help="existing logical resource name to inherit bitfields & section mapping from")
    p_add.add_argument("--part00", required=True)
    p_add.add_argument("--part01", required=True)
    p_add.add_argument("--part02", required=True)
    p_add.add_argument("--part03", required=True)
    p_add.add_argument("--part04", required=True)
    p_add.add_argument("--stage-dir", default=None)
    p_add.add_argument("--no-rename-part00", action="store_true",
                       help="do not patch part00 m_UniqueName at 0x80 to <name>.msh")
    p_add.set_defaults(func=cmd_add)

    return ap


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 1
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

