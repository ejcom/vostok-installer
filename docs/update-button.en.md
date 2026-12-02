# Update button

[🇷🇺 Русский](update-button.md) | 🇬🇧 English

[← Contents](../README.en.md)

In Fluidd: ⏻ (top right) → `mcu-update` → Start. The script updates the Klipper branch (`git fast-forward`, no KIAUH and no sudo password), builds the firmware, flashes all boards through katapult (USB and CAN; the Octopus bridge last) and checks that the firmware versions match the host. If there is nothing to update it says so. Log: `~/printer_data/logs/klipper_mcu_update.log`.

The klipper branch is a custom one: the reference for updates is its own upstream, not Klipper mainline. If the branch has local commits missing from upstream (after a rebase these are old versions of the same branch's commits), the button (headless) does not decide for you: the host update is skipped with a warning and the MCU flashing continues; in a terminal the script asks whether to accept the branch upstream (`git reset --hard @{u}`, local commits will be discarded).

From a terminal:

```bash
./update_klipper_mcu.sh --list                    # what was found, changes nothing
./update_klipper_mcu.sh                           # update host (KIAUH), build and flash
./update_klipper_mcu.sh --no-update --force-flash # re-flash with the current version
```

**Do not press Stop** on `mcu-update` while flashing. The button can be installed on its own, without the installer: `./install_fluidd_button.sh` (`--dry-run`, `--uninstall`). When the installer moves to another directory (for example, after the move to the separate repository), run it from the new directory: the `mcu-update.service` unit is rewritten with the new path, while `moonraker.asvc`, the drop-in and the macro stay as they were. The Klipper fork cannot be updated by the stock Update Manager button, which is why this one exists: after the host is updated the boards must be re-flashed, otherwise Klipper does not start (`MCU Protocol error`).
