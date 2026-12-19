"""
The force profile measured on the Force profile tab: a load cell between the
two line indenters, read during the same grips as the calibration (README,
"Force profile"), line by line, at rFR 1 and rSP 0, 25, ..., 250.

Each grip:

    baseline   the load cell's ratio, fingers open, before the close: its zero
    close      rSP = speed, rFR = 1, full close, until gOBJ = 2
    hold       hold_s after contact; the force is the median of the last read_s
    open       full open, then wait_min_s

The profile is the median force of the grips of each line and speed. It is
written as the force profiles are (force_profiles/_template.csv): rSP, L0 to
L6, '#' description lines first. A line without all its speeds is left empty,
so the calibrator estimates it; L3 must be complete, or there is no profile.
"""

import csv
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

import analysis as an

MIN_FORCE = 1.0             # N: a grip reading less did not press the load cell
FLAG_NO_CONTACT = "no contact"
FLAG_NO_SAMPLES = "no load cell data in the read window"
FLAG_NO_FORCE = "no force: is the load cell between the indenters?"


@dataclass
class ProfileGrip:
    """One grip on the load cell. Times in s on the runner's clock."""
    index: int
    position: int               # the line
    rep: int
    speed: int
    t_start: float = 0.0
    t_close: float = 0.0
    t_contact: Optional[float] = None
    t_open: float = 0.0
    t_end: float = 0.0
    discarded: bool = False
    zero: Optional[float] = None        # ratio of the baseline
    force: Optional[float] = None       # N, median of the read window
    peak: Optional[float] = None        # N, highest of the grip
    contact_gpo: Optional[int] = None
    flags: List[str] = field(default_factory=list)
    gauge: list = field(default_factory=list)   # (t, ratio)
    grip: list = field(default_factory=list)    # (t, gPO, gOBJ, gCU)

    @property
    def ok(self):
        return not self.flags and self.force is not None


def extract(g: ProfileGrip, timing: dict, gain: float):
    """The zero, force, peak and flags of one recorded grip."""
    g.flags = []
    t = np.array([s[0] for s in g.gauge], dtype=float)
    r = np.array([s[1] for s in g.gauge], dtype=float)
    base = r[(t >= g.t_close - timing["baseline_s"]) & (t < g.t_close)] if len(t) else r
    g.zero = float(np.median(base)) if len(base) else (float(r[0]) if len(r) else None)
    pos = [s for s in g.grip if g.t_contact is not None and s[0] >= g.t_contact]
    g.contact_gpo = int(pos[0][1]) if pos else None
    if g.t_contact is None:
        g.flags.append(FLAG_NO_CONTACT)
        g.force = g.peak = None
        return g
    hi = g.t_contact + timing["hold_s"]
    win = r[(t >= hi - timing["read_s"]) & (t <= hi)]
    if not len(win) or g.zero is None:
        g.flags.append(FLAG_NO_SAMPLES)
        g.force = g.peak = None
        return g
    g.force = float(gain * (np.median(win) - g.zero))
    held = r[(t >= g.t_contact) & (t <= max(hi, g.t_open))]
    g.peak = float(gain * (held.max() - g.zero)) if gain > 0 else float(gain * (held.min() - g.zero))
    if g.force < MIN_FORCE:
        g.flags.append(FLAG_NO_FORCE)
    return g


def force_trace(g: ProfileGrip, gain: float, dt=0.02):
    """[(t, F)] of a grip, one sample every dt, for the page."""
    out, last = [], -1e9
    z = g.zero if g.zero is not None else (g.gauge[0][1] if g.gauge else 0.0)
    for t, ratio in g.gauge:
        if t - last >= dt:
            out.append((round(t, 3), round(gain * (ratio - z), 2)))
            last = t
    return out


def table(grips: List[ProfileGrip]) -> Dict[str, Dict[int, dict]]:
    """{"L3": {rSP: {"median", "n", "forces"}}} of the kept grips."""
    by: Dict[str, Dict[int, list]] = {}
    for g in grips:
        if g.discarded or not g.ok:
            continue
        by.setdefault(an.position_name(g.position), {}).setdefault(g.speed, []).append(g.force)
    return {line: {s: {"median": float(np.median(v)), "n": len(v), "forces": [round(x, 2) for x in v]}
                   for s, v in sorted(cells.items())} for line, cells in by.items()}


def complete_lines(tab, speeds=an.SPEEDS) -> List[str]:
    """The lines measured at every speed, L0 first."""
    return [f"L{k}" for k in range(an.LINES) if all(s in tab.get(f"L{k}", {}) for s in speeds)]


def _no_comma(text) -> str:
    # a comma in a '#' line splits it into columns in a spreadsheet
    return str(text or "").replace(",", " ").strip()


def profile_csv(tab, gripper_serial, fingers, date, repeats, timing, session_name) -> Optional[str]:
    """The text of the profile file, or None when L3 is not complete."""
    lines = complete_lines(tab)
    if an.STANDARD_LINE not in lines:
        return None
    finger_txt = " and ".join(_no_comma(f) for f in fingers if f) or "TSF fingers"
    missing = [f"L{k}" for k in range(an.LINES) if f"L{k}" not in lines]
    read = f"{timing['hold_s'] - timing['read_s']:g} to {timing['hold_s']:g} s"
    head = [
        f"# Grip force of 2F-85 {_no_comma(gripper_serial) or 'unknown'} with {finger_txt} measured on {date} at rFR 1.",
        f"# Load cell between the two line indenters - median of {repeats} grips per line and speed -",
        f"# force read {read} after contact. Measured by the static calibrator: {_no_comma(session_name)}.",
    ]
    if missing:
        head.append(f"# Not measured at every speed: {' '.join(missing)} (estimated by the calibrator).")
    rows = ["rSP," + ",".join(f"L{k}" for k in range(an.LINES))]
    for s in an.SPEEDS:
        rows.append(f"{s}," + ",".join(f"{tab[c][s]['median']:.1f}" if c in lines else ""
                                         for c in (f"L{k}" for k in range(an.LINES))))
    return "\n".join(head + rows) + "\n"


def profile_name(folder: Path, gripper_serial: str, stamp: str) -> str:
    """2F-85_<serial>, or 2F-85_<serial>_<stamp> when that profile exists:
    a profile already there is never overwritten."""
    base = f"2F-85_{an.file_part(gripper_serial or 'unknown')}"
    return base if not (Path(folder) / f"{base}.csv").exists() else f"{base}_{stamp}"


GRIP_FIELDS = ["index", "position", "rep", "speed", "force_N", "peak_N", "zero_ratio", "contact_gPO",
               "t_start", "t_close", "t_contact", "t_open", "t_end", "discarded", "flags"]


def write_grips_csv(path, grips: List[ProfileGrip]):
    def f(v, fmt):
        return "" if v is None else format(v, fmt)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(GRIP_FIELDS)
        for g in grips:
            w.writerow([g.index, an.position_name(g.position), g.rep, g.speed, f(g.force, ".3f"), f(g.peak, ".3f"),
                        f(g.zero, ".9f"), "" if g.contact_gpo is None else g.contact_gpo,
                        f"{g.t_start:.4f}", f"{g.t_close:.4f}", f(g.t_contact, ".4f"), f"{g.t_open:.4f}",
                        f"{g.t_end:.4f}", int(g.discarded), "; ".join(g.flags)])


def save_raw(raw_dir: Path, g: ProfileGrip):
    raw_dir = Path(raw_dir)
    with open(raw_dir / f"grip_{g.index:03d}_load_cell.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["t", "ratio_V_per_V"])
        w.writerows((f"{t:.4f}", f"{r:.10f}") for t, r in g.gauge)
    with open(raw_dir / f"grip_{g.index:03d}_gripper.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["t", "gPO", "gOBJ", "gCU"])
        w.writerows((f"{s[0]:.4f}", *s[1:]) for s in g.grip)


def to_dict(g: ProfileGrip) -> dict:
    """One grip for the page."""
    return {"index": g.index, "position": g.position, "rep": g.rep, "speed": g.speed, "force": g.force,
            "peak": g.peak, "contact_gpo": g.contact_gpo, "flags": g.flags, "ok": g.ok, "discarded": g.discarded,
            "t_close": g.t_close, "t_contact": g.t_contact, "t_open": g.t_open}


def write_session(path, info: dict):
    Path(path).write_text(json.dumps(info, indent=2, default=lambda o: None if isinstance(o, float)
                                     and not math.isfinite(o) else str(o)), encoding="utf-8")
