// hw_settings.c
//
// Reader for data/hw_settings.ini. It reads sbitx's file format, so 'cal'
// (the si5351 reference), 'bfo_freq' and the per-band 'scale' table carry
// over; 'xtal_filter_center' and the other keys hw_settings.h lists are
// maxibitx's own. All are board-specific measurements or choices, not
// source-code constants. 'sbitx_version' names the radio board, and is
// required: maxibitx.c will not start without it
// (radio_hw_select_board()). Other keys the file leaves out take their
// compiled-in defaults.

#include "hw_settings.h"
#include "si5351.h" // si5351_set_calibration() - the "cal" key below
#include "radio.h"
#include "tci.h" // TCI_DEFAULT_PORT, TCI_DEFAULT_MAX_CLIENTS
#include <ctype.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

#define HW_SETTINGS_PATH "data/hw_settings.ini"

struct tx_band_scale tx_band_scales[HW_MAX_TX_BANDS];
int tx_band_scale_count = 0;

int tx_power_limit_pct = HW_DEFAULT_POWER_LIMIT_PCT;
int tx_ext_ptt_delay_ms = HW_DEFAULT_EXT_PTT_DELAY_MS;
int key_debounce_ms = HW_DEFAULT_KEY_DEBOUNCE_MS;
int tci_port = TCI_DEFAULT_PORT;
int tci_max_clients = TCI_DEFAULT_MAX_CLIENTS;
char tci_bind[64] = "";
char sbitx_version[32] = "";
int hw_i2c_bus = -1;

// Section state while scanning the file. [tx_band] sections are read, and
// [tcxo]'s 'cal'; other sections are recognized (so their key=value lines
// aren't mistaken for top-level keys) and read past.
enum hw_section { HW_SECTION_TOP, HW_SECTION_TCXO, HW_SECTION_TX_BAND, HW_SECTION_OTHER };

// Keys that only take effect above the first [section] ('cal' also in
// [tcxo]). One written further down - most easily by appending it to the end
// of the file, which is inside the last [tx_band] - would otherwise be
// skipped without a word.
static int is_top_level_key(const char *key) {
  static const char *const keys[] = { "bfo_freq", "xtal_filter_center", "power_limit",
                                      "full_scale_power", "max_power", "ext_ptt_delay_ms",
                                      "key_debounce_ms",
                                      "tci_port", "tci_max_clients", "tci_bind",
                                      "sbitx_version", "i2c_bus", "cal" };
  for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); i++)
    if (!strcmp(key, keys[i]))
      return 1;
  return 0;
}

double hw_settings_power_ratio(void) {
  return sqrt(tx_power_limit_pct / 100.0);
}

// The [tx_band] section being read: which of its three keys have been seen.
// Its entry is committed when the section ends, in whatever order they
// came, and a section that ends without all three is reported rather than
// dropped silently.
enum { BAND_F_START = 1, BAND_F_STOP = 2, BAND_SCALE = 4, BAND_ALL = 7 };
static int band_open = 0; // inside a [tx_band] that has an entry slot
static int band_keys = 0; // BAND_* seen in it
static int band_number = 0; // its place among the file's [tx_band]s, from 1

static void band_close(void) {
  if (!band_open)
    return;
  band_open = 0;
  struct tx_band_scale *b = &tx_band_scales[tx_band_scale_count];
  if (band_keys == BAND_ALL && b->scale > 0.0 && b->f_stop > b->f_start) {
    tx_band_scale_count++;
    return;
  }
  char missing[48] = "";
  if (!(band_keys & BAND_F_START))
    strcat(missing, " f_start");
  if (!(band_keys & BAND_F_STOP))
    strcat(missing, " f_stop");
  if (!(band_keys & BAND_SCALE))
    strcat(missing, " scale");
  printf("init: [tx_band] number %d in %s (f_start=%d) %s%s - transmit is refused in it\n",
         band_number, HW_SETTINGS_PATH, b->f_start,
         missing[0] ? "has no usable" : "has a zero scale or f_stop not above f_start",
         missing);
}

void hw_settings_load(void) {
  tx_band_scale_count = 0;
  band_open = 0;
  band_number = 0;
  sbitx_version[0] = '\0';
  hw_i2c_bus = -1;
  tx_power_limit_pct = HW_DEFAULT_POWER_LIMIT_PCT;
  int limit_given = 0;
  // The older watt pair (hw_settings.h, "TX power limit"): 0 until read.
  double old_full_scale_w = 0.0, old_max_w = 0.0;

  FILE *f = fopen(HW_SETTINGS_PATH, "r");
  if (!f) {
    printf("init: %s not found\n", HW_SETTINGS_PATH);
    return;
  }
  printf("init: %s found, reading calibration settings\n", HW_SETTINGS_PATH);

  enum hw_section section = HW_SECTION_TOP;
  char line[256];

  while (fgets(line, sizeof(line), f)) {
    char *p = line;
    while (isspace((unsigned char)*p))
      p++;

    if (*p == '#' || *p == '\0' || *p == '\n')
      continue; // comment or blank line

    if (*p == '[') {
      char name[32];
      if (sscanf(p, "[%31[^]]]", name) == 1) {
        band_close();
        if (!strcmp(name, "tx_band")) {
          section = HW_SECTION_TX_BAND;
          band_number++;
          if (tx_band_scale_count < HW_MAX_TX_BANDS) {
            memset(&tx_band_scales[tx_band_scale_count], 0, sizeof(tx_band_scales[0]));
            band_open = 1;
            band_keys = 0;
          } else {
            printf("init: %s has more than %d [tx_band] sections, "
                   "ignoring the rest\n",
                   HW_SETTINGS_PATH, HW_MAX_TX_BANDS);
          }
        } else if (!strcmp(name, "tcxo")) {
          section = HW_SECTION_TCXO; // where sbitx's own file puts 'cal'
        } else {
          section = HW_SECTION_OTHER;
        }
      }
      continue;
    }

    char key[64];
    long value;
    char text[64];
    // tci_bind and sbitx_version are the keys whose values aren't numbers
    if (sscanf(p, " %63[^= \t] = %63s", key, text) == 2 &&
        (!strcmp(key, "tci_bind") || !strcmp(key, "sbitx_version"))) {
      if (section != HW_SECTION_TOP) {
        printf("init: %s in %s is inside a [section], so it is ignored - move it above "
               "the first [section]\n", key, HW_SETTINGS_PATH);
      } else if (!strcmp(key, "tci_bind")) {
        memcpy(tci_bind, text, sizeof(tci_bind));
        printf("init: tci_bind loaded from %s: %s\n", HW_SETTINGS_PATH, tci_bind);
      } else {
        memcpy(sbitx_version, text, sizeof(sbitx_version) - 1); // text is NUL-terminated
        sbitx_version[sizeof(sbitx_version) - 1] = '\0';
        printf("init: sbitx_version loaded from %s: %s\n", HW_SETTINGS_PATH, sbitx_version);
      }
      continue;
    }
    // Lines that look like an attempt at naming the board, for the message
    // maxibitx.c prints when sbitx_version is missing.
    if (sscanf(p, " %63[^= \t] =", key) == 1 && section == HW_SECTION_TOP) {
      if (!strcmp(key, "hw"))
        printf("init: %s has zbitx's hw= key, which maxibitx doesn't read - it needs an "
               "sbitx_version line\n", HW_SETTINGS_PATH);
      else if (strstr(key, "version") || strstr(key, "sbitx"))
        printf("init: %s has a key \"%s\" that maxibitx doesn't read - a misspelling of "
               "sbitx_version?\n", HW_SETTINGS_PATH, key);
    }
    // Every number read as a double, so a fraction written without its
    // leading zero (scale=.00143) is read too; whole-number keys take
    // value, its integer part.
    double dval;
    if (sscanf(p, "%63[^=]=%lf", key, &dval) != 2)
      continue;
    value = (long)dval;
    // "key = value" as well as "key=value": the scan above stops at '=', so
    // any space before it is still on the key, where it would stop the
    // comparisons below from matching and the line would be skipped silently.
    for (size_t k = strlen(key); k > 0 && isspace((unsigned char)key[k - 1]); k--)
      key[k - 1] = '\0';

    if (!strcmp(key, "cal") && (section == HW_SECTION_TCXO || section == HW_SECTION_TOP)) {
      // The si5351's reference frequency as measured on this board, the
      // same key and units sbitx uses (nominal 25,000,000 for the TCXO).
      // sbitx's own file puts it under [tcxo]; accepted at the top level
      // too. Every clock is derived from it, so an error here moves TX and
      // RX in opposite directions, both proportional to frequency. Procedure:
      // dsp_design_notes/tx_test_tones_and_alc.md, "Frequency calibration".
      si5351_set_calibration((int32_t)value);
      printf("init: si5351 reference calibration loaded from %s: %ld Hz "
             "(%+.2f ppm from nominal)\n",
             HW_SETTINGS_PATH, value, (value - 25000000.0) / 25.0);
    } else if (section == HW_SECTION_TOP) {
      if (!strcmp(key, "bfo_freq")) {
        bfo_freq = (int)value;
        printf("init: bfo_freq loaded from %s: %d Hz\n", HW_SETTINGS_PATH, bfo_freq);
      } else if (!strcmp(key, "codec_rate")) {
        // The codec's actual sample rate (radio.c). Out of range is a typo:
        // keep the nominal rate rather than retune clk1 by it.
        if (value >= RADIO_CODEC_RATE_MIN_HZ && value <= RADIO_CODEC_RATE_MAX_HZ) {
          codec_rate = (int)value;
          printf("init: codec_rate loaded from %s: %d Hz (%+.0f ppm from nominal)\n",
                 HW_SETTINGS_PATH, codec_rate,
                 (codec_rate - RADIO_CODEC_RATE_NOMINAL_HZ) * 1e6 / RADIO_CODEC_RATE_NOMINAL_HZ);
        } else {
          codec_rate = RADIO_CODEC_RATE_NOMINAL_HZ;
          printf("init: codec_rate=%ld in %s is outside %d-%d - using %d Hz\n", value,
                 HW_SETTINGS_PATH, RADIO_CODEC_RATE_MIN_HZ, RADIO_CODEC_RATE_MAX_HZ,
                 RADIO_CODEC_RATE_NOMINAL_HZ);
        }
      } else if (!strcmp(key, "xtal_filter_center")) {
        xtal_filter_center = (int)value;
        printf("init: xtal_filter_center loaded from %s: %d Hz\n",
               HW_SETTINGS_PATH, xtal_filter_center);
      } else if (!strcmp(key, "ext_ptt_delay_ms")) {
        long ms = value;
        if (ms < 0)
          ms = 0;
        if (ms > HW_MAX_EXT_PTT_DELAY_MS)
          ms = HW_MAX_EXT_PTT_DELAY_MS;
        tx_ext_ptt_delay_ms = (int)ms;
        if (ms != value)
          printf("init: ext_ptt_delay_ms=%ld in %s is outside 0-%d - using %ld ms\n", value,
                 HW_SETTINGS_PATH, HW_MAX_EXT_PTT_DELAY_MS, ms);
        else if (ms == 0)
          printf("init: ext_ptt_delay_ms loaded from %s: 0 ms - on an sBitx, no settling "
                 "time for an amplifier on EXT_PTT, only safe with nothing connected there\n",
                 HW_SETTINGS_PATH);
        else
          printf("init: ext_ptt_delay_ms loaded from %s: %ld ms\n", HW_SETTINGS_PATH, ms);
      } else if (!strcmp(key, "key_debounce_ms")) {
        long ms = value;
        if (ms < 0)
          ms = 0;
        if (ms > HW_MAX_KEY_DEBOUNCE_MS)
          ms = HW_MAX_KEY_DEBOUNCE_MS;
        key_debounce_ms = (int)ms;
        if (ms != value)
          printf("init: key_debounce_ms=%ld in %s is outside 0-%d - using %ld ms\n", value,
                 HW_SETTINGS_PATH, HW_MAX_KEY_DEBOUNCE_MS, ms);
        else
          printf("init: key_debounce_ms loaded from %s: %ld ms\n", HW_SETTINGS_PATH, ms);
      } else if (!strcmp(key, "i2c_bus")) {
        if (value >= 0 && value < 256) {
          hw_i2c_bus = (int)value;
          printf("init: i2c_bus loaded from %s: %d\n", HW_SETTINGS_PATH, hw_i2c_bus);
        } else {
          printf("init: i2c_bus=%ld in %s isn't a bus number - using the board's\n", value,
                 HW_SETTINGS_PATH);
        }
      } else if (!strcmp(key, "tci_port")) {
        if (value >= 0 && value <= 65535) {
          tci_port = (int)value;
          printf("init: tci_port loaded from %s: %d%s\n", HW_SETTINGS_PATH, tci_port,
                 tci_port ? "" : " - TCI server off");
        } else {
          printf("init: tci_port=%ld in %s isn't a TCP port - using %d\n", value, HW_SETTINGS_PATH,
                 tci_port);
        }
      } else if (!strcmp(key, "tci_max_clients")) {
        long n = value < 1 ? 1 : value > HW_MAX_TCI_CLIENTS ? HW_MAX_TCI_CLIENTS : value;
        tci_max_clients = (int)n;
        if (n != value)
          printf("init: tci_max_clients=%ld in %s is outside 1-%d - using %ld\n", value,
                 HW_SETTINGS_PATH, HW_MAX_TCI_CLIENTS, n);
        else
          printf("init: tci_max_clients loaded from %s: %ld\n", HW_SETTINGS_PATH, n);
      } else if (!strcmp(key, "power_limit")) {
        // Percent of each band's calibrated power (hw_settings.h, "TX power
        // limit").
        long pct = value < 1 ? 1 : value > 100 ? 100 : value;
        tx_power_limit_pct = (int)pct;
        limit_given = 1;
        if (pct != value)
          printf("init: power_limit=%ld in %s is outside 1-100 - using %ld%%\n", value,
                 HW_SETTINGS_PATH, pct);
      } else if (!strcmp(key, "full_scale_power") || !strcmp(key, "max_power")) {
        // The older watt pair, read when power_limit isn't given. Watts can
        // be fractional (5.5).
        if (dval > 0.0) {
          if (!strcmp(key, "full_scale_power"))
            old_full_scale_w = dval;
          else
            old_max_w = dval;
        }
      }
      // ssb_val and any other top-level keys: read past, not applied yet.
    } else if (is_top_level_key(key)) {
      printf("init: %s in %s is inside a [section], so it is ignored - move it above "
             "the first [section]\n", key, HW_SETTINGS_PATH);
    } else if (section == HW_SECTION_TX_BAND && band_open) {
      // Committed by band_close() when the section ends.
      struct tx_band_scale *b = &tx_band_scales[tx_band_scale_count];
      if (!strcmp(key, "f_start")) {
        b->f_start = (int)value;
        band_keys |= BAND_F_START;
      } else if (!strcmp(key, "f_stop")) {
        b->f_stop = (int)value;
        band_keys |= BAND_F_STOP;
      } else if (!strcmp(key, "scale")) {
        b->scale = dval; // a fraction, e.g. 0.00115
        band_keys |= BAND_SCALE;
      }
    }
    // Anything else (ssb_val, other sections' keys): read past.
  }

  band_close();
  fclose(f);

  if (tx_band_scale_count > 0) {
    printf("init: %d TX band scale entries loaded from %s\n", tx_band_scale_count,
           HW_SETTINGS_PATH);
  }

  if (old_full_scale_w > 0.0 || old_max_w > 0.0) {
    if (limit_given) {
      printf("init: full_scale_power and max_power in %s are ignored - power_limit "
             "replaces them; they can be deleted\n", HW_SETTINGS_PATH);
    } else {
      // A missing one counts as 5 W.
      double full = old_full_scale_w > 0.0 ? old_full_scale_w : 5.0;
      double max = old_max_w > 0.0 ? old_max_w : 5.0;
      long pct = lround(100.0 * max / full);
      tx_power_limit_pct = (int)(pct < 1 ? 1 : pct > 100 ? 100 : pct);
      printf("init: %s has full_scale_power and max_power - read as power_limit=%d; "
             "replace them with that line (docs/01_user_manual.md, section 9)\n",
             HW_SETTINGS_PATH, tx_power_limit_pct);
    }
  }
  if (tx_power_limit_pct >= 100) {
    printf("init: TX power limit 100%% - each band's calibrated power; the limiter "
           "pulls back anything driven past it\n");
  } else {
    double ratio = hw_settings_power_ratio();
    printf("init: TX power limit %d%% of each band's calibrated power (limiter at %.3f "
           "of full amplitude, %.1f dB down)\n",
           tx_power_limit_pct, ratio, -20.0 * log10(ratio));
  }
}

double hw_settings_tx_scale(int freq_hz) {
  for (int i = 0; i < tx_band_scale_count; i++) {
    if (freq_hz >= tx_band_scales[i].f_start && freq_hz <= tx_band_scales[i].f_stop)
      return tx_band_scales[i].scale;
  }
  return HW_DEFAULT_TX_SCALE;
}

int hw_settings_tx_allowed(int freq_hz) {
  if (tx_band_scale_count == 0)
    return 1; // nothing calibrated, so nothing to enforce - hw_settings.h
  for (int i = 0; i < tx_band_scale_count; i++) {
    if (freq_hz >= tx_band_scales[i].f_start && freq_hz <= tx_band_scales[i].f_stop)
      return 1;
  }
  return 0;
}
