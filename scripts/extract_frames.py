#!/usr/bin/env python3
"""
extract_frames.py — pull left / back / right views out of an orbit video.

The I2V model gives you a continuous 360 orbit. You need four still views at
0 / 90 / 180 / 270 degrees. This grabs them by proportional position in the clip.

The catch: the orbit is rarely exactly 360 degrees, and it rarely starts exactly
at front. Rather than trusting the math, use --contact-sheet first to eyeball
where the real cardinal angles land, then pass explicit --frames.

Typical session:
    # 1. See what you actually got
    python extract_frames.py orbit.mp4 --contact-sheet

    # 2. Pick frames off the sheet, extract them
    python extract_frames.py orbit.mp4 --frames 0,30,60,90 -o ./views/

    # 3. Or trust proportional spacing if the orbit is clean
    python extract_frames.py orbit.mp4 -o ./views/

Requires: opencv-python
    pip install opencv-python
"""

import argparse
import os
import sys

try:
    import cv2
except ImportError:
    sys.exit("Missing deps. Run:  pip install opencv-python")

VIEW_NAMES = ["front", "left", "back", "right"]


def read_frame(cap, idx):
    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
    ok, frame = cap.read()
    return frame if ok else None


def contact_sheet(cap, total, cols=8, rows=4, width=1920):
    """Write a labeled grid of evenly-spaced frames so you can pick by eye."""
    n = cols * rows
    idxs = [round(i * (total - 1) / (n - 1)) for i in range(n)]
    thumbs = []
    for i in idxs:
        f = read_frame(cap, i)
        if f is None:
            continue
        tw = width // cols
        th = int(f.shape[0] * tw / f.shape[1])
        t = cv2.resize(f, (tw, th))
        cv2.rectangle(t, (0, 0), (tw, 22), (0, 0, 0), -1)
        cv2.putText(t, f"{i}", (5, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                    (255, 255, 255), 1, cv2.LINE_AA)
        thumbs.append(t)

    if not thumbs:
        return None
    h, w = thumbs[0].shape[:2]
    thumbs = [cv2.resize(t, (w, h)) for t in thumbs]
    grid_rows = [
        cv2.hconcat(thumbs[r * cols:(r + 1) * cols])
        for r in range(rows)
        if len(thumbs[r * cols:(r + 1) * cols]) == cols
    ]
    return cv2.vconcat(grid_rows) if grid_rows else None


def main():
    p = argparse.ArgumentParser(
        description="Extract cardinal views from an orbit video.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("video")
    p.add_argument("-o", "--outdir", default="./views")
    p.add_argument("--frames", help="Explicit comma-separated frame indices: front,left,back,right")
    p.add_argument("--offset", type=int, default=0,
                   help="Shift proportional sampling by N frames (if orbit doesn't start at front)")
    p.add_argument("--reverse", action="store_true",
                   help="Orbit runs clockwise; swap left/right naming")
    p.add_argument("--contact-sheet", action="store_true",
                   help="Write a numbered grid of frames and exit")
    p.add_argument("--prefix", default="", help="Filename prefix")
    args = p.parse_args()

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        sys.exit(f"Could not open video: {args.video}")

    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"{args.video}: {total} frames, {w}x{h}, {fps:.1f} fps")

    if total < 4:
        sys.exit("Video too short to extract four views.")

    os.makedirs(args.outdir, exist_ok=True)

    if args.contact_sheet:
        sheet = contact_sheet(cap, total)
        if sheet is None:
            sys.exit("Could not build contact sheet.")
        dst = os.path.join(args.outdir, "contact_sheet.png")
        cv2.imwrite(dst, sheet)
        print(f"\nWrote {dst}")
        print("Find the frames where the subject is at true left / back / right,")
        print("then re-run with:  --frames front,left,back,right")
        cap.release()
        return

    if args.frames:
        idxs = [int(x.strip()) for x in args.frames.split(",")]
        if len(idxs) != 4:
            sys.exit("--frames needs exactly 4 comma-separated indices")
    else:
        # Proportional: front at 0, then quarter turns.
        idxs = [(args.offset + round(i * total / 4)) % total for i in range(4)]
        print("Using proportional spacing. Verify the angles are actually correct —")
        print("inconsistent view angles are the #1 cause of duplicated geometry.")

    names = list(VIEW_NAMES)
    if args.reverse:
        names[1], names[3] = names[3], names[1]

    for name, idx in zip(names, idxs):
        frame = read_frame(cap, idx)
        if frame is None:
            print(f"  FAIL  {name}: could not read frame {idx}", file=sys.stderr)
            continue
        dst = os.path.join(args.outdir, f"{args.prefix}{name}.png")
        cv2.imwrite(dst, frame)
        print(f"  ok    {name:6s} frame {idx:4d} -> {dst}")

    cap.release()
    print(f"\nNext: check the views agree with each other, mask out any neck/base,")
    print(f"then run preprocess_views.py on all four.")


if __name__ == "__main__":
    main()
