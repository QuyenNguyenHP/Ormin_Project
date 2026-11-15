#!/usr/bin/env bash
# ORMIN HMI kiosk launcher for Raspberry Pi 5 (Raspberry Pi OS Bookworm, Wayland/labwc).
#
# Started by the desktop session (see setup-kiosk.sh). It:
#   1. waits until the HMI web page answers,
#   2. keeps the screen awake,
#   3. runs Chromium full screen as a native Wayland app with touch enabled,
#   4. restarts Chromium if it ever exits or crashes.
#
# Settings can be overridden in ~/.config/ormin-hmi/kiosk.env, for example:
#   HMI_URL=http://127.0.0.1
#   KIOSK_KEEP_SCREEN_ON=1
#
# Maintenance: create ~/.local/state/ormin-hmi/kiosk.stop and close Chromium
# (Alt+F4) to get back to the desktop without the launcher reopening it.
set -u

CONFIG_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/ormin-hmi/kiosk.env"
# shellcheck disable=SC1090
[ -f "$CONFIG_FILE" ] && . "$CONFIG_FILE"

HMI_URL="${HMI_URL:-http://127.0.0.1}"
KIOSK_KEEP_SCREEN_ON="${KIOSK_KEEP_SCREEN_ON:-1}"
KIOSK_WAIT_SECONDS="${KIOSK_WAIT_SECONDS:-120}"
KIOSK_EXTRA_FLAGS="${KIOSK_EXTRA_FLAGS:-}"
LOG_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/ormin-hmi"
LOG_FILE="$LOG_DIR/kiosk.log"
LOCK_FILE="${XDG_RUNTIME_DIR:-/tmp}/ormin-hmi-kiosk.lock"

mkdir -p "$LOG_DIR"
exec >>"$LOG_FILE" 2>&1
log() { echo "$(date '+%F %T') $*"; }

# Only one launcher per session (autostart can fire twice after a crash/re-login).
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  log "Another kiosk launcher is already running; exiting."
  exit 0
fi

CHROMIUM="$(command -v chromium || command -v chromium-browser || true)"
if [ -z "$CHROMIUM" ]; then
  log "Chromium is not installed (sudo apt install chromium)."
  exit 1
fi

# --- Display session -------------------------------------------------------
if [ -n "${WAYLAND_DISPLAY:-}" ]; then
  SESSION="wayland"
  PLATFORM_FLAGS=(--ozone-platform=wayland)
else
  SESSION="x11"
  export DISPLAY="${DISPLAY:-:0}"
  PLATFORM_FLAGS=(--ozone-platform=x11)
fi
log "Starting kiosk: session=$SESSION url=$HMI_URL chromium=$CHROMIUM"

# --- Keep the screen on ----------------------------------------------------
keep_screen_on() {
  [ "$KIOSK_KEEP_SCREEN_ON" = "1" ] || return 0
  if [ "$SESSION" = "wayland" ]; then
    # Raspberry Pi OS blanks the screen through swayidle; stop it for the kiosk.
    pkill -x swayidle 2>/dev/null && log "Stopped swayidle (screen blanking)."
  elif command -v xset >/dev/null; then
    xset s off; xset -dpms; xset s noblank
  fi
}
keep_screen_on

# --- Wait for the HMI ------------------------------------------------------
for ((elapsed = 0; elapsed < KIOSK_WAIT_SECONDS; elapsed += 2)); do
  if curl -fsS -o /dev/null --max-time 2 "$HMI_URL"; then
    log "HMI is reachable after ${elapsed}s."
    break
  fi
  sleep 2
done

# --- Chromium --------------------------------------------------------------
PROFILE_DIR="$LOG_DIR/chromium-profile"
CHROMIUM_FLAGS=(
  "${PLATFORM_FLAGS[@]}"
  --kiosk
  --user-data-dir="$PROFILE_DIR"
  # Touch: deliver real touch events, no pinch zoom, no swipe-back / pull-to-refresh.
  --touch-events=enabled
  --disable-pinch
  --overscroll-history-navigation=0
  --pull-to-refresh=0
  # No dialogs, bubbles or keyring prompts on the HMI screen.
  --noerrdialogs
  --disable-infobars
  --disable-session-crashed-bubble
  --disable-features=Translate,TranslateUI
  --no-first-run
  --password-store=basic
  --check-for-update-interval=31536000
)
# shellcheck disable=SC2206
[ -n "$KIOSK_EXTRA_FLAGS" ] && CHROMIUM_FLAGS+=($KIOSK_EXTRA_FLAGS)

# Remove a stale "Chromium did not shut down correctly" state from a power cut.
PREFS="$PROFILE_DIR/Default/Preferences"
if [ -f "$PREFS" ]; then
  sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"[^"]*"/"exit_type":"Normal"/' "$PREFS"
fi

STOP_FILE="$LOG_DIR/kiosk.stop"
rm -f "$STOP_FILE"

# Restart Chromium whenever it exits (crash, out of memory...), unless the
# maintenance stop file exists.
while true; do
  log "Launching Chromium."
  "$CHROMIUM" "${CHROMIUM_FLAGS[@]}" "$HMI_URL"
  code=$?
  if [ -f "$STOP_FILE" ]; then
    log "Chromium exited ($code) and kiosk.stop exists; leaving kiosk mode."
    rm -f "$STOP_FILE"
    exit 0
  fi
  log "Chromium exited with code $code; restarting in 3 s."
  keep_screen_on
  sleep 3
done
