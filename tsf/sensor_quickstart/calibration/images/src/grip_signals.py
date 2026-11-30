"""grip-timing-v2.png and release-baseline-v2.png (calibration.md 2.4): one
line-test grip (line 3, speed 255, force 255) against time.

Line counts: sum of the 4 loaded taxels minus the open-finger baseline. Force
and counts are in % of their end-of-hold value, the mean over the last 0.5 s
before the open command. Contact: the first probe force above 2 N after the
close command. Release: the first probe force below 2 N after the open
command."""

import re

import numpy as np

from common import header, plt, read_csv, save

NAME = "grip_signals_L3_S255_F255_r1.csv"
THRESHOLD_N = 2.0
C_F, C0, C1 = "#257de0", "#e0662a", "#0f9d76"

marks = {k: float(v) for k, v in re.findall(r"(t_\w+)=(\d+\.\d+)", header(NAME))}
t_close, t_det, t_open = marks["t_close"], marks["t_detection"], marks["t_open"]
rows = read_csv(NAME)
t = np.array([float(r["t_s"]) for r in rows])
sig = {k: np.array([float(r[k]) for r in rows]) for k in ("force_N", "line_f0", "line_f1")}
end = (t >= t_open - 0.5) & (t <= t_open)
pct = {k: 100 * v / v[end].mean() for k, v in sig.items()}
t_contact = t[np.argmax((sig["force_N"] > THRESHOLD_N) & (t > t_close))]
t_release = t[np.argmax((sig["force_N"] < THRESHOLD_N) & (t > t_open))]


def curves(ax, t0, lo, hi):
    w = (t - t0 >= lo) & (t - t0 <= hi)
    ax.plot(t[w] - t0, pct["force_N"][w], color=C_F, lw=2, label="Grip force")
    ax.plot(t[w] - t0, pct["line_f0"][w], color=C0, lw=2, label="Line counts, finger 0")
    ax.plot(t[w] - t0, pct["line_f1"][w], color=C1, lw=2, label="Line counts, finger 1")


# ---- impact and hold
fig, ax = plt.subplots(figsize=(10, 4.4), dpi=150)
curves(ax, t_contact, -0.5, t_open - t_contact)
ax.axhline(100, color="#9ca3af", lw=.8, ls="--")
ax.axvline(t_close - t_contact, color="#374151", lw=.9, ls=":")
ax.text(t_close - t_contact - .04, 60, "close command", fontsize=8, color="#374151", rotation=90, ha="right", va="center")
ax.axvline(t_det - t_contact, color="#374151", lw=.9, ls=":")
ax.text(t_det - t_contact + .05, 60, f"object detected (gOBJ = 2), +{t_det - t_contact:.2f} s", fontsize=8, color="#374151")
ax.axvspan(0, 0.2, color="#f59e0b", alpha=.15, lw=0)
ax.text(0.23, 4, "~0.2 s rise", ha="left", fontsize=8.5, color="#92400e")
ax.axvspan(t_open - 0.5 - t_contact, t_open - t_contact, color="#6b7280", alpha=.15, lw=0)
ax.text(t_open - 0.25 - t_contact, 122, "end-of-hold\nwindow", ha="center", va="top", fontsize=8, color="#374151")
ax.set_xlim(-0.5, 5.2); ax.set_ylim(0, 125)
ax.set_xticks(np.arange(-0.5, 5.5, 0.5))
ax.set_xlabel("Time after contact (s)"); ax.set_ylabel("% of end-of-hold value")
ax.grid(alpha=.25)
ax.legend(frameon=False, loc="lower right", fontsize=8.5)
ax.set_title("Force peaks at contact then relaxes; counts rise in ~0.2 s with no peak, then creep up slowly",
             loc="left", fontsize=10, fontweight="bold")
fig.suptitle("One grip, line 3, speed 255 / force 255, 5 s hold. Line counts: sum of the 4 loaded taxels minus "
             "the open-finger baseline.", fontsize=9, x=0.01, ha="left", color="#4b5563")
fig.tight_layout()
save(fig, "grip-timing-v2.png")

# ---- release
fig, ax = plt.subplots(figsize=(7, 4.0), dpi=150)
curves(ax, t_release, -0.3, 4.5)
ax.set_ylim(-5, 105); ax.set_ylabel("% of end-of-hold value")
ax.set_title("Release: force drops at once, counts decay over ~1.5 s", loc="left", fontsize=10, fontweight="bold")
ax.legend(frameon=False, loc="upper right", fontsize=8.5)
ax.axvline(t_open - t_release, color="#374151", lw=.9, ls=":")
ax.axvline(1.5, color="#b45309", lw=1.2, ls="--")
ax.set_xlim(-0.3, 4.5)
ax.set_xlabel("Time after release (s)")
ax.grid(alpha=.25)
ax.text(0.25, 75, "open command", fontsize=8, color="#374151")
ax.text(1.55, 30, "1.5 s: median return\nto the baseline", fontsize=8, color="#b45309")
fig.suptitle("One grip, line 3, speed 255 / force 255. Release = probe force below 2 N.",
             fontsize=9, x=0.01, ha="left", color="#4b5563")
fig.tight_layout()
save(fig, "release-baseline-v2.png")
