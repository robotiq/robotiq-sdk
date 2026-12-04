"""
Turn recorded grips into count-to-force points, fit each taxel, and write the
files: points.csv, grips.csv, the calibration (a per-taxel table as CSV, and
the same table as a C++ initialiser).

Pure logic and file I/O, no device: the calibrator calls it after each grip and
at the end, and `static_signal_calibrator.py --rebuild <folder>` calls it on a folder of raw
files, so a session can be analysed again without the gripper.

Model, per taxel (calibration.md, section 2.1):

    counts = Cmax * F / (F + K)

Fit methods (calibration.md 2.10 and 2.11):

- "gain" (M4, default, the gain method): K fixed at the standard K, 6 N, only
  Cmax fitted. The conversion count -> N -> standard count is then one gain
  per taxel, 1200 / Cmax, and keeps the share of a taxel that a contact
  covers.
- "free" (M3, the free-K method): Cmax and K fitted. Most precise when
  contacts cover whole taxels.

Both methods also record the free-fit K of each taxel (K_free): its median
over the sensor is checked against the standard K (k_check()).

Each calibration file also carries a force curve (force_curve()): the curve
Cmax * F / (F + K) fitted to the sensor's calibrated counts, to estimate a
force from a standard count (calibration.md 2.12).

The calibration files also have a column A for a contact term, always 0.

F is the force on the taxel: the grip force (from the speed -> force table)
shared evenly by the taxels the socks load on that pad.
"""

import csv
import json
import math
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

TAXELS = 28
PADS = 2
FORCE_PARAM = 1               # rFR, standard for this test
SPEEDS = list(range(0, 251, 25))   # rSP 0, 25, ..., 250
OPEN_SPEED = 255              # opening speed: fast, the opening is not measured
LINES = 7

# Fit bounds, as in calibration.md 2.8
K_MIN, K_MAX = 0.01, 10000.0
MIN_POINTS = 6
# Standard response, calibration.md 2.9: c_std = STD_CMAX * F / (F + STD_K)
STD_CMAX, STD_K = 1200.0, 6.0
FIT_METHODS = ("gain", "free")
DEFAULT_FIT = "gain"
OLD_FIT_NAMES = {"k6": "gain"}   # the name the gain method had in older sessions
# A sensor whose median free-fit K is outside this range does not follow the
# standard shape: with "gain" its taxels still match each other, but its
# standard counts drift from the standard curve 1200 F / (F + 6), so a force
# needs the sensor's force curve (calibration.md 2.11.2 and 2.12).
K_OK_RANGE = (4.5, 8.0)
# K is only measurable on points that reach well past it: below about 2 K the
# response is nearly linear and the free fit cannot tell K from Cmax / K. The
# full-pad socks (up to ~4 N per taxel) never reach this; the line test does.
K_CHECK_MIN_FORCE = 12.0

# Event timing (s), calibration.md 2.4. After the open command the next grip
# waits at least wait_min_s, then until the counts are back (settled()), at
# most wait_max_s.
DEFAULT_TIMING = {"baseline_s": 0.5, "hold_s": 5.0, "read_s": 0.5, "wait_min_s": 2.0, "wait_max_s": 5.0}
BACK_THRESHOLD = 30           # counts: "back to baseline" and the drift flag
# counts/s: a taxel falling faster is not settled. A fading tail of level L and
# time constant tau falls at L/tau: with tau 0.4 to 0.8 s this passes once the
# tail is under ~6 to 12 counts, inside BACK_THRESHOLD, while the noise on the
# rate (~1 count/s) stays far below it.
SETTLE_RATE = 15.0
OUTLIER_SIGMAS = 4.0          # robust standard deviations from the first fit
OUTLIER_FLOOR = 5.0           # counts: smallest robust sigma, so a near-perfect fit drops nothing
FLAG_NOT_BACK = "baseline not back"
FLAG_EARLY = "started before the baseline settled"
HYS_DT = 0.04                 # s, resampling step of the load/unload curves
HYS_BEFORE = 0.5              # s of curve kept before contact


# ---------------------------------------------------------------- plan ----

def positions_for(socks: str) -> List[Optional[int]]:
    """Sock positions of a plan: the 7 lines, or one full-pad position (None)."""
    return list(range(LINES)) if socks == "line" else [None]


def _lines_of(position) -> List[int]:
    """Line 3 -> [3]; 3.5 (between lines 3 and 4, printer indenter) -> [3, 4]."""
    k = int(position)
    return [k] if float(position) == k else [k, k + 1]


def loaded_taxels(position) -> List[int]:
    """Taxels the socks load on each pad: one row (line), two rows (between
    two lines, position k + 0.5) or all 28."""
    if position is None:
        return list(range(TAXELS))
    return [line * 4 + c for line in _lines_of(position) for c in range(4)]


def position_name(position) -> str:
    if position is None:
        return "full pad"
    lines = _lines_of(position)
    return f"L{lines[0]}" if len(lines) == 1 else f"L{lines[0]}-{lines[1]}"


def parse_position(name: str):
    """Inverse of position_name: "full pad" -> None, "L3" -> 3, "L3-4" -> 3.5."""
    if name == "full pad":
        return None
    a, _, b = name[1:].partition("-")
    return int(a) if not b else int(a) + 0.5


# Force profiles: one CSV per gripper (rSP,force_N, '#' comment lines first),
# chosen on the Setup page. The example is the gripper the calibration was
# developed on; another 2F-85 can grip with a different force.
PROFILE_DIR = Path(__file__).resolve().with_name("force_profiles")
DEFAULT_PROFILE = "2F-85_TSF_example"


class ForceTable:
    """Grip force (N) of the 2F-85 with TSF against the speed rSP, interpolated."""

    def __init__(self, rows, name=None, description=""):
        rows = sorted((float(s), float(f)) for s, f in rows)
        if len(rows) < 2:
            raise ValueError("the force table needs at least 2 rows")
        if any(f <= 0 for _, f in rows):
            raise ValueError("every force must be above 0 N")
        self.rows = rows
        self.name = name
        self.description = description
        self._s = np.array([r[0] for r in rows])
        self._f = np.array([r[1] for r in rows])

    @classmethod
    def load(cls, path):
        path = Path(path)
        with open(path, newline="", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        notes = [l.lstrip()[1:].strip() for l in lines if l.lstrip().startswith("#")]
        data = [l for l in lines if l.strip() and not l.lstrip().startswith("#")]
        reader = csv.DictReader(data)
        if not reader.fieldnames or not {"rSP", "force_N"} <= set(reader.fieldnames):
            raise ValueError("the header must be rSP,force_N")
        rows = [(r["rSP"], r["force_N"]) for r in reader]
        return cls(rows, name=path.stem, description=" ".join(notes))

    def __call__(self, speed: float) -> float:
        return float(np.interp(speed, self._s, self._f))


def list_force_profiles(folder=PROFILE_DIR) -> List[dict]:
    """The force profiles of the folder, the example first: name, description,
    rows, or the error that makes a file unusable."""
    out = []
    for p in sorted(Path(folder).glob("*.csv")):
        try:
            t = ForceTable.load(p)
            out.append({"name": t.name, "description": t.description, "rows": [[s, f] for s, f in t.rows]})
        except (OSError, ValueError, KeyError, TypeError) as exc:
            out.append({"name": p.stem, "description": "", "rows": [], "error": str(exc)})
    out.sort(key=lambda x: (x["name"] != DEFAULT_PROFILE, x["name"].lower()))
    return out


def load_force_profile(name: str, folder=PROFILE_DIR) -> ForceTable:
    """A profile of the folder by name (file name without .csv)."""
    path = Path(folder) / f"{name}.csv"
    if Path(name).name != name or not path.is_file():
        raise ValueError(f"no force profile named {name!r} in {folder}")
    return ForceTable.load(path)


# ---------------------------------------------------------------- model ---

def model(Cmax, K, F):
    F = np.asarray(F, dtype=float)
    return Cmax * F / (F + K)


def fit_taxel(F, y, K=None) -> Optional[dict]:
    """Least squares fit of the model, Cmax >= 0, K_MIN <= K <= K_MAX.

    For a given K the model is linear in Cmax, so each K has a closed-form
    best Cmax. With K given (method "gain"), that is the fit. Otherwise K is
    searched on a log grid, then refined by golden section around the best
    grid point. None with fewer than MIN_POINTS.
    """
    F = np.asarray(F, dtype=float)
    y = np.asarray(y, dtype=float)
    if len(F) < MIN_POINTS:
        return None

    def solve(K):
        h = F / (F + K)
        hh = h @ h
        C = max(0.0, (h @ y) / hh) if hh > 0 else 0.0
        r = C * h - y
        return C, K, float(r @ r)

    if K is not None:
        C, K, sse = solve(float(K))
        return {"Cmax": C, "K": K, "rms": math.sqrt(sse / len(F)), "n": int(len(F)),
                "f_min": float(F.min()), "f_max": float(F.max())}

    grid = np.logspace(math.log10(K_MIN), math.log10(K_MAX), 151)
    sols = [solve(K) for K in grid]
    i = int(np.argmin([s[2] for s in sols]))
    lo, hi = math.log(grid[max(0, i - 1)]), math.log(grid[min(len(grid) - 1, i + 1)])
    r = (math.sqrt(5) - 1) / 2
    for _ in range(40):
        x1, x2 = hi - r * (hi - lo), lo + r * (hi - lo)
        if solve(math.exp(x1))[2] < solve(math.exp(x2))[2]:
            hi = x2
        else:
            lo = x1
    s = solve(math.exp((lo + hi) / 2))
    C, K, sse = s if s[2] < sols[i][2] else sols[i]
    return {"Cmax": C, "K": K, "rms": math.sqrt(sse / len(F)), "n": int(len(F)),
            "f_min": float(F.min()), "f_max": float(F.max())}


# ---------------------------------------------------------------- grips ---

@dataclass
class GripRecord:
    """Everything recorded for one grip. Times are seconds on one clock.

    t_start   recording starts (baseline window precedes t_close)
    t_close   close command sent
    t_contact gripper reported the object (gOBJ = 2), None if it never did
    t_open    open command sent
    t_end     recording ends, just before the next grip's baseline
    settled   the wait after the open saw the counts back (None: not recorded,
              older sessions; the end level is checked instead)
    """
    index: int
    position: Optional[int]
    rep: int
    speed: int
    t_start: float = 0.0
    t_close: float = 0.0
    t_contact: Optional[float] = None
    t_open: float = 0.0
    t_end: float = 0.0
    discarded: bool = False
    settled: Optional[bool] = None
    tsf_t: list = field(default_factory=list)
    tsf_c: list = field(default_factory=list)      # 56 counts per frame, pad 0 then pad 1
    grip: list = field(default_factory=list)       # (t, gPO, gOBJ, gCU)


@dataclass
class GripResult:
    index: int
    position: Optional[int]
    rep: int
    speed: int
    grip_force: float
    force_per_taxel: float
    contact_gpo: Optional[int]
    duration: float
    baseline: List[float]
    hold: List[float]                  # count above baseline at end of hold, all 56
    drift: float                       # largest |end level - baseline| on loaded taxels
    flags: List[str]
    points: List[dict]                 # pad, taxel, F, c
    residual: Dict[str, float]         # "pad/taxel" -> fraction of the hold count 1 s after open
    after_02: Dict[str, float]
    after_1: Dict[str, float]
    back30: Dict[str, Optional[float]]
    hys: Dict[str, List[float]]        # "pad/taxel" -> count above baseline on the HYS grid
    discarded: bool = False

    @property
    def ok(self):
        """Used in the fit: not redone, touched the socks, and started from a
        settled baseline."""
        return not self.discarded and not any(
            f in ("no contact", "no data", FLAG_EARLY) for f in self.flags)


def _window(t, c, lo, hi):
    m = (t >= lo) & (t < hi)
    return c[m]


def extract(rec: GripRecord, timing: dict, force_of) -> GripResult:
    """The count-to-force points and the load/unload figures of one grip."""
    loaded = loaded_taxels(rec.position)
    G = force_of(rec.speed)
    F = G / len(loaded)
    flags = []
    t = np.asarray(rec.tsf_t, dtype=float)
    c = np.asarray(rec.tsf_c, dtype=float).reshape(-1, PADS * TAXELS) if len(rec.tsf_c) else np.zeros((0, 56))
    contact_gpo = None
    if rec.t_contact is not None and rec.grip:
        after = [row for row in rec.grip if row[0] >= rec.t_contact]
        if after:
            contact_gpo = int(after[0][1])

    base_win = _window(t, c, rec.t_close - timing["baseline_s"], rec.t_close)
    read_win = _window(t, c, rec.t_open - timing["read_s"], rec.t_open)
    empty = {"index": rec.index, "position": rec.position, "rep": rec.rep, "speed": rec.speed,
             "grip_force": G, "force_per_taxel": F, "contact_gpo": contact_gpo,
             "duration": rec.t_end - rec.t_start, "baseline": [], "hold": [], "drift": 0.0,
             "points": [], "residual": {}, "after_02": {}, "after_1": {}, "back30": {}, "hys": {},
             "discarded": rec.discarded}
    if len(base_win) == 0 or len(read_win) == 0:
        return GripResult(flags=["no data"], **empty)
    if rec.t_contact is None:
        flags.append("no contact")
    baseline = base_win.mean(axis=0)
    hold = np.median(read_win, axis=0) - baseline
    end_win = _window(t, c, rec.t_end - timing["read_s"], rec.t_end + 1e-9)
    end = (np.median(end_win, axis=0) - baseline) if len(end_win) else np.zeros(56)

    idx = [pad * TAXELS + tx for pad in range(PADS) for tx in loaded]
    drift = float(max(abs(end[i]) for i in idx))
    # the wait decided whether the counts were back (settled(), one rule for
    # both); sessions without its result fall back on the end level
    if (not rec.settled) if rec.settled is not None else drift > BACK_THRESHOLD:
        flags.append(FLAG_NOT_BACK)

    def level_at(dt):
        w = _window(t, c, rec.t_open + dt - 0.05, rec.t_open + dt + 0.05)
        return (np.median(w, axis=0) - baseline) if len(w) else None

    l02, l1 = level_at(0.2), level_at(1.0)
    points, residual, after_02, after_1, back30, hys = [], {}, {}, {}, {}, {}
    t_ref = rec.t_contact if rec.t_contact is not None else rec.t_close
    grid = t_ref + np.arange(-HYS_BEFORE, (rec.t_end - t_ref) + 1e-9, HYS_DT)
    after_open = t >= rec.t_open
    for pad in range(PADS):
        for tx in loaded:
            i = pad * TAXELS + tx
            key = f"{pad}/{tx}"
            if "no contact" not in flags:
                points.append({"pad": pad, "taxel": tx, "F": F, "c": float(hold[i])})
            h = float(hold[i])
            after_02[key] = float(l02[i]) if l02 is not None else math.nan
            after_1[key] = float(l1[i]) if l1 is not None else math.nan
            residual[key] = after_1[key] / h if h > 1 and l1 is not None else math.nan
            above = c[after_open, i] - baseline[i]
            below = np.nonzero(above < BACK_THRESHOLD)[0]
            back30[key] = float(t[after_open][below[0]] - rec.t_open) if len(below) else None
            hys[key] = [round(float(v), 1) for v in np.interp(grid, t, c[:, i] - baseline[i])] if len(t) else []
    return GripResult(flags=flags, **{**empty, "baseline": baseline.tolist(), "hold": hold.tolist(),
                                       "drift": drift, "points": points, "residual": residual,
                                       "after_02": after_02, "after_1": after_1, "back30": back30,
                                       "hys": hys})


def settled(t, c, baseline, taxels, now):
    """True when every taxel in `taxels` (indices into the 56) is back within
    BACK_THRESHOLD of `baseline` and no longer falling faster than SETTLE_RATE.

    t, c: the frames so far (times, 56 counts each). The level is the mean of
    the last 0.25 s, the rate the change from the mean 1.0 to 0.75 s ago. With
    `baseline` None only the rate is checked (after placing the socks, there is
    no baseline yet).
    """
    t = np.asarray(t, dtype=float)
    if len(t) == 0 or t[-1] < now - 0.2:
        return False                                  # no recent data: not known to be back
    c = np.asarray(c, dtype=float)
    late, early = c[t >= now - 0.25], c[(t >= now - 1.0) & (t < now - 0.75)]
    if len(late) == 0 or len(early) == 0:
        return False
    lv, ev = late.mean(axis=0)[taxels], early.mean(axis=0)[taxels]
    if np.any((ev - lv) / 0.75 > SETTLE_RATE):
        return False
    return baseline is None or bool(np.all(lv - np.asarray(baseline)[taxels] <= BACK_THRESHOLD))


def mark_early_starts(records: List[GripRecord], results: Dict[int, GripResult]) -> List[int]:
    """Flag the grips that started while the previous grip's counts were not
    back (calibration.md 2.4): their baseline holds a fading tail, so they
    read low and are left out of the fit. Returns the indices newly flagged.

    The previous grip is the one recorded just before on the same sock
    position, redone or not: what counts is what the sensor went through.
    """
    by_index = {r.index: r for r in records}
    marked = []
    for rec in records:
        prev = by_index.get(rec.index - 1)
        res, pres = results.get(rec.index), results.get(rec.index - 1)
        if (res is None or pres is None or prev is None or prev.position != rec.position
                or FLAG_NOT_BACK not in pres.flags or FLAG_EARLY in res.flags):
            continue
        res.flags.append(FLAG_EARLY)
        res.points = []
        marked.append(rec.index)
    return marked


def fit_all(results: List[GripResult], method: str = DEFAULT_FIT):
    """Fit every taxel on the points of the grips used (GripResult.ok), with
    the fit method ("gain": K fixed at STD_K, or "free").

    Outliers are found with the free fit, whatever the method, because it
    follows the taxel's own shape: a K = 6 N curve on a taxel whose K is far
    from 6 N leaves shape errors in the residuals, which widen sigma and push
    good low-force points out. After a first free fit, points further than
    OUTLIER_SIGMAS robust standard deviations (1.4826 x median absolute
    residual, at least OUTLIER_FLOOR) are left out. The kept points are then
    fitted with the method, and their free fit is recorded as K_free and
    Cmax_free.

    Returns (fits, outliers): fits[pad][taxel] is the fit dict (n_out: points
    left out) or None with too few points; outliers is a set of
    (grip index, pad, taxel).
    """
    if method not in FIT_METHODS:
        raise ValueError(f"unknown fit method {method!r}, expected one of {FIT_METHODS}")
    K = STD_K if method == "gain" else None
    pts = {}
    for r in results:
        if not r.ok:
            continue
        for p in r.points:
            pts.setdefault((p["pad"], p["taxel"]), []).append((p["F"], p["c"], r.index))
    fits = [[None] * TAXELS for _ in range(PADS)]
    outliers = set()
    for (pad, tx), v in pts.items():
        a = np.array(v)
        first = fit_taxel(a[:, 0], a[:, 1])                  # free fit, for the outliers
        if first is None:
            continue
        res = a[:, 1] - model(first["Cmax"], first["K"], a[:, 0])
        sigma = max(OUTLIER_FLOOR, 1.4826 * float(np.median(np.abs(res - np.median(res)))))
        keep = np.abs(res) <= OUTLIER_SIGMAS * sigma
        if not keep.all() and keep.sum() >= MIN_POINTS:
            for g in a[~keep, 2]:
                outliers.add((int(g), pad, tx))
        else:
            keep = np.ones(len(a), dtype=bool)
        free = fit_taxel(a[keep, 0], a[keep, 1]) if not keep.all() else first
        f = dict(free) if K is None else fit_taxel(a[keep, 0], a[keep, 1], K)
        f["n_out"] = int((~keep).sum())
        f["method"] = method
        f["K_free"], f["Cmax_free"] = free["K"], free["Cmax"]
        fits[pad][tx] = f
    return fits, outliers


def complete_fits(fits):
    """The calibration table needs all 56 taxels. A taxel without a fit gets the
    median parameters of its pad's fitted taxels, and is listed as filled."""
    out = [[dict(f) if f else None for f in pad] for pad in fits]
    filled = []
    for pad in range(PADS):
        ok = [f for f in out[pad] if f]
        if not ok:
            continue
        med = {k: float(np.median([f[k] for f in ok])) for k in ("Cmax", "K", "f_min", "f_max")}
        if all("K_free" in f for f in ok):
            med["K_free"] = float(np.median([f["K_free"] for f in ok]))
        for tx in range(TAXELS):
            if out[pad][tx] is None:
                out[pad][tx] = {**med, "rms": math.nan, "n": 0, "filled": True, "method": ok[0].get("method")}
                filled.append((pad, tx))
    return out, filled


def standard_count(c, f) -> float:
    """Count above baseline -> standard count with one taxel's fit
    (calibration.md 2.12): 1200 K c / (K c + 6 (Cmax - c)), c in [0, Cmax]."""
    if c <= 0:
        return 0.0
    if c >= f["Cmax"]:
        return STD_CMAX
    return STD_CMAX * f["K"] * c / (f["K"] * c + STD_K * (f["Cmax"] - c))


def force_curve(results: List[GripResult], outliers, fits) -> Optional[dict]:
    """The force curve of a sensor: Cmax and K of one curve fitted to the
    standard counts of all its kept points (filled taxels and outliers left
    out). A force is then F = K c_std / (Cmax - c_std). With the free-K
    method it comes out close to the standard 1200 and 6 N; with the gain
    method it follows the sensor's own shape. None with too few points."""
    F, y = [], []
    for r in results:
        if not r.ok:
            continue
        for p in r.points:
            f = fits[p["pad"]][p["taxel"]]
            if f is None or f.get("filled") or (r.index, p["pad"], p["taxel"]) in outliers:
                continue
            F.append(p["F"])
            y.append(standard_count(p["c"], f))
    fit = fit_taxel(F, y)
    return None if fit is None else {"Cmax": round(fit["Cmax"], 1), "K": round(fit["K"], 3)}


def fit_method_of(fits) -> Optional[str]:
    return next((f.get("method") for pad in fits for f in pad if f and f.get("method")), None)


def k_check(fits) -> Optional[dict]:
    """Median and spread of the free-fit K of the fitted taxels measured up to
    K_CHECK_MIN_FORCE at least, and whether the median is inside K_OK_RANGE.
    None if no taxel has a K_free. With points only below that force, "ok" is
    None: K cannot be measured, nothing is checked."""
    fitted = [f for pad in fits for f in pad if f and not f.get("filled") and f.get("K_free") is not None]
    if not fitted:
        return None
    ks = [f["K_free"] for f in fitted if f["f_max"] >= K_CHECK_MIN_FORCE]
    if not ks:
        top = max(f["f_max"] for f in fitted)
        return {"median": None, "p10": None, "p90": None, "ok": None, "range": list(K_OK_RANGE),
                "text": f"K not checked: the points stop at {top:.1f} N per taxel, too low to measure K "
                        f"(needs {K_CHECK_MIN_FORCE:g} N, the line test reaches it)."}
    med = float(np.median(ks))
    p10, p90 = (float(v) for v in np.percentile(ks, [10, 90]))
    ok = K_OK_RANGE[0] <= med <= K_OK_RANGE[1]
    text = (f"Median free-fit K {med:.1f} N (10th to 90th percentile {p10:.1f} to {p90:.1f} N), "
            + ("close to the standard K of 6 N." if ok else
               f"outside {K_OK_RANGE[0]:g} to {K_OK_RANGE[1]:g} N: with the gain method the taxels still match "
               "each other, but the standard counts do not follow the standard curve 1200 F / (F + 6). "
               "Estimate forces with the force curve of the calibration file."))
    return {"median": med, "p10": p10, "p90": p90, "ok": ok, "range": list(K_OK_RANGE), "text": text}


# ---------------------------------------------------------------- files ---

def slug(text: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "_" for ch in text).strip("_") or "tsf"


def file_part(text: str) -> str:
    """Text safe in a file name on every system: letters, digits, - and _,
    case kept (TSF140-22011 stays as is, A/B becomes A_B)."""
    out = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "-_") else "_" for ch in text)
    return "_".join(p for p in out.split("_") if p) or "TSF"


def clean_name(text) -> str:
    """A name typed on the Setup page or read from the hub: printable
    characters only (the hub pads with NULs), trimmed, at most 64."""
    return "".join(ch for ch in str(text or "") if ch.isprintable()).strip()[:64]


def write_calibration_csv(path, sensor: str, fits, curve: Optional[dict] = None):
    """The per-taxel table as CSV: a serial line, the force curve line (when
    there is one), a header, 56 rows. Its A column (a contact term) is
    always 0."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        fh.write(f"# serial: {sensor}\n")
        if curve:
            fh.write(f"# force_curve: Cmax={curve['Cmax']:.1f}, K={curve['K']:.3f}\n")
        fh.write("pad,taxel,A,Cmax,K,f_min,f_max\n")
        for pad in range(PADS):
            for tx in range(TAXELS):
                f = fits[pad][tx]
                fh.write(f"{pad},{tx},0.0000,{f['Cmax']:.4f},{f['K']:.6f},{f['f_min']:.4f},{f['f_max']:.4f}\n")


def write_inc(path, sensor: str, fingers: List[str], fits, note: str, curve: Optional[dict] = None):
    """The same table as a C++ SensorCalibration initialiser: the sensor
    name, then two pads of 28 {A, Cmax, K, f_min, f_max} rows."""
    name = "k" + "".join(part.capitalize() for part in slug(sensor).split("_"))
    one_line = lambda s: " ".join(str(s).split())          # nothing ends a // comment early
    c_str = one_line(sensor).replace("\\", "\\\\").replace('"', '\\"')
    sensor, note, fingers = one_line(sensor), one_line(note), [one_line(f) for f in fingers]
    method, kc = fit_method_of(fits), k_check(fits)
    about = []
    if method == "gain":
        about.append(f"// Fit: gain method, K fixed at {STD_K:g} N, so the standard count is one gain per taxel, "
                     f"{STD_CMAX:.0f} / Cmax.")
    elif method == "free":
        about.append("// Fit: free-K method, Cmax and K fitted per taxel.")
    if curve:
        about.append(f"// Force curve: standard count = {curve['Cmax']:.1f} * F / (F + {curve['K']:.3f}), "
                     f"so F = {curve['K']:.3f} * c_std / ({curve['Cmax']:.1f} - c_std).")
    if kc:
        about.append(("// NOTE: " if kc["ok"] is False else "// ") + kc["text"])
    lines = [
        "// Copyright (c) 2026 Robotiq, Inc.",
        "//",
        "// Licensed under the BSD-3-Clause license; see LICENSE for details.",
        "",
        f"// {sensor} per-taxel formula calibration, written by the TSF static signal calibrator.",
        f"// {note}",
        *about,
        f"// Pad 0 = finger {fingers[0] or '?'}, pad 1 = {fingers[1] or '?'}.",
        "// Taxel index = row * 4 + column. Columns: A, Cmax, K, f_min (N), f_max (N).",
        "//",
        "//     counts = Cmax * F / (F + K)    (A, the contact term, is always 0)",
        "",
        f"const SensorCalibration {name}{{",
        f'   "{c_str}",',
        "   {{",
    ]
    for pad in range(PADS):
        lines.append("      {{")
        for tx in range(TAXELS):
            f = fits[pad][tx]
            lines.append(f"         {{0.0, {f['Cmax']:.1f}, {f['K']:.3f}, {f['f_min']:.3f}, {f['f_max']:.3f}}},")
        lines.append("      }},")
    lines += ["   }}", "};", ""]
    Path(path).write_text("\n".join(lines), encoding="utf-8")


GRIP_FIELDS = ["index", "position", "rep", "speed", "grip_force_N", "force_per_taxel_N", "contact_gPO",
               "t_start", "t_close", "t_contact", "t_open", "t_end", "duration_s", "drift_counts",
               "discarded", "flags", "settled"]


def write_grips_csv(path, records: List[GripRecord], results: Dict[int, GripResult]):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(GRIP_FIELDS)
        for rec in records:
            r = results.get(rec.index)
            w.writerow([rec.index, position_name(rec.position), rec.rep, rec.speed,
                        f"{r.grip_force:.2f}" if r else "", f"{r.force_per_taxel:.3f}" if r else "",
                        r.contact_gpo if r and r.contact_gpo is not None else "",
                        f"{rec.t_start:.3f}", f"{rec.t_close:.3f}",
                        f"{rec.t_contact:.3f}" if rec.t_contact is not None else "",
                        f"{rec.t_open:.3f}", f"{rec.t_end:.3f}", f"{rec.t_end - rec.t_start:.2f}",
                        f"{r.drift:.1f}" if r else "", int(rec.discarded),
                        "; ".join(r.flags) if r else "",
                        "" if rec.settled is None else int(rec.settled)])


def read_grips_csv(path) -> List[GripRecord]:
    out = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            out.append(GripRecord(
                index=int(row["index"]), position=parse_position(row["position"]),
                rep=int(row["rep"]), speed=int(row["speed"]), t_start=float(row["t_start"]),
                t_close=float(row["t_close"]),
                t_contact=float(row["t_contact"]) if row["t_contact"] else None,
                t_open=float(row["t_open"]), t_end=float(row["t_end"]),
                discarded=row["discarded"] == "1",
                settled=None if row.get("settled", "") == "" else row["settled"] == "1"))
    return out


FIT_FIELDS = ["pad", "taxel", "method", "Cmax", "K", "K_free", "Cmax_free", "rms", "n", "n_out", "filled"]


def write_fits_csv(path, fits):
    """Every taxel's fit with its free-fit K, for the Data tab."""
    def cell(v):
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return ""
        return f"{v:.4f}" if isinstance(v, float) else str(v)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(FIT_FIELDS)
        for pad in range(PADS):
            for tx in range(TAXELS):
                f = fits[pad][tx] or {}
                w.writerow([pad, tx] + [cell(f.get(k)) for k in FIT_FIELDS[2:-1]] + [int(bool(f.get("filled")))])


def write_points_csv(path, results: List[GripResult], outliers=frozenset()):
    """The points of the grips used in the fit; `outlier` 1 marks a point the
    fit then left out (fit_all)."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["grip", "position", "rep", "speed", "pad", "taxel", "force_per_taxel_N", "count", "outlier"])
        for r in results:
            if not r.ok:
                continue
            for p in r.points:
                w.writerow([r.index, position_name(r.position), r.rep, r.speed, p["pad"], p["taxel"],
                            f"{p['F']:.3f}", f"{p['c']:.1f}", int((r.index, p["pad"], p["taxel"]) in outliers)])


def save_raw(raw_dir: Path, rec: GripRecord):
    raw_dir.mkdir(parents=True, exist_ok=True)
    with open(raw_dir / f"grip_{rec.index:03d}_tsf.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["t"] + [f"p{p}_t{t}" for p in range(PADS) for t in range(TAXELS)])
        for t, c in zip(rec.tsf_t, rec.tsf_c):
            w.writerow([f"{t:.4f}"] + list(c))
    with open(raw_dir / f"grip_{rec.index:03d}_gripper.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["t", "gPO", "gOBJ", "gCU"])
        for row in rec.grip:
            w.writerow([f"{row[0]:.4f}", *row[1:]])


def load_raw(raw_dir: Path, rec: GripRecord):
    with open(raw_dir / f"grip_{rec.index:03d}_tsf.csv", newline="", encoding="utf-8") as fh:
        r = csv.reader(fh)
        next(r)
        for row in r:
            rec.tsf_t.append(float(row[0]))
            rec.tsf_c.append([int(v) for v in row[1:]])
    gp = raw_dir / f"grip_{rec.index:03d}_gripper.csv"
    if gp.exists():
        with open(gp, newline="", encoding="utf-8") as fh:
            r = csv.reader(fh)
            next(r)
            rec.grip = [(float(row[0]), int(row[1]), int(row[2]), int(row[3])) for row in r]


# --------------------------------------------------------------- report ---

def report_data(session: dict, results: List[GripResult], fits, filled, force_of, timing,
                outliers=frozenset()) -> dict:
    """What report.html embeds: per taxel its points (F, count, rSP, 1 if left
    out as an outlier), fit, and load/unload curves (median over the repeats at
    each speed)."""
    good = [r for r in results if r.ok]
    taxels = []
    for pad in range(PADS):
        row = []
        for tx in range(TAXELS):
            key = f"{pad}/{tx}"
            mine = [r for r in good if key in r.hys]
            pts = [[round(p["F"], 3), round(p["c"], 1), r.speed, int((r.index, pad, tx) in outliers)]
                   for r in mine for p in r.points if p["pad"] == pad and p["taxel"] == tx]
            per_speed = {}
            for s in SPEEDS:
                rs = [r for r in mine if r.speed == s]
                if not rs:
                    continue
                n = min(len(r.hys[key]) for r in rs)
                curves = np.array([r.hys[key][:n] for r in rs])

                def med(name):
                    v = [getattr(r, name)[key] for r in rs if getattr(r, name)[key] is not None]
                    v = [x for x in v if not (isinstance(x, float) and math.isnan(x))]
                    return float(np.median(v)) if v else None

                per_speed[s] = {
                    "curve": [round(float(v), 1) for v in np.median(curves, axis=0)],
                    "hold": float(np.median([r.hold[pad * TAXELS + tx] for r in rs])),
                    "after_02": med("after_02"), "after_1": med("after_1"),
                    "residual": med("residual"), "back30": med("back30"),
                }
            f = fits[pad][tx]
            row.append({"fit": f and {k: (None if isinstance(v, float) and math.isnan(v) else v)
                                      for k, v in f.items()},
                        "filled": (pad, tx) in filled, "points": pts, "speeds": per_speed})
        taxels.append(row)
    return {"session": session, "timing": timing, "hys_dt": HYS_DT, "hys_before": HYS_BEFORE,
            "fit_method": fit_method_of(fits), "std": {"Cmax": STD_CMAX, "K": STD_K}, "k_check": k_check(fits),
            "force_table": [[s, force_of(s)] for s in SPEEDS], "taxels": taxels,
            "grips": {"total": len(results), "used": len(good),
                      "flagged": sum(1 for r in results if r.flags),
                      "early": sum(1 for r in results if FLAG_EARLY in r.flags),
                      "not_back": sum(1 for r in results if FLAG_NOT_BACK in r.flags),
                      "outliers": len(outliers)}}


def to_json(obj) -> str:
    def clean(o):
        if isinstance(o, float):
            return None if math.isnan(o) or math.isinf(o) else round(o, 4)
        if isinstance(o, dict):
            return {str(k): clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        return o
    return json.dumps(clean(obj), separators=(",", ":"))


def result_to_dict(r: GripResult) -> dict:
    d = asdict(r)
    d.pop("hys")
    d.pop("baseline")
    d["ok"] = r.ok
    return d
