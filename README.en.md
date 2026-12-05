# VOSTOK Installer

[🇷🇺 Русский](README.md) | 🇬🇧 English

Scripts that set up a VOSTOK on a clean system following the [💾 Electronics firmware](https://k3d.tech/vostok/manual/electronics/firmware/) guide and then update Klipper and the board firmware with a single button in Fluidd.

> ⚠️ The installer flashes boards and asks you to move jumpers and cables by hand. Read the prompts at every step. Without `--dry-run` it changes the system: it installs packages, services and firmware.

## Quick start

You need a Debian-like system (Armbian, Raspberry Pi OS, BTT Pi, etc.), a regular user with `sudo`, internet access and the boards connected over USB.

```bash
git clone https://github.com/ejcom/vostok-installer.git
cd vostok-installer
```

```bash
./install_vostok.sh --dry-run   # show all steps without changing anything (optional)
```

```bash
./install_vostok.sh             # installation: answer the questions and follow the prompts
```

```bash
./vostok_menu.sh                # the same as a full-screen menu (whiptail, ru/en): [docs/menu.en.md](docs/menu.en.md)
```

The installer detects the boards, installs the software and KlipperScreen for the touchscreen, flashes the boards, builds the printer config, and installs the update button and the Fluidd and KlipperScreen themes (no screen — `--skip-klipperscreen`). Afterwards check `electronics_*.cfg` against your wiring and check the toolhead thermistors ([details](docs/install.en.md)). Keep the `vostok-installer` directory in place: the update button runs the scripts from it. The printer configuration (`printer.cfg`, `printer_base.cfg`, `electronics_*.cfg`) is downloaded from the author's repository [vostok_configuration](https://github.com/dmitry-sorkin/vostok_configuration) (branch `main`); your own directory — `VOSTOK_CFG_LOCAL=/path` ([details](docs/install.en.md)).

Optionally, install the standard K3D VOSTOK 9.5 configuration in one command, without questions (Octopus Pro v1.1 H723, 2× Fysetc H36 v1.3 over CAN, config from the author's repository); pick by the number of ALPS sensors:

```bash
./install_vostok.sh -y --main octopus-pro-h723 --heads v1.3 --alps 0 --config-source standard   # no ALPS, as in the stock config
```

```bash
./install_vostok.sh -y --main octopus-pro-h723 --heads v1.3 --alps 2 --config-source standard   # with two ALPS sensors
```

The two commands differ only in the ALPS sensors (`--alps 2` flashes both and adds the `[mcu alps]` and `[mcu alps_t1]` sections to `printer.cfg`; connect the left toolhead sensor first). `-y` answers every question of the installer, but the `sudo` password and Enter at the board steps (enter DFU, leave DFU and unplug USB) are still entered by hand. If your build differs from the stock one (other boards, drivers, chamber heater), run the installer with questions or add the options you need from [Installation](docs/install.en.md).

Optional (only with ALPS sensors): AutoPA — automatic Pressure Advance calibration, and the sensor weight readings in the Fluidd and KlipperScreen sensors card (the frontends hard-code the °C label) — the `--autopa` / `--alps-display` flags during the installation, the `./install_autopa.sh` / `./install_alps_display.sh` commands on a finished printer, or the “Themes & services” menu items ([details](docs/autopa.en.md)). Known-weight sensor calibration — `./calibrate_alps.sh` or the menu item ([docs/alps-calibration.en.md](docs/alps-calibration.en.md)).

Mainboards: Octopus Pro (H723 — verified; F446, F429), Manta M8P (v2.0 — verified), Fysetc Spider, FLY-C8, Octopus (non-Pro) and Max EZ, Kraken, LDO Leviathan, FLY Super8 / Super8 Pro, MKS Monster8 V2; select with `--main <id>`, list with `./install_vostok.sh --list-boards`. ⚠️ The other boards are **not yet verified on hardware**; the list of what is unverified: [docs/hardware.en.md](docs/hardware.en.md#mainboards).

## Contents

| Section | What it covers |
|---|---|
| [Boards and repository contents](docs/hardware.en.md) | supported boards, what is in the repository |
| [Board pinouts](pinouts/README.en.md) | pinout images per board, sources, how to add one |
| [Requirements and checks](docs/requirements.en.md) | what the script checks before installing |
| [Installation](docs/install.en.md) | launch, installer stages, `install_vostok.sh` options |
| [Full-screen menu](docs/menu.en.md) | `vostok_menu.sh`: install, flashing, themes and diagnostics as a menu (ru/en) |
| [Config setup](docs/configure.en.md) | `configure_vostok.sh` separately from the installation; full description: [CONFIGURATOR.en.md](CONFIGURATOR.en.md) |
| [Fluidd and KlipperScreen theme](docs/theme.en.md) | Fluidd and the touchscreen in the K3D VOSTOK style |
| [AutoPA and ALPS readings](docs/autopa.en.md) | optional with ALPS sensors: AutoPA — automatic Pressure Advance calibration, and the sensor weight in the Fluidd and KlipperScreen sensors card |
| [ALPS sensor calibration](docs/alps-calibration.en.md) | `calibrate_alps.sh`: `counts_per_gram`/`reference_tare_counts` against a known weight (scales on the bed or a weight on the block) |
| [Update button](docs/update-button.en.md) | updating Klipper and board firmware from Fluidd |
| [If flashing failed](docs/troubleshooting.en.md) | retry, DFU, CAN, manual flashing |
| [Firmware build settings](docs/build-configs.en.md) | `configs/`, `devices.tsv` |
| [What has been tested](docs/tested.en.md) | what was tested on hardware and what was not |
| [Removal](docs/uninstall.en.md) | how to remove the button and the theme |
| [Changelog](CHANGELOG.en.md) | what is new in each version |

## Authors

- **Installer** — Dmitry Kostenko ([ejcom/vostok-installer](https://github.com/ejcom/vostok-installer)).
- **The VOSTOK printer** is a project by Dmitry Sorkin: website [k3d.tech/vostok](https://k3d.tech/vostok/); the installation follows his [Electronics firmware](https://k3d.tech/vostok/manual/electronics/firmware/) guide, and the printer configuration comes from his repository [vostok_configuration](https://github.com/dmitry-sorkin/vostok_configuration).

## License

Code and documentation — [MIT](LICENSE). Exceptions:

- board pinout images (`pinouts/`) belong to the board manufacturers and are stored here with the source named; their repositories do not state a licence (see [`pinouts/SOURCES.tsv`](pinouts/SOURCES.tsv));
- the Tektur font (`klipperscreen-theme/fonts/`) — SIL Open Font License 1.1 (see the `OFL.txt` next to it);
- `configs/*.config` and `templates/*.cfg` are derived from the Klipper and vostok_configuration configs; the licences of the source repositories apply to them.
- AutoPA (installed by `install_autopa.sh`) is a third-party project, [G0BL1N/autopa](https://github.com/G0BL1N/autopa), licensed AGPL-3.0: its code is not part of the installer, the script only clones the repository into `~/autopa`. The `templates/alps_display.cfg` template is based on the VOSTOK configuration; the Klipper module `extras/load_cell_sensor.py` (installed as the `klippy/extras/load_cell_sensor.py` symlink) is part of the installer, MIT licensed.
