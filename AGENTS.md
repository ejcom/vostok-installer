# AGENTS.md

This file provides guidance to coding agents (Claude Code, Codex) when working with code in this repository.

## Что это

Установщик VOSTOK: разворачивает принтер K3D VOSTOK на чистой Debian-подобной системе по гайду [Прошивка электроники](https://k3d.tech/vostok/manual/electronics/firmware/) и ставит кнопку обновления Klipper и прошивок плат в Fluidd. Сам репозиторий конфигов принтера **не содержит**: конфигурация (`printer.cfg`, `printer_base.cfg`, `electronics_*.cfg`, `user_configs/`, `chamber_heater.cfg`) берётся из клона [dmitry-sorkin/vostok_configuration](https://github.com/dmitry-sorkin/vostok_configuration).

Источник конфигов (`vostok/configurator.py`, `local_cfg_root`): по умолчанию конфигурация скачивается архивом `main` из репозитория автора dmitry-sorkin/vostok_configuration (URL `cfg_tarball`) — автор дорабатывает конфигурации, локальный клон может отставать. `VOSTOK_CFG_LOCAL=auto`/`0`/`no`/`off` (и незаданная переменная) — то же самое (клоны-соседи больше не подхватываются автоматически); `VOSTOK_CFG_LOCAL=<путь>` — свой каталог (форк, PR, оффлайн), в нём должны быть `printer.cfg` и `printer_base.cfg`; `VOSTOK_CFG_TARBALL` — свой адрес архива.

## Стек

- Python 3.8+, только stdlib; работает и на системном Python (Debian 11 — 3.9).
- `*.sh` — тонкие обёртки: `PYTHONPATH=<каталог скрипта> python3 -m vostok <install|update|configure|button|theme|ks-theme|autopa|alps-display|alps-calibrate|menu>`.
- Внешние программы в рантайме: apt, git, dfu-util, gcc-arm-none-eabi, make, systemctl, katapult `flashtool.py`, pyserial; для меню (`vostok/menu/`) — `whiptail` или `dialog`.
- Golden-прогон требует systemd, Debian-подобную ОС и не-root (`tests/golden_runner.py`).

## Структура репозитория

```
install_vostok.sh            # Первичная установка: ПО (KIAUH/Klipper/Moonraker/Fluidd, katapult, KlipperScreen), темы, прошивка плат, конфигурация. Конфиги скачиваются из main автора или берутся из VOSTOK_CFG_LOCAL.
configure_vostok.sh          # Настройка конфига отдельно от установки (electronics_*.cfg, [mcu], модули).
update_klipper_mcu.sh        # Обновление Klipper и перепрошивка MCU (USB и CAN) через katapult; его же запускает кнопка Fluidd.
install_fluidd_button.sh     # Сервис mcu-update для меню питания Fluidd.
install_fluidd_theme.sh      # Тема Fluidd в стиле K3D VOSTOK.
install_klipperscreen_theme.sh  # Тема KlipperScreen.
install_autopa.sh            # AutoPA: клон G0BL1N/autopa, секция [autopa] и рестарт Klipper (при ALPS).
install_alps_display.sh      # Показания ALPS: alps_display.cfg из templates/, [include] в printer.cfg и
                             # симлинк extras/load_cell_sensor.py в klippy/extras (при ALPS).
calibrate_alps.sh            # Калибровка ALPS весом известной массы: LOAD_CELL_CALIBRATE -> SAVE_CONFIG
                             # делает Klipper; мастер ведёт по шагам (весы на столе / груз на блоке).
vostok_menu.sh               # Полноэкранное меню установщика (whiptail/dialog): мастера, прошивка, темы, диагностика; ru/en.
mcu-update.service.in        # Шаблон systemd-юнита кнопки (@SCRIPT@, @USER@, @HOME@, @PRINTER_DATA@, @FLASH_ARGS@).
vostok/                      # Вся логика на Python: `python3 -m vostok <install|update|configure|button|theme|ks-theme|alps-calibrate|menu>`.
vostok/menu/                 # Меню: окна (whiptail/dialog), i18n ru/en, мастера, перевод вопросов установщика (prompt_tr.py).
boards/                      # Реестр плат (*.board: чип, пины CAN, VERIFIED, PINOUT, TEMPLATE, алиасы).
configs/                     # Конфиги сборки Klipper и katapult (configs/katapult/); менять через tools/gen_configs.py.
templates/                   # Генератор конфига электроники: пустой шаблон, пресеты плат (boards/), драйверы (drivers/); шаблон показаний ALPS (alps_display.cfg).
extras/                      # Модуль Klipper load_cell_sensor.py (наш, MIT): вес ALPS как temperature_sensor; stdlib, без относительных импортов (грузится симлинком и тестами по пути).
tools/                       # gen_configs.py (конфиги сборки по реестру), gen_electronics.py (обёртка над vostok/electronics.py).
pinouts/                     # Картинки распиновки + SOURCES.tsv (источник, лицензия, sha256).
tests/                       # Юнит-тесты и golden-эталоны вывода (tests/golden/, tests/run_golden.sh).
docs/                        # Разделы документации (install, configure, hardware, ... - *.md и *.en.md).
README.md, README.en.md      # Быстрый старт и содержание.
CONFIGURATOR.md, CONFIGURATOR.en.md  # Полное описание конфигуратора.
CHANGELOG.md, CHANGELOG.en.md, VERSION  # История изменений и текущая версия.
```

## Как добавить плату

1. Файл `boards/<id>.board` (чип, роль, CAN, алиасы, поле `PINOUT`, пресет `TEMPLATE`).
2. Конфиги сборки: `tools/gen_configs.py --board <id>` (или `--force` — все).
3. Картинка распиновки `pinouts/<Производитель>/<Плата>/<ревизия>/pinout.*` + строка в `pinouts/SOURCES.tsv` (источник, коммит, лицензия, sha256; целостность проверяет `test_pinouts`). Источник пинов — официальный cfg производителя или лист с `pinouts/` (читать глазами, помечать «сверьте»); пины не выдумывать.
4. Пресет пинов главной платы — `templates/boards/main/<имя>.cfg` (поле `TEMPLATE` в `.board`); головы — `templates/boards/<имя>.cfg`.
5. Если у платы своё поле `DFU_HINT` — добавить его перевод в `vostok/menu/prompt_tr.py` (тест `test_menu_prompt_tr` проверяет полноту).
6. Проверить: `python3 -m unittest discover tests` и `tests/run_golden.sh`.

## Рабочие файлы (не в git)

`devices.tsv` (карта MCU → конфиг сборки), `firmware/` (+ `flashed.tsv` — журнал прошивок, им пользуются автопропуск и `--list`), `build/` — создаются на машине пользователя и лежат в `.gitignore`.

## Проверка

- Юнит-тесты: `python3 -m unittest discover tests` (~100 с, запускать в фоне; реальные `~/printer_data` и платы не трогаются).
- Golden-эталоны: `tests/run_golden.sh` (все), `--filter ШАБЛОН` (часть), `--show ИМЯ` (diff), `--update [ШАБЛОН]` — ПЕРЕСНЯТЬ, только осознанно после правки пользовательских текстов.
- Dry-run: `./install_vostok.sh --dry-run`, `./configure_vostok.sh --dry-run` — ничего не меняют; с `PRINTER_DATA=<временный каталог>` для конфигуратора.

## Конвенции

- Кодировка и язык: комментарии и документация — на русском, UTF-8.
- Каждый пользовательский документ существует в двух версиях — `*.md` (русский) и `*.en.md` (английский). Правки в одной переносятся на вторую **в том же коммите**, иначе версии разъедутся.
- Коммиты на русском, стиль: «Установщик: …», «Пресеты …», «Документация и версия …».
- Лицензия: MIT (`LICENSE`) — код и документация; исключения перечислены в README (картинки производителей, шрифт Tektur OFL, производные конфиги сборки).
- Версия: файл `VERSION` + запись в `CHANGELOG.md`/`CHANGELOG.en.md` (дата в заголовке); `-V`/`--version` читают `VERSION`.

## Язык ответов

Пользовательская документация, комментарии, обсуждения PR и issues — на русском. Отвечайте на русском, если не указано иное.
