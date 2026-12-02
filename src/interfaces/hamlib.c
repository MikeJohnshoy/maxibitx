// hamlib.c - see hamlib.h for scope.

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>  // strcasecmp() - name_to_mode() below
#include <stdint.h>
#include <unistd.h>
#include <errno.h>
#include <pthread.h>
#include <signal.h>   // \shutdown_maxibitx below
#include <arpa/inet.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include "hamlib.h"
#include "cw.h"
#include "radio.h"    // freq_hdr, in_tx, tuning, PTT, RIT, mode
#include "rx_audio.h"
#include "cw_decoder.h" // u/U CWDECODE, l DECODEWPM, \get_cw_text below
#include "sound.h"    // mic gain, TX power and the ALC reading - l/L below
#include "tone_gen.h" // u/U TONE below
#include "thread_name.h"
#include "hw_settings.h" // tx_band_scales[] - dump_state TX ranges
#include "si5351.h"     // l SIDRIVE
#include "radio_hw.h"    // radio_hw_tx_permitted() - dump_state TX ranges; l/L LPF
#include "key_input.h"   // u/U PADREV below
#include "keyer.h"       // l/L KEYSPD, u/U KEYER, b and \stop_morse below
#include "morse.h"       // b's text
#include "knobs.h"       // n/N, the tuning knob's step
#include "codec_check.h" // \radio_status
#include "tci.h"         // \interfaces
#include "tci_stream.h"  // \radio_status, TCI transmit audio
#include "hpsdr_p1.h"    // \interfaces
#include "iq_stream.h"   // \interfaces
#include "usb_gadget.h"  // \interfaces

static int listen_fd = -1;
static volatile int running = 0;
static pthread_t accept_thread;
static int listen_port;
static struct timespec started; // hamlib_init(), at startup: \radio_status's uptime

// The connected clients' addresses, for \interfaces.
#define RIG_CLIENTS_MAX 8
static struct { int fd; char ip[INET_ADDRSTRLEN]; } rig_clients[RIG_CLIENTS_MAX];
static int rig_client_count;
static pthread_mutex_t rig_clients_lock = PTHREAD_MUTEX_INITIALIZER;

// Mode lives in radio.c (radio_get_mode()/radio_set_mode()); these
// translate to and from Hamlib's RIG_MODE names. DIGITAL goes out as
// PKTUSB, the standard Hamlib name for USB with a data modem - not yet
// checked against a stock Hamlib client over this server.
static const struct { enum radio_mode mode; const char *name; } mode_names[] = {
    { RADIO_MODE_CW,      "CW"     },
    { RADIO_MODE_CWR,     "CWR"    },
    { RADIO_MODE_USB,     "USB"    },
    { RADIO_MODE_LSB,     "LSB"    },
    { RADIO_MODE_DIGITAL, "PKTUSB" },
};
#define MODE_NAMES_COUNT (sizeof(mode_names) / sizeof(mode_names[0]))

static const char *mode_to_name(enum radio_mode m)
{
    for (size_t i = 0; i < MODE_NAMES_COUNT; i++)
        if (mode_names[i].mode == m)
            return mode_names[i].name;
    return "CW"; // unreachable given the enum's own values; a safe fallback if that ever changes
}

// Returns 1 and sets *out for a recognized name, else 0 (the caller then
// replies RPRT -1 rather than misreport the mode). Also accepts "DIGITAL",
// which tools/rigctl_panel.py sends; replies still say PKTUSB, and the
// panel maps that back to DIGITAL.
static int name_to_mode(const char *name, enum radio_mode *out)
{
    if (strcasecmp(name, "DIGITAL") == 0) {
        *out = RADIO_MODE_DIGITAL;
        return 1;
    }
    for (size_t i = 0; i < MODE_NAMES_COUNT; i++) {
        if (strcasecmp(name, mode_names[i].name) == 0) {
            *out = mode_names[i].mode;
            return 1;
        }
    }
    return 0;
}

// The AGC speeds as Hamlib numbers them (rig.h's enum agc_level_e): FAST
// 2, SLOW 3, MEDIUM 5. Its other values (OFF, SUPERFAST, USER, AUTO) have
// no equivalent here.
static const struct { enum rx_agc speed; int hamlib; const char *name; } agc_names[] = {
    { RX_AGC_FAST,   2, "FAST"   },
    { RX_AGC_MEDIUM, 5, "MEDIUM" },
    { RX_AGC_SLOW,   3, "SLOW"   },
};
#define AGC_NAMES_COUNT (sizeof(agc_names) / sizeof(agc_names[0]))

static int agc_index(enum rx_agc speed)
{
    for (size_t i = 0; i < AGC_NAMES_COUNT; i++)
        if (agc_names[i].speed == speed)
            return (int)i;
    return 0;
}

// L AGC's argument, Hamlib's number or the name, to an index into
// agc_names[], or -1.
static int agc_from_arg(const char *arg)
{
    char *end;
    long v = strtol(arg, &end, 10);
    for (size_t i = 0; i < AGC_NAMES_COUNT; i++) {
        if ((*end == '\0' && end != arg && v == agc_names[i].hamlib) ||
            strcasecmp(arg, agc_names[i].name) == 0)
            return (int)i;
    }
    return -1;
}

// Which modes an AGC setting applies to, for the log (radio.h).
static const char *agc_modes(enum radio_mode m)
{
    switch (m) {
    case RADIO_MODE_USB:
    case RADIO_MODE_LSB:     return "USB and LSB";
    case RADIO_MODE_DIGITAL: return "DIGITAL";
    default:                 return "CW and CWR";
    }
}

// Accepted by M and echoed back by m, but not applied - the RX passband
// is fixed (rx_audio.c).
static int current_passband = 2400;

#define LINE_MAX_LEN 256

static void send_line(int fd, const char *s)
{
    // Best-effort - a client that vanished mid-command isn't fatal,
    // MSG_NOSIGNAL keeps a dead peer from raising SIGPIPE.
    send(fd, s, strlen(s), MSG_NOSIGNAL);
}

// Reads (f, l, u, ...) change nothing, and a client polling them would
// bury the console, so they print only with MAXIBITX_RIGCTL_TRACE=1 in the
// environment. Every set, refusal and error prints regardless.
static int trace_reads = 0;

static void get_log(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void get_log(const char *fmt, ...)
{
    if (!trace_reads)
        return;
    va_list ap;
    va_start(ap, fmt);
    vprintf(fmt, ap);
    va_end(ap);
}

static void send_rprt(int fd, int code)
{
    char buf[32];
    snprintf(buf, sizeof(buf), "RPRT %d\n", code);
    send_line(fd, buf);
}

// Handles one already-newline-stripped command line for one connection.
// Returns 0 to keep the connection open, -1 to close it (q/Q).
static int handle_line(int fd, char *line)
{
    size_t len = strlen(line);
    while (len > 0 && (line[len-1] == '\r' || line[len-1] == '\n')) {
        line[--len] = '\0';
    }
    if (len == 0) return 0;

    // Extended-response prefix ('+') - we don't implement the labeled
    // echo format some clients can request, just accept and ignore the
    // prefix so a client that defaults to sending it still gets a
    // normal reply instead of an unknown-command error.
    char *cmd = line;
    if (cmd[0] == '+') cmd++;
    while (*cmd == ' ' || *cmd == '\t') cmd++;

    if (strcmp(cmd, "q") == 0 || strcmp(cmd, "Q") == 0 ||
        strcmp(cmd, "quit") == 0) {
        printf("rigctl: %s -> closing connection\n", cmd);
        return -1;
    }

    if (cmd[0] == 'f' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // get_freq
        char buf[32];
        snprintf(buf, sizeof(buf), "%d\n", freq_hdr);
        send_line(fd, buf);
        get_log("rigctl: f -> %d Hz\n", freq_hdr);
        return 0;
    }

    if (cmd[0] == 'F' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // set_freq <hz>
        long f = strtol(cmd + 1, NULL, 10);
        if (f <= 0) {
            send_rprt(fd, -1);
            printf("rigctl: F%s -> invalid frequency, ignored\n", cmd + 1);
            return 0;
        }
        radio_tune_to((uint32_t)f);
        send_rprt(fd, 0);
        printf("rigctl: F %ld -> tuned to %ld Hz\n", f, f);
        return 0;
    }

    if (cmd[0] == 't' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // get_ptt
        char buf[8];
        snprintf(buf, sizeof(buf), "%d\n", in_tx ? 1 : 0);
        send_line(fd, buf);
        get_log("rigctl: t -> %s\n", in_tx ? "TX" : "RX");
        return 0;
    }

    if (cmd[0] == 'T' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // set_ptt <0|1|2|3> - one TX state here, no mic/data distinction,
        // so any nonzero value means TX.
        long v = strtol(cmd + 1, NULL, 10);
        int tx_on = (v != 0);
        if (cw_tx_active()) {
            send_rprt(fd, 0);
            printf("rigctl: T %ld -> ignored, local CW key holds TX\n", v);
            return 0;
       }
        if (radio_set_tx(tx_on) < 0) {
            // Outside every calibrated [tx_band] range (radio.h) - the
            // same ranges dump_state advertises, so a client that
            // respects them never sees this reply.
            send_rprt(fd, -1);
            printf("rigctl: T %ld -> refused, %d Hz is outside the calibrated "
                   "TX bands\n", v, radio_tx_freq());
            return 0;
        }
        send_rprt(fd, 0);
        printf("rigctl: T %ld -> %s\n", v, tx_on ? "TX on" : "TX off");
        return 0;
    }

    if (cmd[0] == 'j' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // get_rit - a signed Hz offset, same convention as get_freq. 0
        // means no RIT applied, matching how real Hamlib rigs treat RIT
        // (there's no separate on/off bit in the core protocol - see J
        // below).
        char buf[16];
        snprintf(buf, sizeof(buf), "%d\n", radio_get_rit());
        send_line(fd, buf);
        get_log("rigctl: j -> %d Hz\n", radio_get_rit());
        return 0;
    }

    if (cmd[0] == 'J' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // set_rit <hz> - RX-only offset, +/-RIT_MAX_HZ. "J 0" turns RIT off
        // (rigctld has no separate on/off). Cleared by the next F.
        long hz = strtol(cmd + 1, NULL, 10);
        if (hz < -RIT_MAX_HZ || hz > RIT_MAX_HZ) {
            send_rprt(fd, -1);
            printf("rigctl: J %ld -> out of range (+/-%d Hz), ignored\n", hz, RIT_MAX_HZ);
            return 0;
        }
        radio_set_rit((int)hz);
        send_rprt(fd, 0);
        printf("rigctl: J %ld -> RIT %+ld Hz\n", hz, hz);
        return 0;
    }

    if (cmd[0] == 'z' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // get_xit - the transmit offset, as j is the receive one.
        char buf[16];
        snprintf(buf, sizeof(buf), "%d\n", radio_get_xit());
        send_line(fd, buf);
        get_log("rigctl: z -> %d Hz\n", radio_get_xit());
        return 0;
    }

    if (cmd[0] == 'Z' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // set_xit <hz> - TX-only offset, +/-XIT_MAX_HZ; "Z 0" turns XIT
        // off. Takes effect at the next transmission. Cleared by the next F.
        long hz = strtol(cmd + 1, NULL, 10);
        if (hz < -XIT_MAX_HZ || hz > XIT_MAX_HZ) {
            send_rprt(fd, -1);
            printf("rigctl: Z %ld -> out of range (+/-%d Hz), ignored\n", hz, XIT_MAX_HZ);
            return 0;
        }
        radio_set_xit((int)hz);
        send_rprt(fd, 0);
        printf("rigctl: Z %ld -> XIT %+ld Hz, transmitting on %d Hz\n", hz, hz, radio_tx_freq());
        return 0;
    }

    if (cmd[0] == 'n' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // get_ts - the tuning step, Hz: how far one click of the tuning
        // knob moves the dial (knobs.h).
        char buf[16];
        snprintf(buf, sizeof(buf), "%d\n", knobs_get_step());
        send_line(fd, buf);
        get_log("rigctl: n -> %d Hz\n", knobs_get_step());
        return 0;
    }

    if (cmd[0] == 'N' && cmd[1] == ' ') {
        // set_ts <hz> - 1 Hz to KNOBS_STEP_MAX_HZ; outside it, RPRT -1.
        long hz = strtol(cmd + 1, NULL, 10);
        if (hz < 1 || hz > KNOBS_STEP_MAX_HZ) {
            send_rprt(fd, -1);
            printf("rigctl: N %ld -> out of range (1-%d Hz), ignored\n", hz, KNOBS_STEP_MAX_HZ);
            return 0;
        }
        knobs_set_step((int)hz);
        send_rprt(fd, 0);
        printf("rigctl: N %ld -> tuning step %ld Hz\n", hz, hz);
        return 0;
    }

    if (cmd[0] == 'm' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // get_mode - two lines: mode, then passband (see current_passband).
        char buf[64];
        const char *name = mode_to_name(radio_get_mode());
        snprintf(buf, sizeof(buf), "%s\n%d\n", name, current_passband);
        send_line(fd, buf);
        get_log("rigctl: m -> %s %d\n", name, current_passband);
        return 0;
    }

    if (cmd[0] == 'M' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // set_mode <mode> <passband> - an unknown mode name gets RPRT -1.
        // The passband is stored and echoed by m, not applied.
        char mode[32] = "";
        int passband = current_passband;
        sscanf(cmd + 1, "%31s %d", mode, &passband);
        enum radio_mode m;
        if (mode[0] && !name_to_mode(mode, &m)) {
            send_rprt(fd, -1);
            printf("rigctl: M %s -> unrecognized mode, ignored\n", mode);
            return 0;
        }
        if (mode[0])
            radio_set_mode(m);
        current_passband = passband;
        send_rprt(fd, 0);
        printf("rigctl: M %s %d -> ok\n",
               mode_to_name(radio_get_mode()), current_passband);
        return 0;
    }

    if (cmd[0] == 'l' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // get_level <name>. AF, AGC, CWPITCH, KEYSPD, RFPOWER and STRENGTH are
        // real Hamlib levels (see dump_state); MICGAIN, ALC, CWWIDTH and
        // XTALCENTER are this server's extensions, in their own units.
        // Anything else (SQL, preamp, ...) has no equivalent here.
        char level_name[32] = "";
        sscanf(cmd + 1, "%31s", level_name);
        if (strcmp(level_name, "AF") == 0) {
            char buf[32];
            snprintf(buf, sizeof(buf), "%.6f\n", rx_audio_get_volume() / 100.0);
            send_line(fd, buf);
            get_log("rigctl: l AF -> %d%%\n", rx_audio_get_volume());
        } else if (strcmp(level_name, "AGC") == 0) {
            // A real Hamlib RIG_LEVEL, in Hamlib's numbers (agc_names[]):
            // the current mode's setting (radio.h).
            int i = agc_index(radio_get_agc());
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", agc_names[i].hamlib);
            send_line(fd, buf);
            get_log("rigctl: l AGC -> %d (%s)\n", agc_names[i].hamlib, agc_names[i].name);
        } else if (strcmp(level_name, "STRENGTH") == 0) {
            int db = rx_audio_get_strength_db();
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", db);
            send_line(fd, buf);
            get_log("rigctl: l STRENGTH -> %d (dB relative to S9)\n", db);
        } else if (strcmp(level_name, "MICGAIN") == 0) {
            // Extension, not a Hamlib RIG_LEVEL: the raw mic_tx_gain multiplier
            // (sound.h), not 0.0-1.0, since it has no natural 100%. Under l/L
            // rather than u/U because it's a continuous value.
            char buf[32];
            snprintf(buf, sizeof(buf), "%.6f\n", sound_get_mic_tx_gain());
            send_line(fd, buf);
            get_log("rigctl: l MICGAIN -> %.6f\n", sound_get_mic_tx_gain());
        } else if (strcmp(level_name, "RFPOWER") == 0) {
            char buf[32];
            snprintf(buf, sizeof(buf), "%.6f\n", sound_get_tx_power());
            send_line(fd, buf);
            get_log("rigctl: l RFPOWER -> %.6f of the power limit\n", sound_get_tx_power());
        } else if (strcmp(level_name, "ALC") == 0) {
            // Extension, like MICGAIN: gain reduction in dB rather than
            // Hamlib's 0.0-1.0, because dB is the unit mic gain is set by
            // (sound.h). Read-only - nothing sets how hard a limiter works.
            char buf[32];
            snprintf(buf, sizeof(buf), "%.2f\n", sound_get_alc_db());
            send_line(fd, buf);
            get_log("rigctl: l ALC -> %.2f dB of gain reduction\n", sound_get_alc_db());
        } else if (strcmp(level_name, "CWPITCH") == 0) {
            // A real Hamlib RIG_LEVEL, in Hz. Quantized to stage 3's filter
            // bank, and one value for the sidetone, the RX BFO and the
            // narrow filter alike - see radio.h's radio_set_cw_pitch().
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", radio_get_cw_pitch());
            send_line(fd, buf);
            get_log("rigctl: l CWPITCH -> %d Hz\n", radio_get_cw_pitch());
        } else if (strcmp(level_name, "KEYSPD") == 0) {
            // A real Hamlib RIG_LEVEL: the keyer's speed in WPM.
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", keyer_get_wpm());
            send_line(fd, buf);
            get_log("rigctl: l KEYSPD -> %d WPM\n", keyer_get_wpm());
        } else if (strcmp(level_name, "CWWIDTH") == 0) {
            // Extension: Hamlib carries filter width in the m/M passband
            // argument rather than as a level, but that argument is still
            // cosmetic here (see the 'M' handler), so a named level is the
            // honest place for it until it isn't.
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", rx_audio_get_narrow_width());
            send_line(fd, buf);
            get_log("rigctl: l CWWIDTH -> %d Hz\n", rx_audio_get_narrow_width());
        } else if (strcmp(level_name, "DECODEWPM") == 0) {
            // Extension, read-only: the received speed the CW decoder has
            // learned, in WPM (the character speed, for Farnsworth), or 0.
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", cw_decoder_get_wpm());
            send_line(fd, buf);
            get_log("rigctl: l DECODEWPM -> %d\n", cw_decoder_get_wpm());
        } else if (strcmp(level_name, "XTALCENTER") == 0) {
            // Extension: xtal_filter_center in Hz, for tools/xtal_sweep.py.
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", radio_get_xtal_filter_center());
            send_line(fd, buf);
            get_log("rigctl: l XTALCENTER -> %d Hz\n", radio_get_xtal_filter_center());
        } else if (strcmp(level_name, "CODECRATE") == 0) {
            // Extension, read-only: hw_settings.ini's codec_rate in Hz, which
            // sets the receive clk1 (radio_rx_clk1_hz()), for tools that
            // work out the si5351's products.
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", codec_rate);
            send_line(fd, buf);
            get_log("rigctl: l CODECRATE -> %d Hz\n", codec_rate);
        } else if (strcmp(level_name, "SIDRIVE") == 0) {
            // Extension: the si5351's output drive in mA (si5351.h).
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", si5351_get_drive_ma());
            send_line(fd, buf);
            get_log("rigctl: l SIDRIVE -> %d mA\n", si5351_get_drive_ma());
        } else if (strcmp(level_name, "CLK1DIV") == 0) {
            // Extension: the si5351 divider the receive clk1 is on (radio.h).
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", radio_get_clk1_divider());
            send_line(fd, buf);
            get_log("rigctl: l CLK1DIV -> %d\n", radio_get_clk1_divider());
        } else if (strcmp(level_name, "LPF") == 0) {
            // Extension: the LPF hold, radio_hw.h's RADIO_HW_LPF_* (0 the
            // dial's filter, 1-4 LPF_A-D, 5 none), for tools/lpf_sweep.py.
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", radio_hw_lpf_hold());
            send_line(fd, buf);
            get_log("rigctl: l LPF -> %d\n", radio_hw_lpf_hold());
        } else {
            send_rprt(fd, -1);
            printf("rigctl: l %s -> unsupported level\n", level_name);
        }
        return 0;
    }

    if (cmd[0] == 'L' && cmd[1] == ' ') {
        // set_level <name> <value>. STRENGTH is read-only, like a real
        // S-meter, so "L STRENGTH" falls through to the error reply.
        char level_name[32] = "", arg[32] = "";
        double val = 0.0;
        if (sscanf(cmd + 1, "%31s %31s", level_name, arg) == 2 &&
            strcmp(level_name, "AGC") == 0) {
            // Hamlib's number or the name (agc_names[]); sets the current
            // mode's group, which it comes back with (radio.h).
            int i = agc_from_arg(arg);
            if (i < 0) {
                send_rprt(fd, -1);
                printf("rigctl: L AGC %s -> refused (2 FAST, 5 MEDIUM, 3 SLOW)\n", arg);
            } else {
                radio_set_agc(agc_names[i].speed);
                send_rprt(fd, 0);
                printf("rigctl: L AGC %s -> %s for %s\n", arg, agc_names[i].name,
                       agc_modes(radio_get_mode()));
            }
        } else if (sscanf(cmd + 1, "%31s %lf", level_name, &val) == 2 &&
            strcmp(level_name, "AF") == 0) {
            int percent = (int)(val * 100.0 + 0.5);
            rx_audio_set_volume(percent);
            send_rprt(fd, 0);
            printf("rigctl: L AF %.6f -> volume %d%%\n", val, percent);
        } else if (sscanf(cmd + 1, "%31s %lf", level_name, &val) == 2 &&
                   strcmp(level_name, "MICGAIN") == 0) {
            sound_set_mic_tx_gain(val);  // clamps to [0, SOUND_MIC_TX_GAIN_MAX] itself
            send_rprt(fd, 0);
            printf("rigctl: L MICGAIN %.6f -> mic_tx_gain %.6f\n", val, sound_get_mic_tx_gain());
        } else if (sscanf(cmd + 1, "%31s %lf", level_name, &val) == 2 &&
                   strcmp(level_name, "RFPOWER") == 0) {
            sound_set_tx_power(val); // clamps to [0, 1] itself
            send_rprt(fd, 0);
            printf("rigctl: L RFPOWER %.6f -> %.6f of the power limit\n", val, sound_get_tx_power());
        } else if (sscanf(cmd + 1, "%31s %lf", level_name, &val) == 2 &&
                   strcmp(level_name, "CWPITCH") == 0) {
            // radio_set_cw_pitch(), not rx_audio's own setter: the sidetone
            // and the TX IF shift have to move with it or zero-beating by
            // ear goes off frequency (radio.h). Snaps to the nearest bank
            // entry, and returns the current pitch unchanged if this arrives
            // mid-transmission - so the reply is always what is now in
            // force, which is why it gets logged.
            int got = radio_set_cw_pitch((int)val);
            send_rprt(fd, 0);
            printf("rigctl: L CWPITCH %.0f -> %d Hz (sidetone and TX IF follow)\n", val, got);
        } else if (sscanf(cmd + 1, "%31s %lf", level_name, &val) == 2 &&
                   strcmp(level_name, "KEYSPD") == 0) {
            // Clamped to 1-60; takes effect at the keyer's next element start.
            int got = keyer_set_wpm((int)(val + 0.5));
            send_rprt(fd, 0);
            printf("rigctl: L KEYSPD %.0f -> %d WPM\n", val, got);
        } else if (sscanf(cmd + 1, "%31s %lf", level_name, &val) == 2 &&
                   strcmp(level_name, "CWWIDTH") == 0) {
            int got = rx_audio_set_narrow_width((int)val);
            send_rprt(fd, 0);
            printf("rigctl: L CWWIDTH %.0f -> %d Hz (stage 3 width)\n", val, got);
        } else if (sscanf(cmd + 1, "%31s %lf", level_name, &val) == 2 &&
                   strcmp(level_name, "XTALCENTER") == 0) {
            // Extension: moves xtal_filter_center until the next restart
            // (radio.h). Unlike the levels above it can be refused - while
            // transmitting, or outside the sanity bounds - and says so with
            // RPRT -1 rather than clamping, since a sweep that silently
            // measured some other setting would draw the wrong filter.
            int ok = radio_set_xtal_filter_center((int)(val + 0.5)) == 0;
            send_rprt(fd, ok ? 0 : -1);
            printf("rigctl: L XTALCENTER %.0f -> %s, %d Hz\n", val,
                   ok ? "ok" : "refused", radio_get_xtal_filter_center());
        } else if (sscanf(cmd + 1, "%31s %lf", level_name, &val) == 2 &&
                   strcmp(level_name, "SIDRIVE") == 0) {
            // Extension: the si5351's drive, 2/4/6/8 mA, until restart
            // (radio.h). Refused while transmitting or for other values;
            // radio.c logs a change.
            int ok = val == (int)val && radio_set_si5351_drive((int)val) == 0;
            send_rprt(fd, ok ? 0 : -1);
            if (!ok)
                printf("rigctl: L SIDRIVE %g -> refused\n", val);
        } else if (sscanf(cmd + 1, "%31s %lf", level_name, &val) == 2 &&
                   strcmp(level_name, "CLK1DIV") == 0) {
            // Extension: clk1's si5351 divider, 16/18/20/22 or 0 for the
            // automatic one, until restart (radio.h). Refused while
            // transmitting or for other values; radio.c logs a change.
            int ok = val == (int)val && radio_set_clk1_divider((int)val) == 0;
            send_rprt(fd, ok ? 0 : -1);
            if (!ok)
                printf("rigctl: L CLK1DIV %g -> refused\n", val);
        } else if (sscanf(cmd + 1, "%31s %lf", level_name, &val) == 2 &&
                   strcmp(level_name, "LPF") == 0) {
            // Extension: holds one LPF (or none) in circuit whatever the
            // dial, until L LPF 0 or a transmission (radio_hw.h). Refused
            // while transmitting, out of range, or on a board whose LPFs
            // aren't in the receive path. Not logged: a sweep switches it
            // thousands of times, and radio_hw.c says when a hold starts
            // and ends.
            int which = (int)val;
            int ok = val == which && radio_hw_hold_lpf(which) == 0;
            send_rprt(fd, ok ? 0 : -1);
            if (!ok)
                printf("rigctl: L LPF %g -> refused\n", val);
        } else {
            send_rprt(fd, -1);
            printf("rigctl: L %s -> unsupported level or bad args\n", cmd + 1);
        }
        return 0;
    }

    if (cmd[0] == 'u' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // get_func <name>: NARROW (rx_audio.c's narrow stage-3 filter - its
        // EFFECTIVE state, so it reads 0 in DIGITAL however it was last set,
        // see rx_audio.h), FFTFILT (which stage-3 implementation it uses) and
        // TONE (the TX test-tone generator, 0-2), PADREV (paddle reversal,
        // key_input.h), KEYER (the keyer's mode, 0-4, keyer.h's enum
        // keyer_mode) and MORSE (1 while text is queued or being sent,
        // read-only). Not Hamlib RIG_FUNC names - extensions
        // for tools/rigctl_panel.py - except MUTE, the local speaker's
        // mute (rx_audio.h), which is one. There is no MINPHASE: the FFT filter
        // always runs minimum phase, since nobody listening to CW would pick
        // 16ms of group delay over 4.5ms (rx_audio.h).
        char func_name[32] = "";
        sscanf(cmd + 1, "%31s", func_name);
        if (strcmp(func_name, "NARROW") == 0) {
            char buf[8];
            snprintf(buf, sizeof(buf), "%d\n", rx_audio_get_narrow_filter());
            send_line(fd, buf);
            get_log("rigctl: u NARROW -> %s\n",
                   rx_audio_get_narrow_filter() ? "on" : "off");
        } else if (strcmp(func_name, "FFTFILT") == 0) {
            char buf[8];
            snprintf(buf, sizeof(buf), "%d\n", rx_audio_get_narrow_filter_impl());
            send_line(fd, buf);
            get_log("rigctl: u FFTFILT -> %s\n",
                   rx_audio_get_narrow_filter_impl() ? "fft" : "elliptic");
        } else if (strcmp(func_name, "TONE") == 0) {
            char buf[8];
            snprintf(buf, sizeof(buf), "%d\n", (int)tone_gen_get_mode());
            send_line(fd, buf);
            get_log("rigctl: u TONE -> %d\n", (int)tone_gen_get_mode());
        } else if (strcmp(func_name, "PADREV") == 0) {
            char buf[8];
            snprintf(buf, sizeof(buf), "%d\n", key_input_get_reverse());
            send_line(fd, buf);
            get_log("rigctl: u PADREV -> %d\n", key_input_get_reverse());
        } else if (strcmp(func_name, "KEYER") == 0) {
            char buf[8];
            snprintf(buf, sizeof(buf), "%d\n", (int)keyer_get_mode());
            send_line(fd, buf);
            get_log("rigctl: u KEYER -> %d (%s)\n", (int)keyer_get_mode(),
                   keyer_mode_name(keyer_get_mode()));
        } else if (strcmp(func_name, "MORSE") == 0) {
            char buf[8];
            snprintf(buf, sizeof(buf), "%d\n", keyer_text_busy() ? 1 : 0);
            send_line(fd, buf);
            get_log("rigctl: u MORSE -> %d\n", keyer_text_busy() ? 1 : 0);
        } else if (strcmp(func_name, "MUTE") == 0) {
            char buf[8];
            snprintf(buf, sizeof(buf), "%d\n", rx_audio_get_mute());
            send_line(fd, buf);
            get_log("rigctl: u MUTE -> %d\n", rx_audio_get_mute());
        } else if (strcmp(func_name, "CWDECODE") == 0) {
            char buf[8];
            snprintf(buf, sizeof(buf), "%d\n", cw_decoder_get_enabled());
            send_line(fd, buf);
            get_log("rigctl: u CWDECODE -> %d\n", cw_decoder_get_enabled());
        } else {
            send_rprt(fd, -1);
            printf("rigctl: u %s -> unsupported function\n", func_name);
        }
        return 0;
    }

    if (cmd[0] == 'U' && cmd[1] == ' ') {
        // set_func <name> <0|1>
        char func_name[32] = "";
        int val = 0;
        if (sscanf(cmd + 1, "%31s %d", func_name, &val) != 2) {
            send_rprt(fd, -1);
            printf("rigctl: U %s -> bad args\n", cmd + 1);
        } else if (strcmp(func_name, "NARROW") == 0) {
            rx_audio_set_narrow_filter(val != 0);
            send_rprt(fd, 0);
            // Logged from the readback, not from val: every mode but CW and
            // CWR holds stage 3 out of circuit whatever is requested (rx_audio.h), and a line
            // claiming "on" for a filter the operator cannot hear is the kind
            // of thing that costs an evening.
            printf("rigctl: U NARROW %d -> narrow filter %s%s\n", val,
                   rx_audio_get_narrow_filter() ? "on" : "off",
                   rx_audio_narrow_filter_inhibited()
                       ? " (held out by the current mode - request remembered)"
                       : "");
        } else if (strcmp(func_name, "FFTFILT") == 0) {
            rx_audio_set_narrow_filter_impl(val != 0);
            send_rprt(fd, 0);
            printf("rigctl: U FFTFILT %d -> stage-3 implementation %s\n", val,
                   val ? "fft" : "elliptic");
        } else if (strcmp(func_name, "PADREV") == 0) {
            // Paddle reversal. Roles only matter to a paddle keyer; a
            // straight key keys from either contact regardless.
            key_input_set_reverse(val != 0);
            send_rprt(fd, 0);
            printf("rigctl: U PADREV %d -> paddles %s: dot = %s, dash = %s\n", val,
                   val ? "reversed" : "normal", val ? "ring" : "tip", val ? "tip" : "ring");
        } else if (strcmp(func_name, "KEYER") == 0) {
            // 0 straight, 1 bug, 2 ultimatic, 3 iambic A, 4 iambic B. Takes
            // effect once the keyer is idle. A mode this build's keyer
            // doesn't offer (make KEYER=keyer_straight) is refused.
            if (keyer_set_mode((enum keyer_mode)val) != 0) {
                send_rprt(fd, -1);
                printf("rigctl: U KEYER %d -> not a keyer mode this build offers, ignored\n", val);
            } else {
                send_rprt(fd, 0);
                printf("rigctl: U KEYER %d -> keyer %s\n", val, keyer_mode_name((enum keyer_mode)val));
            }
        } else if (strcmp(func_name, "CWDECODE") == 0) {
            // The CW decoder (cw_decoder.h), on or off; on starts afresh.
            cw_decoder_set_enabled(val != 0);
            send_rprt(fd, 0);
            printf("rigctl: U CWDECODE %d -> CW decoder %s\n", val, val ? "on" : "off");
        } else if (strcmp(func_name, "MUTE") == 0) {
            // The local speaker; the volume is kept and returns on unmute.
            rx_audio_set_mute(val != 0);
            send_rprt(fd, 0);
            printf("rigctl: U MUTE %d -> speaker %s\n", val, val ? "muted" : "unmuted");
        } else if (strcmp(func_name, "TONE") == 0) {
            // Test-tone generator: 0 off, 1 single tone, 2 two-tone
            // (tone_gen.h). Doesn't key the radio - any PTT source does.
            if (val < TONE_GEN_OFF || val > TONE_GEN_TWO) {
                send_rprt(fd, -1);
                printf("rigctl: U TONE %d -> out of range (0-2), ignored\n", val);
            } else {
                tone_gen_set_mode((enum tone_gen_mode)val);
                send_rprt(fd, 0);
                printf("rigctl: U TONE %d -> test tone %s\n", val,
                       val == TONE_GEN_TWO ? "two-tone" : val == TONE_GEN_SINGLE ? "single" : "off");
            }
        } else {
            send_rprt(fd, -1);
            printf("rigctl: U %s -> unsupported function\n", cmd + 1);
        }
        return 0;
    }

    if (cmd[0] == 'v' && (cmd[1] == '\0' || cmd[1] == ' ')) {
        // get_vfo - maxibitx has one VFO; always report it
        send_line(fd, "VFOA\n");
        get_log("rigctl: v -> VFOA\n");
        return 0;
    }
    if (cmd[0] == 'V' && cmd[1] == ' ') {
        // set_vfo <vfo> - one VFO, nothing to switch to: accept any name.
        send_rprt(fd, 0);
        printf("rigctl: V %s -> ok (single VFO)\n", cmd + 2);
        return 0;
    }

    if ((cmd[0] == 'b' && cmd[1] == ' ') || strncmp(cmd, "\\send_morse ", 12) == 0) {
        // send_morse <text>: queued for the keyer at its current speed, in
        // CW and CWR only. Prosigns as <AR>, <SK>, <BT>, <KN>, <AS>, <BK>,
        // <HH>, <SN> (morse.h). Refused whole, with RPRT -1, if it doesn't
        // fit in the queue.
        const char *text = (cmd[0] == 'b') ? cmd + 2 : cmd + 12;
        enum radio_mode mode = radio_get_mode();
        char internal[LINE_MAX_LEN], skipped[32];
        int n = morse_from_plain(text, internal, sizeof(internal), skipped, sizeof(skipped));
        if (mode != RADIO_MODE_CW && mode != RADIO_MODE_CWR) {
            send_rprt(fd, -1);
            printf("rigctl: b %s -> refused, text is sent in CW or CWR only\n", text);
        } else {
            int r = keyer_send_text(internal);
            if (r == 0)
                cw_text_queued();
            send_rprt(fd, r == 0 ? 0 : -1);
            printf("rigctl: b %s -> %s", text,
                   r == 0    ? "queued"
                   : r == -1 ? "refused, not enough room in the text queue"
                             : "refused, this keyer doesn't send text");
            if (r == 0)
                printf(", %d characters at %d WPM", n, keyer_get_wpm());
            if (skipped[0])
                printf(" (skipped, not in the Morse table: %s)", skipped);
            printf("\n");
        }
        return 0;
    }

    if (strcmp(cmd, "\\spot") == 0) {
        // Extension: SPOT, auto zero-beat (radio_spot()). Moves the dial so
        // the strongest CW tone near the pitch is heard on it, clears RIT
        // and keeps XIT. Reply: the dial's move in Hz and the new dial
        // frequency, or RPRT -9 when not in CW/CWR or transmitting, RPRT -5
        // when under 1.5 s has passed since the last retune (try again),
        // RPRT -12 when no signal stands clearly above the noise.
        int moved = 0;
        enum radio_spot_result r = radio_spot(&moved);
        if (r == RADIO_SPOT_OK) {
            char buf[48];
            snprintf(buf, sizeof(buf), "%d %d\n", moved, freq_hdr);
            send_line(fd, buf);
        } else {
            send_rprt(fd, r == RADIO_SPOT_NOT_YET ? -5 : r == RADIO_SPOT_NO_SIGNAL ? -12 : -9);
        }
        get_log("rigctl: \\spot -> %d (%+d Hz)\n", (int)r, moved);
        return 0;
    }

    if (strncmp(cmd, "\\get_cw_text", 12) == 0 && (cmd[12] == '\0' || cmd[12] == ' ')) {
        // Extension: the CW decoder's text from character number <since>
        // on (cw_decoder_read()). Reply: the next number, the text's length
        // and the text, each after a space, on one line, with each line
        // break as '|'. The length is there because a client that strips
        // the reply would lose a trailing space. Pass 0 first (the decoder
        // returns what it still holds), then the number each reply gives.
        unsigned long since = 0;
        if (cmd[12] == ' ')
            since = strtoul(cmd + 13, NULL, 10);
        char text[CW_DECODER_TEXT_KEEP + 1];
        uint32_t next = cw_decoder_read((uint32_t)since, text, sizeof(text));
        for (char *c = text; *c; c++)
            if (*c == '\n')
                *c = '|';
        char buf[CW_DECODER_TEXT_KEEP + 24];
        snprintf(buf, sizeof(buf), "%u %zu %s\n", (unsigned)next, strlen(text), text);
        send_line(fd, buf);
        get_log("rigctl: \\get_cw_text %lu -> %u, %zu characters\n", since, (unsigned)next,
                strlen(text));
        return 0;
    }

    if (strcmp(cmd, "\\stop_morse") == 0) {
        // The element being sent completes; the rest of the text is dropped.
        keyer_stop_text();
        send_rprt(fd, 0);
        printf("rigctl: \\stop_morse -> text stopped\n");
        return 0;
    }

    if (strcmp(cmd, "\\interfaces") == 0) {
        // Extension: every interface's state on one line, for the control
        // panel's Status tab. Records separated by '|', each
        // name;where;state;detail with state off, down, waiting or active
        // (iface_status.h); detail is for a person.
        char out[1024];
        size_t len = 0;
        char rig[IFACE_DETAIL_LEN] = "";
        size_t rlen = 0;
        pthread_mutex_lock(&rig_clients_lock);
        int n = rig_client_count;
        for (int i = 0; i < n; i++) {
            int w = snprintf(rig + rlen, sizeof(rig) - rlen, "%s%s", i ? ", " : "",
                             rig_clients[i].ip);
            if (w > 0)
                rlen += (size_t)w < sizeof(rig) - rlen ? (size_t)w : sizeof(rig) - rlen - 1;
        }
        pthread_mutex_unlock(&rig_clients_lock);
        len += (size_t)snprintf(out + len, sizeof(out) - len, "rigctld;TCP %d;active;%d client%s: %s",
                                listen_port, n, n == 1 ? "" : "s", rig);
        static const char *state_names[] = {"off", "down", "waiting", "active"};
        struct { const char *name; char where[24]; void (*fn)(struct iface_status *); } others[] = {
            {"TCI", "", tci_status},
            {"HPSDR", "", hpsdr_status},
            {"iq_stream", "", iq_stream_status},
            {"USB gadget", "USB", uac_status},
        };
        snprintf(others[0].where, sizeof(others[0].where), "TCP %d", tci_port);
        snprintf(others[1].where, sizeof(others[1].where), "UDP %d", HPSDR_PORT);
        snprintf(others[2].where, sizeof(others[2].where), "UDP %d", IQ_STREAM_PORT);
        for (size_t i = 0; i < sizeof(others) / sizeof(others[0]) && len < sizeof(out); i++) {
            struct iface_status st = {IFACE_DOWN, ""};
            others[i].fn(&st);
            len += (size_t)snprintf(out + len, sizeof(out) - len, "|%s;%s;%s;%s", others[i].name,
                                    others[i].where, state_names[st.state], st.detail);
        }
        if (len >= sizeof(out) - 1)
            len = sizeof(out) - 2;
        out[len] = '\n';
        out[len + 1] = '\0';
        send_line(fd, out);
        get_log("rigctl: \\interfaces -> sent\n");
        return 0;
    }

    if (strcmp(cmd, "\\radio_status") == 0) {
        // Extension: the radio's health and settings on one line, for the
        // control panel's Status tab: key=value fields separated by '|'.
        struct timespec now;
        clock_gettime(CLOCK_MONOTONIC, &now);
        struct sound_health h;
        sound_get_health(&h);
        struct tci_tx_stats t;
        tci_stream_tx_stats(&t);
        int outcome = codec_check_outcome();
        const char *codec = outcome == CODEC_CHECK_CLEAN       ? "clean"
                            : outcome == CODEC_CHECK_BAD_STATE ? "bad state"
                            : outcome == CODEC_CHECK_RUNNING   ? "checking"
                                                               : "not measured";
        char out[768];
        snprintf(out, sizeof(out),
                 "board=%s|uptime_s=%ld|codec=%s|xruns_capture=%u|xruns_playback=%u|clips=%u"
                 "|last_clip_hz=%d|tci_tx=%lu|tci_tx_dry=%lu|tci_last_longest_wait_ms=%.0f"
                 "|cal_hz=%ld|codec_rate_hz=%d|xtal_center_hz=%d|bfo_hz=%d"
                 "|power_limit_pct=%d|power_pct=%.0f\n",
                 radio_hw_board_name(), (long)(now.tv_sec - started.tv_sec), codec,
                 h.xruns_capture, h.xruns_playback, h.clips, h.last_clip_hz, t.transmissions,
                 t.dry_transmissions, t.transmissions ? t.max_gap_ms : 0.0,
                 (long)si5351_get_calibration(), codec_rate, radio_get_xtal_filter_center(),
                 bfo_freq, tx_power_limit_pct, sound_get_tx_power() * 100.0);
        send_line(fd, out);
        get_log("rigctl: \\radio_status -> sent\n");
        return 0;
    }

    if (strcmp(cmd, "\\shutdown_maxibitx") == 0) {
        // Extension: stops maxibitx as SIGTERM or Ctrl-C does, by sending
        // itself one: maxibitx.c's shutdown drops PTT and the relays first.
        // The reply goes out before that starts, and the connection then
        // closes with the server. A name no Hamlib client sends.
        send_rprt(fd, 0);
        printf("rigctl: \\shutdown_maxibitx -> stopping maxibitx\n");
        fflush(stdout);
        kill(getpid(), SIGTERM);
        return 0;
    }

    if (strcmp(cmd, "chk_vfo") == 0 || strcmp(cmd, "\\chk_vfo") == 0) {
        // Single-VFO radio - report "not in VFO mode" so callers send
        // plain f/F/t/T without needing a VFO argument.
        send_line(fd, "0\n");
        get_log("rigctl: chk_vfo -> 0\n");
        return 0;
    }

    if (strcmp(cmd, "dump_state") == 0 || strcmp(cmd, "\\dump_state") == 0) {
        // Minimal, spec-shaped dump_state (format checked against Hamlib's
        // rigctl_parse.c). Advertises only what exists: no IF shift, no
        // preamp/attenuator, no filter list; max_rit and max_xit are real.
        // has_get_level = RIG_LEVEL_AF (1<<3) | RIG_LEVEL_CWPITCH (1<<11) |
        // RIG_LEVEL_RFPOWER (1<<12) | RIG_LEVEL_KEYSPD (1<<14) |
        // RIG_LEVEL_AGC (1<<17) | RIG_LEVEL_STRENGTH (1<<30) = 0x40025808
        // (bit numbers from Hamlib 4.5's rig.h); has_set_level drops STRENGTH
        // (an S-meter can't be set) = 0x25808. ALC isn't advertised: this server reports it in dB
        // rather than Hamlib's 0.0-1.0, so it's an extension like MICGAIN.
        // Nor is CWWIDTH, which isn't a RIG_LEVEL at all. CWPITCH is, though
        // quantized here: a client's set is honored to the nearest pitch, as
        // on a rig with a coarse pitch control. has_get_func/set_func stay
        // 0: NARROW, FFTFILT, TONE, PADREV, KEYER and MORSE aren't
        // RIG_FUNC bits, and MUTE, which is, isn't advertised.
        //
        // Mode masks carry the modes m/M actually handle: CW (0x2), USB
        // (0x4), LSB (0x8), CWR (0x80) and PKTUSB (0x800, DIGITAL) =
        // 0x88e. RX covers 0-30MHz. TX ranges are the [tx_band] entries
        // from hw_settings.ini, or 1.8-30MHz if none were loaded; power
        // is advertised as a flat 5W
        // (docs/dsp_design_notes/tx_power_calibration.md). When a
        // [tx_band] table is loaded these are also enforced: radio.c
        // refuses PTT outside them (hw_settings_tx_allowed()). On a board
        // that may not transmit (radio_hw_tx_permitted()) there are none.
        send_line(fd, "0\n");                        // protocol version
        send_line(fd, "1\n");                        // rig model (1 = RIG_MODEL_DUMMY)
        send_line(fd, "2\n");                         // ITU region (best-effort default)
        send_line(fd, "0 30000000 0x88e -1 -1 0x1 0x0\n"); // RX range: 0-30MHz, RX-only, VFO A
        send_line(fd, "0 0 0 0 0 0 0\n");             // RX range list terminator
        {
            char buf[80];
            if (!radio_hw_tx_permitted()) {
                // no TX ranges: radio.c refuses every transmit request
            } else if (tx_band_scale_count > 0) {
                for (int i = 0; i < tx_band_scale_count; i++) {
                    snprintf(buf, sizeof(buf), "%d %d 0x88e 5000 5000 0x1 0x0\n",
                             tx_band_scales[i].f_start, tx_band_scales[i].f_stop);
                    send_line(fd, buf);                // TX range: one [tx_band], 5W, VFO A
                }
            } else {
                send_line(fd, "1800000 30000000 0x88e 5000 5000 0x1 0x0\n"); // TX range: HF fallback
            }
        }
        send_line(fd, "0 0 0 0 0 0 0\n");             // TX range list terminator
        send_line(fd, "0x88e 1\n");                   // one tuning step: 1 Hz, all modes
        send_line(fd, "0 0\n");                       // tuning step list terminator
        send_line(fd, "0 0\n");                       // empty filter list
        {
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", RIT_MAX_HZ);
            send_line(fd, buf);                        // max_rit
        }
        {
            char buf[16];
            snprintf(buf, sizeof(buf), "%d\n", XIT_MAX_HZ);
            send_line(fd, buf);                        // max_xit
        }
        send_line(fd, "0\n");                         // max_ifshift
        send_line(fd, "0\n");                         // announces
        send_line(fd, "\n");                          // preamp list (empty)
        send_line(fd, "\n");                          // attenuator list (empty)
        send_line(fd, "0x0\n");                       // has_get_func
        send_line(fd, "0x0\n");                       // has_set_func
        send_line(fd, "0x40025808\n");                // has_get_level (AF | CWPITCH | RFPOWER | KEYSPD | AGC | STRENGTH)
        send_line(fd, "0x25808\n");                   // has_set_level (AF | CWPITCH | RFPOWER | KEYSPD | AGC)
        send_line(fd, "0x0\n");                       // has_get_parm
        send_line(fd, "0x0\n");                       // has_set_parm
        get_log("rigctl: dump_state -> sent\n");
        return 0;
    }

    // Unknown command - reply cleanly instead of hanging the client.
    send_rprt(fd, -1);
    printf("rigctl: %s -> unknown command\n", cmd);
    return 0;
}

static void *client_thread(void *arg)
{
    thread_name("mx-rigctl-cli");
    int fd = (int)(intptr_t)arg;

    char buf[LINE_MAX_LEN];
    size_t buf_len = 0;

    while (running) {
        char c;
        ssize_t n = recv(fd, &c, 1, 0);
        if (n <= 0) break;   // disconnected or error

        if (c == '\n') {
            buf[buf_len] = '\0';
            if (handle_line(fd, buf) < 0) break;
            buf_len = 0;
        } else if (buf_len + 1 < sizeof(buf)) {
            buf[buf_len++] = c;
        }
        // else: line too long - silently drop extra bytes until '\n'
    }

    close(fd);
    pthread_mutex_lock(&rig_clients_lock);
    for (int i = 0; i < rig_client_count; i++) {
        if (rig_clients[i].fd == fd) {
            rig_clients[i] = rig_clients[--rig_client_count];
            break;
        }
    }
    pthread_mutex_unlock(&rig_clients_lock);
    printf("hamlib: client disconnected\n");
    return NULL;
}

static void *accept_thread_fn(void *arg)
{
    thread_name("mx-rigctld");
    (void)arg;
    while (running) {
        struct sockaddr_in client_addr;
        socklen_t len = sizeof(client_addr);
        int fd = accept(listen_fd, (struct sockaddr *)&client_addr, &len);
        if (fd < 0) {
            if (!running) break;
            continue;
        }

        int one = 1;
        setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));

        printf("hamlib: client connected from %s:%d\n",
               inet_ntoa(client_addr.sin_addr), ntohs(client_addr.sin_port));
        pthread_mutex_lock(&rig_clients_lock);
        if (rig_client_count < RIG_CLIENTS_MAX) {
            rig_clients[rig_client_count].fd = fd;
            inet_ntop(AF_INET, &client_addr.sin_addr, rig_clients[rig_client_count].ip,
                      sizeof(rig_clients[rig_client_count].ip));
            rig_client_count++;
        }
        pthread_mutex_unlock(&rig_clients_lock);

        pthread_t tid;
        if (pthread_create(&tid, NULL, client_thread, (void *)(intptr_t)fd) == 0) {
            pthread_detach(tid);
        } else {
            close(fd);
        }
    }
    return NULL;
}

int hamlib_init(int port)
{
    listen_fd = socket(AF_INET, SOCK_STREAM, 0);
    if (listen_fd < 0) {
        printf("hamlib: socket() failed: %s\n", strerror(errno));
        return -1;
    }

    int optval = 1;
    setsockopt(listen_fd, SOL_SOCKET, SO_REUSEADDR, &optval, sizeof(optval));

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons((uint16_t)port);
    addr.sin_addr.s_addr = htonl(INADDR_ANY);

    if (bind(listen_fd, (struct sockaddr *)&addr, sizeof(addr)) < 0) {
        printf("hamlib: bind() to port %d failed: %s\n", port, strerror(errno));
        close(listen_fd);
        listen_fd = -1;
        return -1;
    }

    if (listen(listen_fd, 4) < 0) {
        printf("hamlib: listen() failed: %s\n", strerror(errno));
        close(listen_fd);
        listen_fd = -1;
        return -1;
    }

    listen_port = port;
    clock_gettime(CLOCK_MONOTONIC, &started);
    running = 1;
    if (pthread_create(&accept_thread, NULL, accept_thread_fn, NULL) != 0) {
        printf("hamlib: failed to start accept thread\n");
        running = 0;
        close(listen_fd);
        listen_fd = -1;
        return -1;
    }
    pthread_detach(accept_thread);
    const char *t = getenv("MAXIBITX_RIGCTL_TRACE");
    trace_reads = t && t[0] && strcmp(t, "0") != 0;
    printf("init: Hamlib/rigctld listening on TCP %d%s\n", port,
           trace_reads ? ", logging every command (MAXIBITX_RIGCTL_TRACE)" : "");
    return 0;
}

void hamlib_stop(void)
{
    running = 0;
    if (listen_fd >= 0) {
        close(listen_fd);
        listen_fd = -1;
    }
}
