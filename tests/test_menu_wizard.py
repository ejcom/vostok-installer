"""Тесты мастеров (vostok/menu/wizard.py): сценарии ответов -> точные argv."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
sys.path.insert(0, INSTALLER)

from tests.fakes import REG, Sandbox  # noqa: E402
from vostok.menu import i18n  # noqa: E402
from vostok.menu.actions import Facts  # noqa: E402
from vostok.menu.menu import MenuApp  # noqa: E402
from vostok.menu.whiptail import FakeBackend  # noqa: E402
from vostok.menu.wizard import Wizard  # noqa: E402


class WizardCase(Sandbox):
    def setUp(self):
        super().setUp()
        i18n.set_lang("ru")
        self.fb = FakeBackend()
        self.app = MenuApp(self.fb)
        self.facts = Facts.from_environ({"HOME": str(self.home), "PRINTER_DATA": str(self.pd),
                                         "DEVICES_FILE": str(self.tmp / "devices.tsv")})
        self.wz = Wizard(self.app, REG, self.facts)


class TestInstallWizard(WizardCase):
    def test_full_path(self):
        # экраны: плата, головы, ALPS, источник, этапы, опции, сводка (show_text) + «Запустить?»
        self.fb._answers = ["octopus-pro-h723", "none", "1", "generate", ["flash", "config"],
                            ["dry"], True]
        argv = self.wz.install()
        self.assertIsNotNone(argv)
        self.assertEqual(argv[argv.index("--main") + 1], "octopus-pro-h723")
        self.assertEqual(argv[argv.index("--heads") + 1], "none")
        self.assertEqual(argv[argv.index("--alps") + 1], "1")
        self.assertEqual(argv[argv.index("--config-source") + 1], "generate")
        self.assertIn("--skip-software", argv)
        self.assertIn("--skip-button", argv)
        self.assertIn("--skip-theme", argv)
        self.assertNotIn("--skip-flash", argv)
        self.assertIn("--dry-run", argv)
        self.assertNotIn("-y", argv)                          # мастер никогда не передаёт -y

    def test_heads_with_flash_options(self):
        self.fb._answers = ["octopus-pro-h723", "v2", "0", "dfu", "katapult", "skip",
                            ["software", "flash", "config", "button", "theme"], [], True]
        argv = self.wz.install()
        self.assertIsNotNone(argv)
        self.assertEqual(argv[argv.index("--heads") + 1], "v2")
        self.assertEqual(argv[argv.index("--heads-flash") + 1], "dfu")
        self.assertEqual(argv[argv.index("--main-flash") + 1], "katapult")
        self.assertEqual(argv[argv.index("--config-source") + 1], "skip")
        self.assertNotIn("--dry-run", argv)

    def test_cancel_at_first_screen(self):
        self.fb._answers = [None]
        self.assertIsNone(self.wz.install())

    def test_cancel_at_summary(self):
        self.fb._answers = ["octopus-pro-h723", "none", "0", "standard", ["flash"], [], False]
        self.assertIsNone(self.wz.install())

    def test_ask_passes_no_flag(self):
        self.fb._answers = ["ask", "none", "ask", "standard", ["flash"], [], True]
        argv = self.wz.install()
        self.assertIsNotNone(argv)
        self.assertNotIn("--main", argv)
        self.assertNotIn("--alps", argv)


class TestOtherWizards(WizardCase):
    def test_flash_board_main(self):
        self.fb._answers = ["main", "ask", True]   # «что прошить», плата - спросить по ходу, запуск
        argv = self.wz.flash_board()
        self.assertIsNotNone(argv)
        self.assertIn("--skip-software", argv)
        self.assertIn("--skip-config", argv)
        self.assertIn("--reflash", argv)
        self.assertIn("--skip-board", argv)
        self.assertIn("heads", argv)

    def test_flash_board_cancel(self):
        self.fb._answers = [None]
        self.assertIsNone(self.wz.flash_board())

    def test_update_flags(self):
        self.fb._answers = [["force", "git"], True]
        argv = self.wz.update()
        self.assertEqual(argv, ["--force-flash", "--git-update"])

    def test_update_blocked_while_printing(self):
        from unittest import mock
        import vostok.menu.wizard as wizard_mod
        with mock.patch.object(wizard_mod, "printing_now", return_value=True):
            self.fb._answers = []
            self.assertIsNone(self.wz.update())
            self.assertEqual(self.fb.calls[-1][0], "msgbox")

    def test_check_can(self):
        self.fb._answers = [True]
        self.assertEqual(self.wz.check_can(), ["--check-can"])
        self.fb._answers = [False]
        self.assertIsNone(self.wz.check_can())

    def test_configure_minimal(self):
        self.fb._answers = ["ask", "none", "2", "generate", False]
        argv = self.wz.configure()
        self.assertEqual(argv, ["--heads", "none", "--alps", "2", "--config-source", "generate"])

    def test_button_macro(self):
        self.fb._answers = ["macro"]
        self.assertEqual(self.wz.button(), ["--with-macro"])
        self.fb._answers = ["uninstall"]
        self.assertEqual(self.wz.button(), ["--uninstall"])

    def test_theme_uninstall(self):
        self.fb._answers = ["uninstall"]
        self.assertEqual(self.wz.fluidd_theme(), ["--uninstall"])
        self.fb._answers = ["install"]
        self.assertEqual(self.wz.ks_theme(), [])


if __name__ == "__main__":
    unittest.main()
