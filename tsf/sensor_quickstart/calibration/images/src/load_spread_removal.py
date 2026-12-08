"""load-spread-removal.png (calibration.md 2.12): counts of one pad with line 3
pressed, in % of the line taxel of the same column, before and after the
load spread is removed (calibrated_counts.remove_spread(), with the S_m2 ...
S_p2 of the sensor's calibration file). Median over the line-3 grips of
speeds 75 to 250. Prints the medians of both fingers."""

import sys
from types import SimpleNamespace

import numpy as np

from common import IMAGES, plt, read_csv, save

sys.path.insert(0, str(IMAGES.parent))
import calibrated_counts as cc  # noqa: E402

LINE, PAD = 3, 0
spread = {(int(r["pad"]), int(r["taxel"])): tuple(float(r[k]) for k in ("S_m2", "S_m1", "S_p1", "S_p2"))
          for r in read_csv("spread_coefs_tsf85.csv")}
cal = SimpleNamespace(taxels=[SimpleNamespace(spread=spread[(p, t)]) for p in (0, 1) for t in range(28)])

before, after = [], []
for r in read_csv("spread_line3_grips.csv"):
    m = [float(r[f"f{p}_t{t}"]) for p in (0, 1) for t in range(28)]
    c = cc.remove_spread(m, cal)
    for out, v in ((before, m), (after, c)):
        v = np.array(v).reshape(2, 7, 4)
        out.append(100 * v / v[:, LINE:LINE + 1, :])     # % of the line taxel of the same column
before, after = np.median(before, axis=0), np.median(after, axis=0)

fig, axes = plt.subplots(1, 2, figsize=(5.2, 4.3), dpi=150)
for ax, g, title in zip(axes, (before[PAD], after[PAD]), ("Counts read", "Load spread removed")):
    for row in range(7):
        for col in range(4):
            v = g[row, col]
            line = row == LINE
            face = "#257de0" if line else plt.cm.Blues(min(1, max(0, v) / 40) * .6 + .05)
            ax.add_patch(plt.Rectangle((col, 6 - row), .92, .92, facecolor=face, edgecolor="#9ca3af", lw=.6))
            ax.text(col + .46, 6 - row + .46, f"{v:.0f}" if abs(v) >= .5 else "0", ha="center", va="center",
                    fontsize=9, color="white" if line else "#111827", fontweight="bold" if line else None)
    ax.set_xlim(-.1, 4); ax.set_ylim(-.1, 7)
    ax.set_aspect("equal"); ax.axis("off")
    ax.set_title(title, fontsize=10, fontweight="bold")
    for row in range(7):
        ax.text(-.15, 6 - row + .46, f"row {row}", ha="right", va="center", fontsize=8, color="#4b5563")
fig.suptitle(f"One pad, line {LINE} pressed: count of each taxel, in % of\nthe line taxel of its column",
             fontsize=9, color="#374151")
fig.text(.5, .02, "Row 0 at the fingertip. Median of 40 grips at speeds 75 to 250, one TSF85.",
         ha="center", fontsize=8, color="#6b7280")
fig.tight_layout(rect=(0, .04, 1, .93))
save(fig, "load-spread-removal.png")

for p in (0, 1):
    print(f"finger {p}, before:\n{np.round(before[p]).astype(int)}\nafter:\n{np.round(after[p], 1)}")
