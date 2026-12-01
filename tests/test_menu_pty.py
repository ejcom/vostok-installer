"""Прогоны на настоящем whiptail/dialog в псевдотерминале (пропускаются, если его нет).

Проверяют то, что юнит-тесты на заглушках не ловят: приём клавиш окнами на разных размерах
(80x24, 60x20, 40x12), Esc/Cancel, длинные русские тексты и слой вопросов поверх ui.pause_hw.
Порядок обязателен: окно запускается в потоке, дожидается его первый кадр, и только потом
отправляются клавиши (ncurses сбрасывает буфер ввода при старте).
"""
import os
import pty
import re
import select
import shutil
import sys
import termios
import threading
import time
import fcntl
import struct
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
sys.path.insert(0, INSTALLER)

from vostok import ui  # noqa: E402
from vostok.menu import i18n, prompts  # noqa: E402
from vostok.menu.term import TerminalState  # noqa: E402
from vostok.menu.whiptail import pick_backend  # noqa: E402

WHIPTAIL = shutil.which("whiptail")
DIALOG = shutil.which("dialog")


def _wait_frame(master, buf, timeout=6.0):
    """Читать с мастера, пока не придёт первый кадр окна; писать в buf (True - есть кадр)."""
    end = time.time() + timeout
    while time.time() < end:
        if select.select([master], [], [], 0.05)[0]:
            try:
                c = os.read(master, 65536)
            except OSError:
                return False
            if not c:
                return False
            buf.append(c)
            return True
    return False


def _drain(master, buf, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        if select.select([master], [], [], 0.05)[0]:
            try:
                c = os.read(master, 65536)
            except OSError:
                return
            if not c:
                return
            buf.append(c)


def _clean(buf):
    text = b"".join(buf).decode("utf-8", "replace")
    buf.clear()
    return re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", text)


class PtyCase(unittest.TestCase):
    """pty + Backend над ним; drive() запускает окно в потоке и подвозит ему клавиши."""

    def setUp(self):
        i18n.set_lang("ru")
        self._open_pty(24, 80)

    def tearDown(self):
        for fd in (self.master, self.slave):
            try:
                os.close(fd)
            except OSError:
                pass

    def _open_pty(self, rows, cols):
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        self.ts = TerminalState.__new__(TerminalState)
        self.ts._fd, self.ts._termios = self.slave, None
        self.backend = pick_backend(self.ts, timeout=8)
        self._buf = []

    def _small(self):
        """Пересоздать pty маленьким (40x12) для проверки зажатия размеров."""
        self.tearDown()
        self.setUp.__wrapped__(self) if False else None
        self._open_pty(12, 40)

    def drive(self, fn, *keyseq, settle=0.4):
        """fn() в отдельном потоке; между кадрами - группы клавиш. Возврат - результат fn()."""
        out = {}

        def work():
            try:
                out["value"] = fn()
            except BaseException as e:      # noqa: BLE001 - ошибка возвращается тесту
                out["error"] = e
        th = threading.Thread(target=work, daemon=True)
        th.start()
        for keys in keyseq:
            if not _wait_frame(self.master, self._buf):
                # окно могло нарисоваться до ожидания: экран уже что-то выдал
                _drain(self.master, self._buf, 0.3)
            time.sleep(settle)
            for k in keys:
                os.write(self.master, k)
                time.sleep(0.3)
        th.join(12)
        if th.is_alive():
            self.fail("окно не закрылось по клавишам")
        if "error" in out:
            raise out["error"]
        return out.get("value")


@unittest.skipUnless(WHIPTAIL, "нет whiptail")
class TestWhiptailReal(PtyCase):
    def test_menu_enter_returns_default(self):
        ans = self.drive(lambda: self.backend.menu("Плата", "Главная плата:",
                                                   [("m8p", "Manta M8P V2.0"),
                                                    ("h723", "Octopus Pro H723")],
                                                   default="h723", ok="OK", cancel="Назад"),
                         (b"\r",))
        self.assertEqual(ans, "h723")

    def test_menu_arrows_and_enter(self):
        ans = self.drive(lambda: self.backend.menu("", "", [("a", "Первый"), ("b", "Второй")]),
                         (b"\x1b[B", b"\r"))
        self.assertEqual(ans, "b")

    def test_menu_esc_is_cancel(self):
        ans = self.drive(lambda: self.backend.menu("", "", [("a", "Первый")]), (b"\x1b",))
        self.assertIsNone(ans)

    def test_menu_cancel_button(self):
        ans = self.drive(lambda: self.backend.menu("", "", [("a", "Первый")], cancel="Назад"),
                         (b"\t", b"\t", b"\r"))
        self.assertIsNone(ans)

    def test_menu_small_terminal_closes(self):
        self._small()
        ans = self.drive(lambda: self.backend.menu("Плата", "Главная плата принтера:",
                                                   [("m8p", "Manta M8P V2.0 - проверена на железе"),
                                                    ("h723", "Octopus Pro H723 - плата гайда")]),
                         (b"\r",))
        self.assertEqual(ans, "m8p")

    def test_msgbox_long_russian_small_terminal(self):
        self._small()
        text = ("Выйдите из режима DFU (снимите джампер BOOT0, если ставили; кнопки BOOT/BT0 "
                "отпустите) и нажмите RESET на плате.\nЕсли плата не запустилась, нажмите RESET "
                "ещё раз.")
        self.assertIsNone(self.drive(lambda: self.backend.msgbox("", text, ok="Готово") or None,
                                     (b"\r",)))

    def test_yesno_answers(self):
        self.assertTrue(self.drive(lambda: self.backend.yesno("", "Продолжить?", default_yes=True),
                                   (b"\r",)))
        self.assertFalse(self.drive(lambda: self.backend.yesno("", "Продолжить?", default_yes=True),
                                    (b"\t", b"\r")))
        self.assertIsNone(self.drive(lambda: self.backend.yesno("", "Продолжить?"), (b"\x1b",)))

    def test_checklist_toggle(self):
        ans = self.drive(lambda: self.backend.checklist("", "",
                                                        [("a", "Первый", True), ("b", "Второй", False)]),
                         (b"\x1b[B", b" ", b"\r"))
        self.assertEqual(ans, ["a", "b"])


@unittest.skipUnless(WHIPTAIL, "нет whiptail")
class TestPromptsReal(PtyCase):
    def test_pause_hw_enter_and_skip(self):
        saved = (ui.pause_hw, ui.have_tty, ui.need_tty)
        try:
            with prompts.routed(self.backend):
                first = self.drive(lambda: ui.pause_hw("Переведите плату в DFU и нажмите Enter.",
                                                       True), (b"\r",))
                self.assertEqual(first, "")
                second = self.drive(lambda: ui.pause_hw("Переведите плату в DFU и нажмите Enter.",
                                                        True), (b"\t", b"\r"))
                self.assertEqual(second, "s")
        finally:
            (ui.pause_hw, ui.have_tty, ui.need_tty) = saved

    def test_ask_choice_window(self):
        saved = (ui.ask_choice, ui.have_tty, ui.need_tty)
        try:
            with prompts.routed(self.backend):
                ans = self.drive(lambda: ui.ask_choice(
                    "Сколько датчиков ALPS подключено по USB (0 - нет)?", "2", ["0", "1", "2"]),
                    (b"\r",))
                self.assertEqual(ans, "2")
        finally:
            (ui.ask_choice, ui.have_tty, ui.need_tty) = saved


@unittest.skipUnless(DIALOG, "нет dialog")
class TestDialogReal(PtyCase):
    def setUp(self):
        super().setUp()
        # dialog вместо whiptail
        self.backend = pick_backend(self.ts, timeout=8, which=lambda e: DIALOG if e == "dialog" else None)

    def test_menu_and_esc(self):
        ans = self.drive(lambda: self.backend.menu("Плата", "Главная плата:",
                                                   [("a", "Первый"), ("b", "Второй")],
                                                   default="b", cancel="Назад"), (b"\r",))
        self.assertEqual(ans, "b")
        ans = self.drive(lambda: self.backend.menu("", "", [("a", "Первый")]), (b"\x1b",))
        self.assertIsNone(ans)

    def test_msgbox_russian(self):
        self.assertIsNone(self.drive(lambda: self.backend.msgbox(
            "", "Текст по-русски: переведите плату в режим DFU и нажмите RESET.", ok="Готово") or None,
            (b"\r",)))


if __name__ == "__main__":
    unittest.main()
