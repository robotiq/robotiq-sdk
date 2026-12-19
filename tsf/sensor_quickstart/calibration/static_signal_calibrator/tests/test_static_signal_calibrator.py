"""Tests of the calibrator without hardware: the fit, the extraction of one
grip, the calibration files, and a whole session on the simulated rig."""

import csv
import json
import math
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

import analysis as an  # noqa: E402
from devices import Clock, SimRig  # noqa: E402
from runner import Runner, rebuild  # noqa: E402

FORCE = an.ForceTable([(0, 15.0), (255, 140.0)])
_rigs = []


def _sim_rig(clock, *args, **kwargs):
    rig = SimRig(clock, *args, **kwargs)
    _rigs.append(rig)
    return rig


@pytest.fixture(autouse=True)
def _stop_sim_rigs():
    # a rig left streaming at 60x real time takes the CPU from the next tests
    yield
    while _rigs:
        _rigs.pop().stop()


def test_force_table_interpolates():
    assert FORCE(0) == 15.0
    assert FORCE(255) == 140.0
    assert FORCE(127.5) == pytest.approx(77.5)


def test_force_table_file_loads():
    t = an.load_force_profile(an.DEFAULT_PROFILE, an.PROFILE_DIR)
    assert t.name == "2F-85_default" and "Default profile" in t.description
    # gauge-measured: flat at low speed, then rising (calibration.md 2.3)
    assert t(0, 3) == pytest.approx(19.9) and t(250, 3) == pytest.approx(173.2)
    assert t(50, 3) - t(0, 3) < 10 and t(150, 3) > t(100, 3) > t(50, 3)


def test_profile_files_open_cleanly_in_a_spreadsheet():
    # no comma in the description lines: a spreadsheet would split them into columns
    for f in an.PROFILE_DIR.glob("*.csv"):
        notes = [l for l in f.read_text(encoding="utf-8").splitlines() if l.startswith("#")]
        assert notes and not any("," in l for l in notes), f.name


def test_template_is_not_a_profile_and_saves_from_a_spreadsheet(tmp_path):
    # the template is not listed, nor loadable by name
    assert "_template" not in [p["name"] for p in an.list_force_profiles()]
    with pytest.raises(ValueError):
        an.load_force_profile("_template", an.PROFILE_DIR)
    # filled in a spreadsheet: L3 only, the other columns empty, trailing commas and a BOM
    text = (an.PROFILE_DIR / "_template.csv").read_text(encoding="utf-8").splitlines()
    filled = [l + ",,," if l.startswith("#") else l for l in text if not l[:1].isdigit()]
    filled += [f"{s},,,,{20 + s * .6:.1f},,," for s in range(0, 251, 25)]
    p = tmp_path / "2F-85_C-1.csv"
    p.write_text("\ufeff" + "\n".join(filled) + "\n", encoding="utf-8")
    t = an.ForceTable.load(p)
    assert t.columns == ["L3"] and t.estimated_from == "L3" and t(250, 3) == pytest.approx(170)
    assert "," not in t.description and t.description.startswith("Grip force of 2F-85")
    # a column filled at some speeds only is refused
    p.write_text("rSP,L3,L4\n0,20,\n250,170,180\n", encoding="utf-8")
    with pytest.raises(ValueError, match="column L4"):
        an.ForceTable.load(p)


@pytest.mark.parametrize("Cmax,K,divisor", [(1200, 8.0, 4), (1000, 5.5, 28), (900, 12.0, 4)])
def test_fit_recovers_parameters(Cmax, K, divisor):
    # divisor: loaded taxels per pad, 4 for a line, 28 for the full pad
    rng = np.random.default_rng(1)
    F = np.repeat([FORCE(s) / divisor for s in an.SPEEDS], 10)
    y = an.model(Cmax, K, F) * (1 + rng.normal(0, .01, len(F)))
    f = an.fit_taxel(F, y)
    assert f["Cmax"] == pytest.approx(Cmax, rel=.08)
    assert f["K"] == pytest.approx(K, rel=.12)
    assert f["rms"] < 20
    assert f["f_min"] == pytest.approx(F.min()) and f["f_max"] == pytest.approx(F.max())


def test_fit_needs_enough_points():
    assert an.fit_taxel([1, 2, 3], [10, 20, 30]) is None
    assert an.fit_taxel([1, 2, 3], [10, 20, 30], K=6) is None


def test_fit_with_k_fixed():
    F = np.repeat([FORCE(s) / 4 for s in an.SPEEDS], 10)
    y = an.model(1000, 6.0, F) * (1 + np.random.default_rng(2).normal(0, .01, len(F)))
    f = an.fit_taxel(F, y, K=6)
    assert f["K"] == 6.0 and f["Cmax"] == pytest.approx(1000, rel=.01)


def _points_results(F, y, pad=0, taxel=5):
    res = []
    for i, (f, c) in enumerate(zip(F, y)):
        r = _result(i, [])
        r.points = [{"pad": pad, "taxel": taxel, "F": float(f), "c": float(c)}]
        res.append(r)
    return res


def test_fit_all_gain_is_the_default_and_keeps_the_free_k():
    F = np.repeat([FORCE(s) / 4 for s in an.SPEEDS], 10)
    y = an.model(1100, 9.0, F) + np.random.default_rng(4).normal(0, 4, len(F))
    res = _points_results(F, y)
    f = an.fit_all(res)[0][0][5]
    assert f["method"] == "gain" and f["K"] == an.STD_K
    assert f["K_free"] == pytest.approx(9.0, rel=.1) and f["Cmax_free"] == pytest.approx(1100, rel=.05)
    g = an.fit_all(res, "free")[0][0][5]
    assert g["method"] == "free" and g["K"] == g["K_free"] == pytest.approx(9.0, rel=.1)
    with pytest.raises(ValueError):
        an.fit_all(res, "m5")


def _fits_with_k_free(k_free):
    return [[{"Cmax": 1000.0, "K": 6.0, "K_free": k_free + .01 * t, "f_min": 3.75, "f_max": 34.4, "rms": 5.0,
              "n": 110, "method": "gain"} for t in range(28)] for _ in range(2)]


def test_k_check_reports_the_median_without_judging_it():
    near, far = an.k_check(_fits_with_k_free(5.7)), an.k_check(_fits_with_k_free(9.5))
    assert near["median"] == pytest.approx(5.835, abs=.01) and far["median"] > 9
    assert "ok" not in far and far["text"].startswith("Median free-fit K")
    assert an.k_check([[None] * 28, [None] * 28]) is None
    low = _fits_with_k_free(9.5)
    for pad in low:
        for f in pad:
            f["f_max"] = 4.4                            # full-pad socks: K cannot be measured
    kc = an.k_check(low)
    assert kc["median"] is None and "not measured" in kc["text"]


def test_inc_says_the_fit_method_and_the_k(tmp_path):
    an.write_inc(tmp_path / "a.inc", "TSF140-X", ["A", "B"], _fits_with_k_free(5.7), "note")
    a = (tmp_path / "a.inc").read_text()
    assert "Fit: gain method, K fixed at 6 N" in a and "Median free-fit K" in a and "NOTE" not in a
    assert "Force curve" not in a
    an.write_inc(tmp_path / "b.inc", "TSF140-X", ["A", "B"], _fits_with_k_free(9.5), "note", {"Cmax": 1043.2, "K": 3.54})
    b = (tmp_path / "b.inc").read_text()
    assert "// Median free-fit K 9." in b and "NOTE" not in b                 # information, no warning
    assert "// Force curve: standard count = 1043.2 * F / (F + 3.540)" in b
    an.write_fits_csv(tmp_path / "fits.csv", _fits_with_k_free(9.5))
    rows = list(csv.DictReader(open(tmp_path / "fits.csv")))
    assert len(rows) == 56 and rows[0]["method"] == "gain" and float(rows[0]["K_free"]) == pytest.approx(9.5)


def test_force_curve_follows_the_sensor_shape():
    # every taxel with K 3.5 N: the gain method gives each the same curve,
    # which the force curve recovers, not the standard 1200 and 6 N
    F = np.repeat([FORCE(s) / 4 for s in an.SPEEDS], 10)
    res = []
    for t, cmax in ((5, 900.0), (6, 1300.0)):
        res += _points_results(F, an.model(cmax, 3.5, F), taxel=t)
    for i, r in enumerate(res):
        r.index = i
    for method, k in (("gain", 3.5), ("free", an.STD_K)):
        fits, outliers = an.fit_all(res, method)
        curve = an.force_curve(res, outliers, fits)
        assert curve["K"] == pytest.approx(k, rel=.15), method
    assert an.force_curve([], set(), fits) is None
    assert an.standard_count(-5, fits[0][5]) == 0 and an.standard_count(1e6, fits[0][5]) == an.STD_CMAX


def _synthetic_grip(position=2, speed=125, level=800.0, after_open=None):
    """A grip at 60 Hz: baseline 1000, rise at contact, decay after open.
    after_open(dt): the level above the baseline dt s after the open instead."""
    rec = an.GripRecord(index=0, position=position, rep=0, speed=speed)
    rec.t_start, rec.t_close, rec.t_contact, rec.t_open, rec.t_end = 0.0, 0.55, 1.5, 3.5, 8.5
    loaded = set(an.loaded_taxels(position))
    for k in range(int(8.5 * 60)):
        t = k / 60
        lv = 0.0
        if rec.t_contact <= t < rec.t_open:
            lv = level * (1 - math.exp(-(t - rec.t_contact) / .09))
        elif t >= rec.t_open:
            lv = after_open(t - rec.t_open) if after_open else level * math.exp(-(t - rec.t_open) / .5)
        rec.tsf_t.append(t)
        rec.tsf_c.append([1000 + (lv if (i % 28) in loaded else 0) for i in range(56)])
        rec.grip.append((t, 200 if t >= rec.t_contact else 3, 2 if rec.t_contact <= t < rec.t_open else 3, 0))
    return rec


def test_extract_one_grip():
    rec = _synthetic_grip()
    r = an.extract(rec, an.DEFAULT_TIMING, FORCE)
    assert r.flags == []
    assert len(r.points) == 8                       # 4 taxels x 2 pads
    assert {p["taxel"] for p in r.points} == {8, 9, 10, 11}
    assert all(p["c"] == pytest.approx(800, abs=1) for p in r.points)
    assert r.force_per_taxel == pytest.approx(FORCE(125) / 4)
    assert r.residual["0/8"] == pytest.approx(math.exp(-1 / .5), abs=.03)
    assert r.back30["0/8"] == pytest.approx(.5 * math.log(800 / 30), abs=.05)
    assert r.contact_gpo == 200
    assert len(r.hys["0/8"]) > 100


def test_extract_flags_no_contact():
    rec = _synthetic_grip()
    rec.t_contact = None
    r = an.extract(rec, an.DEFAULT_TIMING, FORCE)
    assert "no contact" in r.flags and not r.ok and r.points == []


def test_calibration_files(tmp_path):
    fits = [[{"Cmax": 1000.0 + t, "K": 8.0, "f_min": 3.75, "f_max": 34.4, "rms": 5.0, "n": 110}
             for t in range(28)] for _ in range(2)]
    fits[1][5] = None
    full, filled = an.complete_fits(fits)
    assert filled == [(1, 5)] and full[1][5]["Cmax"] == pytest.approx(np.median([1000 + t for t in range(28) if t != 5]))
    an.write_calibration_csv(tmp_path / "c.csv", "TSF140-X", full)
    lines = (tmp_path / "c.csv").read_text().splitlines()
    assert lines[0] == "# serial: TSF140-X"
    assert lines[1] == "pad,taxel,A,Cmax,K,f_min,f_max,S_m2,S_m1,S_p1,S_p2"
    rows = list(csv.DictReader(lines[1:]))
    assert len(rows) == 56 and all(float(r["Cmax"]) > 0 and float(r["K"]) > 0 for r in rows)
    an.write_inc(tmp_path / "c.inc", "TSF140-X", ["A", "B"], full, "note")
    inc = (tmp_path / "c.inc").read_text()
    assert "const SensorCalibration kTsf140X{" in inc and inc.count("{0.0, ") == 56
    # no spread measured: zeros, in the CSV and in the .inc array
    assert all(float(r[k]) == 0 for r in rows for k in an.SPREAD_FIELDS)
    assert "const float kTsf140XSpread[2][28][4] = {" in inc and inc.count("{0.0000f, 0.0000f, 0.0000f, 0.0000f}") == 56


def test_settled_waits_for_the_tail():
    t = np.arange(0, 6, 1 / 60)
    tail = 600 * np.exp(-t / .5)                       # fading after an open at t = 0
    c = np.zeros((len(t), 56)) + 1000
    c[:, 3] += tail
    base = [1000.0] * 56
    at = lambda now: an.settled(t[t <= now], c[t <= now], base, [3], now)
    assert not at(1.0)                                 # 80 counts above, falling fast
    assert not at(2.0)                                 # under 30 above, but still falling ~70 counts/s
    assert at(3.0)                                     # a few counts above, falling < 15 counts/s
    c2 = c.copy()
    c2[:, 3] += 50                                     # level stays 50 above: not back
    assert not an.settled(t, c2, base, [3], 5.9)
    assert an.settled(t, c2, None, [3], 5.9)           # no baseline: only "not falling"


def _result(index, flags, points=True):
    return an.GripResult(index=index, position=0, rep=0, speed=125, grip_force=76.0, force_per_taxel=19.0,
                         contact_gpo=210, duration=9.0, baseline=[], hold=[0.0] * 56, drift=0.0,
                         flags=list(flags), points=[{"pad": 0, "taxel": 0, "F": 19.0, "c": 600.0}] if points else [],
                         residual={}, after_02={}, after_1={}, back30={}, hys={})


def test_extract_tells_a_fading_tail_from_an_offset():
    # the wait timed out on both; only the tail still falls at the end
    tail = _synthetic_grip(after_open=lambda dt: 800 * math.exp(-dt / 2.0))
    offset = _synthetic_grip(after_open=lambda dt: 50 + 750 * math.exp(-dt / .3))
    for rec in (tail, offset):
        rec.settled = False
    r_tail, r_offset = (an.extract(r, an.DEFAULT_TIMING, FORCE) for r in (tail, offset))
    assert r_tail.flags == [an.FLAG_NOT_BACK, an.FLAG_FALLING]
    assert r_offset.flags == [an.FLAG_NOT_BACK]
    assert r_tail.ok and r_offset.ok                    # their own baseline was fine


def test_grip_after_an_offset_is_kept():
    # the counts stopped above the baseline: the next grip's baseline holds the offset
    recs = [an.GripRecord(index=i, position=0, rep=0, speed=125) for i in range(2)]
    results = {0: _result(0, [an.FLAG_NOT_BACK]), 1: _result(1, [])}
    assert an.mark_early_starts(recs, results) == []
    assert results[1].ok and results[1].points


def test_grip_after_a_time_out_is_left_out():
    recs = [an.GripRecord(index=i, position=0, rep=0, speed=125) for i in range(3)]
    results = {0: _result(0, [an.FLAG_NOT_BACK, an.FLAG_FALLING]), 1: _result(1, []), 2: _result(2, [])}
    assert an.mark_early_starts(recs, results) == [1]
    assert results[0].ok                               # its own baseline was fine
    assert not results[1].ok and results[1].points == []
    assert results[2].ok
    assert an.mark_early_starts(recs, results) == []   # marking twice changes nothing
    # a new sock position starts from a fresh wait: not marked
    recs[1].position = 1
    results[1] = _result(1, [])
    assert an.mark_early_starts(recs, results) == []


def test_outlier_points_are_left_out():
    F = np.repeat([FORCE(s) / 4 for s in an.SPEEDS], 10)
    y = an.model(1100, 8.0, F) + np.random.default_rng(3).normal(0, 6, len(F))
    y[17] -= 300                                       # one bad point
    fits, outliers = an.fit_all(_points_results(F, y), "free")
    f = fits[0][5]
    assert outliers == {(17, 0, 5)} and f["n_out"] == 1 and f["n"] == len(F) - 1
    assert f["Cmax"] == pytest.approx(1100, rel=.03) and f["rms"] < 10


def test_outliers_come_from_the_free_fit_whatever_the_method():
    # a taxel far from the standard K: a K = 6 N first fit would leave its
    # low-force points out for the shape error, not for being bad grips
    F = np.repeat([FORCE(s) / 4 for s in an.SPEEDS], 10)
    y = an.model(1300, 11.0, F) + np.random.default_rng(5).normal(0, 5, len(F))
    y[17] -= 300
    res = _points_results(F, y)
    free_fits, free_out = an.fit_all(res, "free")
    k6_fits, k6_out = an.fit_all(res, "gain")
    assert free_out == k6_out == {(17, 0, 5)}
    f = k6_fits[0][5]
    assert f["K"] == an.STD_K and f["n_out"] == 1 and f["n"] == len(F) - 1
    assert f["K_free"] == pytest.approx(free_fits[0][5]["K"]) == pytest.approx(11.0, rel=.1)


def _run_session(tmp_path, socks, repeats, scale=60.0, slow_taxel=None, profiles_dir=None,
                 sensor="TSF140-SIM01", **cfg):
    clock = Clock(scale)
    rig = _sim_rig(clock, FORCE)
    if slow_taxel:
        rig.params[slow_taxel[0]][slow_taxel[1]]["tau"] = 8.0
    rig.open()
    runner = Runner(clock, rig, rig, FORCE, tmp_path, profiles_dir=profiles_dir)
    threading.Thread(target=runner.run, daemon=True).start()
    runner.command("activate")
    deadline = time.time() + 30
    while not rig.activated and time.time() < deadline:
        time.sleep(.01)
    runner.command("start", socks=socks, repeats=repeats, sensor=sensor, **cfg)
    positions_done = 0
    while runner.phase not in ("done", "stopped", "error", "paused") and time.time() < deadline + 300:
        if runner.phase == "waiting" and runner.pos_index == positions_done:
            positions_done += 1
            runner.command("continue")
        time.sleep(.02)
    return runner


# The timing tests run at 20x, not 60x, and check only lower bounds and
# flags: a CI stall can make any wait longer, never shorter.
TIMING_SCALE = 20.0


def test_full_pad_session_on_the_simulator(tmp_path):
    runner = _run_session(tmp_path, "full", 1, scale=TIMING_SCALE)
    assert runner.phase == "done", runner.prompt
    out = runner.out_dir
    grips = list(csv.DictReader(open(out / "grips.csv")))
    assert len(grips) == 11
    assert all(g["t_contact"] for g in grips)
    # the wait after opening ends when the counts are back: past the minimum, well before the time out
    settle = [float(g["t_end"]) - float(g["t_open"]) for g in grips]
    assert runner.cfg["wait_max_s"] == 5.0          # default baseline time out
    assert all(2.0 <= s for s in settle), settle
    assert all(g["settled"] == "1" for g in grips)  # the wait saw every grip's counts back
    assert not any(g["flags"] for g in grips), [g["flags"] for g in grips]
    assert runner.files["summary"]["fitted"] == 56
    cal = (out / runner.files["calibration_csv"]).read_text().splitlines()
    assert len(cal) == 59                   # serial, force curve, header, 56 rows
    # both fits are always written: the gain method under _gain, free K under _free_k
    assert runner.files["calibration_csv"] == "tsf_calibration_TSF140-SIM01_gain.csv"
    assert runner.files["calibration_inc"] == "tactile_calibration_tsf140_sim01_gain.inc"
    assert runner.files["calibration_free_csv"] == "tsf_calibration_TSF140-SIM01_free_k.csv"
    assert runner.files["calibration_free_inc"] == "tactile_calibration_tsf140_sim01_free_k.inc"
    k6 = list(csv.DictReader(l for l in open(out / runner.files["calibration_csv"]) if not l.startswith("#")))
    free = list(csv.DictReader(l for l in open(out / runner.files["calibration_free_csv"]) if not l.startswith("#")))
    assert len(free) == 56 and all(float(r["K"]) == an.STD_K for r in k6)
    assert any(float(r["K"]) != an.STD_K for r in free)
    assert "Fit: gain method" in (out / runner.files["calibration_inc"]).read_text()
    assert "Fit: free-K method" in (out / runner.files["calibration_free_inc"]).read_text()
    # each calibration file carries its force curve; the free-K one is close to the standard
    head = [l for l in open(out / runner.files["calibration_free_csv"]) if l.startswith("# force_curve:")]
    assert len(head) == 1 and runner.files["summary"]["force_curve"]["free"]["Cmax"] == pytest.approx(1200, rel=.1)
    assert "# force_curve:" in (out / runner.files["calibration_csv"]).read_text()
    # the full-pad socks cannot measure the load spread: zeros
    assert all(float(r[k]) == 0 for r in k6 for k in an.SPREAD_FIELDS) and runner.files["summary"]["spread"] is None
    html = (out / "report.html").read_text(encoding="utf-8")
    assert "/*__REPORT_DATA__*/" not in html and '"taxels"' in html
    session = json.loads((out / "session.json").read_text())
    assert session["outcome"] == "done" and session["grips_done"] == 11
    # full-pad forces stay below what K needs: not measured
    assert session["fit_method"] == "gain" and session["k_check"]["median"] is None
    # the Results tab reads the summary and the file names from session.json
    assert session["summary"]["fitted"] == 56 and session["files"]["calibration_csv"] == runner.files["calibration_csv"]
    assert "summary" not in session["files"] and "_fits" not in session["files"]
    assert runner.files["fits"] == "fits.csv" and len(list(csv.DictReader(open(out / "fits.csv")))) == 56
    assert all(f["K"] == an.STD_K for pad in runner.fits for f in pad)
    # every taxel's fit is close to the simulated sensor's own parameters, over the measured range
    F = np.linspace(4, 5, 5)

    def close(fits):
        for pad in range(2):
            for t in range(28):
                f, p = fits[pad][t], runner.tsf.params[pad][t]
                fitted = an.model(f["Cmax"], f["K"], F)
                true = an.model(p["Cmax"], p["K"], F)
                assert np.all(np.abs(fitted - true) < .12 * true + 25)
    close(runner.fits)
    # the session can be analysed again from the raw files alone
    files = rebuild(out)
    assert files["summary"]["fitted"] == 56 and files["summary"]["fit_method"] == "gain"
    assert files["calibration_csv"] == "tsf_calibration_TSF140-SIM01_gain.csv"
    free = [[None] * 28, [None] * 28]
    for r in csv.DictReader(open(out / "fits.csv")):
        free[int(r["pad"])][int(r["taxel"])] = {"Cmax": float(r["Cmax_free"]), "K": float(r["K_free"])}
    close(free)


def test_settle_buffer_holds_one_second_at_the_hardware_frame_rate(tmp_path):
    # the hardware sends ~1800 frames/s, not 60: the settle check looks 1 s
    # back, so the runner must keep the frames by time, not by count
    runner = Runner(Clock(), None, None, FORCE, tmp_path)
    rate, base = 2000.0, [1000.0] * 56
    for i in range(int(3 * rate)):
        runner._on_frame(i / rate, base)
    now = (3 * rate - 1) / rate
    t = [f[0] for f in runner.recent]
    assert now - t[0] >= 1.0 and now - t[0] <= 1.6
    c = [f[1] for f in runner.recent]
    assert an.settled(t, c, base, list(range(56)), now)


def test_slow_taxel_times_out_and_the_next_grip_is_left_out(tmp_path):
    # pad 0 taxel 5 fades with an 8 s time constant: never back within a 6 s time out
    runner = _run_session(tmp_path, "full", 1, scale=TIMING_SCALE, slow_taxel=(0, 5), wait_max_s=6.0)
    assert runner.phase == "done", runner.prompt
    grips = list(csv.DictReader(open(runner.out_dir / "grips.csv")))
    settle = [float(g["t_end"]) - float(g["t_open"]) for g in grips]
    assert 6.0 <= max(settle), settle
    not_back = [i for i, g in enumerate(grips) if an.FLAG_NOT_BACK in g["flags"]]
    # one rule: a grip is flagged exactly when its wait timed out
    assert not_back == [i for i, g in enumerate(grips) if g["settled"] == "0"]
    early = [i for i, g in enumerate(grips) if an.FLAG_EARLY in g["flags"]]
    assert not_back and early
    # each early grip follows a time out with the counts still falling
    assert all(i - 1 in not_back and an.FLAG_FALLING in grips[i - 1]["flags"] for i in early)
    used = {int(r["grip"]) for r in csv.DictReader(open(runner.out_dir / "points.csv"))}
    assert not used & set(early)                         # left out of the fit
    assert runner.files["summary"]["early"] == len(early)


def wait_for(cond, timeout=120):
    """Poll cond(); fail the test instead of hanging when it never comes true."""
    deadline = time.time() + timeout
    while not cond():
        assert time.time() < deadline, "timed out waiting for the simulated session"
        time.sleep(.01)


def test_line_session_redo_and_stop(tmp_path):
    clock = Clock(60.0)
    rig = _sim_rig(clock, FORCE)
    rig.open()
    runner = Runner(clock, rig, rig, FORCE, tmp_path)
    threading.Thread(target=runner.run, daemon=True).start()
    runner.command("activate")
    wait_for(lambda: rig.activated)
    runner.command("start", socks="line", repeats=1, sensor="SIM")
    wait_for(lambda: runner.phase == "waiting")
    runner.command("continue")                       # line 0
    wait_for(lambda: sum(1 for r in runner.records if not r.discarded) >= 3)
    runner.command("redo_last")
    wait_for(lambda: runner.phase == "waiting" and runner.pos_index == 1)
    line0 = [r for r in runner.records if r.position == 0]
    assert sum(1 for r in line0 if not r.discarded) == 11
    assert sum(1 for r in line0 if r.discarded) == 1
    runner.command("stop")
    wait_for(lambda: runner.phase in ("stopped", "error"))
    assert runner.phase == "stopped"
    # line 0 only: its 4 taxels per pad are fitted, the others have no points
    assert runner.files["summary"]["fitted"] == 8
    # completed with pad medians, and named so it is not taken for a full calibration
    assert runner.files["calibration_csv"] == "tsf_calibration_SIM_partial_gain.csv"
    assert runner.files["calibration_inc"] == "tactile_calibration_sim_partial_gain.inc"
    assert "PARTIAL: session stopped, 48 of 56" in (runner.out_dir / runner.files["calibration_inc"]).read_text()
    assert runner.files["calibration_free_csv"] == "tsf_calibration_SIM_partial_free_k.csv"
    assert "PARTIAL: session stopped" in (runner.out_dir / runner.files["calibration_free_inc"]).read_text()
    assert len(runner.files["summary"]["filled"]) == 48


def test_redo_line_saves_the_grips_under_the_redone_line(tmp_path):
    clock = Clock(60.0)
    rig = _sim_rig(clock, FORCE)
    rig.open()
    runner = Runner(clock, rig, rig, FORCE, tmp_path)
    threading.Thread(target=runner.run, daemon=True).start()
    runner.command("activate")
    wait_for(lambda: rig.activated)
    runner.command("start", socks="line", repeats=1, sensor="SIM")
    wait_for(lambda: runner.phase == "waiting")
    runner.command("continue")                       # line 0
    wait_for(lambda: runner.phase == "waiting" and runner.pos_index == 1)
    runner.command("redo_line")                      # back to line 0
    wait_for(lambda: runner.phase == "waiting" and runner.pos_index == 0)
    assert runner.prompt["position"] == "L0"
    runner.command("continue")
    wait_for(lambda: runner.phase == "waiting" and runner.pos_index == 1)
    kept = [r for r in runner.records if not r.discarded]
    assert len(kept) == 11 and all(r.position == 0 for r in kept)
    assert sum(1 for r in runner.records if r.discarded) == 11
    runner.command("stop")
    wait_for(lambda: runner.phase in ("stopped", "error"))


def test_list_sessions_for_the_data_tab(tmp_path):
    from static_signal_calibrator import list_sessions
    assert list_sessions(tmp_path / "missing") == []
    old, new, empty = tmp_path / "calib_a_1", tmp_path / "calib_a_2", tmp_path / "calib_empty"
    for d, started in ((old, "2026-01-01T10:00:00"), (new, "2026-02-01T10:00:00")):
        d.mkdir()
        (d / "points.csv").write_text("grip,position,rep,speed,pad,taxel,force_per_taxel_N,count,outlier\n")
        (d / "session.json").write_text(json.dumps({"sensor": "TH1\u0000", "started": started, "socks": "line", "fit_method": "k6",
                                                    **({"hub_serial": "TH1", "gripper_serial": "C-70000"} if d == new else {})}))
    (new / "tsf_calibration_TH1_free_k.csv").write_text("pad,taxel,A,Cmax,K,f_min,f_max\n")  # not listed
    (new / "tsf_calibration_TH1_K6.csv").write_text("pad,taxel,A,Cmax,K,f_min,f_max\n")
    (new / "report.html").write_text("")
    empty.mkdir()                                   # no points.csv: not listed
    s = list_sessions(tmp_path)
    assert [x["name"] for x in s] == ["calib_a_2", "calib_a_1"]     # newest first
    assert s[0]["sensor"] == "TH1" and s[0]["calibration"] == "tsf_calibration_TH1_K6.csv" and s[0]["report"] == "report.html"
    assert s[1]["calibration"] is None and s[1]["report"] is None
    # the page compares the TSF with these: a session saved before them has none
    assert (s[0]["hub_serial"], s[0]["gripper_serial"]) == ("TH1", "C-70000")
    assert (s[1]["hub_serial"], s[1]["gripper_serial"]) == ("", "")
    # sessions saved before session.json listed its files: found on disk
    assert s[0]["files"] == {"calibration_csv": "tsf_calibration_TH1_K6.csv", "calibration_free_csv": "tsf_calibration_TH1_free_k.csv",
                             "report": "report.html", "points": "points.csv", "session": "session.json"}
    assert s[0]["summary"] is None and s[0]["fit_method"] == "gain"        # the old name, read as gain
    assert s[0]["calibration_free"] == "tsf_calibration_TH1_free_k.csv"
    (new / "tsf_calibration_TH1_gain.csv").write_text("pad,taxel,A,Cmax,K,f_min,f_max\n")
    assert list_sessions(tmp_path)[0]["calibration"] == "tsf_calibration_TH1_gain.csv"   # the new name first


def test_gripper_moves_from_the_results_tab_only_between_sessions(tmp_path):
    clock = Clock(20.0)
    rig = _sim_rig(clock, FORCE)
    rig.open()
    runner = Runner(clock, rig, rig, FORCE, tmp_path)
    moves = []
    rig.move = lambda *a: moves.append(a)
    runner._manual_move({"position": 300, "speed": "50", "force": -4})
    assert moves == []                                      # not activated: nothing moves
    rig.gsta = 3                                            # activated
    runner._manual_move({"position": 300, "speed": "50", "force": -4})
    assert moves == [(255, 50, 0)]                          # clamped to 0..255
    runner._manual_move({"position": "x"})
    assert moves[-1] == (0, 128, 1)                         # defaults on bad values


def test_latest_frame_for_the_live_maps(tmp_path):
    clock = Clock()
    runner = Runner(clock, None, None, FORCE, tmp_path)
    assert runner.latest(0.1) is None                       # nothing received yet
    now = clock.now()
    for i, t in enumerate((now - 0.3, now - 0.05, now - 0.01)):
        runner._on_frame(t, [10.0 * i] * 56)
    assert runner.latest(0.1) == [15.0] * 56                # mean of the frames of the last 0.1 s
    late = Runner(clock, None, None, FORCE, tmp_path)
    late._on_frame(clock.now() - 1.0, [1.0] * 56)            # the TSF went silent
    assert late.latest(0.1) is None


def _profiles(tmp_path):
    d = tmp_path / "profiles"
    d.mkdir()
    (d / "2F-85_TSF_example.csv").write_text("# example\nrSP,force_N\n0,15\n255,140\n")
    (d / "my_gripper.csv").write_text("# measured on gripper C-1\n# second line\nrSP,force_N\n0,20\n255,100\n")
    (d / "broken.csv").write_text("speed,newton\n0,20\n")
    return d


def test_list_force_profiles(tmp_path):
    lst = an.list_force_profiles(_profiles(tmp_path))
    assert [p["name"] for p in lst] == ["2F-85_TSF_example", "broken", "my_gripper"]   # example first
    mine = lst[2]
    assert mine["description"] == "measured on gripper C-1 second line" and mine["rows"] == [[0, 20], [255, 100]]
    assert "rSP,force_N" in lst[1]["error"] and lst[1]["rows"] == []
    with pytest.raises(ValueError):
        an.load_force_profile("../outside", tmp_path / "profiles")
    # the shipped folder holds the example
    assert an.list_force_profiles()[0]["name"] == an.DEFAULT_PROFILE


def test_session_uses_the_profile_chosen_on_the_setup_page(tmp_path):
    d = _profiles(tmp_path)
    runner = _run_session(tmp_path / "out", "full", 1, profiles_dir=d, force_profile="my_gripper")
    assert runner.phase == "done", runner.prompt
    session = json.loads((runner.out_dir / "session.json").read_text())
    assert session["force_profile"] == "my_gripper" and session["force_table"] == [[0, 20], [255, 100]]
    grips = list(csv.DictReader(open(runner.out_dir / "grips.csv")))
    assert float(grips[0]["grip_force_N"]) == pytest.approx(20.0)          # rSP 0 from my_gripper, not FORCE (15 N)
    # rebuilt with its own saved table: unchanged; with another profile: recorded in session.json
    rebuild(runner.out_dir)
    assert json.loads((runner.out_dir / "session.json").read_text())["force_profile"] == "my_gripper"
    rebuild(runner.out_dir, an.load_force_profile("2F-85_TSF_example", d))
    session = json.loads((runner.out_dir / "session.json").read_text())
    assert session["force_profile"] == "2F-85_TSF_example" and session["force_table"] == [[0, 15], [255, 140]]
    first = next(csv.DictReader(open(runner.out_dir / "points.csv")))
    assert float(first["force_per_taxel_N"]) == pytest.approx(15.0 / 28, abs=1e-3)


LINE_TABLE = an.ForceTable([(0, 20, 23, 26), (250, 120, 150, 180)], columns=["L0", "L3", "L6"])


def test_force_table_per_line():
    # its own column for each line given; lines between them interpolated, ends held
    assert LINE_TABLE(250, 0) == pytest.approx(120) and LINE_TABLE(250, 6) == pytest.approx(180)
    assert LINE_TABLE(250, 3) == pytest.approx(150) and LINE_TABLE(125, 3) == pytest.approx(86.5)
    assert LINE_TABLE(250, 0.5) == pytest.approx(125)              # between L0 and L1
    assert LINE_TABLE(250, None) == pytest.approx(150)             # full pad, no column: mean of the lines
    assert LINE_TABLE.per_line and not FORCE.per_line
    # the full-pad column is used on the full pad only
    t = an.ForceTable([(0, 20, 25, 30, 15), (250, 120, 150, 180, 100)], columns=["L0", "L3", "L6", "full"])
    assert t(250, None) == pytest.approx(100) and t(250, 6) == pytest.approx(180)
    # a single force_N column: the same force everywhere, as before
    assert FORCE(127.5, 0) == FORCE(127.5, 6) == FORCE(127.5) == pytest.approx(77.5)
    # saved in session.json and read back
    s = LINE_TABLE.to_session()
    assert s["force_columns"] == ["L0", "L3", "L6"] and s["force_table"] == [[0, 20, 23, 26], [250, 120, 150, 180]]
    assert an.ForceTable.from_session(s)(250, 3) == pytest.approx(150)
    old = an.ForceTable.from_session({"force_table": [[0, 15], [255, 140]]})      # older session
    assert old.columns == ["force_N"] and old(255, 2) == 140
    assert LINE_TABLE.positions_table([0, 6], [250]) == {"L0": [[250, 120.0]], "L6": [[250, 180.0]]}


def test_force_table_estimates_the_lines_from_one_measured_line():
    t = an.ForceTable([(0, 20), (100, 60), (250, 170)], columns=["L3"])
    assert t.per_line and t.estimated_from == "L3" and LINE_TABLE.estimated_from is None
    k = an.LINE_SLOPE
    # above the floor (the lowest force, 20 N) each line adds LINE_SLOPE of the excess
    assert t(250, 3) == pytest.approx(170)
    assert t(250, 0) == pytest.approx(20 + 150 * (1 - 3 * k)) and t(250, 6) == pytest.approx(20 + 150 * (1 + 3 * k))
    assert t(0, 0) == t(0, 6) == pytest.approx(20)                    # the floor is the same on every line
    assert t(250, None) == pytest.approx(170)                          # full pad: mean of the 7 lines
    # measured on another line: the same shape, scaled to that line
    with pytest.raises(ValueError, match="needs L3"):                 # L3 is the standard line, always needed
        an.ForceTable([(0, 20), (250, 150)], columns=["L0"])
    # on the default profile's load-cell data, L3 alone gives every line within ~11 % from rSP 50 up
    full = an.load_force_profile(an.DEFAULT_PROFILE, an.PROFILE_DIR)
    one = an.ForceTable([(r[0], r[4]) for r in full.rows], columns=["L3"])
    errs = [one(s, L) / full(s, L) - 1 for s in range(50, 251, 25) for L in range(7)]
    assert max(abs(e) for e in errs) < 0.11 and float(np.median(np.abs(errs))) < 0.03


@pytest.mark.parametrize("text,error", [
    ("rSP,L0,L9\n0,1,2\n9,3,4\n", "unknown force column"),
    ("rSP,L0,L0\n0,1,2\n9,3,4\n", "twice"),
    ("rSP,L0,L3\n0,1\n9,3,4\n", "every speed"),
    ("rSP,L0,L3\n0,1,-2\n9,3,4\n", "above 0"),
    ("speed,L0\n0,1\n", "header"),
    ("rSP,L0,L6\n0,1,2\n9,3,4\n", "needs L3"),
    ("rSP,force_N\n0,20,5\n250,140\n", "decimal comma"),            # 20,5 would load as 20
    ("rSP,force_N\n0,20\n0,21\n250,140\n", "speed .*twice"),
    ("rSP,force_N\n0,20\n200,140\n", "cover the calibration speeds"),  # 225 and 250 would get the 200 force
    ("rSP,force_N\nnan,20\n250,140\n", "rSP must be a number"),
    ("rSP,force_N\n0,nan\n250,140\n", "above 0"),
])
def test_force_profile_errors(tmp_path, text, error):
    p = tmp_path / "bad.csv"
    p.write_text(text)
    with pytest.raises(ValueError, match=error):
        an.ForceTable.load(p)


def test_shipped_per_line_profile():
    t = an.load_force_profile(an.DEFAULT_PROFILE, an.PROFILE_DIR)
    assert t.columns == [f"L{k}" for k in range(7)] and t.per_line
    # measured with a load cell: the force rises from line 0 to line 6 (calibration.md 2.3)
    assert t(250, 0) < t(250, 3) < t(250, 6)
    assert t(250, 0) == pytest.approx(129.4) and t(250, 6) == pytest.approx(187.9)


def test_extract_uses_the_force_of_the_line_or_the_measured_force(tmp_path):
    rec = _synthetic_grip(position=6, speed=250)
    assert an.extract(rec, an.DEFAULT_TIMING, LINE_TABLE).force_per_taxel == pytest.approx(180 / 4)
    rec.measured_force = 171.2                                      # a force sensor read it: wins over the table
    r = an.extract(rec, an.DEFAULT_TIMING, LINE_TABLE)
    assert r.grip_force == pytest.approx(171.2) and r.points[0]["F"] == pytest.approx(171.2 / 4)
    an.write_grips_csv(tmp_path / "grips.csv", [rec], {0: r})
    back = an.read_grips_csv(tmp_path / "grips.csv")[0]
    assert back.measured_force == pytest.approx(171.2)
    rec.measured_force = None
    an.write_grips_csv(tmp_path / "grips.csv", [rec], {0: r})
    assert an.read_grips_csv(tmp_path / "grips.csv")[0].measured_force is None


def test_line_session_uses_the_force_of_each_line(tmp_path):
    d = _profiles(tmp_path)
    (d / "per_line.csv").write_text("# per line\nrSP,L0,L3,L6\n0,20,23,26\n250,120,150,180\n")
    lst = {p["name"]: p for p in an.list_force_profiles(d)}
    assert lst["per_line"]["per_line"] and lst["per_line"]["columns"] == ["L0", "L3", "L6"]
    assert lst["per_line"]["rows"] == [[0, 20, 23, 26], [250, 120, 150, 180]] and not lst["my_gripper"]["per_line"]
    runner = _run_session(tmp_path / "out", "line", 1, profiles_dir=d, force_profile="per_line")
    assert runner.phase == "done", runner.prompt
    session = json.loads((runner.out_dir / "session.json").read_text())
    assert session["force_profile"] == "per_line" and session["force_columns"] == ["L0", "L3", "L6"]
    assert session["grip_forces"]["L3"][-1] == [250, 150.0]
    grips = list(csv.DictReader(open(runner.out_dir / "grips.csv")))
    top = {g["position"]: float(g["grip_force_N"]) for g in grips if g["speed"] == "250"}
    assert top["L0"] == pytest.approx(120) and top["L3"] == pytest.approx(150) and top["L6"] == pytest.approx(180)
    # rebuilt with its own saved table: the same forces
    rebuild(runner.out_dir)
    grips = list(csv.DictReader(open(runner.out_dir / "grips.csv")))
    assert {g["position"]: float(g["grip_force_N"]) for g in grips if g["speed"] == "250"} == top
    report = (runner.out_dir / "report.html").read_text(encoding="utf-8")
    assert '"per_line":true' in report and '"L6":[[0,26.0]' in report


def test_rebuild_keeps_measured_forces(tmp_path):
    runner = _run_session(tmp_path, "full", 1)
    assert runner.phase == "done", runner.prompt
    # a session imported from a load-cell test: every grip has its measured force
    path = runner.out_dir / "grips.csv"
    rows = list(csv.DictReader(open(path)))
    for k, r in enumerate(rows):
        r["measured_force_N"] = f"{50 + k:.3f}"
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    rebuild(runner.out_dir, an.load_force_profile(an.DEFAULT_PROFILE))
    grips = list(csv.DictReader(open(path)))
    assert [float(g["grip_force_N"]) for g in grips] == pytest.approx([50 + k for k in range(len(grips))])
    first = next(csv.DictReader(open(runner.out_dir / "points.csv")))
    assert float(first["force_per_taxel_N"]) == pytest.approx(50 / 28, abs=1e-3)
    assert '"measured":11' in (runner.out_dir / "report.html").read_text(encoding="utf-8")


def test_unknown_profile_stops_before_the_session(tmp_path):
    clock = Clock(60.0)
    rig = _sim_rig(clock, FORCE)
    rig.open()
    runner = Runner(clock, rig, rig, FORCE, tmp_path / "out", profiles_dir=_profiles(tmp_path))
    threading.Thread(target=runner.run, daemon=True).start()
    runner.command("start", socks="full", repeats=1, force_profile="broken")
    deadline = time.time() + 10
    while runner.phase != "error" and time.time() < deadline:
        time.sleep(.01)
    assert runner.phase == "error" and "broken" in runner.prompt["text"]
    assert runner.out_dir is None and not (tmp_path / "out").exists()


def test_implausible_fits_are_filled_with_the_pad_median():
    good = {"Cmax": 1300.0, "K": 6.0, "K_free": 6.5}
    gain = [[dict(good) for _ in range(28)] for _ in range(2)]
    free = [[dict(good) for _ in range(28)] for _ in range(2)]
    gain[0][3] = {"Cmax": 0.0, "K": 6.0, "K_free": 0.01}             # awkward fit: Cmax 0
    free[1][7] = {"Cmax": 300717.0, "K": 10000.0, "K_free": 10000.0}  # awkward fit: K on its bound
    rejected = an.drop_implausible(gain, free)
    assert set(rejected) == {"0/3", "1/7"} and "K" in rejected["1/7"]
    # dropped from both fit sets, so both calibration files fill them
    assert gain[0][3] is None and free[0][3] is None and gain[1][7] is None and free[1][7] is None
    full, filled = an.complete_fits([[dict(f, f_min=4.0, f_max=39.0) if f else None for f in pad] for pad in gain])
    assert (0, 3) in filled and full[0][3]["Cmax"] == 1300.0


def test_a_failed_start_leaves_the_previous_session_as_it_was(tmp_path):
    runner = _run_session(tmp_path, "full", 1)
    assert runner.phase == "done", runner.prompt
    previous = runner.out_dir
    before = sorted(p.name for p in previous.iterdir())
    runner.out_root = tmp_path / "a_file"
    runner.out_root.write_text("")                     # the new session folder cannot be made
    runner.command("start", socks="full", repeats="many", wait_max_s="x")
    wait_for(lambda: runner.phase == "error")
    assert "could not start" in runner.prompt["text"]
    assert json.loads((previous / "session.json").read_text())["outcome"] == "done"
    assert sorted(p.name for p in previous.iterdir()) == before   # no _partial files added


def test_odd_start_values_take_the_defaults(tmp_path):
    runner = _run_session(tmp_path, "full", "many", wait_max_s="x", hold_s=float("nan"), fingers="F")
    assert runner.phase == "done", runner.prompt
    assert runner.cfg["repeats"] == 10 and runner.cfg["wait_max_s"] == an.DEFAULT_TIMING["wait_max_s"]
    assert runner.cfg["hold_s"] == an.DEFAULT_TIMING["hold_s"] and len(runner.cfg["fingers"]) == 2


def test_data_path_stays_in_the_data_folder(tmp_path):
    from static_signal_calibrator import data_path
    root = tmp_path / "data"
    (root / "calib_a").mkdir(parents=True)
    assert data_path(root, "calib_a/report.html") == (root / "calib_a" / "report.html").resolve()
    outside = [r"..\..\secret.txt", "../secret.txt", r"calib_a\..\..\secret.txt"]
    if sys.platform == "win32":
        outside += ["C:/Windows/win.ini", r"C:\Windows\win.ini"]
    for rel in outside:
        p = data_path(root, rel)
        assert p.is_relative_to(root.resolve()) and not p.exists(), rel


def test_sensor_name_with_path_characters(tmp_path):
    # a name typed on the Setup page goes into file names: / : * ? must not lose the session
    runner = _run_session(tmp_path, "full", 1, sensor="A/B:C*?\x00")
    assert runner.phase == "done", runner.prompt
    assert runner.cfg["sensor"] == "A/B:C*?"            # shown as typed, NULs dropped
    names = {runner.files[k] for k in ("calibration_csv", "calibration_inc", "calibration_free_csv",
                                       "calibration_free_inc")}
    assert runner.files["calibration_csv"] == "tsf_calibration_A_B_C_gain.csv"
    assert all((runner.out_dir / n).is_file() for n in names)
    assert '"A/B:C*?"' in (runner.out_dir / runner.files["calibration_inc"]).read_text()
    files = rebuild(runner.out_dir)
    assert files["calibration_csv"] == "tsf_calibration_A_B_C_gain.csv"


def test_session_keeps_the_serials_of_the_devices(tmp_path):
    runner = _run_session(tmp_path, "full", 1, sensor="my pads", fingers=["", ""], gripper_serial="")
    s = json.loads((runner.out_dir / "session.json").read_text())
    assert (s["sensor"], s["hub_serial"], s["gripper_serial"]) == ("my pads", "TSF140-SIM01", "C-SIM01")
    assert s["fingers"] == ["TSF140-SIM01-0", "TSF140-SIM01-1"]
    assert runner.snapshot()["conn"]["gripper"]["serial"] == "C-SIM01"


def test_default_sensor_name_is_hub_finger0_finger1(tmp_path):
    runner = _run_session(tmp_path, "full", 1, sensor="")
    name = "TSF140-SIM01_TSF140-SIM01-0_TSF140-SIM01-1"
    assert runner.cfg["sensor"] == name
    assert runner.files["calibration_csv"] == f"tsf_calibration_{name}_gain.csv"


def _setup_runner(tmp_path, hub="TSF140-SIM01", fingers=("TSF140-SIM01-0", "TSF140-SIM01-1")):
    """A runner on the Setup page, with the serials the TSF reports."""
    clock = Clock(60.0)
    rig = _sim_rig(clock, FORCE)
    rig.sensor, rig.fingers = hub, list(fingers)
    return Runner(clock, rig, rig, FORCE, tmp_path)


def test_default_sensor_name_keeps_the_place_of_each_serial():
    assert an.sensor_name("TH100001", ["F0", "F1"]) == "TH100001_F0_F1"
    assert an.sensor_name("TH100001", ["", "TSF85-00022"]) == "TH100001_unknown_TSF85-00022"
    assert an.sensor_name("", ["F0", ""]) == "unknown_F0_unknown"
    assert an.sensor_name("", ["", ""]) == an.sensor_name(None, None) == "TSF"
    assert an.sensor_name("H\x00", ["F0\n", "F1"]) == "H_F0_F1"
    assert len(an.sensor_name("H" * 40, ["F" * 40, "G"])) == 64


def test_typed_serials_when_the_tsf_reports_none(tmp_path):
    # a hub firmware before 2.1.0 reports no serial
    runner = _setup_runner(tmp_path, hub="", fingers=("", ""))
    assert runner.snapshot()["default_sensor"] == "TSF"
    runner._start_session({"hub_serial": "TH100001", "fingers": ["", "TSF85-00022"], "sensor": ""})
    assert (runner.cfg["hub_serial"], runner.cfg["fingers"]) == ("TH100001", ["", "TSF85-00022"])
    assert runner.cfg["sensor"] == "TH100001_unknown_TSF85-00022" and runner.cfg["auto_name"]
    s = json.loads((runner.out_dir / "session.json").read_text())
    assert (s["sensor"], s["hub_serial"], s["fingers"]) == ("TH100001_unknown_TSF85-00022", "TH100001", ["", "TSF85-00022"])


def test_a_typed_serial_replaces_the_one_the_device_reports(tmp_path):
    runner = _setup_runner(tmp_path)
    runner._start_session({"hub_serial": "TH100009", "fingers": ["", "TSF85-00022"], "gripper_serial": "C-70000"})
    assert (runner.cfg["hub_serial"], runner.cfg["fingers"]) == ("TH100009", ["TSF140-SIM01-0", "TSF85-00022"])
    assert runner.cfg["gripper_serial"] == "C-70000"
    assert runner.cfg["sensor"] == "TH100009_TSF140-SIM01-0_TSF85-00022"


def test_no_serial_at_all_names_the_sensor_tsf(tmp_path):
    runner = _setup_runner(tmp_path, hub="", fingers=("", ""))
    runner._start_session({})
    assert runner.cfg["sensor"] == "TSF" and runner.cfg["auto_name"]
    assert runner.cfg["hub_serial"] == "" and runner.cfg["fingers"] == ["", ""]


def test_a_typed_sensor_name_is_kept(tmp_path):
    runner = _setup_runner(tmp_path)
    runner._start_session({"sensor": "my pads"})
    assert runner.cfg["sensor"] == "my pads" and not runner.cfg["auto_name"]


def test_the_page_gets_the_default_name_of_the_serials_typed(tmp_path):
    runner = _setup_runner(tmp_path, hub="TH100001", fingers=("", "TSF85-00022"))
    threading.Thread(target=runner.run, daemon=True).start()
    assert runner.snapshot()["default_sensor"] == "TH100001_unknown_TSF85-00022"
    runner.command("serials", hub_serial="", fingers=["TSF85-00011", ""])
    deadline = time.time() + 5
    while runner.snapshot()["default_sensor"] != "TH100001_TSF85-00011_TSF85-00022" and time.time() < deadline:
        time.sleep(.02)
    assert runner.snapshot()["default_sensor"] == "TH100001_TSF85-00011_TSF85-00022"
    # an emptied field goes back to the device's serial; anything else sent is ignored
    runner.command("serials", hub_serial=None, fingers="x")
    deadline = time.time() + 5
    while runner.snapshot()["default_sensor"] != "TH100001_unknown_TSF85-00022" and time.time() < deadline:
        time.sleep(.02)
    assert runner.snapshot()["default_sensor"] == "TH100001_unknown_TSF85-00022"


def test_gripper_link_keeps_the_serial_read_when_it_opens(monkeypatch):
    import gripper_control
    from devices import GripperLink
    calls = []

    def open_gripper(port, skip_ports):
        calls.append((port, skip_ports))
        return object(), "COM7", "C-70000"
    monkeypatch.setattr(gripper_control, "open_gripper", open_gripper)
    link = GripperLink(Clock(1.0))
    link.open(None, ["COM3"])
    assert (link.port, link.serial, calls) == ("COM7", "C-70000", [(None, ["COM3"])])


def test_page_rules():
    """web/match.js: which calibration a finger gets, facing taxels, the warning."""
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    r = subprocess.run([node, "--test", str(HERE / "tests" / "test_match.js")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_grip_shown_on_the_setup_page_matches_the_plan_and_the_default_profile():
    text = (HERE / "web" / "grip_example.csv").read_text(encoding="utf-8")
    t_close, t_open, t_next = (float(text.split(k + "=")[1].split()[0]) for k in ("t_close", "t_open", "t_next"))
    rows = np.array([[float(v) for v in line.split(",")] for line in text.splitlines() if line[0] in "-0123456789"])
    tm = an.DEFAULT_TIMING
    assert rows[0, 0] <= t_close - tm["baseline_s"] + .02
    assert t_open == pytest.approx(tm["hold_s"], abs=.02)
    assert tm["wait_min_s"] <= t_next - t_open <= tm["wait_max_s"]
    read = rows[(rows[:, 0] >= t_open - tm["read_s"]) & (rows[:, 0] <= t_open)]
    # recorded on another 2F-85 than the default profile's: close to it, not equal
    assert np.median(read[:, 1]) == pytest.approx(an.load_force_profile("2F-85_default")(125, 3), rel=.05)


def test_names_are_safe_in_files():
    assert an.file_part("TSF140-00000") == "TSF140-00000"
    assert an.file_part("A/B:C*?") == "A_B_C"
    assert an.file_part("../..") == "TSF"
    assert an.clean_name(" TH1\x00\x00 ") == "TH1"


def _line_runner(tmp_path):
    clock = Clock(60.0)
    rig = _sim_rig(clock, FORCE)
    rig.open()
    runner = Runner(clock, rig, rig, FORCE, tmp_path)
    threading.Thread(target=runner.run, daemon=True).start()
    runner.command("activate")
    wait_for(lambda: rig.activated)
    runner.command("start", socks="line", repeats=1, sensor="SIM")
    wait_for(lambda: runner.phase == "waiting")
    runner.command("continue")                       # line 0
    return runner, rig


def test_stop_ends_the_session_during_a_grip(tmp_path):
    runner, rig = _line_runner(tmp_path)
    wait_for(lambda: len(runner.records) >= 2 and runner.grip_phase == "hold")
    n = len(runner.records)
    runner.command("stop")
    wait_for(lambda: runner.phase in ("stopped", "error"))
    assert runner.phase == "stopped", runner.prompt
    assert len(runner.records) == n                  # the grip in progress is not finished
    assert rig.target == 0                           # the gripper was told to open


def test_lost_activation_asks_for_empty_jaws_and_offers_to_redo_the_line(tmp_path):
    runner, rig = _line_runner(tmp_path)
    wait_for(lambda: len(runner.records) >= 2)
    rig.gsta = 0                                     # the gripper loses its activation
    wait_for(lambda: runner.phase == "paused" and runner.prompt.get("kind") == "fault")
    assert "jaws are empty" in runner.prompt["text"] and runner.prompt["redo"] == "L0"
    runner.command("activate")
    wait_for(lambda: rig.activated)
    runner.command("redo_line")
    wait_for(lambda: runner.prompt and runner.prompt.get("kind") == "paused")
    runner.command("resume")
    wait_for(lambda: runner.phase == "waiting" and runner.pos_index == 1)
    line0 = [r for r in runner.records if r.position == 0]
    assert sum(1 for r in line0 if r.discarded) >= 2
    assert sum(1 for r in line0 if not r.discarded) == 11
    runner.command("stop")
    wait_for(lambda: runner.phase in ("stopped", "error"))


def test_an_error_stays_an_error_and_the_data_is_saved(tmp_path):
    runner, rig = _line_runner(tmp_path)
    wait_for(lambda: len(runner.records) >= 2)
    move = rig.move

    def broken(position, speed, force):
        if position == 255:
            raise RuntimeError("cable pulled")
        return move(position, speed, force)
    rig.move = broken
    wait_for(lambda: runner.phase == "error" and runner.files)
    assert "cable pulled" in runner.error
    assert runner.prompt["text"].startswith("Unexpected error") and "_partial" in runner.prompt["text"]
    assert (runner.out_dir / runner.files["report"]).is_file()          # analysed and saved
    assert json.loads((runner.out_dir / "session.json").read_text())["outcome"] == "error"


def test_a_failed_finish_is_an_error_not_a_hang(tmp_path, monkeypatch):
    import runner as runner_module

    def fails(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(runner_module, "write_outputs", fails)
    runner, rig = _line_runner(tmp_path)
    wait_for(lambda: len(runner.records) >= 2)
    runner.command("stop")
    wait_for(lambda: runner.phase == "error")
    assert "could not be written" in runner.prompt["text"] and "--rebuild" in runner.prompt["text"]


def test_a_failed_activation_stays_shown(tmp_path):
    clock = Clock(60.0)
    rig = _sim_rig(clock, FORCE)
    rig.open()

    def fails():
        raise RuntimeError("no answer")
    rig.activate = fails
    runner = Runner(clock, rig, rig, FORCE, tmp_path)
    threading.Thread(target=runner.run, daemon=True).start()
    runner.command("activate")
    wait_for(lambda: runner.activate_error)
    time.sleep(0.3)                                  # several polls later
    assert "no answer" in runner.snapshot()["conn"]["gripper"]["error"]


def test_old_grips_csv_without_settled_still_reads(tmp_path):
    path = tmp_path / "grips.csv"
    rec = an.GripRecord(index=0, position=0, rep=0, speed=0, t_close=1.0, t_open=2.0, t_end=3.0)
    an.write_grips_csv(path, [rec], {})
    text = path.read_text().splitlines()
    path.write_text("\n".join(",".join(line.split(",")[:-1]) for line in text) + "\n")   # drop the column
    assert an.read_grips_csv(path)[0].settled is None
    rec.settled = False
    an.write_grips_csv(path, [rec], {})
    assert an.read_grips_csv(path)[0].settled is False



def _spread_matrix(pad):
    """A 7 x 7 per-column spread: K[R][L], share of row L that row R reads."""
    k1, k2 = (0.10, 0.01) if pad == 0 else (0.18, 0.02)
    return [[k1 if abs(R - L) == 1 else k2 if abs(R - L) == 2 else 0.0 for L in range(7)] for R in range(7)]


class _Hold:
    def __init__(self, position, hold):
        self.position, self.hold, self.ok = position, hold, True


def _line_holds(level=800.0):
    holds = []
    for L in range(7):
        h = [0.0] * 56
        for pad in range(2):
            K = _spread_matrix(pad)
            for c in range(4):
                for R in range(7):
                    h[pad * 28 + R * 4 + c] = level if R == L else K[R][L] * level
        holds += [_Hold(L, h), _Hold(L, [v * 1.5 for v in h])]
    return holds


def test_spread_coefs_from_line_grips():
    holds = _line_holds() + [_Hold(None, [500.0] * 56)]      # a full-pad grip is left out
    S = an.spread_coefs(holds)
    for pad in range(2):
        K = _spread_matrix(pad)
        for t in range(28):
            R = t // 4
            want = [K[R][R + off] if 0 <= R + off < 7 else 0.0 for off in an.SPREAD_ROWS]
            assert S[pad][t] == pytest.approx(want, abs=1e-4)
    assert an.spread_summary(S) == pytest.approx([0.10, 0.18])
    assert an.spread_coefs([_Hold(None, [500.0] * 56)]) is None


def test_calibrated_counts_remove_the_spread(tmp_path):
    sys.path.insert(0, str(HERE.parent))           # calibration/, home of calibrated_counts.py
    import calibrated_counts as cc
    fits = [[{"Cmax": 1200.0, "K": 6.0, "f_min": 4.0, "f_max": 30.0} for _ in range(28)] for _ in range(2)]
    S = an.spread_coefs(_line_holds())
    an.write_calibration_csv(tmp_path / "c.csv", "TSF-X", fits, None, S)
    an.write_inc(tmp_path / "c.inc", "TSF-X", ["A", "B"], fits, "note", None, S)
    assert "const float kTsfXSpread[2][28][4]" in (tmp_path / "c.inc").read_text()
    cal = cc.load_calibration(tmp_path / "c.csv")
    assert cal.taxels[28 + 13].spread == pytest.approx((0.02, 0.18, 0.18, 0.02))
    # a whole-pad contact: every taxel 300 counts of its own, measured with the spread
    direct = np.full(56, 300.0)
    m = direct.copy()
    for pad in range(2):
        K = np.asarray(_spread_matrix(pad))
        for c in range(4):
            idx = [pad * 28 + r * 4 + c for r in range(7)]
            m[idx] = (np.eye(7) + K) @ direct[idx]
    assert cc.remove_spread(list(m), cal) == pytest.approx(list(direct), abs=1e-6)
    # under a line, nothing changes on the line and the other rows go to 0
    line = [0.0] * 56
    for pad in range(2):
        for c in range(4):
            for R in range(7):
                line[pad * 28 + R * 4 + c] = 700.0 if R == 3 else _spread_matrix(pad)[R][3] * 700.0
    out = cc.remove_spread(line, cal)
    assert [out[i] for i in range(56) if (i % 28) // 4 == 3] == pytest.approx([700.0] * 8)
    assert max(out[i] for i in range(56) if (i % 28) // 4 != 3) < 1e-6
    # to_standard: gain 1200 / Cmax = 1, so the standard counts are the direct counts
    std = cc.to_standard(list(m), [0.0] * 56, cal, spread=True)
    assert std == pytest.approx(list(direct), rel=1e-6)
    # experimental: off by default
    assert cc.to_standard(list(m), [0.0] * 56, cal) == pytest.approx(list(m), rel=1e-6)
    # an older file without the S columns: no spread
    old = [l if l.startswith("#") else l.rsplit(",", 4)[0] for l in (tmp_path / "c.csv").read_text().splitlines()]
    old = "\n".join(old)
    (tmp_path / "old.csv").write_text(old)
    assert cc.remove_spread(list(m), cc.load_calibration(tmp_path / "old.csv")) == pytest.approx(list(m))
