"""calibration-methods-comparison-v12.png (calibration.md 2.10): full-pad and
line points of the 56 taxels, before calibration and after each method:

- M1: full-pad fit, then one gain per taxel so that its curve meets the
  standard at 5 N;
- M2: full-pad fit, then count -> N -> standard count;
- M3: line fit, then count -> N -> standard count;
- M4: line fit with K fixed at 6 N, then one gain per taxel, 1200 / Cmax
  (2.11).

Under each panel: the spread sigma between taxels, per force bin. Prints the
medians below and above 5 N quoted in the table of 2.10."""

import sys

import numpy as np

from common import fit, fit_k6, model, plt, points, read_csv, save, std, to_newtons

sys.stdout.reconfigure(encoding="utf-8")
TAX = [(pad, t) for pad in (0, 1) for t in range(28)]
C_FULL, C_LINE, C_ENV = "#8459d1", "#e0662a", "#4b5563"
EDGES = np.r_[np.arange(0, 5, 0.5), np.arange(5, 42.5, 2.5)]

rows = read_csv("calibration_points.csv")
P = {}
for pt in TAX:
    Ff, yf = points("full pad", *pt, rows)
    Fl, yl = points("line", *pt, rows)
    P[pt] = dict(Ff=Ff, yf=yf, Fl=Fl, yl=yl,
                 all=fit(np.r_[Ff, Fl], np.r_[yf, yl]), full=fit(Ff, yf), line=fit(Fl, yl), k6=fit_k6(Fl, yl))
    P[pt]["gain"] = std(5) / model(P[pt]["full"], 5)


def cat(fn):
    return np.concatenate([fn(P[pt]) for pt in TAX])


Ff, Fl = cat(lambda p: p["Ff"]), cat(lambda p: p["Fl"])
raw_f, raw_l = cat(lambda p: p["yf"]), cat(lambda p: p["yl"])
m1_f, m1_l = cat(lambda p: p["gain"] * p["yf"]), cat(lambda p: p["gain"] * p["yl"])
m2_f, m2_l = cat(lambda p: std(to_newtons(p["full"], p["yf"]))), cat(lambda p: std(to_newtons(p["full"], p["yl"])))
m3_f, m3_l = cat(lambda p: std(to_newtons(p["line"], p["yf"]))), cat(lambda p: std(to_newtons(p["line"], p["yl"])))
m4_f, m4_l = cat(lambda p: 1200 / p["k6"]["Cmax"] * p["yf"]), cat(lambda p: 1200 / p["k6"]["Cmax"] * p["yl"])
print(f"points: full pad {len(Ff)} ({Ff.min():.1f}-{Ff.max():.1f} N per taxel), line {len(Fl)} ({Fl.min():.1f}-{Fl.max():.1f} N)")


def bins(vf, vl, fn):
    Fa, va = np.r_[Ff, Fl], np.r_[vf, vl]
    idx = np.digitize(Fa, EDGES)
    return np.array([(np.median(Fa[idx == b]), *fn(Fa[idx == b], va[idx == b]))
                     for b in np.unique(idx) if (idx == b).sum() >= 16])


def envelope(ax, vf, vl, labels=False):
    e = bins(vf, vl, lambda F, v: np.percentile(v, [0, 10, 50, 90, 100]))
    ax.fill_between(e[:, 0], e[:, 1], e[:, 5], color=C_ENV, alpha=.12, lw=0,
                    label="Min–max of the corrected points" if labels else None)
    ax.fill_between(e[:, 0], e[:, 2], e[:, 4], color=C_ENV, alpha=.22, lw=0, label="10th–90th percentile" if labels else None)
    ax.plot(e[:, 0], e[:, 3], color=C_ENV, lw=2, zorder=4, label="Median" if labels else None)


def scatter(ax, yf, yl):
    ax.scatter(Fl, yl, s=5, color=C_LINE, alpha=.40, lw=0, zorder=3, label=f"Line indentation ({len(Fl)})")
    ax.scatter(Ff, yf, s=5, color=C_FULL, alpha=.50, lw=0, zorder=3, label=f"Full-pad indentation ({len(Ff)})")


Fx = np.linspace(0.02, 40, 600)


def standard(ax):
    ax.plot(Fx, std(Fx), color="black", lw=1.6, ls="--", zorder=5, label="Standard 1200·F / (F + 6)")


fig = plt.figure(figsize=(11.5, 17), dpi=150)
outer = fig.add_gridspec(1, 2, width_ratios=[1.25, 1], wspace=0.22)
a0 = fig.add_subplot(outer[0])
rg = outer[1].subgridspec(4, 1, hspace=0.42)
mains, errs = [a0], [None]
for i in range(4):
    sg = rg[i].subgridspec(2, 1, height_ratios=[3, 1.15], hspace=0.12)
    m = fig.add_subplot(sg[0])
    mains.append(m); errs.append(fig.add_subplot(sg[1], sharex=m))
a1, a2, a3, a4 = mains[1:]

# Before: raw points + envelope of the per-taxel fits on all data
curves = np.array([model(P[pt]["all"], Fx) for pt in TAX])
q = np.percentile(curves, [0, 10, 50, 90, 100], axis=0)
a0.fill_between(Fx, q[0], q[4], color=C_ENV, alpha=.12, lw=0, label="Min–max of the fitted curves")
a0.fill_between(Fx, q[1], q[3], color=C_ENV, alpha=.22, lw=0, label="10th–90th percentile")
a0.plot(Fx, q[2], color=C_ENV, lw=2, zorder=4, label="Median")
scatter(a0, raw_f, raw_l)
a0.set_title("Before calibration: raw counts", loc="left", fontsize=10, fontweight="bold")

envelope(a1, m1_f, m1_l, labels=True)
for pt in TAX:
    a1.plot(Fx, P[pt]["gain"] * model(P[pt]["full"], Fx), color="#0f766e", lw=.6, alpha=.35, zorder=2)
a1.plot([], [], color="#0f766e", lw=1, alpha=.7, label="Gain-adjusted fit of each taxel")
scatter(a1, m1_f, m1_l)
a1.set_title("M1 · full-pad fit, one gain per taxel at 5 N", loc="left", fontsize=10, fontweight="bold")
envelope(a2, m2_f, m2_l); scatter(a2, m2_f, m2_l); standard(a2)
a2.set_title("M2 · full-pad fit, count → N → standard", loc="left", fontsize=10, fontweight="bold")
envelope(a3, m3_f, m3_l); scatter(a3, m3_f, m3_l); standard(a3)
a3.set_title("M3 · line fit, count → N → standard", loc="left", fontsize=10, fontweight="bold")
envelope(a4, m4_f, m4_l); scatter(a4, m4_f, m4_l); standard(a4)
a4.set_title("M4 · line fit with K = 6 N, one gain per taxel", loc="left", fontsize=10, fontweight="bold")

for ax in mains:
    ax.set_xticks(range(0, 45, 5))
    ax.tick_params(labelbottom=False)
    ax.set_xlim(0, 40); ax.set_ylim(0, 1800)
    ax.grid(alpha=.25)
    ax.set_ylabel("Count")
a0.legend(frameon=False, loc="upper left", fontsize=8.5, markerscale=3)
h, l = a1.get_legend_handles_labels()
keep = [i for i, t in enumerate(l) if t.startswith(("Min", "10th", "Median", "Gain"))]
a1.legend([h[i] for i in keep], [l[i] for i in keep], frameon=False, loc="upper left", fontsize=8)
h, l = a2.get_legend_handles_labels()
a2.legend([h[l.index(t)] for t in l if t.startswith("Standard")], [t for t in l if t.startswith("Standard")],
          frameon=False, loc="upper left", fontsize=8)
for ax in (a3, a4):
    ax.text(0.98, 0.06, "Points and envelope as in M1", transform=ax.transAxes, ha="right", fontsize=8, color="#4b5563")

# Spread between taxels at a fixed force: sigma of count / reference, per force bin
med_all = lambda F: np.median([model(P[pt]["all"], F) for pt in TAX], axis=0)


def sigma(vf, vl, ref):
    return bins(vf, vl, lambda F, v: [100 * (v / ref(F)).std() / (v / ref(F)).mean()])


sig = [sigma(raw_f, raw_l, med_all), sigma(m1_f, m1_l, std), sigma(m2_f, m2_l, std), sigma(m3_f, m3_l, std), sigma(m4_f, m4_l, std)]
for name, s in zip(("before", "M1", "M2", "M3", "M4"), sig):
    print(f"{name:6s} sigma: below 5 N {np.median(s[s[:, 0] < 5, 1]):.0f} %, above 5 N {np.median(s[s[:, 0] >= 5, 1]):.0f} %")
for k, (e_ax, s) in enumerate(zip(errs, sig)):
    if e_ax is None:
        continue
    e_ax.plot(sig[0][:, 0], sig[0][:, 1], color="#9ca3af", lw=1.4, ls="--", label="σ before calibration")
    e_ax.plot(s[:, 0], s[:, 1], color="#b91c1c", lw=2, marker="o", ms=3, label="σ after calibration")
    e_ax.set_xlim(0, 40); e_ax.set_ylim(0, 40)
    e_ax.set_xticks(range(0, 45, 5))
    e_ax.grid(alpha=.25)
    e_ax.set_ylabel("Spread σ (%)", fontsize=8.5)
    e_ax.set_xlabel("Force per taxel (N)")
    e_ax.legend(frameon=False, loc="upper right", fontsize=7.5, ncol=2, borderaxespad=0.1)
fig.suptitle(f"56 taxels of one sensor. Full pad: {Ff.min():.1f}–{Ff.max():.1f} N per taxel. "
             f"Line: {Fl.min():.0f}–{Fl.max():.0f} N per taxel.", fontsize=9.5, x=0.01, ha="left", color="#4b5563")
a0.tick_params(labelbottom=True)
a0.set_xlabel("Force per taxel (N)")
fig.subplots_adjust(left=0.085, right=0.985, top=0.96, bottom=0.04)
save(fig, "calibration-methods-comparison-v12.png")
