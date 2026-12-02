# Removal

[🇷🇺 Русский](uninstall.md) | 🇬🇧 English

[← Contents](../README.en.md)

`./install_fluidd_button.sh --uninstall` removes the service, the Moonraker drop-in and the sudoers rule.

`./install_fluidd_theme.sh --uninstall` removes the preset and theme files and restores the default Fluidd theme.

`./install_klipperscreen_theme.sh --uninstall` removes the theme and the Tektur font and switches KlipperScreen back to `material-dark`. The screen settings the theme wrote to `KlipperScreen.conf` (language, `small` font, blanking off) stay — change them in Settings on the KlipperScreen screen.

KlipperScreen itself (the `~/KlipperScreen` repository, the `~/.KlipperScreen-env` environment, the service), which the installer installs since 1.13, is not removed by the installer.
