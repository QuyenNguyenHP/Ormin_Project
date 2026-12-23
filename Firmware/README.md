# DRUMS HMI Dashboard

Operator dashboard for the ORMIN power plant: a React + Vite frontend and a
Flask backend that reads the PLC over Modbus TCP and serves SQLite history.

```text
Browser ──/api/*──▶ Flask backend ──▶ LivePoller ──Modbus TCP──▶ PLC
                         │                (one reader for all screens)
                         └──────▶ SQLite history ◀── data collector (CSV + DB)
```

## Quick start (development)

```bash
npm ci                                        # frontend dependencies
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt   # Linux: .venv/bin/python
```

Run the backend. `HMI_SIMULATE=1` uses a simulated PLC, so it works without hardware:

```bash
HMI_SIMULATE=1 .venv/Scripts/python backend/app.py      # http://127.0.0.1:8001
```

Run the frontend (it proxies `/api` to port 8001):

```bash
npm start                                     # http://localhost:5173
```

Checks before committing:

```bash
npm run check                                 # lint + frontend tests + build
cd backend && ../.venv/Scripts/python -m unittest discover -p "test_*.py"
```

Deployment on the Raspberry Pi: [docs/DEPLOY_RASPBERRY_PI.md](docs/DEPLOY_RASPBERRY_PI.md).

## Cooling the Waveshare IPCBOX-CM5-A

The aluminum enclosure is part of the CM5 cooling path. With the box shut down and
disconnected from power, check that the supplied pink thermal pads are in the
positions shown in step 4 and make contact with the metal base when the carrier is
seated in step 5. [Waveshare assembly guide](https://docs.waveshare.com/IPCBOX-CM5-A/Assembly-Guide)

### Check whether an internal fan fits

The assembly guide shows how to fit the thermal pads and assemble the enclosure.
It gives no internal fan mounting location, bracket, or supported fan size.
Waveshare separately lists a **5 V, 4-pin JST-SH PWM** fan header and documents
its speed control. A compatible connector establishes electrical compatibility
only after the pinout and fan requirements have been checked. [Waveshare assembly guide](https://docs.waveshare.com/IPCBOX-CM5-A/Assembly-Guide) · [Hardware specifications](https://www.waveshare.com/product/raspberry-pi/boards-kits/cm5/ipcbox-cm5-a.htm) · [Fan control guide](https://docs.waveshare.com/IPCBOX-CM5-A-Tutorials-FAN)

Before buying an internal fan, shut down and disconnect power, then confirm the
available space with the lid fitted and find a secure mounting point or suitable
bracket. Check clearance from the PCB, cables, and blades. Use the external
option below if you cannot confirm the fit. If a suitable mount and fan are
available, connect the fan before powering up so the board can detect it.

### Install a fan outside the box

1. Keep the enclosure assembled. Secure a guarded fan to a nearby bracket or
   panel so it blows across the enclosure fins or vent openings. Leave room
   for air to exit and keep the fan and cable clear of the connectors.
2. Power the fan from a supply rated for that fan, for example a separate
   5 V USB supply for a 5 V USB fan. The external fan can run independently
   of the CM5 fan header.

After installing either fan, run the HMI with the lid closed and compare CPU
temperature under the same workload for 15–20 minutes. For an internal fan,
also read `fan1_input` when the sensor is available. A fan in automatic mode
may stop while the CPU is cool. [Raspberry Pi monitoring commands](https://www.raspberrypi.com/documentation/computers/os.html#vcgencmd) · [Waveshare fan speed check](https://docs.waveshare.com/IPCBOX-CM5-A-Tutorials-FAN#view-current-speed)

```bash
vcgencmd measure_temp
vcgencmd get_throttled
for sensor in /sys/class/hwmon/hwmon*/fan1_input; do
  if [ -r "$sensor" ]; then cat "$sensor"; fi
done
```

## Project layout

```text
HMI/
  backend/
    app.py               entry point (Waitress server, blueprints, session secret)
    config/              ALL runtime configuration
      settings.json        Modbus connection, databases, history screens, collector, admin login
      signals.json         every Modbus signal: address, type, scale, history options
      pages.json           what each live screen shows (references signals by id)
    config_store.py      load/save the config (cached, atomic writes)
    modbus_core.py       Modbus reads + decoding, LivePoller, simulated PLC
    modbus_api.py        live screens: GET /api/<page>, /api/modbus-status, /api/health
    database_api.py      history screens: consumption, trends, daily fuel
    admin_api.py         login, Modbus settings, signal address editor
    collector_admin_api.py  start/stop the data collector and fuel calculation
    sqlite_admin_api.py  database browser, export, backup
    signal_config.py     resolves {"signal": id} references in pages
    manage.py            set-password, check-config, sync-signals, migrate-history
    signal_sync.py       CSV -> signals.json sync and history channel renames
    data_collector/      collector script + daily fuel calculation
    test_*.py            backend tests (unittest)
  src/
    routes.jsx           the list of screens (router + sidebar + titles)
    components/          PageLayout, TrendPage, charts, admin panels, ...
    pages/               one file per screen
    hooks/               usePolling, useModbusStatus, usePolledPagePayload
    services/api.js      every backend call
    utils/               pure helpers (with *.test.js)
  public/                images and SVGs used by the screens
  deploy/kiosk/          Raspberry Pi 5 kiosk (Wayland): setup-kiosk.sh, start-kiosk.sh
  docs/                  deployment, data collector, client presentation
```

## How the pieces fit

### Live screens (Overview, Engine, Engine Status, Device Status, P&ID)

1. `pages.json` describes each screen; values are `{"signal": "<id>", ...display fields}`.
2. `signals.json` holds the Modbus definition of each id **once**
   (`source_type`, `address`, `scale`, `data_type`, `register_count`).
3. `LivePoller` (in `modbus_core.py`) reads every signal used by any page once per
   `modbus.poll_interval_ms`, grouping contiguous addresses into few requests.
4. `GET /api/<page>` returns that page's tree with live `value` (and `state` when
   warning/alarm thresholds are set). The frontend polls it with `usePolledPagePayload`.

Opening more browsers does **not** add load on the PLC, and a failed address range only
affects the pages that use it.

### Encrypted history delivery

Stop collection in Admin → Data Collector. Enable delivery, check the SCP server, directory and port, save settings and start collection.
Delivery defaults to off. The suggested values come from the reference scripts.
Use a verified recipient fingerprint where possible. The backend service account
needs GnuPG, the recipient public key, a default signing key usable without a prompt,
OpenSSH scp, verified known_hosts entries and SSH key access to the remote directory.
Keep private keys in the service account keyring.

Only new snapshots enter `.delivery/inbox` under the queue directory (defaults to the CSV directory).
Admin accepts independent whole-number intervals for Modbus collection
(1–86400 seconds, default 30) and CSV compression (1–1440 minutes, default 3).
Pending transfers retry every 60 seconds while running.
The receiver should accept repeated filenames if interrupted before local acknowledgement.
New CSV names follow `modbus_data_YYYYMMDD_HHMMSS.csv` in UTC. Each batch uses
the newest CSV stem for its `.zip` and `.asc` files. Admin displays the CSV, queue
and archive directories, GPG recipient and filename prefix as read-only.
After the SCP server receives the signed, armored `.asc` file, the
sender saves the exact encrypted file to the ASC archive directory
(default `~/archive` for the service user). A failed archive write retries locally.
The queue directory accepts absolute paths or paths relative to CSV storage.
The ASC archive requires an absolute path on a filesystem supporting hard links.
The queue’s
`.delivery/archive` retains unencrypted ZIPs locally. Restrict access and manage
disk space separately from SQLite retention. The backend launches `data_collector/delivery.py` as
a separate process whenever encrypted delivery is enabled. Use File delivery log
to pause or start it independently. A pause lasts until resumed or the next
backend startup. The collector queues CSVs while delivery is paused. During a
Modbus outage it reconnects every 60 seconds and the sender drains the queue.
The collector's `--once` option writes one snapshot for the sender to pick up.

### Automatic daily fuel calculation

The backend recalculates all available UTC days on first start and every eight hours
after a successful automatic run, even with collection paused. The last success
is recorded beside the SQLite database so an overdue run starts on restart.
Admin shows the next run in local time. Manual runs share the same process slot
and leave the automatic schedule in place.

### History screens (Pressure/Exhaust trend, Fuel consumption)

The collector (`data_collector/modbus_csv_db_collector.py`) stores every signal in a
long table `Engine, Address, Channel Description, Timestamp, Value, Unit` (default file
`backend/database/database`, 90-day retention). `database_api.py` reads it; each screen
is configured by one section of `settings.json`:

| Screen | Endpoint | Config section |
| --- | --- | --- |
| Fuel consumption | `/api/do-consumption`, `/api/ho-consumption` | `fo_consumption`, `ho_consumption` |
| Daily fuel | `/api/fuel-consumption/daily` | table written by `daily_fuel_consumption.py` |
| Pressure trend | `/api/pressure_trend` | `pressure_trend_history` |
| Exhaust temp trend | `/api/exh_temp_trend` | `exh_temp_trend_history` |

Query parameters: `windowMinutes`, or `startTime` + `endTime`; trends also take
`engine` and repeated `channelDescription`. See [docs/DATA_COLLECTOR.md](docs/DATA_COLLECTOR.md).

### Administration (`/admin`)

Modbus settings, the signal address editor, data collector control and the SQLite
browser. Changes are written to `backend/config/` and apply on the next poll; no
restart is needed. The admin password is stored as a hash:

```bash
cd backend && ../.venv/Scripts/python manage.py set-password
```

## Common tasks

### Change a signal address

Use **Admin → Signal addresses**, or edit `backend/config/signals.json`. Every page that
references the signal picks it up on the next poll. Then validate:

```bash
cd backend && ../.venv/Scripts/python manage.py check-config
```

### Sync signals with the PLC data-mapping CSV

The PLC mapping CSV [`Ormin_data_mappingv2.csv`](Ormin_data_mappingv2.csv) (`data_type,address,label,...`) is the reference list of points.
`sync-signals` gives every signal its CSV label in one style (sentence case, `LO`, `DO`,
`HO`, `T/C`... kept in capitals; the `D/G#n` prefix dropped for engine signals), adds
labelled CSV rows that no signal reads yet, and uses the label as the history channel.
Known CSV mistakes are corrected in `CSV_CORRECTIONS` in `backend/signal_sync.py`.

```bash
cd backend
../.venv/Scripts/python manage.py sync-signals --csv ../Ormin_data_mappingv2.csv --dry-run
../.venv/Scripts/python manage.py sync-signals --csv ../Ormin_data_mappingv2.csv
```

Renamed history channels are recorded in `backend/config/history_renames.json`. On a
machine that already has history (the Pi), stop the collector and rename the stored rows
once so trends and consumption keep their past data (this also fills `Address` on
rows recorded before that column existed):

```bash
cd backend && ../.venv/Scripts/python manage.py migrate-history --dry-run
cd backend && ../.venv/Scripts/python manage.py migrate-history
```

### Add a value to a live screen

1. Add the signal to `signals.json` with a stable id, e.g. `"engine_1.new_temp"`.
2. Reference it from the page in `pages.json`:
   `{"signal": "engine_1.new_temp", "key": "newTemp", "unit": "°C"}`. The signal label
   is shown; add `"label"` only to show different text (P&ID labels are SVG element ids).
3. Read `payload.sections...` in the page component. The collector stores the
   signal in history automatically (set `"history": {"enabled": false}` to skip it).

### Add a line to a trend chart

Add an entry to `SERIES` in `src/pages/PressureTrend.jsx` or `ExhTempTrend.jsx`.
`channelDescription` must match the history database.

### Add a new screen

1. Create `src/pages/MyPage.jsx` and wrap it in `<PageLayout>`.
2. Add one entry to `src/routes.jsx` (path, label, icon, title). The route, sidebar
   item and tab title appear automatically.
3. For live data, add a `"my_page"` section to `pages.json` and call
   `usePolledPagePayload("my_page")`.

## Backend environment variables

| Variable | Purpose |
| --- | --- |
| `HMI_SIMULATE=1` | simulated PLC for development and demos |
| `HMI_DEBUG=1` | Flask development server instead of Waitress |
| `HMI_HOST`, `HMI_PORT` | listen address (default `0.0.0.0:8001`) |
| `HMI_SESSION_SECRET` | session key (default: generated once in `backend/instance/`) |
| `HMI_CORS_ORIGINS` | comma-separated origins allowed to call the API cross-site |
| `HMI_CONFIG` | alternative config directory (or a legacy single JSON file) |

## API summary

| Endpoint | Description |
| --- | --- |
| `GET /api/<page>` | live page payload (`overview`, `engine`, `alarm`, `device_status`, `pid`) |
| `GET /api/modbus-status` | PLC connectivity from the last poll |
| `GET /api/health` | backend and poller health |
| `GET /api/debug/modbus-snapshot` | raw register/bit values (admin only) |
| `GET /api/do-consumption`, `/api/ho-consumption`, `/api/fo-consumption` | consumption history |
| `GET /api/pressure_trend`, `/api/exh_temp_trend` | trend history |
| `GET /api/fuel-consumption/daily` | daily litres per engine |
| `/api/admin/*` | login, settings, addresses, collector, SQLite (admin only) |

## Troubleshooting

- **Header shows FAILED / pages show an error**: `curl http://127.0.0.1:8001/api/modbus-status`
  shows the last PLC error. Check the IP/port/unit id in Admin or `settings.json`.
- **"Live data is stale"**: the poller stopped updating; check the backend log
  (`journalctl -u ormin-hmi-backend -f` on the Pi).
- **Trend/consumption pages empty**: the database file must exist and contain the selected
  engine/channel/time range. Check the collector status in **Admin → Data collection**.
- **Device status colours do not change**: the `svg_id` in `pages.json` must match the
  `id` of the element in the indicator SVG.
