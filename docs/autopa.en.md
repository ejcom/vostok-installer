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

`./install_alps_display.sh` writes an `alps_display.cfg` file (the installer template) into the
config directory and connects it in `printer.cfg` (`[include alps_display.cfg]`): the
`[static_pwm_clock …]`/`[load_cell alps_t0]` sections (and `alps_t1` for the second sensor — the
sensors are detected by `[mcu alps]`/`[mcu alps_t1]` in `printer.cfg`) and the macros. The
enabled readout sends `M117 ALPS T0: … g | T1: … g` once a second: the line is visible in the
Fluidd status card and on the KlipperScreen main screen while printing. The macros `ALPS_READ`
(one-shot read), `ALPS_TARE`, `ALPS_WATCH_START`, `ALPS_WATCH_STOP` and `ALPS_WATCH_TOGGLE` are
available in the KlipperScreen macro panel.

The command also adds an **«ALPS»** item to the KlipperScreen main menu (a block in the user part of
`KlipperScreen.conf`, before the machine `#~#` block; removed by `--uninstall`): a sub-menu with
"Show weight" (`ALPS_WATCH_START`), "Hide weight" (`ALPS_WATCH_STOP`) and "Zero the sensors"
(`ALPS_TARE`, with a confirmation). The item is only visible when the readings are configured —
its `enable` checks for `load_cell alps_t0` among the printer config sections. If
`KlipperScreen.conf` does not exist yet, the item is not added (the macros work without it);
KlipperScreen is restarted for the item to appear.

Until a sensor is calibrated, the line shows a dash «—» instead of the weight.

### Calibration

The zeros are individual per sensor, so the template ships without them. Two ways:

- `LOAD_CELL_CALIBRATE LOAD_CELL=alps_t0` (and `alps_t1` for the right one) — calibration with a
  known weight: Klipper writes `counts_per_gram` and `reference_tare_counts` into the
  `SAVE_CONFIG` block of `printer.cfg` itself — the preferred way;
- `ALPS_TARE` — zero without weights; the tare lives until Klipper restarts and does not enable
  the status-line readings by itself. The number from the `LOAD_CELL_TARE` reply can be entered
  into `reference_tare_counts` in `alps_display.cfg` by hand — then the readings appear.

The file is written by the command in one run; another run rewrites our file (the old one is kept
as `.bak-<date>`); a foreign file with the same name is not overwritten without `--force`. A value
entered into the file by hand is lost on a rewrite (take it from the `.bak-<date>` copy); a value
saved by `LOAD_CELL_CALIBRATE` lives in `SAVE_CONFIG` and is safe. If the readings are already
configured by hand (an active `[load_cell alps_t0]` in `printer.cfg`, the include not connected
yet), the command changes nothing and tells you how to move the block into `alps_display.cfg`.

The readings and the probe do not work together on one sensor (`[load_cell]` and
`[load_cell_probe]` share the SPI/DataReady pins, Klipper does not start with such a config):
with the probe enabled the command refuses with an explanation; if connecting the file would
conflict with other pins, the list is shown and a confirmation asked. Enabling the probe later —
Klipper falls at startup: remove one of the two.

Removal: `./install_alps_display.sh --uninstall` comments out `[include alps_display.cfg]`,
deletes our file and restarts Klipper.

---

The “AutoPA” and “ALPS readings” items under “Themes & services” are visible only with
`[mcu alps]` in `printer.cfg`: if the items are missing while the sensors are connected — restart
the menu (the tree is built at startup).
