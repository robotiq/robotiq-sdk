"""
Write the data files of this folder, the measurements behind the
calibration.md figures, from the raw test sessions.

    python extract_data.py <mechatronics_toolbox>/data [<calibrator session folder>]

Sources: test sessions of the mechatronics_toolbox (Robotiq internal), all on
the same sensor (TSF85 TH100054, fingers TP222009 = pad 0 and TP222011 =
pad 1) and gripper (2F-85 C-61811):

- tsf85_indenter_20261117_085913: indenter test, configs B01 to B11: a jig
  presses chosen taxels with 4 x 4 mm flat tips (bridged when two pressed
  taxels are side by side);
- tsf85_split_sock_20261125_094808: split-sock test, config F1 = all 28
  taxels flat (the full-pad points);
- tsf85_line_20261126_114458: line test, configs L0 to L6, one row of 4
  taxels per grip.

Each grip: close from fully open, 5 s hold after object detection
(gOBJ = 2), open. The grip force is measured by a load cell between the
indenters. Force and counts of a grip are the mean over the last 0.5 s of the
hold (4.5 to 5 s after detection); count = taxel reading minus its mean with
the fingers open just before the grip. Grid grips only.

Files written:

- calibration_points.csv: line (L0-L6) and full-pad (F1) points, one row per
  loaded taxel and grip;
- grip_force_points.csv: grip force of every grip at force parameter 0, all
  configs of the three tests;
- indenter_grips.csv: indenter test, configs B02 to B11, one row per grip
  with the count of all 56 taxels (the unloaded ones show the load spread);
- grip_signals_L3_S255_F255_r1.csv: one line-test grip (line 3, speed 255,
  force 255) against time, resampled every 10 ms: probe force and the sum of
  the 4 loaded taxels of each finger minus the open-finger baseline.

With a calibrator session folder (static_signal_calibrator/data/calib_...),
also calibrator_points_pad0_taxel13.csv: the points of pad 0, taxel 13.
"""

import csv
import gzip
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
INDENTER = "tsf85_indenter_20261117_085913"
SPLIT = "tsf85_split_sock_20261125_094808"
LINE = "tsf85_line_20261126_114458"
SIGNAL_GRIP = ("L3", "S255_F255_r1")


def configs(root: Path, session: str):
    """The config folders of a session (skips the reference fingers and rejected runs)."""
    for d in sorted((root / session).iterdir()):
        if (d / "summary.csv").is_file() and not d.name.startswith(("A_", "_", "no_")):
            yield d


def grid_rows(folder: Path):
    return [r for r in csv.DictReader(open(folder / "summary.csv", newline="")) if r["kind"] == "grid"]


def write_csv(name, header_note, fields, rows):
    with open(HERE / name, "w", newline="", encoding="utf-8") as fh:
        fh.write(f"# {header_note} Written by extract_data.py, see its docstring.\n")
        w = csv.DictWriter(fh, fields)
        w.writeheader()
        w.writerows(rows)
    print(f"{name}: {len(rows)} rows")


def calibration_points(root):
    rows = []
    for test, session, keys in (("line", LINE, [f"L{i}" for i in range(7)]), ("full pad", SPLIT, ["F1"])):
        for key in keys:
            folder = next((root / session).glob(f"{key}_*"))
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
            loaded = [meta["taxels_f0"], meta["taxels_f1"]]
            for r in grid_rows(folder):
                for pad in (0, 1):
                    for t in loaded[pad]:
                        rows.append({"test": test, "config": key, "grip": r["name"],
                                     "speed_request": r["speed_request"], "force_request": r["force_request"],
                                     "grip_force_N": r["grip_force_N"], "pad": pad, "taxel": t,
                                     "loaded_taxels": len(loaded[pad]), "count": r[f"f{pad}_t{t}_end"]})
    write_csv("calibration_points.csv", f"Line test {LINE}, configs L0-L6; full pad: split-sock test {SPLIT}, config F1.",
              ["test", "config", "grip", "speed_request", "force_request", "grip_force_N",
               "pad", "taxel", "loaded_taxels", "count"], rows)


def grip_force_points(root):
    rows = []
    for test, session in (("indenter", INDENTER), ("split sock", SPLIT), ("line", LINE)):
        for folder in configs(root, session):
            for r in grid_rows(folder):
                if r["force_request"] == "0":
                    rows.append({"test": test, "config": folder.name.split("_")[0], "grip": r["name"],
                                 "speed_request": r["speed_request"], "grip_force_N": r["grip_force_N"]})
    write_csv("grip_force_points.csv", f"Force parameter 0, every grid grip of {INDENTER}, {SPLIT} and {LINE}.",
              ["test", "config", "grip", "speed_request", "grip_force_N"], rows)


def grip_signals(root):
    key, grip = SIGNAL_GRIP
    folder = next((root / LINE).glob(f"{key}_*"))
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    summ = next(r for r in grid_rows(folder) if r["name"] == grip)
    t_close, t_det, t_open = (float(summ[k]) for k in ("t_close_s", "t_detection_s", "t_open_s"))
    with gzip.open(folder / "cycles" / f"{grip}_force.csv.gz", "rt") as fh:
        f = np.loadtxt(fh, delimiter=",", skiprows=1)
    z = np.load(folder / "cycles" / f"{grip}_tactile.npz")
    cols = [str(c) for c in z["columns"]]
    tt, X = z["time_s"], z["data"].astype(float)
    pre = (tt >= t_close - 0.5) & (tt < t_close)
    t = np.round(np.arange(0, min(f[-1, 0], tt[-1]), 0.01), 3)
    out = {"t_s": t, "force_N": np.interp(t, f[:, 0], np.abs(f[:, 2]))}
    for pad in (0, 1):
        s = X[:, [cols.index(f"f{pad}_taxel_{k}") for k in meta[f"taxels_f{pad}"]]].sum(axis=1)
        ok = ~np.isnan(s)
        out[f"line_f{pad}"] = np.interp(t, tt[ok], s[ok] - s[pre & ok].mean())
    rows = [{k: f"{v[i]:.3f}" if k != "t_s" else f"{v[i]:.2f}" for k, v in out.items()} for i in range(len(t))]
    write_csv(f"grip_signals_{key}_{grip}.csv",
              f"Line test {LINE}, {key} {grip} (taxels {meta['taxels_f0']}). Marks (s): "
              f"t_close={t_close:.6f} t_detection={t_det:.6f} t_open={t_open:.6f}.",
              list(out), rows)


def indenter_grips(root):
    """Indenter configs B02 to B11 (B01 loads every taxel): grip force and the
    count of all 56 taxels of each grip, loaded or not."""
    rows = []
    for folder in configs(root, INDENTER):
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        if len(meta["taxels_loaded"]) >= 28:
            continue
        for r in grid_rows(folder):
            row = {"config": meta["config"], "grip": r["name"], "grip_force_N": r["grip_force_N"],
                   "loaded_taxels": " ".join(str(t) for t in meta["taxels_loaded"])}
            row.update({f"f{pad}_t{t}": r[f"f{pad}_t{t}_end"] for pad in (0, 1) for t in range(28)})
            rows.append(row)
    write_csv("indenter_grips.csv", f"Indenter test {INDENTER}, configs B02-B11, the same taxels loaded on both pads "
              "by 4 x 4 mm flat tips (bridged when two loaded taxels are side by side).",
              list(rows[0]), rows)


def calibrator_points(session: Path):
    rows = [r for r in csv.DictReader(open(session / "points.csv", newline="")) if r["pad"] == "0" and r["taxel"] == "13"]
    write_csv("calibrator_points_pad0_taxel13.csv", f"Static signal calibrator session {session.name}, pad 0, taxel 13.",
              list(rows[0]), rows)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    calibration_points(root)
    grip_force_points(root)
    grip_signals(root)
    indenter_grips(root)
    if len(sys.argv) > 2:
        calibrator_points(Path(sys.argv[2]))
