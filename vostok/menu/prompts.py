"""Слой «вопросы окнами»: на время этапа подменяет ui.ask_yn/ask_choice/confirm/pause_hw.

Оригинальные функции ui не меняются: подмена активна только внутри routed() (в меню), консольные
команды и golden-эталоны не затронуты. Контракт возврата — как у оригиналов: ask_choice возвращает
ИСХОДНОЕ значение варианта (потоки сравнивают ответ со строкой варианта), перевод — только для
показа. Семантика -y (ui.opts.yes) и dry-run для pause_hw сохранены; при английском тексты проходят
через prompt_tr.translate (translate_ru вызывается вызывающим: он решает, нужен ли перевод).

Esc в окне - «отмена», поэтому там, где «по умолчанию» опасно, Esc отвечает безопасно:
ask_yn - «Нет» (даже если консольное умолчание «да»); пауза DFU с пропуском - «Пропустить DFU»;
меню повтора прошивки - последний пункт («Прервать установку»). На прочих вопросах Esc = умолчание.

Контекст этапа (StageContext от actions.run_stage): окна рисуются в альтернативном экране и на
время вопроса скрывают вывод этапа, который этот вывод объясняет (план установки, список конфликтов
пинов). Поэтому каждое окно получает заголовок этапа, а окно да/нет - ещё и последние строки
вывода этапа под вопросом; перед «критичными» вопросами (их текст ссылается на напечатанное выше)
сначала открывается прокручиваемое окно всего вывода. Без контекста (ctx=None) окна как раньше.
"""
from __future__ import annotations

import contextlib
import sys
from dataclasses import dataclass, field
from typing import Callable, Iterator, List, Optional, Sequence, Tuple

from .. import ui
from . import i18n
from .term import fit
from .whiptail import Backend, msg_box_size

TranslateFn = Callable[[str], str]

# Последний пункт меню повтора прошивки (flashing.MENU_*): Esc в таком окне выбирает его
ABORT_OPTION = "Прервать установку"

TAIL_LINES = 5      # строк вывода этапа в окне да/нет
WRAP_COLS = 74      # предел ширины текста окон (как в menu.MenuApp.show_text)
MSG_EXTRA = 6       # строки окна да/нет сверх текста (рамка, отступы, кнопки) - как в whiptail.msg_box_size

# Вопросы, перед которыми вывод этапа нужен целиком: их текст ссылается на напечатанное выше
# (план установки, список конфликтов пинов, список проблем конфига). Это константы CLI-кода;
# test_menu_prompts сверяет их с prompt_tr - расхождение текста вопроса падает громко.
CRITICAL_EXACT = frozenset([
    "Продолжить с этим планом?",          # install.run: над вопросом напечатан план установки
    "Выбрать другой файл электроники?",   # configurator.stage_config: выше - чем конфиг не подошёл
    "Продолжить?",                        # update: выше - что будет обновлено и прошито
    "Принять апстрим ветки: git reset --hard @{u}? Локальные коммиты будут удалены (список выше)",
])
CRITICAL_PREFIX = ("Всё равно подключить ",)   # configurator.stage_modules: выше - конфликтующие пины


def translate_en(text: str) -> str:
    """Переводчик для routed(): при английском - prompt_tr.translate, при русском - как есть."""
    from . import i18n as _i18n, prompt_tr
    if _i18n.lang() == "en":
        return prompt_tr.translate(text)
    return text


@dataclass
class StageContext:
    """Сведения об этапе в момент вопроса (заполняет actions.run_stage).

    lines() - вывод этапа к этому моменту (без ANSI); full() - тот же вывод для прокручиваемого
    окна (последние строки сверху, ниже весь); show_full(заголовок, текст) - показать такое окно."""
    title: str = ""                                                # заголовок этапа -> --title окон
    lines: Callable[[], List[str]] = field(default=lambda: [])
    full: Callable[[], str] = field(default=lambda: "")
    size: Callable[[], Tuple[int, int]] = field(default=lambda: (24, 80))
    show_full: Optional[Callable[[str, str], None]] = None


def is_critical(question: str) -> bool:
    """Вопрос, перед которым сначала показывается прокручиваемое окно вывода этапа."""
    return question in CRITICAL_EXACT or question.startswith(CRITICAL_PREFIX)


def tail_lines(ctx: StageContext, cols: int) -> List[str]:
    """Последние TAIL_LINES непустых строк вывода этапа - самые свежие у кнопок окна.

    Каждая строка обрезается до ширины текста будущего окна (с «…»): окно не станет шире из-за
    длинной строки и переносить хвост не придётся, так что число строк в compose() подсчётно."""
    width = min(WRAP_COLS, max(20, cols - 6))
    out: List[str] = []
    for ln in reversed(ctx.lines()):
        if ln.strip():
            out.append(fit(ln.rstrip(), width))
        if len(out) >= TAIL_LINES:
            break
    out.reverse()
    return out


def compose(ctx: Optional[StageContext], question: str) -> str:
    """Текст окна да/нет: вопрос, ниже - последние строки вывода этапа.

    Окно ограничено высотой терминала и не прокручивается: не влезающие строки теряются, поэтому
    хвост укорачивается (уходят самые старые), пока всё не поместится; вопрос остаётся всегда.
    Контекста нет или вывода ещё не было - только вопрос, как раньше."""
    if ctx is None:
        return question
    rows, cols = ctx.size()
    tail = tail_lines(ctx, cols)
    while tail:
        text = question + "\n\n" + i18n.tr("stage.tail") + "\n" + "\n".join(tail)
        if msg_box_size(text, rows, cols)[2] <= max(0, rows - 1 - MSG_EXTRA):
            return text
        tail = tail[1:]
    return question


@contextlib.contextmanager
def routed(backend: Backend, translate: Optional[TranslateFn] = None, *,
           ctx: Optional[StageContext] = None) -> Iterator[None]:
    """Показывать вопросы потоков окнами backend'а; translate=None или возвращает ту же строку - по-русски.

    ctx - контекст этапа: окна получают заголовок этапа, да/нет - ещё и последние строки вывода,
    перед критичными вопросами открывается прокручиваемое окно вывода. ctx=None - без контекста."""
    tr: TranslateFn = translate or (lambda s: s)
    saved = (ui.ask_yn, ui.ask_choice, ui.confirm, ui.pause_hw, ui.ask_text,
             ui.have_tty, ui.need_tty)
    title = ctx.title if ctx is not None else ""

    def prelude(question: str) -> None:
        """Критичному вопросу - сначала прокручиваемое окно с выводом этапа (в вопросе «план выше»,
        «список выше» - без окна пользователь отвечает вслепую). OK/Esc просто закрывают окно,
        вопрос показывается следом; вывода ещё не было - окна нет."""
        if ctx is None or ctx.show_full is None or not is_critical(question):
            return
        text = ctx.full()
        if text:
            ctx.show_full(i18n.tr("stage.full_title"), i18n.tr("stage.full_head") + "\n\n" + text)

    def ask_yn(q: str, default: str = "n") -> bool:
        if ui.opts.yes:
            return default == "y"
        prelude(q)
        ans = backend.yesno(title, compose(ctx, tr(q)), default_yes=(default == "y"),
                            yes=ui_tr("btn.yes"), no=ui_tr("btn.no"))
        if ans is None:                       # Esc - «отмена»: безопасный ответ «Нет»,
            return False                      # даже если консольное умолчание «да»
        return ans

    def ask_choice(q: str, default: str, options: Sequence[str]) -> str:
        # без хвоста вывода: список пунктов и есть контекст, а лишние строки сжимают список
        if ui.opts.yes:
            return default
        opts: List[str] = list(options)
        if default not in opts:
            default = opts[0]
        items = [(opt, tr(opt)) for opt in opts]
        ans = backend.menu(title, tr(q), items, default=default,
                           ok=ui_tr("btn.ok"), cancel=ui_tr("btn.back"))
        if ans is None:                       # Esc: в меню повтора - «Прервать установку»,
            if opts and opts[-1] == ABORT_OPTION:
                return opts[-1]
            return default                    # иначе - значение по умолчанию
        return ans                            # исходное значение варианта (с ним сравнивает поток)

    def confirm(q: str, need: bool = True) -> bool:
        if ui.opts.yes:
            return True
        prelude(q)
        ans = backend.yesno(title, compose(ctx, tr(q)), default_yes=False,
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
        # инструкции самодостаточны - только заголовок этапа, без хвоста
        if allow_skip:
            ans = backend.yesno(title, tr(msg), default_yes=True,
                                yes=ui_tr("btn.done"), no=ui_tr("btn.skip_dfu"))
            if ans is None:                   # Esc - «отмена» входа в DFU: пропустить плату
                return "s"
            return "" if ans else "s"         # Готово -> как Enter, «Пропустить DFU» -> s
        backend.msgbox(title, tr(msg), ok=ui_tr("btn.done"))
        return ""

    def ask_text(q: str, default: str = "", check=None) -> str:
        # валидация (check) общая с консолью: окно возвращается только с валидным значением
        if ui.opts.yes:
            return default
        while True:
            ans = backend.input(title, compose_text(q, default), default=default)
            if ans is None:                   # Esc - отмена ввода: как Ctrl-D в консоли
                raise ui.UserAbort(i18n.tr("wz.ask.cancelled"))
            err = check(ans) if check else None
            if err is None:
                return ans
            backend.msgbox(title, "%s\n\n%s" % (tr(q), err), ok=ui_tr("btn.ok"))

    def compose_text(q: str, default: str) -> str:
        return tr(q) + (" [%s]" % default if default else "")

    def ui_tr(key: str) -> str:
        return i18n.tr(key)

    ui.ask_yn, ui.ask_choice, ui.confirm, ui.pause_hw = ask_yn, ask_choice, confirm, pause_hw
    ui.ask_text = ask_text
    ui.have_tty = lambda: True                    # этап идёт из меню: вопросы показываются окнами
    ui.need_tty = lambda: None
    try:
        yield
    finally:
        (ui.ask_yn, ui.ask_choice, ui.confirm, ui.pause_hw, ui.ask_text,
         ui.have_tty, ui.need_tty) = saved
