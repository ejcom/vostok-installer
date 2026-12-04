# Удаление

🇷🇺 Русский | [🇬🇧 English](uninstall.en.md)

[← К оглавлению](../README.md)

`./install_fluidd_button.sh --uninstall` убирает сервис, drop-in Moonraker и sudoers-правило.

`./install_fluidd_theme.sh --uninstall` удаляет пресет и файлы темы и возвращает тему Fluidd по умолчанию.

`./install_klipperscreen_theme.sh --uninstall` удаляет тему и шрифт Tektur и возвращает в KlipperScreen тему `material-dark`. Настройки экрана, которые тема записала в `KlipperScreen.conf` (язык, шрифт `small`, отключённое гашение), остаются — их меняют в Настройки на экране KlipperScreen.

Сам KlipperScreen (репозиторий `~/KlipperScreen`, окружение `~/.KlipperScreen-env`, служба), который установщик ставит с версии 1.13, он не удаляет.

`./install_autopa.sh --uninstall` убирает блок `[update_manager autopa]` из `moonraker.conf` и блок `location /autopa/` из сайта nginx (перед правкой копия `.bak-<дата>`, nginx проверяется `nginx -t`), симлинк `~/klipper/klippy/extras/autopa` (чужой каталог или симлинк не трогается) и секцию `[autopa]` из `printer.cfg`, затем перезапускает Moonraker и Klipper. Сам код (`~/autopa`) и numpy в `klippy-env` остаются: `rm -rf ~/autopa` и `~/klippy-env/bin/pip uninstall -y numpy`, если они больше не нужны.

`./install_alps_display.sh --uninstall` закомментирует `[include alps_display.cfg]` в `printer.cfg` и удаляет файл `alps_display.cfg`, если он создан скриптом (чужой файл с тем же именем не трогается), затем убирает пункт «ALPS» из меню KlipperScreen (`KlipperScreen.conf`, только свой блок; KlipperScreen перезапускается при установленной службе), симлинк `klippy/extras/load_cell_sensor.py` (только наш; чужой не трогается) и записи секций нашего файла из блока `SAVE_CONFIG` `printer.cfg` — без этого Klipper после удаления не стартует («Option 'sensor_type' must be specified»: у записи без секции остаются только калибровочные параметры). Прочие записи `SAVE_CONFIG` не трогаются. Затем перезапускает Klipper.
