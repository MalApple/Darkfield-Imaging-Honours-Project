# Runs UMPA on ONE reference image + ONE sample image, for the GUI's "UMPA" method.

import os

import numpy as np
import tifffile as tiff
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

FRAME = 0          # frame of the stack to use
CROP_EDGE = 4      # pixels removed from every edge of both images

_poor_fits = [0]


def _umpa_print(*args, **kwargs):
    """umpa.py prints a warning for every pixel whose sub-pixel fit is poor, which can be thousands of
    lines. Count those instead of printing them; pass everything else (the progress lines) through."""
    if args and str(args[0]).startswith("Warning"):
        _poor_fits[0] += 1
        return
    print(*args, **kwargs)


def _get_umpa():
    try:
        import umpa
    except ImportError as e:
        raise ValueError(f"Could not import umpa.py ({e}). Put umpa.py next to run_single_pair.py.")
    umpa.print = _umpa_print        # umpa.py's own print() calls come through here
    return umpa


def _load(path):
    return tiff.imread(path, key=FRAME).astype(np.float64)


def _match(sam, ref, window, step, max_shift):
    """match_speckles() on one pair. Its loops assume a square image, so pad to a square by mirroring
    the image (a flat fill would give zero-variance windows and NaNs), then trim the result back.
    The padding is never used by the kept pixels; it only nudges the overall mean level very slightly."""
    umpa = _get_umpa()
    rows, cols = ref.shape
    margin = window + max_shift
    if min(rows, cols) <= 2 * margin + 1:
        raise ValueError(f"The image ({rows} x {cols}) is too small for window {window} and max shift "
                         f"{max_shift}. Lower those values.")

    n = max(rows, cols)
    if rows != cols:
        pad = ((0, n - rows), (0, n - cols))
        ref = np.pad(ref, pad, mode="reflect")
        sam = np.pad(sam, pad, mode="reflect")
        print(f"Image is not square, so it is padded to {n} x {n} for UMPA (this makes it slower)")

    _poor_fits[0] = 0
    try:
        result = umpa.match_speckles([sam], [ref], Nw=window, step=step, max_shift=max_shift,
                                     df=True, printout=True)
    except ValueError as e:
        if "NaN" in str(e):
            raise ValueError("UMPA reached a window where every reference pixel is identical (a dead or "
                             "saturated area), so it cannot be fitted. Check the images for flat areas.")
        raise
    if _poor_fits[0]:
        print(f"{_poor_fits[0]} positions had a poor sub-pixel fit (their shifts are less precise)")

    if rows != cols:
        n_rows = len(range(margin, rows - margin - 1, step))
        n_cols = len(range(margin, cols - margin - 1, step))
        result = {key: value[:n_rows, :n_cols] for key, value in result.items()}
    return result


def _limits(img, symmetric=False):
    finite = img[np.isfinite(img)]
    if finite.size == 0:
        return 0.0, 1.0
    lo, hi = np.percentile(finite, [1, 99])
    if symmetric:
        lo, hi = -max(abs(lo), abs(hi)), max(abs(lo), abs(hi))
    if lo == hi:
        hi = lo + 1e-6
    return float(lo), float(hi)


def _save_overview(panels, path):
    fig = Figure(figsize=(5 * len(panels), 5), layout="constrained")
    FigureCanvasAgg(fig)
    axes = fig.subplots(1, len(panels), squeeze=False)[0]
    for ax, (label, img, cmap, symmetric) in zip(axes, panels):
        lo, hi = _limits(img, symmetric)
        im = ax.imshow(img, cmap=cmap, vmin=lo, vmax=hi, interpolation="nearest")
        ax.set_title(label, fontsize=10)
        ax.set_xticks([])
        ax.set_yticks([])
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.suptitle("Single-exposure UMPA")
    fig.savefig(path, dpi=150)


def run(reference_image, sample_image, save_dir, window, step, max_shift):
    """UMPA transmission, dark-field and shifts. Saves four TIFFs plus umpa_overview.png."""
    save_dir = os.path.abspath(save_dir)
    os.makedirs(save_dir, exist_ok=True)

    ref = _load(reference_image)
    sam = _load(sample_image)
    if ref.shape != sam.shape:
        raise ValueError(f"Reference and sample images have different shapes: {ref.shape} vs {sam.shape}")
    c = CROP_EDGE
    if c > 0:
        ref = ref[c:-c, c:-c]
        sam = sam[c:-c, c:-c]
    print(f"Image shape after cropping: {ref.shape}")

    margin = window + max_shift
    n_rows = len(range(margin, ref.shape[0] - margin - 1, step))
    n_cols = len(range(margin, ref.shape[1] - margin - 1, step))
    print(f"UMPA: window = {2 * window + 1} px, step = {step}, max shift = {max_shift} px. "
          f"Output will be {n_rows} x {n_cols} (every {step} px). This can take a while.")

    result = _match(sam, ref, window, step, max_shift)

    outputs = {"transmission": result["T"], "darkfield": result["df"],
               "dx": result["dx"], "dy": result["dy"]}
    for name, data in outputs.items():
        tiff.imwrite(os.path.join(save_dir, f"umpa_{name}.tiff"), data.astype(np.float32))

    _save_overview([
        ("Transmission", result["T"], "viridis", False),
        ("Dark-field (visibility ratio)", result["df"], "viridis", False),
        ("dx shift (px)", result["dx"], "coolwarm", True),
        ("dy shift (px)", result["dy"], "coolwarm", True),
    ], os.path.join(save_dir, "umpa_overview.png"))

    print(f"Done. Results in: {save_dir}")