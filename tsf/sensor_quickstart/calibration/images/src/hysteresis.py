"""Hysteresis figures (calibration.md 2.1), from one load/unload cycle per
taxel pressed with a force gauge.

- hysteresis-median-v2.png: median loading and unloading over the 28 taxels of
  one pad, smoothed with the loading and unloading models.
- hysteresis-loading-fit.png, hysteresis-unloading-fit.png: one cycle of
  taxel T18 (the median hysteresis of the pad) with the fitted loading model,
  then with the unloading model too (same hyperbola, smaller half-force K_u,
  anchored at the peak).
- hysteresis-rate.png: taxel T18 cycled at 1, 5 and 50 N/s."""

import numpy as np

from common import plt, read_csv, save

BLUE, PINK, GREY = "#257de0", "#d6488a", "#6b7280"
TITLE = dict(fontsize=9.5, loc="left", color="#374151")

rows = read_csv("hysteresis_loops.csv")


def branch(test, branch, taxel=None, rate=None):
    sel = [r for r in rows if r["test"] == test and r["branch"] == branch
           and (taxel is None or r["taxel"] == taxel)
           and (rate is None or r["rate_target_Nps"] == rate)]
    return np.array([float(r["force_N"]) for r in sel]), np.array([float(r["count"]) for r in sel])


def h(F, K):
    F = np.maximum(F, 0)
    return F / (F + K)


def fit_loading(F, c):
    """Hyperbola c = A F/(F+K): K on a log grid, A in closed form."""
    best = None
    for K in np.geomspace(0.1, 100, 600):
        x = h(F, K)
        A = (x @ c) / (x @ x)
        err = np.sqrt(np.mean((c - A * x) ** 2))
        if best is None or err < best[0]:
            best = (err, A, K)
    return best[1], best[2]


def fit_unloading(F, c, Fp, Cp):
    """K_u of c = Cp h(F; K_u)/h(Fp; K_u), on the same log grid."""
    Ks = np.geomspace(0.1, 100, 600)
    err = [np.sqrt(np.mean((c - Cp * h(F, K) / h(Fp, K)) ** 2)) for K in Ks]
    return Ks[int(np.argmin(err))]


def style(ax, xmax=65):
    ax.set_xlim(0, xmax); ax.set_ylim(0, None)
    ax.set_xlabel("Force on the taxel (N)")
    ax.set_ylabel("Taxel count")
    ax.grid(alpha=.25)
    ax.legend(frameon=False, loc="lower right", fontsize=8)


# median of the pad, smoothed with the models
taxels = sorted({r["taxel"] for r in rows if r["test"] == "pad survey"})
G = np.linspace(0, 55, 221)
med = {}
for b in ("load", "unload"):
    per = []
    for t in taxels:
        F, c = branch("pad survey", b, t)
        o = np.argsort(F)
        per.append(np.interp(G, F[o], c[o]))
    med[b] = np.median(per, axis=0)
A, K_l = fit_loading(G, med["load"])
Fp, Cp = G[-1], med["unload"][-1]
K_u = fit_unloading(G, med["unload"], Fp, Cp)
cl, cu = A * h(G, K_l), Cp * h(G, K_u) / h(Fp, K_u)
fig, ax = plt.subplots(figsize=(6.6, 3.9), dpi=150)
ax.fill_between(G, cl, cu, color=GREY, alpha=.12, lw=0)
ax.plot(G, cl, color=BLUE, lw=2, label="Loading")
ax.plot(G, cu, color=PINK, lw=2, ls="--", label="Unloading")
ax2 = ax.twinx()
ax2.plot(G, (cu - cl) / Cp * 100, color=GREY, lw=2, label="Hysteresis (right axis)")
ax2.set_ylim(0, 100)
ax2.set_ylabel("Hysteresis (% of count range)", color=GREY)
ax2.tick_params(axis="y", colors=GREY)
ax2.spines["right"].set_visible(True)
ax2.spines["right"].set_color(GREY)
ax.set_title(f"Median of the {len(taxels)} taxels of one pad", **TITLE)
style(ax, 56)
h1, l1 = ax.get_legend_handles_labels()
h2, l2 = ax2.get_legend_handles_labels()
ax.legend(h1 + h2, l1 + l2, frameon=False, loc="center right", fontsize=8)
fig.tight_layout()
save(fig, "hysteresis-median-v2.png")

# example: taxel T18, the median hysteresis of the pad
Fl, cl = branch("pad survey", "load", "D0_T18")
Fu, cu = branch("pad survey", "unload", "D0_T18")
A, K_l = fit_loading(Fl, cl)
Fp, Cp = Fu[0], cu[0]
K_u = fit_unloading(Fu, cu, Fp, Cp)
G = np.linspace(0, Fp, 300)
for name, with_unloading in (("hysteresis-loading-fit.png", False), ("hysteresis-unloading-fit.png", True)):
    fig, ax = plt.subplots(figsize=(6.6, 3.9), dpi=150)
    ax.scatter(Fl, cl, s=7, color=BLUE, alpha=.35, lw=0, label="Loading (measured)")
    if with_unloading:
        ax.scatter(Fu, cu, s=7, color=PINK, alpha=.35, lw=0, label="Unloading (measured)")
    ax.plot(G, A * h(G, K_l), color=BLUE, lw=2, label=f"Loading model, K = {K_l:.1f} N")
    if with_unloading:
        ax.plot(G, Cp * h(G, K_u) / h(Fp, K_u), color=PINK, lw=2, ls="--",
                label=f"Unloading model, $K_u$ = {K_u:.1f} N")
        ax.plot([Fp], [Cp], "o", ms=9, mfc="none", mec=PINK, mew=1.8)
        ax.annotate("peak ($F_p$, $C_p$)", (Fp, Cp), xytext=(-8, -18), textcoords="offset points", ha="right", fontsize=8.5)
    ax.set_title("One taxel: loading and unloading models" if with_unloading else "One taxel: loading model", **TITLE)
    style(ax)
    ax.set_ylim(0, 1250)
    fig.tight_layout()
    save(fig, name)

# loading rate
fig, ax = plt.subplots(figsize=(6.6, 3.9), dpi=150)
for b, col, ls, name in (("load", BLUE, "-", "Loading"), ("unload", PINK, "--", "Unloading")):
    for rate, alpha in (("1.0", .35), ("5.0", .65), ("50.0", 1)):
        F, c = branch("speed", b, rate=rate)
        ax.plot(F, c, color=col, lw=1.8, ls=ls, alpha=alpha, label=f"{name} {float(rate):g} N/s")
ax.set_title("Faster loading reads a bit lower; unloading barely moves", **TITLE)
style(ax)
fig.tight_layout()
save(fig, "hysteresis-rate.png")
