#!/usr/bin/env python3
"""cw_mask_figure.py - draws maxibitx's CW against ARRL's Clean Signal
Initiative mask and DL1YCF's tighter limits: the figure in
docs/dsp_design_notes/tx_cw_keying_spectrum.md.

The design: a string of dots at 40 WPM, the speed ARRL tests at, keyed
with cw.c's envelope, DL1YCF's 9 ms ramp, walked one table step a sample
toward the key as cw.c walks it. Its spectrum is taken over 32 whole
periods with no window, so it is exactly the line spectrum of the periodic
signal - a line every 16.7 Hz - normalised to the carrier.

The bench (--bench CSV): the same dots keyed through the radio's whole
transmit chain, as test-cw-shape measures it, from the file
`./test-cw-shape --csv` writes. Drawn below the design, on the same masks.

Each limit is checked against the strongest level at or beyond its
offset, out to 3 kHz, on either side - the cautious reading test-cw-shape
uses - and the margin is marked, in red where it is missed.

The masks are cw_shape.py's: the CSI mask as DL1YCF reads it (-20, -40 and
-60 dBc beyond 90, 150 and 338 Hz) and his own -80, -100 and -120 dBc
beyond 600, 900 and 1200 Hz.

    make test-cw-shape && ./test-cw-shape --csv cw_bench.csv
    python3 tools/cw_mask_figure.py --bench cw_bench.csv \\
        docs/dsp_design_notes/tx_cw_keying_mask.png
    python3 tools/cw_mask_figure.py design_only.png

Needs cw_shape.py and xtal_sweep.py beside it, numpy and matplotlib.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cw_shape import CSI_MASK, DL1YCF_EXTRA, ramp  # noqa: E402
from xtal_sweep import np  # noqa: E402

FS = 96000
WPM = 40
PERIODS = 32
SHOW_HZ = 1500        # the figure's half-width
CHECK_HZ = 3000       # limits are checked out to here
FLOOR_DB = -140
LIMITS = CSI_MASK + DL1YCF_EXTRA


def design_spectrum():
    """(offset Hz, dBc) of the designed signal's lines within CHECK_HZ."""
    edge, _ = ramp("dl1ycf")
    dot = int(round(1.2 / WPM * FS))
    period = 2 * dot
    key = np.tile(np.r_[np.ones(dot, bool), np.zeros(dot, bool)], PERIODS + 8)
    env = np.empty(len(key))
    pos, top = 0, len(edge) - 1
    for i, k in enumerate(key):
        pos = min(pos + 1, top) if k else max(pos - 1, 0)
        env[i] = edge[pos]
    x = env[-PERIODS * period:]              # past the first few, in steady state
    power = np.abs(np.fft.fft(x)) ** 2
    f = np.fft.fftfreq(len(x), 1 / FS)
    lines = (np.arange(len(x)) % PERIODS == 0) & (np.abs(f) <= CHECK_HZ)
    db = 10 * np.log10(power / power[0] + 1e-300)
    order = np.argsort(f[lines])
    return f[lines][order], db[lines][order]


def bench_spectrum(path):
    d = np.loadtxt(path, delimiter=",", skiprows=1)
    return d[:, 0], d[:, 1]


def worst(f, db, hz):
    """The strongest level at or beyond hz, either side, and where it is."""
    m = (np.abs(f) >= hz - 1e-6) & (np.abs(f) <= CHECK_HZ)
    i = np.argmax(np.where(m, db, -1e9))
    return db[i], f[i]


def report(name, f, db):
    print(name)
    for hz, lim in LIMITS:
        w, at = worst(f, db, hz)
        print("  beyond %4d Hz: %7.1f dBc at %+7.1f Hz  (limit %4d, margin %5.1f dB)" %
              (hz, w, at, lim, lim - w))


def draw_masks(ax):
    for pts, colour, name in ((CSI_MASK, "C3", "ARRL CSI mask"),
                              (DL1YCF_EXTRA, "C1", "DL1YCF's tighter limits")):
        for side in (-1, 1):
            xs, ys = [], []
            for i, (hz, lim) in enumerate(pts):
                end = pts[i + 1][0] if i + 1 < len(pts) else SHOW_HZ
                xs += [side * hz, side * end]
                ys += [lim, lim]
            ax.fill_between(xs, ys, 5, color=colour, alpha=0.10, lw=0)
            ax.plot(xs, ys, color=colour, lw=1.6, label=name if side > 0 else None)


def mark_margins(ax, f, db):
    for hz, lim in LIMITS:
        w, _ = worst(f, db, hz)
        ax.annotate("%+.1f dB" % (lim - w), (hz, lim), textcoords="offset points",
                    xytext=(4, 4), fontsize=8, color="0.25" if w <= lim else "C3",
                    fontweight="normal" if w <= lim else "bold")


def finish(ax, title):
    ax.set_xlim(-SHOW_HZ, SHOW_HZ)
    ax.set_ylim(FLOOR_DB, 5)
    ax.set_ylabel("dBc")
    ax.set_title(title, fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper left", fontsize=8, framealpha=0.95)


def main():
    ap = argparse.ArgumentParser(description="maxibitx's CW against the CSI mask and DL1YCF's limits")
    ap.add_argument("png", help="the figure to write")
    ap.add_argument("--bench", help="a spectrum from ./test-cw-shape --csv, drawn below the design")
    a = ap.parse_args()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fd, dd = design_spectrum()
    report("the design: 40 WPM dots, DL1YCF's 9 ms ramp, the strongest line at or beyond each limit", fd, dd)
    if a.bench:
        fb, db = bench_spectrum(a.bench)
        report("the bench: the whole transmit chain (test-cw-shape), 40 WPM, full power", fb, db)

    rows = 2 if a.bench else 1
    fig, axs = plt.subplots(rows, 1, figsize=(10, 5.2 * rows), squeeze=False, sharex=True)
    ax = axs[0, 0]
    draw_masks(ax)
    show = np.abs(fd) <= SHOW_HZ
    ax.vlines(fd[show], FLOOR_DB, np.maximum(dd[show], FLOOR_DB), color="C0", lw=1.0,
              label="the design: 40 WPM dots (a line every 16.7 Hz)")
    mark_margins(ax, fd, dd)
    finish(ax, "The CW maxibitx is designed to send: 40 WPM dots, DL1YCF's 9 ms ramp\n"
               "every line clear of the CSI mask and of DL1YCF's limits (margins marked)")

    if a.bench:
        ax = axs[1, 0]
        draw_masks(ax)
        show = np.abs(fb) <= SHOW_HZ
        ax.plot(fb[show], np.maximum(db[show], FLOOR_DB), color="C0", lw=0.8,
                label="the bench: the whole transmit chain, 40 WPM dots")
        mark_margins(ax, fb, db)
        w, at = worst(fb, db, 1200)
        ax.annotate("the sideband zero and the limiter\n(tx_cw_keying_spectrum.md §9)\n"
                    "%+.1f Hz, %.1f dBc" % (at, w),
                    (at, w), textcoords="offset points", xytext=(-60, 45), fontsize=8,
                    color="C3", arrowprops=dict(arrowstyle="->", color="C3", lw=0.9))
        finish(ax, "The bench, test-cw-shape: the whole transmit chain, full power\n"
                   "inside the CSI mask; beyond 1200 Hz, over DL1YCF's limit")
    axs[-1, 0].set_xlabel("offset from the carrier, Hz")
    fig.tight_layout()
    fig.savefig(a.png, dpi=110)
    print("plot written to", a.png)
    return 0


if __name__ == "__main__":
    sys.exit(main())
