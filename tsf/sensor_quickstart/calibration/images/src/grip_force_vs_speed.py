"""grip-force-vs-speed.png (calibration.md 2.3): grip force of the 2F-85 with
TSF fingers against the speed parameter rSP, at force parameter 0, every grip
of the three load-cell tests. Line: median per rSP; band: 10th-90th
percentile; dots: each grip."""

import collections

import numpy as np

from common import plt, read_csv, save

BLUE, GREY = "#257de0", "#6b7280"

pts = [(int(r["speed_request"]), float(r["grip_force_N"])) for r in read_csv("grip_force_points.csv")]
pts = [(s, G) for s, G in pts if s <= 250]
by = collections.defaultdict(list)
for s, G in pts:
    by[s].append(G)
x = sorted(by)
med = [np.median(by[s]) for s in x]

fig, ax = plt.subplots(figsize=(6.6, 3.6), dpi=150)
ax.fill_between(x, [np.quantile(by[s], .1) for s in x], [np.quantile(by[s], .9) for s in x],
                color=BLUE, alpha=.18, lw=0, label="10th–90th percentile")
rng = np.random.default_rng(1)
p = np.array(pts)
ax.scatter(p[:, 0] + rng.uniform(-1.2, 1.2, len(p)), p[:, 1], s=5, color=BLUE, alpha=.25, lw=0, label="Each grip")
ax.plot(x, med, color=BLUE, lw=2, marker="o", ms=4, mfc="white", label="Median")
for s, m in zip(x, med):
    if s in (0, 50, 100, 150, 200, 250):
        ax.annotate(f"{m:.0f}", (s, m), xytext=(-4, 9), textcoords="offset points", ha="right", fontsize=8.5)
ax.set_xlim(-5, 258); ax.set_ylim(0, 150); ax.set_xticks(range(0, 251, 50))
ax.set_xlabel("Speed parameter rSP (0–255)")
ax.set_ylabel("Grip force (N)")
ax.set_title("Force parameter 0, TSF fingers, load cell: flat up to rSP 50, then about 0.5 N per step",
             fontsize=9.5, loc="left", color="#374151")
ax.grid(alpha=.25)
ax.legend(frameon=False, loc="upper left", fontsize=8.5)
fig.tight_layout()
save(fig, "grip-force-vs-speed.png")
