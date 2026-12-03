"""Тесты vostok.cfgfile. Ожидаемые результаты mcu_merge/pin_conflicts зафиксированы литералами (сняты со старых утилит);
парные проверки heredoc правки printer.cfg и sed-функций модулей из lib/vostok_config.sh запускаются на тех же фикстурах."""
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALL = os.path.dirname(HERE)
sys.path.insert(0, INSTALL)

from vostok import VostokError, cfgfile  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
ROOT = os.path.join(FIX, "repo_root")
ELEC = "electronics_octopus_pro_v1.1_h723_5x2240_2xH36v1.3.cfg"
LEGACY_REWRITE = os.path.join(FIX, "legacy_rewrite_printer_cfg.py")   # heredoc из lib/vostok_config.sh 1.3a
LEGACY_MODULES = os.path.join(FIX, "legacy_modules.sh")

BLOCKS = (
    "[mcu]\ncanbus_uuid: 821a4dc3b8eb\n\n"                                          # OK
    "[mcu T0CB]\ncanbus_uuid: ffffffffffff\n\n"                                     # DIFF
    "[mcu alps]\nserial: /dev/serial/by-id/usb-Klipper_stm32f072xb_AAAA-if00\n\n"   # ADD
    "[mcu alps_t1]\nserial: ЗАПОЛНИТЕ\n")                                           # TODO

SAVE_CONFIG = ("\n#*# <---------------------- SAVE_CONFIG ---------------------->\n"
               "#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.\n"
               "#*#\n#*# [extruder]\n#*# control = pid\n")


def lines(results):
    return "".join(r.line() + "\n" for r in results)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def tree(self, name, printer=None):
        """Каталог конфига из фикстуры repo_root (printer.cfg, printer_base.cfg, electronics)."""
        d = self.root / name
        d.mkdir(parents=True, exist_ok=True)
        for f in ("printer.cfg", "printer_base.cfg", ELEC):
            shutil.copy(os.path.join(ROOT, f), str(d / f))
        if printer is not None:
            (d / "printer.cfg").write_text(printer, encoding="utf-8")
        return d

    def pair(self, printer=None):
        return self.tree("old", printer), self.tree("new", printer)

    def assertSameFiles(self, a, b):
        names = sorted(p.name for p in a.iterdir() if not p.name.startswith("printer.cfg."))
        self.assertEqual(names, sorted(p.name for p in b.iterdir() if not p.name.startswith("printer.cfg.")))
        for n in names:
            self.assertEqual((a / n).read_bytes(), (b / n).read_bytes(), n)


class ParsingTest(Base):
    def test_sections_basic(self):
        text = ("junk: 1\n[mcu]\nserial: /dev/x # комм\n#c: 1\n  indented: 2\nname:\n\n"
                "[ stepper   motor_x ]\nstep_pin: !PA1\nstep_pin: PA2\n; x: y\n")
        s = cfgfile.sections(text)
        self.assertEqual([x.name for x in s], ["mcu", "stepper motor_x"])
        self.assertEqual(s[0].opts, {"serial": "/dev/x", "name": ""})
        self.assertEqual(s[1].items, [("step_pin", " !PA1"), ("step_pin", " PA2")])
        self.assertEqual(s[1].opts, {"step_pin": "PA2"})

    def test_read_with_includes(self):
        d = self.root
        (d / "printer.cfg").write_text("[include a.cfg]\n[include sub/*.cfg]\n[x]\n", encoding="utf-8")
        (d / "a.cfg").write_text("[include printer.cfg]\n[a]\n", encoding="utf-8")  # цикл
        (d / "sub").mkdir()
        (d / "sub" / "b.cfg").write_text("[b]\n", encoding="utf-8")
        (d / "sub" / "c.cfg").write_text("[c]\n", encoding="utf-8")
        names = [s.name for s in cfgfile.sections(cfgfile.read_with_includes(d / "printer.cfg"))]
        self.assertEqual(names, ["include a.cfg", "include sub/*.cfg", "x", "include printer.cfg", "a", "b", "c"])
        self.assertEqual(cfgfile.read_with_includes(d / "nosuch.cfg"), "")

    def test_list_mcus(self):
        new = self.tree("new")
        self.assertEqual(cfgfile.list_mcus(new / "printer.cfg"),
                         [("mcu", "canbus_uuid", "821a4dc3b8eb"), ("mcu T0CB", "canbus_uuid", "bcc1147e110d"),
                          ("mcu T1CB", "canbus_uuid", "21ad41ca6772")])


class IncludeChainTest(Base):
    """include_chain: текст, которого ещё нет на диске; overlay - файлы, которые будут скопированы рядом."""
    ELEC_TXT = "[mcu T0CB]\nserial: /dev/x\n\n[extruder]\nheater_pin: T0CB:PA7\n"

    def test_overlay_resolves_include_without_disk_file(self):
        d = self.tree("cfg")
        d.joinpath(ELEC).unlink()                    # electronics будет скопирован позже, на диске его нет
        main = d / "printer.cfg"
        text = main.read_text(encoding="utf-8")
        chain = cfgfile.include_chain(text, main, {str(d / ELEC): self.ELEC_TXT})
        names = [os.path.basename(p) for p, _ in chain]
        self.assertEqual(names[0], "printer.cfg")
        self.assertIn(ELEC, names)
        self.assertIn("printer_base.cfg", names)

    def test_overlay_matches_glob_include(self):
        d = self.tree("cfg2")
        main = d / "printer.cfg"
        text = "[include printer_base.cfg]\n[include electronics_*.cfg]\n"
        overlay = {str(d / "electronics_test_1x2209.cfg"): "[extruder]\nheater_pin: PA7\n"}
        chain = cfgfile.include_chain(text, main, overlay)
        self.assertTrue(any(os.path.basename(p) == "electronics_test_1x2209.cfg" for p, _ in chain))

    def test_disk_file_preferred_without_overlay(self):
        d = self.tree("cfg3")
        main = d / "printer.cfg"
        chain = cfgfile.include_chain("[include %s]\n" % ELEC, main, {})
        self.assertEqual([os.path.basename(p) for p, _ in chain], ["printer.cfg", ELEC])

    def test_cycle_guard(self):
        d = self.root / "cyc"
        d.mkdir()
        a, b = d / "a.cfg", d / "b.cfg"
        a.write_text("[include b.cfg]\n", encoding="utf-8")
        b.write_text("[include a.cfg]\n", encoding="utf-8")
        chain = cfgfile.include_chain("[include b.cfg]\n", a)
        self.assertEqual([os.path.basename(p) for p, _ in chain], ["a.cfg", "b.cfg"])


class PinRefsTest(Base):
    def test_semantics(self):
        text = ("[extruder]\n"
                "heater_pin: T0CB:PA7\n"
                "dir_pin: !T0CB:PB8 # комм\n"
                "step_pin: ^PB9\n"                            # без префикса платы - не ссылка
                "enable_pin: !T0CB:PB7, T9CB:PD3\n"           # список через запятую
                "adc1: alps:PC0\n"
                "pin1: probe:z_virtual_endstop\n"             # probe: - виртуальный, не плата
                "sensor_pin: alps:PA6\n"
                "rotation_distance: 40\n")                    # не пин вовсе
        got = [(s, k, m) for s, k, m, _ in cfgfile._pin_refs(text)]
        self.assertEqual(got, [
            ("extruder", "heater_pin", "T0CB"),
            ("extruder", "dir_pin", "T0CB"),
            ("extruder", "enable_pin", "T0CB"),
            ("extruder", "enable_pin", "T9CB"),
            ("extruder", "adc1", "alps"),
            ("extruder", "sensor_pin", "alps"),
        ])

    def test_referenced_mcus(self):
        text = "[extruder]\nheater_pin: T0CB:PA7\n\n[fan my_fan]\npin: alps:PD2\n"
        self.assertEqual(cfgfile.referenced_mcus(text), {"T0CB", "alps"})

    def test_unknown_mcu_refs(self):
        chain = [("main.cfg",
                  "[mcu]\nserial: /dev/x\n\n[mcu alps]\nserial: /dev/a\n\n"
                  "[extruder]\nheater_pin: T0CB:PA7\nsensor_pin: alps:PA6\nstep_pin: PB9\n"
                  "[probe]\npin: probe:z_virtual_endstop\n")]
        refs = cfgfile.unknown_mcu_refs(chain)
        self.assertEqual([(r.source, r.mcu) for r in refs], [("main.cfg", "T0CB")])
        self.assertEqual(refs[0].uses, ["[extruder] heater_pin=T0CB:PA7"])

    def test_unknown_mcu_refs_ok(self):
        chain = [("m.cfg", "[mcu T0CB]\nserial: x\n\n[extruder]\nheater_pin: T0CB:PA7\n"),
                 ("e.cfg", "[extruder1]\nheater_pin: T0CB:PB6\n")]
        self.assertEqual(cfgfile.unknown_mcu_refs(chain), [])


class MergeTest(Base):
    def test_merge_results(self):
        new = self.tree("new")
        head = "OK\tmcu\tmcu\nDIFF\tmcu T0CB\tcanbus_uuid\tbcc1147e110d\tffffffffffff\n"
        want = [(True, head + "ADD\tmcu alps\nTODO\tmcu alps_t1\n"), (False, head + "ADD\tmcu alps\nTODO\tmcu alps_t1\n"),
                (False, head + "OK\tmcu alps\tmcu alps\nTODO\tmcu alps_t1\n")]   # --dry, запись, повтор
        before = (new / "printer.cfg").read_bytes()
        for dry, out in want:
            res = cfgfile.merge_mcus(new / "printer.cfg", BLOCKS, dry=dry, backup=False)
            self.assertEqual(lines(res), out)
            if dry:
                self.assertEqual((new / "printer.cfg").read_bytes(), before)       # dry-run файл не меняет
        text = (new / "printer.cfg").read_text(encoding="utf-8")
        self.assertIn("[mcu alps]\nserial: /dev/serial/by-id/usb-Klipper_stm32f072xb_AAAA-if00", text)
        self.assertNotIn("alps_t1", text)

    def test_merge_variants(self):
        add4 = "ADD\tmcu alps\nADD\tmcu alps_t1\nADD\tmcu x\nADD\tmcu q\n"
        variants = {
            "без mcu": ("[include printer_base.cfg]\n\n[printer]\nkinematics: x\n" + SAVE_CONFIG, add4),
            "mcu перед SAVE_CONFIG": ("[mcu]\nserial: /dev/a\n\n\n" + SAVE_CONFIG, add4),
            "пусто": ("", add4),
            "serial уже есть": ("[mcu]\nserial: /dev/serial/by-id/usb-Klipper_stm32f072xb_AAAA-if00\n\n[mcu x]\nserial: /dev/y\n",
                                "OK\tmcu alps\tmcu\nADD\tmcu alps_t1\nDIFF\tmcu x\tserial\t/dev/y\t/dev/zzz\nADD\tmcu q\n"),
        }
        blocks = ("[mcu alps]\nserial: /dev/serial/by-id/usb-Klipper_stm32f072xb_AAAA-if00\n\n"
                  "[mcu alps_t1]\nserial: /dev/serial/by-id/usb-Klipper_stm32f072xb_BBBB-if00\n\n"
                  "[mcu x]\nserial: /dev/zzz\n\n[mcu q]\nfoo: 1\n")
        for name, (text, out) in variants.items():
            with self.subTest(name):
                new = self.tree("v_" + str(abs(hash(name))), text)
                res = cfgfile.merge_mcus(new / "printer.cfg", blocks, backup=False)
                self.assertEqual(lines(res), out)
                got = (new / "printer.cfg").read_text(encoding="utf-8")
                if "SAVE_CONFIG" in text:                       # секции вставляются выше блока SAVE_CONFIG
                    self.assertTrue(got.endswith(SAVE_CONFIG), name)
                    self.assertLess(got.index("[mcu alps]"), got.index("SAVE_CONFIG"))

    def test_merge_backup(self):
        _, new = self.pair()
        res = cfgfile.merge_mcus(new / "printer.cfg", BLOCKS, dry=True)
        self.assertEqual([p.name for p in new.glob("printer.cfg.bak-*")], [])
        cfgfile.merge_mcus(new / "printer.cfg", BLOCKS)
        baks = list(new.glob("printer.cfg.bak-*"))
        self.assertEqual(len(baks), 1)
        self.assertTrue(re.match(r"^printer\.cfg\.bak-\d{8}-\d{6}$", baks[0].name))
        self.assertEqual(baks[0].read_bytes(), (Path(ROOT) / "printer.cfg").read_bytes())
        # нечего добавлять - копии не будет
        for b in baks:
            b.unlink()
        cfgfile.merge_mcus(new / "printer.cfg", BLOCKS)
        self.assertEqual(list(new.glob("printer.cfg.bak-*")), [])

    def test_set_results(self):
        new = self.tree("new")
        steps = [("mcu T1CB", "aaaaaaaaaaaa", False, "DIFF\tmcu T1CB\t21ad41ca6772\taaaaaaaaaaaa"),
                 ("mcu T1CB", "aaaaaaaaaaaa", True, "SET\tmcu T1CB"),
                 ("mcu T1CB", "aaaaaaaaaaaa", False, "SAME\tmcu T1CB"),
                 ("mcu nosuch", "bbbbbbbbbbbb", False, "NOSECTION\tmcu nosuch"),
                 ("mcu T1CB", "AAAAAAAAAAAA", False, "SAME\tmcu T1CB")]
        for name, uuid, force, want in steps:
            res = cfgfile.set_canbus_uuid(new / "printer.cfg", name, uuid, force=force)
            self.assertEqual(res.line(), want, (name, uuid, force))
        self.assertIn("canbus_uuid: aaaaaaaaaaaa", (new / "printer.cfg").read_text(encoding="utf-8"))
        self.assertEqual(list(new.glob("printer.cfg.bak-*")), [])

    def test_set_todo_and_serial(self):
        text = ("[mcu]\ncanbus_uuid: ЗАПОЛНИТЕ\n\n[mcu a]\nserial: /dev/x\n\n[mcu b]\nfoo: 1\n\n[mcu c]\ncanbus_uuid:  # пусто\n"
                + SAVE_CONFIG)
        want = {("mcu", False): "SET\tmcu", ("mcu", True): "SET\tmcu",
                ("mcu a", False): "DIFF\tmcu a\tserial\t0123456789ab", ("mcu a", True): "SET\tmcu a",
                ("mcu b", False): "SET\tmcu b", ("mcu b", True): "SET\tmcu b",
                ("mcu c", False): "SET\tmcu c", ("mcu c", True): "SET\tmcu c"}
        for (name, force), line in want.items():
            new = self.tree("s_%s_%s" % (name.replace(" ", "_"), force), text)
            res = cfgfile.set_canbus_uuid(new / "printer.cfg", name, "0123456789ab", force=force)
            self.assertEqual(res.line(), line, (name, force))
            changed = (new / "printer.cfg").read_text(encoding="utf-8") != text
            self.assertEqual(changed, line.startswith("SET"), (name, force))

    def test_set_missing_file(self):
        with self.assertRaises(VostokError):
            cfgfile.set_canbus_uuid(self.root / "nosuch.cfg", "mcu", "aaaaaaaaaaaa")


class PinConflictsTest(Base):
    BAD = ("[include extra.cfg]\n"
           "[stepper motor_x]\nstep_pin: PA1\ndir_pin: !PA2\nenable_pin: !PB3\nstep_pin: PA9\n\n"
           "[fan]\npin: PA1\n\n"
           "[heater_bed]\nheater_pin: T0CB:PB9\nsensor_pin: PC1\n\n"
           "[spi]\nspi_software_sclk_pin: PA5\n"
           "[tmc2209 stepper_x]\nuart_pin: PB3\nspi_software_sclk_pin: PA5\n"
           "[probe]\npin: ^PC1\nz_virtual_endstop: probe:z_virtual_endstop\n"
           "[fan]\nstep_pin: PA9 # тот же пин в другой секции\n")
    EXTRA = "[extruder]\nheater_pin: T0CB:pb9\nstep_pin: PA2\n[led l]\nred_pin: probe:PA1\n"

    def check(self, d):
        return lines(cfgfile.pin_conflicts(d / "printer.cfg"))

    def test_stock(self):
        out = self.check(self.tree("t"))
        self.assertEqual(out, "")

    def test_conflicts(self):
        d = self.root / "t2"
        d.mkdir()
        (d / "printer.cfg").write_text(self.BAD, encoding="utf-8")
        (d / "extra.cfg").write_text(self.EXTRA, encoding="utf-8")
        out = self.check(d)
        self.assertIn("CONFLICT\tmcu:PA1\t[stepper motor_x] step_pin; [fan] pin", out)
        self.assertIn("CONFLICT\tT0CB:PB9\t", out)
        self.assertIn("CONFLICT\tmcu:PA9\t[stepper motor_x] step_pin; [fan] step_pin", out)

    def test_pin_conflicts_in_same_as_file(self):
        d = self.root / "t3"
        d.mkdir()
        (d / "printer.cfg").write_text(self.BAD, encoding="utf-8")
        (d / "extra.cfg").write_text(self.EXTRA, encoding="utf-8")
        self.assertEqual(lines(cfgfile.pin_conflicts_in([cfgfile.read_with_includes(d / "printer.cfg")])),
                         self.check(d))

    def test_module_conflicts_whatif(self):
        """«Что-if» для alps_display.cfg: конфликт [load_cell_probe] ( electronics) с [load_cell] модуля
        по cs_pin/data_ready_pin; одинаковая именованная секция [static_pwm_clock alps_clk] в двух
        файлах не считается (strict=False у Klipper сливает её молча)."""
        probe = ("[mcu alps]\nserial: /dev/serial/by-id/x\n\n"
                 "[static_pwm_clock alps_clk]\npin: alps:PA3\nfrequency: 8000000\n\n"
                 "[load_cell_probe]\nsensor_type: ads131m02\ncs_pin: alps:PA15\nspi_bus: spi1_PB4_PB5_PB3\n"
                 "data_ready_pin: alps:PB6\ngain: 128\nadc_channel: 0\npwm_clock: static_pwm_clock alps_clk\n"
                 "counts_per_gram: 138\n")
        display = ("[static_pwm_clock alps_clk]\npin: alps:PA3\nfrequency: 8000000\n\n"
                   "[load_cell alps_t0]\nsensor_type: ads131m02\ncs_pin: alps:PA15\nspi_bus: spi1_PB4_PB5_PB3\n"
                   "data_ready_pin: alps:PB6\ngain: 128\nadc_channel: 0\npwm_clock: static_pwm_clock alps_clk\n"
                   "counts_per_gram: 138\n")
        d = self.root / "whatif"
        d.mkdir()
        (d / "printer.cfg").write_text("[include electronics_x.cfg]\n", encoding="utf-8")
        (d / "electronics_x.cfg").write_text(probe, encoding="utf-8")
        res = cfgfile.module_conflicts(d / "printer.cfg", "alps_display.cfg", display)
        self.assertEqual(lines(res),
                         "CONFLICT\talps:PA15\t[load_cell_probe] cs_pin; [load_cell alps_t0] cs_pin\n"
                         "CONFLICT\talps:PB6\t[load_cell_probe] data_ready_pin; [load_cell alps_t0] data_ready_pin\n")
        # без зонда конфликтов нет
        (d / "electronics_x.cfg").write_text("[mcu alps]\nserial: /dev/x\n", encoding="utf-8")
        self.assertEqual(cfgfile.module_conflicts(d / "printer.cfg", "alps_display.cfg", display), [])

    def test_missing_file(self):
        self.assertEqual(cfgfile.pin_conflicts(self.root / "nothing.cfg"), [])
        self.assertEqual(cfgfile.module_conflicts(self.root / "nothing.cfg", "x.cfg", "[x]\npin: PA1\n"), [])

    def test_user_configs(self):
        # все пользовательские electronics из фикстуры разбираются без ошибок
        for f in sorted(Path(ROOT, "user_configs").glob("*.cfg")) + [Path(ROOT, "chamber_heater.cfg")]:
            d = self.root / ("u_" + f.stem)
            d.mkdir()
            shutil.copy(str(f), str(d / "printer.cfg"))
            self.check(d)


class SectionHelpersTest(Base):
    """add_section/remove_section/section_state/module_remove_include - правки секций printer.cfg."""

    SAVE = ("\n#*# <---------------------- SAVE_CONFIG ---------------------->\n"
            "#*# DO NOT EDIT THIS BLOCK OR BELOW.\n")
    COMMENT = "# AutoPA — калибровка PA по тензодатчику"

    def write(self, text, name="printer.cfg"):
        p = self.root / name
        p.write_text(text, encoding="utf-8")
        return p

    def test_add_section_before_save_config(self):
        p = self.write("[include printer_base.cfg]\n\n[printer]\nkinematics: x\n" + self.SAVE)
        before = p.read_text(encoding="utf-8")
        cfgfile.add_section(p, "autopa", body="foo: 1", comment=self.COMMENT, backup=False)
        self.assertEqual(p.read_text(encoding="utf-8"),
                         "[include printer_base.cfg]\n\n[printer]\nkinematics: x\n\n" + self.COMMENT + "\n"
                         "[autopa]\nfoo: 1\n\n" + self.SAVE.lstrip("\n"))
        self.assertEqual(before.count("[autopa]"), 0)
        self.assertEqual(cfgfile.section_state(p, "autopa"), "active")

    def test_add_section_to_end(self):
        p = self.write("[printer]\nx: 1\n")
        cfgfile.add_section(p, "autopa", comment=self.COMMENT, backup=False)
        self.assertEqual(p.read_text(encoding="utf-8"), "[printer]\nx: 1\n\n" + self.COMMENT + "\n[autopa]\n")
        # тело пустое: только комментарий и заголовок
        p2 = self.write("[printer]\nx: 1")
        cfgfile.add_section(p2, "autopa", backup=False)
        self.assertEqual(p2.read_text(encoding="utf-8"), "[printer]\nx: 1\n\n[autopa]\n")

    def test_add_section_backup(self):
        p = self.write("[printer]\nx: 1\n")
        cfgfile.add_section(p, "autopa", body="x: 1")
        baks = list(p.parent.glob("printer.cfg.bak-*"))
        self.assertEqual(len(baks), 1)
        self.assertEqual(baks[0].read_text(encoding="utf-8"), "[printer]\nx: 1\n")

    def test_section_states(self):
        p = self.write("[include electronics_x.cfg]\n[load_cell alps_t0]\ncs_pin: alps:PA15\n")
        (self.root / "electronics_x.cfg").write_text(
            "#[load_cell alps_t1]\ncs_pin: alps_t1:PA15\n\n[load_cell_probe]\ncs_pin: alps:PA15\n",
            encoding="utf-8")
        self.assertEqual(cfgfile.section_state(p, "load_cell alps_t0"), "active")
        self.assertEqual(cfgfile.section_state(p, "load_cell alps_t1"), "commented")
        self.assertEqual(cfgfile.section_state(p, "autopa"), "none")
        # активная в include тоже видна; активная приоритетнее закомментированной в другом файле
        self.assertEqual(cfgfile.section_state(p, "load_cell_probe"), "active")
        p.write_text("#[load_cell alps_t0]\n", encoding="utf-8")
        self.assertEqual(cfgfile.section_state(p, "load_cell alps_t0"), "commented")
        self.assertEqual(cfgfile.section_state(self.root / "nosuch.cfg", "autopa"), "none")

    def test_remove_section_ours(self):
        p = self.write("[printer]\nx: 1\n\n" + self.COMMENT + "\n[autopa]\nfoo: 1\n\n[next]\ny: 2\n")
        self.assertTrue(cfgfile.remove_section(p, "autopa", comment=self.COMMENT, backup=False))
        self.assertEqual(p.read_text(encoding="utf-8"), "[printer]\nx: 1\n\n[next]\ny: 2\n")
        self.assertEqual(cfgfile.section_state(p, "autopa"), "none")

    def test_remove_section_foreign_not_touched(self):
        p = self.write("[autopa]\nfoo: 1\n\n[next]\ny: 2\n")
        self.assertFalse(cfgfile.remove_section(p, "autopa", comment=self.COMMENT, backup=False))
        self.assertEqual(p.read_text(encoding="utf-8"), "[autopa]\nfoo: 1\n\n[next]\ny: 2\n")
        # без comment - убирается независимо от окружения
        self.assertTrue(cfgfile.remove_section(p, "autopa", backup=False))
        self.assertEqual(p.read_text(encoding="utf-8"), "[next]\ny: 2\n")
        # нет секции
        self.assertFalse(cfgfile.remove_section(p, "autopa", backup=False))
        # чужая с другим телом под нашим комментарием всё равно удаляется (имя и комментарий наши)
        p = self.write(self.COMMENT + "\n[autopa]\nbar: 2\n")
        self.assertTrue(cfgfile.remove_section(p, "autopa", comment=self.COMMENT, backup=False))
        self.assertEqual(p.read_text(encoding="utf-8"), "")

    def test_remove_section_roundtrip_before_save(self):
        text = "[printer]\nx: 1\n" + self.SAVE
        p = self.write(text)
        cfgfile.add_section(p, "autopa", body="foo: 1", comment=self.COMMENT, backup=False)
        self.assertTrue(cfgfile.remove_section(p, "autopa", comment=self.COMMENT, backup=False))
        self.assertEqual(p.read_text(encoding="utf-8"), text)
        self.assertEqual(list(p.parent.glob("*.bak-*")), [])

    def test_module_remove_include(self):
        p = self.write("[include printer_base.cfg]\n[include alps_display.cfg] # показания ALPS\n[printer]\nx: 1\n")
        cfgfile.module_remove_include(p, "alps_display.cfg", backup=False)
        self.assertEqual(p.read_text(encoding="utf-8"),
                         "[include printer_base.cfg]\n#[include alps_display.cfg] # показания ALPS\n[printer]\nx: 1\n")
        self.assertEqual(cfgfile.module_state(p, "alps_display.cfg"), "commented")
        # повторное подключение раскомментирует ту же строку
        cfgfile.module_add_include(p, "alps_display.cfg", backup=False)
        self.assertEqual(cfgfile.module_state(p, "alps_display.cfg"), "active")
        self.assertIn("[include alps_display.cfg] # показания ALPS", p.read_text(encoding="utf-8"))
        # нет строки - файл не меняется, .bak не появляется
        before = p.read_text(encoding="utf-8")
        cfgfile.module_remove_include(p, "other.cfg", backup=False)
        self.assertEqual(p.read_text(encoding="utf-8"), before)


class StateAndRewriteTest(Base):
    def heredoc(self):
        return Path(LEGACY_REWRITE).read_text(encoding="utf-8")

    def old_rewrite(self, path, el, blocks):
        bpath = path.parent / "blocks.tmp"
        bpath.write_text(blocks, encoding="utf-8")
        pr = subprocess.run([sys.executable, "-I", "-", str(path), el, str(bpath)], input=self.heredoc(),
                            universal_newlines=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        bpath.unlink()
        self.assertEqual(pr.returncode, 0, pr.stderr)

    def test_cfg_state(self):
        d = self.root
        cases = {"vostok": "# x\n[include printer_base.cfg]\n", "vostok2": "  [include   printer_base.cfg]  # c\n",
                 "foreign": "[include mainsail.cfg]\n[mcu]\nserial: /dev/x\n", "blank": "", "blank2": "\n  \n# c\n  # d\n",
                 "foreign2": "# [include printer_base.cfg]\n[mcu]\n"}
        want = {}
        for n, text in cases.items():
            (d / n).write_text(text, encoding="utf-8")
            sh = ("cfg_state() { [[ -f $1 ]] || { echo none; return 0; }\n"
                  "if ! grep -Eqv '^[[:space:]]*(#.*)?$' \"$1\"; then echo blank\n"
                  "elif grep -Eq '^[[:space:]]*\\[include[[:space:]]+printer_base\\.cfg\\]' \"$1\"; then echo vostok\n"
                  "else echo foreign; fi; }; cfg_state \"$1\"")
            want[n] = subprocess.run(["bash", "-c", sh, "bash", str(d / n)], stdout=subprocess.PIPE,
                                     universal_newlines=True).stdout.strip()
            self.assertEqual(cfgfile.cfg_state(d / n), want[n], n)
        self.assertEqual(cfgfile.cfg_state(d / "nosuch"), "none")
        self.assertEqual(cfgfile.cfg_state(os.path.join(FIX, "kiauh_printer.cfg")), "foreign")
        self.assertEqual(cfgfile.cfg_state(os.path.join(ROOT, "printer.cfg")), "vostok")
        self.assertEqual(sorted(set(want.values())), ["blank", "foreign", "vostok"])

    def test_rewrite_same_as_heredoc(self):
        blocks = ("[mcu]\ncanbus_uuid: aaaaaaaaaaaa\n\n[mcu T0CB]\ncanbus_uuid: bbbbbbbbbbbb\n\n"
                  "[mcu alps]\nserial: /dev/serial/by-id/usb-Klipper_stm32f072xb_X-if00\n\n")
        newel = "electronics_octopus_pro_v1.1_h723_5x2209_2xebb42.cfg"
        sources = {
            "vostok": Path(ROOT, "printer.cfg").read_text(encoding="utf-8"),
            "vostok+save": Path(ROOT, "printer.cfg").read_text(encoding="utf-8") + SAVE_CONFIG,
            "foreign": Path(FIX, "kiauh_printer.cfg").read_text(encoding="utf-8"),
            "без include электроники": "[include printer_base.cfg]\n\n[mcu]\nserial: /dev/x\n# про T0\n[mcu T0CB]\ncanbus_uuid: 1\n# коммент\n\n[printer]\nx: 1\n",
            "нет mcu": "# шапка\n[include printer_base.cfg]\n[include electronics_old.cfg] # c\n[printer]\n" + SAVE_CONFIG,
            "пусто": "",
            "mcu перед SAVE_CONFIG": "[printer]\na: 1\n[mcu]\nserial: /dev/x\n" + SAVE_CONFIG,
        }
        for blk in (blocks, blocks.rstrip("\n")):
            for name, text in sources.items():
                with self.subTest(name):
                    old = self.root / "old" / name.replace(" ", "_").replace("/", "_")
                    new = self.root / "new" / name.replace(" ", "_").replace("/", "_")
                    old.parent.mkdir(exist_ok=True)
                    new.parent.mkdir(exist_ok=True)
                    old.write_text(text, encoding="utf-8")
                    new.write_text(text, encoding="utf-8")
                    self.old_rewrite(old, newel, blk)
                    cfgfile.rewrite_printer_cfg(new, newel, blk)
                    self.assertEqual(new.read_bytes(), old.read_bytes())
                    self.assertEqual(cfgfile.rewrite_printer_text(text, newel, blk), old.read_text(encoding="utf-8"))
        self.assertEqual(list((self.root / "new").glob("*.bak-*")), [])

    def test_rewrite_result_sane(self):
        text = (Path(ROOT) / "printer.cfg").read_text(encoding="utf-8")
        out = cfgfile.rewrite_printer_text(text, "electronics_x.cfg", "[mcu]\ncanbus_uuid: cccccccccccc\n")
        self.assertEqual(out.count("[include electronics_x.cfg] # Файл с конфигурацией электроники"), 1)
        self.assertEqual([m for m in re.findall(r"^\[mcu[^\]]*\]", out, re.M)], ["[mcu]"])
        self.assertIn("cccccccccccc", out)
        self.assertNotIn("bcc1147e110d", out)


class ModulesTest(Base):
    FUNCS = None

    def bash_funcs(self):
        return Path(LEGACY_MODULES).read_text(encoding="utf-8")

    def old(self, func, cfg, name):
        pr = subprocess.run(["bash", "-c", self.bash_funcs() + "\n" + func + ' "$1" "$2"', "bash", str(cfg), name],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(pr.returncode, 0, pr.stderr)
        return pr.stdout.strip()

    TEXTS = {
        "после electronics": "[include printer_base.cfg]\n[include electronics_a.cfg] # c\n[printer]\nx: 1\n",
        "закомментирован": "[include printer_base.cfg]\n[include electronics_a.cfg]\n  #  [include chamber_heater.cfg] # п\n[printer]\n",
        "активен": "[include printer_base.cfg]\n[include chamber_heater.cfg]\n[printer]\n",
        "SAVE_CONFIG без include": "[printer]\nx: 1\n" + SAVE_CONFIG,
        "в конец": "[printer]\nx: 1\n",
        "в конец без перевода строки": "[printer]\nx: 1",
        "пусто": "",
        "две electronics": "[include electronics_a.cfg]\n[include electronics_b.cfg]\n#*# <\n",
    }

    def test_state_and_add_same_as_bash(self):
        for name, text in self.TEXTS.items():
            with self.subTest(name):
                old = self.root / "o.cfg"
                new = self.root / "n.cfg"
                old.write_text(text, encoding="utf-8")
                new.write_text(text, encoding="utf-8")
                self.assertEqual(cfgfile.module_state(new, "chamber_heater.cfg"),
                                 self.old("module_state", old, "chamber_heater.cfg"))
                if "активен" in name:
                    continue
                self.old("module_add_include", old, "chamber_heater.cfg")
                cfgfile.module_add_include(new, "chamber_heater.cfg")
                self.assertEqual(new.read_bytes(), old.read_bytes())
                self.assertEqual(cfgfile.module_state(new, "chamber_heater.cfg"), "active")

    def test_state_dot_is_literal(self):
        # намеренное отличие от bash: точка в имени файла экранируется (grep -E считал её любым символом)
        p = self.root / "p.cfg"
        p.write_text("# [include chamber_heaterXcfg]\n", encoding="utf-8")
        self.assertEqual(cfgfile.module_state(p, "chamber_heater.cfg"), "none")
        self.assertEqual(self.old("module_state", p, "chamber_heater.cfg"), "commented")

    def test_add_include_stock(self):
        _, new = self.pair()
        old, _ = self.pair()
        self.old("module_add_include", old / "printer.cfg", "chamber_heater.cfg")
        cfgfile.module_add_include(new / "printer.cfg", "chamber_heater.cfg", backup=True)
        self.assertEqual((old / "printer.cfg").read_bytes(), (new / "printer.cfg").read_bytes())
        self.assertEqual(len(list(new.glob("printer.cfg.bak-*"))), 1)


class AtomicWriteTest(Base):
    def test_backup_and_mode(self):
        p = self.root / "a.cfg"
        p.write_text("старое\n", encoding="utf-8")
        os.chmod(str(p), 0o640)
        bak = cfgfile.atomic_write(p, "новое\n")
        self.assertEqual(p.read_text(encoding="utf-8"), "новое\n")
        self.assertEqual(bak.read_text(encoding="utf-8"), "старое\n")
        self.assertTrue(re.match(r"^a\.cfg\.bak-\d{8}-\d{6}$", bak.name))
        self.assertEqual(stat.S_IMODE(os.stat(str(p)).st_mode), 0o640)
        self.assertEqual(sorted(x.name for x in self.root.iterdir()), sorted(["a.cfg", bak.name]))

    def test_no_backup_and_new_file(self):
        p = self.root / "b.cfg"
        self.assertIsNone(cfgfile.atomic_write(p, "x"))
        self.assertIsNone(cfgfile.atomic_write(p, "y", backup=False))
        self.assertEqual(p.read_text(encoding="utf-8"), "y")
        self.assertEqual([x.name for x in self.root.iterdir()], ["b.cfg"])

    def test_symlink_target_updated(self):
        real = self.root / "real.cfg"
        real.write_text("1", encoding="utf-8")
        link = self.root / "link.cfg"
        link.symlink_to(real)
        cfgfile.atomic_write(link, "2", backup=False)
        self.assertTrue(link.is_symlink())
        self.assertEqual(real.read_text(encoding="utf-8"), "2")

    def test_backup_file_stamp(self):
        p = self.root / "c.cfg"
        self.assertIsNone(cfgfile.backup_file(p))
        p.write_text("z", encoding="utf-8")
        self.assertEqual(cfgfile.backup_file(p, "20260101-000000").name, "c.cfg.bak-20260101-000000")


if __name__ == "__main__":
    unittest.main()
