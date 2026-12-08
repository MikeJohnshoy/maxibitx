#!/usr/bin/env python3
"""
rigctl_panel.py - a touch-friendly control panel for maxibitx, laid out
for the sBitx's 7-inch 800x480 screen and just as usable in a window on
a laptop.

It is a client, separate from the maxibitx binary. Control goes over
maxibitx's rigctld server (hamlib.c, TCP 4532), the spectrum and
waterfall over its I/Q telemetry stream (iq_stream.c, UDP 4536).
docs/06_api.md describes both.

The screen, top to bottom:

    band menu, frequency, mode (CW CWR USB LSB DIGI), RX/TX, volume, gear
    RIT and its steps          |  CW FILTER: on, width, centre, SPOT
    span, AGC                              status              S-meter
    spectrum, frequency scale, waterfall
    CW: ten macros  |  USB/LSB: mic gain and ALC  |  DIGI: a note
    key type, WPM, CW text, Send, Stop, power, Tune

The frequency is tuned digit by digit: tap a digit to make it the tuning
step, then turn the mouse wheel, drag up or down, or use the arrow keys.
Double-click (or double-tap) the frequency to type one in.

Click to tune: a click (or tap) on the trace, the scale or the waterfall
moves the dial to the frequency under it, to the nearest 10 Hz in CW and
CWR and the nearest 100 Hz in USB and LSB. In CW, click on the signal;
in USB and LSB, on the voice's edge nearest the dial, where its carrier
would be. A click does nothing in DIGI, where WSJT-X chooses the audio
offset, or while transmitting. Like any retune, it clears RIT and XIT.
With "SPOT after a click" on in Settings, a click in CW or CWR is
followed by SPOT 2 s later, once maxibitx has heard 1.5 s of audio at
the new frequency, putting the station exactly on the pitch.

The gear (and the RX/TX button) opens Settings: the connection, paddle
reversal, SPOT after a click, the TX test tones, the spectrum's peak
line, auto floor and range, the macro texts, the macro fields, and a
Status tab: each interface's state and the radio's health, from
\\interfaces and \\radio_status every 2 s. A field is a name and a value, MYCALL and PARK to
start with, up to eight; a macro's {NAME} is replaced by the value, and
a macro naming a field with no value isn't sent. Along the bottom of
Settings: Close panel; Stop radio (\\shutdown_maxibitx, then close); and,
when the host is this machine, Shut down Pi (stop, then systemctl
poweroff). The last two want a second tap within 3 s.

The trace is the average of the FFTs since the last frame, so the noise
floor holds steady without signals widening; a dimmer peak line behind
it falls back 15 dB a second (off in Settings if unwanted). The FFT is
longer at the narrower spans - bins of 23, 11.7 and 5.9 Hz at 25, 10 and
5 kHz - so a narrow span resolves finer: a CW signal's keying sidebands,
two stations close together, FT8's tones in the waterfall. Each pixel
shows the strongest bin under it. Finer bins hold less noise, so the
noise floor reads lower at a narrower span and a narrow signal stands
higher above it.

Range (Settings) sets how many dB above the floor reach the top of the
trace and the brightest colour of the waterfall, 20 to 80 dB, 50 to
start with, so a signal's height and its colour always agree, and on
every band. Lower makes weak signals tall and bright; higher keeps strong
ones apart. The floor is just under the band noise with auto floor, or
fixed at -100 dB without it.

Contrast (Settings, on to start with) colours the waterfall by how far
each frequency stands above its own noise, measured over the last few
seconds, so the crystal filter's slope and ripple leave the background
even; and the first 15 dB above the noise take 60% of the colours, so a
signal a few dB up shows. Range still sets the brightest colour. Off,
the waterfall uses the trace's scale. The trace is the same either way.

RIT and XIT: the two buttons pick which offset the steps and the value
set (tap the value to clear it), and the group's title says where it
puts the receiver or the transmitter. The display stays centred on the
dial, so a signal doesn't move when either does. A green marker shows
where RIT has the receiver listening, a red "TX" marker where XIT will
transmit (solid while transmitting); an arrow at the edge shows an
offset beyond the span.

The CW filter is in circuit only in CW and CWR: the radio holds it out
in USB, LSB and DIGI whatever it is set to, and its controls grey out
there; the setting comes back with CW. While it is on, a shaded band
behind the trace, and a bar on the scale, show what it passes: its
width, centred on the dial (where a station is heard at the pitch) and
moved with RIT.

SPOT (CW and CWR) is auto zero-beat, one shot: it finds the strongest CW
tone in the narrow filter (300 Hz either side of the pitch with the
filter off) over the last 1.5 s, moves the dial so the station sits
exactly on the pitch, and clears RIT, so the next transmission lands on
its frequency; XIT is kept. The status line says how far it moved, or
why it didn't (\\spot).

AGC is fast, medium or slow. maxibitx remembers one for CW and CWR, one
for USB and LSB, and one for DIGI (fast, medium and slow to start with),
so the menu shows the current mode's and a change applies to its group.

TUNE keys the transmitter with the single test tone (u TONE 1, then T
1): in CW and CWR the carrier is on the dial (plus XIT), in the other
modes 1 kHz from it; maxibitx drops it after 30 s.

rigctld commands used:

    f / F <hz>              frequency (F clears RIT)
    j / J <hz>              RIT, receive only, +/-9999 Hz
    z / Z <hz>              XIT, transmit only, +/-9999 Hz
    m / M <mode> <pb>       mode; DIGITAL reads back as PKTUSB
    t / T <0|1>             PTT
    l AF / L AF             volume, 0.0-1.0
    l STRENGTH              S-meter, dB relative to S9
    l AGC / L AGC           AGC speed, Hamlib's numbers: 2 fast, 5 medium, 3 slow
    l RFPOWER / L RFPOWER   TX power, 0.0-1.0 of hw_settings.ini's power_limit
    l ALC                   limiter gain reduction, dB
    l MICGAIN / L MICGAIN   mic gain multiplier, USB/LSB
    u NARROW / U NARROW     the CW filter in or out (held out but in CW and CWR)
    l CWPITCH / L CWPITCH   the filter's centre and the CW pitch, Hz
    l CWWIDTH / L CWWIDTH   the filter's width, Hz
    u KEYER / U KEYER       0 straight, 1 bug, 2 ultimatic, 3 iambic A, 4 B
    l KEYSPD / L KEYSPD     keyer speed, WPM
    u PADREV / U PADREV     paddle reversal
    u TONE / U TONE         test tone: 0 off, 1 single, 2 two-tone
    b <text>, \\stop_morse   send CW text, stop it (CW/CWR only)
    u MORSE                 1 while text is queued or going out
    \\get_cw_text <n>        the CW decoder's text from character n on
    l DECODEWPM             the speed the decoder has learned
    \\spot                   SPOT: the dial onto the nearest CW signal, RIT cleared
    \\shutdown_maxibitx      stop maxibitx (Settings' Stop radio and Shut down Pi)
    \\interfaces             every interface's state (Settings' Status tab)
    \\radio_status           the radio's health and settings (Settings' Status tab)

In CW and CWR the waterfall is shorter, and two lines under it show what
the CW decoder reads; the status line adds the speed it has learned. Tap
the lines to clear them.

Requires Python 3 with tkinter, and numpy. On Raspberry Pi OS:
`sudo apt install python3-tk python3-numpy fonts-ibm-plex` (the fonts
are optional; without them the panel uses another condensed face, scaled
to fit the same layout).

Run it:

    python3 tools/rigctl_panel.py                    # last host; full screen on
                                                     # an 800x480 screen, else a window
    python3 tools/rigctl_panel.py --fullscreen       # full screen on any screen
    python3 tools/rigctl_panel.py --window           # a window on any screen
    python3 tools/rigctl_panel.py --host sbitx.local

F11 switches between full screen and a window; Escape leaves full screen.
"""

import argparse
import base64
import json
import math
import os
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import webbrowser
import zlib
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

try:
    import numpy as np
except ImportError:
    print("rigctl_panel.py needs numpy for the spectrum display "
          "(pip install numpy, or sudo apt install python3-numpy).",
          file=sys.stderr)
    sys.exit(1)

# The ? button's help (help_view.py) shows the user manual, from the
# repository this file is in. A copy of the panel run without the
# repository (on another computer) opens the manual on GitHub in the
# computer's web browser instead.
try:
    import help_view
except ImportError:
    help_view = None
MANUAL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "docs",
                           "01_user_manual.md")
MANUAL_URL = "https://github.com/MikeJohnshoy/maxibitx/blob/main/docs/01_user_manual.md"

CONFIG_PATH = os.path.expanduser("~/.maxibitx_panel.json")
# Read when CONFIG_PATH doesn't exist yet, so a saved host/port carries
# over from the minibitx panel's file.
OLD_CONFIG_PATH = os.path.expanduser("~/.minibitx_panel.json")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 4532
POLL_INTERVAL_S = 1.0
# The frequency alone is read this often, so a turn of the sBitx's tuning
# knob shows at once.
FREQ_POLL_INTERVAL_S = 0.25
RECONNECT_INTERVAL_MS = 5000
SOCKET_TIMEOUT_S = 2.0
WIN_W, WIN_H = 800, 480

# The keyer's modes in u/U KEYER's numbering (src/keyer.h's enum keyer_mode).
KEYER_MODES = ("Straight", "Bug", "Ultimatic", "Iambic A", "Iambic B")
MODES = ("CW", "CWR", "USB", "LSB", "DIGI")   # DIGI is rigctld's DIGITAL
CW_PITCHES = ("500", "600", "700", "800", "900", "1000")
# The AGC menu, and rigctld's numbers for each (Hamlib's).
AGC_SPEEDS = (("FAST", 2), ("MED", 5), ("SLOW", 3))
# What an arrow on the VOL and PWR boxes moves them by, percent: 2% of
# volume is 1 dB. A typed value can be anything from 0 to 100.
VOL_STEP = 2
PWR_STEP = 5
# The MIC box: an arrow's step, and the most it takes (rigctld's MICGAIN limit).
MIC_STEP = 0.5
MIC_MAX = 64.0
# Stop radio and Shut down Pi ask for a second tap within this long.
CONFIRM_S = 3.0
# The Status tab asks again this often while it's showing.
STATUS_REFRESH_MS = 2000
# Shut down Pi waits this long for maxibitx to finish its own shutdown.
STOP_BEFORE_POWEROFF_S = 2.0


_local_hosts = {}


def is_local(host):
    """Whether host is this machine: an address the panel can bind to.
    Only then may it offer to power the machine off. Remembered per name,
    so a slow lookup happens once."""
    if host not in _local_hosts:
        _local_hosts[host] = _is_local(host)
    return _local_hosts[host]


def _is_local(host):
    try:
        addr = socket.gethostbyname(host)
    except OSError:
        return False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind((addr, 0))
        return True
    except OSError:
        return False
CW_WIDTHS = ("150", "300", "450", "600")
# Full scale for the ALC bar. Correctly set mic gain reads a couple of dB
# on speech peaks, so the useful part of the scale is its bottom third.
ALC_METER_MAX_DB = 15.0

# Band menu: name, edges (Hz), and where the band starts if it has no
# remembered frequency yet. The panel remembers the last frequency used
# on each band in its config file.
BANDS = (
    ("80 m", 3500000, 4000000, 3530000),
    ("60 m", 5330500, 5406500, 5354000),
    ("40 m", 7000000, 7300000, 7030000),
    ("30 m", 10100000, 10150000, 10110000),
    ("20 m", 14000000, 14350000, 14030000),
    ("17 m", 18068000, 18168000, 18080000),
    ("15 m", 21000000, 21450000, 21030000),
    ("12 m", 24890000, 24990000, 24900000),
    ("10 m", 28000000, 29700000, 28030000),
)
FREQ_MIN_HZ, FREQ_MAX_HZ = 100000, 30000000   # what maxibitx tunes

# Macro texts may use {NAME} for any field defined in Settings (MYCALL and
# PARK to start with); MAX_FIELDS rows are offered there.
MAX_FIELDS = 8
DEFAULT_FIELDS = (("MYCALL", ""), ("PARK", ""))
FIELD_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")
# What the status line says when \spot doesn't move the dial (hamlib.c).
SPOT_REFUSALS = {
    "RPRT -12": "SPOT: no clear signal in the filter",
    "RPRT -5": "SPOT: still listening after the last change - try again",
    "RPRT -9": "SPOT: CW and CWR only, and not while transmitting",
}

DEFAULT_MACROS = (
    ("CQ POTA", "CQ POTA DE {MYCALL} {MYCALL} K"),
    ("QRZ?", "QRZ?"),
    ("5NN", "TU 5NN {PARK}"),
    ("TU 73", "TU 73 EE"),
    ("AGN?", "AGN?"),
    ("RR", "RR"),
    ("PARK", "{PARK} {PARK}"),
    ("CALL", "{MYCALL}"),
    ("QRL?", "QRL?"),
    ("EE", "EE"),
)

# --- Spectrum (iq_stream.c) ---
IQ_STREAM_PORT = 4536          # src/interfaces/iq_stream.h's IQ_STREAM_PORT
IQ_STREAM_MAGIC = b"IQS1"
SUBSCRIBE_INTERVAL_S = 1.0     # comfortably under iq_stream.c's 5 s subscriber timeout
# The FFT length for each half-span: bins about as many as the trace's
# pixels (about 850-1070 across the span), so a narrow span resolves finer
# rather than spreading the same bins wider. 16384 points is 171 ms, about
# one FT8 symbol (160 ms), with 5.9 Hz bins: FT8's 6.25 Hz tones show.
# Longer FFTs smear in time - 85 ms at 8192 is longer than a 20 WPM dit.
SPECTRUM_FFT_SIZES = {2500: 16384, 5000: 8192, 12500: 4096}
FFT_OVERLAP = 4                # a new FFT every quarter: 94, 47 and 23 a second
SPECTRUM_REDRAW_MS = 66        # about 15 frames a second
# The peak line: each bin holds its highest level and falls back at this
# rate, so a CW station's dits leave a steady outline between them.
PEAK_DECAY_DB_PER_S = 15.0
PEAK_COLOR = "#4D7A8F"         # TRACE, dimmed
SPECTRUM_DB_FLOOR = -100.0     # dBFS-style: 0 dB is one full-scale tone; with auto floor off
# Auto floor: the bottom of the display follows the band's noise, taken as
# the 20th percentile of the displayed bins (signals, even a band full of
# FT8, rarely cover a fifth of them), smoothed over a couple of seconds.
# The noise then sits a few dB up from the bottom wherever it is, and the
# height above it goes to signals.
AUTO_FLOOR_PERCENTILE = 20
AUTO_FLOOR_WITHIN_HZ = 10000   # only bins this close to the centre, inside the filter's flat top
AUTO_FLOOR_BELOW_NOISE_DB = 6.0
AUTO_FLOOR_SMOOTHING_S = 2.0
AUTO_FLOOR_SNAP_DB = 15.0      # a jump this big (a new band) is taken at once
# Range: dB above the display floor at the top of the trace and at the
# waterfall's brightest colour (a setting), so height and colour agree.
RANGE_DEFAULT_DB = 50
RANGE_MIN_DB = 20
RANGE_MAX_DB = 80
RANGE_STEP_DB = 5
# Displayed half-spans, cropped from the FFT's full +-48 kHz at
# SPECTRUM_FFT_SIZES' resolution. The widest stays inside the crystal
# filter: the sBitx's is about 27 kHz wide at -6 dB, so a 30 kHz span
# showed its skirts at both edges (the zBitx's is about 35 kHz).
SPECTRUM_SPAN_CHOICES_HZ = (2500, 5000, 12500)
SPECTRUM_DEFAULT_HALF_SPAN_HZ = 12500
# Frequency scale under the trace: (major, minor) tick spacing in Hz for
# each half-span. Majors carry a label.
SCALE_TICKS_HZ = {2500: (1000, 500), 5000: (2000, 500), 12500: (5000, 1000)}
TRACE_H = 70                   # spectrum trace height, px
SCALE_H = 18                   # frequency scale strip height, px
# Click to tune: what the dial is rounded to in each mode. DIGI isn't
# here - WSJT-X chooses the audio offset, so a click doesn't move the dial.
CLICK_STEP_HZ = {"CW": 10, "CWR": 10, "USB": 100, "LSB": 100}
# SPOT after a click waits for 1.5 s of audio at the new frequency
# (cw_spot.h's CW_SPOT_SAMPLES), plus time for the F command to arrive.
CLICK_SPOT_DELAY_MS = 2000
# Waterfall contrast (Settings, on to start with): each frequency's colour
# is set by how far it stands above that frequency's own noise, so the
# crystal filter's slope and ripple don't tint the background, and the
# first 15 dB above the noise take 60% of the colours, where today's
# straight scale gives them 30%. A weak signal a few dB up shows.
# The noise at each pixel: its 20th percentile over the last
# WATERFALL_NOISE_ROWS rows, then the median across
# +-WATERFALL_NOISE_SPREAD_HZ, so neither a signal that comes and goes nor
# one that never stops counts as noise. Worked out again every
# WATERFALL_NOISE_EVERY rows (about once a second).
WATERFALL_NOISE_ROWS = 60      # about 4 s at 15 rows a second
WATERFALL_NOISE_EVERY = 15
WATERFALL_NOISE_PERCENTILE = 20
WATERFALL_NOISE_SPREAD_HZ = 500
# dB above the noise -> position in WATERFALL_STOPS, at the default range.
# The points above 15 dB stretch or shrink with Range, so its top is still
# the brightest colour.
# for MORE noise in the waterfall use these two lines
CONTRAST_DB = (-8.0, 0.0, 3.0, 6.0, 10.0, 15.0, 22.0, 32.0, 44.0)
CONTRAST_FRAC = (0.00, 0.16, 0.30, 0.40, 0.50, 0.60, 0.70, 0.82, 1.00)
# for LESS noise in the waterfall use these two lines
#CONTRAST_DB = (-8.0, 0.0, 4.0, 8.0, 12.0, 18.0, 26.0, 36.0, 44.0)
#CONTRAST_FRAC = (0.00, 0.14, 0.26, 0.37, 0.47, 0.58, 0.70, 0.84, 1.00)
WATERFALL_STOPS = ((0.00, (8, 19, 28)), (0.30, (0, 0, 150)), (0.50, (0, 170, 230)),
                   (0.70, (240, 230, 0)), (0.85, (250, 60, 0)), (1.00, (255, 255, 255)))

# --- S-meter (l STRENGTH) ---
# rx_audio.c's RX_STRENGTH_MIN_DB/MAX_DB: 0 dB is S9, 6 dB per S-unit.
STRENGTH_DB_PER_S_UNIT = 6.0
SMETER_SEGMENTS_DB = tuple(range(-48, 1, 6)) + (10, 20, 30, 40, 50, 60)

# Mirrors radio.h's RIT_MAX_HZ.
RIT_MAX_HZ = 9999
# The most one tap of RIT/XIT's - or + moves the offset, whatever digit
# is picked on the frequency.
RIT_STEP_MAX_HZ = 1000

# --- colours ---
# Navy ground and slate controls, after AJ6CU's uBITX CEC Desktop. ACCENT
# marks what is on or chosen (a lit lamp, the tuning digit, SEND); AMBER
# marks what wants noticing (MUTE, OFF, the dial on the spectrum, the
# S-meter above S9).
GROUND = "#131722"
PANEL = "#1D2430"
TILE = "#303947"
TILE_HI = "#3A4556"
LINE = "#424B57"
TEXT = "#F8F9FA"
MUTED = "#8998AE"
DIM = "#5A687F"
ACCENT = "#3F77B3"
ACCENT_INK = "#FFFFFF"           # text on ACCENT
AMBER = "#F4A93B"
INSET = "#0C0C0C"                # the number boxes' and the RIT value's ground
ARROW_TAB = "#274170"            # the menus' and number boxes' arrows
TRACE = "#8FD3F4"
TX_RED = "#E5484D"
DECODE_LINES = 3
DECODE_FONT_PT = 12
# Characters of decoded text kept, to scroll back through: about an hour
# of CW at 20 WPM. Trimmed only while the newest text is in view.
DECODE_KEEP = 6000
RIT_GREEN = "#7FE0A0"            # the RIT marker; XIT's is TX_RED
# What the receiver passes with the CW filter out: rx_audio.c's stage 1
# keeps 0 to 3000 Hz on the selected side of the dial.
SIDEBAND_PASSBAND_HZ = 3000
PASSBAND_FILL = "#183447"        # the receiver's passband behind the trace
PASSBAND_EDGE = "#4A7F99"        # its edges, and its bar on the scale


def s_unit_label(db):
    """A dB-relative-to-S9 reading as an S-meter reads: S1..S9, S9+N."""
    if db <= 0:
        s = round(9 + db / STRENGTH_DB_PER_S_UNIT)
        return f"S{max(0, min(9, s))}"
    return f"S9+{db}"


def contrast_frac(above_db, range_db):
    """dB above the noise -> position in WATERFALL_STOPS (0 to 1), along
    CONTRAST_DB/CONTRAST_FRAC. The top lands where the straight scale's
    does, range_db above a floor 6 dB under the noise; the points above
    15 dB stretch to reach it, or at a range below 21 dB all of them
    shrink."""
    top = range_db - AUTO_FLOOR_BELOW_NOISE_DB
    pts = np.array(CONTRAST_DB)
    knee = 15.0
    if top >= knee + 6.0:
        upper = pts > knee
        pts[upper] = knee + (pts[upper] - knee) * (top - knee) / (CONTRAST_DB[-1] - knee)
    else:
        pts = pts * top / CONTRAST_DB[-1]
    return np.interp(above_db, pts, CONTRAST_FRAC)


def waterfall_palette():
    """WATERFALL_STOPS as a 256-entry RGB lookup table."""
    x = np.linspace(0.0, 1.0, 256)
    pos = [stop for stop, _ in WATERFALL_STOPS]
    return np.stack([np.interp(x, pos, [rgb[i] for _, rgb in WATERFALL_STOPS])
                     for i in range(3)], axis=1).astype(np.uint8)


def dotted_hz(hz):
    """14058450 -> "14.058.450", as the frequency display groups it."""
    return f"{hz:,}".replace(",", ".")


def band_of(hz):
    """The BANDS entry hz is in, or None."""
    for band in BANDS:
        if band[1] <= hz <= band[2]:
            return band
    return None


def parse_frequency(text):
    """A typed frequency in Hz, or None. "14058.2" and "14.0582" are
    read as kHz and MHz by size; a whole number of Hz is taken as is,
    and a smaller whole number as kHz."""
    t = text.strip().replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    if "." in t:
        hz = v * 1e6 if v < 100 else v * 1e3
    else:
        hz = v if v >= 100000 else v * 1e3
    hz = int(round(hz))
    return hz if FREQ_MIN_HZ <= hz <= FREQ_MAX_HZ else None


def load_config():
    for path in (CONFIG_PATH, OLD_CONFIG_PATH):
        try:
            with open(path, "r") as f:
                return json.load(f)
        except (OSError, ValueError):
            continue
    return {}


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w") as f:
            json.dump(cfg, f, indent=1)
    except OSError:
        pass  # best effort: losing the saved settings isn't worth failing over


def field_name(text):
    """A field name as macros spell it: upper case letters, digits and _,
    without the braces."""
    return re.sub(r"[^A-Z0-9_]", "", text.upper())


# UI font sizes are scaled to the face found: IBM Plex Sans Condensed, bold
# 12, sets UI_SIZE_SAMPLE in UI_SIZE_SAMPLE_PX at 96 dpi; a wider face's
# sizes shrink in proportion (setup_style()).
UI_SIZE_SAMPLE = "CWR USB LSB DIGI"
UI_SIZE_SAMPLE_PX = 140
UI_SIZE_SCALE = 1.0


def usz(points):
    """A UI font size, scaled for the face in use."""
    return max(7, round(points * UI_SIZE_SCALE))


def pick_family(candidates, fallback):
    """The first candidate the system has. A name fontconfig only reaches
    as a style of another family ("DejaVu Sans Condensed" is DejaVu Sans,
    condensed) isn't in tkfont.families() but still works, so a candidate
    counts if the font it resolves to belongs to its own family rather
    than to an unrelated substitute."""
    available = set(tkfont.families())
    for name in candidates:
        if name in available:
            return name
        actual = tkfont.Font(family=name, size=12).actual("family")
        if actual and name.startswith(actual):
            return name
    return fallback


class RigctlClient:
    """One TCP connection to maxibitx's rigctld server.

    rigctld is a plain line-request/line-reply protocol with no request
    IDs, so two commands must never be in flight on the same socket at
    once. self.lock keeps the panel's own actions and the background
    poll to one command at a time.
    """

    def __init__(self):
        self.sock = None
        self.lock = threading.Lock()

    def connect(self, host, port):
        s = socket.create_connection((host, port), timeout=SOCKET_TIMEOUT_S)
        s.settimeout(SOCKET_TIMEOUT_S)
        with self.lock:
            self.sock = s

    def disconnect(self):
        with self.lock:
            if self.sock is not None:
                try:
                    self.sock.close()
                except OSError:
                    pass
                self.sock = None

    def connected(self):
        with self.lock:
            return self.sock is not None

    def query(self, command):
        """Send one command line, return the reply (stripped), or None if
        not connected or on any socket error, which also drops the
        connection. Never retries on its own."""
        with self.lock:
            if self.sock is None:
                return None
            try:
                self.sock.sendall((command + "\n").encode())
                buf = b""
                while not buf.endswith(b"\n"):
                    chunk = self.sock.recv(256)
                    if not chunk:
                        raise OSError("connection closed by remote")
                    buf += chunk
                return buf.decode(errors="replace").strip()
            except OSError:
                try:
                    self.sock.close()
                except OSError:
                    pass
                self.sock = None
                return None


class SpectrumClient:
    """Subscribes to iq_stream.c's UDP stream and FFTs it, fft_size samples
    at a time (set_fft_size(), which the span picks), every quarter of
    that. get_latest() returns the average power of the FFTs since the last
    call: averaged over time, never across bins, so the noise floor steadies
    and signals stay as narrow as one FFT shows them.

    Independent of the rigctld connection: its own socket, its own
    keepalive (iq_stream.c drops a subscriber silent for 5 s) and its own
    receive thread. If UDP 4536 isn't reachable the spectrum stays empty
    and the controls keep working.

    dB: iq_stream.c scales a full-scale tone to int16 full scale, and the
    FFT is normalised by its length * mean(window), so 0 dB is one
    full-scale tone, as an uncalibrated SDR display reads.
    """

    def __init__(self):
        self.sock = None
        self.host = None
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.sample_buf = np.zeros(0, dtype=np.complex128)
        self.latest_db = None  # fftshifted, low to high frequency, or None
        self.power_sum = None  # FFT power summed since the last get_latest()
        self.power_count = 0
        self.ever = False      # an FFT has finished since start()
        self.fft_gen = 0       # bumped by set_fft_size(): the receive thread starts afresh
        self.set_fft_size(SPECTRUM_FFT_SIZES[SPECTRUM_DEFAULT_HALF_SPAN_HZ])

    def set_fft_size(self, n):
        """FFTs of n samples from the next packet on; get_latest() returns
        None until the first is done."""
        window = np.hanning(n)
        with self.lock:
            self.fft = (n, window, float(np.mean(window)) or 1.0)
            self.fft_size = n
            self.fft_gen += 1
            self.latest_db = None
            self.power_sum = None
            self.power_count = 0

    def start(self, host):
        self.stop()
        self.host = host
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(0.5)
        self.stop_event.clear()
        self.sample_buf = np.zeros(0, dtype=np.complex128)
        with self.lock:
            self.latest_db = None
            self.power_sum = None
            self.power_count = 0
            self.ever = False
        threading.Thread(target=self._recv_loop, daemon=True).start()
        threading.Thread(target=self._keepalive_loop, daemon=True).start()

    def stop(self):
        self.stop_event.set()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def _keepalive_loop(self):
        while not self.stop_event.is_set():
            sock = self.sock
            if sock is not None:
                try:
                    sock.sendto(b"S", (self.host, IQ_STREAM_PORT))
                except OSError:
                    pass
            time.sleep(SUBSCRIBE_INTERVAL_S)

    def _recv_loop(self):
        gen = None
        while not self.stop_event.is_set():
            sock = self.sock
            if sock is None:
                break
            try:
                data, _addr = sock.recvfrom(2048)
            except OSError:
                continue
            if len(data) < 12 or data[0:4] != IQ_STREAM_MAGIC:
                continue
            n_samples = struct.unpack(">I", data[8:12])[0]
            if len(data) != 12 + n_samples * 4:
                continue  # torn or short packet
            raw = np.frombuffer(data, dtype=">i2", count=n_samples * 2, offset=12)
            iq = raw.astype(np.float64).reshape(-1, 2)
            # Conjugated: the raw stream has a station at dial+d at -d
            # (sound.c's mixer), and the display wants it at +d, on the
            # right, as SDR displays draw it.
            samples = (iq[:, 0] - 1j * iq[:, 1]) / 32767.0
            with self.lock:
                if self.fft_gen != gen:  # a new FFT length: start afresh
                    gen = self.fft_gen
                    n, window, window_mean = self.fft
                    self.sample_buf = np.zeros(0, dtype=np.complex128)
            self.sample_buf = np.concatenate((self.sample_buf, samples))
            if len(self.sample_buf) > n * 4:   # behind: drop the oldest
                self.sample_buf = self.sample_buf[-n:]
            while len(self.sample_buf) >= n:
                block = self.sample_buf[:n]
                self.sample_buf = self.sample_buf[n // FFT_OVERLAP:]
                spectrum = np.fft.fftshift(np.fft.fft(block * window))
                power = (np.abs(spectrum) / (n * window_mean)) ** 2
                with self.lock:
                    if self.fft_gen != gen:
                        break  # the length changed while this one ran
                    if self.power_sum is None:
                        self.power_sum = power
                    else:
                        self.power_sum += power
                    self.power_count += 1
                    self.ever = True

    def get_latest(self):
        """The average since the last call, in dB; the previous one again
        if no FFT has finished since."""
        with self.lock:
            if self.power_count:
                self.latest_db = 10.0 * np.log10(self.power_sum / self.power_count + 1e-24)
                self.power_sum = None
                self.power_count = 0
            return None if self.latest_db is None else self.latest_db.copy()


def setup_style(root):
    """The ttk 'clam' theme, dark, with controls tall enough for a finger
    (44-48 px). Returns the font family in use, for everything: numbers
    included, since IBM Plex Sans Condensed's figures are all one width (no
    jitter as a value changes) and its zero is plain."""
    # Points as at 96 dpi whatever the display reports: the layout is
    # drawn in pixels for an 800x480 screen, and a display that reports a
    # higher dpi (the 7-inch one can say ~130) would otherwise grow every
    # font and push the top row past the screen's edge.
    root.tk.call("tk", "scaling", 96.0 / 72.0)
    # Condensed faces first: the top row is sized for one. The shortest
    # lines first of those: at 12 points bold, Liberation Sans Narrow's are
    # 16 px against IBM Plex Sans Condensed's 22, and every row on the
    # 480-line screen is that much shorter (Settings ran off the bottom in
    # Plex). Raspberry Pi OS has both.
    ui = pick_family(("Liberation Sans Narrow", "IBM Plex Sans Condensed",
                      "Barlow Semi Condensed", "Piboto Condensed",
                      "DejaVu Sans Condensed", "Nimbus Sans Narrow"), "TkDefaultFont")
    # A wider face than the layout was drawn with gets its sizes scaled
    # down to match, so the top row still fits 800 px.
    global UI_SIZE_SCALE
    wide = tkfont.Font(family=ui, size=12, weight="bold").measure(UI_SIZE_SAMPLE)
    UI_SIZE_SCALE = min(1.0, UI_SIZE_SAMPLE_PX / wide) if wide > 0 else 1.0
    print(f"rigctl_panel: font {tkfont.Font(family=ui, size=12).actual('family')}, "
          f"sizes x{UI_SIZE_SCALE:.2f}")
    s = ttk.Style(root)
    s.theme_use("clam")
    root.option_add("*TCombobox*Listbox.font", (ui, usz(14)))
    root.option_add("*TCombobox*Listbox.background", TILE)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", ACCENT_INK)
    s.configure(".", background=GROUND, foreground=TEXT, font=(ui, usz(12)),
                bordercolor=LINE, lightcolor=TILE, darkcolor=TILE,
                troughcolor=PANEL, fieldbackground=TILE, insertcolor=TEXT,
                selectbackground=ACCENT, selectforeground=ACCENT_INK)
    s.map(".", foreground=[("disabled", DIM)])
    s.configure("TFrame", background=GROUND)
    s.configure("Panel.TFrame", background=PANEL)
    s.configure("TLabel", background=GROUND, foreground=TEXT)
    s.configure("Muted.TLabel", foreground=MUTED, font=(ui, usz(10)))
    s.configure("MuteOn.TLabel", foreground=AMBER, font=(ui, usz(10), "bold"))
    s.configure("Status.TLabel", foreground=MUTED, font=(ui, usz(10)))
    s.configure("PanelMuted.TLabel", background=PANEL, foreground=MUTED, font=(ui, usz(10)))
    s.configure("Help.TButton", font=(ui, usz(16), "bold"))
    s.configure("PanelText.TLabel", background=PANEL, foreground=TEXT, font=(ui, usz(11)))
    # The decoded CW's scroll bar: wide enough for a finger, in the panel's
    # colours.
    s.configure("Decode.Vertical.TScrollbar", background=TILE, troughcolor=PANEL,
                bordercolor=PANEL, lightcolor=TILE, darkcolor=TILE, arrowcolor=MUTED,
                arrowsize=18, gripcount=0)
    s.map("Decode.Vertical.TScrollbar", background=[("active", TILE_HI)])
    s.configure("PanelName.TLabel", background=PANEL, foreground=TEXT, font=(ui, usz(11), "bold"))
    # The Status tab's interface states.
    s.configure("StateActive.TLabel", background=PANEL, foreground=RIT_GREEN,
                font=(ui, usz(11), "bold"))
    s.configure("StateWaiting.TLabel", background=PANEL, foreground=TEXT, font=(ui, usz(11)))
    s.configure("StateDown.TLabel", background=PANEL, foreground=TX_RED, font=(ui, usz(11), "bold"))
    s.configure("StateOff.TLabel", background=PANEL, foreground=MUTED, font=(ui, usz(11)))
    s.configure("Readout.TLabel", font=(ui, usz(13), "bold"))
    s.configure("TLabelframe", background=PANEL, bordercolor=LINE, relief="solid", borderwidth=1)
    s.configure("TLabelframe.Label", background=PANEL, foreground=MUTED, font=(ui, usz(10)))
    s.configure("TButton", background=TILE, foreground=TEXT, padding=(6, 10),
                font=(ui, usz(12), "bold"), borderwidth=1, focusthickness=0)
    s.map("TButton", foreground=[("disabled", DIM), ("pressed", ACCENT_INK)])
    s.configure("Accent.TButton", foreground=ACCENT_INK)
    s.configure("Macro.TButton", padding=(1, 10))  # ten across: the label gets the width
    s.configure("Step.TButton", font=(ui, usz(13), "bold"), padding=(2, 10))
    s.configure("Value.TButton", font=(ui, usz(15), "bold"), background=PANEL, padding=(2, 9))
    s.configure("RX.TButton", font=(ui, usz(12), "bold"), foreground=MUTED, padding=(6, 8))
    s.configure("TX.TButton", font=(ui, usz(12), "bold"), background=TX_RED, foreground="#FFFFFF",
                padding=(6, 8))
    s.configure("Off.TButton", font=(ui, usz(12), "bold"), foreground=AMBER, padding=(6, 8))
    s.configure("Toolbutton", background=TILE, foreground=TEXT, padding=(4, 10),
                font=(ui, usz(12), "bold"), anchor="center", borderwidth=1)
    s.map("Toolbutton", foreground=[("disabled", DIM), ("selected", ACCENT_INK)])
    s.configure("TCombobox", padding=(6, 9), arrowsize=18, foreground=TEXT,
                background=TILE, selectbackground=TILE, selectforeground=TEXT)
    s.map("TCombobox", foreground=[("readonly", TEXT), ("disabled", DIM)],
          background=[("disabled", PANEL), ("active", "#2E5A8C")],
          arrowcolor=[("disabled", DIM)])
    s.configure("TSpinbox", padding=(6, 9), arrowsize=16, foreground=TEXT)
    s.configure("TEntry", padding=(6, 10), foreground=TEXT)
    s.map("TEntry", fieldbackground=[("disabled", PANEL)])
    s.configure("Horizontal.TScale", background=TILE_HI, troughcolor=PANEL, borderwidth=1)
    s.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=PANEL,
                bordercolor=LINE, lightcolor=ACCENT, darkcolor=ACCENT)
    s.configure("TCheckbutton", background=GROUND)
    s.configure("TRadiobutton", background=GROUND)
    s.configure("TNotebook", background=GROUND, borderwidth=0)
    s.configure("TNotebook.Tab", background=TILE, foreground=TEXT, padding=(14, 8),
                font=(ui, usz(12), "bold"))
    s.map("TNotebook.Tab", background=[("selected", ACCENT)], foreground=[("selected", ACCENT_INK)])
    rounded_controls(root, s)
    return ui


# The rounded controls' images. Tk draws an image only while something
# holds a reference to it.
_ROUNDED_IMAGES = []
ROUND_R = 6            # corner radius, px
ROUND_PX = 24          # each image's side; ttk stretches its middle


def rounded_png(size, r, fill, edge):
    """A size x size PNG of a rounded square, corner radius r, a 1 px edge
    of another colour, its corners transparent. Anti-aliased by 4 x 4
    supersampling: Tk smooths images, not canvas shapes."""
    ss = 4
    sub = (np.arange(size * ss) + 0.5) / ss
    px, py = np.meshgrid(sub, sub)
    cx = np.clip(px, r, size - r)
    cy = np.clip(py, r, size - r)
    d = np.hypot(px - cx, py - cy)
    inside = d <= r
    to_edge = np.minimum.reduce([r - d, px, py, size - px, size - py])
    on_edge = inside & (to_edge < 1.0)
    block = lambda a: a.reshape(size, ss, size, ss).mean(axis=(1, 3))
    cover = block(inside.astype(float))
    t = np.divide(block(on_edge.astype(float)), cover, out=np.zeros_like(cover), where=cover > 0)
    rgb = lambda c: np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], float)
    colour = rgb(fill) * (1 - t[..., None]) + rgb(edge) * t[..., None]
    pixels = np.dstack([colour, 255 * cover]).round().astype(np.uint8)
    raw = b"".join(b"\x00" + row.tobytes() for row in pixels)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return base64.b64encode(png)


def rounded_controls(root, s):
    """Rounded corners on the buttons, lamps, menus and number boxes. Each
    state's look is one small image that ttk stretches to the control's
    size (an image element, 9-slice), so every control is still the ttk
    widget it was: hover, press, keyboard and disabled all work as before.
    Images are made once here and cost nothing to draw."""
    border = ROUND_R + 1

    def image(fill, edge):
        im = tk.PhotoImage(master=root, data=rounded_png(ROUND_PX, ROUND_R, fill, edge))
        _ROUNDED_IMAGES.append(im)
        return im

    def element(name, normal, *states):
        s.element_create(name, "image", image(*normal),
                         *[(state, image(*look)) for state, look in states],
                         border=border, padding=2, sticky="nsew")

    press, press_edge = "#226496", "#3A7CB8"
    hover_edge = "#5A6678"
    off_edge = "#2C3440"
    element("Rounded.Button.border", (TILE, LINE), ("disabled", (PANEL, off_edge)),
            ("pressed", (press, press_edge)), ("active", (TILE_HI, hover_edge)))
    element("Rounded.Accent.border", (press, press_edge), ("disabled", (PANEL, off_edge)),
            ("active", ("#2B74AD", "#4A8CC8")))
    element("Rounded.Value.border", (INSET, LINE), ("active", ("#161A20", hover_edge)))
    element("Rounded.TX.border", (TX_RED, "#FF7A7E"))
    element("Rounded.Tool.border", (TILE, LINE), ("disabled", (PANEL, off_edge)),
            ("selected", (ACCENT, "#6FA0D8")), ("active", (TILE_HI, hover_edge)))
    element("Rounded.Field.field", (GROUND, LINE), ("disabled", (PANEL, off_edge)),
            ("focus", (GROUND, "#5AA9E6")))
    element("Rounded.Inset.field", (INSET, LINE), ("disabled", (PANEL, off_edge)),
            ("focus", (INSET, "#5AA9E6")))

    def button(style, element_name):
        s.layout(style, [(element_name, {"sticky": "nswe", "children": [
            ("Button.padding", {"sticky": "nswe", "children": [
                ("Button.label", {"sticky": "nswe"})]})]})])
    # Every other *.TButton style takes TButton's layout.
    button("TButton", "Rounded.Button.border")
    button("Accent.TButton", "Rounded.Accent.border")
    button("Value.TButton", "Rounded.Value.border")
    button("TX.TButton", "Rounded.TX.border")
    s.layout("Toolbutton", [("Rounded.Tool.border", {"sticky": "nswe", "children": [
        ("Toolbutton.padding", {"sticky": "nswe", "children": [
            ("Toolbutton.label", {"sticky": "nswe"})]})]})])
    # A menu: the field rounded, its arrow a tab inside the right edge.
    s.layout("TCombobox", [("Rounded.Field.field", {"sticky": "nswe", "children": [
        ("Combobox.downarrow", {"side": "right", "sticky": "ns"}),
        ("Combobox.padding", {"expand": "1", "sticky": "nswe", "children": [
            ("Combobox.textarea", {"sticky": "nswe"})]})]})])
    tab = dict(background=ARROW_TAB, lightcolor=ARROW_TAB, darkcolor=ARROW_TAB,
               bordercolor=ARROW_TAB, arrowcolor=TEXT)
    s.configure("TCombobox", **tab)
    # A number box: a dark inset, its arrows on the same tab colour.
    s.layout("TSpinbox", [("Rounded.Inset.field", {"side": "top", "sticky": "we", "children": [
        ("null", {"side": "right", "sticky": "", "children": [
            ("Spinbox.uparrow", {"side": "top", "sticky": "e"}),
            ("Spinbox.downarrow", {"side": "bottom", "sticky": "e"})]}),
        ("Spinbox.padding", {"sticky": "nswe", "children": [
            ("Spinbox.textarea", {"sticky": "nswe"})]})]})])
    s.configure("TSpinbox", **tab)
    s.map("TSpinbox", background=[("disabled", PANEL), ("active", "#2E5A8C")],
          arrowcolor=[("disabled", DIM)])
    s.layout("TEntry", [("Rounded.Inset.field", {"sticky": "nswe", "children": [
        ("Entry.padding", {"sticky": "nswe", "children": [
            ("Entry.textarea", {"sticky": "nswe"})]})]})])


class FreqDisplay(tk.Canvas):
    """The frequency, tunable digit by digit, in the UI face (a plain zero;
    IBM Plex Sans Condensed's figures are all one width). Each digit sits
    in a slot as wide as the face's widest digit, so a face with
    proportional figures still lines up.

    Tap a digit to make it the tuning step (amber, underlined). The mouse
    wheel over a digit, a vertical drag on it, or the Up and Down keys
    change the frequency by that digit's place; Left and Right move the
    step. Double-click opens a box to type a frequency. on_tune(hz) is
    called with every new frequency, on_step(hz) when the operator picks a
    new step, on_type() for the double-click.
    """

    DIGIT_GAP = 2       # px between neighbouring digit slots
    # The widest a digit slot may be: IBM Plex Sans Condensed's, bold 24 at
    # 96 dpi (17 px) plus the gap. The top row has no room to spare, so a
    # wider face is drawn smaller rather than pushing "MHz" off the row.
    DIGIT_W_MAX = 19
    DRAG_STEP_PX = 14

    def __init__(self, parent, family, on_tune, on_type, on_step=None, **kw):
        super().__init__(parent, width=200, height=44, bg=GROUND, highlightthickness=0,
                         takefocus=1, **kw)
        size = 24
        while True:
            f = tkfont.Font(family=family, size=size, weight="bold")
            widest = max(f.measure(d) for d in "0123456789")
            if widest + self.DIGIT_GAP <= self.DIGIT_W_MAX or size <= 14:
                break
            size -= 1
        self.font = (family, size, "bold")
        self.digit_w = widest + self.DIGIT_GAP
        self.sep_w = f.measure(".") + self.DIGIT_GAP
        self.on_tune = on_tune
        self.on_type = on_type
        self.on_step = on_step
        self.hz = None
        self.step = 10
        self.slots = []     # (x0, x1, place) for each drawn digit
        self.drag_y = None
        self.dragged = False
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Double-Button-1>", lambda e: self.on_type())
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind(seq, self._wheel)
        self.bind("<Up>", lambda e: self._bump(self.step))
        self.bind("<Down>", lambda e: self._bump(-self.step))
        self.bind("<Left>", lambda e: self._move_step(10))
        self.bind("<Right>", lambda e: self._move_step(0.1))
        self.draw()

    def set_hz(self, hz):
        if hz != self.hz:
            self.hz = hz
            self.draw()

    def set_step(self, step):
        """The radio's step, which its tuning knob can change too."""
        if step != self.step and 1 <= step <= 10000000:
            self.step = step
            self.draw()

    def _pick_step(self, step):
        self.step = step
        self.draw()
        if self.on_step:
            self.on_step(step)

    def draw(self):
        self.delete("all")
        self.slots = []
        text = str(self.hz) if self.hz is not None else "--------"
        if self.hz is None:
            x = 2
            for i, ch in enumerate(text):
                if i > 0 and (len(text) - i) % 3 == 0:
                    self.create_text(x + self.sep_w / 2, 38, text=".", fill=DIM,
                                     font=self.font, anchor="s")
                    x += self.sep_w
                self.create_text(x + self.digit_w / 2, 38, text=ch, fill=DIM, font=self.font,
                                 anchor="s")
                x += self.digit_w
            self.configure(width=x + 4)
            return
        x = 2
        for i, ch in enumerate(text):
            place = 10 ** (len(text) - 1 - i)
            if i > 0 and (len(text) - i) % 3 == 0:
                self.create_text(x + self.sep_w / 2, 38, text=".", fill=MUTED,
                                 font=self.font, anchor="s")
                x += self.sep_w
            sel = place == self.step
            self.create_text(x + self.digit_w / 2, 38, text=ch, fill=ACCENT if sel else TEXT,
                             font=self.font, anchor="s")
            if sel:
                self.create_rectangle(x + 2, 40, x + self.digit_w - 2, 43, fill=ACCENT, outline="")
            self.slots.append((x, x + self.digit_w, place))
            x += self.digit_w
        self.configure(width=x + 4)

    def _place_at(self, x):
        for x0, x1, place in self.slots:
            if x0 - 2 <= x < x1 + 2:
                return place
        return None

    def _bump(self, delta):
        if self.hz is None:
            return
        hz = max(FREQ_MIN_HZ, min(FREQ_MAX_HZ, self.hz + delta))
        if hz != self.hz:
            self.set_hz(hz)
            self.on_tune(hz)

    def _move_step(self, factor):
        step = int(self.step * factor)
        if 1 <= step <= 10000000:
            self._pick_step(step)

    def _press(self, event):
        self.focus_set()
        self.drag_y = event.y
        self.dragged = False

    def _motion(self, event):
        place = self._place_at(event.x) or self.step
        if self.drag_y is None:
            return
        dy = self.drag_y - event.y
        if abs(dy) >= self.DRAG_STEP_PX:
            self.dragged = True
            self.drag_y = event.y
            self._bump(place if dy > 0 else -place)

    def _release(self, event):
        if not self.dragged:
            place = self._place_at(event.x)
            if place is not None:
                self._pick_step(place)
        self.drag_y = None

    def _wheel(self, event):
        place = self._place_at(event.x)
        if place is None:
            return "break"
        if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0:
            self._bump(place)
        else:
            self._bump(-place)
        return "break"


class GearButton(tk.Canvas):
    """The settings button, top right: a gear drawn on a canvas rather
    than a font glyph, which not every font on the Pi has."""

    SIZE = 44

    def __init__(self, parent, command):
        n = self.SIZE
        super().__init__(parent, width=n, height=n, bg=GROUND, highlightthickness=0,
                         cursor="hand2")
        self.command = command
        self.box = self.create_rectangle(0, 0, n - 1, n - 1, fill=TILE, outline=LINE)
        # Eight teeth, each narrowing from 56% of its 45-degree pitch at
        # radius 9.5 to 36% at radius 13.
        c, pts, pitch = n / 2, [], 2 * math.pi / 8
        for i in range(8):
            a = i * pitch
            for frac, r in ((-0.28, 9.5), (-0.18, 13), (0.18, 13), (0.28, 9.5)):
                pts += [c + r * math.cos(a + frac * pitch), c + r * math.sin(a + frac * pitch)]
        self.gear = self.create_polygon(pts, fill=MUTED, outline="")
        self.hole = self.create_oval(c - 4.5, c - 4.5, c + 4.5, c + 4.5, fill=TILE, outline="")
        self.bind("<Enter>", lambda e: self.paint(TILE_HI, TEXT))
        self.bind("<Leave>", lambda e: self.paint(TILE, MUTED))
        self.bind("<ButtonPress-1>", lambda e: self.paint(ACCENT, ACCENT_INK))
        self.bind("<ButtonRelease-1>", self.on_release)

    def paint(self, ground, ink):
        self.itemconfigure(self.box, fill=ground)
        self.itemconfigure(self.hole, fill=ground)
        self.itemconfigure(self.gear, fill=ink)

    def on_release(self, event):
        self.paint(TILE, MUTED)
        if 0 <= event.x < self.SIZE and 0 <= event.y < self.SIZE:
            self.command()


class SettingsDialog(tk.Toplevel):
    """Everything set once and rarely changed: the connection, paddle
    reversal, SPOT after a click, the TX test tones, the spectrum's
    settings, the station details the macros use, and the macros
    themselves."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.title("maxibitx panel - settings")
        self.configure(bg=GROUND)
        self.transient(panel)
        if panel.fullscreen:
            # Over the full-screen panel, full screen too: a title bar would
            # push the bottom of the tabs off the sBitx's screen. Close is
            # at the top right.
            self.geometry(f"{self.winfo_screenwidth()}x{self.winfo_screenheight()}+0+0")
            self.after(150, lambda: (self.attributes("-fullscreen", True), self.lift(),
                                     self.focus_force()))
        else:
            self.geometry(f"{WIN_W - 20}x{WIN_H - 20}+{panel.winfo_rootx() + 10}"
                          f"+{panel.winfo_rooty() + 10}")
        self.build_quit_row()
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        nb.add(self.build_radio_tab(nb), text="Radio")
        nb.add(self.build_macro_tab(nb), text="Macros")
        nb.add(self.build_fields_tab(nb), text="Fields")
        self.status_tab = self.build_status_tab(nb)
        nb.add(self.status_tab, text="Status")
        self.status_job = None
        nb.bind("<<NotebookTabChanged>>", lambda e: self.status_refresh()
                if nb.select() == str(self.status_tab) else None)
        self.nb = nb
        ttk.Button(self, text="Close", command=self.close).place(relx=1.0, x=-8, y=6, anchor="ne")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh_connection()

    def build_radio_tab(self, nb):
        p = self.panel
        f = ttk.Frame(nb, padding=8)
        conn = ttk.LabelFrame(f, text="Connection", padding=8)
        conn.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(conn, text="Host", style="PanelMuted.TLabel").grid(row=0, column=0)
        ttk.Entry(conn, textvariable=p.host_var, width=18).grid(row=0, column=1, padx=6)
        ttk.Label(conn, text="Port", style="PanelMuted.TLabel").grid(row=0, column=2)
        ttk.Entry(conn, textvariable=p.port_var, width=6).grid(row=0, column=3, padx=6)
        self.conn_btn = ttk.Button(conn, text="Connect", command=self.toggle_connection)
        self.conn_btn.grid(row=0, column=4, padx=6)
        self.conn_status = ttk.Label(conn, style="PanelMuted.TLabel", text="")
        self.conn_status.grid(row=1, column=0, columnspan=5, sticky="w", pady=(6, 0))

        cw = ttk.LabelFrame(f, text="CW", padding=8)
        cw.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        ttk.Checkbutton(cw, text="Reverse paddles", variable=p.padrev_var, style="Toolbutton",
                        command=p.on_padrev_toggled).grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(cw, text="SPOT after a click", variable=p.click_spot_var,
                        style="Toolbutton", command=p.save_settings).grid(row=0, column=1,
                                                                          sticky="w", padx=(4, 0))

        tx = ttk.LabelFrame(f, text="TX test - dummy load or low power", padding=8)
        tx.grid(row=1, column=1, sticky="nsew", pady=(8, 0), padx=(8, 0))
        for i, (label, val) in enumerate((("Off", 0), ("1 kHz", 1), ("Two-tone", 2))):
            ttk.Radiobutton(tx, text=label, value=val, variable=p.tone_var, style="Toolbutton",
                            command=p.on_tone_changed, width=8).grid(row=0, column=i, padx=1)
        ttk.Checkbutton(tx, text="Transmit", variable=p.ptt_var, style="Toolbutton",
                        command=p.on_ptt_toggled).grid(row=1, column=0, columnspan=3,
                                                       sticky="ew", pady=(8, 0))
        ttk.Label(tx, text="off after 30 s; two-tone 700 + 1900 Hz",
                  style="PanelMuted.TLabel").grid(row=2, column=0, columnspan=3, sticky="w",
                                                  pady=(6, 0))

        disp = ttk.LabelFrame(f, text="Spectrum", padding=8)
        disp.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Checkbutton(disp, text="Peak line", variable=p.peak_var, style="Toolbutton",
                        command=p.save_settings).grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(disp, text="Auto floor", variable=p.auto_floor_var, style="Toolbutton",
                        command=p.save_settings).grid(row=0, column=1, sticky="w", padx=(4, 0))
        ttk.Checkbutton(disp, text="Contrast", variable=p.contrast_var, style="Toolbutton",
                        command=p.save_settings).grid(row=0, column=2, sticky="w", padx=(4, 0))
        # The range on the same line: the dialog fills an 800x480 screen
        # with no room for another row.
        ttk.Label(disp, text="Range", style="PanelMuted.TLabel").grid(row=0, column=3,
                                                                   padx=(16, 0))

        def range_moved(v):
            step = RANGE_STEP_DB
            p.range_var.set(int(round(float(v) / step) * step))
            range_label.configure(text=f"{p.range_var.get()} dB above floor")

        range_scale = ttk.Scale(disp, from_=RANGE_MIN_DB, to=RANGE_MAX_DB,
                                variable=p.range_var, length=150, command=range_moved)
        range_scale.grid(row=0, column=4, padx=8)
        range_scale.bind("<ButtonRelease-1>", lambda e: p.save_settings())
        range_label = ttk.Label(disp, text=f"{p.range_var.get()} dB above floor",
                                style="PanelMuted.TLabel", width=16)
        range_label.grid(row=0, column=5, sticky="w")

        f.columnconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)
        return f

    def build_quit_row(self):
        """Close panel, Stop radio, and Shut down Pi, under every tab.
        Stop radio and Shut down Pi want a second tap within CONFIRM_S,
        so a stray touch can't take the station off the air."""
        row = ttk.Frame(self, padding=(6, 0, 6, 6))
        row.pack(side="bottom", fill="x")
        self.quit_note = ttk.Label(row, text="", style="Muted.TLabel")
        self.quit_note.pack(side="left")
        # Wide enough for "Tap to confirm", so a button doesn't move
        # between the two taps.
        self.poweroff_btn = ttk.Button(row, text="Shut down Pi", width=13,
                                       command=lambda: self.confirm("poweroff"))
        self.stop_btn = ttk.Button(row, text="Stop radio", width=13,
                                   command=lambda: self.confirm("stop"))
        self.stop_btn.pack(side="right", padx=(6, 0))
        ttk.Button(row, text="Close panel", command=self.panel.on_close).pack(side="right")
        self.armed, self.armed_job = None, None

    def confirm(self, what):
        """A first tap arms the button; a second within CONFIRM_S acts."""
        button = self.stop_btn if what == "stop" else self.poweroff_btn
        if self.armed != what:
            self.disarm()
            self.armed = what
            button.configure(text="Tap to confirm", style="Accent.TButton")
            self.armed_job = self.after(int(CONFIRM_S * 1000), self.disarm)
            return
        self.disarm()
        if what == "stop":
            self.panel.stop_radio()
        else:
            self.panel.power_off()

    def disarm(self):
        if self.armed_job is not None:
            self.after_cancel(self.armed_job)
        self.armed, self.armed_job = None, None
        self.stop_btn.configure(text="Stop radio", style="TButton")
        self.poweroff_btn.configure(text="Shut down Pi", style="TButton")

    def refresh_quit_row(self):
        """Stop radio needs a connection; Shut down Pi shows only when the
        panel's host is this machine."""
        p = self.panel
        self.stop_btn.state(["!disabled"] if p.client.connected() else ["disabled"])
        if is_local(p.host_var.get().strip() or DEFAULT_HOST):
            self.poweroff_btn.pack(side="right", padx=(6, 0), before=self.stop_btn)
        else:
            self.poweroff_btn.pack_forget()

    @staticmethod
    def two_columns(n):
        """(row, first grid column) for item i of n, in two columns of
        ceil(n/2) rows under a heading row: the first half down the left,
        the rest down the right, so a page of finger-height rows fits the
        480-line screen."""
        half = (n + 1) // 2
        return lambda i: (i % half + 1, 0 if i < half else 2)

    def build_macro_tab(self, nb):
        p = self.panel
        f = ttk.Frame(nb, padding=8)
        ttk.Label(f, text="Button", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(f, text="Text sent: {NAME} is filled in from the Fields tab",
                  style="Muted.TLabel").grid(row=0, column=1, columnspan=3, sticky="w",
                                             padx=(6, 0))
        place = self.two_columns(len(p.macro_vars))
        for i, (lab_var, text_var) in enumerate(p.macro_vars):
            row, col = place(i)
            ttk.Entry(f, textvariable=lab_var, width=9).grid(row=row, column=col, pady=1,
                                                             padx=(12 if col else 0, 0))
            ttk.Entry(f, textvariable=text_var).grid(row=row, column=col + 1, sticky="ew",
                                                    padx=(6, 0), pady=1)
        f.columnconfigure(1, weight=1)
        f.columnconfigure(3, weight=1)
        return f

    def build_fields_tab(self, nb):
        p = self.panel
        f = ttk.Frame(nb, padding=8)
        ttk.Label(f, text="Field", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(f, text="Value: a macro's {FIELD} becomes this", style="Muted.TLabel").grid(
            row=0, column=1, columnspan=3, sticky="w", padx=(6, 0))
        place = self.two_columns(len(p.field_vars))
        for i, (name_var, value_var) in enumerate(p.field_vars):
            row, col = place(i)
            e = ttk.Entry(f, textvariable=name_var, width=10)
            e.grid(row=row, column=col, pady=1, padx=(12 if col else 0, 0))
            # Show the name as it will be stored: "park" becomes PARK.
            e.bind("<FocusOut>", lambda _e, v=name_var: v.set(field_name(v.get())))
            ttk.Entry(f, textvariable=value_var).grid(row=row, column=col + 1, sticky="ew",
                                                     padx=(6, 0), pady=1)
        ttk.Label(f, text="Names are upper case letters, digits and _. An empty name is unused.",
                  style="Muted.TLabel").grid(row=MAX_FIELDS + 1, column=0, columnspan=4,
                                             sticky="w", pady=(6, 0))
        f.columnconfigure(1, weight=1)
        f.columnconfigure(3, weight=1)
        return f

    # The interfaces' rows, in \interfaces' order, and what each state looks like.
    STATUS_INTERFACES = ("rigctld", "TCI", "HPSDR", "iq_stream", "USB gadget")
    STATE_STYLES = {"active": "StateActive.TLabel", "waiting": "StateWaiting.TLabel",
                    "down": "StateDown.TLabel", "off": "StateOff.TLabel"}
    # The radio summary: (key in \radio_status, label), left column then right.
    STATUS_RADIO = (("board", "Board"), ("uptime_s", "Running for"), ("codec", "Codec at start-up"),
                    ("xruns", "Audio xruns"), ("clips", "Receive clipping"), ("tci", "TCI transmit audio"),
                    ("cal_hz", "si5351 reference"), ("codec_rate_hz", "Codec sample rate"),
                    ("xtal_center_hz", "Crystal filter centre"), ("bfo_hz", "BFO (transmit)"),
                    ("power", "Power"))

    def build_status_tab(self, nb):
        """What maxibitx reports about each interface and itself (rigctld's
        \\interfaces and \\radio_status), asked for every
        STATUS_REFRESH_MS while this tab is showing."""
        f = ttk.Frame(nb, padding=8)
        f.columnconfigure(0, weight=1)
        ifs = ttk.LabelFrame(f, text="Interfaces", padding=(8, 4))
        ifs.grid(row=0, column=0, sticky="ew")
        ifs.columnconfigure(3, weight=1)
        self.iface_cells = {}
        for r, name in enumerate(self.STATUS_INTERFACES):
            cells = [ttk.Label(ifs, text=name, style="PanelName.TLabel"),
                     ttk.Label(ifs, text="", style="PanelMuted.TLabel"),
                     ttk.Label(ifs, text="", style="StateOff.TLabel", width=8),
                     ttk.Label(ifs, text="", style="PanelText.TLabel", wraplength=440)]
            for c, w in enumerate(cells):
                w.grid(row=r, column=c, sticky="w", padx=(0, 10), pady=1)
            self.iface_cells[name] = cells
        radio = ttk.LabelFrame(f, text="Radio", padding=(8, 4))
        radio.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        radio.columnconfigure(1, weight=1)
        radio.columnconfigure(3, weight=1)
        self.radio_cells = {}
        half = (len(self.STATUS_RADIO) + 1) // 2
        for i, (key, label) in enumerate(self.STATUS_RADIO):
            row, col = i % half, 0 if i < half else 2
            ttk.Label(radio, text=label, style="PanelMuted.TLabel").grid(
                row=row, column=col, sticky="w", padx=(0, 8), pady=1)
            value = ttk.Label(radio, text="", style="PanelText.TLabel")
            value.grid(row=row, column=col + 1, sticky="w", padx=(0, 12), pady=1)
            self.radio_cells[key] = value
        self.status_note = ttk.Label(f, text="", style="Muted.TLabel")
        self.status_note.grid(row=2, column=0, sticky="w", pady=(6, 0))
        return f

    def status_refresh(self):
        """Asks for both reports on a background thread, shows them, and
        asks again in STATUS_REFRESH_MS while the tab is showing."""
        if self.status_job is not None:
            self.after_cancel(self.status_job)
            self.status_job = None
        if not self.winfo_exists() or self.nb.select() != str(self.status_tab):
            return
        p = self.panel
        if not p.client.connected():
            self.status_note.configure(text="not connected")
        else:
            def run():
                ifs = p.client.query("\\interfaces")
                radio = p.client.query("\\radio_status")
                p.after(0, lambda: self.show_status(ifs, radio))
            threading.Thread(target=run, daemon=True).start()
        self.status_job = self.after(STATUS_REFRESH_MS, self.status_refresh)

    def show_status(self, ifs, radio):
        if not self.winfo_exists():
            return
        if not ifs or ifs.startswith("RPRT") or not radio or radio.startswith("RPRT"):
            self.status_note.configure(text="this maxibitx doesn't report its status - "
                                            "it needs updating")
            return
        for record in ifs.split("|"):
            parts = record.split(";", 3)
            if len(parts) == 4 and parts[0] in self.iface_cells:
                cells = self.iface_cells[parts[0]]
                cells[1].configure(text=parts[1])
                cells[2].configure(text=parts[2], style=self.STATE_STYLES.get(parts[2],
                                                                              "StateOff.TLabel"))
                cells[3].configure(text=parts[3])
        v = dict(field.split("=", 1) for field in radio.split("|") if "=" in field)
        for key, text in self.radio_texts(v).items():
            self.radio_cells[key].configure(text=text)
        self.status_note.configure(text=f"updated {time.strftime('%H:%M:%S')}, "
                                        f"every {STATUS_REFRESH_MS // 1000} s while this tab shows")

    @staticmethod
    def radio_texts(v):
        """\\radio_status's fields as the Radio box shows them."""
        def num(key, default=0.0):
            try:
                return float(v.get(key, default))
            except ValueError:
                return default

        def hz(key):
            return f"{int(num(key)):,} Hz" if key in v else "-"
        up = int(num("uptime_s"))
        uptime = (f"{up // 3600} h {up % 3600 // 60:02d} min" if up >= 3600
                  else f"{up // 60} min" if up >= 60 else f"{up} s")
        clips = int(num("clips"))
        tx, dry = int(num("tci_tx")), int(num("tci_tx_dry"))
        return {
            "board": v.get("board", "-"),
            "uptime_s": uptime,
            "codec": v.get("codec", "-"),
            "xruns": f"{int(num('xruns_capture'))} capture, {int(num('xruns_playback'))} playback",
            "clips": "none" if clips == 0 else
                     f"{clips}, the last on {num('last_clip_hz') / 1e6:.3f} MHz",
            "tci": "none yet" if tx == 0 else
                   f"{tx} transmission{'s' if tx != 1 else ''}, {dry} ran dry; last: "
                   f"longest wait {num('tci_last_longest_wait_ms'):.0f} ms",
            "cal_hz": hz("cal_hz"),
            "codec_rate_hz": hz("codec_rate_hz"),
            "xtal_center_hz": hz("xtal_center_hz"),
            "bfo_hz": hz("bfo_hz"),
            "power": f"limit {num('power_limit_pct', 100):.0f}% of calibrated, "
                     f"POWER {num('power_pct'):.0f}%",
        }

    def toggle_connection(self):
        p = self.panel
        if p.client.connected():
            p.want_connection = False
            p.disconnect()
        else:
            p.connect_from_fields()
        self.refresh_connection()

    def refresh_connection(self):
        p = self.panel
        if p.client.connected():
            self.conn_btn.configure(text="Disconnect")
            self.conn_status.configure(text=f"connected to {p.connected_to}")
        else:
            self.conn_btn.configure(text="Connect")
            self.conn_status.configure(text=p.connect_error or "not connected")
        self.refresh_quit_row()

    def close(self):
        if self.status_job is not None:
            self.after_cancel(self.status_job)
            self.status_job = None
        self.panel.save_settings()
        self.panel.refresh_macro_labels()
        self.panel.settings = None
        self.destroy()


class Panel(tk.Tk):
    def __init__(self, args):
        super().__init__()
        self.title("maxibitx")
        self.configure(bg=GROUND)
        self.ui = setup_style(self)
        # Full screen on a screen no bigger than the panel (the sBitx's
        # 800x480), where a title bar would push the bottom row off it, or
        # when asked; a window otherwise. F11 switches, Escape leaves.
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        small = sw <= WIN_W + 40 and sh <= WIN_H + 40
        self.fullscreen = not args.window and (args.fullscreen or small)
        if self.fullscreen:
            self.geometry(f"{sw}x{sh}+0+0")
            # Again once the window is mapped: some window managers (labwc
            # and wayfire on Raspberry Pi OS among them) ignore a full-screen
            # request made before the window exists.
            self.after(200, lambda: self.set_fullscreen(True))
        else:
            self.geometry(f"{WIN_W}x{WIN_H}")
            self.minsize(WIN_W, WIN_H)
        self.bind("<F11>", lambda e: self.set_fullscreen(not self.fullscreen))
        self.bind("<Escape>", lambda e: self.set_fullscreen(False))

        self.client = RigctlClient()
        self.spectrum = SpectrumClient()
        self.poll_stop = threading.Event()
        self.spectrum_running = False
        self.settings = None
        self.help = None   # the help view, made on the first ? and kept
        self.connected_to = None
        self.connect_error = None
        self.want_connection = True
        self.connecting = False

        self.current_freq_hz = None
        self.freq_hold_until = 0.0      # ignore polled frequency until then
        self.freq_target = None         # latest frequency to send
        self.freq_sending = False
        self.rit_hz = 0
        self.rit_hold_until = 0.0
        self.xit_hz = 0
        self.xit_hold_until = 0.0
        self.step_hold_until = 0.0
        self.mute_hold_until = 0.0
        self.muted = False
        self.mode = None
        self.status_message = None
        self.status_until = 0.0

        # Set while a poll reply is being written into a control, so the
        # control's own handler doesn't send it back to the radio.
        self.syncing = False

        cfg = load_config()
        self.cfg = cfg
        self.host_var = tk.StringVar(value=args.host or cfg.get("host", DEFAULT_HOST))
        self.port_var = tk.StringVar(value=str(args.port or cfg.get("port", DEFAULT_PORT)))
        fields = cfg.get("fields")
        if fields is None:   # a config from before fields: its call and park
            fields = [["MYCALL", cfg.get("mycall", "")], ["PARK", cfg.get("park", "")]]
        fields = (list(fields) + [["", ""]] * MAX_FIELDS)[:MAX_FIELDS]
        self.field_vars = [(tk.StringVar(value=n), tk.StringVar(value=v)) for n, v in fields]
        macros = cfg.get("macros") or [list(m) for m in DEFAULT_MACROS]
        macros = (list(macros) + [list(m) for m in DEFAULT_MACROS])[:len(DEFAULT_MACROS)]
        self.macro_vars = [(tk.StringVar(value=lab), tk.StringVar(value=txt)) for lab, txt in macros]
        self.band_memory = dict(cfg.get("band_memory", {}))
        self.peak_var = tk.BooleanVar(value=cfg.get("peak_line", True))
        self.auto_floor_var = tk.BooleanVar(value=cfg.get("auto_floor", True))
        self.contrast_var = tk.BooleanVar(value=cfg.get("waterfall_contrast", True))
        self.wf_noise_rows = None  # recent waterfall rows, dB per pixel, for the contrast
        self.wf_noise = None       # each pixel's noise, from them
        self.wf_noise_key = None   # (pixels, bins, RIT) they were taken at
        self.click_spot_var = tk.BooleanVar(value=cfg.get("click_spot", False))
        self.click_spot_job = None   # the after() that runs SPOT after a click
        rng = cfg.get("range_db", RANGE_DEFAULT_DB)
        if not isinstance(rng, (int, float)):
            rng = RANGE_DEFAULT_DB
        self.range_var = tk.IntVar(value=int(min(max(rng, RANGE_MIN_DB), RANGE_MAX_DB)))
        self.noise_db = None       # the auto floor's smoothed noise estimate
        self.noise_time = 0.0
        self.peak_db = None        # the peak line's levels, display bins
        self.peak_key = None       # (dial, bins) the peak line was built for
        self.peak_time = 0.0

        self.mode_var = tk.StringVar(value="CW")
        self.ritmode_var = tk.StringVar(value="RIT")
        self.vol_var = tk.StringVar(value="--")
        self.narrow_var = tk.BooleanVar(value=True)
        self.pitch_var = tk.StringVar(value="700")
        self.width_var = tk.StringVar(value="300")
        self.span_var = tk.StringVar(value=self.span_label(SPECTRUM_DEFAULT_HALF_SPAN_HZ))
        self.agc_var = tk.StringVar(value="")
        self.micgain_var = tk.StringVar(value="--")
        # The keyer type and speed are the radio's, and maxibitx starts at
        # straight, 20 WPM. The panel keeps the last ones chosen on it and
        # sends them each time it connects (saved_keyer_commands()).
        keyer = cfg.get("keyer")
        self.keyer_var = tk.StringVar(value=keyer if keyer in KEYER_MODES else KEYER_MODES[4])
        self.wpm_var = tk.StringVar(value=str(self.saved_wpm() or 20))
        self.wpm_focused = False
        self.cw_text_var = tk.StringVar(value="")
        self.power_var = tk.StringVar(value="--")
        self.spin_editing = set()   # a VOL/PWR box being typed in, which the poll leaves alone
        self.tune_var = tk.BooleanVar(value=False)
        self.tone_var = tk.IntVar(value=0)
        self.ptt_var = tk.BooleanVar(value=False)
        self.padrev_var = tk.BooleanVar(value=False)
        self.band_var = tk.StringVar(value="")

        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self.build_top()
        self.build_controls()
        self.build_spectrum()
        self.build_mode_row()
        self.build_bottom()
        self.block_wheel_on_values()
        self.show_mode_row("CW")

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self.connect_from_fields)
        self.after(RECONNECT_INTERVAL_MS, self.reconnect_tick)

    # ---- layout ----

    def build_top(self):
        # Row 1, the tuning cluster: band, frequency, RIT/XIT offset.
        top = ttk.Frame(self, padding=(6, 6, 6, 0))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(3, weight=1)
        self.band_combo = ttk.Combobox(top, textvariable=self.band_var, width=5, state="readonly",
                                       values=[b[0] for b in BANDS], font=(self.ui, usz(13), "bold"))
        self.band_combo.grid(row=0, column=0, padx=(0, 8))
        self.band_combo.bind("<<ComboboxSelected>>", self.on_band_selected)
        f = ttk.Frame(top)
        f.grid(row=0, column=1, sticky="w")
        self.freq_display = FreqDisplay(f, self.ui, self.on_freq_tuned, self.on_freq_type,
                                        self.on_step_picked)
        self.freq_display.grid(row=0, column=0)
        ttk.Label(f, text="MHz", style="Muted.TLabel").grid(row=0, column=1, sticky="s", pady=(0, 6))
        # Where RIT and XIT put you, under the frequency while either is set.
        where = tk.Frame(f, bg=GROUND)
        where.grid(row=1, column=0, columnspan=2, sticky="w", padx=(4, 0))
        self.rit_where = tk.Label(where, text="", bg=GROUND, fg=RIT_GREEN,
                                  font=(self.ui, usz(10)), bd=0, padx=0, pady=0)
        self.rit_where.grid(row=0, column=0)
        self.xit_where = tk.Label(where, text="", bg=GROUND, fg=TX_RED,
                                  font=(self.ui, usz(10)), bd=0, padx=0, pady=0)
        self.xit_where.grid(row=0, column=1, padx=(10, 0))
        rit = ttk.Frame(top)
        rit.grid(row=0, column=2, padx=(10, 0))
        ttk.Radiobutton(rit, text="RIT", value="RIT", variable=self.ritmode_var,
                        style="Toolbutton", width=-3, command=self.show_rit).grid(row=0, column=0)
        self.xit_button = ttk.Radiobutton(rit, text="XIT", value="XIT",
                                          variable=self.ritmode_var, style="Toolbutton",
                                          width=-3, command=self.show_rit)
        self.xit_button.grid(row=0, column=1, padx=(1, 6))
        # − and + step the offset by the digit picked on the frequency (the
        # knob's step), at most RIT_STEP_MAX_HZ.
        ttk.Button(rit, text="−", style="Step.TButton", width=-3,
                   command=lambda: self.on_rit_step(-1)).grid(row=0, column=2)
        self.rit_value = ttk.Button(rit, text="0 Hz", style="Value.TButton", width=-6,
                                    command=lambda: self.send_offset(0))
        self.rit_value.grid(row=0, column=3, padx=1, sticky="ns")
        ttk.Button(rit, text="+", style="Step.TButton", width=-3,
                   command=lambda: self.on_rit_step(1)).grid(row=0, column=4)
        self.rx_button = ttk.Button(top, text="OFF", style="Off.TButton", width=4,
                                    command=self.open_settings)
        self.rx_button.grid(row=0, column=4, padx=4)
        vol = ttk.Frame(top)
        vol.grid(row=0, column=5)
        # Tap the caption to mute; it reads MUTE while muted.
        self.vol_caption = ttk.Label(vol, text="VOL", style="Muted.TLabel", width=4, anchor="e",
                                     cursor="hand2")
        self.vol_caption.grid(row=0, column=0, padx=(0, 4))
        self.vol_caption.bind("<Button-1>", lambda e: self.send_mute(not self.muted))
        self.vol_spin = self.number_spin(vol, self.vol_var, 100, VOL_STEP, 3, self.on_volume_changed)
        self.vol_spin.grid(row=0, column=1)
        ttk.Button(top, text="?", width=2, style="Help.TButton",
                   command=self.open_help).grid(row=0, column=6, padx=(4, 0))
        GearButton(top, self.open_settings).grid(row=0, column=7, padx=(4, 0))

    def build_controls(self):
        # Row 2, how you listen: mode, the CW filter, span and AGC.
        row = ttk.Frame(self, padding=(6, 2, 6, 0))
        row.grid(row=1, column=0, sticky="ew")
        row.columnconfigure(2, weight=1)
        # The mode menu, unlabelled like the band menu above it, so the two
        # line up on the left edge.
        self.mode_combo = ttk.Combobox(row, textvariable=self.mode_var, values=MODES, width=5,
                                       state="readonly", font=(self.ui, usz(13), "bold"))
        self.mode_combo.grid(row=0, column=0, sticky="w")
        self.mode_combo.bind("<<ComboboxSelected>>", lambda e: self.on_mode_changed())

        flt = ttk.Frame(row)
        flt.grid(row=0, column=1, sticky="w", padx=(12, 0))
        self.filter_frame = ttk.Label(flt, text="CW FILTER", style="Muted.TLabel")
        self.filter_frame.grid(row=0, column=0, padx=(0, 4))
        self.narrow_check = ttk.Checkbutton(flt, text="ON", variable=self.narrow_var,
                                            style="Toolbutton", width=-3,
                                            command=self.on_narrow_toggled)
        self.narrow_check.grid(row=0, column=1, padx=(0, 4))
        ttk.Label(flt, text="WIDTH", style="Muted.TLabel").grid(row=0, column=2)
        self.width_combo = ttk.Combobox(flt, textvariable=self.width_var, values=CW_WIDTHS,
                                        width=3, state="readonly", font=(self.ui, usz(13)))
        self.width_combo.grid(row=0, column=3, padx=(3, 4))
        self.width_combo.bind("<<ComboboxSelected>>", self.on_width_selected)
        ttk.Label(flt, text="CENTER", style="Muted.TLabel").grid(row=0, column=4)
        self.pitch_combo = ttk.Combobox(flt, textvariable=self.pitch_var, values=CW_PITCHES,
                                        width=4, state="readonly", font=(self.ui, usz(13)))
        self.pitch_combo.grid(row=0, column=5, padx=(3, 4))
        self.pitch_combo.bind("<<ComboboxSelected>>", self.on_pitch_selected)
        self.spot_button = ttk.Button(flt, text="SPOT", style="Step.TButton", width=-5,
                                      command=self.on_spot)
        self.spot_button.grid(row=0, column=6)
        self.listen_tail = ttk.Frame(row)    # SPAN and AGC: build_spectrum()
        self.listen_tail.grid(row=0, column=3, sticky="e")

    def build_spectrum(self):
        spec = ttk.Frame(self, padding=(6, 6, 6, 0))
        spec.grid(row=2, column=0, sticky="nsew")
        spec.columnconfigure(0, weight=1)
        spec.rowconfigure(1, weight=1)
        bar = ttk.Frame(spec)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        bar.columnconfigure(4, weight=1)
        tail = self.listen_tail
        ttk.Label(tail, text="SPAN", style="Muted.TLabel").grid(row=0, column=0, padx=(0, 4))
        self.span_combo = ttk.Combobox(tail, textvariable=self.span_var, width=6, state="readonly",
                                       values=[self.span_label(h) for h in SPECTRUM_SPAN_CHOICES_HZ],
                                       font=(self.ui, usz(12), "bold"))
        self.span_combo.grid(row=0, column=1)
        self.span_combo.bind("<<ComboboxSelected>>", lambda e: self.clear_waterfall())
        ttk.Label(tail, text="AGC", style="Muted.TLabel").grid(row=0, column=2, padx=(10, 4))
        self.agc_combo = ttk.Combobox(tail, textvariable=self.agc_var, width=6, state="readonly",
                                      values=[name for name, _ in AGC_SPEEDS],
                                      font=(self.ui, usz(12), "bold"))
        self.agc_combo.grid(row=0, column=3)
        self.agc_combo.bind("<<ComboboxSelected>>", self.on_agc_selected)
        self.status_label = ttk.Label(bar, text="", style="Status.TLabel", anchor="center",
                                      width=1)
        self.status_label.grid(row=0, column=4, sticky="ew", padx=8)
        ttk.Label(bar, text="SIGNAL", style="Muted.TLabel").grid(row=0, column=5)
        self.smeter = tk.Canvas(bar, width=152, height=14, bg=GROUND, highlightthickness=0)
        self.smeter.grid(row=0, column=6, padx=6)
        self.smeter_label = ttk.Label(bar, text="--", style="Readout.TLabel", width=6, anchor="e")
        self.smeter_label.grid(row=0, column=7)
        self.draw_smeter(None)

        self.canvas = tk.Canvas(spec, bg="#08131C", highlightthickness=0, height=120)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas_w, self.canvas_h = 0, 0
        self.waterfall_palette = waterfall_palette()
        self.waterfall_rows = np.zeros((1, 1, 3), np.uint8)
        self.waterfall_image = None
        self.canvas.bind("<Configure>", self.on_canvas_resized)
        self.canvas.bind("<Button-1>", self.on_spectrum_click)

        # The CW decoder's text, under the waterfall in CW and CWR only, with
        # a scroll bar beside it for what has scrolled out of view. The text
        # itself takes only a tap, which clears it: it can't be dragged, so
        # a tap is never taken for the start of a scroll. The wheel over it
        # scrolls, as over any text.
        self.decode_frame = tk.Frame(spec, bg=PANEL)
        self.decode_frame.columnconfigure(0, weight=1)
        self.decode_text = tk.Text(self.decode_frame, height=DECODE_LINES, wrap="word", bg=PANEL,
                                   fg=TEXT, font=(self.ui, usz(DECODE_FONT_PT)), relief="flat",
                                   bd=0, highlightthickness=0, padx=6, pady=2, cursor="arrow",
                                   takefocus=0)
        self.decode_text.grid(row=0, column=0, sticky="nsew")
        self.decode_scroll = ttk.Scrollbar(self.decode_frame, orient="vertical",
                                           style="Decode.Vertical.TScrollbar",
                                           command=self.decode_text.yview)
        self.decode_scroll.grid(row=0, column=1, sticky="ns")
        self.decode_text.configure(yscrollcommand=self.decode_scroll.set)
        self.decode_text.tag_configure("wpm", foreground=MUTED)
        self.decode_text.configure(state="disabled")
        self.decode_text.bind("<Button-1>", lambda e: (self.clear_decode(), "break")[1])
        for seq in ("<B1-Motion>", "<Double-Button-1>", "<Triple-Button-1>"):
            self.decode_text.bind(seq, lambda e: "break")
        self.decode_seq = 0
        self.decode_ok = True              # False on a maxibitx without the decoder
        self.status_wpm = 0

    def show_decode(self, on):
        if on and self.decode_ok:
            self.decode_frame.grid(row=2, column=0, sticky="ew", pady=(4, 0))
        else:
            self.decode_frame.grid_remove()

    def clear_decode(self):
        self.decode_text.configure(state="normal")
        self.decode_text.delete("1.0", "end")
        self.decode_text.configure(state="disabled")

    def apply_decode(self, reply, wpm):
        """A \\get_cw_text reply: the next character number, the text's
        length and the text, with '|' for each line break. The reply was
        stripped, so the length restores a trailing space. A line break
        (the end of a transmission, or a retune) is shown as a space, so
        the lines keep rolling instead of starting afresh. With the newest
        text in view, the view follows it; scrolled back, it stays put
        until scrolled to the end again."""
        parts = reply.split(" ", 2)
        try:
            seq, length = int(parts[0]), int(parts[1])
        except (ValueError, IndexError):
            self.decode_ok = False        # RPRT -1: no decoder in this maxibitx
            self.show_decode(False)
            return
        self.decode_seq = seq
        text = (parts[2] if len(parts) > 2 else "").ljust(length)
        text = re.sub(" +", " ", text.replace("|", " "))
        t = self.decode_text
        if text.startswith(" ") and t.get("end-2c", "end-1c") in ("", " ", "\n"):
            text = text[1:]                # no space at the start, or after a space
        following = t.yview()[1] >= 0.999
        t.configure(state="normal")
        if text:
            t.insert("end", text)
        if following:
            excess = int(t.count("1.0", "end", "chars")[0]) - DECODE_KEEP
            if excess > 0:
                t.delete("1.0", f"1.0 + {excess} chars")
            t.see("end")
        t.configure(state="disabled")
        if wpm is not None:
            self.status_wpm = wpm

    def build_mode_row(self):
        holder = ttk.Frame(self, padding=(6, 6, 6, 0))
        holder.grid(row=3, column=0, sticky="ew")
        holder.columnconfigure(0, weight=1)
        self.mode_rows = {}

        cw = ttk.Frame(holder)
        self.macro_buttons = []
        for i in range(len(DEFAULT_MACROS)):
            cw.columnconfigure(i, weight=1, uniform="m")
            b = ttk.Button(cw, text="", style="Macro.TButton", width=-1,
                           command=lambda i=i: self.send_macro(i))
            b.grid(row=0, column=i, sticky="ew", padx=1)
            self.macro_buttons.append(b)
        self.refresh_macro_labels()
        self.mode_rows["cw"] = cw

        voice = ttk.Frame(holder)
        voice.columnconfigure(4, weight=1)
        ttk.Label(voice, text="MIC", style="Muted.TLabel").grid(row=0, column=0, padx=(0, 4))
        self.micgain_spin = self.number_spin(voice, self.micgain_var, MIC_MAX, MIC_STEP, 4,
                                             self.on_micgain_changed, fmt="%.1f")
        self.micgain_spin.grid(row=0, column=1)
        ttk.Label(voice, text="×", style="Readout.TLabel").grid(row=0, column=2, padx=(2, 12))
        ttk.Label(voice, text="ALC", style="Muted.TLabel").grid(row=0, column=3, padx=(0, 4))
        self.alc_bar = ttk.Progressbar(voice, orient="horizontal", mode="determinate",
                                       maximum=ALC_METER_MAX_DB)
        self.alc_bar.grid(row=0, column=4, sticky="ew", ipady=8)
        self.alc_label = ttk.Label(voice, text="--", style="Readout.TLabel", width=7, anchor="e")
        self.alc_label.grid(row=0, column=5, padx=(4, 0), ipady=10)
        self.mode_rows["voice"] = voice

        # DIGI: the program's level is the drive, so its ALC shows here too.
        digi = ttk.Frame(holder)
        digi.columnconfigure(2, weight=1)
        ttk.Label(digi, text="DIGI: audio and PTT from the program",
                  style="Muted.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 12))
        ttk.Label(digi, text="ALC", style="Muted.TLabel").grid(row=0, column=1, padx=(0, 4))
        self.digi_alc_bar = ttk.Progressbar(digi, orient="horizontal", mode="determinate",
                                            maximum=ALC_METER_MAX_DB)
        self.digi_alc_bar.grid(row=0, column=2, sticky="ew", ipady=8)
        self.digi_alc_label = ttk.Label(digi, text="--", style="Readout.TLabel", width=7,
                                        anchor="e")
        self.digi_alc_label.grid(row=0, column=3, padx=(4, 0), ipady=10)
        self.mode_rows["digi"] = digi

    def build_bottom(self):
        b = ttk.Frame(self, padding=6)
        b.grid(row=4, column=0, sticky="ew")
        b.columnconfigure(3, weight=1)
        self.keyer_combo = ttk.Combobox(b, textvariable=self.keyer_var, values=KEYER_MODES,
                                        width=8, state="readonly", font=(self.ui, usz(12), "bold"))
        self.keyer_combo.grid(row=0, column=0, padx=(0, 6))
        self.keyer_combo.bind("<<ComboboxSelected>>", self.on_keyer_selected)
        ttk.Label(b, text="WPM", style="Muted.TLabel").grid(row=0, column=1)
        self.wpm_spin = ttk.Spinbox(b, from_=1, to=60, width=2, textvariable=self.wpm_var,
                                    font=(self.ui, usz(13), "bold"), command=self.on_wpm_changed)
        self.wpm_spin.grid(row=0, column=2, padx=(3, 6))
        self.wpm_spin.bind("<Return>", lambda e: self.on_wpm_changed())
        self.wpm_spin.bind("<FocusIn>", lambda e: setattr(self, "wpm_focused", True))
        self.wpm_spin.bind("<FocusOut>", self.on_wpm_focus_out)
        self.cw_entry = ttk.Entry(b, textvariable=self.cw_text_var, font=(self.ui, usz(13)))
        self.cw_entry.grid(row=0, column=3, sticky="ew", padx=(0, 6))
        self.cw_entry.bind("<Return>", lambda e: self.on_cw_send())
        self.send_button = ttk.Button(b, text="SEND", style="Accent.TButton", width=5,
                                      command=self.on_cw_send)
        self.send_button.grid(row=0, column=4)
        self.stop_button = ttk.Button(b, text="STOP", width=5, command=self.on_cw_stop)
        self.stop_button.grid(row=0, column=5, padx=(4, 6))
        ttk.Label(b, text="PWR", style="Muted.TLabel").grid(row=0, column=6)
        self.power_spin = self.number_spin(b, self.power_var, 100, PWR_STEP, 3,
                                           self.on_power_changed)
        self.power_spin.grid(row=0, column=7, padx=(3, 6))
        ttk.Checkbutton(b, text="TUNE", variable=self.tune_var, style="Toolbutton", width=-5,
                        command=self.on_tune_toggled).grid(row=0, column=8)

    def number_spin(self, parent, var, top, step, width, command, fmt=None):
        """A box from 0 to top with arrows, as the WPM box: an arrow steps
        it and sends at once, and a typed value is sent on Return or on
        leaving the box. The poll leaves it alone only while a value is
        being typed, so after an arrow it still follows the radio (the
        volume knob)."""
        def send(_event=None):
            self.spin_editing.discard(spin)
            command()
        extra = {"format": fmt} if fmt else {}
        spin = ttk.Spinbox(parent, from_=0, to=top, increment=step, width=width,
                           textvariable=var, font=(self.ui, usz(13), "bold"), command=send,
                           **extra)
        spin.bind("<KeyPress>", lambda e: self.spin_editing.add(spin))
        spin.bind("<Return>", send)
        spin.bind("<FocusOut>", lambda e: send() if spin in self.spin_editing else None)
        return spin

    def show_value(self, spin, var, text):
        """A polled value into a number box, unless it's being typed in."""
        if spin not in self.spin_editing:
            var.set(text)

    @staticmethod
    def read_value(var, top):
        """The box's value, clamped to 0-top, or None if it isn't a number
        (the next poll puts the radio's value back)."""
        try:
            return max(0.0, min(float(top), float(var.get())))
        except ValueError:
            return None

    def block_wheel_on_values(self):
        """The wheel over a menu or a number box does nothing, so a scroll
        meant for the frequency can't change a setting on the way past."""
        for w in (self.band_combo, self.mode_combo, self.width_combo, self.pitch_combo,
                  self.span_combo, self.keyer_combo, self.vol_spin, self.power_spin,
                  self.micgain_spin, self.wpm_spin):
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                w.bind(seq, lambda e: "break")

    def refresh_macro_labels(self):
        for b, (lab_var, _t) in zip(self.macro_buttons, self.macro_vars):
            b.configure(text=lab_var.get() or "-")

    def show_alc(self, db):
        """ALC, in USB and LSB's row and in DIGI's."""
        for bar, label in ((self.alc_bar, self.alc_label),
                           (self.digi_alc_bar, self.digi_alc_label)):
            bar.configure(value=min(db, ALC_METER_MAX_DB))
            label.configure(text=f"{db:.1f} dB")

    def show_mode_row(self, mode_name):
        key = "cw" if mode_name in ("CW", "CWR") else ("voice" if mode_name in ("USB", "LSB")
                                                         else "digi")
        for k, frame in self.mode_rows.items():
            if k == key:
                frame.grid(row=0, column=0, sticky="ew")
            else:
                frame.grid_remove()
        self.show_decode(key == "cw")
        cw_state = ["!disabled"] if key == "cw" else ["disabled"]
        for w in (self.cw_entry, self.send_button, self.stop_button, self.spot_button):
            w.state(cw_state)
        # The radio holds the CW filter out of circuit but in CW and CWR,
        # whatever it is set to; its controls grey out and its label dims
        # rather than look live.
        gated = key != "cw"
        self.narrow_check.state(["disabled"] if gated else ["!disabled"])
        for combo in (self.width_combo, self.pitch_combo):
            combo.configure(state="disabled" if gated else "readonly")
        self.filter_frame.configure(foreground=DIM if gated else MUTED)
        self.canvas.configure(cursor="crosshair" if mode_name in CLICK_STEP_HZ else "")

    # ---- status line ----

    def set_fullscreen(self, on):
        self.fullscreen = on
        self.attributes("-fullscreen", on)
        if on:
            self.geometry(f"{self.winfo_screenwidth()}x{self.winfo_screenheight()}+0+0")
        else:
            self.geometry(f"{WIN_W}x{WIN_H}")

    def say(self, text, seconds=4.0):
        """Show text in the status line for a few seconds, ahead of the
        spectrum's own readout."""
        self.status_message = text
        self.status_until = time.monotonic() + seconds
        self.status_label.configure(text=text)

    # ---- connection ----

    def connect_from_fields(self):
        host = self.host_var.get().strip() or DEFAULT_HOST
        try:
            port = int(self.port_var.get().strip())
        except ValueError:
            self.connect_error = "the port must be a number"
            self.refresh_settings()
            return
        self.want_connection = True
        self.connect(host, port)

    def connect(self, host, port):
        """Connect on a background thread, so an unreachable host can't
        freeze the screen for the socket timeout."""
        if self.client.connected() or self.connecting:
            return
        self.connecting = True

        restore = self.saved_keyer_commands()

        def run():
            try:
                self.client.connect(host, port)
                error = None
            except OSError as e:
                error = f"couldn't connect to {host}:{port} - {e}"
            else:
                # Before the first poll, so the controls never show the
                # radio's start-up keyer in between.
                for command in restore:
                    self.client.query(command)
            self.after(0, lambda: self.on_connect_result(host, port, error))
        threading.Thread(target=run, daemon=True).start()

    def on_connect_result(self, host, port, error):
        self.connecting = False
        if error is not None:
            self.connect_error = error
            self.say("not connected - tap the gear for Settings", 6)
            self.refresh_settings()
            return
        self.connect_error = None
        self.connected_to = f"{host}:{port}"
        self.cfg.update({"host": host, "port": port})
        save_config(self.cfg)
        self.say(f"connected to {host}:{port}")
        self.rx_button.configure(text="RX", style="RX.TButton")
        self.poll_stop.clear()
        threading.Thread(target=self.poll_loop, daemon=True).start()
        self.spectrum.start(host)
        if not self.spectrum_running:
            self.spectrum_running = True
            self.after(SPECTRUM_REDRAW_MS, self.redraw_spectrum)
        self.refresh_settings()

    def disconnect(self):
        self.poll_stop.set()
        self.client.disconnect()
        self.spectrum.stop()
        self.spectrum_running = False
        self.current_freq_hz = None
        self.freq_display.set_hz(None)
        self.canvas.delete("trace", "scale")
        self.clear_waterfall()
        self.draw_smeter(None)
        self.rx_button.configure(text="OFF", style="Off.TButton")
        self.say("disconnected", 6)
        self.refresh_settings()

    def reconnect_tick(self):
        """While the panel wants a connection and hasn't one, try again
        every few seconds, so a restarted maxibitx comes back on its own."""
        if self.want_connection and not self.client.connected():
            self.connect_from_fields()
        self.after(RECONNECT_INTERVAL_MS, self.reconnect_tick)

    def on_close(self):
        self.save_settings()
        self.want_connection = False
        self.disconnect()
        self.destroy()

    def stop_radio(self, then=None):
        """Stops maxibitx (rigctld's \\shutdown_maxibitx, its clean shutdown),
        then closes the panel, or calls then() instead."""
        def run():
            reply = self.client.query("\\shutdown_maxibitx")
            self.after(0, lambda: done(reply))

        def done(reply):
            if reply != "RPRT 0":
                self.note_quit(f"maxibitx didn't stop: {reply or 'no reply'}")
                return
            self.want_connection = False
            if then is None:
                self.on_close()
            else:
                then()
        threading.Thread(target=run, daemon=True).start()

    def power_off(self):
        """Stops maxibitx if connected, waits for its shutdown, then powers
        this machine off with systemctl, which Raspberry Pi OS allows the
        desktop's user without a password."""
        def run():
            time.sleep(STOP_BEFORE_POWEROFF_S if stopped else 0)
            try:
                r = subprocess.run(["systemctl", "poweroff"], capture_output=True, text=True,
                                   timeout=10)
                error = None if r.returncode == 0 else (r.stderr.strip() or f"exit {r.returncode}")
            except (OSError, subprocess.TimeoutExpired) as e:
                error = str(e)
            if error:
                self.after(0, lambda: self.note_quit(f"couldn't power off: {error}"))

        stopped = self.client.connected()
        go = lambda: (self.note_quit("powering off..."),
                      threading.Thread(target=run, daemon=True).start())
        if stopped:
            self.stop_radio(then=go)
        else:
            go()

    def note_quit(self, text):
        """A line beside the quit buttons in Settings, and the status line."""
        self.say(text, 8)
        if self.settings is not None:
            self.settings.quit_note.configure(text=text)

    # ---- settings ----

    def open_help(self):
        """The user manual over the whole window (help_view.py). Made once,
        then hidden and shown, so it opens where it was left. Without the
        repository's manual (or help_view.py) beside this file, the manual
        on GitHub in the web browser."""
        if self.help is None:
            if help_view is None or not os.path.isfile(MANUAL_PATH):
                try:
                    opened = webbrowser.open(MANUAL_URL)
                except webbrowser.Error:
                    opened = False
                self.say("opening the manual on GitHub in your web browser" if opened
                         else f"no browser to open the manual: {MANUAL_URL}", 8)
                return
            self.help = help_view.HelpView(self, MANUAL_PATH, self.ui, usz)
        self.help.show()

    def open_settings(self):
        if self.settings is None:
            self.settings = SettingsDialog(self)
        else:
            self.settings.lift()

    def refresh_settings(self):
        if self.settings is not None:
            self.settings.refresh_connection()

    def save_settings(self):
        self.cfg.update({
            "fields": [[field_name(n.get()), v.get().strip()] for n, v in self.field_vars
                       if field_name(n.get())],
            "macros": [[lab.get(), txt.get()] for lab, txt in self.macro_vars],
            "band_memory": self.band_memory,
            "peak_line": self.peak_var.get(),
            "auto_floor": self.auto_floor_var.get(),
            "waterfall_contrast": self.contrast_var.get(),
            "click_spot": self.click_spot_var.get(),
            "range_db": self.range_var.get(),
        })
        save_config(self.cfg)

    # ---- polling ----
    #
    # The poll runs on its own thread, so a stalled connection can't freeze
    # the screen; every control update it makes is handed to the Tk thread
    # with self.after().

    POLL_COMMANDS = ("f", "j", "z", "l AF", "l MICGAIN", "m", "u NARROW", "l CWPITCH",
                     "l CWWIDTH", "l STRENGTH", "u TONE", "t", "l RFPOWER", "l ALC", "u KEYER",
                     "l KEYSPD", "u PADREV", "u MORSE", "n", "u MUTE", "l AGC")

    def poll_loop(self):
        every = max(1, round(POLL_INTERVAL_S / FREQ_POLL_INTERVAL_S))
        n = 0
        while not self.poll_stop.is_set():
            if not self.client.connected():
                self.after(0, self.disconnect)
                return
            full = n % every == 0
            replies = {}
            for cmd in self.POLL_COMMANDS if full else ("f",):
                r = self.client.query(cmd)
                if r is None:
                    self.after(0, self.disconnect)
                    return
                replies[cmd] = r
            if self.mode in ("CW", "CWR") and self.decode_ok:
                r = self.client.query(f"\\get_cw_text {self.decode_seq}")
                if r is None:
                    self.after(0, self.disconnect)
                    return
                w = self.client.query("l DECODEWPM") if full else None
                self.after(0, lambda r=r, w=w: self.apply_decode(r, self.parse_int(w)))
            if full:
                self.after(0, lambda r=replies: self.apply_poll(r))
            else:
                self.after(0, lambda r=replies: self.apply_freq(r["f"]))
            n += 1
            time.sleep(FREQ_POLL_INTERVAL_S)

    def apply_poll(self, r):
        if not self.client.connected():
            return
        self.syncing = True
        try:
            self.apply_freq(r["f"])
            self.apply_rit(r["j"])
            self.apply_xit(r["z"])
            self.apply_float(r["l AF"], lambda v: self.show_value(self.vol_spin, self.vol_var,
                                                                  str(round(v * 100))))
            self.apply_float(r["l MICGAIN"], lambda v: self.show_value(
                self.micgain_spin, self.micgain_var, f"{v:.1f}"))
            self.apply_mode(r["m"])
            self.apply_int(r["u NARROW"], lambda v: self.narrow_var.set(v != 0))
            self.apply_choice(r["l CWPITCH"], self.pitch_combo, self.pitch_var)
            self.apply_choice(r["l CWWIDTH"], self.width_combo, self.width_var)
            self.apply_int(r["l STRENGTH"], self.draw_smeter)
            self.apply_int(r["l AGC"], self.show_agc)
            tone = self.apply_int(r["u TONE"], self.tone_var.set)
            ptt = self.apply_int(r["t"], lambda v: self.ptt_var.set(v != 0))
            self.apply_tx(ptt, tone)
            self.apply_float(r["l RFPOWER"], lambda v: self.show_value(
                self.power_spin, self.power_var, str(round(v * 100))))
            self.apply_float(r["l ALC"], self.show_alc)
            self.apply_int(r["u KEYER"], lambda v: self.keyer_var.set(KEYER_MODES[v])
                           if 0 <= v < len(KEYER_MODES) else None)
            if not self.wpm_focused:
                self.apply_int(r["l KEYSPD"], lambda v: self.wpm_var.set(str(v)))
            self.apply_int(r["u PADREV"], lambda v: self.padrev_var.set(v != 0))
            self.apply_int(r["u MORSE"], self.apply_morse)
            if time.monotonic() >= self.step_hold_until:
                self.apply_int(r["n"], self.freq_display.set_step)
            if time.monotonic() >= self.mute_hold_until:
                self.apply_int(r["u MUTE"], lambda v: self.show_mute(v != 0))
        finally:
            self.syncing = False

    @staticmethod
    def parse_int(reply):
        try:
            return int(float(reply))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def apply_int(reply, setter):
        """Parse an integer reply and pass it on; a reply that isn't one
        (an older maxibitx answers RPRT -1 to what it lacks) is ignored.
        Returns the value, or None."""
        try:
            v = int(float(reply))
        except ValueError:
            return None
        setter(v)
        return v

    @staticmethod
    def apply_float(reply, setter):
        try:
            v = float(reply)
        except ValueError:
            return None
        setter(v)
        return v

    def apply_freq(self, reply):
        try:
            hz = int(reply)
        except ValueError:
            return
        if time.monotonic() < self.freq_hold_until or self.freq_sending:
            return   # a frequency the operator just set is still on its way
        changed = hz != self.current_freq_hz
        self.current_freq_hz = hz
        self.freq_display.set_hz(hz)
        if changed:
            self.show_rit()
        band = band_of(hz)
        self.band_var.set(band[0] if band else "")

    def apply_rit(self, reply):
        try:
            hz = int(reply)
        except ValueError:
            return
        if time.monotonic() < self.rit_hold_until:
            return
        self.rit_hz = hz
        self.show_rit()

    def apply_xit(self, reply):
        try:
            hz = int(reply)
        except ValueError:
            # A maxibitx without XIT answers RPRT -1.
            self.xit_button.state(["disabled"])
            if self.ritmode_var.get() == "XIT":
                self.ritmode_var.set("RIT")
                self.show_rit()
            return
        self.xit_button.state(["!disabled"])
        if time.monotonic() < self.xit_hold_until:
            return
        self.xit_hz = hz
        self.show_rit()

    def show_rit(self):
        """The value shows the offset RIT or XIT selects. The line under the
        frequency shows where each offset that is set puts you, whichever
        is selected: the receiver in green (RX), then the transmitter in
        red (TX); either is empty with no offset."""
        xit = self.ritmode_var.get() == "XIT"
        hz = self.xit_hz if xit else self.rit_hz
        self.rit_value.configure(text=f"{hz:+d} Hz" if hz else "0 Hz")
        f = self.current_freq_hz
        self.rit_where.configure(text=f"RX {dotted_hz(f + self.rit_hz)}"
                                 if self.rit_hz and f else "")
        self.xit_where.configure(text=f"TX {dotted_hz(f + self.xit_hz)}"
                                 if self.xit_hz and f else "")

    def apply_mode(self, reply):
        # "m" answers two lines, the mode and a passband; only the first
        # matters. DIGITAL reads back as PKTUSB, the Hamlib name.
        name = reply.split("\n")[0].strip()
        name = {"PKTUSB": "DIGI", "DIGITAL": "DIGI"}.get(name, name)
        if name not in MODES:
            return
        self.mode_var.set(name)
        if name != self.mode:
            self.mode = name
            self.show_mode_row(name)

    def apply_choice(self, reply, combo, var):
        """Pitch and width readback. The radio owns the list of valid
        values; one this menu lacks is added to it rather than dropped."""
        try:
            hz = str(int(float(reply)))
        except ValueError:
            return
        values = list(combo.cget("values"))
        if hz not in values:
            combo.configure(values=tuple(sorted(values + [hz], key=int)))
        var.set(hz)

    def apply_tx(self, ptt, tone):
        if ptt is None:
            return
        if ptt:
            self.rx_button.configure(text="TX", style="TX.TButton")
        else:
            self.rx_button.configure(text="RX", style="RX.TButton")
        self.tune_var.set(bool(ptt) and tone == 1)

    def apply_morse(self, busy):
        if busy:
            self.say("sending CW", 1.5)

    def draw_smeter(self, db):
        c = self.smeter
        c.delete("all")
        for i, threshold in enumerate(SMETER_SEGMENTS_DB):
            lit = db is not None and db >= threshold
            colour = (TRACE if threshold <= 0 else AMBER) if lit else "#23323A"
            c.create_rectangle(2 + i * 10, 2, 10 + i * 10, 12, fill=colour, outline="")
        self.smeter_label.configure(text=s_unit_label(db) if db is not None else "--")

    # ---- actions ----

    def query_async(self, command, then=None):
        """Send one command off the Tk thread; then(reply) runs back on it."""
        if not self.client.connected():
            return

        def run():
            reply = self.client.query(command)
            if then is not None:
                self.after(0, lambda: then(reply))
        threading.Thread(target=run, daemon=True).start()

    def on_freq_tuned(self, hz):
        """Frequency changes from the digits arrive faster than they can
        be sent; only the latest is sent, one at a time, in order.
        maxibitx clears RIT and XIT on a retune, so the panel does too."""
        self.current_freq_hz = hz
        self.freq_hold_until = time.monotonic() + 1.5
        self.rit_hz = self.xit_hz = 0
        self.show_rit()
        band = band_of(hz)
        self.band_var.set(band[0] if band else "")
        self.freq_target = hz
        if self.freq_sending or not self.client.connected():
            return
        self.freq_sending = True

        def run():
            sent = None
            while self.freq_target != sent:
                sent = self.freq_target
                if self.client.query(f"F {sent}") is None:
                    break
            self.freq_sending = False
        threading.Thread(target=run, daemon=True).start()

    def on_freq_type(self):
        """Double-click on the frequency: type one in (Hz, kHz or MHz)."""
        top = tk.Toplevel(self)
        top.title("Frequency")
        top.configure(bg=GROUND)
        top.transient(self)
        var = tk.StringVar(value=str(self.current_freq_hz or ""))
        ttk.Label(top, text="Frequency: 14058.2 (kHz), 14.0582 (MHz) or 14058200 (Hz)",
                  style="Muted.TLabel").pack(padx=10, pady=(10, 4))
        entry = ttk.Entry(top, textvariable=var, font=(self.ui, usz(16)))
        entry.pack(fill="x", padx=10)
        msg = ttk.Label(top, text="", style="Muted.TLabel")
        msg.pack(padx=10, pady=4)

        def go(_e=None):
            hz = parse_frequency(var.get())
            if hz is None:
                msg.configure(text="not a frequency between 0.1 and 30 MHz")
                return
            self.freq_display.set_hz(hz)
            self.on_freq_tuned(hz)
            top.destroy()
        entry.bind("<Return>", go)
        entry.bind("<Escape>", lambda e: top.destroy())
        bar = ttk.Frame(top, padding=10)
        bar.pack(fill="x")
        ttk.Button(bar, text="Tune", style="Accent.TButton", command=go).pack(side="right")
        ttk.Button(bar, text="Cancel", command=top.destroy).pack(side="right", padx=6)
        entry.focus_set()
        entry.select_range(0, "end")

    def on_band_selected(self, _event=None):
        name = self.band_var.get()
        band = next((b for b in BANDS if b[0] == name), None)
        if band is None:
            return
        old = band_of(self.current_freq_hz) if self.current_freq_hz else None
        if old is not None:
            self.band_memory[old[0]] = self.current_freq_hz
        hz = int(self.band_memory.get(name, band[3]))
        self.freq_display.set_hz(hz)
        self.on_freq_tuned(hz)
        self.save_settings()

    def on_mode_changed(self):
        name = self.mode_var.get()
        self.mode = name
        self.show_mode_row(name)
        self.query_async(f"M {'DIGITAL' if name == 'DIGI' else name} 2400")

    def on_rit_step(self, sign):
        delta = sign * min(self.freq_display.step, RIT_STEP_MAX_HZ)
        if self.ritmode_var.get() == "XIT":
            self.send_xit(self.xit_hz + delta)
        else:
            self.send_rit(self.rit_hz + delta)

    def on_spectrum_click(self, event):
        """Click to tune: the dial onto the frequency under the click,
        rounded for the mode, by the scale's own sum (draw_scale())."""
        step = CLICK_STEP_HZ.get(self.mode)
        if step is None or self.current_freq_hz is None or self.canvas_w < 2:
            if self.mode == "DIGI":
                self.say("DIGI: choose the signal in WSJT-X")
            return
        if self.ptt_var.get():
            self.say("Click to tune: not while transmitting")
            return
        span_hz = self.half_span()
        hz = self.current_freq_hz + (event.x - self.canvas_w / 2) / self.canvas_w * 2 * span_hz
        hz = int(round(hz / step) * step)
        if hz != self.current_freq_hz:
            self.freq_display.set_hz(hz)
            self.on_freq_tuned(hz)
        if self.click_spot_job is not None:
            self.after_cancel(self.click_spot_job)
            self.click_spot_job = None
        if self.mode in ("CW", "CWR") and self.click_spot_var.get():
            self.click_spot_job = self.after(CLICK_SPOT_DELAY_MS, lambda: self.click_spot(hz))

    def click_spot(self, hz):
        """SPOT after a click - unless the dial, the mode or PTT has moved
        on in the meantime."""
        self.click_spot_job = None
        if self.current_freq_hz == hz and self.mode in ("CW", "CWR") and not self.ptt_var.get():
            self.on_spot()

    def on_spot(self):
        """SPOT: the dial onto the strongest CW tone near the pitch."""
        self.query_async("\\spot", self.apply_spot)

    def apply_spot(self, reply):
        """A \\spot reply: the dial's move and the new dial frequency, or
        RPRT and why it didn't move."""
        parts = (reply or "").split()
        try:
            moved, hz = int(parts[0]), int(parts[1])
        except (ValueError, IndexError):
            self.say(SPOT_REFUSALS.get((reply or "").strip(),
                                       "SPOT: this maxibitx doesn't have it"))
            return
        self.rit_hz = 0
        self.rit_hold_until = time.monotonic() + 1.5
        self.current_freq_hz = hz
        self.freq_display.set_hz(hz)
        self.show_rit()
        self.say(f"SPOT {moved:+d} Hz" if moved else "SPOT: already on frequency")

    def send_offset(self, hz):
        if self.ritmode_var.get() == "XIT":
            self.send_xit(hz)
        else:
            self.send_rit(hz)

    def send_xit(self, hz):
        hz = max(-RIT_MAX_HZ, min(RIT_MAX_HZ, hz))
        self.xit_hz = hz
        self.xit_hold_until = time.monotonic() + 1.5
        self.show_rit()
        self.query_async(f"Z {hz}")

    def send_rit(self, hz):
        hz = max(-RIT_MAX_HZ, min(RIT_MAX_HZ, hz))
        self.rit_hz = hz
        self.rit_hold_until = time.monotonic() + 1.5
        self.show_rit()
        self.query_async(f"J {hz}")

    def on_volume_changed(self):
        percent = self.read_value(self.vol_var, 100)
        if percent is None:
            return
        percent = round(percent)
        self.vol_var.set(str(percent))
        if self.muted:
            self.send_mute(False)   # as turning the radio's volume knob unmutes
        self.query_async(f"L AF {percent / 100.0:.3f}")

    def send_mute(self, on):
        self.show_mute(on)
        self.mute_hold_until = time.monotonic() + 1.5
        self.query_async(f"U MUTE {1 if on else 0}")

    def show_mute(self, on):
        self.muted = on
        self.vol_caption.configure(text="MUTE" if on else "VOL",
                                   style="MuteOn.TLabel" if on else "Muted.TLabel")

    def on_step_picked(self, step):
        """A digit tapped: it becomes the radio's tuning step too, for its
        tuning knob."""
        self.step_hold_until = time.monotonic() + 1.5
        self.query_async(f"N {step}")

    def on_micgain_changed(self):
        gain = self.read_value(self.micgain_var, MIC_MAX)
        if gain is None:
            return
        self.micgain_var.set(f"{gain:.1f}")
        self.query_async(f"L MICGAIN {gain:.3f}")

    def on_power_changed(self):
        percent = self.read_value(self.power_var, 100)
        if percent is None:
            return
        percent = round(percent)
        self.power_var.set(str(percent))
        self.query_async(f"L RFPOWER {percent / 100.0:.3f}")

    def on_narrow_toggled(self):
        if not self.syncing:
            self.query_async(f"U NARROW {1 if self.narrow_var.get() else 0}")

    def on_pitch_selected(self, _event=None):
        self.query_async(f"L CWPITCH {self.pitch_var.get()}")

    def on_width_selected(self, _event=None):
        self.query_async(f"L CWWIDTH {self.width_var.get()}")

    def on_agc_selected(self, _event=None):
        number = dict(AGC_SPEEDS).get(self.agc_var.get())
        if number is not None:
            self.query_async(f"L AGC {number}")

    def show_agc(self, number):
        """The current mode's AGC speed, from l AGC; a number this panel
        doesn't know leaves the menu blank."""
        self.agc_var.set(next((name for name, n in AGC_SPEEDS if n == number), ""))

    def saved_wpm(self):
        wpm = self.cfg.get("wpm")
        return wpm if isinstance(wpm, int) and 1 <= wpm <= 60 else None

    def saved_keyer_commands(self):
        """What restores the keyer type and speed last chosen on the panel:
        sent on every connect, so they come back after maxibitx restarts.
        Only choices made on the panel are kept; a change from CAT or TCI
        lasts until maxibitx stops."""
        commands = []
        if self.cfg.get("keyer") in KEYER_MODES:
            commands.append(f"U KEYER {KEYER_MODES.index(self.cfg['keyer'])}")
        if self.saved_wpm() is not None:
            commands.append(f"L KEYSPD {self.saved_wpm()}")
        return commands

    def on_keyer_selected(self, _event=None):
        keyer = self.keyer_var.get()
        self.query_async(f"U KEYER {KEYER_MODES.index(keyer)}")
        self.cfg["keyer"] = keyer
        save_config(self.cfg)

    def on_wpm_changed(self):
        try:
            wpm = max(1, min(60, int(float(self.wpm_var.get()))))
        except ValueError:
            return   # the next poll puts the radio's value back
        self.query_async(f"L KEYSPD {wpm}")
        if self.cfg.get("wpm") != wpm:
            self.cfg["wpm"] = wpm
            save_config(self.cfg)

    def on_wpm_focus_out(self, _event=None):
        self.wpm_focused = False
        self.on_wpm_changed()

    def on_padrev_toggled(self):
        if not self.syncing:
            self.query_async(f"U PADREV {1 if self.padrev_var.get() else 0}")

    def on_tone_changed(self):
        if not self.syncing:
            self.query_async(f"U TONE {self.tone_var.get()}")

    def on_ptt_toggled(self):
        if not self.syncing:
            self.query_async(f"T {1 if self.ptt_var.get() else 0}")

    def on_tune_toggled(self):
        """TUNE: the single test tone, keyed - on the dial in CW and CWR, 1 kHz
        from it otherwise. maxibitx drops it after 30 s."""
        if self.tune_var.get():
            self.query_async("U TONE 1", then=lambda r: self.query_async("T 1"))
        else:
            self.query_async("T 0", then=lambda r: self.query_async("U TONE 0"))

    def field_values(self):
        return {field_name(n.get()): v.get().strip() for n, v in self.field_vars
                if field_name(n.get())}

    def send_macro(self, i):
        """Send macro i with its {FIELD}s filled in. A field that isn't
        defined, or has no value, stops it: a CQ without the call in it is
        worse than none."""
        values = self.field_values()
        missing = []

        def fill(m):
            v = values.get(m.group(1).upper(), "")
            if not v:
                missing.append(m.group(1).upper())
            return v
        text = FIELD_RE.sub(fill, self.macro_vars[i][1].get())
        if missing:
            self.say(f"{{{missing[0]}}} has no value - set it in Settings, Fields")
            return
        self.send_cw(text)

    def on_cw_send(self):
        self.send_cw(self.cw_text_var.get())

    def send_cw(self, text):
        text = " ".join(text.split())
        if not text:
            return

        def done(reply):
            if reply is not None and reply.strip() != "RPRT 0":
                self.say("CW text refused - CW or CWR only, or the queue is full")
            elif reply is not None:
                self.say("sending CW", 1.5)
        self.query_async(f"b {text}", then=done)

    def on_cw_stop(self):
        self.query_async("\\stop_morse")

    # ---- spectrum and waterfall ----

    @staticmethod
    def span_label(half_hz):
        """A half-span as the menu shows it: the whole span, in kHz."""
        whole = 2 * half_hz / 1000.0
        return f"{whole:g} kHz"

    def half_span(self):
        for h in SPECTRUM_SPAN_CHOICES_HZ:
            if self.span_label(h) == self.span_var.get():
                return h
        return SPECTRUM_DEFAULT_HALF_SPAN_HZ

    def on_canvas_resized(self, event):
        w, h = event.width, event.height
        if (w, h) == (self.canvas_w, self.canvas_h):
            return
        self.canvas_w, self.canvas_h = w, h
        rows = max(1, h - TRACE_H - SCALE_H)
        self.waterfall_rows = np.zeros((rows, max(1, w), 3), np.uint8)
        self.waterfall_rows[:] = WATERFALL_STOPS[0][1]
        self.canvas.delete("all")
        self.waterfall_image = tk.PhotoImage(width=max(1, w), height=rows)
        self.canvas.create_image(0, TRACE_H + SCALE_H, image=self.waterfall_image, anchor="nw",
                                 tags="waterfall")
        self.canvas.create_rectangle(0, 0, w, TRACE_H, fill="#0B1720", outline="", tags="bg")
        self.canvas.create_rectangle(0, TRACE_H, w, TRACE_H + SCALE_H, fill="#101B22",
                                     outline="", tags="bg")
        self.canvas.create_line(w / 2, TRACE_H + SCALE_H, w / 2, h, fill=AMBER, dash=(2, 6),
                                tags="dialwf")
        self.show_waterfall()

    def clear_waterfall(self):
        self.waterfall_rows[:] = WATERFALL_STOPS[0][1]
        self.show_waterfall()

    def show_waterfall(self):
        if self.waterfall_image is None:
            return
        rows = self.waterfall_rows
        header = b"P6 %d %d 255\n" % (rows.shape[1], rows.shape[0])
        self.waterfall_image.configure(data=header + rows.tobytes(), format="PPM")

    def add_waterfall_row(self, db, to_frac, range_db, span_hz):
        """db: the displayed bins. Each pixel shows the strongest bin under
        it, so a narrow CW signal isn't averaged away at the wide span. Its
        colour is to_frac's (the trace's floor-to-range scale), or with
        Contrast, its height above that pixel's own noise through
        contrast_frac()."""
        w = self.waterfall_rows.shape[1]
        edges = (np.arange(w) * len(db)) // w
        px = np.maximum.reduceat(db, edges)
        if self.contrast_var.get():
            row = contrast_frac(px - self.waterfall_noise(px, len(db), span_hz), range_db)
        else:
            self.wf_noise_rows = None
            row = to_frac(px)
        self.waterfall_rows[1:] = self.waterfall_rows[:-1]
        self.waterfall_rows[0] = self.waterfall_palette[(row * 255.0).astype(np.intp)]
        self.show_waterfall()

    def waterfall_noise(self, px, bins, span_hz):
        """Each pixel's noise level, dB, for the contrast (see
        WATERFALL_NOISE_ROWS). Starts again on a new span or width, or a RIT
        change (the crystal filter's shape moves across the display with
        the receiver), or when the band's level jumps (a new band). Until
        it has a second's rows, the 20th percentile of this one row."""
        key = (len(px), bins, self.rit_hz)
        rows = self.wf_noise_rows
        if (rows is None or key != self.wf_noise_key
                or (self.wf_noise is not None
                    and abs(np.median(px) - np.median(self.wf_noise)) > AUTO_FLOOR_SNAP_DB)):
            self.wf_noise_rows = rows = np.full((WATERFALL_NOISE_ROWS, len(px)), np.nan, np.float32)
            self.wf_noise_key = key
            self.wf_noise = None
            self.wf_noise_count = 0
        rows[self.wf_noise_count % WATERFALL_NOISE_ROWS] = px
        self.wf_noise_count += 1
        if self.wf_noise_count >= WATERFALL_NOISE_EVERY and \
                (self.wf_noise is None or self.wf_noise_count % WATERFALL_NOISE_EVERY == 0):
            have = rows[:min(self.wf_noise_count, WATERFALL_NOISE_ROWS)]
            level = np.percentile(have, WATERFALL_NOISE_PERCENTILE, axis=0)
            half = max(1, int(round(WATERFALL_NOISE_SPREAD_HZ * len(px) / (2.0 * span_hz))))
            padded = np.pad(level, half, mode="edge")
            windows = np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1)
            self.wf_noise = np.median(windows, axis=1)
        if self.wf_noise is None:
            return float(np.percentile(px, WATERFALL_NOISE_PERCENTILE))
        return self.wf_noise

    def draw_scale(self, w, span_hz):
        """The frequency scale between the trace and the waterfall: a tick
        every minor step, a label at every major one, the dial marked."""
        c = self.canvas
        c.delete("scale")
        y0 = TRACE_H
        dial = self.current_freq_hz
        if dial is None:
            return
        major, minor = SCALE_TICKS_HZ.get(int(round(span_hz / 500.0)) * 500,
                                          SCALE_TICKS_HZ[SPECTRUM_DEFAULT_HALF_SPAN_HZ])
        lo, hi = dial - span_hz, dial + span_hz
        k = -(-lo // minor) * minor
        while k <= hi:
            x = (k - lo) / (hi - lo) * w
            is_major = k % major == 0
            c.create_line(x, y0, x, y0 + (6 if is_major else 3),
                          fill=MUTED if is_major else "#3A4A51", tags="scale")
            if is_major and 24 < x < w - 24:
                c.create_text(x, y0 + SCALE_H - 1, text=f"{k / 1e6:.3f}", fill=MUTED,
                              font=(self.ui, usz(9)), anchor="s", tags="scale")
            k += minor
        c.create_polygon(w / 2 - 4, y0, w / 2 + 4, y0, w / 2, y0 + 5, fill=AMBER, outline="",
                         tags="scale")

    def passband_hz(self):
        """What the receiver passes, as offsets from the dial, (lo, hi), plus
        RIT. With the CW filter in circuit (on, in CW or CWR), its width
        centred on the dial, where the demodulator puts a station at the
        pitch (rx_audio.h). Otherwise the 3 kHz stage 1 keeps on the
        selected side: above the dial in USB, DIGI and CW, below it in LSB
        and CWR."""
        if self.narrow_var.get() and self.mode in ("CW", "CWR"):
            try:
                width = int(self.width_var.get())
            except ValueError:
                return None
            return self.rit_hz - width / 2.0, self.rit_hz + width / 2.0
        if self.mode is None:
            return None
        if self.mode in ("LSB", "CWR"):
            return self.rit_hz - SIDEBAND_PASSBAND_HZ, self.rit_hz
        return self.rit_hz, self.rit_hz + SIDEBAND_PASSBAND_HZ

    def draw_passband(self, w, span_hz, behind):
        """The receiver's passband: behind the trace (behind=True, drawn
        before it) a shaded band with edge lines, else a bar on the scale.
        Tagged "trace", so each frame draws it afresh."""
        band = self.passband_hz()
        if band is None:
            return
        x0, x1 = (w / 2 + hz / (2.0 * span_hz) * w for hz in band)
        if x1 < 0 or x0 > w:
            return
        x0, x1 = max(x0, 0.0), min(x1, float(w))
        c = self.canvas
        if behind:
            c.create_rectangle(x0, 0, x1, TRACE_H, fill=PASSBAND_FILL, outline="", tags="trace")
            for x in (x0, x1):
                c.create_line(x, 0, x, TRACE_H, fill=PASSBAND_EDGE, tags="trace")
        else:
            c.create_rectangle(x0, TRACE_H, x1, TRACE_H + 3, fill=PASSBAND_EDGE, outline="",
                               tags="trace")

    def draw_offset_marker(self, w, span_hz, hz, tag, label, color, label_y, solid=False):
        """Where an offset from the dial lands - RIT's receiver, XIT's
        transmitter: a dashed line through the trace and waterfall (solid
        if asked), a triangle on the scale, and the label at label_y. Off
        the display, an arrow at the edge it's past, at label_y too."""
        c = self.canvas
        c.delete(tag)
        if not hz:
            return
        tags = ("offset", tag)
        y0 = TRACE_H
        x = w / 2 + hz / (2.0 * span_hz) * w
        if 0 <= x <= w:
            # Sparse dashes, like the dial's, so the line doesn't hide the
            # signal it's been put on.
            c.create_line(x, 0, x, y0, fill=color, dash=() if solid else (4, 3), width=1.5,
                          tags=tags)
            c.create_line(x, y0 + SCALE_H, x, self.canvas_h, fill=color,
                          dash=() if solid else (2, 6), tags=tags)
            c.create_polygon(x - 5, y0 + SCALE_H, x + 5, y0 + SCALE_H, x, y0 + SCALE_H - 7,
                             fill=color, outline="", tags=tags)
            right = x < w - 40
            c.create_text(x + (7 if right else -7), label_y, text=label, fill=color,
                          font=(self.ui, usz(9), "bold"), anchor="nw" if right else "ne", tags=tags)
        else:
            edge = w - 2 if x > w else 2
            point = 1 if x > w else -1
            ym = label_y + 6
            c.create_polygon(edge, ym, edge - point * 9, ym - 6, edge - point * 9, ym + 6,
                             fill=color, outline="", tags=tags)
            t = c.create_text(edge - point * 12, ym, text=f"{label} {hz:+d}", fill=color,
                              font=(self.ui, usz(9), "bold"), anchor="e" if x > w else "w",
                              tags=tags)
            x1, y1, x2, y2 = c.bbox(t)
            c.tag_lower(c.create_rectangle(x1 - 3, ym - 8, x2 + 3, ym + 8, fill="#101B22",
                                           outline="", tags=tags), t)

    def display_floor(self, db, bin_hz):
        """The level at the bottom of the trace and the darkest waterfall
        colour: fixed, or with auto floor, just below the band noise -
        measured near the centre, away from the crystal filter's skirts."""
        if not self.auto_floor_var.get():
            return SPECTRUM_DB_FLOOR
        keep = max(int(AUTO_FLOOR_WITHIN_HZ / bin_hz), 8)
        mid = len(db) // 2
        noise = float(np.percentile(db[max(0, mid - keep):mid + keep], AUTO_FLOOR_PERCENTILE))
        now = time.monotonic()
        if self.noise_db is None or abs(noise - self.noise_db) > AUTO_FLOOR_SNAP_DB:
            self.noise_db = noise
        else:
            dt = min(now - self.noise_time, 1.0)
            self.noise_db += (noise - self.noise_db) * (1.0 - np.exp(-dt / AUTO_FLOOR_SMOOTHING_S))
        self.noise_time = now
        return self.noise_db - AUTO_FLOOR_BELOW_NOISE_DB

    def update_peak(self, db):
        """The peak line: each bin's highest level, falling back at
        PEAK_DECAY_DB_PER_S. Starts again on a retune or a span change,
        when the old bins no longer line up with the new ones."""
        now = time.monotonic()
        key = (self.current_freq_hz, len(db))
        if self.peak_db is None or key != self.peak_key:
            self.peak_db = db.copy()
            self.peak_key = key
        else:
            fall = PEAK_DECAY_DB_PER_S * min(now - self.peak_time, 1.0)
            self.peak_db = np.maximum(db, self.peak_db - fall)
        self.peak_time = now
        return self.peak_db

    def redraw_spectrum(self):
        if not self.spectrum_running:
            return
        if not self.client.connected():
            self.spectrum_running = False
            return
        c = self.canvas
        w = self.canvas_w
        want = SPECTRUM_FFT_SIZES.get(self.half_span(), SPECTRUM_FFT_SIZES[SPECTRUM_DEFAULT_HALF_SPAN_HZ])
        if self.spectrum.fft_size != want:
            # A new span: the bins change width, so the noise per bin moves
            # (3-9 dB) - the auto floor and the peak line start again.
            self.spectrum.set_fft_size(want)
            self.noise_db = None
        db = self.spectrum.get_latest()
        if db is None and self.spectrum.ever:
            # the new length's first FFT isn't done: keep what is drawn
            self.after(SPECTRUM_REDRAW_MS, self.redraw_spectrum)
            return
        c.delete("trace")
        readout = ""
        if db is None or w < 2:
            readout = f"waiting for I/Q on UDP {IQ_STREAM_PORT}"
        else:
            # db covers the full +-48 kHz around the receive frequency (the
            # middle bin), which RIT moves off the dial. The display shows
            # +-span around the dial, so a signal stays put when RIT moves
            # and the RIT marker moves onto it. (rigctld's "j" reports the
            # offset even when CAT or TCI has switched RIT off; the panel
            # then shifts by an offset the radio isn't applying.)
            bin_hz = 96000.0 / len(db)
            half = len(db) // 2
            half_bins = min(max(int(round(self.half_span() / bin_hz)), 2), half // 2)
            center = half - int(round(self.rit_hz / bin_hz))
            center = min(max(center, half_bins), len(db) - half_bins)
            db = db[center - half_bins:center + half_bins]
            n = len(db)
            peak_db = float(np.max(db))
            floor_db = self.display_floor(db, bin_hz)
            range_db = float(self.range_var.get())

            def to_frac(levels):
                # floor to floor + range: the same scale as the waterfall
                return np.clip((levels - floor_db) / range_db, 0.0, 1.0)

            def trace(levels, color, width):
                # Bin k at x = k * w / n (the dial's bin, n/2, mid-screen);
                # with more bins than pixels, each pixel the strongest of
                # its bins, as the waterfall does.
                if n > w:
                    levels = np.maximum.reduceat(levels, (np.arange(w) * n) // w)
                    xs = np.arange(w, dtype=float)
                else:
                    xs = np.arange(n) * (w / n)
                coords = np.empty(len(xs) * 2)
                coords[0::2] = xs
                coords[1::2] = TRACE_H - 2 - to_frac(levels) * (TRACE_H - 6)
                c.create_line(*coords.tolist(), fill=color, width=width, tags="trace")

            span = half_bins * bin_hz
            self.add_waterfall_row(db, to_frac, range_db, span)
            self.draw_passband(w, span, behind=True)
            if self.peak_var.get():
                trace(self.update_peak(db), PEAK_COLOR, 1)
            trace(db, TRACE, 1.5)
            c.create_line(w / 2, 0, w / 2, TRACE_H, fill=AMBER, width=1.5, tags="trace")
            self.draw_scale(w, span)
            self.draw_passband(w, span, behind=False)
            self.draw_offset_marker(w, span, self.rit_hz, "rit", "RIT", RIT_GREEN, 2)
            # XIT's label sits a line lower, clear of RIT's; the line goes
            # solid while transmitting, when it is where the signal is.
            self.draw_offset_marker(w, span, self.xit_hz, "xit", "TX", TX_RED, 16,
                                    solid=self.ptt_var.get())
            readout = f"peak {peak_db:.0f} dB"
            if self.noise_db is not None and self.auto_floor_var.get():
                readout += f"   noise {self.noise_db:.0f} dB"
        if self.mode in ("CW", "CWR") and self.decode_ok and self.status_wpm:
            readout += f"   decoding {self.status_wpm} WPM"
        if self.status_message and time.monotonic() < self.status_until:
            self.status_label.configure(text=self.status_message)
        else:
            self.status_message = None
            self.status_label.configure(text=readout)
        self.after(SPECTRUM_REDRAW_MS, self.redraw_spectrum)


def main():
    ap = argparse.ArgumentParser(description="maxibitx control panel")
    ap.add_argument("--host", help="maxibitx's host (default: the last one used)")
    ap.add_argument("--port", type=int, help=f"rigctld port (default {DEFAULT_PORT})")
    ap.add_argument("--fullscreen", action="store_true",
                    help="fill the screen (the default on an 800x480 screen like the sBitx's)")
    ap.add_argument("--window", action="store_true",
                    help="a window even on a small screen (F11 switches, Escape leaves full screen)")
    Panel(ap.parse_args()).mainloop()


if __name__ == "__main__":
    main()
