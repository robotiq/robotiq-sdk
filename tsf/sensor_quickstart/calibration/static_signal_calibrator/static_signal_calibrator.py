#!/usr/bin/env python3
"""
TSF static signal calibrator.

Drives a 2F-85 closing on calibration socks over a TSF, records every grip,
extracts the count-to-force points, fits each taxel, and writes the report and
the calibration files (a per-taxel table as CSV, and the same table as a C++
initialiser). The operator follows it in
a web page, like the TSF web viewer.

    python static_signal_calibrator.py                 find the TSF and the gripper, open the page
    python static_signal_calibrator.py --sim           simulated TSF and gripper, nothing plugged in
    python static_signal_calibrator.py --rebuild DIR   analyse a session folder again from its raw files

Windows and Linux. Needs the quickstart's requirements (pyserial, websockets,
pyrobotiqgripper, which brings numpy and pymodbus). The Force profile tab
also needs Phidget22 and the Phidget drivers, for the load cell.
"""

import argparse
import asyncio
import json
import os
import signal
import sys
import threading
import traceback
import webbrowser
from functools import partial
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
QUICKSTART = HERE.parents[1]
for p in (HERE, QUICKSTART):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import analysis as an  # noqa: E402

BROADCAST_HZ = 10
DEFAULT_PORT = 8090
DEFAULT_OUT = HERE / "data"
GAUGE_CONFIG = HERE / "force_gauge.json"    # gain and zero of the load cell (not tracked by git)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="TSF static signal calibrator")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT,
                    help=f"HTTP port of the page (default {DEFAULT_PORT}; the websocket uses the next one)")
    ap.add_argument("--tsf-port", help="serial port of the TSF hub (default: found by USB VID:PID)")
    ap.add_argument("--gripper-port", help="serial port of the gripper (default: the USB adapter that answers)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="folder the sessions are saved in")
    ap.add_argument("--force-profile",
                    help="force profile selected at start: a name from force_profiles/ or a CSV path "
                         f"(rSP,force_N; default {an.DEFAULT_PROFILE}). The test plan of the page can choose another one. "
                         "With --rebuild: replaces the force table saved in the session")
    ap.add_argument("--profiles", type=Path, default=an.PROFILE_DIR,
                    help="folder of the force profiles listed in the test plan of the page")
    ap.add_argument("--gauge-serial", type=int,
                    help="serial number of the Phidget of the load cell (default: the one saved, else any)")
    ap.add_argument("--gauge-channel", type=int, help="bridge channel of the load cell (default: the one saved, else 0)")
    ap.add_argument("--gauge-config", type=Path, default=GAUGE_CONFIG,
                    help="file the load cell's gain and zero are saved in")
    ap.add_argument("--no-gauge", action="store_true", help="do not look for the load cell")
    ap.add_argument("--sim", action="store_true", help="simulated TSF, gripper and load cell")
    ap.add_argument("--sim-speed", type=float, default=1.0,
                    help="with --sim: how much faster than real time the simulation runs")
    ap.add_argument("--no-browser", action="store_true", help="do not open the page")
    ap.add_argument("--rebuild", type=Path, metavar="DIR",
                    help="analyse a session folder again from its raw files, then exit")
    return ap.parse_args(argv)


# ------------------------------------------------------------------ web ---

class Server:
    def __init__(self, runner, port, out_root):
        self.runner = runner
        self.port = port
        self.out_root = Path(out_root)
        self.clients = {}

    def hello(self):
        r = self.runner
        with r.lock:
            events = list(r.events)
        return {"type": "hello", "state": r.snapshot(), "events": events, "event_seq": len(events),
                "force_table": [[s, r.force_of(s)] for s in an.SPEEDS],
                "force_columns": list(getattr(r.force_table, "columns", [])), "timing": an.DEFAULT_TIMING,
                "profiles": an.list_force_profiles(r.profiles_dir) if r.profiles_dir else [],
                "profile": getattr(r.force_table, "name", None), "default_profile": an.DEFAULT_PROFILE}

    async def handler(self, ws):
        client = {"seq": 0, "grip": -2, "n": 0, "trace": -2, "tn": 0}
        self.clients[ws] = client
        try:
            msg = self.hello()
            client["seq"] = msg["event_seq"]
            await ws.send(an.to_json(msg))
            async for raw in ws:
                try:
                    m = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(m, dict):     # a JSON list or number: ignored, the client stays
                    continue
                cmd = m.pop("cmd", None)
                if cmd == "open_folder" and m.get("name"):
                    # a saved session of the Results tab: only a folder inside the data folder
                    path = data_path(self.out_root, str(m["name"]))
                    m = {"path": path} if path.is_dir() else {}
                if cmd in ("activate", "detect", "start", "move", "serials", "continue", "pause", "resume",
                           "redo_last", "redo_line", "stop", "open_folder", "start_profile", "gauge_zero",
                           "gauge_rated", "gauge_mass", "gauge_detect"):
                    self.runner.command(cmd, **m)
        except Exception:
            pass
        finally:
            self.clients.pop(ws, None)

    async def broadcast(self):
        r = self.runner
        while True:
            await asyncio.sleep(1.0 / BROADCAST_HZ)
            if not self.clients:
                continue
            try:
                state = r.snapshot()
                now = r.latest(1.0 / BROADCAST_HZ)
                now = [round(v, 1) for v in now] if now else None
                with r.lock:
                    events = list(r.events)
                for ws, c in list(self.clients.items()):
                    grip, n, frames, pos = r.live_since(c["grip"], c["n"])
                    reset = grip != c["grip"]
                    c["grip"], c["n"] = grip, n + len(frames)
                    tid, tn, trace = r.trace_since(c["trace"], c["tn"])
                    treset = tid != c["trace"]
                    c["trace"], c["tn"] = tid, tn + len(trace)
                    msg = {"type": "tick", "state": state, "events": events[c["seq"]:], "now": now,
                           "live": {"grip": grip, "reset": reset,
                                    "t": [round(f[0], 3) for f in frames], "c": [f[1] for f in frames],
                                    "pos": [[round(p[0], 3), p[1]] for p in (pos if reset else pos[-40:])]},
                           "trace": {"id": tid, "reset": treset, "p": trace}}
                    c["seq"] = len(events)
                    try:
                        await ws.send(an.to_json(msg))
                    except Exception:
                        self.clients.pop(ws, None)
            except Exception:
                traceback.print_exc()

    async def run(self, open_browser):
        import websockets
        from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
        import socketserver

        root = HERE / "web"
        out_root = self.out_root

        class Handler(SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def end_headers(self):
                self.send_header("Cache-Control", "no-cache")
                super().end_headers()

            def do_GET(self):
                if self.path.split("?", 1)[0] == "/api/sessions":
                    body = json.dumps(list_sessions(out_root), default=_json_default).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                super().do_GET()

            def translate_path(self, path):
                # /data/<session>/... serves the saved sessions (reports), the rest the page
                clean = path.split("?", 1)[0].split("#", 1)[0]
                if clean.startswith("/data/"):
                    # the page encodes the session name (encodeURIComponent): decode it
                    return str(data_path(out_root, unquote(clean[len("/data/"):])))
                return super().translate_path(path)

        class HTTPServer(ThreadingHTTPServer):
            def server_bind(self):
                socketserver.TCPServer.server_bind(self)   # no slow reverse DNS lookup
                self.server_name, self.server_port = self.server_address[:2]

        httpd = HTTPServer(("127.0.0.1", self.port), partial(Handler, directory=str(root)))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        # only the calibrator's own page may connect: another page open in the
        # browser could otherwise send commands that move the gripper
        origins = [f"http://localhost:{self.port}", f"http://127.0.0.1:{self.port}"]
        async with websockets.serve(self.handler, "127.0.0.1", self.port + 1, origins=origins):
            url = f"http://localhost:{self.port}"
            print(f"TSF static signal calibrator: {url}  (Ctrl+C to stop)")
            if open_browser:
                webbrowser.open(url)
            await self.broadcast()


def data_path(out_root, rel: str) -> Path:
    """The file a /data/<rel> request serves, inside out_root. A path that
    leaves out_root (.., or on Windows ..\\ and C:) maps to a file that does
    not exist, so the request gets a 404."""
    root = Path(out_root).resolve()
    target = root.joinpath(*[p for p in rel.split("/") if p not in ("", ".", "..")]).resolve()
    return target if target.is_relative_to(root) else root / "__outside__"


def list_sessions(out_root):
    """The saved sessions of the data folder, newest first, for the Data tab:
    folder name, a few session.json fields and the files the tab reads."""
    out = []
    root = Path(out_root)
    if not root.is_dir():
        return out
    for d in root.iterdir():
        points = d / "points.csv"
        if not d.is_dir() or not points.is_file():
            continue
        try:
            s = json.loads((d / "session.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            s = {}
        # both fits are written: _gain (named _K6 in older sessions) and
        # _free_k; the tab shows the gain one (the oldest sessions have a
        # single file without suffix)
        calib = sorted(d.glob("tsf_calibration_*_gain.csv")) or sorted(d.glob("tsf_calibration_*_K6.csv")) or sorted(
            p for p in d.glob("tsf_calibration_*.csv") if not p.stem.endswith("_free_k"))
        calib_free = sorted(d.glob("tsf_calibration_*_free_k.csv"))
        out.append({
            "name": d.name,
            "sensor": str(s.get("sensor", "")).strip("\x00"),
            "hub_serial": s.get("hub_serial", ""), "gripper_serial": s.get("gripper_serial", ""),
            "fingers": s.get("fingers", ["", ""]),
            "started": s.get("started", ""),
            "socks": s.get("socks", ""),
            "repeats": s.get("repeats"),
            "grips": s.get("grips_done"),
            "outcome": s.get("outcome", ""),
            "calibration": calib[0].name if calib else None,
            "calibration_free": calib_free[0].name if calib_free else None,
            "fits": "fits.csv" if (d / "fits.csv").is_file() else None,
            "fit_method": an.OLD_FIT_NAMES.get(s.get("fit_method"), s.get("fit_method")),
            "k_check": s.get("k_check"),
            "report": "report.html" if (d / "report.html").is_file() else None,
            "summary": s.get("summary"),
            "files": s.get("files") or guess_files(d),
            "mtime": points.stat().st_mtime,
        })
    out.sort(key=lambda x: (x["started"] or "", x["mtime"]), reverse=True)
    return out


def guess_files(d: Path):
    """The output files of a session saved before session.json listed them,
    under the keys write_outputs gives them."""
    files = {}
    for key, patterns in (("calibration_csv", ("tsf_calibration_*_gain.csv", "tsf_calibration_*_K6.csv")),
                          ("calibration_inc", ("tactile_calibration_*_gain.inc", "tactile_calibration_*_K6.inc")),
                          ("calibration_free_csv", ("tsf_calibration_*_free_k.csv",)),
                          ("calibration_free_inc", ("tactile_calibration_*_free_k.inc",))):
        found = [f for pattern in patterns for f in sorted(d.glob(pattern))]
        if found:
            files[key] = found[0].name
    for key, name in (("report", "report.html"), ("points", "points.csv"), ("fits", "fits.csv"),
                      ("grips", "grips.csv"), ("raw", "raw/"), ("session", "session.json")):
        if (d / name.rstrip("/")).exists():
            files[key] = name
    return files


def _json_default(o):
    if isinstance(o, Path):
        return str(o)
    if isinstance(o, float):
        return None
    return str(o)


# ----------------------------------------------------------------- main ---

def main(argv=None):
    args = parse_args(argv)
    def profile(name):
        fp = Path(name)
        return an.ForceTable.load(fp) if fp.suffix.lower() == ".csv" else an.load_force_profile(name, args.profiles)

    if args.rebuild:
        from runner import rebuild
        # the session's own force table, unless a profile is given
        files = rebuild(args.rebuild, profile(args.force_profile) if args.force_profile else None)
        print(f"Rebuilt {args.rebuild}: {files['summary']['fitted']} taxels fitted from "
              f"{files['summary']['grips']} grips. Report: {Path(args.rebuild) / files['report']}")
        return 0

    force_table = profile(args.force_profile or an.DEFAULT_PROFILE)
    from devices import Clock, SimRig, connect
    from runner import Runner
    import force_gauge

    gauge, gauge_error, gauge_connect = None, None, None
    if args.sim:
        clock = Clock(args.sim_speed)
        rig = SimRig(clock, force_table)
        rig.open()
        tsf, gripper, errors = rig, rig, {}
        reconnect = lambda _args: (rig, rig, {})
        # a simulated load cell, calibrated, its settings kept in memory only
        gauge_cfg = force_gauge.GaugeConfig(None, gain_N_per_VV=force_gauge.SimGauge.GAIN,
                                            zero_ratio=force_gauge.SimGauge.ZERO, calibrated="simulated",
                                            method="simulated load cell")
        gauge = force_gauge.SimGauge(clock, rig, force_table)
        gauge.open()
        gauge_connect = lambda _args: (gauge, None)
    else:
        clock = Clock(1.0)
        print("Looking for the TSF and the gripper...")
        tsf, gripper, errors = connect(clock, args.tsf_port, args.gripper_port)
        for name, err in errors.items():
            print(f"  {name}: {err}")

        def reconnect(cmd_args):
            print("Detecting the devices again...")
            return connect(clock, cmd_args.get("tsf_port") or args.tsf_port,
                           cmd_args.get("gripper_port") or args.gripper_port)

        gauge_cfg = force_gauge.GaugeConfig.load(args.gauge_config)

        def gauge_connect(cmd_args):
            def num(v):
                try:
                    return int(v) if v not in (None, "") else None
                except (TypeError, ValueError):
                    return None
            serial = num(cmd_args.get("serial"))
            channel = num(cmd_args.get("channel"))
            g, err = force_gauge.connect(clock, gauge_cfg, serial if serial is not None else args.gauge_serial,
                                         channel if channel is not None else args.gauge_channel)
            if g:       # remembered for the next start
                gauge_cfg.phidget_serial, gauge_cfg.channel = g.serial, g.channel
                gauge_cfg.save()
            return g, err

        if args.no_gauge:
            gauge_error = "not looked for (--no-gauge)"
        else:
            print("Looking for the load cell (Phidget)...")
            gauge, gauge_error = gauge_connect({})
            if gauge_error:
                print(f"  load cell: {gauge_error}")

    # a simulated profile is not added to force_profiles/, unless another profiles folder is given
    runner = Runner(clock, tsf, gripper, force_table, args.out, errors, reconnect, profiles_dir=args.profiles,
                    gauge=gauge, gauge_cfg=gauge_cfg, gauge_connect=gauge_connect, gauge_error=gauge_error,
                    write_profiles=not args.sim or args.profiles != an.PROFILE_DIR)
    threading.Thread(target=runner.run, daemon=True).start()
    signal.signal(signal.SIGINT, lambda *_: os._exit(0))
    asyncio.run(Server(runner, args.port, args.out).run(not args.no_browser))


if __name__ == "__main__":
    sys.exit(main())
