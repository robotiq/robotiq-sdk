"""load-spread.png (calibration.md 2.2): count of the taxels next to a loaded
taxel, in % of the loaded taxel's count, indenter test.

A neighbour counts when it is unloaded and has exactly one loaded taxel
among its 8 neighbours (the source); grips from 3 to 40 N per loaded taxel,
sources above 50 counts. Sources are grouped as corner (taxels 0, 3, 24,
27), edge (other border taxels) and inner, and turned so the pad border is
at the top and left (corner) or on the left (edge). Each cell: median, with
the 10th-90th percentile below.

Drawn to scale: taxels about 5 x 5 mm, 5.25 mm apart across the pad
(columns) and 5.5 mm along it (rows); dashed: the 4 x 4 mm indenter tip on
the loaded taxel. Prints the medians quoted in the text."""

import collections

import numpy as np

from common import plt, read_csv, save

COL_PITCH, ROW_PITCH, TAXEL, TIP = 5.25, 5.5, 5.0, 4.0
F_MIN, F_MAX, SRC_MIN = 3.0, 40.0, 50.0
CORNERS = {0, 3, 24, 27}
BLUE = "#257de0"


def whole(x):
    """Whole percent, without a "-0"."""
    return f"{int(round(x)) + 0}"


def rc(t):
    return t >> 2, t & 3


def kind(t):
    r, c = rc(t)
    if t in CORNERS:
        return "corner"
    return "edge" if r in (0, 6) or c in (0, 3) else "inner"


def canon(s, u):
    """Offset of receiver u from source s, turned so the border is up/left."""
    (rs, cs), (ru, cu) = rc(s), rc(u)
    dr, dc = ru - rs, cu - cs
    k = kind(s)
    if k == "corner":
        dr, dc = (-dr if rs == 6 else dr), (-dc if cs == 3 else dc)
    elif k == "edge":
        if cs in (0, 3):                 # long edge: the edge on the left
            dc = -dc if cs == 3 else dc
        else:                            # short edge (row 0 or 6): transposed, the edge on the left
            dr, dc = (-dr if rs == 6 else dr), (-dc if cs == 2 else dc)
            dr, dc = dc, dr
    elif cs == 2:
        dc = -dc
    return dr, dc


def group(k, dr, dc):
    if abs(dr) + abs(dc) == 2:
        return "diag"
    if k == "edge":
        return "along" if dc == 0 else "inward"
    return "side"


vals = collections.defaultdict(list)     # (kind, group) -> % values
by_force = collections.defaultdict(list)  # (side?, force band) -> % values
for r in read_csv("indenter_grips.csv"):
    loaded = [int(t) for t in r["loaded_taxels"].split()]
    F = float(r["grip_force_N"]) / len(loaded)
    if not F_MIN <= F < F_MAX:
        continue
    for pad in (0, 1):
        c = {t: float(r[f"f{pad}_t{t}"]) for t in range(28)}
        for u in range(28):
            if u in loaded:
                continue
            nb = [s for s in loaded if max(abs(rc(u)[0] - rc(s)[0]), abs(rc(u)[1] - rc(s)[1])) == 1]
            if len(nb) != 1 or c[nb[0]] <= SRC_MIN:
                continue
            s = nb[0]
            g = group(kind(s), *canon(s, u))
            pct = 100 * c[u] / c[s]
            vals[(kind(s), g)].append(pct)
            if g != "diag":
                by_force["side", "below 10 N" if F < 10 else "10-20 N" if F < 20 else "above 20 N"].append(pct)
                by_force["side", "all"].append(pct)

for k, v in sorted(vals.items()):
    print(f"{k[0]:6s} {k[1]:6s} n={len(v):4d} median {np.median(v):5.1f} %  p10-p90 {np.percentile(v, 10):5.1f} to {np.percentile(v, 90):5.1f} %")
for k, v in by_force.items():
    print(f"side neighbours, {k[1]:10s}: median {np.median(v):.1f} % (n={len(v)})")

PANELS = [("corner", "Corner taxel loaded", "taxel 0, 3, 24 or 27", [(-1, -1), (-1, 0), (-1, 1), (0, -1), (1, -1)]),
          ("edge", "Edge taxel loaded", "a border taxel that is not a corner", [(-1, -1), (0, -1), (1, -1)]),
          ("inner", "Inner taxel loaded", "one of the 10 inner taxels", [])]
fig, axs = plt.subplots(1, 3, figsize=(11, 4.4), dpi=150)
for ax, (k, title, sub, outside) in zip(axs, PANELS):
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            x, y = dc * COL_PITCH, -dr * ROW_PITCH
            box = dict(xy=(x - TAXEL / 2, y - TAXEL / 2), width=TAXEL, height=TAXEL)
            if (dr, dc) in outside:
                ax.add_patch(plt.Rectangle(**box, fc="none", ec="#d1d5db", hatch="////", lw=0))
                continue
            if (dr, dc) == (0, 0):
                ax.add_patch(plt.Rectangle(**box, fc="#e5e7eb", ec="#9ca3af", lw=.8))
                ax.add_patch(plt.Rectangle((x - TIP / 2, y - TIP / 2), TIP, TIP, fc="none", ec="#111827", lw=1.3, ls="--"))
                ax.text(x, y, "loaded", ha="center", va="center", fontsize=8.5, color="#111827")
                continue
            v = vals[(k, group(k, dr, dc))]
            m = np.median(v)
            ax.add_patch(plt.Rectangle(**box, fc=BLUE, alpha=min(.85, max(.06, m / 13)), ec="none"))
            ax.add_patch(plt.Rectangle(**box, fc="none", ec="#9ca3af", lw=.6))
            ax.text(x, y + .5, f"{whole(m)} %", ha="center", va="center", fontsize=11, fontweight="bold",
                    color="white" if m > 7 else "#111827")
            ax.text(x, y - 1.3, f"{whole(np.percentile(v, 10))} to {whole(np.percentile(v, 90))} %", ha="center",
                    va="center", fontsize=6.5, color="white" if m > 7 else "#4b5563")
    ax.set_xlim(-1.5 * COL_PITCH - .2, 1.5 * COL_PITCH + .2)
    ax.set_ylim(-1.5 * ROW_PITCH - .2, 1.5 * ROW_PITCH + .2)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(f"{title}\n", loc="left", fontsize=10.5, fontweight="bold")
    ax.text(0, 1.03, sub, transform=ax.transAxes, fontsize=8.5, color="#4b5563")
fig.text(0.01, 0.03, "Median in % of the loaded taxel's count, 10th–90th percentile below; indenter test, 3 to 40 N "
         "per loaded taxel. Hatched: outside the pad. Dashed: the 4 × 4 mm indenter tip. To scale: taxels about "
         "5 × 5 mm, pitch 5.25 mm across and 5.5 mm along the pad.", fontsize=8, color="#4b5563", wrap=True)
fig.subplots_adjust(left=.01, right=.99, top=.86, bottom=.12, wspace=.08)
save(fig, "load-spread.png")
