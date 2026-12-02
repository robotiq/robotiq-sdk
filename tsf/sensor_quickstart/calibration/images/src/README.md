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
| grip-force-vs-speed.png | grip_force_vs_speed.py | grip_force_points.csv |
| grip-timing-v2.png, release-baseline-v2.png | grip_signals.py | grip_signals_L3_S255_F255_r1.csv |
| fit-outliers.png | fit_outliers.py | calibrator_points_pad0_taxel13.csv |
| fit-example-finger1-taxel13.png, count-newton-count.png | fit_figures.py | calibration_points.csv |
| calibration-before-after.png | calibration_before_after.py | calibration_points.csv |
| calibration-methods-comparison-v12.png | calibration_methods.py | calibration_points.csv |
| partial-cover.png | partial_cover.py | between_lines_grips.csv |
| partial-cover-conversion.png, partial-cover-conversion-k6.png | partial_cover_conversion.py | none (model only) |
| full-pad-vs-line-mismatch-v2.png | full_pad_vs_line.py | calibration_points.csv |
| hysteresis-median-v2.png, hysteresis-loading-fit.png, hysteresis-unloading-fit.png, hysteresis-rate.png | hysteresis.py | hysteresis_loops.csv |

The data files are extracts of the raw test sessions, written by
[extract_data.py](extract_data.py); its docstring gives the sessions and how
each value is measured. The first line of each data file names its source.

Images without a script: the photos and renders of the socks and indenters
(from the CAD files in `calibration_accessories/`), the indenter position
diagrams (`indenter-*.png`), the taxel load maps
(`taxel-load-with-socks.png`, `taxel-load-without-socks.png`), pasted
from earlier internal reports.
