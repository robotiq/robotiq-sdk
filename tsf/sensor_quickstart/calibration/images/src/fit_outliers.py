"""fit-outliers.png (calibration.md 2.8): the outlier rule on one taxel of a
static signal calibrator session (one-line plan, 10 repeats): first fit, gap
of each point to it, the 4 sigma limit, the points left out and the final
fit."""

import numpy as np

from common import an, fit, model, plt, read_csv, save

BLUE, PT, GREY, RED = "#1f7ae0", "#7fb2ef", "#6b6f80", "#d64545"

rows = read_csv("calibrator_points_pad0_taxel13.csv")
F = np.array([float(r["force_per_taxel_N"]) for r in rows])
y = np.array([float(r["count"]) for r in rows])
f1, f0, s, k = fit(F, y, details=True)
res = y - model(f0, F)
mad = s / 1.4826
lim = an.OUTLIER_SIGMAS * s

plt.rcParams.update({"font.size": 11, "axes.grid": True, "grid.color": "#e6e6ea", "axes.axisbelow": True})
x = np.linspace(0, 33, 600)
m0 = model(f0, x)
fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.5), dpi=100)
a1.fill_between(x, m0 - lim, m0 + lim, color=BLUE, alpha=.12, lw=0, label="Kept zone: first fit ± 4σ")
a1.plot(x, m0, color=GREY, lw=1.4, ls="--", label="1. First fit, all points")
a1.scatter(F[k], y[k], s=22, color=PT, edgecolor="white", lw=.6, zorder=3, label=f"Kept points ({k.sum()})")
a1.scatter(F[~k], y[~k], s=36, color=RED, marker="x", lw=1.7, zorder=4, label=f"Left out ({(~k).sum()})")
a1.plot(x, model(f1, x), color=BLUE, lw=2.4, label="3. Final fit, kept points")
a1.set_title("Finger 0, taxel 13, one-line data", fontsize=11.5, loc="left")
a1.legend(loc="lower right", frameon=False, fontsize=9.5)
a1.set_xlim(0, 33); a1.set_ylim(0, 1250)
a1.set_xlabel("Force per loaded taxel F (N)"); a1.set_ylabel("Taxel count")
a2.axhspan(-lim, lim, color=BLUE, alpha=.12, lw=0)
a2.scatter(F[k], res[k], s=22, color=PT, edgecolor="white", lw=.6, zorder=3)
a2.scatter(F[~k], res[~k], s=36, color=RED, marker="x", lw=1.7, zorder=4)
a2.axhline(0, color=GREY, lw=1.4, ls="--")
for sg in (1, -1):
    a2.axhline(sg * lim, color=RED, lw=1.2)
a2.text(32.6, lim + 3, f"+4σ = +{lim:.0f}", ha="right", va="bottom", fontsize=9.5, color=RED)
a2.text(32.6, -lim - 3, f"−4σ = −{lim:.0f}", ha="right", va="top", fontsize=9.5, color=RED)
a2.text(32.6, -128, f"median distance of the gaps to their median = {mad:.0f} counts\n"
                    f"σ = 1.4826 × {mad:.0f} = {s:.0f} counts (at least {an.OUTLIER_FLOOR:.0f})\nlimit = 4σ = {lim:.0f} counts",
        ha="right", va="center", fontsize=9.5, color="#333",
        bbox=dict(boxstyle="round,pad=.45", fc="white", ec="#cfd2da"))
a2.set_title("2. Gap of each point to the first fit", fontsize=11.5, loc="left")
a2.set_xlim(0, 33); a2.set_ylim(-160, 110)
a2.set_xlabel("Force per loaded taxel F (N)"); a2.set_ylabel("Count − first fit (counts)")
fig.tight_layout()
save(fig, "fit-outliers.png", facecolor="white")
