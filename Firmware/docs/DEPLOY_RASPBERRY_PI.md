# HMI Deployment Guide for Raspberry Pi

This document explains step by step how to deploy:

- 🐍 the Flask backend for Modbus TCP reading
- 🌐 the frontend build served by `apache2`
- 🖥️ kiosk mode so the Raspberry Pi opens the HMI automatically in full screen at boot

This guide is based on the current code in this repository:

- Frontend: React + Vite
- Backend: Flask + `pymodbus`
- Frontend production output: `HMI/build`
- Backend API: `http://127.0.0.1:8001/api/...`
- Frontend fetches data using relative paths like `/api/...`

## 🧭 1. Recommended deployment architecture

```text
Chromium kiosk
  -> opens http://127.0.0.1

Apache2 :80
  -> /            => serves static frontend files from HMI/build
  -> /api/*       => reverse proxy to Flask at 127.0.0.1:8001

Flask backend :8001
  -> reads Modbus TCP data from PLC/device
```

With this setup:

- ✅ the browser only talks to one origin: `http://<Pi-IP>`
- ✅ the frontend code does not need any fetch path changes
- ✅ `apache2` serves both the frontend and the backend proxy

## 📋 2. Prerequisites

Make sure you have:

- Raspberry Pi OS Desktop installed
- a user with `sudo` access
- the Raspberry Pi connected to the same network as the PLC / Modbus TCP device
- the repository already cloned onto the Pi, for example:

```bash
cd /home/drums
git clone <repo-url> Ormin_Project_V5
```

In this guide, the project path is assumed to be:

```text
/home/drums/Ormin_Project_V5/HMI
```

If your real path is different, replace it everywhere in the commands below.

## 🛠️ 3. Update the system and install required packages

```bash
sudo apt update
sudo apt upgrade -y
sudo apt install -y apache2 python3 python3-pip python3-venv nodejs npm chromium curl libinput-tools
```

Check versions:

```bash
python3 --version
node --version
npm --version
apache2 -v
chromium --version
```

## 📁 4. Prepare the source code on the Pi

```bash
cd /home/drums/Ormin_Project_V5/HMI
```

Check the main project folders:

```bash
ls
```

You should see at least:

- `backend/`
- `src/`
- `public/`
- `package.json`
- `vite.config.mjs`

## ⚙️ 5. Configure the backend Modbus connection

The backend configuration lives in `backend/config/`:

| File | Contents |
| --- | --- |
| `settings.json` | Modbus connection, database paths, history screens, data collector, admin login |
| `signals.json` | every Modbus signal (address, type, scale, history options) |
| `pages.json` | what each HMI screen shows (refers to signals by id) |

The Modbus connection can also be changed from the **Administration** page.
To edit it by hand:

```bash
nano /home/drums/Ormin_Project_V5/HMI/backend/config/settings.json
```

Check and update the `modbus` block:

```json
"modbus": {
  "host": "10.0.0.204",
  "port": 502,
  "unit_id": 20,
  "timeout_seconds": 3.0,
  "poll_interval_ms": 1000
}
```

Meaning:

- `host`: IP address of the PLC / Modbus TCP device
- `port`: usually `502`
- `unit_id`: slave ID / unit ID
- `timeout_seconds`: timeout for each read
- `poll_interval_ms`: how often the backend reads the PLC (one reader for all screens)

Save the file, then test network access to the PLC:

```bash
ping -c 4 10.0.0.204
```

If the Pi cannot reach the PLC, fix the network issue first before continuing.

## 🐍 6. Install and test the Flask backend

### 6.1 Install backend dependencies directly on the Pi

```bash
cd /home/drums/Ormin_Project_V5/HMI
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r backend/requirements.txt
```

The current `requirements.txt` includes:

- `Flask`, `flask-cors`
- `pymodbus`
- `waitress` (production web server used by `app.py`)

### 6.1b Set the admin password

The first install still accepts the factory password `admin123`, and the
backend prints a warning at startup until it is changed:

```bash
cd /home/drums/Ormin_Project_V5/HMI/backend
../.venv/bin/python manage.py set-password
../.venv/bin/python manage.py check-config   # validates signals and pages
```

### 6.2 Run the backend manually for testing

```bash
cd /home/drums/Ormin_Project_V5/HMI
.venv/bin/python backend/app.py
```

The backend listens on:

```text
http://0.0.0.0:8001
```

Open a second terminal on the Pi and test:

```bash
curl http://127.0.0.1:8001/api/health
curl http://127.0.0.1:8001/api/overview
curl http://127.0.0.1:8001/api/engine
curl http://127.0.0.1:8001/api/pid
```

`/api/debug/modbus-snapshot` (raw register values) now requires an admin login.

Optional environment variables for the service (`Environment=` lines):

- `HMI_SESSION_SECRET` – fixed session key (otherwise generated once in `backend/instance/`)
- `HMI_PORT` / `HMI_HOST` – listen address (default `0.0.0.0:8001`)
- `HMI_CORS_ORIGINS` – only if another host must call the API directly
- `HMI_SIMULATE=1` – simulated PLC for testing without hardware (never in production)

Expected result:

- ✅ JSON data is returned if Modbus reads succeed
- ⚠️ or an error JSON appears, which helps debugging

Stop the manual backend test with `Ctrl + C` once everything looks correct.

## 🔁 7. Create a `systemd` service for the backend

Create the service file:

```bash
sudo nano /etc/systemd/system/ormin-hmi-backend.service
```

Use this content:

```ini
[Unit]
Description=Ormin HMI Flask Backend
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=drums
WorkingDirectory=/home/drums/Ormin_Project_V5/HMI
Environment=PYTHONUNBUFFERED=1
ExecStart=/home/drums/Ormin_Project_V5/HMI/.venv/bin/python /home/drums/Ormin_Project_V5/HMI/backend/app.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

If your Raspberry Pi username is not `drums`, update the `User=` line.

Reload and enable the service:

```bash
sudo systemctl daemon-reload
sudo systemctl enable ormin-hmi-backend.service
sudo systemctl start ormin-hmi-backend.service
```

Check status:

```bash
sudo systemctl status ormin-hmi-backend.service
```

Watch logs in real time:

```bash
journalctl -u ormin-hmi-backend.service -f
```

If the backend is healthy, this should work:

```bash
curl http://127.0.0.1:8001/api/overview
```

## 🏗️ 8. Build the frontend for production

### 8.1 Install frontend dependencies

```bash
cd /home/drums/Ormin_Project_V5/HMI
npm ci
```

### 8.2 Build the app

```bash
npm run build
```

According to `vite.config.mjs`, the frontend output is:

```text
/home/drums/Ormin_Project_V5/HMI/build
```

Verify it:

```bash
ls /home/drums/Ormin_Project_V5/HMI/build
```

You should see at least:

- `index.html`
- `assets/`

## 🌐 9. Configure Apache2 to serve the frontend and proxy the API

### 9.1 Enable required Apache modules

```bash
sudo a2enmod rewrite
sudo a2enmod proxy
sudo a2enmod proxy_http
sudo a2enmod headers
```

### 9.2 Create the HMI site config

```bash
sudo nano /etc/apache2/sites-available/ormin-hmi.conf
```

Use this content:

```apache
<VirtualHost *:80>
    ServerAdmin webmaster@localhost
    DocumentRoot /home/drums/Ormin_Project_V5/HMI/build

    <Directory /home/drums/Ormin_Project_V5/HMI/build>
        Options Indexes FollowSymLinks
        AllowOverride All
        Require all granted
    </Directory>

    ProxyPreserveHost On
    ProxyPass /api http://127.0.0.1:8001/api
    ProxyPassReverse /api http://127.0.0.1:8001/api

    RewriteEngine On

    # If the request is not a real file/folder and is not /api,
    # serve index.html so React Router keeps working.
    RewriteCond %{REQUEST_URI} !^/api
    RewriteCond %{DOCUMENT_ROOT}%{REQUEST_URI} !-f
    RewriteCond %{DOCUMENT_ROOT}%{REQUEST_URI} !-d
    RewriteRule ^ /index.html [L]

    ErrorLog ${APACHE_LOG_DIR}/ormin-hmi-error.log
    CustomLog ${APACHE_LOG_DIR}/ormin-hmi-access.log combined
</VirtualHost>
```

### 9.3 Disable the default site and enable the new one

```bash
sudo a2dissite 000-default.conf
sudo a2ensite ormin-hmi.conf
sudo apache2ctl configtest
sudo systemctl restart apache2
```

If `configtest` prints `Syntax OK`, the site config is valid.

### 9.4 Test the frontend through Apache

Test on the Pi:

```bash
curl http://127.0.0.1
curl http://127.0.0.1/api/overview
```

Test from another machine on the same network:

```text
http://<Raspberry-Pi-IP>/
```

To see the Pi IP address:

```bash
hostname -I
```

## 🔐 10. Make sure Apache can read the project files

If the frontend does not load static files, make sure directory permissions allow Apache to read them:

```bash
sudo chmod o+rx /home/drums
sudo chmod -R o+rX /home/drums/Ormin_Project_V5/HMI/build
```

If needed, you can also fix ownership:

```bash
sudo chown -R drums:drums /home/drums/Ormin_Project_V5
```

Only run that `chown` if the project should really belong to user `drums`.

## 🖥️ 11. Configure kiosk mode on Raspberry Pi 5 (Wayland)

Goal:

- the Pi auto-logs into the desktop
- Chromium opens the HMI full screen, as a **native Wayland** app with touch events enabled
- the screen never blanks and the mouse pointer is hidden
- Chromium is reopened automatically if it crashes

Raspberry Pi OS Bookworm on the Pi 5 uses **Wayland with the labwc compositor**.
The previous version of this guide used X11 tools (`DISPLAY=:0`, `xset`, `unclutter`).
Under Wayland those run through the XWayland compatibility layer, where touches are
turned into emulated mouse clicks; that is a common cause of a touchscreen that feels
slow or misses taps. The scripts in `HMI/deploy/kiosk/` replace that setup:

| File | Role |
| --- | --- |
| `deploy/kiosk/setup-kiosk.sh` | one-time setup (run once, safe to run again) |
| `deploy/kiosk/start-kiosk.sh` | started at every login by labwc; waits for the HMI, keeps the screen on, runs and restarts Chromium |

### 11.1 Run the setup script

Run it as the desktop user (`drums`), **not** with `sudo` (it asks for the password when needed):

```bash
cd /home/drums/Ormin_Project_V5/HMI
bash deploy/kiosk/setup-kiosk.sh
sudo reboot
```

What it does:

1. `raspi-config`: desktop auto-login (`B4`), Wayland/labwc session (`W3`) if another session is active, and screen blanking disabled.
2. Installs `chromium` and `curl` if missing.
3. Disables the old X11 kiosk autostart (`~/.config/autostart/ormin-hmi-kiosk.desktop` and the `start-kiosk.sh` line in `~/.config/lxsession/*/autostart`) and stops `unclutter`.
4. Adds `start-kiosk.sh` to `~/.config/labwc/autostart` between `# >>> ormin-hmi kiosk >>>` markers. The Raspberry Pi default autostart is copied first so the desktop keeps working.
5. Hides the mouse pointer with an invisible cursor theme set in `~/.config/labwc/environment`. This replaces `unclutter`, which does not work on Wayland.
6. Creates the settings file `~/.config/ormin-hmi/kiosk.env`.

Options:

```bash
bash deploy/kiosk/setup-kiosk.sh --keep-cursor   # keep the pointer visible (e.g. when a mouse is used)
bash deploy/kiosk/setup-kiosk.sh --uninstall     # remove the kiosk autostart and cursor theme
```

The autostart points to the script inside the repository, so a `git pull` updates the
kiosk launcher too. Re-run `setup-kiosk.sh` only if this section changes.

### 11.2 Chromium flags used

`start-kiosk.sh` launches Chromium with:

| Flag | Why |
| --- | --- |
| `--ozone-platform=wayland` | native Wayland window, real touch input (no XWayland mouse emulation) |
| `--touch-events=enabled` | always deliver touch events to the page |
| `--disable-pinch` | no accidental zoom with two fingers |
| `--overscroll-history-navigation=0`, `--pull-to-refresh=0` | a swipe cannot navigate back or reload the page |
| `--kiosk`, `--noerrdialogs`, `--disable-infobars`, `--disable-session-crashed-bubble`, `--no-first-run`, `--disable-features=Translate,TranslateUI` | full screen without popups or bubbles |
| `--password-store=basic` | no "Choose password for new keyring" dialog |
| `--user-data-dir=~/.local/state/ormin-hmi/chromium-profile` | dedicated profile, cache kept between reboots |

When Chromium was cut off by a power loss, the script clears the "did not shut down correctly"
state so no restore bubble appears.

### 11.3 Kiosk settings

`~/.config/ormin-hmi/kiosk.env` is read at every start:

```bash
HMI_URL=http://127.0.0.1
KIOSK_KEEP_SCREEN_ON=1        # stop swayidle so the screen never blanks
KIOSK_WAIT_SECONDS=120        # wait this long for the HMI before opening Chromium anyway
KIOSK_EXTRA_FLAGS=            # e.g. --force-device-scale-factor=1
```

### 11.4 Reboot and test kiosk mode

```bash
sudo reboot
```

After reboot, you should get:

- ✅ backend auto-started by `systemd`
- ✅ `apache2` running
- ✅ desktop auto-login (Wayland/labwc)
- ✅ Chromium full screen on the HMI page, no pointer, screen stays on

Check from SSH:

```bash
pgrep -a labwc                                   # the Wayland session is running
pgrep -af "chromium.*ozone-platform=wayland"     # Chromium runs natively on Wayland
tail -n 20 ~/.local/state/ormin-hmi/kiosk.log    # launcher log
```

Important:

- You do **not** run `npm start` after reboot; that is only for development.
- The kiosk opens `http://127.0.0.1`, the static build served by Apache.

### 11.5 Leave kiosk mode for maintenance

The launcher reopens Chromium when it closes. To get to the desktop:

```bash
touch ~/.local/state/ormin-hmi/kiosk.stop   # then press Alt+F4 (or: pkill chromium)
```

The kiosk starts again at the next login or reboot.

### 11.6 Touch screen checks

If touches still feel slow or land in the wrong place:

```bash
echo $XDG_SESSION_TYPE                           # in a desktop terminal: must print "wayland"
sudo libinput list-devices | grep -A3 -i touch   # the USB touch controller is detected
sudo libinput debug-events                       # touch the screen: TOUCH_DOWN/UP must appear at once
wlr-randr                                        # output names, e.g. HDMI-A-1
```

- Events arrive late or not at all in `libinput debug-events`: the cause is hardware, such as
  the USB cable, a powered hub or the power supply, or the touch controller itself.
- Touches land on the wrong screen (two monitors): map the touch device to the HMI output in
  `~/.config/labwc/rc.xml`, inside `<labwc_config>`, then log out and in (or reboot):

  ```xml
  <touch deviceName="NAME FROM libinput list-devices" mapToOutput="HDMI-A-1" />
  ```

## 🔄 12. Update workflow when new code is deployed

Whenever you pull new code:

```bash
cd /home/drums/Ormin_Project_V5
git pull
```

If backend dependencies changed:

```bash
cd /home/drums/Ormin_Project_V5/HMI
.venv/bin/python -m pip install -r backend/requirements.txt
```

If frontend code changed:

```bash
cd /home/drums/Ormin_Project_V5/HMI
npm ci
npm run build
```

Restart services:

```bash
sudo systemctl restart ormin-hmi-backend.service
sudo systemctl restart apache2
```

If kiosk is already open and you need a quick refresh, close Chromium (`Alt + F4` or
`pkill chromium`): the kiosk launcher reopens it after 3 seconds with the new build.

## ✅ 13. Post-deployment checklist

Recommended checks:

1. Backend service:

```bash
sudo systemctl status ormin-hmi-backend.service
```

2. Apache:

```bash
sudo systemctl status apache2
```

3. API:

```bash
curl http://127.0.0.1/api/overview
```

4. Frontend:

- open `http://127.0.0.1`
- verify the `Overview`, `Engine`, and `P&ID` pages

5. Modbus debug endpoint:

```bash
curl http://127.0.0.1/api/debug/modbus-snapshot
```

## 🧯 14. Troubleshooting

### 14.1 Frontend loads but no live data appears

Check:

```bash
curl http://127.0.0.1:8001/api/overview
curl http://127.0.0.1/api/overview
```

If `:8001` works directly but Apache does not, the problem is usually in `ProxyPass`.

If both fail, inspect backend logs:

```bash
journalctl -u ormin-hmi-backend.service -f
```

### 14.2 Apache returns 403 or 404

Check:

```bash
sudo apache2ctl configtest
sudo tail -f /var/log/apache2/ormin-hmi-error.log
```

Also verify that `DocumentRoot` points to:

```text
/home/drums/Ormin_Project_V5/HMI/build
```

### 14.3 Backend cannot connect to Modbus

Recheck:

- the PLC IP in `backend/config/settings.json` (or the Administration page)
- `curl http://127.0.0.1:8001/api/modbus-status` shows the last connection error
- port `502`
- `unit_id`
- network cable / switch / VLAN
- firewall rules if any

Quick network test:

```bash
ping -c 4 10.0.0.204
```

### 14.4 Chromium does not auto-open after boot

```bash
cat ~/.config/labwc/autostart                 # must contain the ormin-hmi kiosk block
tail -n 50 ~/.local/state/ormin-hmi/kiosk.log
pgrep -a labwc                                # empty = not a labwc session: re-run setup-kiosk.sh
```

Test the launcher manually from a desktop terminal:

```bash
/home/drums/Ormin_Project_V5/HMI/deploy/kiosk/start-kiosk.sh
```

### 14.5 The display still blanks after some time

- Run `sudo raspi-config nonint do_blanking 1` (or *Display Options -> Screen Blanking -> No*), then reboot.
- Check `KIOSK_KEEP_SCREEN_ON=1` in `~/.config/ormin-hmi/kiosk.env`.
- `pgrep -a swayidle` must print nothing while the kiosk runs.

### 14.6 Chromium shows `Choose password for new keyring` or a restore bubble

The launcher already passes `--password-store=basic` and clears the crash state. If a dialog
still appears, reset the kiosk browser profile once:

```bash
touch ~/.local/state/ormin-hmi/kiosk.stop; pkill chromium
mv ~/.local/state/ormin-hmi/chromium-profile ~/.local/state/ormin-hmi/chromium-profile.bak
sudo reboot
```

### 14.7 The touch screen feels slow or misses taps

Follow **11.6 Touch screen checks**. The HMI pages themselves respond in a few milliseconds,
so a slow touch is almost always caused by the session (XWayland), the touch mapping or the
USB hardware.

## 📌 15. Important file locations

- Backend code:
  `/home/drums/Ormin_Project_V5/HMI/backend/app.py`
- Backend config:
  `/home/drums/Ormin_Project_V5/HMI/backend/config/` (`settings.json`, `signals.json`, `pages.json`)
- Session secret (generated, keep private):
  `/home/drums/Ormin_Project_V5/HMI/backend/instance/session_secret`
- Frontend build output:
  `/home/drums/Ormin_Project_V5/HMI/build`
- Backend service:
  `/etc/systemd/system/ormin-hmi-backend.service`
- Apache site:
  `/etc/apache2/sites-available/ormin-hmi.conf`
- Kiosk scripts:
  `/home/drums/Ormin_Project_V5/HMI/deploy/kiosk/` (`setup-kiosk.sh`, `start-kiosk.sh`)
- Kiosk autostart (labwc):
  `/home/drums/.config/labwc/autostart`
- Kiosk settings and log:
  `/home/drums/.config/ormin-hmi/kiosk.env`, `/home/drums/.local/state/ormin-hmi/kiosk.log`

## ⚡ 16. Quick command summary

### Build the frontend

```bash
cd /home/drums/Ormin_Project_V5/HMI
npm run build
```

### Restart the backend

```bash
sudo systemctl restart ormin-hmi-backend.service
```

### Restart Apache

```bash
sudo systemctl restart apache2
```

### Watch backend logs

```bash
journalctl -u ormin-hmi-backend.service -f
```

### Test the API

```bash
curl http://127.0.0.1/api/overview
```

## 🌟 17. Future improvements

Once the system is stable, you may want to improve it further:

- add a watchdog or auto-recovery `systemd` setup
- add caching or rate limiting if polling becomes more frequent
- create an automated deployment script

For the current codebase, the approach in this document is simple, practical, and easy to debug on Raspberry Pi.
