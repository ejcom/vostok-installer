# If flashing failed

[🇷🇺 Русский](troubleshooting.md) | 🇬🇧 English

[← Contents](../README.en.md)

A flashing error on one board does not stop the installation: a menu offers to retry (from the step that failed), flash katapult and Klipper together over DFU, flash again via DFU (katapult) and Klipper through katapult, flash only Klipper directly over DFU, skip the board or abort. Without a terminal or with `-y` the board is skipped. Skipped boards are listed in the summary, and `printer.cfg` gets `ЗАПОЛНИТЕ` (fill in) instead of their serial/`canbus_uuid`.

If `flashtool.py` cannot write Klipper through katapult, choose "Flash Klipper directly over DFU" in the menu: the board is put in DFU, Klipper is written at the application offset and katapult is left untouched.

**Entering DFU.** On the Octopus Pro it is the BOOT0 jumper + RESET, but some boards differ: BOOT/BT0 + RESET/RST buttons (Manta M8P, Spider v3), a BT0-3.3V jumper (Spider v2.x), `sudo fly-flash -d c8 -u` or buttons (FLY-C8; DIP switches 1, 2 select the internal USB, 3, 4 the Type-C connector). The installer prints the hint for the selected board; a summary is in the [board table](hardware.en.md#mainboards). If the board does not show up in DFU (`lsusb` without `0483:df11`), check that the right board is selected (`--main <id>`, `--list-boards`).

**RESET after DFU.** After flashing katapult over DFU, a single RESET may start the old firmware instead of katapult. Press RESET **twice in a row, quickly** (katapult blinks its LED slowly). If katapult is already on the board (for example after a previous attempt), answer `s` at the DFU prompt.

**dfu-util stuck at "Downloading to address…".** Since 1.11 the wait is bounded (dfu-util — 120 seconds, `flashtool.py` — 300): after the timeout message the retry menu appears instead of an endless hang. The board stays in DFU after dfu-util is stopped — just repeat the step. If the hang repeats on the same board, move its USB cable to another port: observed on direct xHCI ports of Orange Pi boards (vendor kernel); through a USB hub on the EHCI controller of the same board flashing goes through without problems. DFU flashing now always runs `dfu-util` under `timeout` (the ALPS katapult — with the same command `make flash` used to run), so the sudo password is still asked once and the dfu-util process group is guaranteed to terminate. On versions before 1.11 the hang can only be interrupted with Ctrl+C (the whole stage); afterwards start Klipper: `sudo systemctl start klipper`.

**Toolhead boards "on the bench".** If a board is not visible over USB without 24 V, check whether it is powered from USB (jumper or power switch on the board). If the chip UID could not be read, the installer says so and `printer.cfg` keeps `ЗАПОЛНИТЕ`: after installing in the printer run `install_vostok.sh --check-can`. If `--check-can` does not find a board, check 24 V, CAN_H/CAN_L and the terminators (about 60 Ω between CAN_H and CAN_L with power off); the UUID found on the bus always wins over the computed one, and if it differs from `printer.cfg` the script asks whether to replace the value.

**Re-running.** The installer detects boards that already run the current Klipper version (`firmware/flashed.tsv` and `devices.tsv`) and offers to skip them, so flashed ALPS, head boards and Octopus are not flashed again. Explicitly: `--skip-board alps --skip-board heads`; to flash everything again: `--reflash`.

Manual retry: katapult stays in the board, Klipper stays stopped meanwhile.
1. `ls /dev/serial/by-id/` — the board may be `usb-katapult_…`. If not, double-press RESET quickly.
2. `python3 ~/katapult/scripts/flashtool.py -d /dev/serial/by-id/usb-katapult_… -f <installer directory>/firmware/<file>.bin`
3. CAN: `ip -s -d link show can0` (`state UP`, `bitrate 1000000`, no errors). The bus should measure about 60 Ω (two 120 Ω terminators); BUS-OFF is cured by restarting the interface: `sudo ip link set can0 down type can && sudo ip link set can0 up type can bitrate 1000000`.
4. `sudo systemctl start klipper`.

The scripts print these hints themselves on errors.

## Klipper does not start: “Unknown pin chip name”

If after installation Klipper reports an error like `Unknown pin chip name 'T0CB'`, the `printer.cfg` includes an electronics file built for a different scheme: it has pins prefixed `T0CB:`/`T1CB:` (CAN head boards), but the config has no `[mcu T0CB]`/`[mcu T1CB]` sections. Since 1.11 the installer checks this before writing and does not let you pick such a file without head boards (files for head-board schemes are marked “для схемы с платами голов” in the menu).

To fix a config written by an older version: run `./install_vostok.sh configure`, choose “Generate your own config” (or a file that matches your electronics) — the installer writes a valid config, the previous one is kept as `*.bak-<date>`. If you edit the config by hand: connect the `[include electronics_…].cfg` matching your scheme and make sure every pin prefix (`T0CB:`, `alps:`) has its own `[mcu …]` section.

## The menu does not start

`vostok_menu.sh` needs a real terminal and a dialog program:

- **«the menu needs a terminal»** — the command was run outside a terminal (from a service, cron, or ssh without a tty). Run it via ssh or at a console;
- **«TERM is empty or dumb»** — the `TERM` variable is not set: try `ssh -t` and check that a terminal emulator is installed;
- **«neither whiptail nor dialog is installed»** — `sudo apt install whiptail`;
- **garbled Russian text** — the terminal is not in UTF-8 (PuTTY: Configuration → Window → Translation → UTF-8; restart `screen` with `screen -U`); the menu itself switches to the `C.UTF-8` locale when the current one is not UTF-8;
- **framesless or wrongly sized dialogs** — a stale terminal size in `screen`/`tmux`: recreate the session (`screen -U`; `tmux` updates its size itself) and check that `LINES`/`COLUMNS` are not exported manually.
