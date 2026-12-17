#!/usr/bin/env python3
"""Stitch scrolling screenshots back into whole-page images.

Handles hand-drawn capture regions: each shot can differ slightly in width and
horizontal offset, so overlap is found by a 2-D (dx, dy) search rather than a
plain vertical concat.

    ./stitch.py --out-dir out shots/*.png

By default the shots are grouped into separate output images by capture-time
gap (see --group-gap), so one run can rebuild several documents at once.
"""

import argparse
import os
import sys

import numpy as np
from PIL import Image

# Defaults, all overridable from the CLI.
INSET = 32      # px cropped off every edge: capture border / window drop shadow
MAXDX = 90      # horizontal jitter tolerated between consecutive shots
BAND = 260      # height of the leading band of B used as the match template
INK_STD = 8     # per-column std above which a column counts as carrying ink


def load(path, inset=INSET):
    a = np.asarray(Image.open(path).convert("RGB"))
    h, w = a.shape[:2]
    return a[inset:h - inset, inset:w - inset]


def gray(a):
    return a.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)


def shrink(g, f):
    """Area-mean downsample by f.

    The blur is the point: at full resolution the correlation peak between two
    pixel-identical screenshots is about 1px wide, so a coarse sweep steps
    straight over it. Downsampling widens the peak enough to find it cheaply.
    """
    h, w = g.shape
    g = g[:h - h % f, :w - w % f]
    return g.reshape(h // f, f, g.shape[1] // f, f).mean(axis=(1, 3))


def ncc(ga, tmpl, band_h, x0, x1, dy, dx, min_rows, cache=None):
    """Normalised cross-correlation of tmpl against ga at offset (dx, dy).

    The template's zero-mean form and norm depend only on how many rows of it
    are in play, not on (dx, dy), so a search passes a dict as `cache` to
    compute them once per row count instead of once per candidate offset.
    """
    avail = min(band_h, ga.shape[0] - dy)
    if avail < min_rows or x0 + dx < 0 or x1 + dx > ga.shape[1]:
        return -2.0
    stats = cache.get(avail) if cache is not None else None
    if stats is None:
        t = tmpl[:avail]
        tz = t - t.mean()
        stats = (tz, np.sqrt((tz * tz).sum()))
        if cache is not None:
            cache[avail] = stats
    tz, tn = stats
    win = ga[dy:dy + avail, x0 + dx:x1 + dx]
    wz = win - win.mean()
    wn = np.sqrt((wz * wz).sum())
    if tn == 0 or wn == 0:
        return -2.0
    return float((tz * wz).sum() / (tn * wn))


def best_offset(A, B, maxdx=MAXDX, band=BAND):
    """Locate B's leading band inside A.

    Returns (corr, dx, dy) placing B's top-left at (dx, dy) in A's coordinates,
    or None if B carries too little ink to match on.
    """
    ga, gb = gray(A), gray(B)
    ha, wa = ga.shape
    hb, wb = gb.shape

    band_h = min(band, hb)
    head = gb[:band_h]

    # Match only on columns that carry ink. Design pages are mostly white
    # margin; including it dilutes the correlation and buries the true peak.
    ink = np.where(head.std(axis=0) > INK_STD)[0]
    if len(ink) < 40:
        return None
    x0 = max(int(ink.min()) - 20, maxdx)
    x1 = min(int(ink.max()) + 20, min(wa, wb) - maxdx)
    if x1 - x0 < 150:
        return None

    # Coarse pass on a 4x-reduced pyramid level.
    f = 4
    gaS, gbS = shrink(ga, f), shrink(gb, f)
    bhS = min(band_h // f, gbS.shape[0])
    x0S, x1S = x0 // f, x1 // f
    tmplS = gbS[:bhS, x0S:x1S]
    best_s = (-2.0, 0, 0)
    cache = {}
    for dy in range(int(gaS.shape[0] * 0.10), gaS.shape[0] - 15):
        for dx in range(-maxdx // f, maxdx // f + 1):
            s = ncc(gaS, tmplS, bhS, x0S, x1S, dy, dx, 30, cache)
            if s > best_s[0]:
                best_s = (s, dx, dy)

    # Refine at full resolution around the coarse winner.
    cdx, cdy = best_s[1] * f, best_s[2] * f
    tmpl = head[:, x0:x1]
    best = (-2.0, cdx, cdy)
    cache = {}
    for dy in range(max(0, cdy - 3 * f), min(ha - 60, cdy + 3 * f + 1)):
        for dx in range(cdx - 3 * f, cdx + 3 * f + 1):
            s = ncc(ga, tmpl, band_h, x0, x1, dy, dx, 120, cache)
            if s > best[0]:
                best = (s, dx, dy)
    return best


def stitch(paths, out, inset=INSET, maxdx=MAXDX, band=BAND,
           threshold=0.90, gap=60, quiet=False):
    """Stitch paths (in scroll order) into a single image written to out."""
    def log(m):
        if not quiet:
            print(m)

    imgs = [load(p, inset) for p in paths]
    log(f"{out}  ({len(imgs)} shots)")
    log(f"  1. {os.path.basename(paths[0])}")

    place = [(0, 0)]
    for i in range(1, len(imgs)):
        prev = imgs[i - 1]
        r = best_offset(prev, imgs[i], maxdx, band)
        px, py = place[-1]
        name = os.path.basename(paths[i])
        if r and r[0] > threshold:
            corr, dx, dy = r
            log(f"  {i + 1}. {name}  overlap corr={corr:.4f} dx={dx:+d} dy={dy}")
            place.append((px + dx, py + dy))
        else:
            corr = r[0] if r else float("nan")
            log(f"  {i + 1}. {name}  no overlap (corr={corr:.4f}) "
                f"-> butt join, {gap}px gap")
            place.append((px, py + prev.shape[0] + gap))

    minx = min(x for x, _ in place)
    miny = min(y for _, y in place)
    place = [(x - minx, y - miny) for x, y in place]
    w = max(x + im.shape[1] for (x, _), im in zip(place, imgs))
    h = max(y + im.shape[0] for (_, y), im in zip(place, imgs))

    canvas = np.full((h, w, 3), 255, np.uint8)
    for (x, y), im in zip(place, imgs):  # later shots overwrite the overlap
        ih, iw = im.shape[:2]
        canvas[y:y + ih, x:x + iw] = im

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    Image.fromarray(canvas).save(out)
    log(f"  -> {out}  {w}x{h}\n")
    return out


def group_by_time(paths, max_gap):
    """Split paths into runs, breaking wherever the mtime gap exceeds max_gap.

    Screenshots of one document are taken in a quick burst; the pause before
    the next document is the natural boundary.
    """
    paths = sorted(paths, key=lambda p: os.path.getmtime(p))
    groups, cur = [], [paths[0]]
    for prev, p in zip(paths, paths[1:]):
        if os.path.getmtime(p) - os.path.getmtime(prev) > max_gap:
            groups.append(cur)
            cur = []
        cur.append(p)
    groups.append(cur)
    return groups


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Stitch scrolling screenshots into whole-page images.")
    ap.add_argument("inputs", nargs="+", help="image files, or a directory")
    ap.add_argument("-o", "--out-dir", default=".", help="output directory")
    ap.add_argument("-n", "--names", default="",
                    help="comma-separated output basenames, one per group")
    ap.add_argument("--prefix", default="stitched",
                    help="basename prefix when --names is not given")
    ap.add_argument("--group-gap", type=float, default=30.0,
                    help="seconds between shots that starts a new output "
                         "image (default 30; 0 disables grouping)")
    ap.add_argument("--no-group", action="store_true",
                    help="stitch every input into one image")
    ap.add_argument("--order", choices=["time", "name"], default="time",
                    help="scroll order within a group (default time)")
    ap.add_argument("--inset", type=int, default=INSET,
                    help=f"px cropped off each edge (default {INSET})")
    ap.add_argument("--max-dx", type=int, default=MAXDX,
                    help=f"horizontal jitter search radius (default {MAXDX})")
    ap.add_argument("--band", type=int, default=BAND,
                    help=f"match-template height (default {BAND})")
    ap.add_argument("--threshold", type=float, default=0.90,
                    help="min correlation to accept an overlap (default 0.90)")
    ap.add_argument("--gap", type=int, default=60,
                    help="px gap when two shots do not overlap (default 60)")
    ap.add_argument("-q", "--quiet", action="store_true")
    args = ap.parse_args(argv)

    paths = []
    exts = (".png", ".jpg", ".jpeg", ".webp")
    for item in args.inputs:
        if os.path.isdir(item):
            paths += [os.path.join(item, f) for f in sorted(os.listdir(item))
                      if f.lower().endswith(exts)]
        else:
            paths.append(item)
    if not paths:
        sys.exit("no input images found")

    if args.no_group or args.group_gap <= 0:
        groups = [sorted(paths, key=lambda p: os.path.getmtime(p)
                         if args.order == "time" else p)]
    else:
        groups = group_by_time(paths, args.group_gap)
    if args.order == "name":
        groups = [sorted(g) for g in groups]

    names = [n.strip() for n in args.names.split(",") if n.strip()]
    if names and len(names) != len(groups):
        sys.exit(f"--names has {len(names)} entries but {len(groups)} "
                 f"group(s) were found; pass one name per group "
                 f"or adjust --group-gap")

    for i, group in enumerate(groups):
        base = names[i] if names else (
            args.prefix if len(groups) == 1 else f"{args.prefix}-{i + 1}")
        if not base.lower().endswith(".png"):
            base += ".png"
        stitch(group, os.path.join(args.out_dir, base),
               inset=args.inset, maxdx=args.max_dx, band=args.band,
               threshold=args.threshold, gap=args.gap, quiet=args.quiet)


if __name__ == "__main__":
    main()
