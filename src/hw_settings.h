// hw_settings.h
#ifndef HW_SETTINGS_H
#define HW_SETTINGS_H

// Reads data/hw_settings.ini into the settings below. A missing file or
// key leaves the compiled-in default, except sbitx_version, which stays
// empty - see "Radio board".
void hw_settings_load(void);

// ---- Radio board ------------------------------------------------------------
//
// sbitx_version, a required top-level key naming the board:
//   sbitx_version = SBITX_V3    an sBitx DE, v2 or v3
//   sbitx_version = SBITX_V4    a zBitx
// radio_hw_select_board() takes it; with no line, or another value,
// maxibitx.c refuses to start. There is no default, so a board is never
// driven with another board's pins. zbitx's own hw= key is not read.
//
// i2c_bus, optional: the Linux I2C bus to look for the si5351 on first
// (`i2cdetect -l`), instead of the board's usual one. Rarely needed:
// si5351bx_init() searches the other buses when it isn't there. -1 if
// absent.
// docs/dsp_design_notes/zbitx_port_study.md §9.
extern char sbitx_version[32];
extern int hw_i2c_bus;

// ---- Per-band TX power calibration -------------------------------------
//
// hw_settings.ini carries a repeated [tx_band] section per band, each
// with f_start/f_stop (Hz) and a 'scale' value, in sbitx's layout
// (calibrate_tx_drive() in sbitx.c). Each scale sets that band's drive so
// the PA, whose gain varies across HF, makes the same power everywhere -
// measured with a wattmeter on the board. maxibitx's samples aren't in
// sbitx's units, so sound.c anchors them to one band's value (its
// TX_SAMPLE_HEADROOM comment); what counts is the scales' ratios.
// docs/dsp_design_notes/tx_power_calibration.md.

#define HW_MAX_TX_BANDS 16

struct tx_band_scale {
    int f_start;
    int f_stop;
    double scale;
};

extern struct tx_band_scale tx_band_scales[HW_MAX_TX_BANDS];
extern int tx_band_scale_count;

// Returns the calibrated scale for freq_hz (the [tx_band] entry whose
// f_start..f_stop contains it). Falls back to HW_DEFAULT_TX_SCALE if no
// band matches (out-of-table frequency) or none were loaded at all (no
// hw_settings.ini, or it has no [tx_band] sections).
#define HW_DEFAULT_TX_SCALE 0.00115   // 40m's calibrated value - also the
                                      // TX_SAMPLE_HEADROOM anchor in sound.c
double hw_settings_tx_scale(int freq_hz);

// 1 if freq_hz lies inside one of the loaded [tx_band] entries, so
// transmitting there is calibrated and permitted. radio_set_tx() refuses
// PTT when this is 0, which covers every PTT source at once - the key,
// rigctld, CAT, HPSDR MOX and TCI.
//
// Returns 1 for every frequency when no [tx_band] entries were loaded at
// all (no hw_settings.ini, or one with no [tx_band] sections). An empty
// table means "nothing is calibrated", not "nothing is allowed" -
// refusing everything would leave a board with no ini unable to
// transmit at all, which is a worse failure than an uncalibrated one.
int hw_settings_tx_allowed(int freq_hz);

// ---- TX power limit -----------------------------------------------------
//
// Each [tx_band] scale above makes its band's full power: whatever power
// that band was calibrated to, which can differ from band to band (an
// sBitx makes far more on 40 m than on 10 m). power_limit, a top-level
// key, caps every band at a percentage of its own full power: 1-100, 100
// if absent. Nothing may exceed it, whatever a CAT or TCI client asks
// for; the operator's POWER setting (sound.h) is a fraction of it.
//
// sound.c turns it into the limiter's amplitude ceiling,
// sqrt(power_fraction * power_limit / 100), and hands that to
// tx_pipeline_set_ceiling(). At 100 the ceiling is 1.0, the normal
// setting: the limiter holds each band at its full power. The limiter's
// working range comes from the drive side - mic gain and host audio
// levels can exceed full scale by a long way - not from a lower limit.
// How to measure: docs/dsp_design_notes/tx_test_tones_and_alc.md.
//
// The older pair of watt values, full_scale_power and max_power, is still
// read when power_limit isn't there: the limit is then max_power as a
// percentage of full_scale_power, and start-up says so.
#define HW_DEFAULT_POWER_LIMIT_PCT 100

extern int tx_power_limit_pct;

// power_limit as an amplitude: the square root of power_limit / 100,
// since power goes as amplitude squared. In (0, 1].
double hw_settings_power_ratio(void);

// ---- External PTT sequencing --------------------------------------------
//
// ext_ptt_delay_ms, a top-level key, sBitx only: how long the TX-up
// sequence (radio_hw.c) holds EXT_PTT (BCM 12, the line that leaves the
// radio for an external amplifier or accessory) before it raises TX_LINE
// and RF can appear. The zBitx has no EXT_PTT and ignores it. It
// exists so an amplifier's relay has closed before power arrives -
// hot-switching an amp relay is how amplifiers are destroyed.
//
// 20 ms if the key is absent, which is what this radio always did and a
// typical amplifier relay figure. A station with nothing on EXT_PTT can
// set 0, which starts RF that much sooner after a key-down; a slow
// amplifier may want more. Clamped to 0..HW_MAX_EXT_PTT_DELAY_MS, since a
// mistyped value lands directly in the keying path.
// docs/dsp_design_notes/cw_breakin_and_i2c_costs.md §6 and §9.
#define HW_DEFAULT_EXT_PTT_DELAY_MS 20
#define HW_MAX_EXT_PTT_DELAY_MS 100

extern int tx_ext_ptt_delay_ms;

// ---- Key debounce ---------------------------------------------------------
//
// key_debounce_ms, a top-level key: after key_input.c takes an edge on a key
// contact, at the edge's own timestamp, it ignores that contact's further
// edges for this long - contact bounce. So it adds no latency, but no mark
// or space can be shorter. 3 ms if the key is absent, well under a 60 WPM
// dit (20 ms); a bouncier key may want more. 0 turns it off. Clamped to
// 0..HW_MAX_KEY_DEBOUNCE_MS. docs/dsp_design_notes/cw_keyer_design_study.md
// §16.
#define HW_DEFAULT_KEY_DEBOUNCE_MS 3
#define HW_MAX_KEY_DEBOUNCE_MS 20

extern int key_debounce_ms;

// ---- TCI server -------------------------------------------------------------
//
// Top-level keys for where tci.c listens: tci_port (TCI_DEFAULT_PORT, 50001,
// if absent; 0 turns the TCI server off), tci_max_clients (1-16, default 4)
// and tci_bind (a dotted IPv4 address, to listen on one interface only;
// every interface if absent). TCI has no authentication and a client can
// transmit. docs/dsp_design_notes/tci_design_study.md §9.
#define HW_MAX_TCI_CLIENTS 16 // tci_ws.h's WS_MAX_CLIENTS

extern int tci_port;
extern int tci_max_clients;
extern char tci_bind[64];

#endif /* HW_SETTINGS_H */
