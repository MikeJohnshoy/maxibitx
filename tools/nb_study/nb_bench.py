#!/usr/bin/env python3
"""
nb_bench.py - the bench behind
docs/dsp_design_notes/rx_noise_blanker_study.md.

A model of the receiver ahead of the demodulator - the sBitx's crystal
filter, the 96 kHz complex baseband sound.c mixes down, the anti-alias FIR -
with impulses, noise and signals added in front of it, then each candidate
blanker, then rx_audio.c's stage 1 (the 3 kHz complex bandpass) and its AGC.

  crystal   a 4th-order Chebyshev lowpass, 3 dB ripple, cutoff 13.2 kHz,
            run on I and Q: the baseband equivalent of an 8-pole bandpass.
            Fitted to sbitx_filter_measurements.md: 27.4 kHz wide at -6 dB
            and 32.8 kHz at -20 dB (measured 27.2 and 32.8), four ripple
            peaks across a 3 dB top.
  antialias antialias.c's 21 taps, read from the source.
  stage 1   rx_audio.c's ssb_hr/ssb_hi, read from the source.
  AGC       rx_audio.c's fast speed: 5 ms attack, 300 ms release, no hang.

Blankers:

  none      nothing
  anb       WDSP's ANB as its source reads (nob.c in the g0orx fork): one
            exponential average of |x| over every sample, a trigger at
            |x| > threshold * average, zero with raised-cosine slews, an
            advance and a hang. No limit on how long it blanks.
  mx        the first design, §6 of the study: the same gate, but the
            background is not fed while a run is undecided or blanked, a
            run must also rise fast (its peak over STEP times a 0.3 ms
            average taken just before it), and a run longer than W_MAX_MS
            is a signal, not an impulse, and is not blanked.
  sub       subtraction, §9 of the study: fit the front end's impulse
            response at each impulse and subtract it. sub~ fits a slightly
            wrong one; sub+mx runs mx on what sub leaves.
  wb        the wideband test, §10 of the study, from real static on 40 m:
            a 64-point Blackman-Harris FFT every 16 samples, its bins summed
            into 8 bands across the crystal filter's +-13.6 kHz, each band
            with its own 50 ms background. A frame is blanked when 6 of the
            8 bands stand 10 dB over their backgrounds, and blanking goes on
            while 6 stay 4 dB over, for at most 10 ms. Blanked frames don't
            feed the backgrounds; frames past the 10 ms do.

Levels: an impulse's level is its peak after the crystal filter over the
rms of the noise after it, in dB. Signal levels are their rms over the
same noise rms (the noise in 27 kHz, not the 2500 Hz WSJT-X convention).

  python3 tools/nb_study/nb_bench.py          # the study's tables, about 1 min
  python3 tools/nb_study/nb_bench.py --wav /tmp/maxibitx_capture_*.wav
  python3 tools/nb_study/nb_bench.py --wav --plot crashes.png FILE...

--wav runs anb, mx and wb on real captures instead: the one-second raw
dumps maxibitx writes on SIGUSR1 (src/capture_dump.h). Each is mixed down
as sound.c mixes it (the left channel, the IF at fs/4) and passed through
antialias.c's filter. Then each blanker reports how much it blanked, how
many blanked stretches a second it made, how much it took out of the
3 kHz either side of the dial over the whole second, and the loudest
millisecond left there, within 25 ms of the loudest one before (a crash,
if the capture holds one), in dB over the median millisecond; "before"
is that millisecond with no blanker. Record on a band with the noise to
be studied. --plot also draws, for each capture, |x| over the noise from
10 ms before its loudest millisecond to 6 ms after, with what each
blanker zeroed (needs matplotlib).

Needs numpy and scipy.
"""
import os
import re
import sys

import numpy as np
from scipy import ndimage, signal

FS = 96000
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "..", "src")
RNG = np.random.default_rng(20261205)

# ---- the receiver model -------------------------------------------------
XB, XA = signal.cheby1(4, 3, 13200, fs=FS)


def c_array(path, name):
    text = open(path, encoding="utf-8").read()
    body = re.search(name + r"\s*\[[^\]]*\]\s*=\s*\{(.*?)\};", text, re.S).group(1)
    return np.array([float(v) for v in re.findall(r"-?\d+\.\d+(?:e-?\d+)?", body)])


AA = c_array(os.path.join(SRC, "antialias.c"), "fir_coeffs")
# stored pre-reversed in rx_audio.c; reversed back into an impulse response
SSB = (c_array(os.path.join(SRC, "rx_audio.c"), "ssb_hr")
       + 1j * c_array(os.path.join(SRC, "rx_audio.c"), "ssb_hi"))[::-1]


def crystal(x):
    return signal.lfilter(XB, XA, x)


def front_end(x):
    """What sound.c hands its consumers: crystal filter, then anti-alias."""
    return signal.lfilter(AA, 1.0, crystal(x))


def stage1(x):
    return signal.lfilter(SSB, 1.0, x)


def agc_gain_db(y):
    """rx_audio.c's fast AGC on |stage 1|: the mean gain in dB."""
    mag = np.abs(y)
    att = 1 - np.exp(-1 / (FS * 0.005))
    rel = 1 - np.exp(-1 / (FS * 0.300))
    env = np.empty_like(mag)
    e = mag[: FS // 10].mean()
    for n, m in enumerate(mag):
        e += (att if m > e else rel) * (m - e)
        env[n] = e
    return -20 * np.log10(env[FS // 2:]).mean()  # after the first 0.5 s


# ---- sources ------------------------------------------------------------
def noise(n):
    return (RNG.standard_normal(n) + 1j * RNG.standard_normal(n)) / np.sqrt(2)


NOISE_RMS = np.sqrt(np.mean(np.abs(front_end(noise(FS)))[FS // 10:] ** 2))


def tone(n, hz, db, t0=0):
    """A carrier at hz, rms db over the noise after the crystal filter."""
    t = (np.arange(n) + t0) / FS
    return NOISE_RMS * 10 ** (db / 20) * np.exp(2j * np.pi * hz * t)


def bl_impulse(frac, length=64):
    """A band-limited impulse centred frac of a sample after index
    length // 2: an impulse from the antenna arrives between samples. The
    crystal filter passes nothing near the 48 kHz edge, so a windowed sinc
    stands in for it exactly."""
    k = np.arange(length) - length // 2 - frac
    return np.sinc(k) * np.kaiser(length, 8)


def spikes(n, times_s, db, burst=1, burst_ms=1.0):
    """Impulses at random fractions of a sample, peak db over the noise
    after the front end, random phase. burst > 1 puts that many at random
    in burst_ms after each time."""
    x = np.zeros(n, complex)
    amp = 10 ** (db / 20) * NOISE_RMS / SPIKE_PEAK
    for t in times_s:
        for k in range(burst):
            at = t * FS + (RNG.uniform(0, burst_ms * FS / 1000) if burst > 1 else 0)
            i = int(at)
            if 32 <= i < n - 32:
                x[i - 32:i + 32] += amp * np.exp(2j * np.pi * RNG.uniform()) * bl_impulse(at - i)
    return x


SPIKE_PEAK = np.abs(front_end(np.r_[bl_impulse(0.0), np.zeros(999)])).max()


def keying(n, edge_ms, dot_ms=60.0):
    """A keyed CW envelope at 20 WPM with raised-cosine edges of edge_ms:
    "CQ CQ" - element and word spaces - then 0.4 s off, repeating."""
    cq = [3, 1, 3, 1, 0, 3, 3, 1, 3]        # C, Q; 0 marks the letter space
    unit = int(dot_ms * FS / 1000)
    edge = max(1, int(edge_ms * FS / 1000))
    ramp = 0.5 - 0.5 * np.cos(np.pi * np.arange(edge) / edge)
    env = np.zeros(n)
    t = int(0.05 * FS)
    while t < n:
        for word in range(2):
            for u in cq:
                if u == 0:
                    t += 2 * unit                # letter space: 3 units in all
                    continue
                on = u * unit
                seg = np.ones(on)
                seg[:edge] = ramp
                seg[-edge:] = np.minimum(seg[-edge:], ramp[::-1])
                end = min(n, t + on)
                if t < n:
                    env[t:end] = seg[: end - t]
                t += on + unit
            t += 6 * unit                        # word space: 7 units in all
        t += int(0.4 * FS)
    return env


def voice(n, hz, db):
    """An SSB-like signal: noise in 2.4 kHz, its level moved by a syllabic
    (4 Hz) envelope, at rms db over the noise, centred on hz."""
    b = signal.firwin(255, 1200, fs=FS)
    x = signal.lfilter(b, 1.0, noise(n))
    syl = signal.lfilter(*signal.butter(2, 4, fs=FS), np.abs(RNG.standard_normal(n)))
    syl = np.clip(syl - 0.3 * syl.mean(), 0, None)
    x *= syl
    x *= np.exp(2j * np.pi * hz * np.arange(n) / FS)
    return x / np.sqrt(np.mean(np.abs(x) ** 2)) * NOISE_RMS * 10 ** (db / 20)


def crash(n, times_s, db, length_ms=4.0, rise_ms=1.0, per_ms=50):
    """A static crash, shaped like the 40 m ones in §10 of the study: per_ms
    impulses a millisecond, at random, for length_ms, their level rising
    over rise_ms. Scaled so the block's rms after the front end is db over
    the noise. The real crashes beat anb more than this model does: their
    level sits mostly under its threshold."""
    x = np.zeros(n, complex)
    length, rise = ms(length_ms), ms(rise_ms)
    env = np.ones(length)
    env[:rise] = np.sin(np.linspace(0, np.pi / 2, rise)) ** 2
    for t in times_s:
        i0 = int(t * FS)
        for a in np.sort(RNG.uniform(0, length - 1, RNG.poisson(per_ms * length_ms))):
            i = i0 + int(a)
            if 32 <= i < n - 32:
                x[i - 32:i + 32] += (env[int(a)] * (RNG.standard_normal() + 1j * RNG.standard_normal())
                                     * bl_impulse(i0 + a - i))
    y = front_end(x)
    block = np.concatenate([y[int(t * FS):int(t * FS) + length] for t in times_s])
    return x * 10 ** (db / 20) * NOISE_RMS / np.sqrt(np.mean(np.abs(block) ** 2))


# ---- blankers -----------------------------------------------------------
SLEW_MS = 0.05      # raised cosine each side
ADVANCE_MS = 0.05   # blanked before a trigger
HANG_MS = 0.05      # blanked after
BACK_TAU = 0.050    # the background average
THRESH = 8.0        # 18 dB over the background
STEP = 4.0          # mx: the run's peak 12 dB over the 0.3 ms average before it
FAST_TAU = 0.0003
W_MAX_MS = 3.0      # mx: a run longer than this is a signal


def ms(v):
    return max(1, int(round(v * FS / 1000)))


def gate_from(blank):
    """1 = pass, 0 = blanked: the trigger samples widened by the advance
    and the hang, then raised-cosine slews outside that."""
    if not blank.any():
        return np.ones(len(blank))
    adv, hang, slew = ms(ADVANCE_MS), ms(HANG_MS), ms(SLEW_MS)
    zero = blank.copy()
    for k in range(1, adv + 1):
        zero[:-k] |= blank[k:]
    for k in range(1, hang + 1):
        zero[k:] |= blank[:-k]
    d = ndimage.distance_transform_edt(~zero)
    return np.where(d > slew, 1.0, 0.5 - 0.5 * np.cos(np.pi * d / (slew + 1)))


def start_level(mag):
    """Where both averages start: the mean magnitude of the noise, taken as
    the median of the first 50 ms (a Rayleigh magnitude's mean is 1.13
    times its median), so a signal or impulses there don't set it."""
    return np.median(mag[: FS // 20]) * 1.13


def anb(x, thresh=THRESH):
    """WDSP's ANB: every sample feeds the average, every sample over the
    threshold triggers."""
    mag = np.abs(x)
    b = np.exp(-1 / (FS * BACK_TAU))
    avg = signal.lfilter([1 - b], [1, -b], mag, zi=[b * start_level(mag)])[0]
    return gate_from(mag > thresh * avg)


def mx(x, thresh=THRESH, step=STEP, w_max_ms=W_MAX_MS):
    """The proposed design. A run is consecutive samples over thresh * bg.
    It is blanked if it ends within w_max_ms (in the radio: decided within
    the delay line's lookahead) and its peak is over step * the fast
    average just before it began. Undecided and blanked samples don't feed
    either average; a run judged a signal feeds both, late."""
    mag = np.abs(x)
    n = len(mag)
    w_max = ms(w_max_ms)
    b = np.exp(-1 / (FS * BACK_TAU))
    f = np.exp(-1 / (FS * FAST_TAU))
    bg = fast = start_level(mag)
    blank = np.zeros(n, bool)
    start, ref, peak, in_signal = -1, 0.0, 0.0, False

    def feed(lo, hi):
        nonlocal bg, fast
        for k in range(lo, hi):
            bg = b * bg + (1 - b) * mag[k]
            fast = f * fast + (1 - f) * mag[k]

    for i in range(n):
        m = mag[i]
        over = m > thresh * bg
        if in_signal:
            if not over:
                in_signal = False
            feed(i, i + 1)
            continue
        if over:
            if start < 0:
                start, ref, peak = i, fast, m
            peak = max(peak, m)
            if i - start + 1 > w_max:      # too long: a signal
                in_signal = True
                feed(start, i + 1)
                start = -1
            continue
        if start >= 0:                     # a run just ended in time
            if peak > step * ref:
                blank[start:i] = True
            else:
                feed(start, i)
            start = -1
        feed(i, i + 1)
    return gate_from(blank)


WB_FFT = 64          # wb: 0.67 ms frames, 1.5 kHz bins
WB_HOP = 16          # a frame every 0.17 ms
WB_BANDS = 8         # across +-WB_EDGE_HZ, 3.4 kHz each
WB_EDGE_HZ = 13600.0
WB_K = 6             # how many bands must stand over
WB_ON_DB = 10.0      # to start
WB_CONT_DB = 4.0     # to go on
WB_MAX_MS = 10.0     # the longest it blanks


def wide_frames(x, k=WB_K, on_db=WB_ON_DB, cont_db=WB_CONT_DB, w_max_ms=WB_MAX_MS):
    """wb's detector: per sample, whether it lies in a blanked frame."""
    n = len(x)
    nfr = (n - WB_FFT) // WB_HOP + 1
    idx = np.arange(WB_FFT)[None, :] + WB_HOP * np.arange(nfr)[:, None]
    win = signal.windows.blackmanharris(WB_FFT)
    P = np.abs(np.fft.fftshift(np.fft.fft(x[idx] * win, axis=1), axes=1)) ** 2
    f = np.fft.fftshift(np.fft.fftfreq(WB_FFT, 1 / FS))
    edges = np.linspace(-WB_EDGE_HZ, WB_EDGE_HZ, WB_BANDS + 1)
    Pb = P @ np.array([(f >= edges[b]) & (f < edges[b + 1]) for b in range(WB_BANDS)], float).T
    a = np.exp(-WB_HOP / (FS * BACK_TAU))
    # start at each band's median power over the first 50 ms (a chi-squared
    # power's mean is about 1.44 times its median)
    bg = np.median(Pb[: int(0.05 * FS / WB_HOP)], axis=0) * 1.44
    on, cont = 10 ** (on_db / 10), 10 ** (cont_db / 10)
    w_max = int(w_max_ms / 1000 * FS / WB_HOP)
    flag = np.zeros(nfr, bool)
    state, start = 0, 0      # 0 quiet, 1 blanking, 2 wideband too long: not blanked
    for i in range(nfr):
        r = np.sort(Pb[i] / bg)[-k]     # the k-th highest band's rise
        if state == 1:
            if r > cont and i - start < w_max:
                flag[i] = True
                continue
            state = 2 if r > cont else 0
        if state == 2:
            if r <= cont:
                state = 0
            bg = a * bg + (1 - a) * Pb[i]
            continue
        if r > on:
            state, start = 1, i
            flag[i] = True
            continue
        bg = a * bg + (1 - a) * Pb[i]
    out = np.zeros(n, bool)
    for i in np.where(flag)[0]:        # each frame blanks its middle hop
        s0 = i * WB_HOP + WB_FFT // 2 - WB_HOP // 2
        out[s0:s0 + WB_HOP] = True
    return out


def wb(x, **kw):
    return gate_from(wide_frames(x, **kw))


def template_bank(b, a, steps=16, length=128):
    """The front end's response to an impulse at each 1/steps of a sample,
    each with the index of its peak: what the subtracting blanker fits."""
    bank = []
    for j in range(steps):
        h = signal.lfilter(AA, 1.0, signal.lfilter(b, a, np.r_[bl_impulse(j / steps), np.zeros(length)]))
        h = h[:length + 32]
        bank.append((h, int(np.argmax(np.abs(h)))))
    return bank


BANK_TRUE = template_bank(XB, XA)
# a template that is a little wrong: as if the filter were measured 1%
# narrow, with 2.5 dB of ripple instead of 3
BANK_OFF = template_bank(*signal.cheby1(4, 2.5, 13070, fs=FS))


def sub(x, bank=BANK_TRUE, thresh=THRESH, step=STEP, w_max_ms=W_MAX_MS, most=16):
    """Subtraction (SM5BSZ's "smart" blanker in Linrad, in outline): find
    impulses as mx does; then in each run, fit the front end's impulse
    response - complex amplitude, fraction of a sample - at the highest
    peak and subtract it, and again, up to most times, while a peak stands
    thresh over the local level (the median around it). Nothing is zeroed,
    so signals keep every sample."""
    y = x.copy()
    hit = mx(y, thresh, step, w_max_ms) < 1
    if not hit.any():
        return y
    lab, _ = ndimage.label(hit)
    span = ms(2.0)
    for r in ndimage.find_objects(lab):
        lo, hi = r[0].start, r[0].stop
        around = np.abs(x[max(0, lo - span):hi + span])
        level = np.median(around) * 1.13          # Rayleigh: median to mean
        for _ in range(most):
            p = lo + int(np.argmax(np.abs(y[lo:hi])))
            if np.abs(y[p]) < thresh * level:
                break
            best = None
            for h, pk in bank:
                for shift in (-1, 0, 1):
                    s0 = p + shift - pk
                    if s0 < 0 or s0 + len(h) > len(y):
                        continue
                    seg = y[s0:s0 + len(h)]
                    a = np.vdot(h, seg) / np.vdot(h, h)
                    e = np.sum(np.abs(seg - a * h) ** 2)
                    if best is None or e < best[0]:
                        best = (e, s0, a, h)
            if not best:
                break
            _, s0, a, h = best
            y[s0:s0 + len(h)] -= a * h
    return y


BLANKERS = {"none": lambda x: x, "anb": lambda x: x * anb(x), "mx": lambda x: x * mx(x),
            "sub": sub, "sub~": lambda x: sub(x, BANK_OFF),
            "sub+mx": lambda x: (lambda y: y * mx(y))(sub(x)), "wb": lambda x: x * wb(x)}


def apply(bl, x, kw):
    """A blanker's output and the fraction of samples it zeroed (none for
    sub and sub~, which subtract)."""
    if bl in BLANKERS:
        y = BLANKERS[bl](x)
    else:
        y = x * mx(x, **kw[bl])
    # the share of samples zeroed, after the first 50 ms (the averages
    # start from the noise's level, and a signal present from the first
    # sample can be blanked while they rise)
    a, b = np.abs(x[FS // 20:]), np.abs(y[FS // 20:])
    gated = 1 - np.mean(np.minimum(1.0, b[a > 0] / a[a > 0]))
    return y, (gated if bl not in ("sub", "sub~") else 0.0)

# ---- measurements ---------------------------------------------------------
CW300 = signal.firwin(2047, 150, fs=FS) * np.exp(2j * np.pi * 700 * (np.arange(2047) - 1023) / FS)


def cw300(y):
    return signal.oaconvolve(y, CW300)[: len(y)]


def residual(z, want_hz=700):
    """Power with the wanted carrier taken out, after the first 0.25 s."""
    z = z[FS // 4:]
    c = np.exp(2j * np.pi * want_hz * np.arange(len(z)) / FS)
    a = np.vdot(c, z) / len(z)
    return np.mean(np.abs(z - a * c) ** 2)


def db(p, q):
    return 10 * np.log10(p / q) if p > 0 else -np.inf


def impulse_shape():
    print("§A  An impulse through the front end and the filters after it")
    x = np.r_[np.zeros(100), 1.0, np.zeros(19899)]
    stages = {"crystal": crystal(x), "+ anti-alias": front_end(x),
              "+ stage 1 (3 kHz)": stage1(front_end(x)),
              "+ 300 Hz CW filter": cw300(stage1(front_end(x)))}
    print("    %-20s %7s %7s %7s %7s   ms within N dB of the peak" %
          ("", "-6 dB", "-20 dB", "-40 dB", "-60 dB"))
    for name, y in stages.items():
        e = 20 * np.log10(np.abs(y) / np.abs(y).max() + 1e-30)
        row = []
        for lvl in (-6, -20, -40, -60):
            idx = np.where(e >= lvl)[0]
            row.append((idx.max() - idx.min() + 1) / FS * 1000)
        print("    %-20s %7.3f %7.3f %7.3f %7.3f" % ((name,) + tuple(row)))
    e = np.abs(front_end(x))
    r = np.argmax(e > 0.9 * e.max()) - np.argmax(e > 0.1 * e.max())
    print("    the front end's envelope rises 10%% to 90%% in %d samples (%.0f us)\n" %
          (r, r / FS * 1e6))


class Bench:
    def __init__(self):
        self.n = 2 * FS
        self.noise = noise(self.n)
        self.want = tone(self.n, 700, 0)
        self.set_reference(0)

    def set_reference(self, extra):
        """The floor every result is measured against: noise, the wanted
        carrier and extra, no impulses, no blanker."""
        y = stage1(front_end(self.noise + self.want + extra))
        self.n3, self.n300 = residual(y), residual(cw300(y))
        self.agc0 = agc_gain_db(y)

    def impulses(self, name, extra, blankers=("none", "anb", "mx", "sub", "sub~", "sub+mx"), agc=True, kw=None):
        """Per blanker: % blanked, the floor with the carrier out over the
        reference in 3 kHz and in 300 Hz, and the AGC's gain over it."""
        x = front_end(self.noise + self.want + extra)
        cols = []
        for bl in blankers:
            y, gated = apply(bl, x, kw)
            y = stage1(y)
            c = "%5.1f%% %+5.1f %+5.1f" % (100 * gated, db(residual(y), self.n3),
                                         db(residual(cw300(y)), self.n300))
            if agc:
                c += " %+5.1f" % (agc_gain_db(y) - self.agc0)
            cols.append(c)
        print("    %-32s %s" % (name, " | ".join(cols)))

    def damage(self, name, extra, blankers=("anb", "mx", "sub"), want=True, kw=None):
        """No impulses: what the blanker changed, through stage 1 and the
        300 Hz filter, over the noise there (dB; "-" for nothing)."""
        x = front_end(self.noise + (self.want if want else 0) + extra)
        cols = []
        for bl in blankers:
            y, gated = apply(bl, x, kw)
            d = stage1(x - y)[FS // 20:]
            p3, p300 = np.mean(np.abs(d) ** 2), np.mean(np.abs(cw300(d)) ** 2)
            f = lambda p, q: "     -" if p < 1e-6 * q else "%+6.1f" % db(p, q)
            cols.append("%6.2f%% %s %s" % (100 * gated, f(p3, self.n3), f(p300, self.n300)))
        print("    %-32s %s" % (name, " | ".join(cols)))


def header(names, width):
    print("    %-32s %s" % ("", " | ".join("%-*s" % (width, b) for b in names)))


def main():
    impulse_shape()
    B = Bench()
    n = B.n
    t120 = np.arange(0, 2, 1 / 120)
    print("§B  Impulses on a quiet band. Per blanker: % blanked, the floor (the 0 dB carrier at\n"
          "    700 Hz taken out) over noise alone in stage 1's 3 kHz and in the 300 Hz CW filter,\n"
          "    and the AGC's gain over noise alone, in dB. sub~ fits a slightly wrong template;\n"
          "    sub+mx is sub, then mx on what is left.")
    header(("none", "anb", "mx", "sub", "sub~", "sub+mx"), 25)
    for lvl in (20, 30, 40, 50, 60):
        B.impulses("120 a s, single, %d dB" % lvl, spikes(n, t120, lvl))
    for lvl in (40, 60):
        B.impulses("120 a s, 5 in 1 ms, %d dB" % lvl, spikes(n, t120, lvl, burst=5))
        B.impulses("120 a s, 10 in 2 ms, %d dB" % lvl, spikes(n, t120, lvl, burst=10, burst_ms=2))
    for rate in (30, 250, 1000, 4000):
        B.impulses("%d a s at random, 40 dB" % rate, spikes(n, np.sort(RNG.uniform(0, 2, 2 * rate)), 40))

    print("\n§C  Strong signals, no impulses. Per blanker: % blanked, and what it changed, through\n"
          "    stage 1 and the 300 Hz filter, over the noise there (dB; - for nothing).")
    header(("anb", "mx", "sub"), 21)
    for edge in (5.0, 1.0, 0.2):
        for lvl in (40, 60):
            B.damage("CW at +5 kHz, %.1f ms edges, %d dB" % (edge, lvl), keying(n, edge) * tone(n, 5000, lvl))
    for lvl in (40, 60):
        B.damage("CW at 1.5 kHz, 1 ms edges, %d dB" % lvl, keying(n, 1.0) * tone(n, 1500, lvl))
    for lvl in (30, 50):
        B.damage("the wanted CW, 5 ms edges, %d dB" % lvl, keying(n, 5.0) * tone(n, 700, lvl), want=False)
    for lvl in (40, 60):
        B.damage("voice at -8 kHz, %d dB" % lvl, voice(n, -8000, lvl))
        B.damage("voice at 1.5 kHz, %d dB" % lvl, voice(n, 1500, lvl))

    print("\n§D  A strong keyed CW signal and impulses together: as §B, over the same with no\n"
          "    impulses and no blanker.")
    header(("none", "anb", "mx", "sub", "sub~", "sub+mx"), 19)
    parts = []
    for sig_hz in (5000, 1500):
        k = keying(n, 5.0) * tone(n, sig_hz, 40)
        B.set_reference(k)
        for lvl in (40, 60):
            imp = spikes(n, t120, lvl)
            B.impulses("CW at %+.1f kHz 40 dB, imp. %d dB" % (sig_hz / 1000, lvl), k + imp, agc=False)
        parts.append((sig_hz, k, imp))
    B.set_reference(0)
    print("    What is left in the 300 Hz filter after mx, impulses at 60 dB, over the noise:")
    for sig_hz, k, imp in parts:
        kf, impf = front_end(k), front_end(imp)
        g = mx(front_end(B.noise + B.want) + kf + impf)
        p = lambda z: np.mean(np.abs(cw300(stage1(z)))[FS // 4:] ** 2)
        print("      CW at %+.1f kHz: the CW's gating products %+.1f dB, the impulses left %+.1f dB" %
              (sig_hz / 1000, db(p(kf * (g - 1)), B.n300), db(p(impf * g), B.n300)))

    print("\n§E  The parts of mx, on the cases that separate them (as §B, then as §C).")
    variants = {"no step test": dict(step=0.0), "W 0.3 ms": dict(w_max_ms=0.3),
                "W 1 ms": dict(w_max_ms=1.0), "W 10 ms": dict(w_max_ms=10.0)}
    header(variants, 19)
    for lvl in (40, 60):
        B.impulses("120 a s, 10 in 2 ms, %d dB" % lvl, spikes(n, t120, lvl, burst=10, burst_ms=2),
                   blankers=tuple(variants), agc=False, kw=variants)
    B.damage("CW at 1.5 kHz, 0.2 ms edges, 60 dB", keying(n, 0.2) * tone(n, 1500, 60),
             blankers=tuple(variants), kw=variants)
    B.damage("voice at 1.5 kHz, 60 dB", voice(n, 1500, 60), blankers=tuple(variants), kw=variants)

    print("\n§F  mx's threshold: 120 a s single impulses at 40 dB (as §B), then voice at 1.5 kHz,\n"
          "    60 dB (as §C).")
    for th in (4.0, 6.0, 8.0, 12.0, 16.0):
        kw = {"t": dict(thresh=th)}
        label = "threshold %4.1f (%4.1f dB)" % (th, 20 * np.log10(th))
        B.impulses(label, spikes(n, t120, 40), blankers=("t",), agc=False, kw=kw)
        B.damage(label, voice(n, 1500, 60), blankers=("t",), kw=kw)

    print("\n§G  The wideband test (wb), against mx. Static crashes (the model in crash()), then\n"
          "    impulses (as §B), strong signals (as §C) and a strong signal with impulses (as §D).")
    print("  Static crashes, 4 ms, every 0.3 s: blanked, how much of each crash came out of the\n"
          "  3 kHz at the dial (the 12 ms around it), and the floor over noise alone (3 kHz, 300 Hz).")
    times = np.arange(0.1, 2, 0.3)
    lp3 = signal.firwin(511, 3000, fs=FS)
    near = lambda z: np.abs(signal.lfilter(lp3, 1.0, z)[255:]) ** 2
    for lvl in (15, 20, 25):
        x = front_end(B.noise + B.want + crash(n, times, lvl))
        p0 = near(x)
        win = [slice(int(t * FS) - ms(2), int(t * FS) + ms(10)) for t in times]
        e0 = sum(p0[w].sum() for w in win)
        e_noise = np.median(near(front_end(B.noise))) * ms(12) * len(times)
        row = "    %2d dB blocks (%.0f dB in 3 kHz):" % (lvl, db(e0, e_noise))
        for bl in ("anb", "mx", "wb"):
            y, gated = apply(bl, x, None)
            e1 = sum(near(y)[w].sum() for w in win)
            row += "  %s %4.2f%% %4.1f dB out, %+5.1f %+5.1f |" % (
                bl, 100 * gated, db(e0, e1), db(residual(stage1(y)), B.n3),
                db(residual(cw300(stage1(y))), B.n300))
        print(row.rstrip(" |"))
    cols = ("none", "mx", "wb")
    header(cols, 25)
    for lvl in (20, 40, 60):
        B.impulses("120 a s, single, %d dB" % lvl, spikes(n, t120, lvl), blankers=cols)
    B.impulses("120 a s, 10 in 2 ms, 60 dB", spikes(n, t120, 60, burst=10, burst_ms=2), blankers=cols)
    B.impulses("1000 a s at random, 40 dB", spikes(n, np.sort(RNG.uniform(0, 2, 2000)), 40), blankers=cols)
    header(("mx", "wb"), 21)
    for edge in (5.0, 1.0, 0.2):
        for hz, lvl in ((5000, 60), (1500, 70), (9000, 70)):
            B.damage("CW at %+.1f kHz, %.1f ms edges, %d dB" % (hz / 1000, edge, lvl),
                     keying(n, edge) * tone(n, hz, lvl), blankers=("mx", "wb"))
    B.damage("the wanted CW, 5 ms edges, 50 dB", keying(n, 5.0) * tone(n, 700, 50), want=False,
             blankers=("mx", "wb"))
    for hz, lvl in ((1500, 60), (-8000, 70)):
        B.damage("voice at %+.1f kHz, %d dB" % (hz / 1000, lvl), voice(n, hz, lvl), blankers=("mx", "wb"))
    k2 = keying(n, 0.2)
    B.damage("two CW at -9 and +9 kHz, 0.2 ms, 60 dB", k2 * tone(n, -9000, 60) + k2 * tone(n, 9000, 60),
             blankers=("mx", "wb"))
    header(cols, 19)
    for hz in (5000, 1500):
        k = keying(n, 5.0) * tone(n, hz, 40)
        B.set_reference(k)
        B.impulses("CW at %+.1f kHz 40 dB, imp. 60 dB" % (hz / 1000), k + spikes(n, t120, 60),
                   blankers=cols, agc=False)
    B.set_reference(0)
    return 0


def from_wav(paths, plot=None):
    from scipy.io import wavfile
    lp3 = signal.firwin(511, 3000, fs=FS)
    shown = []
    heads = ("anb", "mx", "wb")
    print("%-40s%-8s" % ("", "") + "".join("%-30s" % h for h in heads))
    print("%-40s%-8s" % ("capture", "before") + "%-30s" % "blanked runs/s  -dB  loud" * len(heads))
    for path in paths:
        rate, data = wavfile.read(path)
        if rate != FS:
            print("%s: %d Hz, not %d - skipped" % (path, rate, FS))
            continue
        rf = (data[:, 0] if data.ndim > 1 else data).astype(float) / 2 ** 31
        lo = np.exp(-0.5j * np.pi * np.arange(len(rf)))      # fs/4
        x = signal.lfilter(AA, 1.0, rf * lo)[FS // 50:]
        p0 = np.abs(signal.lfilter(lp3, 1.0, x)) ** 2
        ms1 = np.ones(ms(1.0))
        loud0 = np.convolve(p0, ms1, "same")
        c = int(np.argmax(loud0))
        med = np.median(loud0)
        near_c = slice(max(0, c - ms(25)), c + ms(25))
        cols = ["%5.1f   " % db(loud0[c], med)]
        gates = []
        for gate in (anb, mx, wb):
            g = gate(x)
            gates.append(g)
            runs = ndimage.label(g < 1)[1] / (len(x) / FS)
            p1 = np.abs(signal.lfilter(lp3, 1.0, x * g)) ** 2
            loud1 = np.convolve(p1, ms1, "same")[near_c].max()
            cols.append("%6.2f%% %7.0f %5.1f %5.1f    " % (100 * (1 - g).mean(), runs,
                                                       db(p0.mean(), p1.mean()), db(loud1, med)))
        print("%-40s" % os.path.basename(path)[-40:] + "".join(cols))
        # the loudest point near the dial, the lowpass's 255-sample delay undone
        c0 = int(np.argmax(np.convolve(p0, np.ones(96), "same"))) - 255
        shown.append((os.path.basename(path), x, c0, gates))
    if plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, axs = plt.subplots(len(shown), 1, figsize=(11, 2.6 * len(shown)), squeeze=False)
        for ax, (name, x, c0, gates) in zip(axs[:, 0], shown):
            lo, hi = max(0, c0 - ms(10)), min(len(x), c0 + ms(6))
            mag = np.abs(x)
            noise_mean = np.median(mag) * 1.13
            t = (np.arange(lo, hi) - c0) / FS * 1000
            ax.plot(t, 20 * np.log10(mag[lo:hi] / noise_mean + 1e-12), lw=0.6, color="k")
            ax.axhline(20 * np.log10(THRESH), color="r", lw=0.8)
            for k, (label, g) in enumerate(zip(("anb", "mx", "wb"), gates)):
                hit = np.where(g[lo:hi] < 1)[0]
                ax.plot((hit + lo - c0) / FS * 1000, np.full(len(hit), -14 - 5 * k), "|", ms=7, label=label)
            ax.set_xlim(-10, 6)
            ax.set_ylim(-30, 35)
            ax.set_ylabel("dB over noise")
            ax.set_title(name + ": |x|; red, mx's threshold on a quiet band; ticks, what each blanker zeroed",
                         fontsize=9)
            ax.legend(loc="upper right", fontsize=7, ncol=3)
        axs[-1, 0].set_xlabel("ms from the loudest point near the dial")
        fig.tight_layout()
        fig.savefig(plot, dpi=90)
        print("plotted", plot)
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--wav":
        args = sys.argv[2:]
        out = None
        if len(args) > 2 and args[0] == "--plot":
            out, args = args[1], args[2:]
        sys.exit(from_wav(args, out))
    sys.exit(main())
