"""Каркас экранов меню: вложенные списки, колонка статуса, «Назад»/«Выход», окна итогов.

Item.label и Screen.title - ключи i18n (tr() вернёт сам ключ для динамических строк, например имён
плат), поэтому смена языка в «Настройках» перерисовывает меню без пересборки дерева.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .. import VostokError, ui
from . import i18n
from .term import disp_width, fit, wrap
from .whiptail import Backend

StatusFn = Callable[[], str]


@dataclass
class Item:
    """Пункт меню: action (run) или подменю (items); статус вычисляется при отрисовке."""
    tag: str
    label: str
    status: Optional[StatusFn] = None
    run: Optional[Callable[[], None]] = None
    items: Optional[List["Item"]] = None
    enabled: bool = True


@dataclass
class Screen:
    """Экран: заголовок (ключ i18n), пункты, подпись кнопки Cancel (btn.back/btn.exit)."""
    title: str
    items: List[Item]
    text: str = ""
    cancel: str = "btn.back"
    default: Optional[str] = None


class MenuApp:
    """Цикл меню: Cancel/Esc поднимается на экран выше, Cancel в корне - выход."""

    def __init__(self, backend: Backend, width_limit: int = 0) -> None:
        self.backend = backend
        self._width_limit = width_limit

    # --- helpers для мастеров и диалогов

    def _term_size(self) -> Tuple[int, int]:
        """(строки, колонки) терминала: DialogBackend знает fd, заглушки тестов - size/term_size."""
        for attr in ("term",):
            t = getattr(self.backend, attr, None)
            if t is not None and hasattr(t, "size"):
                try:
                    return t.size()
                except Exception:
                    pass
        fn = getattr(self.backend, "term_size", None)
        if callable(fn):
            try:
                return fn()
            except Exception:
                pass
        return 24, 80

    def term_size(self) -> Tuple[int, int]:
        """(строки, колонки) терминала — для действий (контекст окон-вопросов этапа)."""
        return self._term_size()

    def choose(self, title: str, items: Sequence[Tuple[str, str]], default: Optional[str] = None,
               text: str = "") -> Optional[str]:
        """Окно выбора одного варианта (для мастеров); None - Cancel/Esc."""
        return self.backend.menu(i18n.tr(title), i18n.tr(text) if text else "",
                                 [(t, i18n.tr(l)) for t, l in items], default=default,
                                 ok=i18n.tr("btn.ok"), cancel=i18n.tr("btn.back"))

    def checklist(self, title: str, items: Sequence[Tuple[str, str, bool]],
                  text: str = "") -> Optional[List[str]]:
        """Окно с флажками; None - Cancel/Esc."""
        return self.backend.checklist(i18n.tr(title), i18n.tr(text) if text else "",
                                      [(t, i18n.tr(l), on) for t, l, on in items],
                                      ok=i18n.tr("btn.ok"), cancel=i18n.tr("btn.back"))

    def confirm(self, text: str, title: str = "", default_yes: bool = False) -> Optional[bool]:
        """Вопрос да/нет; None - Esc."""
        return self.backend.yesno(i18n.tr(title) if title else "", i18n.tr(text),
                                  default_yes=default_yes, yes=i18n.tr("btn.yes"), no=i18n.tr("btn.no"))

    def show_text(self, title: str, text: str, ok: str = "btn.ok") -> None:
        """Короткий текст - msgbox, длинный - прокручиваемый textbox через временный файл.

        Порог - по высоте терминала: msgbox не прокручивается, и на низком экране
        приговорённые к нему строки просто теряются.
        """
        text = text.rstrip("\n")
        lines = wrap(text, 74)
        rows = self._term_size()[0]
        if len(lines) <= max(4, rows - 7):
            self.backend.msgbox(i18n.tr(title), text, ok=i18n.tr(ok))
            return
        self.show_scrollable(title, text)

    def show_scrollable(self, title: str, text: str) -> None:
        """Прокручиваемое окно с текстом (временный файл + --scrolltext) — даже если текст короткий:
        так показывают вывод этапа перед вопросом, где нужна прокрутка, а не msgbox."""
        fd, tmp = tempfile.mkstemp(prefix="vostok-menu-", suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text + "\n")
            self.backend.textbox(i18n.tr(title), tmp)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def view_file(self, title: str, path: str, tail_bytes: int = 65536) -> None:
        """Хвост файла (по умолчанию 64 КБ) в прокручиваемом окне; нет файла - сообщение.

        Читается только хвост: журналы бывают на сотни мегабайт, читать их целиком
        ради последних строк - секунды работы и всплеск памяти.
        """
        try:
            size = os.path.getsize(path)
            with open(path, "rb") as f:
                if tail_bytes and size > tail_bytes:
                    f.seek(-tail_bytes, os.SEEK_END)
                data = f.read()
        except OSError:
            self.backend.msgbox(i18n.tr(title), i18n.tr("diag.log.missing"), ok=i18n.tr("btn.ok"))
            return
        fd, tmp = tempfile.mkstemp(prefix="vostok-menu-", suffix=".log")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(data.decode("utf-8", "replace"))
            self.backend.textbox(i18n.tr(title), tmp)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def tail_first(self, text: str, tail_lines: int = 25) -> str:
        """Итог этапа: последние строки сверху (итог и подсказки видны сразу), ниже - весь вывод."""
        lines = text.split("\n")
        if len(lines) <= tail_lines + 4:
            return text
        tail = "\n".join(lines[-tail_lines:])
        return tail + "\n\n" + i18n.tr("stage.head_below") + "\n\n" + text

    # --- цикл меню

    def _draw_items(self, items: List[Item]) -> Tuple[List[Tuple[str, str]], Dict[str, str]]:
        """Подписи с колонкой статуса; ширина колонки - по самой длинной метке экрана.

        Строки подгоняются под реальную ширину терминала (а не под жёсткие 74 колонки),
        иначе на узком экране статус в конце строки молча срезается рамкой окна.
        """
        _, cols = self._term_size()
        total = self._width_limit or min(74, max(20, cols - 6))
        labels = {}
        for it in items:
            labels[it.tag] = i18n.tr(it.label)
        label_w = max([disp_width(l) for l in labels.values()] or [0])
        out: List[Tuple[str, str]] = []
        for it in items:
            label = labels[it.tag]
            status = ""
            if it.enabled and it.status is not None:
                try:
                    status = it.status()
                except Exception:
                    status = i18n.tr("c.unknown")
            if status:
                pad = label_w - disp_width(label) + 2
                line = label + " " * max(1, pad) + "[" + status + "]"
            else:
                line = label
            out.append((it.tag, fit(line, total)))
        return out, labels

    def _draw(self, scr: Screen, lastsel: Dict[str, Optional[str]]) -> Optional[str]:
        disp, _ = self._draw_items(scr.items)
        chosen = self.backend.menu(i18n.tr(scr.title), i18n.tr(scr.text) if scr.text else "", disp,
                                   default=lastsel.get("sel") or scr.default,
                                   ok=i18n.tr("btn.ok"), cancel=i18n.tr(scr.cancel))
        if chosen is not None:
            lastsel["sel"] = chosen
        return chosen

    def run(self, root: Screen) -> int:
        """Стек экранов: Cancel/Esc - назад, в корне - выход (0); Ctrl-C - выход 130.
        Ошибка действия не роняет меню: окно с сообщением и возврат в меню. Сбой самого окна
        (бэкенд сломан) - то же, но после трёх подряд неудач приложение завершается, чтобы
        не зациклиться на окнах, которые всё равно не открываются."""
        stack: List[Tuple[Screen, Dict[str, Optional[str]]]] = [(root, {"sel": None})]
        draw_failures = 0
        try:
            while stack:
                scr, lastsel = stack[-1]
                try:
                    tag = self._draw(scr, lastsel)
                    draw_failures = 0
                except KeyboardInterrupt:
                    return 130
                except VostokError as e:
                    draw_failures += 1
                    if draw_failures >= 3:
                        raise
                    self.show_text(i18n.tr("err.title"), str(e))
                    continue
                if tag is None:
                    stack.pop()
                    continue
                item = next((i for i in scr.items if i.tag == tag), None)
                if item is None:
                    continue
                if item.items is not None:
                    stack.append((Screen(title=item.label, items=item.items), {"sel": None}))
                    continue
                if item.run is not None:
                    try:
                        item.run()
                    except KeyboardInterrupt:
                        return 130
                    except VostokError as e:
                        self.show_text(i18n.tr("err.title"), str(e))
                    except Exception as e:      # непредвиденная ошибка действия: меню выживает
                        import traceback
                        ui.log(traceback.format_exc().rstrip("\n"))
                        self.show_text(i18n.tr("err.title"), "%s: %s" % (type(e).__name__, e))
        except KeyboardInterrupt:
            return 130
        return 0
