"""Терминал меню: /dev/tty, размеры, ширина строк с кириллицей, перевод экрана для этапов.

Окна whiptail рисуют себя в альтернативном экране и сами возвращают прежнее содержимое, поэтому
между окнами мы всегда на обычном экране. suspend() принудительно уводит на обычный экран перед
этапом (apt, сборка, прошивка пишут напрямую в терминал), restore_termios() возвращает настройки
терминала, если дочерний процесс их испортил (например, после Ctrl-C в sudo).
"""
from __future__ import annotations

import contextlib
import fcntl
import io
import os
import re
import shutil
import struct
import termios
import unicodedata
from typing import Iterator, List, Optional, Tuple

from .. import VostokError, ui
from . import i18n

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
# Escape-последовательности перевода экрана (как smcup/rmcup в terminfo)
RMCUP = "\x1b[?1049l"
CLEAR = "\x1b[2J"
HOME = "\x1b[H"
SHOW_CURSOR = "\x1b[?25h"


def strip_ansi(text: str) -> str:
    """Убрать ANSI-последовательности (цвета ui попадают в буфер этапа, в окне они не нужны)."""
    return _ANSI_RE.sub("", text)


def char_width(ch: str) -> int:
    """Ширина символа: 2 для «широких» (CJK), 1 для остальных (кириллица, латиница)."""
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def disp_width(text: str) -> int:
    """Ширина строки в колонках терминала (len() считает кириллицу верно, но не широкие символы)."""
    return sum(char_width(ch) for ch in text)


def fit(text: str, width: int) -> str:
    """Обрезать строку до width колонок, добавив «…» (width >= 1)."""
    if width <= 0:
        return ""
    if disp_width(text) <= width:
        return text
    out = ""
    for ch in text:
        if disp_width(out) + char_width(ch) > width - 1:
            break
        out += ch
    return out.rstrip() + "…"


def wrap(text: str, width: int) -> List[str]:
    """Перенести текст (по словам, длинные слова - жёстко) на строки не шире width. width >= 4."""
    width = max(4, width)
    lines: List[str] = []
    for raw in text.split("\n"):
        if not raw:
            lines.append("")
            continue
        cur = ""
        for word in raw.split(" "):
            while disp_width(word) > width:      # слово длиннее строки: режем
                if cur:
                    lines.append(cur)
                    cur = ""
                take = ""
                for ch in word:
                    if disp_width(take) + char_width(ch) > width:
                        break
                    take += ch
                lines.append(take)
                word = word[len(take):]
            if not cur:
                cur = word
            elif disp_width(cur) + 1 + disp_width(word) <= width:
                cur += " " + word
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def pad_columns(label: str, status: str, label_width: int, total: int) -> str:
    """«Метка» до общей ширины, затем «[статус]» (колонка статуса, как в orangepi-config)."""
    pad = label_width - disp_width(label)
    line = label + " " * max(1, pad) + "[%s]" % status if status else label
    return fit(line, total)


def interactive_problem(environ=None) -> Optional[str]:
    """Почему меню не запустится: ключ строки ошибки ("err.no_tty"/"err.bad_term") или None."""
    e = os.environ if environ is None else environ
    if not ui.have_tty():
        return "err.no_tty"
    if e.get("TERM", "") in ("", "dumb"):
        return "err.bad_term"
    return None


class TerminalState:
    """Дескриптор /dev/tty, снимок termios, переключение на обычный экран и обратно."""

    def __init__(self, tty_path: str = "/dev/tty") -> None:
        self._path = tty_path
        self._fd: Optional[int] = None
        self._termios = None

    def open(self) -> None:
        """Открыть /dev/tty и запомнить настройки терминала. Нет терминала - VostokError."""
        try:
            self._fd = os.open(self._path, os.O_RDWR)
        except OSError as e:
            raise VostokError(i18n.tr2("err.no_tty_open", s=e))
        with contextlib.suppress(Exception):
            self._termios = termios.tcgetattr(self._fd)

    def fd(self) -> int:
        if self._fd is None:
            raise VostokError("терминал не открыт")
        return self._fd

    def size(self) -> Tuple[int, int]:
        """(строки, колонки) из ioctl; нет ioctl - shutil.get_terminal_size, запас (24, 80).
        Ответ ioctl не фильтруется порогами: выдуманный размер 24x80 на крошечном экране
        даёт окно больше экрана и потерянные строки, честный маленький размер - хотя бы окно ошибки."""
        if self._fd is not None:
            with contextlib.suppress(OSError):
                raw = struct.unpack("HHHH", fcntl.ioctl(self._fd, termios.TIOCGWINSZ, b"\0" * 8))
                if raw[0] > 0 and raw[1] > 0:
                    return raw[0], raw[1]
        sz = shutil.get_terminal_size((24, 80))
        if sz.columns > 0 and sz.lines > 0:
            return sz.lines, sz.columns
        return 24, 80

    def _write(self, text: str) -> None:
        if self._fd is not None:
            with contextlib.suppress(OSError):
                os.write(self._fd, text.encode("utf-8"))

    def suspend(self) -> None:
        """Уйти с альтернативного экрана (обычный экран для вывода этапа), курсор виден."""
        self._write(RMCUP + CLEAR + HOME + SHOW_CURSOR)

    def resume(self) -> None:
        """После этапа: перевод строки (следующее окно само включит альтернативный экран)."""
        self._write("\n")

    def restore_termios(self) -> None:
        """Вернуть настройки терминала (дочерние процессы могли оставить echo выключенным)."""
        if self._fd is not None and self._termios is not None:
            with contextlib.suppress(Exception):
                termios.tcsetattr(self._fd, termios.TCSANOW, self._termios)

    def restore(self) -> None:
        """Полное восстановление перед выходом: termios + обычный экран + курсор."""
        self.restore_termios()
        self._write(RMCUP + SHOW_CURSOR)

    def close(self) -> None:
        if self._fd is not None:
            with contextlib.suppress(OSError):
                os.close(self._fd)
            self._fd = None


class Tee(io.TextIOBase):
    """Пишет во все потоки сразу (экран + буфер этапа); isatty() - как у первого (цвета ui как в CLI)."""

    def __init__(self, *streams) -> None:
        self._streams = list(streams)

    def write(self, s: str) -> int:
        for st in self._streams:
            st.write(s)
        return len(s)

    def flush(self) -> None:
        for st in self._streams:
            st.flush()

    def isatty(self) -> bool:
        return bool(self._streams) and self._streams[0].isatty()
