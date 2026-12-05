"""Калибровка датчиков ALPS (вес в граммах для фронтов и trigger_force зонда).

Новая команда cli: ``alps-calibrate`` (calibrate_alps.sh). Движок - сам Klipper
(``LOAD_CELL_CALIBRATE`` -> ``TARE`` -> ``CALIBRATE GRAMS=`` -> ``ACCEPT`` -> ``SAVE_CONFIG``):
мастер только ведёт пользователя по шагам и показывает его ответы. Ответы Klipper по HTTP не
видны (``printer/gcode/script`` отвечает {"result":"ok"}), поэтому читаются из хранилища
консоли Moonraker ``/server/gcode_store`` (записи command/response со временем); значения
после ACCEPT - из статуса объекта ``load_cell <имя>``. Нагрузку прикладывает человек: на
собранном принтере - кухонные весы под соплом, на стенде - груз известной массы на
нагревательном блоке; оси мастер не двигает никогда.

Совместимость с AutoPA (сторонняя extra): он читает сырые counts из load_cell/dump_force,
на которые калибровочные константы и sensor_orientation не влияют; переключение его датчика
(события tare/calibrate, «последний тарированный») - его штатное поведение, в итоге мастер
показывает, кто активен, и команду переключения. Мастер не пишет ни в один файл AutoPA.

Запросы к Moonraker - через update.Moonraker; SAVE_CONFIG проверяется по блоку #*#
(alps_extras.autosave_headers). Никакого sudo: калибровка - это HTTP и разговор с пользователем.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from . import INSTALL_DIR, VostokError, alps_extras, ui
from .integrations import _env, _home, _parse
from .update import Moonraker

USAGE_CALIBRATE = """\
Использование: calibrate_alps.sh [опции]

Калибровка датчиков ALPS весом известной массы: LOAD_CELL_CALIBRATE -> TARE ->
CALIBRATE GRAMS= -> ACCEPT -> SAVE_CONFIG (её выполняет сам Klipper). Нагрузку
прикладывает человек: сопло на кухонные весы (собранный принтер) или груз на
нагревательный блок (стенд). Оси не двигаются. Нужно минимум ~610 г, лучше ~1000 г.

  --load-cell ИМЯ     калибровать только этот датчик (alps_t0, alps_t1, load_cell_probe);
                      по умолчанию - все найденные по порядку
  --method Способ     printer (собранный принтер, весы) или bench (стенд, груз);
                      по умолчанию - спросить
  --grams N           нагрузка в граммах без вопроса (50…25000, обычно показание весов)
  --skip-save         не выполнять SAVE_CONFIG: калибровка живёт до перезапуска Klipper
  --printer-data DIR  каталог printer_data (по умолчанию ~/printer_data)
  --moonraker-url URL адрес Moonraker (по умолчанию http://localhost:7125)
  --dry-run           только показать план (датчики из printer.cfg), к Moonraker не обращаться
  -V, --version       показать версию установщика
  -h, --help          эта справка

Переменные окружения: PRINTER_DATA, MOONRAKER_URL.

AutoPA: он считает силу по сырым счётчикам АЦП и от калибровочных констант не зависит,
но его датчик - последний тарированный (LOAD_CELL_TARE/LOAD_CELL_CALIBRATE переключают
его): после мастера выполните LOAD_CELL_TARE LOAD_CELL=<датчик нужной головы> перед
AUTOPA_SWEEP. Подробности: docs/alps-calibration.md.
"""

# границы Klipper (load_cell.py cmd_CALIBRATE) и типичные значения ALPS
MIN_GRAMS, MAX_GRAMS = 50, 25000
LOW_GRAMS = 700            # ниже - предупреждение (требование Klipper ~610 г при 138 сч/г)
CPG_LOW, CPG_HIGH = 100.0, 180.0   # counts_per_gram ALPS ~138; сильно вне - подозрительно
ADC_RANGE = 0x7FFFFF       # ADS131M02: ±8388607, ёмкость = range / counts_per_gram
GCODE_STORE_COUNT = 100    # записей хранилища консоли хватит на ответ одной команды
SAVE_TIMEOUT = 120         # секунд ждать ready после SAVE_CONFIG (перезапуск Klipper)

# вариант «Начать датчик заново» из вопроса об ошибке (sentinel возврата _measure)
RESTART = "restart"

# значения-варианты вопросов: вопрос (первый аргумент ui.ask_*) - всегда литерал в месте вызова
# (требование теста-стража prompt_tr), переводы всех строк - в menu/prompt_tr.py
OPT_PRINTER = "Собранный принтер: кухонные весы на столе, сопло на чашу весов"
OPT_BENCH = "На столе (стенд): груз известной массы на нагревательном блоке"
OPT_RETRY = "Повторить замер (проверить нагрузку)"
OPT_ABORT = "Прервать мастер"


@dataclass
class CalibrateOptions:
    printer_data: str = ""
    moonraker_url: str = ""
    load_cell: str = ""
    method: str = ""          # printer | bench | "" (спросить)
    grams: int = 0            # 0 - спросить
    skip_save: bool = False
    dry_run: bool = False


# --------------------------------------------------------------------------- Moonraker

def gcode(moon: Moonraker, script: str) -> Tuple[bool, str]:
    """Выполнить G-команду: (True, '') или (False, текст ошибки Klipper из тела HTTP 400)."""
    url = moon.url + "/printer/gcode/script?script=" + urllib.parse.quote(script, safe="")
    try:
        with urllib.request.urlopen(url, data=b"", timeout=moon.timeout) as r:
            r.read()
        return True, ""
    except urllib.error.HTTPError as e:
        try:
            data = json.loads(e.read().decode("utf-8", "replace"))
            msg = data.get("error", {}).get("message", "")
        except Exception:
            msg = ""
        return False, msg or ("HTTP %s" % e.code)
    except Exception as e:                      # сеть, таймаут
        return False, str(e)


def responses(moon: Moonraker, since: float) -> List[str]:
    """Ответы Klipper из хранилища консоли после момента ``since`` (эпоха, сек).

    Записи ``response`` с временем >= since - 0.5 (запас на округление часов); текст
    дословно, с префиксами ``// ``/``!!`` как в консоли Klipper. У /server/gcode_store
    результат в result.gcode_store (без ключа status, поэтому get_json, не status)."""
    data = moon.get_json("/server/gcode_store?count=%d" % GCODE_STORE_COUNT)
    store = (data or {}).get("result", {}).get("gcode_store") or []
    return [str(it.get("message", "")) for it in store
            if it.get("type") == "response" and float(it.get("time") or 0) >= since - 0.5]


def cell_obj(cell: str) -> str:
    """Полное имя объекта Klipper по адресу датчика: alps_t0 -> «load_cell alps_t0»,
    load_cell_probe (без суффикса) -> как есть."""
    return cell if " " in cell else "load_cell " + cell


def cell_status(moon: Moonraker, cell: str) -> Dict:
    """Статус объекта датчика: /printer/objects/query?load_cell%20<имя> ({} - нет ответа)."""
    obj = cell_obj(cell)
    st = moon.status("/printer/objects/query?" + urllib.parse.quote(obj, safe=""))
    return (st or {}).get(obj) or {}


def capacity_kg(counts_per_gram: float) -> float:
    """Ёмкость датчика ±кг при данном counts_per_gram (до насыщения АЦП)."""
    return ADC_RANGE / counts_per_gram / 1000.0


# --------------------------------------------------------------------------- мастер

class Calibrate:
    def __init__(self, o: CalibrateOptions) -> None:
        self.o = o
        self.cfg_path = os.path.join(o.printer_data, "config", "printer.cfg")
        self.moon = Moonraker(o.moonraker_url, timeout=5)
        self.results: List[Dict] = []           # {"cell", "counts_per_gram", "reference_tare_counts"}
        self._guided: Optional[str] = None      # датчик, чей guided-режим открыт сейчас

    # --- служебные

    def _gcode(self, script: str, show: bool = True) -> Tuple[bool, str]:
        """Команда + дословный показ ответов Klipper из хранилища консоли."""
        t0 = time.time()
        ok, err = gcode(self.moon, script)
        if show:
            for text in responses(self.moon, t0):
                ui.info(text)
        return ok, err

    @staticmethod
    def _grams_check(ans: str) -> Optional[str]:
        try:
            val = int(ans.strip())
        except ValueError:
            return "Введите целое число граммов (от %d до %d)." % (MIN_GRAMS, MAX_GRAMS)
        if not MIN_GRAMS <= val <= MAX_GRAMS:
            return "Граммов должно быть от %d до %d." % (MIN_GRAMS, MAX_GRAMS)
        return None

    def _ask_grams(self) -> int:
        """Граммы: флаг или ввод с проверкой; < LOW_GRAMS - предупреждение."""
        if self.o.grams:
            return self.o.grams
        while True:
            ans = ui.ask_text("Нагрузка, граммов:", default="1000", check=self._grams_check)
            val = int(ans.strip())
            if val >= LOW_GRAMS:
                return val
            if ui.ask_yn("Нагрузка меньше 700 г: Klipper потребует отличия от нуля"
                         " минимум на ~610 г. Продолжить?", default="n"):
                return val

    # --- шаги

    def run(self) -> int:
        cells = self._cells()
        if self.o.dry_run:
            return self._dry_run(cells)
        self._preflight(cells)
        if not self.o.method:
            self.o.method = self._ask_method()
        ui.step("Калибровка датчиков")
        for cell in cells:
            res = self._calibrate_cell(cell)
            if res:
                self.results.append(res)
        self._save()
        self._summary()
        return 0

    def _cells(self) -> List[str]:
        """Адреса датчиков из printer.cfg (с include), по порядку; --load-cell оставляет один.

        Из имени секции берётся адрес объекта для LOAD_CELL=: «load_cell alps_t0» -> alps_t0,
        «load_cell_probe» (без суффикса) -> load_cell_probe."""
        cells = [name.split(" ", 1)[1] if " " in name else name
                 for name in alps_extras.load_cell_sections(self.cfg_path)]
        if self.o.load_cell:
            cells = [c for c in cells if c == self.o.load_cell]
        return sorted(set(cells))

    def _dry_run(self, cells: List[str]) -> int:
        ui.step("План калибровки (dry-run)")
        if not cells:
            ui.warn("активных секций [load_cell …]/[load_cell_probe] в конфиге нет")
            return 1
        for cell in cells:
            ui.info("- %s (%s): LOAD_CELL_CALIBRATE -> TARE -> CALIBRATE GRAMS=%s -> ACCEPT"
                    % (cell, alps_extras.side_of(cell), self.o.grams or 1000))
        if not self.o.skip_save:
            ui.info("SAVE_CONFIG: Klipper впишет counts_per_gram и reference_tare_counts"
                    " в блок #*# файла %s и перезапустится" % self.cfg_path)
        else:
            ui.info("без SAVE_CONFIG (--skip-save): калибровка живёт до перезапуска Klipper")
        ui.info("способ: %s" % (self.o.method or "спросить (весы на столе / груз на блоке)"))
        return 0

    def _preflight(self, cells: List[str]) -> None:
        """Moonraker доступен, Klipper ready, печать не идёт."""
        if not cells:
            raise VostokError("активных секций [load_cell …]/[load_cell_probe] в конфиге нет -"
                              " включите alps_display.cfg или блок зонда [load_cell_probe]")
        if self.moon.fetch("/server/info") is None:
            raise VostokError("Moonraker недоступен (%s): калибровка идёт через его API"
                              % self.o.moonraker_url)
        state = self.moon.printer_info("state")
        if state != "ready":
            raise VostokError("Klipper в состоянии %s (нужно ready): дождитесь запуска"
                              % (state or "?"))
        if self.moon.print_state() == "printing":
            raise VostokError("идёт печать: SAVE_CONFIG перезапустил бы Klipper,"
                              " откалибруйте после окончания печати")

    def _ask_method(self) -> str:
        opt = ui.ask_choice("Как приложить известную нагрузку к датчику?",
                            OPT_PRINTER, [OPT_PRINTER, OPT_BENCH])
        return "printer" if opt == OPT_PRINTER else "bench"

    def _start_guided(self, cell: str) -> None:
        """Войти в guided-режим; «Already Calibrating» - вопрос о прерывании прежней сессии."""
        ok, err = self._gcode("LOAD_CELL_CALIBRATE LOAD_CELL=%s" % cell, show=False)
        if ok:
            self._guided = cell
            return
        if "Already Calibrating" not in err:
            raise VostokError("Klipper не начал калибровку %s: %s" % (cell, err))
        if not ui.ask_yn("В Klipper уже активен режим калибровки. Прервать его (ABORT)"
                         " и начать заново?", default="n"):
            raise VostokError("сначала закройте текущую калибровку командой ABORT")
        self._gcode("ABORT", show=False)
        ok, err = self._gcode("LOAD_CELL_CALIBRATE LOAD_CELL=%s" % cell)
        if not ok:
            raise VostokError("Klipper не начал калибровку %s: %s" % (cell, err))
        self._guided = cell

    def _measure(self, cell: str) -> Optional[object]:
        """Пауза (инструкция по способу) + граммы + CALIBRATE GRAMS.

        Возврат: граммы (успех), RESTART («начать датчик заново»), None (прервать мастер)."""
        side = alps_extras.side_of(cell)
        while True:
            grams_hint = self.o.grams or 1000
            if self.o.method == "printer":
                ui.pause_hw("Поставьте весы на стол под соплом %s и опустите сопло на чашу"
                            " до %s г." % (side, grams_hint))
            else:
                ui.pause_hw("Положите или подвесьте груз %s г на нагревательный блок %s"
                            " (касается только блока)." % (grams_hint, side))
            grams = self._ask_grams()
            ok, err = self._gcode("CALIBRATE GRAMS=%d" % grams)
            if ok:
                return grams
            ui.error("Klipper не принял замер: %s" % (err or "ответов нет"))
            ui.info("нагрузка должна приходиться на блок сопла именно этой головы;"
                    " отличия от нуля нужно минимум ~610 г")
            opt = ui.ask_choice("Ошибка калибровки. Что делать?", OPT_RETRY,
                                [OPT_RETRY, RESTART, OPT_ABORT])
            if opt == OPT_ABORT:
                return None
            if opt == RESTART:
                return RESTART
            # OPT_RETRY: новая итерация цикла

    def _calibrate_cell(self, cell: str) -> Optional[Dict]:
        """Полный цикл одного датчика; None - датчик пропущен (прервано пользователем)."""
        ui.step("Датчик %s (%s)" % (cell, alps_extras.side_of(cell)))
        try:
            while True:
                ui.pause_hw("Снимите всю нагрузку с датчика %s (сопло и блок должны быть"
                            " свободны)." % cell)
                self._start_guided(cell)
                self._gcode("TARE")
                outcome = self._measure(cell)
                if outcome is None:
                    return None
                if outcome == RESTART:
                    continue
                grams = int(outcome)        # type: ignore[arg-type]
                ok, err = self._gcode("ACCEPT")
                if not ok:
                    ui.warn("ACCEPT не принят: %s" % (err or "ответов нет"))
                    return None
                self._guided = None          # ACCEPT закрывает guided-режим
                return self._report(cell, grams)
        finally:
            if self._guided == cell:         # прервано до ACCEPT - снять временные команды
                self._guided = None
                gcode(self.moon, "ABORT")

    def _report(self, cell: str, grams: int) -> Optional[Dict]:
        """Значения после ACCEPT, проверка counts_per_gram и знака под нагрузкой."""
        st = cell_status(self.moon, cell)
        cpg = st.get("counts_per_gram")
        tare = st.get("reference_tare_counts")
        if not st.get("is_calibrated") or cpg is None or tare is None:
            ui.warn("статус %s не показывает калибровку: %s" % (cell, st))
            return None
        ui.ok("%s: counts_per_gram %.5f, reference_tare_counts %d, ёмкость ±%.0f кг"
              % (cell, cpg, int(tare), capacity_kg(float(cpg))))
        if not CPG_LOW <= float(cpg) <= CPG_HIGH:
            ui.warn("counts_per_gram вне типичных ~138: проверьте массу груза и весы")
            if ui.ask_yn("Counts/gram %s сильно отличается от типичных ~138."
                         " Откалибровать %s заново?" % ("%.1f" % float(cpg), cell), default="n"):
                return self._calibrate_cell(cell)
        self._sign_check(cell, st)
        ui.pause_hw("Снимите всю нагрузку с датчика %s (сопло и блок должны быть"
                    " свободны)." % cell)
        return {"cell": cell, "counts_per_gram": float(cpg),
                "reference_tare_counts": int(tare)}

    def _sign_check(self, cell: str, st: Dict) -> None:
        """Знак force_g под ещё приложенной нагрузкой. Это проверка для фронтов/зонда:
        AutoPA читает сырые counts и от знака граммов не зависит."""
        force = st.get("force_g")
        if force is None:
            ui.warn("force_g недоступен - знак показаний не проверен")
            return
        if self.o.method == "printer":
            if force >= 0:
                ui.info("знак верный: сопло на весах = %+.1f г" % force)
            else:
                ui.warn("сопло давит на весы, а вес %+.1f г (отрицательный): добавьте в"
                        " printer.cfg (в «Пользовательских настройках», после include)"
                        " секцию [%s] со строкой sensor_orientation: inverted" % (force, cell))
        else:
            if force < 0:
                ui.info("знак верный для стенда: груз тянет блок вниз = %+.1f г" % force)
            else:
                ui.warn("груз тянет блок вниз, а вес %+.1f г (положительный): при работе"
                        " щупом (сопло давит на стол) показания будут отрицательными -"
                        " добавьте sensor_orientation: inverted в секцию [%s] printer.cfg"
                        % (force, cell))

    def _save(self) -> None:
        """SAVE_CONFIG + проверка блока #*#."""
        if not self.results:
            ui.warn("нечего сохранять: ни один датчик не откалиброван")
            return
        if self.o.skip_save:
            ui.warn("калибровка применена в памяти, но не сохранена (--skip-save):"
                    " после перезапуска Klipper значения вернутся")
            return
        if not ui.ask_yn("Сохранить калибровку в printer.cfg? SAVE_CONFIG перезапишет файл"
                         " и перезапустит Klipper.", default="y"):
            ui.warn("без SAVE_CONFIG калибровка живёт только до перезапуска Klipper")
            return
        ui.step("Сохранение (SAVE_CONFIG)")
        ok, err = self._gcode("SAVE_CONFIG")
        if not ok:
            ui.warn("SAVE_CONFIG не выполнен: %s" % (err or "ответов нет"))
            ui.info("вероятная причина - counts_per_gram активен во включённом файле"
                    " (ошибка «conflicts with included value»): закомментируйте его там")
            return
        if not alps_extras._wait_ready(self.o.moonraker_url, SAVE_TIMEOUT):
            ui.warn("Klipper не поднялся за %d с после SAVE_CONFIG: смотрите klippy.log"
                    % SAVE_TIMEOUT)
            return
        base = os.path.basename(self.cfg_path)
        for r in self.results:
            name = "load_cell %s" % r["cell"]
            if name in alps_extras.autosave_headers(self.cfg_path, [name]):
                ui.ok("сохранено в блоке #*# %s: [%s]" % (base, name))
            else:
                ui.warn("[%s] не появился в блоке #*# %s: закомментируйте counts_per_gram"
                        " во включённом файле и повторите SAVE_CONFIG" % (name, base))

    def _summary(self) -> None:
        ui.step("Итог")
        if not self.results:
            ui.warn("ни один датчик не откалиброван")
            return
        for r in self.results:
            ui.info("- %s (%s): %.1f сч/г, ноль %d"
                    % (r["cell"], alps_extras.side_of(r["cell"]),
                       r["counts_per_gram"], r["reference_tare_counts"]))
        ui.info("ноль плывёт с температурой: перед замерами выполняйте ALPS_TARE"
                " (или LOAD_CELL_TARE по нужному датчику)")
        autopa = (self.moon.status("/printer/objects/query?autopa") or {}).get("autopa") or {}
        name = autopa.get("load_cell_name")
        if name:
            ui.info("AutoPA сейчас пишет на датчик %s (последний тарированный); перед"
                    " AUTOPA_SWEEP для другой головы выполните: LOAD_CELL_TARE LOAD_CELL=%s"
                    % (name, name))


def main_alps_calibrate(argv: List[str]) -> int:
    """Точка входа calibrate_alps.sh (cli-команда alps-calibrate)."""
    res, rc = _parse(argv, {"--load-cell": "load_cell", "--method": "method", "--grams": "grams",
                            "--printer-data": "printer_data", "--moonraker-url": "moonraker_url"},
                     {"--skip-save": "skip_save", "--dry-run": "dry_run"},
                     USAGE_CALIBRATE, INSTALL_DIR)
    if rc is not None:
        return rc
    if res.get("yes"):
        raise VostokError("калибровка интерактивна (нужны груз и показания весов):"
                          " -y не поддерживается, есть только --dry-run")
    grams = int(res["grams"]) if "grams" in res else 0
    if "grams" in res and not MIN_GRAMS <= grams <= MAX_GRAMS:
        raise VostokError("--grams: число от %d до %d" % (MIN_GRAMS, MAX_GRAMS))
    method = str(res["method"]).strip().lower() if "method" in res else ""
    if method and method not in ("printer", "bench"):
        raise VostokError("--method: printer (весы на столе) или bench (груз на блоке)")
    o = CalibrateOptions(
        printer_data=str(res["printer_data"]) if "printer_data" in res
        else _env("PRINTER_DATA", _home() + "/printer_data"),
        moonraker_url=str(res["moonraker_url"]) if "moonraker_url" in res
        else _env("MOONRAKER_URL", "http://localhost:7125"),
        load_cell=str(res["load_cell"]) if "load_cell" in res else "",
        method=method, grams=grams,
        skip_save=bool(res.get("skip_save")), dry_run=bool(res.get("dry_run")))
    ui.set_options(yes=False, dry_run=o.dry_run)
    return Calibrate(o).run()
