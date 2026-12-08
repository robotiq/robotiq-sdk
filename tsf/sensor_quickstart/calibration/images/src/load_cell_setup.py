"""load-cell-setup.png (calibration.md 2.3): how the grip force on one line
of taxels is measured. Each finger wears a line-indenter sock, and the gripper
closes the two indenters on a load cell between them. Schematic, not to
scale; no data."""

from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

from common import plt, save

BLUE, GREY, DARK, CELL = "#257de0", "#9ca3af", "#374151", "#f2b134"

fig, ax = plt.subplots(figsize=(8.2, 4.2), dpi=150)
ax.set_xlim(0, 20); ax.set_ylim(-0.6, 10.4); ax.set_aspect("equal"); ax.axis("off")

TAXEL_H, GAP = 0.9, 0.12                     # 7 taxels along the finger
PAD_Y0 = 2.0
LINE = 3                                     # the indented line


def finger(x_body, side):
    """side = +1: left finger, pad facing right; -1: right finger."""
    w = 2.2
    x0 = x_body if side > 0 else x_body - w
    ax.add_patch(FancyBboxPatch((x0, 0.6), w, 8.4, boxstyle="round,pad=0,rounding_size=0.25",
                                fc="#d1d5db", ec=DARK, lw=1.2))
    xp = x0 + w if side > 0 else x0 - 0.35       # TSF pad on the inner face
    ax.add_patch(Rectangle((xp, PAD_Y0 - 0.1), 0.35, 7 * TAXEL_H + 0.2, fc="#111827", ec="none"))
    for i in range(7):
        y = PAD_Y0 + i * TAXEL_H + GAP / 2
        ax.add_patch(Rectangle((xp + 0.05, y), 0.25, TAXEL_H - GAP,
                               fc=BLUE if i == LINE else "#4b5563", ec="none"))
    # sock: a shell around the fingertip, open on the pad side, with the indenter bar
    xs = xp + 0.35 if side > 0 else xp - 0.9
    ax.add_patch(Rectangle((xs, PAD_Y0 - 0.5), 0.9, 7 * TAXEL_H + 1.0, fc="none", ec=GREY, lw=1.6, ls="--"))
    yb = PAD_Y0 + LINE * TAXEL_H + GAP / 2
    xb = xp + 0.35 if side > 0 else xp - 1.35
    ax.add_patch(Rectangle((xb, yb), 1.35, TAXEL_H - GAP, fc="#6b7280", ec=DARK, lw=1))
    return xb + 1.35 if side > 0 else xb, yb + (TAXEL_H - GAP) / 2


tip_l, yl = finger(3.0, +1)
tip_r, yr = finger(17.0, -1)
cell_w = tip_r - tip_l
ax.add_patch(FancyBboxPatch((tip_l, yl - 0.75), cell_w, 1.5, boxstyle="round,pad=0,rounding_size=0.2",
                            fc=CELL, ec=DARK, lw=1.2))
ax.text((tip_l + tip_r) / 2, yl, "Load cell", ha="center", va="center", fontsize=9.5, fontweight="bold")

for x0, x1 in ((0.6, 2.6), (19.4, 17.4)):
    ax.add_patch(FancyArrowPatch((x0, yl), (x1, yl), arrowstyle="-|>", mutation_scale=16, lw=2, color=DARK))
ax.text(1.6, yl + 0.55, "closes", ha="center", fontsize=8.5, color=DARK)
ax.text(18.4, yl + 0.55, "closes", ha="center", fontsize=8.5, color=DARK)


def label(xy, xytext, text, ha="center"):
    ax.annotate(text, xy=xy, xytext=xytext, ha=ha, va="center", fontsize=8.5, color=DARK,
                arrowprops=dict(arrowstyle="-", color=GREY, lw=0.8))


label((5.4, PAD_Y0 + 6.2), (7.2, 9.6), "TSF pad, 7 lines")
label((5.4, PAD_Y0 + LINE * TAXEL_H + 0.4), (8.6, 6.6), "Loaded line", ha="left")
label((6.0, PAD_Y0 - 0.5), (8.0, 0.4), "Line-indenter sock", ha="left")
label((6.6, yl - 0.35), (8.6, 4.6) if False else (8.0, 1.6), "Indenter bar on the line", ha="left")
ax.text(4.1, 9.6, "Finger", ha="center", fontsize=8.5, color=DARK)
ax.text(15.9, 9.6, "Finger", ha="center", fontsize=8.5, color=DARK)
ax.set_title("Grip force on one line: a line-indenter sock on each finger, closing on a load cell",
             fontsize=9.5, loc="left", color="#374151")
fig.tight_layout()
save(fig, "load-cell-setup.png")
