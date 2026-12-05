# Installer full-screen menu

🇬🇧 English | [🇷🇺 Русский](menu.md)

[← Back to index](../README.en.md)

`vostok_menu.sh` — the same installer commands as a full-screen `orangepi-config`-style menu:
nested lists with a status column, «Back»/«Exit» buttons, and a return to the menu after each
action. Dialogs are drawn by `whiptail` (fallback: `dialog`); both ship with Debian/Ubuntu.

```bash
./vostok_menu.sh                # the menu (asks the language on first start)
./vostok_menu.sh --lang ru      # interface language: ru or en
./vostok_menu.sh --help         # help
```

![Installer main menu](img/menu/en/root.png)

Run as a regular user in a real terminal (ssh or console). Without a terminal (`/dev/tty`
unavailable, e.g. from a service or script) the menu refuses to start — use the regular installer
commands instead.

## Sections

| Section | Contents |
|---|---|
| **Install & configurator** | install wizard (`install_vostok.sh`), standalone config setup (`configure_vostok.sh`), «Detected boards & plan» — same as `--only-detect` |
| **Firmware & update** | Klipper update + flashing all MCUs (`update_klipper_mcu.sh`), «Reflash a board» (main / toolheads / ALPS / all only), CAN bus `canbus_uuid` check (`--check-can`) |
| **Themes & services** | install/remove the Fluidd theme, KlipperScreen theme and the update button (with or without the macro), restart the klipper service; with ALPS sensors — the AutoPA and “ALPS readings” items too (install/remove, see [autopa.en.md](autopa.en.md)), and “ALPS sensor calibration” ([alps-calibration.en.md](alps-calibration.en.md)) |
| **Info & diagnostics** | connected MCUs (`--list`), board registry (`--list-boards`), `devices.tsv`/`flashed.tsv`, logs (`~/printer_data/logs/`), board pinouts, system info |
| **Settings** | menu language (saved to `~/.config/vostok-installer/ui.json`) |
| **About** | version, links, dialog backend, terminal, keys |

The status column is recomputed on each draw: in the root — file checks only
(`installed / partial / not installed`); in «Firmware & update» — the Klipper version, «printing
now!» and «update running from Fluidd» (while the mcu-update service runs, the update item must
not be started).

Section screens:

![Install & configurator section](img/menu/en/install.png)

![Firmware & update section](img/menu/en/flash.png)

![Themes & services section](img/menu/en/services.png)

![Info & diagnostics section](img/menu/en/info.png)

![Settings section — menu language](img/menu/en/settings.png)

![System info](img/menu/en/system.png)

![About](img/menu/en/about.png)

**About the authors.** The installer was written by Dmitry Kostenko
([ejcom/vostok-installer](https://github.com/ejcom/vostok-installer)). It is not part of the printer
project: the VOSTOK printer is a project by Dmitry Sorkin — website
[k3d.tech/vostok](https://k3d.tech/vostok/); the installation follows his [Electronics firmware
guide](https://k3d.tech/vostok/manual/electronics/firmware/), and the printer configuration comes
from his repository [vostok_configuration](https://github.com/dmitry-sorkin/vostok_configuration).

## Install wizard

Screens: main board → toolhead boards → ALPS → ALPS flashing way (with sensors) → toolhead flashing
way (dfu/can) and main board
way (dfu/katapult) → config source → stages (checklist, everything on by default; the ALPS
components are off) → summary with
the equivalent command line. Every choice has an «ask during the run» item: the flag is not
passed and the installer asks itself (also in a dialog window). Defaults come from the detected
hardware. `--dry-run`, `--reflash` and `--upgrade` are checkboxes under «Extras». The wizard never
passes `-y`: after a flashing failure the installer shows the retry menu instead of silently
skipping the board.

With one or two ALPS sensors chosen, the stage checklist gains two more unticked checkboxes —
“AutoPA — PA calibration (third-party)” and “ALPS readings in the sensors card” (with ALPS=0 they
are absent). Both are off by default, the installer asks about them in the terminal itself; an
unticked box passes `--no-autopa` / `--no-alps-display` — an explicit refusal without a question.
The “AutoPA”, “ALPS readings” and “ALPS sensor calibration” items under “Themes & services” are
visible only when `printer.cfg` has an `[mcu alps]` section: if the sensors were added later (by
that very installation), restart the menu — the tree is built once at startup.

The “KlipperScreen (touchscreen)” checkbox is a separate stage: it installs KlipperScreen with its
stock script (X11, a standalone service, a few minutes); its theme is the “Themes” stage, and after
the installation KlipperScreen speaks the menu language. To add KlipperScreen to a finished printer,
tick just these two and untick the rest. Untick it on a printer without a touchscreen. If the menu is
run not over SSH but from a keyboard and monitor, KlipperScreen takes over the screen right after its
installation: switch back to the menu console (Ctrl+Alt+F1 … F6) — the installation goes on.

![Wizard: main board choice](img/menu/en/wizard-main.png)

![Wizard: install stages](img/menu/en/wizard-stages.png)

![Wizard: extras](img/menu/en/wizard-extras.png)

![Wizard: summary with the equivalent command](img/menu/en/wizard-summary.png)

«Reflash a board» assembles the same `install_vostok.sh` flags: «main board only» is
`--skip-software --skip-config --skip-button --skip-theme --skip-klipperscreen --skip-board alps --skip-board heads
--reflash`; the summary reminds you that Klipper is stopped during flashing.

![«Reflash a board»](img/menu/en/reflash.png)

## How an action runs

1. The dialog closes and the screen clears: everything is visible as in a regular console
   (`== Stage ==`, apt and build output, `>>>` hints).
2. Installer questions («Continue with this plan?», «put the board into DFU» pauses, the retry
   menu after a flashing failure) appear as **dialog windows**, not as console lines. A window is
   drawn over the screen and hides the stage output while it is open, so a question comes with
   its context: every window carries the stage title, and a yes/no question shows the last 5
   lines of the stage output underneath it.
3. Before the questions that rely on what was printed above (the install plan, enabling a module
   with conflicting pins, choosing another electronics file, the update plan) a scrollable window
   **«Stage output before the question»** opens first: the latest lines on top, the whole output
   below. `Tab` → `Enter` or `Esc` closes it and the question itself follows — no more answering
   blind.
4. When it finishes, a window shows the result and the tail of the output (apt and the button and
   theme scripts land in the tail and in the stage log; git and KIAUH output stays on the screen
   only); if the command has a log file, opening it is offered.
5. Then you are back at the same place in the menu.

![Run confirmation](img/menu/en/confirm.png)

![A question during the action: stage title and the last lines of the output under the question](img/menu/en/question.png)

![Action result](img/menu/en/result.png)

![Stage log offer](img/menu/en/journal.png)

`sudo` asks the password in the console, not in a window — that is expected: the installer asks
once per action. Ctrl-C during an action stops the action and returns to the menu with an
«Interrupted» window; inside a whiptail dialog Ctrl-C does not work (whiptail swallows it) —
use `Esc` and Tab-Tab-Enter to leave a dialog.

The «Stage output before the question» window and the action result scroll (`↑`/`↓`, `PgUp`/`PgDn`,
`Home`/`End`). The pin-conflict and config-problem lists the installer prints before a question
also go to the stage log.

## Languages

The menu, wizards, statuses and installer questions are in Russian and English. Language choice:
`--lang` → the `VOSTOK_UI_LANG` variable → saved in `ui.json` → a first-run chooser screen; change
it any time in «Settings». **Not translated** (same as in the console commands): stage and summary
output, board names and notes from the registry, logs. Questions and DFU-entry hints (including
the ones from the board registry) are translated.

![Settings: menu language](img/menu/en/settings.png)

## Board pinouts

«Info & diagnostics → Board pinouts» shows each board's sheets: the local path in `pinouts/` and
the GitHub link, the note (`PINOUT_NOTE`) and a reminder that an image cannot be shown in a
terminal — open the file or the link on this or another device (for example, in a browser on
your computer).

![A board without a sheet: guide link](img/menu/en/pinout-alps.png)

![A board with a sheet: path and GitHub link](img/menu/en/pinout-board.png)

## Keys

`↑`/`↓` — select an item, `Enter` — OK, `Esc` (or Tab-Tab-Enter) — back/exit, space — toggle a
checkbox. In scrollable windows (stage output before a question, action result, log) the focus
starts in the text: press `Tab` to reach the button, then `Enter`; `Esc` in the «Stage output
before the question» window just closes it — the question follows. On installer questions `Esc`
means «cancel»: «No» on
confirmations, «Skip DFU» on hardware pauses, «Abort the install» in the flashing retry menu.
In terminals without escape-sequence support (old `screen` without `-U`) see
[troubleshooting](troubleshooting.en.md).
