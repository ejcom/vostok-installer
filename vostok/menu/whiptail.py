"""Адаптер окон: whiptail (основной) и dialog (запасной), одинаковый интерфейс Backend.

Проверенный контракт: общие опции строго до опции окна, результат - в stderr, stdout рисует экран.
Коды выхода: 0 = OK, 1 = Cancel, 255 = Esc; rc 1/255 с непустым stderr - ошибка запуска
(например, «error opening terminal»). Пункты меню показываются с номерами «1..N»: номер - тег,
пользователю виден всегда одинаково, а бэкенд превращает номер обратно в тег вызывающего.
"""
from __future__ import annotations

import contextlib
import os
import subprocess
from typing import Callable, Dict, List, Optional, Protocol, Sequence, Tuple

from .. import VostokError
from . import i18n
from .term import TerminalState, disp_width, wrap

BackendResult = Optional[str]
UtfCache: Dict[str, bool] = {}


class BackendError(VostokError):
    """Окно не открылось или ответило непонятно (текст whiptail - в сообщении)."""


class Backend(Protocol):
    """Интерфейс окон (реализации: DialogBackend и FakeBackend в тестах)."""

    name: str

    def menu(self, title: str, text: str, items: Sequence[Tuple[str, str]], *, default: Optional[str] = None,
             ok: str = "OK", cancel: str = "Назад") -> Optional[str]:
        """Выбор одного пункта; возвращает тег выбранного пункта или None (Cancel/Esc)."""
        ...

    def checklist(self, title: str, text: str, items: Sequence[Tuple[str, str, bool]], *,
                  ok: str = "OK", cancel: str = "Назад") -> Optional[List[str]]:
        """Список с флажками; возвращает теги отмеченных пунктов или None (Cancel/Esc)."""
        ...

    def yesno(self, title: str, text: str, *, default_yes: bool = False, yes: str = "Да",
              no: str = "Нет") -> Optional[bool]:
        """Вопрос да/нет; None - Esc (отмена)."""
        ...

    def msgbox(self, title: str, text: str, *, ok: str = "OK") -> None:
        """Окно с текстом и кнопкой OK."""
        ...

    def input(self, title: str, text: str, default: str = "") -> Optional[str]:
        """Свободный ввод строки; пустой ввод - ``default``; None - Cancel/Esc."""
        ...

    def textbox(self, title: str, path: str) -> None:
        """Прокручиваемый просмотр файла."""
        ...

    def suspend(self) -> None:
        """Убрать окна с экрана (перед этапом с выводом в консоль)."""
        ...

    def resume(self) -> None:
        """После этапа."""
        ...


def _locale_is_utf(environ: Dict[str, str]) -> bool:
    """Текущая локаль - UTF-8 (по LC_ALL/LC_CTYPE/LANG)."""
    for name in ("LC_ALL", "LC_CTYPE", "LANG"):
        val = environ.get(name)
        if val:
            return "utf" in val.lower().replace("-", "")
    return False


def _c_utf8_available() -> bool:
    """Есть ли локаль C.UTF-8 (запрашивается один раз; Debian всегда её имеет)."""
    if "ok" in UtfCache:
        return UtfCache["ok"]
    ok = True
    try:
        out = subprocess.run(["locale", "-a"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=5, check=False).stdout.decode("utf-8", "replace").lower().split()
        if out:
            ok = any(name in ("c.utf8", "c.utf-8") for name in out)
    except (OSError, subprocess.SubprocessError):
        ok = True
    UtfCache["ok"] = ok
    return ok


def msg_box_size(text: str, rows: int, cols: int, min_w: int = 40) -> Tuple[int, int, int]:
    """(высота, ширина, строк текста после переноса) окна-сообщения (msgbox/yesno).

    Та же математика, что у DialogBackend._geom_msg, но чистая функция: prompts.py считает по ней
    бюджет строк (вопрос + хвост вывода этапа), не имея экземпляра бэкенда. Высота окна ограничена
    терминалом, а msgbox/yesno не прокручиваются - всё, что ниже lines+6, теряется."""
    max_w = max(20, cols - 2)
    w = min(max_w, max(min_w, max([disp_width(ln) for ln in text.split("\n")] or [0]) + 4))
    lines = len(wrap(text, max(10, w - 4)))
    return max(6, min(rows - 1, lines + 6)), w, lines


class DialogBackend:
    """Одна реализация для whiptail и dialog (различаются только имена опций не были нужны:
    оба принимают --ok-button/--cancel-button/--yes-button/--no-button, проверено на 0.52.21/1.3)."""

    def __init__(self, exe: str, kind: str, term: TerminalState, backtitle: str = "",
                 timeout: Optional[float] = None,
                 popen: Optional[Callable[..., subprocess.Popen]] = None) -> None:
        self.exe = exe
        self.kind = kind
        self.term = term
        self.backtitle = backtitle
        self._timeout = timeout if timeout is not None else float(os.environ.get("VOSTOK_MENU_TIMEOUT") or 7200)
        self._popen = popen

    @property
    def name(self) -> str:
        return self.kind

    # --- служебное

    def _env(self) -> Dict[str, str]:
        env = dict(os.environ)
        env.pop("LINES", None)       # newt верит им больше, чем ioctl после resize
        env.pop("COLUMNS", None)
        if not _locale_is_utf(env) and _c_utf8_available():
            env["LC_ALL"] = "C.UTF-8"    # иначе ASCII-рамки и битая кириллица
        return env

    def _run(self, argv: List[str]) -> Tuple[int, str]:
        try:
            popen = self._popen or subprocess.Popen
            proc = popen(argv, stdin=self.term.fd(), stdout=self.term.fd(), stderr=subprocess.PIPE,
                         env=self._env())
        except FileNotFoundError:
            raise BackendError(i18n.tr2("err.no_backend"))
        try:
            _, err = proc.communicate(timeout=self._timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            with contextlib.suppress(Exception):
                proc.communicate()
            raise BackendError(i18n.tr2("err.backend_hang"))
        return proc.returncode, (err or b"").decode("utf-8", "replace").strip()

    def _common(self, title: str) -> List[str]:
        argv = [self.exe]
        if self.backtitle:
            argv += ["--backtitle", self.backtitle]
        if title:
            argv += ["--title", title]
        return argv

    @staticmethod
    def _text(text: str) -> str:
        """dialog при пустом тексте строит подокно высотой 1 и падает - всегда передаём непустой."""
        return text if text else " "

    def _dismiss(self, rc: int, out: str, allow_empty: bool) -> BackendResult:
        """Разбор результата: rc 0 - OK; rc 1/255 без текста - Cancel/Esc; с текстом - ошибка запуска."""
        if rc == 0:
            if out or allow_empty:
                return out
            raise BackendError("%s / %s" % (i18n.tr("err.title"), i18n.tr("c.unknown")))
        if rc in (1, 255):
            if out:
                raise BackendError("%s: %s" % (i18n.tr2("err.title"), out))
            return None
        raise BackendError("%s (rc=%d): %s" % (i18n.tr2("err.title"), rc, out))

    def _geom_msg(self, text: str, min_w: int = 40) -> Tuple[int, int]:
        """(высота, ширина) окна с текстом: текст переносится заранее, размеры зажаты в терминал."""
        return msg_box_size(text, *self.term.size(), min_w)[:2]

    def _geom_menu(self, text: str, labels: Sequence[str], n_items: int,
                   *, check: bool = False) -> Tuple[int, int, int]:
        rows, cols = self.term.size()
        max_w = max(20, cols - 2)
        label_w = max([disp_width(l) for l in labels] or [0])
        min_w = max(40, label_w + 12)
        w = min(max_w, max(min_w, max([disp_width(ln) for ln in text.split("\n")] or [0]) + 4))
        if check:
            # whiptail в чек-листах рисует строки на 1 шире остова: без запаса
            # правая граница затирается (whiptail 0.52.21, ширина впритык)
            w = min(max_w, w + 2)
        lines = wrap(text, max(10, w - 4))
        listh = min(n_items, max(1, rows - len(lines) - 8))
        h = min(rows - 1, len(lines) + listh + 8)
        return max(7, h), w, max(1, listh)

    # --- окна

    def menu(self, title: str, text: str, items: Sequence[Tuple[str, str]], *, default: Optional[str] = None,
             ok: str = "OK", cancel: str = "Назад") -> Optional[str]:
        tags = [t for t, _ in items]
        labels = [l for _, l in items]
        h, w, listh = self._geom_menu(text, labels, len(items))
        argv = self._common(title)
        if ok:
            argv += ["--ok-button", ok]
        if cancel:
            argv += ["--cancel-button", cancel]
        if default is not None and default in tags:
            argv += ["--default-item", str(tags.index(default) + 1)]
        argv += ["--menu", self._text(text), str(h), str(w), str(listh)]
        for i, label in enumerate(labels, 1):
            argv += [str(i), label]
        rc, out = self._run(argv)
        res = self._dismiss(rc, out, allow_empty=False)
        if res is None:
            return None
        try:
            idx = int(res.strip()) - 1
            if not 0 <= idx < len(tags):
                raise ValueError
        except ValueError:
            raise BackendError("%s: %r" % (i18n.tr2("err.title"), res))
        return tags[idx]

    def checklist(self, title: str, text: str, items: Sequence[Tuple[str, str, bool]], *,
                  ok: str = "OK", cancel: str = "Назад") -> Optional[List[str]]:
        tags = [t for t, _, _ in items]
        labels = [l for _, l, _ in items]
        h, w, listh = self._geom_menu(text, labels, len(items), check=True)
        argv = self._common(title)
        if ok:
            argv += ["--ok-button", ok]
        if cancel:
            argv += ["--cancel-button", cancel]
        argv += ["--separate-output", "--checklist", self._text(text), str(h), str(w), str(listh)]
        for i, (label, on) in enumerate(zip(labels, [x[2] for x in items]), 1):
            argv += [str(i), label, "on" if on else "off"]
        rc, out = self._run(argv)
        res = self._dismiss(rc, out, allow_empty=True)
        if res is None:
            return None
        chosen: List[str] = []
        for line in res.split("\n"):
            line = line.strip().strip('"')
            if not line:
                continue
            try:
                idx = int(line) - 1
                if 0 <= idx < len(tags):
                    chosen.append(tags[idx])
            except ValueError:
                raise BackendError("%s: %r" % (i18n.tr2("err.title"), line))
        return chosen

    def yesno(self, title: str, text: str, *, default_yes: bool = False, yes: str = "Да",
              no: str = "Нет") -> Optional[bool]:
        h, w = self._geom_msg(text)
        argv = self._common(title)
        if yes:
            argv += ["--yes-button", yes]
        if no:
            argv += ["--no-button", no]
        if not default_yes:
            argv += ["--defaultno"]
        argv += ["--yesno", self._text(text), str(h), str(w)]
        rc, out = self._run(argv)
        if rc == 0:
            return True
        if rc == 1 and not out:
            return False
        if rc == 255 and not out:
            return None
        self._dismiss(rc, out, allow_empty=False)   # rc 1/255 с текстом - ошибка запуска окна
        return None

    def msgbox(self, title: str, text: str, *, ok: str = "OK") -> None:
        h, w = self._geom_msg(text)
        argv = self._common(title)
        if ok:
            argv += ["--ok-button", ok]
        argv += ["--msgbox", self._text(text), str(h), str(w)]
        rc, out = self._run(argv)
        if rc == 0 or (rc in (1, 255) and not out):
            return
        raise BackendError("%s: %s" % (i18n.tr2("err.title"), out))

    def textbox(self, title: str, path: str) -> None:
        rows, cols = self.term.size()
        h, w = max(8, rows - 3), max(20, cols - 2)
        argv = self._common(title)
        argv += ["--scrolltext", "--textbox", path, str(h), str(w)]
        rc, out = self._run(argv)
        if rc == 0 or (rc in (1, 255) and not out):
            return
        raise BackendError("%s: %s" % (i18n.tr2("err.title"), out))

    def input(self, title: str, text: str, default: str = "", ok: str = "OK") -> Optional[str]:
        # размеры как у msgbox плюс строка ввода (+2 к высоте); пустой ввод = default
        h, w = self._geom_msg(text)
        argv = self._common(title)
        if ok:
            argv += ["--ok-button", ok]
        argv += ["--inputbox", self._text(text), str(h + 2), str(w), default]
        rc, out = self._run(argv)
        res = self._dismiss(rc, out, allow_empty=True)
        if res is None:
            return None
        return res if res else default

    def suspend(self) -> None:
        self.term.suspend()

    def resume(self) -> None:
        self.term.resume()


def pick_backend(term: TerminalState, backtitle: str = "",
                 which: Optional[Callable[[str], Optional[str]]] = None,
                 timeout: Optional[float] = None) -> DialogBackend:
    """whiptail -> dialog -> VostokError (двуязычная подсказка установки)."""
    finder = which or _which
    for exe, kind in (("whiptail", "whiptail"), ("dialog", "dialog")):
        if finder(exe):
            return DialogBackend(exe, kind, term, backtitle=backtitle, timeout=timeout)
    raise VostokError(i18n.tr2("err.no_backend"))


def _which(exe: str) -> Optional[str]:
    from shutil import which as _sh_which
    return _sh_which(exe)


class FakeBackend:
    """Заглушка для тестов: отвечает по сценарию answers, пишет вызовы и события suspend/resume.

    answers - очередь: menu/checklist возвращают тег (список тегов), yesno - True/False/None;
    пустая очередь - None (Cancel). size - то, что отвечает term.size() в _geom (для проверки формы argv).
    """

    name = "fake"

    def __init__(self, answers: Sequence[object] = (), size: Tuple[int, int] = (24, 80)) -> None:
        self._answers = list(answers)
        self.size = size
        self.calls: List[Tuple[str, tuple, dict]] = []
        self.events: List[str] = []

    def _pop(self) -> object:
        return self._answers.pop(0) if self._answers else None

    def _record(self, method: str, args: tuple, kwargs: dict) -> None:
        self.calls.append((method, args, kwargs))

    def term_size(self) -> Tuple[int, int]:
        return self.size

    def menu(self, title, text, items, *, default=None, ok="OK", cancel="Назад"):
        self._record("menu", (title, text, tuple(items)), {"default": default, "ok": ok, "cancel": cancel})
        return self._pop()

    def checklist(self, title, text, items, *, ok="OK", cancel="Назад"):
        self._record("checklist", (title, text, tuple(items)), {"ok": ok, "cancel": cancel})
        return self._pop()

    def yesno(self, title, text, *, default_yes=False, yes="Да", no="Нет"):
        self._record("yesno", (title, text), {"default_yes": default_yes, "yes": yes, "no": no})
        return self._pop()

    def msgbox(self, title, text, *, ok="OK"):
        self._record("msgbox", (title, text), {"ok": ok})

    def input(self, title, text, default="", ok="OK"):
        self._record("input", (title, text), {"default": default, "ok": ok})
        return self._pop()

    def textbox(self, title, path):
        self._record("textbox", (title, path), {})

    def suspend(self) -> None:
        self.events.append("suspend")

    def resume(self) -> None:
        self.events.append("resume")
