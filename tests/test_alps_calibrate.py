"""Тесты мастера калибровки ALPS (vostok/alps_calibrate.py).

Moonraker - заглушка (ошибки script по сценарию, gcode_store, статусы), сеть не используется;
ui с opts.yes (вопросы получают умолчания). Отдельно проверяется совместимость с AutoPA:
мастер посылает только команды калибровки и не пишет в файлы.
"""
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, INSTALLER)

from vostok import VostokError, alps_calibrate as ac, ui  # noqa: E402
from fakes import Sandbox, quiet  # noqa: E402

PRINTER_CFG = """\
[include printer_base.cfg]
[include alps_display.cfg]

[mcu]
serial: /dev/ttyUSB0

[mcu alps]
serial: /dev/serial/by-id/alps0

[mcu alps_t1]
serial: /dev/serial/by-id/alps1
"""

ALPS_DISPLAY_CFG = """\
[load_cell alps_t0]
sensor_type: ads131m02

[load_cell alps_t1]
sensor_type: ads131m02
"""


def cell_state(cpg=138.0, tare=-316445, force=980.0, calibrated=True):
    """Статус датчика после ACCEPT (как его отдаёт /printer/objects/query?load_cell%20<имя>)."""
    return {"is_calibrated": calibrated, "counts_per_gram": cpg,
            "reference_tare_counts": tare, "tare_counts": tare, "force_g": force}


class FakeMoon:
    """Заглушка update.Moonraker: ошибки script по сценарию (как тело HTTP 400), ответы в
    gcode_store дописываются командами, статусы - словарь по путям запросов."""

    NOW = 1700000000.0

    def __init__(self, state="standby", ready=True, alive=True, statuses=None, script_errors=None):
        self.state = state          # print_stats.state
        self.ready = ready          # /printer/info state
        self.alive = alive          # /server/info отвечает
        self.statuses = statuses or {}
        self.script_errors = script_errors or {}   # префикс команды -> текст ошибки
        self.store = []             # записи хранилища консоли
        self.commands = []          # все отправленные команды

    def fetch(self, path):
        return "{}" if self.alive else None

    def print_state(self):
        return self.state

    def printer_info(self, key):
        return "ready" if self.ready else "startup"

    def get_json(self, path):
        if not self.alive or "gcode_store" not in path:
            return None
        return {"result": {"gcode_store": self.store[-100:]}}

    def status(self, path):
        if not self.alive:
            return None
        if path.startswith("/printer/objects/query?"):
            import urllib.parse
            keys = [urllib.parse.unquote(k) for k in path.split("?", 1)[1].split("&") if k]
            return {k: self.statuses.get(k, {}) for k in keys}
        return self.statuses.get(path, {})

    # подменяет ac.gcode: логика «Klipper» - команда в store, ошибка по префиксу
    def run_script(self, script):
        self.commands.append(script)
        self.store.append({"time": self.NOW, "type": "command", "message": script})
        for prefix, err in self.script_errors.items():
            if script.startswith(prefix):
                self.store.append({"time": self.NOW, "type": "response", "message": "!! " + err})
                return False, err
        return True, ""


class Base(Sandbox):
    def setUp(self):
        super().setUp()
        ui.set_options(yes=True, dry_run=False, log_file=None)
        (self.pd / "config" / "printer.cfg").write_text(PRINTER_CFG, encoding="utf-8")
        (self.pd / "config" / "alps_display.cfg").write_text(ALPS_DISPLAY_CFG, encoding="utf-8")

    def opts(self, **kw):
        base = dict(printer_data=str(self.pd), moonraker_url="http://localhost:7125")
        base.update(kw)
        return ac.CalibrateOptions(**base)

    @contextlib.contextmanager
    def moon(self, **kw):
        """Заглушка Moonraker + подмена gcode, _wait_ready и пауз (сети/tty нет)."""
        fake = FakeMoon(**kw)
        with mock.patch.object(ac, "Moonraker", lambda url, timeout=5: fake), \
                mock.patch.object(ac, "gcode", lambda moon, script: fake.run_script(script)), \
                mock.patch.object(ac.alps_extras, "_wait_ready", lambda url, timeout=90: True), \
                mock.patch.object(ui, "pause_hw", side_effect=lambda msg, allow_skip=False: None):
            yield fake

    def call(self, fn, *a, **kw):
        stack, out, err = quiet()
        with stack:
            rc = fn(*a, **kw)
        return rc, out.getvalue(), err.getvalue()

    def file_mtimes(self):
        """Снимок (путь -> mtime_ns, размер) файлов printer_data - проверка «не пишет»."""
        out = {}
        for root, _dirs, files in os.walk(self.pd):
            for f in files:
                p = os.path.join(root, f)
                st = os.stat(p)
                out[p] = (st.st_mtime_ns, st.st_size)
        return out


# --------------------------------------------------------------------------- хелперы

class HelpersTest(Base):
    def test_responses_filters_by_time(self):
        moon = FakeMoon()
        moon.store = [
            {"time": FakeMoon.NOW - 10, "type": "response", "message": "// старое"},
            {"time": FakeMoon.NOW, "type": "command", "message": "TARE"},
            {"time": FakeMoon.NOW, "type": "response",
             "message": "// Load cell tare value: -3.77% (-316445)"},
            {"time": FakeMoon.NOW, "type": "response", "message": "!! бум"},
        ]
        got = ac.responses(moon, FakeMoon.NOW - 1)
        self.assertEqual(got, ["// Load cell tare value: -3.77% (-316445)", "!! бум"])

    def test_cell_status_encodes_space(self):
        moon = FakeMoon(statuses={"load_cell alps_t0": cell_state()})
        st = ac.cell_status(moon, "alps_t0")
        self.assertEqual(st["counts_per_gram"], 138.0)

    def test_capacity_kg(self):
        self.assertAlmostEqual(ac.capacity_kg(138.0), 60.8, delta=0.5)

    def test_grams_check_bounds(self):
        self.assertIsNone(ac.Calibrate._grams_check("1000"))
        self.assertIsNotNone(ac.Calibrate._grams_check("10"))
        self.assertIsNotNone(ac.Calibrate._grams_check("99999"))
        self.assertIsNotNone(ac.Calibrate._grams_check("abc"))

    def test_ask_grams_loops_until_valid(self):
        saved = (ui.opts.yes, ui.opts.dry_run)
        ui.set_options(yes=False, dry_run=False)
        cal = ac.Calibrate(ac.CalibrateOptions(printer_data="/tmp/x", moonraker_url="http://x"))
        answers = iter(["abc", "10", "1200"])
        try:
            with mock.patch.object(ui, "have_tty", return_value=True), \
                    mock.patch.object(ui, "_read_tty", side_effect=lambda p: next(answers)):
                self.assertEqual(cal._ask_grams(), 1200)
        finally:
            ui.set_options(*saved)


# --------------------------------------------------------------------------- план и проверки

class DryRunTest(Base):
    def test_plan_lists_cells_in_order(self):
        rc, out, _ = self.call(ac.main_alps_calibrate, ["--dry-run", "--printer-data", str(self.pd)])
        self.assertEqual(rc, 0)
        self.assertIn("alps_t0 (T0)", out)
        self.assertIn("alps_t1 (T1)", out)
        self.assertIn("SAVE_CONFIG", out)

    def test_plan_single_cell_and_flags(self):
        rc, out, _ = self.call(ac.main_alps_calibrate,
                               ["--dry-run", "--printer-data", str(self.pd),
                                "--load-cell", "alps_t1", "--method", "bench",
                                "--grams", "1200", "--skip-save"])
        self.assertEqual(rc, 0)
        self.assertIn("alps_t1", out)
        self.assertNotIn("alps_t0", out)
        self.assertIn("GRAMS=1200", out)
        self.assertIn("без SAVE_CONFIG", out)

    def test_plan_no_cells(self):
        (self.pd / "config" / "alps_display.cfg").write_text("", encoding="utf-8")
        rc, _out, err = self.call(ac.main_alps_calibrate, ["--dry-run", "--printer-data", str(self.pd)])
        self.assertEqual(rc, 1)
        self.assertIn("[load_cell", err)

    def test_yes_rejected(self):
        with self.assertRaises(VostokError):
            ac.main_alps_calibrate(["--printer-data", str(self.pd), "-y"])

    def test_bad_method_and_grams(self):
        with self.assertRaises(VostokError):
            ac.main_alps_calibrate(["--method", "nope"])
        with self.assertRaises(VostokError):
            ac.main_alps_calibrate(["--grams", "10"])


class PreflightTest(Base):
    def test_moonraker_down(self):
        with self.moon(alive=False):
            with self.assertRaises(VostokError) as ctx:
                ac.Calibrate(self.opts(method="printer", grams=1000)).run()
        self.assertIn("Moonraker", str(ctx.exception))

    def test_klipper_not_ready(self):
        with self.moon(ready=False):
            with self.assertRaises(VostokError) as ctx:
                ac.Calibrate(self.opts(method="printer", grams=1000)).run()
        self.assertIn("ready", str(ctx.exception))

    def test_printing_refused(self):
        with self.moon(state="printing"):
            with self.assertRaises(VostokError) as ctx:
                ac.Calibrate(self.opts(method="printer", grams=1000)).run()
        self.assertIn("печать", str(ctx.exception))


# --------------------------------------------------------------------------- успех

class SuccessTest(Base):
    """Полный прогон двух датчиков с --grams (вопросы получают умолчания)."""

    def test_two_cells_flow_and_autopa_compat(self):
        statuses = {"load_cell alps_t0": cell_state(force=980.0),
                    "load_cell alps_t1": cell_state(cpg=137.5, tare=-413578, force=-985.0),
                    "autopa": {"load_cell_name": "alps_t1"}}
        with self.moon(statuses=statuses) as moon:
            rc, out, err = self.call(ac.Calibrate(self.opts(method="printer", grams=1000)).run)
        self.assertEqual(rc, 0)
        # только команды калибровки в порядке датчиков, затем SAVE_CONFIG
        self.assertEqual(moon.commands,
                         ["LOAD_CELL_CALIBRATE LOAD_CELL=alps_t0", "TARE",
                          "CALIBRATE GRAMS=1000", "ACCEPT",
                          "LOAD_CELL_CALIBRATE LOAD_CELL=alps_t1", "TARE",
                          "CALIBRATE GRAMS=1000", "ACCEPT", "SAVE_CONFIG"])
        # совместимость с AutoPA: ни одной его команды и не тронут его настройки
        self.assertFalse(any(c.startswith(("AUTOPA", "SET_PRESSURE_ADVANCE")) for c in moon.commands))
        self.assertIn("counts_per_gram 138.00000", out)
        # знак по способу printer: t0 «+» верный (info), t1 «-» - совет (warn)
        self.assertIn("знак верный", out)
        self.assertIn("sensor_orientation: inverted", err)
        # итог называет датчик AutoPA и команду переключения
        self.assertIn("LOAD_CELL_TARE LOAD_CELL=alps_t1", out)
        self.assertIn("ноль плывёт с температурой", out)

    def test_save_config_reports_missing_autosave(self):
        statuses = {"load_cell alps_t0": cell_state(), "load_cell alps_t1": cell_state()}
        with self.moon(statuses=statuses):
            rc, _out, err = self.call(ac.Calibrate(self.opts(method="bench", grams=1000)).run)
        self.assertEqual(rc, 0)
        # SAVE_CONFIG отправлен, но настоящий Klipper в тесте блок #*# не пишет
        self.assertIn("не появился в блоке #*#", err)


class BenchSignTest(Base):
    def test_bench_negative_is_correct(self):
        statuses = {"load_cell alps_t0": cell_state(force=-980.0),
                    "load_cell alps_t1": cell_state(cpg=137.5, tare=-413578, force=-985.0)}
        with self.moon(statuses=statuses):
            rc, out, _ = self.call(ac.Calibrate(self.opts(method="bench", grams=1000)).run)
        self.assertEqual(rc, 0)
        self.assertEqual(out.count("знак верный для стенда"), 2)


class SuspiciousCpgTest(Base):
    def test_bad_cpg_reported(self):
        statuses = {"load_cell alps_t0": cell_state(cpg=500.0),
                    "load_cell alps_t1": cell_state(cpg=137.5, tare=-413578)}
        with self.moon(statuses=statuses):
            rc, _out, err = self.call(ac.Calibrate(self.opts(method="printer", grams=1000)).run)
        self.assertEqual(rc, 0)
        self.assertIn("вне типичных ~138", err)


class SkipSaveTest(Base):
    def test_skip_save_warns_and_never_sends_save(self):
        statuses = {"load_cell alps_t0": cell_state(), "load_cell alps_t1": cell_state()}
        with self.moon(statuses=statuses) as moon:
            rc, _out, err = self.call(ac.Calibrate(self.opts(method="printer", grams=1000,
                                                             skip_save=True)).run)
        self.assertEqual(rc, 0)
        self.assertIn("--skip-save", err)
        self.assertNotIn("SAVE_CONFIG", moon.commands)


# --------------------------------------------------------------------------- guided-режим

class GuidedBusyTest(Base):
    def test_already_calibrating_declined_stops(self):
        """Отказ прервать чужую сессию - мастер останавливается, ABORT не посылается."""
        with self.moon(script_errors={"LOAD_CELL_CALIBRATE": "Already Calibrating a Load Cell."}) as moon:
            with self.assertRaises(VostokError) as ctx:
                ac.Calibrate(self.opts(method="printer", grams=1000)).run()
        self.assertIn("ABORT", str(ctx.exception))
        self.assertEqual(moon.commands, ["LOAD_CELL_CALIBRATE LOAD_CELL=alps_t0"])

    def test_already_calibrating_accepted_aborts_and_retries(self):
        statuses = {"load_cell alps_t0": cell_state(), "load_cell alps_t1": cell_state()}
        fake = FakeMoon(statuses=statuses,
                        script_errors={"LOAD_CELL_CALIBRATE": "Already Calibrating a Load Cell."})
        orig = fake.run_script

        def run_script(script):
            # ошибка только на первую LOAD_CELL_CALIBRATE; после ABORT сессия закрыта
            if script == "ABORT":
                fake.script_errors = {}
            return orig(script)

        with mock.patch.object(ac, "Moonraker", lambda url, timeout=5: fake), \
                mock.patch.object(ac, "gcode", lambda moon, script: run_script(script)), \
                mock.patch.object(ac.alps_extras, "_wait_ready", lambda url, timeout=90: True), \
                mock.patch.object(ui, "pause_hw", side_effect=lambda msg, allow_skip=False: None), \
                mock.patch.object(ui, "ask_yn", side_effect=lambda q, default="n": True):
            rc, _out, _err = self.call(ac.Calibrate(self.opts(method="printer", grams=1000)).run)
        self.assertEqual(rc, 0)
        self.assertEqual(fake.commands[0], "LOAD_CELL_CALIBRATE LOAD_CELL=alps_t0")
        self.assertEqual(fake.commands[1], "ABORT")
        self.assertEqual(fake.commands[2], "LOAD_CELL_CALIBRATE LOAD_CELL=alps_t0")


class CalibrateErrorTest(Base):
    def test_measure_error_abort_wizard(self):
        """Ошибка CALIBRATE -> «Прервать мастер»: guided закрыт ABORT, SAVE_CONFIG нет."""
        moon = FakeMoon(statuses={},
                        script_errors={"CALIBRATE": "ERROR: Tare and Calibration readings"
                                                    " are less than 1% different!"})
        with mock.patch.object(ac, "Moonraker", lambda url, timeout=5: moon), \
                mock.patch.object(ac, "gcode", lambda m, s: moon.run_script(s)), \
                mock.patch.object(ui, "pause_hw", side_effect=lambda msg, allow_skip=False: None), \
                mock.patch.object(ui, "ask_choice", side_effect=lambda q, d, opts: ac.OPT_ABORT):
            rc, _out, err = self.call(ac.Calibrate(self.opts(method="printer", grams=1000)).run)
        self.assertEqual(rc, 0)
        self.assertIn("ни один датчик не откалиброван", err)
        self.assertIn("ABORT", moon.commands)
        self.assertNotIn("SAVE_CONFIG", moon.commands)

    def test_measure_error_restart_repeats_tare(self):
        statuses = {"load_cell alps_t0": cell_state(), "load_cell alps_t1": cell_state()}
        moon = FakeMoon(statuses=statuses)
        cal_state = {"n": 0}
        orig = moon.run_script

        def run_script(script):
            if script.startswith("CALIBRATE GRAMS"):
                cal_state["n"] += 1
                if cal_state["n"] == 1:
                    moon.commands.append(script)
                    return False, "ERROR: less than 1% different!"
            return orig(script)

        with mock.patch.object(ac, "Moonraker", lambda url, timeout=5: moon), \
                mock.patch.object(ac, "gcode", lambda m, s: run_script(s)), \
                mock.patch.object(ac.alps_extras, "_wait_ready", lambda url, timeout=90: True), \
                mock.patch.object(ui, "pause_hw", side_effect=lambda msg, allow_skip=False: None), \
                mock.patch.object(ui, "ask_choice", side_effect=lambda q, d, opts: ac.RESTART):
            rc, out, _ = self.call(ac.Calibrate(self.opts(method="printer", grams=1000)).run)
        self.assertEqual(rc, 0)
        # t0: LCC, TARE, неудачный CALIBRATE, LCC (рестарт датчика), TARE, CALIBRATE, ACCEPT;
        # t1: LCC, TARE, CALIBRATE, ACCEPT; затем SAVE_CONFIG
        self.assertEqual(moon.commands,
                         ["LOAD_CELL_CALIBRATE LOAD_CELL=alps_t0", "TARE", "CALIBRATE GRAMS=1000",
                          "LOAD_CELL_CALIBRATE LOAD_CELL=alps_t0", "TARE", "CALIBRATE GRAMS=1000",
                          "ACCEPT",
                          "LOAD_CELL_CALIBRATE LOAD_CELL=alps_t1", "TARE", "CALIBRATE GRAMS=1000",
                          "ACCEPT", "SAVE_CONFIG"])


# --------------------------------------------------------------------------- не пишет в файлы

class NoWritesTest(Base):
    def test_wizard_touches_no_files(self):
        """Мастер не пишет ни в один файл printer_data (в т.ч. профили/капчер AutoPA)."""
        autopa_dir = self.pd / "autopa"
        (autopa_dir / "captures").mkdir(parents=True)
        (autopa_dir / "profiles.json").write_text("{}", encoding="utf-8")
        before = self.file_mtimes()
        statuses = {"load_cell alps_t0": cell_state(), "load_cell alps_t1": cell_state()}
        with self.moon(statuses=statuses):
            self.call(ac.Calibrate(self.opts(method="printer", grams=1000)).run)
        self.assertEqual(before, self.file_mtimes())


if __name__ == "__main__":
    unittest.main()
