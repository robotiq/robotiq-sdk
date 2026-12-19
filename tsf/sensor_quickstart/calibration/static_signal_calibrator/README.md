# TSF static signal calibrator

> [!WARNING]
> This program is a prototype, provided to help you experiment with TSF
> calibration. It can change at any time without prior notice.

Runs the static force calibration of a TSF on a 2F-85
([calibration.md](../calibration.md), sections 2.3 to 2.8), line by line with
the line indenter (recommended) or on the whole pad with the full-pad socks.
It drives the gripper, records the TSF and the gripper during every grip,
extracts the count-to-force points, fits each taxel, and writes a report and
the calibration files: a per-taxel table as CSV, and the same table as a C++
initialiser. The operator follows it in
a web page, like the TSF web viewer.

## Run it

Run the launcher. On the first run it sets up the quickstart's Python
environment (`sensor_quickstart/.venvSimpleCheck`) with the quickstart's
requirements and the calibrator's own ([requirements_calibrator.txt](requirements_calibrator.txt)),
which needs the internet; Python 3.10 or newer must be installed
(`run_web_viewer.bat` can install it on Windows):

| Windows | Linux |
| --- | --- |
| `run_static_signal_calibrator.bat` | `./run_static_signal_calibrator.sh` |

The page opens at <http://localhost:8090>. With nothing plugged in,
`run_static_signal_calibrator.bat --sim` runs on a simulated TSF and gripper
(`--sim-speed 20` runs it 20 times faster).

The page has three tabs:

1. **Force profile**: measures the [force profile](#force-profile) of your
   gripper with a load cell, line by line like the calibration
   (`http://localhost:8090/#profile`).
2. **Static calibration**: the TSF and the gripper are detected (gripper
   slave ID 9). Activate the gripper with its jaws empty: an activation with
   the socks or an object in the jaws calibrates the travel on them. The
   serials of the hub, the two fingers and the gripper are read from the
   devices; type the ones they do not report, or over a wrong one. The sensor
   name is `<hub>_<finger0>_<finger1>`, with `unknown` for a serial not known,
   unless you type another one. Choose the line indenter (7 lines) or the
   full-pad socks (1 position) and the [force profile](#force-profile) of your
   gripper, press **Start collection**. Then place the indenter where the page
   shows, press **Start**. Each position runs the sweep rSP 0, 25, …, 250 at
   rFR 1, repeated 10 times by default. Pause or redo the last grip between
   grips, redo the last line between lines. **Stop and save** ends the session
   at once, even during a grip: the gripper opens and what was recorded is
   analysed. If the gripper loses its activation during a line, the page asks
   you to take the socks off, activate, put them back, and offers to redo the
   line.
3. **Calibration viewer**: any session saved in the `data` folder, the one that just
   ended selected. Its fits, report and files; every count-vs-force point
   (left-out points marked) with the fitted curves; click a taxel on the pad
   maps to see its points, its fitted formula and its parameters. The **Live**
   panel shows the TSF now, raw and calibrated side by side, with the
   session's gain or free-K file ([calibration.md](../calibration.md),
   section 2.12), the load spread removed or kept: press **Zero** with
   nothing touching the pads, then press a taxel or a line. A dial above each
   pair of pads shows the balance of the two fingers' total counts. The taxels
   show their count, or their balance: each one compared with the taxel facing
   it on the other finger (columns are mirrored: T0 faces T3). Each finger is
   matched to its calibration by serial number, so fingers swapped on the hub
   since the session still get their own. The **Gripper**
   panel activates the gripper and moves it to a position at the speed and force set, or opens and closes it, to press
   an object on the pads; it works only between sessions. Opening the page at
   `http://localhost:8090/#results` shows this tab directly.

## Each grip

The **?** next to *Count vs force points* on the Static calibration tab shows
these steps on one recorded grip, with its force and count against time.

| Step | Time |
| --- | --- |
| Baseline, fingers open | 0.5 s before the close command |
| Close at rSP, rFR 1, full stroke | until the gripper reports the object (gOBJ = 2) |
| Hold, count = median of the last 0.5 s | 5 s after contact |
| Full open (rSP 255), recorded as the unload | at least 2 s, then until every loaded taxel is back within 30 counts of its baseline and falling less than 15 counts/s; time out 5 s |

Force per taxel = grip force ÷ loaded taxels (4 per line, 28 for the full
pad). The grip force comes from the force profile chosen on the Static calibration tab,
at the grip's speed and on the line pressed: the force changes with the line
([calibration.md](../calibration.md), section 2.3).

## Force profile

> [!WARNING]
> The calibrator does not measure the grip force: the force of every point
> comes from the force profile, the grip force of the 2F-85 at each speed
> rSP, on each line. If your gripper grips harder or softer than its profile,
> every fitted curve is off by that ratio. Measure the profile of your
> gripper if you can.

The profiles are the CSV files of [force_profiles/](force_profiles/), listed
on the Static calibration tab:

| File | |
| --- | --- |
| [2F-85_default.csv](force_profiles/2F-85_default.csv) | The default: measured at Robotiq on one 2F-85 with TSF85 fingers, on every line. Use it when your gripper has no profile of its own |
| `2F-85_<serial>.csv` | Your gripper's profile, made from the template |
| [_template.csv](force_profiles/_template.csv) | The template to copy. Not listed: a file whose name starts with `_` is not a profile |

The grip force changes with the line the indenter presses: lowest on L0, at
the top of the finger, highest on L6 ([calibration.md](../calibration.md),
section 2.3). A profile therefore gives the force of L3, the standard line,
at least, and of every line at best.

To make the profile of your gripper, use the **Force profile** tab (see
[Measure the force profile](#measure-the-force-profile)), or by hand:

1. Measure its grip force with a load cell between the two line
   indenters, TSF fitted, on L3 at least, on each line L0 to L6 at best, at
   rFR 1 and rSP 0, 25, …, 250, closing from fully open as in the
   calibration. Read the force between 4.5 s and 5 s after contact, like the
   count. Grip a few times per speed and keep the median.
2. Copy [_template.csv](force_profiles/_template.csv) to
   `force_profiles/2F-85_<serial>.csv`. Write your forces in the `L3`
   column and in the column of every other line you measured; leave the
   others empty. Replace the `<…>` of the `#` lines, the description shown on
   the Static calibration tab. A spreadsheet can edit it: save it as CSV.
3. Reload the page and choose the profile on the Static calibration tab.

How the calibrator reads a profile:

- With `L3` only, it estimates the other lines with the pattern measured on
  two grippers (calibration.md 2.3 shows one; the other gave the same trend): above the low-speed floor $F_{3,min}$ (the lowest force of the
  column), $F(L) = F_{3,min} + (F_3 - F_{3,min})\,(1 + 0.068\,(L - 3))$. The Static calibration tab
  marks them "est.".
- With several lines, a line without its own column gets the force
  interpolated between the nearest measured lines, as does a position
  between two lines.
- The force between two speeds is interpolated linearly. A `full` column
  gives the force of the full-pad socks; without it, a full-pad session uses
  the mean of the lines.
- An older profile with the single column `force_N` gives the same force on
  every line: the Static calibration tab and the report warn when a line session uses it.

The profile used is saved in `session.json` (`force_profile`,
`force_table`, `force_columns`, and `grip_forces`: the force of each position
at each speed). Rebuilding a session (`--rebuild`) uses that saved table,
unless `--force-profile <name or CSV path>` gives another one, for example to
correct a session recorded with the wrong profile. `--force-profile` also sets
the profile selected when the page opens.

A grip whose force a force sensor measured (column `measured_force_N` of
`grips.csv`) uses that force instead of the profile, also when rebuilt. The
calibrator does not measure it itself: it comes from sessions imported from a
load-cell test.

## Measure the force profile

The Force profile tab runs step 1 above and writes step 2's file. It needs a
strain-gauge load cell between the two line indenters, read by a Phidget
bridge input (PhidgetBridge 1046 or VINT DAQ1500), and the
[Phidget drivers](https://www.phidgets.com/docs/Operating_System_Support).
The launcher installs the Phidget22 library.

1. **Load cell**: the calibrator finds the Phidget at start (`--gauge-serial`,
   `--gauge-channel` to choose one). Set its gain once: from the data sheet
   (capacity in N, rated output in mV/V), or better with a known mass: press
   **Zero** with nothing on it, lay the mass on it, press **Calibrate**. The
   gain is saved in `force_gauge.json`, next to the calibrator.
2. **Plan**: the gripper serial names the profile. Each line runs the sweep
   rSP 0, 25, …, 250 at rFR 1, 5 times by default. The TSF is not needed.
3. **Run**: place the indenters on the line the page shows, the load cell
   between them, press **Start**. While the run waits for you, or is paused,
   the **Gripper** panel of the tab moves the gripper (position, speed, force,
   steps of 1 and 10) to hold the load cell while you adjust it; the run opens
   the gripper fully before its next grip. Pause, redo and stop work as in the
   collection. Each grip reads the median force 4.5 to 5 s after contact,
   from the load cell's zero just before the close.

At the end the profile, the median of the grips of each line and speed, is
written as `force_profiles/2F-85_<serial>.csv` (with the date in its name if
that file exists) and listed on the Static calibration tab at once. A line without every
speed is left empty, so it is estimated; without a complete L3 there is no
profile. The grips are in `data/profile_<serial>_<date>/` (`grips.csv`,
`raw/`, `session.json`, `force_profile.csv`). With `--sim` the load cell is
simulated and the profile stays in that folder.

## Output

`data/calib_<sensor>_<date>/` (not tracked by git):

| File | |
| --- | --- |
| `report.html` | Raw data report, one file, opens offline |
| `tsf_calibration_<sensor>_gain.csv` | Calibration, gain method (recommended), see below |
| `tactile_calibration_<sensor>_gain.inc` | The same table as a C++ `SensorCalibration` initialiser, see below |
| `tsf_calibration_<sensor>_free_k.csv`, `.inc` | The same with the free-K method, Cmax and K free per taxel (see [Fit method](#fit-method)) |
| `points.csv`, `grips.csv` | Points and grips, written as the test runs; `grips.csv` gives the grip force of each grip (`measured_force_N` when a force sensor measured it) |
| `fits.csv` | Fit of every taxel, with its free-fit K (see [Fit method](#fit-method)) |
| `raw/` | Every TSF frame (60 Hz) and gripper status of every grip |
| `session.json` | Setup, serials (hub, fingers, gripper), plan, timing, force profile, summary and file list |

Sessions recorded before the gain method had its name call the gain files
`_K6`: the page still reads them.

A stopped session names its calibration files `…_partial_gain.csv`,
`…_partial_free_k.csv` and so on: the taxels of the positions not run use their pad's median
parameters, so they are not a full calibration.

Left out of the fit: grips without contact, grips that started while the
previous grip's counts were not back and still falling (after a time out),
and, per taxel,
points further than 4 robust standard deviations from a first free fit
($C_{max}$ and $K$), whatever the fit method
([calibration.md](../calibration.md), section 2.8).

To analyse a session again from its raw files:
`static_signal_calibrator.py --rebuild data/calib_<sensor>_<date>`.

## Fit method

Every session writes two sets of calibration files, from the same points
and the same outliers:

- `tsf_calibration_<sensor>_gain.csv` and `.inc`, the gain method: K fixed at
  the standard 6 N, only Cmax fitted (M4 in [calibration.md](../calibration.md),
  section 2.11, recommended). The conversion to the standard count of section 2.9 is then
  one gain per taxel, 1200 / Cmax, which keeps the share of a taxel that a
  contact covers.
- `tsf_calibration_<sensor>_free_k.csv` and `.inc`, the free-K method: Cmax
  and K fitted (M3), more precise when contacts always cover whole taxels.

The report, `fits.csv` and the maps show the gain fit; `fits.csv` also
holds each taxel's free-fit Cmax and K.

The calibrator also reports the median of the free-fit K, for information.
The gain method does not need it to be 6 N: what makes the taxels match is
that they all share one K, and the force curve of the file (see below)
follows the sensor's own shape. K can only be measured on points that reach
12 N per taxel: a full-pad session shows "not measured".

## Calibration file

`tsf_calibration_<sensor>_gain.csv` holds the fitted response formula of each of
the 56 taxels ([calibration.md](../calibration.md), section 2.1), with K = 6
in every row. `tsf_calibration_<sensor>_free_k.csv` has the same format, with
each taxel's own K:

$$c(F) = C_{max}\,\frac{F}{F + K}$$

with c the count minus its at-rest baseline and F the force on the taxel.
The first line names the sensor, the second gives the force curve (see
below), the third is the header, then one row per taxel, pad 0 first:

```text
# serial: TH1XXXXX_TSF85-XXXXX_TSF85-XXXXX
# force_curve: Cmax=1043.5, K=3.540
pad,taxel,A,Cmax,K,f_min,f_max,S_m2,S_m1,S_p1,S_p2
0,0,0.0000,887.1225,6.000000,4.1500,31.0500,0.0000,0.0000,0.1044,0.0042
0,1,0.0000,1013.4357,6.000000,4.1500,31.0500,0.0000,0.0000,0.0888,0.0048
...
```

| Column | Meaning |
| --- | --- |
| `pad` | 0 or 1: the finger, in the order of `session.json` (`fingers`) |
| `taxel` | 0 to 27, = row × 4 + column (7 rows of 4 columns, the rows are the lines L0 to L6) |
| `A` | Always 0. A contact term, kept so the table has the same columns as other per-taxel models |
| `Cmax` | Ceiling of the response, in counts: the highest count the taxel can give |
| `K` | Force at which the response reaches half of Cmax, in N: 6 in the `_gain` file |
| `f_min`, `f_max` | Lowest and highest force per taxel among the points used in the fit, in N: the range where the formula is measured. Outside it, the formula is extrapolated |
| `S_m2`, `S_m1`, `S_p1`, `S_p2` | Load spread: the share of the count of the taxel 2 rows up, 1 up, 1 down, 2 down (same column) that this taxel also reads. Median of count ratios over the line grips where the loaded taxel reads more than 100 counts. Zeros for a full-pad session, which cannot measure it. Can be removed before the formula (experimental, off by default): [calibration.md](../calibration.md), section 2.12 |

A taxel with fewer than 6 points, or with an awkward fit (free-fit K outside 0.5
to 20 N, or Cmax outside 100 to 3000 counts), gets the median Cmax, K, f_min and f_max of its pad's fitted taxels, so
the file always has 56 rows. The report and the
Calibration viewer tab list these taxels. When leaving a taxel's outliers out would leave
fewer than 6 points, its outliers are kept and it is fitted on all its points.

To turn a count into a force, invert the formula:
F = K · c / (Cmax − c). Section 2.9 of [calibration.md](../calibration.md)
then maps the force to the standard count, the same for every taxel. With
K = 6 both steps together are the gain 1200 / Cmax, so the file format and
the code that reads it do not change with the fit method.

The force curve is one curve, standard count = Cmax · F / (F + K), fitted to
the standard counts of all the kept points of the sensor. To estimate the
force on a taxel from its standard count: F = K · c_std / (Cmax − c_std)
([calibration.md](../calibration.md), section 2.12.1). With the free-K file it
is close to the standard 1200 and 6 N. With the gain file it follows the
sensor's own shape. A full-pad session's force curve is extrapolated beyond
about 4 N per taxel: use one from the line test.

`tactile_calibration_<sensor>_gain.inc` holds the same values, rounded, as a C++
initialiser: the sensor name, then two pads of
28 `{A, Cmax, K, f_min, f_max}` rows in the same order as the CSV. Its header
comment gives the fingers of pad 0 and pad 1, the session it comes from,
the fit method, the force curve and the median free-fit K.

## Tests

`python -m pytest calibration/static_signal_calibrator/tests` from
`sensor_quickstart`: the fit (both methods, the force curve and the K check),
the extraction, the files, the session list, the live frame and the gripper
commands of the Calibration viewer tab, and whole sessions on the simulator. For the
Force profile tab: the load cell's gain, one grip, the profile file, and whole
profile runs on the simulator.
