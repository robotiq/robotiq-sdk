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

Set up the quickstart once (`run_web_viewer.bat` or `run_web_viewer.sh` in
`sensor_quickstart`), then:

| Windows | Linux |
| --- | --- |
| `run_static_signal_calibrator.bat` | `./run_static_signal_calibrator.sh` |

The page opens at <http://localhost:8090>. With nothing plugged in,
`run_static_signal_calibrator.bat --sim` runs on a simulated TSF and gripper
(`--sim-speed 20` runs it 20 times faster).

The page has three tabs:

1. **Setup**: the TSF and the gripper are detected (gripper slave ID 9).
   Activate the gripper with its jaws empty: an activation with the socks
   or an object in the jaws calibrates the travel on them. Check the sensor
   name, choose the line indenter (7 lines) or the full-pad socks
   (1 position) and the [force profile](#force-profile) of your gripper,
   press **Start collection**.
2. **Collection**: place the indenter where the page shows, press **Start**.
   Each position runs the sweep rSP 0, 25, …, 250 at rFR 1, repeated 10 times
   by default. Pause or redo the last grip between grips, redo the last
   line between lines. **Stop and save** ends the session at once, even during
   a grip: the gripper opens and what was recorded is analysed. If the
   gripper loses its activation during a line, the page asks you to take the
   socks off, activate, put them back, and offers to redo the line.
3. **Results**: any session saved in the `data` folder, the one that just
   ended selected. Its fits, report and files; every count-vs-force point
   (left-out points marked) with the fitted curves; click a taxel on the pad
   maps to see its points, its fitted formula and its parameters. The **Live**
   panel shows the TSF now, raw and calibrated side by side, with the
   session's gain or free-K file ([calibration.md](../calibration.md),
   section 2.12): press **Zero** with nothing touching the pads, then press a
   taxel or a line. The **Gripper** panel activates the gripper and moves it
   to a position at the speed and force set, or opens and closes it, to press
   an object on the pads; it works only between sessions. Opening the page at
   `http://localhost:8090/#results` shows this tab directly.

## Each grip

| Step | Time |
| --- | --- |
| Baseline, fingers open | 0.5 s before the close command |
| Close at rSP, rFR 1, full stroke | until the gripper reports the object (gOBJ = 2) |
| Hold, count = median of the last 0.5 s | 5 s after contact |
| Full open (rSP 255), recorded as the unload | at least 2 s, then until every loaded taxel is back within 30 counts of its baseline and falling less than 15 counts/s; time out 5 s, set on the Setup page |

Force per taxel = grip force ÷ loaded taxels (4 per line, 28 for the full
pad). The grip force comes from the force profile chosen on the Setup page.

## Force profile

> [!WARNING]
> The calibrator does not measure the grip force: the force of every point
> comes from the force profile, the grip force of the 2F-85 at each speed
> rSP. The example profile was measured on one gripper and may not match
> yours. If your gripper grips harder or softer, every fitted curve is off by
> that ratio. Measure the profile of your gripper if you can.

The profiles are the CSV files of [force_profiles/](force_profiles/), listed
on the Setup page. The example,
[2F-85_TSF_example.csv](force_profiles/2F-85_TSF_example.csv), was measured
with a force gauge on the gripper the calibration was developed on (17 N at
rSP 0, 21 N at rSP 50, 124 N at rSP 250, [calibration.md](../calibration.md)
section 2.3).

To add the profile of your gripper:

1. Measure its grip force with a force gauge between the fingers, TSF fitted,
   at rFR 1 and rSP 0, 25, …, 250, closing from fully open as in the
   calibration. Read the force as the median between 4.5 s and 5 s after
   contact, like the count. Grip a few times per speed and keep the median.
2. Copy the example to a new file in `force_profiles/`, for example
   `2F-85_<serial>.csv`, and write your values:

   ```text
   # Measured on gripper <serial>, <date>: median of 5 grips per speed.
   rSP,force_N
   0,16.6
   25,17.1
   ...
   250,124.2
   ```

   The `rSP,force_N` header is required. Lines starting with `#` are the
   description shown on the Setup page. The rows can be at any speeds, at
   least two; the force between them is interpolated linearly.
3. Reload the page and choose the profile on the Setup page.

The profile used is saved in `session.json` (`force_profile` and
`force_table`). Rebuilding a session (`--rebuild`) uses that saved table,
unless `--force-profile <name or CSV path>` gives another one, for example to
correct a session recorded with the wrong profile. `--force-profile` also sets
the profile selected when the page opens.

## Output

`data/calib_<sensor>_<date>/` (not tracked by git):

| File | |
| --- | --- |
| `report.html` | Raw data report, one file, opens offline |
| `tsf_calibration_<sensor>_gain.csv` | Controller calibration, gain method (recommended), see below |
| `tactile_calibration_<sensor>_gain.inc` | The same table as a C++ `SensorCalibration` initialiser, see below |
| `tsf_calibration_<sensor>_free_k.csv`, `.inc` | The same with the free-K method, Cmax and K free per taxel (see [Fit method](#fit-method)) |
| `points.csv`, `grips.csv` | Points and grips, written as the test runs |
| `fits.csv` | Fit of every taxel, with its free-fit K (see [Fit method](#fit-method)) |
| `raw/` | Every TSF frame (60 Hz) and gripper status of every grip |
| `session.json` | Setup, serials, plan, timing, force profile, summary and file list |

Sessions recorded before the gain method had its name call the gain files
`_K6`: the page still reads them.

A stopped session names its calibration files `…_partial_gain.csv`,
`…_partial_free_k.csv` and so on: the taxels of the positions not run use their pad's median
parameters, so they are not a full calibration.

Left out of the fit: grips without contact, grips that started while the
previous grip's counts were not back (after a time out), and, per taxel,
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

The calibrator also reports the median of the free-fit K. The gain method does
not need it to be 6 N: the taxels still match each other. A median outside
4.5 to 8 N only means that the standard counts do not follow the standard
curve 1200 F / (F + 6), so a force must be read with the force curve of the
file (see below). The report, the Results tab and the `.inc` header then show
a note. K can only be measured on points that reach 12 N per taxel, so the
check needs the line test: a full-pad session shows "not checked".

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
# serial: TSF-XXXXX
# force_curve: Cmax=1043.5, K=3.540
pad,taxel,A,Cmax,K,f_min,f_max
0,0,0.0000,887.1225,6.000000,4.1500,31.0500
0,1,0.0000,1013.4357,6.000000,4.1500,31.0500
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

A taxel with fewer than 6 points gets the median Cmax, K, f_min and f_max of
its pad's fitted taxels, so the file always has 56 rows. The report and the
Results tab list these taxels. When leaving a taxel's outliers out would leave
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
commands of the Results tab, and whole sessions on the simulator.
