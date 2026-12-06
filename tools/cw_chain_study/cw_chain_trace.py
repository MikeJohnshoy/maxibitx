#!/usr/bin/env python3
"""
cw_chain_trace.py - traces maxibitx's CW, stage by stage, from the keying
envelope to the samples handed to the codec for the PA, and measures what
each stage adds to the keyed signal's spectrum: the bench behind §9 of
docs/dsp_design_notes/tx_cw_keying_spectrum.md.

A model in Python of what the C does, line for line:

  envelope  cw.c's table (DL1YCF's 9 ms ramp) and its walk, a table step
            a sample toward the key; 40 WPM dots
  tone      vfo.c's oscillator - 16-bit phase, a quarter-wave table of
            16385 Q30 entries and its quadrant lookup - as it is now, or as
            it was before 6 December 2026 (the quarter wave spread over
            16385 steps and mirrored one count off), or an ideal sine of
            the same frequency (698.73 Hz)
  float     sound.c's (float) cast of cw_get_sample()
  pipeline  tx_pipeline.c: overlap-save, N = 2048, L = 1024; fft_filter.c's
            300-3000 Hz Kaiser (beta 5, 1025 taps) bandpass, one-sided as
            filter_tune() builds it (tx_pipeline.c now), or two-sided as
            filter_tune_real() builds it followed by the sideband zero
            (tx_pipeline.c before 6 December 2026); the 467-bin rotation to
            the 22589.4 Hz IF; the sign flip on odd blocks; the real part
            x2; and limit_and_emit()'s look-ahead limiter. Single precision
            (scipy.fft on complex64, as fftwf) or double.

Each variant's spectrum is measured as test-cw-shape measures it: 2^18
samples after 1 s of keying, a 7-term Blackman-Harris window, normalised
to the carrier, and the strongest level at or beyond each offset, either
side, out to 3 kHz. Audio-stage signals are made analytic first (their
negative frequencies dropped from the whole record's FFT), as the
pipeline's bandpass drops them.

    python3 tools/cw_chain_study/cw_chain_trace.py              # the table, about 1 min
    python3 tools/cw_chain_study/cw_chain_trace.py --plot trace.png
    python3 tools/cw_chain_study/cw_chain_trace.py --check cw_bench.csv
    python3 tools/cw_chain_study/cw_chain_trace.py --hardware

--check compares the model, as built, with the C bench's spectrum
(`./test-cw-shape --csv cw_bench.csv`), to show the model is the code.

--hardware takes the design's signal (complex, at baseband) through
models of what follows the codec, one at a time - guides to sizes, not
measurements of the sBitx:

  crystal   nb_bench.py's fit to the sBitx's measured 40 MHz filter (a
            4th-order Chebyshev lowpass, 3 dB ripple, 13.2 kHz, on I and Q),
            the carrier on its centre and 1.1 kHz off it
  DAC noise white noise at a given carrier-to-noise density, dBc/Hz
  PA        AM-AM compression (a Rapp model, smoothness 2) set to compress
            key-down by 0.5, 1 or 2 dB; and a gain shortfall at low drive
            (a class AB stage biased too light: gain falling to half at 3%
            of key-down amplitude)
  supply    key-down output sagging 1% or 3% with a 10 ms time constant,
            recovering in the spaces

Needs numpy and scipy; --plot needs matplotlib.
"""
import argparse
import sys

import numpy as np
from scipy import fft as sfft

FS = 96000
WPM = 40
SETTLE = FS                       # keyed this long before the spectrum
N_SPEC = 1 << 18                  # test-cw-shape's N_FFT
L, M = 1024, 1025                 # tx_pipeline.h
N = L + M - 1
KAISER_BETA = 5.0
SHIFT_BINS = 467                  # 21890.6 Hz: the tone lands on the 22589.4 Hz IF
LOOKAHEAD = 192                   # TX_ALC_LOOKAHEAD_SAMPLES
RELEASE_S = 0.25                  # TX_ALC_RELEASE_S
PITCH_INC = (700 * 65536) // FS   # vfo_start(): 477, 698.73 Hz
PITCH_HZ = PITCH_INC * FS / 65536
LIMITS = ((90, -20), (150, -40), (338, -60), (600, -80), (900, -100), (1200, -120))
CHECK_HZ = 3000

DL1YCF = (-0.12182865361171612, -0.018557469249199286, -0.0009378783245428506,
          0.0008567571519403228, 0.00018706912431472442)


# ---- cw.c ----

def envelope_table():
    y = np.arange(865) / 864.0
    v = y.copy()
    for k, a in enumerate(DL1YCF, 1):
        v += a * np.sin(2 * np.pi * k * y)
    v[0], v[-1] = 0.0, 1.0
    return v


def envelope(n):
    """cw.c's walk for a held dot paddle: dots and spaces of 1.2/WPM s."""
    table = envelope_table()
    dot = int(round(1.2 / WPM * FS))
    key = (np.arange(n) // dot) % 2 == 0
    env = np.empty(n)
    pos, top = 0, len(table) - 1
    for i, k in enumerate(key):
        pos = min(pos + 1, top) if k else max(pos - 1, 0)
        env[i] = table[pos]
    return env


# ---- vfo.c ----

def vfo_table(old):
    if old:         # before 6 December 2026: sin((pi/2) i / 16385), truncated
        return np.trunc(np.sin((np.pi / 2) * np.arange(16385) / 16385) * 2.0 ** 30)
    # now: a quarter wave over 16384 steps, rounded
    return np.round(np.sin((np.pi / 2) * np.arange(16385) / 16384) * 2.0 ** 30)


def vfo_sine(n, mode):
    """vfo_read()'s output in [-1, 1]: mode 'vfo' (vfo.c now), 'old' (as it
    was before 6 December 2026) or 'ideal'."""
    if mode == "ideal":
        return np.sin(2 * np.pi * PITCH_HZ * np.arange(n) / FS)
    tab = vfo_table(mode == "old")
    ph = (np.arange(n) * PITCH_INC) & 0xFFFF
    out = np.empty(n)
    mirror = 32767 if mode == "old" else 32768       # vfo_lookup() mirrors about 32768 and 65536
    q1, q2 = ph < 16384, (ph >= 16384) & (ph < 32768)
    q3, q4 = (ph >= 32768) & (ph < 49152), ph >= 49152
    out[q1] = tab[ph[q1]]
    out[q2] = tab[mirror - ph[q2]]
    out[q3] = -tab[ph[q3] - 32768]
    out[q4] = -tab[mirror + 32768 - ph[q4]]
    return out / 2.0 ** 30


# ---- fft_filter.c and tx_pipeline.c ----

def kaiser(m, beta):
    def i0(z):
        t = z * z / 4
        s, term = 1 + t, t
        for k in range(2, 40):
            term *= t / (k * k)
            s += term
            if term < 1e-12 * s:
                break
        return s
    w = np.empty(m)
    pc = 2.0 / (m - 1)
    for n in range(m // 2):
        p = pc * n - 1
        w[n] = w[m - 1 - n] = i0(np.pi * beta * np.sqrt(1 - p * p)) / i0(np.pi * beta)
    w[(m - 1) // 2] = 1
    return w


def fir_coeff(dtype, one_sided=False):
    """filter_tune_real(300/fs, 3000/fs, 5): the response, windowed. With
    one_sided, filter_tune()'s: the positive band only, so the windowed
    filter selects the sideband itself."""
    lo, hi = 300 / FS, 3000 / FS
    s = np.where(np.arange(N) <= N // 2, np.arange(N), np.arange(N) - N) / N
    passband = (s >= lo) & (s <= hi)
    if not one_sided:
        passband |= (s >= -hi) & (s <= -lo)
    resp = np.where(passband, 1.0 / (N * N), 0.0).astype(complex)
    buf = np.fft.ifft(resp) * N                      # FFTW_BACKWARD, unnormalised
    buf = np.concatenate([buf[(np.arange(M) - M // 2) % N], np.zeros(N - M)])
    buf[:M] *= kaiser(M, KAISER_BETA)
    return np.fft.fft(buf).astype(dtype)


class Pipeline:
    def __init__(self, single=True, sideband_zero=True, rotate=True, limiter=True,
                 one_sided=False, drive=1.0):
        """one_sided: the sideband selected by the windowed filter, not by
        zeroing bins. drive: CW's input level as a fraction of the ceiling
        (tx_pipeline.c drives it at exactly 1)."""
        self.cdt = np.complex64 if single else np.complex128
        self.rdt = np.float32 if single else np.float64
        self.h = fir_coeff(self.cdt, one_sided)
        if one_sided:
            sideband_zero = False
        self.drive = drive
        self.hist = np.zeros(M - 1, self.cdt)
        self.zero, self.rotate, self.limit = sideband_zero, rotate, limiter
        self.block = 0
        self.gain = self.rdt(1.0)
        self.delay = np.zeros(LOOKAHEAD, self.rdt)
        self.dpos = 0
        self.min_gain = 1.0

    def process(self, x, ceiling=1.0):  # x real, or complex for 4a
        """One block of real audio in; the real IF (or, unrotated, the
        complex output) out."""
        t = np.concatenate([self.hist, x.astype(self.cdt) * self.cdt(ceiling * self.drive)])
        self.hist = t[N - (M - 1):].copy()
        f = sfft.fft(t) * self.h
        if self.zero:
            f[N // 2 + 1:] = 0
        if self.rotate:
            f = np.roll(f, SHIFT_BINS)
        out_c = (sfft.ifft(f) * N)[N - L:].astype(self.cdt)     # FFTW_BACKWARD scale
        b = self.block
        self.block += 1
        if not self.rotate:
            return out_c
        scale = -2.0 if (SHIFT_BINS % 2 and b % 2) else 2.0
        re = (scale * out_c.real).astype(self.rdt)
        if not self.limit:
            return re
        env = (2.0 * np.abs(out_c)).astype(self.rdt)
        attack, release = self.rdt(1.0 / LOOKAHEAD), self.rdt(1.0 / (RELEASE_S * FS))
        ceil = self.rdt(ceiling)
        out = np.empty(L, self.rdt)
        g = self.gain
        for i in range(L):
            target = ceil / env[i] if env[i] > ceil else self.rdt(1.0)
            if target < g:
                g = max(g - attack, target)
            else:
                g = min(g + release, target)
            self.min_gain = min(self.min_gain, float(g))
            out[i] = self.delay[self.dpos] * g
            self.delay[self.dpos] = re[i]
            self.dpos = (self.dpos + 1) % LOOKAHEAD
        self.gain = g
        return out


def run_pipeline(audio, ceiling=1.0, **kw):
    p = Pipeline(**kw)
    blocks = [p.process(audio[i:i + L], ceiling) for i in range(0, len(audio) - L + 1, L)]
    return np.concatenate(blocks), p


# ---- measurement, as test-cw-shape ----

def bh7(n):
    a = (0.27105140069342, 0.43329793923448, 0.21812299954311, 0.06592544638803,
         0.01081174209837, 0.00077658482522, 0.00001388721735)
    x = 2 * np.pi * np.arange(n) / (n - 1)
    return sum((-1) ** k * a[k] * np.cos(k * x) for k in range(7))


WIN = None


def spectrum(x, analytic):
    """(offset Hz from the carrier, dBc): the strongest line normalised to 0."""
    global WIN
    if WIN is None:
        WIN = bh7(N_SPEC)
    seg = x[SETTLE:SETTLE + N_SPEC]
    if analytic:                 # real audio: drop its negative frequencies
        F = np.fft.fft(seg.astype(np.float64))
        F[N_SPEC // 2:] = 0
        seg = np.fft.ifft(F) * 2
    X = np.abs(np.fft.fft(seg * WIN)) ** 2
    f = np.fft.fftfreq(N_SPEC, 1 / FS)
    c = int(np.argmax(X))
    off = f - f[c]
    db = 10 * np.log10(X / X[c] + 1e-300)
    keep = np.abs(off) <= CHECK_HZ
    o = np.argsort(off[keep])
    return off[keep][o], db[keep][o]


def worst(off, db, hz):
    m = np.abs(off) >= hz - 1e-6
    i = np.argmax(np.where(m, db, -1e9))
    return db[i], off[i]


# ---- the trace ----

def variants():
    """(label, signal maker) in the order the chain builds the signal."""
    n = SETTLE + N_SPEC + 2 * L
    env = envelope(n)

    def audio(tone):
        return env * vfo_sine(n, tone)

    def analytic_tone():         # a complex tone: no image at -698.73 Hz
        return env * np.exp(2j * np.pi * PITCH_HZ * np.arange(n) / FS)

    def chain(tone, single=True, limiter=True, f32_in=True):
        a = audio(tone)
        if f32_in:
            a = a.astype(np.float32)
        y, p = run_pipeline(a, single=single, limiter=limiter)
        return y, p

    yield "0 design: the ramp on a complex tone", (analytic_tone, False)
    yield "1 the ramp on an ideal sine (real audio)", (lambda: audio("ideal"), True)
    yield "2 + vfo.c's oscillator before the fix (audio)", (lambda: audio("old"), True)
    yield "3 + sound.c's float cast (audio)", (lambda: audio("old").astype(np.float32), True)
    yield "4a pipeline, complex tone, double, no limiter", (
        lambda: run_pipeline(analytic_tone(), single=False, limiter=False)[0], False)
    yield "4 pipeline, ideal sine, double, no limiter", (lambda: chain("ideal", False, False, False)[0], False)
    yield "5 pipeline, ideal sine, single, no limiter", (lambda: chain("ideal", True, False)[0], False)
    yield "6 pipeline, ideal sine, single, limiter", (lambda: chain("ideal", True, True)[0], False)
    yield "7 as built before the fix: old vfo.c", (lambda: chain("old", True, True)[0], False)
    yield "8 vfo.c corrected, the sideband zero still", (lambda: chain("vfo", True, True)[0], False)
    yield "9 ideal sine, single: one-sided filter, no zero", (
        lambda: run_pipeline(audio("ideal").astype(np.float32), limiter=False, one_sided=True)[0], False)
    yield "10 as 6, CW driven 0.1 dB under the ceiling", (
        lambda: run_pipeline(audio("ideal").astype(np.float32), drive=10 ** (-0.1 / 20))[0], False)
    yield "11 all three: table, one-sided, 0.1 dB under", (
        lambda: run_pipeline(audio("vfo").astype(np.float32), one_sided=True,
                             drive=10 ** (-0.1 / 20))[0], False)
    yield "12 as built now: vfo.c corrected, one-sided", (
        lambda: run_pipeline(audio("vfo").astype(np.float32), one_sided=True)[0], False)


# ---- after the codec: models, not the sBitx ----

def hardware():
    from scipy import signal as ss
    n = SETTLE + N_SPEC + 2 * L
    env = envelope(n)
    t = np.arange(n) / FS
    clean = env.astype(complex)                     # the design at baseband
    rows = [("design (complex, at baseband)", clean)]
    b, a = ss.cheby1(4, 3, 13200, fs=FS)
    rows.append(("crystal filter, carrier on its centre", ss.lfilter(b, a, clean)))
    shift = np.exp(2j * np.pi * 1100 * t)
    rows.append(("crystal filter, carrier 1.1 kHz off centre",
                 ss.lfilter(b, a, clean * shift) * np.conj(shift)))
    rng = np.random.default_rng(1)
    for cn in (-100, -110, -120):
        sigma = np.sqrt(10 ** (cn / 10) * FS / 2)   # dBc/Hz, of a unit carrier
        rows.append(("DAC noise %d dBc/Hz" % cn,
                     clean + sigma * (rng.standard_normal(n) + 1j * rng.standard_normal(n))))
    for comp_db in (0.5, 1.0, 2.0):
        # Rapp: y = x / (1 + (x/sat)^(2p))^(1/2p); pick sat for comp_db at x = 1
        p = 2.0
        target = 10 ** (-comp_db / 20)
        sat = 1.0 / ((1 / target) ** (2 * p) - 1) ** (1 / (2 * p))
        y = env / (1 + (env / sat) ** (2 * p)) ** (1 / (2 * p))
        rows.append(("PA compressing %.1f dB at key-down" % comp_db, y.astype(complex)))
    k = 0.03
    rows.append(("PA gain halved at 3% of key-down", (env * env / (env + k) * (1 + k)).astype(complex)))
    dot = int(round(1.2 / WPM * FS))
    for sag in (0.01, 0.03):
        on = (np.arange(n) // dot) % 2 == 0
        level, alpha = 0.0, 1 - np.exp(-1 / (0.010 * FS))
        droop = np.empty(n)
        for i in range(n):
            level += alpha * ((1.0 if on[i] else 0.0) - level)
            droop[i] = 1 - sag * level
        rows.append(("supply sagging %d%%, 10 ms" % round(sag * 100), (env * droop).astype(complex)))
    print("%-46s" % "after the codec (models)" + "".join("%9s" % (">%d" % hz) for hz, _ in LIMITS))
    for label, x in rows:
        off, db = spectrum(x, False)
        print("%-46s%s" % (label, "".join("%9.1f" % worst(off, db, hz)[0] for hz, _ in LIMITS)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--plot", help="draw the worst level at each offset, per stage, to this PNG")
    ap.add_argument("--check", help="compare the model as built with ./test-cw-shape --csv's spectrum")
    ap.add_argument("--hardware", action="store_true", help="models of what follows the codec instead")
    a = ap.parse_args()
    if a.hardware:
        hardware()
        return 0

    print("tone %.2f Hz (vfo.c's increment %d); carrier at the IF %.1f Hz" %
          (PITCH_HZ, PITCH_INC, SHIFT_BINS * FS / N + PITCH_HZ))
    g = np.abs(fir_coeff(np.complex128))
    k = int(round(PITCH_HZ / (FS / N)))
    print("the bandpass's gain at the tone's bins: %s" %
          ", ".join("%.5f" % (g[i] * N) for i in (k - 1, k, k + 1)))
    print()
    print("%-46s" % "stage" + "".join("%9s" % (">%d" % hz) for hz, _ in LIMITS) + "   limits")
    print("%-46s" % "" + "".join("%9d" % lim for _, lim in LIMITS))
    curves = {}
    for label, (make, analytic) in variants():
        x = make()
        off, db = spectrum(x, analytic)
        row = "".join("%9.1f" % worst(off, db, hz)[0] for hz, _ in LIMITS)
        print("%-46s%s" % (label, row))
        curves[label] = (off, db)
    print("\nwhere each stage's worst line beyond 600, 900 and 1200 Hz is:")
    for label, (off, db) in curves.items():
        print("  %-46s" % label + "".join("%7.1f at %+7.1f" % worst(off, db, hz) for hz in (600, 900, 1200)))

    # the limiter, as built: how far does it act on CW?
    a7, p7 = run_pipeline(envelope(SETTLE + N_SPEC + 2 * L).astype(np.float32) *
                          vfo_sine(SETTLE + N_SPEC + 2 * L, "vfo").astype(np.float32),
                          one_sided=True)
    print("\nthe limiter's deepest gain, as built at full power: %.6f (%.3f dB)" %
          (p7.min_gain, 20 * np.log10(p7.min_gain)))

    if a.check:
        d = np.loadtxt(a.check, delimiter=",", skiprows=1)
        off7, db7 = curves["12 as built now: vfo.c corrected, one-sided"]
        print("\nthe model as built against test-cw-shape's spectrum:")
        for hz, lim in LIMITS:
            wm, am = worst(off7, db7, hz)
            wc, ac = worst(d[:, 0], d[:, 1], hz)
            print("  >%4d Hz: model %7.1f dBc at %+7.1f, C %7.1f dBc at %+7.1f" % (hz, wm, am, wc, ac))

    if a.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(10, 5.5))
        edges = np.arange(0, CHECK_HZ + 25, 25.0)
        for label, (off, db) in curves.items():
            if label.split()[0] not in ("0", "7", "12", "11"):
                continue
            top = [db[(np.abs(off) >= lo) & (np.abs(off) < lo + 25)].max() for lo in edges[:-1]]
            ax.step(edges[:-1], np.maximum(top, -160), where="post", lw=1.2, label=label)
        xs, ys = [], []
        for i, (hz, lim) in enumerate(LIMITS):
            end = LIMITS[i + 1][0] if i + 1 < len(LIMITS) else CHECK_HZ
            xs += [hz, end]
            ys += [lim, lim]
        ax.plot(xs, ys, color="k", lw=1.6, label="CSI mask, then DL1YCF's limits")
        ax.set_xlim(0, CHECK_HZ)
        ax.set_ylim(-160, 5)
        ax.set_xlabel("offset from the carrier, either side, Hz")
        ax.set_ylabel("dBc, the strongest line in each 25 Hz")
        ax.set_title("maxibitx CW, 40 WPM dots, to the samples the codec gets: the design, "
                     "before and after the fixes", fontsize=10)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7, loc="upper right")
        fig.tight_layout()
        fig.savefig(a.plot, dpi=110)
        print("plot written to", a.plot)
    return 0


if __name__ == "__main__":
    sys.exit(main())
