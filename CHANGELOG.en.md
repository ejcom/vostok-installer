# VOSTOK Installer Changelog

[🇷🇺 Русский](CHANGELOG.md) | 🇬🇧 English

The current version is stored in the `VERSION` file (`-V`/`--version` in every script). Description: [README.en.md](README.en.md).

## 1.14 — 2026-12-02

Your own boards: the registry is ready for contributions and survives a broken file.

- The “How to add your own board” section in [build-configs.en.md](docs/build-configs.en.md) is
  rewritten for community contributions: the PR path (a `boards/<id>.board` file, build configs,
  a pin preset, a pinout image), the rules (`CFG` equals the id; aliases must not collide with
  taken ones — `h723`, `f446`, `f429` and the aliases of existing boards; `VERIFIED="no"` until
  verified on hardware), what `tools/gen_configs.py` needs (Klipper and katapult checkouts, `make`,
  plus `arm-none-eabi-gcc` for `--build`), and what the tests before a PR will require (the
  toolhead list in `test_head_values_from_registry`, the `NO_PINOUT` whitelist, re-shooting the
  `boards` golden, translating a custom `DFU_HINT` in `prompt_tr.py`). The `PINOUT` and
  `PINOUT_NOTE` fields are added to the field table.
- A broken board file (a `.board` with a typo or a missing required field — for example, from a
  foreign PR) no longer crashes the installer: `--list-boards` and the menu's “Board registry”
  item print a line with the reason instead of the table row, and a broken board is skipped while
  waiting for DFU (before: «ОШИБКА: boards: …» and the flashing stopped). The board was already
  disappearing from the pickers — now the error is at least visible.
- “Generate your own config” now works for boards whose `CFG` equals the chip (an easy mistake for
  a contributed board): the file name is built from the id (`electronics_<id with _>_…`), before
  the generation failed with a reference to the non-existent `--board-name/--board-file` options.
  The legacy Octopus Pro names (h723/f446) are unchanged.
- An empty boards directory (a typo in `BOARDS_DIR`): a readable error “в каталоге плат нет ни
  одной платы … (проверьте BOARDS_DIR)” instead of a bare IndexError.
- README: the quick start has two optional commands that install the standard K3D VOSTOK 9.5
  configuration (Octopus Pro v1.1 H723, 2× Fysetc H36 v1.3) without questions — without ALPS
  sensors and with two:
  `./install_vostok.sh -y --main octopus-pro-h723 --heads v1.3 --alps 0|2 --config-source standard`.
  The quick start is split into separate copyable blocks (cloning, dry-run, install, the menu,
  the two stock variants): one common block pasted into a terminal whole would have run the
  dry-run, the installation and the menu one after another.

## 1.13 — 2026-12-02

The installer installs KlipperScreen and its theme.

- KlipperScreen for the touchscreen is now installed by the installer (before 1.13 — only the theme, and only if `~/KlipperScreen` already existed; KlipperScreen itself was installed by hand or through the KIAUH menu). As a separate stage right after KIAUH/Fluidd/katapult the KlipperScreen repository is cloned and its stock install script runs without questions: X11, a standalone service, NetworkManager left alone (otherwise the script would install it and reboot the machine). It takes a few minutes — X11 and build packages, the Python environment. An already installed KlipperScreen is left alone. The reason: in the clean run of 2026-12-02 a manually installed KlipperScreen disappeared together with its theme, and the installer could not restore it.
- On by default; opt out with `--skip-klipperscreen` or by unticking “KlipperScreen (touchscreen)” in the menu wizard (the second item of the install stages). It is a separate stage: `--skip-software` does not skip it — on a finished printer it is enough to tick KlipperScreen and “Themes” in the wizard (in the live run of 2026-12-02 the coupling to the software stage silently dropped the checkbox, and KlipperScreen was not installed). The KlipperScreen directory is the `KS_DIR` variable (`~/KlipperScreen` by default).
- If it fails (network, pip, sudo) — a warning, the installation goes on, exit code 1: the component is optional. The unit `/etc/systemd/system/KlipperScreen.service` is checked after the script — the script has no `set -e`, so a failure in the middle is not always visible in the exit code.
- The KlipperScreen theme is installed right away and KlipperScreen is restarted: the stock script starts the service before the theme exists, so earlier the theme appeared on the screen only after a manual restart. In `--dry-run` the KlipperScreen theme and the restart are shown when it would be installed (before, the line was lost: in a dry run `~/KlipperScreen` does not exist yet).
- The menu item “KlipperScreen theme” without KlipperScreen now explains where to get it instead of “KlipperScreen не установлен? (--ks-dir)”.
- The KlipperScreen theme is installed together with the screen settings: `screen_blanking = off` and `screen_blanking_printing = off` (the screen never goes dark), `font_size = small` and `language` — the installer's language: the menu language in the menu, Russian in the CLI; otherwise `--lang ru|en` or the `VOSTOK_UI_LANG` variable. The reason: after the live run of 2026-12-02 the fresh KlipperScreen came up in English, with a medium font and the screen going dark after an hour. The menu passes its language to its stages through `VOSTOK_UI_LANG` for the duration of the stage. The settings are not written with `--no-activate` or when you decline to replace a foreign theme; `--uninstall` leaves them alone.
- From the same run: a success line is printed after the KlipperScreen installation (before, the next section followed the script output directly); if the installer was started from a local console rather than over SSH, it warns that KlipperScreen has taken over the screen and how to get back (Ctrl+Alt+F1 … F6) — the X server takes a free console and makes it active.
- `--skip-flash --skip-config` (a finished printer): “serial/UUID unknown, enter [mcu] by hand” is replaced with “the printer configuration was not changed”; printer.cfg is not touched in this mode.
- The installer log has no ANSI codes any more: the stock KlipperScreen script colours its output unconditionally, and “[0;32mInstalled X[0m” stayed in `vostok_install.log`.
- The “KlipperScreen is not installed” error of the theme script, theme.en.md and the first item of this list named the “Packages and KIAUH…” stage — corrected to the separate stage “KlipperScreen (touchscreen)”. The polkit rule path is fixed in troubleshooting: on Debian 11 (polkit 0.105) the script writes a `.pkla`, not `rules.d`.
- Verified on hardware on 2026-12-02 (a finished printer, `--skip-software`): installing KlipperScreen with the stock script, both themes, the restart; by running the installer again — the KlipperScreen theme with its settings (language, font, screen blanking). The conditions and what was not verified are in [tested.en.md](docs/tested.en.md).
- What the stock script changes on the system (boot into `multi-user.target`, groups, the polkit rule, `Xwrapper.config`) — in [troubleshooting.en.md](docs/troubleshooting.en.md#klipperscreen-did-not-install). KlipperScreen itself is not removed by the installer.
- README: fixed an outdated description of the config source — since 1.11 the config is always downloaded from the author's `main`; your own directory is set with `VOSTOK_CFG_LOCAL=<path>`.

## 1.12 — 2026-12-02

Menu questions come with the stage context; apt and script output lands in the result and the log.

- Question windows in the menu now show their context. A window is drawn over the screen and hides the stage output while it is open, so «Continue with this plan?» and «Всё равно подключить chamber_heater.cfg?» had to be answered blind — neither the install plan nor the list of conflicting pins was visible (clean run of 2026-12-02: a module with conflicts got enabled and Klipper did not start). Now every stage window carries the stage title, and a yes/no question shows the last 5 lines of the stage output underneath; on a low terminal the tail shrinks and the question stays.
- Before the questions that rely on what was printed above (the install plan, enabling a module with conflicting pins, choosing another electronics file, the update plan and "accept the branch upstream"), a scrollable window «Stage output before the question» opens first: the latest lines on top, the whole output below. `Esc` or `Tab` → `Enter` closes it and the question itself follows. Selection menus and DFU pauses only get the stage title — their texts are self-contained.
- The output of `apt-get` and of the button and theme scripts (`install_*.sh`) lands in the tail of the result window and in the stage log: it used to go to the screen only, so the reason behind "failed to install the theme" stayed unknown. CLI side effect: apt progress is printed as lines, without the bar (stdout is a pipe).
- The Fluidd theme failed to activate right after the button installer: that one restarts Moonraker, and Moonraker starts listening a second or two later. The installer now waits for Moonraker before the theme script, and the script itself retries its requests (3 attempts, 2 s apart).
- The pin-conflict and config-problem lists (uncolored lines) are written to the stage log as well.
- The configuration download message is now “Конфигурация скачана: dmitry-sorkin/vostok_configuration (main)” (it used to duplicate: “(main, скачано) (скачано)”).

## 1.11 — 2026-12-02

ALPS flashing in one DFU session and protection against dfu-util hangs.

- The ALPS flashing method is now a choice — `--alps-flash dfu|katapult`, the default being **dfu**: katapult and Klipper in one DFU session (like the mainboard and the toolhead boards). One DFU entry per sensor, no `make flash`, no `flashtool.py`, no double RESET. The previous method (`katapult`) remains available; the method screen was added to the menu wizards (install and "Reflash a board"). Verified on hardware on 2026-12-02 (both sensors; a dfu-util hang on the second one during the first attempt was stopped by the timeout and resumed through the retry menu).
- dfu-util and `flashtool.py` now run under `timeout -k` (120 and 300 seconds): a hung board or USB port no longer stops the installation forever — a message ("move the cable to another port/hub") and the retry menu appear. dfu-util 0.9 itself has no timeouts; in practice the hang was seen on a direct xHCI port of an Orange Pi (vendor kernel), while through a hub on EHCI it never happened. The ALPS katapult is now written with the same dfu-util command `make flash` used to run, but directly — otherwise the timeout could not be inserted. The sudo password is still asked once (the wrapper does not take the terminal away from sudo).
- The `dfu-util -l` state probes and the chip UID read over DFU are bounded as well; the Runner now also bounds its wait for command output — it used to wait forever if an orphaned grandchild kept the pipe open. On Ctrl+C the process group gets TERM — no more orphaned dfu-util processes holding the USB device.
- The config is validated before writing: the final `printer.cfg` is assembled in memory, and if pins reference boards missing from the `[mcu …]` sections (the "standard head-board file in a scheme without heads" case from the 1.11 live run), the config is not written: the installer prints which sections are missing and which sections use the pins, and offers to choose another file; with `-y` or without a terminal — an error, with `--dry-run` — a warning. Files built for head boards are marked “(для схемы с платами голов)” in the menu and are never the default without heads (a clean install goes straight to “Generate your own config”); “Skip” mode warns about dangling references in the existing `printer.cfg`.
- The “Standard” menu item label is clarified: “Standard: stock main (replaces your electronics)”.
- The configuration source is now the author's repository [dmitry-sorkin/vostok_configuration](https://github.com/dmitry-sorkin/vostok_configuration) (`main`) directly: the author keeps improving the configs, while the former `VOSTOK_CFG_LOCAL=auto` picked a neighboring clone that could be stale (in the 1.11 live run — a frozen fork). `auto`/`0`/`no`/`off` and an unset variable now mean "always download"; a local directory (a fork, a PR, offline) only via an explicit `VOSTOK_CFG_LOCAL=<path>`. Messages: “Конфигурация: dmitry-sorkin/vostok_configuration (main, скачано)” or “из локального каталога”; a network error hints at `VOSTOK_CFG_LOCAL`.
- The Klipper update now follows the custom branch's upstream instead of merging: in the 1.11 live run KIAUH tried to create a merge commit on a rebased branch and failed ("Committer identity unknown"), while the installer printed a bare "KIAUH завершился с ошибкой". With local commits present (@{u}..HEAD) the update is no longer a merge but a terminal question: accept the branch upstream (`git reset --hard @{u}`, the list of local commits is printed) or skip the host update — MCU flashing continues; headless (the Fluidd button) and with `-y` the host is not updated. A KIAUH failure prints the frequent causes (local commits, git identity), and a merge outcome after KIAUH is a warning, not an error.

## 1.10 — 2026-12-01

Full-screen installer menu: `./vostok_menu.sh` (or `python3 -m vostok menu`) — sections «Install & configurator», «Firmware & update», «Themes & services», «Info & diagnostics» in the `orangepi-config` style: nested lists with a status column, «Back»/«Exit», and a return to the menu after each action. Dialogs are drawn by `whiptail` (fallback: `dialog`).

- The menu and the wizards are in Russian and English (`--lang`, `VOSTOK_UI_LANG`, saved to `~/.config/vostok-installer/ui.json`, a first-run chooser screen); the installer's questions and pauses during a run are translated too («Continue with this plan?», «put the board into DFU», the flashing-retry menu) — the table lives in `vostok/menu/prompt_tr.py` and its completeness is enforced by a test. Stage output and board registry texts stay Russian.
- The wizards assemble the options of the existing commands and run exactly those: install (screens: board/toolheads/ALPS/flashing way/config source/stages/summary), Klipper update + MCU flashing, «Reflash a board» (main/toolheads/ALPS/all only), CAN check, Fluidd and KlipperScreen themes, the update button. Actions run on the regular screen (apt and build output visible as in the console), questions appear in dialogs; afterwards a window shows the result and the output tail. No new installation logic: command code and texts are unchanged, golden references were re-recorded only for the new wrapper's help (`help/vostok_menu`).
- «Info & diagnostics»: connected MCUs (`--list --ignore-moonraker` — the screen works without Moonraker too), board registry (`--list-boards`), `devices.tsv`/`flashed.tsv`, logs, system info and board pinouts — path and link for every sheet (an image cannot be shown in a terminal).
- Live testing against the real `whiptail`/`dialog` binaries and the fixes it produced: theme and button statuses show «installed/not installed» (previously the misleading «printer.cfg present»); a failed «Restart Klipper» shows a friendly message instead of the raw command error; the log window reads only the tail (logs can be hundreds of megabytes); stage results and the wizard summary open as a scrollable window on short terminals instead of being clipped; status-column line width follows the terminal; an action error or a failed dialog no longer kills the menu (an «Error» window and back); the wizard summary no longer shows a raw i18n key (`wz.stage.software`); devices/flashed columns are space-separated (newt does not expand tabs); the «no terminal» error is bilingual; checklist windows get +2 width — at the tight width (label + 12) whiptail 0.52.21 overwrote the right border with list rows.
- The menu documentation ([docs/menu.en.md](docs/menu.en.md)) now includes screenshots of the real interface (ru and en, 640×480, taken in an 80×24 tmux): the main window, every section screen, the wizard steps (board, stages, extras, summary), the run confirmation/question/result/log-offer windows, «Reflash a board», the first-run language chooser, and both pinout cases.
- Authors are credited in the «About» window, in [README.en.md](README.en.md) («Authors») and in the menu documentation: the installer — Dmitry Kostenko; the VOSTOK printer — a project by Dmitry Sorkin ([k3d.tech/vostok](https://k3d.tech/vostok/)) whose electronics guide the installation follows and whose repository ([vostok_configuration](https://github.com/dmitry-sorkin/vostok_configuration)) provides the printer configuration.
- `Esc` on installer questions means «cancel»: «No» on «Continue with this plan?», «Skip DFU» on hardware pauses, «Abort the install» in the flashing-retry menu (previously `Esc` answered with the default, i.e. confirmed). «Reflash a board» with toolheads set to «none» warns that there is nothing to flash while Klipper will still restart. The documentation now matches the real behavior: Ctrl-C does not work inside a whiptail dialog (use Esc/Tab-Tab-Enter), the button in scrollable windows is reached with Tab, and DFU hints from the board registry are translated.
- Installing/removing the themes and the update button now asks a «Run?» confirmation (default: No), so a stray Enter cannot start anything. The stage result window shows the last output lines at the top (the outcome and hints like «Klipper stopped» are visible immediately) with the full output below a separator. The ALPS picker options are worded («none / one sensor / two sensors» instead of bare digits), and «Reflash a board» defaults the ALPS count to the detected number (like the install wizard) instead of «0».
- Without a terminal (`/dev/tty`, `TERM`) the menu refuses to start (a bilingual message, exit code 2); `sudo` and interactive KIAUH always see the real terminal. Keys: arrows/Enter, Esc or Tab-Tab-Enter — back/exit, Ctrl-C — interrupt. Documentation: [docs/menu.en.md](docs/menu.en.md).

## 1.9 — 2026-12-01

The installer moved out of `vostok_configuration` into its own repository, https://github.com/ejcom/vostok-installer (history preserved with `git subtree split`; the repository root is the former `installer/` directory). Code and documentation are MIT (`LICENSE`); exceptions are listed in the README.

- Quick start: `git clone https://github.com/ejcom/vostok-installer.git && cd vostok-installer`.
- `VOSTOK_CFG_LOCAL=auto` (the default): the printer configuration is taken from a `vostok_configuration` clone when the installer lives inside it (the former `vostok_configuration/installer` layout) or when the clone sits next to the installer directory (`../vostok_configuration`, for example `~/vostok-installer` next to `~/vostok_configuration`); a candidate must contain `printer.cfg` and `printer_base.cfg`, otherwise it is skipped; without a clone the `main` archive is downloaded. `0`/`no`/`off` and an explicit path work as before.
- Pinout web links (`VOSTOK_PINOUT_URL`) point at `ejcom/vostok-installer/blob/main/pinouts/` by default.
- Installations from `vostok_configuration/installer` keep working as before (the `auto` configuration source finds the clone the installer lives in). Switching to the new repository is optional: clone `vostok-installer`, carry over `devices.tsv`, `firmware/`, `build/` and run `./install_fluidd_button.sh` again from the new directory (the unit is rewritten, nothing else is touched).
- Tests: `test_local_cfg_root` now uses a temporary directory; new golden cases `install/dry_separate_repo_sibling_clone` and `install/dry_separate_repo_no_clone`; references re-recorded only for the pinout links (`install/*`, `install_matrix/*`, `configure/*`) and the `VOSTOK_CFG_LOCAL` line in the `configure_vostok.sh` help.

## 1.8 — 2026-10-17

Configurator pin presets for boards that had none (done: Spider v2.x, Kraken, Octopus Max EZ, MKS Monster8 V2, FLY-C8, FLY Super8, Spider v3.0 F446 and the EBB36/42 v1.0, EBB36 Gen2, EBB42 Gen2 and SHT36 v2 heads).

- Spider v2.2 / v2.3 (`spider-v2-f446`, `templates/boards/main/spider_v2.cfg`): motor and UART/CS pins from Fysetc `printer.cfg`; extruder E1, thermistors, fans and connectors from the pinout sheets. M1..M5 = X, W, Y left, Y right, Z; M6/M7 (E2/E3) = extruders without heads. The board has no probe power output: `[output_pin probe_enable]` stays ЗАПОЛНИТЕ.
- BTT Kraken (`kraken`, `templates/boards/main/kraken.cfg`): pins from BTT `generic-bigtreetech-kraken.cfg`; S1..S5 = X, W, Y left, Y right, Z, S6/S7 = extruders without heads. TMC2160 driver (`templates/drivers/tmc2160.cfg`, type `2160` in `--drivers`); the board fixes the drivers (`all=2160`, no questions). New preset section `@@SENSE@@` (motor: sense_resistor): 0.05 for S1..S4 (v1.1; v1.0 is 0.022, edit it).
- Octopus Max EZ (`octopus-max-ez`, `templates/boards/main/octopus_max_ez.cfg`): Motor-1,2,3,5, heaters, thermistors, CS/UART from the BTT cfg; slots Motor-4, 6, 7, endstops MIN1..4 and fans FAN1..FAN3 read from the pinout picture (the preset header and `NOTE` ask to double-check). The sheet has no probe power pin: `probe_enable` stays ЗАПОЛНИТЕ.
- BTT EBB36/EBB42 v1.0 head (`ebb36-v1.0`, `templates/boards/ebb36_v1.0.cfg`) is now selectable with `--heads`: extruder pins from the BTT sample cfg, endstop (PC13) and probe (PA4/PA5) from the picture. A head preset may carry a `# СВЕРЬТЕ: …` header line, which is appended to the configurator warning (`Generator.head_warn`); EBB v1.0 has one.
- MKS Monster8 V2 (`mks-monster8-v2`, `templates/boards/main/mks_monster8_v2.cfg`): slots, CS/UART, heaters, fans and endstops from Klipper `generic-mks-monster8.cfg` and MKS `printer_v2.cfg`; SPI pins (PE12/PE14/PE13) derived from `spi_bus: spi4`. The MKS cfg shares enable PC15 between the X and Y slots: the generator no longer treats a shared `enable_pin` of two motors as a conflict. No probe power pin (ЗАПОЛНИТЕ).
- FLY-C8 (`fly-c8`, `templates/boards/main/fly_c8.cfg`): DRIVER0..6, extruder, bed, fans and BLTouch from the Mellow cfg (`docs/board/fly_C8/cfg.md`); the DRIVER7 slot, heater HE1 (PD13) and thermistor T1 (PC3) read from the pinout picture (the preset header asks to double-check); software SPI on the spi3 pins (PB3/PB5/PB4).
- FLY Super8 (`fly-super8`, `templates/boards/main/fly_super8.cfg`): Drive0..5, extruder, bed, fans from the Mellow cfg (`docs/board/fly_super8/cfg.md`); Drive6/Drive7, HEAT1, ADC_1 and BLTouch from the pinout picture (double-check). Driver SPI pins are given nowhere: with 5160/2130 drivers sclk/mosi/miso stay ЗАПОЛНИТЕ, with UART drivers (2208/2209) everything is filled.
- Spider v3.0 F446 (`spider-v3-f446`) uses the same `spider_v2.cfg` preset: on the v3.0 sheet the motor, UART, heater, thermistor and endstop pins are the same as on v2.x. Spider v3.0 H723 has no preset: there is no separate sheet and the pin match with the F446 is unchecked.
- BTT EBB36 Gen2, EBB42 Gen2 and FLY SHT36 v2 heads are selectable with `--heads` (`templates/boards/ebb36_gen2.cfg`, `ebb42_gen2.cfg`, `sht36_v2.cfg`): extruder, thermistor, UART and fan pins from the BTT sample cfgs (Gen2) and the Mellow cfg / pin table (SHT36 V2); the endstop and probe come from commented-out lines and the T1 `dir_pin` sign is mirrored; each preset carries a `# СВЕРЬТЕ:` line and the configurator prints the warning. The `ebb-gen2` entry is split into `ebb36-gen2` and `ebb42-gen2` (the EBB36 and EBB42 Gen2 pins differ), the build configs are renamed (`configs/ebb36-gen2-can.config`, `ebb42-gen2-can.config`, likewise in `configs/katapult/`); the shared `ebb-gen2` name and its aliases are gone, pictures and `SOURCES.tsv` use the new ids.
- Still without presets: LDO Leviathan, Spider v3.0 H723 and Super8 Pro (schematic only).
- Tests: golden references re-recorded for `help/*` (`--drivers`), `gen_matrix/*` and `install_matrix/*` of Kraken, Spider v2.x and Octopus Max EZ, `gen_matrix/err_bad_args`, `boards/bad_args` (the `--heads` list); new `test_new_presets_1_8`, `test_head_preset_warning`.

## 1.7 — 2026-10-17

New boards in the registry (all `VERIFIED="no"`, documentation only) and `--heads` choices taken from the registry.

- Mainboards: BTT Octopus F446 / F429 (non-Pro; `octopus-f446`, `octopus-f429`), BTT Octopus Max EZ (`octopus-max-ez`), BTT Kraken (`kraken`), LDO Leviathan v1.2 (`ldo-leviathan-v1.2`), Mellow FLY Super8 Pro H723 (`fly-super8-pro-h723`) and FLY Super8 F407 (`fly-super8`), MKS Monster8 V2 (`mks-monster8-v2`); `spider-v3-h723` gained the aliases `spider-h7` and `spider-v3-h7`. Each board comes with `boards/<id>.board` and the Klipper (USB, bridge) and katapult build configs (`configs/`), all produced by `tools/gen_configs.py`.
- Toolhead boards: BTT EBB36/EBB42 v1.0 (F072, `ebb36-v1.0`), BTT EBB36/EBB42 Gen2 (`ebb-gen2`), Mellow FLY SHT36 v2 / SHT42 (`sht36-v2`): a registry entry and build configs (`*-can.config`) only. **These heads cannot be selected with `--heads`**: they have no electronics template (the pins are not confirmed and are not invented), and the installer answers `--heads <board>: ... нет шаблона электроники` (no electronics template). To enable such a head it is enough to add `templates/boards/<name>.cfg` and the `TEMPLATE` field (see [docs/hardware.en.md](docs/hardware.en.md#toolhead-boards)).
- `--heads` (`install_vostok.sh`, `configure_vostok.sh`, `gen_electronics.py`) now takes the allowed values from the registry: `none` and the id or aliases of `ROLE=head` boards (`Registry.head_value`, `head_choices`, `head_ids`). The old values `v1.3`, `v2`, `ebb42` and `--h36` work as before, output and file names are unchanged; `ebb36` (an alias of `ebb42`) and the head ids were added. The "Toolhead boards" menu is built from the registry (the same three entries). For toolhead boards the `TEMPLATE` field now points to `templates/boards/<name>.cfg` (`h36_v1.3`, `h36_v2`, `ebb42`); `tools/gen_configs.py --check` verifies the file exists.
- The default choice is unchanged: on the H723 the Octopus Pro, on the F446 and F429 the Octopus Pro (`octopus-pro-f446`, `octopus-pro-f429`) rather than the non-Pro Octopus or the LDO Leviathan on the same chip (`rank_main_boards` puts the Octopus Pro boards, `Registry.guide_ids`, first within a chip). The board menu by family f4 (DFU without by-id) became longer. `update_klipper_mcu.sh`: if the serial number is not in `devices.tsv`, the chip config (`stm32f446xx.config`, Octopus Pro) is used with the "several boards exist" warning, as for the H723.
- Pinout images for the new boards in `pinouts/` (sources, commits and sha256 in `SOURCES.tsv`): BTT sheets (Octopus non-Pro, Octopus Max EZ, Kraken, EBB36/42 v1.0 and Gen2), MKS Monster8 V2, LDO Leviathan, Mellow FLY Super8; for FLY Super8 Pro and SHT36 v2 / SHT42 Mellow has no pinout sheet, so the schematics are included. `fly-super8-pro-h723` carries a `PINOUT_NOTE` warning about the chip mismatch (H743 and 8 MHz on the schematic, H723 and 25 MHz in the documentation).
- Not added: MKS SKIPR (built-in RK3328 host, bridge not confirmed, too few drivers), Fysetc Spider King407 (too little data); RP2040 toolheads (FLY SHT36 v3 / Max v3, MKS THR36 / THR42) need separate code work (an `rp2040` family, BOOTSEL/UF2), described in [docs/hardware.en.md](docs/hardware.en.md#toolhead-boards).
- Warnings in `NOTE` and the documentation: Super8 Pro (H743 and 8 MHz on the schematic, H723 and 25 MHz in the documentation), Kraken (built-in TMC2160, no bridge in the registry), SHT36 v2 (GD32F103 before 2022-10-28, APM32F072 shows as `314b:0106` in DFU), Monster8 V2 (32KiB bootloader from a community report), Leviathan (fewer than 7 drivers), the ambiguous `ebb36` alias.
- Tests: `NO_PINOUT` in `test_pinouts` (image licence not stated), `test_boards` (default on F446/F429, `--heads` from the registry), `test_install` (`--heads`), `test_update` (F446 with a known and an unknown serial number), updated expected lists in `test_configurator`. Golden references re-recorded: `boards/list_boards` (new boards), `boards/bad_args` and `gen_matrix/err_bad_args` (new `--heads` error text, `gen_electronics.py` usage without a value list), `help/*` (the `--heads` line), `install/detect_auto_h723_2alps` and `configure/P_printer_data_env` (six candidates on the H723 instead of three); `gen_matrix/*` and `install_matrix/*` cases were added for the new boards.

## 1.6 — 2026-10-16

A `pinouts/` directory with board pinout images, and the installer now prints their path and web link.

- New directory `installer/pinouts/<Manufacturer>/<Board>/<revision>/`: official sheets from BTT (Octopus Pro v1.0 and v1.1, Manta M8P v1.0 / v1.1 / v2.0, EBB42 and EBB36), Fysetc (Spider v2.2 / v2.3 / v3.0, H36 v2.0 and the H36 v1.3 schematic), Mellow (FLY-C8). Source, commit, licence (not stated by the manufacturers), size and sha256 of every file are in `pinouts/SOURCES.tsv`; the board-to-files table and notes (light Octopus v1.0 sheet, schematic instead of a pinout for H36 v1.3, no pinout for ALPS and Spider v3.0 H723) are in `pinouts/README.en.md`.
- Octopus Pro v1.1: a warning is printed next to the image and link that some pins (HE0, HE2, Motor3-EN, RGB) differ from v1.0 (the `PINOUT_NOTE` `.board` field; the change list is in the BTT repository).
- `.board` format: optional `PINOUT` field (paths relative to `pinouts/`, space-separated), filled for every board except `alps` and `spider-v3-h723`. `Registry.pinout_paths`, `pinout_url` (address from `VOSTOK_PINOUT_URL`, by default the directory page on GitHub), `Board.pinout_list`; the `PINOUTS_DIR` variable overrides the directory. `ebb42` got a more precise `DOC`.
- The installer prints "Распиновка <board>: <path>" and "онлайн: <link>" (`DOC` when there are no images): in the install plan for an unverified board, in the DFU entry hints for the main board and head boards (once), in the configurator warnings (pins by connectors, ЗАПОЛНИТЕ), on pin conflicts, in the `configure_vostok.sh` summary and in the `install_vostok.sh` summary (a "Распиновка ваших плат" block: main board, head board, ALPS).
- The web link will work only after the merge into upstream main (until then the local path works; the address can be overridden with `VOSTOK_PINOUT_URL`).
- Tests: `tests/test_pinouts.py` (files, sha256, `SOURCES.tsv`, `PINOUT`, README), checks in `test_boards`, `test_install`, `test_configurator`. Golden references re-recorded: only the added pinout lines changed (`install/*`, `install_matrix/*`, `configure/*`).

## 1.5 — 2026-10-16

The installer was ported from bash to Python 3.8+ (standard library only). Commands, flags, environment variables, output texts, exit codes and file formats (`devices.tsv`, `*.board`, build configs) are unchanged: `install_vostok.sh`, `configure_vostok.sh`, `update_klipper_mcu.sh`, `install_fluidd_button.sh`, `install_fluidd_theme.sh` and `install_klipperscreen_theme.sh` remain the entry points and now run `python3 -m vostok <command>`.

- All logic lives in the `vostok/` package; `lib/vostok_config.sh` and `lib/boards.sh` are removed. `tools/gen_configs.sh` is replaced by `tools/gen_configs.py` (same `--force`, `--board`, `--check`, `--build` options, same 36 configs); `tools/gen_electronics.py` keeps its path and arguments but is now a wrapper over `vostok/`; the `tools/mcu_merge.py`, `tools/pin_conflicts.py` and `tools/can_uuid.py` wrappers are removed (their logic is available as `vostok.cfgfile` and `vostok.can_uuid`; the installer calls the modules directly).
- Added unit tests (`python3 -m unittest discover tests`) and golden output references taken from the old scripts (`tests/run_golden.sh`).
- Minor differences from 1.3a: Moonraker and the configuration download use `urllib`, `curl` is not called for them; without a terminal and without `-y` a question immediately gives `ОШИБКА: нужен терминал…` instead of bash internals (`/dev/tty: No such device`, `ans: unbound variable`), exit code 1 as before; files (`devices.tsv`, `moonraker.asvc`, `mcu_update.cfg`, themes) are written atomically; a failed external command or an unexpected error gives one `ОШИБКА: …` line instead of aborting the script or a traceback; `flash_can` looks for the bridge's katapult in `BYID_DIR` instead of a hard-coded `/dev/serial/by-id`; the configurator's temporary directory is always removed; the "bash 4.4+" check is gone.
- `python3` 3.8 or newer is required (Debian 11 has it); other requirements are unchanged.
- `configure_vostok.sh --printer-data <missing dir>` now stops with an error (`нет каталога … (укажите --printer-data)`); before (1.3) the directory was silently created and the config written there (the check existed in the code but never fired). Version 1.4 was never released: 1.5 is the first Python release.
- 1.5 includes the 1.3b changes (ported from bash to `vostok/`): marked as verified on hardware (from user reports): Manta M8P v2.0 (with CB1 and CB2), Fysetc H36 v1.3 and v2, BTT EBB36 (the `ebb42` entry, label "BTT EBB42/EBB36", alias `ebb36`). Confirmed: the USB→CAN bridge on the M8P v2.0, flashing toolheads "on the bench" and over CAN, `--check-can`. `VERIFIED="yes"` in `boards/*.board`; the installer plan no longer warns for these boards.
- Default mainboard choice: on the H723 the guide board (Octopus Pro) is offered first, then verified boards, then the rest (`Registry.rank` in `vostok/boards.py`, ordering in `rank_main_boards` in `vostok/configurator.py`), so the Manta M8P v2.0 does not displace the Octopus Pro once marked verified.
- Documentation: the warning in `docs/hardware.en.md` is cut to one paragraph, the details live in `docs/tested.en.md` (verified / dry-run only / not verified).

## 1.3a — 2026-10-15

- Configurator: main-board pin presets in `templates/boards/main/` (`octopus_pro_v1.0`, `manta_m8p_v1.0`, `manta_m8p_v1.1`, `manta_m8p_v2.0`); the `TEMPLATE` field of a `.board` file points at the preset and `tools/gen_configs.sh --check` verifies the file exists. For these boards `gen_electronics.py --template <name>` fills motors, sockets and driver SPI, bed, fans, endstops, probe, hotends (without head boards) and the "equipment → connector" table in the header; blocks carry the СВЕРЬТЕ note. The boards are not verified on hardware. Spider v2.x / v3.0 and FLY-C8 have no preset: no reliable pin source was found.
- Fixed: the driver SPI pins (`PA5/PA7/PA6`) are no longer applied to boards other than the Octopus Pro; the `--template octopus_pro` preset gave the F446 the v1.1 pins (bed `PB0`), whereas on the Octopus Pro v1.0 that is HE2 = `PB10`: F446 and F429 now use `octopus_pro_v1.0`. The H723 output is unchanged (compared byte for byte).
- Warning and installer messages name the preset's board instead of "Octopus Pro".

## 1.3 — 2026-10-15

- Board registry: `boards/*.board` (one file per board: chip, crystal, application offset, CAN pins, DFU hint, whether verified on hardware) and `lib/boards.sh`. Labels, build configs, DFU hints and checks in the installer come from the registry instead of being tied to the chip.
- New mainboards: BTT Octopus Pro v1.0 F429, BTT Manta M8P v1.0 / v1.1 / v2.0, Fysetc Spider v3.0 H723 / v3.0 F446 / v2.x, Mellow FLY-C8. **None of the new boards are verified on hardware**: the parameters come from the manufacturers' documentation, and the installer warns about this in the plan.
- `--main` accepts ids and aliases (`h723`, `f446` work as before); `--list-boards` prints the registry. If several boards share the chip, the installer asks (default: the board from the previous `devices.tsv`, otherwise the verified one). Without questions (`-y`), with several possible boards and no `devices.tsv` entry, the installer stops and asks for `--main <id>`: it must not silently flash a board with another board's config.
- Refusal before flashing for boards without a USB-CAN bridge (M8P v1.0, Spider v2.x) when CAN toolhead boards are requested.
- `tools/gen_configs.sh` is built from the registry; options `--board ID`, `--check` (compare with `configs/`), `--build` (build all configs). Configs of the new boards: `configs/<id>.config`, `configs/<id>-canbridge.config`, `configs/katapult/<id>.config`; the config names of the earlier boards are unchanged.
- `update_klipper_mcu.sh` takes a USB MCU's config from `devices.tsv` (by serial number) and shows the board name in `--list`.
- `tools/gen_electronics.py`: `--board-name`, `--board-file`, `--template octopus_pro|none`. For boards without a stock config the configurator offers `generate` (template without pins) by default and never substitutes another board's (Octopus) pinout by default. `update_klipper_mcu.sh` ignores a `devices.tsv` entry whose config is built for another chip and warns when a board on a chip with several variants is missing from `devices.tsv`.
- A warning about unverified boards with a list in `docs/hardware.en.md` and `docs/tested.en.md`. The Octopus Pro F446 and the H36 v1.3/v2 and EBB42 toolhead boards are marked as not verified on hardware (F446 and H36 were wrongly listed as verified); only the Octopus Pro H723 and ALPS are verified.
- Documentation: the board table in `docs/hardware.en.md`, the "How to add a board" section in `docs/build-configs.en.md`.

## 1.2d — 2026-10-12

- K3D VOSTOK theme for KlipperScreen: `install_klipperscreen_theme.sh` and `klipperscreen-theme/` (k3d.tech/vostok palette, the K3D mark on the splash screen, Tektur font from `fonts/`, OFL license). `styles/vostok` is assembled from the `material-dark` icons, the font goes to `~/.local/share/fonts`, the theme is enabled in `KlipperScreen.conf`.
- The installer sets it up together with the Fluidd theme when `~/KlipperScreen` exists; skip with `--skip-theme`.
- Options: `--ks-dir`, `--printer-data`, `--no-activate`, `--force`, `--uninstall`, `--dry-run`.

## 1.2c — 2026-10-10

- Toolhead boards are now flashed "on the bench" by default: katapult and Klipper in one DFU session over USB, without 24 V or CAN. The method is chosen in the dialog or with `--heads-flash dfu|can`; "Klipper over CAN" is kept for an assembled printer (the installer warns about 24 V and CAN cables beforehand).
- The toolhead boards' `canbus_uuid` is computed from the chip UID read over DFU (`tools/can_uuid.py`), the Octopus bridge UUID from its USB serial. The values are written to `printer.cfg` and `devices.tsv` with a warning that they are not verified on the bus.
- New `--check-can` option: after installing the electronics in the printer it reads `canbus_uuid` from the bus, compares them and fixes `devices.tsv` and `printer.cfg` (`tools/mcu_merge.py --set`).
- Plan, flashing steps, summary and error menu hints were rewritten for both methods.

## 1.2b — 2026-10-10

- K3D VOSTOK Fluidd theme: `install_fluidd_theme.sh` and `fluidd-theme/` (teal `#009B98`, K3D logo, Tektur font, a preset in the Moonraker database).
- The installer applies the theme as a separate step, skip it with `--skip-theme`.
- Theme options: `--force`, `--logo-copy`, `--no-activate`, `--dry-run`, `--uninstall`.

## 1.2a — 2026-10-09

- Standalone `configure_vostok.sh` and the shared library `lib/vostok_config.sh`: config setup separately from the installation.
- Generation of `electronics_*.cfg` for your boards and drivers (`templates/`, `tools/gen_electronics.py`), adding `[mcu]` sections (`tools/mcu_merge.py`), pin-conflict check (`tools/pin_conflicts.py`), extra modules (`chamber_heater.cfg`).
- A clean installation takes everything from main, while an existing VOSTOK config is preserved: only `electronics_*.cfg`, `[mcu]` and the include are replaced, and `printer_base.cfg`, `chamber_heater.cfg` and `SAVE_CONFIG` stay.
- Fixed: replacing `[mcu]` used to eat the `SAVE_CONFIG` block.
- The toolhead board menu got the entry "none (passive board, e.g. fly miniAB)".

## 1.0a — 2026-10-09

The first numbered version. It includes everything done before versioning was introduced (since 2026-10-08).

- `install_vostok.sh`: packages, KIAUH, Klipper fork, Moonraker, Fluidd, katapult, flashing of ALPS, toolhead boards (H36 v1.3/v2, EBB42) and Octopus Pro (H723/F446) over USB or through the USB-CAN bridge, writing `printer.cfg`.
- `update_klipper_mcu.sh` and the `mcu-update` button in the Fluidd power menu: Klipper update and re-flashing of the boards.
- Environment checks before installation and flashing (sudo, disk space, tools, CAN support in the kernel).
- Flashing no longer stops on a single board failure: a menu "retry / via DFU / Klipper directly over DFU / skip / abort".
- Options `--skip-board` and `--reflash`, automatic skipping of boards that already have the current Klipper.
- Boards that were not flashed get an `ЗАПОЛНИТЕ` placeholder in `printer.cfg`, and the list of problem boards is printed at the end.
- Versioning: the `VERSION` file and the `-V`/`--version` option.
