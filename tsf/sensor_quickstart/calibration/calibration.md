# Tactile sensor fingertip calibration

**Contents**

- [1 Introduction](#1-introduction)
- [2 Static force calibration](#2-static-force-calibration)
  - [2.1 Typical static response](#21-typical-static-response)
  - [2.2 Typical variability](#22-typical-variability)
  - [2.3 Use the 2F-85 grip force as reference](#23-use-the-2f-85-grip-force-as-reference)
  - [2.4 Read the count at a given grip force](#24-read-the-count-at-a-given-grip-force)
  - [2.5 Distribution of the grip force on the TSF taxels](#25-distribution-of-the-grip-force-on-the-tsf-taxels)
  - [2.6 Apply the load with calibration socks](#26-apply-the-load-with-calibration-socks)
  - [2.7 Suggested calibration plan](#27-suggested-calibration-plan)
  - [2.8 Fit the response curve to each taxel using the calibration points](#28-fit-the-response-curve-to-each-taxel-using-the-calibration-points)
  - [2.9 Convert the taxel response to a standard response](#29-convert-the-taxel-response-to-a-standard-response)
  - [2.10 Comparison of calibration methods](#210-comparison-of-calibration-methods)

## 1 Introduction

The TSF-85/140 is a capacitive tactile sensor that:

- reacts to **static forces** applied on a grid of 4 × 7 taxels by returning a
  raw count value per taxel;
- reacts to **dynamic forces** by returning a raw count value per sensor pad.

The raw signal of the TSF is subject to variations:

- Each taxel of a pad responds differently to a static force, and this
  response also varies from one pad to another.
- Each pad responds differently to dynamic stimuli.

To make algorithms that use TSF data work consistently across sensors, it can
be helpful to make these responses uniform. This makes it possible, for
example, to take decisions based on a count threshold. This is achieved with a
calibration process.

This document suggests methods to calibrate the static force response.

> [!WARNING]
> The information in this document is provided to help TSF users make the TSF
> count response to static and dynamic forces uniform. The methods presented
> here are only suggestions and should not be taken as a source of truth. You
> may find calibration methods that better fit your use of the TSF.

## 2 Static force calibration

### 2.1 Typical static response

A taxel typically has a hyperbolic response to a static force. The response
can be modelled by the following equation:

$$
c(F) = A\left(1 - e^{-F/F_1}\right) + C_{max}\,\frac{F}{F + K}
$$

- **Term 1, contact:** A·(1 − e^(−F/F₁)). The first light touch closes air gaps
  in the sensor material. It changes the count quickly, then stops once the air
  gaps are closed. The step is 63 % done at F₁ and 95 % done at 3·F₁ ≈ 0.42 N.
- **Term 2, compression:** Cₘₐₓ·F / (F + K). Once in contact, more force
  squeezes the dielectric elastomer of the sensor. The elastomer stiffens as it is
  squeezed, so each newton closes the gap less than the one before. A
  hyperbola has exactly that shape: it starts as a line of slope Cₘₐₓ/K,
  reaches half its ceiling at F = K, and tends to Cₘₐₓ.

Where:

| Symbol | Meaning |
| --- | --- |
| F | Force on the taxel, in N |
| c(F) | Taxel reading minus its at-rest baseline, in counts |
| A | Height of the contact step, in counts (fitted per taxel) |
| F₁ | Force scale of the contact step, ≈ 0.14 N; a constant of the sensor type, shared by all taxels |
| Cₘₐₓ | Ceiling of the compression term, in counts (fitted per taxel); A + Cₘₐₓ is the highest reading the taxel can give |
| K | Half-force of the compression, in N (fitted per taxel); a small K rises fast and saturates early |

The sensitivity range of the sensor is roughly 0 to 50 N:

| Force range | Sensitivity |
| --- | --- |
| 0–10 N | High |
| 10–30 N | Medium |
| 30–50 N | Low |
| > 50 N | Saturated |

### 2.2 Typical variability

Under the same uniform static force, each taxel responds with a different
count. The response can vary by a factor of up to two from one taxel to
another. Corner taxels typically have a slightly lower response than the
others, and inner taxels have the highest response.

Example of count spread over the taxels of a TSF finger pad (median, min–max
and 10th–90th percentile envelopes):

<p align="center">
  <img src="images/fitted-response-one-line.png" width="420" alt="Fitted count versus force per loaded taxel, one-line indenter, 28 taxels">
</p>

The way the force is distributed on the TSF surface (along 1 line, 2 lines,
the full pad, …) changes the taxel response. This is partly because the taxels are linked to each other by the
dielectric elastomer and the skin of the sensor. A force applied on one taxel
also raises the count of the surrounding taxels (load spread). A side
neighbour of a loaded taxel reads up to about 10 % of the loaded taxel's
count, for 3 to 40 N per loaded taxel. The share is higher at low force
(about 12 % below 10 N) and lower at high force (about 9 % above 20 N): the
neighbour's count levels off while the loaded taxel's count keeps rising.

Typical load spread to neighbouring taxels, in % of the loaded taxel's count
(median over 3 to 40 N per loaded taxel):

<p align="center">
  <img src="images/load-spread.png" width="760" alt="Typical load spread to neighbouring taxels for a corner, edge and inner loaded taxel">
</p>

The way you apply the force to set your count-to-force reference has an
impact: a reference set by loading the full pad gives different results from
one set line by line.

It is difficult to make sure the load is equally distributed on each
taxel when you apply a reference force on the pad.

Using the grip force of the gripper as the calibration reference is not as
precise as a metrology force bench, but it is convenient.

### 2.3 Use the 2F-85 grip force as reference

When its force parameter is very low (0 or 1 out of 255), the grip force of
the gripper is set by its speed parameter. It stays at 15–21 N up to speed 50,
then rises about 0.5 N per speed step.

The maximum grip force of the gripper is 235 N when closing on a rigid object
with aluminium fingers. With the TSF, this force drops to about 125 N because
of the soft elastomer of the TSF.

Grip force of a 2F-85 with TSF, measured with a force gauge:

<p align="center">
  <img src="images/grip-force-vs-speed.png" width="560" alt="Grip force against the speed parameter: about 17 N up to speed 50, then rising to 124 N at speed 250">
</p>

You can use this property of the gripper to apply a chosen force and measure
the taxel count response. Measuring the taxel response at speeds 0, 25, …,
225 and 250 (11 grips) gives enough points to fit the static response model
presented above by least squares. Speeds 0 to 50 give almost the same force,
and the counts repeat less well there.

> [!NOTE]
> The gripper is not a metrology tool. The grip force may vary from one
> gripper to another and decrease over time with the wear of the gripper. We
> recommend that you check the actual grip force at each speed parameter value
> with a force gauge.

### 2.4 Read the count at a given grip force

The count lags behind the grip force. At contact, the force peaks at once,
about 16 % above its final value, then relaxes. The counts take about 0.2 s
(0.15 to 0.35 s) to reach 90 % of their final value, with no peak, then keep
rising slowly (+1 to 2 % from 1 s to 5 s).

<p align="center">
  <img src="images/grip-timing-v2.png" width="900" alt="Grip force and line counts against time for one grip: the force peaks at contact, the counts rise in about 0.2 s and keep creeping during the hold">
</p>

- **Close from fully open:** to generate a target grip force, set the
  matching speed parameter value and start closing from the fully open
  position, so that the gripper has time to build up speed.
- **Wait for the reading:** after contact, the counts reach about 90 % of
  their final value within 0.2 s, and the force peak of the impact relaxes
  over time. We recommend reading the count as the median between 4.4 s and
  5 s after contact.

After the gripper opens, the counts do not drop back to the baseline at once.
They are back within 30 counts of the baseline after about 1.5 s.

<p align="center">
  <img src="images/release-baseline-v2.png" width="560" alt="Line counts after release for one grip: back within 30 counts of the baseline after about 1.5 s">
</p>

- **Wait until the counts are back before the next grip:** we recommend
  waiting about 5 s after a release before the next grip, so that the counts
  have time to go back to the baseline.
- **Reset the baseline before each grip.**

### 2.5 Distribution of the grip force on the TSF taxels

The maximum grip force of a 2F-85 with TSF is typically 125 N. The load per
taxel can be adjusted by choosing the number of indented taxels.

| 125 N grip force | Full pad (28 taxels) | 2 lines (8 taxels) | 1 line (4 taxels) | 2 taxels | 1 taxel |
| --- | --- | --- | --- | --- | --- |
| Load per taxel | 4.5 N | 16 N | 31 N | 62 N | 125 N |

**Indenting all taxels** reduces the amount of calibration data to collect,
but the maximum force per taxel is only 4.5 N. It covers only a small part of
the sensitivity range of the TSF.

<p align="center">
  <img src="images/indenter-full-pad.png" width="420" alt="Full-pad indenter: all 28 taxels pressed, loaded at the centre">
</p>

**Indenting 2 lines (second recommendation)** covers the 0–16 N range. It
helps to estimate the count-to-newton relation in the most sensitive range of
the sensor. However, it is not easy to apply the force evenly on all taxels of
two lines.

- Loading **symmetrically** helps with the load distribution because the
  loading point stays in the middle, but it does not cover the middle line.
- Loading lines **3 apart** is more complicated because you need to move the
  loading point, but it covers the whole pad and keeps a safe distance between
  the lines, which should avoid load spread between them.

<p align="center">
  <img src="images/indenter-two-lines.png" width="620" alt="Two-line indenter positions on the 4 × 7 taxel pad">
</p>

**Indenting 1 line (first recommendation)** is the best compromise. It covers
the high and medium sensitivity ranges (0–31 N). Calibrating the whole sensor
requires 7 line placements, which is reasonable.

<p align="center">
  <img src="images/indenter-one-line.png" width="620" alt="One-line indenter positions on the 4 × 7 taxel pad">
</p>

**Indenting 2 taxels** at a time could help to characterize the low
sensitivity range of the TSF (30 N and above), but it is a lot of indentation
work for little gain.

**Indenting 1 taxel** at a time may look interesting because it should give
the true response of a taxel (no load spread). However, the force applied on
the taxel is too high and the taxel response saturates. It is also a lot of
work to cover all the indentation points.

### 2.6 Apply the load with calibration socks

Calibration socks are covers you place on top of the TSF to control which
taxels are indented and where the load is applied. They make sure the load
is distributed as evenly as possible between the indented taxels.

#### 2.6.1 Full-pad socks with a centred loading point

These two socks, one per finger, indent all taxels at a time, with the loading
point at the centre of the pad. The pyramid shape of the socks defines the
loading point.

CAD files in [calibration_accessories/Calibration_socks_full_pad/](calibration_accessories/Calibration_socks_full_pad/):

- [Calibration_socks_full_pad_finger1.stl](calibration_accessories/Calibration_socks_full_pad/Calibration_socks_full_pad_finger1.stl)
  and
  [Calibration_socks_full_pad_finger2.stl](calibration_accessories/Calibration_socks_full_pad/Calibration_socks_full_pad_finger2.stl):
  the two socks, ready to print;
- [Calibration_socks_full_pad.FCStd](calibration_accessories/Calibration_socks_full_pad/Calibration_socks_full_pad.FCStd):
  the FreeCAD model, to modify them.

<table>
  <tr>
    <td align="center"><img src="images/socks-full-pad-pyramid.png" width="260" alt="Full-pad socks, pyramid side"></td>
    <td align="center"><img src="images/socks-full-pad-inside.png" width="260" alt="Full-pad socks, inside"></td>
    <td align="center"><img src="images/socks-full-pad-on-fingers.png" width="260" alt="Full-pad socks mounted on the fingers"></td>
  </tr>
</table>

<table>
  <tr>
    <th>Without calibration socks<br><sub>(fingers closing on each other)</sub></th>
    <th>With calibration socks</th>
  </tr>
  <tr>
    <td align="center"><img src="images/taxel-load-without-socks.png" width="400" alt="Taxel load without calibration socks"></td>
    <td align="center"><img src="images/taxel-load-with-socks.png" width="400" alt="Taxel load with calibration socks"></td>
  </tr>
</table>

Calibration socks distribute the load on the taxels much better.

#### 2.6.2 Socks used as a jig for a two-finger line indenter

Here, the sock acts as a jig that holds an indenter pressing one line of
taxels on both fingers at the same time. This is the indenter used for the
recommended one-line calibration.

CAD files in [calibration_accessories/Calibration_socks_line_indenter/](calibration_accessories/Calibration_socks_line_indenter/):

- [Calibration_socks_line_indenter-socks.stl](calibration_accessories/Calibration_socks_line_indenter/Calibration_socks_line_indenter-socks.stl)
  and
  [Calibration_socks_line_indenter-indenter.stl](calibration_accessories/Calibration_socks_line_indenter/Calibration_socks_line_indenter-indenter.stl):
  the sock and the indenter, ready to print;
- [Calibration_socks_line_indenter.FCStd](calibration_accessories/Calibration_socks_line_indenter/Calibration_socks_line_indenter.FCStd):
  the FreeCAD model, to modify them.

<table>
  <tr>
    <td align="center"><img src="images/socks-jig-indenter-front.png" width="194" alt="Jig sock with the two-finger indenter mounted on a finger, front view"><br><sub>On the finger, front</sub></td>
    <td align="center"><img src="images/socks-jig-indenter-side.png" width="204" alt="Jig sock with the two-finger indenter mounted on a finger, side view"><br><sub>On the finger, side</sub></td>
    <td align="center"><img src="images/socks-jig-indenter-alone.png" width="253" alt="Jig sock with the two-finger indenter, removed from the finger"><br><sub>Jig alone</sub></td>
  </tr>
</table>

#### 2.6.3 Socks with indenter racks and an adjustable loading point

You probably don't need to go that deep into TSF indentation, but here is an
example of an advanced sock design that adjusts the location of the loading
point and selects which taxels to indent.

<table>
  <tr>
    <td align="center"><img src="images/socks-indenter-racks.png" width="420" alt="Socks with indenter racks"></td>
    <td align="center"><img src="images/socks-indenter-racks-bars.png" width="300" alt="Open socks and interchangeable indenter bars"></td>
  </tr>
</table>

### 2.7 Suggested calibration plan

#### 2.7.1 Full-pad socks (fast but limited)

As explained above, full-pad socks only cover the low end of the sensitivity
range of the sensor, but they are convenient because you need only one pair of
socks.

- Close on the full-pad socks with force parameter = 1 and speeds 0, 25, …,
  225 and 250 (11 grips).

#### 2.7.2 One-line indenter (recommended)

- Set the [line indenter](#262-socks-used-as-a-jig-for-a-two-finger-line-indenter)
  on each of the 7 lines in turn. For each line, close with force
  parameter = 1 and speeds 0, 25, …, 225 and 250 (11 grips per line,
  77 in total).

> [!TIP]
> For better precision, repeat each grip several times (for example 10 times)
> and keep the median value.

#### 2.7.3 Run the plan with the TSF static signal calibrator

The [TSF static signal calibrator](static_signal_calibrator/) runs both plans
for you from a web page. It drives the gripper, records each grip with the timing of
section 2.4, fits each taxel as in section 2.8, and writes a report and the
calibration files. Its **Data** tab shows the points and fits of every saved
session. See its [README](static_signal_calibrator/README.md) to run it.

### 2.8 Fit the response curve to each taxel using the calibration points

Each grip gives one calibration point per loaded taxel:

- **F**, the force per loaded taxel: the grip force divided by the number of
  loaded taxels on the pad (4 for a line);
- **c**, the taxel count at the end of the hold, minus its at-rest baseline.

Fit the static response model to the points of each taxel by least squares,
with F₁ fixed at 0.14 N and A, Cₘₐₓ and K free (bounds: 0 ≤ A ≤ 2000,
Cₘₐₓ ≥ 0, 0.01 N ≤ K ≤ 10 000 N). Each taxel gets its own A, Cₘₐₓ and K.
Fit A only when there are points below 0.5 N. Otherwise nothing measures the
contact step, and a free A becomes a jump at 0 N: set A = 0, so the curve rises
smoothly from 0. With line indentation the lowest point is about 4 N, so A is
always 0.

<p align="center">
  <img src="images/fit-a-zero.png" width="480" alt="One-line points of finger 2 taxel 0: with A free the curve jumps by 294 counts at 0 N, with A = 0 it rises smoothly from 0">
</p>

A few grips can read far from the others at the same force, and they pull the
curve towards them. Leave them out in three steps:

1. Fit the curve to all the points.
2. Measure the gap between each point and this first curve. Take the median
   of the gaps (in absolute value) and multiply it by 1.4826: this gives σ, a
   standard deviation that the few far points cannot inflate. Leave out the
   points more than 4σ from the curve.
3. Fit the curve again to the points that are left.

<p align="center">
  <img src="images/fit-outliers.png" width="900" alt="Finger 1 taxel 13: first fit, gap of each point to it, the ±4σ limit of 60 counts, 9 points left out and the final fit">
</p>

Example of a taxel fitted on one-line data:

<p align="center">
  <img src="images/fit-example-finger1-taxel13.png" width="620" alt="Line-test points of finger 1 taxel 13 and the fitted response formula">
</p>

A minimal fit in Python:

```python
import numpy as np
from scipy.optimize import curve_fit

F1 = 0.14  # N, shared by all taxels

def response(F, A, Cmax, K):
    return A * (1 - np.exp(-F / F1)) + Cmax * F / (F + K)

def fit(F, c):
    if F.min() < 0.5:   # points on the contact step: fit A
        (A, Cmax, K), _ = curve_fit(response, F, c, p0=[50, 1200, 6],
                                    bounds=([0, 0, 0.01], [2000, np.inf, 1e4]))
    else:               # no point on it: A = 0
        A = 0.0
        (Cmax, K), _ = curve_fit(lambda F, Cmax, K: response(F, 0, Cmax, K), F, c,
                                 p0=[1200, 6], bounds=([0, 0.01], [np.inf, 1e4]))
    return A, Cmax, K

# F: force per loaded taxel (N), c: taxel counts, one entry per grip (numpy arrays)
A, Cmax, K = fit(F, c)                                # 1. first fit, all points
gap = c - response(F, A, Cmax, K)                     # 2. gap of each point
sigma = 1.4826 * np.median(np.abs(gap - np.median(gap)))
keep = np.abs(gap) <= 4 * sigma
A, Cmax, K = fit(F[keep], c[keep])                    # 3. fit again, kept points
```

### 2.9 Convert the taxel response to a standard response

The fitted formula of a taxel tells which force produces a given count on that
taxel. Uniformization uses it in two steps, with c the count minus its at-rest
baseline:

1. **Count → newtons, with the fitted formula of the taxel:**

   $$F = K\,\frac{c - A}{A + C_{max} - c} \qquad (A \le c < A + C_{max})$$

   With A = 0, it simplifies to F = K · c / (Cₘₐₓ − c).

   For counts below A (forces under about 0.42 N, in the contact step), solve
   c(F) = c numerically, for example by bisection. The formula always
   increases with F, so there is a single solution.

2. **Newtons → standard count, with the same formula for every taxel:**

   $$c_{std} = 1200\,\frac{F}{F + 6}$$

After this conversion, every taxel of every sensor reports the same count for
the same force, within the fit error, and a single threshold means the same
force everywhere.

The two steps on a graph, for two taxels under the same force:

<p align="center">
  <img src="images/count-newton-count.png" width="900" alt="Count to newtons with each taxel's formula, then newtons to standard count with the standard formula">
</p>

Before and after calibration, over all 56 taxels of a sensor (line test): at
20 N per taxel, the 10th–90th percentile spread drops from about ±17 % to ±2 %
of the count.

<p align="center">
  <img src="images/calibration-before-after.png" width="900" alt="56 taxels before calibration (raw counts with the envelope of the fitted curves) and after (standard counts), every measurement shown">
</p>

> [!NOTE]
> Near saturation the fitted curve is flat, so a small count error becomes a
> large force error. The standard formula is flat there too, so the error on
> the standard count stays moderate, but forces read above the calibrated
> range (or above about 50 N per taxel) should not be trusted.

### 2.10 Comparison of calibration methods

Three methods, applied to full-pad measurements (0.6–4.4 N per taxel) and
line measurements (4–39 N per taxel) of the same 56 taxels:

- **M1:** fit on full-pad data, then one gain per taxel so that its curve meets
  the standard curve at 5 N, 545 counts (gain = 545 / fitted count at 5 N);
- **M2:** fit on full-pad data, then count → newtons → standard count;
- **M3:** fit on line data, then count → newtons → standard count.

<p align="center">
  <img src="images/calibration-methods-comparison-v11.png" width="900" alt="Full-pad and line measurements before calibration with the envelope of the fitted curves, and after each of the three calibration methods">
</p>

Spread σ between taxels, before → after calibration:

| Method | Below 5 N per taxel | Above 5 N per taxel |
| --- | --- | --- |
| M1 | 30 % → 17 %: reduced a little | 13 % → 21 %: increased |
| M2 | 30 % → 9 %: reduced well | 13 % → 18 %: increased |
| M3 | 30 % → 23 %: reduced a little | 13 % → 1 %: reduced well |

Each method reduces the spread for the loading it was calibrated with, and only
M3 covers most of the measurement range of the TSF.

#### 2.10.1 Why full-pad and line data do not match

For the same force per taxel, some taxels read very differently under
full-pad and line indentation:

<p align="center">
  <img src="images/full-pad-vs-line-mismatch-v2.png" width="900" alt="Full-pad and line points with their fitted formulas for three taxels, each with a pad map showing its location">
</p>

Two effects explain it:

- **Uneven load:** the full-pad socks do not press evenly on all taxels. The
  edge rows get less force, so they read lower than under a line.
- **Load spread:** under the full pad, every neighbour of a taxel is loaded and
  adds to its count. Under a line, only the neighbours in the same row are.
  Inner rows therefore read higher under the full pad.

The full-pad fit is also extrapolated far beyond its 4.4 N of data, so even a
taxel that matches at low force diverges at higher force.

The same effects explain why M3 does not fit the full-pad points: each taxel
reads differently under full-pad and line loading.
