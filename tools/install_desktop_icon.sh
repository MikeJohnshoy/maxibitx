#!/bin/bash
# install_desktop_icon.sh - puts a maxibitx icon on this user's desktop and
# in the applications menu. The icon runs start_maxibitx.sh: maxibitx in a
# terminal window, then the control panel full screen.
#
#   bash tools/install_desktop_icon.sh              the icon and the menu entry
#   bash tools/install_desktop_icon.sh --autostart  also start it when the desktop starts
#   bash tools/install_desktop_icon.sh --remove     take all three away again
#
# The entries hold this repository's full path, so run it again if the
# repository moves. Both scripts are run through bash, so neither needs
# its executable bit (which a file uploaded through GitHub's web page
# doesn't have, and which ./update's git stash would undo if set here).

REPO="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null)"
[ -n "$DESKTOP_DIR" ] || DESKTOP_DIR="$HOME/Desktop"
MENU="$HOME/.local/share/applications/maxibitx.desktop"
ICON="$DESKTOP_DIR/maxibitx.desktop"
AUTOSTART="$HOME/.config/autostart/maxibitx.desktop"

if [ "$1" = "--remove" ]; then
  rm -f "$MENU" "$ICON" "$AUTOSTART"
  echo "maxibitx's icon, menu entry and autostart removed"
  exit 0
fi

write_entry() {
  mkdir -p "$(dirname "$1")"
  cat >"$1" <<EOF
[Desktop Entry]
Type=Application
Name=maxibitx
Comment=Start the maxibitx radio and its control panel
Exec=bash $REPO/tools/start_maxibitx.sh
Path=$REPO
Icon=$REPO/data/maxibitx_launcher.png
Terminal=false
Categories=Network;HamRadio;
EOF
  chmod +x "$1"
  echo "wrote $1"
}

write_entry "$MENU"
write_entry "$ICON"
# The file manager runs a desktop launcher without asking only once it is
# marked trusted; without gio this is skipped and it asks the first time.
gio set "$ICON" metadata::trusted true 2>/dev/null
if [ "$1" = "--autostart" ]; then
  write_entry "$AUTOSTART"
else
  rm -f "$AUTOSTART"
fi
