#!/usr/bin/env python3
"""
preprocess_views.py — "model food" for TRELLIS.2.

TRELLIS.2 reads a color image literally. Warm lighting, ember glow, and specular
highlights all get interpreted as geometry: a bright specular line across a cheek
becomes a sharp ridge in the mesh. This script strips color and lighting cues while
preserving (and boosting) structural surface detail.

Pipeline, in order:
  1. Custom grayscale mix  — 15% R / 65% G / 20% B. The green channel carries the
     best structural detail; red is dominated by warm light.
  2. Specular suppression  — pixels above the Nth percentile are blended toward a
     Gaussian-blurred local average, killing hot spots without flattening form.
  3. CLAHE                 — local contrast boost (clip=3.0, tile=8x8) that lifts
     fine surface texture without amplifying broad lighting gradients.
  4. 3-channel RGB output  — REQUIRED. TRELLIS nodes reject single-channel PNGs
     with: TypeError: Cannot handle this data type: (1, 1, W), |u1

Usage:
    python preprocess_views.py front.png left.png back.png right.png -o ./clahe/
    python preprocess_views.py views/*.png -o ./clahe/
    python preprocess_views.py front.png -o ./clahe/ --compare   # writes a 4-up strip

Requires: opencv-python, numpy
    pip install opencv-python numpy
"""

import argparse
import os
import sys

try:
    import cv2
    import numpy as np
except ImportError:
    sys.exit("Missing deps. Run:  pip install opencv-python numpy")


# --- Tuned defaults. These are the settings that won our A/B testing. ----------
GRAY_WEIGHTS = (0.15, 0.65, 0.20)   # (R, G, B)
SPEC_PERCENTILE = 90                # pixels brighter than this get suppressed
SPEC_BLUR = 21                      # Gaussian kernel for the local average (odd)
CLAHE_CLIP = 3.0
CLAHE_TILE = 8


def custom_grayscale(bgr, weights=GRAY_WEIGHTS):
    """Weighted grayscale. cv2 loads BGR, so we reverse the RGB weights."""
    r_w, g_w, b_w = weights
    b, g, r = cv2.split(bgr.astype(np.float32))
    gray = r * r_w + g * g_w + b * b_w
    return np.clip(gray, 0, 255).astype(np.uint8)


def suppress_specular(gray, percentile=SPEC_PERCENTILE, blur=SPEC_BLUR):
    """Blend the brightest pixels toward a blurred local average.

    Blend weight ramps 0..1 across the range [threshold, max], so the dimmest
    'hot' pixels are barely touched and the blowouts are fully replaced. This
    avoids the hard seam you'd get from a binary mask.
    """
    if blur % 2 == 0:
        blur += 1
    thresh = np.percentile(gray, percentile)
    peak = float(gray.max())
    if peak <= thresh:
        return gray  # nothing bright enough to suppress

    g = gray.astype(np.float32)
    local_avg = cv2.GaussianBlur(g, (blur, blur), 0)

    weight = np.clip((g - thresh) / (peak - thresh), 0.0, 1.0)
    out = g * (1.0 - weight) + local_avg * weight
    return np.clip(out, 0, 255).astype(np.uint8)


def apply_clahe(gray, clip=CLAHE_CLIP, tile=CLAHE_TILE):
    clahe = cv2.createCLAHE(clipLimit=clip, tileGridSize=(tile, tile))
    return clahe.apply(gray)


def process(path, args):
    """Returns (bgr_3channel_result, dict_of_intermediates)."""
    # IMREAD_UNCHANGED so we can detect and composite alpha.
    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise FileNotFoundError(f"Could not read image: {path}")

    # Flatten alpha onto a neutral gray background. Compositing onto black or
    # white creates a hard edge that TRELLIS reads as a geometric lip.
    if img.ndim == 3 and img.shape[2] == 4:
        alpha = img[:, :, 3:4].astype(np.float32) / 255.0
        rgb = img[:, :, :3].astype(np.float32)
        bg = np.full_like(rgb, 128.0)
        img = np.clip(rgb * alpha + bg * (1 - alpha), 0, 255).astype(np.uint8)
    elif img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)

    steps = {}
    gray = custom_grayscale(img, args.weights)
    steps["1_grayscale"] = gray

    flat = suppress_specular(gray, args.percentile, args.blur)
    steps["2_despeckled"] = flat

    out = apply_clahe(flat, args.clip, args.tile)
    steps["3_clahe"] = out

    # CRITICAL: TRELLIS requires 3-channel RGB.
    return cv2.cvtColor(out, cv2.COLOR_GRAY2BGR), steps


def main():
    p = argparse.ArgumentParser(
        description="Preprocess views for TRELLIS.2 geometry inference.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("images", nargs="+", help="Input image(s)")
    p.add_argument("-o", "--outdir", default="./clahe", help="Output directory")
    p.add_argument("--suffix", default="_clahe", help="Filename suffix")
    p.add_argument("--percentile", type=float, default=SPEC_PERCENTILE,
                   help="Specular threshold percentile. Lower = more aggressive.")
    p.add_argument("--blur", type=int, default=SPEC_BLUR, help="Specular blur kernel (odd)")
    p.add_argument("--clip", type=float, default=CLAHE_CLIP,
                   help="CLAHE clip limit. Higher = more local contrast.")
    p.add_argument("--tile", type=int, default=CLAHE_TILE, help="CLAHE tile grid size")
    p.add_argument("--weights", type=float, nargs=3, default=list(GRAY_WEIGHTS),
                   metavar=("R", "G", "B"), help="Grayscale channel weights")
    p.add_argument("--compare", action="store_true",
                   help="Also write a side-by-side strip of every stage")
    args = p.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    ok = 0

    for path in args.images:
        try:
            result, steps = process(path, args)
        except Exception as e:
            print(f"  FAIL  {os.path.basename(path)}: {e}", file=sys.stderr)
            continue

        stem = os.path.splitext(os.path.basename(path))[0]
        dst = os.path.join(args.outdir, f"{stem}{args.suffix}.png")
        cv2.imwrite(dst, result)
        print(f"  ok    {os.path.basename(path)} -> {dst}   {result.shape[1]}x{result.shape[0]}")
        ok += 1

        if args.compare:
            orig = cv2.imread(path, cv2.IMREAD_COLOR)
            h = orig.shape[0]
            panels = [orig] + [
                cv2.cvtColor(cv2.resize(s, (int(s.shape[1] * h / s.shape[0]), h)),
                             cv2.COLOR_GRAY2BGR)
                for s in steps.values()
            ]
            strip = np.hstack(panels)
            cmp_dst = os.path.join(args.outdir, f"{stem}_stages.png")
            cv2.imwrite(cmp_dst, strip)
            print(f"        stages -> {cmp_dst}")

    print(f"\n{ok}/{len(args.images)} processed into {args.outdir}")
    if ok:
        print("Output is 3-channel RGB, ready for Trellis2LoadImageWithTransparency.")


if __name__ == "__main__":
    main()
