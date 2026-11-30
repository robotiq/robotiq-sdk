"""full-pad-vs-line-mismatch-v2.png (calibration.md 2.10.1): full-pad and
line points with their fits for three taxels that read lower, the same and
higher under full-pad loading, each with a pad map showing its location."""

import sys

import numpy as np

from common import fit, model, plt, points, read_csv, save

sys.stdout.reconfigure(encoding="utf-8")
C_FULL, C_LINE = "#8459d1", "#e0662a"
CASES = [((0, 0), "Reads lower under the full pad"),
         ((0, 13), "Full pad and line agree"),
         ((1, 23), "Reads higher under the full pad")]

rows = read_csv("calibration_points.csv")
fig, axs = plt.subplots(1, 3, figsize=(12, 4.2), dpi=150, sharey=True)
for ax, ((pad, t), title) in zip(axs, CASES):
    Ff, yf = points("full pad", pad, t, rows)
    Fl, yl = points("line", pad, t, rows)
    pf, pl = fit(Ff, yf), fit(Fl, yl)
    ratio = model(pf, 4.2) / model(pl, 4.2)
    print(f"finger {pad} taxel {t}: full pad / line at 4.2 N = {ratio:.2f}")
    ax.scatter(Fl, yl, s=14, color=C_LINE, alpha=.6, lw=0, label="Line indentation")
    ax.scatter(Ff, yf, s=14, color=C_FULL, alpha=.7, lw=0, label="Full-pad indentation")
    for p, col, Fd, name in ((pf, C_FULL, Ff, "Full-pad fit"), (pl, C_LINE, Fl, "Line fit")):
        x_in = np.linspace(Fd.min(), Fd.max(), 200)
        ax.plot(x_in, model(p, x_in), color=col, lw=2.2, label=name)
        x_out = np.linspace(0, 40, 400)
        ax.plot(x_out, model(p, x_out), color=col, lw=1.2, ls=":")
    ax.axvline(4.2, color="#9ca3af", lw=.8, ls="--")
    ax.set_title(title, loc="left", fontsize=10, fontweight="bold", pad=18)
    ax.text(0, 1.015, f"Finger {pad}, taxel {t} (row {t >> 2}) · full pad / line = {ratio:.2f} at 4.2 N",
            transform=ax.transAxes, fontsize=8.5, color="#4b5563")
    # pad map: 4 columns x 7 rows, row 0 at the top, the taxel highlighted
    ins = ax.inset_axes([0.82, 0.68, 0.16, 0.27])
    for tt in range(28):
        r, c = tt >> 2, tt & 3
        ins.add_patch(plt.Rectangle((c + .08, 6 - r + .08), .84, .84, fc="#111827" if tt == t else "#e5e7eb", ec="none"))
    ins.set_xlim(0, 4); ins.set_ylim(0, 7); ins.set_aspect("equal")
    ins.set_xticks([]); ins.set_yticks([0.5 + i for i in range(7)], [str(6 - i) for i in range(7)], fontsize=6.5)
    ins.tick_params(length=0, pad=2, colors="#6b7280")
    for s in ins.spines.values():
        s.set_visible(False)
    ins.set_title(f"Finger {pad}", fontsize=7.5, color="#374151", pad=2)
    ax.set_xlim(0, 40); ax.set_ylim(0, 1700)
    ax.set_xticks(range(0, 45, 5))
    ax.set_xlabel("Force per taxel (N)")
    ax.tick_params(labelleft=True)
    ax.grid(alpha=.25)
axs[0].set_ylabel("Raw count")
axs[0].legend(frameon=False, loc="upper left", fontsize=8.5, markerscale=1.5)
axs[2].text(0.98, 0.04, "Dotted: fit extrapolated outside its data", transform=axs[2].transAxes,
            ha="right", fontsize=8, color="#4b5563")
fig.tight_layout()
save(fig, "full-pad-vs-line-mismatch-v2.png")
