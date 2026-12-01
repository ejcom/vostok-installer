"""Тесты слоя «вопросы окнами» (vostok/menu/prompts.py): семантика -y, dry-run, Esc, возврат значений."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
sys.path.insert(0, INSTALLER)

from tests.fakes import Sandbox  # noqa: E402
from vostok import ui  # noqa: E402
from vostok.menu import i18n, prompts  # noqa: E402
from vostok.menu.whiptail import FakeBackend  # noqa: E402


class TestRouted(Sandbox):
    def setUp(self):
        super().setUp()
        self._saved = (ui.ask_yn, ui.ask_choice, ui.confirm, ui.pause_hw, ui.have_tty, ui.need_tty)
        i18n.set_lang("ru")

    def tearDown(self):
        (ui.ask_yn, ui.ask_choice, ui.confirm, ui.pause_hw, ui.have_tty, ui.need_tty) = self._saved
        i18n.set_lang("ru")
        super().tearDown()

    def test_restored_after(self):
        fb = FakeBackend()
        with prompts.routed(fb):
            self.assertTrue(ui.have_tty())
        self.assertEqual(ui.have_tty, self._saved[4])
        self.assertEqual(ui.ask_yn, self._saved[0])

    def test_restored_after_exception(self):
        fb = FakeBackend()
        try:
            with prompts.routed(fb):
                raise RuntimeError("бум")
        except RuntimeError:
            pass
        self.assertEqual(ui.ask_yn, self._saved[0])

    def test_ask_yn(self):
        fb = FakeBackend(answers=[True, False, None])
        with prompts.routed(fb):
            self.assertTrue(ui.ask_yn("Вопрос?", "n"))
            self.assertFalse(ui.ask_yn("Вопрос?", "y"))
            self.assertFalse(ui.ask_yn("Вопрос?", "y"))      # Esc -> «Нет», даже если умолчание «да»
        self.assertEqual(fb.calls[0][0], "yesno")
        self.assertTrue(fb.calls[0][2]["default_yes"] is False)

    def test_ask_yn_yes_flag_no_window(self):
        fb = FakeBackend()
        ui.set_options(yes=True, dry_run=False, log_file=None)
        try:
            with prompts.routed(fb):
                self.assertTrue(ui.ask_yn("Вопрос?", "y"))
                self.assertFalse(ui.ask_yn("Вопрос?", "n"))
            self.assertEqual(fb.calls, [])
        finally:
            ui.set_options(yes=False, dry_run=False, log_file=None)

    def test_ask_choice_returns_original(self):
        opts = ["Повторить", "Пропустить эту плату"]
        fb = FakeBackend(answers=["Пропустить эту плату"])
        with prompts.routed(fb):
            ans = ui.ask_choice("Что делать?", "Повторить", opts)
        self.assertEqual(ans, "Пропустить эту плату")        # исходное значение, с ним сравнивает поток
        args, kwargs = fb.calls[0][1], fb.calls[0][2]
        self.assertEqual(kwargs["default"], "Повторить")

    def test_ask_choice_esc_default(self):
        fb = FakeBackend()
        with prompts.routed(fb):
            self.assertEqual(ui.ask_choice("Вопрос?", "второй", ["первый", "второй"]), "второй")

    def test_ask_choice_esc_abort(self):
        """Меню повтора прошивки: Esc выбирает последний пункт («Прервать установку»)."""
        opts = ["Повторить", "Пропустить эту плату", prompts.ABORT_OPTION]
        fb = FakeBackend()
        with prompts.routed(fb):
            self.assertEqual(ui.ask_choice("Что делать?", "Повторить", opts), prompts.ABORT_OPTION)
        opts2 = ["Повторить", "Пропустить эту плату"]      # без пункта отмены - умолчание
        fb2 = FakeBackend()
        with prompts.routed(fb2):
            self.assertEqual(ui.ask_choice("Что делать?", "Повторить", opts2), "Повторить")

    def test_confirm(self):
        fb = FakeBackend(answers=[None, True])
        with prompts.routed(fb):
            self.assertFalse(ui.confirm("Продолжить?"))      # Esc -> нет
            self.assertTrue(ui.confirm("Продолжить?"))

    def test_pause_hw_plain(self):
        log = self.tmp / "menu.log"
        ui.set_options(yes=False, dry_run=False, log_file=log)
        fb = FakeBackend()
        try:
            with prompts.routed(fb):
                ans = ui.pause_hw("Переведите плату в DFU и нажмите Enter.")
            self.assertEqual(ans, "")
            self.assertIn(">>> Переведите плату", self.text())
            self.assertIn("ЖДЁМ ПОЛЬЗОВАТЕЛЯ: Переведите плату", log.read_text(encoding="utf-8"))
        finally:
            ui.set_options(yes=False, dry_run=False, log_file=None)

    def test_pause_hw_skip(self):
        fb = FakeBackend(answers=[False])
        with prompts.routed(fb):
            self.assertEqual(ui.pause_hw("Переведите плату в DFU.", True), "s")
        fb = FakeBackend(answers=[True, None])
        with prompts.routed(fb):
            self.assertEqual(ui.pause_hw("Переведите плату в DFU.", True), "")
            self.assertEqual(ui.pause_hw("Переведите плату в DFU.", True), "s")   # Esc -> пропустить DFU

    def test_pause_hw_dry_run(self):
        fb = FakeBackend()
        ui.set_options(yes=False, dry_run=True, log_file=None)
        try:
            with prompts.routed(fb):
                self.assertEqual(ui.pause_hw("Ждём."), "")
            self.assertEqual(fb.calls, [])
            self.assertIn("[dry-run] ожидание Enter", self.text())
        finally:
            ui.set_options(yes=False, dry_run=False, log_file=None)

    def test_translate_en(self):
        i18n.set_lang("en")
        fb = FakeBackend()
        with prompts.routed(fb, prompts.translate_en):
            ui.ask_yn("Продолжить с этим планом?", "y")
        text = fb.calls[0][1][1]
        self.assertEqual(text, "Continue with this plan?")
        i18n.set_lang("ru")


if __name__ == "__main__":
    unittest.main()
