# Firmware build settings

[🇷🇺 Русский](build-configs.md) | 🇬🇧 English

[← Contents](../README.en.md)

They live in `configs/` (Klipper) and `configs/katapult/` (katapult). Regenerate with `tools/gen_configs.py --force` (built from the `boards/*.board` board registry). Values come from the guide; for the Octopus Pro F446 (not covered by the guide: 12 MHz, 32KiB bootloader, USB PA11/PA12) and the EBB42 (STM32G0B1, 8 MHz, CAN PB0/PB1) they come from documentation and board schematics. If your board has a different crystal or bootloader offset, edit the config: `make menuconfig KCONFIG_CONFIG=…` in the Klipper directory. The installer writes the "serial number / UUID → build config" map to `devices.tsv` (the button reads it).

File names come from the board's `CFG` field: Klipper USB is `configs/<CFG>.config`, the USB→CAN bridge is `configs/<CFG>-canbridge.config`, a CAN toolhead is `configs/<CFG>-can.config`, katapult is `configs/katapult/<CFG>.config` (for toolheads `<CFG>-can.config`). The earlier boards keep the old names where `CFG` is the chip (`stm32h723xx`, `stm32f446xx`, `stm32g0b1xx`, `stm32g431xx`, `stm32g0b1xx-ebb42`, `stm32f072xb`) so that already written `devices.tsv` files keep working; for the new boards `CFG` equals the id (`configs/fly-c8.config`, `configs/katapult/spider-v3-h723.config`, etc.). `devices.tsv` stores the build config name; `update_klipper_mcu.sh` looks for a USB MCU's config in `devices.tsv` first (by serial number), then `configs/<serial>.config`, then `configs/<chip>.config`.

## How to add your own board

The registry accepts contributions: a `boards/<id>.board` file with your board is submitted as a
pull request, and after the merge everyone gets it — a `git pull` of the installer directory is
enough. The board appears in `--list-boards`, in the board pickers of the console commands and of
the menu wizard, and in «Board pinouts».

1. Fork the repository, create an `add-<board>` branch and add `boards/<id>.board` (easiest is to
   copy a similar board). Format: `KEY="value"` lines without code, `#` comments. Fields:

   | Field | Value |
   |---|---|
   | `LABEL` | display name |
   | `ROLE` | `main`, `head` or `alps` |
   | `CHIP` | Klipper chip name, e.g. `stm32h723xx` |
   | `FAMILY` | `f0`, `f4`, `h7` or `g` |
   | `MACH` | chip name in Kconfig, e.g. `STM32H723` |
   | `CLOCK` | crystal: `8M`, `12M` or `25M` |
   | `APP_OFFSET` | where Klipper starts after the bootloader: `2000`, `8000` or `20000` |
   | `USB` | `PA11_PA12` or empty |
   | `CAN` | CAN pins (e.g. `PD0_PD1`) or empty if there is no bridge/CAN |
   | `CAN_KIND` | `cmenu` (bridge on a mainboard), `mmenu` or `direct` (toolheads); required if `CAN` is set |
   | `INITIAL_PINS`, `BRIDGE_INITIAL_PINS`, `KATAPULT_INITIAL_PINS` | pins to keep off at start (Klipper USB, bridge, katapult) |
   | `KATAPULT_LED`, `KATAPULT_DOUBLE_RESET` | katapult LED; `y` means start by double RESET |
   | `CFG` | base of the file names (equals the id for new boards) |
   | `ALIASES` | space-separated aliases for `--main` |
   | `DFU_HINT`, `DFU_HOW` | DFU entry hint text; `jumper` or `button` |
   | `ELEC_PATTERN` | part of an `electronics_*.cfg` name that ties a file to the board (empty means no stock config) |
   | `TEMPLATE` | for a mainboard: `octopus_pro` (Octopus pin presets) or the name of `templates/boards/main/<name>.cfg`; for a toolhead board: the name of `templates/boards/<name>.cfg` (head pin preset); empty means no template, the head cannot be selected with `--heads` |
   | `HEAD_NAMES` | toolhead section names (for `ROLE=head`) |
   | `VERIFIED` | `yes` if verified on hardware, `no` if only from documentation |
   | `DOC`, `NOTE` | data source and a note |
   | `PINOUT`, `PINOUT_NOTE` | pinout image paths relative to `pinouts/`, space-separated; a warning shown next to the image (format: [pinouts/README.en.md](../pinouts/README.en.md)) |

   Rules: `CFG` equals the id; aliases must not collide with taken ones (`h723`, `f446`, `f429` and
   the aliases of existing boards — such a board silently becomes the default one); keep
   `VERIFIED="no"` until the board has been verified on hardware; pins and settings come from the
   manufacturer's official documentation, do not invent them. A board without a USB→CAN bridge
   (empty `CAN`) cannot be used with CAN toolhead boards: the installer refuses. Required fields:
   `LABEL`, `ROLE`, `CHIP`, `FAMILY`, `MACH`, `CLOCK`, `APP_OFFSET`, `CFG`, `VERIFIED`.
2. Firmware build configs: `tools/gen_configs.py --board <id>` (`--force` to overwrite existing
   ones). The script builds the Kconfig lines from the fields and checks that each one survives
   `olddefconfig`. It needs Klipper and katapult checkouts (`KLIPPER_DIR`/`KATAPULT_DIR`, defaults
   `~/klipper` and `~/katapult`), `make` and a host compiler; `--build` additionally requires
   `arm-none-eabi-gcc`. Order: create (`--board <id>`), verify (`--check` — compares against
   `configs/` by the significant keys), build (`--build`). Without build configs the board is
   visible in `--list-boards`, in hardware detection and in the configurator, but flashing it
   fails (no katapult/Klipper config).
3. Pinout image (optional): put the file into
   `pinouts/<Manufacturer>/<Board>/<revision>/pinout.*`, add a row to `pinouts/SOURCES.tsv`,
   put the paths into `PINOUT`; without an image the installer shows `DOC`
   ([how to add](../pinouts/README.en.md#how-to-add-a-board)).
4. Configurator pin preset: optional for a mainboard, mandatory for a toolhead —
   `templates/boards/main/<TEMPLATE>.cfg` / `templates/boards/<TEMPLATE>.cfg`
   ([preset format](../CONFIGURATOR.en.md#pin-presets-of-other-main-boards)). Without a preset the
   configurator offers «Generate your own config» with empty pins (`ЗАПОЛНИТЕ`); a toolhead without
   a preset cannot be selected with `--heads`.
5. Check locally: `./install_vostok.sh --list-boards`, `./install_vostok.sh --dry-run --main <id>`.
6. Tests before the PR (the review checks the same):
   - `python3 -m unittest discover tests`: the file must parse (`test_real_registry`); for a
     toolhead board add its `--heads` value to the list in `test_head_values_from_registry`
     (`tests/test_boards.py`); a board without a pinout image goes into the `NO_PINOUT` whitelist
     (`tests/test_pinouts.py`); a custom `DFU_HINT` field needs a translation in
     `vostok/menu/prompt_tr.py` (the `test_menu_prompt_tr` test requires it, and without that entry
     the hint stays Russian in the English menu).
   - `tests/run_golden.sh --update boards` — re-shoot the `--list-boards` golden (the table
     changed).
7. Open the PR: the board file, the build configs, the preset and the re-shot golden in one branch.
   If everything works on real hardware afterwards, send a separate PR setting `VERIFIED="yes"`.

A file that cannot be parsed (a typo in a field name, an unquoted value) does not crash the
installer: in `--list-boards` and in the menu's «Board registry» item the reason is printed instead
of the table row, the board disappears from the pickers, and the other boards keep working. To
check your file locally, putting it into the installer clone is enough; the `BOARDS_DIR` environment
variable replaces the registry directory completely (usually not needed).

The registry boards and their parameters: [hardware.en.md](hardware.en.md#mainboards).
