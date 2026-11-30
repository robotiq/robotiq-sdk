"""fit-example-finger1-taxel13.png (calibration.md 2.8) and
count-newton-count.png (2.9), from the line-test points of two taxels: a
strong one (finger 1, taxel 13) and a weak one (finger 0, taxel 8)."""

import numpy as np

from common import fit, model, plt, points, read_csv, save, std, to_newtons

HI = (1, 13)
LO = (0, 8)
NAME_HI, NAME_LO = "Finger 1, taxel 13", "Finger 0, taxel 8"
BLUE, ORANGE, GREY = "#257de0", "#e76624", "#6b7280"

rows = read_csv("calibration_points.csv")
F, y = points("line", *HI, rows)
p = fit(F, y)
pl = fit(*points("line", *LO, rows))
line = HI[1] // 4            # the row of the taxel is its line

# ---- fit example
fig, ax = plt.subplots(figsize=(6.4, 4.0), dpi=150)
Fx = np.linspace(0, 50, 400)
ax.plot(Fx, model(p, Fx), color=BLUE, ls=":", lw=1.5)
Fin = np.linspace(0, F.max(), 300)
ax.plot(Fin, model(p, Fin), color=BLUE, lw=2.2, label="Fitted formula")
ax.scatter(F, y, s=22, color=BLUE, alpha=.55, edgecolor="white", lw=.6, zorder=3,
           label=f"Measured grips ({len(F)}, line {line})")
ax.axhline(p["Cmax"], color=GREY, lw=.8, ls="--")
ax.text(49.5, p["Cmax"] - 25, f"Cmax = {p['Cmax']:.0f}", ha="right", va="top", color=GREY, fontsize=8.5)
ax.annotate(f"K = {p['K']:.1f} N\n(half of Cmax)", xy=(p["K"], model(p, p["K"])), xytext=(p["K"] + 6, 330),
            arrowprops=dict(arrowstyle="->", color=GREY), color=GREY, fontsize=8.5)
ax.set_xlim(0, 50); ax.set_ylim(0, 1700)
ax.set_xlabel("Force per loaded taxel F = grip force / 4 (N)")
ax.set_ylabel("Taxel count")
ax.set_title(f"{NAME_HI}: Cmax = {p['Cmax']:.0f}, K = {p['K']:.2f} N, rms = {p['rms']:.0f} counts",
             fontsize=10, loc="left")
ax.grid(alpha=.25)
ax.legend(frameon=False, loc="lower right")
fig.tight_layout()
save(fig, "fit-example-finger1-taxel13.png")

# ---- count -> newtons -> standard count
Fr = 20
c_hi, c_lo, c_std = model(p, Fr), model(pl, Fr), std(Fr)
fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4.3), dpi=150)
Fx = np.linspace(0, 40, 400)


def arrow(ax, x0, y0, x1, y1, col, ls="-"):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="-|>", color=col, lw=1.7, ls=ls, shrinkA=0, shrinkB=0,
                                mutation_scale=14), zorder=5)


def badge(ax, x, y, n, col):
    ax.text(x, y, str(n), ha="center", va="center", fontsize=9, fontweight="bold", color="white", zorder=7,
            bbox=dict(boxstyle="circle,pad=0.25", fc=col, ec="none"))


def ticks(ax, yvals, ycols):
    ax.set_yticks(yvals, [f"{v:.0f}" for v in yvals])
    for lab, col in zip(ax.get_yticklabels(), ycols):
        lab.set_color(col); lab.set_fontweight("bold")
    ax.set_xticks([0, 10, Fr, 30, 40], ["0", "10", f"{Fr} N", "30", "40"])
    ax.get_xticklabels()[2].set_fontweight("bold")
    ax.set_xlim(0, 40); ax.set_ylim(0, 1500)
    ax.set_xlabel("Force per taxel (N)")
    ax.grid(alpha=.25)


a1.plot(Fx, model(p, Fx), color=BLUE, lw=2.2, label=NAME_HI)
a1.plot(Fx, model(pl, Fx), color=ORANGE, lw=2.2, label=NAME_LO)
for c, col, dx in ((c_hi, BLUE, -0.3), (c_lo, ORANGE, 0.3)):
    arrow(a1, 0, c, Fr, c, col)
    a1.plot(Fr, c, "o", color=col, ms=7, zorder=6)
    badge(a1, Fr / 2, c + 60, 1, col)
    arrow(a1, Fr + dx, c, Fr + dx, 0, col, ":")
badge(a1, Fr - 1.8, (c_hi + c_lo) / 2, 2, BLUE)
badge(a1, Fr + 1.8, c_lo / 2, 2, ORANGE)
ticks(a1, [0, c_lo, c_hi], ["black", ORANGE, BLUE])
a1.set_ylabel("Raw count")
a1.set_title("Steps 1-2: raw count to newtons, with each taxel's formula", fontsize=10, loc="left")
a1.legend(frameon=False, loc="lower right", fontsize=8.5)

a2.plot(Fx, std(Fx), color="black", lw=2.2, ls="--", label="Standard: 1200·F / (F + 6)")
arrow(a2, Fr, 0, Fr, c_std, "black")
a2.plot(Fr, c_std, "o", color="black", ms=7, zorder=6)
badge(a2, Fr + 1.8, c_std / 2, 3, "black")
arrow(a2, Fr, c_std, 0, c_std, "black")
badge(a2, Fr / 2, c_std + 60, 4, "black")
a2.text(Fr + 1.5, 1230, "same standard count\nfor both taxels", va="center", fontsize=9, fontweight="bold")
ticks(a2, [0, c_std], ["black", "black"])
a2.set_ylabel("Standard count")
a2.set_title("Steps 3-4: newtons to standard count, same formula for all", fontsize=10, loc="left")
a2.legend(frameon=False, loc="upper left", fontsize=8.5)
fig.tight_layout(w_pad=3)
save(fig, "count-newton-count.png")
print(f"at {Fr} N: {c_hi:.0f} / {c_lo:.0f} counts -> {to_newtons(p, c_hi):.2f} / {to_newtons(pl, c_lo):.2f} N "
      f"-> standard {c_std:.0f}")
