# Удаление

🇷🇺 Русский | [🇬🇧 English](uninstall.en.md)

[← К оглавлению](../README.md)

`./install_fluidd_button.sh --uninstall` убирает сервис, drop-in Moonraker и sudoers-правило.

`./install_fluidd_theme.sh --uninstall` удаляет пресет и файлы темы и возвращает тему Fluidd по умолчанию.

`./install_klipperscreen_theme.sh --uninstall` удаляет тему и шрифт Tektur и возвращает в KlipperScreen тему `material-dark`. Настройки экрана, которые тема записала в `KlipperScreen.conf` (язык, шрифт `small`, отключённое гашение), остаются — их меняют в Настройки на экране KlipperScreen.

Сам KlipperScreen (репозиторий `~/KlipperScreen`, окружение `~/.KlipperScreen-env`, служба), который установщик ставит с версии 1.13, он не удаляет.
