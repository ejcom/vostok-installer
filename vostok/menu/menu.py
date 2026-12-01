"""Каркас экранов меню: вложенные списки, колонка статуса, «Назад»/«Выход», окна итогов.

Item.label и Screen.title - ключи i18n (tr() вернёт сам ключ для динамических строк, например имён
плат), поэтому смена языка в «Настройках» перерисовывает меню без пересборки дерева.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .. import VostokError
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
        """Короткий текст - msgbox, длинный - прокручиваемый textbox через временный файл."""
        text = text.rstrip("\n")
        lines = wrap(text, 74)
        if len(lines) <= 16:
            self.backend.msgbox(i18n.tr(title), text, ok=i18n.tr(ok))
            return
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
        """Хвост файла (по умолчанию 64 КБ) в прокручиваемом окне; нет файла - сообщение."""
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            self.backend.msgbox(i18n.tr(title), i18n.tr("diag.log.missing"), ok=i18n.tr("btn.ok"))
            return
        if tail_bytes and len(data) > tail_bytes:
            data = data[-tail_bytes:]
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

    # --- цикл меню

    def _draw_items(self, items: List[Item]) -> Tuple[List[Tuple[str, str]], Dict[str, str]]:
        """Подписи с колонкой статуса; ширина колонки - по самой длинной метке экрана."""
        labels = {}
        for it in items:
            labels[it.tag] = i18n.tr(it.label)
        label_w = max([disp_width(l) for l in labels.values()] or [0])
        total = 74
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
        Ошибка действия не роняет меню: окно с сообщением и возврат в меню."""
        stack: List[Tuple[Screen, Dict[str, Optional[str]]]] = [(root, {"sel": None})]
        try:
            while stack:
                scr, lastsel = stack[-1]
                tag = self._draw(scr, lastsel)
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
        except KeyboardInterrupt:
            return 130
        return 0
