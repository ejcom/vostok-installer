"""Точка входа команды menu: python3 -m vostok menu (обёртка vostok_menu.sh).

Порядок запуска: разбор опций (--help/-V работают всегда и ничего не пишут) -> проверка терминала
и бэкенда (whiptail/dialog) -> выбор языка (флаг > VOSTOK_UI_LANG > сохранённый > экран выбора) ->
цикл меню. Без терминала - двуязычная ошибка, код 2; без бэкенда - VostokError, код 1.
"""
from __future__ import annotations

import os
import sys
from typing import List, Optional, Sequence

from .. import VostokError
from ..configurator import installer_version
from . import i18n, term
from .whiptail import pick_backend

USAGE = """Использование: vostok_menu.sh [опции]

  --lang ru|en   язык меню (по умолчанию: сохранённый, затем VOSTOK_UI_LANG и окружение)
  -V, --version  показать версию установщика
  -h, --help     эта справка

Полноэкранное меню установщика: установка и конфигуратор, обновление Klipper и прошивка плат,
темы, диагностика. Нужны терминал (ssh или консоль) и whiptail - или dialog.
"""
USAGE_EN = """Usage: vostok_menu.sh [options]

  --lang ru|en   menu language (default: the saved one, then VOSTOK_UI_LANG and the environment)
  -V, --version  show the installer version
  -h, --help     this help

Full-screen installer menu: install and configurator, Klipper update and board flashing,
themes, diagnostics. Requires a terminal (ssh or console) and whiptail - or dialog.
"""


def _parse(argv: List[str]) -> Optional[str]:
    """Разбор опций; возвращает --lang или None. --help/-V обрабатываются здесь же (код 0)."""
    lang_flag = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--lang":
            if i + 1 >= len(argv):
                raise VostokError("--lang требует аргумент (ru|en) / --lang needs an argument (ru|en)")
            lang_flag = i18n.normalize_lang(argv[i + 1])
            i += 1
        elif a in ("-V", "--version"):
            print("VOSTOK installer %s" % installer_version())
            raise _Stop(0)
        elif a in ("-h", "--help"):
            sys.stdout.write(USAGE_EN if lang_flag == "en" else USAGE)
            raise _Stop(0)
        else:
            sys.stderr.write(USAGE_EN if lang_flag == "en" else USAGE)
            raise VostokError("неизвестная опция: %s / unknown option: %s" % (a, a))
        i += 1
    return lang_flag


class _Stop(Exception):
    """Успешное завершение разбора (--help/-V): код выхода. Локальный способ прервать parse."""

    def __init__(self, rc: int) -> None:
        super().__init__(str(rc))
        self.rc = rc


def _first_run_language(backend) -> None:
    """Язык не выбран ни флагом, ни окружением, ни настройками: спросить и сохранить."""
    auto = i18n.auto_locale()
    ans = backend.menu("", "Выберите язык / Choose language",
                       [("ru", "Русский"), ("en", "English")],
                       default=auto, ok="OK", cancel="OK")
    if ans:
        i18n.set_lang(ans)
        i18n.save_lang(ans)
    else:
        i18n.set_lang(auto)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Команда ``menu``: полноэкранное меню установщика."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        lang_flag = _parse(args)
    except _Stop as stop:
        return stop.rc
    problem = term.interactive_problem()
    if problem:
        sys.stderr.write(i18n.tr2(problem) + "\n")
        return 2
    state = term.TerminalState()
    state.open()
    try:
        backend = pick_backend(state, backtitle="VOSTOK installer %s" % installer_version())
        saved = i18n.saved_lang()
        lang = lang_flag or os.environ.get("VOSTOK_UI_LANG") or saved
        if lang:
            i18n.set_lang(i18n.normalize_lang(lang))
        else:
            _first_run_language(backend)
        from .app import run as app_run
        return app_run(backend, state)
    finally:
        state.restore()
        state.close()
