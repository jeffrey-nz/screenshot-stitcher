# screenshot-stitcher

Stitches a burst of scrolling screenshots back into whole-page images.

Built for the case where a design or CMS page is taller than the screen, so you
capture it in overlapping chunks. Each chunk is a hand-drawn selection, so the
shots differ slightly in width *and* horizontal offset — a plain vertical
concat leaves visible jogs and duplicated text. This finds the real 2-D
`(dx, dy)` offset between consecutive shots and overlaps them exactly.

## Install

```bash
pip install -r requirements.txt
```

## Use

```bash
# macOS: pull the screenshots off the Desktop first (see TCC note below)
./grab-desktop.sh shots

# stitch — one output image per burst of captures
./stitch.py shots -o out --names frontend,cms
```

Output:

```
out/frontend.png  (5 shots)
  1. s01.png
  2. s02.png  overlap corr=0.9969 dx=+14 dy=1002
  3. s03.png  overlap corr=1.0000 dx=-8 dy=804
  4. s04.png  no overlap (corr=0.2095) -> butt join, 60px gap
  5. s05.png  overlap corr=1.0000 dx=-8 dy=818
  -> out/frontend.png  2220x5140
```

Read the `corr` values — they are the receipt. `> 0.99` means the shots were
aligned pixel-exactly. A `no overlap` line means consecutive shots share no
content (you scrolled past something, or crossed into a new section); they get
butt-joined with a gap so the seam is obvious rather than silently wrong.

### Grouping

Shots are split into separate output images wherever the capture-time gap
exceeds `--group-gap` (default 30s) — one burst per document. Use `--no-group`
to force everything into one image, or tune `--group-gap`.

### Useful flags

| Flag | Purpose |
|---|---|
| `-o, --out-dir` | where to write (default `.`) |
| `-n, --names` | comma-separated output names, one per group |
| `--group-gap N` | seconds between shots that starts a new image (default 30) |
| `--no-group` | stitch all inputs into one image |
| `--inset N` | px cropped off each edge — capture border/shadow (default 32) |
| `--max-dx N` | horizontal jitter search radius (default 90) |
| `--threshold F` | min correlation to accept an overlap (default 0.90) |
| `--gap N` | px gap inserted when two shots don't overlap (default 60) |

## How it works

1. **Crop the frame.** `--inset` px come off every edge to drop the capture
   border and window drop shadow, which otherwise dominate the match.
2. **Match on ink columns only.** Design pages are mostly white margin.
   Correlating across the full width dilutes the score and buries the true
   peak — restricting to columns whose pixel std exceeds a threshold took one
   real pair from `corr=0.53` to `corr=0.997`.
3. **Coarse-to-fine on a pyramid.** Between two pixel-identical screenshots the
   correlation peak is ~1px wide, so a strided full-resolution sweep steps
   right over it. A 4x area-mean downsample blurs the peak wide enough to find
   cheaply, then the offset is refined at full resolution. This is the
   difference between a 12-second run and a multi-minute one.
4. **Compose.** Later shots are painted over earlier ones, so the overlap
   region always shows the newer capture.

## macOS Desktop permissions

Screenshots default to `~/Desktop`, which most terminals cannot read — you get
`Operation not permitted` from `ls`, `find`, and friends. That is macOS TCC,
not a file-permission problem, and `sudo` does not help.

`grab-desktop.sh` works around it by asking Finder (which does hold the
permission) to duplicate the files into a directory you can read. It also
renames them `s01.png`, `s02.png`, … in Desktop order while preserving mtimes,
so scroll order and time-grouping both survive.

The alternative is granting your terminal Full Disk Access in
System Settings → Privacy & Security, after which you can skip the script.

## Licence

MIT: see [LICENSE](LICENSE).
