"""grip-force-vs-speed.png (calibration.md 2.3): grip force of the 2F-85 with
TSF fingers against the speed parameter rSP, at force parameter 0, measured by
a load cell between the two socks. Two tests, kept apart: the line test (one
curve per line, L0 to L6, mean of the 2 repeats) and the full-pad test
(config F1 of the split-sock test). Prints the numbers quoted in the text."""

import collections

import numpy as np

from common import plt, read_csv, save

LINE_COLORS = plt.cm.Greens(np.linspace(.35, .95, 7))
FULL = "#f47230"

line = collections.defaultdict(lambda: collections.defaultdict(list))   # line -> speed -> forces
full = collections.defaultdict(list)                                     # speed -> forces
for r in read_csv("grip_force_points.csv"):
    s, G = int(r["speed_request"]), float(r["grip_force_N"])
    if r["test"] == "line":
        line[r["config"]][s].append(G)
    elif r["test"] == "split sock" and r["config"] == "F1":
        full[s].append(G)

fig, ax = plt.subplots(figsize=(6.6, 3.8), dpi=150)
for (name, d), col in zip(sorted(line.items()), LINE_COLORS):
    x = sorted(d)
    ax.plot(x, [np.mean(d[s]) for s in x], color=col, lw=1.4, marker="o", ms=3, label=f"Line test, {name}")
x = sorted(full)
ax.plot(x, [np.mean(full[s]) for s in x], color=FULL, lw=2, ls="--", marker="s", ms=3.5, label="Full-pad test")
ax.set_xlim(-5, 262); ax.set_ylim(0, 160); ax.set_xticks([0, 50, 100, 150, 200, 255])
ax.set_xlabel("Speed parameter rSP (0–255)")
ax.set_ylabel("Grip force (N)")
ax.set_title("Force parameter 0, TSF fingers, load cell between the socks (mean of 2 grips)",
             fontsize=9.5, loc="left", color="#374151")
ax.grid(alpha=.25)
ax.legend(frameon=False, loc="upper left", fontsize=7.5, ncol=2)
fig.tight_layout()
save(fig, "grip-force-vs-speed.png")

for s in (0, 50, 100, 200, 255):
    per_line = [np.mean(line[n][s]) for n in sorted(line)]
    rep = np.median([abs(v[0] - v[1]) / np.mean(v) for n in line for v in [line[n][s]] if len(v) == 2]) * 100
    print(f"rSP {s}: line L0..L6 {per_line[0]:.0f} to {per_line[-1]:.0f} N (median {np.median(per_line):.0f}), "
          f"repeat diff {rep:.1f} %, full pad {np.mean(full[s]):.0f} N")
