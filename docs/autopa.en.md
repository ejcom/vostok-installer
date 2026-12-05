# AutoPA and ALPS readings

[🇷🇺 Русский](autopa.md) | 🇬🇧 English

[← Contents](../README.en.md)

Two optional add-ons for a printer with ALPS sensors — installed with the `--autopa` and
`--alps-display` flags during the installation, with the `./install_autopa.sh` and
`./install_alps_display.sh` commands on a finished printer, or through the “Themes & services”
menu items (they appear when `printer.cfg` has `[mcu alps]`; added the sensors later — restart
the menu, the tree is built once at startup).

## AutoPA

[AutoPA](https://github.com/G0BL1N/autopa) is a third-party community project (experimental
status, AGPL-3.0 licence): a Klipper extra that calibrates Pressure Advance from the load cell,
plus a web interface for it. Its code is not part of the installer: the script clones the
repository into `~/autopa` and runs its stock `install.sh` (stdin is disconnected, so it asks no
questions of its own).

Requirements: the Klipper from the guide (the fork), a sensor — an active `[load_cell]` or
`[load_cell_probe]` section (without one the installer warns but goes on; `numpy` is installed
into `klippy-env` by `install.sh` itself, `sudo` is needed for nginx). If nginx has no site with
`location /websocket` (normally the Fluidd site), the web interface will not be configured — the
installer warns; the AutoPA g-code commands work without it.

What `install_autopa.sh` does:

- clones `~/autopa` (a busy non-git directory without `--force` — refusal) and runs its
  `install.sh`: the `~/klipper/klippy/extras/autopa` symlink, `numpy` in `klippy-env`, a
  `location /autopa/` block in the nginx site (the `# >>> autopa >>>` marker block, a
  `.autopa-bak` copy, `nginx -t`, reload) and a `[update_manager autopa]` block in
  `moonraker.conf`;
- restarts Moonraker so the component shows up in the Fluidd Update Manager;
- adds the `[autopa]` section to `printer.cfg` (before the machine-written `#*#` block, a
  `.bak-<date>` copy, if the section is not there yet) and restarts Klipper waiting for `ready`;
- if it did not start, offers to remove the section and restart (default “yes”); if it started,
  checks that the `autopa` object answers.

Web interface: `http://<printer address>/autopa/`. Updates — the button in the Fluidd Update
Manager (the repository is registered by `[update_manager autopa]`) or by hand: `git -C ~/autopa
pull` and another run of `./install_autopa.sh` (it is idempotent: it repeats `install.sh`, checks
the section and restarts Klipper).

If Klipper is reinstalled over (for example via KIAUH), the `klippy/extras/autopa` symlink
disappears and Klipper with the `[autopa]` section does not start: run `./install_autopa.sh`
again — the symlink comes back, everything else stays in place.

**IDEX with two sensors.** AutoPA writes to the sensor that was tared last (`LOAD_CELL_TARE`/
`LOAD_CELL_CALIBRATE` events switch it). Before calibrating a specific toolhead run
`LOAD_CELL_TARE LOAD_CELL=alps_t0` (left) or `LOAD_CELL=alps_t1` (right), then the AutoPA
calibration. If there are two `[load_cell]` sections, the installer reminds you of this in the
summary.

Removal: `./install_autopa.sh --uninstall` removes the block from `moonraker.conf`, the block
from the nginx site (a `.bak-<date>` copy, `nginx -t`, reload), the symlink (only ours; a foreign
directory is left alone) and the `[autopa]` section from `printer.cfg`, then restarts Moonraker
and Klipper. The code (`~/autopa`) and `numpy` in `klippy-env` stay: `rm -rf ~/autopa` and
`~/klippy-env/bin/pip uninstall -y numpy` if you no longer need them.

## ALPS readings on displays

`./install_alps_display.sh` makes the ALPS sensor weight (in grams) visible in the frontends'
**sensors area** — next to the temperatures: the Fluidd thermal card and the KlipperScreen
temperature panel. Neither Fluidd nor KlipperScreen understands `[load_cell]`, so the weight is
served as a “temperature”: the installer writes an `alps_display.cfg` file (the
`templates/alps_display.cfg` template) with the `[static_pwm_clock …]`/`[load_cell alps_t0]`
and `alps_t1` sections (the number of sensors is taken from `printer.cfg`), the
`[temperature_sensor alps_t0]` wrappers with `sensor_type: load_cell_sensor` and the
`ALPS_TARE` macro, adds `[include alps_display.cfg]`, and symlinks the Klipper module
`load_cell_sensor.py` into `klippy/extras/` (the file lives in the installer's `extras/`
directory; the Klipper directory is `--klipper-dir`, `~/klipper` by default). The module reads
the source's `force_g` twice a second and serves it as the sensor value. Klipper is restarted
with a `ready` check and the same rollback question.

The frontends label the value with “°C” — this text is hard-coded in Fluidd and KlipperScreen
itself and cannot be changed: “Alps T0 25.3°C” means 25.3 grams, “-273.2°C” means no data (the
sensor is not calibrated or not tared — see “Calibration”). The temperature graph is shared:
the weight curve divides the axis with the temperatures (in KlipperScreen the axis is
0…max_temp), so do not set `min_temp`/`max_temp` on these sensors — they are ignored, and
“-273.2” squashes the graph until the sensors are calibrated. To hide a sensor: in Fluidd —
thermal card settings; in KlipperScreen — `hidden_sensors` in the `[printer <name>]` section of
`KlipperScreen.conf`.

If Klipper is reinstalled on top (for example via KIAUH), the
`klippy/extras/load_cell_sensor.py` symlink disappears and Klipper does not start with the
`sensor_type: load_cell_sensor` sections (“Unable to load module 'load_cell_sensor'”): run
`./install_alps_display.sh` again — the symlink comes back.

**Readings and the probe together.** On one sensor, `[load_cell]` and `[load_cell_probe]`
cannot work at the same time (SPI/DataReady pins cannot be shared), so the source is chosen
automatically: if the probe is enabled on the sensor's board, no own `[load_cell]` is written —
the weight is taken from the probe (`load_cell_probe: True`); otherwise a regular `[load_cell]`
is written. If `[load_cell]` sections are already defined manually in the config, the sensor
blocks are not duplicated — only the wrappers are installed (plus the enabler section and the
macro, if missing). For probe-sourced readings its section needs both `counts_per_gram` **and**
`reference_tare_counts`, otherwise “-273.2”. Pin conflicts with other config — a list and a
question.

A repeated run brings `alps_display.cfg` to the current template (the previous copy is saved
as `.bak-<date>`); if the file already matches — “файл уже актуален” (the file is up to date),
nothing is written. A `SAVE_CONFIG` block inside the file (if you moved it there by hand)
survives the rewrite. A foreign `alps_display.cfg` is not overwritten without `--force`. A
main-menu item “ALPS — обнулить датчики” (tare the sensors, `ALPS_TARE` with a confirmation) is
added to the user part of `KlipperScreen.conf` (before the machine `#~#` block); it is visible
only while the `ALPS_TARE` macro exists in the config (probe-only setups have no macro), and
KlipperScreen restarts itself.

### Calibration

The zeros are per-sensor, so `counts_per_gram`/`reference_tare_counts` are commented out in the
template — and for a reason: `SAVE_CONFIG` refuses to save a parameter that is already set in
an included file (the “conflicts with included value” error), so with an active
`counts_per_gram` in `alps_display.cfg` the `SAVE_CONFIG` calibration path does not work. Three
options:

- `./calibrate_alps.sh` — a known-weight calibration wizard ([docs/alps-calibration.md](alps-calibration.en.md)):
  it walks you through both heads and both methods (scales on the bed / a weight on the block)
  and saves via `SAVE_CONFIG` — the preferred path;
- manually: `LOAD_CELL_CALIBRATE LOAD_CELL=alps_t0` (and `alps_t1` for the right head) — calibration with
  a known weight: `TARE`, `CALIBRATE GRAMS=…`, `ACCEPT`, `SAVE_CONFIG` — Klipper writes
  `counts_per_gram` and `reference_tare_counts` into the `SAVE_CONFIG` block of `printer.cfg`
  (not this file!);
- `ALPS_TARE` — zero the sensors without weights: the tare lives until the next Klipper
  restart, but it does not enable the readings by itself — without calibration
  (`counts_per_gram` + `reference_tare_counts`) the frontends keep showing -273.2. Put the
  number from the `LOAD_CELL_TARE` answer into `printer.cfg` **after** `[include alps_display.cfg]` (an override — the last value wins; do not repeat the `sensor_type` line):

      [load_cell alps_t0]
      counts_per_gram: 138
      reference_tare_counts: <number>

With two sensors, the AutoPA sensor is the last one tared: before calibrating a specific head
run `LOAD_CELL_TARE LOAD_CELL=alps_t0` or `alps_t1` (the installer reminds about this in the
summary).

Uninstall: `./install_alps_display.sh --uninstall` comments out `[include alps_display.cfg]`,
deletes our file, removes the KlipperScreen menu item (only its own block), the file's section
records from the `SAVE_CONFIG` block of `printer.cfg` (without this Klipper does not start: a
record without its section keeps only the calibration parameters) and the
`klippy/extras/load_cell_sensor.py` symlink (only ours; a foreign file or symlink is left
alone), then restarts Klipper (and KlipperScreen if its config was changed). Other `SAVE_CONFIG`
records (for example `bed_mesh`) are not touched.

The “AutoPA” and “ALPS readings” items under “Themes & services” are visible only with
`[mcu alps]` in `printer.cfg`: if the items are missing while the sensors are connected — restart
the menu (the tree is built at startup).
