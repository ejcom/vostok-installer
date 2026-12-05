"""Перевод вопросов и пауз установщика ru -> en (только в меню при английском языке).

Таблица = первый аргумент каждого из 58 вызовов ui.ask_yn/ask_choice/confirm/pause_hw в
vostok/{install,flashing,configurator,host,update,integrations,alps_extras}.py плюс варианты
ответов и подсказки входа в DFU (поле DFU_HINT реестра плат, константы flashing.py). Полноту
проверяет тест tests/test_menu_prompt_tr.py: новый вопрос в CLI без записи в таблицу ломает тест.
Захваченные части (%s) переводятся, только если сами есть в таблице (имена плат, serial и UUID
остаются как есть). Нет соответствия - строка возвращается без изменений.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Pattern, Tuple

# Вопросы-константы и варианты ответов: точное соответствие
EXACT: Dict[str, str] = {
    # --- вопросы
    "Сколько датчиков ALPS подключено по USB (0 - нет)?": "How many ALPS sensors are connected via USB (0 - none)?",
    "Какие драйверы стоят на плате?": "Which stepper drivers are installed on the board?",
    "Файл электроники (распиновка плат):": "Electronics file (board pinout):",
    "Откуда взять конфиг?": "Where should the config come from?",
    "Попробовать ещё раз?": "Try again?",
    "Проверить ещё раз?": "Check again?",
    "Это всё равно нужная плата, продолжить?": "This is still the right board - continue?",
    "Попробовать ещё раз (перевести в DFU нужную плату)?": "Try again (put the right board into DFU mode)?",
    "Как прошивать платы голов?": "How should the toolhead boards be flashed?",
    "Сейчас подано 24 В и платы подключены по CAN: проверить UUID на шине прямо сейчас?":
        "24 V is on and the boards are connected over CAN: check the UUIDs on the bus right now?",
    "Подключите CAN-кабелем обе платы голов вместе и нажмите Enter для проверки шины.":
        "Connect both toolhead boards together over CAN and press Enter to check the bus.",
    "Подключите обе платы голов вместе по CAN и нажмите Enter.":
        "Connect both toolhead boards together over CAN and press Enter.",
    "Главная плата:": "Main board:",
    "Платы голов:": "Toolhead boards:",
    "Продолжить с этим планом?": "Continue with this plan?",
    "Продолжить?": "Continue?",
    "Принять апстрим ветки: git reset --hard @{u}? Локальные коммиты будут удалены (список выше)":
        "Accept the branch upstream: git reset --hard @{u}? Local commits will be discarded (list above)",
    "Тип драйверов:": "Driver type:",
    # --- вопросы выбора компонентов ALPS (install.py) и отката (alps_extras.py)
    "Установить AutoPA — автоматическую калибровку Pressure Advance по тензодатчику ALPS (сторонний компонент, статус experimental)?":
        "Install AutoPA - automatic Pressure Advance calibration via the ALPS load cell (a third-party component, experimental)?",
    "Показывать вес с датчиков ALPS в секции датчиков Fluidd и KlipperScreen (подпись «°C» зашита во фронтах)?":
        "Show the weight from the ALPS sensors in the sensors card of Fluidd and KlipperScreen"
        " (the frontends hard-code the °C label)?",
    "Klipper не запустился с секцией [autopa]. Убрать секцию и перезапустить Klipper?":
        "Klipper did not start with the [autopa] section. Remove the section and restart Klipper?",
    "Klipper не запустился с alps_display.cfg. Отключить показания и перезапустить Klipper?":
        "Klipper did not start with alps_display.cfg. Disable the readings and restart Klipper?",
    # --- вопросы калибровки ALPS (alps_calibrate.py)
    "Как приложить известную нагрузку к датчику?":
        "How should the known load be applied to the sensor?",
    "Собранный принтер: кухонные весы на столе, сопло на чашу весов":
        "Assembled printer: kitchen scales on the bed, nozzle on the scale pan",
    "На столе (стенд): груз известной массы на нагревательном блоке":
        "At the bench: a known weight on the heater block",
    "Нагрузка, граммов:": "Load, grams:",
    "Нагрузка меньше 700 г: Klipper потребует отличия от нуля минимум на ~610 г. Продолжить?":
        "The load is below 700 g: Klipper requires at least ~610 g of difference from zero. Continue?",
    "В Klipper уже активен режим калибровки. Прервать его (ABORT) и начать заново?":
        "A calibration session is already active in Klipper. Abort it (ABORT) and start over?",
    "Ошибка калибровки. Что делать?": "Calibration failed. What should I do?",
    "Повторить замер (проверить нагрузку)": "Retry the measurement (check the load)",
    "Начать датчик заново": "Start the sensor over",
    "Прервать мастер": "Abort the wizard",
    "Сохранить калибровку в printer.cfg? SAVE_CONFIG перезапишет файл и перезапустит Klipper.":
        "Save the calibration to printer.cfg? SAVE_CONFIG will rewrite the file and restart Klipper.",
    # --- варианты меню повтора прошивки (flashing.MENU_*)
    "Повторить": "Retry",
    "Прошить katapult и Klipper сразу по DFU": "Flash katapult and Klipper in one DFU session",
    "Прошить заново через DFU (katapult), Klipper через katapult": "Redo via DFU (katapult), then Klipper via katapult",
    "Прошить Klipper напрямую по DFU (без katapult)": "Flash Klipper directly over DFU (no katapult)",
    "Пропустить эту плату": "Skip this board",
    "Прервать установку": "Abort the install",
    "Прошить только Klipper по DFU (katapult уже записан)": "Flash only Klipper over DFU (katapult is already flashed)",
    # --- варианты источника конфига (configurator.SRC_LBL_*)
    "Стандартный: стоковый main (заменит вашу электронику)": "Standard: stock main (replaces your electronics)",
    "Выбрать другой файл электроники?": "Choose another electronics file?",
    "Пользовательский (user_configs)": "User-made (user_configs)",
    "Сгенерировать свой конфиг": "Generate my own config",
    "Пропустить редактирование конфига": "Skip config editing",
    # --- варианты драйверов и прочее
    "Все драйверы одинаковые": "All drivers are the same",
    "Разные драйверы": "Different drivers",
    "нет (пассивная плата, например fly miniAB)": "none (a passive board, e.g. fly miniAB)",
    "На столе: katapult и Klipper по DFU через USB (24 В и CAN не нужны)":
        "At the bench: katapult and Klipper over DFU via USB (no 24 V or CAN needed)",
    "Собранный принтер: katapult по DFU, Klipper по CAN (нужны 24 В и CAN-кабели)":
        "Assembled printer: katapult via DFU, Klipper over CAN (needs 24 V and CAN cables)",
    "katapult и Klipper сразу по DFU (рекомендуется)": "katapult and Klipper in one DFU session (recommended)",
    "katapult по DFU, затем Klipper через katapult": "katapult via DFU, then Klipper via katapult",
    "Как прошивать ALPS?": "How should the ALPS sensors be flashed?",
    "BOOT + RESET, затем отпустите BOOT": "BOOT + RESET, then release BOOT",
    # --- моторы для вопроса «Драйвер %s:» (configurator.MOTOR_QUESTIONS) и модули (CFG_MODULES)
    "экструдера T0 (левая голова)": "T0 extruder (left toolhead)",
    "экструдера T1 (правая голова)": "T1 extruder (right toolhead)",
    "мотора X": "X motor",
    "мотора W (правая голова по X)": "W motor (right toolhead on X)",
    "левого мотора Y": "left Y motor",
    "правого мотора Y": "right Y motor",
    "мотора Z": "Z motor",
    "Подогрев термокамеры (Smart Chamber Heater)": "Chamber heating (Smart Chamber Heater)",
    # --- подсказки входа в DFU из кода (flashing.py)
    "джампер BOOT0 или кнопка BOOT, затем RESET": "the BOOT0 jumper or the BOOT button, then RESET",
    "поставьте джампер BOOT0 и нажмите RESET (после прошивки katapult джампер нужно будет снять)":
        "fit the BOOT0 jumper and press RESET (the jumper must be removed after flashing katapult)",
    "установите джампер на BOOT0, нажмите RESET (кнопка на плате)":
        "fit the jumper on BOOT0 and press RESET (the button on the board)",
    "переведите этот ALPS в режим DFU (BOOT + RESET, затем отпустить BOOT)":
        "put this ALPS into DFU mode (hold BOOT, press and release RESET, release BOOT)",
    # --- поле DFU_HINT реестра плат (boards/*.board); тест сверяет список с реестром
    "поставьте джампер BOOT0 и нажмите RESET (после прошивки джампер снять)":
        "fit the BOOT0 jumper and press RESET (remove the jumper after flashing)",
    "MCU стоит на одной плате с CB1/CM4, USB к нему внутренний: зажмите BOOT, нажмите RESET, отпустите BOOT":
        "the MCU shares the board with the CB1/CM4 and its USB is internal: hold BOOT, press RESET, release BOOT",
    "поставьте джампер BOOT0 (J75, рядом с USB-C) и нажмите RESET (после прошивки джампер снять)":
        "fit the BOOT0 jumper (J75, next to USB-C) and press RESET (remove it after flashing)",
    "зажмите кнопку BT0, нажмите RST, отпустите BT0": "hold the BT0 button, press RST, release BT0",
    "зажмите BOOT, нажмите RESET, отпустите BOOT (если питаете по USB-C, поставьте перемычку VUSB)":
        "hold BOOT, press RESET, release BOOT (when powering over USB-C, fit the VUSB jumper)",
    "зажмите BOOT0, нажмите RST, отпустите BOOT0": "hold BOOT0, press RST, release BOOT0",
    "по схеме на плате есть джампер BOOT0 и кнопка RESET: поставьте джампер BOOT0 и нажмите RESET (после прошивки "
    "джампер снять). Штатный загрузчик Mellow (32KiB) обновляется файлом firmware.bin на microSD и кнопкой RESET":
        "per the schematic the board has a BOOT0 jumper and a RESET button: fit the BOOT0 jumper and press RESET "
        "(remove the jumper after flashing). The stock Mellow bootloader (32KiB) is updated with the firmware.bin "
        "file on a microSD card and the RESET button",
    "поставьте перемычку на BOOT0, подключите USB-C, после прошивки снимите перемычку (на заводе уже стоит "
    "Katapult 1M: вход двойным нажатием RESET)":
        "fit the jumper on BOOT0, connect USB-C, remove the jumper after flashing (a Katapult 1M is factory-installed: "
        "enter it with a double RESET press)",
    "поставьте перемычку BT0 - 3.3V и нажмите RESET (после прошивки перемычку снять)":
        "fit the BT0 - 3.3V jumper and press RESET (remove the jumper after flashing)",
    "поставьте джампер BOOT0 до подключения USB, затем подключите кабель (место джампера - на рисунке в "
    "документации Mellow); после прошивки джампер снять":
        "fit the BOOT0 jumper before connecting USB, then plug the cable (the jumper location is in the Mellow "
        "documentation picture); remove the jumper after flashing",
    "переведите ALPS в режим DFU: BOOT + RESET, затем отпустите BOOT":
        "put the ALPS into DFU mode: BOOT + RESET, then release BOOT",
    "на хосте Mellow: sudo fly-flash -d c8 -u; иначе зажмите BOOT, нажмите RESET, отпустите BOOT. DIP-переключатели "
    "1 и 2 включены - USB MCU соединён с ARM-частью платы (внутренний USB), 3 и 4 - с разъёмом Type-C; группы 1,2 "
    "и 3,4 одновременно включать нельзя":
        "on a Mellow host: sudo fly-flash -d c8 -u; otherwise hold BOOT, press RESET, release BOOT. With DIP switches "
        "1 and 2 on, the USB MCU is wired to the ARM part of the board (internal USB); 3 and 4 - to the Type-C "
        "connector; do not enable groups 1,2 and 3,4 at the same time",
    "зажмите кнопку BOOT, нажмите RESET, отпустите BOOT (кнопки рядом с MCU)":
        "hold the BOOT button, press RESET, release BOOT (the buttons are next to the MCU)",
    "зажмите кнопку BOOT, нажмите RESET, отпустите BOOT": "hold the BOOT button, press RESET, release BOOT",
    "зажмите BOOT, нажмите RESET, отпустите BOOT": "hold BOOT, press RESET, release BOOT",
    "зажмите SW2 (BOOT), нажмите и отпустите SW1 (RESET), отпустите SW2":
        "hold SW2 (BOOT), press and release SW1 (RESET), release SW2",
    "зажмите BOOT, нажмите RESET, отпустите BOOT (на старых ревизиях - перемычка BOOT0 + RESET)":
        "hold BOOT, press RESET, release BOOT (on older revisions - the BOOT0 jumper + RESET)",
    "зажмите BOOT0 (кнопка S2), нажмите RESET (S1), отпустите BOOT0; после прошивки katapult стоковый загрузчик "
    "MKS (SD-карта, 48KiB) заменяется":
        "hold BOOT0 (the S2 button), press RESET (S1), release BOOT0; after flashing katapult replaces the stock MKS "
        "bootloader (SD card, 48KiB)",
}

# Шаблоны с %s/%d: "%s" -> любая часть, "%d" -> число; в английском - {0}, {1}...
# Захваченные части переводятся рекурсивно (подсказки DFU в скобках), остальное остаётся как есть.
PATTERNS: List[Tuple[str, str]] = [
    ("Платы голов по CAN (при их наличии %s станет мостом USB-CAN):",
     "CAN toolhead boards (if present, {0} becomes the USB-CAN bridge):"),
    ("Взять пины и параметры из %s?", "Take pins and parameters from {0}?"),
    ("Подключить дополнительный модуль: %s (%s)?", "Enable the extra module: {0} ({1})?"),
    ("Всё равно подключить %s (пины придётся поменять вручную)?",
     "Enable {0} anyway (the pins will need manual fixing)?"),
    ("%s: в katapult сразу несколько плат, какая нужна?",
     "{0}: several boards are in katapult mode - which one do you need?"),
    ("Переведите %s в DFU и нажмите Enter.", "Put {0} into DFU mode and press Enter."),
    ("%s: переведите плату в DFU (%s) и нажмите Enter. В один сеанс запишутся katapult (0x08000000) и Klipper "
     "(по адресу %s).",
     "{0}: put the board into DFU mode ({1}) and press Enter. katapult (0x08000000) and Klipper (at {2}) will be "
     "written in one session."),
    ("%s: переведите плату в DFU (%s) и нажмите Enter. Katapult в начале флеша не затрагивается; Klipper запишется "
     "по адресу %s.",
     "{0}: put the board into DFU mode ({1}) and press Enter. The katapult at the start of the flash is not touched; "
     "Klipper will be written at {2}."),
    ("Выйдите из режима DFU (снимите джампер BOOT0, если ставили; кнопки BOOT/BT0 отпустите) и отключите USB от %s. "
     "Дальше плата подключается только по CAN (она запустится от питания 24 В в принтере).",
     "Leave DFU mode (remove the BOOT0 jumper if you fitted it; release the BOOT/BT0 buttons) and unplug USB from "
     "{0}. From now on the board connects over CAN only (it will start from the printer's 24 V supply)."),
    ("Выйдите из режима DFU (снимите джампер BOOT0, если ставили; кнопки BOOT/BT0 отпустите) и нажмите RESET на %s. "
     "Если плата не запустилась, нажмите RESET ещё раз.",
     "Leave DFU mode (remove the BOOT0 jumper if you fitted it; release the BOOT/BT0 buttons) and press RESET on "
     "{0}. If the board did not start, press RESET again."),
    ("Отключите USB от %s. Дальше она будет подключена только по CAN.",
     "Unplug USB from {0}. From now on it connects over CAN only."),
    ("%s: подключите USB, переведите в DFU и нажмите Enter. DFU: %s.",
     "{0}: connect USB, put it into DFU mode and press Enter. DFU: {1}."),
    ("Подключите USB-кабелем ТОЛЬКО %s (CAN пока отключите): плату нужно перевести в DFU (%s).",
     "Connect ONLY {0} over USB (leave CAN disconnected for now): the board must be put into DFU mode ({1})."),
    ("Отключите USB, подключите CAN-кабелем ТОЛЬКО %s (вторую плату головы отключите), подайте питание и нажмите "
     "Enter.",
     "Unplug USB, connect ONLY {0} over CAN (disconnect the other toolhead board), power it up and press Enter."),
    ("Подключите CAN-кабелем ТОЛЬКО %s (вторую плату головы отключите) вместе с питанием платы и нажмите Enter.",
     "Connect ONLY {0} over CAN (disconnect the other toolhead board) together with the board power and press Enter."),
    ("%s: прошивка не удалась. Что делать?", "{0}: flashing failed. What should I do?"),
    ("Установить: sudo apt install %s?", "Install with sudo apt install {0}?"),
    ("В Fluidd уже выбрана другая тема (%s). Заменить на %s?",
     "Fluidd already uses another theme ({0}). Replace it with {1}?"),
    ("В KlipperScreen выбрана другая тема (%s). Заменить на %s?",
     "KlipperScreen already uses another theme ({0}). Replace it with {1}?"),
    ("Переключить %s на форк (локальная ветка будет заменена)?",
     "Switch {0} to the fork (the local branch will be replaced)?"),
    ("ALPS %s: найден %s, Klipper %s уже установлен. Пропустить прошивку?",
     "ALPS {0}: found {1}, Klipper {2} is already installed. Skip flashing?"),
    ("%s: обе платы на шине, Klipper %s уже установлен. Пропустить прошивку плат голов?",
     "{0}: both boards are on the bus, Klipper {1} is already installed. Skip toolhead flashing?"),
    ("%s: по записям прошлой установки на обеих платах Klipper %s (UUID %s, %s). Пропустить прошивку плат голов?",
     "{0}: the previous install recorded Klipper {1} on both boards (UUID {2}, {3}). Skip toolhead flashing?"),
    ("%s: найден %s, Klipper %s уже установлен. Пропустить прошивку?",
     "{0}: found {1}, Klipper {2} is already installed. Skip flashing?"),
    ("%s: мост на шине (%s), Klipper %s уже установлен. Пропустить прошивку?",
     "{0}: the bridge is on the bus ({1}), Klipper {2} is already installed. Skip flashing?"),
    ("На шине несколько устройств с Klipper. Отключите CAN-кабель от обеих плат голов (должен остаться только %s) "
     "и нажмите Enter.",
     "Several Klipper devices are on the bus. Disconnect the CAN cable from both toolhead boards (only {0} must "
     "remain) and press Enter."),
    ("Как прошить %s?", "How to flash {0}?"),
    ("В printer.cfg у [%s] другое значение (%s). Заменить на найденное на шине (%s)?",
     "printer.cfg has a different value for [{0}] ({1}). Replace it with the one found on the bus ({2})?"),
    ("Определим мост: отключите CAN-кабель от обеих плат голов (на шине должен остаться только %s) и нажмите Enter.",
     "Let us identify the bridge: disconnect the CAN cable from both toolhead boards (only {0} must remain on the "
     "bus) and press Enter."),
    ("Подключите к %s по CAN ТОЛЬКО левую голову %s (правую отключите) и нажмите Enter.",
     "Connect ONLY the left toolhead {1} to {0} over CAN (disconnect the right one) and press Enter."),
    ("Драйвер %s:", "Driver for the {0}:"),
    # калибровка ALPS (alps_calibrate.py): паузы и вопрос перекалибровки
    ("Снимите всю нагрузку с датчика %s (сопло и блок должны быть свободны).",
     "Remove all load from {0} (the nozzle and block must be free)."),
    ("Поставьте весы на стол под соплом %s и опустите сопло на чашу до %s г.",
     "Put the scales on the bed under the {0} nozzle and lower the nozzle onto the pan to {1} g."),
    ("Положите или подвесьте груз %s г на нагревательный блок %s (касается только блока).",
     "Place or hang a {0} g weight on the heater block of {1} (touching the block only)."),
    ("Counts/gram %s сильно отличается от типичных ~138. Откалибровать %s заново?",
     "Counts/gram {0} is far from the typical ~138. Calibrate {1} again?"),
    # подсказки после прошивки katapult (main_dfu_after_text и ей подобные)
    ("Снимите джампер BOOT0 с %s и ДВАЖДЫ быстро нажмите RESET (одиночный RESET после прошивки по DFU может не "
     "запустить katapult).",
     "Remove the BOOT0 jumper from {0} and press RESET TWICE quickly (a single RESET after DFU flashing may not "
     "start katapult)."),
    ("Верните джампер или перемычку входа в DFU в исходное положение и %s",
     "Return the DFU-entry jumper to its original position and {0}"),
    ("Отпустите кнопку входа в DFU и %s", "Release the DFU-entry button and {0}"),
    ("ДВАЖДЫ быстро нажмите RESET на %s (одиночный RESET после прошивки по DFU может не запустить katapult).",
     "Press RESET on {0} TWICE quickly (a single RESET after DFU flashing may not start katapult)."),
    # составное «метка: подсказка» (pause_hw("%s: %s")) - всегда последним
    ("%s: %s", "{0}: {1}"),
]


def _compile(ru: str) -> Pattern[str]:
    """Шаблон с %s/%d -> регэксп (полное совпадение строки)."""
    parts: List[str] = []
    i = 0
    while i < len(ru):
        if ru.startswith("%s", i):
            parts.append("(.+?)")
            i += 2
        elif ru.startswith("%d", i):
            parts.append(r"(\d+)")
            i += 2
        else:
            parts.append(re.escape(ru[i]))
            i += 1
    return re.compile("^" + "".join(parts) + "$", re.S)


_COMPILED: Optional[List[Tuple[Pattern[str], str]]] = None


def _patterns() -> List[Tuple[Pattern[str], str]]:
    global _COMPILED
    if _COMPILED is None:
        _COMPILED = [( _compile(ru), en) for ru, en in PATTERNS]
    return _COMPILED


def _brace_safe(text: str) -> str:
    """Захваченная часть может содержать фигурные скобки - экранировать для .format()."""
    return text.replace("{", "{{").replace("}", "}}")


def _group(g: str, depth: int) -> str:
    if g in EXACT:
        return EXACT[g]
    return translate(g, depth + 1)


def translate(text: str, _depth: int = 0) -> str:
    """Русский вопрос/подсказку -> английский; нет соответствия - как есть (имена плат, реестр)."""
    if not text or _depth > 3:
        return text
    if text in EXACT:
        return EXACT[text]
    for rx, en in _patterns():
        m = rx.match(text)
        if m:
            groups = tuple(_brace_safe(_group(g, _depth)) for g in m.groups())
            try:
                res = en.format(*groups)
            except (IndexError, ValueError):
                continue
            return res
    return text


def ru_templates() -> List[str]:
    """Русские шаблоны (для теста-стража полноты)."""
    return [ru for ru, _ in PATTERNS]
