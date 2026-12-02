// sound.c
// ALSA full-duplex audio thread and WM8731 codec control for maxibitx.
//
// Per ~10.7ms block (PERIOD_FRAMES at 96kHz):
//   capture:  L = RX IF from the crystal filter, R = mic
//   RX:       mix to I/Q, antialias, hand the I/Q to hpsdr_p1.c and
//             iq_stream.c, demodulate via rx_audio.c -> local speaker, and
//             (decimated to 48kHz) -> the USB audio gadget
//   TX:       CW tone, mic, or WSJT-X audio -> tx_pipeline.c -> exciter
//   playback: L = local speaker (RX audio, or TX sidetone/monitor),
//             R = exciter feed

#include "antialias.h"
#include "capture_dump.h"
#include "codec_check.h"
#include "cw.h"
#include "decim48k.h"
#include "hpsdr_p1.h"
#include "hw_settings.h"
#include "iq_stream.h"
#include "radio.h"
#include "radio_hw.h" // radio_hw_tx_settle_ms() - tr_warn_if_clipping()
#include "rx_audio.h"
#include "sound.h"
#include "tci.h"
#include "thread_name.h"
#include "tone_gen.h"
#include "tx_pipeline.h"
#include "upsample48k.h"
#include "usb_gadget.h"
#include <alsa/asoundlib.h>
#include <math.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

/* ------------------------------------------------------------------ */
/*  Constants                                                         */
/* ------------------------------------------------------------------ */
#define SAMPLE_RATE 96000
#define CHANNELS 2         /* stereo: L = RX / R = Mic (capture) */
#define PERIOD_FRAMES 1024 /* frames per period (matches old cfg) */
#define MAX_FRAMES 4096

// WM8731 'Line' is an on/off switch, not a gain (`amixer -c audioinjectorpi sget
// 'Line'` shows cswitch only). The real analog gain is
// RX_CAPTURE_GAIN_PERCENT.
#define RX_LINE_INPUT_ON 1

// 1 while TX mutes RX capture with 'Line' LEFT, the line-input mute; 0 if
// setup_audio_codec() found that switch unusable (sound_set_rx_capture()).
static int rx_mute_by_switch = 1;

// The codec's card as ALSA names it, set by sound_find_codec(): "hw:N" for
// the mixer, "hw:N,0" for the PCM.
static char codec_ctl[16] = "hw:0";
static char codec_pcm[16] = "hw:0,0";

// WM8731 'Capture': the only analog gain ahead of the ADC (there's no RF
// preamp). sound_mixer() maps percent onto the 0-31 raw range; 95 is step
// 29, +9.0 dB (step 23 is 0 dB, 1.5 dB a step). Bench-derived, not a
// final calibration - see
// docs/dsp_design_notes/rx_gain_and_level_calibration.md. rx_clip_check()
// warns if it turns out too hot.
#define RX_CAPTURE_GAIN_PERCENT 95

// WM8731 'Mic' gain for the R (mic) capture channel. A starting midpoint,
// not calibrated - and possibly inert on this board: 'Input Mux' is fixed
// to 'Line', so the mic most likely reaches the ADC on Line-In RIGHT,
// making 'Capture' the real mic level control (see
// sound_set_rx_capture()). Check with `amixer -c audioinjectorpi sget 'Mic'`.
#define MIC_CAPTURE_GAIN_PERCENT 50

// WM8731 'Master' has independent L/R volumes, and here they feed
// different things:
//   L (FRONT_LEFT):  the local speaker/headphone amp - RX audio, and the
//                    TX sidetone/monitor
//   R (FRONT_RIGHT): the mainboard's diode mixer, i.e. the TX exciter feed
// so the two are never set together. L is set once at startup, to this
// value, and never touched again. R is 0 except during TX
// (sound_set_tx_drive(), radio.c's TX_MASTER_VOL). Listening volume is
// rx_audio.c's digital rx_volume (see RX_VOLUME_MAX), upstream of this
// analog stage - which is why this runs wide open: it costs no digital
// headroom.
#define LOCAL_SPEAKER_GAIN_PERCENT 100

/* ------------------------------------------------------------------ */
/*  TX sample scaling - what each constant means, and the bench data  */
/*  behind its value: docs/00_intro.md §7, "From the pipeline to the  */
/*  exciter" and "Setting power"; hw_settings.h for the per-band      */
/*  'scale' calibration table TX_SAMPLE_HEADROOM is anchored against  */
/* ------------------------------------------------------------------ */
#define TX_DRIVE 50
#define TX_SAMPLE_HEADROOM (1000000000.0 / (TX_DRIVE * HW_DEFAULT_TX_SCALE))
#define TX_SAMPLE_CLAMP 2000000000.0 // stay well inside int32 range
#define TX_GAIN_CORRECTION 0.045
// The transmit monitor on the left channel (never reaches the PA),
// deliberately independent of TX_GAIN_CORRECTION; see docs/00_intro.md
// §7, "Setting power". A full-scale sidetone or test tone plays as loud
// as a received signal held at the AGC's level - rx_audio.c's
// AGC_TARGET_AMPLITUDE, change them together - times the volume control
// (rx_audio_volume_gain()), so the volume and mute set both.
#define MONITOR_PEAK_AMPLITUDE 500000000.0
// A host's transmit audio (DIGITAL over the USB gadget, or a TCI
// client's) 20 dB under that: WSJT-X and JTDX send their tones near full
// scale for the whole transmission.
#define DIGITAL_MONITOR_RELATIVE 0.100

// Fixed unit conversion: a raw S32_LE mic sample (full int32 range) to
// tx_pipeline.c's ~[-1,1] input, full scale = 1.0 - the mic counterpart to
// cw_get_sample()'s [-1,1] tone. Not a gain; that's mic_tx_gain below.
#define MIC_TX_INPUT_SCALE (1.0 / 2147483648.0)

// Live mic gain on top of MIC_TX_INPUT_SCALE (see sound.h). A plain
// double, no lock: written by rigctld's thread, read once per block by the
// audio thread - fine for a human-speed control, same as rx_audio.c's
// rx_volume.
#define SOUND_MIC_TX_GAIN_MAX 64.0
// The starting mic gain: with the author's mic and voice it puts speech
// peaks about 3 dB into the limiter, so voice reaches full power without
// touching it (tx_test_tones_and_alc.md, "On the bench, November 2026").
#define SOUND_MIC_TX_GAIN_DEFAULT 2.0
static double mic_tx_gain = SOUND_MIC_TX_GAIN_DEFAULT;

void sound_set_mic_tx_gain(double gain) {
  if (gain < 0.0) gain = 0.0;
  if (gain > SOUND_MIC_TX_GAIN_MAX) gain = SOUND_MIC_TX_GAIN_MAX;
  mic_tx_gain = gain;
}

double sound_get_mic_tx_gain(void) {
  return mic_tx_gain;
}

/* ------------------------------------------------------------------ */
/*  Module state                                                      */
/* ------------------------------------------------------------------ */
static snd_pcm_t *pcm_capture = NULL;
static snd_pcm_t *pcm_playback = NULL;
static pthread_t audio_thread;
static volatile int g_running = 0;

// The shared TX pipeline (tx_pipeline.c): one instance for the process
// lifetime, since its FFTW plans are expensive to build. CW, USB/LSB and
// DIGITAL all use it; only the input source and the signal type differ (see
// audio_loop()).
static struct tx_pipeline *cw_tx_pipeline = NULL;

// The operator's POWER setting, a fraction of hw_settings.ini's
// power_limit (see sound.h). Same no-lock treatment as mic_tx_gain:
// written by rigctld's thread, read once per block. It moves the
// *limiter's ceiling*, never a gain after the limiter - a gain downstream
// could walk past the power limit, which is the one thing that limit
// exists to prevent.
static double tx_power_fraction = 1.0;

void sound_set_tx_power(double fraction) {
  if (fraction < 0.0) fraction = 0.0;
  if (fraction > 1.0) fraction = 1.0;
  tx_power_fraction = fraction;
}

double sound_get_tx_power(void) {
  return tx_power_fraction;
}

// Gain reduction the limiter is applying, in dB, peak-held for a meter.
double sound_get_alc_db(void) {
  return cw_tx_pipeline ? (double)tx_pipeline_alc_db(cw_tx_pipeline) : 0.0;
}

// Re-derives the CW and SSB bin rotations from this board's IF values and
// whatever tone cw.c is currently generating. Called once at startup and
// again after every pitch change or xtal_filter_center change, so the
// shift and the tone always cancel to a carrier on the dial.
//
// Reads cw_get_pitch() rather than taking the pitch as an argument: that
// keeps one source of truth for what is actually being generated, so this
// can't be called with a pitch cw.c doesn't have. Returns -1 if the board's
// values don't give a usable IF, leaving the previous placement alone and
// sound_tx_if_placed() at 0 until a later call succeeds.
static atomic_int tx_if_placed = 1;

// clk1's TX trims for the placement in force (sound_tx_clk1_trim_hz()).
static atomic_int tx_clk1_trim_cw_hz = 0;
static atomic_int tx_clk1_trim_ssb_hz = 0;

int sound_update_cw_if_placement(void) {
  if (!cw_tx_pipeline)
    return 0; // nothing built yet; sound_thread_start() will do it
  int r = tx_pipeline_set_if_placement(cw_tx_pipeline, bfo_freq, xtal_filter_center,
                                       cw_get_pitch());
  atomic_store(&tx_if_placed, r == 0);
  if (r == 0) {
    double ratio = (double)codec_rate / RADIO_CODEC_RATE_NOMINAL_HZ;
    double cw = tx_pipeline_if_error_hz(cw_tx_pipeline, TX_PIPELINE_CW, bfo_freq,
                                        xtal_filter_center, vfo_actual_hz(cw_get_pitch()),
                                        ratio);
    double ssb = tx_pipeline_if_error_hz(cw_tx_pipeline, TX_PIPELINE_USB, bfo_freq,
                                         xtal_filter_center, 0.0, ratio);
    atomic_store(&tx_clk1_trim_cw_hz, (int)lround(cw));
    atomic_store(&tx_clk1_trim_ssb_hz, (int)lround(ssb));
  }
  return r;
}

int sound_tx_clk1_trim_hz(int cw_mode) {
  return atomic_load(cw_mode ? &tx_clk1_trim_cw_hz : &tx_clk1_trim_ssb_hz);
}

int sound_tx_if_placed(void) {
  return atomic_load(&tx_if_placed);
}

/* ------------------------------------------------------------------ */
/*  ALSA mixer helper                                                 */
/* ------------------------------------------------------------------ */
void sound_mixer(char *card_name, char *element, int make_on) {
  long min, max;
  snd_mixer_t *handle;
  snd_mixer_selem_id_t *sid;

  snd_mixer_open(&handle, 0);
  snd_mixer_attach(handle, card_name);
  snd_mixer_selem_register(handle, NULL, NULL);
  snd_mixer_load(handle);

  snd_mixer_selem_id_alloca(&sid);
  snd_mixer_selem_id_set_index(sid, 0);
  snd_mixer_selem_id_set_name(sid, element);
  snd_mixer_elem_t *elem = snd_mixer_find_selem(handle, sid);

  if (!elem) {
    // Say so: a misspelled or absent element would otherwise turn every call
    // below into a silent no-op. sound_mixer_dump() shows what an element
    // actually supports.
    fprintf(stderr,
            "sound_mixer: '%s' not found on %s (check `amixer -c audioinjectorpi scontrols`)\n",
            element, card_name);
    snd_mixer_close(handle);
    return;
  }

  // Independent ifs, not else-if: one ALSA simple element can have both a
  // switch and a volume (e.g. 'Master'), and each needs setting.
  if (snd_mixer_selem_has_playback_switch(elem))
    snd_mixer_selem_set_playback_switch_all(elem, make_on != 0);
  if (snd_mixer_selem_has_capture_switch(elem))
    snd_mixer_selem_set_capture_switch_all(elem, make_on != 0);
  if (snd_mixer_selem_has_playback_volume(elem)) {
    snd_mixer_selem_get_playback_volume_range(elem, &min, &max);
    snd_mixer_selem_set_playback_volume_all(elem, make_on * max / 100);
  }
  if (snd_mixer_selem_has_capture_volume(elem)) {
    snd_mixer_selem_get_capture_volume_range(elem, &min, &max);
    snd_mixer_selem_set_capture_volume_all(elem, make_on * max / 100);
  }
  if (snd_mixer_selem_is_enumerated(elem))
    snd_mixer_selem_set_enum_item(elem, 0, make_on);

  snd_mixer_close(handle);
}

// Diagnostic: prints an element's capabilities and current values - a way
// to check what a control really supports on a given board, since a wrong
// name or an unexpected capability otherwise fails silently. Not called
// in normal operation; it opens its own mixer handle, so it's safe to call
// from anywhere while debugging.
void sound_mixer_dump(char *card_name, char *element) {
  snd_mixer_t *handle;
  snd_mixer_selem_id_t *sid;

  snd_mixer_open(&handle, 0);
  snd_mixer_attach(handle, card_name);
  snd_mixer_selem_register(handle, NULL, NULL);
  snd_mixer_load(handle);

  snd_mixer_selem_id_alloca(&sid);
  snd_mixer_selem_id_set_index(sid, 0);
  snd_mixer_selem_id_set_name(sid, element);
  snd_mixer_elem_t *elem = snd_mixer_find_selem(handle, sid);

  if (!elem) {
    fprintf(stderr, "sound_mixer_dump: '%s' not found on %s\n", element, card_name);
    snd_mixer_close(handle);
    return;
  }

  fprintf(stderr,
          "sound_mixer_dump: %s/%s - playback_volume=%d playback_switch=%d "
          "capture_volume=%d capture_switch=%d enumerated=%d\n",
          card_name, element, snd_mixer_selem_has_playback_volume(elem),
          snd_mixer_selem_has_playback_switch(elem),
          snd_mixer_selem_has_capture_volume(elem),
          snd_mixer_selem_has_capture_switch(elem),
          snd_mixer_selem_is_enumerated(elem));

  if (snd_mixer_selem_has_playback_volume(elem)) {
    long min, max, val_l = -1, val_r = -1;
    snd_mixer_selem_get_playback_volume_range(elem, &min, &max);
    snd_mixer_selem_get_playback_volume(elem, SND_MIXER_SCHN_FRONT_LEFT, &val_l);
    snd_mixer_selem_get_playback_volume(elem, SND_MIXER_SCHN_FRONT_RIGHT, &val_r);
    fprintf(stderr, "  playback volume: L=%ld R=%ld (range %ld-%ld)\n",
            val_l, val_r, min, max);
  }
  if (snd_mixer_selem_has_playback_switch(elem)) {
    int val = -1;
    snd_mixer_selem_get_playback_switch(elem, SND_MIXER_SCHN_FRONT_LEFT, &val);
    fprintf(stderr, "  playback switch: %s\n", val ? "on" : "off");
  }

  snd_mixer_close(handle);
}

// Sets one channel of a playback-volume element (sound_mixer() sets both).
// Needed for 'Master', whose L and R feed different things (see
// LOCAL_SPEAKER_GAIN_PERCENT). Warns and does nothing if the element has
// no playback volume.
static void sound_mixer_channel(char *card_name, char *element,
                                 snd_mixer_selem_channel_id_t channel,
                                 int percent) {
  long min, max;
  snd_mixer_t *handle;
  snd_mixer_selem_id_t *sid;

  snd_mixer_open(&handle, 0);
  snd_mixer_attach(handle, card_name);
  snd_mixer_selem_register(handle, NULL, NULL);
  snd_mixer_load(handle);

  snd_mixer_selem_id_alloca(&sid);
  snd_mixer_selem_id_set_index(sid, 0);
  snd_mixer_selem_id_set_name(sid, element);
  snd_mixer_elem_t *elem = snd_mixer_find_selem(handle, sid);

  if (!elem) {
    fprintf(stderr, "sound_mixer_channel: '%s' not found on %s\n", element, card_name);
    snd_mixer_close(handle);
    return;
  }

  if (snd_mixer_selem_has_playback_volume(elem)) {
    snd_mixer_selem_get_playback_volume_range(elem, &min, &max);
    snd_mixer_selem_set_playback_volume(elem, channel, percent * max / 100);
  } else {
    fprintf(stderr,
            "sound_mixer_channel: '%s' on %s has no playback volume - "
            "per-channel level not applied\n",
            element, card_name);
  }

  snd_mixer_close(handle);
}

// The capture-side counterpart of sound_mixer_channel(), for 'Capture',
// whose L (RX) and R (mic) channels must be set independently (see
// sound_set_rx_capture()). Warns if the element rejects a per-channel
// write, since a ganged register would defeat the point.
static void sound_mixer_capture_channel(char *card_name, char *element,
                                          snd_mixer_selem_channel_id_t channel,
                                          int percent) {
  long min, max;
  snd_mixer_t *handle;
  snd_mixer_selem_id_t *sid;

  snd_mixer_open(&handle, 0);
  snd_mixer_attach(handle, card_name);
  snd_mixer_selem_register(handle, NULL, NULL);
  snd_mixer_load(handle);

  snd_mixer_selem_id_alloca(&sid);
  snd_mixer_selem_id_set_index(sid, 0);
  snd_mixer_selem_id_set_name(sid, element);
  snd_mixer_elem_t *elem = snd_mixer_find_selem(handle, sid);

  if (!elem) {
    fprintf(stderr, "sound_mixer_capture_channel: '%s' not found on %s\n", element, card_name);
    snd_mixer_close(handle);
    return;
  }

  if (snd_mixer_selem_has_capture_volume(elem)) {
    snd_mixer_selem_get_capture_volume_range(elem, &min, &max);
    int err = snd_mixer_selem_set_capture_volume(elem, channel, percent * max / 100);
    if (err < 0) {
      fprintf(stderr,
              "sound_mixer_capture_channel: '%s' on %s rejected a per-channel "
              "capture write (%s) - this control may be a single shared/ganged "
              "register rather than independent L/R; check `amixer -c audioinjectorpi sget "
              "'%s'` before trusting per-channel capture behavior here\n",
              element, card_name, snd_strerror(err), element);
    }
  } else {
    fprintf(stderr,
            "sound_mixer_capture_channel: '%s' on %s has no capture volume - "
            "per-channel level not applied\n",
            element, card_name);
  }

  snd_mixer_close(handle);
}

// Sets one channel of an element's capture switch - for 'Line', the
// WM8731's per-channel line-input mute (LINMUTE/RINMUTE). Returns 0, or -1
// if the element is missing, has no capture switch, or has one switch for
// both channels (which would take the mic down with it); the caller falls
// back to the volume.
static int sound_mixer_capture_switch(const char *card_name, const char *element,
                                      snd_mixer_selem_channel_id_t channel, int on) {
  snd_mixer_t *handle;
  snd_mixer_selem_id_t *sid;
  int result = -1;

  snd_mixer_open(&handle, 0);
  snd_mixer_attach(handle, card_name);
  snd_mixer_selem_register(handle, NULL, NULL);
  snd_mixer_load(handle);

  snd_mixer_selem_id_alloca(&sid);
  snd_mixer_selem_id_set_index(sid, 0);
  snd_mixer_selem_id_set_name(sid, element);
  snd_mixer_elem_t *elem = snd_mixer_find_selem(handle, sid);

  if (elem && snd_mixer_selem_has_capture_switch(elem) &&
      !snd_mixer_selem_has_capture_switch_joined(elem) &&
      snd_mixer_selem_set_capture_switch(elem, channel, on != 0) == 0)
    result = 0;

  snd_mixer_close(handle);
  return result;
}

/* ------------------------------------------------------------------ */
/*  Codec hardware setup - barebones WM8731 init                      */
/* ------------------------------------------------------------------ */
int sound_find_codec(void) {
  int card = snd_card_get_index(SOUND_CODEC_CARD_ID);
  if (card < 0) {
    char present[256] = "";
    size_t used = 0;
    for (int c = -1; snd_card_next(&c) == 0 && c >= 0;) {
      char *name = NULL;
      if (snd_card_get_name(c, &name) == 0 && used < sizeof(present)) {
        int n = snprintf(present + used, sizeof(present) - used, "%scard %d %s",
                         used ? ", " : "", c, name);
        if (n > 0)
          used += (size_t)n;
      }
      free(name);
    }
    fprintf(stderr, "sound: no '%s' sound card - is dtoverlay=audioinjector-wm8731-audio "
                    "in /boot/firmware/config.txt? Cards present: %s\n",
            SOUND_CODEC_CARD_ID, used ? present : "none");
    return -1;
  }
  snprintf(codec_ctl, sizeof(codec_ctl), "hw:%d", card);
  snprintf(codec_pcm, sizeof(codec_pcm), "hw:%d,0", card);
  printf("sound: codec is card %d ('%s')\n", card, SOUND_CODEC_CARD_ID);
  return card;
}

const char *sound_codec_pcm(void) {
  return codec_pcm;
}

void setup_audio_codec(void) {
  sound_mixer(codec_ctl, "Input Mux",
              0); // 'Line In' (bench-confirmed)
  sound_mixer(codec_ctl, "Line", RX_LINE_INPUT_ON); // un-mutes the line path (a switch)
  sound_mixer(codec_ctl, "Capture", RX_CAPTURE_GAIN_PERCENT); // both channels; afterwards only
                                                            // L changes (sound_set_rx_capture())
  sound_mixer(codec_ctl, "Mic", MIC_CAPTURE_GAIN_PERCENT); // possibly inert - see its #define

  // 'Master' L (local speaker) is set once, here. R (exciter feed) starts
  // muted and is raised only during TX - see LOCAL_SPEAKER_GAIN_PERCENT.
  sound_set_local_monitor(LOCAL_SPEAKER_GAIN_PERCENT);
  sound_mixer_channel(codec_ctl, "Master", SND_MIXER_SCHN_FRONT_RIGHT, 0);

  sound_mixer(codec_ctl, "Output Mixer HiFi", 1);
  sound_mixer(codec_ctl, "Output Mixer Line Bypass", 0);
  sound_mixer(codec_ctl, "Output Mixer Mic Sidetone", 0);

  // Say now how TX will mute RX capture, by trying it: setting 'Line' LEFT
  // to the on it already is changes nothing if it works.
  if (sound_mixer_capture_switch(codec_ctl, "Line", SND_MIXER_SCHN_FRONT_LEFT, 1) == 0) {
    printf("sound: TX mutes RX capture with the line-input mute ('Line' LEFT)\n");
  } else {
    rx_mute_by_switch = 0;
    printf("sound: 'Line' has no separate LEFT capture switch - TX will turn "
           "'Capture' LEFT down to its minimum instead, which only attenuates\n");
  }
}

// Mute/restore RX capture around a TX burst. radio.c's radio_tx_apply()
// mutes it before any TX RF exists and restores it once the relay has
// settled, protecting the ADC from TX energy
// (rx_gain_and_level_calibration.md §8).
//
// With the codec's line-input mute ('Line' LEFT, LINMUTE): the ADC's left
// input is cut off, not just turned down. 'Capture' at its minimum is still
// -34.5 dB, through which the radio's own transmission shows plainly in
// the I/Q during TX (rx_gain_and_level_calibration.md §8). 'Capture' keeps
// its RX gain throughout. If that switch isn't usable (setup_audio_codec()
// says so), 'Capture' LEFT is turned down instead.
//
// LEFT channel only either way: the mic reaches the ADC on the RIGHT
// channel, so muting both would silence USB/LSB TX audio
// (ARCHITECTURE.md §10 step 8).
void sound_set_rx_capture(int enable) {
  if (rx_mute_by_switch &&
      sound_mixer_capture_switch(codec_ctl, "Line", SND_MIXER_SCHN_FRONT_LEFT, enable) == 0)
    return;
  sound_mixer_capture_channel(codec_ctl, "Capture", SND_MIXER_SCHN_FRONT_LEFT,
                               enable ? RX_CAPTURE_GAIN_PERCENT : 0);
}

// Sets 'Master' LEFT only - the local speaker (see
// LOCAL_SPEAKER_GAIN_PERCENT). Called once at startup; public so a future
// physical volume control can use it.
void sound_set_local_monitor(int percent) {
  sound_mixer_channel(codec_ctl, "Master", SND_MIXER_SCHN_FRONT_LEFT, percent);
}

// Sets 'Master' RIGHT only - the exciter feed. radio_tx_apply() sets
// TX_MASTER_VOL for TX and 0 as the relay drops. Never touches LEFT, so
// there's nothing to restore after TX.
void sound_set_tx_drive(int percent) {
  sound_mixer_channel(codec_ctl, "Master", SND_MIXER_SCHN_FRONT_RIGHT, percent);
}

/* ------------------------------------------------------------------ */
/*  ALSA PCM helpers                                                  */
/* ------------------------------------------------------------------ */
// Opens dev for dir with a ring buffer of `periods` periods, and reports
// the buffer size the driver actually granted through *buffer_frames (it
// may round). NULL on failure.
static snd_pcm_t *open_pcm(const char *dev, snd_pcm_stream_t dir, int periods,
                           snd_pcm_uframes_t *buffer_frames) {
  snd_pcm_t *pcm = NULL;
  int err;

  if ((err = snd_pcm_open(&pcm, dev, dir, 0)) < 0) {
    fprintf(stderr, "sound: cannot open %s (%s): %s\n", dev,
            dir == SND_PCM_STREAM_CAPTURE ? "capture" : "playback", snd_strerror(err));
    return NULL;
  }

  snd_pcm_hw_params_t *hw;
  snd_pcm_hw_params_alloca(&hw);
  snd_pcm_hw_params_any(pcm, hw);

  snd_pcm_hw_params_set_access(pcm, hw, SND_PCM_ACCESS_RW_INTERLEAVED);
  snd_pcm_hw_params_set_format(pcm, hw, SND_PCM_FORMAT_S32_LE);
  snd_pcm_hw_params_set_channels(pcm, hw, CHANNELS);

  unsigned int rate = SAMPLE_RATE;
  snd_pcm_hw_params_set_rate_near(pcm, hw, &rate, 0);

  snd_pcm_uframes_t period = PERIOD_FRAMES;
  snd_pcm_hw_params_set_period_size_near(pcm, hw, &period, 0);

  snd_pcm_uframes_t buffer = period * (snd_pcm_uframes_t)periods;
  snd_pcm_hw_params_set_buffer_size_near(pcm, hw, &buffer);

  if ((err = snd_pcm_hw_params(pcm, hw)) < 0) {
    fprintf(stderr, "sound: hw_params failed (%s): %s\n",
            dir == SND_PCM_STREAM_CAPTURE ? "capture" : "playback", snd_strerror(err));
    snd_pcm_close(pcm);
    return NULL;
  }

  printf("sound: opened %s %s @ %u Hz, period %lu, buffer %lu (%.1f ms)\n", dev,
         dir == SND_PCM_STREAM_CAPTURE ? "capture" : "playback", rate, (unsigned long)period,
         (unsigned long)buffer, 1000.0 * (double)buffer / rate);

  if (buffer_frames)
    *buffer_frames = buffer;
  return pcm;
}

// Capture keeps four periods whatever playback uses: its depth is only
// headroom against a late read, since snd_pcm_readi() returns as soon as
// one period is in, so it adds nothing to any latency.
#define CAPTURE_PERIODS 4

// Playback buffer depth, in periods. The loop keeps this buffer primed
// full, so (periods - 1) periods, less the processing time, sit queued
// ahead of every block written - which is what the local sidetone waits
// behind, and also how late the loop can run before the DAC underruns.
// Four by default. MAXIBITX_PLAYBACK_PERIODS=2..8 overrides it, for
// measuring that trade on a given board: fewer periods is less sidetone
// latency and less margin. docs/dsp_design_notes/cw_keyer_design_study.md §7.
#define PLAYBACK_PERIODS_DEFAULT 4
#define PLAYBACK_PERIODS_MIN 2 // one period can never be refilled in time
#define PLAYBACK_PERIODS_MAX 8

static int playback_periods(void) {
  const char *v = getenv("MAXIBITX_PLAYBACK_PERIODS");
  if (!v || !*v)
    return PLAYBACK_PERIODS_DEFAULT;
  char *end;
  long n = strtol(v, &end, 10);
  if (*end != '\0' || n < PLAYBACK_PERIODS_MIN || n > PLAYBACK_PERIODS_MAX) {
    fprintf(stderr,
            "sound: MAXIBITX_PLAYBACK_PERIODS='%s' is not %d-%d - using %d\n", v,
            PLAYBACK_PERIODS_MIN, PLAYBACK_PERIODS_MAX, PLAYBACK_PERIODS_DEFAULT);
    return PLAYBACK_PERIODS_DEFAULT;
  }
  printf("sound: MAXIBITX_PLAYBACK_PERIODS=%ld - playback buffer is %ld periods\n", n, n);
  return (int)n;
}

/* Recover from an ALSA xrun/suspend. Returns 0 on success. Callers must
 * stop retrying if it still fails (docs/08_troubleshooting_and_bringup.md).
 * drop()+prepare() is the fallback for when prepare() alone isn't
 * enough. */
static int xrun_recover(snd_pcm_t *pcm, int err) {
  if (err == -EPIPE) { /* underrun / overrun */
    err = snd_pcm_prepare(pcm);
    if (err < 0) {
      snd_pcm_drop(pcm);
      err = snd_pcm_prepare(pcm);
    }
  } else if (err == -ESTRPIPE) { /* suspended */
    while ((err = snd_pcm_resume(pcm)) == -EAGAIN)
      usleep(10000);
    if (err < 0)
      err = snd_pcm_prepare(pcm);
  }
  return err;
}

/* ------------------------------------------------------------------ */
/*  xrun flood tracking                                                */
/* ------------------------------------------------------------------ */
//
// Rate-limits "xrun, recovering" logging and adds a one-time hint plus a
// short breather once a flood is detected - a flood here means the
// device itself isn't stuck (recovery keeps "succeeding"), just that an
// ordinary-priority audio thread can't keep up with real time. See
// docs/08_troubleshooting_and_bringup.md "Audio thread xruns" for the
// full failure mode and the SCHED_FIFO fix.
#define XRUN_FLOOD_WINDOW_NS 1000000000LL /* 1 second */
#define XRUN_FLOOD_THRESHOLD 10          /* xruns within the window = "flooding" */

// Since start, for rigctld's \radio_status (sound_get_health()). The
// audio thread counts; an interface thread reads.
static atomic_uint xruns_capture, xruns_playback;
static atomic_uint clip_episodes;
static atomic_int clip_last_hz;

struct xrun_tracker {
  int count;
  struct timespec window_start;
  int hint_shown;
};

// Nanoseconds from a to b. 64-bit, since a long is 32 bits on a 32-bit OS
// and overflows past about 2.1 s.
static int64_t ns_between(const struct timespec *a, const struct timespec *b) {
  return (int64_t)(b->tv_sec - a->tv_sec) * 1000000000LL + (b->tv_nsec - a->tv_nsec);
}

static void xrun_note(struct xrun_tracker *t, const char *label) {
  struct timespec now;
  clock_gettime(CLOCK_MONOTONIC, &now);

  int64_t elapsed_ns = ns_between(&t->window_start, &now);
  if (t->count == 0 || elapsed_ns > XRUN_FLOOD_WINDOW_NS || elapsed_ns < 0) {
    t->window_start = now;
    t->count = 0;
  }
  t->count++;

  if (t->count <= XRUN_FLOOD_THRESHOLD) {
    fprintf(stderr, "sound: xrun, recovering (%s)\n", label);
    return;
  }

  if (!t->hint_shown) {
    fprintf(stderr,
            "sound: xrun flood on %s (>%d/sec) - each individual recovery "
            "is succeeding, so the device isn't stuck; the audio thread "
            "simply isn't keeping up with real time. If the startup log "
            "showed \"failed to set audio thread to SCHED_FIFO\", that is "
            "almost certainly why - grant real-time scheduling, e.g. "
            "'sudo setcap cap_sys_nice,cap_dac_override+ep ./maxibitx' "
            "(what 'make' runs), run as root, or "
            "raise the rtprio limit for this user via "
            "/etc/security/limits.d. Backing off and continuing to retry "
            "rather than spinning at full rate.\n",
            label, XRUN_FLOOD_THRESHOLD);
    t->hint_shown = 1;
  }
  usleep(20000); /* breather so this loop isn't itself pegging a core */
}

/* ------------------------------------------------------------------ */
/*  IQ mixing                                                         */
/* ------------------------------------------------------------------ */
// Clip guard on the raw ADC sample - the one signal RX_CAPTURE_GAIN_PERCENT
// acts on directly. Logs only the rising edge of a clip. Costs one fabs()
// and one compare per sample. See rx_gain_and_level_calibration.md §7.
// clip_episodes counts clips at least a second (96,000 samples) after the
// last, so a station clipping on every peak counts once.
static int rx_clipping = 0;
static long samples_since_clip = 96000;

static void rx_clip_check(double rf) {
  int clipped_now = fabs(rf) >= 0.999;
  if (clipped_now) {
    if (samples_since_clip >= 96000) {
      atomic_fetch_add_explicit(&clip_episodes, 1, memory_order_relaxed);
      atomic_store_explicit(&clip_last_hz, freq_hdr, memory_order_relaxed);
    }
    samples_since_clip = 0;
  } else if (samples_since_clip < 96000) {
    samples_since_clip++;
  }
  if (clipped_now && !rx_clipping) {
    fprintf(stderr,
            "sound: *** CLIPPING *** freq=%d capture=%d%% - RF front "
            "end is overdriving the ADC, consider lowering "
            "RX_CAPTURE_GAIN_PERCENT\n",
            freq_hdr, RX_CAPTURE_GAIN_PERCENT);
  }
  rx_clipping = clipped_now;
}

void sound_get_health(struct sound_health *h) {
  h->xruns_capture = atomic_load_explicit(&xruns_capture, memory_order_relaxed);
  h->xruns_playback = atomic_load_explicit(&xruns_playback, memory_order_relaxed);
  h->clips = atomic_load_explicit(&clip_episodes, memory_order_relaxed);
  h->last_clip_hz = atomic_load_explicit(&clip_last_hz, memory_order_relaxed);
}

static void sound_process(int32_t *input_rx, int32_t *input_mic, int32_t *output_speaker,
                          int32_t *output_tx, int n_samples) {
  static double i_samples[4096];
  static double q_samples[4096];
  static int vfo_ready = 0;
  // Antialias filter state per rail (antialias.c), persistent across blocks.
  static struct antialias_state aa_i;
  static struct antialias_state aa_q;
  // 96kHz -> 48kHz decimation of the demodulated audio for the USB audio
  // gadget (usb_uac_decimation_design.md). hpsdr_p1.c and iq_stream.c get
  // the native 96kHz I/Q.
  static struct decim48k_state dec_audio;
  // rx_audio_process()'s uac_out tap (post-AGC, pre-volume), still at 96kHz.
  static double uac_audio[4096];

  (void)input_mic;
  if (n_samples > 4096)
    n_samples = 4096;

  if (!vfo_ready) {
    vfo_init_phase_table();
    // this init only matters if sound_process() is ever called before
    // main()'s own startup vfo_start()/radio_tune_to()
    vfo_start(&lo, RX_IF_FREQ_HZ, 0);
    vfo_ready = 1;
  }

  for (int n = 0; n < n_samples; n++) {
    int32_t s = input_rx[n];
    int lo_i, lo_q;
    vfo_read_iq(&lo, &lo_i, &lo_q);

    double rf = (double)s / 2147483648.0;
    rx_clip_check(rf);

    // Mix to I/Q. The result is spectrally inverted (a station +d Hz above
    // dial lands at -d); consumers compensate - see rx_audio.c's
    // RX_IQ_SPECTRUM_INVERTED.
    i_samples[n] = rf * ((double)lo_i / 1073741824.0);
    q_samples[n] = rf * ((double)lo_q / 1073741824.0);

    // Antialias lowpass per rail (antialias_filter_design.md): removes the
    // self-image near +-48kHz without touching the crystal filter passband.
    i_samples[n] = antialias_apply(&aa_i, i_samples[n]);
    q_samples[n] = antialias_apply(&aa_q, q_samples[n]);
  }

  // Each I/Q consumer gets its own copy; any subset may be active.
  hpsdr_send_iq(i_samples, q_samples, n_samples);
  iq_stream_send(i_samples, q_samples, n_samples);
  tci_push_iq(i_samples, q_samples, n_samples);

  // Demodulate: output_speaker gets the local speaker audio, uac_audio the
  // same audio before rx_volume. output_tx stays silent here; audio_loop()
  // drives the exciter.
  rx_audio_process(i_samples, q_samples, n_samples, output_speaker, uac_audio);
  memset(output_tx, 0, n_samples * sizeof(int32_t));

  // The USB audio gadget and TCI run at 48kHz; decim48k_apply() yields a
  // sample on every other call.
  static double audio_48k[2048];
  int n_48k = 0;
  for (int n = 0; n < n_samples; n++) {
    double out_audio;
    if (decim48k_apply(&dec_audio, uac_audio[n], &out_audio)) {
      uac_push_audio_rx(out_audio);
      audio_48k[n_48k++] = out_audio;
    }
  }
  tci_push_audio_rx(audio_48k, n_48k);
}

/* ------------------------------------------------------------------ */
/*  Per-block compute timing                                          */
/* ------------------------------------------------------------------ */
//
// Per-block timing of the audio loop's phases (read, process, write, and
// the whole loop period, which should sit at 10.667ms), summarized every
// 5s. Always measured (it's cheap); printed only when MAXIBITX_LOOP_TIMING
// is set. Used to trace the startup xrun flood (ARCHITECTURE.md §10 step
// 7 follow-ups).
#define BLOCK_TIMING_WINDOW_NS 5000000000LL /* 5 seconds */
#define BLOCK_PERIOD_BUDGET_MS (1000.0 * PERIOD_FRAMES / SAMPLE_RATE) /* 10.667ms */

struct phase_stats {
  int64_t sum_ns;
  int64_t max_ns;
  int count;
};

static void phase_note(struct phase_stats *p, int64_t elapsed_ns) {
  p->sum_ns += elapsed_ns;
  if (elapsed_ns > p->max_ns)
    p->max_ns = elapsed_ns;
  p->count++;
}

static void phase_reset(struct phase_stats *p) {
  p->sum_ns = 0;
  p->max_ns = 0;
  p->count = 0;
}

static void phase_print(const struct phase_stats *p, const char *label) {
  double avg_ms = p->count ? (p->sum_ns / (double)p->count) / 1e6 : 0.0;
  double max_ms = p->max_ns / 1e6;
  fprintf(stderr, "  %-8s avg=%.3fms max=%.3fms (n=%d)\n", label, avg_ms, max_ms, p->count);
}

struct loop_timing_tracker {
  struct phase_stats read, process, write, period;
  struct timespec window_start;
  struct timespec last_loop_top;
  int started;
};

// Whether MAXIBITX_LOOP_TIMING is set. Cached, since this runs every block.
/* ------------------------------------------------------------------ */
/*  T/R timing instrumentation                                         */
/* ------------------------------------------------------------------ */
//
// Records when each transmission's first TX block goes out and when its
// first sample reaches the DAC as RF, for radio.c's TX worker to set
// against the moment it unmutes the exciter drive (sound.h). Off unless
// MAXIBITX_TR_TIMING is set, so the audio path is untouched normally.
//
// TX pipeline delay, for a sample entering tx_pipeline_process_block() to
// leave it: the linear-phase FIR's group delay plus the limiter's look-ahead.
#define TX_PIPELINE_DELAY_FRAMES ((TX_PIPELINE_IMPULSE_LEN - 1) / 2 + TX_ALC_LOOKAHEAD_SAMPLES)

// For tr_warn_if_clipping() below, both measured on a Pi 4 with
// MAXIBITX_TR_TIMING: the audio loop's processing time before each write
// (the playback queue is the buffer less one period less this), and the
// TX-up sequence's own time apart from its deliberate relay wait - two mixer calls,
// two Si5351 writes and the worker's wake-up. A slower board has more of
// both, so on a Pi Zero 2W the estimate below errs on the hopeful side.
#define TR_EST_PROCESS_MS 3.1
#define TR_EST_TX_UP_MS 7.0

// Warns at start-up when this playback depth and the board's relay wait
// (radio_hw_tx_settle_ms(): ext_ptt_delay_ms on the sBitx) together mean
// the first keyed sample of a transmission will reach the DAC before the
// TX-up sequence has unmuted the exciter drive - i.e. the start of every
// transmission's first element is lost. Silent on a board that cannot
// transmit.
// Sidetone and RF share the playback queue, so a shorter buffer that
// speeds up the sidetone also shortens that head start.
// docs/dsp_design_notes/cw_keyer_design_study.md §8.
static void tr_warn_if_clipping(snd_pcm_uframes_t playback_buffer) {
  double frame_ms = 1000.0 / SAMPLE_RATE;
  double queue_ms = ((double)playback_buffer - PERIOD_FRAMES) * frame_ms - TR_EST_PROCESS_MS;
  double rf_ms = queue_ms + TX_PIPELINE_DELAY_FRAMES * frame_ms;
  int settle_ms = radio_hw_tx_settle_ms();
  double drive_ms = settle_ms + TR_EST_TX_UP_MS;
  if (!radio_hw_tx_permitted() || rf_ms >= drive_ms)
    return;
  fprintf(stderr,
          "sound: WARNING - with a %.0f ms playback buffer and a %d ms relay wait, the first "
          "~%.0f ms of each transmission's first element will not reach the air: RF gets to "
          "the DAC ~%.0f ms after TX is requested, but the exciter drive is only up after "
          "~%.0f ms. Use a longer buffer (MAXIBITX_PLAYBACK_PERIODS), or on an sBitx "
          "ext_ptt_delay_ms=0 if nothing is connected to EXT_PTT. MAXIBITX_TR_TIMING=1 "
          "measures it.\n",
          playback_buffer * frame_ms, settle_ms, drive_ms - rf_ms, rf_ms, drive_ms);
}

// Written by the audio thread once per transmission start, read by the TX
// worker ~20ms later. written_ns is stored last and loaded first, so a
// reader that sees it also sees the other two.
static _Atomic int64_t tr_rf_at_dac_ns = 0;
static _Atomic int64_t tr_queue_ns = 0;
static _Atomic int64_t tr_written_ns = 0;

int sound_tr_timing_enabled(void) {
  static int cached = -1;
  if (cached < 0) {
    const char *v = getenv("MAXIBITX_TR_TIMING");
    cached = (v && *v) ? 1 : 0;
  }
  return cached;
}

int sound_tx_first_block(int64_t *written_ns, int64_t *rf_at_dac_ns, int64_t *queue_ns) {
  int64_t w = atomic_load_explicit(&tr_written_ns, memory_order_acquire);
  if (w == 0)
    return 0;
  *written_ns = w;
  *rf_at_dac_ns = atomic_load_explicit(&tr_rf_at_dac_ns, memory_order_relaxed);
  *queue_ns = atomic_load_explicit(&tr_queue_ns, memory_order_relaxed);
  return 1;
}

// Called by the audio thread immediately before writing the first TX block
// of a transmission.
static void tr_note_first_tx_block(void) {
  snd_pcm_sframes_t delay = 0;
  if (snd_pcm_delay(pcm_playback, &delay) < 0)
    delay = 0;
  struct timespec now;
  clock_gettime(CLOCK_MONOTONIC, &now);
  int64_t now_ns = (int64_t)now.tv_sec * 1000000000LL + now.tv_nsec;
  int64_t queue_ns = (int64_t)delay * 1000000000LL / SAMPLE_RATE;
  int64_t pipeline_ns = (int64_t)TX_PIPELINE_DELAY_FRAMES * 1000000000LL / SAMPLE_RATE;
  atomic_store_explicit(&tr_rf_at_dac_ns, now_ns + queue_ns + pipeline_ns, memory_order_relaxed);
  atomic_store_explicit(&tr_queue_ns, queue_ns, memory_order_relaxed);
  atomic_store_explicit(&tr_written_ns, now_ns, memory_order_release);
}

static int loop_timing_should_print(void) {
  static int cached = -1;
  if (cached < 0) {
    const char *v = getenv("MAXIBITX_LOOP_TIMING");
    cached = (v && *v) ? 1 : 0;
  }
  return cached;
}

// Call once per loop iteration, before snd_pcm_readi(). Records the
// previous iteration's read/process/write durations (-1 = not applicable,
// e.g. write with no pcm_playback) and this iteration's period, then
// prints and resets once per BLOCK_TIMING_WINDOW_NS.
static void loop_timing_note(struct loop_timing_tracker *t, int64_t read_ns,
                              int64_t process_ns, int64_t write_ns) {
  struct timespec now;
  clock_gettime(CLOCK_MONOTONIC, &now);

  if (!t->started) {
    t->window_start = now;
    t->last_loop_top = now;
    t->started = 1;
    return; // no previous top-of-loop timestamp yet to measure a period against
  }

  int64_t period_ns = ns_between(&t->last_loop_top, &now);
  t->last_loop_top = now;

  if (read_ns >= 0)
    phase_note(&t->read, read_ns);
  if (process_ns >= 0)
    phase_note(&t->process, process_ns);
  if (write_ns >= 0)
    phase_note(&t->write, write_ns);
  phase_note(&t->period, period_ns);

  int64_t elapsed_window_ns = ns_between(&t->window_start, &now);
  if (elapsed_window_ns >= BLOCK_TIMING_WINDOW_NS && t->period.count > 0) {
    if (loop_timing_should_print()) {
      fprintf(stderr,
              "sound: loop timing over last %ds (budget %.3fms/block period):\n",
              (int)(BLOCK_TIMING_WINDOW_NS / 1000000000LL), BLOCK_PERIOD_BUDGET_MS);
      phase_print(&t->read, "read");
      phase_print(&t->process, "process");
      phase_print(&t->write, "write");
      phase_print(&t->period, "period");
    }
    phase_reset(&t->read);
    phase_reset(&t->process);
    phase_reset(&t->write);
    phase_reset(&t->period);
    t->window_start = now;
  }
}

/* ------------------------------------------------------------------ */
/*  Audio thread - capture -> sound_process() -> playback             */
/* ------------------------------------------------------------------ */
static void *audio_loop(void *arg) {
  thread_name("mx-audio");
  (void)arg;

  int32_t cap_buf[MAX_FRAMES * CHANNELS];
  int32_t rx_buf[MAX_FRAMES];
  int32_t mic_buf[MAX_FRAMES];
  int32_t spk_buf[MAX_FRAMES];
  int32_t tx_buf[MAX_FRAMES];
  int32_t play_buf[MAX_FRAMES * CHANNELS]; // WM8731 DAC: L local audio, R exciter

  static struct xrun_tracker capture_xrun = {0};
  static struct xrun_tracker playback_xrun = {0};
  static struct loop_timing_tracker loop_timing = {0};

  while (g_running) {
    struct timespec t_read0, t_read1;
    clock_gettime(CLOCK_MONOTONIC, &t_read0);
    snd_pcm_sframes_t frames = snd_pcm_readi(pcm_capture, cap_buf, PERIOD_FRAMES);
    clock_gettime(CLOCK_MONOTONIC, &t_read1);
    int64_t read_ns = ns_between(&t_read0, &t_read1);
    if (frames < 0) {
      xrun_note(&capture_xrun, "capture");
      atomic_fetch_add_explicit(&xruns_capture, 1, memory_order_relaxed);
      codec_check_gap(); // frames lost: the check's 128-sample phase with them
      if (xrun_recover(pcm_capture, (int)frames) < 0) {
        fprintf(stderr, "sound: capture recovery failed\n");
        break;
      }
      continue;
    }

    int n = (int)frames;
    if (n > MAX_FRAMES)
      n = MAX_FRAMES;
    capture_dump_block(cap_buf, n); // the raw capture, when asked (SIGUSR1)
    // the codec's sampling state, at start-up; the right channel is the
    // quiet mic line in receive (codec_check.h)
    codec_check_block(cap_buf, n, CHANNELS, !in_tx && !cw_tx_active());

    for (int i = 0; i < n; i++) {
      rx_buf[i] = cap_buf[i * 2];
      mic_buf[i] = cap_buf[i * 2 + 1];
    }

    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    sound_process(rx_buf, mic_buf, spk_buf, tx_buf, n);
    clock_gettime(CLOCK_MONOTONIC, &t1);
    int64_t process_ns = ns_between(&t0, &t1);

    // Once per audio block - takes the key's edges since the last capture,
    // manages the CW keying burst's hang timer, and asserts/releases PTT via
    // radio_set_tx() (see cw.c). Runs every iteration, TX or not: the edges
    // are placed against t_read1, and the key's state has to follow them
    // whether or not this block transmits.
    cw_poll_key((int64_t)t_read1.tv_sec * 1000000000LL + t_read1.tv_nsec, n);

    // Feed pcm_playback every block, TX or not, not just during a CW
    // burst - see docs/08_troubleshooting_and_bringup.md for why
    // (ALSA underrun detection is tied to the hardware clock, not to
    // whether writei() is called).
    int64_t write_ns = -1; // stays -1 (not counted) if pcm_playback is NULL
    struct timespec t_write0, t_write1;
    if (pcm_playback) {
      clock_gettime(CLOCK_MONOTONIC, &t_write0);
      // TX when the key/mic PTT is down (cw_tx_active()), or when in_tx is set
      // in DIGITAL - that mode's PTT is CAT-only, and cw_poll_key() ignores the
      // key GPIO there - or with the test-tone generator on, which any PTT
      // source keys, or in USB/LSB/DIGITAL when a TCI client keyed with its own
      // audio (tci.h). The mic PTT, if down, keeps the mic.
      int tone_on = tone_gen_get_mode() != TONE_GEN_OFF;
      enum radio_mode mode_now = radio_get_mode();
      int tci_audio = tci_tx_audio_owned() && mode_now != RADIO_MODE_CW &&
                      mode_now != RADIO_MODE_CWR && !cw_tx_active();
      int tx_audio_active =
          cw_tx_active() || (in_tx && (mode_now == RADIO_MODE_DIGITAL || tone_on || tci_audio));
      if (!(tx_audio_active && tci_audio && !tone_on)) // not reading it this block
        tci_tx_audio_idle();

      // Clear the pipeline's carried state when a transmission starts, so
      // the first block is filtered against silence rather than against
      // the tail of the previous burst, and the limiter doesn't open a new
      // burst still holding the last one's gain reduction. Only on the
      // transition in - calling it mid-transmission would break the
      // overlap-save continuity it exists to keep (tx_pipeline.h).
      static int tx_audio_was_active = 0;
      int first_tx_block = tx_audio_active && !tx_audio_was_active;
      if (first_tx_block)
        tx_pipeline_reset(cw_tx_pipeline);
      tx_audio_was_active = tx_audio_active;

      if (tx_audio_active) {
        // Per-band calibrated scale (see the TX_SAMPLE_HEADROOM
        // comment above) - looked up once per block, not per
        // sample. radio_tx_freq(): where this transmission is, XIT included.
        double band_scale = hw_settings_tx_scale(radio_tx_freq());
        double amp = TX_SAMPLE_HEADROOM * TX_DRIVE * band_scale * TX_GAIN_CORRECTION;

        // The limiter's ceiling, as an amplitude: POWER's fraction of the
        // power limit, itself a percentage of the band's calibrated power
        // (hw_settings.h, "TX power limit"). sqrt because power goes as
        // amplitude squared. Set
        // per block - one sqrt at block rate - so a POWER change takes
        // effect without any handshake with this thread.
        tx_pipeline_set_ceiling(cw_tx_pipeline,
                                (float)(sqrt(tx_power_fraction) * hw_settings_power_ratio()));

        // This block's TX audio: tx_pipeline.c's input, and the local
        // sidetone/monitor below. The pipeline needs exactly TX_PIPELINE_BLOCK_LEN
        // new samples per call. Sized MAX_FRAMES like the other buffers; n never
        // exceeds it.
        static double tx_audio_buf[MAX_FRAMES];
        static float tx_pipe_in[TX_PIPELINE_BLOCK_LEN];
        static float tx_pipe_out[TX_PIPELINE_BLOCK_LEN];
        // DIGITAL: 48kHz gadget audio -> 96kHz. Persistent, since the upsampler
        // carries filter history.
        static struct upsample48k_state tx_upsampler;
        static double tx_audio_48k[MAX_FRAMES / 2 + 1];

        enum radio_mode tx_mode = mode_now;
        enum tx_pipeline_signal signal = TX_PIPELINE_CW;
        // The local speaker's level for this source, before the volume.
        double monitor_peak = MONITOR_PEAK_AMPLITUDE;

        if (tone_on) {
          // Test tones replace the mode's own source; the sideband still
          // follows the mode (tone_gen.h). In CW and CWR the single tone is
          // the CW pitch, which the CW shift lands on the dial: TUNE puts
          // its carrier where a key-down would go.
          int cw_mode = tx_mode == RADIO_MODE_CW || tx_mode == RADIO_MODE_CWR;
          tone_gen_set_single_hz(cw_mode ? (double)cw_get_pitch() : TONE_GEN_SINGLE_HZ);
          for (int i = 0; i < n; i++)
            tx_audio_buf[i] = tone_gen_sample();
          signal = (tx_mode == RADIO_MODE_LSB) ? TX_PIPELINE_LSB
                   : cw_mode                    ? TX_PIPELINE_CW
                                                : TX_PIPELINE_USB;
        } else if (tx_mode == RADIO_MODE_CW || tx_mode == RADIO_MODE_CWR) {
          // cw_get_sample() owns the envelope advance for this sample -
          // must be called exactly once per real audio sample (its
          // envelope timing depends on elapsed samples, not on how the
          // pipeline below batches them).
          // CWR transmits exactly as CW: a key-down carrier lands on the
          // dial whichever side the pipeline keeps (radio.h).
          for (int i = 0; i < n; i++)
            tx_audio_buf[i] = cw_get_sample();
          signal = TX_PIPELINE_CW;
        } else if (tx_mode == RADIO_MODE_DIGITAL || tci_audio) {
          // A TCI client's audio, or WSJT-X's from the USB gadget - both
          // 48kHz, upsampled 2x; ceil(n/2) inputs cover n outputs.
          int need_48k = (n + 1) / 2;
          int got_48k = tci_audio ? tci_pull_audio_tx(tx_audio_48k, need_48k)
                                  : uac_pull_audio_tx(tx_audio_48k, need_48k);
          int out_idx = 0;
          for (int i = 0; i < need_48k; i++) {
            // Past what the host sent (WSJT-X not running, or a gap), feed
            // silence rather than skip, keeping the filter history continuous.
            double in_sample = (i < got_48k) ? tx_audio_48k[i] : 0.0;
            double out2[2];
            upsample48k_apply(&tx_upsampler, in_sample, out2);
            if (out_idx < n)
              tx_audio_buf[out_idx++] = out2[0];
            if (out_idx < n)
              tx_audio_buf[out_idx++] = out2[1];
          }
          // DIGITAL is always USB (the FT8/digital convention); TCI audio
          // in USB or LSB follows the mode.
          signal = (tx_mode == RADIO_MODE_LSB) ? TX_PIPELINE_LSB : TX_PIPELINE_USB;
          monitor_peak = MONITOR_PEAK_AMPLITUDE * DIGITAL_MONITOR_RELATIVE;
        } else {
          // USB/LSB: mic audio, through the fixed unit conversion and the
          // live mic gain. (cw_poll_key() only asserts TX for CW, USB and
          // LSB, so this branch is exactly USB/LSB.)
          double mic_gain = MIC_TX_INPUT_SCALE * mic_tx_gain;
          for (int i = 0; i < n; i++)
            tx_audio_buf[i] = mic_buf[i] * mic_gain;
          signal = (tx_mode == RADIO_MODE_LSB) ? TX_PIPELINE_LSB : TX_PIPELINE_USB;
          // No monitor of the mic: with the speaker near an open mic it
          // feeds back, as on most rigs with their monitor off.
          monitor_peak = 0.0;
        }
        monitor_peak *= rx_audio_volume_gain();

        if (n == TX_PIPELINE_BLOCK_LEN) {
          for (int i = 0; i < TX_PIPELINE_BLOCK_LEN; i++)
            tx_pipe_in[i] = (float)tx_audio_buf[i];
          tx_pipeline_process_block(cw_tx_pipeline, signal, tx_pipe_in, tx_pipe_out);
        } else {
          // n equals TX_PIPELINE_BLOCK_LEN (== PERIOD_FRAMES) in normal
          // operation; this only fires on an abnormal short read. A
          // wrong-size block would misalign the pipeline's overlap-save
          // history for every later block, so skip it and send silence to
          // the exciter. The local monitor is unaffected.
          memset(tx_pipe_out, 0, sizeof(tx_pipe_out));
          // Logged once, in case the negotiated period itself differs.
          static int warned = 0;
          if (!warned) {
            fprintf(stderr,
                    "sound: TX block size %d != %d (tx_pipeline's fixed "
                    "block length) - skipping tx_pipeline until this "
                    "resolves, local monitor unaffected (further "
                    "occurrences not logged)\n",
                    n, TX_PIPELINE_BLOCK_LEN);
            warned = 1;
          }
        }

        for (int i = 0; i < n; i++) {
          // R: exciter feed, at the wattmeter-calibrated amplitude.
          // tx_pipeline.c is unity-gain for a steady tone, so
          // TX_GAIN_CORRECTION's CW calibration carries over
          // (tx_power_calibration.md §8). USB/LSB speech hasn't been
          // checked on a wattmeter yet.
          double raw_tx = (i < TX_PIPELINE_BLOCK_LEN ? tx_pipe_out[i] : 0.0f) * amp;
          if (raw_tx > TX_SAMPLE_CLAMP)
            raw_tx = TX_SAMPLE_CLAMP;
          if (raw_tx < -TX_SAMPLE_CLAMP)
            raw_tx = -TX_SAMPLE_CLAMP;

          // L: local monitor - CW sidetone, a test tone or the host's
          // transmit audio, at monitor_peak (silent for the mic). Never
          // reaches the PA.
          double raw_side = tx_audio_buf[i] * monitor_peak;
          if (raw_side > TX_SAMPLE_CLAMP)
            raw_side = TX_SAMPLE_CLAMP;
          if (raw_side < -TX_SAMPLE_CLAMP)
            raw_side = -TX_SAMPLE_CLAMP;

          play_buf[i * 2] = (int32_t)raw_side;
          play_buf[i * 2 + 1] = (int32_t)raw_tx;
        }
      } else if (!in_tx) {
        // RX: demodulated audio on the local speaker; R (exciter) silent.
        for (int i = 0; i < n; i++) {
          play_buf[i * 2] = spk_buf[i];
          play_buf[i * 2 + 1] = 0;
        }
      } else {
        // TX without key/mic PTT, not DIGITAL and no test tone (e.g.
        // CAT/network MOX in CW/USB/LSB): silence rather than RX audio.
        memset(play_buf, 0, (size_t)n * 2 * sizeof(int32_t));
      }
      if (first_tx_block && sound_tr_timing_enabled())
        tr_note_first_tx_block();
      snd_pcm_sframes_t wframes = snd_pcm_writei(pcm_playback, play_buf, n);
      if (wframes < 0) {
        // On unrecoverable failure, disable playback rather than stop RX
        // too (docs/08_troubleshooting_and_bringup.md).
        xrun_note(&playback_xrun, "playback");
        atomic_fetch_add_explicit(&xruns_playback, 1, memory_order_relaxed);
        if (xrun_recover(pcm_playback, (int)wframes) < 0) {
          fprintf(stderr, "sound: playback recovery failed - disabling local "
                          "audio and TX output (restart maxibitx to "
                          "retry)\n");
          snd_pcm_close(pcm_playback);
          pcm_playback = NULL;
        }
      }
      clock_gettime(CLOCK_MONOTONIC, &t_write1);
      write_ns = ns_between(&t_write0, &t_write1);
    }

    loop_timing_note(&loop_timing, read_ns, process_ns, write_ns);
  }

  // Nothing will poll the key or release TX from here on (cw.h).
  cw_audio_stopped();
  return NULL;
}

// The radio's state, for capture_dump.c's console line with each file.
static void describe_for_capture(char *out, int max) {
  static const char *const modes[] = {"CW", "CWR", "USB", "LSB", "DIGI"};
  enum radio_mode m = radio_get_mode();
  snprintf(out, (size_t)max, "%d Hz %s%s, crystal filter centre %d Hz", freq_hdr,
           (unsigned)m < 5 ? modes[m] : "?", in_tx ? " (TX)" : "", xtal_filter_center);
}

/* ------------------------------------------------------------------ */
/*  Public API                                                        */
/* ------------------------------------------------------------------ */
int sound_thread_start(const char *device_name) {
  const char *dev = device_name ? device_name : codec_pcm;

  // SIGUSR1 writes a second of the raw capture to /tmp (capture_dump.h)
  if (capture_dump_init("/tmp", SAMPLE_RATE, CHANNELS) == 0)
    capture_dump_set_describer(describe_for_capture);
  else
    printf("sound: raw-capture dump unavailable\n");

  pcm_capture = open_pcm(dev, SND_PCM_STREAM_CAPTURE, CAPTURE_PERIODS, NULL);
  if (!pcm_capture)
    return -1;

  // Playback carries the local speaker and the exciter feed. Not fatal if
  // it fails: audio_loop() checks pcm_playback, so RX still runs, just
  // without local audio or TX.
  snd_pcm_uframes_t playback_buffer = 0;
  pcm_playback = open_pcm(dev, SND_PCM_STREAM_PLAYBACK, playback_periods(), &playback_buffer);
  if (!pcm_playback) {
    printf("sound: playback unavailable - no local audio or TX\n");
  }

  // Create the TX pipeline before priming playback below - see there.
  cw_tx_pipeline = tx_pipeline_new();

  // Place the TX IF from this board's own values, which hw_settings_load()
  // has already read (maxibitx.c runs it before any of this). Without
  // this the pipeline keeps tx_pipeline.h's compiled-in defaults, which
  // are right for this board but wrong for one whose ini differs.
  if (sound_update_cw_if_placement() < 0) {
    fprintf(stderr,
            "sound: bfo_freq (%d) and xtal_filter_center (%d) don't give a "
            "usable TX IF - transmit is refused\n",
            bfo_freq, xtal_filter_center);
  } else {
    printf("sound: TX IF placed from bfo_freq - xtal_filter_center = %d Hz, "
           "CW tone %d Hz; clk1 trimmed %+d Hz for CW, %+d Hz for SSB\n",
           bfo_freq - xtal_filter_center, cw_get_pitch(), sound_tx_clk1_trim_hz(1),
           sound_tx_clk1_trim_hz(0));
  }

  if (pcm_playback) {
    // Prime playback with a full buffer of silence immediately before the
    // audio thread starts. Nothing slow (like tx_pipeline_new()'s FFTW
    // planning) may run between priming and pthread_create(), or the buffer
    // drains and the first periods underrun - the cause of the startup xrun
    // flood (ARCHITECTURE.md §10 step 7 follow-ups).
    // Filled to the size open_pcm() says was granted, not the size asked
    // for, so a driver that rounds still starts full.
    int32_t silence[PERIOD_FRAMES * CHANNELS] = {0};
    snd_pcm_uframes_t primed = 0;
    while (primed < playback_buffer) {
      snd_pcm_uframes_t chunk = playback_buffer - primed;
      if (chunk > PERIOD_FRAMES)
        chunk = PERIOD_FRAMES;
      if (snd_pcm_writei(pcm_playback, silence, chunk) < 0)
        break;
      primed += chunk;
    }
    printf("sound: primed playback with %lu frames of silence\n", (unsigned long)primed);
    tr_warn_if_clipping(playback_buffer);
  }

  g_running = 1;

  // Real-time priority, requested up front via pthread_attr_t so
  // pthread_create() fails fast if unavailable rather than silently
  // falling back later - see docs/08_troubleshooting_and_bringup.md
  // for why the audio thread needs SCHED_FIFO. Not fatal if it fails;
  // warns once and retries with default scheduling.
  pthread_attr_t attr;
  pthread_attr_init(&attr);
  pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED);
  pthread_attr_setschedpolicy(&attr, SCHED_FIFO);
  struct sched_param sch = {.sched_priority = sched_get_priority_max(SCHED_FIFO)};
  pthread_attr_setschedparam(&attr, &sch);

  int rc = pthread_create(&audio_thread, &attr, audio_loop, NULL);
  if (rc != 0) {
    fprintf(stderr,
            "sound: WARNING - failed to set audio thread to SCHED_FIFO (%s). "
            "Falling back to normal scheduling.\n",
            strerror(rc));
    rc = pthread_create(&audio_thread, NULL, audio_loop, NULL);
  }
  pthread_attr_destroy(&attr);

  if (rc != 0) {
    fprintf(stderr, "sound: pthread_create failed\n");
    snd_pcm_close(pcm_capture);
    pcm_capture = NULL;
    g_running = 0;
    return -1;
  }

  printf("sound: running (%s)\n", dev);

  // Checks that the codec didn't start with its sample timing patterned
  // (ghosts on every signal), and restarts its interface if it did
  if (codec_check_start(codec_check_wm8731_restart) != 0)
    printf("sound: codec start-up check unavailable\n");
  return 0;
}

void sound_thread_stop(void) {
  if (!g_running)
    return;

  g_running = 0;
  pthread_join(audio_thread, NULL);

  if (pcm_capture) {
    snd_pcm_drop(pcm_capture);
    snd_pcm_close(pcm_capture);
  }
  if (pcm_playback) {
    snd_pcm_drop(pcm_playback);
    snd_pcm_close(pcm_playback);
  }
  pcm_capture = pcm_playback = NULL;

  if (cw_tx_pipeline) {
    tx_pipeline_free(cw_tx_pipeline);
    cw_tx_pipeline = NULL;
  }

  printf("sound: stopped\n");
}
