"""Тесты extras/load_cell_sensor.py (модуль Klipper, ставится install_alps_display.sh).

Модуль загружается по пути (spec_from_file_location), Klipper не нужен: printer/reactor/config -
заглушки. Проверяются контракт фабрики, ровно один источник, connect/disconnect, тики опроса
(force_g / сентинелл / ожидание старта), живучесть при исключении и debugoutput.
"""
import importlib.util
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
sys.path.insert(0, HERE)


def _load_module():
    path = os.path.join(INSTALLER, "extras", "load_cell_sensor.py")
    spec = importlib.util.spec_from_file_location("load_cell_sensor", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lcs = _load_module()


class ConfigError(Exception):
    pass


class FakeReactor:
    NOW = "NOW"
    NEVER = "NEVER"

    def __init__(self):
        self.registered = []
        self.updates = []

    def register_timer(self, cb):
        self.registered.append(cb)
        return cb

    def update_timer(self, timer, when):
        self.updates.append((timer, when))


class FakeMCU:
    def estimated_print_time(self, eventtime):
        return eventtime + 0.25


class FakePrinter:
    def __init__(self, objects=None, start_args=None):
        self.reactor = FakeReactor()
        self.objects = objects or {}
        self.start_args = start_args or {}
        self.events = []
        self.load_config_calls = []

    def get_reactor(self):
        return self.reactor

    def get_start_args(self):
        return self.start_args

    def register_event_handler(self, event, cb):
        self.events.append((event, cb))

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def load_object(self, config, name):
        self.load_config_calls.append(name)
        return self.objects.get(name)

    config_error = ConfigError


class FakeConfig:
    error = ConfigError

    def __init__(self, name="temperature_sensor alps_t0", values=None, printer=None):
        self.name = name
        self.values = values or {}
        self.printer = printer or FakePrinter()

    def get_printer(self):
        return self.printer

    def get_name(self):
        return self.name

    def get(self, option, default=None):
        return self.values.get(option, default)

    def getboolean(self, option, default=False):
        return self.values.get(option, default)


class FakeHeaters:
    def __init__(self):
        self.factories = {}

    def add_sensor_factory(self, sensor_type, factory):
        self.factories[sensor_type] = factory


class ModuleTest(unittest.TestCase):
    def make_sensor(self, values, objects=None, start_args=None):
        printer = FakePrinter(objects=objects, start_args=start_args)
        heaters = FakeHeaters()
        printer.objects["heaters"] = heaters
        cfg = FakeConfig(values=values, printer=printer)
        sensor = lcs.LoadCellSensor(cfg)
        return sensor, printer, heaters, cfg

    def test_load_config_registers_factory(self):
        printer = FakePrinter()
        heaters = FakeHeaters()
        printer.objects["heaters"] = heaters
        lcs.load_config(FakeConfig(name="load_cell_sensor", printer=printer))
        self.assertEqual(printer.load_config_calls, ["heaters"])
        self.assertEqual(heaters.factories.get("load_cell_sensor"), lcs.LoadCellSensor)

    def test_exactly_one_source(self):
        with self.assertRaises(ConfigError) as e:
            self.make_sensor({"load_cell": "alps_t0", "load_cell_probe": True})
        self.assertIn("ровно одну опцию-источник", str(e.exception))
        self.assertIn("[temperature_sensor alps_t0]", str(e.exception))
        with self.assertRaises(ConfigError):
            self.make_sensor({})
        # ровно один источник каждого вида проходит
        s, _, _, _ = self.make_sensor({"load_cell": "alps_t0"})
        self.assertEqual(s.source_name, "load_cell alps_t0")
        s, _, _, _ = self.make_sensor({"load_cell_probe": True})
        self.assertEqual(s.source_name, "load_cell_probe")

    def test_source_name_strips_spaces(self):
        s, _, _, _ = self.make_sensor({"load_cell": " alps_t1 "})
        self.assertEqual(s.source_name, "load_cell alps_t1")

    def test_connect_starts_timer_and_finds_source(self):
        mcu = FakeMCU()
        src = mock.MagicMock()
        s, printer, _, _ = self.make_sensor({"load_cell": "alps_t0"},
                                            objects={"load_cell alps_t0": src, "mcu": mcu})
        self.assertEqual(printer.events, [("klippy:connect", s.handle_connect),
                                          ("klippy:disconnect", s.handle_disconnect)])
        s.handle_connect()
        self.assertIs(s.source, src)
        self.assertEqual(printer.reactor.updates, [(s.sample_timer, FakeReactor.NOW)])
        self.assertEqual(printer.reactor.registered, [s._sample_load_cell])

    def test_connect_missing_source_is_config_error(self):
        s, printer, _, _ = self.make_sensor({"load_cell": "alps_t0"}, objects={"mcu": FakeMCU()})
        with self.assertRaises(ConfigError) as e:
            s.handle_connect()
        self.assertIn("[temperature_sensor alps_t0]", str(e.exception))
        self.assertIn("[load_cell alps_t0]", str(e.exception))
        self.assertEqual(printer.reactor.updates, [])

    def test_disconnect_stops_timer(self):
        s, printer, _, _ = self.make_sensor({"load_cell": "alps_t0"},
                                            objects={"load_cell alps_t0": object(), "mcu": FakeMCU()})
        s.handle_connect()
        s.handle_disconnect()
        self.assertIsNone(s.source)
        self.assertEqual(printer.reactor.updates[-1], (s.sample_timer, FakeReactor.NEVER))

    def test_sample_reads_force_g(self):
        mcu = FakeMCU()
        src = mock.MagicMock()
        src.get_status.return_value = {"force_g": 25.3, "is_calibrated": True, "tare_counts": -5}
        calls = []
        s, printer, _, _ = self.make_sensor({"load_cell": "alps_t0"},
                                            objects={"load_cell alps_t0": src, "mcu": mcu})
        s.handle_connect()
        s.setup_callback(lambda t, v: calls.append((t, v)))
        self.assertEqual(s.get_report_time_delta(), 0.5)
        nxt = s._sample_load_cell(100.0)
        self.assertEqual((nxt, calls), (100.5, [(100.25, 25.3)]))
        self.assertEqual(s.get_status(0), {"temperature": 25.3})

    def test_sample_uncalibrated_sends_sentinel(self):
        src = mock.MagicMock()
        src.get_status.return_value = {"is_calibrated": False, "counts_per_gram": None,
                                       "reference_tare_counts": None, "tare_counts": None}
        calls = []
        s, _, _, _ = self.make_sensor({"load_cell": "alps_t0"},
                                      objects={"load_cell alps_t0": src, "mcu": FakeMCU()})
        s.handle_connect()
        s.setup_callback(lambda t, v: calls.append((t, v)))
        self.assertEqual(s._sample_load_cell(10.0), 10.5)
        self.assertEqual(calls, [(10.25, lcs.NO_DATA)])
        self.assertEqual(s.get_status(0), {"temperature": -273.15})

    def test_sample_calibrated_tared_but_empty_buffer_waits(self):
        # force_g ещё нет (буфер средних пуст на старте): тик пропускается без callback
        src = mock.MagicMock()
        src.get_status.return_value = {"is_calibrated": True, "tare_counts": -5, "counts_per_gram": 138.0}
        calls = []
        s, _, _, _ = self.make_sensor({"load_cell": "alps_t0"},
                                      objects={"load_cell alps_t0": src, "mcu": FakeMCU()})
        s.handle_connect()
        s.setup_callback(lambda t, v: calls.append((t, v)))
        self.assertEqual(s._sample_load_cell(10.0), 10.5)
        self.assertEqual(calls, [])
        self.assertEqual(s.get_status(0), {"temperature": 0})

    def test_sample_exception_does_not_kill_timer(self):
        src = mock.MagicMock()
        src.get_status.side_effect = RuntimeError("boom")
        s, _, _, _ = self.make_sensor({"load_cell": "alps_t0"},
                                      objects={"load_cell alps_t0": src, "mcu": FakeMCU()})
        s.handle_connect()
        self.assertEqual(s._sample_load_cell(1.0), 1.5)      # вернулся следующий тик
        src.get_status.side_effect = None
        src.get_status.return_value = {"force_g": -12.5}
        self.assertEqual(s._sample_load_cell(1.5), 2.0)
        self.assertEqual(s.temp, -12.5)

    def test_sample_without_connect_is_safe(self):
        # таймер может сработать и до connect (источник ещё не найден): молча пропустить
        s, _, _, _ = self.make_sensor({"load_cell": "alps_t0"})
        s.setup_callback(lambda t, v: self.fail("callback без источника"))
        self.assertEqual(s._sample_load_cell(1.0), 1.5)

    def test_debugoutput_registers_nothing(self):
        s, printer, _, _ = self.make_sensor({"load_cell": "alps_t0"},
                                            start_args={"debugoutput": "out.gcode"})
        self.assertEqual(printer.events, [])

    def test_minmax_is_noop(self):
        s, _, _, _ = self.make_sensor({"load_cell_probe": True})
        s.setup_minmax(-50.0, 100.0)                          # граммы: пределы игнорируются
        self.assertEqual(s.get_report_time_delta(), 0.5)


if __name__ == "__main__":
    unittest.main()
