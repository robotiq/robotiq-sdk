"""partial-cover.png (calibration.md 2.11): does the calibration keep the share
of a taxel that the contact covers?

- Left: model. A taxel with half-force K, covered by a share u, reads
  u * Cmax * F / (F + K). After count -> N -> standard count (M3) its share
  becomes standard(N) / standard(F); divided by u. K fixed at 6 N (M4) gives 1.
- Right: the between-line grips of between_lines_grips.csv. For each taxel of
  the two lines next to the indenter: share in raw counts (count between the
  lines / count of the same taxel with the indenter on its line, same speed)
  against the share after calibration (the same ratio of standard counts).

Prints the numbers quoted in 2.11."""

import sys

import numpy as np

from common import fit, fit_k6, plt, read_csv, save, std, to_newtons

sys.stdout.reconfigure(encoding="utf-8")
rows = read_csv("between_lines_grips.csv")
G = {(r["position"], int(r["speed"])): (float(r["line_load_N"]), np.array([float(r[f"c{i}"]) for i in range(56)]))
     for r in rows}
SPEEDS = sorted({s for _, s in G})
taxel = lambda pad, line, col: pad * 28 + line * 4 + col

# Fits on the line grips (indenter on the taxel's own line)
M3, M4 = {}, {}
for i in range(56):
    line = (i % 28) // 4
    F = np.array([G[(f"L{line}", s)][0] for s in SPEEDS])
    c = np.array([G[(f"L{line}", s)][1][i] for s in SPEEDS])
    M3[i], M4[i] = fit(F, c), fit_k6(F, c)
cal = {"M3": lambda i, c: std(to_newtons(M3[i], c)), "M4": lambda i, c: 1200 / M4[i]["Cmax"] * np.asarray(c, float)}
Ks = np.array([M3[i]["K"] for i in range(56)])
print("K of the 56 taxels (M3 fit): p10 / median / p90 = %.1f / %.1f / %.1f N" % tuple(np.percentile(Ks, [10, 50, 90])))

# Between-line taxels: share before and after calibration
pts = []          # (raw share, M3 share, M4 share, K, line load)
for a in range(6):
    for s in SPEEDS:
        Fb, cb = G[(f"L{a}-{a + 1}", s)]
        for line in (a, a + 1):
            cl = G[(f"L{line}", s)][1]
            for pad in (0, 1):
                for col in range(4):
                    i = taxel(pad, line, col)
                    if cl[i] < 50 or cb[i] < 20:
                        continue
                    sh = [cal[m](i, cb[i]) / cal[m](i, cl[i]) for m in ("M3", "M4")]
                    pts.append((cb[i] / cl[i], *sh, M3[i]["K"], Fb))
P = np.array(pts)
q = lambda x: "%.2f / %.2f / %.2f" % tuple(np.percentile(x, [10, 50, 90]))
print(f"{len(P)} taxel reads between two lines; raw share {q(P[:, 0])}")
for k, m in ((1, "M3"), (2, "M4")):
    print(f"{m}: share after / raw share {q(P[:, k] / P[:, 0])}")
for lo, hi in ((0, 6), (6, 12), (12, 1e9)):
    sel = (P[:, 3] >= lo) & (P[:, 3] < hi)
    print(f"M3, K {lo}-{hi} N ({sel.sum()} reads): {q(P[sel, 1] / P[sel, 0])}")


# Spread between the 8 taxels of a loaded line (both pads, 4 columns)
def spread(between, fn):
    out = []
    for s in SPEEDS:
        for pos, lines in ([(f"L{a}-{a + 1}", (a, a + 1)) for a in range(6)] if between
                           else [(f"L{k}", (k,)) for k in range(7)]):
            F, c = G[(pos, s)]
            for line in lines:
                idx = [taxel(p, line, col) for p in (0, 1) for col in range(4)]
                if np.mean(c[idx]) < 50:
                    continue
                v = np.array([fn(i, c[i]) for i in idx])
                out.append(v.std() / v.mean())
    return 100 * np.median(out)


for between in (False, True):
    print(("between two lines" if between else "on a line").ljust(18),
          "  ".join(f"{m} {spread(between, fn):.1f} %" for m, fn in
                    (("raw", lambda i, c: c), ("M3", cal["M3"]), ("M4", cal["M4"]))))
# The real share differs between the 8 taxels too: spread of the raw share (same speed)
sh = []
for a in range(6):
    for s in SPEEDS:
        cb = G[(f"L{a}-{a + 1}", s)][1]
        for line in (a, a + 1):
            cl = G[(f"L{line}", s)][1]
            idx = [taxel(p, line, col) for p in (0, 1) for col in range(4)]
            if np.mean(cb[idx]) < 50:
                continue
            v = cb[idx] / cl[idx]
            sh.append(v.std() / v.mean())
print("between two lines, spread of the raw share itself: %.1f %%" % (100 * np.median(sh)))

# ---- figure
BLUE, ORANGE, GREY = "#257de0", "#e76624", "#6b7280"
fig, (a1, a2) = plt.subplots(1, 2, figsize=(10.5, 4.4), dpi=150)
u = np.linspace(0.05, 1, 200)
Fr = 20
cmap = plt.get_cmap("viridis")
for K in (3, 4.5, 9, 12):
    r = std(K * u * Fr / (Fr + K) / (1 - u * Fr / (Fr + K))) / std(Fr) / u
    a1.plot(u, r, color=cmap((np.log(K) - np.log(3)) / (np.log(12) - np.log(3))), lw=2, label=f"M3, taxel fitted K = {K:g} N")
a1.plot(u, np.ones_like(u), color="black", lw=2, ls="--", label="M4 (K fixed at 6 N, one gain): exact")
a1.set_xlim(0, 1); a1.set_ylim(0.6, 1.6)
a1.set_xlabel("Share of the taxel covered")
a1.set_ylabel("Share after calibration (M3 or M4) ÷ real share")
a1.set_title(f"Model, {Fr} N on the covered part", loc="left", fontsize=10)
a1.legend(frameon=False, fontsize=8, loc="upper right")
a1.grid(alpha=.25)

sc = a2.scatter(P[:, 0], P[:, 1], s=10, c=np.log(P[:, 3]), cmap=cmap, vmin=np.log(3), vmax=np.log(12), lw=0, alpha=.8,
                label="M3: count → N → standard (colour: fitted K)")
# M4 is a gain, so every M4 point lies on the diagonal: draw it as a highlighted band
lo, hi = P[:, 0].min(), P[:, 0].max()
a2.plot([lo, hi], [lo, hi], color="black", lw=7, alpha=.18, solid_capstyle="round", zorder=4)
a2.plot([lo, hi], [lo, hi], color="black", lw=1.6, zorder=5,
        label="M4: K fixed at 6 N, one gain")
a2.annotate("M4: every read\non the diagonal", xy=(0.44, 0.44), xytext=(0.56, 0.27), fontsize=8.5, fontweight="bold",
            bbox=dict(fc="white", ec="none", pad=1),
            arrowprops=dict(arrowstyle="-|>", color="black", lw=1.2), zorder=6)
a2.set_xlim(0.2, 0.8); a2.set_ylim(0.2, 0.8)
a2.set_xlabel("Share in counts, before calibration (between ÷ on its line)")
a2.set_ylabel("Share after calibration (M3 or M4)")
a2.set_title(f"Indenter halfway between two lines, {len(P)} taxel reads", loc="left", fontsize=10)
a2.legend(frameon=False, fontsize=8, loc="upper left")
a2.grid(alpha=.25)
cb = fig.colorbar(sc, ax=a2, fraction=.05, pad=.02)
cb.set_ticks(np.log([3, 4.5, 6, 9, 12]), labels=["3", "4.5", "6", "9", "12"])
cb.set_label("Fitted K of the taxel (N), standard: 6 N", fontsize=8.5)
fig.tight_layout(w_pad=2.5)
save(fig, "partial-cover.png")
