# Voice noise reduction: a design study

Status: **proposed — a study, nothing built.** The bench has run on clean
speech in white noise. The runs on real band noise and real off-air SSB
are still to come: §9 says what to record. §14–§15 are a recommendation
and the decisions wanted. No code until those are taken.

This picks up where
[`rx_cw_noise_reduction_study.md`](rx_cw_noise_reduction_study.md) left
off. That study concluded that for CW the narrow filter is the copy tool
and NR is comfort. [`rx_noise_blanker_study.md`](rx_noise_blanker_study.md)
was parked for want of real noise worth blanking. This one asks the same
questions about **SSB voice and general-coverage listening**, and checks
the answers on CW again:

- What do the best open-source receivers use (Thetis and piHPSDR through
  WDSP, Linrad, and others)?
- Should maxibitx adopt one of those approaches?

The bench, [`tools/nr_study/voice_nr_bench.py`](../../tools/nr_study/voice_nr_bench.py),
runs:

- WDSP's NR2 (EMNR), in its default form and eight variations;
- WDSP's NR1 (the LMS ANR);
- RNNoise, Thetis's NR3;
- libspecbleach, Thetis's NR4, at 10 and 20 dB;
- GTCRN, a 2024 neural model with about a quarter of the original
  RNNoise's weights;
- no NR at all, just a narrower SSB filter (2.4, 2.1 and 1.8 kHz): for
  CW, narrowing beat every NR, so it is the baseline any voice NR has to
  beat.

The first three were the original choice. The last three were added after
the first run, because that choice left out NR4, any neural model newer
than RNNoise, and the free baseline.

WDSP's code is ported line for line in the bench, from the copy Thetis
2.10.3.15 carries. RNNoise and libspecbleach are called as their own
libraries, GTCRN as its authors' ONNX model. Every number here comes from
that bench or is cited. Predictions are labelled as predictions.

## 1. The answer in brief

**Only the two neural models make speech clearly more intelligible.**
In white noise, RNNoise (NR3) raises STOI, the standard predictor of
intelligibility, as much as **5–6 dB more SNR** would, at every level from
−3 to +15 dB. It takes the noise in the pauses down 31–39 dB, and the
speech by 0.4–2.8 dB.

- **GTCRN is second:** worth **3.6–4.4 dB** from −3 to +10 dB, 2 dB at
  +15. At +20 dB it is slightly worse than nothing. It removes 28 dB of
  pause noise, but takes 5–9 dB off the speech below +3 dB SNR. Its
  model is small and its cost known (24K parameters, 33 MMACs/s), which
  matters on the Pis.
- **WDSP's NR2 at Thetis's defaults** (Gamma gain, minimum-statistics
  noise, AE filter on): worth about **1 dB** of SNR. It takes the noise
  down 15–20 dB with very little "musical noise", but costs the speech
  7 dB at −3 dB SNR.
- **The CW study's own spectral NR with voice constants:** measures the
  same as NR2, with a 32 ms frame against NR2's 85 ms.
- **NR1 (LMS) makes voice in white noise worse**, by about 1 dB. It turns
  the speech down 12–20 dB and the noise slightly less. It is a tool for
  tones and carriers.
- **NR2's "trained" gain** cuts deepest (27–57 dB), with heavy musical
  noise, and loses up to 3 dB of intelligibility at low SNR.
- **NR4 (libspecbleach)** is gentle: 8–11 dB of noise removed, up to
  1.7 dB of intelligibility at good SNRs, none at −3 dB. It has more
  musical noise than NR2 (LKR 1.2–2.0). Its 20 dB setting removes only
  about 1 dB more than its 10 dB one.
- **A narrower SSB filter** takes 1.1 dB (2.4 kHz) to 2.2 dB (1.8 kHz) off
  the noise, with no measurable change in intelligibility either way.
  For voice, unlike CW, narrowing is not the answer. It is free, though,
  and 2.4 kHz cost nothing measurable.

**RNNoise comes with four conditions** (GTCRN shares the second and
fourth):

- **Level.** It must be fed at a steady level. Thetis's alternative to a
  fixed gain is a 10 ms per-frame AGC, and that ruins it at good SNRs:
  STOI drops to 0.61 at +20 dB, against 0.84 with no NR (§8.1).
- **CW.** It erases CW: marks come out 50–75 dB down. It must be off in
  CW, CWR and DIGITAL.
- **CPU.** The current model (v0.2) took 0.7–0.8 ms per 10 ms frame on
  one core of this workstation. That is about 6 times the original
  paper's figure. On a Pi 4, and above all a Pi Zero 2W, it has to be
  measured before anything is built (§11).
- **Real noise.** It was trained on fans, traffic and crowds, not QRN or
  QRM. The white-noise result may not survive real band noise (§9).

**STOI is not an ear.** STOI was validated mainly on noisy and
classically processed speech. On a neural network's output it may
overrate. RNNoise's and GTCRN's residual noise is the spikiest measured
(log kurtosis ratio 3.3–5, against 0.2–1.0 for NR2). The WAVs (§16) are
the real test, as they were for CW.

**On CW, nothing here beats the CW study's design.**

- **NR2** raises errors at −9 dB from 7.5% to 17.3%. It is tuned for
  voice: its gain changes over about a second.
- **NR1** changes little, and that slightly for the worse.
- **RNNoise and GTCRN** erase it (38–47% errors).
- **NR4** is the least harmful (14.2% at −9 dB; 8.9% after the 150 Hz
  filter), but still worse than no NR.
- The 150 Hz filter, and the CW study's 128-point NR after it, stay the
  CW answer (§7).

**Linrad has no voice NR to adopt.** Its strengths are its noise blanker
and coherent CW processing (§3).

**Recommendation (§14):**

1. Listen to the WAVs now.
2. Record real band noise and off-air SSB with the new
   `tci_client.py --iq-wav`, and run the bench again on them.
3. Then choose between:
   - a classical spectral NR for voice (WDSP's NR2, or the CW study's,
     which measured the same): cheap, proven, the safe choice;
   - a neural NR, RNNoise or GTCRN: the biggest measured gain, but a CPU,
     dependency and level-control cost, so only if it holds up on real
     noise and on the Pis. GTCRN's compute is known and modest, but it
     would need porting to C: through onnxruntime, the per-call overhead
     dominates (§11).
4. Separately, offer a 2.4 kHz SSB width: 1.1 dB less noise for nothing.

Either NR goes where the CW study put NR: between the filters and the
AGC's gain multiply, with `uac_out`, the S-meter and DIGITAL untouched.

## 2. Where this picks up

The CW study built the seam, on paper: a stage after stage 3 and before
the AGC gain is applied, with the gain delayed by the stage's latency.
That study's §12, "Voice later", expected one algorithm with two sets of
constants for voice and CW. This study tests that idea against what the
field actually ships.

For voice, stage 3 is out of circuit in USB and LSB, so NR would read
stage 1's output directly: 0 to 3 kHz of the selected sideband
(`rx_audio.c`).

## 3. The field

| Program | NR offered | Algorithm | Notes |
|---|---|---|---|
| **Thetis** (ramdor, WDSP) | NR1 | LMS adaptive line enhancer (`anr.c`) | 64 taps, delay 16, at WDSP's 48 kHz |
| | NR2 | spectral MMSE (`emnr.c`) | gain methods: MMSE amplitude, LSA, "Gamma" (tables), "trained"; noise: OSMS, MMSE, NSTAT; AE filter; post2 (WDSP 1.27) |
| | NR3 | RNNoise (`rnnr.c`) | added in 2.10.3.11 (17 July 2025); fixed input gain or an AGC; loadable models |
| | NR4 | libspecbleach (`sbnr.c`) | adaptive spectral denoiser, 20 ms frames; reduction 0–20 dB, default 10 |
| **piHPSDR** (DL1YCF) | the same WDSP set | | RNNoise and libspecbleach behind the `EXTENDED_NOISE_REDUCTION` build option |
| **SDR Console, SparkSDR** | NR | "code based on RNNoise" | per Alan Hopper on the Hermes-Lite list; not open source |
| **AetherSDR** | NR2, NR4, RNNoise, DFNR, ... | WDSP's set plus DeepFilterNet3 | DFNR is the "highest CPU cost" of its engines |
| **clap-nr** | NR0–NR4 | WDSP's ANR and EMNR, RNNoise, libspecbleach | an audio plugin; GPL-2.0; its site recommends its "MM-LSA" setting for NR2 |
| **DSPham / Teensy Convolution SDR** | LMS, spectral NR (several) | derived from UHSDR, DD4WH and WDSP | runs at 11 kHz after decimation by 4 |
| **Linrad** (SM5BSZ) | none for voice | | a noise blanker that subtracts fitted pulses, coherent CW, adaptive polarisation, spur removal; built for weak CW and EME |
| research models | GTCRN (2024), CoFi-Lite (2026), DeepFilterNet2/3 | small neural networks on STFT frames | GTCRN: 23.7K parameters, 33 MMACs/s, MIT, PESQ 2.87 against RNNoise's 2.29 on VCTK-DEMAND. CoFi-Lite: 83K parameters, 12.9 MMACs/s, slightly ahead of GTCRN. DeepFilterNet2: 2.3M parameters, about 360 MMACs/s, 40 ms latency, real-time factor 0.42 on a Pi 4 |
| **sbitx** (v5.401) | "DSP", "ANR" | spectral subtraction, relaxed Wiener | measured in the CW study §8: each cuts the signal nearly as much as the noise |

WDSP is Warren Pratt's (NR0V) DSP library, used by Thetis, piHPSDR,
linHPSDR and SDRangel's WDSP plugin. NR2 is what most of the field means
by "good NR". Thetis's GitHub release notes for 2.10.3.15 say that
repository will no longer be updated. The algorithms here are those of
that final release.

**What an operator hears, by report** (none of this is measured):

- **NR2:** speech can turn "hollow" or "underwater" (AetherSDR's guide).
- **RNNoise:** "works great when SNR is good". In bad SNR, libspecbleach
  "does a better job" (VU2JXN, formerly VU3RDD, who maintains the
  pihpsdr/wdsp fork with both).

These are reasons to listen, not results.

## 4. The candidates in detail

### 4.1 NR1: WDSP's ANR

A normalized LMS predictor: 64 taps, 16 samples (0.33 ms) of decorrelation
delay, μ = 10⁻⁴. Its leakage adapts every sample, between `lidx` 120 and
200. The output is the prediction, so what repeats survives: a steady
tone, a carrier, the harmonics of a held vowel.

Ported as-is, it keeps a 1 kHz tone in white noise within 1.4 dB and
takes the noise down 16.8 dB. Speech is not steady enough for it, and
§6 shows the result.

### 4.2 NR2: WDSP's EMNR

**Framing.** 4096-point frames at 48 kHz, 75% overlap, sqrt-Hamming
windows for analysis and synthesis. That is 11.7 Hz bins and 85 ms
frames. Every time constant is written per "128 samples at 8 kHz", so it
scales with the rate. The decision-directed smoothing is 0.985 per 16 ms,
a time constant of about one second.

**Three noise estimators** (`npe_method`):

- **0, OSMS:** Martin's optimal-smoothing minimum statistics with bias
  compensation, U = 8 subwindows of V = 9 frames, about 1.5 s.
- **1, MMSE:** Gerkmann and Hendriks' speech-presence-probability
  estimator, with a 15 dB a-priori SNR under speech.
- **2, NSTAT:** Rangachari and Loizou's continuous minimum tracking for
  non-stationary noise. Its thresholds differ below 1 kHz, from 1–3 kHz
  and above.

**Four gain methods** (`gain_method`):

- **0:** the MMSE amplitude estimator with speech-presence uncertainty
  (q = 0.2).
- **1:** the log-spectral amplitude estimator.
- **2, "Gamma":** gains read from two 241 × 241 tables (`calculus`, 929 KB)
  on 0.25 dB steps of a-posteriori and a-priori SNR. This is Thetis's
  default.
- **3, "trained":** the method-0 gain computed twice. Then, where a
  60 × 60 table (`zetaHat`) has an entry, the gain is replaced by 1 or 0,
  a binary mask.

**The AE ("artifact elimination") filter.** After the gain, it measures
the fraction of the frame's power the gains keep (ζ). Below 0.75 it
averages the gains across frequency, over up to 41 bins (480 Hz) when
ζ is near zero. This is WDSP's musical-noise control.

**post2** (WDSP 1.27). Mixes 15% of the removed signal and 15% of stored
white-noise frames back in below 12% of the band. Two things in it matter
for a port:

- **It zeroes everything above that 12%.** At 48 kHz that is 2.88 kHz, a
  low-pass on the audio.
- **It tilts the band,** from ×1.0 at DC to ×0.5 (−6 dB) at 2.88 kHz.

The 12% is a fraction of the sampling rate, so post2 would cut at 720 Hz
if run at 12 kHz unchanged.

Two quirks the port keeps, because they shape the result:

- **`post2_calc_w()`'s `memset`** is called with its size and value
  swapped. The taper array is left zeroed above the taper, so post2 is a
  low-pass.
- **`getZeta()`** checks the a-priori SNR in dB against the cell count
  instead of the cell index. A few out-of-range cells are read from the
  next row.

**Where it sits.** Before the AGC (position 0), the same place the CW
study chose.

### 4.3 NR3: RNNoise

Xiph's hybrid DSP and neural network (Valin, 2018):

- 48 kHz, 480-sample (10 ms) frames, 20 ms Vorbis windows;
- the network sets gains on 22 Bark-like bands, with a comb filter on the
  pitch between harmonics;
- trained on clean speech plus "computer fans, office, crowd, airplane,
  car, train, construction". Nothing from a radio.

The paper's network has 87,503 weights and runs at about 40 MFLOPS:
1.3% of a Haswell core, 14% of a Raspberry Pi 3. The library used here
(`pyrnnoise` 0.4.6, the v0.2 API) is 14.8 MB, mostly model weights: far
more than the paper's network. v0.2 also offers a "little" model half
the size of its default.

How Thetis feeds it (`rnnr.c`):

- **Default:** multiply the input by a fixed 500,000 (VU3RDD's gain,
  matched to WDSP's internal levels).
- **Option:** an AGC that levels each 10 ms frame toward an rms of 5623,
  with 10 ms attack and 200 ms release.

The bench calls the library bundled in the `pyrnnoise` package (v0.4.6),
built with AVX code.

### 4.4 NR4: libspecbleach

LGPL C, extracted from the `noise-repellent` LV2 plugin; the bench uses
VU3RDD's fork, the one WDSP builds against. An STFT spectral subtractor:

- 4× overlap, Hann windows;
- the Rangachari–Loizou noise estimate (the same family as NR2's NSTAT);
- oversubtraction set from the a-posteriori SNR, or from masking
  thresholds;
- a post-filter that blurs isolated bins below an SNR threshold.

Thetis's settings, as `sbnr.c` passes them: 20 ms frames, 10 dB of
reduction, no smoothing or whitening, a-posteriori SNR scaling (type 0),
rescale 2 dB, post-filter threshold −10 dB. The bench runs those, and the
same at 20 dB, Thetis's maximum. The library reports 10 ms of latency; the
bench measures 20 ms.

### 4.5 GTCRN

A grouped temporal convolutional recurrent network (Rong et al., ICASSP
2024; MIT):

- 16 kHz, 512-point sqrt-Hann frames, hop 256: a 32 ms window, no
  look-ahead;
- ERB-band features, grouped convolutions, two dual-path GRUs and a
  complex mask;
- 23.7K parameters and 33 MMACs/s (about 66 MFLOP/s): the same order as
  the RNNoise paper's 40 MFLOPS, with a quarter of its weights;
- trained on the DNS Challenge 3 data: speech plus everyday noise, again
  nothing from a radio.

The bench runs its authors' streaming ONNX model (`gtcrn_simple.onnx`,
the DNS3 checkpoint) one frame at a time with onnxruntime, carrying its
caches from frame to frame. Its input is scaled once to a long-term rms
of 0.05; §8.1's lesson applies to it too.

### 4.6 The baseline: a narrower SSB filter

No NR. A real bandpass after stage 1, at 48 kHz: 300–2700, 300–2400 or
300–2100 Hz. Each is a 165-tap remez design with stage 1's 400 Hz
transition and its 3.4 ms span, as a narrower stage 1 in `rx_audio.c`
would be. The transmitted speech is 300–2700 Hz, so 2.4 kHz removes only
noise, and 2.1 and 1.8 kHz remove some speech too.

## 5. The bench

**The signal.** Three LibriSpeech clips (CC BY 4.0, from `librosa/data`):

- one female and two male readers;
- 13.9, 16.7 and 14.8 s long;
- with pauses in 15%, 18% and 7% of their 20 ms frames.

Each clip goes through these steps:

1. Band-limited to 300–2700 Hz, as a transmitter would.
2. Put in the upper sideband at 96 kHz.
3. Noise added.
4. Through **stage 1 exactly as `rx_audio.c` builds it.** The remez design
   was rebuilt and matches the C coefficients to 5 × 10⁻⁹.
5. The real part taken, and decimated to 48 kHz.

NR runs at 48 kHz, WDSP's rate and RNNoise's, before any AGC. Two seconds
of noise alone go first, so every estimator has settled, as it would on
the air.

**SNR** is the speech's active level, from the 20 ms frames within 30 dB
of its 95th-percentile frame, over the noise in 2500 Hz.

**The measures.** STOI and the frame-by-frame split need the clean speech,
which only a synthetic bench has. In every 20 ms frame of speech, the
output is split into the clean speech scaled to fit, plus the rest:

| Measure | What it is |
|---|---|
| **STOI** | Short-time objective intelligibility, 0–1 (Taal et al. 2011, `pystoi`), against the clean speech, with the variant's delay removed |
| **dSNRseg** | Segmental SNR over speech frames, from that split, gained over no NR, dB |
| **speech** | The fitted speech level against no NR, dB: what the NR cost the speech |
| **noise** | The level in the pauses (frames 45 dB under the 95th percentile) against no NR, dB |
| **net** | speech − noise: how much further the noise came down than the speech. A constant gain cancels, as it would under the AGC |
| **LKR** | Log kurtosis ratio of the pauses' power spectra against no NR. Above 0, the residual noise is spikier. It is the measure of musical noise (Uemura et al. 2012) |

**What the bench leaves out:**

- real band noise: QRN, power-line buzz, QRM, fading;
- carriers and heterodynes;
- the AGC;
- a human ear.

White noise is the stationary case every spectral NR is built for, so
these results, if anything, flatter the classical methods. Whether they
flatter RNNoise is exactly what §9's recordings are for.

## 6. Results: SSB voice in white noise

Means over the three clips. The full table, 20 variants at 7 SNRs, is the
bench's output (§16).

| | −3 dB | 3 dB | 10 dB | 20 dB |
|---|---|---|---|---|
| **STOI** | | | | |
| none | 0.492 | 0.600 | 0.718 | 0.835 |
| nr1 | 0.477 | 0.582 | 0.702 | 0.821 |
| nr2 | 0.510 | 0.614 | 0.729 | 0.852 |
| nr2_nstat | 0.513 | 0.629 | 0.741 | 0.838 |
| nr2_21ms | 0.516 | 0.603 | 0.712 | 0.851 |
| nr2_trained | 0.406 | 0.549 | 0.692 | 0.831 |
| **nr3** | **0.593** | **0.697** | **0.789** | **0.877** |
| nr3_agc | 0.582 | 0.676 | 0.677 | 0.612 |
| nr4 | 0.487 | 0.614 | 0.735 | 0.850 |
| nr4_20db | 0.482 | 0.611 | 0.734 | 0.849 |
| gtcrn | 0.559 | 0.675 | 0.766 | 0.828 |
| ours | 0.510 | 0.618 | 0.732 | 0.854 |
| bw2400 | 0.492 | 0.602 | 0.724 | 0.852 |
| bw2100 | 0.487 | 0.597 | 0.717 | 0.841 |
| bw1800 | 0.493 | 0.602 | 0.719 | 0.840 |
| **net, dB** (noise removed beyond the speech) | | | | |
| nr1 | −4.5 | −1.7 | −0.8 | −0.9 |
| nr2 | 12.5 | 16.8 | 17.2 | 16.2 |
| nr2_nstat | 5.6 | 7.5 | 8.8 | 10.1 |
| nr2_21ms | 15.0 | 21.9 | 23.8 | 24.2 |
| nr2_trained | 44.9 | 49.5 | 36.3 | 27.6 |
| nr3 | 30.8 | 37.8 | 36.0 | 30.5 |
| nr4 | 5.9 | 7.3 | 8.4 | 9.6 |
| nr4_20db | 6.6 | 8.2 | 9.4 | 10.7 |
| gtcrn | 19.6 | 23.7 | 26.9 | 27.4 |
| ours | 13.7 | 15.8 | 17.1 | 17.8 |
| bw2400 | 1.2 | 1.2 | 1.2 | 1.2 |
| bw2100 | 1.8 | 1.8 | 1.8 | 1.8 |
| bw1800 | 2.3 | 2.3 | 2.3 | 2.3 |
| **speech, dB** | | | | |
| nr1 | −20.2 | −16.3 | −13.7 | −12.2 |
| nr2 | −7.0 | −2.0 | 0.1 | 0.7 |
| nr3 | −2.8 | −1.5 | −0.8 | −0.4 |
| nr4 | −2.4 | −1.2 | −0.6 | −0.3 |
| gtcrn | −9.0 | −5.0 | −0.9 | −0.4 |
| ours | −4.0 | −2.0 | −0.8 | −0.2 |
| **LKR** (musical noise) | | | | |
| nr2 | 0.23 | 0.28 | 0.45 | 0.99 |
| nr2_noae | 1.23 | 1.16 | 1.08 | 1.11 |
| nr2_post2 | 0.18 | 0.19 | 0.24 | 0.55 |
| nr2_21ms | 0.15 | 0.22 | 0.23 | 0.18 |
| nr2_trained | 2.02 | 3.40 | 4.49 | 3.47 |
| nr3 | 4.96 | 4.90 | 4.06 | 3.97 |
| nr4 | 1.22 | 1.30 | 1.42 | 1.66 |
| nr4_20db | 1.45 | 1.55 | 1.70 | 2.00 |
| gtcrn | 3.35 | 4.13 | 4.11 | 3.29 |
| ours | 0.45 | 0.41 | 0.40 | 0.54 |
| bw1800 | 0.21 | 0.21 | 0.21 | 0.21 |

**STOI as an SNR gain.** Each variant's STOI, read back off the no-NR
curve: the SNR at which plain audio would be as intelligible, minus the
SNR it ran at.

| | −3 | 0 | 3 | 6 | 10 | 15 dB |
|---|---|---|---|---|---|---|
| nr1 | — | −1.1 | −1.0 | −1.0 | −1.0 | −1.1 |
| nr2 | +1.0 | +0.9 | +0.8 | +0.7 | +0.8 | +1.5 |
| nr2_nstat | +1.2 | +1.5 | +1.6 | +1.7 | +1.7 | +1.1 |
| nr2_trained | — | — | −2.8 | −2.5 | −1.6 | −1.1 |
| **nr3** | **+5.6** | **+5.9** | **+5.7** | **+5.7** | **+5.5** | **+5.0** |
| nr4 | — | +0.4 | +0.8 | +1.1 | +1.3 | +1.7 |
| gtcrn | +3.8 | +4.2 | +4.4 | +4.1 | +3.6 | +2.0 |
| ours | +1.0 | +1.0 | +1.0 | +1.0 | +1.1 | +1.4 |
| bw2400 | 0.0 | +0.1 | +0.1 | +0.2 | +0.5 | +1.2 |
| bw2100 | — | −0.2 | −0.2 | −0.1 | −0.1 | +0.2 |
| bw1800 | +0.1 | +0.1 | +0.1 | +0.1 | +0.1 | +0.2 |

(— : below the no-NR curve's range. At +20 dB, GTCRN's STOI is 0.007
under no NR's.)

**What the numbers say:**

- **RNNoise is in a class of its own on this bench.**
  - It buys 5–6 dB of predicted intelligibility, at every SNR.
  - Its net noise removal is twice NR2's, with less cost to the speech
    at low SNR.
  - The cost is the spikiest residual (LKR 4–5). Its pauses are gated
    nearly to silence, with what is left coming in bursts. Whether that
    sounds like "dead air with chirps" or like a clean channel is for
    the ear.
- **GTCRN is the second neural result,** from a model a quarter the
  size of the original RNNoise.
  - 3.6–4.4 dB of predicted intelligibility up to +10 dB, then it fades:
    +2 dB at +15, slightly negative at +20.
  - 20–27 dB net noise removal, about half-way between NR2 and RNNoise.
  - It costs the speech more at low SNR than RNNoise does (−9 dB at
    −3 dB SNR, against −2.8) and its residual is nearly as spiky.
  - It is the DNS3 checkpoint, unchanged. Retrained on radio noise, a
    model this small could be trained on a desktop; that is a project of
    its own.
- **NR2 at its defaults is a good classical NR.**
  - About 1 dB of intelligibility and 15–17 dB of noise removed.
  - Little musical noise, thanks to the AE filter. Without the filter,
    LKR rises to 1.1–1.2.
  - The price is the speech at low SNR: −7 dB at −3 dB.
- **The NR2 options trade as their names suggest:**
  - **NSTAT** is the gentlest (7.5–9.5 dB of noise removed) and the most
    intelligible of the classical methods (+1.5 dB).
  - **The 21 ms frame** removes more (22–24 dB at 3–20 dB SNR), with the
    least musical noise, but loses a little intelligibility at 6–10 dB.
  - **The "trained" mask** is a noise gate. Its noise falls 27–57 dB, it
    has the most musical noise of the classical methods, and it loses
    intelligibility.
  - **The MMSE and LSA gains** each measured slightly below "Gamma" on
    STOI and on net noise removal (full table).
- **The CW study's spectral NR (`ours`) is as good as NR2,** with a 32 ms
  frame instead of 85 ms and no tables. The CW study's §12 expectation
  holds: one algorithm, two sets of constants.
- **NR4 (libspecbleach) is a gentle classical NR.** It removes 8–11 dB
  of noise (6–11 dB net), costs the speech least of all the NRs (−0.3 to −2.4 dB), and gains up
  to 1.7 dB of intelligibility at good SNRs. Its residual is more musical
  than NR2's (LKR 1.2–2.0 against 0.2–1.0). The report that it beats
  RNNoise at poor SNR is not borne out in white noise: at −3 dB it gains
  nothing, where RNNoise gains 5.6 dB.
- **Narrowing the SSB filter changes little for voice.** 2.4 kHz removes
  the noise outside the transmitted 300–2700 Hz, 1.1 dB, and nothing
  else. 1.8 kHz removes 2.2 dB of noise and some speech, and STOI doesn't
  move either way. Speech intelligibility is spread from about 500 Hz to
  3 kHz, so there is no CW-like "narrow filter" win to take. The 2.4 kHz
  filter is still free noise removal, worth offering beside the CW widths.
- **NR1 hurts voice in white noise.** It takes the speech down more than
  the noise, and its prediction smears speech (dSNRseg −2.5 to −17 dB).
  Thetis operators who like NR1 on SSB are probably hearing it remove
  carriers and steady buzz, which this bench doesn't contain.

## 7. Results: the same candidates on CW

The CW study's bench (§5 there): 20 WPM, stage 3 at 300 Hz (150 Hz for
`n150*`), two noise draws. Each candidate runs at 48 kHz after the filter.

| at −9 dB (−12 dB) | errors | contrast | gaps | marks |
|---|---|---|---|---|
| none (300 Hz) | 7.5% (20.7%) | 3.4 dB | — | — |
| narrow150 | 3.9% (13.3%) | 5.4 dB | −3.3 | −1.3 |
| n150 + the CW study's NR | 5.0% (13.2%) | 10.6 dB | −11.8 | −4.5 |
| nr1 | 9.6% (23.9%) | 3.2 dB | −0.9 | −1.0 |
| nr2 | 17.3% (28.9%) | 5.3 dB | −16.9 | −14.9 |
| nr3 | 39.1% (46.5%) | — | −102 | −65 |
| n150 + nr1 | 5.0% (14.2%) | 5.4 dB | −4.0 | −1.9 |
| n150 + nr2 | 12.4% (21.8%) | 10.5 dB | −18.4 | −11.3 |
| n150 + nr3 | 38.2% (39.9%) | — | −99 | −57 |
| nr4 | 14.2% (26.3%) | 7.2 dB | −8.4 | −4.6 |
| gtcrn | 40.7% (42.2%) | 2.8 dB | −22.5 | −23.0 |
| n150 + nr4 | 8.9% (17.3%) | 10.7 dB | −12.4 | −5.1 |
| n150 + gtcrn | 37.9% (42.5%) | 2.5 dB | −26.7 | −27.6 |

**NR2 is tuned for speech, and it shows.** Its a-priori SNR has a one-second
memory, so a dit comes and goes before the gain opens: marks lose 15 dB
and errors more than double. **RNNoise and GTCRN treat CW as noise.**
Neither network was ever shown a keyed tone. **NR4** does least harm, but
after the 150 Hz filter it still copies worse than the filter alone (8.9%
against 3.9%) and buys no more contrast than the CW study's own NR.

**NR1 after the narrow filter does almost nothing.** Its 0.33 ms delay is
much shorter than the filtered noise's correlation time, so it predicts
the noise as well as the tone.

The CW study's answer stands: the 150 Hz filter for copy, and its own
CW-tuned NR for comfort, if wanted. Whatever is built for voice must be
held off in CW and CWR, or switched to CW constants.

## 8. Things the numbers turned up

### 8.1 RNNoise must see a steady level

With the input scaled once (a long-term rms of 1778 on its 16-bit scale,
−25 dBFS), RNNoise is near-transparent at high SNR. With `rnnr.c`'s AGC
option, it is not:

| | +6 dB | +15 dB | +30 dB | +60 dB |
|---|---|---|---|---|
| no NR | 0.672 | 0.794 | 0.911 | 1.000 |
| fixed level, rms 5623 | 0.748 | 0.815 | 0.894 | 0.920 |
| fixed level, rms 562 | 0.759 | 0.843 | 0.931 | 0.978 |
| AGC, per 10 ms frame | 0.736 | 0.769 | 0.662 | 0.485 |

(One clip, STOI.)

**Why the AGC fails.** It levels every 10 ms frame toward the same rms,
so in a pause it lifts the background by tens of dB, up to its +220 dB
limit. The network then sees loud, rapidly varying noise. A fixed level
between rms 562 and 5623 gave much the same STOI at 3–10 dB SNR (within
0.01–0.02). At +20 dB it mattered more (0.85–0.88).

**What maxibitx would need** is a slow level control ahead of RNNoise,
measured over seconds. Or RNNoise placed after the AGC, whose output level
is already held steady. Neither has been measured.

### 8.2 The 85 ms frame

NR2's 4096-point frame at 48 kHz means every sample waits about 85 ms in
the NR alone. The 21 ms variant measured nearly the same, with less
musical noise. For a transceiver, 21–32 ms is the sensible range:
`ours` uses 32 ms, RNNoise 20 ms (measured).

### 8.3 post2 is a filter as well as a noise mixer

At WDSP's 48 kHz it removes everything above 2.88 kHz and tilts the
passband 6 dB. It measured slightly below plain NR2 on STOI and net, but
gave the lowest musical noise at 0–10 dB (LKR 0.18–0.24). A port must
express its taper in Hz, not as a fraction of the band.

## 9. Real noise: what to record

The noise blanker study's lesson was that a bench without real noise
can't show a benefit. Two kinds of recording are needed, and
`tci_client.py` can now make both:

```
python3 tools/tci_client.py --host sbitx.local -c "modulation:0,lsb;" \
    -c "vfo:0,0,7185000;" --iq 30 --iq-rate 48000 --iq-wav noise_40m.wav
```

`--iq-wav` saves the I/Q TCI sends: centred on the dial, 32-bit stereo, I
left and Q right. It was checked against `./test-tci --serve`, and the
bench reads it back with the tone where it should be.

**Band noise, on an empty channel** (for `--noise`; the bench then mixes
the clean speech into it, so STOI still works):

1. 40 m in the evening: the ordinary noise floor;
2. 20 m in the daytime;
3. a band with QRN or static, if there is one;
4. any power-line or switching-supply buzz the station has.

**Real SSB** (for `--offair`, listened to; no STOI is possible):

5. a weak SSB contact, 30–60 s;
6. a fair one, with QRM close by;
7. a net or roundtable on 40 or 80 m LSB (`--lsb`).

Then:

```
python3 tools/nr_study/voice_nr_bench.py --speech A.wav B.wav C.wav \
    --noise noise_40m.wav --wdsp WDSP --wav out/
python3 tools/nr_study/voice_nr_bench.py --offair qso.wav --lsb --wdsp WDSP --wav out/
```

The off-air report gives each variant's floor (the 10th-percentile
frame), peaks (the 99th) and peak-over-floor, and writes a WAV for each.
A recording made with a stand-in signal showed the expected shape:

- NR2: floor −18 dB, peaks unchanged;
- RNNoise: floor −93 dB (it gates the pauses entirely).

## 10. Where it would go in maxibitx

**The same seam as the CW study's §9:**

```
raw I/Q ─► stage 1 ─► stage 2 ─► [stage 3 in CW] ─┬──────────────────► × gain ─────► uac_out (unchanged)
                                                  ├─► S-meter (unchanged)
                                                  └─► NR ─────────────► × gain(t − D) ─► × volume ─► speaker
```

- **Voice, USB and LSB:** NR reads stage 1's output. Stage 3 is out of
  circuit.
- **CW and CWR:** NR stays off, or uses the CW study's CW constants
  (§7).
- **DIGITAL:** off, always. `uac_out` is WSJT-X's whole feed, and a
  decoder gains nothing from it (CW study §9).
- **The AGC gain** is delayed by NR's latency D, so the gain doesn't lead
  the audio.

**The rate:**

- **A spectral NR** runs at 12 kHz, decimated by 8, which is enough for a
  3 kHz passband. That is NR2's 85 ms frame as 1024 points, or the 21 ms
  frame as 256 points. The resamplers are about 130 taps at 96 kHz, under
  1 ms each way.
- **RNNoise** needs 48 kHz: decimate by 2, then 480-sample frames. maxibitx's
  1024-sample blocks at 96 kHz are 512 samples at 48 kHz, so a small ring
  buffer joins them, adding up to one frame (10 ms).
- **GTCRN** runs at 16 kHz, decimated by 6: 1024 samples at 96 kHz are
  170.7 at 16 kHz, so it too needs a ring buffer, here of 256-sample hops.

**The level** (RNNoise and GTCRN). Either a slow level ahead of it, or RNNoise
placed after the gain multiply, so the AGC sets its level. The second is
simpler and puts the AGC's gain changes inside RNNoise's input. That
trade-off needs a measurement (§8.1).

**The controls.** As the CW study proposed: `U NR` / `u NR` on rigctld and a
panel button. If both NR2 and RNNoise are offered, `U NR 0|1|2` (off, the
spectral NR, RNNoise), shown as NR1 and NR2 or NR and AI. The names are a
decision (§15).

**Latency, added to today's ~43 ms antenna-to-speaker:**

| | added latency |
|---|---|
| spectral NR, 21 ms frame | ≈ 23 ms |
| spectral NR, 32 ms frame | ≈ 34 ms |
| RNNoise | ≈ 30 ms (20 measured, plus up to 10 of block joining) |
| GTCRN | ≈ 35 ms (its 32 ms window, plus resampling to 16 kHz and back) |
| NR4 | ≈ 20 ms (measured) |
| NR2 as WDSP runs it, 85 ms | ≈ 87 ms |

For voice, 23–34 ms more is not noticed. 87 ms begins to be noticed when
listening and talking together.

## 11. CPU

Per 1024-sample block (10.67 ms), against stage 1's ≈ 670k
multiply-adds (CW study §11):

| | per block | of stage 1 |
|---|---|---|
| decimate to 12 kHz and back, about 130 taps polyphase | ≈ 35k MAC | ≈ 5% |
| spectral NR, 256-point at 12 kHz: 2 frames of FFT, inverse FFT and 129 bins of minimum statistics, gain and AE | ≈ 40k operations | ≈ 6% |
| RNNoise, the paper's model (40 MFLOPS) | ≈ 430k FLOP | ≈ 30% |
| RNNoise v0.2, measured here: 0.69–0.78 ms per 10 ms frame on one 2.3 GHz Xeon core with AVX2 | 7–8% of that core | — |
| GTCRN, its model: 33 MMACs/s | ≈ 350k MAC | ≈ 50%, by count; see below |
| GTCRN through onnxruntime, measured here: 1.1 ms per 16 ms frame | 6.8% of that core | — |
| NR4, measured here (with the bench's Python framing) | 0.5% of that core | — |

**A spectral NR costs nothing worth discussing,** on either board.

**GTCRN's measured time is mostly onnxruntime.** Its model is about
0.5M multiply-adds per 16 ms frame, which a direct C loop would run in a
small fraction of the 1.1 ms measured. onnxruntime spends that time
dispatching some hundreds of very small operations, one call per frame.
That is what the model's authors report too (a real-time factor of 0.07
on an i5-12400). **Prediction:** written as plain C, like stage 1, GTCRN
would cost about half as much per block as stage 1 itself, which fits
the Pi 4 and probably the Zero 2W. That is a port of a few hundred lines plus
its 24K weights, not a library dependency.

**NR4** costs nothing worth discussing either.

**RNNoise is the open question.** The paper gives 14% of a Pi 3 (a
Cortex-A53 at 1.2 GHz, the Pi Zero 2W's core class) for its original
model. The v0.2 model measured here about 6 times heavier than the paper's
x86 figure.

**Prediction:** on the Zero 2W, whose processing already averages 40% of
every 10.67 ms block and peaks at 56% (`zbitx_port_study.md`), v0.2 may
not fit. Its "little"
model, or the original model, might. On the Pi 4 it probably fits.

The bench prints RNNoise's time per frame. Running it on each Pi, against
a librnnoise built there, settles it.

## 12. Licences and dependencies

| | licence | into GPL-3.0 maxibitx | brings |
|---|---|---|---|
| WDSP `emnr.c`, `anr.c` | GPL v2 or later | yes, with its copyright notice | `calculus` (929 KB of gain tables) for the Gamma gain. LSA (method 1) needs no table and measured close (§6) |
| WDSP `zetaHat` | GPL v2 or later | yes | a 60 × 60 table; but the trained gain is not recommended |
| RNNoise | BSD-3-Clause | yes | the library and its model (several MB of weights). Its build downloads the model from media.xiph.org. Raspberry Pi OS packaging not checked |
| libspecbleach | LGPL 2.1 or later | yes, as a library | FFTW3 (maxibitx already uses it); meson to build it |
| GTCRN | MIT | yes | 23.7K weights; onnxruntime (MIT) for the bench, or a port to C |
| the bench's WDSP port | GPL v2 or later (WDSP's) | yes | reads the tables from a WDSP checkout (`--wdsp`). None of WDSP's data is copied into this repository |

## 13. Risks and unknowns

- **White noise only.** Band noise is not stationary. QRN crashes defeat
  minimum statistics in both directions (CW study §13). RNNoise has never
  heard a QRN crash or an SSB splatter.
- **STOI is not an ear,** and is least trustworthy on neural output. Its
  ranking of the classical methods agrees with the literature: single-channel
  NR rarely improves intelligibility. Its RNNoise number is the one to
  check by listening.
- **Musical noise is measured, not judged.** LKR says RNNoise's residual
  is the spikiest. It may still be the least annoying, because there is
  so little of it.
- **The neural models' training is not radio.** Both learned everyday
  noise. Both erase CW. Either may treat an SSB carrier, a heterodyne or
  a splatter in ways no bench of white noise can show.
- **The RNNoise model is a moving target.** Thetis loads models at run
  time, and v0.2's is not the paper's. Any adoption pins one model.
- **The level problem** (§8.1) has a solution on paper only.
- **The bench's speech is read speech,** clean and studio-recorded. Real
  SSB is compressed, clipped, sometimes splattered, and the operators are
  of all kinds.

## 14. Recommendation

0. **Listen to the WAVs** (§16): the first clip at +3 and +10 dB through
   every variant. In particular, nr2 against nr3, and nr3 against nr3_agc.
1. **Record §9's band noise and off-air SSB,** and run the bench on them.
   This is the step the noise blanker study showed can't be skipped.
2. **If the classical NR is enough to your ears:**
   - **Build** a spectral NR for voice in the CW study's seam: the CW
     study's design with voice constants, or a port of WDSP's EMNR at
     12 kHz with a 21–32 ms frame. Both measured the same.
   - **Defaults:** OSMS noise, the AE filter, and the Gamma gain if the
     table is carried, LSA if not.
   - **Size:** about 400 lines of C, negligible CPU, no new dependency.
   - **Switching:** off by default; USB and LSB only, until CW constants
     are added from the CW study.
3. **If a neural NR is clearly better to your ears and on real noise:**
   - **GTCRN first, for the Pis.** It measured a little below RNNoise
     (about 4 dB of predicted intelligibility against 5.5). Its cost is
     known (about half of stage 1 per block, by count), it is MIT, and it
     is small enough to port to plain C with no library. RNNoise v0.2's
     cost on the Pis is unknown.
     The step before building is a C port checked against the ONNX model,
     timed on both Pis.
   - **RNNoise if the ear prefers it and the Pis can run it** (§11): a
     second NR in the same seam, at 48 kHz, its level held steady (§8.1).
     It would be the first external DSP library maxibitx links.
   - Either way: voice only, off in CW, CWR and DIGITAL.
4. **Not NR1 as voice noise reduction.** If carriers and heterodynes turn
   out to be the complaint, the answer is a notch (WDSP's `anf.c`, the
   same LMS aimed the other way). That is a separate small study.
5. **Not the trained gain,** and not WDSP's 85 ms frame as-is.
6. **Not NR4.** On this bench it is NR2 with more musical noise and less
   noise removed. If the real recordings say otherwise, it is a small
   library to add.
7. **A 2.4 kHz SSB width is worth offering** on its own, beside the CW
   widths: 1.1 dB less noise, nothing lost. Narrower ones gain nothing
   measurable.

## 15. Decisions wanted

1. After listening: is any voice NR worth having? Classical, RNNoise, or
   both?
2. Make §9's recordings now, before deciding?
3. Classical: the CW study's NR with voice constants, or a WDSP EMNR port
   (familiar to Thetis users, "NR2"; the Gamma table, 929 KB, or LSA
   without it)?
4. Neural: GTCRN ported to C (small, MIT, no library), or RNNoise as a
   library, or neither? Either needs timing on both Pis first.
5. Control names, if two are built: NR / NR2, or NR / AI?
6. CW: keep NR off in CW, or add the CW study's CW constants at the same
   time?
7. Add a 2.4 kHz SSB width to stage 1's choices?

## 16. Reproducing the numbers

```
pip install numpy scipy pystoi
pip install --no-deps pyrnnoise        # for nr3: a librnnoise build (or --rnnoise LIB)
pip install onnxruntime                # for gtcrn, with --gtcrn
# GTCRN: github.com/Xiaobin-Rong/gtcrn, stream/onnx_models/gtcrn_simple.onnx
# libspecbleach: github.com/vu3rdd/libspecbleach, built with
#   meson setup build --buildtype=release && ninja -C build
#   (the library is build/src/libspecbleach.so)
# WDSP's tables: a Thetis checkout's "Project Files/Source/wdsp" (calculus,
# zetaHat.c, FDnoiseIQ.c), read in place, nothing copied
# Speech: github.com/librosa/data audio/{198-209-0000,3436-172162-0000,
# 5703-47212-0000}.hq.ogg, CC BY 4.0, converted:
#   ffmpeg -i X.hq.ogg -ac 1 -ar 48000 X.wav

python3 tools/nr_study/voice_nr_bench.py \
    --speech 198-209-0000.wav 3436-172162-0000.wav 5703-47212-0000.wav \
    --wdsp WDSP --specbleach libspecbleach.so --gtcrn gtcrn_simple.onnx \
    --wav out/ --cw                                   # §6, §7: about 8 min
```

The random generator is seeded, so a run reproduces these tables. `--wav`
writes the first clip at +3 and +10 dB through each variant: 12 kHz mono,
at the same scale as the input, so level differences are real. §8.1's
level table was a separate run of the same library.

## Sources

- WDSP (W. Pratt, NR0V): `anr.c`, `emnr.c`, `rnnr.c`, `sbnr.c`, `RXA.c`,
  as carried by Thetis 2.10.3.15 (github.com/ramdor/Thetis, "Project
  Files/Source/wdsp"); Thetis release notes 2.10.3.11–2.10.3.15.
- J.-M. Valin, "A Hybrid DSP/Deep Learning Approach to Real-Time
  Full-Band Speech Enhancement," MMSP 2018, arXiv:1709.08243; RNNoise,
  github.com/xiph/rnnoise.
- libspecbleach (L. Dato), github.com/lucianodato/libspecbleach, and
  VU3RDD's fork used with WDSP, github.com/vu3rdd/libspecbleach.
- X. Rong et al., "GTCRN: A Speech Enhancement Model Requiring Ultralow
  Computational Resources," ICASSP 2024; github.com/Xiaobin-Rong/gtcrn.
- CoFi-Lite, arXiv:2607.10142 (2026).
- H. Schröter et al., "DeepFilterNet2: Towards Real-Time Speech
  Enhancement on Embedded Devices for Full-Band Audio," arXiv:2205.05474,
  and "DeepFilterNet: Perceptually Motivated Real-Time Speech
  Enhancement," arXiv:2305.08227.
- R. Martin, "Noise power spectral density estimation based on optimal
  smoothing and minimum statistics," IEEE Trans. Speech Audio Proc. 9(5),
  2001.
- T. Gerkmann and R. C. Hendriks, "Unbiased MMSE-based noise power
  estimation with low complexity and low tracking delay," IEEE Trans.
  ASLP 20(4), 2012.
- S. Rangachari and P. C. Loizou, "A noise-estimation algorithm for highly
  non-stationary environments," Speech Communication 48, 2006.
- Y. Ephraim and D. Malah, "Speech enhancement using a minimum mean-square
  error short-time spectral amplitude estimator," IEEE Trans. ASSP 32(6),
  1984, and "... log-spectral amplitude estimator," 33(2), 1985.
- C. H. Taal et al., "An algorithm for intelligibility prediction of
  time-frequency weighted noisy speech," IEEE Trans. ASLP 19(7), 2011
  (STOI).
- Y. Uemura et al., "Musical noise generation analysis for noise reduction
  methods based on spectral subtraction and MMSE STSA estimation," ICASSP
  2009 (log kurtosis ratio).
- P. C. Loizou and G. Kim, "Reasons why current speech-enhancement
  algorithms do not improve speech intelligibility," IEEE Trans. ASLP
  19(1), 2011.
- Linrad (SM5BSZ), sm5bsz.com/linuxdsp/linroot.htm; W3SZ, "A User's
  Discussion of Linrad" (DUBUS 2002).
- AetherSDR documentation, "Choosing the right noise reduction";
  clap-nr (DorsetDevStudio); DSPham (G. Whaley); Hermes-Lite list,
  "Artificial Intelligence noise reduction" (2023).
- V. Panayotov et al., "LibriSpeech: an ASR corpus based on public domain
  audio books," ICASSP 2015 (the speech clips, CC BY 4.0).
