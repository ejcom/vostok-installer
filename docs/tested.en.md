# What has been tested

[🇷🇺 Русский](tested.md) | 🇬🇧 English

[← Contents](../README.en.md)

Tested on a real printer (Orange Pi, Debian 11, Octopus Pro H723 and two ALPS, no toolhead boards): a clean software installation through the KIAUH CLI (Klipper fork, Moonraker, Fluidd, katapult), board detection, chip detection in DFU by Option Bytes (STM32F0 and STM32H7), build and flashing of the USB variants (Octopus Pro H723 over USB, ALPS on STM32F072) through katapult, flashing Klipper to the Octopus Pro H723 over DFU without katapult, the Fluidd button, building all configs, writing `printer.cfg`, generating the electronics config for the H723 without toolhead boards, enabling the chamber heater module and the pin-conflict check.

Flashing the ALPS with "katapult and Klipper in one DFU session" (1.11) was verified on hardware on 2026-12-02 (both sensors, plus the Octopus Pro H723 the same way; a dfu-util hang on the second board during the first attempt was stopped by the 120-second timeout and resumed through the retry menu).

Installing KlipperScreen with the installer (1.13) was verified on hardware on 2026-12-02 on a finished printer: as a separate stage with the software stage off (`--skip-software`) the repository was cloned and the stock install script ran without questions (X11, a standalone service; NetworkManager untouched, no reboot), the service was created and started; then both themes — Fluidd and KlipperScreen — were installed, the installer restarted KlipperScreen and it came up with the theme. Conditions of the run: Debian 11 (polkit 0.105), X11 packages and NetworkManager already present. Not verified: a clean system where the script installs the X11 packages itself; a system without NetworkManager (the script only warns that there will be no network panel); Wayland; running from a local keyboard and monitor. The state was checked from the logs; the screen was not judged by eye. The KlipperScreen settings installed together with the theme (Russian language, `small` font, blanking off) were verified on hardware the same day by running the installer again: the installer restarted KlipperScreen and, by its log, it came up with these settings. English through the menu has not been verified on hardware — only in a sandbox.

Users have verified on hardware the **Manta M8P v2.0** (with CB1 and CB2), **Fysetc H36 v1.3 and v2** and **BTT EBB36** (same firmware as the EBB42, the `ebb42` registry entry): the USB→CAN bridge on the M8P v2.0, flashing toolhead boards "on the bench" (katapult and Klipper in one DFU session) and over CAN, computing `canbus_uuid` from the chip UID, and `install_vostok.sh --check-can` on a live bus.

Tested only in `--dry-run` and on copies of the config directory: generating the electronics config for the other combinations of toolhead boards and drivers (parsing the result as a Klipper config) and adding `[mcu]` sections.

## Not tested on hardware

The ALPS-sensor components (1.15): AutoPA (`install_autopa.sh`, the `--autopa` stage) and the on-screen weight readings (`install_alps_display.sh`, the `--alps-display` stage) — both commands and their stages during a full installation, as well as the “AutoPA” and “ALPS readings” menu items — have been checked only by unit tests, golden references and `--dry-run`; they have not been run on hardware. After a live run, the line about it with the date and conditions will move up to the section above.

Registry boards: Octopus Pro F446 and F429, Manta M8P v1.0 / v1.1, Spider v3.0 H723 / F446, Spider v2.x, FLY-C8, and those added in 1.7: the non-Pro Octopus F446 / F429, Octopus Max EZ, Kraken, LDO Leviathan v1.2, FLY Super8 / Super8 Pro H723, MKS Monster8 V2 and the toolhead boards BTT EBB36/42 v1.0, BTT EBB Gen2, FLY SHT36 v2 / SHT42 (these heads cannot be selected with `--heads` yet, they have no electronics template). For them only the build of the Klipper and katapult configs (`tools/gen_configs.py --check --build`) and `--dry-run` were checked; the parameters come from the manufacturers' documentation. Specifically not verified:

- entering DFU (BOOT/BT0 buttons, the Spider v2.x jumper, `fly-flash` and the FLY-C8 DIP switches) and the whole katapult and Klipper flashing;
- Option Bytes family detection for F4; boards that share a chip (H723: Octopus, Manta v2.0, Spider v3.0) cannot be told apart over DFU, only your choice distinguishes them;
- the bridge CAN pins: Manta M8P v1.1 PD12/PD13, FLY-C8 PB8/PB9; for the Spider v3.0 F446 PD0/PD1 the documentation does not confirm them;
- katapult application offsets and double reset; writing katapult over DFU with `mass-erase` wipes the whole flash, including the manufacturer's bootloader (it can only be restored from its `.bin` through the STM32 ROM bootloader; DFU is always available);
- 1.7 boards: the Super8 Pro chip and crystal (H743 and 8 MHz on the schematic, H723 and 25 MHz in the documentation), the 32KiB bootloader offset of the Monster8 V2 (from a community report), the Kraken having no bridge, the Leviathan driver count, the SHT36 v2 chip variant (F072, APM32F072 or GD32F103), and the DFU procedure and USB-CAN bridge of the Octopus F446/F429 and Max EZ;
- the configurator's pin presets for the Manta M8P and Octopus Pro F446/F429, and the Octopus Pro connector table pins for heads without toolhead boards on the H723 (taken from the F446 configs): the config is generated from them, but the pins have not been checked against real wiring.

If something does not match your board or you found a bug, open an issue with the log (`~/printer_data/logs/vostok_install.log`) or ask in the Telegram channel [K_3_D](http://t.me/K_3_D), mentioning Dmitry Kostenko.

Board table: [hardware.en.md](hardware.en.md#mainboards).
