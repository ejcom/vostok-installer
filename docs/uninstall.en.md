# Removal

[🇷🇺 Русский](uninstall.md) | 🇬🇧 English

[← Contents](../README.en.md)

`./install_fluidd_button.sh --uninstall` removes the service, the Moonraker drop-in and the sudoers rule.

`./install_fluidd_theme.sh --uninstall` removes the preset and theme files and restores the default Fluidd theme.

`./install_klipperscreen_theme.sh --uninstall` removes the theme and the Tektur font and switches KlipperScreen back to `material-dark`. The screen settings the theme wrote to `KlipperScreen.conf` (language, `small` font, blanking off) stay — change them in Settings on the KlipperScreen screen.

KlipperScreen itself (the `~/KlipperScreen` repository, the `~/.KlipperScreen-env` environment, the service), which the installer installs since 1.13, is not removed by the installer.

`./install_autopa.sh --uninstall` removes the `[update_manager autopa]` block from `moonraker.conf` and the `location /autopa/` block from the nginx site (a `.bak-<date>` copy is made first, nginx is checked with `nginx -t`), the `~/klipper/klippy/extras/autopa` symlink (a foreign directory or symlink is left alone) and the `[autopa]` section from `printer.cfg`, then restarts Moonraker and Klipper. The code itself (`~/autopa`) and numpy in `klippy-env` stay: `rm -rf ~/autopa` and `~/klippy-env/bin/pip uninstall -y numpy` if you no longer need them.

`./install_alps_display.sh --uninstall` comments out `[include alps_display.cfg]` in `printer.cfg` and deletes the `alps_display.cfg` file if the script created it (a foreign file with the same name is left alone), it also removes the «ALPS» item from the KlipperScreen main menu (`KlipperScreen.conf`, its own block only; KlipperScreen is restarted when the service is installed) and restarts Klipper. The `reference_tare_counts` value written by `LOAD_CELL_CALIBRATE` through `SAVE_CONFIG` stays in the `SAVE_CONFIG` block of `printer.cfg`.
