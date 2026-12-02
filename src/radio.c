// radio.c
// The single owner of radio state (radio.h), and the TX/RX transition
// sequence, run on its own worker thread.

#include "radio.h"
#include "radio_hw.h"
#include "si5351.h"
#include "sound.h"
#include "thread_name.h"
#include "cw.h"       // cw_set_pitch() - radio_set_cw_pitch() below
#include "rx_audio.h" // rx_audio_set_demod(), rx_audio_spot() - radio_set_mode(), radio_spot()
#include "cw_decoder.h" // cw_decoder_reset() - decoder_follow() below
#include "hw_settings.h" // hw_settings_tx_allowed() - radio_tx_allowed() below
#include <math.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <time.h>
#include <unistd.h>

int freq_hdr = 7030000;
int in_tx = 0;

// Measured center of this board's crystal filter (~40.0124MHz) - a
// property of the hardware, not a clock setting. RX places its mixing
// product here. Why it's separate from bfo_freq:
// antialias_filter_design.md §3. Overridable in hw_settings.ini, and at
// run time by radio_set_xtal_filter_center() below.
int xtal_filter_center = 40012400;

// clk1 while transmitting - deliberately not xtal_filter_center.
// tx_pipeline.c places a CW waveform at
// bfo_freq - xtal_filter_center - (the keyed tone), so bfo_freq's mixer
// lands the wanted difference product on xtal_filter_center and the sum
// product in the crystal filter's stopband ("BFO at the filter's edge", as
// in sbitx). ~xtal_filter_center + 22.6kHz by calibration, not enforced in
// code: changing it means re-deriving tx_pipeline.h's IF shifts, which
// sound_update_cw_if_placement() does from these two values and the live
// pitch. RX doesn't use it. Overridable in hw_settings.ini.
int bfo_freq = 40035000;
struct vfo lo;

// The codec's actual sample rate, set by its 12 MHz crystal. The software
// reckons every frequency at the nominal 96 kHz; radio_rx_clk1_hz() and
// sound.c's TX clk1 trims make up the difference, so receive reads true
// and transmit lands on the dial. From hw_settings.ini's codec_rate; how
// to measure it: docs/dsp_design_notes/tx_test_tones_and_alc.md,
// "Frequency calibration".
int codec_rate = RADIO_CODEC_RATE_NOMINAL_HZ;

int radio_rx_clk1_hz(void) {
  return xtal_filter_center +
         (int)lround((double)RX_IF_FREQ_HZ * codec_rate / RADIO_CODEC_RATE_NOMINAL_HZ);
}

// RIT: the dialed value and whether it's applied are separate, like a
// rig's RIT knob and ON/OFF button (radio.h). Only ever affects RX's clk2;
// clk1's jobs are fixed offsets from the crystal filter center. Both reset
// by radio_tune_to().
static int rit_offset = 0;
static int rit_enabled = 0;

// What RIT is actually contributing to RX's clk2 right now - 0 whenever
// it's disabled, regardless of what value is still remembered.
static int rit_applied_hz(void) {
  return rit_enabled ? rit_offset : 0;
}

// XIT: the same pair for TX's clk2 (radio.h). Read when a transmission
// starts, so a change mid-transmission waits for the next one.
static int xit_offset = 0;
static int xit_enabled = 0;

// The frequency of the transmission in progress, fixed by radio_set_tx(1)
// before in_tx goes up, so the clocks, the LPF and sound.c's power scale
// all use the one value however XIT moves meanwhile.
static volatile int tx_freq_now = 0;

int radio_tx_freq(void) {
  if (in_tx)
    return tx_freq_now;
  return freq_hdr + (xit_enabled ? xit_offset : 0);
}

// 'Master' RIGHT channel level during TX - the exciter feed
// (sound_set_tx_drive()); LEFT is the local speaker and is never touched
// here. Why 95: docs/00_intro.md §7, "Setting power".
#define TX_MASTER_VOL 95

// The CW decoder learns one sender's timing. When the receiver moves far
// enough that it is probably hearing another station, it starts afresh;
// a small move (tuning onto the same signal) keeps what it learned.
#define DECODER_RETUNE_HZ 300
static int decoder_listen_hz = 0;

static void decoder_follow(int listen_hz) {
  int moved = listen_hz - decoder_listen_hz;
  if (moved > DECODER_RETUNE_HZ || moved < -DECODER_RETUNE_HZ) {
    cw_decoder_reset();
    decoder_listen_hz = listen_hz;
  }
}

void radio_tune_to(uint32_t f) {
  freq_hdr = f;
  // Clear RIT and XIT: an offset from the old frequency means nothing here.
  // (Keeping them across a retune would be equally valid; this rig doesn't.)
  rit_offset = 0;
  rit_enabled = 0;
  xit_offset = 0;
  xit_enabled = 0;
  // clk2 puts f at the crystal filter center. clk1 isn't touched: it's set
  // at startup and changed only by radio_tx_apply().
  si5351bx_setfreq(2, f + xtal_filter_center);
  vfo_start(&lo, RX_IF_FREQ_HZ, lo.phase);
  radio_hw_tune(f); // the band's LPF, on a board whose LPFs are in the RX path
  decoder_follow((int)f);
  rx_audio_spot_reset();
}

void radio_set_rit(int hz) {
  rit_offset = hz;
  // Setting a value implies on (0 = off) - see radio.h. Use
  // radio_set_rit_enabled() to toggle without changing the value.
  rit_enabled = (hz != 0);
  if (!in_tx) {
    si5351bx_setfreq(2, freq_hdr + rit_applied_hz() + xtal_filter_center);
  }
  decoder_follow(freq_hdr + rit_applied_hz());
  rx_audio_spot_reset();
  // In TX: stored only; radio_tx_apply() applies it when RX resumes. TX's
  // own clk2 never includes it.
}

int radio_get_rit(void) {
  return rit_offset;
}

void radio_set_rit_enabled(int on) {
  rit_enabled = on ? 1 : 0;
  if (!in_tx) {
    si5351bx_setfreq(2, freq_hdr + rit_applied_hz() + xtal_filter_center);
  }
  decoder_follow(freq_hdr + rit_applied_hz());
  rx_audio_spot_reset();
}


int radio_rit_enabled(void) {
  return rit_enabled;
}

void radio_set_xit(int hz) {
  xit_offset = hz;
  xit_enabled = (hz != 0);
}

int radio_get_xit(void) {
  return xit_offset;
}

void radio_set_xit_enabled(int on) {
  xit_enabled = on ? 1 : 0;
}

int radio_xit_enabled(void) {
  return xit_enabled;
}

// RADIO_STARTUP_MODE from the start; maxibitx.c's radio_set_mode() call
// brings rx_audio.c into step with it (radio.h).
static enum radio_mode current_mode = RADIO_STARTUP_MODE;

// The AGC speed each group of modes comes back with (radio.h).
enum agc_group { AGC_GROUP_CW, AGC_GROUP_VOICE, AGC_GROUP_DIGITAL };
static enum rx_agc agc_for_group[] = {
  [AGC_GROUP_CW]      = RX_AGC_FAST,
  [AGC_GROUP_VOICE]   = RX_AGC_MEDIUM,
  [AGC_GROUP_DIGITAL] = RX_AGC_SLOW,
};

static enum agc_group agc_group_of(enum radio_mode m) {
  switch (m) {
  case RADIO_MODE_USB:
  case RADIO_MODE_LSB:     return AGC_GROUP_VOICE;
  case RADIO_MODE_DIGITAL: return AGC_GROUP_DIGITAL;
  default:                 return AGC_GROUP_CW;
  }
}

void radio_set_agc(enum rx_agc speed) {
  agc_for_group[agc_group_of(current_mode)] = speed;
  rx_audio_set_agc(speed);
}

enum rx_agc radio_get_agc(void) {
  return agc_for_group[agc_group_of(current_mode)];
}

void radio_set_mode(enum radio_mode m) {
  // Entering CW or CWR from another mode: what the decoder heard before
  // wasn't CW.
  int was_cw = current_mode == RADIO_MODE_CW || current_mode == RADIO_MODE_CWR;
  if ((m == RADIO_MODE_CW || m == RADIO_MODE_CWR) && !was_cw)
    cw_decoder_reset();
  current_mode = m;
  // Keep rx_audio.c's demodulator in step. DIGITAL receives as USB, the
  // FT8/digital convention (sound.c transmits it as USB too). CWR is the
  // only mode whose demodulator differs from its transmit behavior - it
  // transmits exactly as CW (radio.h).
  switch (m) {
  case RADIO_MODE_USB:
  case RADIO_MODE_DIGITAL: rx_audio_set_demod(RX_DEMOD_USB); break;
  case RADIO_MODE_LSB:     rx_audio_set_demod(RX_DEMOD_LSB); break;
  case RADIO_MODE_CWR:     rx_audio_set_demod(RX_DEMOD_CWR); break;
  case RADIO_MODE_CW:
  default:                 rx_audio_set_demod(RX_DEMOD_CW);  break;
  }

  // Stage 3, the narrow CW filter, is in circuit only in CW and CWR; every
  // other mode takes it out and holds it out. A ~300Hz slice around the CW
  // pitch makes USB or LSB voice unreadable, and DIGITAL feeds WSJT-X
  // through rx_audio.c's uac_out tap, downstream of stage 3, where it would
  // hand the decoder a fraction of the ~2.7kHz window FT8 spreads across
  // (docs/dsp_design_notes/rx_uac_out_digital_mode_bandwidth.md §11). The
  // daemon enforces it, not a control panel, because CAT and TCI clients
  // set the mode too. rx_audio.c remembers the operator's own setting and
  // restores it on the way back to CW or CWR.
  rx_audio_inhibit_narrow_filter(m != RADIO_MODE_CW && m != RADIO_MODE_CWR);

  // The AGC speed this mode was last left with.
  rx_audio_set_agc(agc_for_group[agc_group_of(m)]);
}

int radio_set_cw_pitch(int hz) {
  // Refused mid-transmission. The updates below aren't atomic against each
  // other, and a key-down straddling them would transmit the old tone with
  // the new shift (or the reverse) - off frequency by the pitch change for
  // as long as that lasts. Waiting for key-up costs nothing; nobody adjusts
  // pitch while sending.
  if (in_tx) {
    printf("radio: CW pitch change to %d Hz refused while transmitting - "
           "still %d Hz\n", hz, radio_get_cw_pitch());
    return radio_get_cw_pitch();
  }

  // RX first, because it owns which pitches exist: it snaps the request to
  // its filter bank and reports what it actually selected, and that value -
  // not the caller's request - is what the TX side has to match. Handing
  // cw.c the unsnapped request is exactly how the sidetone and the received
  // tone would silently disagree again.
  int pitch = rx_audio_set_narrow_pitch(hz);

  // Then the sidetone, then the shift that cancels it. Order matters:
  // sound_update_cw_if_placement() reads cw_get_pitch(), so the tone has to
  // be set first or the shift gets derived from the old one.
  cw_set_pitch(pitch);
  if (sound_update_cw_if_placement() < 0) {
    // The pitch still applies - this only means the board's bfo_freq and
    // xtal_filter_center give no usable IF, a calibration problem that
    // predates the pitch change. radio_tx_allowed() refuses transmit until
    // a placement succeeds.
    fprintf(stderr, "radio: CW pitch is %d Hz but the TX IF placement was "
                    "refused - check bfo_freq/xtal_filter_center; transmit "
                    "is refused until it is usable\n", pitch);
  }
  printf("radio: CW pitch %d Hz - sidetone, RX BFO, narrow filter and TX IF "
         "shift all moved together\n", pitch);
  return pitch;
}

int radio_get_cw_pitch(void) {
  // rx_audio.c's bank selection is the single source of truth, since cw.c's
  // tone is set from it; radio_set_cw_pitch() is what keeps them equal.
  return rx_audio_get_narrow_pitch();
}

enum radio_mode radio_get_mode(void) {
  return current_mode;
}

int radio_set_xtal_filter_center(int hz) {
  // Refused mid-transmission for the same reason as a pitch change: the TX
  // clk2 and the TX IF shift are both derived from this value, and a
  // transmission straddling the change would carry one old and one new.
  if (in_tx) {
    printf("radio: xtal_filter_center change to %d Hz refused while "
           "transmitting - still %d Hz\n", hz, xtal_filter_center);
    return -1;
  }
  if (hz < RADIO_XTAL_CENTER_MIN_HZ || hz > RADIO_XTAL_CENTER_MAX_HZ) {
    printf("radio: xtal_filter_center %d Hz refused - outside %d..%d Hz\n",
           hz, RADIO_XTAL_CENTER_MIN_HZ, RADIO_XTAL_CENTER_MAX_HZ);
    return -1;
  }

  xtal_filter_center = hz;
  // clk1 first, then clk2: between the two writes the dial sits off the
  // new IF by the size of the step, for the length of one I2C write.
  si5351bx_setfreq(1, radio_rx_clk1_hz());
  si5351bx_setfreq(2, freq_hdr + rit_applied_hz() + xtal_filter_center);

  // No log line on success: a sweep makes dozens of these, and
  // hamlib.c logs each request already.
  if (sound_update_cw_if_placement() < 0)
    printf("radio: xtal_filter_center %d Hz with bfo_freq %d Hz gives no usable "
           "TX IF - transmit is refused until it does\n", hz, bfo_freq);
  return 0;
}

int radio_get_xtal_filter_center(void) {
  return xtal_filter_center;
}

int radio_set_si5351_drive(int ma) {
  if (in_tx)
    return -1;
  if (si5351_get_drive_ma() == ma)
    return 0; // already: no clocks rewritten, nothing logged
  if (si5351_set_drive_ma(ma) < 0)
    return -1;
  si5351bx_setfreq(1, radio_rx_clk1_hz());
  si5351bx_setfreq(2, freq_hdr + rit_applied_hz() + xtal_filter_center);
  if (ma == 8)
    printf("radio: si5351 drive back to 8 mA\n");
  else
    printf("radio: si5351 drive %d mA until restart (the TX power scales were "
           "calibrated at 8 mA)\n", ma);
  return 0;
}

int radio_set_clk1_divider(int div) {
  if (in_tx)
    return -1;
  if (si5351_get_clk1_divider() == div)
    return 0; // already: nothing rewritten, nothing logged
  if (si5351_set_clk1_divider(div) < 0)
    return -1;
  uint32_t f = radio_rx_clk1_hz();
  si5351bx_setfreq(1, f);
  si5351_reset(); // PLL B moves by up to 240 MHz: relock both PLLs
  int used = si5351_clk1_divider_for(f);
  printf("radio: si5351 clk1 on %s divider %d (PLL B %.1f MHz)%s\n",
         div ? "a fixed" : "its automatic", used, (double)f * used / 1e6,
         div ? " until restart" : "");
  return 0;
}

int radio_get_clk1_divider(void) {
  return si5351_clk1_divider_for(radio_rx_clk1_hz());
}

// TX transitions run on this dedicated worker thread rather than
// whatever thread calls radio_set_tx() - see
// docs/dsp_design_notes/interfaces_and_codec_bringup_notes.md §5 (short version: cw.c
// calls radio_set_tx() from the real-time audio thread, which must
// never block on the ~20ms+ PTT/relay/ALSA sequence below).
static pthread_mutex_t tx_mutex = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t tx_cond = PTHREAD_COND_INITIALIZER;
static int tx_pending = 0;    // 1 = worker has a state change to apply
static int tx_pending_on = 0; // the state to apply (1 = TX, 0 = RX)
static pthread_once_t tx_worker_once = PTHREAD_ONCE_INIT;

static int64_t monotonic_ns(void) {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return (int64_t)ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

// When radio_set_tx(1) was last called, for the T/R timing report below.
static _Atomic int64_t tx_requested_ns = 0;

// MAXIBITX_TR_TIMING (sound.h): one line per transmission start, saying
// whether the first TX sample reaches the DAC as RF before or after the
// exciter drive is unmuted - i.e. how much of the first element, if any,
// never makes it to air. Times are from the radio_set_tx(1) call. It covers
// the software sequence only: whatever the T/R switch and PA need after
// TX_LINE is outside it. docs/dsp_design_notes/cw_keyer_design_study.md §8.
static void tr_timing_report(int64_t drive_up_ns) {
  int64_t req = atomic_load(&tx_requested_ns);
  int64_t written, rf_at_dac, queue;
  double drive_ms = (drive_up_ns - req) / 1e6;
  // A block written before this request belongs to an earlier transmission
  // (CAT/network MOX in CW has no TX audio at all): nothing to compare.
  if (!sound_tx_first_block(&written, &rf_at_dac, &queue) || written < req) {
    printf("tr: drive up at +%.1f ms; no TX audio started with this transmission\n",
           drive_ms);
    return;
  }
  double written_ms = (written - req) / 1e6;
  double queue_ms = queue / 1e6;
  double rf_ms = (rf_at_dac - req) / 1e6;
  double margin_ms = rf_ms - drive_ms;
  printf("tr: drive up at +%.1f ms, first TX sample at the DAC at +%.1f ms "
         "(written +%.1f, queue %.1f, pipeline %.1f) -> %s %.1f ms\n",
         drive_ms, rf_ms, written_ms, queue_ms, rf_ms - written_ms - queue_ms,
         margin_ms >= 0 ? "spare" : "CLIPPED", margin_ms >= 0 ? margin_ms : -margin_ms);
}

static void radio_tx_apply(int tx_on) {
  if (tx_on) {
    // Mute RX capture first - before PTT, the relay or the clocks, i.e.
    // before any TX RF exists (see sound_set_rx_capture()). Then clk1 ->
    // bfo_freq and clk2 -> the TX frequency (the dial, plus XIT) +
    // xtal_filter_center. tx_pipeline.c aims the TX waveform at the filter
    // center (ARCHITECTURE.md §10 step 4) to within a bin and the codec's
    // rate; clk1's trim for the mode (sound_tx_clk1_trim_hz()) takes out
    // what is left, so the carrier lands on the dial. CWR transmits as CW.
    // Every TX path - straight key via cw.c, CAT/network MOX - comes
    // through here.
    int tx_freq = radio_tx_freq();
    int cw_mode = current_mode == RADIO_MODE_CW || current_mode == RADIO_MODE_CWR;
    sound_set_rx_capture(0);
    si5351bx_setfreq(1, bfo_freq + sound_tx_clk1_trim_hz(cw_mode));
    si5351bx_setfreq(2, tx_freq + xtal_filter_center);
    // The board's relays and their settling waits (radio_hw.c). A board
    // that cannot transmit refuses here too, behind radio_set_tx()'s own
    // check: nothing has been switched, so put the clocks and capture back
    // and stay in receive.
    if (radio_hw_relays_tx(1, tx_freq) < 0) {
      printf("radio: TX refused by the %s's T/R sequence - staying in receive\n",
             radio_hw_board_name());
      in_tx = 0;
      si5351bx_setfreq(1, radio_rx_clk1_hz());
      si5351bx_setfreq(2, freq_hdr + rit_applied_hz() + xtal_filter_center);
      sound_set_rx_capture(1);
      return;
    }
    // Only 'Master' RIGHT feeds the exciter; LEFT (the local speaker) is
    // never touched here.
    sound_set_tx_drive(TX_MASTER_VOL);
    if (sound_tr_timing_enabled())
      tr_timing_report(monotonic_ns());
  } else {
    sound_set_tx_drive(0);     // mute the exciter feed before the relays move
    radio_hw_relays_tx(0, radio_tx_freq()); // the board's relays back to receive
    // Restore the RX clocks - needed for the straight-key path, which has
    // no radio_tune_to() of its own afterwards. RIT survives TX bursts (only
    // radio_tune_to() clears it), so clk2 re-adds it.
    si5351bx_setfreq(1, radio_rx_clk1_hz());
    si5351bx_setfreq(2, freq_hdr + rit_applied_hz() + xtal_filter_center);
    // Unmute capture only now that the relay has settled, so relay
    // transients never reach the DSP chain. The local speaker needs no
    // restore - TX never touched it.
    sound_set_rx_capture(1);
  }
}

static void *radio_tx_worker(void *arg) {
  thread_name("mx-tr");
  (void)arg;

  for (;;) {
    pthread_mutex_lock(&tx_mutex);
    while (!tx_pending)
      pthread_cond_wait(&tx_cond, &tx_mutex);
    int on = tx_pending_on;
    tx_pending = 0;
    pthread_mutex_unlock(&tx_mutex);

    radio_tx_apply(on);
  }

  return NULL;
}

static void radio_tx_worker_start(void) {
  pthread_t worker;
  pthread_create(&worker, NULL, radio_tx_worker, NULL);
}

// Set by radio_set_tx() when it refuses, drained by radio_tx_refused() -
// see radio.h for why it isn't logged in place. The reason is written
// last and read first, so a reader that sees one sees its frequency.
static volatile int tx_refused_hz = 0;
static _Atomic int tx_refused_why = RADIO_TX_NOT_REFUSED;

enum radio_tx_refusal radio_tx_refused(int *freq_hz) {
  enum radio_tx_refusal why = atomic_exchange(&tx_refused_why, RADIO_TX_NOT_REFUSED);
  *freq_hz = tx_refused_hz;
  return why;
}

int radio_tx_allowed(int freq_hz) {
  return radio_hw_tx_permitted() && sound_tx_if_placed() && hw_settings_tx_allowed(freq_hz);
}

// Which of radio_tx_allowed()'s checks refuses, in the same order.
static enum radio_tx_refusal tx_refusal_reason(int freq_hz) {
  if (!radio_hw_tx_permitted())
    return RADIO_TX_REFUSED_BOARD;
  if (!sound_tx_if_placed())
    return RADIO_TX_REFUSED_IF;
  if (!hw_settings_tx_allowed(freq_hz))
    return RADIO_TX_REFUSED_BAND;
  return RADIO_TX_NOT_REFUSED;
}

// switch between RX and TX
int radio_set_tx(int tx_on) {
  // Only transmitting is gated, on where it would transmit (the dial plus
  // XIT); returning to receive always proceeds.
  int tx_freq = radio_tx_freq();
  if (tx_on && !radio_tx_allowed(tx_freq)) {
    tx_refused_hz = tx_freq;
    atomic_store(&tx_refused_why, tx_refusal_reason(tx_freq));
    return -1;
  }
  if (tx_on && !in_tx)
    tx_freq_now = tx_freq; // before in_tx, which makes radio_tx_freq() return it

  pthread_once(&tx_worker_once, radio_tx_worker_start);

  if (tx_on && sound_tr_timing_enabled())
    atomic_store(&tx_requested_ns, monotonic_ns());

  in_tx = tx_on ? 1 : 0; // set synchronously so other threads' guards
                         // (cw_tx_active(), network MOX) see it at once -
                         // interfaces_and_codec_bringup_notes.md §5

  pthread_mutex_lock(&tx_mutex);
  tx_pending_on = tx_on;
  tx_pending = 1;
  pthread_cond_signal(&tx_cond);
  pthread_mutex_unlock(&tx_mutex);
  return 0;
}

enum radio_spot_result radio_spot(int *moved_hz) {
  if (current_mode != RADIO_MODE_CW && current_mode != RADIO_MODE_CWR)
    return RADIO_SPOT_NOT_CW;
  if (in_tx)
    return RADIO_SPOT_TX;
  double offset;
  switch (rx_audio_spot(&offset)) {
  case RX_SPOT_OK: break;
  case RX_SPOT_NOT_CW: return RADIO_SPOT_NOT_CW;
  case RX_SPOT_NOT_YET: return RADIO_SPOT_NOT_YET;
  default: return RADIO_SPOT_NO_SIGNAL;
  }
  // The station is at the listening frequency (dial + RIT) plus the
  // offset; the dial goes there and RIT is cleared, so the transmitter
  // lands on it. XIT, a deliberate offset, survives the retune.
  int old = freq_hdr;
  int target = freq_hdr + rit_applied_hz() + (int)lround(offset);
  int keep_xit = xit_offset, keep_xit_on = xit_enabled;
  radio_tune_to((uint32_t)target);
  xit_offset = keep_xit;
  xit_enabled = keep_xit_on;
  *moved_hz = target - old;
  printf("radio: SPOT moved the dial %+d Hz to %d Hz\n", target - old, target);
  return RADIO_SPOT_OK;
}
