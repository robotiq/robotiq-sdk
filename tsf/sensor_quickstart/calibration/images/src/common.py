"""Shared helpers of the figure scripts: data loading, the calibrator's fit
(calibration.md 2.1 and 2.8) and the standard curve (2.9)."""

import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
IMAGES = HERE.parent
sys.path.insert(0, str(IMAGES.parent / "static_signal_calibrator"))
import analysis as an  # noqa: E402

plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})


def read_csv(name):
    """Rows of a data file of this folder ('#' lines are comments)."""
    with open(HERE / name, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(l for l in fh if not l.startswith("#")))


def header(name):
    """The comment line of a data file."""
    with open(HERE / name, encoding="utf-8") as fh:
        return fh.readline().lstrip("# ").strip()


def points(test, pad, taxel, rows=None):
    """Force per loaded taxel and count of one taxel, for 'line' or 'full pad'."""
    rows = rows if rows is not None else read_csv("calibration_points.csv")
    sel = [r for r in rows if r["test"] == test and int(r["pad"]) == pad and int(r["taxel"]) == taxel]
    F = np.array([float(r["grip_force_N"]) / int(r["loaded_taxels"]) for r in sel])
    c = np.array([float(r["count"]) for r in sel])
    return F, c


def model(f, F):
    return an.model(f["Cmax"], f["K"], F)


def fit(F, c, details=False):
    """The calibrator's fit: first fit, points beyond 4 sigma left out, fit
    again (analysis.fit_all). With details: also the first fit, sigma and the
    kept mask."""
    f0 = an.fit_taxel(F, c)
    gap = c - model(f0, F)
    sigma = max(an.OUTLIER_FLOOR, 1.4826 * float(np.median(np.abs(gap - np.median(gap)))))
    keep = np.abs(gap) <= an.OUTLIER_SIGMAS * sigma
    f = an.fit_taxel(F[keep], c[keep]) if not keep.all() and keep.sum() >= an.MIN_POINTS else f0
    return (f, f0, sigma, keep) if details else f


def fit_k6(F, c):
    """Fit with K fixed at the standard 6 N (calibration.md 2.11): only Cmax is
    fitted (closed form), with the same outlier step as fit()."""
    F, c = np.asarray(F, dtype=float), np.asarray(c, dtype=float)
    h = F / (F + 6)
    C = (h @ c) / (h @ h)
    gap = c - C * h
    sigma = max(an.OUTLIER_FLOOR, 1.4826 * float(np.median(np.abs(gap - np.median(gap)))))
    keep = np.abs(gap) <= an.OUTLIER_SIGMAS * sigma
    if not keep.all() and keep.sum() >= an.MIN_POINTS:
        C = (h[keep] @ c[keep]) / (h[keep] @ h[keep])
    return {"Cmax": float(C), "K": 6.0}


def to_newtons(f, c):
    """Count to force with the fitted formula of a taxel (2.9, step 1)."""
    c = np.minimum(np.asarray(c, dtype=float), f["Cmax"] * (1 - 1e-9))
    return f["K"] * np.maximum(c, 0) / (f["Cmax"] - c)


def std(F):
    """The standard response, the same for every taxel (2.9, step 2)."""
    return 1200 * np.asarray(F, dtype=float) / (np.asarray(F, dtype=float) + 6)


def save(fig, name, **kw):
    out = IMAGES / name
    fig.savefig(out, **kw)
    print(out.name)
