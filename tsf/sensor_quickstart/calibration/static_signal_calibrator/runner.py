"""
The test itself: one thread that owns the gripper, runs the plan grip by grip,
records the TSF and gripper data of each grip, and tells the operator what to
do.

Plan: for each sock position (lines 0 to 6, or the full pad), the operator
places the socks and presses Start; then the speed sweep 0, 25, ..., 250 runs
`repeats` times. Each grip, from calibration.md 2.4:

    baseline_s   recorded with the fingers open (baseline window)
    close        rSP = speed, rFR = 1, full close
    contact      gOBJ = 2
    hold_s       after contact; the count is the median of the last read_s
    open         full open, fast
    settle       after the open command, recorded (unload): at least wait_min_s,
                 then until the counts are back, at most wait_max_s

The same runner measures the force profile of the gripper (the Force profile
tab): the same plan on the lines L0 to L6, with a load cell between the line
indenters instead of the TSF (force_profile.py). Only one of the two runs at
a time: the gripper has one owner.

The web page only reads `snapshot()` and `events`, and sends commands through
`command()`; nothing else touches the devices.
"""

import collections
import json
import math
import os
import queue
import shutil
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

import analysis as an
import force_profile as fp
from analysis import GripRecord
from force_gauge import LIVE_SPAN, ZERO_SPAN

LIVE_DT = 0.04        # s between frames kept for the live plot
SOCK_MOVE_GUESS = 45  # s per sock move until one has been timed
NO_DATA_S = 1.0       # real s of TSF silence before a grip: pause (see _tsf_silent)
CONTACT_TIMEOUT = 12  # s after the close command without gOBJ = 2
RECENT_S = 1.5        # s of frames kept for the settle check, which looks 1 s back


class Stop(Exception):
    pass


class Runner:
    def __init__(self, clock, tsf, gripper, force_table, out_root: Path, errors=None, reconnect=None,
                 profiles_dir=None, gauge=None, gauge_cfg=None, gauge_connect=None, gauge_error=None,
                 write_profiles=True):
        self.clock = clock
        self.mode = "calibration"           # or "profile": the run of the Force profile tab
        self.gauge = gauge                  # the load cell (force_gauge), None if not found
        self.gauge_cfg = gauge_cfg          # its gain and zero (force_gauge.GaugeConfig)
        self.gauge_connect = gauge_connect  # callable returning (gauge, error)
        self.gauge_error = gauge_error
        self.gauge_msg = None               # result of the last Zero / gain command, for the page
        self.trace = []                     # (t, N) of the current or last profile grip, for the page
        self.trace_id = -1
        self.profile_file = None            # the profile written by the last profile run
        self.write_profiles = write_profiles  # False (simulation): the profile stays in the session folder
        self.profiles_dir = profiles_dir    # where the force profiles of the test plan are read
        self.tsf = tsf
        self.gripper = gripper
        self.force_of = force_table
        self.force_table = force_table
        self.out_root = Path(out_root)
        self.conn_errors = errors or {}
        self.reconnect = reconnect          # callable returning (tsf, gripper, errors)
        self.cmds = queue.Queue()
        self.lock = threading.Lock()
        self.events = []                    # append-only, read by the web server
        self.phase = "setup"
        self.prompt = None
        self.activating = False
        self.detecting = False
        self.cfg = None
        self.out_dir = None
        self.positions = []
        self.records = []                   # GripRecord, all grips including discarded
        self.results = {}                   # index -> GripResult
        self.current = None                 # GripRecord being recorded
        self.grip_phase = None
        self.live = []                      # (t, 56 counts) of the current grip, every LIVE_DT
        self.live_pos = []                  # (t, gPO)
        self.live_id = -1
        self.t_run_start = None
        self.sock_times = []
        self.pos_index = 0
        self.plan_index = 0
        self.files = {}
        self.fits = None
        self.error = None
        self.activate_error = None          # last failed activation, kept until the next one
        self.stop_requested = False         # set by command("stop"), read inside a grip
        self.typed = {}                     # serials typed in the test plan (command "serials")
        self._last_live = -1.0
        # frames of the last RECENT_S, for the settle check: kept by time, not
        # by count, since the hardware sends far more than 60 frames/s
        self.recent = collections.deque()
        self._attach()

    # ------------------------------------------------------------ wiring --

    def _attach(self):
        if self.tsf:
            self.tsf.on_frame(self._on_frame)
        if self.gauge:
            self.gauge.on_sample(self._on_gauge)

    def _on_gauge(self, t, ratio):
        with self.lock:
            rec = self.current
            if rec is not None and self.mode == "profile":
                rec.gauge.append((t, ratio))
                # drawn from the grip's own zero, known once its baseline is recorded
                if rec.zero is not None and t - self._last_live >= LIVE_DT / 2:
                    self._last_live = t
                    self.trace.append((round(t, 3), round(self.gauge_cfg.force(ratio, rec.zero), 2)))

    def _on_frame(self, t, values):
        # under the lock: _grip sets and clears self.current under it too, so a
        # frame is appended to tsf_t and tsf_c both, or to neither
        with self.lock:
            self.recent.append((t, values))
            while self.recent[0][0] < t - RECENT_S:
                self.recent.popleft()
            rec = self.current
            if rec is not None and self.mode != "profile":     # a profile grip records the load cell only
                rec.tsf_t.append(t)
                rec.tsf_c.append(values)
                if t - self._last_live >= LIVE_DT:
                    self._last_live = t
                    self.live.append((t, values))

    def command(self, name, **args):
        if name == "stop":
            self.stop_requested = True      # _wait_until ends the grip on it
        if name in ("gauge_zero", "gauge_rated", "gauge_mass"):
            self._gauge_setting(name, args)  # no gripper: done here, at once
            return
        self.cmds.put((name, args))

    def _gauge_setting(self, name, args):
        """Zero, and the gain from the rated output or a known mass."""
        cfg, g = self.gauge_cfg, self.gauge
        try:
            if cfg is None:
                raise ValueError("no load cell configuration")
            if name != "gauge_zero" and self.mode == "profile" and self.phase not in ("setup", "done", "stopped", "error"):
                raise ValueError("a force profile is running: change the gain after it")
            if name == "gauge_rated":
                cfg.set_rated(args.get("capacity_n"), args.get("output_mv_v"))
                self.gauge_msg = {"ok": True, "text": f"Gain set: {cfg.method}."}
                return
            ratio = g.mean_ratio(ZERO_SPAN) if g else None
            if ratio is None:
                raise ValueError("no data from the load cell")
            if name == "gauge_zero":
                cfg.zero_ratio = ratio
                cfg.save()
                self.gauge_msg = {"ok": True, "text": "Zero taken."}
            else:
                cfg.set_mass(args.get("mass_kg"), ratio)
                self.gauge_msg = {"ok": True, "text": f"Gain set: {cfg.method}. The load cell should now read "
                                  f"{float(args.get('mass_kg')) * 9.80665:.1f} N."}
        except (TypeError, ValueError) as exc:
            self.gauge_msg = {"ok": False, "text": f"{exc}".capitalize() + "."}

    def _event(self, kind, **data):
        with self.lock:
            self.events.append({"type": kind, **data})

    # ----------------------------------------------------------- snapshot --

    def plan_list(self):
        """(position, rep, speed) in run order, per position."""
        return {pos: [(rep, s) for rep in range(self.cfg["repeats"]) for s in an.SPEEDS]
                for pos in self.positions}

    def snapshot(self):
        g = self.gripper
        st = dict(g.status) if g else {}
        tsf = self.tsf
        now = self.clock.now()
        done = [r for r in self.records if not r.discarded]
        total = len(self.positions) * (self.cfg["repeats"] if self.cfg else 0) * len(an.SPEEDS)
        durs = [r.t_end - r.t_start for r in done]
        avg = sum(durs) / len(durs) if durs else self._guess_grip()
        sock = sum(self.sock_times) / len(self.sock_times) if self.sock_times else SOCK_MOVE_GUESS
        remaining = None
        if self.cfg and self.phase not in ("setup", "done", "stopped"):
            left = total - len(done)
            cur = self.current
            in_grip = (now - cur.t_start) if cur else 0
            moves = len(self.positions) - self.pos_index - (0 if self.phase == "waiting" else 1)
            remaining = max(0.0, left * avg - in_grip) + max(0, moves) * sock
        cells = {}
        for r in done:
            key = an.position_name(r.position)
            c = cells.setdefault(key, {}).setdefault(str(r.speed), [0, 0])
            c[0] += 1
            res = self.results.get(r.index)
            if res and res.flags:
                c[1] += 1
        cur = self.current
        cur_info = None
        if cur and self.mode == "profile":
            cur_info = {"index": cur.index, "position": cur.position, "rep": cur.rep, "speed": cur.speed,
                        "grip_force": None, "force_per_taxel": None,
                        "t_start": cur.t_start, "t_close": cur.t_close or None,
                        "t_contact": cur.t_contact, "t_open": cur.t_open or None, "phase": self.grip_phase}
        elif cur:
            g_force = self.force_of(cur.speed, cur.position)      # the line pressed: the force changes with it
            cur_info = {"index": cur.index, "position": cur.position, "rep": cur.rep, "speed": cur.speed,
                        "grip_force": g_force,
                        "force_per_taxel": g_force / len(an.loaded_taxels(cur.position)),
                        "t_start": cur.t_start, "t_close": cur.t_close or None,
                        "t_contact": cur.t_contact, "t_open": cur.t_open or None, "phase": self.grip_phase}
        return {
            "phase": self.phase, "prompt": self.prompt, "now": now, "error": self.error,
            "conn": {
                "detecting": self.detecting,
                "tsf": {"ok": tsf is not None, "port": getattr(tsf, "port", None),
                        "firmware": getattr(tsf, "firmware", ""), "sensor": getattr(tsf, "sensor", ""),
                        "fingers": getattr(tsf, "fingers", ["", ""]),
                        "streaming": bool(tsf and not self._tsf_silent(tsf, now)),
                        "error": self.conn_errors.get("tsf") or getattr(tsf, "error", None)},
                "gripper": {"ok": g is not None, "port": getattr(g, "port", None),
                            "serial": getattr(g, "serial", ""),
                            "activated": bool(g and g.activated), "activating": self.activating,
                            "status": st, "error": self.conn_errors.get("gripper") or getattr(g, "error", None)
                            or self.activate_error},
            },
            "cfg": self.cfg, "out_dir": str(self.out_dir) if self.out_dir else None,
            "default_sensor": an.sensor_name(*self._serials(self.typed)),
            "positions": [an.position_name(p) for p in self.positions],
            "speeds": an.SPEEDS,
            "progress": {"done": len(done), "total": total,
                         "elapsed": (now - self.t_run_start) if self.t_run_start is not None else 0,
                         "remaining": remaining, "avg_grip": avg, "sock_move": sock,
                         "pos_index": self.pos_index, "cells": cells},
            "current": cur_info, "files": self.files, "mode": self.mode,
            "gauge": self._gauge_info(now),
            "profile_file": self.profile_file,
        }

    def _gauge_info(self, now):
        g, cfg = self.gauge, self.gauge_cfg
        ratio = g.mean_ratio(LIVE_SPAN) if g else None
        streaming = ratio is not None
        return {"ok": g is not None, "name": getattr(g, "name", ""), "serial": getattr(g, "serial", None),
                "channel": getattr(g, "channel", None), "streaming": streaming,
                "error": self.gauge_error or getattr(g, "error", None),
                "ratio": ratio, "force": cfg.force(ratio) if cfg and streaming else None,
                "cfg": cfg.to_dict() if cfg else None, "ready": bool(cfg and cfg.ready),
                "msg": self.gauge_msg}

    def trace_since(self, trace_id, n):
        """Force trace of the current (or last) profile grip from index n."""
        with self.lock:
            if trace_id != self.trace_id:
                return self.trace_id, 0, list(self.trace)
            return self.trace_id, n, self.trace[n:]

    def _guess_grip(self):
        t = self.cfg or an.DEFAULT_TIMING
        return t["baseline_s"] + 1.8 + t["hold_s"] + t["wait_min_s"] + 1.0

    def live_since(self, grip_id, n):
        """Live frames of the current grip from index n, for one client."""
        with self.lock:
            if grip_id != self.live_id:
                return self.live_id, 0, list(self.live), list(self.live_pos)
            return self.live_id, n, self.live[n:], self.live_pos

    def latest(self, span):
        """Mean of the 56 counts over the last `span` s of frames, for the
        live pad maps of the Results tab, at any time, in a grip or not. None
        when the TSF has sent nothing for 0.5 s."""
        with self.lock:
            if not self.recent or self.recent[-1][0] < self.clock.now() - 0.5:
                return None
            t_end = self.recent[-1][0]
            frames = [f for t, f in self.recent if t > t_end - span] or [self.recent[-1][1]]
        return [sum(col) / len(frames) for col in zip(*frames)]

    # -------------------------------------------------------------- thread --

    def run(self):
        while True:
            try:
                self._idle()
            except Exception as exc:
                traceback.print_exc()
                self.error = f"{type(exc).__name__}: {exc}"
                self.phase = "error"
                self.prompt = {"kind": "error", "text": f"Unexpected error: {self.error}."}
                self._safe_finish()

    def _poll(self):
        if self.gripper:
            try:
                self.gripper.poll()
                if self.gripper.error:
                    self.gripper.error = None
            except Exception as exc:
                self.gripper.error = f"{type(exc).__name__}: {exc}"

    def _idle(self):
        """Setup: poll the gripper, act on activate / detect / start."""
        while True:
            self._poll()
            try:
                name, args = self.cmds.get(timeout=0.1)
            except queue.Empty:
                continue
            if name == "activate":
                self._activate()
            elif name == "detect" and self.phase in ("setup", "done", "stopped", "error") and self.reconnect:
                self.detecting = True
                for dev in (self.tsf, self.gripper):
                    if dev:
                        dev.close()
                self.tsf, self.gripper, self.conn_errors = self.reconnect(args)
                self._attach()
                self.detecting = False
            elif name == "move" and self.phase in ("setup", "done", "stopped", "error"):
                self._manual_move(args)
            elif name == "serials":
                self.typed = args
            elif name == "start" and self.phase in ("setup", "done", "stopped", "error"):
                if self._select_profile(args.get("force_profile")):
                    self.mode = "calibration"
                    self._run_plan(args)
            elif name == "start_profile" and self.phase in ("setup", "done", "stopped", "error"):
                self.mode = "profile"
                self._run_plan(args)
            elif name == "gauge_detect" and self.phase in ("setup", "done", "stopped", "error") and self.gauge_connect:
                if self.gauge:
                    self.gauge.close()
                self.gauge, self.gauge_error = self.gauge_connect(args)
                self._attach()
            elif name == "open_folder" and (args.get("path") or self.out_dir):
                open_folder(args.get("path") or self.out_dir)

    def _manual_move(self, args):
        """Go to rPR at rSP and rFR, each 0 to 255: the gripper panel of the
        Results tab between sessions, and the one of the Force profile tab
        also while a run waits for the operator (placing the load cell on a
        line) or is paused. A grip always starts from fully open: the run
        opens the gripper before its next grip."""
        g = self.gripper
        if not g or not g.activated:
            return
        def reg(key, default):
            try:
                return max(0, min(255, int(args.get(key, default))))
            except (TypeError, ValueError):
                return default
        try:
            g.move(reg("position", 0), reg("speed", 128), reg("force", 1))
        except Exception as exc:
            g.error = f"{type(exc).__name__}: {exc}"

    # ---------------------------------------------------------------- plan --

    def _select_profile(self, name):
        """Use the force profile chosen in the test plan for this session.
        Without a name (or a profiles folder) the table given at start is kept."""
        if not name or self.profiles_dir is None:
            return True
        try:
            table = an.load_force_profile(name, self.profiles_dir)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.phase = "error"
            self.prompt = {"kind": "error", "text": f"Force profile {name}: {exc}. Fix the file or choose another profile in the test plan."}
            return False
        self.force_of = self.force_table = table
        return True

    def _start_session(self, cfg):
        def num(key, default, kind=float):
            # a value sent by the page; anything not a finite number takes the default
            try:
                v = kind(cfg.get(key, default))
                return v if math.isfinite(v) and v >= 0 else default
            except (TypeError, ValueError, OverflowError):
                return default
        timing = {k: num(k, an.DEFAULT_TIMING[k]) for k in an.DEFAULT_TIMING}
        # the baseline time out: from the minimum wait to 60 s
        timing["wait_max_s"] = max(timing["wait_min_s"], min(60.0, timing["wait_max_s"]))
        self.cfg = {"socks": "full" if cfg.get("socks") == "full" else "line",
                    "repeats": max(1, min(50, num("repeats", 10, int))),
                    **dict(zip(("hub_serial", "fingers"), self._serials(cfg))),
                    "gripper_serial": an.clean_name(cfg.get("gripper_serial") or getattr(self.gripper, "serial", "")),
                    "force_profile": getattr(self.force_table, "name", None),
                    **timing}
        # by default hub_finger0_finger1, from the serials known; auto_name
        # tells the page that the name still follows the serials
        default = an.sensor_name(self.cfg["hub_serial"], self.cfg["fingers"])
        self.cfg["sensor"] = an.clean_name(cfg.get("sensor")) or default
        self.cfg["auto_name"] = self.cfg["sensor"] == default
        self.positions = an.positions_for(self.cfg["socks"])
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        self.out_dir = self.out_root / f"calib_{an.slug(self.cfg['sensor'])}_{stamp}"
        n = 2
        while self.out_dir.exists():
            self.out_dir = self.out_root / f"calib_{an.slug(self.cfg['sensor'])}_{stamp}_{n}"
            n += 1
        (self.out_dir / "raw").mkdir(parents=True)
        self.records, self.results, self.files, self.fits = [], {}, {}, None
        self.sock_times, self.pos_index, self.error = [], 0, None
        self.stop_requested = False
        self.t_run_start = self.clock.now()
        self.started_at = datetime.now()
        self._write_session()
        self._event("reset")

    def _serials(self, cfg):
        """(hub, [finger 0, finger 1]): each serial as typed in the test plan,
        or as its device reports it."""
        typed = cfg.get("fingers") if isinstance(cfg.get("fingers"), list) else []
        read = list(getattr(self.tsf, "fingers", None) or [])
        fingers = [an.clean_name(t or r) for t, r in zip((typed + ["", ""])[:2], (read + ["", ""])[:2])]
        return an.clean_name(cfg.get("hub_serial") or getattr(self.tsf, "sensor", "")), fingers

    def _session_info(self):
        return {
            "sensor": self.cfg["sensor"], "hub_serial": self.cfg["hub_serial"], "fingers": self.cfg["fingers"],
            "tsf_port": getattr(self.tsf, "port", None), "firmware": getattr(self.tsf, "firmware", ""),
            "gripper": "2F-85", "gripper_serial": self.cfg["gripper_serial"],
            "gripper_port": getattr(self.gripper, "port", None), "gripper_id": 9,
            "started": self.started_at.isoformat(timespec="seconds"),
            "socks": self.cfg["socks"], "positions": [an.position_name(p) for p in self.positions],
            "speeds": an.SPEEDS, "repeats": self.cfg["repeats"], "force": an.FORCE_PARAM,
            "open_speed": an.OPEN_SPEED,
            "timing": {k: self.cfg[k] for k in an.DEFAULT_TIMING},
            **self.force_table.to_session(),
            # grip force of each position at each speed, as used for the points
            "grip_forces": self.force_table.positions_table(self.positions),
            "clock_scale": self.clock.scale,
            "fit_method": an.DEFAULT_FIT,
        }

    def _write_session(self, extra=None):
        info = self._session_info()
        info["grips_done"] = sum(1 for r in self.records if not r.discarded)
        if extra:
            info.update(extra)
        (self.out_dir / "session.json").write_text(json.dumps(info, indent=2), encoding="utf-8")

    def _run_plan(self, cfg):
        try:
            (self._start_profile if self.mode == "profile" else self._start_session)(cfg)
        except Exception as exc:
            # nothing recorded yet: report it, and leave the previous session's files as they are
            traceback.print_exc()
            self.phase = "error"
            self.prompt = {"kind": "error", "text": f"The session could not start ({type(exc).__name__}: {exc})."}
            return
        plan = self.plan_list()
        try:
            self.pos_index = 0
            while self.pos_index < len(self.positions):
                self._wait_operator(self.positions[self.pos_index])
                pos = self.positions[self.pos_index]    # "Redo line" may have moved back
                self._run_position(pos, plan[pos])
                self.pos_index += 1
            self._finish("done")
        except Stop:
            self.stop_requested = False
            self._finish("stopped")

    def _wait_operator(self, pos):
        """Ask for the socks on `pos`; also where the previous line can be redone."""
        self.phase = "waiting"
        t0 = self.clock.now()
        prev = self.positions[self.pos_index - 1] if self.pos_index > 0 else None
        name = an.position_name(pos)
        where = "the full-pad socks" if pos is None else f"the socks on line {pos} of both fingers"
        text = f"Place {where}, then press Start {name}."
        if self.mode == "profile":
            text = (f"Place the line indenters on line {pos} of both fingers, the load cell between them, "
                    f"centred on the line. Move the gripper with the Gripper panel to hold it while you adjust it. "
                    f"The gripper opens fully before the first grip: then press Start {name}.")
        self.prompt = {"kind": "place", "position": name,
                       "previous": an.position_name(prev) if self.pos_index > 0 else None, "text": text}
        while True:
            self._poll()
            name_, args = self._next_cmd(0.1)
            if name_ == "move":
                self._manual_move(args)     # to hold the load cell while placing it
                continue
            if name_ == "continue":
                if self.pos_index > 0:
                    self.sock_times.append(self.clock.now() - t0)
                break
            if name_ == "redo_line" and self.pos_index > 0:
                self._discard(lambda r: r.position == prev)
                self.pos_index -= 1
                return self._wait_operator(prev)
            if name_ == "stop":
                raise Stop()
        self.prompt = None
        # the simulated rig needs the line pressed (the real socks are placed by hand); a
        # profile run may have no TSF, then the gripper is the rig
        rig = self.tsf or self.gripper
        if hasattr(rig, "set_position"):
            rig.set_position(pos)

    def _next_cmd(self, timeout):
        """The next run command. Activation and "open folder" are handled here,
        so they also work while the plan runs (between grips)."""
        while True:
            try:
                name, args = self.cmds.get(timeout=timeout)
            except queue.Empty:
                return None, None
            if name == "activate":
                self._activate()
            elif name == "open_folder" and (args.get("path") or self.out_dir):
                open_folder(args.get("path") or self.out_dir)
            else:
                return name, args

    def _activate(self):
        if not self.gripper:
            return
        self.activating = True
        self.activate_error = None
        try:
            self.gripper.error = None
            self.gripper.activate()
        except Exception as exc:
            # kept apart from gripper.error, which the next good poll clears
            self.activate_error = f"activation failed: {exc}"
        finally:
            self.activating = False

    def _discard(self, which):
        gone = []
        for r in self.records:
            if not r.discarded and which(r):
                r.discarded = True
                if r.index in self.results:
                    self.results[r.index].discarded = True
                gone.append(r.index)
        if gone:
            self._event("pdiscard" if self.mode == "profile" else "discard", indices=gone)
            self._write_tables()

    def _run_position(self, pos, grips):
        """The sweep(s) on one sock position. Pause, redo and stop are handled
        between grips, never during one."""
        self.phase = "running"
        opened = False      # the first move waits for the device check: a gripper off after a sock move pauses
        i = 0
        paused = False
        while i < len(grips):
            # commands between grips
            while True:
                name, args = self._next_cmd(0.0 if not paused else 0.1)
                if name is None and not paused:
                    break
                if name == "stop":
                    raise Stop()
                if name == "pause":
                    paused = True
                    self.phase = "paused"
                    self.prompt = {"kind": "paused", "text": "Paused. The gripper is open. Press Resume to start the next grip."}
                elif name == "resume":
                    paused = False
                    self.phase = "running"
                    self.prompt = None
                elif name == "redo_last":
                    last = [r for r in self.records if not r.discarded and r.position == pos]
                    if last:
                        self._discard(lambda r, idx=last[-1].index: r.index == idx)
                        i = max(0, i - 1)
                elif name == "move" and paused:
                    self._manual_move(args)
                    opened = False      # moved by hand: the next grip opens fully first
                elif name == "redo_line" and paused:
                    # after a re-activation the socks were taken off: the line starts again
                    self._discard(lambda r: r.position == pos)
                    i = 0
                    opened = False      # the socks were put back: wait until nothing is falling again
                    self.prompt = {"kind": "paused", "text": f"{an.position_name(pos)} starts again from its "
                                   f"first grip. Press Resume when the socks are back in place."}
                self._poll()
            problem = self._device_problem(pos)
            if problem:
                paused = True
                self.phase = "paused"
                self.prompt = {"kind": "fault", "text": problem}
                if not self.gripper.activated and i > 0:
                    self.prompt["redo"] = an.position_name(pos)
                continue
            if not opened:
                self._open_fully()
                opened = True
            rep, speed = grips[i]
            (self._grip_profile if self.mode == "profile" else self._grip)(pos, rep, speed)
            i += 1
        self.phase = "running"

    def _tsf_silent(self, tsf, now):
        # in real seconds: the simulator runs the clock faster than real time,
        # and a short stall of its stream thread must not look like a cut cable
        return tsf.last_frame is None or now - tsf.last_frame > NO_DATA_S * self.clock.scale

    def _device_problem(self, pos=None):
        now = self.clock.now()
        t = self.tsf
        if self.mode == "profile":
            g = self.gauge
            if g is None or g.error:
                return (f"The load cell stopped ({g.error if g else 'not connected'}). Check the Phidget cable, "
                        f"press Detect again on the Force profile tab, then press Resume.")
            if g.mean_ratio(LIVE_SPAN) is None:
                return "No data from the load cell. Check the Phidget cable, then press Resume."
        elif t.error:
            return f"The TSF stream stopped ({t.error}). Check the cable, restart the calibrator to reconnect."
        elif self._tsf_silent(t, now):
            return "No data from the TSF. Check the finger and hub cables, then press Resume."
        g = self.gripper
        if g.error:
            return f"Gripper communication error ({g.error}). Check the cable, then press Resume."
        if g.status.get("gFLT"):
            return f"The gripper reports fault {g.status.get('gFLT')}. Clear it, then press Resume."
        if not g.activated:
            # activating with something in the jaws calibrates the travel on it
            where = ("the full-pad socks" if pos is None else f"the socks on line {pos}"
                     if self.mode != "profile" else "the indenters and the load cell")
            if self.mode == "profile":
                return (f"The gripper is not activated. Take {where} off so the jaws are empty, activate it in "
                        f"the Gripper panel, put them back, then press Resume.")
            return (f"The gripper is not activated. Take {where} off so the jaws are empty, activate it in "
                    f"the Connection panel, put the socks back, then press Resume. The socks have moved: "
                    f"redo the line if some of its grips are done.")
        return None

    def _wait_until(self, t_end, until=None):
        """Poll the gripper (recorded) until t_end, or until `until(status)`."""
        rec = self.current
        while True:
            if self.stop_requested:
                raise Stop()                # the session ends now; _finish opens the gripper
            now = self.clock.now()
            if now >= t_end:
                return False
            self._poll()
            st = self.gripper.status
            if rec is not None and st:
                rec.grip.append((now, st.get("gPO", -1), st.get("gOBJ", -1), st.get("gCU", -1)))
                with self.lock:
                    self.live_pos.append((now, st.get("gPO", -1)))
            if until and st and until(st):
                return True
            self.clock.sleep(0.01)

    def _wait_settled(self, t_from, baseline, taxels):
        """After an open command at t_from: at least wait_min_s, then until the
        counts are back (analysis.settled), at most wait_max_s. True if they
        came back, False on the time out."""
        cfg = self.cfg
        self._wait_until(t_from + cfg["wait_min_s"])
        last_check = [-1.0]

        def back(_st):
            now = self.clock.now()
            if now - last_check[0] < 0.1:
                return False
            last_check[0] = now
            with self.lock:
                frames = list(self.recent)
            if not frames:
                return False
            t = [f[0] for f in frames]
            c = [f[1] for f in frames]
            return an.settled(t, c, baseline, taxels, now)

        if self._wait_until(t_from + cfg["wait_max_s"], until=back):
            return True
        last_check[0] = -1.0
        return back(None)                   # one last look at the time out

    def _open_fully(self):
        self.grip_phase = "opening"
        t = self.clock.now()
        self.gripper.move(0, an.OPEN_SPEED, an.FORCE_PARAM)
        self.clock.sleep(0.15)
        self._wait_until(self.clock.now() + 6, until=lambda st: st.get("gOBJ") == 3 or st.get("gPO", 255) <= 5)
        self.grip_phase = "settling"
        if self.mode == "profile":          # no TSF counts to wait for: the load cell is free once open
            self._wait_until(t + self.cfg["wait_min_s"])
            self.grip_phase = None
            return
        # No baseline yet after placing the socks: wait until nothing is falling
        self._wait_settled(t, None, list(range(an.PADS * an.TAXELS)))

    def _grip(self, pos, rep, speed):
        cfg = self.cfg
        rec = GripRecord(index=len(self.records), position=pos, rep=rep, speed=speed)
        rec.t_start = self.clock.now()
        with self.lock:
            self.live, self.live_pos = [], []
            self.live_id = rec.index
            self._last_live = -1.0
            self.current = rec
        self.grip_phase = "baseline"
        self._wait_until(rec.t_start + cfg["baseline_s"] + 0.05)
        rec.t_close = self.clock.now()
        self.grip_phase = "closing"
        self.gripper.move(255, speed, an.FORCE_PARAM)
        touched = self._wait_until(rec.t_close + CONTACT_TIMEOUT, until=lambda st: st.get("gOBJ") in (2, 3)
                                   and self.clock.now() - rec.t_close > 0.1)
        if touched and self.gripper.status.get("gOBJ") == 2:
            rec.t_contact = self.clock.now()
            self.grip_phase = "hold"
            self._wait_until(rec.t_contact + cfg["hold_s"])
        rec.t_open = self.clock.now()
        self.grip_phase = "opening"
        self.gripper.move(0, an.OPEN_SPEED, an.FORCE_PARAM)
        self._wait_until(rec.t_open + 0.7)
        self.grip_phase = "settling"
        with self.lock:
            frames = list(zip(rec.tsf_t, rec.tsf_c))
        base = [f for t, f in frames if rec.t_close - cfg["baseline_s"] <= t < rec.t_close]
        baseline = [sum(col) / len(base) for col in zip(*base)] if base else None
        loaded = [pad * an.TAXELS + t for pad in range(an.PADS) for t in an.loaded_taxels(pos)]
        rec.settled = self._wait_settled(rec.t_open, baseline, loaded)
        rec.t_end = self.clock.now()
        with self.lock:
            self.current = None
        self.grip_phase = None
        self.records.append(rec)
        res = an.extract(rec, cfg, self.force_of)
        self.results[rec.index] = res
        an.mark_early_starts([r for r in self.records if r.index >= rec.index - 1], self.results)
        an.save_raw(self.out_dir / "raw", rec)
        rec.tsf_t, rec.tsf_c, rec.grip = [], [], []   # on disk now; keeps memory flat over 770 grips
        self._write_tables()
        self._event("grip", grip=an.result_to_dict(res), duration=rec.t_end - rec.t_start)

    def _write_tables(self):
        if self.mode == "profile":
            fp.write_grips_csv(self.out_dir / "grips.csv", self.records)
            return
        an.write_grips_csv(self.out_dir / "grips.csv", self.records, self.results)
        an.write_points_csv(self.out_dir / "points.csv", [self.results[r.index] for r in self.records
                                                          if r.index in self.results])

    # ------------------------------------------------------- force profile ---

    def _start_profile(self, cfg):
        """The plan of the Force profile tab: lines L0 to L6, the speed sweep
        `repeats` times on each, the load cell between the indenters."""
        if not (self.gauge_cfg and self.gauge_cfg.ready):
            raise ValueError("the load cell has no gain: set it on the Force profile tab")
        if self.gauge is None:
            raise ValueError("no load cell connected")
        def num(key, default):
            try:
                v = float(cfg.get(key, default))
                return v if math.isfinite(v) and v >= 0 else default
            except (TypeError, ValueError, OverflowError):
                return default
        timing = {k: num(k, an.DEFAULT_TIMING[k]) for k in an.DEFAULT_TIMING}
        try:
            repeats = int(cfg.get("repeats", 5))
        except (TypeError, ValueError, OverflowError):
            repeats = 5
        hub, fingers = self._serials(cfg)
        self.cfg = {"kind": "profile", "socks": "line", "repeats": max(1, min(50, repeats)),
                    "hub_serial": hub, "fingers": fingers,
                    "gripper_serial": an.clean_name(cfg.get("gripper_serial") or getattr(self.gripper, "serial", "")),
                    "sensor": "", "auto_name": False, "force_profile": None, **timing}
        self.positions = an.positions_for("line")
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        self.stamp = stamp
        name = f"profile_{an.slug(self.cfg['gripper_serial'] or 'unknown')}_{stamp}"
        self.out_dir = self.out_root / name
        n = 2
        while self.out_dir.exists():
            self.out_dir = self.out_root / f"{name}_{n}"
            n += 1
        (self.out_dir / "raw").mkdir(parents=True)
        self.records, self.results, self.files, self.fits = [], {}, {}, None
        self.sock_times, self.pos_index, self.error = [], 0, None
        self.stop_requested = False
        self.profile_file = None
        self.t_run_start = self.clock.now()
        self.started_at = datetime.now()
        fp.write_session(self.out_dir / "session.json", self._profile_info())
        self._event("preset")

    def _profile_info(self, extra=None):
        g, c = self.gauge, self.gauge_cfg
        info = {
            "kind": "force_profile", "gripper": "2F-85", "gripper_serial": self.cfg["gripper_serial"],
            "gripper_port": getattr(self.gripper, "port", None), "gripper_id": 9,
            "hub_serial": self.cfg["hub_serial"], "fingers": self.cfg["fingers"],
            "load_cell": {"phidget": getattr(g, "name", ""), "phidget_serial": getattr(g, "serial", None),
                          "channel": getattr(g, "channel", None), "gain_N_per_VV": c.gain_N_per_VV,
                          "gain_set": c.calibrated, "gain_method": c.method},
            "started": self.started_at.isoformat(timespec="seconds"),
            "positions": [an.position_name(p) for p in self.positions], "speeds": an.SPEEDS,
            "repeats": self.cfg["repeats"], "force": an.FORCE_PARAM, "open_speed": an.OPEN_SPEED,
            "timing": {k: self.cfg[k] for k in an.DEFAULT_TIMING}, "clock_scale": self.clock.scale,
            "grips_done": sum(1 for r in self.records if not r.discarded),
            "table": fp.table(self.records),
        }
        info.update(extra or {})
        return info

    def _grip_profile(self, pos, rep, speed):
        """One grip on the load cell: as _grip, without the TSF and its settle wait."""
        cfg = self.cfg
        g = fp.ProfileGrip(index=len(self.records), position=pos, rep=rep, speed=speed)
        g.t_start = self.clock.now()
        with self.lock:
            self.trace, self.trace_id = [], self.trace_id + 1
            self.live, self.live_pos = [], []
            self.live_id = g.index
            self._last_live = -1.0
            self.current = g
        self.grip_phase = "baseline"
        self._wait_until(g.t_start + cfg["baseline_s"] + 0.05)
        g.t_close = self.clock.now()
        with self.lock:   # the baseline is known: the live trace starts from it
            base = sorted(r for t, r in g.gauge if t >= g.t_close - cfg["baseline_s"])
            g.zero = base[len(base) // 2] if base else None
            if g.zero is not None:
                self.trace = fp.force_trace(g, self.gauge_cfg.gain_N_per_VV)
                self._last_live = self.trace[-1][0] if self.trace else -1.0
        self.grip_phase = "closing"
        self.gripper.move(255, speed, an.FORCE_PARAM)
        touched = self._wait_until(g.t_close + CONTACT_TIMEOUT, until=lambda st: st.get("gOBJ") in (2, 3)
                                   and self.clock.now() - g.t_close > 0.1)
        if touched and self.gripper.status.get("gOBJ") == 2:
            g.t_contact = self.clock.now()
            self.grip_phase = "hold"
            self._wait_until(g.t_contact + cfg["hold_s"])
        g.t_open = self.clock.now()
        self.grip_phase = "opening"
        self.gripper.move(0, an.OPEN_SPEED, an.FORCE_PARAM)
        self.grip_phase = "settling"
        self._wait_until(g.t_open + cfg["wait_min_s"])
        g.t_end = self.clock.now()
        with self.lock:
            self.current = None
        self.grip_phase = None
        fp.extract(g, cfg, self.gauge_cfg.gain_N_per_VV)
        with self.lock:   # the whole grip, from its own zero: a new trace for the page
            self.trace, self.trace_id = fp.force_trace(g, self.gauge_cfg.gain_N_per_VV), self.trace_id + 1
        self.records.append(g)
        self.results[g.index] = g
        fp.save_raw(self.out_dir / "raw", g)
        g.gauge, g.grip = [], []
        self._write_tables()
        fp.write_session(self.out_dir / "session.json", self._profile_info())
        self._event("pgrip", grip=fp.to_dict(g), duration=g.t_end - g.t_start)

    def _finish_profile(self, phase):
        """Write the profile of the lines measured at every speed: in the
        session folder, and in the profiles folder for the static calibration."""
        with self.lock:
            self.current = None
        self.grip_phase = None
        self.phase = "analysing"
        try:
            self.gripper.move(0, an.OPEN_SPEED, an.FORCE_PARAM)
        except Exception:
            pass
        tab = fp.table(self.records)
        done = sum(1 for r in self.records if not r.discarded)
        text = fp.profile_csv(tab, self.cfg["gripper_serial"], self.cfg["fingers"], self.started_at.date().isoformat(),
                              self.cfg["repeats"], self.cfg, self.out_dir.name)
        files = {"grips": "grips.csv", "raw": "raw/", "session": "session.json"}
        lines = fp.complete_lines(tab)
        if text:
            (self.out_dir / "force_profile.csv").write_text(text, encoding="utf-8")
            files["profile"] = "force_profile.csv"
            if self.profiles_dir is not None and self.write_profiles:
                name = fp.profile_name(self.profiles_dir, self.cfg["gripper_serial"], self.stamp)
                Path(self.profiles_dir).mkdir(parents=True, exist_ok=True)
                (Path(self.profiles_dir) / f"{name}.csv").write_text(text, encoding="utf-8")
                self.profile_file = name
                files["profile_name"] = name
        end = {"finished": datetime.now().isoformat(timespec="seconds"), "outcome": phase,
               "lines_complete": lines, "files": files, "profile": self.profile_file}
        fp.write_session(self.out_dir / "session.json", self._profile_info(end))
        self.files = files
        self.phase = phase
        where = (f"force_profiles/{self.profile_file}.csv" if self.profile_file else
                 f"{self.out_dir.name}/force_profile.csv")
        if not text:
            what = (f"No profile written: {an.STANDARD_LINE} was not measured at every speed. "
                    f"The grips are saved in {self.out_dir.name}.")
        else:
            est = [f"L{k}" for k in range(an.LINES) if f"L{k}" not in lines]
            what = (f"Profile saved as {where}" + (f", {' '.join(est)} estimated (not measured at every speed)" if est else "")
                    + (". Choose it in the test plan of the Static calibration tab." if self.profile_file else
                       " (simulation: not added to the profiles of the static calibration)."))
        self.prompt = {"kind": phase, "text": (
            f"All {done} grips recorded. {what}" if phase == "done" else
            f"Unexpected error: {self.error}. {what}" if phase == "error" else f"Stopped after {done} grips. {what}")}
        profiles = an.list_force_profiles(self.profiles_dir) if self.profiles_dir is not None else []
        self._event("pdone", files=files, profile=self.profile_file, outcome=phase, profiles=profiles)

    # ------------------------------------------------------------ finish ---

    def _safe_finish(self):
        """After an error: analyse and save what was recorded, and stay in the
        error phase, with what happened."""
        try:
            if self.out_dir and self.records:
                self._finish("error")
        except Exception as exc:
            traceback.print_exc()
            self.prompt = {"kind": "error", "text": (
                f"Unexpected error: {self.error}. The results could not be written ({type(exc).__name__}: "
                f"{exc}). The raw data is in {self.out_dir}: analyse it again with --rebuild.")}
        self.phase = "error"

    def _finish(self, phase):
        if self.mode == "profile":
            return self._finish_profile(phase)
        with self.lock:
            self.current = None
        self.grip_phase = None
        self.phase = "analysing"
        self.prompt = {"kind": "busy", "text": "Fitting the taxels and writing the report…"}
        try:
            self.gripper.move(0, an.OPEN_SPEED, an.FORCE_PARAM)
        except Exception:
            pass
        end = {"finished": datetime.now().isoformat(timespec="seconds"), "outcome": phase,
               "grips_done": sum(1 for r in self.records if not r.discarded)}
        self.files = write_outputs(self.out_dir, {**self._session_info(), **end}, self.records, self.results,
                                   self.force_of, {k: self.cfg[k] for k in an.DEFAULT_TIMING})
        self.fits = self.files.pop("_fits")
        end["k_check"] = self.files["summary"]["k_check"]
        end["summary"], end["files"] = self.files["summary"], session_files(self.files)
        self._write_session(end)
        self.phase = phase
        done = sum(1 for r in self.records if not r.discarded)
        saved = "What was recorded is analysed and saved; the calibration files are named _partial."
        self.prompt = {"kind": phase, "text": (
            f"All {done} grips recorded. Points extracted, taxels fitted, report and calibration files written."
            if phase == "done" else f"Unexpected error: {self.error}. {saved}" if phase == "error" else
            f"Stopped after {done} grips. {saved}")}
        self._event("results", fits=self.fits, files=self.files, outcome=phase)


CALIB_SUFFIX = {"gain": "_gain", "free": "_free_k"}   # calibration file name of each fit


def write_outputs(out_dir: Path, session: dict, records, results, force_of, timing) -> dict:
    """Fit, then write the calibration files and the report. Both fits are
    always written: the gain method (K fixed at 6 N) under the _gain names (recommended), Cmax
    and K free under the _free_k names. The report, fits.csv and the page
    show the K = 6 N fit. Returns the file list for the page, plus these fits
    under "_fits"."""
    from report import write_report
    an.mark_early_starts(records, results)
    res = [results[r.index] for r in records if r.index in results and not r.discarded]
    session = {**session, "sensor": an.clean_name(session.get("sensor")) or "TSF"}
    by_method = {m: an.fit_all(res, m) for m in an.FIT_METHODS}   # same outliers: both use the free fit
    # an awkward fit (outside the expected K and Cmax ranges) is not used: pad median, like too few points
    rejected = an.drop_implausible(*(by_method[m][0] for m in an.FIT_METHODS))
    fit_method = an.DEFAULT_FIT
    fits, outliers = by_method[fit_method]
    full, filled = an.complete_fits(fits)
    kc = an.k_check(fits)
    files = {}
    curves = {}
    spread = an.spread_coefs(res)      # None for a full-pad session
    sensor = session["sensor"]
    an.write_grips_csv(out_dir / "grips.csv", records, results)
    an.write_points_csv(out_dir / "points.csv", res, outliers)
    an.write_fits_csv(out_dir / "fits.csv", full)
    n_fit = sum(1 for pad in fits for f in pad if f)
    if all(all(f is not None for f in pad) for pad in full):
        # a stopped session did not run every position: its files are named
        # _partial so they are not taken for a full calibration
        partial = session.get("outcome") != "done"
        note = session.get("calibration_note") or (
            f"{'One-line' if session['socks'] == 'line' else 'Full-pad'} socks, "
            f"{session['started'][:10]}, gripper 2F-85 {session.get('gripper_serial') or ''}".rstrip())
        if partial:
            note = (f"PARTIAL: session stopped, {len(filled)} of {an.PADS * an.TAXELS} taxels "
                    f"use their pad's median parameters. {note}")
        for m in an.FIT_METHODS:
            m_full = full if m == fit_method else an.complete_fits(by_method[m][0])[0]
            suffix = ("_partial" if partial else "") + CALIB_SUFFIX[m]
            csv_name = f"tsf_calibration_{an.file_part(sensor)}{suffix}.csv"   # no / : * ? in a file name
            inc_name = f"tactile_calibration_{an.slug(sensor)}{suffix}.inc"
            curves[m] = an.force_curve(res, outliers, m_full)
            an.write_calibration_csv(out_dir / csv_name, sensor, m_full, curves[m], spread)
            an.write_inc(out_dir / inc_name, sensor, session["fingers"], m_full, note, curves[m], spread)
            key = "calibration" + ("_free" if m == "free" else "")
            files[key + "_csv"], files[key + "_inc"] = csv_name, inc_name
    data = an.report_data(session, res, full, filled, force_of, timing, outliers)
    data["rejected"] = rejected             # "pad/taxel": why its fit was not used
    data["k_check"] = kc                    # from the fitted taxels only, not the filled ones
    data["spread"] = spread                 # per pad and taxel: S_m2, S_m1, S_p1, S_p2, or None
    # grips whose force a force sensor measured (they do not use the profile)
    data["measured"] = sum(1 for r in records if not r.discarded and r.measured_force is not None)
    data["per_line"] = bool(getattr(force_of, "per_line", False))
    data["estimated_from"] = getattr(force_of, "estimated_from", None)   # one line measured, the others estimated
    write_report(out_dir / "report.html", data)
    files.update({"report": "report.html", "points": "points.csv", "fits": "fits.csv", "grips": "grips.csv",
                  "raw": "raw/", "session": "session.json"})
    files["summary"] = {"fitted": n_fit, "filled": [f"{p}/{t}" for p, t in filled],
                        "grips": sum(1 for r in res if r.ok), "recorded": len(res),
                        "flagged": sum(1 for r in res if r.flags),
                        "early": sum(1 for r in res if an.FLAG_EARLY in r.flags),
                        "outliers": len(outliers), "fit_method": fit_method, "k_check": kc,
                        "rejected": rejected,
                        "force_curve": curves, "spread": an.spread_summary(spread)}
    files["_fits"] = [[f and {k: v for k, v in f.items()} for f in pad] for pad in full]
    return files


def rebuild(out_dir: Path, force_of=None):
    """Analyse a session folder again from its raw files."""
    out_dir = Path(out_dir)
    session = json.loads((out_dir / "session.json").read_text(encoding="utf-8"))
    if force_of is None:
        force_of = an.ForceTable.from_session(session)
    elif hasattr(force_of, "to_session") and (force_of.rows, force_of.columns) != (
            (saved := an.ForceTable.from_session(session)).rows, saved.columns):
        # analysed with another table: record it, so the session says which forces its files use
        # (grips with a measured force keep it, whatever the table)
        session.update(force_of.to_session())
        session["grip_forces"] = force_of.positions_table([an.parse_position(p) for p in session["positions"]])
        (out_dir / "session.json").write_text(json.dumps(session, indent=2), encoding="utf-8")
    timing = session["timing"]
    records = an.read_grips_csv(out_dir / "grips.csv")
    results = {}
    for rec in records:
        # discarded grips too, as in the live run: a discarded grip whose counts
        # were not back still marks the next grip early; write_outputs leaves
        # the discarded ones out of the fit
        if rec.discarded and not (out_dir / "raw" / f"grip_{rec.index:03d}_tsf.csv").exists():
            continue
        an.load_raw(out_dir / "raw", rec)
        results[rec.index] = an.extract(rec, timing, force_of)
        rec.tsf_t, rec.tsf_c, rec.grip = [], [], []
    files = write_outputs(out_dir, session, records, results, force_of, timing)
    files.pop("_fits")
    session["fit_method"], session["k_check"] = an.DEFAULT_FIT, files["summary"]["k_check"]
    session["summary"], session["files"] = files["summary"], session_files(files)
    (out_dir / "session.json").write_text(json.dumps(session, indent=2), encoding="utf-8")
    return files


def session_files(files):
    """The file names of write_outputs, without the summary, as saved in
    session.json for the Results tab."""
    return {k: v for k, v in files.items() if k != "summary" and not k.startswith("_")}


def open_folder(path):
    import subprocess
    import sys
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        traceback.print_exc()
