# Установщик VOSTOK

🇷🇺 Русский | [🇬🇧 English](README.en.md)

Скрипты, которые разворачивают VOSTOK на чистой системе по гайду [💾 Прошивка электроники](https://k3d.tech/vostok/manual/electronics/firmware/) и потом обновляют Klipper и прошивки плат одной кнопкой в Fluidd.

> ⚠️ Установщик прошивает платы и просит вручную переключать джамперы и кабели. Читайте подсказки на каждом шаге. Без `--dry-run` он меняет систему: ставит пакеты, службы и прошивки.

## Быстрый старт

Нужны Debian-подобная система (Armbian, Raspberry Pi OS, BTT Pi и т. п.), обычный пользователь с `sudo`, интернет и платы, подключённые по USB.

```bash
git clone https://github.com/ejcom/vostok-installer.git
cd vostok-installer
```

```bash
./install_vostok.sh --dry-run   # показать все шаги, ничего не меняя (по желанию)
```

```bash
./install_vostok.sh             # установка: ответьте на вопросы и следуйте подсказкам
```

```bash
./vostok_menu.sh                # то же в виде полноэкранного меню (whiptail, ru/en): [docs/menu.md](docs/menu.md)
```

Установщик сам определит платы, поставит ПО и KlipperScreen для сенсорного экрана, прошьёт платы, соберёт конфиг принтера, поставит кнопку обновления и темы Fluidd и KlipperScreen (без экрана — `--skip-klipperscreen`). После установки сверьте `electronics_*.cfg` со своей проводкой и проверьте термисторы голов ([подробнее](docs/install.md)). Каталог `vostok-installer` должен остаться на месте: кнопка обновления запускает скрипты из него. Конфигурацию принтера (`printer.cfg`, `printer_base.cfg`, `electronics_*.cfg`) установщик скачивает из репозитория автора [vostok_configuration](https://github.com/dmitry-sorkin/vostok_configuration) (ветка `main`); свой каталог — `VOSTOK_CFG_LOCAL=/путь` ([подробнее](docs/install.md)).

По желанию — стандартная конфигурация K3D VOSTOK 9.5 одной командой, без вопросов (Octopus Pro v1.1 H723, 2× Fysetc H36 v1.3 по CAN, конфиг из репозитория автора); выберите по числу датчиков ALPS:

```bash
./install_vostok.sh -y --main octopus-pro-h723 --heads v1.3 --alps 0 --config-source standard   # без ALPS, как в стоке
```

```bash
./install_vostok.sh -y --main octopus-pro-h723 --heads v1.3 --alps 2 --config-source standard   # с двумя датчиками ALPS
```

Эти две команды отличаются только датчиками ALPS (`--alps 2` прошивает оба и добавляет в `printer.cfg` секции `[mcu alps]` и `[mcu alps_t1]`, первым подключайте датчик левой головы). `-y` отвечает на все вопросы установщика, но пароль `sudo` и Enter на шагах с платами (перевести в DFU, выйти из DFU и отключить USB) — по-прежнему вручную. Если ваша сборка отличается от стока (другие платы, драйверы, подогрев термокамеры), запускайте установщик с вопросами или добавьте нужные опции из раздела [Установка](docs/install.md).

По желанию (только при датчиках ALPS): AutoPA — автоматическая калибровка Pressure Advance, и показания веса датчиков в секции датчиков Fluidd и KlipperScreen (подпись «°C» зашита во фронтах) — флаги `--autopa` / `--alps-display` при установке, команды `./install_autopa.sh` / `./install_alps_display.sh` на готовом принтере или пункты меню „Темы и сервисы“ ([подробнее](docs/autopa.md)). Калибровка датчиков весом известной массы — `./calibrate_alps.sh` или пункт меню ([docs/alps-calibration.md](docs/alps-calibration.md)).

Главные платы: Octopus Pro (H723 — проверена; F446, F429), Manta M8P (v2.0 — проверена), Fysetc Spider, FLY-C8, Octopus (не Pro) и Max EZ, Kraken, LDO Leviathan, FLY Super8 / Super8 Pro, MKS Monster8 V2; выбор — `--main <id>`, список — `./install_vostok.sh --list-boards`. ⚠️ Остальные платы пока **не проверены на железе**; список непроверенного: [docs/hardware.md](docs/hardware.md#главные-платы).

## Содержание

| Раздел | О чём |
|---|---|
| [Платы и состав репозитория](docs/hardware.md) | какие платы поддерживаются (реестр плат), что лежит в репозитории |
| [Распиновка плат](pinouts/README.md) | картинки pinout по платам, источники, как добавить |
| [Требования и проверки](docs/requirements.md) | что проверяет скрипт перед установкой |
| [Установка](docs/install.md) | запуск, этапы установщика, опции `install_vostok.sh` |
| [Полноэкранное меню](docs/menu.md) | `vostok_menu.sh`: установка, прошивка, темы и диагностика в виде меню (ru/en) |
| [Настройка конфига](docs/configure.md) | `configure_vostok.sh` отдельно от установки; полное описание: [CONFIGURATOR.md](CONFIGURATOR.md) |
| [Тема Fluidd и KlipperScreen](docs/theme.md) | оформление Fluidd и сенсорного экрана в стиле K3D VOSTOK |
| [AutoPA и показания ALPS](docs/autopa.md) | по желанию при датчиках ALPS: AutoPA — автоматическая калибровка Pressure Advance, и вес на датчиках в секции датчиков Fluidd и KlipperScreen |
| [Калибровка датчиков ALPS](docs/alps-calibration.md) | `calibrate_alps.sh`: `counts_per_gram`/`reference_tare_counts` весом известной массы (весы на столе или груз на блоке) |
| [Кнопка обновления](docs/update-button.md) | обновление Klipper и прошивок плат из Fluidd |
| [Если прошивка не удалась](docs/troubleshooting.md) | повтор, DFU, CAN, ручная прошивка |
| [Параметры сборки прошивок](docs/build-configs.md) | `configs/`, `devices.tsv` |
| [Что проверено](docs/tested.md) | что проверено на железе, что нет |
| [Удаление](docs/uninstall.md) | как убрать кнопку и тему |
| [История изменений](CHANGELOG.md) | что нового в каждой версии |

## Авторы

- **Установщик** — Дмитрий Костенко ([ejcom/vostok-installer](https://github.com/ejcom/vostok-installer)).
- **Принтер VOSTOK** — проект Дмитрия Соркина: сайт [k3d.tech/vostok](https://k3d.tech/vostok/); установка выполняется по его гайду [Прошивка электроники](https://k3d.tech/vostok/manual/electronics/firmware/), конфигурация принтера берётся из его репозитория [vostok_configuration](https://github.com/dmitry-sorkin/vostok_configuration).

## Лицензия

Код и документация — [MIT](LICENSE). Исключения:

- картинки распиновки (`pinouts/`) принадлежат производителям плат и лежат здесь с указанием источника; лицензии в их репозиториях не указаны (см. [`pinouts/SOURCES.tsv`](pinouts/SOURCES.tsv));
- шрифт Tektur (`klipperscreen-theme/fonts/`) — SIL Open Font License 1.1 (см. `OFL.txt` рядом с ним);
- `configs/*.config` и `templates/*.cfg` — производные от конфигов Klipper и vostok_configuration; на них распространяются лицензии исходных репозиториев.
- AutoPA (ставит `install_autopa.sh`) — сторонний проект [G0BL1N/autopa](https://github.com/G0BL1N/autopa) под лицензией AGPL-3.0: его код не входит в установщик, скрипт только клонирует репозиторий в `~/autopa`. Шаблон `templates/alps_display.cfg` сделан по мотивам конфигурации VOSTOK; модуль Klipper `extras/load_cell_sensor.py` (ставится симлинком `klippy/extras/load_cell_sensor.py`) — часть установщика, лицензия MIT.
