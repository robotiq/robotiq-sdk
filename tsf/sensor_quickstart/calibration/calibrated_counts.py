"""Draft: convert TSF static raw counts to calibrated (standard) counts.

> This is a draft, written in plain Python (no numpy) so that it can be
> ported line for line to C. It can change at any time.

It reads the calibration file written by the TSF static signal calibrator
(`tsf_calibration_<sensor>_gain.csv`, gain method, or `..._free_k.csv`,
free-K method; older sessions name the gain file `_K6`; see
static_signal_calibrator/README.md, "Calibration file") and applies
calibration.md section 2.12 to every taxel:

    m        = raw - baseline                    count above the at-rest level
    c        = (I + S)^-1 m                      load spread removed (optional), per pad and column
    F        = K * c / (Cmax - c)                count -> force, taxel formula
    c_std    = 1200 * F / (F + 6)                force -> standard count

The two steps combine into one expression, with no division by zero inside
the range 0 <= c <= Cmax:

    c_std = 1200 * K * c / (K * c + 6 * (Cmax - c))

With K = 6 (the `_gain` file, recommended) it is the gain 1200 / Cmax.

The load spread: a pressed taxel also raises the taxels up to two rows above
and below it in the same column. Each row of the file gives the shares this
taxel reads of the taxels 2 rows up, 1 up, 1 down and 2 down (S_m2, S_m1,
S_p1, S_p2), so the 7 counts m of a column are m = (I + S) c, c the counts
without spread. remove_spread() solves this for c. Files without the S
columns (older sessions, full-pad sessions write zeros) leave m unchanged.
The removal is experimental and off by default (to_standard(..., spread=True)
to use it): it is checked only for clearing rows that are not loaded, and
could remove a light contact next to a strong one (calibration.md 2.12).

To estimate the force on a taxel from its standard count, use the force curve
of the file (line `# force_curve: Cmax=..., K=...`), fitted on the sensor's
calibrated points: F = K * c_std / (Cmax - c_std). Valid for a contact that
covers the whole taxel, about +-20 % per taxel (calibration.md 2.12).

Order of the 56 values: pad 0 then pad 1, as `SensorData.fingers[0]` and
`fingers[1]` of protocol.py; taxel = index in `static_tactile` (row * 4 + column).

Use:

    cal = load_calibration("tsf_calibration_TSF-XXXXX_gain.csv")
    base = Baseline()
    for frame in frames_with_fingers_open:       # about 0.5 s, nothing touching
        base.add(raw_counts(frame))
    baseline = base.value()
    c_std = to_standard(raw_counts(frame), baseline, cal)
    force = [standard_to_force(c, cal) for c in c_std]      # N, whole-taxel contacts

Run `python calibrated_counts.py <session folder> [grip index]` to convert one
grip of a calibrator session and print raw and standard counts of its loaded
taxels.
"""

import csv
import sys
from pathlib import Path

PADS = 2
TAXELS = 28
N = PADS * TAXELS

STD_CMAX = 1200.0   # counts, standard response (calibration.md 2.9)
STD_K = 6.0         # N
ROWS, COLS = 7, 4   # taxel = row * COLS + column
SPREAD_FIELDS = ("S_m2", "S_m1", "S_p1", "S_p2")
SPREAD_ROWS = (-2, -1, 1, 2)


class TaxelCal:
    """One row of the calibration file: c(F) = Cmax * F / (F + K)."""

    __slots__ = ("cmax", "k", "f_min", "f_max", "spread")

    def __init__(self, cmax, k, f_min, f_max, spread=(0.0, 0.0, 0.0, 0.0)):
        self.cmax, self.k, self.f_min, self.f_max = cmax, k, f_min, f_max
        self.spread = tuple(spread)     # shares of the taxels at rows -2, -1, +1, +2


class Calibration:
    """The 56 taxels of one sensor, index = pad * 28 + taxel, and the force
    curve: standard count = curve_cmax * F / (F + curve_k)."""

    def __init__(self, serial, taxels, curve_cmax=STD_CMAX, curve_k=STD_K):
        self.serial = serial
        self.taxels = taxels    # list of N TaxelCal
        self.curve_cmax, self.curve_k = curve_cmax, curve_k


def load_calibration(path):
    """Read a calibrator CSV: '# serial: ...', '# force_curve: Cmax=..., K=...'
    (files written before it existed: the standard 1200 and 6 N), a header,
    then 56 rows pad,taxel,A,Cmax,K,f_min,f_max,S_m2,S_m1,S_p1,S_p2 (no S
    columns in older files: no spread). Raises ValueError if a taxel is
    missing."""
    serial = ""
    curve = {"cmax": STD_CMAX, "k": STD_K}
    taxels = [None] * N
    with open(path, newline="", encoding="utf-8") as fh:
        lines = []
        for line in fh:
            if line.startswith("#"):
                key, _, value = line[1:].partition(":")
                key = key.strip().lower()
                if key == "serial":
                    serial = value.strip()
                elif key == "force_curve":
                    for part in value.split(","):
                        name, _, v = part.partition("=")
                        curve[name.strip().lower()] = float(v)
                continue
            lines.append(line)
    for row in csv.DictReader(lines):
        pad, tx = int(row["pad"]), int(row["taxel"])
        if not (0 <= pad < PADS and 0 <= tx < TAXELS):
            raise ValueError(f"{path}: pad {pad}, taxel {tx} out of range")
        spread = [float(row.get(name) or 0.0) for name in SPREAD_FIELDS]
        taxels[pad * TAXELS + tx] = TaxelCal(float(row["Cmax"]), float(row["K"]),
                                             float(row["f_min"]), float(row["f_max"]), spread)
    missing = [i for i, t in enumerate(taxels) if t is None]
    if missing:
        raise ValueError(f"{path}: {len(missing)} taxels missing, first pad "
                         f"{missing[0] // TAXELS} taxel {missing[0] % TAXELS}")
    return Calibration(serial, taxels, curve["cmax"], curve["k"])


def raw_counts(sensor_data):
    """The 56 static counts of a protocol.SensorData, pad 0 first."""
    return list(sensor_data.fingers[0].static_tactile) + list(sensor_data.fingers[1].static_tactile)


class Baseline:
    """At-rest level of each taxel: mean of the frames added (fingers open,
    nothing touching the pads, after the counts have settled)."""

    def __init__(self):
        self.sum = [0.0] * N
        self.count = 0

    def add(self, raw):
        for i in range(N):
            self.sum[i] += raw[i]
        self.count += 1

    def value(self):
        if self.count == 0:
            raise ValueError("no baseline frame")
        return [s / self.count for s in self.sum]


def taxel_to_standard(c, t):
    """Count above baseline -> standard count, for one taxel.
    c is clamped to [0, Cmax]: below 0 is noise, above Cmax the taxel is
    saturated and reads the standard ceiling, 1200."""
    if c <= 0.0:
        return 0.0
    if c >= t.cmax:
        return STD_CMAX
    return STD_CMAX * t.k * c / (t.k * c + STD_K * (t.cmax - c))


def remove_spread(m, cal):
    """56 counts above baseline -> 56 counts without the load spread.

    Per pad and column, the 7 counts read m = (I + S) c: each taxel reads its
    own count plus its shares (S_m2 ... S_p2) of the taxels up to two rows
    away. Solved for c by Gaussian elimination (the matrix is diagonally
    dominant, no pivoting needed). Negative counts (noise) are taken as 0
    before and after."""
    out = [max(0.0, v) for v in m]
    for pad in range(PADS):
        for col in range(COLS):
            idx = [pad * TAXELS + r * COLS + col for r in range(ROWS)]
            a = [[1.0 if r == q else 0.0 for q in range(ROWS)] for r in range(ROWS)]
            for r in range(ROWS):
                for share, off in zip(cal.taxels[idx[r]].spread, SPREAD_ROWS):
                    if 0 <= r + off < ROWS:
                        a[r][r + off] = share
            b = [out[i] for i in idx]
            for p in range(ROWS):                      # forward elimination
                for r in range(p + 1, ROWS):
                    f = a[r][p] / a[p][p]
                    if f:
                        for q in range(p, ROWS):
                            a[r][q] -= f * a[p][q]
                        b[r] -= f * b[p]
            c = [0.0] * ROWS
            for r in range(ROWS - 1, -1, -1):          # back substitution
                c[r] = (b[r] - sum(a[r][q] * c[q] for q in range(r + 1, ROWS))) / a[r][r]
            for r, i in enumerate(idx):
                out[i] = max(0.0, c[r])
    return out


def to_standard(raw, baseline, cal, spread=False):
    """56 raw counts -> 56 standard counts. spread=True removes the load
    spread first (experimental, see remove_spread())."""
    m = [raw[i] - baseline[i] for i in range(N)]
    c = remove_spread(m, cal) if spread else m
    return [taxel_to_standard(c[i], cal.taxels[i]) for i in range(N)]


def taxel_force(c, t):
    """Count above baseline -> force on the taxel (N), with its own formula.
    Only meaningful for a contact that covers the whole taxel, and between
    f_min and f_max (calibration.md 2.9 and 2.11). None when saturated."""
    if c <= 0.0:
        return 0.0
    if c >= t.cmax:
        return None
    return t.k * c / (t.cmax - c)


def standard_to_force(c_std, cal):
    """Standard count -> approximate force on the taxel (N), with the force
    curve of the calibration file. Only for a contact that covers the whole
    taxel: a partly covered taxel reads a smaller force. None at or above the
    curve's ceiling, where any force fits."""
    if c_std <= 0.0:
        return 0.0
    if c_std >= cal.curve_cmax:
        return None
    return cal.curve_k * c_std / (cal.curve_cmax - c_std)


# --- Demo on a calibrator session ------------------------------------------

def _demo(session, grip):
    session = Path(session)
    cal_files = (sorted(session.glob("tsf_calibration_*_gain.csv")) or sorted(session.glob("tsf_calibration_*_K6.csv"))
                 or sorted(session.glob("tsf_calibration_*.csv")))
    if not cal_files:
        sys.exit(f"no calibration file in {session}")
    cal = load_calibration(cal_files[0])
    with open(session / "grips.csv", newline="", encoding="utf-8") as fh:
        info = next(r for r in csv.DictReader(fh) if int(r["index"]) == grip)
    t_close, t_open = float(info["t_close"]), float(info["t_open"])
    base, hold = Baseline(), []
    with open(session / "raw" / f"grip_{grip:03d}_tsf.csv", newline="", encoding="utf-8") as fh:
        for row in csv.reader(fh):
            if row[0] == "t":
                continue
            t, raw = float(row[0]), [float(v) for v in row[1:N + 1]]
            if t_close - 0.5 <= t < t_close:
                base.add(raw)
            elif t_open - 0.5 <= t < t_open:
                hold.append(raw)
    if not hold:
        sys.exit("no frame at the end of the hold")
    baseline = base.value()
    raw = [sorted(h[i] for h in hold)[len(hold) // 2] for i in range(N)]   # median of the last 0.5 s
    std = to_standard(raw, baseline, cal)
    print(f"{cal_files[0].name}, grip {grip}: {info['position']}, "
          f"{float(info['force_per_taxel_N']):.1f} N per taxel")
    print(f"force curve: {cal.curve_cmax:.0f} * F / (F + {cal.curve_k:.2f})")
    print(f"{'pad':>3} {'taxel':>5} {'raw-base':>9} {'standard':>9} {'force N':>8}")
    for i in range(N):
        c = raw[i] - baseline[i]
        if c > 50:
            f = standard_to_force(std[i], cal)
            print(f"{i // TAXELS:>3} {i % TAXELS:>5} {c:>9.0f} {std[i]:>9.0f} {'-' if f is None else f'{f:.1f}':>8}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    _demo(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0)
