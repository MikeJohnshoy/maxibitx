#!/bin/bash
# start_maxibitx.sh - starts maxibitx in a terminal window, then the control
# panel full screen: what the desktop icon runs (install_desktop_icon.sh).
# It works from the repository it is in, wherever that is.
#
# - The panel starts once maxibitx is listening on rigctld's port. If
#   maxibitx stops before that, the panel isn't started, and the terminal
#   window stays open to show why.
# - maxibitx already running: only the panel is started, and only if it
#   isn't running too. So the icon also brings the panel back after Close
#   panel.
# - Closing the terminal window stops maxibitx cleanly, as Ctrl-C does
#   (it takes SIGHUP like SIGTERM). Stop radio in the panel's Settings
#   stops both and closes the window.
#
# With --console it is the part that runs in the terminal window.

REPO="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
RIGCTLD_PORT=4532 # src/maxibitx.c's HAMLIB_PORT
WAIT_S=30         # start-up takes a few seconds; this is the most it waits

if [ "$1" = "--console" ]; then
  cd "$REPO" || exit 1
  ./maxibitx
  status=$?
  if [ "$status" -ne 0 ]; then
    echo
    read -r -p "maxibitx stopped (exit status $status) - press Enter to close this window"
  fi
  exit "$status"
fi

listening() {
  ss -ltn "sport = :$RIGCTLD_PORT" 2>/dev/null | grep -q LISTEN
}

if ! pgrep -x maxibitx >/dev/null; then
  if command -v lxterminal >/dev/null; then
    lxterminal -t maxibitx -e "bash $REPO/tools/start_maxibitx.sh --console" &
  else
    x-terminal-emulator -e bash "$REPO/tools/start_maxibitx.sh" --console &
  fi
  # Wait for rigctld. Give the window two seconds to start maxibitx
  # before taking its absence to mean it stopped.
  for ((i = 0; i < WAIT_S * 2; i++)); do
    listening && break
    if [ "$i" -ge 4 ] && ! pgrep -x maxibitx >/dev/null; then
      exit 1
    fi
    sleep 0.5
  done
  listening || exit 1
fi

if ! pgrep -f "tools/rigctl_panel.py" >/dev/null; then
  cd "$REPO" || exit 1
  exec python3 tools/rigctl_panel.py --fullscreen --host 127.0.0.1
fi
