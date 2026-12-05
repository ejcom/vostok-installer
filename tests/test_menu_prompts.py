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
from vostok.menu.term import wrap  # noqa: E402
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

    def test_ask_text_window(self):
        fb = FakeBackend(answers=["1200"])
        with prompts.routed(fb):
            self.assertEqual(ui.ask_text("Нагрузка, граммов:", default="1000"), "1200")
        self.assertEqual(fb.calls[0][0], "input")
        self.assertEqual(fb.calls[0][1], ("", "Нагрузка, граммов: [1000]"))
        self.assertEqual(fb.calls[0][2]["default"], "1000")

    def test_ask_text_esc_aborts(self):
        fb = FakeBackend()
        with prompts.routed(fb):
            with self.assertRaises(ui.UserAbort):
                ui.ask_text("Нагрузка, граммов:")

    def test_ask_text_check_error_shown_and_loops(self):
        fb = FakeBackend(answers=["10", "1200"])
        check = lambda v: None if v == "1200" else "Граммов должно быть от 50 до 25000."  # noqa: E731
        with prompts.routed(fb):
            self.assertEqual(ui.ask_text("Нагрузка, граммов:", default="1000", check=check), "1200")
        self.assertEqual(fb.calls[1][0], "msgbox")      # окно с ошибкой проверки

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

    def test_no_ctx_window_has_no_title(self):
        """Без контекста этапа окно как раньше: пустой заголовок, только вопрос."""
        fb = FakeBackend()
        with prompts.routed(fb):
            ui.ask_yn("Вопрос?", "n")
        self.assertEqual(fb.calls[0][1], ("", "Вопрос?"))


class TestRoutedContext(Sandbox):
    """Контекст этапа в окнах-вопросах: заголовок этапа, хвост вывода под вопросом,
    прокручиваемое окно вывода перед критичными вопросами (живой прогон 1.11: «Продолжить с этим
    планом?» и «Всё равно подключить chamber_heater.cfg?» пользователь видел без плана и списка конфликтов)."""

    def setUp(self):
        super().setUp()
        self._saved = (ui.ask_yn, ui.ask_choice, ui.confirm, ui.pause_hw, ui.have_tty, ui.need_tty)
        i18n.set_lang("ru")
        self.lines = []
        self.shown = []          # (заголовок, текст) прокручиваемых окон

    def tearDown(self):
        (ui.ask_yn, ui.ask_choice, ui.confirm, ui.pause_hw, ui.have_tty, ui.need_tty) = self._saved
        i18n.set_lang("ru")
        super().tearDown()

    def ctx(self, size=(24, 80), title="Установка"):
        return prompts.StageContext(
            title=title, lines=lambda: list(self.lines), size=lambda: size,
            full=lambda: "\n".join(self.lines) or "",
            show_full=lambda t, text: self.shown.append((t, text)))

    HEAD = "··· последние строки вывода этапа ···"

    def test_yesno_tail_and_title(self):
        """Вопрос сверху, ниже - последние 5 строк вывода этапа, окно с заголовком этапа."""
        self.lines = list("abcdefg")
        fb = FakeBackend(answers=[True])
        with prompts.routed(fb, ctx=self.ctx()):
            self.assertTrue(ui.ask_yn("Вопрос?", "n"))
        self.assertEqual(fb.calls[0][1][:2], ("Установка", "Вопрос?\n\n" + self.HEAD + "\nc\nd\ne\nf\ng"))

    def test_tail_fit_and_skip_blank(self):
        long = "x" * 120
        self.lines = ["", "   ", long, ""]
        fb = FakeBackend()
        with prompts.routed(fb, ctx=self.ctx()):
            ui.ask_yn("Вопрос?", "n")
        tail = fb.calls[0][1][1].split("\n")[-1]
        self.assertTrue(tail.endswith("…"))
        self.assertLessEqual(len(tail), 74)          # не шире текста окна: перенос не нужен
        self.assertNotIn(long, fb.calls[0][1][1])

    def test_no_output_question_only(self):
        fb = FakeBackend()
        with prompts.routed(fb, ctx=self.ctx(title="Установка")):
            ui.ask_yn("Вопрос?", "n")
        self.assertEqual(fb.calls[0][1][:2], ("Установка", "Вопрос?"))

    def test_small_terminal_drops_oldest_tail_lines(self):
        """Окно да/нет не прокручивается: не влезающее теряется, поэтому хвост укорачивается - вопрос остаётся."""
        self.lines = ["строка %d" % i for i in range(10)]
        fb = FakeBackend()
        with prompts.routed(fb, ctx=self.ctx(size=(12, 40))):
            ui.ask_yn("Вопрос?", "n")
        text = fb.calls[0][1][1]
        self.assertTrue(text.startswith("Вопрос?\n\n"))
        self.assertTrue(text.endswith("\nстрока 9"))          # осталась самая свежая строка
        self.assertNotIn("строка 8", text)
        self.assertLessEqual(len(wrap(text, 34)), 12 - 7)     # в бюджет высоты
        with prompts.routed(fb, ctx=self.ctx(size=(8, 40))):
            ui.ask_yn("Вопрос?", "n")
        self.assertEqual(fb.calls[1][1][1], "Вопрос?")        # совсем низкий терминал - только вопрос

    def test_confirm_gets_tail_too(self):
        self.lines = ["строка 1", "строка 2"]
        fb = FakeBackend(answers=[True])
        with prompts.routed(fb, ctx=self.ctx()):
            self.assertTrue(ui.confirm("Запустить?"))
        self.assertEqual(fb.calls[0][1][:2], ("Установка", "Запустить?\n\n" + self.HEAD + "\nстрока 1\nстрока 2"))
        self.assertEqual(self.shown, [])                      # не критичный - без прокручиваемого окна

    def test_choice_and_pause_title_only(self):
        """Меню выбора и пауза DFU самодостаточны - им только заголовок этапа, без хвоста."""
        self.lines = ["шум 1", "шум 2"]
        fb = FakeBackend(answers=["второй"])
        with prompts.routed(fb, ctx=self.ctx()):
            self.assertEqual(ui.ask_choice("Что делать?", "первый", ["первый", "второй"]), "второй")
            ui.pause_hw("Переведите плату в DFU и нажмите Enter.")
        self.assertEqual(fb.calls[0][1][:2], ("Установка", "Что делать?"))
        self.assertEqual(fb.calls[1][:2], ("msgbox", ("Установка", "Переведите плату в DFU и нажмите Enter.")))

    def test_critical_shows_scrollable_first(self):
        """«Продолжить с этим планом?»: сначала прокручиваемое окно всего вывода, затем да/нет с хвостом."""
        self.lines = ["план %d" % i for i in range(12)]
        fb = FakeBackend(answers=[True])
        with prompts.routed(fb, ctx=self.ctx()):
            self.assertTrue(ui.ask_yn("Продолжить с этим планом?", "y"))
        self.assertEqual([c[0] for c in fb.calls], ["yesno"])
        self.assertEqual(len(self.shown), 1)
        title, text = self.shown[0]
        self.assertEqual(title, "Вывод этапа перед вопросом")
        self.assertTrue(text.startswith("Esc или Tab → Enter — к вопросу.\n\n"))
        for i in range(12):                                    # весь вывод, не только последние 5 строк
            self.assertIn("план %d" % i, text)
        q = fb.calls[0][1][1]
        self.assertTrue(q.startswith("Продолжить с этим планом?\n\n" + self.HEAD + "\n"))
        self.assertTrue(q.endswith("\nплан 11"))                # самая свежая строка - у кнопок
        for i in range(7, 12):
            self.assertIn("план %d" % i, q)
        self.assertNotIn("план 6\n", q)                         # старше 5 строк - только в прокручиваемом окне

    def test_critical_prefix_and_non_critical(self):
        self.lines = ["  - PA0: [extruder] heater_pin; [heater_generic chamber_heater] heater_pin"]
        fb = FakeBackend(answers=[False])
        with prompts.routed(fb, ctx=self.ctx()):
            ui.ask_yn("Всё равно подключить chamber_heater.cfg (пины придётся поменять вручную)?", "n")
            self.assertEqual(len(self.shown), 1)
            self.assertIn("PA0", self.shown[0][1])
            self.assertIn("PA0", fb.calls[0][1][1])            # и хвост под вопросом
            ui.ask_yn("Попробовать ещё раз (перевести в DFU нужную плату)?", "y")
        self.assertEqual(len(self.shown), 1)                  # обычный вопрос - без лишнего окна

    def test_critical_with_yes_flag_no_windows(self):
        self.lines = ["план"]
        fb = FakeBackend()
        ui.set_options(yes=True, dry_run=False, log_file=None)
        try:
            with prompts.routed(fb, ctx=self.ctx()):
                self.assertTrue(ui.ask_yn("Продолжить с этим планом?", "y"))
                self.assertTrue(ui.confirm("Продолжить?"))
            self.assertEqual(fb.calls, [])
            self.assertEqual(self.shown, [])
        finally:
            ui.set_options(yes=False, dry_run=False, log_file=None)

    def test_critical_without_output_no_prelude(self):
        fb = FakeBackend()
        with prompts.routed(fb, ctx=self.ctx()):
            ui.ask_yn("Выбрать другой файл электроники?", "y")
        self.assertEqual(self.shown, [])
        self.assertEqual(fb.calls[0][1][1], "Выбрать другой файл электроники?")

    def test_translate_en_keeps_tail_untranslated(self):
        """Английский: заголовки и вопрос переведены, вывод этапа - как напечатан (он на русском)."""
        i18n.set_lang("en")
        self.lines = ["План установки:", "  1. ALPS левый (T0)"]
        fb = FakeBackend()
        with prompts.routed(fb, prompts.translate_en, ctx=self.ctx()):
            ui.confirm("Продолжить?")
        self.assertEqual(self.shown[0][0], "Stage output before the question")
        self.assertTrue(self.shown[0][1].startswith("Esc or Tab → Enter — to the question.\n\n"))
        self.assertEqual(fb.calls[0][1][0], "Установка")      # заголовок этапа даёт вызывающий
        self.assertEqual(fb.calls[0][1][1], "Continue?\n\n··· last lines of the stage output ···\n"
                                              "План установки:\n  1. ALPS левый (T0)")

    def test_critical_constants_are_cli_constants(self):
        """Критичные вопросы - константы CLI-кода: если текст в CLI изменится, окно вывода молча
        перестанет показываться. Страж prompt_tr знает все вопросы - сверяемся с ним."""
        from vostok.menu import prompt_tr
        for q in prompts.CRITICAL_EXACT:
            self.assertIn(q, prompt_tr.EXACT, q)
        templates = prompt_tr.ru_templates()
        self.assertIn("Всё равно подключить %s (пины придётся поменять вручную)?", templates)

    def test_compose_without_ctx(self):
        self.assertEqual(prompts.compose(None, "Вопрос?"), "Вопрос?")


if __name__ == "__main__":
    unittest.main()
