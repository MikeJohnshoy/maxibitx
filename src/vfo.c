// vfo.c
//
// Table-driven numerically controlled oscillators, derived from Farhan's
// vfo.c. The phase is 16 bits (65536 counts a cycle), so a frequency is
// set in steps of sampling_freq/65536 (1.46Hz); output is Q30 (+-2^30), from
// a quarter-wave sine table. vfo_read() gives the sine alone (cw.c's
// sidetone and transmitted tone); vfo_read_iq() cosine and sine together, for
// quadrature mixing (sound.c's fs/4 mixer, rx_audio.c's BFO).
//
// The quarter wave is 16384 phase counts: the table holds sin() at each of
// them and at the quadrant's end, 16385 entries, rounded to the nearest Q30
// step. The other three quadrants are read from it exactly - the second
// mirrored about 16384 counts, the third negated, the fourth both, about
// 49152 - so the only error is that rounding: harmonics and spurs below
// -200dBc. docs/dsp_design_notes/tx_cw_keying_spectrum.md §9.

#include "vfo.h"
#include <math.h>

// One more entry than the quarter wave's 16384 counts, so each quadrant has
// both endpoints of its 90 degrees: entry 16384 is the peak, 2^30.
static int phase_table[MAX_PHASE_COUNT];

// Must match the real ADC capture rate (sound.c's SAMPLE_RATE): it is what
// vfo_start() converts a frequency in Hz to a phase increment with.
int sampling_freq = 96000;

// the only time we call this trig function is when we initialize the table
void vfo_init_phase_table() {
  for (int i = 0; i < MAX_PHASE_COUNT; i++) {
    double d = (M_PI / 2) * ((double)i) / ((double)(MAX_PHASE_COUNT - 1));
    phase_table[i] = (int)lround(sin(d) * 1073741824.0);
  }
}

void vfo_start(struct vfo *v, int frequency_hz, int start_phase) {
  v->phase_increment = (frequency_hz * 65536) / sampling_freq;
  v->phase = start_phase;
  v->freq_hz = frequency_hz;
}

double vfo_actual_hz(int frequency_hz) {
  return (double)((frequency_hz * 65536) / sampling_freq) * sampling_freq / 65536.0;
}

// figure out what quadrant we are in and read the sine value
// for a given phase without advancing (vfo_read() and vfo_read_iq())
static int vfo_lookup(int phase) {
  int i = 0;
  phase &= 0xffff;
  if (phase < 16384)
    i = phase_table[phase];
  else if (phase < 32768)
    i = phase_table[32768 - phase];
  else if (phase < 49152)
    i = -phase_table[phase - 32768];
  else
    i = -phase_table[65536 - phase];
  return i;
}

// the sine alone, for a real-only oscillator
int vfo_read(struct vfo *v) {
  int i = vfo_lookup(v->phase);
  // increment the phase and modulo-65536
  v->phase += v->phase_increment;
  v->phase &= 0xffff;
  return i;
}

// provide both I (cosine) and Q (sine) outputs for quadrature mixing.
// cosine is simply the sine shifted forward by 90 degrees (16384 phase counts).
void vfo_read_iq(struct vfo *v, int *out_i, int *out_q) {
  // I channel = cos(phase) = sin(phase + 90 degrees)
  *out_i = vfo_lookup(v->phase + 16384);
  // Q channel = sin(phase)
  *out_q = vfo_lookup(v->phase);
  // increment the phase and modulo-65536
  v->phase += v->phase_increment;
  v->phase &= 0xffff;
}
