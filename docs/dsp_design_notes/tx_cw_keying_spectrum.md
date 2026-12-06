# CW keying sidebands and ARRL's Clean Signal Initiative

Status: implemented 2 November 2026. `cw.c` keys with DL1YCF's 9 ms ramp,
`tx_pipeline.c` drives CW at the power ceiling instead of limiting it,
`make test-cw-shape` checks the transmitted spectrum against the mask on
the bench, and `tools/cw_shape.py` measures a CW signal off the air; §8
is a worked example on W1AW. §4 has a figure of the CW maxibitx is
designed to send and of what the bench measures, against the CSI mask and
DL1YCF's limits. §9 traces the signal stage by stage, from the envelope to
the PA, and names everything that widens it. Two of the three software
contributors it found were fixed on 6 December 2026: `vfo.c`'s sine
table, and the sideband zero, now that `tx_pipeline.c`'s bandpass
chooses the sideband itself. Not yet
measured on the air: the sBitx's real RF, through its power amplifier
(§7).

## 1. The goal

ARRL's Clean Signal Initiative (CSI) sets benchmarks for transmitted
signal quality, and the ARRL lab now tests new radios against them. CW is
one of the benchmarks: how far a keyed signal's sidebands, the key clicks,
spread from the carrier. The panel's finer spectrum (`rigctl_panel.py`'s
longer FFT) made the difference between stations easy to see, and raised
the question of where maxibitx stands.

The goal of this change is for maxibitx's CW to meet the CSI mask at the
speed ARRL tests, 40 WPM, at every power setting, and to be able to show
it: on the bench, every time the tests run, and off the air, on a real
signal.

## 2. The CSI mask

From ARRL's May 2024 *QST* article (reference 1), the CW mask has three
points:

| Mask column "Attenuation Bandwidth" | Level |
| --- | --- |
| 180 Hz | −20 dBc |
| 300 Hz | −40 dBc |
| 675 Hz | −60 dBc |

The article sums it up as clicks "down to at least 60 dB with a bandwidth
of 675 Hz or less". From a summary of the April 2026 launch article
(reference 3): the CW test is made at 40 WPM, with QSK on, at **every
rise-time setting the radio offers**, and a radio earns a Gold badge for
meeting all three CSI benchmarks, Silver for two and Bronze for one. The
April 2026 article itself (reference 2) could not be read for this note,
and neither the resolution bandwidth nor the detector ARRL uses is stated
in what was read.

**Two readings.** The figures can be read as offsets from the carrier
(−60 dBc 675 Hz away) or as total bandwidths (−60 dBc 338 Hz either side).
The articles' own words, "bandwidth" and "Attenuation Bandwidth", point to
the second, and it is the one DL1YCF uses (§3). This note and both tools
use it, the stricter of the two:

| Beyond, either side of the carrier | Level |
| --- | --- |
| 90 Hz | −20 dBc |
| 150 Hz | −40 dBc |
| 338 Hz | −60 dBc |

A transmitter that meets it meets the offset reading with room to spare.

## 3. DL1YCF's ramp

DL1YCF (Christoph van Wüllen, author of piHPSDR) designed a CW ramp for
this mask (reference 4, `src/transmitter.c`, `init_dl1ycf_ramp()`). It
rises from 0 to 1 over the ramp's width as a straight line plus five sine
terms, y = 0 to 1 along the ramp:

```
ramp(y) = y − 0.12182865361171612 sin(2πy) − 0.018557469249199286 sin(4πy)
            − 0.0009378783245428506 sin(6πy) + 0.0008567571519403228 sin(8πy)
            + 0.00018706912431472442 sin(10πy)
```

He optimised the coefficients against the spectrum of a string of dots,
"the maximum peak strength at frequencies with a distance to the carrier
that is larger than an offset", for the mask as read in §2, plus three
tighter limits of his own: −80 dBc beyond 600 Hz, −100 beyond 900 and −120
beyond 1200. The width he gives depends on speed: 7 ms for 5–15 WPM, 8 ms
for 16–32 and 9 ms for 33–40. piHPSDR's default is 9 ms. It starts from
VE3NEA's ramp, the integral of a 4-term Blackman-Harris window.

## 4. The ramp alone

A string of dots at 40 WPM, shaped by each ramp with nothing else in the
path: the strongest line beyond each offset, in dBc. A bold figure misses
its limit.

| Ramp | >90 Hz (−20) | >150 (−40) | >338 (−60) | >600 (−80) | >900 (−100) | >1200 (−120) |
| --- | --- | --- | --- | --- | --- | --- |
| maxibitx until now: rising half of a Blackman-Harris window, 5 ms | −23.6 | **−30.2** | **−49.4** | **−64.7** | **−77.0** | **−82.9** |
| the same shape stretched to 9 ms | −25.5 | **−36.1** | −60.5 | **−77.1** | **−86.3** | **−92.8** |
| VE3NEA, integrated Blackman-Harris, 9 ms | −24.5 | **−32.5** | −70.9 | −129.8 | −134.0 | −143.6 |
| DL1YCF, 9 ms | −30.2 | −45.1 | −61.7 | −99.2 | −111.5 | −123.3 |

Only DL1YCF's meets every limit, as he says it does. The shape matters as
much as the length: the old shape stretched to 9 ms still misses at
150 Hz by 4 dB. Under the offset reading of §2, the old 5 ms ramp passed,
with 3.5 dB to spare at 300 Hz; that reading, used before this note, made
the old ramp look adequate.

**The signal maxibitx is designed to send, and what the bench sends.**
Both are 40 WPM dots against the CSI mask and DL1YCF's own tighter limits.

- **Above, the design.** The dots are keyed with `cw.c`'s envelope,
  DL1YCF's 9 ms ramp, walked a table step a sample as `cw.c` walks it.
- **Below, the bench.** The same dots go through the radio's whole
  transmit chain, as `test-cw-shape` measures it (§5): `cw.c`, the tone
  oscillator, `tx_pipeline.c`'s one-sided filter, shift to the IF and
  limiter, at full power.

![The CW maxibitx is designed to send, and what the bench measures, against the CSI mask and DL1YCF's limits](tx_cw_keying_mask.png)

**The design: every line is clear of both masks.**

| | CSI 90 Hz | CSI 150 Hz | CSI 338 Hz | DL1YCF 600 Hz | DL1YCF 900 Hz | DL1YCF 1200 Hz |
| --- | --- | --- | --- | --- | --- | --- |
| margin | 10.2 dB | 2.6 dB | 1.7 dB | 19.2 dB | 11.5 dB | 3.3 dB |

The figure counts the line at exactly 150 Hz, as the bench test does
(§5), so its margin there is 2.6 dB rather than the 5.1 dB the table's
−45.1 gives.

**The bench: inside the CSI mask, but not inside DL1YCF's limit beyond
1200 Hz.**

| | CSI 90 Hz | CSI 150 Hz | CSI 338 Hz | DL1YCF 600 Hz | DL1YCF 900 Hz | DL1YCF 1200 Hz |
| --- | --- | --- | --- | --- | --- | --- |
| margin | 10.6 dB | 2.9 dB | 1.8 dB | 16.6 dB | 0.2 dB | **−12.2 dB** |

- **At the CSI points it matches the design.** The keying, which is what
  the CSI mask is about, comes through the chain unchanged: the figures
  there are within half a dB of the design's.
- **Beyond 900 Hz it stands above the design.** −100.2 dBc at +917 Hz,
  where the design is below −111.5, and −107.8 dBc at 1200 Hz, against
  the design's −123.6. What's left is the limiter trimming each element
  by 0.005 dB (§9.3). Single precision isn't a cause.
- **Two contributors are gone,** both fixed on 6 December 2026 (§9.3):
  - `vfo.c`'s third harmonic, at +1397.5 Hz and −86.8 dBc, which missed
    DL1YCF's 900 and 1200 Hz limits by 13.2 and 33.2 dB;
  - the sideband zero, which left −88.1 dBc at −724 Hz.
- **All of it is far below the CSI mask.** The codec's and the power
  amplifier's own floors are likely higher still. The sBitx's RF, after
  its power amplifier, is still to be measured (§7).

`tools/cw_mask_figure.py` draws the figure, the design from `cw_shape.py`'s
ramp and the bench from `test-cw-shape --csv`:

```
make test-cw-shape && ./test-cw-shape --csv cw_bench.csv
python3 tools/cw_mask_figure.py --bench cw_bench.csv docs/dsp_design_notes/tx_cw_keying_mask.png
```

## 5. What the radio sends

`make test-cw-shape` (`src/cw_shape_test.c`) measures the radio's own
signal rather than a ramp on its own: a dot paddle held on the iambic
keyer, keyed through `key_input.c`, `keyer.c` and `cw.c` one sample at a
time as `sound.c` does, then through `tx_pipeline.c` — its 300–3000 Hz
filter, which also chooses the sideband, shift to the IF and limiter — to
the IF the codec
is given. The spectrum is taken over 2.7 s with a 7-term Blackman-Harris
window and normalised to the carrier.

At 40 WPM, before and after:

| | >90 Hz (−20) | >150 (−40) | >338 (−60) |
| --- | --- | --- | --- |
| before, full power | −23.1 | **−26.4** | **−49.7** |
| before, 20 dB below full power | −22.8 | **−26.0** | **−49.0** |
| DL1YCF ramp, CW still limited, full power | −30.6 | −42.9 | −61.8 |
| DL1YCF ramp, CW still limited, 20 dB below | −32.1 | **−39.2** | **−55.4** |
| as built, full power | −30.6 | −42.9 | −61.8 |
| as built, 10 and 20 dB below | −30.6 | −42.9 | −61.8 |

**The limiter.** Until now, reduced POWER lowered the limiter's ceiling
and let the limiter pull the unit-amplitude CW down to it. The limiter's
gain recovers during each space and has to come down again, over its
2 ms attack, on every rise, so it reshapes every element. With the old
ramp that hid behind the ramp's own sidebands; with DL1YCF's it cost
almost 5 dB at 338 Hz at 20 dB below full power, enough to miss the
mask. Now `tx_pipeline.c` scales CW's input by the ceiling, on the drive
side of the limiter (`docs/00_intro.md` §7, "Setting
power"), so a key-down carrier sits exactly at the ceiling and the
limiter all but never acts on CW: §9.3 finds it trims the filter's
overshoot on each edge by 0.005 dB. The spectrum is the same at every
power. The
drive follows a POWER change over 20 ms, so moving the slider during an
element doesn't click, and while it falls the limiter still holds the
ceiling.

**Reading the numbers.**

- At 40 WPM the dot rate puts a line at exactly 150.0 Hz. The test counts
  it as beyond 150 Hz, the cautious choice; without it the figure is
  −45.3 dBc, matching §4. The margins as built are 10.6, 2.9 and 1.8 dB.
- Beyond 600, 900 and 1200 Hz the figures are −96.6, −100.2 and −107.8
  dBc: far below the CSI mask, inside DL1YCF's −80 and −100, outside his
  −120. §9 traces every contributor. Until 6 December 2026 all three were
  −86.8 dBc, from `vfo.c`'s third harmonic, and with that fixed −88.1,
  −100.5 and −108.0, from the sideband zero and the limiter (§9.3).
- At 20 WPM the margins are 10.3, 11.4 and 7.5 dB. At 60 WPM the 338 Hz
  point misses by 2 dB (−58.0 dBc): a dot there is 20 ms, almost all
  ramp, and DL1YCF's widths stop at 40 WPM. ARRL tests at 40.

## 6. Decisions

- **9 ms at every speed** (Mike, 2 November 2026). ARRL tests at every
  rise-time setting a radio offers, so one fixed ramp that passes at
  40 WPM is the safe choice. DL1YCF's 7 and 8 ms for slower speeds would
  sound a little crisper and pass too, but would be more settings for
  ARRL to test.
- **The old ramp is replaced, not kept as an option**, for the same
  reason.
- **CW is driven at the ceiling**, not limited to it (§5).

What the 9 ms ramp costs:

- Each element reaches 50% 4.5 ms after key-down, where the old ramp took
  3.3 ms. The 1:1 weighting needs no correction: the ramp crosses 50%
  halfway up whichever way it is read, so the old 150-sample hold on each
  fall is now 0.
- A mark shorter than 9 ms never reaches full output and comes out
  shorter. A dot is 9 ms at 133 WPM; only a very quick tap on a straight
  key is affected.
- The sidetone is the same signal and has the same softer edges.

## 7. Checking it

**On the bench**, `make test` runs `test-cw-shape` with the rest:

```
make test-cw-shape && ./test-cw-shape
```

It fails if the 40 WPM signal misses the mask at full power or at 10 or
20 dB below.

**Off the air**, `tools/cw_shape.py` measures any CW signal maxibitx can
hear, from the I/Q stream:

```
python3 tools/cw_shape.py --host sbitx.local               # strongest signal near the dial
python3 tools/cw_shape.py --host sbitx.local --offset 420 --plot sig.png
```

It reports, for each mask point on each side, the strongest level and
where it is, with a verdict:

- PASS when it is below the limit;
- "can't tell" when it is within 6 dB of the noise, since a sideband and
  the noise in the same bin add;
- "another signal?" when something stronger than −20 dBc lies past
  338 Hz, which is most likely a neighbouring station;
- FAIL otherwise.

Before that, it looks for other stations by symmetry. Keying sidebands
come in mirrored pairs, so a peak beyond 150 Hz that stands 10 dB above
the same offset on the carrier's other side, and 6 dB above the noise,
is another station whatever its level: it is named and left out of the
mask. The carrier the levels are referred to is the strongest peak
within 150 Hz, not the strongest in view, which can be a neighbour.

It also reports:

- the carrier's signal-to-noise and how far down the noise lets it see;
- speed and weighting, from an envelope within 100 Hz of the carrier. A
  mark starts at 60% and ends at 40% of the key-down level, so a fade
  doesn't split it, and the dot length is found by clustering the marks'
  lengths, so a stray fragment isn't taken for a dot;
- where the sidebands come from: 43 ms frames inside long elements (kept
  10 ms clear of the edges), on the edges, and in the gaps, compared by
  their medians at 150, 338 and 600 Hz. Keying sidebands are only on the
  edges; phase noise or hum, the transmitter's or the receiver's, is
  there in steady key-down too;
- rise and fall times, 10–90%, and chirp, from the widest envelope (up to
  1200 Hz) that is 26 dB above the noise and clear of other stations,
  with that filter's own rise time beside them, or left out when the
  signal is too weak.

Its spectrum is held at its peak over frames of 5.9 Hz bins, so its
numbers are close to the bench test's but not the same measurement, and
not ARRL's. Fading and noise limit what an off-air signal can show. In
the simulation, the 338 Hz point needed the carrier about 65 dB above
the noise in 2.5 kHz to read PASS (−60 to −61 dBc); at 55 and 60 dB it
said "can't tell".

`--simulate` measures a synthetic signal instead, to check the tool and to
show the difference this change makes:

```
python3 tools/cw_shape.py --simulate bh5 --plot before.png       # the old ramp
python3 tools/cw_shape.py --simulate dl1ycf --plot after.png     # cw.c now
```

At 40 WPM and 90 dB SNR these read −23.0, −27.0 and −49.6 dBc for the old
ramp and −30.5, −43.4 and −62.4 dBc for the new one, within a dB of the
bench test.

**The sBitx's own RF** is what ARRL measures, after the codec, the
mixer and the power amplifier, and it is still to be measured. The sBitx
can't hear itself, since receive is muted in transmit. The plan:

1. Key the sBitx into a dummy load, at 40 WPM dots from the keyer.
2. Couple a small sample of its output into the zBitx running maxibitx,
   enough for a strong signal but well below overload. `cw_shape.py`
   prints the stream's peak; keep it below −6 dBFS, or the receiver's own
   distortion shows as splatter.
3. Run `cw_shape.py` against the zBitx, at full power and at reduced
   POWER.

A power amplifier that compresses, or a supply that sags, reshapes the
envelope and shows here as wider sidebands than §5's. The same
measurement on other stations' signals, from the panel's spectrum, is a
way to compare. §8 does that for one.

## 8. A worked example: W1AW off the air

W1AW was strong on 23 November 2026, and is a station many operators
know, so it made a good first real signal for `cw_shape.py`. Mike ran
the tool four times between about 15:40 and 16:15 local time. The first
run, before the changes below, wasn't saved; the other three were, and
the figures here are those recordings replayed with the tool as it now
stands (`--replay`).

### What it measured

The worst level beyond each mask point, either side of the carrier, in
dBc. A bold figure fails; "?" is "can't tell", within 6 dB of the
noise.

| Run | SNR in 2.5 kHz | Noise reaches | >90 Hz (−20) | >150 Hz (−40) | >338 Hz (−60) | Speed | Rise / fall, 10–90% |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 15:54 | 31.3 dB | −44.1 dBc | −26.9 | **−30.6** | −38.7 ? | 17.2 WPM | 3.29 / 2.68 ms |
| 16:02 | 41.2 dB | −51.2 dBc | −27.8 | **−34.1** | **−41.9** | 16.3 WPM | 2.28 / 2.23 ms |
| 16:13 | 34.3 dB | −46.5 dBc | −31.5 | **−37.5** | −44.4 ? | 16.3 WPM | 2.55 / 2.42 ms |

- **90 Hz passes** in every run, by 7 to 12 dB.
- **150 Hz fails** in every run, on both sides, by 2.5 to 9.4 dB, and
  each failing figure stands about 9 to 17 dB above the noise, so it is
  the signal and not the noise.
- **338 Hz fails by 18 dB** in the one run strong enough to see it
  (16:02, 9 dB above the noise there). In the other two the noise is
  higher than anything a clean signal would show, so the tool can't tell.
- Nothing beyond 600 Hz stands clear of the noise in any run.

The tool named and set aside two other stations, at −1494 Hz and
+885 Hz, each with nothing like it on the other side of the carrier.
Chirp was within a hertz.

### Keying, not phase noise

The steady-against-edges check at 150, 338 and 600 Hz. Its figures are
medians of 43 ms frames in 23 Hz bins, a different measure from the
peak-held mask figures above, so they compare with each other, not with
the mask:

| Run | | 150 Hz | 338 Hz | 600 Hz |
| --- | --- | --- | --- | --- |
| 15:54 | steady / edges / gaps | −47.9 / **−26.1** / −48.9 | −48.8 / −45.9 / −47.4 | −47.8 / −47.4 / −49.3 |
| 16:02 | steady / edges / gaps | −52.4 / **−25.8** / −58.6 | −58.8 / **−49.2** / −58.2 | −58.3 / −55.0 / −59.0 |
| 16:13 | steady / edges / gaps | −49.8 / **−25.6** / −52.6 | −52.4 / **−47.6** / −52.8 | −53.0 / −51.4 / −53.0 |

At 150 Hz the edges are 22 to 27 dB above steady key-down, and steady
key-down is within 1 to 6 dB of the gaps. At 338 Hz the edges stand
10 dB (16:02) and 5 dB (16:13) above steady key-down, which matches the
gaps. The sidebands are on the edges only: they are W1AW's keying, not
phase noise or hum at either end, and not this receiver.

### The edge

Averaging each run's edges (elements over 35 ms long, aligned on their
50% point, the median in the envelope the tool timed them in: 600 Hz,
or 1200 Hz at 16:13) gives the strongest run's rise as:

- 2% to 85% of full in about 3 ms (−1.5 to +1.5 ms about the 50% point);
- then a slow creep: 86% at +2 ms, 93% at +8 ms, 95–96% from +12 ms on.

Its fall goes from 90% to 2% in under 4 ms, with no tail. So the shape
is a fast edge with a corner at the top, and the corner, more than the
2–3 ms rise, is the likely source of the energy at 338 Hz. The 16:13
run shows the same fast edge, reaching full in about 8 ms. The 15:54
run's elements were fading, and its averaged rise never settles above
90%; its 150 Hz figure, the worst of the three, is likely inflated by
that.

For scale, the tool's own synthetic signals at W1AW's speed (16.3 WPM,
90 dB SNR):

| Ramp | Rise, 10–90% | >150 Hz | >338 Hz |
| --- | --- | --- | --- |
| maxibitx's old 5 ms Blackman-Harris ramp | 2.34 ms | −37.4 | −57.1 |
| DL1YCF's 9 ms ramp, `cw.c` now | 4.94 ms | −54.7 | −72.5 |
| W1AW, 16:02 | 2.28 ms | −34.1 | −41.9 |

W1AW's rise time is about that of the ramp maxibitx replaced, and its
150 Hz figures are within 3 dB of it. Its 338 Hz figure is 15 dB worse,
which fits the corner at the top of its edge. DL1YCF's ramp
passes at this speed with about 15 and 12 dB to spare.

### How far to trust it

- **It is one off-air path.** Fading moves the level of a whole element
  over tens of milliseconds, which puts energy within a few hertz of the
  carrier, not at 150 Hz, and multipath smears an edge, which would make
  it look softer, not harder. Neither explains a 150 Hz failure. A fade
  during an edge can still raise a figure, as in the 15:54 run.
- **It isn't ARRL's measurement.** The tool holds 5.9 Hz bins at their
  peak; ARRL's resolution bandwidth and detector are not stated in what
  was read (§2). The comparison with the synthetic ramps uses the same
  tool, so that part holds whatever the measurement's offset.
- **It is at 16–17 WPM, not ARRL's 40.** At 40 WPM there are more than
  twice as many edges a second, so the same edges would put more energy
  into the sidebands, not less.
- **The noise limits what it can show.** The peak-held noise sits at
  about −(SNR + 10 to 13) dBc, with SNR the carrier's in 2.5 kHz. So
  seeing −60 dBc at all takes about 50 dB SNR, and seeing a clean
  signal's sidebands below the mask, with room for a PASS, 60 to 65 dB. W1AW at
  31 to 41 dB could show a failure at 338 Hz only where it was gross,
  and in one run it was.

So, as received here, W1AW's CW misses the CSI mask at 150 Hz in every
run, and at 338 Hz by 18 dB where the signal was strong enough to tell.
The sidebands are its keying edges.

### What it taught the tool

The first runs found three faults in `cw_shape.py`, each fixed before
the figures above were taken:

- **Neighbours.** Its first rule took a valley between the carrier and
  a peak as the sign of another station, which also flagged a clean
  signal's own sidelobes. Another station is now a peak with no mirror
  image on the carrier's other side, and levels are referred to the
  carrier within 150 Hz rather than to the strongest peak in view.
- **Speed.** A fading signal read 248 WPM: noise hovering about the 50%
  point split elements into fragments a few milliseconds long, and the
  shortest was taken for a dot. Hysteresis (60% on, 40% off) and finding
  the dot by clustering the marks' lengths read the same recording as
  17.2 WPM.
- **Where the sidebands come from.** Nothing told keying sidebands from
  phase noise or the receiver's own floor; the steady-against-edges check
  was added for that, using medians so one stray frame can't skew it.

## 9. From the envelope to the PA, stage by stage

The signal is traced from `cw.c`'s envelope to the samples handed to the
codec, and then through models of what follows. The aim is to name
everything that widens the keyed signal beyond the design of §3 and §4.

`tools/cw_chain_study/cw_chain_trace.py` does this. It is a Python model
of the C, line for line, that can switch each stage between how it is
built and an ideal version. As built, it gives the same figures as
`test-cw-shape` at all six limits, at the same frequencies, within
0.3 dB (`--check`). It can also model `vfo.c` and `tx_pipeline.c` as they
were before the fixes of 6 December 2026 (§9.3), which is what this trace
first found. Everything here is 40 WPM dots at full power,
measured as `test-cw-shape` measures: 0.37 Hz bins, the strongest line
at or beyond each offset.

### 9.1 The chain

**In software**, all at 96 kHz:

1. **`cw.c`, the envelope.** DL1YCF's 9 ms ramp, a table of 865 doubles,
   walked one step a sample toward the key.
2. **`vfo.c`, the tone.** A numerically controlled oscillator at the
   pitch, 698.73 Hz. It has a 16-bit phase and a quarter-wave table of
   16,385 Q30 entries.
3. **`cw_get_sample()`.** The tone times the envelope, in double
   precision.
4. **`sound.c`.** The sample is cast to `float` for the pipeline.
5. **`tx_pipeline.c`:**
   - drive set to the limiter's ceiling;
   - overlap-save, N = 2048, L = 1024;
   - `fft_filter.c`'s 300–3000 Hz bandpass, Kaiser β = 5, 1025 taps,
     designed one-sided, so it also keeps one sideband. Until 6 December
     2026 it was designed for a real signal (both sidebands) and followed
     by the sideband zero, which cleared the negative-frequency bins;
   - a 467-bin rotation that puts the tone on the 22,589.4 Hz IF;
   - the inverse FFT, a sign flip on odd blocks, and twice the real part;
   - the limiter: 2 ms look-ahead and attack, 250 ms release.
6. **`sound.c` again.** Scaled by the band's scale and the calibration
   into the codec's 32-bit right channel. On 40 m at 10 W that is about
   −32 dBFS.

**In hardware:**

7. **The codec.** The WM8731's DAC, and its headphone amplifier
   (`Master` right, 95) driving the exciter.
8. **The two mixers.** Mixer 2 with clk1 at `bfo_freq`, the 40 MHz
   crystal filter, then Mixer 1 with clk2. Both clocks come from the
   si5351.
9. **The PA.** Fixed gain, and its supply.
10. **The band low-pass filter and the T/R relays.**

### 9.2 What each software stage adds

| Stage | >90 | >150 | >338 | >600 | >900 | >1200 |
| --- | --- | --- | --- | --- | --- | --- |
| *limits* | *−20* | *−40* | *−60* | *−80* | *−100* | *−120* |
| 0. the design: the ramp on a complex tone | −30.6 | −42.9 | −61.8 | −99.2 | −111.6 | −123.6 |
| 1. the ramp on an ideal sine (real audio) | −30.6 | −42.9 | −61.8 | −92.3 | −111.6 | −123.6 |
| 2. + `vfo.c`'s oscillator before the fix | −30.6 | −42.9 | −61.8 | **−86.8** | **−86.8** | **−86.8** |
| 3. + the float cast | −30.6 | −42.9 | −61.8 | **−86.8** | **−86.8** | **−86.8** |
| 4. the pipeline: ideal sine, double, no limiter | −30.6 | −42.9 | −61.8 | −88.3 | −106.9 | **−113.4** |
| 5. the same in single precision | −30.6 | −42.9 | −61.8 | −88.3 | −106.9 | **−113.4** |
| 6. + the limiter | −30.6 | −42.9 | −61.8 | −88.1 | **−100.8** | **−108.1** |
| 7. as built before the fix: old `vfo.c`, single, limiter | −30.6 | −42.9 | −61.8 | **−86.9** | **−86.9** | **−86.9** |
| 8. `vfo.c` corrected, the sideband zero still | −30.6 | −42.9 | −61.8 | −88.1 | **−100.8** | **−108.1** |
| 9. ideal sine, the sideband chosen by the filter, no zero | −30.6 | −42.9 | −61.8 | −99.2 | −111.6 | −123.6 |
| 10. as 6, CW driven 0.1 dB under the ceiling | −30.6 | −42.9 | −61.8 | −88.3 | −106.9 | **−113.4** |
| 11. all three fixes | −30.6 | −42.9 | −61.8 | −99.2 | −111.6 | −123.6 |
| 12. **as built now**: `vfo.c` corrected, one-sided filter | −30.6 | −42.9 | −61.8 | −96.6 | −100.2 | **−107.8** |

A bold figure misses its limit. Row 1 counts the real tone's mirror image
at −698.7 Hz: its own keying sidebands reach across 0 Hz, 700 Hz below the
carrier. The pipeline has to remove them, and row 9 shows it can.

![maxibitx CW, stage by stage: the design, as built, and with the fixes](tx_cw_chain_trace.png)

**Nothing changes the CSI figures.** Every stage leaves the 90, 150 and
338 Hz points where the design puts them. Everything below happens beyond
600 Hz, where only DL1YCF's own limits apply.

### 9.3 The three contributors in software

**1. `vfo.c`'s sine table: the third harmonic. Corrected on 6 December
2026.** The tone's third harmonic was at −86.8 dBc. The shift to the IF
put it two pitches above the carrier, at +1397.5 Hz. Two small errors in
the table caused it:

- **The table's scale.** The table was built as sin(π/2 · i / 16385) for
  i = 0 to 16384, so a quarter wave spanned 16,385 steps where the phase
  gives it 16,384. Each quadrant's sine ran slightly slow, and the error
  reset at each quadrant boundary.
- **The mirror.** The second and fourth quadrants were mirrored about
  32767 and 65535 where it should be 32768 and 65536, one count off.

Together they made odd harmonics: the third at −86.8 dBc, the fifth at
−105.9 and the seventh at −97.9, with other spurs up to −119.9 dBc. Only
the third, at 2096 Hz, fell inside the pipeline's 300–3000 Hz bandpass.

`vfo.c` now builds the table over 16,384 steps, rounds each entry to the
nearest Q30 step, and mirrors about 32768 and 65536. Every harmonic is
below −220 dBc. On the bench (`test-cw-shape`) the line at +1397.5 Hz is
gone, the CSI figures are unchanged within 0.1 dB, and beyond 600, 900
and 1200 Hz the figures went from −86.8 dBc to −88.1, −100.5 and −108.0:
row 8, as the model predicted.

The same table serves `rx_audio.c`'s BFO and `sound.c`'s fs/4 mixer. The
mixer reads only the quadrant boundaries, where the old table gave
2³⁰ × sin(π/2 · 16383/16385) and the new one exactly 2³⁰, so the
receiver's level is unchanged to a millionth of a dB. The BFO's sine is
now cleaner too.

**2. The sideband zero. Replaced on 6 December 2026.** This was most of
what lay 600–1300 Hz from the carrier (rows 4 and 5).

- **Why it added lines.** Overlap-save is exact for a filter no longer
  than M = 1025 taps. Clearing the negative bins after the filter is a
  second, brick-wall filter whose response spans the whole 2048-point
  block, so each block's output wrapped around on itself. The error
  repeated with every 1024-sample block and moved with the keying.
- **What it cost.** Lines at −88 to −113 dBc, the strongest below the
  carrier. It wasn't
  the real tone's image: a complex tone, which has no image, shows the
  same (−90.7, −106.9 and −113.4 dBc beyond 600, 900 and 1200 Hz).
- **The fix.** The windowed filter now chooses the sideband.
  `tx_pipeline.c` designs two one-sided bandpasses with `fft_filter.c`'s
  `filter_tune()`: 300 to 3000 Hz above 0 Hz for CW and USB, and the
  same below 0 Hz for LSB, which `filter_tune()` takes as negative band
  edges. The one the signal needs is copied into the filter when the
  sideband changes, and the zero is gone. In the model that alone gives
  the design (row 9). The real tone's image is in the filter's stopband,
  about 146 dB down.
- **On the bench.** Beyond 600 Hz the figure went from −88.1 to
  −96.6 dBc. Beyond 900 and 1200 Hz it barely moved, −100.2 and
  −107.8 dBc, because the limiter's trim (3, below) is now what's left
  there (row 12). In `test-tx-pipeline`, LSB's tone on the USB side
  dropped to −172.7 dB, against a check at −60. SSB voice and DIGITAL go
  through the same filter.

**3. The limiter acting on CW.** With the sideband zero gone, this is all
that is left beyond 900 Hz (rows 9 and 12).

- **Why it acts.** CW is driven at exactly the ceiling (§5). The filter's
  response to each keyed edge overshoots that by about 0.06%, so the
  limiter's gain dips to 0.9994 (−0.005 dB) at the top of each element
  and recovers in the space.
- **What that does.** The dip and recovery on every element are a small
  amplitude modulation at the keying rate. With the one-sided filter they
  lift the far sidebands from the design's −111.6 to −100.2 dBc beyond
  900 Hz, and from −123.6 to −107.8 beyond 1200 Hz. With the old
  sideband zero they added about 6 dB to what it left (rows 5 and 6).
- **The fix.** Drive CW 0.1 dB under the ceiling, and the limiter never
  acts (rows 10 and 11). The cost is 2% of the power.

**Not contributors:**

- single precision: rows 4 and 5 agree to 0.1 dB;
- the float cast, the bin rotation and the sign flip;
- the real tone's image, once the filter chooses the sideband (row 9).

**With all three fixed** (row 11) the samples handed to the codec would be
the design: −30.6, −42.9, −61.8, −99.2, −111.6 and −123.6 dBc, inside the
CSI mask and DL1YCF's limits. `test-cw-shape` could then check DL1YCF's
limits too. Two are done; the limiter's trim is the one left.

### 9.4 After the codec

`cw_chain_trace.py --hardware` takes the design's signal through models of
what follows, one at a time. They show how big each effect could be.
They are not measurements of the sBitx.

| After the codec (models) | >90 | >150 | >338 | >600 | >900 | >1200 |
| --- | --- | --- | --- | --- | --- | --- |
| the design | −30.6 | −42.9 | −61.8 | −99.2 | −111.6 | −123.6 |
| crystal filter, carrier on its centre | −30.6 | −42.9 | −61.8 | −99.1 | −111.4 | −123.1 |
| crystal filter, carrier 1.1 kHz off centre | −30.5 | −42.8 | −61.6 | −98.9 | −111.1 | −122.5 |
| DAC noise at −100 dBc/Hz | −30.6 | −42.9 | −61.8 | −84.3 | −84.3 | −84.3 |
| DAC noise at −110 dBc/Hz | −30.6 | −42.9 | −61.7 | −94.0 | −94.0 | −94.0 |
| DAC noise at −120 dBc/Hz | −30.6 | −42.9 | −61.8 | −96.8 | −104.2 | −104.2 |
| PA compressing 0.5 dB at key-down | −30.2 | −41.3 | −63.0 | −98.9 | −112.4 | −124.3 |
| PA compressing 1 dB | −29.9 | −40.1 | −63.9 | −99.0 | −113.0 | −124.9 |
| PA compressing 2 dB | −29.6 | **−39.0** | −64.4 | −98.0 | −113.5 | −125.5 |
| PA gain halved at 3% of key-down | −29.9 | −41.0 | −60.6 | −84.9 | −100.1 | −120.6 |
| supply sagging 1%, 10 ms | −30.5 | −42.8 | −61.7 | −98.0 | −108.9 | −124.6 |
| supply sagging 3%, 10 ms | −30.5 | −42.7 | −61.5 | −95.9 | −105.2 | −115.0 |

**The DAC's noise.**

- **What the datasheet gives.** The WM8731 specifies its headphone output
  at 97 dB SNR, A-weighted, typical, at 3.3 V and 48 kHz, over
  20 Hz–20 kHz. Its line output is 98 dB at 96 kHz (reference 6). That is
  about −140 dBFS in 1 Hz.
- **How hard maxibitx drives it.** On 40 m at 10 W the samples are about
  5.6 × 10⁷ of 2.1 × 10⁹, or −32 dBFS. It is lower on bands with smaller
  scales (80 m about −36 dBFS) and at reduced POWER. That puts the
  carrier about 108 dB over the DAC's noise in 1 Hz: −108 dBc/Hz.
- **The analog gain doesn't change it.** `Master` comes after the DAC and
  raises the noise with the signal.
- **It is a lower bound, not a figure.** The datasheet's numbers stop at
  20 kHz, the IF is at 22.6 kHz, and a sigma-delta DAC's noise rises out of
  its audio band. It has to be measured.
- **Its effect.** At −110 dBc/Hz the noise peaks at −94 dBc in these
  0.37 Hz bins. It is nowhere near the CSI mask, but it is above DL1YCF's
  −100 and −120. So the DAC as driven, not the software, will probably set
  the floor 600 Hz and more from the carrier.
- **A way to improve it.** Drive the DAC nearer full scale and turn
  `Master` right down to suit. Each dB moved is a dB more carrier over the
  DAC's noise, until the headphone amplifier's own noise takes over. That
  is a change to try, after measuring.

**The crystal filter** costs about 1 dB at 1200 Hz with the carrier 1.1 kHz
off its centre, and less nearer in. Its skirts are 13 kHz away, and its
ripple changes little across the ±1.5 kHz that matters here.

**The si5351's phase noise.**

- **It isn't keying.** Phase noise widens the carrier itself, key-down or
  not. clk1 and clk2 both add theirs.
- **Published figures.** ARRL's *QST* review found the QCX transmitter's
  phase noise, from an Si5351A, better than −135 dBc/Hz at 10 and 50 kHz
  out, and QRP Labs' own measurement agreed (reference 7). Figures 100 Hz
  to 1 kHz out, which matter here, weren't found in a usable form.
- **What size matters.** At −120 dBc/Hz close in, it would sit at about
  DL1YCF's deepest limit and far below the CSI mask.
- **How to check it.** §8's steady-against-edges check separates phase
  noise from keying on a real signal.

**The PA.**

- **Compression is the most likely way to miss the CSI mask.** A PA
  compressing at key-down flattens the top of each ramp and sharpens its
  corner, and the 150 Hz point, where the margin is only 2.6 dB, feels it
  first: 1 dB of compression leaves 0.1 dB, and 2 dB misses by 1 dB.
- **It hasn't been measured at 10 W.** A two-tone check on a wattmeter
  showed no sign of compression up to 5 W (`docs/00_intro.md` §7, "Known
  limitations").
- **A stage biased too light** cuts the foot of each ramp instead. In the
  model the 338 Hz margin falls to 0.6 dB, and the far sidebands rise
  14 dB.

**The supply.** A 1% sag at key-down barely shows. A 3% sag costs 3.3 dB
at 600 Hz and 8.6 dB at 1200 Hz.

**The T/R switching.** `radio.c` raises the exciter feed's analog gain
(`Master` right) after the relays have settled and drops it to 0 before
they move.

- **Normally no click.** Keyed samples rise from silence, so a gain step
  on silence makes none.
- **When it can click.** If the first keyed samples reach the DAC before
  the gain is up, the first element starts with a step. `sound.c` warns
  about that at start-up, and `MAXIBITX_TR_TIMING=1` measures it
  ([`cw_keyer_design_study.md`](cw_keyer_design_study.md) §8). It isn't
  modelled here.

### 9.5 What this suggests

**In software,** where the bench can prove the result:

1. `vfo.c`'s table and mirror. Done, 6 December 2026.
2. Choose the sideband with a one-sided windowed filter and drop the
   sideband zero. Done, 6 December 2026.
3. Drive CW 0.1 dB under the ceiling. For decision.

With 3 as well, the samples the codec gets would be the design exactly.
Then `test-cw-shape` could check DL1YCF's limits too.

**In hardware,** where it has to be measured on the sBitx, by §7's plan
(a second radio listening to the sBitx into a dummy load), with the
steady-against-edges check:

- the DAC's noise at the IF, and whether driving the DAC harder and
  `Master` lower improves it;
- the PA's compression at the power actually used;
- the si5351's phase noise near the carrier.

The PA is the one most likely to cost CSI margin.

## References

1. ARRL, "ARRL's Clean Signal Initiative", *QST*, May 2024:
   <https://www.arrl.org/files/file/QST/This%20Month%20in%20QST/2024/05%20may%2024/05-2024%20CSI.pdf>
2. ARRL, "The Launch of the Clean Signal Initiative", *QST*, April 2026
   (not read for this note):
   <http://www.arrl.org/files/file/QST%20Binaries/April%202026/Spatta%20Clean%20Signal%20Initiative.pdf>
3. "Understanding ARRL's Clean Signal Initiative" (a summary of the
   launch article's benchmarks and badges):
   <https://hamradio.my/understanding-arrls-clean-signal-initiative-what-it-means-for-every-hf-operator/>
4. DL1YCF, piHPSDR, `src/transmitter.c`: <https://github.com/dl1ycf/pihpsdr>
5. ARRL Clean Signal Initiative: <https://www.arrl.org/arrl-clean-signal-initiative>
6. Wolfson, WM8731 audio codec data sheet, Rev 3.4, April 2004,
   electrical characteristics (line and headphone outputs):
   <https://www.cs.columbia.edu/%7Esedwards/classes/2008/4840/Wolfson-WM8731-audio-CODEC.pdf>
7. QRP Labs, QCX phase noise measurements: <https://qrp-labs.com/qcx/phasenoise>
