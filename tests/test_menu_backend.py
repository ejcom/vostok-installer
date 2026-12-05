"""Юнит-тесты адаптера окон (vostok/menu/whiptail.py): форма argv, разбор результата, окружение."""
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
sys.path.insert(0, INSTALLER)

from vostok import VostokError  # noqa: E402
from vostok.menu import i18n, whiptail  # noqa: E402
from vostok.menu.term import Tee, disp_width, fit, strip_ansi, wrap  # noqa: E402
from vostok.menu.term import TerminalState  # noqa: E402
from vostok.menu.whiptail import (BackendError, DialogBackend, FakeBackend,  # noqa: E402
                                  pick_backend)


class FakeTerm:
    """term.TerminalState без реального fd: размер и журнал записей."""

    def __init__(self, size=(24, 80)) -> None:
        self.size_value = size
        self.writes: list = []
        self.fd_value = 7

    def fd(self):
        return self.fd_value

    def size(self):
        return self.size_value

    def _write(self, text):
        self.writes.append(text)

    def suspend(self):
        self.writes.append("suspend")

    def resume(self):
        self.writes.append("resume")


class FakeProc:
    def __init__(self, rc: int, out: bytes = b"", hang: bool = False) -> None:
        self._rc, self._out, self._hang = rc, out, hang
        self.returncode = rc
        self.killed = False
        self.args: tuple = ()
        self.kwargs: dict = {}

    def communicate(self, timeout=None):
        if self._hang:
            raise subprocess.TimeoutExpired(self.args, timeout)
        return b"", self._out

    def kill(self):
        self.killed = True


def make_backend(rc=0, out=b"", size=(24, 80), hang=False):
    term = FakeTerm(size)
    procs: list = []
    children: list = []

    def popen(argv, **kw):
        term_env = kw.get("env") or {}
        procs.append((argv, kw, term_env.get("LC_ALL", ""), "LINES" in term_env))
        proc = FakeProc(rc, out, hang)
        children.append(proc)
        return proc

    backend = DialogBackend("whiptail", "whiptail", term, popen=popen, timeout=5)
    return backend, term, procs, children


class TestForm(unittest.TestCase):
    """Форма argv: общие опции до окна, номера пунктов, кнопки, размеры в пределах терминала."""

    def test_menu_argv_shape(self):
        backend, term, procs, _ = make_backend(out=b"2\n")
        env_patch = {"LINES": "99", "COLUMNS": "99", "LANG": "C.UTF-8"}
        saved = {k: os.environ.get(k) for k in ("LC_ALL", "LC_CTYPE")}
        for k in ("LC_ALL", "LC_CTYPE"):
            os.environ.pop(k, None)
        try:
            with mock.patch.dict(os.environ, env_patch):
                ans = backend.menu("Плата", "Главная плата:", [("a", "А"), ("b", "Б")], default="b",
                                   ok="OK", cancel="Назад")
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertEqual(ans, "b")
        argv, kw, lc_all, has_lines = procs[0]
        self.assertEqual(argv[0], "whiptail")
        self.assertLess(argv.index("--ok-button"), argv.index("--menu"))   # общие опции - до окна
        self.assertIn("--default-item", argv)
        self.assertEqual(argv[argv.index("--default-item") + 1], "2")
        box = argv[argv.index("--menu"):]
        self.assertEqual(box[0], "--menu")
        self.assertEqual(box[1], "Главная плата:")
        h, w, listh = int(box[2]), int(box[3]), int(box[4])
        self.assertTrue(7 <= h <= 23 and 20 <= w <= 78, (h, w))
        self.assertEqual(box[5:], ["1", "А", "2", "Б"])
        self.assertEqual(kw["stdin"], 7)
        self.assertEqual(kw["stdout"], 7)
        self.assertEqual(has_lines, False)      # LINES/COLUMNS убраны
        self.assertEqual(lc_all, "")            # локаль уже UTF-8 - не подменяется

    def test_menu_esc_and_cancel(self):
        for rc, out, expect in ((1, b"", None), (255, b"", None)):
            backend, _, _, _ = make_backend(rc=rc, out=out)
            self.assertIsNone(backend.menu("", "", [("a", "A")]))
        backend, _, _, _ = make_backend(rc=1, out=b"error opening terminal: x")
        with self.assertRaises(BackendError):
            backend.menu("", "", [("a", "A")])

    def test_menu_bad_result(self):
        backend, _, _, _ = make_backend(rc=0, out=b"99")
        with self.assertRaises(BackendError):
            backend.menu("", "", [("a", "A")])
        backend, _, _, _ = make_backend(rc=127, out=b"")
        with self.assertRaises(BackendError):
            backend.menu("", "", [("a", "A")])

    def test_menu_hang_killed(self):
        backend, _, procs, children = make_backend(hang=True)
        with self.assertRaises(BackendError):
            backend.menu("", "", [("a", "A")])
        self.assertTrue(children[0].killed)
        self.assertTrue(procs)

    def test_checklist_separate_output(self):
        backend, _, procs, _ = make_backend(out=b"2\n")
        ans = backend.checklist("", "", [("s1", "Первый", True), ("s2", "Второй", False)])
        self.assertEqual(ans, ["s2"])
        argv = procs[0][0]
        self.assertIn("--separate-output", argv)
        self.assertIn("on", argv)
        self.assertIn("off", argv)
        backend, _, _, _ = make_backend(rc=0, out=b"")
        self.assertEqual(backend.checklist("", "", [("s1", "Первый", False)]), [])

    def test_yesno_defaults(self):
        backend, _, procs, _ = make_backend()
        self.assertTrue(backend.yesno("", "Вопрос?", default_yes=True))
        argv = procs[0][0]
        self.assertNotIn("--defaultno", argv)
        self.assertIn("--yes-button", argv)
        backend, _, procs, _ = make_backend(rc=1)
        self.assertFalse(backend.yesno("", "Вопрос?"))
        self.assertIn("--defaultno", procs[0][0])
        backend, _, _, _ = make_backend(rc=255)
        self.assertIsNone(backend.yesno("", "Вопрос?"))
        backend, _, _, _ = make_backend(rc=1)
        self.assertFalse(backend.yesno("", "Вопрос?"))

    def test_msgbox_and_textbox(self):
        backend, _, procs, _ = make_backend()
        backend.msgbox("Заголовок", "Текст", ok="Готово")
        argv = procs[0][0]
        self.assertLess(argv.index("--ok-button"), argv.index("--msgbox"))
        backend, _, procs, _ = make_backend()
        backend.textbox("Журнал", "/tmp/x.log")
        argv = procs[0][0]
        self.assertIn("--scrolltext", argv)
        self.assertLess(argv.index("--scrolltext"), argv.index("--textbox"))

    def test_input_argv_and_results(self):
        """Ввод числа: --inputbox с умолчанием; результат - введённая строка, пустой ввод = default."""
        backend, _, procs, _ = make_backend(rc=0, out=b"1200\n")
        self.assertEqual(backend.input("Титул", "Текст", default="1000"), "1200")
        argv = procs[0][0]
        self.assertEqual(argv[argv.index("--inputbox") + 1], "Текст")
        self.assertEqual(argv[argv.index("--inputbox") + 4], "1000")   # text h w init
        self.assertEqual(argv[argv.index("--ok-button") + 1], "OK")
        backend, _, _, _ = make_backend(rc=0, out=b"")
        self.assertEqual(backend.input("Т", "Т", default="1000"), "1000")
        backend, _, _, _ = make_backend(rc=255, out=b"")
        self.assertIsNone(backend.input("Т", "Т"))

    def test_small_terminal(self):
        backend, _, procs, _ = make_backend(size=(12, 40))
        backend.msgbox("", "Очень длинный текст " * 20)
        box = procs[0][0][procs[0][0].index("--msgbox"):]
        h, w = int(box[2]), int(box[3])
        self.assertTrue(6 <= h <= 11 and 20 <= w <= 38, (h, w))

    def test_msg_box_size_matches_wrap_and_geom(self):
        """Чистая функция геометрии (по ней prompts считает бюджет строк): та же математика,
        что у _geom_msg; возвращает и число строк текста после переноса."""
        text = "строка\n" + "x" * 100 + "\nконец"
        h, w, lines = whiptail.msg_box_size(text, 24, 80)
        self.assertEqual((h, w), (min(23, lines + 6), 78))
        self.assertEqual(lines, len(wrap(text, 74)))
        h2, w2, lines2 = whiptail.msg_box_size(text, 24, 40)
        self.assertEqual((h2, w2, lines2), (min(23, len(wrap(text, 34)) + 6), 38, len(wrap(text, 34))))
        self.assertEqual(whiptail.msg_box_size("короткий", 10, 80), (7, 40, 1))
        backend, term, _, _ = make_backend()
        self.assertEqual(backend._geom_msg(text), whiptail.msg_box_size(text, *term.size())[:2])

    def test_yesno_title_in_argv(self):
        backend, _, procs, _ = make_backend()
        backend.yesno("Установка VOSTOK (мастер)", "Продолжить?")
        argv = procs[0][0]
        self.assertLess(argv.index("--title"), argv.index("--yesno"))
        self.assertEqual(argv[argv.index("--title") + 1], "Установка VOSTOK (мастер)")

    def test_env_locale_override(self):
        saved = {k: os.environ.get(k) for k in ("LC_ALL", "LC_CTYPE", "LANG")}
        try:
            for k in ("LC_ALL", "LC_CTYPE"):
                os.environ.pop(k, None)
            os.environ["LANG"] = "C"
            backend, _, procs, _ = make_backend()
            with mock.patch.object(whiptail, "_c_utf8_available", return_value=True):
                backend.msgbox("", "x")
            self.assertEqual(procs[-1][2], "C.UTF-8")
            os.environ["LANG"] = "en_US.UTF-8"
            backend, _, procs, _ = make_backend()
            with mock.patch.object(whiptail, "_c_utf8_available", return_value=True):
                backend.msgbox("", "x")
            self.assertEqual(procs[-1][2], "")
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


class TestPickBackend(unittest.TestCase):
    def test_whiptail_first(self):
        be = pick_backend(FakeTerm(), which=lambda e: "/usr/bin/" + e)
        self.assertEqual(be.kind, "whiptail")

    def test_dialog_fallback(self):
        be = pick_backend(FakeTerm(), which=lambda e: "/usr/bin/" + e if e == "dialog" else None)
        self.assertEqual(be.kind, "dialog")

    def test_missing(self):
        with self.assertRaises(VostokError) as cm:
            pick_backend(FakeTerm(), which=lambda e: None)
        self.assertIn("whiptail", str(cm.exception))
        self.assertIn("dialog", str(cm.exception))


class TestFakeBackend(unittest.TestCase):
    def test_script_and_events(self):
        fb = FakeBackend(answers=["a", False, None])
        self.assertEqual(fb.menu("", "", [("a", "A"), ("b", "B")]), "a")
        self.assertFalse(fb.yesno("", ""))
        self.assertIsNone(fb.yesno("", ""))
        self.assertIsNone(fb.menu("", "", [("a", "A")]))     # сценарий кончился - Cancel
        fb.suspend()
        fb.resume()
        self.assertEqual(fb.events, ["suspend", "resume"])
        self.assertEqual(fb.calls[0][0], "menu")


class TestTermHelpers(unittest.TestCase):
    def test_terminal_state_suspend_bytes(self):
        r, w = os.pipe()
        ts = TerminalState.__new__(TerminalState)
        ts._fd = w
        ts._termios = None
        ts.suspend()
        os.close(w)
        data = os.read(r, 200).decode("utf-8", "replace")
        os.close(r)
        self.assertIn("\x1b[?1049l", data)      # suspend уводит с альтернативного экрана
        self.assertIn("\x1b[?25h", data)        # и показывает курсор

    def test_terminal_state_size_fallback(self):
        ts = TerminalState.__new__(TerminalState)
        ts._fd = None
        rows, cols = ts.size()      # без fd: shutil.get_terminal_size, любой разумный запас
        self.assertGreaterEqual(rows, 1)
        self.assertGreaterEqual(cols, 1)

    def test_width_fit_wrap(self):
        self.assertEqual(disp_width("привет"), 6)
        self.assertEqual(disp_width("hello"), 5)
        self.assertEqual(fit("привет мир", 8), "привет…")
        self.assertEqual(fit("коротко", 20), "коротко")
        self.assertEqual(wrap("один два три", 7), ["один", "два три"])
        self.assertEqual(strip_ansi("\x1b[91mкрасный\x1b[0m"), "красный")

    def test_tee(self):
        out1, out2 = io_string(), io_string()
        tee = Tee(out1, out2)
        tee.write("x")
        tee.flush()
        self.assertEqual(out1.getvalue(), "x")
        self.assertEqual(out2.getvalue(), "x")
        self.assertEqual(tee.isatty(), out1.isatty())


def io_string():
    import io
    return io.StringIO()


if __name__ == "__main__":
    unittest.main()
