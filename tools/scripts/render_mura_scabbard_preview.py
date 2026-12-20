#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Render scabbard / combined blade previews from the *built* rpack artifacts.

This is the evidence renderer for the formal Murasama scabbard task.  It reads
the final DL1 mesh (mgr_mura_saya / mgr_hf_murasama) and the final DL1 texture
set (mgr_mura_saya_{dif,nrm,spc,ems}, mgr_hf_murasama_*) back out of the built
rpack files, so what is shown is exactly what was staged.

Usage:
  python tools/scripts/render_mura_scabbard_preview.py \
      --common <build>/common_meshes_PC.rpack \
      --weapons <build>/weapons_PC.rpack \
      --out-dir docs/saya-preview
"""
import argparse
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
for _sub in ("msh", "rp6", "tex"):
    _p = os.path.join(TOOLS, _sub)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import rpack  # noqa: E402
import msh_io  # noqa: E402
import transplant_hq as hq  # noqa: E402
from rp6_tex import decode_3part_to_image  # noqa: E402

STRIDE = 32
VERT_DT = np.dtype([
    ("p", "<f4", 3), ("n", "i1", 3), ("nw", "u1"), ("uv", "<f2", 2), ("uv1", "<f2", 2),
    ("t", "i1", 3), ("tw", "u1"), ("col", "V4"),
])


def read_logical(pack, name):
    li = pack.find_logical(name)
    if li is None:
        raise ValueError("missing logical %s" % name)
    return [pack.read_part(e) for e in pack.logical_part_indices(li)]


def decode_mesh(parts):
    p0, p1, p2, p3, p4 = parts
    img = msh_io.parse_part(msh_io.PART_MESH, p0)
    decls = hq.parse_vdecls(p0, img)
    g, = hq.parse_submeshes(p0, img, decls, len(p3), len(p4))
    n = g["v_cnt"]
    arr = np.frombuffer(p3, dtype=VERT_DT, count=n)
    pos = arr["p"].astype(np.float64)
    nrm = arr["n"].astype(np.float64) / 127.0
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    uv = arr["uv"].astype(np.float64)
    tan = arr["t"].astype(np.float64) / 127.0
    tw = arr["tw"].astype(np.float64)
    idx = np.frombuffer(p4, dtype="<u2", count=g["icnts"][0]).astype(np.int64).reshape(-1, 3)
    return {"pos": pos, "nrm": nrm, "uv": uv, "tan": tan, "tw": tw, "idx": idx}


def decode_texture(pack, name):
    p20, p21, p22 = read_logical(pack, name)
    im, _ = decode_3part_to_image(p20, p21, p22)
    return np.asarray(im, dtype=np.float32) / 255.0


def unswizzle_normal(rgba):
    # DL1 DXT5nm: R=0, G=Y, B=0, A=X
    x = rgba[..., 3] * 2.0 - 1.0
    y = rgba[..., 1] * 2.0 - 1.0
    z = np.sqrt(np.clip(1.0 - x * x - y * y, 0.0, 1.0))
    return np.stack([x, y, z], axis=-1)


def sample(tex, u, v):
    h, w = tex.shape[:2]
    x = np.clip((u % 1.0) * (w - 1), 0, w - 1).astype(np.int32)
    # DL1 samples row = v * height (D3D convention; verified on mgr_hf_murasama)
    y = np.clip((v % 1.0) * (h - 1), 0, h - 1).astype(np.int32)
    return tex[y, x]


def render(scene, out_path, az=35.0, el=12.0, size=(900, 1200), center=None, span=None,
           bg=(18, 20, 24), gain=1.0, up_hint=(0.0, 1.0, 0.0), dir_override=None):
    """scene = list of dict(mesh=..., tex=dict(dif=..., spc=..., nrm=..., ems=...))."""
    allp = np.concatenate([s["mesh"]["pos"] for s in scene])
    c = (allp.min(0) + allp.max(0)) / 2 if center is None else np.asarray(center, float)
    ext = (allp.max(0) - allp.min(0)) if span is None else np.asarray(span, float)
    # orbit around the blade's Y axis so the 1.24 m sword stays vertical on screen
    a = math.radians(az); e = math.radians(el)
    if dir_override is not None:
        d = np.asarray(dir_override, dtype=float)
        d = d / np.linalg.norm(d)
    else:
        d = np.array([math.sin(a) * math.cos(e), math.sin(e), math.cos(a) * math.cos(e)])
    fwd = -d
    right = np.cross(fwd, np.array(up_hint, dtype=float)); right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    W, H = size
    scale = min(W / max(ext @ np.abs(right), 1e-6), H / max(ext @ np.abs(up), 1e-6)) * 0.88
    zbuf = np.full((H, W), 1e9)
    img = np.empty((H, W, 3), dtype=np.float32); img[:] = np.array(bg, dtype=np.float32) / 255.0
    l1 = right * 0.45 + up * 0.55 + d * 0.70; l1 /= np.linalg.norm(l1)
    l2 = -right * 0.55 + up * -0.15 + d * 0.55; l2 /= np.linalg.norm(l2)

    for s in scene:
        m = s["mesh"]; tex = s["tex"]
        P = m["pos"]; N = m["nrm"]; UV = m["uv"]; TAN = m["tan"]; TW = m["tw"]; T = m["idx"]
        px = (P - c) @ right * scale + W / 2
        py = H / 2 - (P - c) @ up * scale
        pz = (P - c) @ d
        for ti in range(len(T)):
            ia, ib, ic = T[ti]
            x0, x1, x2 = px[ia], px[ib], px[ic]
            y0, y1, y2 = py[ia], py[ib], py[ic]
            minx = max(int(math.floor(min(x0, x1, x2))), 0); maxx = min(int(math.ceil(max(x0, x1, x2))), W - 1)
            miny = max(int(math.floor(min(y0, y1, y2))), 0); maxy = min(int(math.ceil(max(y0, y1, y2))), H - 1)
            if minx > maxx or miny > maxy:
                continue
            den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(den) < 1e-10:
                continue
            gx, gy = np.meshgrid(np.arange(minx, maxx + 1) + 0.5, np.arange(miny, maxy + 1) + 0.5)
            w0 = ((y1 - y2) * (gx - x2) + (x2 - x1) * (gy - y2)) / den
            w1 = ((y2 - y0) * (gx - x2) + (x0 - x2) * (gy - y2)) / den
            w2 = 1.0 - w0 - w1
            mask = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if not mask.any():
                continue
            z = w0 * pz[ia] + w1 * pz[ib] + w2 * pz[ic]
            sub = zbuf[miny:maxy + 1, minx:maxx + 1]
            m2 = mask & (z < sub)
            if not m2.any():
                continue
            sub[m2] = z[m2]
            u = w0[m2] * UV[ia, 0] + w1[m2] * UV[ib, 0] + w2[m2] * UV[ic, 0]
            v = w0[m2] * UV[ia, 1] + w1[m2] * UV[ib, 1] + w2[m2] * UV[ic, 1]
            dif = sample(tex["dif"], u, v)
            spc = sample(tex["spc"], u, v)
            ems = sample(tex["ems"], u, v)
            nrmt = sample(tex["nrm"], u, v)
            nn = unswizzle_normal(nrmt)
            # interpolate vertex normal / tangent
            nv = (w0[m2, None] * N[ia] + w1[m2, None] * N[ib] + w2[m2, None] * N[ic])
            tv = (w0[m2, None] * TAN[ia] + w1[m2, None] * TAN[ib] + w2[m2, None] * TAN[ic])
            tw = (w0[m2] * TW[ia] + w1[m2] * TW[ib] + w2[m2] * TW[ic])
            nv /= np.maximum(np.linalg.norm(nv, axis=1, keepdims=True), 1e-9)
            tv = tv - np.einsum("ij,ij->i", tv, nv)[:, None] * nv
            tv /= np.maximum(np.linalg.norm(tv, axis=1, keepdims=True), 1e-9)
            bv = np.cross(nv, tv) * np.where(tw >= 128, 1.0, -1.0)[:, None]
            # normal map: tangent-space (x right, y up, z out)
            wn = (tv * nn[:, 0:1] + bv * nn[:, 1:2] + nv * nn[:, 2:3])
            wn /= np.maximum(np.linalg.norm(wn, axis=1, keepdims=True), 1e-9)
            ndl1 = np.clip(wn @ l1, 0.0, 1.0)
            ndl2 = np.clip(wn @ l2, 0.0, 1.0)
            view = d
            h1 = l1 + view; h1 /= np.linalg.norm(h1)
            h2 = l2 + view; h2 /= np.linalg.norm(h2)
            gloss = spc[:, 3]
            expo = 4.0 + gloss * 70.0
            spec = (np.power(np.clip(wn @ h1, 0, 1), expo) * 0.9 +
                    np.power(np.clip(wn @ h2, 0, 1), expo) * 0.35) * gloss
            col = dif[:, :3] * (0.30 + 0.80 * ndl1[:, None] + 0.22 * ndl2[:, None])
            col = col + spc[:, :3] * spec[:, None] * 0.85
            col = col + ems[:, :3]
            img[miny:maxy + 1, minx:maxx + 1][m2] = np.clip(col * gain, 0.0, 1.0)
    im = Image.fromarray(np.clip(img * 255, 0, 255).astype(np.uint8))
    im.save(out_path)
    print("wrote", out_path, im.size)
    return im


def label(im, text):
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 12 + 7 * len(text), 20], fill=(0, 0, 0))
    d.text((4, 4), text, fill=(255, 255, 255))
    return im


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--common", required=True)
    ap.add_argument("--weapons", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--gain", type=float, default=1.0)
    args = ap.parse_args(argv)
    os.makedirs(args.out_dir, exist_ok=True)

    with rpack.Rpack(args.common) as pc, rpack.Rpack(args.weapons) as pw:
        saya_mesh = decode_mesh(read_logical(pc, "mgr_mura_saya"))
        blade_mesh = decode_mesh(read_logical(pc, "mgr_hf_murasama"))
        saya_tex = {k: decode_texture(pw, "mgr_mura_saya_" + k) for k in ("dif", "nrm", "spc", "ems")}
        blade_tex = {k: decode_texture(pw, "mgr_hf_murasama_" + k) for k in ("dif", "nrm", "spc", "ems")}

    saya = {"mesh": saya_mesh, "tex": saya_tex}
    blade = {"mesh": blade_mesh, "tex": blade_tex}
    out = args.out_dir
    g = args.gain

    # 1) scabbard alone, two sides
    im = render([saya], os.path.join(out, "01-scabbard-left.png"), az=35, el=12, size=(760, 1280), gain=g)
    label(im, "mgr_mura_saya - side A (az35)").save(os.path.join(out, "01-scabbard-left.png"))
    im = render([saya], os.path.join(out, "02-scabbard-right.png"), az=215, el=12, size=(760, 1280), gain=g)
    label(im, "mgr_mura_saya - side B (az215)").save(os.path.join(out, "02-scabbard-right.png"))

    # 2) combined blade + scabbard (sheathed)
    im = render([blade, saya], os.path.join(out, "03-blade-in-scabbard.png"), az=35, el=12, size=(760, 1280), gain=g)
    label(im, "mgr_hf_murasama + mgr_mura_saya").save(os.path.join(out, "03-blade-in-scabbard.png"))
    im = render([blade, saya], os.path.join(out, "04-blade-in-scabbard-side-b.png"), az=215, el=12, size=(760, 1280), gain=g)
    label(im, "mgr_hf_murasama + mgr_mura_saya (side B)").save(os.path.join(out, "04-blade-in-scabbard-side-b.png"))

    # 3) mouth / trigger close-ups
    im = render([saya], os.path.join(out, "05-mouth-trigger-closeup.png"), az=35, el=18,
                size=(1000, 900), center=[-0.005, 0.34, 0.02], span=[0.28, 0.42, 0.30], gain=g)
    label(im, "mouth + trigger housing (side A)").save(os.path.join(out, "05-mouth-trigger-closeup.png"))
    im = render([saya], os.path.join(out, "06-mouth-trigger-closeup-side-b.png"), az=215, el=18,
                size=(1000, 900), center=[-0.005, 0.34, 0.02], span=[0.28, 0.42, 0.30], gain=g)
    label(im, "mouth + trigger housing (side B)").save(os.path.join(out, "06-mouth-trigger-closeup-side-b.png"))
    im = render([saya], os.path.join(out, "07-mouth-opening.png"), dir_override=(0.0, -1.0, 0.0),
                up_hint=(0.0, 0.0, 1.0), size=(900, 900),
                center=[0.0, 0.20, 0.02], span=[0.15, 0.15, 0.15], gain=g)
    label(im, "mouth opening (looking down the blade axis)").save(os.path.join(out, "07-mouth-opening.png"))
    im = render([saya], os.path.join(out, "08-tail-closeup.png"), az=35, el=18,
                size=(900, 900), center=[-0.005, 0.97, 0.0], span=[0.2, 0.3, 0.2], gain=g)
    label(im, "tail cap").save(os.path.join(out, "08-tail-closeup.png"))

    # 4) texture sheet (2x2): dif, nrm, spc, ems (512 -> 256 tiles)
    tiles = []
    for k in ("dif", "nrm", "spc", "ems"):
        a = (saya_tex[k][:, :, :3] * 255).astype(np.uint8)
        if k == "nrm":
            a = np.clip(a.astype(np.float32) * 1.0, 0, 255).astype(np.uint8)
        tiles.append(Image.fromarray(a).resize((384, 384), Image.LANCZOS))
    sheet = Image.new("RGB", (384 * 2, 384 * 2 + 22), (16, 16, 18))
    dr = ImageDraw.Draw(sheet)
    for i, (k, t) in enumerate(zip(("dif", "nrm", "spc", "ems"), tiles)):
        x = (i % 2) * 384; y = (i // 2) * 384 + 22
        sheet.paste(t, (x, y)); dr.text((x + 6, y + 4), "mgr_mura_saya_" + k, fill=(255, 255, 0))
    sheet.save(os.path.join(out, "09-saya-texture-set.png"))
    print("wrote texture sheet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
