"""partial-cover-conversion.png (calibration.md 2.11.1): the conversion of
section 2.9 applied to a taxel of line 1 that the contact covers by half
(top) and by a quarter (bottom).

An illustrative taxel (Cmax 1000 counts, K 9 N) under a contact pressing
10 N per taxel width reads the covered share of its full-cover count. Step 1
reads that count on the full-cover curve, step 2 converts the force found to
the standard count. The count wanted is the same share of the standard count
at 10 N, what a standard taxel covered the same way would read.

partial-cover-conversion-k6.png (2.11.2): the same with K = 6 N, the
standard K: the two steps give exactly that count."""

import matplotlib.patches as mp
import numpy as np

from common import plt, save, std

CMAX, K, F0 = 1000, 9.0, 10.0
SHARES = (0.5, 0.25)
BLUE, PURPLE, GREEN, RED, GREY = "#257de0", "#9333ea", "#16a34a", "#dc2626", "#6b7280"
taxel = lambda F: CMAX * F / (F + K)
pct = lambda s: f"{100 * s:.0f} %"


def graph(ax, share):
    c_real = share * taxel(F0)                      # what the partly covered taxel reads
    F1 = K * c_real / (CMAX - c_real)               # step 1: force read on the full-cover curve
    c_got = std(F1)                                 # step 2: standard count
    c_want = share * std(F0)                        # standard taxel covered the same way
    err = 100 * (c_got / c_want - 1)
    print(f"{pct(share)} covered: read {c_real:.0f} counts -> {F1:.2f} N -> standard {c_got:.0f}; "
          f"wanted {c_want:.0f} ({err:+.0f} %)")
    F = np.linspace(0, 40, 400)
    ax.plot(F, std(F), color=PURPLE, lw=2.2, label="Standard curve, whole taxel covered")
    ax.plot(F, share * std(F), color=PURPLE, lw=1.8, ls="--", label=f"Standard curve, {pct(share)} covered")
    ax.plot(F, taxel(F), color=BLUE, lw=2.2, label="Taxel curve, whole taxel covered")
    ax.plot(F, share * taxel(F), color=BLUE, lw=1.8, ls="--", label=f"Taxel, {pct(share)} covered: what it reads")

    def arrow(x0, y0, x1, y1):
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                    arrowprops=dict(arrowstyle="-|>", color=GREEN, lw=1.6, ls="--", shrinkA=0, shrinkB=0,
                                    mutation_scale=13), zorder=5)

    def badge(x, y, n):
        ax.text(x, y, str(n), ha="center", va="center", fontsize=9, fontweight="bold", color="white", zorder=7,
                bbox=dict(boxstyle="circle,pad=0.25", fc=GREEN, ec="none"))

    ax.axvline(F0, color=GREY, lw=.8, ls=":")
    ax.plot(F0, c_real, "o", color=BLUE, ms=7, zorder=6)
    arrow(F0, c_real, F1, c_real)                   # step 1: to the full-cover curve, then down
    arrow(F1, c_real, F1, 0)
    badge((F0 + F1) / 2, c_real + 45, 1)
    arrow(F1, 0, F1, c_got)                         # step 2: up to the standard curve, then to the axis
    arrow(F1, c_got, 0, c_got)
    badge(F1 / 2 + 0.3, c_got + 55, 2)
    ax.plot(F1, c_got, "o", color=GREEN, ms=6, zorder=6)
    ax.plot(F0, c_want, "o", color=PURPLE, ms=7, zorder=6)
    if abs(err) >= 0.5:
        ax.plot([F1, F0 + 2.5], [c_got, c_got], color=GREEN, lw=1, ls=":")
        ax.plot([0, F0 + 2.5], [c_want, c_want], color=PURPLE, lw=1, ls=":")
        ax.annotate("", xy=(F0 + 2, c_want), xytext=(F0 + 2, c_got),
                    arrowprops=dict(arrowstyle="<->", color=RED, lw=1.4, shrinkA=0, shrinkB=0))
        ax.text(F0 + 2.6, (c_got + c_want) / 2, f"conversion error {err:+.0f} %", color=RED, va="center",
                fontsize=9, fontweight="bold", bbox=dict(fc="white", ec="none", pad=1.5), zorder=8)
    else:
        ax.plot([F1, F0], [c_got, c_got], color=GREEN, lw=1, ls=":")
        ax.text(F0 + 0.8, c_want, f"exact: {c_got:.0f} = {pct(share)} × {std(F0):.0f}", color=GREEN, va="center",
                fontsize=9, fontweight="bold", bbox=dict(fc="white", ec="none", pad=1.5), zorder=8)
    ax.text(F1 + 0.5, 25, f"{F1:.1f} N read", color=GREEN, fontsize=8.5, fontweight="bold")
    ax.set_xticks([0, F0, 20, 30, 40], ["0", f"{F0:g} N", "20", "30", "40"])
    if abs(err) >= 0.5:
        ax.set_yticks([0, c_want, c_got, 1200], ["0", f"{c_want:.0f}", f"{c_got:.0f}", "1200"])
        cols = (PURPLE, GREEN)
    else:
        ax.set_yticks([0, c_got, 1200], ["0", f"{c_got:.0f}", "1200"])
        cols = (GREEN,)
    for lab, col in zip(ax.get_yticklabels()[1:], cols):
        lab.set_color(col); lab.set_fontweight("bold")
    # the dashed curves: the solid ones scaled by the loaded share
    for x, curve, col in ((29, std, PURPLE), (36, taxel, BLUE)):
        ax.annotate("", xy=(x, share * curve(x) + 15), xytext=(x, curve(x) - 15),
                    arrowprops=dict(arrowstyle="-|>", color=col, lw=2, connectionstyle="arc3,rad=-0.35",
                                    mutation_scale=16), zorder=6)
        ax.text(x + 1.3, (1 + share) / 2 * curve(x), f"−{pct(1 - share)}", color=col, fontsize=11,
                fontweight="bold", va="center", bbox=dict(fc="white", ec="none", pad=1), zorder=7)
    ax.set_xlim(0, 40); ax.set_ylim(0, 1450)
    ax.set_xlabel("Force on the taxel if it were fully covered (N)")
    ax.set_ylabel("Count of a taxel of line 1")
    ax.grid(alpha=.2)
    ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(0.03, 1.0))
    ax.set_title(f"A taxel of line 1{TAG}, {pct(share)} of its surface loaded.   "
                 "1: count → N on the full-cover curve   2: N → standard count", loc="left", fontsize=10)


def pad_sketch(pad, share):
    """Lines 1 and 2, the indenter (one taxel high) covering `share` of line 1."""
    y1 = 1.1                                        # bottom of line 1 (line 2 is 0 to 1)
    for line, y in ((2, 0), (1, y1)):
        for col in range(4):
            pad.add_patch(mp.Rectangle((col * 1.1, y), 1, 1, fc="#e5e7eb" if line == 2 else "#dbeafe",
                                       ec=BLUE if line == 1 else GREY, lw=1.6 if line == 1 else .8))
        pad.text(-0.15, y + 0.5, f"line {line}", ha="right", va="center", fontsize=8.5,
                 color=BLUE if line == 1 else GREY, fontweight="bold" if line == 1 else None)
    top = y1 + share
    pad.add_patch(mp.Rectangle((-0.05, top - 1), 4.4, 1, fc=RED, alpha=.25, ec=RED, lw=1.5, hatch="//"))
    pad.annotate("", xy=(4.5, y1), xytext=(4.5, top), arrowprops=dict(arrowstyle="<->", color=RED, lw=1.2))
    pad.text(4.6, (y1 + top) / 2, pct(share), color=RED, va="center", fontsize=8.5, fontweight="bold")
    pad.text(2.15, 2.5, f"{F0:g} N per taxel width,\n{pct(share)} of each line 1 taxel loaded", ha="center",
             va="center", fontsize=8.5, color=RED)
    pad.text(2.15, -0.35, f"A line 1 taxel reads {pct(share)} of its count,\nnot {pct(share)} of the force",
             ha="center", va="top", fontsize=8, color=GREY)
    pad.set_xlim(-1.2, 5.3); pad.set_ylim(-1.3, 2.9); pad.set_aspect("equal"); pad.axis("off")


for K, TAG, name in ((9.0, "", "partial-cover-conversion.png"),
                     (6.0, " fitted with K = 6 N", "partial-cover-conversion-k6.png")):
    print(f"K = {K:g} N")
    fig = plt.figure(figsize=(10.5, 9.2), dpi=150)
    for row, share in enumerate(SHARES):
        y0 = 0.555 - row * 0.5
        graph(fig.add_axes([0.075, y0, 0.61, 0.39]), share)
        pad_sketch(fig.add_axes([0.71, y0 + 0.04, 0.28, 0.32]), share)
    save(fig, name)
    plt.close(fig)
