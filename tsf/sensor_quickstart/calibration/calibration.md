# Tactile sensor fingertip calibration

**Contents**

- [Quick start](#quick-start)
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
  - [2.11 Contacts that cover part of a taxel](#211-contacts-that-cover-part-of-a-taxel)
  - [2.12 Apply the calibration file to the sensor counts](#212-apply-the-calibration-file-to-the-sensor-counts)

## Quick start

> [!WARNING]
> This calibration method is experimental: it is our best guess so far.

1. Print the [line indenter socks](calibration_accessories/Calibration_socks_line_indenter/).
2. Measure the grip force of your gripper on each line with a load cell, and
   save it in a copy of the
   [force profile template](static_signal_calibrator/force_profiles/_template.csv).
3. Run the [static calibration program](static_signal_calibrator/README.md).
4. Get the calibration file `tsf_calibration_<sensor>_gain.csv` from
   `static_signal_calibrator/data/calib_<sensor>_<date>/`.
5. Convert the raw counts into standard counts with
   [calibrated_counts.py](calibrated_counts.py)
   ([section 2.12](#212-apply-the-calibration-file-to-the-sensor-counts)).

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

This document suggests methods to calibrate the static force response. The
dynamic response is not covered. The methods apply to the TSF-85 and the
TSF-140; the measurements shown are from one TSF-140 mounted on one 2F-85.

> [!WARNING]
> The information in this document is provided to help TSF users make the TSF
> count response to static forces uniform. It does not give the force on a
> taxel from its count, except when the force loads the whole taxel evenly,
> as in the calibration: most real contacts load taxels partly and unevenly.
> The methods presented here are only suggestions and should not be taken as
> a source of truth. You may find other calibration methods that better fit
> your use of the TSF.

## 2 Static force calibration

### 2.1 Typical static response

The count of a taxel rises with the static force applied on it, roughly
following a hyperbola: fast at low force, then levelling off. The curve is not
the same while the force increases (loading) and while it decreases (unloading):
for the same force, the taxel reads more counts on the way down. This is
hysteresis.

This document uses three kinds of count:

- the **reading**: the raw value the sensor returns for a taxel;
- the **count**: the reading minus its at-rest baseline (the reading with
  nothing touching the taxel); every plot shows it unless it says otherwise;
- the **standard count**: the count after calibration
  ([section 2.9](#29-convert-the-taxel-response-to-a-standard-response)).

<p align="center">
  <img src="images/hysteresis-median.png" width="560" alt="Median loading and unloading curves of one pad, smoothed with the models, with the hysteresis in % of the count range on a right-hand axis">
</p>

Measured with a hand-held force gauge pressing each taxel of one pad through a
4 × 4 mm tip, one load and unload cycle to about 60 N at 1 to 8 N/s. The
models of the loading and unloading curves and the effect of the loading rate
are in sections 2.1.1 to 2.1.3.

The sensitivity range of the sensor is roughly 0 to 50 N:

| Force range | Sensitivity |
| --- | --- |
| 0–10 N | High |
| 10–30 N | Medium |
| 30–50 N | Low |
| > 50 N | Saturated |

#### 2.1.1 Loading model

While the force increases, a taxel has roughly a hyperbolic response. The
response can be modelled by the following equation:

$$
c(F) = C_{max}\,\frac{F}{F + K}
$$

More force squeezes the dielectric elastomer of the sensor. The elastomer
stiffens as it is squeezed, so each newton changes the count less than the one
before. A hyperbola has that shape: it starts as a line of slope $C_{max}/K$,
reaches half its ceiling at $F = K$, and tends to $C_{max}$.

It is also what a compression that slows as the gap closes gives, read
through a capacitance across that gap. Among two-parameter curves it fits the
measured taxels as well as any (better than an exponential or a logarithm).
Curves with three or four parameters fit a little better, but the gain is
small next to the hysteresis, the loading rate and the force reference
([section 2.3](#23-use-the-2f-85-grip-force-as-reference)), which the model
leaves out anyway. They also risk overfitting: the plan of section 2.7 gives
only 11 forces per taxel, all above about 3.6 N, so the extra parameters
would be set by the noise and could extrapolate badly to the first touch.

Where:

| Symbol | Meaning |
| --- | --- |
| $F$ | Force on the taxel, in N |
| $c(F)$ | Count: the taxel reading minus its at-rest baseline |
| $C_{max}$ | Ceiling of the response, in counts (fitted per taxel): the highest reading the taxel can give |
| $K$ | Half-force, in N (fitted per taxel); a small $K$ rises fast and saturates early. Roughly 6 N, observed on one sensor only: to be confirmed on others |

Example of the loading model fitted on one taxel:

<p align="center">
  <img src="images/hysteresis-loading-fit.png" width="560" alt="Measured loading of one taxel with its fitted loading hyperbola">
</p>

#### 2.1.2 Unloading model

The unloading curve roughly follows the same hyperbola as loading, with a
smaller half-force $K_u$, scaled to pass through the peak point $(F_p, C_p)$
where unloading starts:

$$
c_u(F) = C_p\,\frac{h(F; K_u)}{h(F_p; K_u)}, \qquad h(F; K) = \frac{F}{F + K}
$$

Where:

| Symbol | Meaning |
| --- | --- |
| $F$ | Force on the taxel while it decreases, in N |
| $c_u(F)$ | Count while the force decreases |
| $F_p$ | Peak force, where unloading starts, in N |
| $C_p$ | Count at the peak force, in counts |
| $K_u$ | Half-force of the unloading curve, in N; smaller than the loading $K$. About 2.3 N and similar on every taxel (1.6 to 2.8 N on the 28 taxels of one pad). It may be shared by all sensors: to be confirmed on others |
| $h(F; K)$ | Shape of the hyperbola with half-force $K$, from 0 to 1 |

The same taxel as in section 2.1.1, with its unloading and the fitted
unloading model:

<p align="center">
  <img src="images/hysteresis-unloading-fit.png" width="560" alt="Measured loading and unloading of one taxel with its fitted loading hyperbola and unloading model anchored at the peak">
</p>

#### 2.1.3 Limits of the models

Both models ignore time. They do not capture:

- **relaxation:** at constant force the count keeps creeping, and some counts
  are still present when the force is back at 0 (see
  [section 2.4](#24-read-the-count-at-a-given-grip-force));
- **the loading rate:** the loading curve changes a little with the loading
  rate. From about 1 to 40 N/s, the count at 10 N drops by about 15 %, and by
  less than 5 % above 40 N. The unloading curve stays about the same (within
  about 4 %).

<p align="center">
  <img src="images/hysteresis-rate.png" width="560" alt="One taxel cycled at 1, 5 and 50 N/s: faster loading reads a bit lower, unloading barely moves">
</p>

One taxel cycled with the force gauge through a 4 × 4 mm tip at set rates:
1, 5 and 50 N/s nominal, 1.0, 6.0 and 38.6 N/s measured.

The loading model is also least precise at very low force. The calibration
plan of section 2.7 has no point below about 3.6 N per taxel, so the first
touch is extrapolated: on the force-gauge data, below 2 N, the model reads
a median 12 % above the measured count, and up to about 70 % on some taxels.

The gripper applies and removes the force very fast, so the calibration of
this document gives the response at high loading and unloading rates. If you
apply the force gradually with the gripper, expect a somewhat higher count
while the force increases.

### 2.2 Typical variability

Under the same uniform static force, each taxel responds with a different
count. The response can vary by a factor of up to two from one taxel to
another. Corner taxels typically have a slightly lower response than the
others, and inner taxels have the highest response.

Example of count spread over the taxels of a TSF finger pad. It comes from a one-line indentation
test: a line indenter presses one line of 4 taxels on each finger, each of the
7 lines in turn, at several grip forces read by a load cell (section 2.3).

<p align="center">
  <img src="images/fitted-response-one-line.png" width="420" alt="Fitted count versus force per loaded taxel for the 28 taxels of one finger, one-line indentation test: median, 10th–90th percentile and min–max">
</p>

The way the force is distributed on the TSF surface (along 1 line, 2 lines,
the full pad, …) changes the taxel response. This is partly because the
taxels are linked to each other by the dielectric elastomer and the skin of
the sensor. A force applied on one taxel
also raises the count of the surrounding taxels (load spread). A side
neighbour of a loaded taxel reads a median of about 7.5 % of the loaded
taxel's count, for 3 to 40 N per loaded taxel, and the strongest neighbours
reach 15 to 18 % (90th percentile). The share is higher at low force (about
10 % below 10 N) and lower at high force (about 6.6 % above 20 N): the
neighbour's count levels off while the loaded taxel's count keeps rising.

Typical load spread to neighbouring taxels, in % of the loaded taxel's count
(median over 3 to 40 N per loaded taxel). A jig in the gripper pressed
chosen taxels of both pads with 4 × 4 mm flat tips, centred on the taxels
(bridged when two pressed taxels are side by side; taxels about 5 × 5 mm,
5.25 mm apart across the pad and 5.5 mm along it):

<p align="center">
  <img src="images/load-spread.png" width="760" alt="Load spread to the neighbours of a loaded corner, edge and inner taxel, drawn to scale with the 4 × 4 mm indenter tip on the loaded taxel">
</p>

The way you apply the force to set your count-to-force reference has an
impact: a reference set by loading the full pad gives different results from
one set line by line.

It is difficult to make sure the load is equally distributed on each
taxel when you apply a reference force on the pad.

The calibration proposed in this document (sections 2.7 to 2.9) evens out the
spread of the loading curve between taxels. Only the loading model is
calibrated. It does not correct the load spread to neighbouring taxels or the
hysteresis: a count read while the force decreases converts to a force that
is too high (the unloading model of section 2.1.2 is not used).

### 2.3 Use the 2F-85 grip force as reference

Using the grip force of the gripper as the calibration reference is not as
precise as a metrology force bench, but it is convenient.

When its force parameter is very low (0 or 1 out of 255), the grip force of
the gripper is set by its speed parameter. It stays at 17–23 N up to speed 25,
then rises about 0.55 to 0.75 N per speed step, depending on the line pressed.

The maximum grip force of the gripper is 235 N when closing on a rigid object
with aluminium fingers. With the TSF it is lower, because of the soft
elastomer of the TSF: about 140 to 185 N at speed 250, depending on the line
indented. The calibrator's default profile holds these typical forces;
measuring your own gripper is more precise.

To measure the grip force on one line of taxels, put a line-indenter sock on
each finger and close the gripper on a load cell between the two indenters:

<table align="center">
  <tr>
    <td align="center"><img src="images/load-cell-setup.png" width="468" alt="Two fingers, each with a line-indenter sock whose bar presses one line of the TSF pad, closing on a load cell between the two bars"><br><sub>Principle</sub></td>
    <td align="center"><img src="images/load-cell-setup-photo.jpg" width="281" alt="Photo of a 2F-85 with TSF85 fingers, a yellow line-indenter sock on each finger held by rubber bands, closing on a load cell held between two aluminium plates"><br><sub>On the test bench</sub></td>
  </tr>
</table>

Typical grip force of a 2F-85 with TSF85 fingers at force parameter 1,
measured with a load cell, with a line-indenter sock on each line in turn (one
curve per line):

<p align="center">
  <img src="images/grip-force-vs-speed.png" width="560" alt="Grip force against the speed parameter, one curve per line L0 to L6: about 17 to 23 N up to speed 25, then 137 to 186 N at speed 250 depending on the line">
</p>

The force at a given speed depends on what is in the jaws: the contact
surface and the materials in contact. Soft materials, like the elastomer of
the TSF, lower the grip force.

The grip force also depends on the line pressed: it is lowest on line 0, at
the fingertip, and rises steadily to line 6, at the base of the finger (see the
figure above). Measure the speed-to-force table
with a load cell on line 3 at least, and on every line at best. From line 3
alone, the calibrator estimates the other lines at each speed with:

$$F(L) = F_{3,min} + (F_3 - F_{3,min})\,\bigl(1 + 0.068\,(L - 3)\bigr)$$

| Symbol | Meaning |
| --- | --- |
| $F(L)$ | Estimated grip force on line $L$, at the speed considered (N) |
| $L$ | Line pressed: 0 at the fingertip to 6 at the base of the finger |
| $F_3$ | Grip force measured on line 3, at the same speed (N) |
| $F_{3,min}$ | Lowest force measured on line 3, at any speed (N): the low-speed floor, about the same on every line |
| $0.068$ | Share of $F_3 - F_{3,min}$ added per line toward the base, removed per line toward the fingertip |

On the gripper of the figure, this estimate is within about 2 % on most lines
and speeds, and up to about 10 % on line 6 at high speed. Error of the
estimate from line 3 against the force measured on each line, in %:

| Line | rSP 0 | 25 | 50 | 75 | 100 | 125 | 150 | 175 | 200 | 225 | 250 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | +4 | +10 | 0 | −1 | −1 | −1 | −1 | 0 | +2 | +3 | +4 |
| 1 | +23 | +3 | 0 | −2 | −2 | −2 | −1 | −1 | +1 | 0 | +1 |
| 2 | +11 | +1 | −2 | −4 | −3 | −2 | −1 | 0 | +1 | 0 | +1 |
| 4 | −3 | −4 | −1 | −1 | −3 | −2 | −1 | −1 | −1 | −1 | +1 |
| 5 | +14 | −4 | 0 | −2 | −1 | 0 | +2 | +2 | +3 | +4 | +6 |
| 6 | +22 | −11 | −9 | −6 | −2 | 0 | +4 | +6 | +8 | +8 | +11 |

At speed 0 the force itself repeats poorly from one grip to the next. A
profile with every line measured, like the default profile, needs no
estimate.

You can use this property of the gripper to apply a chosen force and measure
the taxel count response. Measuring the taxel response at speeds 0, 25, …,
225 and 250 (11 grips) gives enough points to fit the static response model
presented above by least squares. Speeds 0 to 50 give almost the same force,
and the counts repeat less well there.

> [!NOTE]
> The gripper is not a metrology tool. The grip force may vary from one
> gripper to another and decrease over time with the wear of the gripper. We
> recommend that you check the actual grip force at each speed parameter value
> with a load cell, on line 3 at least, with the fixture you calibrate with.

### 2.4 Read the count at a given grip force

The grip below is from the one-line indentation test of section 2.3: line 3
pressed, speed 255, force 255 (not a grip of the plan of section 2.7). Its
force is read by the load cell between the two line indenters, resampled
every 10 ms, so the peak shown is a lower bound.

The count lags behind the grip force, mainly because the TSF firmware applies
a low-pass filter to the counts. At contact, the force peaks at once,
about 16 % above its final value, then relaxes. The counts take about 0.2 s
(0.15 to 0.35 s) to reach 90 % of their final value, with no peak, then keep
rising slowly (+1 to 2 % from 1 s to 5 s).

<p align="center">
  <img src="images/grip-timing.png" width="900" alt="Grip force and line counts against time for one grip: the force peaks at contact, the counts rise in about 0.2 s and keep creeping during the hold">
</p>

- **Close from fully open:** to generate a target grip force, set the
  matching speed parameter value and start closing from the fully open
  position, so that the gripper has time to build up speed.
- **Wait for the reading:** after contact, the counts reach about 90 % of
  their final value within 0.2 s, and the force peak of the impact relaxes
  over time. We recommend reading the count as the median between 4.5 s and
  5 s after the gripper reports the object (object detection), when it is
  settled. With a live force sensor, read the force over the same window;
  with a speed-to-force table (section 2.3), the force is the table's for
  the line pressed. The figures of this document use the mean over that
  window.

After the gripper opens, the counts do not drop back to the baseline at once.
They are back within 30 counts of the baseline after about 1.5 s.

<p align="center">
  <img src="images/release-baseline.png" width="560" alt="Line counts after release for one grip: back within 30 counts of the baseline after about 1.5 s">
</p>

- **Wait for the baseline to stabilize before the next close:** at least
  2 s after a release, 5 s at best.
- **Reset the baseline before each grip.** How long the sensor should warm up
  and how much its baseline drifts over a session were not characterised.

### 2.5 Distribution of the grip force on the TSF taxels

The maximum grip force of a 2F-85 with TSF is about 140 to 185 N
([section 2.3](#23-use-the-2f-85-grip-force-as-reference)). The load per
taxel can be adjusted by choosing the number of indented taxels. For a grip
force of 125 N, for example:

| 125 N grip force (example) | Full pad (28 taxels) | 2 lines (8 taxels) | 1 line (4 taxels) | 2 taxels | 1 taxel |
| --- | --- | --- | --- | --- | --- |
| Load per taxel | 4.5 N | 16 N | 31 N | 62 N | 125 N |

**Indenting all taxels** reduces the amount of calibration data to collect,
but the maximum force per taxel is only 4.5 N. It covers only a small part of
the sensitivity range of the TSF.

<p align="center">
  <img src="images/indenter-full-pad.png" width="420" alt="Full-pad indenter: all 28 taxels pressed, loaded at the centre">
</p>

**Indenting 2 lines** covers the 0–16 N range. It
helps to estimate the count-to-force relation in the most sensitive range of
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

**Indenting 1 line (recommended)** is the best compromise. It covers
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

- [Calibration_socks_full_pad-finger1.stl](calibration_accessories/Calibration_socks_full_pad/Calibration_socks_full_pad-finger1.stl)
  and
  [Calibration_socks_full_pad-finger2.stl](calibration_accessories/Calibration_socks_full_pad/Calibration_socks_full_pad-finger2.stl):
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
A fixture that spreads the load evenly over the whole pad, whatever the
small tilt between the pads, was not tried yet.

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

> [!IMPORTANT]
> Activate the gripper with empty jaws. An activation with socks or an
> indenter in the jaws calibrates the stroke on them, and the grips that
> follow are wrong. If the gripper must be activated again during a plan,
> remove the socks, activate, put them back and redo the current line.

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
section 2.4, fits each taxel, and writes a report and two sets of
calibration files: one with the recommended gain method
([section 2.11.2](#2112-gain-method-k-fixed-at-6-n-one-gain-per-taxel-recommended)),
one with the free-K method ($C_{max}$ and $K$ free per taxel). Each also
holds the force curve of the sensor
([section 2.12.1](#2121-estimate-a-force-from-the-standard-count)). Its
**Results** tab shows the points and fits of every saved session, and the
sensor live, raw and calibrated. See its
[README](static_signal_calibrator/README.md) to run it.

The calibrator is a prototype, provided to help you experiment. It takes the
grip force from a force profile: the grip force at each speed, measured on
line 3 at least and on every line at best; from line 3 alone it estimates the
other lines with the pattern of
[section 2.3](#23-use-the-2f-85-grip-force-as-reference). Its profiles were
measured on one gripper each: measure your own.

### 2.8 Fit the response curve to each taxel using the calibration points

The examples of sections 2.8 to 2.11 come from one TSF-140 on one 2F-85: the one-line indentation test, each line in turn, and the
full-pad indentation test. In both, each finger wore
a sock and the gripper closed on a load cell, as in section 2.3, so the force
of each grip is the load cell's during the hold, not a speed-to-force table.
They use force parameters 0 and 255 at speeds 0 to 255, so up to about
155 N, or 39 N per taxel on a line.

Each grip gives one calibration point per loaded taxel:

- $F$, the force per loaded taxel: the grip force divided by the number of
  loaded taxels on the pad (4 for a line);
- $c$, the taxel count at the end of the hold, minus its at-rest baseline.

Fit the static response model to the points of each taxel by least squares
(bounds: $C_{max} \ge 0$, $0.01\ \text{N} \le K \le 10\,000\ \text{N}$). Each
taxel gets its own $C_{max}$ and $K$. The recommended gain method fixes $K$
at 6 N and fits only $C_{max}$, on the points this free fit keeps
([section 2.11.2](#2112-gain-method-k-fixed-at-6-n-one-gain-per-taxel-recommended)).

A few grips can read far from the others at the same force, and they pull the
curve towards them. Leave them out in three steps:

1. Fit the curve to all the points.
2. Measure the gap between each point and this first curve. Take the median
   distance of the gaps to their median and multiply it by 1.4826: this gives
   $\sigma$, a standard deviation that the few far points cannot inflate. Use
   at least 5 counts, so that a near-perfect fit does not leave out good
   points. Leave out the points more than $4\sigma$ from the curve.
3. Fit the curve again to the points that are left.

Most points left out this way are at low speed. There, the grip force of the
gripper repeats less well from one grip to the next, and the steep start of
the curve turns this force scatter into a large count scatter. These points
are left out rather than kept with a lower weight: a force the gripper
cannot repeat is not a good reference.

A fit is not used when its free-fit $K$ is outside 0.5 to 20 N or its
$C_{max}$ outside 100 to 3000 counts: these ranges keep out awkward fits. The
taxel then gets the median parameters of its pad, like a taxel with too few
points.

<p align="center">
  <img src="images/fit-outliers.png" width="900" alt="Finger 0 taxel 13: first fit, gap of each point to it, the ±4σ limit of 60 counts, 9 points left out and the final fit">
</p>

Example of a taxel fitted on one-line data:

<p align="center">
  <img src="images/fit-example-finger1-taxel13.png" width="620" alt="Line-test points of finger 1 taxel 13 and the fitted response formula">
</p>

A minimal fit in Python:

```python
import numpy as np
from scipy.optimize import curve_fit

def response(F, Cmax, K):
    return Cmax * F / (F + K)

def fit(F, c):
    (Cmax, K), _ = curve_fit(response, F, c, p0=[1200, 6],
                             bounds=([0, 0.01], [np.inf, 1e4]))
    return Cmax, K

# F: force per loaded taxel (N), c: taxel counts, one entry per grip (numpy arrays)
Cmax, K = fit(F, c)                                   # 1. first fit, all points
gap = c - response(F, Cmax, K)                        # 2. gap of each point
sigma = max(5, 1.4826 * np.median(np.abs(gap - np.median(gap))))
keep = np.abs(gap) <= 4 * sigma
Cmax, K = fit(F[keep], c[keep])                       # 3. fit again, kept points
```

### 2.9 Convert the taxel response to a standard response

The fitted formula of a taxel tells which force produces a given count on that
taxel. Uniformization uses it in two steps, with $c$ the count:

1. **Count → force, with the fitted formula of the taxel:**

   $$F = K\,\frac{c}{C_{max} - c} \qquad (0 \le c < C_{max})$$

2. **Force → standard count, with the same formula for every taxel:**

   $$c_{std} = 1200\,\frac{F}{F + 6}$$

   with $F$ in N and $c_{std}$ in counts.

   The 1200 and 6 N define the standard: 6 N is the median $K$ of one
   sensor ([section 2.1.1](#211-loading-model)), kept as a fixed convention.
   Another sensor had a median $K$ of 3.2 N: see
   [section 2.11.2](#2112-gain-method-k-fixed-at-6-n-one-gain-per-taxel-recommended)
   for why it does not need to match.

After this conversion, the loading curves of all taxels follow the standard
curve, within the fit error: for a contact loaded like the calibration, a
single count threshold means about the same force on every taxel. The load
spread, the hysteresis, the loading rate and the force reference
([sections 2.1 to 2.3](#21-typical-static-response)) still add error.

With $K$ fitted per taxel (free-K method, M3), the conversion is exact only for
contacts that cover whole taxels. The recommended gain method fixes $K$ at
6 N (M4): the two
steps then reduce to one gain per taxel, $1200 / C_{max}$, which also keeps the
share of a partly covered taxel
([section 2.11](#211-contacts-that-cover-part-of-a-taxel)).

The two steps on a graph, for two taxels under the same force:

<p align="center">
  <img src="images/count-force-count.png" width="900" alt="Count to force with each taxel's formula, then force to standard count with the standard formula">
</p>

Before and after calibration, over all 56 taxels of a sensor (one-line indentation test): at
20 N per taxel, the 10th–90th percentile spread drops from about ±17 % to ±2 %
of the count. These are the points the taxels were fitted on: the ±2 % shows
how well the curves fit, not how well the calibration predicts a later grip.
A repeat session was not run.

<p align="center">
  <img src="images/calibration-before-after.png" width="900" alt="56 taxels before calibration (raw counts with the envelope of the fitted curves) and after (standard counts), every measurement shown">
</p>

> [!NOTE]
> Near saturation the fitted curve is flat, so a small count error becomes a
> large force error. The standard formula is flat there too, so the error on
> the standard count stays moderate, but forces read above the calibrated
> range (or above about 50 N per taxel) should not be trusted.


### 2.10 Comparison of calibration methods

Four methods, applied to the full-pad indentation test (0.6–4.4 N per taxel,
"full-pad data" below) and the one-line indentation test (4–39 N per taxel,
"line data") of the same 56 taxels:

- **M1:** fit on full-pad data, then one gain per taxel so that its curve meets
  the standard curve at 5 N, 545 counts (gain = 545 / fitted count at 5 N);
- **M2:** fit on full-pad data, then count → force → standard count;
- **M3, free-K method:** fit on line data, then count → force → standard
  count;
- **M4, gain method:** fit on line data with $K$ fixed at 6 N, then one gain
  per taxel, $1200 / C_{max}$ (see [section 2.11.2](#2112-gain-method-k-fixed-at-6-n-one-gain-per-taxel-recommended)).

<p align="center">
  <img src="images/calibration-methods-comparison.png" width="900" alt="Full-pad and line measurements before calibration with the envelope of the fitted curves, and after each of the four calibration methods">
</p>

Spread $\sigma$ between taxels, before → after calibration:

| Method | Below 5 N per taxel | Above 5 N per taxel |
| --- | --- | --- |
| M1 | 30 % → 18 %: reduced a little | 13 % → 22 %: increased |
| M2 | 30 % → 10 %: reduced well | 13 % → 19 %: increased |
| M3 | 30 % → 22 %: reduced a little | 13 % → 1 %: reduced well |
| M4 | 30 % → 24 %: reduced a little | 13 % → 2 %: reduced well |

Each method reduces the spread for the loading it was calibrated with, and only
M3 and M4 cover most of the measurement range of the TSF. M4, the gain
method, is the recommended method: 2 % spread above 5 N per taxel, from 4 to 39 N per taxel, and it also
handles contacts that cover part of a taxel
([section 2.11](#211-contacts-that-cover-part-of-a-taxel)). Its limit is the
low force: on full-pad loading, below 5 N per taxel, a 24 % spread is left,
so the first touch is the weak range.

#### 2.10.1 Why full-pad and line data do not match

For the same force per taxel, some taxels read very differently under
full-pad and line indentation:

<p align="center">
  <img src="images/full-pad-vs-line-mismatch.png" width="900" alt="Full-pad and line points with their fitted formulas for three taxels, each with a pad map showing its location">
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

### 2.11 Contacts that cover part of a taxel

An object rarely covers whole taxels: an edge or a small object covers only
part of some of them. With a line indenter pressed halfway between two lines,
each taxel of the two lines reads about half of its count with the indenter on
its own line, at every grip force. The response keeps its shape, and its
ceiling drops with the share of the taxel that the contact covers:

$$
c(F) = C\,\frac{F}{F + K}, \qquad C = C_{max}\,\frac{S_{covered}}{S_{taxel}}
$$

Here $F$ is the force the taxel would carry if the contact covered all of it,
and $K$ is the taxel's own half-force, unchanged by the partial cover: only
the ceiling drops. Halfway between two lines, the shares
of the two taxels add up to about 1 (median 1.02).

#### 2.11.1 Why count → force → standard count is not exact

The conversion of [section 2.9](#29-convert-the-taxel-response-to-a-standard-response)
assumes that the load covers the whole taxel. If the covered surface were
known, the taxel curve could be scaled by $S_{covered}/S_{taxel}$, but for an
unknown object it is not. Step 1 therefore reads the count on the full-cover
curve and finds a force far below the real one. Step 2 converts that force to
a standard count, which differs from the count a standard taxel covered the
same way would give. Example for a taxel of line 1 under 10 N per taxel
width, with 50 % and 25 % of its surface loaded:

<p align="center">
  <img src="images/partial-cover-conversion.png" width="900" alt="A taxel of line 1 under 10 N. 50 % loaded: it reads 263 counts, step 1 reads them on the full-cover curve as 3.2 N, step 2 gives 419 instead of 375, +12 %. 25 % loaded: 132 counts, 1.4 N, 222 instead of 188, +19 %">
</p>

The smaller the loaded share, the larger the error.

The two steps cancel only if the taxel curve has the same shape as the
standard one, $K$ = 6 N: with the gain method ($K$ fixed at 6 N, M4), the same
example gives exactly 375 and 188 counts ([section 2.11.2](#2112-gain-method-k-fixed-at-6-n-one-gain-per-taxel-recommended)). A taxel with a larger $K$ overstates the covered
share, and one with a smaller $K$ understates it
([section 2.11.3](#2113-comparison-on-contacts-between-two-lines), figure,
left).

#### 2.11.2 Gain method: K fixed at 6 N, one gain per taxel (recommended)

Fit each taxel with $K$ fixed at the standard 6 N and only $C_{max}$ free (the
gain method, M4 in [section 2.10](#210-comparison-of-calibration-methods)). The two steps of
section 2.9 then give the right standard count for any covered share.

Write $h(F) = F/(F + 6)$. A taxel fitted with $K$ = 6 N reads
$C_{max}\,h(F)$ when it is fully covered, and $u\,C_{max}\,h(F)$ when a share
$u$ of it is covered:

1. **Count → force:** step 1 finds the force $F'$ whose full-cover count
   equals the reading: $C_{max}\,h(F') = u\,C_{max}\,h(F)$, so
   $h(F') = u\,h(F)$. $F'$ is not the real force, but $h(F')$ is exactly
   $u$ times $h(F)$.
2. **Force → standard count:** $c_{std} = 1200\,h(F') = u \cdot 1200\,h(F)$,
   which is the count of a standard taxel covered by the same share $u$.

Both steps use the same $h$, so the wrong force of step 1 cancels in step 2.
With another $K$, step 1 gives $h_K(F') = u\,h_K(F)$ but step 2 uses $h_6$,
and $h_6(F') \ne u\,h_6(F)$. The same example as in section 2.11.1, with the
taxel fitted with $K$ = 6 N:

<p align="center">
  <img src="images/partial-cover-conversion-k6.png" width="900" alt="A taxel of line 1 fitted with K = 6 N under 10 N. 50 % loaded: it reads 312 counts, step 1 gives 2.7 N, step 2 gives exactly 375 = 50 % of 750. 25 % loaded: 156 counts, 1.1 N, exactly 188 = 25 % of 750">
</p>

Combined, the two steps reduce to one gain per taxel:

$$
c_{std} = \frac{1200}{C_{max}}\;c
$$

A gain keeps proportions: a taxel covered by half reads half the standard
count, as a standard taxel would. With $K$ fixed, $C_{max}$ has a closed form.
Find the outliers with the free fit of section 2.8, then fit $K$ = 6 N on the
points it keeps: a curve that cannot bend to the taxel would flag the points
where the taxel's own shape differs, not the bad grips.

```python
def fit_gain(F, c):
    h = F / (F + 6)
    return (h @ c) / (h @ h)          # Cmax with K = 6 N

c_std = 1200 / fit_gain(F, c) * c_raw
```

The [TSF static signal calibrator](static_signal_calibrator/README.md#fit-method)
writes the calibration files of both the gain method (`_gain`) and the free-K
method (`_free_k`). They have the same format, with $K$ = 6 in every row of
the gain file, so the code that reads them does not change.

The gain method does not remove the spread of $K$ between the taxels of a
sensor: a taxel whose $K$ differs from the others still bends differently.
The error moves to the full-cover readings, mostly at low force, where M3 had
none.

**Why 6 N.** 6 N is an arbitrary standard, not a property of the sensor.
Fitting every taxel with the same $K$ is a standard way to find its
asymptote $C_{max}$: the gains $1200 / C_{max}$ then all refer to the same
curve. With $K$ free, $C_{max}$ trades off against $K$ and makes a poor
gain.

So the median $K$ of a sensor does not need to be 6 N. On a sensor with a
median $K$ of 3.2 N, the gain method brought the spread between the 8 taxels
of a line from about 20 % down to 1 to 3 % above 8 N per taxel (7 % at
4 N). The median only moves the curve of the whole sensor away from the
standard curve: its standard counts top out below 1200. A force must then be
read with the sensor's own force curve
([section 2.12.1](#2121-estimate-a-force-from-the-standard-count)). The
calibrator reports the median free-fit $K$ for information.

#### 2.11.3 Comparison on contacts between two lines

Same sensor as in section 2.10, indented line by line as in the
[one-line indenter plan](#272-one-line-indenter-recommended), and also halfway
between each pair of lines, at 11 grip forces (4 to 31 N per taxel). Both
methods are fitted on the on-line grips.

<p align="center">
  <img src="images/partial-cover.png" width="900" alt="Left: share after calibration divided by the real share against the covered share, for taxels with K of 3, 4.5, 9 and 12 N, and exact for K = 6 N. Right: between-line taxels, share after calibration against the share in raw counts, M3 coloured by K, M4 on the diagonal">
</p>

In one grip, the 8 taxels of a loaded line (4 per pad, both pads) carry the
same load, so after a perfect calibration they would read the same count. The
spread below is how much they still differ: the standard deviation of their 8
counts divided by their mean, median over all grips.

| | Raw | M3, free K: count → N → standard | M4, gain method |
| --- | --- | --- | --- |
| Spread, indenter on the line (taxels fully covered) | 14 % | 1 % | 3 % |
| Spread, indenter halfway between two lines (taxels half covered) | 18 % | 13 % | 10 % |
| Share after calibration ÷ share in raw counts, halfway (10th / 50th / 90th percentile) | | 0.88 / 1.00 / 1.12 | 1.00 |

Halfway between two lines, the covered share itself differs by about 10 %
between the 8 taxels, so 10 % is the lowest spread a calibration can reach
there. M4 reaches it. M3 adds error on the taxels whose $K$ is far from 6 N,
up to 1.26× the share (median) on those with $K$ above 12 N.

- **M3, free K,** is the most precise when contacts cover whole taxels.
- **M4, the gain method,** costs about 2 % on whole taxels and keeps the
  covered share exact, so it suits objects smaller than a taxel or off the
  taxel grid. Most real objects are, so the gain method is the recommended
  one.

With either method, one standard count still mixes force and covered share:
a small contact pressing hard and a large one pressing lightly can give the
same count.

### 2.12 Apply the calibration file to the sensor counts

To get the standard counts of a sensor at run time, read its calibration file
([README](static_signal_calibrator/README.md#calibration-file)) once, then
for each frame:

1. **Count above baseline:** $m = raw - baseline$. The baseline is the mean
   count of each taxel at rest: fingers open, nothing touching the pads.
   Take it once the counts have settled, and again from time to time to follow
   drift.
2. **Remove the load spread (optional, experimental):** a pressed taxel also
   raises the taxels up to two rows above and below it in the same column
   (about 4 to 12 % of its count on the next row, median 8 %). The calibrator measures these shares on the line grips and
   writes them in each row of the file (`S_m2`, `S_m1`, `S_p1`, `S_p2`: the
   share of the taxel 2 rows up, 1 up, 1 down, 2 down that this taxel also
   reads). In a column, the count $m_r$ read on row $r$ is its own count $c_r$
   plus its shares of the own counts of its neighbours:

   $$m_r = c_r + S_{m2}\,c_{r-2} + S_{m1}\,c_{r-1} + S_{p1}\,c_{r+1} + S_{p2}\,c_{r+2}$$

   | Symbol | Meaning |
   | --- | --- |
   | $r$ | Row of the taxel in its column: 0 at the fingertip to 6 at the base of the finger |
   | $m_r$ | Count read on row $r$, above the baseline |
   | $c_r$ | Own count of row $r$: what it reads without the spread of its neighbours (unknown) |
   | $c_{r-2}$, $c_{r-1}$, $c_{r+1}$, $c_{r+2}$ | Own counts of the taxels 2 rows up, 1 up, 1 down, 2 down in the same column (0 beyond the pad) |
   | $S_{m2}$, $S_{m1}$, $S_{p1}$, $S_{p2}$ | Load spread of the taxel of row $r$, from the calibration file (`S_m2` … `S_p2`): the share of the own count of the taxel 2 rows up, 1 up, 1 down, 2 down that it also reads |

   Written for the 7 rows of the column, this gives 7 equations with the 7
   own counts $c$ as unknowns ($m = (I + S)\,c$), solved together. So there
   is no need to know which rows are pressed, and the spread of the spread is
   not removed twice. For example, with rows 2 and 3 both pressed to 1000
   counts, 10 % spread on the next row and 2 % two rows away, both rows read
   1100. Solving gives back 1000 on each. Subtracting the shares of the counts
   read would give 975, because these counts already hold spread. Set any $c$
   below 0 (noise) to 0. Under a single line, the line taxels keep their
   count, so the fitted $C_{max}$ and $K$ still apply. Spread between the
   taxels of a row is not removed: it stays in the gains.

   The removal assumes that the spread adds the same way to a row that is
   itself loaded. This is checked only for rows that are not loaded (one
   line pressed): it could remove a light contact next to a strong one. Two
   adjacent lines at different known loads would check it. Until then, the
   removal is off by default in `calibrated_counts.py`
   (`to_standard(..., spread=True)` to use it).

   <p align="center">
     <img src="images/load-spread-removal.png" width="440" alt="Taxel grid of one pad with line 3 pressed: rows 2 and 4 read 6 to 13 % of the line count, rows 1 and 5 up to 2 %; after the load spread is removed, rows 1, 2, 4 and 5 read 0 %">
   </p>
3. **Standard count:** the two steps of
   [section 2.9](#29-convert-the-taxel-response-to-a-standard-response) in
   one expression:

   $$c_{std} = 1200\,\frac{K\,c}{K\,c + 6\,(C_{max} - c)} \qquad (0 \le c \le C_{max})$$

   With the recommended `_gain` file ($K$ = 6 N), this is the gain
   $1200\,c / C_{max}$. Set a $c$ below 0 to 0, and one above $C_{max}$ to
   $C_{max}$.

[calibrated_counts.py](calibrated_counts.py) is a draft of this conversion
in plain Python, written to port line for line to C:

```python
from calibrated_counts import load_calibration, Baseline, raw_counts, to_standard, standard_to_force

cal = load_calibration("tsf_calibration_TSF-XXXXX_gain.csv")
base = Baseline()
for frame in frames_at_rest:          # about 0.5 s, fingers open
    base.add(raw_counts(frame))
baseline = base.value()

c_std = to_standard(raw_counts(frame), baseline, cal)   # 56 values, pad 0 first
force = [standard_to_force(c, cal) for c in c_std]      # N, see 2.12.1
```

For C or C++, the `.inc` file written by the calibrator holds the same table
as a `SensorCalibration` initialiser, followed by the load spread as a
`float [2][28][4]` array.

#### 2.12.1 Estimate a force from the standard count

The standard count follows the standard curve $1200\,F/(F + 6)$ only on a
sensor whose median $K$ is 6 N. To estimate the force on a taxel, use the
force curve of the calibration file instead. It is one curve
$C_s\,F/(F + K_s)$, fitted by the calibrator to all the standard counts of
the sensor (line `# force_curve:` of the CSV, comment of the `.inc`):

$$F = K_s\,\frac{c_{std}}{C_s - c_{std}}$$

The table compares this with two other ways to get the force, on the points
of the sensor with a median $K$ of 3.2 N (its force curve: $C_s$ = 1043,
$K_s$ = 3.54 N). Median error:

| Force from | 4 N | 10 N | 20 N | 31 N |
| --- | --- | --- | --- | --- |
| Standard count, standard curve (1200, 6 N) | +24 % | +13 % | −15 % | −32 % |
| Standard count, force curve of the sensor (recommended) | −3 % | +4 % | +1 % | −3 % |
| Raw count, each taxel's own $C_{max}$ and $K$ (free-K file) | −5 % | +8 % | −1 % | −2 % |

The force curve has no bias, but each taxel still scatters by about ±20 %,
more near saturation. The taxel's own free-K formula scatters by about
±10 %, but it works from the raw count, not the standard count. Each of them
is valid only for a contact that covers the whole taxel: a partly covered
taxel reads a smaller force. With the free-K file, the force curve is close
to the standard curve.
