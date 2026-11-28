#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""inspect_pak.py -- read-only reverse-engineering helper for Dying Light .pak files.

A DL1 .pak is a plain ZIP archive.  This tool prints the structural facts the
modding pipeline has to match:

  * whether the archive stores explicit *directory* entries (names ending "/")
  * the per-entry compression method (zip CompressionMethod number)
  * the raw / compressed byte size of every entry
  * path separators actually used inside the archive ("/" vs backslash)
  * special/placeholder files (e.g. placeholder.file) and their content
  * zero-byte entries
  * archive-level facts: signature, central-directory offset, trailing bytes,
    per-entry creator system / version-made-by / general purpose flags

Usage:
    python inspect_pak.py <pak> [<pak> ...] [--content-threshold N] [--json]

Nothing is ever written; the archives are opened read-only.
"""

import argparse
import json
import os
import struct
import sys
import zipfile

COMPRESSION_METHODS = {
    0: "STORED", 1: "SHRUNK", 2: "REDUCED1", 3: "REDUCED2", 4: "REDUCED3",
    5: "REDUCED4", 6: "IMPLODED", 7: "TOKENS", 8: "DEFLATE", 9: "DEFLATE64",
    10: "IMPLODING", 12: "BZIP2", 14: "LZMA", 93: "ZSTD", 95: "XZ",
    96: "JPEG", 97: "WAVPACK", 98: "PPMD", 99: "AES",
}

CREATE_SYSTEMS = {
    0: "MS-DOS/FAT", 1: "Amiga", 2: "VMS", 3: "Unix", 7: "Macintosh",
    10: "NTFS", 11: "MVS", 12: "VSE", 13: "Acorn", 14: "VFAT",
    15: "MVS", 16: "BeOS", 17: "Tandy", 18: "OS/2", 19: "WinZip 3.x",
}

BSLASH = chr(92)


def method_name(code):
    return COMPRESSION_METHODS.get(code, "UNKNOWN(%d)" % code)


def creator_system(info):
    return CREATE_SYSTEMS.get(info.create_system, "UNKNOWN(%d)" % info.create_system)


def eocd_info(path):
    """Parse the End-Of-Central-Directory record (raw struct, stdlib only)."""
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        tail_len = min(size, 65557)
        fh.seek(size - tail_len)
        tail = fh.read(tail_len)
    idx = tail.rfind(b"PK\x05\x06")
    if idx < 0:
        return {"found": False}
    (disk_no, cd_disk, entries_this, entries_total, cd_size, cd_offset,
     comment_len) = struct.unpack("<HHHHIIH", tail[idx + 4:idx + 22])
    eocd_abs = size - tail_len + idx
    return {
        "found": True,
        "eocd_absolute_offset": eocd_abs,
        "entries_total": entries_total,
        "cd_size": cd_size,
        "cd_offset": cd_offset,
        "comment_len": comment_len,
        "bytes_between_cd_and_eocd": eocd_abs - (cd_offset + cd_size),
        "bytes_before_local_headers": cd_offset,
    }


def inspect_one(path, content_threshold):
    out = {"path": path, "exists": os.path.isfile(path), "error": None}
    if not out["exists"]:
        out["error"] = "file not found"
        return out

    out["size_on_disk"] = os.path.getsize(path)
    with open(path, "rb") as fh:
        head = fh.read(4)
    out["signature"] = head.hex()
    out["is_zip_signature"] = head[:2] == b"PK"
    out["eocd"] = eocd_info(path)

    try:
        zf = zipfile.ZipFile(path, "r")
    except Exception as exc:
        out["error"] = "cannot open: %s" % exc
        return out

    with zf:
        infos = zf.infolist()
        out["entry_count"] = len(infos)
        out["dir_entry_count"] = sum(1 for i in infos if i.is_dir())
        out["file_entry_count"] = sum(1 for i in infos if not i.is_dir())
        out["zip_comment"] = zf.comment.decode("utf-8", "replace")
        out["compression_methods_used"] = sorted(
            set(i.compress_type for i in infos if not i.is_dir()))
        out["uses_backslash_in_any_name"] = any(BSLASH in i.filename for i in infos)
        out["names_with_leading_slash"] = [
            i.filename for i in infos if i.filename.startswith("/")]
        out["zero_byte_entries"] = [
            i.filename for i in infos if not i.is_dir() and i.file_size == 0]
        out["placeholder_like_entries"] = [
            i.filename for i in infos
            if "placeholder" in os.path.basename(i.filename).lower()]
        out["entries_not_starting_with_data"] = [
            i.filename for i in infos
            if not i.is_dir() and not i.filename.startswith("data/")]
        out["entries_with_backslash"] = [
            i.filename for i in infos if BSLASH in i.filename]
        out["entries"] = []

        for i in infos:
            e = {
                "name": i.filename,
                "is_dir": i.is_dir(),
                "method": i.compress_type,
                "method_name": method_name(i.compress_type),
                "file_size": i.file_size,
                "compress_size": i.compress_size,
                "ratio": (round(i.compress_size / float(i.file_size), 4)
                          if i.file_size else None),
                "crc32": "%08x" % i.CRC,
                "date_time": "%04d-%02d-%02d %02d:%02d:%02d" % i.date_time,
                "create_system": creator_system(i),
                "create_version": i.create_version,
                "extract_version": i.extract_version,
                "flag_bits": "0x%04x" % i.flag_bits,
                "external_attr": "0x%08x" % i.external_attr,
                "internal_attr": i.internal_attr,
                "comment": i.comment.decode("utf-8", "replace"),
                "uses_data_descriptor": bool(i.flag_bits & 0x08),
                "name_flag_utf8": bool(i.flag_bits & 0x800),
            }
            if not i.is_dir() and i.file_size <= content_threshold:
                try:
                    data = zf.read(i.filename)
                except Exception as exc:
                    e["content"] = "<read failed: %s>" % exc
                else:
                    e["content"] = data.decode("utf-8", "replace")
            out["entries"].append(e)

    return out


def main(argv):
    ap = argparse.ArgumentParser(
        description="Inspect Dying Light .pak (zip) structure (read-only).")
    ap.add_argument("paks", nargs="+", help="pak files to inspect")
    ap.add_argument("--content-threshold", type=int, default=256,
                    help="dump file content when entry size <= this (default 256)")
    ap.add_argument("--json", action="store_true", help="emit JSON only")
    ap.add_argument("--limit", type=int, default=0,
                    help="print at most N entries per pak (0 = all)")
    args = ap.parse_args(argv)

    results = [inspect_one(p, args.content_threshold) for p in args.paks]

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return 0

    for r in results:
        print("=" * 96)
        print("PAK: %s" % r["path"])
        if r.get("error"):
            print("  ERROR: %s" % r["error"])
            continue
        eo = r["eocd"]
        print("  size_on_disk      : %d bytes" % r["size_on_disk"])
        print("  signature         : %s  (zip=%s)" % (r["signature"], r["is_zip_signature"]))
        print("  entries           : %d  (files=%d, dirs=%d)" % (
            r["entry_count"], r["file_entry_count"], r["dir_entry_count"]))
        print("  methods used      : %s" % (", ".join(
            "%d=%s" % (m, method_name(m)) for m in r["compression_methods_used"]) or "none"))
        print("  backslash in names: %s" % r["uses_backslash_in_any_name"])
        print("  zero-byte entries : %s" % (r["zero_byte_entries"] or "none"))
        print("  placeholder-ish   : %s" % (r["placeholder_like_entries"] or "none"))
        print("  entries NOT 'data/': %d %s" % (
            len(r["entries_not_starting_with_data"]),
            (r["entries_not_starting_with_data"][:8] or "")))
        print("  zip comment       : %r" % r["zip_comment"])
        if eo.get("found"):
            print("  EOCD              : cd_offset=%d cd_size=%d gap_to_eocd=%d "
                  "bytes_before_local_headers=%d" % (
                      eo["cd_offset"], eo["cd_size"], eo["bytes_between_cd_and_eocd"],
                      eo["bytes_before_local_headers"]))
        print("  " + "-" * 92)
        print("  %-52s %-3s %-9s %9s %9s %-8s %s" % (
            "entry", "dir", "method", "raw", "compress", "flags", "creator"))
        shown = r["entries"][:args.limit] if args.limit else r["entries"]
        if args.limit and len(shown) < len(r["entries"]):
            print("  ... (%d more entries not shown; use --limit 0 to list all)" % (
                len(r["entries"]) - len(shown)))
        for e in shown:
            print("  %-52s %-3s %-9s %9d %9d %-8s %s" % (
                e["name"][:52],
                "Y" if e["is_dir"] else "",
                e["method_name"],
                e["file_size"],
                e["compress_size"],
                e["flag_bits"],
                e["create_system"]))
            if "content" in e:
                print("        content: %r" % e["content"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
