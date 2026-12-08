# tools/

Client-side utilities that talk to a running maxibitx over the network -
none of these run on the Pi as part of maxibitx itself, and none require
changes to build/run maxibitx (beyond whatever server-side support they
depend on, noted per tool below) - plus one developer check, a reader
for the raw-capture dump, and two scripts that start maxibitx and the
panel from the Pi's desktop.

## `capture_check.py`

Reads the raw-capture dump maxibitx writes on SIGUSR1
(`/tmp/maxibitx_capture_<date>_<time>.wav`: one second of the codec's
capture, both channels, before any processing; `src/capture_dump.h`).
For each channel it prints the level and DC, how many low bits are always
zero, the share of positive samples, the even samples' RMS against the
odd ones' and how often a sample repeats its neighbour; for L, how far
the spectrum mirrors itself about the 24 kHz IF, with the strongest
signals and the level at their mirror; the L-R correlation; and the
codec's 128-sample timing pattern on R, measured as maxibitx's start-up
check measures it (under 0.01 clean, about 0.9 patterned). What the
numbers mean when the receiver shows ghosts:
[`../docs/08_troubleshooting_and_bringup.md`](../docs/08_troubleshooting_and_bringup.md),
"A spectrum full of ghosts". Runs anywhere; Python 3 with numpy.

```
python3 tools/capture_check.py /tmp/maxibitx_capture_20261026_174829.wav
```

## `check_comments.py`

Checks source comments against the comment policy
([`../docs/code_comments.md`](../docs/code_comments.md)) and checks that
each source file's header names the file itself. Run it with
`make check-comments` (files changed vs `origin/main`) or
`make check-comments-all` (all of `src/`). Python 3, no extra modules.

## `cw_chain_study/cw_chain_trace.py`

Traces maxibitx's CW stage by stage, from `cw.c`'s envelope through
`vfo.c`'s tone, the float cast, and `tx_pipeline.c`'s one-sided filter,
rotation and limiter to the samples the codec gets, and can model the
old two-sided filter with its sideband zero and the old `vfo.c` table. It is a model in
Python of the C, line for line, that can switch each stage between how it
is built and an ideal version, and it prints the strongest line beyond
each limit of the CSI mask and DL1YCF's at every stage. `--check` compares
it as built with `./test-cw-shape --csv`'s spectrum. `--plot` draws the
design, as built and with fixes. `--hardware` takes the design through
models of what follows the codec: the crystal filter, DAC noise, PA
compression and bias, and supply sag. It is the bench behind
[`../docs/dsp_design_notes/tx_cw_keying_spectrum.md`](../docs/dsp_design_notes/tx_cw_keying_spectrum.md)
§9. Needs numpy and scipy; `--plot` needs matplotlib.

```
python3 tools/cw_chain_study/cw_chain_trace.py
python3 tools/cw_chain_study/cw_chain_trace.py --check cw_bench.csv --plot trace.png
python3 tools/cw_chain_study/cw_chain_trace.py --hardware
```

## `cw_mask_figure.py`

Draws the CW maxibitx is designed to send, 40 WPM dots keyed with
`cw.c`'s ramp (DL1YCF's, 9 ms), as a line spectrum against ARRL's Clean
Signal Initiative mask and DL1YCF's tighter limits, with each margin
marked (in red where missed), and prints the margins. With `--bench`, it
draws below that the whole transmit chain's spectrum from
`./test-cw-shape --csv`, on the same masks. It makes the figure in
[`../docs/dsp_design_notes/tx_cw_keying_spectrum.md`](../docs/dsp_design_notes/tx_cw_keying_spectrum.md)
§4. Needs `cw_shape.py` and `xtal_sweep.py` beside it, numpy and
matplotlib.

```
make test-cw-shape && ./test-cw-shape --csv cw_bench.csv
python3 tools/cw_mask_figure.py --bench cw_bench.csv docs/dsp_design_notes/tx_cw_keying_mask.png
python3 tools/cw_mask_figure.py design_only.png
```

## `cw_shape.py`

Measures the keying of a CW signal maxibitx hears, from the I/Q stream:
its keying sidebands against ARRL's Clean Signal Initiative mask (as
DL1YCF reads it: −20, −40 and −60 dBc beyond 90, 150 and 338 Hz), with
DL1YCF's own −80, −100 and −120 dBc beyond 600, 900 and 1200 Hz for
comparison; its speed and weighting; and, when it is strong enough, its
rise and fall times and chirp. It records 30 s, takes the strongest
keyed signal near the dial (or `--offset`), and prints each mask point,
each side, as PASS, FAIL, "can't tell" (within 6 dB of the noise) or
"another signal?" (something stronger than −20 dBc past 338 Hz). A peak
beyond 150 Hz standing 10 dB above the same offset on the carrier's
other side is another station, whatever its level, since keying
sidebands come in mirrored pairs: it is named and left out of the mask.
A second check compares short frames inside long elements, on the
edges, and in the gaps at 150, 338 and 600 Hz: keying sidebands are only
on the edges, while phase noise or hum (the transmitter's or the
receiver's) is there in steady key-down too. The
carrier's signal-to-noise and how far down the noise lets it see come
first: the −60 dBc point needs a signal about 65 dB above the noise in
2.5 kHz. `--plot` draws the spectrum with the masks and the noise level
(needs matplotlib), `--csv` writes it, `--save`/`--replay` keep a
recording to measure again, and `--simulate dl1ycf|bh5|hard` measures a
synthetic signal (`--snr`, `--wpm`, `--neighbour`) to check the tool.
To measure your own transmitter, key it into a dummy load and listen
with a second radio running maxibitx, its stream peak below −6 dBFS.
[`../docs/dsp_design_notes/tx_cw_keying_spectrum.md`](../docs/dsp_design_notes/tx_cw_keying_spectrum.md)
has the background. Needs `xtal_sweep.py` beside it, and numpy.

```
python3 tools/cw_shape.py --host sbitx.local --plot sig.png
python3 tools/cw_shape.py --host sbitx.local --offset 420 --save sig.npy
python3 tools/cw_shape.py --simulate dl1ycf --snr 30 --neighbour 1200
```

## `install_desktop_icon.sh` and `start_maxibitx.sh`

Starting maxibitx and the control panel from the Pi's desktop with one
icon. `bash tools/install_desktop_icon.sh` puts a maxibitx icon on the
desktop and in the applications menu (`--autostart` also starts it with
the desktop; `--remove` takes them away). The icon runs
`start_maxibitx.sh`, which:

- opens a terminal window titled maxibitx running `./maxibitx` from the
  repository, so its console stays in view;
- waits until maxibitx listens on rigctld's TCP 4532 (up to 30 s), then
  starts `rigctl_panel.py --fullscreen --host 127.0.0.1`;
- if maxibitx stops before that, doesn't start the panel and keeps the
  window open, ending `maxibitx stopped (exit status N) - press Enter`;
- with maxibitx already running, starts only the panel (if it isn't
  running either), so the icon also brings the panel back after Close
  panel.

Closing the terminal window stops maxibitx cleanly (SIGHUP, taken like
Ctrl-C); the panel's Stop radio stops both and closes the window. Both
scripts run through `bash`, so neither needs its executable bit. Needs
`lxterminal` (Raspberry Pi OS's terminal) or another
`x-terminal-emulator`, and `ss` and `pgrep`, which Raspberry Pi OS has.
The icon is `data/maxibitx_launcher.png`.

## `help_view.py`

The control panel's help. The panel's **?** button shows the user
manual, `docs/01_user_manual.md`, over its whole window: a top bar with
Back, Contents, the section's name and Close; the manual's chapters and
sections down the left, a tap on one jumping there (Contents hides them,
giving the text the whole width); and the text, with a scroll bar, on
the right. It reads the manual itself, so the help is always
the manual as it is in the repository. It shows headings, paragraphs,
lists, bold, code, links within the manual (Back returns from one),
code blocks, tables (one line per row) and the screenshots at half
size, and leaves out the manual's [TO BE COMPLETED] notes and any
section with nothing else in it. Close keeps its place for next time.
The text can't be dragged; the scroll bar scrolls it.

The panel finds the manual in `../docs/` beside its own folder. A copy
of the panel run without the repository (on another computer, say)
opens the manual on GitHub in the computer's web browser instead; with
no browser, the status line gives its address.

## `lpf_sweep.py`

Measures the sBitx's four low-pass filters through its own receiver. On
the sBitx the filters sit between the antenna and the first mixer, so at
each dial frequency the tool holds LPF_A, B, C and D in turn, and then
none (every relay off: the floor), with rigctld's `L LPF`, and reads the
received noise from the I/Q stream (the median over 1 to 10 kHz either
side of the dial, so a station there doesn't count). Everything but the
filter is common to the five states, so each filter's excess over the
floor, against LPF_A's (flat to about 30 MHz), is its response, with the
antenna and the receiver taken out. The five states are measured within
a couple of seconds, so the band rising and falling between
frequencies cancels; `--passes 2` measures each twice, the second time
in reverse order, which also cancels a drift within a frequency.

It prints each filter's passband loss against A and how much it
scatters, its -3 and -20 dB points, and its attenuation at the 2nd and
3rd harmonics of the bands it carries, and writes a CSV, the raw levels
(for `--replot`) and a plot if matplotlib is there. How deep it can see
is how far the source is above the receiver's own noise: antenna noise
gives the passbands, losses and cutoffs on the lower bands, a broadband
noise generator at the antenna jack the stopbands too. Where the source
runs out, it says so rather than drawing the floor as the filter.

```
python3 tools/lpf_sweep.py --host sbitx.local
python3 tools/lpf_sweep.py --host sbitx.local --passes 2 --step 100000 --stop 32000000
python3 tools/lpf_sweep.py --replot lpf_sweep_20261028_150000_raw.csv
```

The default, 1 to 40 MHz in 250 kHz steps, takes about 6 minutes and
switches the relays about 800 times. maxibitx never transmits through a
held filter: a transmission ends the hold. The hold is released and the
dial restored at the end, also on Ctrl-C. Needs a maxibitx with
`L LPF` on an sBitx, `xtal_sweep.py` beside it (it shares its rigctld
and I/Q code) and numpy.

## `rigctl_panel.py`

A touch-friendly control panel, laid out for the sBitx's 7-inch 800×480
screen and just as usable in a window on a laptop. It is a client like
any other: control over rigctld (`hamlib.c`, TCP 4532) and the spectrum
over the I/Q stream (`iq_stream.c`, UDP 4536), so it runs on the Pi
itself or anywhere on the network
([`../docs/06_api.md`](../docs/06_api.md)).

The screen, top to bottom:

- **Top row, where you are:** band menu, the frequency, RIT/XIT, the
  RX/TX light, volume, **?** for help, and the settings gear. The band
  menu remembers the last frequency used on each band.
- **RIT / XIT:** RIT or XIT picks which offset − and + change; they step
  by the digit picked on the frequency (the knob's step), at most 1 kHz
  a tap. The value between them is that offset (tap it to clear it).
  Under the frequency, each offset that is set says where it puts you,
  whichever is selected: green `RX 14.058.120` for RIT, then red
  `TX 14.057.000` for XIT beside it. RIT
  moves only the receiver, XIT only the transmitter. A green marker
  on the spectrum, scale and waterfall shows where RIT has the receiver
  listening, a red `TX` marker where XIT will transmit, solid while
  transmitting. The display stays centred on the dial, so a signal
  doesn't move when either does. An offset past the span shows as an
  arrow at that edge. Retuning clears both.
- **Second row, how you listen:** the mode menu (CW, CWR, USB, LSB, DIGI, a menu
  like the band's), the CW filter, then SPAN and AGC (below).
  **CW FILTER:** the CW filter on or off, its width and its centre (the
  CW pitch). It is in circuit only in CW and CWR: in USB, LSB and DIGI the
  radio holds it out whatever it is set to, the controls grey out and the
  label dims, and the setting comes back with CW. A shaded band
  behind the trace and a bar on the scale show what the receiver
  passes, moved with RIT: with the CW filter on, its width, centred on
  the dial; otherwise the 3 kHz the demodulator keeps on the selected
  side (`rx_audio.c`'s stage 1), above the dial in USB, DIGI and CW,
  below it in LSB and CWR. In DIGI that is the audio WSJT-X gets.
- **Spectrum:** span (5, 10 or 25 kHz) and the AGC (fast, medium or slow:
  maxibitx keeps one for CW and CWR, one for USB and LSB and one for
  DIGI, so the menu shows the current mode's), at the end of the second
  row; a status line and the S-meter; then the trace, a frequency scale and the waterfall under it. The FFT is
  longer at the narrower spans (bins of 23, 11.7 and 5.9 Hz at 25, 10
  and 5 kHz), so a narrow span resolves finer - a CW signal's keying
  sidebands, two stations 20 Hz apart, FT8's tones in the waterfall -
  and the noise floor reads lower there, a narrow signal higher above
  it; each pixel shows the strongest bin under it. Each frame averages
  the FFTs since the last one, over time and never across frequencies,
  so the noise floor holds steady and signals stay narrow. A dimmer peak line behind the trace holds each frequency's
  highest level and falls back 15 dB a second, which leaves a CW
  station's outline standing between its dits; it can be switched off
  in Settings. With auto floor (on by default), the bottom of the trace
  and the darkest waterfall colour follow the band's noise (measured
  within 10 kHz of the centre, clear of the crystal filter's skirts), 6 dB
  below it, so the noise sits just off the bottom on any band and the height
  above it goes to signals; the status line shows the noise level next
  to the peak. Off, the bottom is fixed at −100 dB. **Range**, in
  Settings (20 to 80 dB above the floor, 50 to start with), sets both the
  top of the trace and the waterfall's brightest colour, so a signal's
  height and its colour always agree, on every band: the waterfall runs
  from dark blue at the floor through cyan and yellow to white at the
  top. A lower range makes weak signals tall and bright; a higher one
  keeps strong signals apart. **Contrast** (Settings, on to start with)
  colours the waterfall instead by each frequency's height above its own
  noise - the 20th percentile of its last 60 rows (about 4 s), then the
  median across ±500 Hz, so signals don't count as noise - which leaves
  the background even where the crystal filter slopes; and the first
  15 dB above the noise take 60% of the colours, against 30% on the
  straight scale, so weak signals show. Range still sets the brightest
  colour; the trace doesn't change.
- **Decoded CW:** in CW and CWR the waterfall is shorter, and three
  lines under it show what maxibitx's CW decoder reads (`\get_cw_text`,
  polled four times a second), wrapped between words; the status line
  adds the speed it has learned (`l DECODEWPM`). The text keeps rolling
  from one transmission to the next. The scroll bar at its right goes
  back through the last 6,000 characters, about an hour at 20 WPM (the
  wheel over the text works too); scrolled back, the view stays put
  while new text arrives, and follows it again once scrolled to the end.
  The text itself can't be dragged: a tap on it clears it. Against a
  maxibitx without the decoder the lines don't appear.
- **By mode:** in CW, ten macro buttons; in USB/LSB, mic gain and the ALC
  meter; in DIGI, a note that the digital-mode program has the audio and
  PTT, and the same ALC meter, since the program's level is the drive.
- **Bottom row:** keyer type, WPM, the CW text field, Send and Stop,
  power, and Tune. Volume, power, WPM and mic gain are number boxes: an
  arrow steps volume by 2% (1 dB), power by 5%, WPM by 1 and mic gain by
  0.5×, and a typed value is sent on Return or on leaving the box.

**Tuning digit by digit.** Tap a digit of the frequency to make it the
tuning step (it turns blue and underlined). Then the mouse wheel over a
digit, a drag up or down on it, or the Up and Down keys change it; Left
and Right move the step. Double-click the frequency to type one in:
`14058.2` (kHz), `14.0582` (MHz) or `14058200` (Hz).

**Click to tune.** A click (or tap) on the trace, the scale or the
waterfall moves the dial to the frequency under it, to the nearest 10 Hz
in CW and CWR and 100 Hz in USB and LSB: in CW click the signal, in SSB
the voice's edge nearest the dial, where its carrier would be. It does
nothing in DIGI, where WSJT-X chooses the audio offset, or while
transmitting; like any retune it clears RIT and XIT. With **SPOT after a
click** on in Settings, SPOT follows 2 s later in CW and CWR, once
maxibitx has heard 1.5 s at the new frequency.

**The sBitx's knobs.** The step tapped is also the radio's tuning step
(rigctld `N`), so the sBitx's tuning knob moves the dial by that digit,
and a push of the knob, which moves the step on, moves the underline
too. The panel reads the frequency four times a second, so a turn of the
knob shows at once. A push of the volume knob mutes the speaker and the
VOL caption reads MUTE in amber; tap the caption to mute or unmute from
the panel, and changing the volume unmutes, as turning the knob
does. A maxibitx without knob support simply doesn't answer `n` or
`u MUTE`, and the panel carries on without them.

**Settings** open from the gear at the top right (or the RX/TX button):
the connection, the peak line, auto floor, contrast and the range, paddle reversal, SPOT after a
click, the TX test tones with their Transmit switch, the ten
macros (a button label and the text sent), and the macro fields. A field
is a name and a value: MYCALL and PARK to start with, and up to eight of
your own (NAME, QTH, RIG...). A macro's `{NAME}` is replaced by that
field's value, and a macro naming a field with no value isn't sent, so a
CQ never goes out without your call. Settings, the last host and the
band memory are kept in `~/.maxibitx_panel.json`, and so are the keyer
type and WPM last chosen on the panel: maxibitx starts at straight, 20
WPM, so the panel sends them again each time it connects, before its
first poll.

**Status**, the fourth Settings tab, shows what maxibitx reports about
itself (rigctld `\interfaces` and `\radio_status`), asked again every
2 s while it shows. Interfaces: rigctld, TCI, HPSDR, iq_stream and the
USB gadget, each active (green, with who is connected and what they
take), waiting for a client, down (red: it didn't start, see the
startup log) or off. Radio: the board, how long maxibitx has been
running, the codec's start-up check, audio xruns, receive clipping, TCI
transmit audio, and the frequency and power settings in use.

Along the bottom of Settings, under every tab: **Close panel**; **Stop
radio**, which stops maxibitx (rigctld `\shutdown_maxibitx`, its clean
shutdown) and then closes the panel; and **Shut down Pi**, shown only
when the panel's host is the machine it runs on, which stops maxibitx
if connected, waits 2 s, and powers off with `systemctl poweroff`.
Raspberry Pi OS lets the desktop's user do that without a password;
if it fails, the reason shows beside the buttons. Stop radio and Shut
down Pi each want a second tap within 3 s.

**Tune** keys the transmitter with the single test tone at the power set
beside it. In CW and CWR the carrier is on the dial (plus XIT), where a
key-down goes; in USB and DIGI it is 1 kHz above the dial, in LSB 1 kHz
below; maxibitx drops it after 30 s. **SPOT** (CW and CWR, in the
FILTER group) is auto zero-beat, one shot: it finds the strongest CW
signal in the narrow filter over the last 1.5 s, moves the dial so it sits
exactly on the pitch, and clears RIT, so you answer on its frequency;
XIT is kept. The status line shows the move, or why there wasn't one.

The panel connects at start-up to the last host used (127.0.0.1 the first
time, which is right on the Pi) and keeps trying every 5 s while it
isn't connected, so it comes back on its own when maxibitx restarts.

```
python3 tools/rigctl_panel.py                   # last host
python3 tools/rigctl_panel.py --fullscreen      # full screen on any screen
python3 tools/rigctl_panel.py --window          # a window on any screen
python3 tools/rigctl_panel.py --host sbitx.local
```

On a screen no bigger than 800x480, like the sBitx's 7-inch display, the
panel opens full screen with no title bar, so all of it fits; on a larger
one it opens as an 800x480 window. F11 switches between the two, and
Escape leaves full screen.

**Requirements:** Python 3 with `tkinter`, and `numpy`. The panel uses
Liberation Sans Narrow, whose short lines keep every row, and Settings,
within the 480-line screen; without it, another condensed face (IBM Plex
Sans Condensed, DejaVu Sans Condensed, ...) with its sizes scaled down
if it is wider. It prints the font it chose at startup. Sizes are fixed
at 96 dpi whatever the screen reports, so the 7-inch display doesn't
enlarge them. On Raspberry Pi OS:

```
sudo apt install python3-tk python3-numpy fonts-liberation
```

## `spur_survey.py`

Finds the receiver's own spurs with a 50 Ω dummy load on the antenna
jack. It steps the dial through the ham bands (80 m to 10 m, each
widened by 25 kHz) in 5 kHz steps and searches the I/Q spectrum within
±10 kHz of the dial (11.7 Hz bins, 0.4 s each) for narrow peaks at
least 7 dB over the local floor, so every RF frequency is seen from four
dial settings. How a spur's offset moves with the dial classes it:
fixed RF (moves like a station: coupled into the input), fixed offset
(stays put: made after the first mixer), backward (an image; the
second mixer's, of a spur 48 kHz below the dial, is named), or mixing
(another slope: a product of the oscillators, reported where it crosses
the dial). Fixed-RF spurs are matched against harmonics of the board's
clocks, steep mixing products against products of the si5351's two PLLs. Prints the list and
writes CSVs, the steps' spectra (for `--reanalyse` with another
threshold) and a plot.

```
python3 tools/spur_survey.py --host sbitx.local
python3 tools/spur_survey.py --host sbitx.local --drive 4 --out drive4
python3 tools/spur_survey.py --compare spur_survey_20261029_140000_spurs.csv drive4_spurs.csv
```

About 8 minutes; `--bands 40,20` for some, `--general` for 1–30 MHz
(about 30 minutes), `--range LO HI` for a stretch at any `--step` — a
line steeper than about 4 crosses the window between two 5 kHz steps and
needs small steps (`--range 5360000 5368000 --step 100`). A step that
gets no I/Q is measured again. `--lpf-off` opens every LPF relay for the run and
`--drive MA` sets the si5351's drive and `--clk1-div N` clk1's si5351
divider (all restored after);
`--compare` shows which spurs appear, vanish or change between two
runs, and the change in each band's floor. `--audible SPURS_CSV
ANTENNA_BANDS_CSV` lists the spurs you would hear — in the CW filter or
the SSB passband at some dial, over the antenna's noise (a run made
with the antenna connected) in 50 Hz — with the dials where each is
heard, worst first. See
[`../docs/08_troubleshooting_and_bringup.md`](../docs/08_troubleshooting_and_bringup.md),
"The receiver's own spurs". Needs `xtal_sweep.py` beside it, and numpy.

## `tci_client.py`

A small command-line TCI client, standard library only, for checking
maxibitx's TCI server (`src/interfaces/tci.c`, TCP 50001) from a laptop.
With no options it connects, prints the initialization burst, and checks
it against what JTDX and Hamlib depend on: lowercase keywords, one
command per message, `start;` before `ready;`, within 1.5 s. Options send
commands and print the replies (`-c "vfo:0,0,7074000;"`), record receive
audio and report its format and level (`--audio 5 --wav rx.wav`), report
the I/Q's rate and strongest frequency (`--iq 3 --iq-rate 48000`), save
the I/Q as a 32-bit stereo WAV (`--iq 30 --iq-rate 48000 --iq-wav
band.wav`, for `nr_study/voice_nr_bench.py`), or
transmit a test tone through the TCI audio path (`--tx-tone 1000`; this
keys the transmitter - use a dummy load). CW text goes as commands, in CW
mode: `-c "cw_macros:0,cq test |ar|;"` or `-c "cw_msg:0,tu,kb2ml,5nn;"`
(these key the transmitter too). `./test-tci --serve` on any
computer runs a stubbed server to try it against without a radio. See
[`../docs/06_api.md`](../docs/06_api.md), "TCI".

## `xtal_sweep.py`

Measures a radio's crystal filter, to find the right
`xtal_filter_center` for `data/hw_settings.ini`. It holds the dial still,
steps `xtal_filter_center` over rigctld (`L XTALCENTER`, TCP 4532), and
records the whole I/Q spectrum (UDP 4536) at each step.

At each step, the offset *d* from the dial sees the crystal filter at
*setting − d*, multiplied by a response that depends on *d* alone (the
codec, its digital filter and the anti-alias filter, which see the same
IF at every step). The tool separates the two with a robust fit, so each
crystal frequency is measured at up to 45 offsets rather than one. The
fit also takes out the band's level rising and falling during the sweep
(fading), which moves every offset of a step together and would
otherwise be drawn into the filter as ripple. The result is smoother,
signals that come and go are ignored, and it covers
the swept range plus about 11 kHz on each side, so the filter's edges are
measured even when they are outside the sweep.
[`../docs/dsp_design_notes/zbitx_port_study.md`](../docs/dsp_design_notes/zbitx_port_study.md)
§11 explains the method.

```
python3 tools/xtal_sweep.py --host zbitx.local
python3 tools/xtal_sweep.py --host sbitx.local --out sbitx_filter
python3 tools/xtal_sweep.py --refit xtal_sweep_20261004_150000_raw.csv
```

By default it sweeps 39,975,000 to 40,050,000 Hz in 1,000 Hz steps
(about two minutes); the step is also the result's resolution. It prints
the filter against crystal frequency with bars, the peak, the depth of
the measurement, the edges and centres at −3, −6 and −20 dB, and the
−6 dB centre (or the −3 dB one, if the measurement isn't deep enough)
rounded to 100 Hz as the value to put in the ini. It also prints the
response after the filter. It restores the original setting at the end,
also on Ctrl-C, and never writes the ini.

Files, named from `--out` (default `xtal_sweep_<time>`): `.csv` (the
filter, with a 1 kHz window at the dial measured the simple way beside
it), `_if.csv` (the response after the filter), `_steps.csv` (the
band's level changes it took out, step by step), `_raw.csv` (every step's
spectrum; `--refit` reads it again without the radio), and `.png` if
matplotlib is installed.

How deep the filter can be drawn depends on how far the noise in front
of it is above the noise added after it. Band noise on an antenna gives
several dB to a few tens of dB, depending on the band and the time of
day; a noise source at the antenna input gives the most; a dummy load
shows the filter barely at all. The report gives the depth, and doesn't
report an edge below it. In a shallow measurement the edges come out a
little wide, but the centre holds. `--help` lists the other options.

**Requirements:** Python 3 and `numpy`; `matplotlib` for the plot. Needs
a maxibitx with rigctld's `XTALCENTER` level
([`../docs/06_api.md`](../docs/06_api.md)); with an older build it says
so and stops. While a setting leaves no usable transmit IF, maxibitx
refuses to transmit; the sweep won't start while the radio is
transmitting.
