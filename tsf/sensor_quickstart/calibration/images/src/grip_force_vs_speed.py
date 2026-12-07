"""grip-force-vs-speed.png (calibration.md 2.3): grip force of a 2F-85 that
passed its production test, with TSF85 fingers, against the speed parameter
rSP at force parameter 1, measured by a load cell between the two line
indenters: one curve per line, L0 to L6, median of the 5 repeats. Prints the
numbers quoted in the text, and those of the first gripper (failed its
production test, grip_force_points.csv)."""

import collections

import numpy as np

from common import plt, read_csv, save

LINE_COLORS = plt.cm.Greens(np.linspace(.35, .95, 7))

line = collections.defaultdict(lambda: collections.defaultdict(list))   # line -> speed -> forces
for r in read_csv("grip_force_lines_healthy.csv"):
    line[r["config"]][int(r["speed_request"])].append(float(r["grip_force_N"]))
med = {n: {s: float(np.median(v)) for s, v in d.items()} for n, d in line.items()}

fig, ax = plt.subplots(figsize=(6.6, 3.8), dpi=150)
for (name, d), col in zip(sorted(med.items()), LINE_COLORS):
    x = sorted(d)
    ax.plot(x, [d[s] for s in x], color=col, lw=1.4, marker="o", ms=3, label=f"Line {name[1:]}")
ax.set_xlim(-5, 257); ax.set_ylim(0, 200); ax.set_xticks([0, 50, 100, 150, 200, 250])
ax.set_xlabel("Speed parameter rSP (0–255)")
ax.set_ylabel("Grip force (N)")
ax.set_title("2F-85 with TSF85 fingers, force parameter 1, load cell between the indenters (median of 5 grips)",
             fontsize=8.5, loc="left", color="#374151")
ax.grid(alpha=.25)
ax.legend(frameon=False, loc="upper left", fontsize=7.5, ncol=2)
fig.tight_layout()
save(fig, "grip-force-vs-speed.png")

names = sorted(med)
for s in sorted(med["L0"]):
    v = [med[n][s] for n in names]
    rep = np.median([np.std(line[n][s]) / np.mean(line[n][s]) for n in names]) * 100
    print(f"rSP {s}: L0 {v[0]:.0f}, L3 {v[3]:.0f}, L6 {v[-1]:.0f} N, min {min(v):.0f}, max {max(v):.0f}, repeat sd {rep:.1f} %")

old = collections.defaultdict(lambda: collections.defaultdict(list))
for r in read_csv("grip_force_points.csv"):
    if r["test"] == "line":
        old[r["config"]][int(r["speed_request"])].append(float(r["grip_force_N"]))
for s in (100, 200, 255):
    v = [np.mean(old[n][s]) for n in sorted(old)]
    print(f"first gripper, rSP {s}: L0 {v[0]:.0f} to L6 {v[-1]:.0f} N")
