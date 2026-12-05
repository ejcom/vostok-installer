# AutoPA и показания ALPS

🇷🇺 Русский | [🇬🇧 English](autopa.en.md)

[← К оглавлению](../README.md)

Две необязательные добавки для принтера с датчиками ALPS — ставятся флагами `--autopa` и
`--alps-display` при установке, командами `./install_autopa.sh` и `./install_alps_display.sh`
на готовом принтере или пунктами меню „Темы и сервисы“ (появляются, когда в `printer.cfg` есть
`[mcu alps]`; добавили датчики позже — перезапустите меню, дерево строится один раз при старте).

## AutoPA

[AutoPA](https://github.com/G0BL1N/autopa) — сторонний проект сообщества (статус experimental,
лицензия AGPL-3.0): extra Klipper, которая калибрует Pressure Advance по тензодатчику, и
веб-интерфейс к ней. Код не входит в установщик: скрипт клонирует репозиторий в `~/autopa` и
запускает его штатный `install.sh` (stdin отключён, поэтому своих вопросов он не задаёт).

Требования: Klipper из гайда (форк), датчик — активная секция `[load_cell]` или `[load_cell_probe]`
(без неё установщик предупредит, но продолжит; `numpy` ставится в `klippy-env` самим `install.sh`,
для nginx нужен `sudo`). Если в nginx нет сайта с `location /websocket` (обычно это сайт Fluidd),
веб-интерфейс не настроится — установщик предупредит; g-code команды AutoPA работают и без него.

Что делает `install_autopa.sh`:

- клонирует `~/autopa` (занятый не-git каталог без `--force` — отказ) и запускает его `install.sh`:
  симлинк `~/klipper/klippy/extras/autopa`, `numpy` в `klippy-env`, блок `location /autopa/` в сайте
  nginx (marker-блок `# >>> autopa >>>`, копия `.autopa-bak`, проверка `nginx -t`, reload) и блок
  `[update_manager autopa]` в `moonraker.conf`;
- перезапускает Moonraker, чтобы компонент появился в Update Manager Fluidd;
- добавляет секцию `[autopa]` в `printer.cfg` (перед машинным блоком `#*#`, копия `.bak-<дата>`,
  если секции ещё нет) и перезапускает Klipper с ожиданием `ready`;
- не запустился — предложит убрать секцию и перезапустить (умолчание «да»); запустился — проверит,
  что объект `autopa` отвечает.

Веб-интерфейс: `http://<адрес принтера>/autopa/`. Обновление — кнопкой в Update Manager Fluidd
(репозиторий зарегистрирован `[update_manager autopa]`) или вручную: `git -C ~/autopa pull` и
повторный `./install_autopa.sh` (он идемпотентен: повторит `install.sh`, проверит секцию и
перезапустит Klipper).

Если Klipper переустановлен поверх (например, через KIAUH), симлинк `klippy/extras/autopa` пропадает,
и Klipper с секцией `[autopa]` не стартует: запустите `./install_autopa.sh` ещё раз — симлинк
вернётся, дальше всё на месте.

**IDEX с двумя датчиками.** AutoPA пишет на тот датчик, который тарировался последним (события
`LOAD_CELL_TARE`/`LOAD_CELL_CALIBRATE` переключают его). Перед калибровкой конкретной головы
выполните `LOAD_CELL_TARE LOAD_CELL=alps_t0` (левая) или `LOAD_CELL=alps_t1` (правая), затем
калибровку AutoPA. Если секций `[load_cell]` две, установщик напомнит об этом в итоге.

Удаление: `./install_autopa.sh --uninstall` убирает блок из `moonraker.conf`, блок из сайта nginx
(копия `.bak-<дата>`, `nginx -t`, reload), симлинк (только наш; чужой каталог не трогается) и секцию
`[autopa]` из `printer.cfg`, затем перезапускает Moonraker и Klipper. Код (`~/autopa`) и `numpy`
в `klippy-env` остаются: `rm -rf ~/autopa` и `~/klippy-env/bin/pip uninstall -y numpy`, если они
больше не нужны.

## Показания ALPS на экранах

`./install_alps_display.sh` делает вес датчиков ALPS (в граммах) видимым в **секции датчиков**
фронтов — рядом с температурами: карточка датчиков Fluidd и панель температуры KlipperScreen.
Ни Fluidd, ни KlipperScreen не умеют `[load_cell]`, поэтому вес отдаётся как «температура»:
пишется файл `alps_display.cfg` (шаблон `templates/alps_display.cfg`) — секции
`[static_pwm_clock …]`/`[load_cell alps_t0]` и `alps_t1` (по числу датчиков из `printer.cfg`),
обёртки `[temperature_sensor alps_t0]` с `sensor_type: load_cell_sensor` и макрос `ALPS_TARE`,
подключается `[include alps_display.cfg]`, а в `klippy/extras/` симлинком ставится модуль
Klipper `load_cell_sensor.py` (файл из каталога `extras/` установщика; каталог Klipper —
`--klipper-dir`, по умолчанию `~/klipper`). Модуль раз в полсекунды читает `force_g` источника
и отдаёт его как значение датчика. Klipper перезапускается с проверкой `ready` и вопросом
отката.

Во фронтах значение подписано «°C» — этот текст зашит в самих Fluidd и KlipperScreen, поменять
его нельзя: «Alps T0 25.3°C» = 25.3 грамма, «-273.2°C» = нет данных (датчик не откалиброван
или не тарирован — см. «Тарировка»). График температуры общий: кривая веса делит ось с
температурами (в KlipperScreen ось 0…max_temp), поэтому `min_temp`/`max_temp` этим сенсорам
не задавайте — они игнорируются, а «-273.2» сжимает график, пока калибровки нет. Спрятать
датчик из секции: во Fluidd — настройки карточки температуры, в KlipperScreen — `hidden_sensors`
в секции `[printer <имя>]` `KlipperScreen.conf`.

Если Klipper переустановлен поверх (например, через KIAUH), симлинк
`klippy/extras/load_cell_sensor.py` пропадает, и Klipper с секциями
`sensor_type: load_cell_sensor` не стартует («Unable to load module 'load_cell_sensor'»):
запустите `./install_alps_display.sh` ещё раз — симлинк вернётся, дальше всё на месте.

**Показания и зонд вместе.** На одном датчике `[load_cell]` и `[load_cell_probe]` вместе не
работают (пины SPI/DataReady делить нельзя), поэтому источник выбирается сам: если зонд включён
на плате датчика, свой `[load_cell]` не пишется — вес берётся из зонда (`load_cell_probe:
True`); иначе пишется обычный `[load_cell]`. Если `[load_cell]` уже определены в конфиге
вручную — блоки датчиков не дублируются, ставятся только обёртки (и включающая секция, и
макрос, если их ещё нет). Для показаний из зонда в его секции нужны `counts_per_gram` **и**
`reference_tare_counts`, иначе «-273.2». Конфликты пинов с другим конфигом — список и вопрос.

Повторный запуск приводит `alps_display.cfg` к актуальному шаблону (прежний — копия
`.bak-<дата>`); если файл уже совпадает — «файл уже актуален», без записи. Блок `SAVE_CONFIG`
внутри файла (если его туда перенести вручную) переживает переписывание. Чужой
`alps_display.cfg` без `--force` не перезаписывается. В пользовательскую часть
`KlipperScreen.conf` (до машинного блока `#~#`) добавляется пункт главного меню
«ALPS — обнулить датчики» (`ALPS_TARE`, с подтверждением; виден, только когда макрос
`ALPS_TARE` есть в конфиге — при показаниях только из зонда его нет); KlipperScreen
перезапускается сам.

### Тарировка

Нули у каждого датчика свои, поэтому в шаблоне `counts_per_gram`/`reference_tare_counts`
закомментированы — и не случайно: `SAVE_CONFIG` не сохраняет параметр, уже заданный во
включённом файле (ошибка «conflicts with included value»), так что с активным
`counts_per_gram` в `alps_display.cfg` калибровка через `SAVE_CONFIG` не работает. Три пути:

- `./calibrate_alps.sh` — мастер калибровки весом известной массы ([docs/alps-calibration.md](alps-calibration.md)):
  проведёт по шагам, для обеих голов и обоих способов (весы на столе / груз на блоке), сохранит
  через `SAVE_CONFIG` — предпочтительный путь;
- вручную: `LOAD_CELL_CALIBRATE LOAD_CELL=alps_t0` (и `alps_t1` для правой) — калибровка с известным
  грузом: `TARE`, `CALIBRATE GRAMS=…`, `ACCEPT`, `SAVE_CONFIG` — Klipper сам впишет
  `counts_per_gram` и `reference_tare_counts` в блок `SAVE_CONFIG` файла `printer.cfg`
  (не этого файла!);
- `ALPS_TARE` — обнулить без грузов: тарировка живёт до перезапуска Klipper, но сам он
  показаний не включает — без калибровки (`counts_per_gram` + `reference_tare_counts`)
  во фронтах остаётся -273.2. Число из ответа `LOAD_CELL_TARE` впишите в `printer.cfg` **после**
  `[include alps_display.cfg]` (переопределение — «последний выигрывает», строку `sensor_type`
  повторять нельзя):

      [load_cell alps_t0]
      counts_per_gram: 138
      reference_tare_counts: <число>

При двух датчиках датчик AutoPA — последний тарированный: перед калибровкой конкретной головы
выполните `LOAD_CELL_TARE LOAD_CELL=alps_t0` или `alps_t1` (установщик напоминает об этом
в итоге).

Удаление: `./install_alps_display.sh --uninstall` закомментирует `[include alps_display.cfg]`,
удалит наш файл, уберёт пункт меню KlipperScreen (только свой блок), записи секций нашего
файла из блока `SAVE_CONFIG` `printer.cfg` (без этого Klipper не стартует: у записи без секции
остаются только калибровочные параметры) и симлинк `klippy/extras/load_cell_sensor.py` (только
наш; чужой файл или симлинк не трогается), затем перезапустит Klipper (и KlipperScreen, если
менял его конфиг). Прочие записи `SAVE_CONFIG` (например, `bed_mesh`) не трогаются.

Пункты меню «AutoPA» и «Показания ALPS» в „Темы и сервисы“ видны только при `[mcu alps]` в
`printer.cfg`: если пунктов нет, а датчики подключены — перезапустите меню (дерево строится при
старте).
