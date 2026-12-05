# Receive noise blanker: a design study

Status: **proposed — a study, nothing built.** §13 is a recommendation and an
order of work, and §14 lists the decisions wanted. No code until those are
taken.

Written to answer, before any code exists, the request as stated:

- A noise blanker like the WDSP `anb` and `nob` blankers in OpenHPSDR
  (Thetis) and piHPSDR.
- **Dual slew-rate detectors** and **pulse-width limiters**.
- Blanking that **turns itself off when the duty cycle exceeds a few
  percent (5–10%)**.

Every number here is measured by
[`tools/nb_study/nb_bench.py`](../../tools/nb_study/nb_bench.py), derived
from the code with the derivation shown, or cited. Predictions are labelled
as predictions. The bench is a model, not the radio: §5 says what it leaves
out.

## 1. The answer in brief

**Worth building, and cheap.** An impulse reaches maxibitx's 96 kHz I/Q as a
pulse 0.04 ms wide at −6 dB and 0.22 ms at −20 dB, because only the crystal
filter has shaped it so far. Every filter after that stretches it: 1.6 ms
after stage 1's 3 kHz, 10.7 ms after the 300 Hz CW filter (§3). So the
blanker goes on the I/Q, right after the anti-alias filter, ahead of
everything else. There it costs fewer operations per sample than the
anti-alias filter already does.

**Impulses hurt twice today.** Power-line impulses 40 dB over the noise, 120
a second, raise the floor 17 dB and pull the AGC's gain down 16 dB. At 60 dB
it's 37 dB and 36 dB (§4). The gain drop buries weak signals as much as the
buzz does.

**WDSP's blankers are simpler than the request describes.** Read from their
source (§2), each compares the magnitude with a multiple of one running
average. Neither has a slew-rate detector, a pulse-width limit or a
duty-cycle cut-out. That simplicity costs something: on the bench, WDSP's
`anb` blanked the start of every over from a strong station and added 17 to
46 dB of clicks (§7.2). This is the "the blanker distorts strong signals"
complaint Thetis users make.

**The design proposed here, `mx` (§6), adds the requested safeguards to the
same gate**, plus one more:

- A step test, which is the dual detector: an impulse must stand 12 dB over
  a 0.3 ms average taken just before it.
- A width limit of 3 ms, with a lookahead so the decision is made before
  anything is zeroed.
- An average that blanked samples don't feed.

On the bench it never touched a strong CW signal and clipped a 60 dB voice
signal 0.05% of the time. On impulses it came within a dB of `anb` on
single impulses and did far better on strong bursts (§7.1).

**A 5–10% duty-cycle cut-out would turn the blanker off when it helps
most.** Ordinary 120 Hz impulses need 5–9% blanked, and bursts 12–29%; in
those cases the blanker removed 16–44 dB of noise (§8). When impulses come
too densely to separate, the detector stops by itself. So the cut-out is
kept as a safety net at about a third of the time, and the panel shows how
much is being blanked.

**The real limit is strong signals.** Any blanker that zeroes samples also
zeroes the strong station beside the weak one. The chopped pieces land on
nearby frequencies: +27 dB in the CW filter 800 Hz away, more than the
impulses left behind (§7.3). Subtracting each impulse instead of zeroing,
as SM5BSZ's Linrad does, cut that to +10 dB on the bench. It needs the
radio's own impulse response, so it is a second step, not the first (§9).

## 2. What WDSP's blankers do

Read from the source in the g0orx fork of WDSP (`nob.c` for the first,
`nobII.c` for the second). The TAPR repository's current tree could not be
read, so newer versions may differ. Both files carry Warren Pratt's (NR0V)
notice: "GNU General Public License ... either version 2 of the License, or
(at your option) any later version".

**`anb`, the first blanker (Thetis's NB).** Create parameters: `tau` (the
slew time), `hangtime`, `advtime`, `backtau` (the average's time constant),
all in seconds, and `threshold`, a ratio.

- The average is an exponential average of the magnitude, fed by every
  sample, including the ones being blanked:
  `a->avg = a->backmult * a->avg + a->ombackmult * mag;`
- It triggers on `if (mag > (a->avg * a->threshold))`.
- The output is delayed by the slew plus the advance. A trigger fades the
  signal out over a raised cosine (`wave[i] = 0.5 * cos(i * coef)`),
  outputs zeros through the advance and the hang, then fades back in. A new
  trigger during the hang restarts it.
- There is no limit on how long it blanks. With the magnitude held over the
  threshold, the output stays at zero.

**`nob`, the second blanker (Thetis's NB2).** It works the same way, but
detects ahead of its output and fills the gap instead of zeroing it.

- The modes are zero, hold before, mean of before and after, hold after,
  and linear interpolation. Thetis users favour linear interpolation.
- The fill values are weighted averages of the 10 clean samples on each
  side.
- A sequence of impulses longer than `max_imp_seq_time` (25 ms in the
  external wrapper) is zeroed instead of filled, for as long as impulses
  keep coming.
- It has no duty-cycle limit.
- As read, it contains `a->dline[tidx, 0]`, which C reads as `dline[0]`
  (the comma operator), probably not what was meant.

**Where they run.** WDSP's receive chain (`RXA.c`) doesn't create either
blanker. The application calls them through `create_anbEXT`/`xanbEXT`, so
it chooses the sample rate and the place.

**Settings in use.** Thetis users quote:

- A threshold of 20 to 30 on the slider (24 on HF, 13 for 6 m EME). How the
  slider maps to WDSP's ratio isn't stated.
- Slew, lead and lag from 0.01 to 0.71 ms.

The complaints are that a strong signal distorts "both that strong signal
itself, and ... other nearby signals of interest", and that NB2 is "more
sensitive to the raising of the noise floor" near strong signals. §7.2 and
§7.3 reproduce both.

**So the requested safeguards aren't in WDSP.** They are older ideas from
analogue blankers. A 1979 US patent is titled "Noise blanker with variable
rate-shut-off and/or variable blanking threshold level"; only its title has
been read here. maxibitx would build them itself, which §6 does.

## 3. What an impulse looks like inside maxibitx

`sound.c` mixes the codec's 24 kHz IF to complex baseband and runs the
anti-alias filter. Every consumer gets that 96 kHz I/Q: the HPSDR server,
`iq_stream`, TCI and `rx_audio.c`. Ahead of the codec, the narrowest filter
is the 40 MHz crystal filter, 27.2 kHz wide at −6 dB and 32.8 kHz at
−20 dB ([`sbitx_filter_measurements.md`](sbitx_filter_measurements.md)).

Any impulse much shorter than about 30 µs leaves that filter as the
filter's own impulse response. The bench models it as a 4th-order Chebyshev
lowpass with 3 dB of ripple, run on I and Q: the baseband equivalent of an
8-pole bandpass. The model is 27.4 kHz wide at −6 dB and 32.8 kHz at
−20 dB, with four ripple peaks, as measured.

How long an impulse lasts at each point (§A of the bench):

| | −6 dB | −20 dB | −40 dB | −60 dB |
|---|---|---|---|---|
| crystal filter | 0.042 ms | 0.22 ms | 0.63 ms | 0.98 ms |
| + anti-alias (the I/Q every consumer gets) | 0.042 | 0.22 | 0.63 | 0.98 |
| + stage 1, 3 kHz | 0.37 | 1.6 | 3.5 | 3.9 |
| + 300 Hz CW filter | 3.9 | 10.7 | 18.4 | 21.5 |

- **Its envelope rises from 10% to 90% in 3 samples (31 µs).** maxibitx's
  CW rises in 9 ms, and other stations in roughly 1 to 5 ms. That gap is
  what the step test (§6) uses.
- **After the CW filter, 120 impulses a second overlap.** Each lasts 10.7 ms
  at −20 dB, longer than the 8.3 ms between them, so the audio carries a
  continuous buzz and nothing can be cut out there. This is why blankers
  sit ahead of the selectivity, as AB4OJ's description of Icom's IF-DSP
  blanker puts it: "always positioned ahead of the IF notch and selectivity
  filters ... to avoid 'pulse stretching'".

## 4. What impulses do to the receiver now

The bench passes noise, a carrier at 0 dB (the wanted signal, at 700 Hz)
and impulses through the model. Levels are relative to the noise in the
crystal filter's 27 kHz: an impulse's peak, or a signal's rms. The table
gives the floor with the carrier taken out, in stage 1's 3 kHz, over noise
alone; and the AGC's gain over its gain on noise alone (§B, "none").

| Impulses, 120 a second | Floor | AGC gain |
|---|---|---|
| 20 dB | +1.6 dB | −1.1 dB |
| 30 dB | +7.5 | −7.0 |
| 40 dB | +16.8 | −15.9 |
| 50 dB | +26.7 | −25.8 |
| 60 dB | +36.7 | −35.7 |

The gain falls because the AGC attacks in 5 ms and releases over 300 ms.
Each impulse pulls the gain down, and at 120 a second it never comes back.
The weak signal is lost twice: under the buzz, and under a gain set by the
impulses. Blanking ahead of the AGC fixes both: with `mx` (§6), the gain
stayed within 0.6 dB of its value on noise alone wherever the impulses could
be told apart (§B).

## 5. The bench, and what it leaves out

`nb_bench.py` builds the receiver from its parts:

- The crystal filter model above.
- `antialias.c`'s 21 taps and `rx_audio.c`'s stage 1 (`ssb_hr`, `ssb_hi`),
  both read from the source.
- A 300 Hz CW filter at 700 Hz.
- The fast AGC.

**Impulses** are band-limited, at random fractions of a sample and with
random phase. They come singly, 120 a second; in bursts of 5 in 1 ms or 10
in 2 ms, 120 a second (arcing power-line noise); or at random, 30 to 4000 a
second.

**Signals:**

- **Keyed CW.** "CQ CQ" at 20 WPM with word spaces and 0.4 s pauses, so
  every over starts after a silence. Raised-cosine edges of 5, 1 or 0.2 ms.
- **Voice.** Noise in 2.4 kHz with a 4 Hz syllabic envelope.

**Metrics:**

- How much the blanker zeroed.
- The floor with the wanted carrier taken out, in 3 kHz and in 300 Hz.
- With no impulses, what the blanker changed (the output minus the input),
  through the same filters, over the noise there.
- The AGC's gain.

**It leaves out:**

- **Real impulse shapes.** The front end's own response dominates (§3), so
  this matters less than it seems.
- **The codec's quantisation, and the radio's own relay clicks.**
- **Real voice.** The voice model is crude, so its blanked shares vary from
  run to run and are only a guide.
- **Timing on the Pi.** It is written in Python with whole signals in hand.
  The C version would decide in a lookahead (§6), which the bench imitates
  by deciding each run only when it ends or reaches the width limit.

`--wav` runs the blankers on the one-second raw captures maxibitx writes on
SIGUSR1 ([`capture_dump.h`](../../src/capture_dump.h)). It mixes them down
as `sound.c` does and reports, for each blanker:

- How much it blanked.
- How many runs a second it found.
- How much it took out of the 3 kHz around the dial.

That is the way to check these numbers against a real noisy band before
any code is written (§13).

## 6. The proposed design, `mx`

Per sample, on the I/Q after the anti-alias filter:

```
x ──► delay line (lookahead, about 3.1 ms) ──────────────► × gate ──► every consumer
 │                                                            ▲
 └► |x| ─► over T × background? ─► run ─► decide ─► gate (advance, hang, slews)
             │                              ▲
             └► fast average (0.3 ms) ──────┘ step test: peak > S × fast, from just before the run
```

1. **The run.** Consecutive samples with |x| over T × the background make a
   run.
2. **Too long is a signal.** A run that reaches W_MAX is a signal. It isn't
   blanked, and from then on it feeds the averages until it falls below the
   threshold.
3. **The step test.** A run that ends within W_MAX is an impulse only if its
   peak is over S × the fast average taken just before it began.
   Otherwise it rose too slowly, and it is a signal too.
4. **The averages.** Both are exponential averages of |x|: the background
   over 50 ms, the fast one over 0.3 ms. An undecided or blanked sample
   feeds neither. A run judged a signal feeds both, late.
5. **The gate.** A blanked run is zeroed from ADVANCE before it to HANG
   after it, with raised-cosine slews outside that.
6. **The lookahead.** The output is delayed by W_MAX plus the advance and
   a slew, so a run is decided before its first sample leaves. That delay
   is what lets the width limit work without zeroing anything first.
7. **The cut-out.** The share of samples blanked is averaged over about a
   second. Above CUT_OUT the blanker stands aside, keeps detecting, and
   comes back below CUT_IN. The console reports both changes.

| Setting | Proposed | Why |
|---|---|---|
| T, the threshold | 18 dB (×8) | flat from 12 to 24 dB on the bench (§7.5) |
| S, the step | 12 dB (×4), over 0.3 ms | impulses rise in 31 µs, signals in 0.2 ms or more |
| W_MAX | 3 ms | 1 ms misses bursts at 60 dB; 10 ms gains nothing (§7.4) |
| background | 50 ms, not fed by blanked samples | WDSP's 50 ms-type average, without its blind spot (§7.1) |
| advance, hang, slews | 0.05 ms each | a few samples around a 31 µs rise |
| CUT_OUT, CUT_IN | 35%, 25% of the last second | §8 |
| delay | about 3.1 ms, 300 samples | W_MAX + advance + slew |

The fill is zero, as in `anb`. `nob`'s interpolation helps only for
signals close to 0 Hz in the baseband. Over a 0.3 ms gap, a signal 3 kHz
away turns nearly a full cycle, which a straight line can't follow.
Subtraction (§9) is the better answer to what zeroing breaks.

**Cost.** Per sample:

- a magnitude, two one-pole updates and two compares;
- a delay-line write and read;
- a multiply by the gate.

That is about 20 operations, against the 42 multiply-adds the anti-alias
filter already does per sample. *Predicted*: well under 1% of a Pi 4 core.
It is to be measured on the Pi, as the narrow filters were
([`rx_narrow_filter_fft_vs_elliptic.md`](rx_narrow_filter_fft_vs_elliptic.md)
§17). Memory: 300 complex samples.

**While transmitting** the averages should hold. They shouldn't learn
whatever the codec captures during transmit, nor judge the first
milliseconds after receive returns against it. `sound_process()` runs in
every block, transmit or not, so this needs the `in_tx || cw_tx_active()`
test the audio loop already makes.

## 7. Results

### 7.1 Impulses on a quiet band (§B)

Each cell: blanked, then the floor in 3 kHz (in the 300 Hz CW filter where
it differs) over noise alone.

| Impulses | none | `anb` | `mx` |
|---|---|---|---|
| 120 a s, 40 dB | +16.8 | 4.3%, +0.5 | 4.7%, +0.6 |
| 120 a s, 60 dB | +36.7 | 5.0%, +2.0 | 9.4%, +1.3 (CW +2.4) |
| 120 a s, 5 in 1 ms, 40 dB | +23.6 | 9.1%, +2.5 | 11.8%, +1.6 |
| 120 a s, 5 in 1 ms, 60 dB | +43.7 | 9.6%, **+16.2** | 17.3%, +2.0 (CW +5.3) |
| 120 a s, 10 in 2 ms, 60 dB | +46.7 | 15.5%, **+21.1** | 28.5%, +2.6 (CW +8.2) |
| 250 a s at random, 40 dB | +19.9 | 6.3%, +1.9 | 8.9%, +1.0 |
| 1000 a s at random, 40 dB | +25.8 | 17.4%, +3.7 | 22.1%, +4.4 |
| 4000 a s at random, 40 dB | +31.9 | 0.6%, +31.7 | 0.6%, +31.7 |

- **`anb` goes blind in strong bursts.** The impulses feed its average, so
  after the first in a burst the rest no longer stand over the threshold.
  `mx`'s background isn't fed by blanked samples.
- **`mx` blanks more for the same impulse.** A strong impulse stays over
  the threshold longer, and `mx` zeroes all of it.
- **At 4000 a second nothing can separate the impulses.** Each needs about
  0.4 ms blanked, so they overlap. Both blankers stop by
  themselves, with under 1% blanked and no harm.

### 7.2 Strong signals, no impulses (§C)

Each cell: blanked, then what the blanker changed through stage 1 and
through the 300 Hz filter, over the noise there. "—" means nothing changed.

| Signal | `anb` | `mx` |
|---|---|---|
| CW at +5 kHz, 60 dB (5, 1 or 0.2 ms edges) | 0.7–0.8%, +20 / +17 dB | — |
| CW at +1.5 kHz, 60 dB, 1 ms edges | 0.7%, **+46 / +30** | — |
| the wanted CW itself, 50 dB | 0.8%, **+35 / +46** | — |
| voice at +1.5 kHz, 60 dB | 0.4%, +38 / +41 | 0.05%, +30 / +31 |
| CW or voice at 40 dB | 0.1–0.6%, −14 to +26 | — |

- **`anb` blanks the start of every over.** After a pause its average has
  fallen to the noise, so the start of a strong signal stands over the
  threshold for the milliseconds the average takes to catch up. Those
  samples are zeroed, and each over starts with a click. On the wanted
  signal itself it clicks 46 dB over the noise in the CW filter.
- **`mx` never touched a keyed signal**, at any edge speed. Every element is
  longer than W_MAX.
- **`mx` clipped a 60 dB voice signal 0.05% of the time.** The change is
  about 40 dB below the voice. That is small, and it varies from run to
  run.

### 7.3 A strong signal and impulses together (§D)

A 40 dB keyed CW station plus 120 a second impulses. The floor is measured
over the same signal with no impulses and no blanker. Cells: the 300 Hz
CW filter at 700 Hz.

| Station, impulses | none | `anb` | `mx` | subtraction (§9) |
|---|---|---|---|---|
| +5 kHz, 60 dB | +36.7 | +16.2 | +15.8 | +15.2 |
| +1.5 kHz, 60 dB | +36.5 | +27.0 | +27.1 | **+9.8** |
| +1.5 kHz, 40 dB | +16.7 | +16.4 | +15.8 | +15.8 |

What `mx` leaves in the CW filter, split into its parts (§D's last lines):

| | the station's gating products | the impulses left |
|---|---|---|
| station at +5 kHz | +15.1 dB | +9.6 dB |
| station at +1.5 kHz | **+27.0 dB** | +10.2 dB |

Two limits of any blanker that zeroes samples:

- **It chops the strong station.** Each impulse zeroes about 0.3 ms of the
  station's signal too. A station 59 dB over the noise in 300 Hz, gated at
  120 Hz with 3.5% zeroed, gets sidebands every 120 Hz about 29 dB below
  it (20 log 0.035), spread over ±3 kHz. Several fall in a CW filter 800 Hz
  away. This is the "distorts nearby signals" effect, and it outweighs the
  impulses left behind.
- **It can't see impulses below the strongest station.** The background
  includes the station. An impulse only 20 dB over it barely crosses the
  threshold, and one at its level not at all: hence the third row, where
  nothing helps.

Subtraction removes the first limit: it leaves the station's samples alone.
Linrad's way around the second is in §9.

### 7.4 The parts of `mx` (§E)

| Variant | 60 dB bursts, 10 in 2 ms: floor | voice at 1.5 kHz, 60 dB |
|---|---|---|
| as proposed (W_MAX 3 ms) | +2.6 | 0.05%, +30 |
| no step test | +2.6 | **2.0%, +47** |
| W_MAX 0.3 ms | **+34.9** | — |
| W_MAX 1 ms | **+31.0** | 0.03%, +25 |
| W_MAX 10 ms | +2.6 | 0.03%, +25 |

- **The step test is what protects voice.** Without it, the voice
  envelope's own peaks over the threshold were blanked 2% of the time.
- **The width limit has to cover a burst.** With ringing, 10 impulses in
  2 ms stay over the threshold for more than 1 ms. Under 3 ms the blanker
  judges the burst a signal and lets it through. Beyond 3 ms the limit adds
  only longer holes.
- **The two are separate safeguards.** The step test sorts impulses from
  signals by how fast they rise. The width limit caps how long a hole can
  be.

### 7.5 The threshold (§F)

On 120 a second impulses at 40 dB, the floor stayed within +0.5 to +1.2 dB
for thresholds from 12 to 24 dB, with 3 to 6% blanked. The voice clips are
rare at every threshold and vary from run to run. **The threshold isn't
critical**, so the operator needs an on/off control, not a knob (§11).

## 8. The duty-cycle cut-out

The request is to stand aside above 5–10% blanked. The bench says that
range is too low for maxibitx. Here is what `mx` blanked in cases where it
removed most of the noise:

| Impulses | Blanked | Floor, none → `mx` |
|---|---|---|
| 120 a s, single, 40 dB | 4.7% | +16.8 → +0.6 |
| 120 a s, single, 60 dB | 9.4% | +36.7 → +1.3 |
| 120 a s, 5 in 1 ms, 60 dB | 17.3% | +43.7 → +2.0 |
| 120 a s, 10 in 2 ms, 60 dB | 28.5% | +46.7 → +2.6 |
| 1000 a s at random, 40 dB | 22.1% | +25.8 → +4.4 |

- **Ordinary power-line noise.** A 5% cut-out turns the blanker off for
  single 120 Hz impulses from about 40 dB up. 10% turns it off for any
  arcing burst. Those are the commonest cases and the ones it cleans best.
- **Dense noise looks after itself.** When impulses come too densely to
  separate, the detector stops (§7.1, 4000 a second). It doesn't keep
  blanking to no effect.
- **The real cost is strong signals.** Chopping a strong station (§7.3)
  happened at 3.5% blanked. Its size follows the station's strength, not
  the duty cycle, so no duty threshold can tell when it happens.

**What the cut-out is still for.** It guards against something the step
test and the width limit misjudge as impulses at a high rate: a pulsed
signal, or a fault. At 35% blanked the wanted carrier is 3.7 dB down, and
the rest of it is spread into gating sidebands. Past that point, blanking is unlikely to be the
better choice. So the proposal is:

- stand aside above 35%, and come back below 25%;
- say so on the console;
- show the blanked share in the panel, so the operator sees what it is
  doing.

The 35% is a judgment the bench supports but can't prove. §13's captures
should check it.

## 9. Subtraction: the better answer near strong signals

SM5BSZ's Linrad has two blankers. The "dumb" one "will just clear all
points for which the total power is above a threshold". In the "smart" one,
"a standard pulse with amplitude, phase, fractional position and
polarisation is fitted to the peak of each pulse. The standard pulses are
then subtracted from the signal wave form." The standard pulse is the
receiver's own impulse response, from Linrad's calibration of the hardware.
Linrad also takes strong signals out, by frequency, before blanking, and
puts them back afterwards. SM5BSZ reports the dumb blanker taking pulses
down about 40 dB and the smart one about 30 dB.

The bench's `sub` does the fitting part:

1. Find impulses as `mx` does.
2. At each one's peak, fit the front end's impulse response (complex
   amplitude, and the fraction of a sample, from a bank of 16).
3. Subtract it, and repeat while a peak in the run stands over the local
   level.

`sub+mx` runs `mx` on what is left.

| | `mx` | `sub` | `sub~` (template 1% narrow, 2.5 dB ripple) | `sub+mx` |
|---|---|---|---|---|
| 120 a s, 60 dB | +1.3 | +0.0 | +2.5 | +0.0 |
| 120 a s, 5 in 1 ms, 60 dB | +2.0 | +9.8 | +12.6 | +2.4 |
| 1000 a s at random, 40 dB | +4.4 | +3.0 | +3.5 | +1.0 |
| CW at +1.5 kHz 40 dB, impulses 60 dB, CW filter | +27.1 | **+9.8** | +11.6 | +9.8 |
| voice at +1.5 kHz, 60 dB: changed | +30 | — | | |

- **It leaves signals alone.** It zeroes nothing, so a strong station
  keeps every sample, and the gating products of §7.3 go away. It also
  changed no signal in §C.
- **It needs the radio's impulse response.** A template 1% wrong still
  cancelled about 38 dB, close to the 30 dB SM5BSZ reports on air. The
  template has to be this radio's: the zBitx's crystal filter is 34.8 kHz
  wide, not 27 ([`antialias_filter_design.md`](antialias_filter_design.md)).
  Two ways to get it:
  - **From `tools/xtal_sweep.py`'s measured magnitude.** A crystal ladder
    filter should be minimum phase, which fixes the phase from the
    magnitude. That is to be checked.
  - **Learned on air.** Average strong, isolated impulses, aligned on their
    peaks.
- **Overlapping pulses need a better fit.** The bench's fit takes one pulse
  at a time, and on bursts it does worse than zeroing. `sub+mx` gets the
  best of both. Linrad runs both blankers too.
- **Cost, predicted.** A fit is 16 templates × 3 alignments × 160 samples,
  about 7,700 complex multiply-adds per impulse. At 120 a second that is
  under 1 M a second; at 1000 a second, 8 M. Both are small on a Pi 4, and
  can be cut with a coarser search.
- **Impulses under a strong station.** These are §7.3's other limit, and
  only taking the station out first reaches them. Linrad does that with
  FFTs. Another way is to detect on what a short linear predictor can't
  predict: a carrier is predictable, an impulse isn't. Neither is benched
  here.

## 10. Where in maxibitx

**The place.** In `sound_process()`, after the anti-alias filter and before
the I/Q is handed to anyone. That is a new file, `nb.c`, with one call per
block on `i_samples`/`q_samples`. Everything downstream benefits: the
audio, the AGC, the S-meter, the CW decoder and SPOT, and the USB and TCI
audio.

**Which consumers get blanked I/Q** is a choice (§14):

- **Everything.** The panel's spectrum and waterfall, which `iq_stream`
  feeds, then show the cleaned band, so the operator can see what the
  blanker does. The SDR programs on HPSDR and TCI get it too. Most have a
  blanker of their own, so they could use theirs instead, with maxibitx's
  off. One code path, and the 3.1 ms delay applies to everything.
- **The demodulator only** (`rx_audio_process()`'s copy). The raw I/Q stays
  raw for the SDR programs, but the panel's waterfall doesn't show what the
  ear hears.

**The zBitx** has its own filter and front end
([`zbitx_port_study.md`](zbitx_port_study.md)). `mx`'s settings are in
milliseconds and relative levels, so they carry over. A subtraction
template wouldn't.

## 11. Controls

Off by default, and remembered like the keyer's settings.

- **Panel.** An NB toggle on row 2, beside AGC. While it is on, the status
  line shows the blanked share ("NB 5%"), or "NB standing aside, 41%". No
  threshold knob (§7.5). A threshold in Settings is optional.
- **rigctld.** Hamlib's standard function name: `U NB 1`, `U NB 0`,
  `u NB`.
- **TCI.** `rx_nb_enable:0,true`. Today it is in `tci.c`'s fixed "off"
  list.
- **USB CAT (Kenwood).** `NB1;`, `NB0;`, and `NB;` to read.
- **Console.** "rx: noise blanker on/off" when it changes, and a line when
  the cut-out trips or clears.

## 12. Testing

1. **The bench as the specification.** A C test, `nb_test.c`, alongside the
   other `*_test.c`, with synthetic cases:
   - single impulses and bursts, which must be removed;
   - keyed CW at 0.2–5 ms edges and 60 dB, which must be untouched;
   - voice;
   - the cut-out tripping and clearing;
   - the lookahead's delay, exact in samples.
2. **Real captures**, `nb_bench.py --wav`, before and after (§13 step 1).
3. **On the air**, near a known source: a switching supply, an electric
   fence, a buzzing relay, or power-line noise. NB on and off, by ear and
   on the waterfall. Then with a strong station nearby, listening for the
   gating products of §7.3.

## 13. Recommendation and order of work

1. **Record real noise first.** On a band with impulse noise, run
   `pkill -USR1 maxibitx` a few times. Each writes one second to
   `/tmp/maxibitx_capture_*.wav`. Then run
   `python3 tools/nb_study/nb_bench.py --wav /tmp/maxibitx_capture_*.wav`.
   This shows on real noise how much is blanked, how many impulses a second
   there are, and how much comes out near the dial, which checks §7 and the
   cut-out level of §8.
2. **Build `mx`** as §6 describes, with the controls of §11 and the tests
   of §12, and measure its cost on the Pi.
3. **Subtraction (§9) only if** strong stations' gating products turn out
   to matter on the air. It needs the template work first.

## 14. Decisions wanted

1. **A clean implementation or a WDSP port.** WDSP's blankers are "GPL
   version 2 or later", so a port could go into GPL-3.0 maxibitx. But WDSP
   has none of the safeguards wanted (§2), and its gate is a few lines.
   Recommended: a clean implementation from this study, as the keyer was.
2. **Which consumers get blanked I/Q** (§10). Recommended: everything, so
   the waterfall shows it.
3. **The cut-out level** (§8). Recommended: 35% out, 25% back in, rather
   than 5–10%.
4. **The controls** (§11). Recommended: the panel toggle with the readout,
   rigctld, TCI and Kenwood, and no threshold knob.
5. **Subtraction.** Recommended: not now; decide after step 2 is on the
   air.

## 15. Sources

- WDSP, g0orx fork: [`nob.c`](https://github.com/g0orx/wdsp/blob/master/nob.c)
  (the first blanker) and `nobII.c` (the second), Warren Pratt, NR0V;
  [repository](https://github.com/g0orx/wdsp). The TAPR repository,
  [OpenHPSDR-wdsp](https://github.com/TAPR/OpenHPSDR-wdsp), couldn't be
  read beyond its licence file (GPL-2.0).
- Thetis users on noise-blanker settings:
  [Apache Labs forum, p=20455](https://community.apache-labs.com/viewtopic.php?p=20455)
  and [p=27120](https://community.apache-labs.com/viewtopic.php?p=27120).
- AB4OJ, [AGC and noise blanker in an IF-DSP receiver](https://www.qsl.net/ab4oj/icom/ic7700/agc_nb.html)
  (Icom IC-7700).
- SM5BSZ, Linrad's blankers:
  [wide.htm](https://sm5bsz.com/linuxdsp/blanker/wide.htm),
  [leonids.htm](https://sm5bsz.com/linuxdsp/blanker/leonids.htm), and the
  [Linrad group thread](https://groups.google.com/g/linrad/c/uDzSPlnfntg).
- US patent 4,154,980, "Noise blanker with variable rate-shut-off and/or
  variable blanking threshold level" (title only).
- maxibitx: [`sbitx_filter_measurements.md`](sbitx_filter_measurements.md)
  (the crystal filter), `src/sound.c` (`sound_process()`), `src/antialias.c`,
  `src/rx_audio.c` (stage 1 and the AGC), `src/interfaces/tci.c`
  (`fixed_off`).
