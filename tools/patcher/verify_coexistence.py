"""Compare an HF-free reference installation with the result of HF removal.

Run with two independent game roots (e.g. Yamato only vs. mixed after uninstall).
The game resolves resources by index. Unindexed bytes, physical section offsets
and compression levels may differ after a selective removal.
"""
import argparse
from pathlib import Path

from make_release_bundle import CONTAINER_TARGETS, mp_mat, read_part_fast, rpack


def material_tables(path):
    archive = mp_mat.AbdmFile(str(path))
    return [[(key, size, size2, archive.raw[offset:offset + size])
             for key, offset, size, size2 in entries]
            for entries in (archive.string_entries, archive.material_entries)]


def compare_resources(expected, actual):
    with rpack.Rpack(str(expected)) as left, rpack.Rpack(str(actual)) as right:
        if left.logicals != right.logicals or len(left.entries) != len(right.entries):
            raise ValueError(f"{actual}: logical or part index mismatch")
        for i in range(len(left.logicals)):
            if left.logical_name(i) != right.logical_name(i):
                raise ValueError(f"{actual}: logical name mismatch at {i}")
        # Decompress each section once. Stream the large uncompressed sections
        # part by part instead of materializing the weapons archive in memory.
        for section in range(len(left.types)):
            a, b = {}, {}
            for i in left.section_entry_indices(section):
                e, f = left.entries[i], right.entries[i]
                if (e.bitfields != f.bitfields or e.referenced_resource != f.referenced_resource or
                        read_part_fast(left, i, a) != read_part_fast(right, i, b)):
                    raise ValueError(f"{actual}: part {i} ({left.logical_name(e.logical_index)}) differs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("uninstalled", type=Path)
    args = parser.parse_args()
    for kind, rel, _ in CONTAINER_TARGETS:
        before, after = args.reference / rel, args.uninstalled / rel
        if rel.startswith("DW_DLC17") and not before.exists() and not after.exists():
            continue
        if before.samefile(after):
            raise ValueError(f"{rel}: expected separate installations")
        if kind == "ABDM":
            if material_tables(before) != material_tables(after):
                raise ValueError(f"{rel}: materials or strings differ")
        else:
            compare_resources(before, after)
        print(f"PASS {rel}", flush=True)


if __name__ == "__main__":
    main()
