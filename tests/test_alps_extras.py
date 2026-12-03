"""Тесты vostok.alps_extras: AutoPA и показания ALPS (install_autopa.sh / install_alps_display.sh).

Файлы - во временном каталоге (Sandbox), Runner/Moonraker/nginx - через заглушки; реальные
~/printer_data, ~/klipper и ~/autopa не трогаются.
"""
import contextlib
import os
import re
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from fakes import FakeRunner, Sandbox, quiet  # noqa: E402

from vostok import VostokError, cfgfile, ui  # noqa: E402
from vostok import alps_extras as ax  # noqa: E402

MCU2 = ("[mcu alps]\nserial: /dev/serial/by-id/usb-Klipper_stm32f072xb_AAAA00000001-if00\n\n"
        "[mcu alps_t1]\nserial: /dev/serial/by-id/usb-Klipper_stm32f072xb_AAAA00000002-if00\n\n")
CELL = ("[static_pwm_clock alps_clk]\npin: alps:PA3\nfrequency: 8000000\n\n"
        "[load_cell alps_t0]\nsensor_type: ads131m02\ncs_pin: alps:PA15\nspi_bus: spi1_PB4_PB5_PB3\n"
        "data_ready_pin: alps:PB6\ngain: 128\nadc_channel: 0\npwm_clock: static_pwm_clock alps_clk\n"
        "counts_per_gram: 138\n")
PROBE = ("[static_pwm_clock alps_clk]\npin: alps:PA3\nfrequency: 8000000\n\n"
         "[load_cell_probe]\nsensor_type: ads131m02\ncs_pin: alps:PA15\nspi_bus: spi1_PB4_PB5_PB3\n"
         "data_ready_pin: alps:PB6\ngain: 128\nadc_channel: 0\npwm_clock: static_pwm_clock alps_clk\n"
         "counts_per_gram: 138\n")
# зонд на чужой (не ALPS) плате: пины не пересекаются с датчиками ALPS
PROBE_OTHER = "[load_cell_probe]\nsensor_type: ads131m02\ncs_pin: other:PA15\ndata_ready_pin: other:PB6\n"


class FakeMoon:
    """Заглушка update.Moonraker (alps_extras работает с ним напрямую): состояние печати,
    готовность Klipper после рестарта, ответы объектных запросов."""

    def __init__(self, state="standby", ready=True, alive=True, statuses=None):
        self.state = state          # print_stats.state
        self.ready = ready          # state из /printer/info (в _wait_ready)
        self.alive = alive          # /server/info отвечает
        self.statuses = statuses or {}

    def print_state(self):
        return self.state

    def printer_info(self, key):
        return "ready" if self.ready else "startup"

    def fetch(self, path):
        return "{}" if self.alive else None

    def status(self, path):
        if not self.alive:
            return None
        return self.statuses.get(path, {})       # нет объекта в ответе - пустой status, как у Moonraker


class Base(Sandbox):
    def setUp(self):
        super().setUp()
        self.runner = FakeRunner()
        ui.set_options(yes=True, dry_run=False, log_file=None)
        self.nginx_dir = self.tmp / "nginx"
        self.nginx_dir.mkdir()
        p = mock.patch.dict(os.environ, {"NGINX_CONF_DIR": str(self.nginx_dir)})
        p.start()
        self.addCleanup(p.stop)

    def write_printer(self, text):
        (self.pd / "config" / "printer.cfg").write_text(text, encoding="utf-8")

    def printer_text(self):
        return (self.pd / "config" / "printer.cfg").read_text(encoding="utf-8")

    def display_path(self):
        return self.pd / "config" / "alps_display.cfg"

    def call(self, fn, *a, **kw):
        stack, out, err = quiet()
        with stack:
            rc = fn(*a, **kw)
        return rc, out.getvalue(), err.getvalue()

    @contextlib.contextmanager
    def moon(self, **kw):
        fake = FakeMoon(**kw)
        with mock.patch.object(ax, "Moonraker", lambda url, timeout=5: fake):
            yield fake


class DisplayTest(Base):
    def setUp(self):
        super().setUp()
        self.kl = self.home / "klipper"
        (self.kl / "klippy" / "extras").mkdir(parents=True)
        (self.kl / "klippy" / "extras" / "load_cell.py").write_text("# форк с load_cell\n", encoding="utf-8")
        self.write_printer(MCU2)

    def disp(self, **kw):
        o = ax.AlpsDisplayOptions(printer_data=str(self.pd), klipper_dir=str(self.kl),
                                  moonraker_url="http://m", yes=True, **kw)
        return ax.AlpsDisplay(o, runner=self.runner, prog="./install_alps_display.sh")

    def module_link(self):
        return self.kl / "klippy" / "extras" / "load_cell_sensor.py"

    def sections_of(self, path):
        return [ln.strip() for ln in path.read_text(encoding="utf-8").split("\n")
                if ln.startswith("[") and not ln.startswith("[include")]

    def test_render_one_and_two(self):
        d = self.disp()
        with quiet()[0]:
            d.checks()
        self.assertEqual(d.cells, ["alps_t0", "alps_t1"])
        two = d.render()
        self.assertEqual(re.search(r"^\[(.+)\]$", two, re.M).group(1), "load_cell_sensor")  # включающая первая
        self.assertIn("[temperature_sensor alps_t0]\nsensor_type: load_cell_sensor\nload_cell: alps_t0\n", two)
        self.assertIn("[static_pwm_clock alps_t1_clk]", two)
        self.assertIn("[temperature_sensor alps_t1]\nsensor_type: load_cell_sensor\nload_cell: alps_t1\n", two)
        self.assertIn("LOAD_CELL_TARE LOAD_CELL=alps_t1", two)
        for bad in ("ALPS_WATCH", "ALPS_READ", "M117", "delayed_gcode", "@T1_", "@"):
            self.assertNotIn(bad, two)
        self.write_printer("[mcu alps]\nserial: /dev/serial/by-id/usb-Klipper_stm32f072xb_AAAA00000001-if00\n")
        d = self.disp()
        with quiet()[0]:
            d.checks()
        one = d.render()
        self.assertIn("[load_cell_sensor]", one)
        self.assertNotIn("T1", one)                     # один датчик - ни одного упоминания T1
        self.assertNotIn("alps_t1", one)
        self.assertNotIn("@", one)

    def test_checks_no_alps_mcu(self):
        self.write_printer("[mcu]\nserial: /dev/serial/by-id/usb-Klipper_stm32h723xx_x-if00\n")
        with self.assertRaises(VostokError) as e:
            self.call(self.disp().run)
        self.assertIn("в printer.cfg нет [mcu alps]: датчики ALPS не подключены", str(e.exception))

    def test_checks_no_load_cell_py(self):
        (self.kl / "klippy" / "extras" / "load_cell.py").unlink()
        with self.assertRaises(VostokError) as e:
            self.call(self.disp().run)
        self.assertIn("нет load_cell.py", str(e.exception))

    def test_probe_is_a_source(self):
        # зонд на ALPS T0: [load_cell] на T0 не пишется, вес из зонда; T1 - свой блок
        self.write_printer(MCU2 + PROBE)
        rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 0)
        text = self.display_path().read_text(encoding="utf-8")
        self.assertIn("[temperature_sensor alps_t0]\nsensor_type: load_cell_sensor\nload_cell_probe: True\n", text)
        secs = self.sections_of(self.display_path())
        self.assertNotIn("[load_cell alps_t0]", secs)
        self.assertNotIn("[static_pwm_clock alps_clk]", secs)
        self.assertIn("[static_pwm_clock alps_t1_clk]", secs)
        self.assertIn("LOAD_CELL_TARE LOAD_CELL=alps_t1", text)
        self.assertNotIn("LOAD_CELL_TARE LOAD_CELL=alps_t0", text)
        self.assertIn("[include alps_display.cfg]", self.printer_text())

    def test_probe_on_unknown_mcu_ignored(self):
        self.write_printer(MCU2 + PROBE_OTHER)
        rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 0)
        self.assertIn("это не ALPS", err)
        text = self.display_path().read_text(encoding="utf-8")
        self.assertIn("[static_pwm_clock alps_clk]", text)
        self.assertIn("[temperature_sensor alps_t0]\nsensor_type: load_cell_sensor\nload_cell: alps_t0\n", text)

    def test_manual_cells_get_wrappers_only(self):
        # [load_cell] настроены вручную: блоки датчиков не дублируются, пишутся только обёртки
        self.write_printer(MCU2 + CELL)
        rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 0)
        self.assertIn("уже в конфиге", out)
        text = self.display_path().read_text(encoding="utf-8")
        self.assertIn("[temperature_sensor alps_t0]\nsensor_type: load_cell_sensor\nload_cell: alps_t0\n", text)
        secs = self.sections_of(self.display_path())
        self.assertNotIn("[static_pwm_clock alps_clk]", secs)
        self.assertNotIn("[load_cell alps_t0]", secs)
        self.assertIn("[static_pwm_clock alps_t1_clk]", secs)
        self.assertIn("[load_cell alps_t1]", secs)
        self.assertIn("LOAD_CELL_TARE LOAD_CELL=alps_t1", text)
        self.assertIn("[include alps_display.cfg]", self.printer_text())

    def test_wrappers_elsewhere_not_duplicated(self):
        extra = ("[load_cell_sensor]\n\n"
                 "[temperature_sensor alps_t1]\nsensor_type: load_cell_sensor\nload_cell: alps_t1\n\n"
                 "[gcode_macro ALPS_TARE]\ndescription: x\ngcode:\n    LOAD_CELL_TARE LOAD_CELL=alps_t1\n")
        self.write_printer(MCU2 + extra)
        rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 0)
        secs = self.sections_of(self.display_path())
        self.assertNotIn("[load_cell_sensor]", secs)
        self.assertNotIn("[temperature_sensor alps_t1]", secs)
        self.assertNotIn("[gcode_macro ALPS_TARE]", secs)
        self.assertIn("[temperature_sensor alps_t0]", secs)
        self.assertIn("[load_cell alps_t0]", secs)

    def test_enabler_order_warned(self):
        # обёртка в printer.cfg раньше подключаемого include (и секции [load_cell_sensor])
        self.write_printer(MCU2 + "[temperature_sensor alps_t0]\nsensor_type: load_cell_sensor\n"
                                 "load_cell: alps_t0\n")
        rc, out, err = self.call(self.disp().run)
        self.assertIn("раньше [load_cell_sensor]", err)

    def test_ks_menu_added_repeat_and_removed(self):
        ksconf = self.pd / "config" / "KlipperScreen.conf"
        unit = self.tmp / "KlipperScreen.service"
        unit.write_text("unit\n", encoding="utf-8")
        ksconf.write_text("[main]\ntheme: material-dark\n\n" + ax.KS_SAVED_MARK +
                          "\n#~# [main]\n#~# theme = material-dark\n", encoding="utf-8")
        with mock.patch.object(ax, "KS_SERVICE_FILE", str(unit)):
            rc, out, err = self.call(self.disp().run)
            self.assertEqual(rc, 0)
            self.assertIn(("restart", "KlipperScreen"), self.runner.systemctl_calls)
            # повтор: пункт уже актуален - KlipperScreen не перезапускается снова
            rc, out, err = self.call(self.disp().run)
            self.assertIn("пункт «ALPS» в меню KlipperScreen уже актуален", out)
            self.assertEqual([c for c in self.runner.systemctl_calls if c[1] == "KlipperScreen"],
                             [("restart", "KlipperScreen")])
        text = ksconf.read_text(encoding="utf-8")
        self.assertIn("name: ALPS — обнулить датчики", text)
        self.assertIn("params: {\"script\":\"ALPS_TARE\"}", text)
        self.assertNotIn("Показывать вес", text)
        self.assertLess(text.index("# >>> alps-menu >>>"), text.index(ax.KS_SAVED_MARK))  # до машинного блока
        self.assertIn("theme: material-dark", text)                     # чужое не тронуто
        # удаление: блок убран, [main] и машинный блок целы
        with mock.patch.object(ax, "KS_SERVICE_FILE", str(unit)):
            rc, out, err = self.call(self.disp(uninstall=True).run)
        text = ksconf.read_text(encoding="utf-8")
        self.assertNotIn("alps-menu", text)
        self.assertNotIn("[menu __main alps", text)
        self.assertIn(ax.KS_SAVED_MARK, text)
        self.assertIn("theme: material-dark", text)

    def test_ks_old_block_replaced(self):
        # блок старого вида (подменю «Показывать вес») заменяется новым при установке
        ksconf = self.pd / "config" / "KlipperScreen.conf"
        unit = self.tmp / "KlipperScreen.service"
        unit.write_text("unit\n", encoding="utf-8")
        old = (ax.KS_MENU_START + "\n[menu __main alps]\nname: ALPS\n\n[menu __main alps show]\n"
               "name: Показывать вес\n\n[menu __main alps tare]\nname: Обнулить датчики\n"
               + ax.KS_MENU_END + "\n")
        ksconf.write_text("[main]\n\n" + old + "\n" + ax.KS_SAVED_MARK + "\n", encoding="utf-8")
        with mock.patch.object(ax, "KS_SERVICE_FILE", str(unit)):
            rc, out, err = self.call(self.disp().run)
            self.assertEqual(rc, 0)
            self.assertIn(("restart", "KlipperScreen"), self.runner.systemctl_calls)
        text = ksconf.read_text(encoding="utf-8")
        self.assertNotIn("[menu __main alps show]", text)
        self.assertNotIn("Показывать вес", text)
        self.assertIn("name: ALPS — обнулить датчики", text)
        self.assertEqual(text.count("# >>> alps-menu >>>"), 1)

    def test_ks_menu_skipped_without_ks_conf(self):
        rc, out, err = self.call(self.disp().run)
        self.assertIn("KlipperScreen.conf нет", out)
        self.assertNotIn(("restart", "KlipperScreen"), self.runner.systemctl_calls)

    def test_install_and_repeat_and_uninstall(self):
        link = self.module_link()
        with self.moon():
            rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 0)
        text = self.display_path().read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# VOSTOK-ALPS-DISPLAY"))
        self.assertIn("[include alps_display.cfg]", self.printer_text())
        self.assertTrue(link.is_symlink())
        want = os.path.realpath(str(ax.INSTALL_DIR / "extras" / "load_cell_sensor.py"))
        self.assertEqual(os.path.realpath(str(link)), want)
        self.assertEqual(len(list((self.pd / "config").glob("printer.cfg.bak-*"))), 1)
        self.assertEqual(self.runner.systemctl_calls, [("restart", "klipper")])
        # объектов в Moonraker нет (пустой status) - тексты допускают это
        self.assertIn("Klipper не видит [temperature_sensor alps_t0]", err)
        # повтор: include закомментировали - раскомментируется; показания пришли; файл не переписан
        self.write_printer(self.printer_text().replace("[include alps_display.cfg]",
                                                       "#[include alps_display.cfg]"))
        statuses = {"/printer/objects/query?temperature_sensor%20alps_t0&temperature_sensor%20alps_t1&heaters":
                    {"temperature_sensor alps_t0": {"temperature": -79.4},
                     "temperature_sensor alps_t1": {"temperature": -273.15},
                     "heaters": {"available_sensors": ["temperature_sensor alps_t0"]}}}
        with self.moon(statuses=statuses):
            rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 0)
        self.assertIn("ALPS T0: -79.4 g", out)
        self.assertIn("нет данных (во фронтах -273.2)", err)
        self.assertIn("истории/графика во фронтах не будет", err)
        self.assertIn("[include alps_display.cfg]", self.printer_text())
        self.assertEqual(list((self.pd / "config").glob("alps_display.cfg.bak-*")), [])
        # удаление: include закомментирован, файл и симлинк удалены
        with self.moon():
            rc, out, err = self.call(self.disp(uninstall=True).run)
        self.assertEqual(rc, 0)
        self.assertEqual(cfgfile.module_state(self.pd / "config" / "printer.cfg", "alps_display.cfg"),
                         "commented")
        self.assertFalse(self.display_path().exists())
        self.assertFalse(link.exists() or link.is_symlink())

    def test_save_config_block_carried_over(self):
        # блок SAVE_CONFIG нашего файла (перенесён вручную) переживает переписывание по шаблону
        with self.moon():
            rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 0)
        block = ("#*# <---------------------- SAVE_CONFIG ---------------------->\n"
                 "#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.\n#*#\n"
                 "#*# [load_cell alps_t0]\n#*# counts_per_gram: 138.0\n#*# reference_tare_counts: -311087\n")
        p = self.display_path()
        p.write_text(p.read_text(encoding="utf-8") + block, encoding="utf-8")
        with self.moon():
            rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 0)
        self.assertIn("файл уже актуален", out)          # рендер с переносом совпал - без записи
        text = p.read_text(encoding="utf-8")
        self.assertIn("#*# [load_cell alps_t0]", text)
        self.assertIn("#*# counts_per_gram: 138.0", text)
        self.assertLess(text.index("[load_cell_sensor]"), text.index("#*# [load_cell alps_t0]"))
        self.assertEqual(list((self.pd / "config").glob("alps_display.cfg.bak-*")), [])

    def test_uninstall_removes_autosave_sections(self):
        # записи SAVE_CONFIG секций нашего файла убираются из printer.cfg, чужие не трогаются
        with self.moon():
            rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 0)
        self.write_printer(self.printer_text().replace(
            "[include alps_display.cfg]",
            "[include alps_display.cfg]\n\n"
            "#*# <---------------------- SAVE_CONFIG ---------------------->\n"
            "#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.\n#*#\n"
            "#*# [bed_mesh]\n#*# min_x: 1.0\n\n"
            "#*# [load_cell alps_t0]\n#*# counts_per_gram: 138.0\n#*# reference_tare_counts: -311087\n\n"
            "#*# [load_cell alps_t1]\n#*# counts_per_gram: 137.0\n#*# reference_tare_counts: -411531\n"))
        with self.moon():
            rc, out, err = self.call(self.disp(uninstall=True).run)
        self.assertEqual(rc, 0)
        self.assertIn("из SAVE_CONFIG printer.cfg убраны", out)
        pt = self.printer_text()
        self.assertNotIn("#*# [load_cell", pt)
        self.assertIn("#*# [bed_mesh]", pt)
        self.assertIn("min_x: 1.0", pt)
        self.assertIn("SAVE_CONFIG", pt)                 # сам блок остался

    def test_uninstall_without_install(self):
        with self.moon():
            rc, out, err = self.call(self.disp(uninstall=True).run)
        self.assertEqual(rc, 0)
        self.assertIn("не подключён", out)
        self.assertIn("симлинк", out)

    def test_foreign_file_needs_force(self):
        self.display_path().write_text("# мой файл\n[load_cell alps_t0]\n", encoding="utf-8")
        rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 1)
        self.assertIn("создан не нами, не перезаписываю (запустите с --force)", err)
        self.assertEqual(self.display_path().read_text(encoding="utf-8"), "# мой файл\n[load_cell alps_t0]\n")
        self.assertNotIn("[include alps_display.cfg]", self.printer_text())
        rc, out, err = self.call(self.disp(force=True).run)
        self.assertEqual(rc, 0)
        self.assertTrue(self.display_path().read_text(encoding="utf-8").startswith("# VOSTOK-ALPS-DISPLAY"))
        baks = list((self.pd / "config").glob("alps_display.cfg.bak-*"))
        self.assertEqual([b.read_text(encoding="utf-8") for b in baks], ["# мой файл\n[load_cell alps_t0]\n"])

    def test_foreign_symlink_needs_force(self):
        link = self.module_link()
        link.write_text("# чужой модуль\n", encoding="utf-8")       # обычный файл
        rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 1)
        self.assertIn("занят не нами", err)
        self.assertFalse(self.display_path().exists())
        self.assertNotIn("[include alps_display.cfg]", self.printer_text())
        link.unlink()
        os.symlink(str(self.home / "чужое.py"), str(link))          # симлинк на чужое место
        rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 1)
        self.assertIn("ведёт не в установщик", err)
        self.assertTrue(link.is_symlink())
        rc, out, err = self.call(self.disp(force=True).run)         # force: заменяется нашим
        self.assertEqual(rc, 0)
        self.assertEqual(os.path.realpath(str(link)),
                         os.path.realpath(str(ax.INSTALL_DIR / "extras" / "load_cell_sensor.py")))
        self.assertTrue(self.display_path().exists())
        with self.moon():                                           # наш симлинк удаляется
            rc, out, err = self.call(self.disp(uninstall=True).run)
        self.assertEqual(rc, 0)
        self.assertFalse(link.exists() or link.is_symlink())

    def test_dry_run_writes_nothing(self):
        rc, out, err = self.call(self.disp(dry_run=True).run)
        self.assertEqual(rc, 0)
        self.assertFalse(self.display_path().exists())
        self.assertNotIn("[include alps_display.cfg]", self.printer_text())
        self.assertFalse(self.module_link().exists() or self.module_link().is_symlink())
        self.assertEqual(self.runner.calls, [])
        self.assertEqual(self.runner.systemctl_calls, [])
        self.assertIn("[dry-run] ln -s", out)
        self.assertIn("[dry-run] записать", out)
        self.assertIn("[dry-run] [include alps_display.cfg]", out)
        self.assertIn("[dry-run] systemctl restart klipper", out)

    def test_pin_conflict_question_declined_by_yes(self):
        # конфликт пинов с активной секцией printer.cfg: -y отвечает умолчанием «нет» -> отказ
        self.write_printer(MCU2 + "[fan]\npin: alps:PA15\n")
        rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 1)
        self.assertIn("конфликты пинов", err)
        self.assertIn("CONFLICT\talps:PA15", out)
        self.assertIn("не подключён", err)
        self.assertFalse(self.display_path().exists())

    def test_restart_fail_rollback(self):
        # Klipper не готов после рестарта: вопрос отката (умолчание «да») -> include закомментирован
        with self.moon(ready=False):
            rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 1)
        self.assertIn("не запустился и после отката", err)
        self.assertEqual(cfgfile.module_state(self.pd / "config" / "printer.cfg", "alps_display.cfg"),
                         "commented")
        self.assertTrue(self.display_path().exists())       # сам файл остаётся

    def test_restart_skipped_while_printing(self):
        with self.moon(state="printing"):
            rc, out, err = self.call(self.disp().run)
        self.assertEqual(rc, 1)
        self.assertIn("идёт печать", err)
        self.assertIn("[include alps_display.cfg]", self.printer_text())


class AutopaTest(Base):
    def setUp(self):
        super().setUp()
        self.kl = self.home / "klipper"
        (self.kl / "klippy" / "extras").mkdir(parents=True)
        self.ad = self.home / "autopa"
        self.write_printer(MCU2 + CELL)

    def autopa(self, **kw):
        o = ax.AutoPAOptions(printer_data=str(self.pd), klipper_dir=str(self.kl),
                             klippy_env=str(self.home / "klippy-env"), autopa_dir=str(self.ad),
                             autopa_repo_url="https://example.invalid/autopa.git",
                             moonraker_url="http://m", yes=True, **kw)
        return ax.AutoPA(o, runner=self.runner, prog="./install_autopa.sh")

    def fake_clone(self, rc_install=0, moon_block=True):
        (self.ad / ".git").mkdir(parents=True)
        (self.ad / "install.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        if rc_install:
            self.runner.on(("bash", str(self.ad / "install.sh")), rc=rc_install)
        conf = self.pd / "config" / "moonraker.conf"
        if moon_block:
            conf.write_text("[server]\nhost: 0.0.0.0\n\n# >>> autopa >>>\n[update_manager autopa]\n"
                            "# <<< autopa <<<\n", encoding="utf-8")
        else:
            conf.write_text("[server]\nhost: 0.0.0.0\n", encoding="utf-8")

    def test_install_full(self):
        self.fake_clone()
        conf_text = (self.pd / "config" / "moonraker.conf").read_text(encoding="utf-8")
        with self.moon(statuses={"/printer/objects/query?autopa": {"autopa": {"hub": 1}}}):
            rc, out, err = self.call(self.autopa().run)
        self.assertEqual(rc, 0)
        self.assertIn("AutoPA загружен", out)
        i = self.runner.calls.index(("bash", str(self.ad / "install.sh")))
        kw = self.runner.kwargs[i]
        self.assertEqual(kw.get("env"), {"KLIPPER": str(self.kl), "KLIPPER_ENV": str(self.home / "klippy-env"),
                                         "CONFIG_DIR": str(self.pd / "config")})
        self.assertEqual(kw.get("cwd"), str(self.ad))
        self.assertTrue(kw.get("stdin_devnull"))
        self.assertTrue(self.runner.tee_flags[i])
        self.assertIn(("restart", "moonraker"), self.runner.systemctl_calls)
        self.assertIn(("restart", "klipper"), self.runner.systemctl_calls)
        text = self.printer_text()
        self.assertIn("[autopa]", text)
        self.assertIn("https://github.com/G0BL1N/autopa", text)
        # сайта с /websocket нет - веб-интерфейс не настроится, но g-code команды работают
        self.assertIn("сайт с location /websocket в nginx не найден", out)
        # повтор: клон и секция уже есть
        with self.moon(statuses={"/printer/objects/query?autopa": {"autopa": {}}}):
            rc, out, err = self.call(self.autopa().run)
        self.assertEqual(rc, 0)
        self.assertIn("репозиторий уже склонирован", out)
        self.assertIn("секция [autopa] уже есть", out)
        # удаление: секция, симлинк, marker-блоки; ~/autopa остаётся
        with self.moon():
            rc, out, err = self.call(self.autopa(uninstall=True).run)
        self.assertEqual(rc, 0)
        text = self.printer_text()
        self.assertNotIn("[autopa]", text)
        self.assertNotIn("AutoPA — автоматическая калибровка", text)
        self.assertNotIn("# >>> autopa >>>", (self.pd / "config" / "moonraker.conf").read_text(encoding="utf-8"))
        self.assertFalse((self.kl / "klippy" / "extras" / "autopa").exists())
        self.assertTrue(self.ad.is_dir())
        self.assertEqual((self.pd / "config" / "moonraker.conf").read_text(encoding="utf-8").count("autopa"), 0)

    def test_uninstall_symlink_vs_dir(self):
        # install.sh ставит симлинк extra - удаляется только симлинк, реальный каталог остаётся
        self.fake_clone()
        link = self.kl / "klippy" / "extras" / "autopa"
        (self.ad / "autopa").mkdir()
        os.symlink(str(self.ad / "autopa"), str(link))
        with self.moon():
            rc, out, err = self.call(self.autopa(uninstall=True).run)
        self.assertEqual(rc, 0)
        self.assertFalse(link.exists())
        self.assertTrue((self.ad / "autopa").is_dir())
        # реальный каталог вместо симлинка - не трогаем
        d = self.kl / "klippy" / "extras" / "autopa"
        d.mkdir()
        (d / "x.py").write_text("# чужой модуль\n", encoding="utf-8")
        with self.moon():
            rc, out, err = self.call(self.autopa(uninstall=True).run)
        self.assertIn("не симлинк, не удаляю", err)
        self.assertTrue(d.is_dir())
        # симлинк на чужую копию (не в AUTOPA_DIR) - не трогаем
        (d / "x.py").unlink()
        d.rmdir()
        foreign = self.kl / "foreign-autopa"
        foreign.mkdir()
        os.symlink(str(foreign), str(d))
        with self.moon():
            rc, out, err = self.call(self.autopa(uninstall=True).run)
        self.assertIn("а не в", err)
        self.assertTrue(d.is_symlink())

    def test_clone_failure(self):
        self.runner.on(("git", "clone"), rc=128)
        rc, out, err = self.call(self.autopa().run)
        self.assertEqual(rc, 1)
        self.assertIn("git clone не удался", err)
        self.assertNotIn("[autopa]", self.printer_text())
        self.assertEqual(self.runner.calls,
                         [("git", "clone", "https://example.invalid/autopa.git", str(self.ad))])

    def test_busy_dir_needs_force(self):
        self.ad.mkdir()
        (self.ad / "файл").write_text("x", encoding="utf-8")
        with self.assertRaises(VostokError) as e:
            self.call(self.autopa().run)
        self.assertIn("занят и не git-клон autopa", str(e.exception))
        self.assertTrue((self.ad / "файл").exists())         # без force каталог не тронут
        self.runner.on(("git", "clone"), rc=0)               # клон-заглушка файлов не создаёт
        with self.assertRaises(VostokError) as e:
            self.call(self.autopa(force=True).run)
        self.assertIn("не клон autopa (AUTOPA_DIR)", str(e.exception))
        self.assertFalse((self.ad / "файл").exists())        # force пересоздал каталог

    def test_install_sh_failure_no_section(self):
        self.fake_clone(rc_install=3)
        with self.moon():
            rc, out, err = self.call(self.autopa().run)
        self.assertEqual(rc, 1)
        self.assertIn("install.sh завершился с кодом 3", err)
        self.assertIn("скрипт идемпотентен", err)
        self.assertNotIn("[autopa]", self.printer_text())
        self.assertNotIn(("systemctl", "restart", "klipper"), self.runner.systemctl_calls)

    def test_section_states(self):
        self.fake_clone()
        base = self.printer_text()
        self.write_printer(base + ax.AUTOPA_COMMENT + "\n[autopa]\n")
        with self.moon(statuses={"/printer/objects/query?autopa": {"autopa": {}}}):
            rc, out, err = self.call(self.autopa().run)
        self.assertEqual((rc, "секция [autopa] уже есть" in out), (0, True))
        self.write_printer(base + "#[autopa]\n")
        with self.moon():
            rc, out, err = self.call(self.autopa().run)
        self.assertEqual(rc, 1)
        self.assertIn("закомментирована — оставляю", err)
        self.assertNotIn(("systemctl", "restart", "klipper"), self.runner.systemctl_calls)

    def test_moonraker_block_missing(self):
        self.fake_clone(moon_block=False)
        with self.moon():
            rc, out, err = self.call(self.autopa().run)
        self.assertEqual(rc, 0)
        self.assertIn("нет блока autopa", err)
        self.assertNotIn(("systemctl", "restart", "moonraker"), self.runner.systemctl_calls)

    def test_moonraker_dry_run_is_a_plan_not_a_warn(self):
        # в dry-run install.sh ещё не запускался: блока может и не быть - план, а не предупреждение
        self.fake_clone(moon_block=False)
        rc, out, err = self.call(self.autopa(dry_run=True).run)
        self.assertIn("install.sh добавит блок [update_manager autopa]", out)
        self.assertNotIn("нет блока autopa", err)

    def test_no_nginx_no_web_line(self):
        self.fake_clone()
        with self.moon(statuses={"/printer/objects/query?autopa": {"autopa": {}}}):
            rc, out, err = self.call(self.autopa(nginx=False).run)
        self.assertEqual(rc, 0)
        self.assertNotIn("Веб-интерфейс", out)
        i = next(i for i, c in enumerate(self.runner.calls)
                 if c[:2] == ("bash", str(self.ad / "install.sh")))
        self.assertIn("--no-nginx", self.runner.calls[i])

    def test_idex_hint_counts_only_load_cells(self):
        # зонд [load_cell_probe] + один [load_cell] - это НЕ «датчиков два»
        self.fake_clone()
        self.write_printer(MCU2 + PROBE + CELL)
        with self.moon(statuses={"/printer/objects/query?autopa": {"autopa": {}}}):
            rc, out, err = self.call(self.autopa().run)
        self.assertEqual(rc, 0)
        self.assertNotIn("Датчиков два", out)
        # два [load_cell] - подсказка есть
        self.write_printer(MCU2 + CELL +
                           "[static_pwm_clock alps_t1_clk]\npin: alps_t1:PA3\nfrequency: 8000000\n\n"
                           "[load_cell alps_t1]\nsensor_type: ads131m02\ncs_pin: alps_t1:PA15\n")
        with self.moon(statuses={"/printer/objects/query?autopa": {"autopa": {}}}):
            rc, out, err = self.call(self.autopa().run)
        self.assertIn("Датчиков два (IDEX)", out)

    def test_restart_confirmed(self):
        self.fake_clone()
        with self.moon(statuses={"/printer/objects/query?autopa": {"autopa": {}}}):
            rc, out, err = self.call(self.autopa().run)
        self.assertIn("Klipper перезапущен", out)

    def test_restart_fail_rollback_section(self):
        self.fake_clone()
        with self.moon(ready=False):
            rc, out, err = self.call(self.autopa().run)
        self.assertEqual(rc, 1)
        self.assertIn("не запустился и после отката", err)
        self.assertNotIn("[autopa]", self.printer_text())

    def test_restart_skipped_while_printing(self):
        self.fake_clone()
        with self.moon(state="printing"):
            rc, out, err = self.call(self.autopa().run)
        self.assertEqual(rc, 1)
        self.assertIn("идёт печать", err)
        self.assertIn("[autopa]", self.printer_text())       # секция добавлена, рестарт отложен

    def test_no_load_cell_warns_not_fails(self):
        self.fake_clone()
        self.write_printer("[mcu]\nserial: /dev/x\n")
        with self.moon(statuses={"/printer/objects/query?autopa": {"autopa": {}}}):
            rc, out, err = self.call(self.autopa().run)
        self.assertEqual(rc, 0)
        self.assertIn("AutoPA нужен [load_cell] или [load_cell_probe]", err)
        self.assertNotIn("Датчиков два", out)

    def test_dry_run_writes_nothing(self):
        self.ad.mkdir(parents=True)                     # без .git: план клона в выводе
        (self.ad / "install.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        (self.pd / "config" / "moonraker.conf").write_text(
            "[server]\n\n# >>> autopa >>>\n[update_manager autopa]\n# <<< autopa <<<\n", encoding="utf-8")
        conf_before = (self.pd / "config" / "moonraker.conf").read_text(encoding="utf-8")
        rc, out, err = self.call(self.autopa(dry_run=True).run)
        self.assertEqual(rc, 0)
        self.assertNotIn("[autopa]", self.printer_text())
        self.assertEqual((self.pd / "config" / "moonraker.conf").read_text(encoding="utf-8"), conf_before)
        self.assertEqual(self.runner.calls, [])
        self.assertEqual(self.runner.systemctl_calls, [])
        self.assertIn("[dry-run] git clone", out)
        self.assertIn("[dry-run] CONFIG_DIR=", out)
        self.assertIn("[dry-run] добавить секцию [autopa]", out)
        self.assertIn("[dry-run] systemctl restart klipper", out)

    def test_no_config_flag(self):
        self.fake_clone()
        rc, out, err = self.call(self.autopa(add_config=False).run)
        self.assertEqual(rc, 0)
        self.assertNotIn("[autopa]", self.printer_text())
        self.assertIn("не добавлялась (--no-config)", out)
        self.assertNotIn(("systemctl", "restart", "klipper"), self.runner.systemctl_calls)


class HelpersTest(unittest.TestCase):
    def test_strip_marker_block(self):
        text = ("[server]\nx: 1\n\n# >>> autopa >>>\n[update_manager autopa]\nmanaged_services: klipper\n"
                "# <<< autopa <<<\n\n[update_manager]\n")
        self.assertEqual(ax.strip_marker_block(text, "# >>> autopa >>>", "# <<< autopa <<<"),
                         "[server]\nx: 1\n\n\n[update_manager]\n")
        self.assertIsNone(ax.strip_marker_block("[server]\nx: 1\n", "# >>> autopa >>>", "# <<< autopa <<<"))
        self.assertIsNone(ax.strip_marker_block("a\n# >>> autopa >>>\nx\n", "# >>> autopa >>>", "# <<< autopa <<<"))

    def test_nginx_site_with_websocket_found(self):
        import pathlib
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "sites-enabled").mkdir()
            (root / "conf.d").mkdir()
            with mock.patch.dict(os.environ, {"NGINX_CONF_DIR": d}):
                self.assertEqual(ax.nginx_site_with_websocket(), "")
                site = root / "sites-enabled" / "fluidd"
                site.write_text("server {\n  location /websocket {\n    proxy_pass http://x;\n  }\n}\n",
                                encoding="utf-8")
                self.assertEqual(ax.nginx_site_with_websocket(), str(site))
                site.unlink()
                other = root / "conf.d" / "web.conf"
                other.write_text("server {\n  location /webcam\n}\n", encoding="utf-8")
                self.assertEqual(ax.nginx_site_with_websocket(), "")
                other.write_text("server {\n  location /websocket\n}\n", encoding="utf-8")
                self.assertEqual(ax.nginx_site_with_websocket(), str(other))

    def test_names_and_sections(self):
        self.assertEqual((ax.cell_of("alps"), ax.cell_of("alps_t1")), ("alps_t0", "alps_t1"))
        self.assertEqual((ax.clock_of("alps_t0"), ax.clock_of("alps_t1")), ("alps_clk", "alps_t1_clk"))
        self.assertEqual((ax.side_of("alps_t0"), ax.side_of("alps_t1")), ("T0", "T1"))
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "printer.cfg")
            with open(p, "w", encoding="utf-8") as f:
                f.write("[include x.cfg]\n[load_cell alps_t0]\ncs_pin: alps:PA15\n")
            with open(os.path.join(d, "x.cfg"), "w", encoding="utf-8") as f:
                f.write("#[load_cell alps_t1]\n[load_cell_probe]\ncs_pin: alps:PA15\n")
            self.assertEqual(ax.load_cell_sections(p), ["load_cell alps_t0", "load_cell_probe"])

    def test_probe_mcu_split_save_and_sensors(self):
        S = ax.cfgfile.Section
        self.assertEqual(ax.probe_mcu(S("load_cell_probe", [], {"cs_pin": " alps:PA15 "})), "alps")
        self.assertEqual(ax.probe_mcu(S("load_cell_probe", [], {"dout_pin": "^hx:PB1"})), "hx")
        self.assertEqual(ax.probe_mcu(S("load_cell_probe", [], {"cs_pin": "PA15"})), "")
        self.assertEqual(ax.probe_mcu(S("load_cell_probe", [], {})), "")
        self.assertEqual(ax.split_save_block("a\n\n#*# <x>\n#*# [s]\n#*# v: 1\n"),
                         ("a\n", "#*# <x>\n#*# [s]\n#*# v: 1"))
        self.assertEqual(ax.split_save_block("a\nb\n"), ("a\nb\n", ""))
        self.assertEqual(ax.split_save_block(""), ("", ""))
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "printer.cfg")
            with open(p, "w", encoding="utf-8") as f:
                f.write("[load_cell_sensor]\n\n[temperature_sensor alps_t0]\nsensor_type: load_cell_sensor\n"
                        "load_cell: alps_t0\n\n[temperature_sensor chamber]\nsensor_type: temperature_mcu\n")
            self.assertEqual(ax.sensor_sections(p), ["temperature_sensor alps_t0"])
            with open(p, "w", encoding="utf-8") as f:
                f.write("[load_cell alps_t0]\ncounts_per_gram: 138\n\n"
                        "#*# <---------------------- SAVE_CONFIG ---------------------->\n"
                        "#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.\n#*#\n"
                        "#*# [bed_mesh]\n#*# min_x: 1.0\n\n"
                        "#*# [load_cell alps_t0]\n#*# counts_per_gram: 138.0\n"
                        "#*# reference_tare_counts: -311087\n\n"
                        "#*# [load_cell alps_t1]\n#*# counts_per_gram: 137.0\n\nхвост\n")
            removed = cfgfile.remove_autosave_sections(p, ["load_cell alps_t0", "load_cell alps_t1"])
            self.assertEqual(removed, ["load_cell alps_t0", "load_cell alps_t1"])
            out = open(p, encoding="utf-8").read()
            self.assertNotIn("#*# [load_cell", out)
            self.assertIn("#*# [bed_mesh]", out)
            self.assertIn("min_x: 1.0", out)
            self.assertIn("хвост", out)
            self.assertIn("#*# <", out)
            before = out
            self.assertEqual(cfgfile.remove_autosave_sections(p, ["load_cell alps_t0"]), [])
            self.assertEqual(open(p, encoding="utf-8").read(), before)
            self.assertEqual(ax.autosave_headers(p, ["load_cell alps_t0", "bed_mesh"]), ["bed_mesh"])


class ParseTest(Base):
    def test_help_version_errors(self):
        rc, out, _ = self.call(ax.main_autopa, ["-h"])
        self.assertEqual((rc, out), (0, ax.USAGE_AUTOPA))
        rc, out, _ = self.call(ax.main_alps_display, ["--version"])
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("VOSTOK installer "))
        rc, out, _ = self.call(ax.main_alps_display, ["-h", "--zzz"])
        self.assertEqual((rc, out), (0, ax.USAGE_ALPS_DISPLAY))
        with self.assertRaises(VostokError) as e:
            self.call(ax.main_autopa, ["-y", "--zzz"])
        self.assertEqual(str(e.exception), "неизвестная опция: --zzz")
        with self.assertRaises(VostokError) as e:
            self.call(ax.main_autopa, ["--autopa-dir"])
        self.assertEqual(str(e.exception), "--autopa-dir требует аргумент")

    def test_env_defaults_flags_and_overrides(self):
        keepalive = mock.patch.object(ax.Runner, "sudo_keepalive",
                                      lambda self, enabled=True: contextlib.nullcontext())
        seen = {}
        with mock.patch.dict(os.environ, {"PRINTER_DATA": "/pd", "AUTOPA_DIR": "/ad",
                                          "AUTOPA_REPO_URL": "https://r/x.git", "KLIPPER_DIR": "/kl",
                                          "KLIPPY_ENV": "/ke"}), \
                mock.patch.object(ax.AutoPA, "run", lambda self: seen.update(
                    pd=self.o.printer_data, ad=self.o.autopa_dir, repo=self.o.autopa_repo_url,
                    kl=self.o.klipper_dir, ke=self.o.klippy_env, url=self.o.moonraker_url) or 0), \
                keepalive:
            rc = ax.main_autopa(["-y"])
        self.assertEqual(rc, 0)
        self.assertEqual(seen, {"pd": "/pd", "ad": "/ad", "repo": "https://r/x.git", "kl": "/kl",
                                "ke": "/ke", "url": "http://localhost:7125"})
        flags = {}
        with mock.patch.dict(os.environ, {}), \
                mock.patch.object(ax.AutoPA, "run", lambda self: flags.update(
                    nginx=self.o.nginx, um=self.o.update_manager, cfg=self.o.add_config,
                    un=self.o.uninstall, force=self.o.force, dry=self.o.dry_run) or 0), \
                keepalive:
            rc = ax.main_autopa(["--no-nginx", "--no-update-manager", "--no-config", "--uninstall",
                                 "--force", "--dry-run", "--printer-data", "/other",
                                 "--moonraker-url", "http://m:1", "--autopa-dir", "/ad2",
                                 "--klipper-dir", "/kl2", "--klippy-env", "/ke2"])
        self.assertEqual(rc, 0)
        self.assertEqual(flags, {"nginx": False, "um": False, "cfg": False, "un": True,
                                 "force": True, "dry": True})
        disp = {}
        with mock.patch.dict(os.environ, {"PRINTER_DATA": "/pd3"}), \
                mock.patch.object(ax.AlpsDisplay, "run", lambda self: disp.update(
                    pd=self.o.printer_data, kl=self.o.klipper_dir) or 0):
            rc = ax.main_alps_display(["-y"])
        self.assertEqual(rc, 0)
        self.assertEqual(disp, {"pd": "/pd3", "kl": ax._home() + "/klipper"})
        flags = {}
        with mock.patch.dict(os.environ, {}), \
                mock.patch.object(ax.AlpsDisplay, "run", lambda self: flags.update(
                    force=self.o.force, un=self.o.uninstall, dry=self.o.dry_run,
                    kl=self.o.klipper_dir, url=self.o.moonraker_url) or 0):
            rc = ax.main_alps_display(["--force", "--uninstall", "--dry-run", "--printer-data", "/pd4",
                                       "--klipper-dir", "/kl3", "--moonraker-url", "http://m:2"])
        self.assertEqual(rc, 0)
        self.assertEqual(flags, {"force": True, "un": True, "dry": True, "kl": "/kl3", "url": "http://m:2"})


if __name__ == "__main__":
    unittest.main()
