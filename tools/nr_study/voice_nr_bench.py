#!/usr/bin/env python3
"""
voice_nr_bench.py - the bench behind
docs/dsp_design_notes/rx_voice_noise_reduction_study.md.

SSB voice through a model of maxibitx's receiver, then through each
candidate noise reduction, measured against the clean speech it started
from. The candidates are the noise reductions Thetis and piHPSDR offer:
WDSP's anr.c and emnr.c, ported here line for line from the copy Thetis
2.10.3.15 carries (Copyright Warren Pratt, NR0V, GPL v2 or later);
RNNoise (Xiph, BSD) and libspecbleach (L. Dato, LGPL), called as
libraries; GTCRN (Rong et al. 2024, MIT), a small neural model run with
onnxruntime; and, as the baseline any NR has to beat, narrower SSB
filters:

  none          stage 1 alone (the 0 to 3 kHz SSB filter), no NR
  nr1           WDSP's ANR: a 64-tap leaky NLMS line enhancer, delay 16,
                at 48 kHz, with WDSP's defaults (Thetis "NR1")
  nr2           WDSP's EMNR with Thetis's defaults (Thetis "NR2"): 4096-point
                frames at 48 kHz, 75% overlap, sqrt-Hamming windows; the
                "Gamma" gain (gain method 2, table-driven, needs --wdsp);
                Martin's optimal-smoothing minimum statistics (OSMS) for
                the noise; the artifact-elimination (AE) filter on
  nr2_mmse      gain method 0: MMSE amplitude with speech-presence
                uncertainty (Ephraim-Malah 1984 with q = 0.2)
  nr2_lsa       gain method 1: MMSE log-spectral amplitude (Ephraim-Malah 1985)
  nr2_trained   gain method 3: "trained", a binary mask from a table
                (zetaHat, needs --wdsp)
  nr2_npe_mmse  nr2 with the MMSE (speech-presence) noise estimator
                (Gerkmann-Hendriks)
  nr2_nstat     nr2 with the NSTAT noise estimator (Rangachari-Loizou)
  nr2_noae      nr2 with the AE filter off
  nr2_post2     nr2 with WDSP 1.27's post2 on: stored noise frames mixed
                back in, a 2.9 kHz taper
  nr2_21ms      nr2 in 1024-point frames (21 ms instead of 85 ms)
  nr3           RNNoise, 480-sample frames at 48 kHz, its input scaled once
                to a long-term rms of 1778 on its 16-bit scale (-25 dBFS), as
                a fixed gain (rnnr.c's default) or a slow level control would
  nr3_agc       RNNoise with rnnr.c's AGC option: each 10 ms frame levelled
                toward 75 dB (10 ms attack, 200 ms release)
  nr4           libspecbleach's adaptive denoiser as WDSP's sbnr.c runs it
                (Thetis "NR4"): 20 ms frames, 10 dB of reduction, no
                smoothing or whitening, a-posteriori SNR scaling, rescale
                2 dB, post-filter threshold -10 dB
  nr4_20db      the same with 20 dB of reduction, Thetis's maximum
  gtcrn         GTCRN trained on DNS3, streaming: 16 kHz, 512-point
                sqrt-Hann frames, hop 256 (32 ms window), its input
                scaled once to a long-term rms of 0.05
  ours          the CW study's spectral NR (minimum statistics, MMSE-LSA)
                with voice constants: 256-point frames at 8 kHz, alpha
                0.98, -20 dB floor
  bw2400        no NR, a narrower SSB filter after stage 1: 300-2700 Hz,
                a 165-tap remez design at 48 kHz (stage 1's transition,
                400 Hz, and its 3.4 ms span)
  bw2100        the same, 300-2400 Hz
  bw1800        the same, 300-2100 Hz

The receiver: the speech, band-limited 300-2700 Hz as a transmitter would,
is put into the upper sideband at 96 kHz, noise is added, and the sum goes
through stage 1 exactly as rx_audio.c builds it (the 327-tap remez
prototype modulated to 0..+3 kHz), the real part taken, then decimated to
48 kHz, WDSP's own processing rate. NR runs there, before any AGC, where
maxibitx would put it (rx_cw_noise_reduction_study.md §9).

SNR is the speech's active level over the noise in 2500 Hz.

For each SNR, the mean over the speech clips:

  STOI      short-time objective intelligibility (0..1, Taal et al. 2011)
            against the clean speech, the variant's delay removed
  dSNRseg   segmental SNR gained over none, dB: each 20 ms frame of
            speech split into the clean speech scaled to fit and the rest
  speech    speech level against none, dB (from that split)
  noise     level in the pauses against none, dB
  net       speech - noise: how much more the noise came down than the
            speech, dB; a constant gain cancels (the AGC follows anyway)
  LKR       log kurtosis ratio of the pauses' spectra against none:
            above 0, the residual noise is spikier, the measure of
            "musical noise" (Uemura et al. 2012)

  python3 tools/nr_study/voice_nr_bench.py --speech A.wav B.wav ... \\
      [--wdsp DIR] [--rnnoise LIB] [--specbleach LIB] [--gtcrn ONNX] \\
      [--noise IQ.wav] [--wav OUT] [--cw]
  python3 tools/nr_study/voice_nr_bench.py --offair IQ.wav ... [--lsb] --wav OUT

--speech: clean speech, any rate (the study used three LibriSpeech clips,
  CC BY 4.0, from github.com/librosa/data, audio/*.hq.ogg, converted with
  ffmpeg -i X.hq.ogg -ac 1 -ar 48000 X.wav).
--wdsp DIR: a WDSP source folder (Thetis: "Project Files/Source/wdsp"),
  for the gain tables (calculus, zetaHat.c) and post2's noise frames
  (FDnoiseIQ.c). Without it nr2 and nr2_trained are left out, the other
  nr2_* variants use the LSA gain (method 1) in place of method 2, and
  post2 uses Gaussian frames.
--rnnoise LIB: librnnoise's shared library (by default the one in the
  pyrnnoise package, if installed: pip install --no-deps pyrnnoise).
--specbleach LIB: libspecbleach's shared library (the VU3RDD fork WDSP
  uses, github.com/vu3rdd/libspecbleach, built with meson; needs FFTW3).
--gtcrn ONNX: GTCRN's streaming model, stream/onnx_models/gtcrn_simple.onnx
  in github.com/Xiaobin-Rong/gtcrn (pip install onnxruntime).
--noise IQ.wav: real band noise instead of white - an empty channel's
  I/Q, as tci_client.py --iq S --iq-wav FILE records it.
--offair IQ.wav: real SSB off the air (same recording); no clean
  reference, so it reports the floor and the peaks, and --wav writes
  what each variant sounds like.
--cw: also the CW bench of rx_cw_noise_reduction_study.md, with these
  candidates after stage 3.

Needs numpy, scipy and pystoi. Each library variant is left out, with
a note, if its library isn't given or found. At the end, the processor
time each library variant took, as a share of one core of the machine
the bench ran on.
"""
import argparse
import ctypes
import importlib.util
import os
import re
import sys
import time
import wave

import numpy as np
import scipy.signal as ss
import scipy.special as sp

FS = 96000            # the receiver
FS_NR = 48000         # WDSP's processing rate, and RNNoise's
DEC = FS // FS_NR
SNRS = (-3, 0, 3, 6, 10, 15, 20)
FRAME = 960           # 20 ms at FS_NR, for the measures
WAV_SNRS = (3, 10)
LEAD_S = 2            # noise alone before each clip, seconds

rng = np.random.default_rng(2026)


# ---- the receiver ------------------------------------------------------------------

def stage1():
    """rx_audio.c's stage 1: the remez lowpass modulated to 0..+3 kHz."""
    h = ss.remez(327, [0, 1500, 1900, 48000], [1, 0], weight=[1, 10], fs=FS)
    m = np.arange(327) - 163
    return h * np.exp(2j * np.pi * 1500 * m / FS)


H1 = stage1()


def receive(iq):
    """Complex baseband at FS through stage 1, real part, to FS_NR."""
    a = ss.lfilter(H1, 1, iq).real
    return ss.resample_poly(a, 1, DEC)


def usb(audio):
    """Real audio at FS as the upper sideband: its analytic signal."""
    return ss.hilbert(audio)


def tx_filter(x):
    sos = ss.butter(8, [300, 2700], btype="band", fs=FS, output="sos")
    return ss.sosfilt(sos, x)


def read_wav(path):
    with wave.open(path, "rb") as f:
        rate, ch, w, n = f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getnframes()
        raw = f.readframes(n)
    if w == 2:
        x = np.frombuffer(raw, "<i2") / 32768.0
    elif w == 4:
        x = np.frombuffer(raw, "<i4") / 2147483648.0
    elif w == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        x = ((b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8)
              | (b[:, 2].astype(np.int32) << 16)) << 8 >> 8) / 8388608.0
    else:
        x = (np.frombuffer(raw, np.uint8) - 128) / 128.0
    return rate, x.reshape(-1, ch)


def to_rate(x, rate, want):
    if rate == want:
        return x
    g = np.gcd(int(rate), int(want))
    return ss.resample_poly(x, want // g, rate // g)


def load_speech(path):
    rate, x = read_wav(path)
    return tx_filter(to_rate(x[:, 0], rate, FS))


def load_iq(path, lsb=False):
    rate, x = read_wav(path)
    if x.shape[1] < 2:
        sys.exit(f"{path}: needs two channels, I and Q")
    iq = x[:, 0] + 1j * x[:, 1]
    iq = to_rate(iq.real, rate, FS) + 1j * to_rate(iq.imag, rate, FS)
    return np.conj(iq) if lsb else iq


def p2500(audio):
    """Noise power in 2500 Hz, from its density across the passband."""
    f, p = ss.welch(audio, FS_NR, nperseg=4096)
    band = (f > 500) & (f < 2500)
    return np.mean(p[band]) * 2500


def frame_energy(x):
    n = len(x) // FRAME
    return np.mean(x[:n * FRAME].reshape(n, FRAME) ** 2, axis=1)


def active_level(clean):
    e = frame_energy(clean)
    top = np.percentile(e, 95)
    return np.mean(e[e > top * 10 ** (-30 / 10)])


# ---- WDSP's ANR (anr.c), Thetis "NR1" ------------------------------------------------------

def wdsp_anr(x, taps=64, delay=16, two_mu=1e-4, gamma=0.1, lidx=120.0, lidx_min=120.0,
             lidx_max=200.0, ngamma=0.001, den_mult=6.25e-10, lincr=1.0, ldecr=3.0):
    """Predicts each sample from the taps that end `delay` samples earlier
    and outputs the prediction; the leakage adapts sample by sample."""
    n = len(x)
    y = np.zeros(n)
    w = np.zeros(taps)
    hist = np.zeros(n + delay + taps)
    hist[delay + taps:] = x                       # hist[i + delay + taps] = x[i]
    for i in range(n):
        ref = hist[i + 1: i + taps + 1][::-1]     # x[i-delay-j], j = 0..taps-1
        yy = w @ ref
        sigma = ref @ ref
        inv_sigp = 1.0 / (sigma + 1e-10)
        d = x[i]
        error = d - yy
        y[i] = yy
        nel = abs(error * (1.0 - two_mu * sigma * inv_sigp))
        nev = abs(d - (1.0 - two_mu * ngamma) * yy - two_mu * error * sigma * inv_sigp)
        if nev < nel:
            lidx = min(lidx + lincr, lidx_max)
        else:
            lidx = max(lidx - ldecr, lidx_min)
        ngamma = gamma * lidx ** 4 * den_mult
        w = (1.0 - two_mu * ngamma) * w + (two_mu * error * inv_sigp) * ref
    return y


# ---- WDSP's EMNR (emnr.c), Thetis "NR2" -------------------------------------------------------

class WdspTables:
    """The data emnr.c reads: the "Gamma" gain tables (GG, GGS), the trained
    mask (zetaHat) and post2's noise frames (FDnoise)."""

    def __init__(self, folder):
        self.GG = self.GGS = self.zeta = self.fdnoise = None
        if not folder:
            return
        path = os.path.join(folder, "calculus")
        if os.path.exists(path):
            t = np.fromfile(path, "<f8")
            self.GG, self.GGS = t[:241 * 241], t[241 * 241:2 * 241 * 241]
        path = os.path.join(folder, "zetaHat.c")
        if os.path.exists(path):
            s = open(path).read()
            num = r"[-+]?\d+\.?\d*(?:[eE][-+]?\d+)?"

            def scalar(name):
                return float(re.search(name + r"\s*=\s*(" + num + ")", s).group(1))

            def array(name):
                body = s[s.index(name):]
                body = body[body.index("{") + 1: body.index("}")]
                return np.array(re.findall(num, body), float)
            self.zeta = dict(rows=int(scalar("CzetaRows")), cols=int(scalar("CzetaCols")),
                             gmin=scalar("CzetaGmin"), gmax=scalar("CzetaGmax"),
                             ximin=scalar("CzetaXimin"), ximax=scalar("CzetaXimax"),
                             hat=array("CzetaHat"), valid=array("CzetaValid").astype(int))
        path = os.path.join(folder, "FDnoiseIQ.c")
        if os.path.exists(path):
            s = open(path).read()
            frames = int(re.search(r"FDnoise_frames\s*=\s*(\d+)", s).group(1))
            body = s[s.index("FDnoise [") if "FDnoise [" in s else s.index("FDnoise["):]
            body = body[body.index("{") + 1: body.index("}")]
            v = np.array(re.findall(r"[-+]?\d+\.?\d*(?:[eE][-+]?\d+)?", body), float)
            self.fdnoise = v.reshape(frames, -1)


def get_key(table, gamma, xi):
    """emnr.c getKey(): bilinear lookup in a 241 x 241 table on 0.25 dB
    steps from 0.001 to 1000, xi along the rows."""
    dmin = 1e-3

    def axis(v):
        t = np.where(v <= dmin, 0.0, np.where(v >= 1000.0, 60.0,
                                              10 * np.log10(np.maximum(v, dmin) / dmin)))
        n1 = np.where(v <= dmin, 0, np.where(v >= 1000.0, 240, (4 * t).astype(int)))
        n2 = np.where((v <= dmin) | (v >= 1000.0), n1, n1 + 1)
        return t, n1, np.minimum(n2, 240)
    tg, g1, g2 = axis(gamma)
    tx, x1, x2 = axis(xi)
    dg = (tg - 0.25 * g1) / 0.25
    dx = (tx - 0.25 * x1) / 0.25
    return ((1 - dg) * (1 - dx) * table[241 * x1 + g1] + (1 - dg) * dx * table[241 * x2 + g1]
            + dg * (1 - dx) * table[241 * x1 + g2] + dg * dx * table[241 * x2 + g2])


class EMNR:
    """emnr.c, one frame at a time: the window, the three noise estimators,
    the four gain methods, the AE filter and post2, with its constants."""

    def __init__(self, tables, fs=FS_NR, fsize=4096, ovrlp=4, gain_method=2, npe=0,
                 ae=True, post2=False):
        self.t = tables
        self.fs, self.fsize, self.ovrlp = fs, fsize, ovrlp
        self.incr = fsize // ovrlp
        self.msize = fsize // 2 + 1
        self.gm, self.npe, self.ae, self.post2_run = gain_method, npe, ae, post2
        i = np.arange(fsize)
        w = np.sqrt(0.54 - 0.46 * np.cos(i * 2 * np.pi / fsize))
        self.window = w * fsize / w.sum()
        self.gain = 1.0 / fsize / ovrlp
        incr, rate, M = self.incr, fs, self.msize

        def a128(v):        # a per-128-samples-at-8-kHz factor, at this hop
            tau = -128.0 / 8000.0 / np.log(v)
            return np.exp(-incr / rate / tau)
        # gain
        self.alpha = a128(0.985)
        self.eps_floor, self.gamma_max, self.xi_min, self.q = 1e-300, 40.0, 1e-4, 0.2
        self.gmax = 10000.0
        self.prev_mask = np.ones(M)
        self.prev_gamma = np.ones(M)
        self.zeta_thresh = -2.0
        # OSMS (LambdaD)
        self.alphaCsmooth, self.alphaMax = a128(0.7), a128(0.96)
        self.alphaCmin, self.alphaMin_max_value = a128(0.7), a128(0.3)
        self.snrq = -incr / (0.064 * rate)
        self.betamax = a128(0.8)
        self.invQeqMax, self.av = 0.5, 2.12
        Dtime = 8.0 * 12.0 * 128.0 / 8000.0
        U = 8
        V = max(4, int(0.5 + Dtime * rate / (U * incr)))
        U = max(1, int(0.5 + Dtime * rate / (V * incr)))
        self.U, self.V, self.D = U, V, U * V
        Dvals = [1, 2, 5, 8, 10, 15, 20, 30, 40, 60, 80, 120, 140, 160, 180, 220, 260, 300]
        Mvals = [0.000, 0.260, 0.480, 0.580, 0.610, 0.668, 0.705, 0.762, 0.800,
                 0.841, 0.865, 0.890, 0.900, 0.910, 0.920, 0.930, 0.935, 0.940]

        def interpM(x):
            if x <= Dvals[0]:
                return Mvals[0]
            if x >= Dvals[-1]:
                return Mvals[-1]
            k = 1
            while x > Dvals[k]:
                k += 1
            fr = (np.log10(x) - np.log10(Dvals[k - 1])) / (np.log10(Dvals[k]) - np.log10(Dvals[k - 1]))
            return Mvals[k - 1] + fr * (Mvals[k] - Mvals[k - 1])
        self.MofD, self.MofV = interpM(self.D), interpM(self.V)
        self.invQbar_points = (0.03, 0.05, 0.06, 1e300)
        per = V * incr / rate
        self.nsmax = [10 ** (10 * np.log10(r) / (12 * 128 / 8000) / 10 * per) for r in (8, 4, 2, 1.2)]
        self.alphaC = 1.0
        self.subwc = V
        self.amb_idx = 0
        self.p = np.full(M, 0.5)
        self.sigma2N = np.full(M, 0.5)
        self.pbar = np.full(M, 0.5)
        self.pmin_u = np.full(M, 0.5)
        self.p2bar = np.full(M, 0.25)
        self.actmin = np.full(M, 1e300)
        self.actmin_sub = np.full(M, 1e300)
        self.actminbuff = np.full((U, M), 1e300)
        self.lmin_flag = np.zeros(M, bool)
        self.lambda_d = np.full(M, 0.5)
        # MMSE noise estimator (LambdaDs)
        self.alpha_pow, self.alpha_Pbar = a128(0.8), a128(0.9)
        self.epsH1 = 10 ** 1.5
        self.epsH1r = self.epsH1 / (1 + self.epsH1)
        self.s_sigma2N = np.full(M, 0.5)
        self.s_Pbar = np.full(M, 0.5)
        # NSTAT (LambdaDl)

        def a201(v):
            tau = -256.0 / (20100.0 * np.log(v))
            return np.exp(-incr / (rate * tau))
        self.eta, self.l_gamma, self.l_beta = a201(0.7), a201(0.998), a201(0.8)
        self.alpha_d, self.alpha_p = a201(0.85), a201(0.2)
        k = np.arange(M)
        self.delta = np.where(k <= 1000.0 / (rate / 2) * M, 2.0,
                              np.where(k <= 3000.0 / (rate / 2) * M, 2.0, 5.0))
        self.lP = np.zeros(M)
        self.lPmin = np.zeros(M)
        self.lp = np.zeros(M)
        self.lD = np.zeros(M)
        # AE
        self.ae_zetaThresh, self.ae_psi, self.ae_t2 = 0.75, 20.0, 0.20
        # post2
        self.p2_factor, self.p2_nlevel = 0.15, 0.15
        self.p2_rate_decay = np.exp(-fsize / (5.0 * rate * ovrlp))
        self.p2_taper = 0.12
        ilim = int(self.p2_taper * M)
        self.p2_w = np.zeros(M)       # memset(w, msize, ...) in post2_calc_w leaves it zeroed
        ii = np.arange(ilim)
        self.p2_w[:ilim] = 0.75 - 0.25 * np.cos(np.pi * (ilim - 1 - ii) / (ilim - 1))
        self.p2_olddmag = 0.0
        self.p2_idx = 0
        if tables.fdnoise is not None:
            self.fdnoise = tables.fdnoise
        else:
            g = np.random.default_rng(7)
            self.fdnoise = g.standard_normal((128, 2 * M)) * 81.0

    # -- noise estimators
    def lambda_osms(self, ly):
        p, s2 = self.p, self.sigma2N
        sum_prev_p, sum_ly, sum_prev_s2 = p.sum(), ly.sum(), s2.sum()
        f0 = p / s2 - 1.0
        aopt = 1.0 / (1.0 + f0 * f0)
        snr = sum_prev_p / sum_prev_s2
        amin = min(self.alphaMin_max_value, snr ** self.snrq)
        aopt = np.maximum(aopt, amin)
        f1 = sum_prev_p / sum_ly - 1.0
        actilda = 1.0 / (1.0 + f1 * f1)
        self.alphaC = self.alphaCsmooth * self.alphaC + (1 - self.alphaCsmooth) * max(actilda, self.alphaCmin)
        ahat = self.alphaMax * self.alphaC * aopt
        p[:] = ahat * p + (1 - ahat) * ly
        beta = np.minimum(self.betamax, ahat * ahat)
        self.pbar = beta * self.pbar + (1 - beta) * p
        self.p2bar = beta * self.p2bar + (1 - beta) * p * p
        var = self.p2bar - self.pbar * self.pbar
        invQeq = np.minimum(var / (2 * s2 * s2), self.invQeqMax)
        Qeq = 1.0 / invQeq
        invQbar = invQeq.mean()
        bc = 1.0 + self.av * np.sqrt(invQbar)
        bmin = 1 + 2 * (self.D - 1) / ((Qeq - 2 * self.MofD) / (1 - self.MofD))
        bmin_sub = 1 + 2 * (self.V - 1) / ((Qeq - 2 * self.MofV) / (1 - self.MofV))
        f3 = p * bmin * bc
        kmod = f3 < self.actmin
        self.actmin = np.where(kmod, f3, self.actmin)
        self.actmin_sub = np.where(kmod, p * bmin_sub * bc, self.actmin_sub)
        if self.subwc == self.V:
            if invQbar < self.invQbar_points[0]:
                nsm = self.nsmax[0]
            elif invQbar < self.invQbar_points[1]:
                nsm = self.nsmax[1]
            elif invQbar < self.invQbar_points[2]:
                nsm = self.nsmax[2]
            else:
                nsm = self.nsmax[3]
            self.lmin_flag &= ~kmod
            self.actminbuff[self.amb_idx] = self.actmin
            self.pmin_u = self.actminbuff.min(axis=0)
            take = self.lmin_flag & (self.actmin_sub < nsm * self.pmin_u) & (self.actmin_sub > self.pmin_u)
            self.pmin_u = np.where(take, self.actmin_sub, self.pmin_u)
            self.actminbuff[:, take] = self.actmin_sub[take]
            self.lmin_flag[:] = False
            self.actmin[:] = 1e300
            self.actmin_sub[:] = 1e300
            self.amb_idx = (self.amb_idx + 1) % self.U
            self.subwc = 1
        else:
            if self.subwc > 1:
                self.lmin_flag |= kmod
                upd = np.minimum(self.actmin_sub, self.pmin_u)
                s2[:] = np.where(kmod, upd, s2)
                self.pmin_u = np.where(kmod, upd, self.pmin_u)
            self.subwc += 1
        return s2.copy()

    def lambda_mmse(self, ly):
        s2 = self.s_sigma2N
        ph1 = 1.0 / (1.0 + (1.0 + self.epsH1) * np.exp(-self.epsH1r * ly / s2))
        self.s_Pbar = self.alpha_Pbar * self.s_Pbar + (1 - self.alpha_Pbar) * ph1
        ph1 = np.where(self.s_Pbar > 0.99, np.minimum(ph1, 0.99), ph1)
        en2 = (1 - ph1) * ly + ph1 * s2
        self.s_sigma2N = self.alpha_pow * s2 + (1 - self.alpha_pow) * en2
        return self.s_sigma2N.copy()

    def lambda_nstat(self, ly):
        c = (1.0 - self.l_gamma) / (1.0 - self.l_beta)
        P_old = self.lP
        self.lP = self.eta * P_old + (1 - self.eta) * ly
        up = self.lPmin < self.lP
        self.lPmin = np.where(up, self.l_gamma * self.lPmin + c * (self.lP - self.l_beta * P_old), self.lP)
        sr = self.lP / np.maximum(self.lPmin, 1e-300)
        ind = (sr > self.delta).astype(float)
        self.lp = self.alpha_p * self.lp + (1 - self.alpha_p) * ind
        a_s = self.alpha_d + (1 - self.alpha_d) * self.lp
        self.lD = a_s * self.lD + (1 - a_s) * ly
        return self.lD.copy()

    # -- gains
    def _mmse_amp(self, gamma, eps_hat):
        v = eps_hat / (1 + eps_hat) * gamma
        # gf1p5 * sqrt(v)/gamma * exp(-v/2) * ((1+v) I0(v/2) + v I1(v/2)), scaled Bessels
        m = np.sqrt(np.pi) / 2 * np.sqrt(v) / gamma * ((1 + v) * sp.i0e(0.5 * v) + v * sp.i1e(0.5 * v))
        v2 = np.minimum(v, 700.0)
        eta = m * m * self.ly / self.ld
        eps = eta / (1 - self.q)
        with np.errstate(over="ignore"):
            wh = (1 - self.q) / self.q * np.exp(v2) / (1 + eps)
            m = m * np.where(np.isinf(wh), 1.0, wh / (1 + wh))
        return v, m

    def calc_gain(self, X):
        ly = X.real ** 2 + X.imag ** 2
        ld = (self.lambda_osms, self.lambda_mmse, self.lambda_nstat)[self.npe](ly)
        self.ly, self.ld = ly, ld
        gamma = np.minimum(ly / ld, self.gamma_max)
        eps_hat = (self.alpha * self.prev_mask ** 2 * self.prev_gamma
                   + (1 - self.alpha) * np.maximum(gamma - 1, self.eps_floor))
        gm = self.gm
        if gm in (0, 3):
            eps_hat = np.maximum(eps_hat, self.xi_min)
            _, m = self._mmse_amp(gamma, eps_hat)
            m = np.where(np.isnan(m), 0.01, np.minimum(m, self.gmax))
            if gm == 3:
                self.prev_mask, self.prev_gamma = m.copy(), gamma
                xi_ts = np.maximum(m * m * gamma, self.xi_min)
                _, m = self._mmse_amp(gamma, xi_ts)
                m = np.where(np.isnan(m), 0.01, np.minimum(m, self.gmax))
                z = self.t.zeta
                dimz = 60
                gdb = 10 * np.log10(gamma)
                xdb = 10 * np.log10(xi_ts)
                ig = np.floor((gdb - z["gmin"]) / ((z["gmax"] - z["gmin"]) / dimz)).astype(int)
                ix = np.floor((xdb - z["ximin"]) / ((z["ximax"] - z["ximin"]) / dimz)).astype(int)
                idx = ig * dimz + ix
                ok = (ig >= 0) & (ig < dimz) & (ix >= 0) & (xdb < dimz) & (idx < dimz * dimz)
                idx = np.clip(idx, 0, dimz * dimz - 1)
                valid = ok & (z["valid"][idx] > 0)
                m = np.where(valid, np.where(z["hat"][idx] > self.zeta_thresh, 1.0, 0.0), m)
            else:
                self.prev_mask, self.prev_gamma = m.copy(), gamma
        elif gm == 1:
            ehr = eps_hat / (1 + eps_hat)
            v = ehr * gamma
            m = ehr * np.exp(np.minimum(700.0, 0.5 * sp.exp1(np.maximum(v, 1e-300))))
            m = np.where(np.isnan(m), 0.01, np.minimum(m, self.gmax))
            self.prev_mask, self.prev_gamma = m.copy(), gamma
        else:
            eps_p = eps_hat / (1 - self.q)
            m = get_key(self.t.GG, gamma, eps_hat) * get_key(self.t.GGS, gamma, eps_p)
            self.prev_mask, self.prev_gamma = m.copy(), gamma
        if self.ae:
            m = self.aepf(m, ly)
        return m

    def aepf(self, mask, ly):
        zeta = np.sum(mask * mask * ly) / np.sum(ly)
        zT = 1.0 if zeta >= self.ae_zetaThresh else zeta
        N = 1 if zT == 1.0 else 1 + 2 * int(0.5 + self.ae_psi * (1 - zT / self.ae_zetaThresh))
        n = N // 2
        M = len(mask)
        c = np.concatenate([[0.0], np.cumsum(mask)])
        out = np.empty(M)
        k = np.arange(n)
        out[:n] = c[2 * k + 1] / (2 * k + 1)
        k = np.arange(n, M - n)
        out[n:M - n] = (c[k + n + 1] - c[k - n]) / N
        k = np.arange(M - n, M)
        lo = -M + 2 * k + 1
        out[M - n:] = (c[M] - c[lo]) / (2 * (M - k) - 1)
        if self.gm == 3 and zT < self.ae_t2:
            out *= 0.05
        return out

    def post2(self, X, Y):
        M = self.msize
        ilim = int(self.p2_taper * M)
        dmag = np.max(self.gain * np.abs(X[1:ilim])) if ilim > 1 else 0.0
        if dmag > self.p2_olddmag:
            self.p2_olddmag = dmag
        else:
            self.p2_olddmag *= self.p2_rate_decay
        dmag = max(dmag, self.p2_olddmag)
        dmult = dmag * 4.0 * self.gain
        fr = self.fdnoise[self.p2_idx]
        self.p2_idx = (self.p2_idx + 1) % len(self.fdnoise)
        nz = fr[0:2 * ilim:2] + 1j * fr[1:2 * ilim:2]
        rem = self.gain * X[1:ilim] - Y[1:ilim]
        noise = (1 - self.p2_factor) * rem + self.p2_factor * dmult * nz[1:ilim]
        Y[1:ilim] = self.p2_w[1:ilim] * (Y[1:ilim] + self.p2_nlevel * noise)
        Y[0] = 0.0
        Y[ilim:] = 0.0
        return Y

    def process(self, x):
        """Offline weighted overlap-add, frames put back where they came
        from (no delay here; live, the delay is about one frame)."""
        n, N, hop = len(x), self.fsize, self.incr
        xp = np.pad(x, N, mode="reflect")
        y = np.zeros(len(xp))
        for s in range(0, len(xp) - N + 1, hop):
            X = np.fft.rfft(self.window * xp[s:s + N])
            m = self.calc_gain(X)
            Y = self.gain * m * X
            if self.post2_run:
                Y = self.post2(X, Y)
            y[s:s + N] += self.window * np.fft.irfft(Y, N) * N
        return y[N:N + n]


# ---- RNNoise, Thetis "NR3" ------------------------------------------------------------------

class RNNoise:
    def __init__(self, lib_path):
        if not lib_path:
            spec = importlib.util.find_spec("pyrnnoise")
            if spec and spec.origin:
                cand = os.path.join(os.path.dirname(spec.origin), "librnnoise.so")
                lib_path = cand if os.path.exists(cand) else None
        if not lib_path:
            raise OSError("no librnnoise (pip install --no-deps pyrnnoise, or --rnnoise LIB)")
        self.lib = ctypes.CDLL(lib_path)
        self.lib.rnnoise_create.restype = ctypes.c_void_p
        self.lib.rnnoise_create.argtypes = [ctypes.c_void_p]
        self.lib.rnnoise_destroy.argtypes = [ctypes.c_void_p]
        self.lib.rnnoise_get_frame_size.restype = ctypes.c_int
        self.lib.rnnoise_process_frame.restype = ctypes.c_float
        f32 = np.ctypeslib.ndpointer(np.float32, flags="C_CONTIGUOUS")
        self.lib.rnnoise_process_frame.argtypes = [ctypes.c_void_p, f32, f32]
        self.frame = self.lib.rnnoise_get_frame_size()

    def __call__(self, x, agc=False):
        """RNNoise wants its input on a 16-bit scale, and the level matters.
        By default the whole input is scaled once, so its long-term rms is
        1778 (-25 dBFS); live, that would be a slow level control. With
        agc, as rnnr.c's AGC option does it: each 10 ms frame levelled
        toward 75 dB (an rms of 5623), 10 ms attack, 200 ms release, and the
        gain taken back off afterwards."""
        fs = self.frame
        st = self.lib.rnnoise_create(None)
        att = np.exp(-(fs / FS_NR) / 0.010)
        rel = np.exp(-(fs / FS_NR) / 0.200)
        gain_db = 75.0
        fixed = 1778.0 / max(np.sqrt(np.mean(x * x)), 1e-12)
        n = len(x) // fs * fs
        y = np.zeros(len(x))
        out = np.zeros(fs, np.float32)
        for s in range(0, n, fs):
            fr = x[s:s + fs]
            if agc:
                rms = max(np.sqrt(np.mean(fr * fr)), 1e-6)
                want = 75.0 - 20 * np.log10(rms)
                a = att if want > gain_db else rel
                gain_db = min(max(a * gain_db + (1 - a) * want, -12.0), 220.0)
                g = 10 ** (gain_db / 20)
            else:
                g = fixed
            inp = np.clip(fr * g, -30000, 30000).astype(np.float32)
            self.lib.rnnoise_process_frame(st, out, inp)
            y[s:s + fs] = out / g
        self.lib.rnnoise_destroy(st)
        return y


# ---- libspecbleach, Thetis "NR4" ----------------------------------------------------------

class SpecBleachParams(ctypes.Structure):
    _fields_ = [("residual_listen", ctypes.c_bool), ("reduction_amount", ctypes.c_float),
                ("smoothing_factor", ctypes.c_float), ("whitening_factor", ctypes.c_float),
                ("noise_scaling_type", ctypes.c_int), ("noise_rescale", ctypes.c_float),
                ("post_filter_threshold", ctypes.c_float)]


class SpecBleach:
    """sbnr.c: specbleach_adaptive_* on the audio, 20 ms frames, with
    Thetis's parameters."""

    def __init__(self, lib_path):
        if not lib_path:
            raise OSError("no libspecbleach (--specbleach LIB)")
        self.lib = ctypes.CDLL(lib_path)
        L = self.lib
        L.specbleach_adaptive_initialize.restype = ctypes.c_void_p
        L.specbleach_adaptive_initialize.argtypes = [ctypes.c_uint32, ctypes.c_float]
        L.specbleach_adaptive_free.argtypes = [ctypes.c_void_p]
        L.specbleach_adaptive_load_parameters.restype = ctypes.c_bool
        L.specbleach_adaptive_load_parameters.argtypes = [ctypes.c_void_p, SpecBleachParams]
        L.specbleach_adaptive_get_latency.restype = ctypes.c_uint32
        L.specbleach_adaptive_get_latency.argtypes = [ctypes.c_void_p]
        f32 = np.ctypeslib.ndpointer(np.float32, flags="C_CONTIGUOUS")
        L.specbleach_adaptive_process.restype = ctypes.c_bool
        L.specbleach_adaptive_process.argtypes = [ctypes.c_void_p, ctypes.c_uint32, f32, f32]
        self.latency = None

    def __call__(self, x, reduction=10.0):
        L = self.lib
        h = L.specbleach_adaptive_initialize(FS_NR, 20.0)
        L.specbleach_adaptive_load_parameters(h, SpecBleachParams(False, reduction, 0.0, 0.0, 0, 2.0, -10.0))
        self.latency = L.specbleach_adaptive_get_latency(h)
        x32 = np.ascontiguousarray(x, np.float32)
        y = np.zeros(len(x), np.float32)
        blk = 512                     # WDSP hands it one buffer at a time
        for s in range(0, len(x) - blk + 1, blk):
            o = np.zeros(blk, np.float32)
            L.specbleach_adaptive_process(h, blk, np.ascontiguousarray(x32[s:s + blk]), o)
            y[s:s + blk] = o
        L.specbleach_adaptive_free(h)
        return y.astype(float)


# ---- GTCRN ---------------------------------------------------------------------------------------

class GTCRN:
    """The streaming ONNX model, one 512-point frame (16 ms hop) at a time,
    its caches carried from frame to frame, as gtcrn_stream.py runs it."""

    def __init__(self, model):
        if not model:
            raise OSError("no GTCRN model (--gtcrn gtcrn_simple.onnx)")
        import onnxruntime
        opts = onnxruntime.SessionOptions()
        opts.intra_op_num_threads = 1
        self.sess = onnxruntime.InferenceSession(model, opts, providers=["CPUExecutionProvider"])

    def __call__(self, x):
        fs, nfft, hop = 16000, 512, 256
        lo = ss.resample_poly(x, 1, FS_NR // fs)
        g = 0.05 / max(np.sqrt(np.mean(lo * lo)), 1e-12)
        lo = lo * g
        w = np.sqrt(np.hanning(nfft + 1)[:nfft])        # periodic sqrt-Hann
        conv = np.zeros((2, 1, 16, 16, 33), np.float32)
        tra = np.zeros((2, 3, 1, 1, 16), np.float32)
        inter = np.zeros((2, 1, 33, 16), np.float32)
        xp = np.concatenate([np.zeros(hop), lo, np.zeros(nfft)])
        y = np.zeros(len(xp))
        for s in range(0, len(xp) - nfft + 1, hop):
            X = np.fft.rfft(xp[s:s + nfft] * w)
            mix = np.stack([X.real, X.imag], -1)[None, :, None, :].astype(np.float32)
            enh, conv, tra, inter = self.sess.run(None, {"mix": mix, "conv_cache": conv,
                                                         "tra_cache": tra, "inter_cache": inter})
            E = enh[0, :, 0, 0] + 1j * enh[0, :, 0, 1]
            y[s:s + nfft] += np.fft.irfft(E, nfft) * w
        y = y[hop:hop + len(lo)] / g
        return ss.resample_poly(y, FS_NR // fs, 1)[:len(x)]


# ---- narrower SSB filters ---------------------------------------------------------------------------

def bandwidth(lo_hz, hi_hz):
    h = ss.remez(165, [0, lo_hz - 250, lo_hz, hi_hz, hi_hz + 400, FS_NR / 2], [0, 1, 0],
                 weight=[10, 1, 10], fs=FS_NR)
    return lambda x: ss.lfilter(h, 1, x)


# ---- the CW study's spectral NR, voice constants -------------------------------------------

def ours_voice(x):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cw_nr_bench as cwb
    fs_lo, nfft, hop = 8000, 256, 64
    lo = ss.resample_poly(x, 1, FS_NR // fs_lo)
    bins = np.arange(nfft // 2 + 1)
    nr = cwb.SpectralNR(bins, hop / fs_lo, 0.98, -20)
    nr.bias = OURS_BIAS
    w = np.sqrt(ss.windows.hann(nfft, sym=False))
    norm = np.sum(w ** 2) / hop
    y = np.zeros(len(lo) + nfft)
    for s in range(0, len(lo) - nfft, hop):
        Xf = np.fft.rfft(lo[s:s + nfft] * w)
        y[s:s + nfft] += np.fft.irfft(Xf * nr(Xf), nfft) * w / norm
    return ss.resample_poly(y[:len(lo)], FS_NR // fs_lo, 1)[:len(x)]


OURS_BIAS = 2.59     # rx_cw_noise_reduction_study.md §4's short-frame bias


# ---- the variants ------------------------------------------------------------------------------

CPU = {}             # variant -> [processor seconds, audio seconds], library variants


def timed(name, fn):
    def run(x):
        t0 = time.process_time()
        y = fn(x)
        c = CPU.setdefault(name, [0.0, 0.0])
        c[0] += time.process_time() - t0
        c[1] += len(x) / FS_NR
        return y
    return run


def variants(tables, ext):
    rnn, sb, gt = ext.get("rnn"), ext.get("sb"), ext.get("gt")
    have_gg = tables.GG is not None
    have_zeta = tables.zeta is not None
    v = {"none": (lambda x: x, 0.0),
         "nr1": (wdsp_anr, 0.0)}
    nr2 = []
    if have_gg:
        nr2 += [("nr2", dict(gain_method=2))]
    nr2 += [("nr2_mmse", dict(gain_method=0)), ("nr2_lsa", dict(gain_method=1))]
    if have_zeta:
        nr2 += [("nr2_trained", dict(gain_method=3))]
    base = 2 if have_gg else 1
    nr2 += [("nr2_npe_mmse", dict(gain_method=base, npe=1)),
            ("nr2_nstat", dict(gain_method=base, npe=2)),
            ("nr2_noae", dict(gain_method=base, ae=False)),
            ("nr2_post2", dict(gain_method=base, post2=True)),
            ("nr2_21ms", dict(gain_method=base, fsize=1024))]
    for name, kw in nr2:
        fsize = kw.get("fsize", 4096)
        v[name] = ((lambda kw: lambda x: EMNR(tables, **kw).process(x))(kw), fsize / FS_NR * 1e3)
    if rnn is not None:
        v["nr3"] = (timed("nr3", rnn), None)
        v["nr3_agc"] = (lambda x: rnn(x, agc=True), None)
    if sb is not None:
        v["nr4"] = (timed("nr4", sb), None)
        v["nr4_20db"] = (lambda x: sb(x, 20.0), None)
    if gt is not None:
        v["gtcrn"] = (timed("gtcrn", gt), 512 / 16000 * 1e3)
    v["ours"] = (ours_voice, 256 / 8000 * 1e3)
    v["bw2400"] = (bandwidth(300, 2700), None)
    v["bw2100"] = (bandwidth(300, 2400), None)
    v["bw1800"] = (bandwidth(300, 2100), None)
    return v


# ---- measuring ---------------------------------------------------------------------------------

def delay_of(y, ref, max_s=0.25):
    """Samples y lags ref by, from the cross-correlation."""
    c = ss.correlate(y, ref, mode="full", method="fft")
    mid = len(ref) - 1
    span = int(max_s * FS_NR)
    k = np.argmax(np.abs(c[mid - span: mid + span + 1]))
    return k - span


def aligned(y, d, n):
    if d >= 0:
        out = y[d:d + n]
    else:
        out = np.concatenate([np.zeros(-d), y[:n + d]])
    return np.concatenate([out, np.zeros(n - len(out))])


def kurtosis_of_pauses(y, pause):
    n = len(pause)
    frames = y[:n * FRAME].reshape(n, FRAME)[pause]
    if len(frames) < 4:
        return np.nan
    spec = np.abs(np.fft.rfft(frames * np.hanning(FRAME), axis=1)) ** 2
    f = np.fft.rfftfreq(FRAME, 1 / FS_NR)
    p = spec[:, (f > 300) & (f < 2700)].ravel()
    return np.mean(p ** 2) / np.mean(p) ** 2      # kurtosis of power: 2 for Gaussian noise


def measures(y, ref, none_out, act, pause):
    n = len(act)
    Y = y[:n * FRAME].reshape(n, FRAME)
    R = ref[:n * FRAME].reshape(n, FRAME)
    Y0 = none_out[:n * FRAME].reshape(n, FRAME)
    a = np.sum(Y * R, axis=1) / np.maximum(np.sum(R * R, axis=1), 1e-30)
    S = a[:, None] * R
    E = Y - S
    E0 = Y0 - R
    def seg(s, e):
        r = np.maximum(np.sum(s ** 2, 1), 1e-30) / np.maximum(np.sum(e ** 2, 1), 1e-30)
        return np.clip(10 * np.log10(r), -10, 35)
    dseg = np.mean(seg(S, E)[act]) - np.mean(seg(R, E0)[act])
    speech = 10 * np.log10(np.sum(S[act] ** 2) / np.sum(R[act] ** 2))
    noise = 10 * np.log10(np.sum(Y[pause] ** 2) / np.sum(Y0[pause] ** 2))
    k0 = kurtosis_of_pauses(none_out, pause)
    k1 = kurtosis_of_pauses(y, pause)
    return dseg, speech, noise, np.log(k1 / k0)


def stoi(ref, y):
    from pystoi import stoi as _stoi
    return _stoi(ref, y, FS_NR, extended=False)


def write_wav(path, y, scale):
    y12 = ss.resample_poly(y * scale, 1, 4)
    pcm = np.clip(y12 * 32767, -32767, 32767).astype("<i2")
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(FS_NR // 4)
        f.writeframes(pcm.tobytes())


# ---- the runs ------------------------------------------------------------------------------------

def noise_iq(n, source):
    if source is None:
        return (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
    reps = int(np.ceil(n / len(source)))
    start = rng.integers(0, len(source))
    return np.tile(np.roll(source, -start), reps)[:n]


def run_voice(args, tables, ext):
    V = variants(tables, ext)
    names = list(V)
    noise_src = load_iq(args.noise) if args.noise else None
    rows = {v: {s: [] for s in SNRS} for v in names}
    delays = {}
    if args.wav:
        os.makedirs(args.wav, exist_ok=True)
    for ci, path in enumerate(args.speech):
        sp_ = load_speech(path)
        n96 = len(sp_)
        clean_iq = usb(sp_)
        ref = receive(clean_iq)
        noise_audio = receive(noise_iq(n96, noise_src))
        level = active_level(ref)
        npow = p2500(noise_audio)
        e = frame_energy(ref)
        top = np.percentile(e, 95)
        act = e > top * 10 ** (-30 / 10)
        pause = e < top * 10 ** (-45 / 10)
        print(f"{os.path.basename(path)}: {n96 / FS:.1f} s, {act.mean() * 100:.0f}% active, "
              f"{pause.mean() * 100:.0f}% pauses", flush=True)
        lead_audio = receive(noise_iq(LEAD_S * FS, noise_src))

        def through(v, scale):
            # LEAD_S of noise first, so the estimators have settled, as
            # they would have on the air; then the speech.
            x = ref + noise_audio * scale
            y = V[v][0](np.concatenate([lead_audio * scale, x]))
            return x, y[len(lead_audio):]
        if ci == 0:
            # Each variant's delay, at +30 dB.
            for v in names:
                delays[v] = 0 if v == "none" else delay_of(through(v, np.sqrt(level / npow / 1e3))[1], ref)
        for snr in SNRS:
            scale = np.sqrt(level / npow / 10 ** (snr / 10))
            for v in names:
                x, y = through(v, scale)
                y = aligned(y, delays[v], len(ref))
                dseg, spl, nl, lkr = measures(y, ref, x, act, pause)
                rows[v][snr].append((stoi(ref, y), dseg, spl, nl, spl - nl, lkr))
                if args.wav and ci == 0 and snr in WAV_SNRS:
                    write_wav(os.path.join(args.wav, f"ssb_{snr:+d}dB_{v}.wav"), y,
                              0.1 / np.sqrt(np.mean(x ** 2)))
    noise_name = "band noise from " + os.path.basename(args.noise) if args.noise else "white noise"
    print(f"\nSSB voice, {len(args.speech)} clips, {noise_name}; SNR = active speech over "
          f"noise in 2500 Hz; mean over the clips\n")
    print("variant        SNR   STOI  dSNRseg  speech   noise    net    LKR")
    for v in names:
        for snr in SNRS:
            r = np.nanmean(np.array(rows[v][snr]), axis=0)
            print(f"{v:13s} {snr:4d}  {r[0]:5.3f}  {r[1]:6.1f}  {r[2]:6.1f}  {r[3]:6.1f}  "
                  f"{r[4]:6.1f}  {r[5]:5.2f}")
        print()
    print("delay through each variant, and its live latency:")
    for v in names:
        lat = V[v][1]
        meas = delays[v] / FS_NR * 1e3
        live = f"{lat:5.1f} ms (one frame)" if lat else f"{meas:5.1f} ms (measured)"
        print(f"  {v:13s} measured {meas:6.1f} ms   live {live}")
    if ext.get("sb") is not None and ext["sb"].latency is not None:
        print(f"libspecbleach reports its own latency as {ext['sb'].latency / FS_NR * 1e3:.1f} ms")
    for v, (proc, audio) in CPU.items():
        print(f"{v} on this machine: {proc / audio * 100:.1f}% of one core "
              f"(processor time over audio time, this bench's Python framing included)")
    if args.wav:
        print(f"\nWAVs in {args.wav}: the first clip at {WAV_SNRS} dB, every variant at the same "
              "scale as the input")


def run_offair(args, tables, ext):
    V = variants(tables, ext)
    if args.wav:
        os.makedirs(args.wav, exist_ok=True)
    for path in args.offair:
        x = receive(load_iq(path, args.lsb))
        e0 = frame_energy(x)
        floor0, peak0 = np.percentile(e0, 10), np.percentile(e0, 99)
        print(f"\n{os.path.basename(path)}: {len(x) / FS_NR:.1f} s, "
              f"{'LSB' if args.lsb else 'USB'}; peaks over floor {10 * np.log10(peak0 / floor0):.1f} dB")
        print("variant        floor   peaks   peaks over floor")
        scale = 0.1 / np.sqrt(np.mean(x ** 2))
        for v, (fn, _) in V.items():
            y = fn(x)
            e = frame_energy(y)
            fl, pk = np.percentile(e, 10), np.percentile(e, 99)
            print(f"{v:13s} {10 * np.log10(fl / floor0):6.1f}  {10 * np.log10(pk / peak0):6.1f}  "
                  f"{10 * np.log10(pk / fl):8.1f}")
            if args.wav:
                stem = os.path.splitext(os.path.basename(path))[0]
                write_wav(os.path.join(args.wav, f"{stem}_{v}.wav"), y, scale)


def run_cw(args, tables, ext):
    rnn, sb, gt = ext.get("rnn"), ext.get("sb"), ext.get("gt")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cw_nr_bench as cwb
    n = int(cwb.SECONDS * cwb.FS)
    text = "CQ POTA DE KB2ML KB2ML K " * 4
    slots = cwb.keying(text, cwb.WPM)
    sig, unit = cwb.cw_signal(slots, cwb.WPM, n)
    slots = slots[: n // unit]
    H, h_delay = cwb.stage3_response()
    H150, _ = cwb.stage3_response(width=150.0)
    make128 = lambda: cwb.SpectralNR(cwb.passband_bins(128, cwb.FS_LO), 32 / cwb.FS_LO, 0.80, -15)

    def at48(fn):
        return lambda y: ss.resample_poly(fn(ss.resample_poly(y, 1, 2)), 2, 1)[:len(y)]

    cands = {"nr1": at48(wdsp_anr),
             "nr2": at48(lambda x: EMNR(tables, gain_method=2 if tables.GG is not None else 1).process(x))}
    if rnn is not None:
        cands["nr3"] = at48(rnn)
    if sb is not None:
        cands["nr4"] = at48(sb)
    if gt is not None:
        cands["gtcrn"] = at48(gt)
    names = ["none", "narrow150", "n150+stft"] + list(cands) + ["n150+" + c for c in cands]
    rows = {v: {} for v in names}
    clean0, _ = cwb.overlap_save(sig, H)
    snrs = (-12, -9, -6)
    for snr in snrs:
        for trial in range(2):
            x = sig + cwb.noise_for_snr(n, snr)
            y0, _ = cwb.overlap_save(x, H)
            y150, _ = cwb.overlap_save(x, H150)
            nr = make128()
            nr.bias = 2.59
            outs = {"none": y0, "narrow150": y150, "n150+stft": cwb.stft_nr(y150, nr, 128, 32)}
            for c, fn in cands.items():
                outs[c] = fn(y0)
                outs["n150+" + c] = fn(y150)
            e0 = cwb.slot_energies(y0, slots, unit, h_delay)
            mark, gap = slots == 1, slots == 0
            for v in names:
                y = outs[v]
                lag = h_delay if v in ("none", "narrow150") else cwb.delay_of(y, clean0) + h_delay
                e = cwb.slot_energies(y, slots, unit, lag)
                rows[v].setdefault(snr, []).append((
                    cwb.slot_errors(e, slots),
                    10 * np.log10(np.nanmean(e[mark]) / np.nanmean(e[gap])),
                    10 * np.log10(np.nanmean(e[gap]) / np.nanmean(e0[gap])),
                    10 * np.log10(np.nanmean(e[mark]) / np.nanmean(e0[mark]))))
        print(f"  CW at {snr} dB done", flush=True)
    print(f"\nKeyed CW, {cwb.WPM} WPM, stage 3 300 Hz (150 Hz for n150*); the CW study's bench, "
          "mean of 2 noise draws\n")
    print("variant        SNR  errors  contrast   gap dB  mark dB")
    for v in names:
        for snr in snrs:
            err, con, gp, mk = np.array(rows[v][snr]).mean(axis=0)
            print(f"{v:13s} {snr:4d}  {100 * err:5.1f}%  {con:7.1f}  {gp:7.1f}  {mk:7.1f}")
        print()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--speech", nargs="+", default=[], help="clean speech WAVs")
    ap.add_argument("--wdsp", help="a WDSP source folder, for its tables")
    ap.add_argument("--rnnoise", help="librnnoise shared library")
    ap.add_argument("--specbleach", help="libspecbleach shared library")
    ap.add_argument("--gtcrn", help="GTCRN's streaming ONNX model")
    ap.add_argument("--noise", help="band noise: an I/Q WAV of an empty channel")
    ap.add_argument("--offair", nargs="+", default=[], help="off-air SSB: I/Q WAVs")
    ap.add_argument("--lsb", action="store_true", help="--offair recordings are LSB")
    ap.add_argument("--wav", metavar="DIR", help="write WAVs to listen to")
    ap.add_argument("--cw", action="store_true", help="also the CW bench")
    a = ap.parse_args()
    tables = WdspTables(a.wdsp)
    ext = {}
    for key, name, make, arg in (("rnn", "nr3", RNNoise, a.rnnoise),
                                 ("sb", "nr4", SpecBleach, a.specbleach),
                                 ("gt", "gtcrn", GTCRN, a.gtcrn)):
        try:
            ext[key] = make(arg)
        except (OSError, ImportError) as err:
            print(f"{name} left out: {err}")
    if tables.GG is None:
        print("nr2 (gain method 2) and nr2_trained left out: no --wdsp tables")
    if not (a.speech or a.offair or a.cw):
        ap.error("give --speech, --offair or --cw")
    if a.speech:
        run_voice(a, tables, ext)
    if a.offair:
        run_offair(a, tables, ext)
    if a.cw:
        run_cw(a, tables, ext)
    return 0


if __name__ == "__main__":
    sys.exit(main())
