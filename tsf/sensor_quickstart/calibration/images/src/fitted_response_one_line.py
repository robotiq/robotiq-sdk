"""fitted-response-one-line.png (calibration.md 2.2): spread of the fitted
response over the 28 taxels of pad 0, line test. At each force: median,
10th-90th percentile and min-max of the 28 fitted curves, up to the highest
force every taxel was measured at."""

import numpy as np

from common import fit, model, plt, points, read_csv, save

COLOR = "#1a9e77"

rows = read_csv("calibration_points.csv")
fits = [fit(*points("line", 0, t, rows)) for t in range(28)]
f_top = min(f["f_max"] for f in fits)
F = np.linspace(0, f_top, 200)
q = np.percentile([model(f, F) for f in fits], [0, 10, 50, 90, 100], axis=0)

fig, ax = plt.subplots(figsize=(5.6, 4.0), dpi=150)
ax.fill_between(F, q[0], q[4], color=COLOR, alpha=.18, lw=0, label="Min–max")
ax.fill_between(F, q[1], q[3], color=COLOR, alpha=.40, lw=0, label="10th–90th percentile")
ax.plot(F, q[2], color=COLOR, lw=2.4, label="Median")
ax.set_xlim(0, np.ceil(f_top / 5) * 5)
ax.set_ylim(0, np.ceil(q[4].max() / 200) * 200)
ax.set_xlabel("Force per loaded taxel (N)")
ax.set_ylabel("Fitted count")
ax.set_title(f"Fitted response of the {len(fits)} taxels of one finger, line test", fontsize=10, loc="left")
ax.grid(color="#e6e6ea", lw=.8)
ax.set_axisbelow(True)
ax.legend(loc="lower right", frameon=False)
fig.tight_layout()
save(fig, "fitted-response-one-line.png")
