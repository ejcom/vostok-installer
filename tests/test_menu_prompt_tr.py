"""Страж полноты перевода вопросов (vostok/menu/prompt_tr.py) и сами функции перевода.

AST-обход находит первый аргумент всех вызовов ui.ask_yn/ask_choice/confirm/pause_hw в коде
установщика и требует записи в EXACT (константа) или PATTERNS (шаблон с %s/%d). Неразрешимые
статически места допускаются только по форме аргумента: имя question или атрибут after_hint
(их значения тоже входят в таблицу). Новое место без перевода ломает этот тест.
"""
import ast
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
sys.path.insert(0, INSTALLER)

from vostok import flashing  # noqa: E402
from vostok.menu import prompt_tr  # noqa: E402

PROMPT_FUNCS = {"ask_yn", "ask_choice", "confirm", "pause_hw", "ask_text"}
FLOWS = ["install.py", "flashing.py", "configurator.py", "host.py", "update.py", "integrations.py",
         "alps_extras.py", "alps_calibrate.py"]


def _shape(node: ast.AST):
    """(вид, текст-шаблон): 'const' | 'pattern' | 'name' | 'unresolved'."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return ("const", node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) \
            and isinstance(node.left, ast.Constant) and isinstance(node.left.value, str):
        return ("pattern", node.left.value)
    if isinstance(node, ast.Name):
        return ("name", node.id)
    if isinstance(node, ast.Attribute):
        return ("unresolved-attr", node.attr)
    return ("unresolved", "")


def _name_templates(tree: ast.AST, name: str):
    """Шаблоны всех присваиваний Name = const/строка-%-формат в файле (для локальных q = "...")."""
    out = []
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
        for tgt in targets:
            if isinstance(tgt, ast.Name) and tgt.id == name:
                kind, text = _shape(node.value)
                if kind in ("const", "pattern"):
                    out.append((kind, text))
    return out


def collect_call_sites():
    """(файл, строка, функция, вид, шаблон) всех вызовов ui.<prompt_func>(...) в потоках."""
    sites = []
    for name in FLOWS:
        path = os.path.join(INSTALLER, "vostok", name)
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "ui"
                    and node.func.attr in PROMPT_FUNCS and node.args):
                continue
            kind, text = _shape(node.args[0])
            if kind == "name":
                candidates = _name_templates(tree, text)
                if candidates:
                    for ck, ct in candidates:
                        sites.append((name, node.lineno, node.func.attr, ck, ct))
                    continue
                sites.append((name, node.lineno, node.func.attr, "unresolved-name", text))
                continue
            if kind in ("const", "pattern"):
                sites.append((name, node.lineno, node.func.attr, kind, text))
            else:
                sites.append((name, node.lineno, node.func.attr, kind, text))
    return sites


class TestCoverageGuard(unittest.TestCase):
    def test_every_site_translated(self):
        unresolved = []
        for fname, lineno, func, kind, text in collect_call_sites():
            if kind == "const":
                self.assertIn(text, prompt_tr.EXACT,
                              "%s:%d %s: константа без перевода: %r" % (fname, lineno, func, text))
            elif kind == "pattern":
                self.assertIn(text, prompt_tr.ru_templates(),
                              "%s:%d %s: шаблон без перевода: %r" % (fname, lineno, func, text))
            else:
                unresolved.append((fname, lineno, func, kind, text))
        # неразрешимые - только параметр question (ask_board/drv_pick) и after_hint (шаблоны в PATTERNS)
        for fname, lineno, func, kind, mark in unresolved:
            if kind == "unresolved-name":
                self.assertEqual(mark, "question", "%s:%d: неожиданный неразрешимый аргумент %r"
                                 % (fname, lineno, mark))
            else:
                self.assertEqual((kind, mark), ("unresolved-attr", "after_hint"),
                                 "%s:%d: неожиданный неразрешимый аргумент %r" % (fname, lineno, mark))

    def test_whitelisted_values_in_table(self):
        # значения, приходящие через whitelisted места, тоже переведены
        self.assertIn("Тип драйверов:", prompt_tr.EXACT)         # drv_pick
        self.assertIn("Главная плата:", prompt_tr.EXACT)         # ask_board (install/configurator)
        for ru, _ in prompt_tr.PATTERNS:
            if "after" in ru.lower():
                continue
        for tmpl in ("Снимите джампер BOOT0 с %s и ДВАЖДЫ быстро нажмите RESET (одиночный RESET после "
                     "прошивки по DFU может не запустить katapult).",
                     "Верните джампер или перемычку входа в DFU в исходное положение и %s",
                     "Отпустите кнопку входа в DFU и %s"):
            self.assertIn(tmpl, prompt_tr.ru_templates())

    def test_dfu_hints_covered(self):
        self.assertIn(flashing.DEFAULT_DFU_HOW, prompt_tr.EXACT)
        boards_dir = os.path.join(INSTALLER, "boards")
        seen = 0
        for fn in sorted(os.listdir(boards_dir)):
            if not fn.endswith(".board"):
                continue
            with open(os.path.join(boards_dir, fn), encoding="utf-8") as f:
                for line in f:
                    m = re.match(r'^DFU_HINT="(.*)"\s*$', line)
                    if m and m.group(1):
                        seen += 1
                        self.assertIn(m.group(1), prompt_tr.EXACT,
                                      "DFU_HINT без перевода (%s): %r" % (fn, m.group(1)))
        self.assertGreaterEqual(seen, 15)

    def test_no_percent_left_compiled(self):
        for rx, _ in prompt_tr._patterns():
            self.assertTrue(rx.pattern.startswith("^") and rx.pattern.endswith("$"))


class TestTranslate(unittest.TestCase):
    def test_questions(self):
        t = prompt_tr.translate
        self.assertEqual(t("Продолжить с этим планом?"), "Continue with this plan?")
        self.assertEqual(t("Как прошить BIGTREETECH Octopus Pro V1.1 (H723)?"),
                         "How to flash BIGTREETECH Octopus Pro V1.1 (H723)?")
        self.assertEqual(t("Переведите ALPS левый (T0) в DFU и нажмите Enter."),
                         "Put ALPS левый (T0) into DFU mode and press Enter.")
        self.assertEqual(
            t("ALPS левый (T0): найден usb-xxx, Klipper v0.12.0 уже установлен. Пропустить прошивку?"),
            "ALPS левый (T0): found usb-xxx, Klipper v0.12.0 is already installed. Skip flashing?")
        self.assertEqual(
            t("BIGTREETECH Octopus Pro V1.1 (H723): поставьте джампер BOOT0 и нажмите RESET "
              "(после прошивки джампер снять)"),
            "BIGTREETECH Octopus Pro V1.1 (H723): fit the BOOT0 jumper and press RESET "
            "(remove the jumper after flashing)")
        self.assertEqual(t("Попробовать ещё раз (перевести в DFU нужную плату)?"),
                         "Try again (put the right board into DFU mode)?")
        self.assertEqual(t("Драйвер мотора X:"), "Driver for the X motor:")
        self.assertEqual(t("Какие драйверы стоят на плате?"),
                         "Which stepper drivers are installed on the board?")

    def test_option_values(self):
        t = prompt_tr.translate
        self.assertEqual(t("Повторить"), "Retry")
        self.assertEqual(t("Стандартный: стоковый main (заменит вашу электронику)"), "Standard: stock main (replaces your electronics)")
        self.assertEqual(t("Выбрать другой файл электроники?"), "Choose another electronics file?")
        self.assertEqual(t("TMC2240 (SPI)"), "TMC2240 (SPI)")          # латиница - как есть
        self.assertEqual(t("нет (пассивная плата, например fly miniAB)"),
                         "none (a passive board, e.g. fly miniAB)")

    def test_unknown_passthrough(self):
        t = prompt_tr.translate
        self.assertEqual(t("Manta M8P V2.0"), "Manta M8P V2.0")
        self.assertEqual(t(""), "")
        self.assertEqual(t("Совсем незнакомый вопрос без перевода?"),
                         "Совсем незнакомый вопрос без перевода?")


if __name__ == "__main__":
    unittest.main()
