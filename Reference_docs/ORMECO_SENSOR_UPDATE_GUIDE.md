# ORMECO Sensor Update Guide

Use this guide whenever either source file changes.

- `Ormeco Sensor Analog List.md`
- `Ormeco Sensor Digital List.md`

The guide brings the project's sensor mapping conventions together in one place. It identifies which files to update so you can apply changes quickly and avoid missing related mappings.

## 1. Source data

### Analog

- Markdown file — `Ormeco Sensor Analog List.md`
- Original Excel workbook — `C:\Users\DAIKAI VR\Desktop\Ormeco Sensor List_Rev05_Fined.xlsx`

The list covers all analog addresses from `D/G#1` through `D/G#4` and includes both `16 bit Int` and `32 bit Int` values.

### Digital

- Markdown file — `Ormeco Sensor Digital List.md`
- Original Excel workbook — `C:\Users\DAIKAI VR\Desktop\Ormeco Sensor Digital List.xlsx`

The list includes shared `D/G` signals and signals specific to `D/G#1`, `D/G#2`, `D/G#3`, and `D/G#4`. All digital values are `Boolean`.

## 2. Files to update when a sensor list changes

### Analog signals

- `HMI/backend/backend_config.json`
- `HMI/backend/data_collecting/modbus_csv_db_collector_config.json`

### 32-bit analog signals

- `HMI/backend/modbus_api.py`
- `HMI/backend/data_collecting/modbus_csv_db_collector.py`

### Flow mappings in the P&ID frontend

- `HMI/src/utils/PIDMonitor.js`
- `HMI/src/pages/PAndID.jsx`

### Digital signals and alarms

- `HMI/backend/backend_config.json`
- `HMI/backend/data_collecting/modbus_csv_db_collector_config.json`
- `HMI/src/utils/PIDMonitor.js`
- `HMI/src/pages/Alarms.jsx`

## 3. Current mapping conventions

### 3.1. Analog signals

Use `source_type = "holding_register"` and keep each analog address exactly as listed.

For `32 bit Int` values, use both of these settings.

- `data_type: "int32"`
- `register_count: 2`

This convention applies to `Running hours [Generator]` and the six flow meters on each engine.

- `D.O Transfer Flow`
- `D.O Engine Inlet Flow`
- `D.O Engine Return Flow`
- `H.O Transfer Flow`
- `H.O Engine Inlet Flow`
- `H.O Engine Return Flow`

### 3.2. Digital signals

Use `source_type = "discrete_input"`. The updated digital list uses raw addresses such as `1`, `401`, `801`, `1201`, `1601`, `1614`, and `1646`. It no longer contains addresses in the `40xxx` range.

The backend calculates the configured address using this formula.

`discrete_input_address = 10000 + raw_digital_address`

| Raw address | Backend address |
| --- | --- |
| `1` | `10001` |
| `401` | `10401` |
| `1607` | `11607` |
| `1766` | `11766` |

#### Modbus master addressing

The sensor list numbers inputs starting at `1`. When the Modbus master reads a `discrete input`, the start address in the request frame uses a zero-based offset beginning at `0x0000`.

| Where the first input appears | Value |
| --- | --- |
| Sensor list | `1` |
| Backend configuration | `10001` |
| pymodbus request offset | `0` |
| Modbus frame start address | `0x0000` |

Consider the entry `D/G#1 | Over Speed | Digital | 1 | Boolean |`.

- Do not start the request at `0x0001`.
- Start at `0x0000` to read the first input.
- Keep `10001` in the backend so the input is easy to identify in the `1xxxx` discrete input range.

If the PLC or Modbus implementation later confirms a different convention, update these files.

- `HMI/backend/backend_config.json`
- `HMI/backend/data_collecting/modbus_csv_db_collector_config.json`
- `HMI/src/utils/PIDMonitor.js`

## 4. Changes made in version 2

### Main backend configuration

`HMI/backend/backend_config.json`

- Set `version = 2`.
- Updated all analog addresses to match the revised list.
- Configured `int32` values for running hours and flow meters.
- Updated `pages.pid.flows` to use the new addresses.
- Updated `pages.pid.digitals` to match the revised digital list.
- Updated `pages.alarm` so the frontend can read alarm bit states for all four engines.

### Backend collector configuration

`HMI/backend/data_collecting/modbus_csv_db_collector_config.json`

- Updated analog addresses.
- Added `int32` support for running hours and flow meters.
- Updated digital P&ID mappings.

### Backend logic for 32-bit reads

- `HMI/backend/modbus_api.py`
- `HMI/backend/data_collecting/modbus_csv_db_collector.py`

Both files now support `register_count` and `data_type`. They combine two 16-bit registers into one `int32` or `uint32` value.

## 5. Key analog mappings

### Running hours

- Engine 1: `40063-40064`
- Engine 2: `40163-40164`
- Engine 3: `40263-40264`
- Engine 4: `40363-40364`

### Flow meters

- Engine 1:
  - `40051-40052`
  - `40053-40054`
  - `40055-40056`
  - `40057-40058`
  - `40059-40060`
  - `40061-40062`
- Engine 2:
  - `40151-40152`
  - `40153-40154`
  - `40155-40156`
  - `40157-40158`
  - `40159-40160`
  - `40161-40162`
- Engine 3:
  - `40251-40252`
  - `40253-40254`
  - `40255-40256`
  - `40257-40258`
  - `40259-40260`
  - `40261-40262`
- Engine 4:
  - `40351-40352`
  - `40353-40354`
  - `40355-40356`
  - `40357-40358`
  - `40359-40360`
  - `40361-40362`

## 6. Key digital mappings

### Digital signals on the P&ID

The P&ID frontend still uses existing SVG element IDs rather than reading the new digital signal names directly from the SVG. Examples of existing `id` values include the following.

- `pump 1`
- `pump 2`
- `LC_D.O.service.tank`
- `TSH_H.O.settling.tank`

Keep each `label` in `pages.pid.digitals` identical to the corresponding SVG `id`. Update `key` and `address` to match the revised digital list.

Changing a `label` in `pid.digitals` without updating the SVG breaks the link between the signal and its display element.

### Alarm page

The frontend reads alarm bits from `pages.alarm.engines[].bits[]`. Each alarm bit should have four fields.

- `key`
- `label`
- `source_type`
- `address`

Use the exact alarm name from the digital list as the `label` so operators can cross-check it easily.

## 7. Why the alarm page needs a fallback

`HMI/src/pages/Alarms.jsx` provides fallback labels for `Engine 1`, `Engine 2`, `Engine 3`, and `Engine 4`, along with all default alarm names.

If the backend fails, the frontend must still display the engine selection buttons, all alarm names, and the default status `NORMAL`. This keeps the screen from going blank when the Modbus connection drops. During a connection loss, this status is a fallback display value.

## 8. Current assumptions

### Assumption 1. Add 10000 to each raw digital address

The project applies this convention to the remaining digital addresses in the updated list. Examples include `1 -> 10001`, `401 -> 10401`, and `1601 -> 11601`.

If the PLC is confirmed to use a different addressing scheme, revise all digital mappings.

### Assumption 2. Some addresses in the digital worksheet are duplicates

Recheck the affected rows when a new digital list becomes available. In the previous worksheet, the entries for `T/C L.O filter differential press switch` on DG#1 through DG#3 duplicated addresses `12/412/812`, respectively.

The project currently uses the following consistent pattern.

- DG#1 → `30`
- DG#2 → `430`
- DG#3 → `830`
- DG#4 → `1230`

If the new source file confirms different addresses, update `backend_config.json`.

### Assumption 3. Some P&ID names differ from the digital list

Examples include `pump 1..14` and some `LC/LL/LH/TS/TSH` identifiers. These names come from the existing SVG. Keep them unchanged unless you also update the SVG.

## 9. Checklist for the next update

A short request is enough to start an update.

> Update the mappings using the new sensor list and `ORMECO_SENSOR_UPDATE_GUIDE.md`.

Specify which of the following changes apply.

1. Which analog addresses have changed?
2. Have any `32 bit Int` points been added or removed?
3. Have any digital addresses or alarm names changed?
4. Does the P&ID SVG mapping need to change, or is the update limited to the backend and frontend configuration?

### Update steps

1. Update `HMI/backend/backend_config.json`.
2. Update `HMI/backend/data_collecting/modbus_csv_db_collector_config.json`.
3. For 32-bit values, check `modbus_api.py` and `modbus_csv_db_collector.py`.
4. If flow mappings change, update `HMI/src/utils/PIDMonitor.js`.
5. If digital signals or alarms change, update `HMI/src/utils/PIDMonitor.js` and `HMI/src/pages/Alarms.jsx`.
6. Parse the edited JSON files to verify their syntax.
7. If needed, build the frontend to verify the changes.

## 10. Sample update requests

### Update analog and digital mappings

> Follow `ORMECO_SENSOR_UPDATE_GUIDE.md` and update the analog and digital mappings using the supplied file. Keep the current `int32` and `discrete_input` conventions.

### Update digital alarms only

> Follow `ORMECO_SENSOR_UPDATE_GUIDE.md` and update only the digital alarms. Leave the P&ID SVG labels unchanged.

### Update the P&ID mapping as well

> Follow `ORMECO_SENSOR_UPDATE_GUIDE.md` and update the P&ID mapping too if the names in the SVG have changed.

## 11. Maintaining this guide

Update `ORMECO_SENSOR_UPDATE_GUIDE.md` whenever any of these changes occur.

- The project adopts a new mapping convention.
- A new page uses sensor data.
- The logic for reading `int32` values changes.
- The digital address mapping convention changes.
