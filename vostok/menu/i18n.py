"""Язык интерфейса меню (ru/en) и словарь строк.

tr(key) возвращает строку выбранного языка; если key - не ключ словаря (например, имя платы),
возвращается сам key, поэтому динамические подписи можно передавать как есть.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Mapping, Optional

from .. import VostokError

LANGS = ("ru", "en")

_STRINGS: Dict[str, Dict[str, str]] = {
    # --- ошибки (двуязычные, показываются до выбора языка)
    "err.no_tty": {"ru": "ОШИБКА: меню нужен терминал - запустите vostok_menu.sh в ssh или в консоли",
                   "en": "ERROR: the menu needs a terminal - run vostok_menu.sh via ssh or at a console"},
    "err.bad_term": {"ru": "ОШИБКА: терминал не умеет показывать окна (TERM пуст или dumb; проверьте ssh -t и эмулятор терминала)",
                     "en": "ERROR: the terminal cannot show dialogs (TERM is empty or dumb; check ssh -t and your terminal emulator)"},
    "err.no_backend": {"ru": "ОШИБКА: не найден ни whiptail, ни dialog. Установите: sudo apt install whiptail",
                       "en": "ERROR: neither whiptail nor dialog is installed. Run: sudo apt install whiptail"},
    "err.backend_hang": {"ru": "ОШИБКА: окно не ответило и было закрыто",
                         "en": "ERROR: the dialog hung and was killed"},
    "err.no_tty_open": {"ru": "нет терминала: %s", "en": "no terminal: %s"},
    "err.bad_lang": {"ru": "--lang: ru или en", "en": "--lang: ru or en"},
    # --- кнопки и общие слова
    "btn.ok": {"ru": "OK", "en": "OK"},
    "btn.back": {"ru": "Назад", "en": "Back"},
    "btn.exit": {"ru": "Выход", "en": "Exit"},
    "btn.yes": {"ru": "Да", "en": "Yes"},
    "btn.no": {"ru": "Нет", "en": "No"},
    "btn.done": {"ru": "Готово", "en": "Done"},
    "btn.skip_dfu": {"ru": "Пропустить DFU", "en": "Skip DFU"},
    "err.title": {"ru": "Ошибка", "en": "Error"},
    "c.unknown": {"ru": "неизвестно", "en": "unknown"},
    "lang.title": {"ru": "Выберите язык / Choose language", "en": "Выберите язык / Choose language"},
    "lang.ru": {"ru": "Русский", "en": "Русский"},
    "lang.en": {"ru": "English", "en": "English"},
    # --- главное меню
    "menu.root.title": {"ru": "Установщик VOSTOK", "en": "VOSTOK installer"},
    "menu.root.text": {"ru": "Выберите раздел:", "en": "Choose a section:"},
    "menu.install": {"ru": "Установка и конфигуратор", "en": "Install & configurator"},
    "menu.firmware": {"ru": "Прошивка и обновление", "en": "Firmware & update"},
    "menu.services": {"ru": "Темы и сервисы", "en": "Themes & services"},
    "menu.info": {"ru": "Информация и диагностика", "en": "Info & diagnostics"},
    "menu.settings": {"ru": "Настройки", "en": "Settings"},
    "menu.about": {"ru": "О программе", "en": "About"},
    # --- установка
    "menu.inst.title": {"ru": "Установка и конфигуратор", "en": "Install & configurator"},
    "menu.inst.wizard": {"ru": "Установка VOSTOK (мастер)", "en": "VOSTOK install wizard"},
    "menu.inst.configure": {"ru": "Настройка конфига принтера", "en": "Printer config setup"},
    "menu.inst.detect": {"ru": "Найденные платы и план", "en": "Detected boards & plan"},
    # --- прошивка
    "menu.fw.title": {"ru": "Прошивка и обновление", "en": "Firmware & update"},
    "menu.fw.update": {"ru": "Обновить Klipper и прошить MCU", "en": "Update Klipper & flash MCUs"},
    "menu.fw.reflash": {"ru": "Прошить плату заново", "en": "Reflash a board"},
    "menu.fw.checkcan": {"ru": "Проверка CAN (canbus_uuid)", "en": "CAN check (canbus_uuid)"},
    # --- темы и сервисы
    "menu.sv.title": {"ru": "Темы и сервисы", "en": "Themes & services"},
    "menu.sv.fluidd": {"ru": "Тема Fluidd", "en": "Fluidd theme"},
    "menu.sv.ks": {"ru": "Тема KlipperScreen", "en": "KlipperScreen theme"},
    "menu.sv.button": {"ru": "Кнопка обновления в Fluidd", "en": "Fluidd update button"},
    "menu.sv.autopa": {"ru": "AutoPA (калибровка PA по ALPS)", "en": "AutoPA (PA calibration via ALPS)"},
    "menu.sv.alpsdisp": {"ru": "Показания ALPS на экранах", "en": "ALPS readings on displays"},
    "menu.sv.alpscal": {"ru": "Калибровка датчиков ALPS", "en": "ALPS sensor calibration"},
    "wz.alpscal.text": {
        "ru": "Мастер проведёт по шагам: TARE без нагрузки, затем нагрузка ~1000 г"
              " (минимум ~610 г) и ввод её массы, ACCEPT и SAVE_CONFIG (Klipper перезапишет"
              " printer.cfg и перезапустится). Оси не двигаются.\n\n"
              "Собранный принтер: кухонные весы на столе, сопло опускается на чашу.\n"
              "Стенд: груз известной массы на нагревательный блок.\n\n"
              "После калибровки AutoPA пишет на последний откалиброванный датчик.",
        "en": "The wizard walks you through: TARE with no load, then a ~1000 g load"
              " (at least ~610 g) and entering its mass, ACCEPT and SAVE_CONFIG"
              " (Klipper will rewrite printer.cfg and restart). No axes are moved.\n\n"
              "Assembled printer: kitchen scales on the bed, the nozzle is lowered onto the pan.\n"
              "Bench: a known weight on the heater block.\n\n"
              "Afterwards AutoPA writes to the sensor calibrated last."},
    "wz.ask.cancelled": {"ru": "Ввод отменён", "en": "Input cancelled"},
    "menu.sv.restart": {"ru": "Перезапустить Klipper", "en": "Restart Klipper"},
    "sv.restart.text": {"ru": "Перезапустить службу klipper сейчас?", "en": "Restart the klipper service now?"},
    "sv.restart.title": {"ru": "Перезапуск Klipper", "en": "Klipper restart"},
    "sv.restart.done": {"ru": "klipper перезапущен", "en": "klipper restarted"},
    "sv.restart.fail": {"ru": "не удалось перезапустить klipper (нужен пароль sudo)",
                        "en": "failed to restart klipper (the sudo password is required)"},
    # --- информация
    "menu.info.title": {"ru": "Информация и диагностика", "en": "Info & diagnostics"},
    "menu.info.mcus": {"ru": "Подключённые MCU", "en": "Connected MCUs"},
    "menu.info.boards": {"ru": "Список плат реестра", "en": "Board registry"},
    "menu.info.state": {"ru": "devices.tsv и flashed.tsv", "en": "devices.tsv and flashed.tsv"},
    "menu.info.logs": {"ru": "Журналы", "en": "Logs"},
    "menu.info.pinouts": {"ru": "Распиновка плат", "en": "Board pinouts"},
    "menu.info.sys": {"ru": "Система", "en": "System info"},
    "diag.log.missing": {"ru": "журнала нет", "en": "no log file"},
    "diag.state.empty": {"ru": "файл пуст или отсутствует", "en": "file is empty or missing"},
    "pin.title": {"ru": "Распиновка: {label}", "en": "Pinout: {label}"},
    "pin.none": {"ru": "Листов нет. Документация: {doc}", "en": "No sheets. Documentation: {doc}"},
    "pin.doc_only": {"ru": "листа нет, есть гайд", "en": "no sheet, guide only"},
    "pin.note": {"ru": "В терминале картинки не отображаются: откройте файл или ссылку на этом или другом устройстве.",
                 "en": "Images cannot be shown in a terminal: open the file or the link on this or another device."},
    "sys.os": {"ru": "ОС", "en": "OS"},
    "sys.installer": {"ru": "каталог установщика", "en": "installer directory"},
    "sys.present": {"ru": "есть", "en": "present"},
    "sys.absent": {"ru": "нет", "en": "absent"},
    # --- статусы
    "st.installed": {"ru": "установлен", "en": "installed"},
    "st.partial": {"ru": "частично", "en": "partial"},
    "st.none": {"ru": "нет", "en": "not installed"},
    "st.enabled": {"ru": "включены", "en": "enabled"},
    "st.disabled": {"ru": "выключены", "en": "disabled"},
    "st.alpscal.ok": {"ru": "откалибровано: {n} из {m}", "en": "calibrated: {n} of {m}"},
    "st.alpscal.none": {"ru": "не откалиброваны", "en": "not calibrated"},
    "st.cfg_yes": {"ru": "printer.cfg есть", "en": "printer.cfg present"},
    "st.cfg_no": {"ru": "нет printer.cfg", "en": "no printer.cfg"},
    "st.theme_yes": {"ru": "установлена", "en": "installed"},
    "st.theme_no": {"ru": "не установлена", "en": "not installed"},
    "st.printing": {"ru": "идёт печать!", "en": "printing now!"},
    "st.mcuupd": {"ru": "обновление из Fluidd", "en": "update running from Fluidd"},
    "st.entries": {"ru": "записей: {n}", "en": "entries: {n}"},
    "st.nofile": {"ru": "файла нет", "en": "no file"},
    "st.sheets": {"ru": "плат с листами: {n}", "en": "boards with sheets: {n}"},
    "st.verified": {"ru": "проверена", "en": "verified"},
    "st.unverified": {"ru": "не проверена", "en": "unverified"},
    "st.bridge": {"ru": "мост USB-CAN", "en": "USB-CAN bridge"},
    # --- этап
    "stage.header": {"ru": "=== {title} ===  (Ctrl-C - прервать)", "en": "=== {title} ===  (Ctrl-C to interrupt)"},
    "stage.done": {"ru": "Готово", "en": "Done"},
    "stage.rc": {"ru": "Завершено с кодом {rc}", "en": "Finished with exit code {rc}"},
    "stage.aborted": {"ru": "Прервано (Ctrl-C)", "en": "Interrupted (Ctrl-C)"},
    "stage.no_output": {"ru": "(вывода нет)", "en": "(no output)"},
    "stage.open_log": {"ru": "Открыть журнал?", "en": "Open the log file?"},
    "stage.head_below": {"ru": "··· ниже — начало вывода ···", "en": "··· the start of the output continues below ···"},
    "stage.tail": {"ru": "··· последние строки вывода этапа ···", "en": "··· last lines of the stage output ···"},
    "stage.full_title": {"ru": "Вывод этапа перед вопросом", "en": "Stage output before the question"},
    # подсказка - одна строка: на низком терминале (40x12) в прокручиваемом окне всего 4 строки текста
    "stage.full_head": {"ru": "Esc или Tab → Enter — к вопросу.",
                        "en": "Esc or Tab → Enter — to the question."},
    # --- мастер установки
    "wz.ask": {"ru": "спросить по ходу работы", "en": "ask during the run"},
    "wz.main_board": {"ru": "Главная плата", "en": "Main board"},
    "wz.heads": {"ru": "Платы голов по CAN", "en": "CAN toolhead boards"},
    "wz.alps": {"ru": "Датчики ALPS по USB", "en": "ALPS sensors on USB"},
    "wz.alps.0": {"ru": "нет датчиков", "en": "none"},
    "wz.alps.1": {"ru": "один датчик", "en": "one sensor"},
    "wz.alps.2": {"ru": "два датчика", "en": "two sensors"},
    "wz.heads_flash": {"ru": "Прошивка плат голов", "en": "Toolhead flashing"},
    "wz.main_flash": {"ru": "Прошивка главной платы", "en": "Main board flashing"},
    "wz.alps_flash": {"ru": "Прошивка ALPS", "en": "ALPS flashing"},
    "wz.cfg_source": {"ru": "Источник конфига", "en": "Config source"},
    "wz.stages": {"ru": "Этапы установки", "en": "Install stages"},
    "wz.opts": {"ru": "Дополнительно", "en": "Extras"},
    "wz.heads.none": {"ru": "нет (пассивная плата)", "en": "none (a passive board)"},
    "wz.heads.dfu": {"ru": "На столе: DFU через USB (24 В и CAN не нужны)",
                     "en": "At the bench: DFU over USB (no 24 V or CAN needed)"},
    "wz.heads.can": {"ru": "Собранный принтер: по CAN (нужны 24 В и CAN-кабели)",
                     "en": "Assembled printer: over CAN (needs 24 V and CAN cables)"},
    "wz.main.dfu": {"ru": "katapult и Klipper сразу по DFU", "en": "katapult and Klipper in one DFU session"},
    "wz.main.kat": {"ru": "katapult по DFU, Klipper через katapult", "en": "katapult via DFU, then Klipper via katapult"},
    "wz.alps.dfu": {"ru": "katapult и Klipper сразу по DFU", "en": "katapult and Klipper in one DFU session"},
    "wz.alps.kat": {"ru": "katapult по DFU, Klipper через katapult", "en": "katapult via DFU, then Klipper via katapult"},
    "wz.cfg.standard": {"ru": "Стандартный: стоковый main (заменит вашу электронику)",
                        "en": "Standard: stock main (replaces your electronics)"},
    "wz.cfg.user": {"ru": "Пользовательские (user_configs)", "en": "User configs (user_configs)"},
    "wz.cfg.generate": {"ru": "Сгенерировать свой", "en": "Generate my own"},
    "wz.cfg.skip": {"ru": "Не трогать конфиг", "en": "Keep the config"},
    "wz.stage.soft": {"ru": "Пакеты и KIAUH/Klipper/Moonraker/Fluidd",
                      "en": "Packages and KIAUH/Klipper/Moonraker/Fluidd"},
    "wz.stage.ks": {"ru": "KlipperScreen (сенсорный экран)", "en": "KlipperScreen (touchscreen)"},
    "wz.stage.flash": {"ru": "Прошивка плат", "en": "Board flashing"},
    "wz.stage.config": {"ru": "Конфигурация принтера", "en": "Printer configuration"},
    "wz.stage.button": {"ru": "Кнопка обновления", "en": "Update button"},
    "wz.stage.theme": {"ru": "Темы", "en": "Themes"},
    "wz.stage.autopa": {"ru": "AutoPA — калибровка PA по датчику (сторонний)",
                        "en": "AutoPA — PA calibration (third-party)"},
    "wz.stage.alpsdisp": {"ru": "Показания ALPS в датчиках", "en": "ALPS readings in the sensors card"},
    "wz.opt.dry": {"ru": "Только показать план (dry-run)", "en": "Show the plan only (dry-run)"},
    "wz.opt.reflash": {"ru": "Перепрошить все платы заново (--reflash)", "en": "Reflash all boards (--reflash)"},
    "wz.opt.upgrade": {"ru": "apt upgrade перед установкой (--upgrade)", "en": "apt upgrade before install (--upgrade)"},
    "wz.summary": {"ru": "Сводка", "en": "Summary"},
    "wz.summary.cmd": {"ru": "Эквивалент в терминале:", "en": "Terminal equivalent:"},
    "wz.summary.sudo": {"ru": "Понадобится пароль sudo (его спросит консоль, не окно).",
                        "en": "The sudo password will be asked in the console, not in a dialog."},
    "wz.summary.stop": {"ru": "На время прошивки Klipper будет остановлен и запущен снова.",
                        "en": "Klipper will be stopped during flashing and started again."},
    "wz.run": {"ru": "Запустить?", "en": "Run?"},
    "wz.flash.which": {"ru": "Какие платы прошить", "en": "Which boards to flash"},
    "wz.flash.noheads": {"ru": "Платы голов не выбраны («нет»): прошивать будет нечего, но Klipper всё равно "
                              "будет остановлен и запущен снова. Продолжить?",
                         "en": "No toolhead boards selected (\"none\"): there is nothing to flash, but Klipper "
                               "will still be stopped and started again. Continue?"},
    "wz.flash.main": {"ru": "Только главная плата", "en": "Main board only"},
    "wz.flash.heads": {"ru": "Только платы голов", "en": "Toolhead boards only"},
    "wz.flash.alps": {"ru": "Только ALPS", "en": "ALPS only"},
    "wz.flash.all": {"ru": "Все платы", "en": "All boards"},
    "wz.upd.title": {"ru": "Обновление Klipper и прошивка MCU", "en": "Klipper update and MCU flashing"},
    "wz.upd.force": {"ru": "Перепрошить все MCU (--force-flash)", "en": "Reflash all MCUs (--force-flash)"},
    "wz.upd.git": {"ru": "Обновлять хост через git, не KIAUH (--git-update)", "en": "Update the host via git, not KIAUH (--git-update)"},
    "wz.upd.ignore": {"ru": "Не ждать Moonraker (--ignore-moonraker)", "en": "Do not wait for Moonraker (--ignore-moonraker)"},
    "wz.cfg.title": {"ru": "Настройка конфига", "en": "Config setup"},
    "wz.act.install": {"ru": "Установить", "en": "Install"},
    "wz.act.uninstall": {"ru": "Удалить", "en": "Uninstall"},
    "wz.act.macro": {"ru": "Установить + макрос MCU_UPDATE", "en": "Install + MCU_UPDATE macro"},
    "wz.run.title": {"ru": "Подтвердите запуск", "en": "Confirm"},
    "wz.confirm": {"ru": "Продолжить?", "en": "Continue?"},
    "wz.confirm.text": {"ru": "Проверьте параметры выше и подтвердите запуск.", "en": "Check the parameters above and confirm."},
    # --- настройки и о программе
    "set.lang": {"ru": "Язык", "en": "Language"},
    "set.title": {"ru": "Настройки", "en": "Settings"},
    "about.title": {"ru": "О программе", "en": "About"},
    "about.text": {"ru": "Установщик VOSTOK {version}\n"
                         "Автор установщика: Дмитрий Костенко\n"
                         "Репозиторий: {repo}\n"
                         "Принтер VOSTOK - проект Дмитрия Соркина: https://k3d.tech/vostok/\n"
                         "Гайд: {guide}\n"
                         "Окна: {backend}\nТерминал: {term}, {size}\nЯзык: {lang}\n"
                         "Настройки: {state}\n\n"
                         "Клавиши: стрелки и Enter - выбор, Esc или Tab-Tab-Enter - назад/выход, Ctrl-C - прервать.\n"
                         "В прокручиваемых окнах (итог, журнал): Tab к кнопке, затем Enter.",
                   "en": "VOSTOK installer {version}\n"
                         "Installer author: Dmitry Kostenko\n"
                         "Repository: {repo}\n"
                         "The VOSTOK printer is a project by Dmitry Sorkin: https://k3d.tech/vostok/\n"
                         "Guide: {guide}\n"
                         "Dialogs: {backend}\nTerminal: {term}, {size}\nLanguage: {lang}\n"
                         "Settings file: {state}\n\n"
                         "Keys: arrows and Enter - select, Esc or Tab-Tab-Enter - back/exit, Ctrl-C - interrupt.\n"
                         "In scrollable windows (result, log): Tab to the button, then Enter."},
    "err.usage.title": {"ru": "Не получилось", "en": "Failed"},
}

_current = {"lang": "ru"}


def normalize_lang(value: str) -> str:
    """«ru», «RU», «ru_RU.UTF-8» -> ru; «en»/«en_US» -> en; остальное - VostokError (двуязычное)."""
    low = (value or "").strip().lower()
    if low.startswith("ru"):
        return "ru"
    if low.startswith("en"):
        return "en"
    raise VostokError("%s / %s" % (_STRINGS["err.bad_lang"]["ru"], _STRINGS["err.bad_lang"]["en"]))



def set_lang(lang: str) -> None:
    """Выбрать язык для tr() (значение не из LANGS игнорируется)."""
    if lang in LANGS:
        _current["lang"] = lang


def lang() -> str:
    return _current["lang"]


def tr(key: str, **kw) -> str:
    """Строка выбранного языка; key - не ключ (имя платы, готовая строка) - сам key."""
    entry = _STRINGS.get(key)
    text = entry[_current["lang"]] if entry else key
    if kw:
        with_format = entry is not None
        try:
            return text.format(**kw) if with_format else text
        except (KeyError, IndexError, ValueError):
            return text
    return text


def tr2(key: str, **kw) -> str:
    """Обе языковые версии через \\n - для ошибок, которые показывают до выбора языка."""
    entry = _STRINGS.get(key)
    if not entry:
        return key
    parts = []
    for lg in LANGS:
        text = entry[lg]
        if kw:
            try:
                text = text.format(**kw)
            except (KeyError, IndexError, ValueError):
                pass
        if text not in parts:
            parts.append(text)
    return "\n".join(parts)


def auto_locale(environ: Optional[Mapping[str, str]] = None) -> str:
    """Язык по окружению: локаль ru* -> ru, иначе en (без учёта VOSTOK_UI_LANG)."""
    e = os.environ if environ is None else environ
    for name in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        val = e.get(name) or ""
        if val:
            return "ru" if val.lower().startswith("ru") else "en"
    return "en"


def state_path(environ: Optional[Mapping[str, str]] = None) -> Path:
    """Файл настроек: $XDG_CONFIG_HOME/vostok-installer/ui.json или ~/.config/..."""
    e = os.environ if environ is None else environ
    base = e.get("XDG_CONFIG_HOME") or os.path.join(e.get("HOME") or os.path.expanduser("~"), ".config")
    return Path(base) / "vostok-installer" / "ui.json"


def _read_state(environ: Optional[Mapping[str, str]] = None) -> Dict:
    try:
        with open(state_path(environ), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def saved_lang(environ: Optional[Mapping[str, str]] = None) -> str:
    """Сохранённый ранее язык («» - не сохранялся)."""
    val = _read_state(environ).get("lang")
    return val if val in LANGS else ""


def save_lang(value: str, environ: Optional[Mapping[str, str]] = None) -> None:
    """Сохранить язык (атомарно; ошибки записи молча - настройки не критичны)."""
    if value not in LANGS:
        return
    path = state_path(environ)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = str(path) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"lang": value}, f)
        os.replace(tmp, path)
    except OSError:
        pass
