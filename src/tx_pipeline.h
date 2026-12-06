// tx_pipeline.h
//
// The shared TX pipeline: one FFT overlap-save chain for every mode (CW,
// USB, LSB, DIGITAL). sound.c feeds it one block of real baseband audio
// at a time and sends its output - a real IF near 22.6kHz - to the
// exciter. Per block: a bandpass that keeps one sideband (300-3000Hz
// above 0Hz, or below it for LSB), rotate bins (the IF shift), inverse
// FFT, real part. How that IF becomes RF:
// docs/00_intro.md §7. Derivations and bench results:
// docs/ARCHITECTURE.md §10 steps 4, 5 and 8.
//
// Built on fft_filter.h's per-instance struct filter. Deliberately free
// of radio.h/radio_hw.h/sound.h, so tx_pipeline_test.c links without any
// hardware code.

#ifndef TX_PIPELINE_H
#define TX_PIPELINE_H

#include <complex.h>
#include <stdlib.h>
#include "fft_filter.h"
#include "cw.h" // CW_PITCH_HZ only

// Block size and impulse length - sbitx's own values
// (filter_new(1024, 1025), Kaiser beta 5). sound.c's PERIOD_FRAMES must
// equal TX_PIPELINE_BLOCK_LEN.
#define TX_PIPELINE_BLOCK_LEN 1024
#define TX_PIPELINE_IMPULSE_LEN 1025
#define TX_PIPELINE_N (TX_PIPELINE_BLOCK_LEN + TX_PIPELINE_IMPULSE_LEN - 1)
#define TX_PIPELINE_KAISER_BETA 5.0f
#define TX_PIPELINE_FS_HZ 96000.0f
#define TX_PIPELINE_BIN_HZ (TX_PIPELINE_FS_HZ / TX_PIPELINE_N) // Fs/N, 46.875Hz here

// ---------------------------------------------------------------------
// IF placement. After the bin rotate, the analog chain takes the
// difference product against bfo_freq (clk1 during TX), which must land
// on xtal_filter_center. What should land there differs by signal:
//
//   CW  - the keyed tone itself, so a key-down carrier is on the dial:
//                 shift = bfo_freq - xtal_filter_center - cw_tone_hz
//         The tone is the live CW pitch (cw.c), not a constant, so the
//         shift is re-derived whenever the pitch moves and the two always
//         cancel - see tx_pipeline_set_if_placement() below.
//   SSB - the suppressed carrier (audio 0 Hz), so audio at a Hz goes out
//         at dial+a (USB) or dial-a (LSB):
//                 shift = bfo_freq - xtal_filter_center
//
// Both sidebands use the same SSB shift: USB rotates its kept positive
// half up onto the carrier point, LSB its kept negative half, and each
// band then extends from that same point in its own direction.
//
// A rotate moves whole bins, so each is rounded to the nearest one: on
// the bench values below, at the default pitch, that is 467 bins
// (21,890.625 Hz) for CW and 482 (22,593.750 Hz) for SSB, which would
// leave the carrier 9.4 Hz and 6.3 Hz low respectively; another CW pitch
// rounds differently, up to half a bin (23.4 Hz) either way
// (tx_pipeline_test.c Case H bounds both). The codec's actual rate scales
// the whole IF too. tx_pipeline_if_error_hz() works out the sum for a
// signal, and radio.c moves clk1 by it at key-down (through sound.c), so
// the carrier lands on the dial.
//
// The two frequencies below are radio.c's compiled-in defaults, used as
// the pipeline's starting placement and by the bench harness (which
// links no hardware code and so has no hw_settings.ini to read). On the
// real radio, sound.c calls tx_pipeline_set_if_placement() with the
// values actually loaded at startup, so a board whose ini differs
// transmits on frequency rather than off by the difference.
#define TX_PIPELINE_BENCH_BFO_FREQ_HZ 40035000          // radio.c's bfo_freq default
#define TX_PIPELINE_BENCH_XTAL_CENTER_HZ 40012400       // radio.c's xtal_filter_center default

#define TX_IF_SHIFT_CW_HZ ((float)(TX_PIPELINE_BENCH_BFO_FREQ_HZ - TX_PIPELINE_BENCH_XTAL_CENTER_HZ - CW_PITCH_HZ))
#define TX_IF_SHIFT_CW_BINS ((int)(TX_IF_SHIFT_CW_HZ / TX_PIPELINE_BIN_HZ + 0.5f))

#define TX_IF_SHIFT_SSB_HZ ((float)(TX_PIPELINE_BENCH_BFO_FREQ_HZ - TX_PIPELINE_BENCH_XTAL_CENTER_HZ))
#define TX_IF_SHIFT_SSB_BINS ((int)(TX_IF_SHIFT_SSB_HZ / TX_PIPELINE_BIN_HZ + 0.5f))

// What the pipeline is building: which sideband the bandpass keeps, and
// which IF shift places it (above). CW and USB both keep the upper
// sideband but anchor different things on the dial.
enum tx_pipeline_signal {
	TX_PIPELINE_CW,  // upper half, the keyed tone on the dial
	TX_PIPELINE_USB, // upper half, carrier on the dial - also DIGITAL
	TX_PIPELINE_LSB, // lower half, carrier on the dial
};

// ---------------------------------------------------------------------
// Peak limiter (ALC). Applies gain min(1, ceiling/envelope) to hold the
// transmit envelope at or below tx_pipeline_set_ceiling()'s value. It
// only ever reduces, so quiet audio transmits quietly; raising the
// average would be a speech compressor, which belongs upstream of this
// file. Envelope means 2*|out_c[i]|, the magnitude of the still-complex
// signal, not the input audio's peak. A constant-envelope signal at or
// below the ceiling - a steady tone, or CW, which is driven at the ceiling
// (below) - never moves the gain. Why each of those: docs/00_intro.md §7, "Setting power".
//
// CW is driven at the ceiling instead (cw_drive), so each element keeps
// cw.c's shape at any POWER; limited, the gain moves on every rise and
// widens the keying sidebands (tx_cw_keying_spectrum.md §5). cw_drive
// follows a new ceiling over TX_CW_DRIVE_SLEW_S, so a POWER change
// mid-element doesn't click.
//
// The output is delayed by TX_ALC_LOOKAHEAD_SAMPLES while the gain is
// computed from the undelayed signal, and attack is rate-limited to
// cross the whole gain range in exactly that window - so the gain has
// reached its target before the peak that needs it is emitted. That
// delay is also the TX path's added latency: 2ms, which shifts the
// transmitted envelope (CW element timing included) without changing
// its shape.
#define TX_ALC_LOOKAHEAD_SAMPLES 192  // 2ms at 96kHz; also the attack time
#define TX_ALC_RELEASE_S 0.25f        // slow enough not to pump in a syllable
#define TX_ALC_METER_DECAY_S 1.0f     // peak-hold decay for the ALC readout
#define TX_ALC_METER_RANGE_DB 20.0f   // dB the meter falls in one decay time
#define TX_CW_DRIVE_SLEW_S 0.02f      // cw_drive's time to cross 0 to 1

struct tx_pipeline {
	struct filter *filt;
	complex float *rotate_scratch; // N-point scratch for the bin rotate, so
	                                // the audio path never mallocs
	// Each sideband's N-point bandpass, designed one-sided
	// (tx_pipeline_retune()); the one the signal needs is copied into
	// filt->fir_coeff. lower_loaded says which is there.
	complex float *upper_coeff;
	complex float *lower_coeff;
	int lower_loaded;
	long block_count; // blocks processed - drives the phase correction in
	                   // tx_pipeline_process_block()

	// Bin rotations for this board, from tx_pipeline_set_if_placement();
	// the TX_IF_SHIFT_*_BINS defaults until then.
	int cw_shift_bins;
	int ssb_shift_bins;

	// Limiter state, all in the audio thread except ceiling (written by
	// whoever sets power) and meter_db (read by whoever reports ALC).
	volatile float ceiling;    // amplitude, (0, 1]; 1.0 = limiter at unity
	float gain;                 // current limiter gain, (0, 1]
	float delay[TX_ALC_LOOKAHEAD_SAMPLES]; // output samples awaiting their gain
	int delay_pos;              // next slot to use; persists across blocks,
	                             // since the block length isn't a multiple
	                             // of the look-ahead
	volatile float meter_db;   // gain reduction in dB, peak-held
	float cw_drive;             // CW's input scale, following ceiling;
	                             // below 0 until the first CW block
};

// Allocates the pipeline and designs its two bandpasses, 300-3000Hz
// above 0Hz (CW, USB) and below it (LSB).
//
// The bandpass selects the sideband itself: each is a one-sided windowed
// design (fft_filter.h's filter_tune()), so the other sideband's audio -
// a real tone's image at -f - is in its stopband. Clearing the unwanted
// bins after a two-sided filter instead would make the filter longer than
// overlap-save allows, and each block would wrap onto itself
// (tx_cw_keying_spectrum.md §9.3).
struct tx_pipeline *tx_pipeline_new(void);

// Redesigns both bandpasses for low_hz..high_hz of audio. Only replaces
// filter coefficients, not the overlap-save state; but it plans FFTs and
// allocates, so not from the audio thread. Currently unused after
// tx_pipeline_new().
int tx_pipeline_retune(struct tx_pipeline *p, float low_hz, float high_hz, float fs_hz);

// Processes one TX_PIPELINE_BLOCK_LEN block of real baseband audio
// (roughly [-1, 1]; the CW tone, the mic, WSJT-X audio or tone_gen.c's
// test tones) into
// TX_PIPELINE_BLOCK_LEN samples of real IF. Unity gain for a steady tone
// in the passband. Must be called with exactly one block per call and
// every block in sequence - the overlap-save history and the phase
// correction both depend on it.
void tx_pipeline_process_block(struct tx_pipeline *p, enum tx_pipeline_signal signal,
                                const float *in, float *out);

// Puts the pipeline back to the state a freshly created one is in, so a
// transmission starts from silence rather than from the tail of the last
// one. Clears the overlap-save history (about a block of the previous
// burst), the limiter's look-ahead delay line and its gain, the ALC
// meter, the block counter the per-block sign flip is derived from, and
// CW's drive, which starts the next transmission at the ceiling.
//
// Keeps the things that describe the radio rather than the signal: the
// filter's passband, the IF placement and the limiter's ceiling all
// survive.
//
// sound.c calls this on the transition into transmit. Cheap enough for
// the audio thread - two memsets, once per burst, not per block - but it
// must not be called mid-transmission, since dropping the history
// mid-stream would break the overlap-save continuity it exists to
// provide.
void tx_pipeline_reset(struct tx_pipeline *p);

// Sets the two bin rotations from this board's actual IF frequencies,
// replacing the compiled-in defaults above. sound.c calls it after
// hw_settings_load() has read bfo_freq and xtal_filter_center, before any
// block is processed, and again whenever the CW pitch changes. Takes plain
// Hz rather than reading radio.c, so tx_pipeline.c keeps linking without
// any hardware code.
//
// cw_tone_hz is the frequency cw.c is actually generating - normally
// CW_PITCH_HZ, but runtime-settable via cw_set_pitch(). The CW rotation is
// (bfo - xtal_center) - cw_tone_hz, so the tone and the shift cancel and a
// key-down carrier lands on the dial whatever the pitch is. Passing a tone
// the pipeline isn't actually being fed transmits off frequency by the
// difference, which is why the pitch moves through radio_set_cw_pitch():
// that updates cw.c and this together, and refuses mid-transmission.
//
// Rejects a placement that isn't physical - the difference must be
// positive and inside the 0-Fs/2 the rotate can express - leaving the
// previous values in place and returning -1, since transmitting at a
// wrong IF is worse than transmitting at the default one.
int tx_pipeline_set_if_placement(struct tx_pipeline *p, int bfo_hz, int xtal_center_hz,
                                  int cw_tone_hz);

// How far above the dial a signal's carrier lands with clk1 at bfo_hz, in
// Hz: the IF the placement in force actually produces, less the
// bfo_hz - xtal_center_hz the analog chain needs. Two things make up the
// difference - the rotation's rounding to whole bins, and rate_ratio, the
// codec's actual rate over the nominal TX_PIPELINE_FS_HZ, which scales
// every frequency the pipeline makes. For TX_PIPELINE_CW the IF is the
// keyed tone plus the CW rotation, so tone_hz is the tone cw.c actually
// generates (its oscillator's quantized frequency, vfo_actual_hz());
// SSB (USB or LSB) has its suppressed carrier at the SSB rotation and
// ignores tone_hz. Raising clk1 by the result moves the carrier down by
// the same amount, onto the dial.
double tx_pipeline_if_error_hz(const struct tx_pipeline *p, enum tx_pipeline_signal signal,
                               int bfo_hz, int xtal_center_hz, double tone_hz,
                               double rate_ratio);

// Sets the limiter's ceiling as an amplitude in (0, 1], where 1.0 is the
// full-scale signal the per-band calibration turns into that band's
// calibrated power. sound.c derives it from hw_settings.ini's power_limit
// and the operator's POWER setting; see hw_settings.h, "TX power limit".
// Out-of-range values clamp to 1.0.
// Safe to call from another thread between blocks.
void tx_pipeline_set_ceiling(struct tx_pipeline *p, float ceiling);

// Current gain reduction in dB (0.0 = not limiting), peak-held and
// decaying over TX_ALC_METER_DECAY_S so a meter can read it. Raw
// per-block values change far faster than anyone can follow.
float tx_pipeline_alc_db(const struct tx_pipeline *p);

void tx_pipeline_free(struct tx_pipeline *p);

#endif /* TX_PIPELINE_H */
