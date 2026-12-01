"""Слой «вопросы окнами»: на время этапа подменяет ui.ask_yn/ask_choice/confirm/pause_hw.

Оригинальные функции ui не меняются: подмена активна только внутри routed() (в меню), консольные
команды и golden-эталоны не затронуты. Контракт возврата — как у оригиналов: ask_choice возвращает
ИСХОДНОЕ значение варианта (потоки сравнивают ответ со строкой варианта), перевод — только для
показа. Семантика -y (ui.opts.yes) и dry-run для pause_hw сохранены; при английском тексты проходят
через prompt_tr.translate (translate_ru вызывается вызывающим: он решает, нужен ли перевод).

Esc в окне - «отмена», поэтому там, где «по умолчанию» опасно, Esc отвечает безопасно:
ask_yn - «Нет» (даже если консольное умолчание «да»); пауза DFU с пропуском - «Пропустить DFU»;
меню повтора прошивки - последний пункт («Прервать установку»). На прочих вопросах Esc = умолчание.
"""
from __future__ import annotations

import contextlib
import sys
from typing import Callable, Iterator, List, Optional, Sequence

from .. import ui
from .whiptail import Backend

TranslateFn = Callable[[str], str]

# Последний пункт меню повтора прошивки (flashing.MENU_*): Esc в таком окне выбирает его
ABORT_OPTION = "Прервать установку"


def translate_en(text: str) -> str:
    """Переводчик для routed(): при английском - prompt_tr.translate, при русском - как есть."""
    from . import i18n as _i18n, prompt_tr
    if _i18n.lang() == "en":
        return prompt_tr.translate(text)
    return text


@contextlib.contextmanager
def routed(backend: Backend, translate: Optional[TranslateFn] = None) -> Iterator[None]:
    """Показывать вопросы потоков окнами backend'а; translate=None или возвращает ту же строку - по-русски."""
    tr: TranslateFn = translate or (lambda s: s)
    saved = (ui.ask_yn, ui.ask_choice, ui.confirm, ui.pause_hw, ui.have_tty, ui.need_tty)

    def ask_yn(q: str, default: str = "n") -> bool:
        if ui.opts.yes:
            return default == "y"
        ans = backend.yesno("", tr(q), default_yes=(default == "y"),
                            yes=ui_tr("btn.yes"), no=ui_tr("btn.no"))
        if ans is None:                       # Esc - «отмена»: безопасный ответ «Нет»,
            return False                      # даже если консольное умолчание «да»
        return ans

    def ask_choice(q: str, default: str, options: Sequence[str]) -> str:
        if ui.opts.yes:
            return default
        opts: List[str] = list(options)
        if default not in opts:
            default = opts[0]
        items = [(opt, tr(opt)) for opt in opts]
        ans = backend.menu("", tr(q), items, default=default,
                           ok=ui_tr("btn.ok"), cancel=ui_tr("btn.back"))
        if ans is None:                       # Esc: в меню повтора - «Прервать установку»,
            if opts and opts[-1] == ABORT_OPTION:
                return opts[-1]
            return default                    # иначе - значение по умолчанию
        return ans                            # исходное значение варианта (с ним сравнивает поток)

    def confirm(q: str, need: bool = True) -> bool:
        if ui.opts.yes:
            return True
        ans = backend.yesno("", tr(q), default_yes=False,
                            yes=ui_tr("btn.yes"), no=ui_tr("btn.no"))
        return bool(ans)

    def pause_hw(msg: str, allow_skip: bool = False) -> str:
        # как в оригинале: строка >>> msg в консоль (там видно) и запись в журнал
        _, _, yellow, off = ui._colors()
        sys.stdout.write("\n%s>>> %s%s\n" % (yellow, tr(msg), off))
        sys.stdout.flush()
        ui.log("ЖДЁМ ПОЛЬЗОВАТЕЛЯ: " + msg)
        if ui.opts.dry_run:
            ui.info("[dry-run] ожидание Enter")
            return ""
        if allow_skip:
            ans = backend.yesno("", tr(msg), default_yes=True,
                                yes=ui_tr("btn.done"), no=ui_tr("btn.skip_dfu"))
            if ans is None:                   # Esc - «отмена» входа в DFU: пропустить плату
                return "s"
            return "" if ans else "s"         # Готово -> как Enter, «Пропустить DFU» -> s
        backend.msgbox("", tr(msg), ok=ui_tr("btn.done"))
        return ""

    def ui_tr(key: str) -> str:
        from . import i18n
        return i18n.tr(key)

    ui.ask_yn, ui.ask_choice, ui.confirm, ui.pause_hw = ask_yn, ask_choice, confirm, pause_hw
    ui.have_tty = lambda: True                    # этап идёт из меню: вопросы показываются окнами
    ui.need_tty = lambda: None
    try:
        yield
    finally:
        (ui.ask_yn, ui.ask_choice, ui.confirm, ui.pause_hw, ui.have_tty, ui.need_tty) = saved
