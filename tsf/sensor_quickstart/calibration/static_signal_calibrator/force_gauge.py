"""
The load cell of the Force profile tab: a strain-gauge load cell between the
two line indenters, read by a Phidget bridge input (PhidgetBridge 1046, or a
VINT DAQ1500) through the Phidget22 library, and a simulated one for --sim.

The bridge gives a voltage ratio (V/V). The force is

    F = gain * (ratio - zero)

with the gain in N per V/V, set once on the tab (from the load cell's rated
output, or with a known mass) and saved in force_gauge.json, and the zero
taken with nothing pressing the load cell. During a profile grip the zero is
the ratio of the grip's own baseline, fingers open, so a slow drift of the
bridge does not reach the force.

Phidget22 is optional: only the Force profile tab needs it. Install it in the
quickstart's environment (pip install Phidget22) with the Phidget drivers
(phidgets.com).
"""

import collections
import json
import math
import random
import threading
from datetime import datetime
from pathlib import Path

G = 9.80665                 # m/s^2, for the known-mass calibration
RECENT_S = 2.0              # s of samples kept for the live force and the zero
LIVE_SPAN = 0.1             # s averaged for the live force
ZERO_SPAN = 0.5             # s averaged for Zero and the known-mass calibration
DATA_INTERVAL_MS = 8        # the fastest of the PhidgetBridge 1046; the channel's minimum if slower
BRIDGE_GAIN = 128           # +-7.8 mV/V: a load cell of 2 or 3 mV/V at full scale


class GaugeConfig:
    """Gain and zero of the load cell, saved in a JSON file (path None: kept
    in memory only, for the simulation and the tests)."""

    FIELDS = ("gain_N_per_VV", "zero_ratio", "calibrated", "method", "phidget_serial", "channel")

    def __init__(self, path=None, **values):
        self.path = Path(path) if path else None
        self.gain_N_per_VV = None
        self.zero_ratio = None
        self.calibrated = ""        # when the gain was set, ISO time
        self.method = ""            # how: "rated 500 N at 2 mV/V" or "mass 5 kg"
        self.phidget_serial = None
        self.channel = 0
        for k, v in values.items():
            if k in self.FIELDS:
                setattr(self, k, v)

    @classmethod
    def load(cls, path):
        path = Path(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        return cls(path, **(data if isinstance(data, dict) else {}))

    def save(self):
        if self.path:
            self.path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    def to_dict(self):
        return {k: getattr(self, k) for k in self.FIELDS}

    @property
    def ready(self):
        g = self.gain_N_per_VV
        return isinstance(g, (int, float)) and math.isfinite(g) and g != 0

    def set_rated(self, capacity_n, output_mv_v):
        """Gain from the load cell's data sheet: capacity (N) at rated output (mV/V)."""
        capacity_n, output_mv_v = float(capacity_n), float(output_mv_v)
        if not (capacity_n > 0 and output_mv_v > 0 and math.isfinite(capacity_n * output_mv_v)):
            raise ValueError("give the capacity in N and the rated output in mV/V, both above 0")
        self.gain_N_per_VV = capacity_n / (output_mv_v / 1000.0)
        self._stamp(f"rated {capacity_n:g} N at {output_mv_v:g} mV/V")

    def set_mass(self, mass_kg, ratio_loaded):
        """Gain from a known mass on the load cell, after a Zero without it."""
        mass_kg = float(mass_kg)
        if not (mass_kg > 0 and math.isfinite(mass_kg)):
            raise ValueError("give the mass in kg, above 0")
        if self.zero_ratio is None:
            raise ValueError("press Zero with nothing on the load cell first")
        d = float(ratio_loaded) - self.zero_ratio
        if abs(d) < 1e-7:
            raise ValueError("the load cell reads the same as at the zero: is the mass on it?")
        self.gain_N_per_VV = mass_kg * G / d
        self._stamp(f"mass {mass_kg:g} kg")

    def _stamp(self, method):
        self.calibrated = datetime.now().isoformat(timespec="seconds")
        self.method = method
        self.save()

    def force(self, ratio, zero=None):
        """Force (N) of a ratio, from `zero` (the grip's baseline) or the saved zero."""
        z = self.zero_ratio if zero is None else zero
        if not self.ready or z is None:
            return None
        return self.gain_N_per_VV * (ratio - z)


class _Samples:
    """The samples of the last RECENT_S, and the callback of each new one."""

    def __init__(self, clock):
        self.clock = clock
        self.recent = collections.deque()
        self.lock = threading.Lock()
        self.last_sample = None
        self.samples = 0
        self.error = None
        self._callback = None

    def on_sample(self, callback):
        self._callback = callback

    def _push(self, ratio):
        t = self.clock.now()
        with self.lock:
            self.recent.append((t, ratio))
            while self.recent and self.recent[0][0] < t - RECENT_S:
                self.recent.popleft()
            self.last_sample = t
            self.samples += 1
        if self._callback:
            self._callback(t, ratio)

    def mean_ratio(self, span):
        """Mean ratio over the last `span` s; None without a recent sample."""
        with self.lock:
            if not self.recent or self.recent[-1][0] < self.clock.now() - max(0.5, span):
                return None
            t_end = self.recent[-1][0]
            v = [r for t, r in self.recent if t > t_end - span] or [self.recent[-1][1]]
        return sum(v) / len(v)


class BridgeGauge(_Samples):
    """A load cell on a Phidget bridge input (Phidget22 VoltageRatioInput)."""

    def __init__(self, clock):
        super().__init__(clock)
        self.ch = None
        self.name = ""
        self.serial = None
        self.channel = 0
        self.attached = False

    def open(self, serial=None, channel=0, timeout_ms=5000):
        try:
            from Phidget22.Devices.VoltageRatioInput import VoltageRatioInput
        except Exception as exc:     # not installed, or its drivers are missing
            raise RuntimeError("the Phidget22 library is not available (pip install Phidget22 in the "
                               f"quickstart's environment, and install the Phidget drivers): {exc}") from exc
        ch = VoltageRatioInput()
        if serial:
            ch.setDeviceSerialNumber(int(serial))
        ch.setChannel(int(channel))
        ch.setOnVoltageRatioChangeHandler(lambda _ch, ratio: self._push(ratio))
        ch.setOnAttachHandler(lambda _ch: self._attached(_ch))
        ch.setOnDetachHandler(lambda _ch: self._detached())
        try:
            ch.openWaitForAttachment(timeout_ms)
        except Exception as exc:
            ch.close()
            where = f"serial {serial}, " if serial else ""
            raise RuntimeError(f"no Phidget bridge input found ({where}channel {channel}): {exc}") from exc
        self.ch, self.attached, self.channel = ch, True, int(channel)
        self.serial = ch.getDeviceSerialNumber()
        self.name = ch.getDeviceName()

    def _attached(self, ch):
        """At the open, and when the Phidget is plugged back in: Phidget22
        reopens the channel by itself, with its default settings, so they are
        set here each time."""
        try:
            from Phidget22.BridgeGain import BridgeGain
            ch.setBridgeGain(getattr(BridgeGain, f"BRIDGE_GAIN_{BRIDGE_GAIN}"))
            ch.setBridgeEnabled(True)
        except Exception:
            pass        # a channel without these settings: its defaults
        try:
            ch.setDataInterval(max(DATA_INTERVAL_MS, ch.getMinDataInterval()))
            ch.setVoltageRatioChangeTrigger(0)      # every sample, not only changes
        except Exception as exc:
            self.error = f"could not set the load cell's data rate: {exc}"
            return
        self.attached, self.error = True, None

    def _detached(self):
        self.attached = False
        self.error = "the Phidget was unplugged"

    def close(self):
        if self.ch:
            try:
                self.ch.close()
            except Exception:
                pass
            self.ch = None


class SimGauge(_Samples):
    """A load cell between the indenters of the simulated rig: no force while
    the jaws are open, the grip force of the profile (times `factor`) while
    they hold, with an overshoot at contact that relaxes, as a real grip does.
    Its gain is known: the simulated load cell starts calibrated."""

    RATE_HZ = 125.0
    GAIN = 50000.0          # N per V/V: 500 N at 10 mV/V
    ZERO = 0.0012

    def __init__(self, clock, rig, force_of, factor=1.0, seed=2):
        super().__init__(clock)
        self.rig = rig
        self.force_of = force_of
        self.factor = factor
        self.rnd = random.Random(seed)
        self.name = "Simulated load cell"
        self.serial = 0
        self.channel = 0
        self.attached = True
        self._stopped = threading.Event()

    def open(self, *a, **k):
        threading.Thread(target=self._run, daemon=True).start()

    def close(self):
        pass        # detect again reuses it

    def stop(self):
        self._stopped.set()

    def force_at(self, t):
        r = self.rig
        tc, tr = r.t_contact, r.t_release
        if tc is None or t < tc or (tr is not None and t >= tr):
            return 0.0
        G_ = self.force_of(r.speed, r.position) * self.factor
        x = t - tc
        return G_ * min(1.0, x / 0.05) * (1 + 0.25 * math.exp(-x / 0.4))

    def _run(self):
        period = 1.0 / self.RATE_HZ
        t_next = self.clock.now()
        while not self._stopped.is_set():
            now = self.clock.now()
            while t_next <= now:
                F = self.force_at(t_next) + self.rnd.gauss(0, 0.05)
                self._push(self.ZERO + F / self.GAIN)
                t_next += period
            self.clock.sleep(period)


def connect(clock, cfg: GaugeConfig, serial=None, channel=None):
    """Open the load cell. Returns (gauge, error): gauge None with the error."""
    g = BridgeGauge(clock)
    try:
        g.open(serial if serial is not None else cfg.phidget_serial,
               channel if channel is not None else (cfg.channel or 0))
        return g, None
    except Exception as exc:
        return None, f"{exc}"
