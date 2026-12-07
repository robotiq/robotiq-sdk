# Figure sources

The scripts here draw the graphs of [calibration.md](../../calibration.md)
into `images/`, from the data files of this folder. The fits use the
calibrator's own code
([static_signal_calibrator/analysis.py](../../static_signal_calibrator/analysis.py)).

Run from this folder (needs numpy and matplotlib):

```text
python fitted_response_one_line.py
```

| Image | Script | Data |
| --- | --- | --- |
| fitted-response-one-line.png | fitted_response_one_line.py | calibration_points.csv |
| load-spread.png | load_spread.py | indenter_grips.csv |
| load-spread-removal.png | load_spread_removal.py | spread_line3_grips.csv, spread_coefs_tsf85.csv |
| load-cell-setup.png | load_cell_setup.py | none (schematic) |
| grip-force-vs-speed.png | grip_force_vs_speed.py | grip_force_lines_healthy.csv (and grip_force_points.csv for the first gripper's numbers) |
| grip-timing.png, release-baseline.png | grip_signals.py | grip_signals_L3_S255_F255_r1.csv |
| fit-outliers.png | fit_outliers.py | calibrator_points_pad0_taxel13.csv |
| fit-example-finger1-taxel13.png, count-force-count.png | fit_figures.py | calibration_points.csv |
| calibration-before-after.png | calibration_before_after.py | calibration_points.csv |
| calibration-methods-comparison.png | calibration_methods.py | calibration_points.csv |
| partial-cover.png | partial_cover.py | between_lines_grips.csv |
| partial-cover-conversion.png, partial-cover-conversion-k6.png | partial_cover_conversion.py | none (model only) |
| full-pad-vs-line-mismatch.png | full_pad_vs_line.py | calibration_points.csv |
| hysteresis-median.png, hysteresis-loading-fit.png, hysteresis-unloading-fit.png, hysteresis-rate.png | hysteresis.py | hysteresis_loops.csv |

The data files are extracts of raw test sessions, on one TSF-140 and one
2F-85, except grip_force_lines_healthy.csv, spread_line3_grips.csv and
spread_coefs_tsf85.csv (a second 2F-85, with TSF85 fingers); the first line of each file says what test it comes from. In every
grip test, each finger wears a sock and the gripper closes from fully open on
a load cell between the two socks, holds 5 s after it detects the object,
then opens. The load cell measures the grip force. The force and the counts of a grip are the means over the last 0.5 s
of the hold. The count is the taxel reading minus its mean with the fingers
open just before the grip. The hysteresis data comes from a force gauge
pressing one taxel through a 4 × 4 mm tip.

Images without a script: the photos and renders of the socks and indenters
(from the CAD files in `calibration_accessories/`), the indenter position
diagrams (`indenter-*.png`), the taxel load maps
(`taxel-load-with-socks.png`, `taxel-load-without-socks.png`), from earlier
tests.
