#!/usr/bin/env bash
# One-time kiosk setup for the ORMIN HMI on Raspberry Pi 5
# (Raspberry Pi OS Bookworm, Wayland with the labwc compositor).
#
# Run as the desktop user (not root), from anywhere:
#   bash HMI/deploy/kiosk/setup-kiosk.sh            # normal setup
#   bash HMI/deploy/kiosk/setup-kiosk.sh --keep-cursor   # leave the mouse pointer visible
#   bash HMI/deploy/kiosk/setup-kiosk.sh --uninstall     # remove the kiosk autostart
#
# What it does (safe to run again):
#   - desktop auto-login + labwc (Wayland) session + no screen blanking (raspi-config)
#   - installs Chromium and curl if missing
#   - removes the old X11 autostart entries (.desktop / LXDE) of the previous guide
#   - starts start-kiosk.sh from ~/.config/labwc/autostart
#   - hides the mouse pointer with an invisible cursor theme (replaces unclutter)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LAUNCHER="$SCRIPT_DIR/start-kiosk.sh"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
LABWC_DIR="$CONFIG_HOME/labwc"
CURSOR_THEME="ormin-invisible"
CURSOR_DIR="$HOME/.local/share/icons/$CURSOR_THEME"
BEGIN_MARK="# >>> ormin-hmi kiosk >>>"
END_MARK="# <<< ormin-hmi kiosk <<<"
NEEDS_REBOOT=0

KEEP_CURSOR=0
UNINSTALL=0
for arg in "$@"; do
  case "$arg" in
    --keep-cursor) KEEP_CURSOR=1 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

say() { printf '\n==> %s\n' "$*"; }

if [ "$(id -u)" -eq 0 ]; then
  echo "Run this script as the desktop user (e.g. drums), not with sudo." >&2
  exit 1
fi

# Remove our marked block from a file (keeps everything else).
remove_block() {
  local file="$1"
  [ -f "$file" ] || return 0
  sed -i "/^$BEGIN_MARK\$/,/^$END_MARK\$/d" "$file"
}

append_block() {
  local file="$1" content="$2"
  remove_block "$file"
  printf '%s\n%s\n%s\n' "$BEGIN_MARK" "$content" "$END_MARK" >>"$file"
}

backup_once() {
  local file="$1"
  [ -f "$file" ] && [ ! -f "$file.before-ormin-kiosk" ] && cp "$file" "$file.before-ormin-kiosk"
  return 0
}

# --------------------------------------------------------------------------
if [ "$UNINSTALL" -eq 1 ]; then
  say "Removing ORMIN HMI kiosk autostart and cursor theme"
  remove_block "$LABWC_DIR/autostart"
  remove_block "$LABWC_DIR/environment"
  rm -rf "$CURSOR_DIR"
  echo "Done. Log out or reboot to return to the normal desktop."
  exit 0
fi

chmod +x "$LAUNCHER"

# --------------------------------------------------------------------------
say "1/6 Desktop auto-login, Wayland (labwc) and screen blanking"
if command -v raspi-config >/dev/null; then
  sudo raspi-config nonint do_boot_behaviour B4   # desktop, auto-login
  if ! pgrep -x labwc >/dev/null; then
    echo "The running session is not labwc; switching the desktop to Wayland/labwc."
    sudo raspi-config nonint do_wayland W3        # W1 = X11, W2 = Wayfire, W3 = labwc
    NEEDS_REBOOT=1
  fi
  sudo raspi-config nonint do_blanking 1          # 1 = disable screen blanking
else
  echo "raspi-config not found: enable desktop auto-login, the labwc session and"
  echo "disable screen blanking manually."
fi

# --------------------------------------------------------------------------
say "2/6 Packages (Chromium, curl)"
missing=()
command -v chromium >/dev/null || command -v chromium-browser >/dev/null || missing+=(chromium)
command -v curl >/dev/null || missing+=(curl)
if [ "${#missing[@]}" -gt 0 ]; then
  sudo apt-get update
  sudo apt-get install -y "${missing[@]}" || sudo apt-get install -y chromium-browser curl
else
  echo "Already installed."
fi

# --------------------------------------------------------------------------
say "3/6 Removing the old X11 kiosk autostart (unclutter / xset version)"
old_desktop="$CONFIG_HOME/autostart/ormin-hmi-kiosk.desktop"
if [ -f "$old_desktop" ]; then
  mv "$old_desktop" "$old_desktop.disabled"
  echo "Disabled $old_desktop"
fi
for lx in "$CONFIG_HOME"/lxsession/*/autostart; do
  [ -f "$lx" ] || continue
  if grep -q "start-kiosk.sh" "$lx"; then
    backup_once "$lx"
    sed -i '/start-kiosk.sh/d' "$lx"
    echo "Removed kiosk line from $lx"
  fi
done
pkill -x unclutter 2>/dev/null || true

# --------------------------------------------------------------------------
say "4/6 labwc autostart"
mkdir -p "$LABWC_DIR"
# A user autostart file replaces the system one, so start from a copy of it to
# keep the panel/desktop services Raspberry Pi OS normally launches.
if [ ! -f "$LABWC_DIR/autostart" ] && [ -f /etc/xdg/labwc/autostart ]; then
  cp /etc/xdg/labwc/autostart "$LABWC_DIR/autostart"
fi
touch "$LABWC_DIR/autostart"
backup_once "$LABWC_DIR/autostart"
append_block "$LABWC_DIR/autostart" "\"$LAUNCHER\" &"
echo "Kiosk starts from $LABWC_DIR/autostart"

# --------------------------------------------------------------------------
say "5/6 Mouse pointer"
# Same as autostart: keep the system environment (keyboard layout, theme...).
if [ ! -f "$LABWC_DIR/environment" ] && [ -f /etc/xdg/labwc/environment ]; then
  cp /etc/xdg/labwc/environment "$LABWC_DIR/environment"
fi
touch "$LABWC_DIR/environment"
backup_once "$LABWC_DIR/environment"
if [ "$KEEP_CURSOR" -eq 1 ]; then
  remove_block "$LABWC_DIR/environment"
  rm -rf "$CURSOR_DIR"
  echo "Pointer stays visible (--keep-cursor)."
else
  python3 - "$CURSOR_DIR" <<'PY'
"""Write an Xcursor theme whose cursors are a single transparent pixel."""
import os
import struct
import sys

theme = sys.argv[1]
cursors = os.path.join(theme, "cursors")
os.makedirs(cursors, exist_ok=True)

def xcursor() -> bytes:
    size = 24
    header = struct.pack("<4sIII", b"Xcur", 16, 0x10000, 1)
    toc = struct.pack("<III", 0xFFFD0002, size, 16 + 12)
    image = struct.pack("<IIIIIIIII", 36, 0xFFFD0002, size, 1, 1, 1, 0, 0, 0)
    pixel = struct.pack("<I", 0x00000000)  # fully transparent ARGB
    return header + toc + image + pixel

names = """default left_ptr arrow top_left_arrow pointer hand hand1 hand2 pointing_hand
text xterm ibeam vertical-text wait watch progress left_ptr_watch half-busy crosshair
cross tcross move fleur all-scroll grab grabbing openhand closedhand dnd-move dnd-none
not-allowed no-drop forbidden crossed_circle help question_arrow whats_this context-menu
cell plus copy dnd-copy alias dnd-link col-resize row-resize ew-resize ns-resize
nesw-resize nwse-resize e-resize w-resize n-resize s-resize ne-resize nw-resize se-resize
sw-resize sb_h_double_arrow sb_v_double_arrow size_hor size_ver size_bdiag size_fdiag
size_all h_double_arrow v_double_arrow top_side bottom_side left_side right_side
top_left_corner top_right_corner bottom_left_corner bottom_right_corner zoom-in zoom-out
pirate X_cursor right_ptr center_ptr draft pencil""".split()

data = xcursor()
with open(os.path.join(cursors, "left_ptr"), "wb") as handle:
    handle.write(data)
for name in names:
    path = os.path.join(cursors, name)
    if name != "left_ptr" and not os.path.lexists(path):
        os.symlink("left_ptr", path)
with open(os.path.join(theme, "index.theme"), "w") as handle:
    handle.write("[Icon Theme]\nName=ORMIN invisible cursor\nComment=Hidden pointer for the HMI kiosk\n")
print(f"Invisible cursor theme written to {theme}")
PY
  append_block "$LABWC_DIR/environment" "XCURSOR_THEME=$CURSOR_THEME"
  echo "Pointer hidden from the next login (run again with --keep-cursor to undo)."
fi

# --------------------------------------------------------------------------
say "6/6 Kiosk settings file"
env_file="$CONFIG_HOME/ormin-hmi/kiosk.env"
mkdir -p "$(dirname "$env_file")"
if [ ! -f "$env_file" ]; then
  cat >"$env_file" <<'ENV'
# ORMIN HMI kiosk settings (read by start-kiosk.sh at every start)
HMI_URL=http://127.0.0.1
# 1 = stop swayidle so the screen never blanks
KIOSK_KEEP_SCREEN_ON=1
# Seconds to wait for the HMI web page before opening Chromium anyway
KIOSK_WAIT_SECONDS=120
# Extra Chromium flags, e.g. --force-device-scale-factor=1
KIOSK_EXTRA_FLAGS=
ENV
  echo "Created $env_file"
else
  echo "Keeping existing $env_file"
fi

say "Done"
echo "Launcher : $LAUNCHER"
echo "Log file : ${XDG_STATE_HOME:-$HOME/.local/state}/ormin-hmi/kiosk.log"
if [ "$NEEDS_REBOOT" -eq 1 ]; then
  echo "The desktop session was switched to Wayland/labwc: reboot now with 'sudo reboot'."
else
  echo "Reboot (sudo reboot) or log out and in again to start the kiosk."
fi
