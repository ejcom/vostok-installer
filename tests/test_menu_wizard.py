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
        # экраны: плата, головы, ALPS, способ ALPS (при датчиках), источник, этапы, опции, сводка + «Запустить?»
        self.fb._answers = ["octopus-pro-h723", "none", "1", "dfu", "generate", ["flash", "config"],
                            ["dry"], True]
        argv = self.wz.install()
        self.assertIsNotNone(argv)
        self.assertEqual(argv[argv.index("--main") + 1], "octopus-pro-h723")
        self.assertEqual(argv[argv.index("--heads") + 1], "none")
        self.assertEqual(argv[argv.index("--alps") + 1], "1")
        self.assertEqual(argv[argv.index("--alps-flash") + 1], "dfu")
        self.assertEqual(argv[argv.index("--config-source") + 1], "generate")
        self.assertIn("--skip-software", argv)
        self.assertIn("--skip-button", argv)
        self.assertIn("--skip-theme", argv)
        self.assertIn("--skip-klipperscreen", argv)                # флажок KlipperScreen снят
        self.assertNotIn("--skip-flash", argv)
        self.assertIn("--dry-run", argv)
        self.assertNotIn("-y", argv)                          # мастер никогда не передаёт -y
        # в сводке снятые этапы не показаны, ставимые - показаны
        summary = next(c for c in self.fb.calls if c[0] == "msgbox" and "Эквивалент в терминале" in c[1][1])
        self.assertNotIn("KlipperScreen (сенсорный экран)", summary[1][1])
        self.assertIn("Прошивка плат", summary[1][1])

    def test_alps_flash_katapult_and_ask_variants(self):
        self.fb._answers = ["octopus-pro-h723", "none", "2", "katapult", "standard", ["flash"], [], True]
        argv = self.wz.install()
        self.assertIsNotNone(argv)
        self.assertEqual(argv[argv.index("--alps-flash") + 1], "katapult")
        self.fb._answers = ["octopus-pro-h723", "none", "1", "ask", "standard", ["flash"], [], True]
        argv = self.wz.install()
        self.assertIsNotNone(argv)
        self.assertNotIn("--alps-flash", argv)                # «спросить по ходу» - флага нет
        self.fb._answers = ["octopus-pro-h723", "none", "1", None]
        self.assertIsNone(self.wz.install())                  # Esc на экране способа - отмена мастера

    def test_heads_with_flash_options(self):
        self.fb._answers = ["octopus-pro-h723", "v2", "0", "dfu", "katapult", "skip",
                            ["software", "ks", "flash", "config", "button", "theme"], [], True]
        argv = self.wz.install()
        self.assertIsNotNone(argv)
        self.assertEqual(argv[argv.index("--heads") + 1], "v2")
        self.assertEqual(argv[argv.index("--heads-flash") + 1], "dfu")
        self.assertEqual(argv[argv.index("--main-flash") + 1], "katapult")
        self.assertEqual(argv[argv.index("--config-source") + 1], "skip")
        self.assertNotIn("--alps-flash", argv)                # датчиков нет - экрана способа ALPS нет
        self.assertNotIn("--dry-run", argv)
        self.assertNotIn("--skip-klipperscreen", argv)        # KlipperScreen включён по умолчанию

    def test_klipperscreen_is_a_separate_stage(self):
        """«KlipperScreen» - отдельный этап: флажок действует и при снятом этапе ПО (на готовом принтере
        ставят только KlipperScreen и темы). Живой прогон 2026-12-02: с привязкой к этапу ПО флажок
        молча отбрасывался и KlipperScreen не ставился. В чек-листе он второй, включён."""
        self.fb._answers = ["octopus-pro-h723", "none", "0", "standard", ["ks", "theme"], [], True]
        argv = self.wz.install()
        self.assertIsNotNone(argv)
        self.assertIn("--skip-software", argv)                    # этап ПО снят
        self.assertNotIn("--skip-klipperscreen", argv)            # KlipperScreen всё равно ставится
        self.assertNotIn("--skip-theme", argv)
        items = self.fb.calls[4][1][2]                         # экран «Этапы установки»
        self.assertEqual([t for t, _, _ in items], ["software", "ks", "flash", "config", "button", "theme"])
        self.assertEqual([on for _, _, on in items], [True] * 6)
        self.assertEqual(items[1][1], "KlipperScreen (сенсорный экран)")
        summary = next(c for c in reversed(self.fb.calls) if c[0] == "msgbox" and "Эквивалент в терминале" in c[1][1])
        self.assertIn("Этапы установки: KlipperScreen (сенсорный экран), Темы", summary[1][1])
        self.fb._answers = ["octopus-pro-h723", "none", "0", "standard", ["software", "flash", "theme"], [], True]
        argv = self.wz.install()
        self.assertIn("--skip-klipperscreen", argv)               # снят сам флажок KlipperScreen

    def test_alps_extras_in_checklist(self):
        """При ALPS в чек-листе этапов два лишних флажка (AutoPA, показания ALPS), оба без галочки;
        снятые по умолчанию дают --no-* в argv (поток install молча пропустит оба)."""
        self.fb._answers = ["octopus-pro-h723", "none", "1", "dfu", "standard",
                            ["software", "ks", "flash", "config", "button", "theme"], [], True]
        argv = self.wz.install()
        self.assertIsNotNone(argv)
        items = self.fb.calls[5][1][2]                        # экран «Этапы установки» (после способа ALPS)
        self.assertEqual([t for t, _, _ in items],
                         ["software", "ks", "flash", "config", "button", "theme", "autopa", "alpsdisp"])
        self.assertEqual([on for _, _, on in items], [True] * 6 + [False] * 2)
        self.assertIn("--no-autopa", argv)
        self.assertIn("--no-alps-display", argv)
        self.assertNotIn("--autopa", argv)
        self.assertNotIn("--alps-display", argv)
        summary = next(c for c in reversed(self.fb.calls)
                       if c[0] == "msgbox" and "Эквивалент в терминале" in c[1][1])
        self.assertNotIn("AutoPA — калибровка PA по датчику", summary[1][1])   # сводка - только включённые

    def test_alps_stage_autopa_on(self):
        self.fb._answers = ["octopus-pro-h723", "none", "1", "dfu", "standard", ["flash", "autopa"], [], True]
        argv = self.wz.install()
        self.assertIsNotNone(argv)
        self.assertIn("--autopa", argv)
        self.assertNotIn("--no-autopa", argv)
        self.assertIn("--no-alps-display", argv)              # второй остался выключенным
        self.assertNotIn("--alps-display", argv)
        summary = next(c for c in reversed(self.fb.calls)
                       if c[0] == "msgbox" and "Эквивалент в терминале" in c[1][1])
        self.assertIn("AutoPA — калибровка PA по датчику (сторонний)", summary[1][1])
        self.assertNotIn("Показания ALPS в датчиках", summary[1][1])

    def test_alps_stage_alpsdisp_on(self):
        self.fb._answers = ["octopus-pro-h723", "none", "2", "katapult", "standard",
                            ["flash", "alpsdisp"], [], True]
        argv = self.wz.install()
        self.assertIsNotNone(argv)
        self.assertIn("--alps-display", argv)
        self.assertNotIn("--no-alps-display", argv)
        self.assertIn("--no-autopa", argv)                    # AutoPA остался выключенным
        self.assertNotIn("--autopa", argv)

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
        self.assertNotIn("--alps-flash", argv)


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

    def test_flash_board_heads_none_warns(self):
        """«Только платы голов» + «нет»: окно-предупреждение; Нет отменяет, Да даёт пустой прогон."""
        self.fb._answers = ["heads", "none", "0", False]
        self.assertIsNone(self.wz.flash_board())
        self.assertEqual(self.fb.calls[3][0], "yesno")          # окно-предупреждение
        self.assertIn("прошивать будет нечего", self.fb.calls[3][1][1])
        self.assertFalse(self.fb.calls[3][2]["default_yes"])    # по умолчанию - отмена
        self.fb._answers = ["heads", "none", "0", True, True]   # предупреждение Да, сводка - запуск
        argv = self.wz.flash_board()
        self.assertIsNotNone(argv)
        self.assertIn("--heads", argv)
        self.assertIn("none", argv)
        self.assertNotIn("--heads-flash", argv)                 # прошивать нечего - способ не спрашиваем

    def test_flash_board_heads_real_board_asks_flash_way(self):
        self.fb._answers = ["heads", "v2", "0", "dfu", "dfu", True]
        argv = self.wz.flash_board()
        self.assertIsNotNone(argv)
        self.assertIn("--heads-flash", argv)
        self.assertIn("--main-flash", argv)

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
        # после выбора действия - окно подтверждения «Запустить?» (умолчание Нет)
        self.fb._answers = ["macro", True]
        self.assertEqual(self.wz.button(), ["--with-macro"])
        self.assertEqual(self.fb.calls[1][0], "yesno")
        self.assertFalse(self.fb.calls[1][2]["default_yes"])
        self.fb._answers = ["uninstall", False]
        self.assertIsNone(self.wz.button())

    def test_theme_uninstall(self):
        self.fb._answers = ["uninstall", True]
        self.assertEqual(self.wz.fluidd_theme(), ["--uninstall"])
        self.fb._answers = ["install", False]
        self.assertIsNone(self.wz.ks_theme())
        self.fb._answers = ["install", True]
        self.assertEqual(self.wz.ks_theme(), [])

    def test_autopa_and_alps_display_integrations(self):
        """«AutoPA» и «Показания ALPS» - как темы: действие (установить/удалить), подтверждение, argv."""
        self.fb._answers = ["uninstall", True]
        self.assertEqual(self.wz.autopa(), ["--uninstall"])
        self.assertEqual(self.fb.calls[0][1][0], "AutoPA (калибровка PA по ALPS)")
        self.fb._answers = ["install", False]
        self.assertIsNone(self.wz.alps_display())
        self.fb._answers = ["install", True]
        self.assertEqual(self.wz.alps_display(), [])
        self.assertEqual(self.fb.calls[2][1][0], "Показания ALPS на экранах")

    def test_alps_calibrate_wizard(self):
        """Калибровка ALPS: пояснение, подтверждение; Esc на подтверждении - отмена."""
        self.fb._answers = [True]
        self.assertEqual(self.wz.alps_calibrate(), [])
        self.assertEqual(self.fb.calls[0][0], "msgbox")            # пояснение
        self.assertIn("SAVE_CONFIG", self.fb.calls[0][1][1])
        self.fb._answers = [None]
        self.assertIsNone(self.wz.alps_calibrate())                # Esc на «Запустить?»

    def test_alps_labels(self):
        """ALPS подписывается словами, а не голыми «0/1/2» (рядом с номерами пунктов путало)."""
        self.fb._answers = ["2"]
        self.wz.pick_alps()
        items = self.fb.calls[0][1][2]
        self.assertEqual([lbl for _, lbl in items], ["спросить по ходу работы", "нет датчиков",
                                                     "один датчик", "два датчика"])

    def test_flash_alps_default_from_hardware(self):
        """В «Прошить плату заново» умолчание ALPS - найденное число (как в мастере установки)."""
        from unittest import mock
        import vostok.menu.wizard as wizard_mod
        with mock.patch.object(wizard_mod.Wizard, "_guess_alps", return_value="2"):
            self.fb._answers = ["alps", "2", "katapult", True]
            argv = self.wz.flash_board()
        self.assertEqual(self.fb.calls[1][2]["default"], "2")
        self.assertIsNotNone(argv)
        self.assertEqual(argv[argv.index("--alps-flash") + 1], "katapult")


if __name__ == "__main__":
    unittest.main()
