# DSP design notes

Home for DSP design notes — measured data, derivations,
and concrete specs to build against, kept separate from the
"how the shipped code works" docs elsewhere in `docs/`.

Each doc in this folder should open with a `Status:` line stating whether
it's proposed, in progress, or implemented, following the convention
already used in `antialias_filter_design.md`.

## Contents

- [`tx_cw_keying_spectrum.md`](tx_cw_keying_spectrum.md) — CW keying
  sidebands against ARRL's Clean Signal Initiative mask: the mask and
  how it is read, DL1YCF's 9 ms ramp, the old and new ramps compared,
  what the transmit path did to the keying at reduced power, and how to
  check a signal on the bench (`test-cw-shape`) and off the air
  (`tools/cw_shape.py`), with W1AW measured off the air as a worked
  example. §9 traces the signal from the envelope to the PA: three
  software contributors beyond 600 Hz (`vfo.c`'s sine table and its
  third harmonic at −86.8 dBc, and the pipeline's sideband zero, both
  fixed 6 December 2026 - the bandpass now chooses the sideband; and the
  limiter shaving CW by 0.005 dB, still to decide), each with a fix the
  bench shows restores the design, and models of the DAC's noise, the crystal filter, PA
  compression and supply sag; PA compression is the likeliest way to lose
  CSI margin. Status: implemented; the sBitx's own RF still to be
  measured.
- [`interfaces_and_codec_bringup_notes.md`](interfaces_and_codec_bringup_notes.md)
  — why the interfaces and the codec bring-up are built as they are: the
  HPSDR parser and pacer bugs, the "buzzsaw" status bytes, the USB
  gadget's history and FLRig, the WM8731's mixer controls, the TX worker
  thread. Status: record, gathered from the retired docs 01, 04 and 05.
- [`sbitx_filter_measurements.md`](sbitx_filter_measurements.md) — the
  sBitx's 40 MHz crystal filter and its four low-pass filters, measured
  with a noise source (`tools/xtal_sweep.py`, `tools/lpf_sweep.py`):
  widths, ripple, skirts, the second mixer's image, each band's filter
  and its harmonic attenuation, and the recommended `xtal_filter_center`.
  Status: measured 22 November 2026; transmitted harmonics still to be
  measured.
- [`rx_artifacts_and_spur_survey_study.md`](rx_artifacts_and_spur_survey_study.md)
  — the kinds of receiver artifact (spurs, birdies, images, IMD,
  aliasing, combs, ripple) and how each moves when you tune; those met
  so far on the sBitx, their causes, impacts and remedies; which are
  fixed by layout, shielding and supply filtering and which by design;
  and the design of a dummy-load spur survey that classifies internal
  spurs by how they move, with the first measured runs on the sBitx.
  Status: survey built (`tools/spur_survey.py`) and in use.
- [`antialias_filter_design.md`](antialias_filter_design.md) — measured
  crystal filter response and the FIR anti-alias filter spec derived
  from it for the RX chain. Status: implemented (`antialias.c`).
- [`tx_power_calibration.md`](tx_power_calibration.md) — why sbitx's
  per-band TX scale table doesn't transfer to minibitx's pipeline
  unchanged, and a step-by-step wattmeter procedure (one QRP CW
  frequency per band) to re-derive per-band values for a flat 5W.
  Status: done - all 9 bands bench-confirmed in the 4.7-5.5W target
  window.
- [`tx_test_tones_and_alc.md`](tx_test_tones_and_alc.md) — the TX
  test-tone generator (single and two-tone), the carrier-offset check
  and two-tone calibration it enables, and the digital ALC plan.
  Status: generator built and bench-tested; the rest proposed.
- [`tx_direct_to_dac_cw_history.md`](tx_direct_to_dac_cw_history.md)
  — the original CW-only TX scheme (a second, IF-shifted oscillator in
  `cw.c` and a clk2 correction in `radio.c`), formerly
  `03_tx_processing_pipeline.md`. Status: historical - replaced by
  `tx_pipeline.c` ([`00_intro.md`](../00_intro.md) §7).
- [`usb_uac_decimation_design.md`](usb_uac_decimation_design.md) — the
  96kHz->48kHz decimating lowpass that makes `usb_gadget.c`'s UAC2
  gadget actually deliver the 48kHz it advertises, cascaded after
  `antialias_filter_design.md`'s own filter. Status: implemented
  (`decim48k.c`), bench-verified numerically and now against a real
  UAC2 host too (WSJT-X decoding FT8).
- [`rx_gain_and_level_calibration.md`](rx_gain_and_level_calibration.md)
  — how to approach checking/tuning RX gain now that IQ audio actually
  reaches a real UAC2 host: why raw peak levels are relative-only
  without a separate calibrated-signal-generator step, why that has to
  wait on confirming the WM8731 `Line` input level (currently an
  undocumented fixed 80%) is itself set correctly, and the recommended
  noise-floor/strong-signal checks to do first. Status: proposed - a
  design discussion recorded ahead of any code.
- [`rx_audio_demod_design.md`](rx_audio_demod_design.md) — the local CW
  audio monitor (`rx_audio.c`): the product-detector-plus-BFO design, why
  a fixed output gain couldn't work once real signal levels were
  measured on the bench (and the AGC that replaced it), the WM8731
  `Master` L/R independence fix that came out of the same debugging
  session, the two-stage (v3) filtering that replaced v1/v2's single
  combined filter - a wide complex image-reject bandpass decoupled from
  a separate, narrow post-demod selectivity filter - and, following an
  on-air report of a 3kHz-away CW signal still being clearly audible, the
  two-step chase to fix it: first a 4-section cascaded biquad (an
  improvement, but a resonator cascade's skirt never gets truly steep no
  matter how many sections), then replacing that outright with a fixed
  8-pole elliptic (Cauer) design - the same math a real crystal ladder
  filter's synthesis uses, landing in a real CW crystal filter's shape-
  factor range - deliberately not runtime-adjustable, plus the group-
  delay/ring-time cost that bought, and a settling-time fix to the test
  harness needed to measure the improvement correctly. Then a second
  on-air report - the sharp elliptic filter's own edges weren't
  audible - traced to the AGC measuring stage 3's output and canceling
  out its own selectivity before it reached the codec; fixed in two
  steps, first by moving the AGC's envelope to stage 2 (fixed the
  reported problem, but surfaced a further, more severe case of the
  real-audio folding effect), then by moving it again to the raw input
  I/Q itself, before stage 1 - frequency-independent by construction, so
  no downstream stage's selectivity can leak into the AGC's gain at all,
  which recovered the filter's full ~99dB selectivity in actual heard
  output and reproduced the folding artifact at its original, honest
  depth instead of hiding or exaggerating it.
  Status: implemented; first on-air CW copy confirmed (2026-09) against
  v1's filter, v2's image-reject filter also on-air confirmed (signals
  fade below ~500Hz sidetone pitch, matching the bench prediction), v3's
  stage split and the 4-section cascade are both bench-verified
  numerically but not yet re-confirmed on air; the raw-input AGC fix is
  bench-verified (including against the originally-reported problem) and
  now on-air confirmed for the single-signal case too (2026-09, W1AW code
  practice - the filter and AGC "work very nice"), but still not tested
  with two simultaneous signals in one buffer, on the bench or on air
  (see the doc's §8.8/§10).
- [`rx_narrow_filter_fft_vs_elliptic.md`](rx_narrow_filter_fft_vs_elliptic.md)
  — a measured comparison of stage 3's two implementations (the fixed
  8-pole elliptic IIR above, and `rx_filter.c`'s FFT overlap-save
  filter), prompted by an on-air report that the FFT one "lets a lot of
  wideband hiss and far-off-center signals get through." The headline
  result is that the reported symptom is **not reproduced**: the FFT
  filter is narrower at -3dB, 30-55dB deeper across the stopband, passes
  0.8dB less broadband noise, and sits 13.6dB quieter between CW
  elements. The real difference is time-domain and confined to keying
  transitions — 16.0ms of group delay against the elliptic's 2.6ms, and
  8.5ms of *pre*-ringing that a causal IIR cannot have at all. Also
  records a measurement error made and corrected along the way (a
  missing guard band around key transitions produced a
  plausible-looking +4.5dB result in the opposite direction), what was
  ruled out and how, the impulse-length tradeoff table if shortening
  `RX_FILTER_IMPULSE_LEN` turns out to be the answer, and why that
  constant is an accident of the FFT and ALSA period sizes rather than
  anything CW asked for. The note's §11 then acts on the time-domain
  finding: a minimum-phase realization of that same magnitude response
  (`filter_min_phase()`, rigctld `u`/`U MINPHASE`, on by default when the
  FFT filter is selected) cuts group delay to 4.5ms and a keyed element's
  settling time to 8.7ms, agrees with the linear-phase filter to within
  0.06dB across the passband, and has no pre-ringing at all — which also
  removes the mechanism behind the leading hypothesis for the "hiss"
  report. Then §12 takes the other route entirely: since the FFT filter
  existed to make pitch and width adjustable, and elliptic coefficients
  merely can't be designed *at runtime*, stage 3 now carries a bank of
  24 elliptic filters pre-designed offline (six pitches x four
  widths, `tools/gen_narrow_filters.py` -> `src/narrow_filter_bank.h`) and
  switches between them - quantized pitch/width at no CPU cost and no
  time-domain penalty, with the switching transient measured at 2dB
  settling in 14ms. Records why the pitch axis needs the software BFO to
  move with the filter (38dB of self-attenuation at the narrowest width if
  it doesn't). §13 then closes the gap §12 left: the TX sidetone has to move
  with the pitch too, because the pitch is the beat note meaning "he is on
  my dial," so zero-beating against a stale sidetone transmits off frequency
  by the difference - `radio_set_cw_pitch()` moves the RX BFO, the filter,
  the sidetone and the CW IF shift together. Records the measurement that
  the carrier stays on the dial to within half a rotate bin at every pitch,
  and the pre-existing ~9Hz low placement that measurement exposed. Still
  open: the choice of rungs, and which implementation should be the default.
  §15 then measures the two stages *together* for the first time
  (`src/rx_audio_impulse_test.c`, `make test-rx-audio-impulse`) and corrects
  §7's guess: there is no pre-duck before an interferer becomes audible
  (0.00dB measured), and the AGC ducks all three realizations identically to
  0.01dB, so it cannot be why they sound different. The real cost is on the
  wanted signal - the AGC flattens a keyed element's own onset in proportion
  to the filter's group delay, +2.22/+1.74/+0.82dB of transient for
  elliptic/min-phase/linear-phase - which means the AGC converts the filters'
  15ms spread in attack into a 1.4dB spread in punch, and is why the bench
  numbers and the listening reports were hard to reconcile. Aligning the gain
  to the group delay recovers 1.1-1.5dB on every element; tested in a scratch
  patch, not committed, with implementation notes and a record of the harness
  mistake (a burst period shorter than the AGC release measures its own
  recovery curve) that first inverted the result. §16 then records the decision the
  note had been building toward: the FFT filter becomes the default, linear
  phase is retired from the control surface but kept reachable because Case E
  and the impulse harness verify against it, the panel is rebuilt to ask one
  question at a time after a UI defect led to a long stretch of comparing the
  wrong things, and the elliptic bank is kept deliberately - the cheap filter
  for a Pi Zero 2W, the odd-block-size fallback, and still the faster of the
  two on attack. §17 then corrects §16's own cost argument, prompted by an
  operator seeing no change in `top` when switching filters: both filters run
  every block whatever is selected, so the cheap one's cheapness is never
  collected, the measured gap is only 2.6x (19.9us against 7.6us per block on
  x86, both under 0.2% of the block period), and on a Cortex-A53 the serial
  double-precision biquad cascade is the *less* favourable of the two - so
  the retention argument rests on the odd-block-size fallback and the attack,
  not on cost. Includes the shape of a fix if the saving is ever wanted.
- [`iq_stream_design.md`](iq_stream_design.md) — a third, minimal I/Q
  export path (`iq_stream.c`), independent of both `hpsdr_p1.c` (single-
  client - a second HPSDR client would silently steal its stream) and
  `usb_gadget.c`'s UAC2 gadget - built so `tools/rigctl_panel.py`'s
  spectrum display can get real I/Q without implementing either
  protocol, and so several such clients can be subscribed at once.
  Status: implemented, bench-verified end to end (wire format,
  multi-subscriber fan-out, subscriber timeout, the Python client's FFT
  decode/scaling) against synthetic test tones over localhost; not yet
  confirmed over a real LAN or against real RF.
- [`rx_uac_out_digital_mode_bandwidth.md`](rx_uac_out_digital_mode_bandwidth.md)
  — chases an on-air report that SparkSDR on `hpsdr_p1` I/Q decodes ~10x
  more FT8 than WSJT-X on the UAC2 gadget's audio (`rx_audio.c`'s
  `uac_out` tap). The root cause came from a simultaneous A/B, with
  both consumers fed the identical I/Q: `rx_audio.c` was a CW-only demod
  in every mode, adding a 700Hz pitch offset and - because maxibitx's
  raw I/Q is spectrally inverted - receiving the *lower* sideband.
  FT8 above dial only leaked through stage 1's -40..-75dB stopband,
  folded around 700Hz, while FT8 below dial arrived mirrored and
  undecodable. Along the way: passband sweeps with the narrow filter on
  and off, and a real but secondary clipping bug (zero headroom in
  `UAC_RX_AUDIO_SCALE`, now 15dB). The note keeps, and explicitly
  corrects, the earlier conclusions that stage 1 was fine and clipping
  was dominant, along with a misdesigned test that briefly got the
  right hypothesis dismissed. Status: **implemented** - a mode-aware
  demod (`rx_audio_set_demod()`, `DIGITAL` → USB, no BFO offset,
  sideband chosen by one input conjugation), CW bit-identical to
  before. **On-air confirmed (2026-09-21):** the inversion constant's
  sign was checked directly (+100Hz dial step moves signals left), and
  a simultaneous A/B against SparkSDR now matches it (~40 decodes
  each in one 20m interval, SNRs typically within 1dB) - the ~10x
  deficit is closed. §11 then closes the trap §2 identified and §7
  retired as an explanation: nothing tied the narrow CW filter to the
  mode, so an operator arriving from a CW session could hand WSJT-X a
  300Hz slice of a 2.7kHz mode, with poor decodes as the only symptom.
  `radio_set_mode()` now holds stage 3 out of circuit in `DIGITAL` and
  releases it on the way out, remembering whatever the operator had set,
  and `u NARROW` reports the effective state so no client is told the
  filter is in when it isn't. Enforced in the daemon rather than the
  panel deliberately: WSJT-X sets the mode itself over CAT and never
  opens the panel, so a greyed-out checkbox would have guarded the one
  client that doesn't need guarding.
- [`cw_breakin_and_i2c_costs.md`](cw_breakin_and_i2c_costs.md) — two
  investigations run together because they share a call path: what I2C
  activity costs the RX/TX chains, and what actually limits break-in CW.
  Both answers are "not the thing you'd expect." **I2C:** no I2C exists
  anywhere on the real-time audio path (`audio_loop()` traced end to end),
  and nothing polls — the bus is idle except when something is tuned or
  keyed, so an I2C-induced xrun is designed out rather than merely absent.
  But one `si5351bx_setfreq()` is 17 bit-banged transactions (~4.8ms at an
  assumed 100kHz), half the traffic on every T/R cycle is provably
  redundant when RIT is zero, and `i2cSendRegister()`'s retry loop has a
  340ms worst case. Includes a verified comparison against sbitx 5.401,
  where `read_power()` runs a userspace busy-wait bit-banged read *inside*
  `tx_process()` on every TX block — and still pays the address phase on
  boards with no SWR bridge fitted; the INA260, by contrast, is 1Hz on the
  UI thread and off by default. maxibitx needs none of it because its ALC
  is open-loop. **Break-in:** the Si5351 is not the limit (no PLL reset is
  ever issued on a retune, the step is 35ppm, and I2C delivery swamps any
  settling), the 20ms delay everyone reads as T/R settling is actually
  `EXT_PTT`→`TX_LINE` amplifier sequencing, and the keying granularity is
  one audio block (10.667ms). Carries the full key-down→RF and key-up→RX
  budgets, a testable prediction that the first element of every
  transmission is truncated by 30-40ms, the arithmetic showing why full
  QSK is out of reach, and a proposed (not implemented)
  `ext_ptt_delay_ms` setting. Status: **investigation only, nothing
  measured on hardware** - measurement recipes included. The truncation
  prediction is revised by `cw_keyer_design_study.md` §8, which counts
  the ALSA playback queue this note left out.
- [`cw_keyer_design_study.md`](cw_keyer_design_study.md) — feasibility
  of an electronic keyer (straight, bug, ultimatic, iambic A/B, text to
  CW, 1-60 WPM) built on the reference sbitx `dev-54bugfixes` keyer, with
  block-level key handling and sample-level envelope and oscillator.
  Feasible, and `cw.c` already has the requested structure. Measured with
  tools in `tools/keyer_study/`: the reference keyer reads its paddles
  every ~1ms from the GTK timer, not at 96kHz; its envelope table is one
  value short, leaving a single zero sample at the top of every rise and
  the start of every fall; both tables give marks 1.56ms light (46%
  weighting at 60 WPM), fixable with a 150-sample compensation derived
  from the table; plain block polling leaves a 3-5ms zone per keyer
  decision in which the outcome can flip (about a fifth of a dit at
  60 WPM) and can miss sub-block taps; kernel-timestamped GPIO edges,
  drained once per block through the uAPI maxibitx already uses, remove
  all of that for a fixed one-block delay. The dominant latency is
  neither: the ~29ms ALSA playback queue, which sidetone and RF share -
  so cutting it also cuts the T/R switch's head start, answered by a
  right-channel-only RF delay. Proposes one seam (`keyer_run_block()`)
  with a straight-key stub for removal. §14-§17 record the decisions taken
  after review and are the build specification: a keyer written from
  scratch (iambic A/B, ultimatic, bug, straight, text) with golden cases
  runnable in `keyer_spec_model.c`; paddle edges read by a thread woken on
  each edge, which also requests TX early; mono-plug detection; paddle
  reversal; and 1:1 weighting from the unchanged table by starting every
  fall 150 samples after key-up (that table has since been replaced by
  DL1YCF's ramp, which needs no hold: `tx_cw_keying_spectrum.md`). Status: **study and specification; the
  weighting correction is implemented in `cw.c`** and checked by
  `test-cw` (every mark and space within 0.23 samples of the key times),
  and so is **the input path, `key_input.c`**: kernel-timestamped edges
  read by their own thread, leading-edge debounce, early TX request,
  mono-plug detection and paddle reversal (tip = dot by default; tip is
  BCM 5 on a DE board), with marks placed within a sample of the key's
  edges anywhere in a block; and so is **the keyer, `keyer.c`**: bug,
  ultimatic, iambic A/B and straight key at 1-60 WPM, identical to the
  specification model sample for sample on random input, selected with
  rigctld `U KEYER`/`L KEYSPD`, CAT `KS` or the panel; and **text to CW,
  `morse.c`**: rigctld `b`/`\stop_morse`, CAT `KY` and the panel's text
  line, with Kenwood and `<AR>`-style prosigns each translated at their
  own surface, exact `3T`/`7T` spacing, a paddle touch stopping it, and a
  word-space hang floor at slow speeds. The playback queue is measured on a Pi 4
  (28.0-28.8ms, within 1ms of the derivation), and so is the T/R race,
  with `MAXIBITX_TR_TIMING`: 6-10ms spare at four periods, ~13ms clipped
  at two, as predicted.
- [`tci_design_study.md`](tci_design_study.md) — whether maxibitx can
  offer TCI (Expert Electronics' Transceiver Control Interface: one
  WebSocket carrying text commands, RX/TX audio and I/Q) beside
  `hpsdr_p1.c` and the USB gadget. Feasible, and every radio function
  behind it already exists; the new parts are a small WebSocket server
  and the protocol layer. TCI complements rather than replaces HPSDR:
  the programs that connect as TCI clients are digital-mode programs
  (JTDX, MSHV, WSJT-X Improved), loggers and Hamlib's TCI backend, while
  the panadapters maxibitx serves over HPSDR are TCI servers themselves.
  Collects, from the clients' and three other servers' source, the
  compatibility rules no spec states (lowercase keywords, one command per
  message, an echo of every set, `start;` before `ready;`, a sensor value
  that must contain a decimal point), maps TCI's commands onto `radio.h`,
  `sound.h` and the keyer, sizes the streams, covers CW macros through
  `keyer_send_text()`, and proposes four files, an order of work with a
  harness per step, NCM over USB as an option, and six decisions to take
  before building. §14 records the decisions (port 50001, CW and CWR only,
  no transmit sensors, I/Q in the first delivery, no NCM yet), §15 the
  server as built - `tci_ws.c`, `tci.c`, `tci_stream.c`, 1925 lines, with
  the study's claim about rigctld `T` taking the mic corrected - and §16
  the testing: two loopback harnesses (`test-tci-ws`, `test-tci`), and
  Hamlib's own TCI client driving a stubbed server. §17 then adds CW over
  TCI (`tci_cw.c`): `cw_macros` with prosigns and in-text speed changes,
  `cw_msg` with its callsign fed a character at a time so it can be
  corrected as it goes out, `callsign_send`, `cw_macros_stop`, terminal
  mode - checked by running the real keyer and reading back what it keys.
  Status: **implemented** (WebSocket, control, receive and transmit audio,
  I/Q, CW text) and bench-tested; **on the air, I/Q only so far**, the
  right way up in sdrOxide as a TCI panadapter client; NCM not built.
- [`zbitx_port_study.md`](zbitx_port_study.md) — whether maxibitx can
  run headless on the zBitx with a Pi Zero 2W, read against the zbitx
  `devcwmod` code. The boards share every common signal's pin; the
  zBitx adds RX_LINE (BCM 15, the UART's receive pin) and LPF_E (BCM 12,
  maxibitx's EXT_PTT on the sBitx), uses its LPF relays only while
  transmitting, and keeps its si5351 on a different I2C bus beside an
  RP2040 front panel. Proposes one codebase with every board difference
  in `radio_hw.c`, the board named by a required `sbitx_version` line in
  `hw_settings.ini` (§9: no line, no start; no zBitx transmit until it
  is calibrated), a zBitx T/R sequence, and the `zmax` branch merged
  back to `main`; flags the Zero 2W's CPU (stage 1's 327-tap FIR
  dominates the receive cost) and the 15 m LPF assignment as the things
  to settle, and plans a receive-only first step. Status: step 1
  (receive only) built and receiving on a zBitx, with its Pi Zero 2W's
  CPU measured and stage 1 vectorized for it (§10), and the crystal
  filter measured (§11); step 2 built, transmitting into a dummy load and
  calibrated to 2 W on every band, as safe defaults in
  `data/hw_settings_zbitx.ini` (§12), on frequency on the air, with
  DIGITAL over TCI, the CW T/R timing and the SSB sidebands checked; SSB
  from the microphone still to try.
- [`zbitx_rx_pipeline.md`](zbitx_rx_pipeline.md) — the zBitx's own
  receive chain (drexjj/zbitx `hpsdr-iq`), antenna to speaker, loopback,
  TCI and HPSDR, in the style of `../02_rx_processing_pipeline.md`. The
  IF is 28,125 Hz; `rx_linear()` mixes it to baseband by rotating FFT
  bins (exact only for an even `center_bin`), and only `iq_baseband.c`
  makes time-domain I/Q. The 1025-tap channel filter is good enough to
  carry the unfiltered decimations after it; ANR's bin smoothing (93.75 Hz
  AM), the RX EQ and the unlocked filter re-plan are not. Performance:
  `-O0` default build, double complex FFTs of real data, NR over all
  2048 bins. Status: analysis only, nothing changed in either repo.
- [`rx_cw_noise_reduction_study.md`](rx_cw_noise_reduction_study.md) —
  whether, where and how to add noise reduction to the local CW audio,
  measured with `tools/nr_study/` (keyed CW in white noise through a model
  of stage 3 and each candidate). NR buys comfort, not copy: at −9 dB the
  best variants make the gaps 12–13 dB quieter for about 5 dB of signal,
  and no spectral NR decodes more dit slots than the filter alone. The 150
  Hz filter is the copy tool (errors 7.8% → 3.2% at 20 WPM, 13.2% → 7.0% at
  35 WPM). NR can't go inside stage 3's FFT: per-bin gains there alias
  (−13 dB, measured). It goes in its own 6 kHz stage between stage 3 and
  the AGC's gain multiply, with the gain delayed to match and `uac_out`,
  the S-meter and DIGITAL untouched. The sbitx's DSP and ANR are modelled
  line for line: each cuts the signal nearly as much as the noise, and ANR
  amplitude-modulates every block by 2.3 dB. A line enhancer copies well on
  one signal but costs a weaker second station in the passband (0.8% → 5.0%
  errors). Recommends listening to the WAVs first, then, if wanted, a
  CW-tuned MMSE-LSA spectral NR, 128-point at 6 kHz (≈ 22.5 ms latency,
  ≈ 4% of stage 1), off by default. Status: **proposed** - a study, nothing
  built.
- [`rx_voice_noise_reduction_study.md`](rx_voice_noise_reduction_study.md)
  — noise reduction for SSB voice and general listening, against what the
  best open-source receivers use, measured with
  `tools/nr_study/voice_nr_bench.py`: speech in white noise through
  stage 1, then WDSP's NR1 (LMS) and NR2 (EMNR, in nine settings), ported
  line for line from Thetis 2.10.3.15; RNNoise (NR3) and libspecbleach
  (NR4) as libraries; GTCRN (2024, MIT) as its ONNX model; and narrower
  SSB filters as the baseline. RNNoise raises predicted intelligibility
  (STOI) as much as 5–6 dB more SNR would and removes 31–39 dB of pause
  noise; GTCRN 3.6–4.4 dB up to +10 dB SNR, from a model a quarter of
  RNNoise's original size; NR2 at its defaults about 1 dB, with 15–20 dB
  removed and little musical noise; NR4 up to 1.7 dB, gentler and more
  musical; NR1 makes voice slightly worse; a 2.4 kHz filter takes 1.1 dB
  of noise and changes nothing else, and narrower ones gain nothing. The
  CW study's spectral NR with voice constants matches NR2 with a 32 ms
  frame instead of 85 ms. Both neural models need a steady input level
  (Thetis's per-frame AGC option wrecks RNNoise at high SNR) and erase
  CW; GTCRN through onnxruntime costs 1.1 ms per frame, mostly overhead,
  and would be ported to C. On CW none of them beats the CW study's
  design. Linrad has no voice NR. Recommends listening, then recording
  real band noise and off-air SSB (`tci_client.py --iq-wav`) before
  choosing a classical NR or a neural one (GTCRN first) for USB/LSB in
  the CW study's seam, and offering a 2.4 kHz SSB width. Status:
  **proposed** - a study, nothing built.
- [`rx_noise_blanker_study.md`](rx_noise_blanker_study.md) — a noise
  blanker on the 96 kHz I/Q, measured with `tools/nb_study/` (a model of
  the crystal filter, the anti-alias filter, stage 1 and the AGC, with
  impulses and strong signals). There an impulse is 0.22 ms wide at
  −20 dB; after the CW filter, 10.7 ms. Unblanked, 40 dB impulses at 120 a
  second raise the floor 17 dB and pull the AGC down 16 dB. WDSP's `anb`
  and `nob`, read from source, have no slew-rate, pulse-width or
  duty-cycle safeguards, and `anb` clicks on every strong over (+17 to
  +46 dB). The first design proposed adds a step test, a 3 ms width limit
  with lookahead, and an average that blanked samples don't feed; it left
  keyed CW untouched. A 5–10% duty cut-out would turn it off on ordinary
  power-line noise (5–29% blanked while removing 16–44 dB). Zeroing chops strong stations (+27 dB in the CW filter 800 Hz
  away); subtracting the radio's impulse response, as Linrad does, cut
  that to +10 dB. §10, from real 40 m static: the crashes are 2–5 ms blocks
  of dense noise across the whole 27 kHz, which that design's step test
  misses. A wideband test (6 of 8 slices of the band jumping together, from
  a 64-point FFT every 0.17 ms) replaces it: on the four captured crashes
  the loudest millisecond near the dial fell from 27–35 dB over the median
  to 10–20 dB (WDSP's `anb`, 17–25), with strong keyed CW and voice still
  untouched on the bench. Cut-out 50%, delay about 0.5 ms. Status:
  **proposed** - a study, nothing built.
- [`rx_cw_spot_design.md`](rx_cw_spot_design.md) — SPOT, auto zero-beat
  for CW, one shot: the strongest tone in the narrow filter over the last
  1.5 s (averaged half-second Goertzel scans, 10 dB over the median), the
  dial moved onto it, RIT cleared, XIT kept. Searches 150 Hz beyond the
  filter, since a strong station's keying sidebands are still 13 dB up 55
  Hz away; measures from the BFO's real 698.73 Hz, not 700. Within 0.1 Hz
  down to −6 dB SNR in tests. Status: **built**; not yet tried on the air.
- [`rx_cw_decoder_study.md`](rx_cw_decoder_study.md) — maxibitx's CW
  decoder (`src/cw_decoder.c`), for hand-sent code at 5-35 WPM (Farnsworth
  at the slow end), and the study behind it, measured with
  `tools/cw_study/`: a model of hand-sent fists, QSO-like text, and a
  harness that runs sbitx's KB2ML decoder (`modem_cw.c`) off the radio.
  KB2ML lost most characters in its detector (10.67 ms steps, delays that
  scale with its own dot estimate); §7 is a fix for it (sbitx
  `decoder_fix`: mean CER over the grid 66% → 26%). Splitting a character
  almost always gives valid characters, so validity can't choose; gap
  statistics must. §8, the decoder as built: a 1 ms detector with its
  threshold in dB, then dots, dashes and the three gaps each learned from
  the signal (Otsu splits of the last 32 marks and 64 gaps), no WPM
  setting; mean CER 10.6% against the timing ceiling's 7.4%, machine and
  good fists decoded perfectly from 10 to 35 WPM and Farnsworth 5/18. §9,
  fading: a linear half-way threshold lost short 10-15 dB fades (67% CER
  over the fade cases); the dB threshold, 3.3%. §10, noise crashes: short
  false marks learned as dots sent the speed estimate to 60-100 WPM;
  marks now need 0.25 dot and 10 ms (light QRN at 15 WPM: 108% → 6%), and
  a 100 Hz envelope filter decodes 0 dB SNR (20 WPM: 16% → 0.8%). Text through rigctld
  `\get_cw_text` and the panel. Status: **built**, decoding well on the
  air; the text prior still to do.
