"""Cut the chibi asset sheet into one PNG per pose.

Run:  python tools/slice_sprites.py
Reads assets/sheet.png, writes assets/sprites/<state>_<n>.png (+ manifest.json).
All frames share one canvas size and are aligned bottom-centre, so Luna never
jumps around when the pose changes.
"""
import json
import os
import sys

import cv2
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SHEET = os.path.join(ROOT, "assets", "sheet.png")
OUT = os.path.join(ROOT, "assets", "sprites")

# name, x0, x1, y0, y1, approximate cut columns (sheet coordinates)
# The cuts are refined to the emptiest column within +-REFINE px, because the
# characters' long hair overlaps and pure auto-detection gets confused.
REFINE = 14
SECTIONS = [
    ("idle",      0,   944,  0,   265, [200, 388, 570, 745]),
    ("listen",    944, 1536, 0,   265, [1093, 1240, (1383,)]),
    ("work",      0,   965,  265, 532, [195, 387, (604, 596), 793]),
    ("excited",   962, 1536, 265, 532, [1155, 1338]),
    ("sad",       0,   958,  532, 782, [197, 383, 580, 757]),
    ("surprised", 958, 1536, 532, 782, [1113, 1268, 1395]),
    ("speak",     0,   782,  782, 1024, [181, 345, 493, 637]),
    ("other",     782, 1536, 782, 1024, [937, 1108, 1203, 1378]),
]


def remove_label_pills(rgba):
    """Blank out the pink label pills ("Idle Animations", ...)."""
    a = rgba.astype(int)
    r, g, b, al = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    m = ((r > 232) & (g > 60) & (g < 100) & (b > 115) & (b < 155) & (al > 200)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (25, 9)))
    n, _, st, _ = cv2.connectedComponentsWithStats(m, 8)
    for i in range(1, n):
        x, y, w, h, _ = st[i]
        if w > 60 and 18 < h < 60:
            rgba[max(0, y - 4): y + h + 4, max(0, x - 4): x + w + 4, 3] = 0
    return rgba


def refine_cuts(alpha, guesses, x0):
    """Move each guessed cut to the emptiest nearby column."""
    # Only look at the lower body/hair rows: floating effects (bubbles, "?", sparkles)
    # live up high and must not attract the cut.
    low = alpha[int(alpha.shape[0] * 0.45):]
    dens = (low > 40).sum(axis=0).astype(float)
    dens = np.convolve(dens, np.ones(5) / 5, mode="same")
    cuts = []
    for g in guesses:
        if isinstance(g, tuple):      # exact: (end of left frame[, start of right frame])
            end = g[0] - x0
            start = (g[1] if len(g) > 1 else g[0]) - x0
            cuts.append((end, start))
            continue
        c = g - x0
        lo, hi = max(1, c - REFINE), min(len(dens) - 2, c + REFINE)
        m = int(lo + np.argmin(dens[lo: hi + 1]))
        cuts.append((m, m))
    return cuts


def keep_main_body(rgba):
    """Drop stray bits of the neighbouring sprite that bleed into the crop."""
    alpha = rgba[..., 3]
    mask = (alpha > 40).astype(np.uint8)
    d = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(d, 8)
    if n <= 2:
        return rgba
    big = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    area_big = st[big, cv2.CC_STAT_AREA]
    keep = np.zeros_like(mask)
    for i in range(1, n):
        x, y, w, h, ar = st[i]
        # only counts as "glued to the crop edge" if real (un-dilated) pixels
        # of this blob sit on the first/last column
        comp = lab == i
        touches_edge = bool((comp[:, 0] & (mask[:, 0] > 0)).any() or
                            (comp[:, -1] & (mask[:, -1] > 0)).any())
        # keep the big body + small floating effects (?, !, music notes...) that
        # are not slivers glued to the crop edge
        if i == big or (ar > 120 and not touches_edge):
            keep[lab == i] = 1
    rgba = rgba.copy()
    rgba[..., 3] = np.where(cv2.dilate(keep, np.ones((3, 3), np.uint8)) > 0, rgba[..., 3], 0)
    return rgba


def trim(rgba):
    ys, xs = np.where(rgba[..., 3] > 20)
    return rgba[ys.min(): ys.max() + 1, xs.min(): xs.max() + 1]


def main():
    if not os.path.exists(SHEET):
        sys.exit("assets/sheet.png not found")
    sheet = np.array(Image.open(SHEET).convert("RGBA"))
    sheet = remove_label_pills(sheet)

    frames = []  # (name, rgba)
    for name, x0, x1, y0, y1, guesses in SECTIONS:
        sec = sheet[y0:y1, x0:x1]
        cuts = refine_cuts(sec[..., 3], guesses, x0)
        starts = [0] + [c[1] for c in cuts]
        ends = [c[0] for c in cuts] + [x1 - x0]
        for i in range(len(guesses) + 1):
            crop = sec[:, starts[i]: ends[i]]
            crop = keep_main_body(crop)
            if (crop[..., 3] > 20).sum() < 200:
                continue
            frames.append((f"{name}_{i + 1}", trim(crop)))

    # One shared canvas, bottom-centre aligned. The "peek" frame is allowed to be
    # narrow, so size the canvas from the full-body frames only.
    full = [f for f in frames if f[0] != "other_3"]
    cw = max(f[1].shape[1] for f in full)
    ch = max(f[1].shape[0] for f in full)
    os.makedirs(OUT, exist_ok=True)
    manifest = {"canvas": [cw, ch], "frames": []}
    for name, img in frames:
        h, w = img.shape[:2]
        canvas = np.zeros((ch, cw, 4), np.uint8)
        if name == "other_3":            # peek: stick to the left edge
            ox = 0
        else:
            ox = (cw - w) // 2
        oy = ch - h
        canvas[oy: oy + h, ox: ox + w] = img[: ch, : cw - ox]
        Image.fromarray(canvas).save(os.path.join(OUT, name + ".png"))
        manifest["frames"].append(name)
    with open(os.path.join(OUT, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    print(f"saved {len(frames)} frames, canvas {cw}x{ch}")


if __name__ == "__main__":
    main()
