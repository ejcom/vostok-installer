"""Тесты экранов информации (vostok/menu/diag.py) и входа команды menu (vostok/menu/cli_menu.py)."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
sys.path.insert(0, INSTALLER)

from tests.fakes import REG, Sandbox  # noqa: E402
from vostok import VostokError, cli, ui  # noqa: E402
from vostok.menu import cli_menu, i18n  # noqa: E402
from vostok.menu.actions import Facts  # noqa: E402
from vostok.menu.diag import Diagnostics  # noqa: E402
from vostok.menu.menu import MenuApp  # noqa: E402
from vostok.menu.whiptail import FakeBackend  # noqa: E402


class FakeTermStub:
    def size(self):
        return (24, 80)


class DiagCase(Sandbox):
    def setUp(self):
        super().setUp()
        i18n.set_lang("ru")
        self.fb = FakeBackend()
        self.app = MenuApp(self.fb)
        self.facts = Facts.from_environ({"HOME": str(self.home), "PRINTER_DATA": str(self.pd),
                                         "DEVICES_FILE": str(self.tmp / "devices.tsv"),
                                         "STATE_FILE": str(self.tmp / "flashed.tsv"),
                                         "KLIPPER_DIR": str(self.home / "klipper")})
        self.diag = Diagnostics(self.app, REG, self.facts, term=FakeTermStub(), backend=self.fb)


class TestDiag(DiagCase):
    def test_pinouts_text_ru_and_en(self):
        i18n.set_lang("ru")
        text = self.diag._pinout_text("octopus-pro-h723")
        self.assertIn("pinouts/BTT/Octopus_Pro/v1_1/pinout.jpg", text)
        self.assertIn("онлайн: https://github.com/ejcom/vostok-installer/blob/main/pinouts/", text)
        self.assertIn("В терминале картинки не отображаются", text)
        i18n.set_lang("en")
        text = self.diag._pinout_text("octopus-pro-h723")
        self.assertIn("online: https://github.com/", text)
        self.assertIn("Images cannot be shown", text)
        i18n.set_lang("ru")

    def test_pinouts_menu_shows_sheets_count(self):
        self.fb._answers = ["octopus-pro-h723", None]
        self.diag.pinouts()
        items = dict(self.fb.calls[0][1][2])
        self.assertIn("лист", items["octopus-pro-h723"])
        self.assertIn("Распиновка: Octopus Pro v1.1 H723", self.fb.calls[1][1][0])

    def test_pinouts_no_sheets_board(self):
        self.fb._answers = ["alps", None]
        self.diag.pinouts()
        self.assertIn("листа распиновки нет", self.fb.calls[1][1][1])

    def _spy_textbox(self):
        """Перехват textbox: содержимое временного файла до его удаления."""
        contents = []
        real = self.fb.textbox

        def spy(title, path):
            with open(path, encoding="utf-8") as f:
                contents.append(f.read())
            real(title, path)
        self.fb.textbox = spy
        return contents

    def test_boards_text(self):
        contents = self._spy_textbox()
        self.diag.boards()
        self.assertEqual(self.fb.calls[0][0], "textbox")            # 26 плат - длинный текст
        self.assertIn("octopus-pro-h723", contents[0])

    def test_state_files(self):
        with open(self.facts.devices_file, "w", encoding="utf-8") as f:
            f.write("0123\tstm32h723xx.config\tusb\n")
        with open(self.facts.cfg.state_file, "w", encoding="utf-8") as f:
            f.write("0123\tv0.12.0-5\n")
        self.diag.state_files()
        text = self.fb.calls[0][1][1]
        self.assertIn("stm32h723xx.config", text)
        self.assertIn("octopus-pro-h723", text)     # конфиг сопоставлен с платой реестра
        self.assertIn("v0.12.0-5", text)

    def test_logs_missing(self):
        self.diag.logs()
        self.assertEqual(self.fb.calls[0][0], "msgbox")
        self.assertIn("журнала нет", self.fb.calls[0][1][1])

    def test_logs_pick_and_view(self):
        (self.pd / "logs").mkdir(exist_ok=True)
        (self.pd / "logs" / "vostok_install.log").write_text("строка журнала\n" * 5, encoding="utf-8")
        contents = self._spy_textbox()
        self.fb._answers = [self.facts.log_of("vostok_install.log")]
        self.diag.logs()
        self.assertEqual(self.fb.calls[0][0], "menu")
        self.assertEqual(self.fb.calls[1][0], "textbox")
        self.assertIn("строка журнала", contents[0])

    def test_about(self):
        self.diag.about()
        text = self.fb.calls[0][1][1]
        self.assertIn("ejcom/vostok-installer", text)
        self.assertIn("fake", text)                                 # бэкенд и его путь

    def test_system_info(self):
        # Runner импортирован самим diag, поэтому цель патча - vostok.menu.diag.Runner
        with mock.patch("vostok.menu.diag.Runner", FakeRunnerLocal):
            self.diag.system_info()
        text = self.fb.calls[0][1][1]
        self.assertIn("python:", text)
        self.assertIn("klipper:", text)
        self.assertIn("active", text)


class FakeRunnerLocal:
    """Минимальный Runner для system_info: systemctl is-active -> active, остальное пусто."""

    def capture(self, cmd, **kw):
        return ""

    def run(self, cmd, **kw):
        import subprocess as sp
        return sp.CompletedProcess(list(cmd), 0, "active", "")

    def sudo(self, cmd, **kw):
        return self.run(cmd, **kw)


class TestMenuCli(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def tearDown(self):
        i18n.set_lang("ru")

    def test_help(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_menu.main(["--help"])
        self.assertEqual(rc, 0)
        self.assertIn("Использование: vostok_menu.sh", out.getvalue())

    def test_help_en(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_menu.main(["--lang", "en", "--help"])
        self.assertEqual(rc, 0)
        self.assertIn("Usage: vostok_menu.sh", out.getvalue())

    def test_version(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli_menu.main(["-V"])
        self.assertEqual((rc, out.getvalue().startswith("VOSTOK installer ")), (0, True))

    def test_unknown_option(self):
        err = io.StringIO()
        with redirect_stderr(err):
            with self.assertRaises(VostokError):
                cli_menu.main(["--nope"])

    def test_no_tty_bilingual_rc2(self):
        err = io.StringIO()
        with mock.patch.object(ui, "have_tty", return_value=False):
            with redirect_stderr(err):
                rc = cli_menu.main([])
        self.assertEqual(rc, 2)
        self.assertIn("терминал", err.getvalue())
        self.assertIn("terminal", err.getvalue())

    def test_bad_term(self):
        err = io.StringIO()
        with mock.patch.object(ui, "have_tty", return_value=True), \
                mock.patch.dict(os.environ, {"TERM": "dumb"}):
            with redirect_stderr(err):
                rc = cli_menu.main([])
        self.assertEqual(rc, 2)
        self.assertIn("TERM", err.getvalue())

    def test_no_backend_rc1(self):
        err = io.StringIO()
        with mock.patch.object(ui, "have_tty", return_value=True), \
                mock.patch.dict(os.environ, {"TERM": "xterm"}), \
                mock.patch.object(cli_menu.term.TerminalState, "open", lambda self: None), \
                mock.patch("vostok.menu.whiptail._which", return_value=None):
            with redirect_stderr(err):
                with self.assertRaises(VostokError) as cm:
                    cli_menu.main([])
        self.assertIn("whiptail", str(cm.exception))
        self.assertIn("dialog", str(cm.exception))

    def test_registered_in_cli(self):
        self.assertIn("menu", cli.COMMANDS)
        self.assertIs(cli.COMMANDS["menu"], cli_menu.main)

    def test_isolated_import(self):
        pr = subprocess.run([sys.executable, "-I", "-c",
                             "import sys; sys.path.insert(0, %r); import vostok.cli, vostok.menu, "
                             "vostok.menu.cli_menu" % INSTALLER],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(pr.returncode, 0, pr.stderr)


class TestLanguageScreen(unittest.TestCase):
    def test_first_run_saves_choice(self):
        # save_lang пишет в $XDG_CONFIG_HOME/vostok-installer/ui.json: изолируем, иначе
        # тест записывает язык в НАСТОЯЩИЙ ~/.config пользователя
        i18n.set_lang("ru")
        with tempfile.TemporaryDirectory() as xdg, \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg}):
            fb = FakeBackend(answers=["en"])
            cli_menu._first_run_language(fb)
            self.assertEqual(i18n.lang(), "en")
            saved = json.load(open(os.path.join(xdg, "vostok-installer", "ui.json"), encoding="utf-8"))
            self.assertEqual(saved["lang"], "en")
            cli_menu._first_run_language(FakeBackend(answers=["ru"]))
            self.assertEqual(i18n.lang(), "ru")
            saved = json.load(open(os.path.join(xdg, "vostok-installer", "ui.json"), encoding="utf-8"))
            self.assertEqual(saved["lang"], "ru")
        i18n.set_lang("ru")

    def test_esc_falls_back_to_locale(self):
        i18n.set_lang("ru")
        with tempfile.TemporaryDirectory() as xdg, \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg}):
            cli_menu._first_run_language(FakeBackend(answers=[None]))
        self.assertEqual(i18n.lang(), i18n.auto_locale())
        i18n.set_lang("ru")


if __name__ == "__main__":
    unittest.main()
