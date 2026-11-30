"""calibration-before-after.png (calibration.md 2.9): the 56 taxels of the
line test before calibration (raw counts, envelope of the fitted curves) and
after (every measurement converted count -> N -> standard count, with each
taxel's line fit). Prints the 10th-90th percentile spread at 20 N, quoted in
2.9."""

import numpy as np

from common import fit, model, plt, points, read_csv, save, std, to_newtons

RAW, CAL = "#e76624", "#257de0"
TAX = [(pad, t) for pad in (0, 1) for t in range(28)]

rows = read_csv("calibration_points.csv")
P = {pt: points("line", *pt, rows) for pt in TAX}
FITS = {pt: fit(*P[pt]) for pt in TAX}
pts = np.array([(F, c, std(to_newtons(FITS[pt], c))) for pt in TAX for F, c in zip(*P[pt])])

# Before: the fitted raw curve of every taxel, up to the force it was measured to
Fg = np.linspace(0.5, 39, 120)
before = []
for F in Fg:
    v = np.array([model(FITS[pt], F) for pt in TAX if F <= FITS[pt]["f_max"] * 1.001])
    if len(v) == len(TAX):
        before.append((F, *np.percentile(v, [0, 10, 50, 90, 100])))
before = np.array(before)


def spread(v):
    """Half the 10th-90th percentile range, in % of the median."""
    p10, med, p90 = np.percentile(v, [10, 50, 90])
    return 100 * (p90 - p10) / 2 / med


raw20 = np.array([model(FITS[pt], 20) for pt in TAX])
near = np.abs(pts[:, 0] - 20) < 2.5
print(f"at 20 N per taxel: before ±{spread(raw20):.0f} % (fitted curves), "
      f"after ±{spread(pts[near, 2] / std(pts[near, 0])):.0f} % (measurements 17.5-22.5 N, ratio to the standard)")

fig, axs = plt.subplots(1, 2, figsize=(10, 4.3), dpi=150, sharey=True)
Fx = np.linspace(0, 40, 300)
n = len(pts)
ax = axs[0]
ax.fill_between(before[:, 0], before[:, 1], before[:, 5], color=RAW, alpha=.15, lw=0, label="Min–max of the fitted curves")
ax.fill_between(before[:, 0], before[:, 2], before[:, 4], color=RAW, alpha=.30, lw=0, label="10th–90th percentile")
ax.plot(before[:, 0], before[:, 3], color=RAW, lw=2, label="Median")
ax.scatter(pts[:, 0], pts[:, 1], s=5, color=RAW, alpha=.45, lw=0, zorder=3, label=f"Measurements ({n})")
ax = axs[1]
ax.scatter(pts[:, 0], pts[:, 2], s=5, color=CAL, alpha=.45, lw=0, zorder=3, label=f"Measurements ({n})")
for ax, title in ((axs[0], "Before: raw counts"), (axs[1], "After: standard counts")):
    ax.plot(Fx, std(Fx), color="black", lw=1.6, ls="--", label="Standard 1200·F / (F + 6)")
    ax.set_xlim(0, 40); ax.set_ylim(0, 1700)
    ax.set_xlabel("Force per taxel (N)")
    ax.set_title(title, fontsize=10, loc="left", fontweight="bold")
    ax.grid(alpha=.25)
    ax.legend(frameon=False, loc="lower right", fontsize=8.5, markerscale=3)
axs[0].set_ylabel("Count")
fig.suptitle("All 56 taxels of both fingers, line test (one row of 4 taxels per grip)", fontsize=10.5, x=0.01, ha="left")
fig.tight_layout()
save(fig, "calibration-before-after.png")
