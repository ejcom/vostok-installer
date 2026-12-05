"""Тесты языка интерфейса меню (vostok/menu/i18n.py): полнота словаря, сохранение, разрешение языка."""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
sys.path.insert(0, INSTALLER)

from vostok import VostokError  # noqa: E402
from vostok.menu import i18n  # noqa: E402

_PLACEHOLDER = re.compile(r"\{([a-z_0-9]+)\}")


class TestStrings(unittest.TestCase):
    def test_every_key_bilingual(self):
        for key, entry in i18n._STRINGS.items():
            for lg in i18n.LANGS:
                self.assertTrue(entry.get(lg), "нет %s у %s" % (lg, key))

    def test_placeholders_match(self):
        for key, entry in i18n._STRINGS.items():
            sets = [set(_PLACEHOLDER.findall(entry[lg])) for lg in i18n.LANGS]
            self.assertEqual(sets[0], sets[1], "плейсхолдеры %s не совпадают: %s" % (key, sets))

    def test_tr_and_fallback(self):
        i18n.set_lang("ru")
        self.assertEqual(i18n.tr("btn.back"), "Назад")
        self.assertEqual(i18n.tr("Manta M8P V2.0"), "Manta M8P V2.0")   # не ключ - как есть
        self.assertEqual(i18n.tr("st.entries", n=3), "записей: 3")
        i18n.set_lang("en")
        self.assertEqual(i18n.tr("btn.back"), "Back")
        i18n.set_lang("ru")

    def test_tr2_both(self):
        text = i18n.tr2("err.no_tty")
        self.assertIn("терминал", text)
        self.assertIn("terminal", text)

    def test_alps_extras_strings(self):
        """Новые пункты меню и флажков мастера (AutoPA, показания ALPS) и их статусы."""
        i18n.set_lang("ru")
        self.assertEqual(i18n.tr("menu.sv.autopa"), "AutoPA (калибровка PA по ALPS)")
        self.assertEqual(i18n.tr("menu.sv.alpsdisp"), "Показания ALPS на экранах")
        self.assertEqual(i18n.tr("wz.stage.autopa"), "AutoPA — калибровка PA по датчику (сторонний)")
        self.assertEqual(i18n.tr("wz.stage.alpsdisp"), "Показания ALPS в датчиках")
        self.assertEqual(i18n.tr("st.enabled"), "включены")
        self.assertEqual(i18n.tr("st.disabled"), "выключены")
        i18n.set_lang("en")
        self.assertEqual(i18n.tr("menu.sv.autopa"), "AutoPA (PA calibration via ALPS)")
        self.assertEqual(i18n.tr("menu.sv.alpsdisp"), "ALPS readings on displays")
        self.assertEqual(i18n.tr("wz.stage.autopa"), "AutoPA — PA calibration (third-party)")
        self.assertEqual(i18n.tr("wz.stage.alpsdisp"), "ALPS readings in the sensors card")
        self.assertEqual(i18n.tr("st.enabled"), "enabled")
        self.assertEqual(i18n.tr("st.disabled"), "disabled")
        i18n.set_lang("ru")

    def test_alps_calibrate_strings(self):
        """Пункт калибровки ALPS, его статусы и пояснение мастера."""
        i18n.set_lang("ru")
        self.assertEqual(i18n.tr("menu.sv.alpscal"), "Калибровка датчиков ALPS")
        self.assertEqual(i18n.tr("st.alpscal.ok", n=1, m=2), "откалибровано: 1 из 2")
        self.assertEqual(i18n.tr("st.alpscal.none"), "не откалиброваны")
        self.assertIn("SAVE_CONFIG", i18n.tr("wz.alpscal.text"))
        i18n.set_lang("en")
        self.assertEqual(i18n.tr("menu.sv.alpscal"), "ALPS sensor calibration")
        self.assertEqual(i18n.tr("st.alpscal.ok", n=1, m=2), "calibrated: 1 of 2")
        self.assertEqual(i18n.tr("st.alpscal.none"), "not calibrated")
        self.assertIn("SAVE_CONFIG", i18n.tr("wz.alpscal.text"))
        i18n.set_lang("ru")
        i18n.set_lang("ru")


class TestResolve(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")

    def tearDown(self):
        i18n.set_lang("ru")

    def test_normalize(self):
        self.assertEqual(i18n.normalize_lang("ru"), "ru")
        self.assertEqual(i18n.normalize_lang("EN"), "en")
        self.assertEqual(i18n.normalize_lang("ru_RU.UTF-8"), "ru")
        with self.assertRaises(VostokError):
            i18n.normalize_lang("xx")

    def test_auto_locale(self):
        self.assertEqual(i18n.auto_locale({"LANG": "ru_RU.UTF-8"}), "ru")
        self.assertEqual(i18n.auto_locale({"LANG": "en_US.UTF-8"}), "en")
        self.assertEqual(i18n.auto_locale({"LC_ALL": "C.UTF-8"}), "en")
        self.assertEqual(i18n.auto_locale({}), "en")

    def test_saved_and_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"HOME": tmp}
            self.assertEqual(i18n.saved_lang(env), "")
            i18n.save_lang("en", env)
            self.assertEqual(i18n.saved_lang(env), "en")
            i18n.save_lang("xx", env)                       # неверный язык не сохраняется
            self.assertEqual(i18n.saved_lang(env), "en")
            path = i18n.state_path(env)
            self.assertTrue(str(Path(tmp) / ".config" / "vostok-installer") in str(path))
            # XDG_CONFIG_HOME переопределяет базу
            self.assertTrue(i18n.state_path({"XDG_CONFIG_HOME": tmp}).is_relative_to(Path(tmp))
                            if hasattr(Path, "is_relative_to")
                            else str(tmp) in str(i18n.state_path({"XDG_CONFIG_HOME": tmp})))
            # битый json - пусто
            path.write_text("{нет json", encoding="utf-8")
            self.assertEqual(i18n.saved_lang(env), "")


if __name__ == "__main__":
    unittest.main()
