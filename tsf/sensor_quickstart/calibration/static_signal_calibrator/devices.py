"""
The two devices the calibrator drives -- the TSF and the 2F-85 -- and a
simulated pair for --sim.

TSF: reuses the quickstart's SensorMonitor to find, open and start the hub,
then reads the stream on its own thread and hands every static-tactile frame
(60 Hz, both pads) to a callback, timestamped on receipt.

Gripper: pyrobotiqgripper, slave ID 9, used from one thread only (the runner).

Clock: every time in the calibrator comes from one Clock, so the simulation can
run faster than real time in the tests. On hardware the scale is 1.
"""

import math
import random
import select
import sys
import threading
import time
from pathlib import Path

QUICKSTART = Path(__file__).resolve().parents[2]
if str(QUICKSTART) not in sys.path:
    sys.path.insert(0, str(QUICKSTART))

from analysis import PADS, TAXELS, loaded_taxels  # noqa: E402

GSTA_ACTIVATED = 3


class Clock:
    def __init__(self, scale=1.0):
        self.scale = float(scale)
        self._t0 = time.monotonic()

    def now(self):
        return (time.monotonic() - self._t0) * self.scale

    def sleep(self, seconds):
        if seconds > 0:
            time.sleep(seconds / self.scale)


# ------------------------------------------------------------------ TSF ---

class TsfStream:
    """The tactile sensor: connection, device info, and the frame thread."""

    def __init__(self, clock):
        self.clock = clock
        self.monitor = None
        self.port = None
        self.firmware = ""
        self.sensor = ""            # hub serial, e.g. TH1XXXXX
        self.fingers = ["", ""]     # finger labels
        self.error = None
        self.last_frame = None
        self.frames = 0
        self._callback = None
        self._thread = None

    def open(self, port=None):
        from quick_connect import SensorMonitor
        from protocol import read_devices_info, supports_devices_info
        from device_info import label

        m = SensorMonitor()
        port = port or m.find_sensor()
        if not port:
            raise RuntimeError("no TSF hub found (USB VID:PID 16D0:14CC or 04B4:F232)")
        if not m.connect(port):
            raise RuntimeError(f"could not open {port}")
        self.monitor, self.port, self.firmware = m, port, m.firmware_version.strip()
        rows = read_devices_info(m.serial_port) if supports_devices_info(self.firmware) else None
        m.parser.buffer.clear()
        if rows:
            hub, f0, f1 = (rows + [None, None, None])[:3]
            self.fingers = [label(f) if f else "" for f in (f0, f1)]
            self.sensor = label(hub) if hub and hub.serial_number else ""
        m.start_autosend(1)
        found = m.detect_connected_fingers(0.5)
        if len(found) < PADS:
            raise RuntimeError(f"only finger(s) {found} stream data: check the finger cables")
        m.running = True
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def on_frame(self, callback):
        self._callback = callback

    def _read(self):
        """Like SensorMonitor.read_serial_data, but only static-tactile updates.

        The hub sends packets at 1 kHz; the taxels change at 60 Hz. A frame is
        kept when either pad's taxels changed since the previous one.
        """
        m = self.monitor
        last = None
        try:
            while m.running:
                waiting = m.serial_port.in_waiting
                if not waiting:
                    try:
                        select.select([m.serial_port.fd], [], [], 0.002)
                    except (AttributeError, ValueError, OSError):
                        time.sleep(0.001)
                    continue
                for packet in m.parser.feed_bytes(m.serial_port.read(waiting)):
                    m.parser.parse_sensor_packet(packet)
                    fingers = m.parser.sensor_data.fingers
                    values = list(fingers[0].static_tactile) + list(fingers[1].static_tactile)
                    for f in fingers:
                        f.new_data_available = False
                    if values != last:
                        last = values
                        t = self.clock.now()
                        self.last_frame = t
                        self.frames += 1
                        if self._callback:
                            self._callback(t, values)
        except Exception as exc:  # unplugged: reported, the runner pauses
            self.error = f"{type(exc).__name__}: {exc}"

    def set_position(self, position):
        pass  # the real socks are placed by hand

    def close(self):
        if self.monitor:
            self.monitor.running = False
            try:
                self.monitor.stop_autosend()
                self.monitor.serial_port.close()
            except Exception:
                pass
            self.monitor = None


# -------------------------------------------------------------- gripper ---

class GripperLink:
    """2F-85 through pyrobotiqgripper. Not thread safe: the runner owns it."""

    def __init__(self, clock):
        self.clock = clock
        self.port = None
        self.gripper = None
        self.serial = ""            # e.g. C-XXXXX
        self.status = {}
        self.error = None

    def open(self, port=None, skip_ports=()):
        from gripper_control import open_gripper, read_serial_number
        self.gripper, self.port = open_gripper(port, skip_ports)
        self.serial = read_serial_number(self.gripper)

    def activate(self):
        self.gripper.activate()
        self.poll()

    def move(self, position, speed, force):
        self.gripper.move(int(position), int(speed), int(force), wait=False, readStatus=False, start=True)

    def poll(self):
        self.gripper.readStatus(raiseOnFault=False)
        raw = self.gripper.status(refreshStatus=False)
        self.status = {k: int(raw[k]) for k in ("gSTA", "gPO", "gPR", "gOBJ", "gFLT", "gCU")}
        return self.status

    @property
    def activated(self):
        return self.status.get("gSTA") == GSTA_ACTIVATED and not self.status.get("gFLT")

    def close(self):
        try:
            self.gripper.disconnect()
        except Exception:
            pass


# ----------------------------------------------------------- simulation ---

def _response(p, F):
    return 0.0 if F <= 0 else p["Cmax"] * F / (F + p["K"])


class SimRig:
    """A 2F-85 closing on calibration socks over a TSF, in one model.

    Close at rSP s: the fingers travel at a speed rising with s, stop on the
    socks at gPO ~205 and report gOBJ 2; the grip force is the force table's.
    The loaded taxels rise to the formula's count in ~0.1 s and creep; on
    opening they decay with a per-taxel time constant. Neighbouring rows get
    some cross talk.
    """

    RATE_HZ = 60.0
    CONTACT_GPO = 205

    def __init__(self, clock, force_of, seed=1):
        self.clock = clock
        self.force_of = force_of
        rnd = random.Random(seed)
        self.rnd = rnd
        corner = lambda t: t in (0, 3, 24, 27)
        edge = lambda t: t >> 2 in (0, 6) or t & 3 in (0, 3)
        self.params = [[{
            "Cmax": (950 + 380 * rnd.random()) * (.82 if corner(t) else .95 if edge(t) else 1.1),
            "K": 5.5 + 7 * rnd.random(), "tau": .38 + .45 * rnd.random(),
            "base": 2500 + 900 * rnd.random()} for t in range(TAXELS)] for _ in range(PADS)]
        self.position = 0
        # gripper state
        self.gpo = 3.0
        self.target = 3.0
        self.speed = 0
        self.gobj = 3
        self.gsta = 0
        self.t_last = clock.now()
        self.t_contact = None
        self.t_release = None
        self.level_at_release = None
        self.final = None
        self.status = {}
        self.port = "simulated"
        self.serial = "C-SIM01"
        self.error = None
        # tsf side
        self.sensor = "TSF140-SIM01"
        self.fingers = ["TSF140-SIM01-0", "TSF140-SIM01-1"]
        self.firmware = "sim"
        self.last_frame = None
        self.frames = 0
        self._callback = None
        self._lock = threading.Lock()
        self._stopped = threading.Event()

    # TSF interface
    def open(self, *a, **k):
        threading.Thread(target=self._stream, daemon=True).start()

    def on_frame(self, cb):
        self._callback = cb

    def set_position(self, position):
        self.position = position

    def close(self):
        pass  # Detect closes then reuses the same rig: keep streaming

    def stop(self):
        """End the stream thread for good (tests: one rig per test)."""
        self._stopped.set()

    def _stream(self):
        period = 1.0 / self.RATE_HZ
        t_next = self.clock.now()
        while not self._stopped.is_set():
            now = self.clock.now()
            while t_next <= now:
                frame = self._frame(t_next)
                self.last_frame = t_next
                self.frames += 1
                if self._callback:
                    self._callback(t_next, frame)
                t_next += period
            self.clock.sleep(period)

    def _levels(self, t):
        """Count above baseline of each of the 56 taxels at time t."""
        with self._lock:
            tc, tr, final, lvl_r = self.t_contact, self.t_release, self.final, self.level_at_release
        out = [0.0] * (PADS * TAXELS)
        if final is None or tc is None or t < tc:
            return out
        for i in range(PADS * TAXELS):
            if final[i] == 0:
                continue
            if tr is None or t < tr:
                x = t - tc
                out[i] = final[i] * (1 - math.exp(-x / .09)) * (1 + .008 * x)
            else:
                tau = self.params[i // TAXELS][i % TAXELS]["tau"]
                out[i] = lvl_r[i] * math.exp(-(t - tr) / tau)
        return out

    def _frame(self, t):
        lv = self._levels(t)
        return [int(round(self.params[i // TAXELS][i % TAXELS]["base"] + lv[i] + self.rnd.gauss(0, 2.5)))
                for i in range(PADS * TAXELS)]

    # gripper interface
    def activate(self):
        self.clock.sleep(2.0)
        self.gsta = 3
        self.gpo = self.target = 3.0
        self.gobj = 3
        self.poll()

    def move(self, position, speed, force):
        self._advance()
        with self._lock:
            if position > self.gpo:      # closing
                self.t_release = None
                self.t_contact = None
                self.final = None
            elif self.t_contact is not None and self.t_release is None:
                t = self.clock.now()
                self.level_at_release = self._levels_unlocked(t)
                self.t_release = t
        self.target = float(position)
        self.speed = int(speed)
        self.gobj = 0

    def _levels_unlocked(self, t):
        x = t - self.t_contact
        return [f * (1 - math.exp(-x / .09)) * (1 + .008 * x) for f in self.final]

    def _advance(self):
        now = self.clock.now()
        dt = now - self.t_last
        self.t_last = now
        if self.gobj != 0:
            return
        v = (22 + 130 * self.speed / 255) * 2.7          # counts/s
        closing = self.target > self.gpo
        step = v * dt
        if closing and self.gpo + step >= self.CONTACT_GPO and self.target >= self.CONTACT_GPO:
            self.gpo = self.CONTACT_GPO + self.speed / 255 * 8
            self.gobj = 2
            G = self.force_of(self.speed, self.position)
            loaded = loaded_taxels(self.position)
            F = G / len(loaded)
            final = [0.0] * (PADS * TAXELS)
            for pad in range(PADS):
                for t in range(TAXELS):
                    rows_away = min(abs((t >> 2) - (lt >> 2)) for lt in loaded)
                    k = 1.0 if t in loaded else .07 if rows_away == 1 else .015 if rows_away == 2 else 0
                    final[pad * TAXELS + t] = k * _response(self.params[pad][t], F) * (1 + self.rnd.gauss(0, .02))
            with self._lock:
                self.final = final
                self.t_contact = now
        elif abs(self.target - self.gpo) <= step:
            self.gpo = self.target
            self.gobj = 3
        else:
            self.gpo += step if closing else -step

    def poll(self):
        self._advance()
        self.status = {"gSTA": self.gsta, "gPO": int(round(self.gpo)), "gPR": int(self.target),
                       "gOBJ": self.gobj, "gFLT": 0, "gCU": 30 if self.gobj == 2 else 5}
        return self.status

    @property
    def activated(self):
        return self.gsta == 3


def connect(clock, tsf_port=None, gripper_port=None):
    """Open both devices. Returns (tsf, gripper); either may be None with its
    error in the second slot of its tuple in `errors`."""
    tsf, gripper, errors = None, None, {}
    try:
        t = TsfStream(clock)
        t.open(tsf_port)
        tsf = t
    except Exception as exc:
        errors["tsf"] = f"{exc}"
    try:
        g = GripperLink(clock)
        g.open(gripper_port, skip_ports=[tsf.port] if tsf else [])
        g.poll()
        gripper = g
    except Exception as exc:
        errors["gripper"] = f"{exc}"
    return tsf, gripper, errors
