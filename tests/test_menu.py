"""Тесты каркаса экранов (vostok/menu/menu.py): навигация, статусы, окна текста и файлов."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
sys.path.insert(0, INSTALLER)

from vostok import VostokError  # noqa: E402
from vostok.menu import i18n  # noqa: E402
from vostok.menu.menu import Item, MenuApp, Screen  # noqa: E402
from vostok.menu.whiptail import FakeBackend  # noqa: E402


def label_of(fb, n=0):
    return fb.calls[n]


class TestNavigation(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def test_into_submenu_and_back(self):
        fb = FakeBackend(answers=["sub", None, None])
        app = MenuApp(fb)
        root = Screen("menu.root.title", items=[
            Item("one", "menu.install"),
            Item("sub", "menu.firmware", items=[Item("x", "menu.fw.update")]),
        ])
        self.assertEqual(app.run(root), 0)
        titles = [c[1][0] for c in fb.calls if c[0] == "menu"]
        self.assertEqual(titles[0], "Установщик VOSTOK")
        self.assertEqual(titles[1], "Прошивка и обновление")     # подменю с заголовком пункта
        self.assertEqual(titles[-1], "Установщик VOSTOK")        # возврат в корень перед выходом

    def test_action_runs_and_returns(self):
        ran = []
        fb = FakeBackend(answers=["act", None])
        app = MenuApp(fb)
        root = Screen("menu.root.title", items=[
            Item("act", "menu.about", run=lambda: ran.append(1)),
        ])
        self.assertEqual(app.run(root), 0)
        self.assertEqual(ran, [1])

    def test_error_window_menu_continues(self):
        fb = FakeBackend(answers=["bad", None])
        app = MenuApp(fb)

        def boom():
            raise VostokError("сломалось")
        root = Screen("menu.root.title", items=[Item("bad", "menu.about", run=boom)])
        self.assertEqual(app.run(root), 0)
        kinds = [c[0] for c in fb.calls]
        self.assertIn("msgbox", kinds)
        self.assertEqual(fb.calls[1][1][0], "Ошибка")      # заголовок окна ошибки
        self.assertEqual(fb.calls[1][1][1], "сломалось")   # текст - сообщение

    def test_unexpected_exception_menu_continues(self):
        """Непредвиденная ошибка действия не роняет меню: окно «Ошибка: Тип: текст» и продолжение."""
        fb = FakeBackend(answers=["bad", None])
        app = MenuApp(fb)

        def boom():
            raise RuntimeError("падение")
        root = Screen("menu.root.title", items=[Item("bad", "menu.about", run=boom)])
        self.assertEqual(app.run(root), 0)
        self.assertEqual(fb.calls[1][1][0], "Ошибка")
        self.assertEqual(fb.calls[1][1][1], "RuntimeError: падение")

    def test_backend_error_at_draw_shows_window(self):
        """Сбой окна при отрисовке (бэкенд моргнул) - окно ошибки и новая попытка, не смерть меню."""
        fb = FakeBackend(answers=[None])
        app = MenuApp(fb)
        calls = {"n": 0}
        real_menu = fb.menu

        def flaky(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise VostokError("error opening terminal")
            return real_menu(*args, **kwargs)
        fb.menu = flaky
        root = Screen("menu.root.title", items=[Item("one", "menu.install")])
        self.assertEqual(app.run(root), 0)

    def test_keyboard_interrupt_exit_code(self):
        fb = FakeBackend(answers=["bad"])
        app = MenuApp(fb)

        def stop():
            raise KeyboardInterrupt()
        root = Screen("menu.root.title", items=[Item("bad", "menu.about", run=stop)])
        self.assertEqual(app.run(root), 130)

    def test_exit_code_130_at_menu(self):
        app = MenuApp(FakeBackend())
        root = Screen("menu.root.title", items=[Item("one", "menu.install")])

        def raise_interrupt(*args, **kwargs):
            raise KeyboardInterrupt()
        # Ctrl-C прямо во время рисования окна: backend.menu бросает KeyboardInterrupt
        app.backend.menu = raise_interrupt
        self.assertEqual(app.run(root), 130)


class TestStatusColumn(unittest.TestCase):
    def test_status_aligned_and_fit(self):
        fb = FakeBackend(answers=[None])
        app = MenuApp(fb)
        root = Screen("menu.root.title", items=[
            Item("a", "menu.install", status=lambda: "установлен"),
            Item("b", "menu.firmware"),
            Item("c", "menu.settings", status=lambda: "ru"),
            Item("d", "menu.about", enabled=False, status=lambda: "скрыт"),
        ])
        app.run(root)
        items = fb.calls[0][1][2]
        by_tag = dict(items)
        self.assertIn("[установлен]", by_tag["a"])
        self.assertIn("[ru]", by_tag["c"])
        self.assertNotIn("[", by_tag["b"])
        self.assertNotIn("скрыт", by_tag["d"])          # у отключённого статуса нет

    def test_status_error_is_unknown(self):
        fb = FakeBackend(answers=[None])
        app = MenuApp(fb)

        def boom():
            raise RuntimeError("x")
        root = Screen("menu.root.title", items=[Item("a", "menu.install", status=boom)])
        app.run(root)
        self.assertIn("[неизвестно]", dict(fb.calls[0][1][2])["a"])

    def test_default_selection_remembered(self):
        fb = FakeBackend(answers=["sub", "x", None, None])
        app = MenuApp(fb)
        root = Screen("menu.root.title", items=[
            Item("sub", "menu.firmware", items=[Item("x", "menu.fw.update"), Item("y", "menu.fw.reflash")]),
        ])
        app.run(root)
        menu_calls = [c for c in fb.calls if c[0] == "menu"]
        self.assertIsNone(menu_calls[0][2]["default"])         # корень
        self.assertIsNone(menu_calls[1][2]["default"])         # подменю, первый вход
        self.assertEqual(menu_calls[2][2]["default"], "x")     # перерисовка подменю - прежний выбор
        self.assertEqual(menu_calls[3][2]["default"], "sub")   # возврат в корень - прежний выбор


class TestTextWindows(unittest.TestCase):
    def test_short_text_msgbox(self):
        fb = FakeBackend()
        app = MenuApp(fb)
        app.show_text("about.title", "привет")
        self.assertEqual(fb.calls[0][0], "msgbox")

    def test_scrollable_short_text_opens_textbox_and_cleans_up(self):
        """show_scrollable - прокручиваемое окно даже для короткого текста (вывод этапа перед вопросом)."""
        fb = FakeBackend()
        app = MenuApp(fb)
        paths = []
        real_textbox = fb.textbox

        def spy(title, path):
            paths.append(path)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(f.read(), "план 1\nплан 2\n")
            real_textbox(title, path)
        fb.textbox = spy
        app.show_scrollable("stage.full_title", "план 1\nплан 2")
        self.assertEqual(fb.calls[0][0], "textbox")
        self.assertEqual(fb.calls[0][1][0], "Вывод этапа перед вопросом")
        self.assertFalse(os.path.isfile(paths[0]))           # временный файл удалён

    def test_term_size(self):
        self.assertEqual(MenuApp(FakeBackend(size=(30, 100))).term_size(), (30, 100))

    def test_long_text_textbox_temp_removed(self):
        fb = FakeBackend()
        app = MenuApp(fb)
        paths = []
        real_textbox = fb.textbox

        def spy(title, path):
            paths.append(path)
            self.assertTrue(os.path.isfile(path))
            real_textbox(title, path)
        fb.textbox = spy
        app.show_text("about.title", "\n".join("строка %d" % i for i in range(40)))
        self.assertEqual(fb.calls[0][0], "textbox")
        self.assertFalse(os.path.isfile(paths[0]))       # временный файл удалён

    def test_small_terminal_uses_textbox(self):
        """Порог msgbox - по высоте терминала: на 12 строках текст в 6 строк уже должен прокручиваться."""
        fb = FakeBackend(size=(12, 40))
        app = MenuApp(fb)
        app.show_text("about.title", "\n".join("строка %d" % i for i in range(6)))
        self.assertEqual(fb.calls[0][0], "textbox")

    def test_view_file_tail_content(self):
        """view_file читает только хвост: в окне - конец файла, а не начало."""
        import tempfile
        fb = FakeBackend()
        app = MenuApp(fb)
        shown = []
        real_textbox = fb.textbox

        def spy(title, path):
            with open(path, encoding="utf-8") as f:
                shown.append(f.read())
            real_textbox(title, path)
        fb.textbox = spy
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as f:
            for i in range(5000):
                f.write("строка %d\n" % i)               # ~80 КБ, хвост 8 КБ
            path = f.name
        try:
            app.view_file("Журнал", path, tail_bytes=8192)
            self.assertEqual(fb.calls[0][0], "textbox")
            self.assertLess(len(shown[0]), 20000)
            self.assertIn("строка 4999", shown[0])
            self.assertNotIn("строка 0\n", shown[0])
        finally:
            os.unlink(path)

    def test_view_file_tail_and_missing(self):
        import tempfile
        fb = FakeBackend()
        app = MenuApp(fb)
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as f:
            for i in range(200):
                f.write("строка %d\n" % i)
            path = f.name
        try:
            app.view_file("Журнал", path, tail_bytes=200)
            self.assertEqual(fb.calls[0][0], "textbox")
            app.view_file("Журнал", path + ".нет")
            self.assertEqual(fb.calls[1][0], "msgbox")
            self.assertIn("журнала нет", fb.calls[1][1][1])
        finally:
            os.unlink(path)

    def test_choose_and_confirm_wrappers(self):
        fb = FakeBackend(answers=["en", None])
        app = MenuApp(fb)
        self.assertEqual(app.choose("set.lang", [("ru", "lang.ru"), ("en", "lang.en")], default="ru"), "en")
        self.assertIsNone(app.confirm("Продолжить?"))


if __name__ == "__main__":
    unittest.main()
