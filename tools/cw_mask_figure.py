#!/usr/bin/env python3
"""cw_mask_figure.py - draws the CW signal maxibitx is designed to send
against ARRL's Clean Signal Initiative mask and DL1YCF's tighter limits:
the figure in docs/dsp_design_notes/tx_cw_keying_spectrum.md.

The signal is a string of dots at 40 WPM, the speed ARRL tests at, keyed
with cw.c's envelope: DL1YCF's 9 ms ramp, walked one table step a sample
toward the key as cw.c walks it. Its spectrum is taken over 32 whole
periods with no window, so it is exactly the line spectrum of the periodic
signal - a line every 16.7 Hz - normalised to the carrier. Each limit is
checked against the strongest line at or beyond its offset, out to 3 kHz,
on either side, the cautious reading test-cw-shape uses.

The masks are cw_shape.py's: the CSI mask as DL1YCF reads it (-20, -40 and
-60 dBc beyond 90, 150 and 338 Hz) and his own -80, -100 and -120 dBc
beyond 600, 900 and 1200 Hz.

    python3 tools/cw_mask_figure.py docs/dsp_design_notes/tx_cw_keying_mask.png

Needs cw_shape.py and xtal_sweep.py beside it, numpy and matplotlib.
"""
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


def line_spectrum():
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


def worst(f, db, hz):
    return db[np.abs(f) >= hz - 1e-6].max()


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    f, db = line_spectrum()
    limits = CSI_MASK + DL1YCF_EXTRA
    print("40 WPM dots, DL1YCF's 9 ms ramp: the strongest line at or beyond each limit")
    for hz, lim in limits:
        w = worst(f, db, hz)
        print("  %4d Hz: %7.1f dBc  (limit %4d, margin %5.1f dB)" % (hz, w, lim, lim - w))

    fig, ax = plt.subplots(figsize=(10, 5.2))

    # the region above each mask, either side of the carrier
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

    show = np.abs(f) <= SHOW_HZ
    ax.vlines(f[show], FLOOR_DB, np.maximum(db[show], FLOOR_DB), color="C0", lw=1.0,
              label="maxibitx CW, 40 WPM dots (a line every 16.7 Hz)")

    for hz, lim in limits:
        w = worst(f, db, hz)
        ax.annotate("%+.1f dB" % (lim - w), (hz, lim), textcoords="offset points",
                    xytext=(4, 4), fontsize=8, color="0.25")

    ax.set_xlim(-SHOW_HZ, SHOW_HZ)
    ax.set_ylim(FLOOR_DB, 5)
    ax.set_xlabel("offset from the carrier, Hz")
    ax.set_ylabel("dBc")
    ax.set_title("The CW maxibitx is designed to send: 40 WPM dots, DL1YCF's 9 ms ramp\n"
                 "every line clear of the CSI mask and of DL1YCF's limits (margins marked)",
                 fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper left", fontsize=8, framealpha=0.95)
    fig.tight_layout()
    fig.savefig(sys.argv[1], dpi=110)
    print("plot written to", sys.argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
