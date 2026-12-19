"""Tests of the Force profile tab without hardware: the load cell's gain, one
grip, the profile file, and whole profile runs on the simulated rig."""

import csv
import json
import sys
import threading
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

import analysis as an  # noqa: E402
import force_gauge as fg  # noqa: E402
import force_profile as fp  # noqa: E402
from devices import Clock, SimRig  # noqa: E402
from runner import Runner  # noqa: E402

TIMING = an.DEFAULT_TIMING
DEFAULT = an.load_force_profile(an.DEFAULT_PROFILE)
_stop = []


@pytest.fixture(autouse=True)
def _stop_sims():
    yield
    while _stop:
        _stop.pop().stop()


def wait_for(cond, timeout=120):
    deadline = time.time() + timeout
    while not cond():
        assert time.time() < deadline, "timed out waiting for the simulated run"
        time.sleep(.01)


# ------------------------------------------------------------- gauge ---

def test_gain_from_the_data_sheet_and_from_a_mass(tmp_path):
    cfg = fg.GaugeConfig(tmp_path / "g.json")
    assert not cfg.ready and cfg.force(0.001) is None
    cfg.set_rated(500, 2.0)                       # 500 N at 2 mV/V
    assert cfg.gain_N_per_VV == pytest.approx(250000)
    cfg.zero_ratio = 0.0001
    assert cfg.force(0.0001 + 0.002) == pytest.approx(500)
    # a 5 kg mass reads 0.2 mV/V above the zero
    cfg.set_mass(5, 0.0001 + 0.0002)
    assert cfg.force(0.0003) == pytest.approx(5 * fg.G)
    assert cfg.method == "mass 5 kg" and cfg.calibrated
    # saved, and read back on the next start
    again = fg.GaugeConfig.load(tmp_path / "g.json")
    assert again.gain_N_per_VV == pytest.approx(cfg.gain_N_per_VV) and again.zero_ratio == pytest.approx(0.0001)


def test_gain_refuses_what_cannot_be_a_gain(tmp_path):
    cfg = fg.GaugeConfig(None)
    with pytest.raises(ValueError):
        cfg.set_rated(0, 2)
    with pytest.raises(ValueError, match="Zero"):
        cfg.set_mass(5, 0.001)                    # no zero yet
    cfg.zero_ratio = 0.001
    with pytest.raises(ValueError, match="mass on it"):
        cfg.set_mass(5, 0.001)                    # nothing on the load cell
    assert fg.GaugeConfig.load(tmp_path / "missing.json").gain_N_per_VV is None


def test_no_phidget_library_is_an_error_not_a_crash(monkeypatch):
    import builtins
    real = builtins.__import__

    def no_phidget(name, *a, **k):
        if name.startswith("Phidget22"):
            raise ImportError("No module named 'Phidget22'")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_phidget)
    g, err = fg.connect(Clock(), fg.GaugeConfig(None))
    assert g is None and "Phidget22" in err


# -------------------------------------------------------------- grips ---

def _grip(force, gain=50000.0, zero=0.001, t_contact=1.0, rate=125):
    g = fp.ProfileGrip(index=0, position=3, rep=0, speed=125, t_start=0.0, t_close=0.55, t_contact=t_contact, t_open=6.0)
    for i in range(int(8 * rate)):
        t = i / rate
        F = 0 if t_contact is None or not t_contact <= t < 6.0 else force * (1 + .3 * (t < 1.4))
        g.gauge.append((t, zero + F / gain))
    g.grip = [(1.0, 210, 2, 30)]
    return g


def test_a_grip_reads_the_median_of_the_window_from_its_own_zero():
    g = fp.extract(_grip(80.0), TIMING, 50000.0)
    assert g.ok and g.force == pytest.approx(80.0) and g.peak == pytest.approx(104.0)
    assert g.zero == pytest.approx(0.001) and g.contact_gpo == 210
    # a negative gain (a load cell wired the other way) reads the same force
    h = _grip(80.0, gain=-50000.0)
    assert fp.extract(h, TIMING, -50000.0).force == pytest.approx(80.0)


def test_grips_that_did_not_press_the_load_cell_are_flagged():
    assert fp.extract(_grip(80.0, t_contact=None), TIMING, 50000.0).flags == [fp.FLAG_NO_CONTACT]
    assert fp.extract(_grip(0.0), TIMING, 50000.0).flags == [fp.FLAG_NO_FORCE]
    g = _grip(80.0)
    g.gauge = [s for s in g.gauge if s[0] < 3]      # the load cell stopped during the hold
    assert fp.extract(g, TIMING, 50000.0).flags == [fp.FLAG_NO_SAMPLES]


# ------------------------------------------------------------ profile ---

def _grips(lines, factor=1.0, reps=3):
    out = []
    for k in lines:
        for rep in range(reps):
            for s in an.SPEEDS:
                g = fp.ProfileGrip(index=len(out), position=k, rep=rep, speed=s)
                g.force = DEFAULT(s, k) * factor * (1 + .01 * (rep - 1))
                out.append(g)
    return out


def test_profile_file_loads_as_a_profile(tmp_path):
    tab = fp.table(_grips(range(7), factor=1.1))
    text = fp.profile_csv(tab, "C-12,345", ["F-1", ""], "2026-12-18", 3, TIMING, "profile_c_12345")
    p = tmp_path / "2F-85_C-12345.csv"
    p.write_text(text, encoding="utf-8")
    t = an.ForceTable.load(p)
    assert t.columns == [f"L{k}" for k in range(7)] and t.per_line
    assert t(150, 6) == pytest.approx(DEFAULT(150, 6) * 1.1, abs=.06)
    # the median of the grips: the middle one
    assert tab["L3"][100]["n"] == 3 and tab["L3"][100]["median"] == pytest.approx(DEFAULT(100, 3) * 1.1)
    # no comma in the description: a spreadsheet would split it
    assert not any("," in l for l in text.splitlines() if l.startswith("#"))
    assert "C-12 345" in t.description


def test_a_line_not_measured_at_every_speed_is_left_empty(tmp_path):
    grips = _grips([2, 3])
    grips = [g for g in grips if not (g.position == 2 and g.speed == 250)]
    text = fp.profile_csv(fp.table(grips), "C-1", [], "2026-12-18", 3, TIMING, "s")
    assert "Not measured at every speed: L0 L1 L2 L4 L5 L6" in text
    p = tmp_path / "x.csv"
    p.write_text(text, encoding="utf-8")
    t = an.ForceTable.load(p)
    assert t.columns == ["L3"] and t.estimated_from == "L3"
    # no L3: no profile at all
    assert fp.profile_csv(fp.table(_grips([2, 4])), "C-1", [], "2026-12-18", 3, TIMING, "s") is None


def test_flagged_and_redone_grips_are_not_in_the_profile():
    grips = _grips([3], reps=1)
    bad = grips[0]
    bad.force, bad.flags = 999.0, [fp.FLAG_NO_FORCE]
    redone = fp.ProfileGrip(index=99, position=3, rep=0, speed=25, force=999.0, discarded=True)
    tab = fp.table(grips + [redone])
    assert 0 not in tab["L3"] and tab["L3"][25]["median"] == pytest.approx(grips[1].force)


def test_an_existing_profile_is_never_overwritten(tmp_path):
    assert fp.profile_name(tmp_path, "C-1", "20261218_1200") == "2F-85_C-1"
    (tmp_path / "2F-85_C-1.csv").write_text("x")
    assert fp.profile_name(tmp_path, "C-1", "20261218_1200") == "2F-85_C-1_20261218_1200"
    assert fp.profile_name(tmp_path, "", "s") == "2F-85_unknown"


# ---------------------------------------------------------- whole runs ---

def _profile_runner(tmp_path, factor=1.1, scale=60.0, write_profiles=True, gain=fg.SimGauge.GAIN):
    clock = Clock(scale)
    rig = SimRig(clock, DEFAULT)
    rig.open()
    gauge = fg.SimGauge(clock, rig, DEFAULT, factor=factor)
    gauge.open()
    _stop.extend([rig, gauge])
    cfg = fg.GaugeConfig(None, gain_N_per_VV=gain, zero_ratio=fg.SimGauge.ZERO)
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    runner = Runner(clock, None, rig, DEFAULT, tmp_path / "out", profiles_dir=profiles, gauge=gauge,
                    gauge_cfg=cfg, write_profiles=write_profiles)
    threading.Thread(target=runner.run, daemon=True).start()
    runner.command("activate")
    wait_for(lambda: rig.activated)
    return runner, rig, profiles


def _run_lines(runner, lines_to_run, **cfg):
    runner.command("start_profile", **{"repeats": 1, "gripper_serial": "C-SIM01", **cfg})
    done = 0
    while True:
        wait_for(lambda: runner.phase in ("waiting", "done", "stopped", "error", "paused"))
        if runner.phase != "waiting":
            return
        if done == lines_to_run:
            runner.command("stop")
            wait_for(lambda: runner.phase in ("stopped", "error"))
            return
        if runner.pos_index == done:
            done += 1
            runner.command("continue")
        wait_for(lambda: runner.phase != "waiting" or runner.pos_index != done - 1)


def test_profile_run_on_the_simulator_writes_the_profile(tmp_path):
    runner, rig, profiles = _profile_runner(tmp_path)
    _run_lines(runner, 7)
    assert runner.phase == "done", runner.prompt
    # without a TSF: the load cell only
    assert runner.profile_file == "2F-85_C-SIM01" and "Choose it on the Setup tab" in runner.prompt["text"]
    t = an.load_force_profile("2F-85_C-SIM01", profiles)
    for k in range(7):
        for s in (0, 100, 250):
            assert t(s, k) == pytest.approx(DEFAULT(s, k) * 1.1, rel=.03, abs=.5), (k, s)
    out = runner.out_dir
    assert out.name.startswith("profile_c_sim01_") and (out / "force_profile.csv").is_file()
    grips = list(csv.DictReader(open(out / "grips.csv")))
    assert len(grips) == 77 and not any(g["flags"] for g in grips)
    assert len(list((out / "raw").glob("grip_*_load_cell.csv"))) == 77
    session = json.loads((out / "session.json").read_text())
    assert session["kind"] == "force_profile" and session["outcome"] == "done"
    assert session["lines_complete"] == [f"L{k}" for k in range(7)]
    assert session["load_cell"]["gain_N_per_VV"] == fg.SimGauge.GAIN
    # the page gets the new profile list with the end of the run
    done = [e for e in runner.events if e["type"] == "pdone"][-1]
    assert "2F-85_C-SIM01" in [p["name"] for p in done["profiles"]]


def test_stopped_after_l3_keeps_the_lines_measured(tmp_path):
    runner, rig, profiles = _profile_runner(tmp_path)
    _run_lines(runner, 4)                         # L0 to L3, then stop
    assert runner.phase == "stopped", runner.prompt
    t = an.load_force_profile(runner.profile_file, profiles)
    assert t.columns == ["L0", "L1", "L2", "L3"]
    assert "Stopped after 44 grips" in runner.prompt["text"] and "L4 L5 L6 estimated" in runner.prompt["text"]


def test_stopped_before_l3_writes_no_profile(tmp_path):
    runner, rig, profiles = _profile_runner(tmp_path)
    _run_lines(runner, 1)
    assert runner.phase == "stopped" and runner.profile_file is None
    assert not list(profiles.glob("*.csv")) and "No profile written" in runner.prompt["text"]


def test_a_simulated_profile_stays_in_its_session(tmp_path):
    runner, rig, profiles = _profile_runner(tmp_path, write_profiles=False)
    _run_lines(runner, 4)
    assert runner.profile_file is None and not list(profiles.glob("*.csv"))
    assert (runner.out_dir / "force_profile.csv").is_file()


def test_no_gain_no_profile_run(tmp_path):
    runner, rig, profiles = _profile_runner(tmp_path, gain=None)
    runner.command("start_profile", repeats=1)
    wait_for(lambda: runner.phase == "error")
    assert "gain" in runner.prompt["text"] and runner.records == []


def test_zero_and_gain_commands(tmp_path):
    runner, rig, profiles = _profile_runner(tmp_path, scale=1.0)
    cfg = runner.gauge_cfg
    wait_for(lambda: runner.gauge.mean_ratio(fg.ZERO_SPAN) is not None)
    cfg.zero_ratio = None
    runner.command("gauge_zero")
    assert runner.gauge_msg["ok"] and cfg.zero_ratio == pytest.approx(fg.SimGauge.ZERO, abs=1e-6)
    runner.command("gauge_rated", capacity_n="200", output_mv_v="2")
    assert runner.gauge_msg["ok"] and cfg.gain_N_per_VV == pytest.approx(100000)
    runner.command("gauge_rated", capacity_n="x", output_mv_v="2")
    assert not runner.gauge_msg["ok"] and cfg.gain_N_per_VV == pytest.approx(100000)
    # nothing on the simulated load cell: a mass calibration is refused
    runner.command("gauge_mass", mass_kg="5")
    assert not runner.gauge_msg["ok"] and "mass on it" in runner.gauge_msg["text"]
    snap = runner.snapshot()["gauge"]
    assert snap["ok"] and snap["streaming"] and snap["force"] == pytest.approx(0, abs=.5)


def test_the_gripper_moves_by_hand_while_the_run_waits_and_grips_from_open(tmp_path):
    runner, rig, profiles = _profile_runner(tmp_path)
    runner.command("start_profile", repeats=1, gripper_serial="C-SIM01")
    wait_for(lambda: runner.phase == "waiting")
    # hold the load cell: a slow close, then a step back, while the run waits
    runner.command("move", position=120, speed=20, force=0)
    wait_for(lambda: rig.status.get("gPO", 0) >= 119)
    runner.command("move", position=110, speed=20, force=0)
    wait_for(lambda: abs(rig.status.get("gPO", 0) - 110) <= 1)
    assert runner.phase == "waiting"                # still waiting for Start
    runner.command("continue")
    wait_for(lambda: len(runner.records) >= 1)
    g = runner.records[0]
    # the first grip started from fully open, not from where the hand left it
    assert g.ok and g.contact_gpo is not None
    runner.command("pause")
    wait_for(lambda: runner.phase == "paused")
    n = len(runner.records)
    runner.command("move", position=150, speed=50, force=0)
    wait_for(lambda: rig.status.get("gPO", 0) >= 149)
    runner.command("resume")
    wait_for(lambda: len(runner.records) > n)
    assert runner.records[n].ok                     # the run opened fully before this grip
    runner.command("stop")
    wait_for(lambda: runner.phase in ("stopped", "error"))
