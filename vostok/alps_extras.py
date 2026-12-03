"""AutoPA (сторонняя калибровка Pressure Advance по тензодатчику) и показания датчиков ALPS.

Новые команды cli: ``autopa`` (install_autopa.sh) и ``alps-display`` (install_alps_display.sh).
AutoPA не вендорится: репозиторий https://github.com/G0BL1N/autopa (AGPL-3.0, experimental)
клонируется, его install.sh запускается с отключённым stdin (сам задаёт вопросы при tty) и с env
KLIPPER/KLIPPER_ENV/CONFIG_DIR; секцию [autopa] и рестарты добавляем сами. Показания ALPS - файл
alps_display.cfg (шаблон templates/alps_display.cfg, плейсхолдеры @SENSORS@/@TARE@ подставляются
%-форматированием) + [include] в printer.cfg + симлинк klippy/extras/load_cell_sensor.py
(вес - как «температура» объекта temperature_sensor, см. шапку extras/load_cell_sensor.py).
Запросы к Moonraker - через update.Moonraker; правки конфигов - cfgfile (атомарно, .bak-<дата>).
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import stat
import tempfile
import time
import types
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from . import INSTALL_DIR, VostokError, cfgfile, ui
from .integrations import KS_SAVED_MARK, _check_not_root, _env, _first_line_has, _home, _parse, _prog, \
    http_request
from .system import Runner
from .update import Moonraker

AUTOPA_REPO_URL = "https://github.com/G0BL1N/autopa.git"
ALPS_DISPLAY_FILE = "alps_display.cfg"
ALPS_DISPLAY_MARK = "VOSTOK-ALPS-DISPLAY"          # маркер первой строки нашего файла
AUTOPA_MARK_START = "# >>> autopa >>>"             # marker-блоки upstream install.sh
AUTOPA_MARK_END = "# <<< autopa <<<"
KS_SERVICE_FILE = "/etc/systemd/system/KlipperScreen.service"
KS_MENU_START = "# >>> alps-menu >>> (ставит install_alps_display.sh; удаляется: install_alps_display.sh --uninstall)"
KS_MENU_END = "# <<< alps-menu <<<"
# Пункт «ALPS» в главном меню KlipperScreen: пишется в пользовательскую часть KlipperScreen.conf
# (до машинного блока #~#). enable - Jinja2 самого KlipperScreen: пункт прячется, когда макроса
# ALPS_TARE нет (единственный источник - зонд: макрос не пишется, пункт скрывается).
KS_MENU_BLOCK = KS_MENU_START + """
[menu __main alps]
name: ALPS — обнулить датчики
icon: filament
confirm: Обнулить (тарировать) датчики ALPS?
enable: {{ 'gcode_macro ALPS_TARE' in printer.config_sections }}
method: printer.gcode.script
params: {"script":"ALPS_TARE"}
""" + KS_MENU_END
# Блок датчика ([static_pwm_clock] + [load_cell]) - только когда определения [load_cell <датчик>]
# нет в другом файле цепочки. counts_per_gram/reference_tare_counts закомментированы не случайно:
# SAVE_CONFIG не сохраняет параметр, заданный во включённом файле («conflicts with included
# value»), - свои значения пишут в printer.cfg после include или калибруют (SAVE_CONFIG).
HW_TMPL = """
[static_pwm_clock %(clk)s]
pin: %(mcu)s:PA3
frequency: 8000000

[load_cell %(cell)s]
sensor_type: ads131m02
cs_pin: %(mcu)s:PA15
spi_bus: spi1_PB4_PB5_PB3
data_ready_pin: %(mcu)s:PB6
gain: 128
adc_channel: 0
pwm_clock: static_pwm_clock %(clk)s
#counts_per_gram: 138 # из блока [load_cell_probe] (electronics_*.cfg); если там другое — возьмите своё
#reference_tare_counts: <число из ответа LOAD_CELL_TARE>  # или LOAD_CELL_CALIBRATE LOAD_CELL=%(cell)s — сохранит сам
"""
# Обёртка датчика: вес как «температура» (подпись «°C» зашита во фронтах, число - граммы)
SENSOR_TMPL = """
# вес датчика как «температура»: во фронтах «Alps %(side)s …°C» = граммы
[temperature_sensor %(cell)s]
sensor_type: load_cell_sensor
%(source)s
"""
# Включающая секция - раньше всех обёрток (Klipper читает секции по порядку); не пишется,
# когда [load_cell_sensor] уже включён в другом файле цепочки
ENABLER_TMPL = """# Включающая секция: регистрирует sensor_type load_cell_sensor. Должна идти РАНЬШЕ всех
# секций [temperature_sensor …] с этим sensor_type (Klipper читает секции по порядку).
[load_cell_sensor]
"""
# Макрос обнуления - только для датчиков с [load_cell] (зонд тарируется сам перед касанием)
TARE_TMPL = """
[gcode_macro ALPS_TARE]
description: Обнулить (тарировать) датчики ALPS
gcode:
%(cmds)s
"""
AUTOPA_COMMENT = "# AutoPA — автоматическая калибровка Pressure Advance по тензодатчику" \
                 " (https://github.com/G0BL1N/autopa)"

USAGE_AUTOPA = """\
Использование: install_autopa.sh [опции]

AutoPA — автоматическая калибровка Pressure Advance по тензодатчику ALPS
(https://github.com/G0BL1N/autopa — сторонний компонент, experimental, AGPL-3.0).
Скрипт клонирует репозиторий в ~/autopa, запускает его install.sh (симлинк extra Klipper,
numpy в klippy-env, веб-интерфейс http://<адрес принтера>/autopa/ в nginx, [update_manager
autopa] в moonraker.conf), добавляет секцию [autopa] в printer.cfg и перезапускает Klipper.
Нужен [load_cell] или [load_cell_probe] в конфигурации.

  --printer-data DIR  каталог printer_data (по умолчанию ~/printer_data)
  --klipper-dir DIR   каталог Klipper (по умолчанию ~/klipper)
  --klippy-env DIR    окружение klippy, туда ставится numpy (по умолчанию ~/klippy-env)
  --autopa-dir DIR    каталог для клона autopa (по умолчанию ~/autopa, переменная AUTOPA_DIR)
  --moonraker-url URL адрес Moonraker (по умолчанию http://localhost:7125)
  --no-nginx          не настраивать веб-интерфейс (передаётся install.sh как --no-nginx)
  --no-update-manager не регистрировать обновление autopa в Moonraker (install.sh: --no-moonraker)
  --no-config         не добавлять секцию [autopa] в printer.cfg и не перезапускать Klipper
  --force             пересоздать каталог autopa, если он занят не git-клоном
  --uninstall         убрать секцию, симлинк и marker-блоки из moonraker.conf и nginx
  --dry-run           ничего не менять, только показать план
  -y, --yes           не задавать вопросов
  -V, --version       показать версию установщика
  -h, --help          эта справка

Переменные окружения: PRINTER_DATA, KLIPPER_DIR, KLIPPY_ENV, AUTOPA_DIR, AUTOPA_REPO_URL, MOONRAKER_URL.
"""

USAGE_ALPS_DISPLAY = """\
Использование: install_alps_display.sh [опции]

Показания датчиков ALPS (вес в граммах) в секции датчиков фронтов — карточка датчиков Fluidd
и панель температуры KlipperScreen (подпись «°C» зашита во фронтах: «Alps T0 25.3°C» = 25.3 г,
показания без калибровки видны как -273.2). Пишется файл alps_display.cfg ([load_cell
alps_t0/alps_t1] или показания из зонда [load_cell_probe], обёртки [temperature_sensor …] с
sensor_type load_cell_sensor и макрос ALPS_TARE), подключается в printer.cfg, модуль Klipper
ставится симлинком klippy/extras/load_cell_sensor.py. Датчики определяются по printer.cfg:
[mcu alps], [mcu alps_t1] (serial ...stm32f072xb...); нужен форк Klipper с load_cell
(dmbutyugin/generic-cartesian).

  --printer-data DIR  каталог printer_data (по умолчанию ~/printer_data)
  --klipper-dir DIR   каталог Klipper (по умолчанию ~/klipper)
  --moonraker-url URL адрес Moonraker (по умолчанию http://localhost:7125)
  --force             перезаписать чужой alps_display.cfg и заменить чужой load_cell_sensor.py
  --uninstall         закомментировать [include alps_display.cfg], удалить наш файл, пункт меню
                      KlipperScreen, симлинк модуля и записи датчиков из SAVE_CONFIG
  --dry-run           ничего не менять, только показать план
  -y, --yes           не задавать вопросов
  -V, --version       показать версию установщика
  -h, --help          эта справка

Переменные окружения: PRINTER_DATA, KLIPPER_DIR, MOONRAKER_URL.
"""


# --------------------------------------------------------------------------- общие хелперы

def cell_of(mcu: str) -> str:
    """Имя датчика ([load_cell …]) для платы [mcu …]: alps -> alps_t0, иначе - имя секции."""
    return "alps_t0" if mcu == "alps" else mcu


def clock_of(cell: str) -> str:
    """Имя [static_pwm_clock …] для датчика: alps_t0 -> alps_clk, иначе <датчик>_clk."""
    return "alps_clk" if cell == "alps_t0" else cell + "_clk"


def side_of(cell: str) -> str:
    """Голова для сообщений: alps_t0 -> T0, alps_t1 -> T1, иначе - имя датчика."""
    return {"alps_t0": "T0", "alps_t1": "T1"}.get(cell, cell.upper())


def load_cell_sections(cfg_path) -> List[str]:
    """Активные имена секций [load_cell …]/[load_cell_probe …] (printer.cfg с include), в порядке файлов."""
    return [s.name for s in cfgfile.sections(cfgfile.read_with_includes(cfg_path))
            if s.name.split(" ", 1)[0] in ("load_cell", "load_cell_probe")]


def sensor_sections(cfg_path) -> List[str]:
    """Активные имена секций [temperature_sensor …] с sensor_type: load_cell_sensor
    (printer.cfg с include) - обёртки показаний, наши или настроенные вручную."""
    text = _read_file(cfg_path)
    if text is None:
        return []
    return [s.name for _, t in cfgfile.include_chain(text, cfg_path)
            for s in cfgfile.sections(t)
            if s.name.startswith("temperature_sensor ")
            and s.opts.get("sensor_type") == "load_cell_sensor"]


def probe_mcu(sec: cfgfile.Section) -> str:
    """Плата зонда [load_cell_probe]: префикс до «:» у cs_pin/dout_pin («alps:PA15» -> alps).
    Пусто - пина с платой нет (зонд не на ALPS-плате, показания из него не взять)."""
    for k in ("cs_pin", "dout_pin"):
        v = re.sub(r"^[!^~\s]+", "", sec.opts.get(k, ""))
        if ":" in v:
            mcu = v.split(":", 1)[0].strip()
            if mcu:
                return mcu
    return ""


def split_save_block(text: str) -> Tuple[str, str]:
    """(тело, блок) текста с машинным блоком SAVE_CONFIG (строки «#*# …»): блок - от первой
    строки «#*# <» до конца ('' - блока нет), тело заканчивается ровно одним \\n."""
    lines = text.split("\n")
    pos = next((i for i, ln in enumerate(lines) if ln.startswith("#*# <")), None)
    if pos is None:
        body = text.rstrip("\n")
        return (body + "\n" if body else ""), ""
    body = "\n".join(lines[:pos]).rstrip("\n")
    return (body + "\n" if body else ""), "\n".join(lines[pos:]).rstrip("\n")


def autosave_headers(cfg_path, names: List[str]) -> List[str]:
    """Какие из names сейчас записаны в блоке SAVE_CONFIG файла (строки «#*# [name]»)."""
    text = _read_file(cfg_path) or ""
    return [n for n in names if re.search(r"^#\*# \[%s\]" % re.escape(n), text, re.M)]


def _file_items(text: str) -> List[Tuple[str, object]]:
    """Элементы файла в порядке их чтения Klipper: ("incl", спецификация include) или
    ("sec", cfgfile.Section). Как cfgfile.sections, но include-строки не пропускаются."""
    res: List[Tuple[str, object]] = []
    cur = None
    for ln in text.split("\n"):
        m = re.match(r"^\s*\[include[ \t]+([^\]]+)\]", ln)
        if m:
            cur = None
            res.append(("incl", m.group(1).strip()))
            continue
        m = cfgfile.HDR.match(ln)
        if m:
            cur = cfgfile.Section(cfgfile._name(m.group(1)))
            res.append(("sec", cur))
            continue
        if cur is None or ln[:1] in ("#", ";") or ":" not in ln or ln[:1] in (" ", "\t"):
            continue
        k, _, v = ln.partition(":")
        k = k.strip()
        cur.items.append((k, v))
        cur.opts[k] = v.split(" #")[0].split("\t#")[0].strip()
    return res


def strip_marker_block(text: str, start: str, end: str) -> Optional[str]:
    """Текст без блока между строками start и end (сами строки-маркеры тоже убираются).
    None - маркера start нет (или нет закрывающего end): убирать нечего/нечаянно."""
    if start not in text or end not in text:
        return None
    lines = text.split("\n")
    a = next((i for i, ln in enumerate(lines) if ln.strip() == start), None)
    b = next((i for i in range(a + 1, len(lines)) if lines[i].strip() == end), None) if a is not None else None
    if a is None or b is None:
        return None
    return "\n".join(lines[:a] + lines[b + 1:])


def nginx_site_with_websocket() -> str:
    """Файл сайта nginx с ``location /websocket`` (как find_site в install.sh autopa: сначала
    sites-enabled/*, потом conf.d/*.conf). Пустая строка - такого сайта нет.
    NGINX_CONF_DIR - другой корень конфигов nginx (тесты/golden)."""
    root = os.environ.get("NGINX_CONF_DIR") or "/etc/nginx"
    for pat in (os.path.join(root, "sites-enabled", "*"), os.path.join(root, "conf.d", "*.conf")):
        for f in sorted(glob.glob(pat)):
            try:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    if re.search(r"location\s+/websocket", fh.read()):
                        return f
            except OSError:
                continue
    return ""


def _wait_ready(moon_url: str, timeout: int = 90) -> bool:
    """Ждать состояние Klipper ``ready`` до timeout секунд (после рестарта хост поднимается не сразу)."""
    moon = Moonraker(moon_url, timeout=2)
    for _ in range(timeout):
        if moon.printer_info("state") == "ready":
            return True
        time.sleep(1)
    return False


def _wait_moonraker(moon_url: str, tries: int = 60) -> bool:
    """Ждать ответа Moonraker после рестарта (wait_moonraker из host.py; ленивый импорт - без цикла)."""
    from .host import wait_moonraker
    return wait_moonraker(types.SimpleNamespace(moon=Moonraker(moon_url, timeout=2)), tries)


def _restart_klipper(runner: Runner, moon_url: str) -> int:
    """Перезапустить Klipper и дождаться ready: 0 - ready, 1 - не ready, 2 - идёт печать
    (тогда Klipper не трогаем). Moonraker недоступен - рестарт выполняем, состояние не ждём."""
    moon = Moonraker(moon_url)
    if moon.print_state() == "printing":
        return 2
    if not runner.systemctl("restart", "klipper"):
        ui.warn("не удалось перезапустить Klipper (systemctl)")
    if moon.fetch("/server/info") is None:
        ui.warn("Moonraker недоступен (%s): готовность Klipper проверить нечем" % moon_url)
        return 0
    return 0 if _wait_ready(moon_url) else 1


def _read_file(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def _rollback_cfg(cfg: str, remove_section: bool, remove_include: bool) -> None:
    """Откат после неудачного рестарта: убрать секцию [autopa] и/или [include alps_display.cfg]."""
    if remove_section and cfgfile.section_state(cfg, "autopa") == "active":
        if not cfgfile.remove_section(cfg, "autopa"):
            ui.warn("секцию [autopa] не удалось убрать: сделайте это сами")
    if remove_include:
        cfgfile.module_remove_include(cfg, ALPS_DISPLAY_FILE)


def _step_restart(o, runner: Runner, cfg: str, remove_section: bool, remove_include: bool,
                  ask_rollback: Callable[[], bool]) -> int:
    """Рестарт Klipper после правки printer.cfg: 0 - ready; 1 - сбой (идёт печать, не ready -
    вопрос отката ask_rollback с умолчанием «да»). В dry-run только печатает план."""
    ui.step("Перезапуск Klipper")
    if o.dry_run:
        ui.info("[dry-run] systemctl restart klipper")
        return 0
    rc = _restart_klipper(runner, o.moonraker_url)
    if rc == 2:
        ui.warn("идёт печать — Klipper не перезапускаю; после печати выполните:"
                " sudo systemctl restart klipper")
        return 1
    if rc == 1:
        if ask_rollback():
            _rollback_cfg(cfg, remove_section, remove_include)
            if _restart_klipper(runner, o.moonraker_url) == 0:
                ui.ok("изменение отменено, Klipper запустился")
            else:
                ui.warn("Klipper не запустился и после отката: смотрите klippy.log")
        else:
            ui.warn("изменение оставлено, Klipper не запускается: смотрите klippy.log")
        return 1
    ui.ok("Klipper перезапущен, состояние ready")
    return 0


# --------------------------------------------------------------------------- AutoPA

@dataclass
class AutoPAOptions:
    printer_data: str = ""
    klipper_dir: str = ""
    klippy_env: str = ""
    autopa_dir: str = ""
    autopa_repo_url: str = AUTOPA_REPO_URL
    moonraker_url: str = ""
    nginx: bool = True
    update_manager: bool = True
    add_config: bool = True
    uninstall: bool = False
    force: bool = False
    dry_run: bool = False
    yes: bool = False


class AutoPA:
    """install_autopa.sh: клон autopa, install.sh upstream, секция [autopa], рестарт и проверка."""

    def __init__(self, o: AutoPAOptions, install_dir: Path = INSTALL_DIR, runner: Optional[Runner] = None,
                 http: Callable = http_request, prog: Optional[str] = None) -> None:
        self.o = o
        self.install_dir = Path(install_dir)
        # запросы к Moonraker идут через update.Moonraker; http - единый DI-контракт команд
        self.http = http
        self.runner = runner or Runner()
        self.prog = prog or _prog("install_autopa.sh", self.install_dir)
        self.cfg = os.path.join(o.printer_data, "config", "printer.cfg")
        self.moonraker_conf = os.path.join(o.printer_data, "config", "moonraker.conf")
        self.extras_path = os.path.join(o.klipper_dir, "klippy", "extras", "autopa")
        self.install_sh = os.path.join(o.autopa_dir, "install.sh")

    # -- состояние

    def installed(self) -> Tuple[bool, str]:
        """(модуль подключён, состояние секции [autopa]): модуль - symlink или каталог extras/autopa."""
        module = os.path.islink(self.extras_path) or os.path.isdir(self.extras_path)
        return module, cfgfile.section_state(self.cfg, "autopa")

    # -- установка

    def checks(self) -> None:
        ui.step("Проверки")
        if not os.path.isdir(os.path.join(self.o.klipper_dir, "klippy", "extras")):
            raise VostokError("нет %s: Klipper не установлен? (--klipper-dir)"
                              % os.path.join(self.o.klipper_dir, "klippy", "extras"))
        if not os.path.isfile(self.cfg):
            raise VostokError("нет %s (--printer-data)" % self.cfg)
        cells = load_cell_sections(self.cfg)
        if not cells:
            ui.warn("AutoPA нужен [load_cell] или [load_cell_probe]: включите показания ALPS "
                    "(install_alps_display.sh) или зонд (блок в electronics_*.cfg)")
        module, state = self.installed()
        ui.info("Текущее состояние: модуль %s, секция [autopa] %s"
                % ("установлен" if module else "не установлен", state))
        ui.ok("проверки пройдены")

    def step_clone(self) -> int:
        ui.step("Код AutoPA (%s)" % self.o.autopa_dir)
        d = self.o.autopa_dir
        if os.path.isdir(os.path.join(d, ".git")):
            ui.info("репозиторий уже склонирован")
            return 0
        busy = os.path.isdir(d) and bool(os.listdir(d))
        if busy and self.o.dry_run:
            ui.info("[dry-run] git clone %s %s (каталог занят: понадобится --force)"
                    % (self.o.autopa_repo_url, d))
            return 0
        if busy:
            if not self.o.force:
                raise VostokError("%s занят и не git-клон autopa: удалите его сами или запустите с --force" % d)
            shutil.rmtree(d)
        if self.o.dry_run:
            ui.info("[dry-run] git clone %s %s" % (self.o.autopa_repo_url, d))
            return 0
        cp = self.runner.run(["git", "clone", self.o.autopa_repo_url, d], check=False)
        if cp.returncode != 0:
            ui.warn("git clone не удался: посмотрите вывод выше; повторите: %s" % self.prog)
            return 1
        ui.ok("склонирован %s" % d)
        return 0

    def step_install_sh(self) -> int:
        """install.sh upstream: идемпотентен, всё делает сам (numpy, симлинк, nginx, moonraker.conf).
        stdin в /dev/null: при tty-stdin скрипт задаёт свои вопросы read -p. Klipper он не
        перезапускает и секцию [autopa] не пишет - это шаги step_moonraker/step_section."""
        ui.step("Установка модуля (install.sh autopa)")
        o = self.o
        if not o.dry_run and not os.path.isfile(self.install_sh):
            raise VostokError("нет %s: в %s не клон autopa (AUTOPA_DIR)" % (self.install_sh, o.autopa_dir))
        flags = []
        if not o.nginx:
            flags.append("--no-nginx")
        if not o.update_manager:
            flags.append("--no-moonraker")
        env = {"KLIPPER": o.klipper_dir, "KLIPPER_ENV": o.klippy_env,
               "CONFIG_DIR": os.path.join(o.printer_data, "config")}
        if o.dry_run:
            ui.info("[dry-run] %s bash %s %s" % (" ".join("%s=%s" % kv for kv in sorted(env.items())),
                                                 self.install_sh, " ".join(flags)))
            return 0
        cp = self.runner.run(["bash", self.install_sh] + flags, check=False, tee=True, cwd=o.autopa_dir,
                             env=env, stdin_devnull=True)
        if cp.returncode != 0:
            ui.warn("install.sh завершился с кодом %d: возможно, установлено частично; скрипт идемпотентен,"
                    " повторите: %s" % (cp.returncode, self.prog))
            return 1
        ui.ok("install.sh завершился без ошибок")
        if o.nginx and not nginx_site_with_websocket():
            ui.info("сайт с location /websocket в nginx не найден: веб-интерфейс autopa не настроится;"
                    " g-code команды AutoPA работают и без него")
        return 0

    def step_moonraker(self) -> int:
        ui.step("Moonraker: обновление autopa")
        o = self.o
        if not o.update_manager:
            ui.info("--no-update-manager: блок [update_manager autopa] не проверяю")
            return 0
        text = _read_file(self.moonraker_conf) or ""
        if o.dry_run:
            # install.sh в dry-run ещё не запускался: блока может и не быть - план, а не предупреждение
            if AUTOPA_MARK_START in text:
                ui.info("[dry-run] systemctl restart moonraker (блок [update_manager autopa] уже в %s)"
                        % self.moonraker_conf)
            else:
                ui.info("[dry-run] install.sh добавит блок [update_manager autopa] в %s, затем systemctl restart moonraker"
                        % self.moonraker_conf)
            return 0
        if AUTOPA_MARK_START not in text:
            ui.warn("в %s нет блока autopa: install.sh не настроил обновление (смотрите его вывод выше);"
                    " повторите: %s" % (self.moonraker_conf, self.prog))
            return 0
        if not self.runner.systemctl("restart", "moonraker"):
            ui.warn("не удалось перезапустить Moonraker: сделайте это сами, иначе autopa не появится"
                    " в Update Manager")
            return 0
        if _wait_moonraker(o.moonraker_url):
            ui.ok("Moonraker перезапущен, [update_manager autopa] зарегистрирован")
        else:
            ui.warn("Moonraker не ответил после перезапуска: проверьте его состояние позже")
        return 0

    def step_section(self) -> int:
        ui.step("Секция [autopa] в printer.cfg")
        state = cfgfile.section_state(self.cfg, "autopa")
        if state == "active":
            ui.info("секция [autopa] уже есть")
            return 0
        if state == "commented":
            ui.warn("секция [autopa] закомментирована — оставляю; раскомментируйте её сами"
                    " или удалите: %s --uninstall" % self.prog)
            return 1
        if self.o.dry_run:
            ui.info("[dry-run] добавить секцию [autopa] в %s" % self.cfg)
            return 0
        cfgfile.add_section(self.cfg, "autopa", comment=AUTOPA_COMMENT)
        ui.ok("добавлена секция [autopa] в %s" % self.cfg)
        return 0

    def step_restart(self) -> int:
        return _step_restart(self.o, self.runner, self.cfg, True, False, self._ask_rollback)

    @staticmethod
    def _ask_rollback() -> bool:
        return ui.ask_yn("Klipper не запустился с секцией [autopa]. Убрать секцию и перезапустить"
                         " Klipper?", "y")

    def step_check(self) -> None:
        ui.step("Проверка модуля")
        if self.o.dry_run:
            return
        st = Moonraker(self.o.moonraker_url).status("/printer/objects/query?autopa")
        if st is None:
            ui.warn("Moonraker не ответил: загрузку модуля проверить нечем")
        elif "autopa" in st:
            ui.ok("AutoPA загружен (объект autopa отвечает)")
        else:
            ui.warn("модуль autopa не загрузился: смотрите klippy.log (установился ли numpy в klippy-env?)")

    def install(self) -> int:
        self.checks()
        rc = self.step_clone()
        if rc:
            return rc
        rc = self.step_install_sh()
        if rc:
            return rc
        self.step_moonraker()
        if self.o.add_config:
            rc = self.step_section()
            if rc:
                return rc
            rc = self.step_restart()
            if rc:
                return rc
            self.step_check()
        else:
            ui.info("секция [autopa] не добавлялась (--no-config): добавьте её и перезапустите Klipper")
        ui.step("Готово")
        if self.o.nginx:
            ui.info("Веб-интерфейс: http://<адрес принтера>/autopa/ (обновление autopa - в Update Manager Fluidd).")
        cells = [s for s in load_cell_sections(self.cfg) if s.split(" ", 1)[0] == "load_cell"]
        if len(cells) >= 2:
            ui.info("Датчиков два (IDEX): датчик AutoPA - последний тарированный; перед калибровкой головы"
                    " выполните LOAD_CELL_TARE LOAD_CELL=alps_t0 или LOAD_CELL=alps_t1.")
        ui.info("Удалить: %s --uninstall" % self.prog)
        return 0

    # -- удаление

    def _strip_moonraker(self) -> bool:
        text = _read_file(self.moonraker_conf)
        if text is None:
            return False
        new = strip_marker_block(text, AUTOPA_MARK_START, AUTOPA_MARK_END)
        if new is None:
            ui.info("блока autopa в %s нет" % self.moonraker_conf)
            return False
        if self.o.dry_run:
            ui.info("[dry-run] убрать блок autopa из %s" % self.moonraker_conf)
            return True
        cfgfile.atomic_write(self.moonraker_conf, new, backup=True)
        ui.ok("блок autopa убран из %s" % self.moonraker_conf)
        return True

    def _strip_nginx(self) -> bool:
        site = nginx_site_with_websocket()
        if not site:
            ui.info("сайт nginx с /websocket не найден: в nginx убирать нечего")
            return False
        text = _read_file(site)
        if text is None:
            ui.warn("не удалось прочитать %s" % site)
            return False
        new = strip_marker_block(text, AUTOPA_MARK_START, AUTOPA_MARK_END)
        if new is None:
            ui.info("блока autopa в %s нет" % site)
            return False
        if self.o.dry_run:
            ui.info("[dry-run] убрать блок autopa из %s" % site)
            return True
        real = os.path.realpath(site)  # sites-enabled - обычно симлинк в sites-available: правим цель
        mode = "%04o" % stat.S_IMODE(os.stat(real).st_mode)
        d = os.path.dirname(real)
        if os.path.basename(d) == "sites-enabled":
            # каталог sites-enabled включается nginx'ом целиком: копия .bak-<дата> рядом сломала бы nginx -t
            alt = os.path.join(os.path.dirname(d), "sites-available")
            d = alt if os.path.isdir(alt) else os.path.expanduser("~")
        bak = os.path.join(d, os.path.basename(real) + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
        fd, tmp = tempfile.mkstemp()
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(new)
            self.runner.sudo(["cp", real, bak])
            self.runner.sudo(["install", "-m", mode, "-o", "root", "-g", "root", tmp, real])
            if self.runner.sudo(["nginx", "-t"], check=False, capture=True).returncode != 0:
                ui.warn("nginx -t не прошёл, возвращаю прежний файл (%s): смотрите вывод выше" % bak)
                self.runner.sudo(["install", "-m", mode, "-o", "root", "-g", "root", bak, real])
                return False
            self.runner.sudo(["systemctl", "reload", "nginx"])
            ui.ok("блок autopa убран из %s (прежний файл: %s)" % (site, bak))
            return True
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def _strip_module(self) -> bool:
        p = Path(self.extras_path)
        if not p.is_symlink():
            if p.exists():
                ui.warn("%s — не симлинк, не удаляю (удалите сами)" % p)
            else:
                ui.info("симлинк %s отсутствует" % p)
            return False
        target = os.path.realpath(str(p))
        want = os.path.join(os.path.realpath(self.o.autopa_dir), "autopa")
        if target != want:
            ui.warn("симлинк %s ведёт в %s, а не в %s: не трогаю (удалите сами, если это чужая копия)"
                    % (p, target, want))
            return False
        if self.o.dry_run:
            ui.info("[dry-run] rm %s" % p)
            return True
        os.unlink(str(p))
        ui.ok("удалён %s" % p)
        return True

    def _strip_section(self) -> bool:
        state = cfgfile.section_state(self.cfg, "autopa")
        if state == "none":
            ui.info("секции [autopa] в конфигурации нет")
            return False
        if state == "commented":
            ui.info("секция [autopa] уже закомментирована")
            return False
        if self.o.dry_run:
            ui.info("[dry-run] удалить секцию [autopa] из %s" % self.cfg)
            return True
        # сначала вместе с нашим комментарием; комментарий изменён - убираем секцию без него
        removed = cfgfile.remove_section(self.cfg, "autopa", comment=AUTOPA_COMMENT) or \
            cfgfile.remove_section(self.cfg, "autopa")
        if removed:
            ui.ok("секция [autopa] удалена из %s" % self.cfg)
            return True
        ui.warn("активная секция [autopa] не найдена в %s (может, в include?): уберите её сами -"
                " без модуля Klipper не запустится" % self.cfg)
        return False

    def uninstall(self) -> int:
        o = self.o
        ui.step("Удаление AutoPA")
        touched_moon = self._strip_moonraker()
        self._strip_nginx()
        self._strip_module()
        touched_cfg = self._strip_section()
        if touched_moon and not o.dry_run:
            ui.step("Перезапуск Moonraker")
            if self.runner.systemctl("restart", "moonraker") and _wait_moonraker(o.moonraker_url):
                ui.ok("Moonraker перезапущен")
            else:
                ui.warn("перезапустите Moonraker сами: sudo systemctl restart moonraker")
        if touched_cfg and not o.dry_run:
            ui.step("Перезапуск Klipper")
            rc = _restart_klipper(self.runner, o.moonraker_url)
            if rc == 2:
                ui.warn("идёт печать — перезапустите Klipper после печати: sudo systemctl restart klipper")
            elif rc == 1:
                ui.warn("Klipper не запустился после удаления: смотрите klippy.log")
            else:
                ui.ok("Klipper перезапущен")
        ui.info("Код autopa и numpy не удаляются: rm -rf %s; %s/bin/pip uninstall -y numpy"
                % (o.autopa_dir, o.klippy_env))
        return 0

    def run(self) -> int:
        _check_not_root()
        return self.uninstall() if self.o.uninstall else self.install()


def main_autopa(argv: List[str]) -> int:
    """Точка входа install_autopa.sh."""
    res, rc = _parse(argv, {"--printer-data": "printer_data", "--klipper-dir": "klipper_dir",
                            "--klippy-env": "klippy_env", "--autopa-dir": "autopa_dir",
                            "--moonraker-url": "moonraker_url"},
                     {"--no-nginx": "no_nginx", "--no-update-manager": "no_update_manager",
                      "--no-config": "no_config", "--uninstall": "uninstall", "--force": "force",
                      "--dry-run": "dry_run"},
                     USAGE_AUTOPA, INSTALL_DIR)
    if rc is not None:
        return rc
    o = AutoPAOptions(
        printer_data=str(res["printer_data"]) if "printer_data" in res
        else _env("PRINTER_DATA", _home() + "/printer_data"),
        klipper_dir=str(res["klipper_dir"]) if "klipper_dir" in res
        else _env("KLIPPER_DIR", _home() + "/klipper"),
        klippy_env=str(res["klippy_env"]) if "klippy_env" in res
        else _env("KLIPPY_ENV", _home() + "/klippy-env"),
        autopa_dir=str(res["autopa_dir"]) if "autopa_dir" in res
        else _env("AUTOPA_DIR", _home() + "/autopa"),
        autopa_repo_url=_env("AUTOPA_REPO_URL", AUTOPA_REPO_URL),
        moonraker_url=str(res["moonraker_url"]) if "moonraker_url" in res
        else _env("MOONRAKER_URL", "http://localhost:7125"),
        nginx=not res.get("no_nginx"), update_manager=not res.get("no_update_manager"),
        add_config=not res.get("no_config"), uninstall=bool(res.get("uninstall")),
        force=bool(res.get("force")), dry_run=bool(res.get("dry_run")), yes=bool(res.get("yes")))
    ui.set_options(yes=o.yes, dry_run=o.dry_run)
    runner = Runner()
    # sudo нужен и на uninstall (nginx): пароль один раз, кэш держит фоновый поток
    with runner.sudo_keepalive(enabled=not o.dry_run):
        return AutoPA(o, runner=runner).run()


# --------------------------------------------------------------------------- показания ALPS

@dataclass
class SensorPlan:
    """Что писать в alps_display.cfg для одного датчика: source - источник показаний
    (load_cell|probe); hw - нужен ли блок [static_pwm_clock]+[load_cell], sensor - нужна ли
    обёртка [temperature_sensor] (False, когда секция уже определена в другом файле цепочки)."""
    mcu: str
    cell: str
    side: str
    source: str
    hw: bool
    sensor: bool


@dataclass
class AlpsDisplayOptions:
    printer_data: str = ""
    klipper_dir: str = ""
    moonraker_url: str = ""
    force: bool = False
    uninstall: bool = False
    dry_run: bool = False
    yes: bool = False


class AlpsDisplay:
    """install_alps_display.sh: alps_display.cfg ([load_cell …]/обёртки [temperature_sensor …]
    с sensor_type load_cell_sensor, макрос ALPS_TARE) + [include] + симлинк модуля Klipper."""

    def __init__(self, o: AlpsDisplayOptions, install_dir: Path = INSTALL_DIR, runner: Optional[Runner] = None,
                 http: Callable = http_request, prog: Optional[str] = None) -> None:
        self.o = o
        self.install_dir = Path(install_dir)
        self.http = http               # запросы к Moonraker идут через update.Moonraker
        self.runner = runner or Runner()
        self.prog = prog or _prog("install_alps_display.sh", self.install_dir)
        self.cfg = os.path.join(o.printer_data, "config", "printer.cfg")
        self.path = os.path.join(o.printer_data, "config", ALPS_DISPLAY_FILE)
        self.template = self.install_dir / "templates" / ALPS_DISPLAY_FILE
        self.module_file = self.install_dir / "extras" / "load_cell_sensor.py"
        self.extras_path = os.path.join(o.klipper_dir, "klippy", "extras", "load_cell_sensor.py")
        self.mcus: List[str] = []      # имена секций [mcu …] с serial …stm32f072xb…, в порядке файла
        self.cells: List[str] = []     # имена датчиков ([load_cell …])
        self.plan: List[SensorPlan] = []
        self.enabler_elsewhere = False  # [load_cell_sensor] уже включён в другом файле
        self.tare_elsewhere = False     # макрос ALPS_TARE уже определён в другом файле
        self.rendered = ""

    # -- датчики и «что уже есть»

    def _sensors(self) -> List[str]:
        """Платы ALPS: секции [mcu …] с serial …stm32f072xb… (printer.cfg с include), в порядке файла."""
        return [name[4:].strip() for name, key, val in cfgfile.list_mcus(self.cfg)
                if name.startswith("mcu ") and "stm32f072xb" in val.lower()]

    def _chain(self) -> List[Tuple[str, str]]:
        """Цепочка (realpath, текст) printer.cfg с include (наш файл попадает, только когда подключён)."""
        text = _read_file(self.cfg)
        return cfgfile.include_chain(text, self.cfg) if text is not None else []

    def _classify(self) -> None:
        """План по датчикам + что уже определено в других файлах цепочки. Наш файл исключается:
        его прошлый рендер не считается «настроено вручную». Зонд-источник: [load_cell_probe]
        на плате ALPS датчика даёт probe; [load_cell] на датчике в другом файле - наш блок не нужен."""
        self.enabler_elsewhere = self.tare_elsewhere = False
        self.plan = []
        ours = os.path.realpath(self.path)
        active = set()          # имена активных секций вне нашего файла
        wrappers = {}           # temperature_sensor <имя> -> sensor_type
        probe_mcus = set()
        for path, t in self._chain():
            if os.path.realpath(path) == ours:
                continue
            for s in cfgfile.sections(t):
                active.add(s.name)
                if s.name.startswith("temperature_sensor "):
                    wrappers[s.name] = s.opts.get("sensor_type", "")
                elif s.name == "load_cell_probe":
                    m = probe_mcu(s)
                    if not m:
                        ui.warn("у зонда [load_cell_probe] пин без платы (cs_pin/dout_pin):"
                                " не ALPS - показания из него не берём")
                    elif m in self.mcus:
                        probe_mcus.add(m)
                    else:
                        ui.warn("зонд [load_cell_probe] на плате %s - это не ALPS: показания"
                                " из него не берём" % m)
        self.enabler_elsewhere = "load_cell_sensor" in active
        self.tare_elsewhere = "gcode_macro ALPS_TARE" in active
        for mcu, cell in zip(self.mcus, self.cells):
            have = "load_cell %s" % cell in active
            src = "load_cell" if (have or mcu not in probe_mcus) else "probe"
            if have and mcu in probe_mcus:
                ui.warn("на %s и зонд [load_cell_probe], и [load_cell %s] - вместе они не работают"
                        " (пины общие): Klipper с таким конфигом не стартует" % (mcu, cell))
            wrapper = "temperature_sensor %s" % cell
            if wrapper in wrappers and wrappers[wrapper] != "load_cell_sensor":
                ui.warn("[%s] уже есть с другим sensor_type (%s): обёртку не пишу, показаний"
                        " для этого датчика не будет" % (wrapper, wrappers[wrapper]))
            self.plan.append(SensorPlan(mcu=mcu, cell=cell, side=side_of(cell), source=src,
                                        hw=src == "load_cell" and not have,
                                        sensor=wrapper not in active))

    def _order_warn(self) -> str:
        """Имя первой обёртки [temperature_sensor …] с sensor_type load_cell_sensor, которая идёт
        в конфиге РАНЬШЕ секции [load_cell_sensor] (Klipper читает секции по порядку и фабрику ещё
        не зарегистрировал): '' - порядок корректен. Include раскрывается на месте строки."""
        chain = {}
        for p, t in self._chain():
            chain.setdefault(os.path.realpath(p), t)
        if not chain:
            return ""
        order: List[Tuple[str, str]] = []
        seen = set()

        def walk(path: str, text: str) -> None:
            rp = os.path.realpath(path)
            if rp in seen:
                return
            seen.add(rp)
            for kind, payload in _file_items(text):
                if kind == "incl":
                    cand = os.path.realpath(os.path.join(os.path.dirname(rp), str(payload)))
                    if cand in chain:
                        walk(cand, chain[cand])
                else:
                    order.append((payload.name, payload.opts.get("sensor_type", "")))

        walk(self.cfg, self._chain()[0][1])
        enabler = False
        for name, st in order:
            if name == "load_cell_sensor":
                enabler = True
            elif name.startswith("temperature_sensor ") and st == "load_cell_sensor" and not enabler:
                return name
        return ""

    def render(self) -> str:
        """Шаблон под план: блоки датчиков и обёртки в @SENSORS@, макрос обнуления в @TARE@.
        Только %-форматирование: str.format недопустим из-за фигурных скобок Jinja в KS-блоке."""
        try:
            text = self.template.read_text(encoding="utf-8")
        except OSError as e:
            raise VostokError("не удалось прочитать %s: %s" % (self.template, e))
        secs = ""
        for p in self.plan:
            if p.hw:
                secs += HW_TMPL % {"mcu": p.mcu, "cell": p.cell, "clk": clock_of(p.cell)}
            if p.sensor:
                secs += SENSOR_TMPL % {"cell": p.cell, "side": p.side,
                                       "source": "load_cell_probe: True" if p.source == "probe"
                                                 else "load_cell: %s" % p.cell}
        tare = ""
        cells = [p.cell for p in self.plan if p.source == "load_cell"]
        if cells and not self.tare_elsewhere:
            tare = TARE_TMPL % {"cmds": "\n".join("    LOAD_CELL_TARE LOAD_CELL=%s" % c for c in cells)}
        text = text.replace("@ENABLER@\n", "" if self.enabler_elsewhere else ENABLER_TMPL)
        text = text.replace("@SENSORS@\n", secs).replace("@TARE@\n", tare)
        if "@" in text:
            raise VostokError("в %s остался незаменённый плейсхолдер @: установщик сломан?"
                              % self.template)
        return text.rstrip("\n") + "\n"

    # -- установка

    def checks(self) -> None:
        ui.step("Проверки")
        if not os.path.isfile(self.cfg):
            raise VostokError("нет %s (--printer-data)" % self.cfg)
        self.mcus = self._sensors()
        self.cells = [cell_of(m) for m in self.mcus]
        if "alps" not in self.mcus:
            raise VostokError("в printer.cfg нет [mcu alps]: датчики ALPS не подключены")
        if not self.template.is_file():
            raise VostokError("нет %s (установщик сломан?)" % self.template)
        if not self.module_file.is_file():
            raise VostokError("нет %s (установщик сломан?)" % self.module_file)
        extras = os.path.join(self.o.klipper_dir, "klippy", "extras")
        if not os.path.isdir(extras):
            raise VostokError("нет %s: Klipper не установлен? (--klipper-dir)" % extras)
        if not os.path.isfile(os.path.join(extras, "load_cell.py")):
            raise VostokError("в %s нет load_cell.py: нужен форк Klipper с поддержкой ALPS"
                              " (dmbutyugin/generic-cartesian)" % extras)
        self._classify()
        ui.info("датчики: %s" % "; ".join(
            "%s → [temperature_sensor %s] ← %s" % (
                p.side, p.cell,
                "[load_cell_probe]" if p.source == "probe" else
                "[load_cell %s] (%s)" % (p.cell, "уже в конфиге" if not p.hw
                                         else "пишем в %s" % ALPS_DISPLAY_FILE))
            for p in self.plan))
        if self.enabler_elsewhere:
            ui.info("[load_cell_sensor] уже включён в конфиге - в файл не дублирую")
        if self.tare_elsewhere:
            ui.info("макрос ALPS_TARE уже определён в конфиге - в файл не дублирую")
        bad = self._order_warn()
        if bad:
            ui.warn("[%s] идёт в конфиге раньше [load_cell_sensor]: Klipper не найдёт sensor_type"
                    " - перенесите включающую секцию выше (в alps_display.cfg она первая)" % bad)
        ui.ok("проверки пройдены")

    def step_module(self) -> int:
        """Симлинк klippy/extras/load_cell_sensor.py -> файл установщика (модуль Klipper).
        Занят не нами (чужой файл/симлинк) - без --force отказ."""
        ui.step("Модуль Klipper load_cell_sensor")
        link = self.extras_path
        want = os.path.realpath(str(self.module_file))
        if os.path.islink(link):
            if os.path.realpath(link) == want:
                ui.info("симлинк %s уже есть" % link)
                return 0
            if not self.o.force:
                ui.warn("%s ведёт не в установщик (%s): не трогаю, запустите с --force"
                        % (link, os.path.realpath(link)))
                return 1
        elif os.path.exists(link):
            if not self.o.force:
                ui.warn("%s занят не нами (не симлинк): не трогаю, запустите с --force" % link)
                return 1
        if self.o.dry_run:
            ui.info("[dry-run] ln -s %s %s" % (self.module_file, link))
            return 0
        if os.path.lexists(link):
            os.unlink(link)
        os.symlink(want, link)
        ui.ok("симлинк %s -> %s" % (link, self.module_file))
        return 0

    def step_file(self) -> int:
        ui.step("Файл %s" % self.path)
        ours = os.path.isfile(self.path) and _first_line_is_ours(self.path)
        if os.path.isfile(self.path) and not ours and not self.o.force:
            ui.warn("%s уже есть и создан не нами, не перезаписываю (запустите с --force)" % self.path)
            return 1
        if self.o.dry_run:
            ui.info("[dry-run] записать %s (шаблон на %d датчик(а))" % (self.path, len(self.cells)))
            return 0
        new = self.rendered
        cur = _read_file(self.path)
        if ours and cur is not None:
            # машинный блок SAVE_CONFIG нашего файла (если успели вручную перенести) переносим
            _, block = split_save_block(cur)
            if block:
                new = new.rstrip("\n") + "\n" + block + "\n"
        if cur == new:
            ui.info("файл уже актуален")
            return 0
        bak = cfgfile.atomic_write(self.path, new, backup=True)
        if bak is not None:
            ui.info("прежний файл сохранён: %s" % bak)
        ui.ok("записан %s" % self.path)
        return 0

    def step_include(self) -> int:
        ui.step("Подключение в printer.cfg")
        state = cfgfile.module_state(self.cfg, ALPS_DISPLAY_FILE)
        if state == "active":
            ui.info("[include %s] уже подключён" % ALPS_DISPLAY_FILE)
            return 0
        if self.o.dry_run:
            ui.info("[dry-run] [include %s] в %s" % (ALPS_DISPLAY_FILE, self.cfg))
            return 0
        cfgfile.module_add_include(self.cfg, ALPS_DISPLAY_FILE, backup=True)
        ui.ok("подключён [include %s]" % ALPS_DISPLAY_FILE)
        return 0

    def step_ks_menu(self) -> None:
        """Пункт «ALPS» в главном меню KlipperScreen (обнулить датчики): блок в пользовательской
        части KlipperScreen.conf, до машинного блока #~#. Прошлый наш блок (в т.ч. старого вида
        с «Показывать вес») заменяется; enable - Jinja2 самого KlipperScreen."""
        conf = os.path.join(self.o.printer_data, "config", "KlipperScreen.conf")
        raw = _read_file(conf)
        if raw is None:
            ui.info("KlipperScreen.conf нет (%s): пункт меню «ALPS» не добавляю -"
                    " макрос ALPS_TARE доступен и без него" % conf)
            return
        base = raw
        if KS_MENU_START in raw:
            stripped = strip_marker_block(raw, KS_MENU_START, KS_MENU_END)
            if stripped is None:
                ui.warn("в %s есть начало блока alps-menu, но нет конца: правьте файл вручную" % conf)
                return
            base = re.sub(r"\n{3,}", "\n\n", stripped)
        block = "\n" + KS_MENU_BLOCK + "\n"
        new = base.replace(KS_SAVED_MARK, block + "\n" + KS_SAVED_MARK, 1) \
            if KS_SAVED_MARK in base else base.rstrip("\n") + "\n" + block + "\n"
        if new == raw:
            ui.info("пункт «ALPS» в меню KlipperScreen уже актуален")
            return
        if self.o.dry_run:
            ui.info("[dry-run] добавить пункт «ALPS» в меню KlipperScreen (%s)" % conf)
            return
        cfgfile.atomic_write(conf, new, backup=True)
        ui.ok("пункт «ALPS» добавлен в меню KlipperScreen (%s)" % conf)
        self._restart_ks()

    def _restart_ks(self) -> None:
        """Перезапустить KlipperScreen после правки его конфига (меню читается при старте).
        Нет юнита (KlipperScreen «как приложение рабочего стола») - трогать нечего."""
        if not os.path.isfile(KS_SERVICE_FILE):
            return
        if self.runner.systemctl("restart", "KlipperScreen"):
            ui.ok("KlipperScreen перезапущен")
        else:
            ui.warn("KlipperScreen не перезапущен: пункт меню появится при следующем его запуске")

    def step_restart(self) -> int:
        return _step_restart(self.o, self.runner, self.cfg, False, True, self._ask_rollback)

    @staticmethod
    def _ask_rollback() -> bool:
        return ui.ask_yn("Klipper не запустился с alps_display.cfg. Отключить показания"
                         " и перезапустить Klipper?", "y")

    def step_check(self) -> None:
        ui.step("Проверка показаний")
        if self.o.dry_run:
            return
        moon = Moonraker(self.o.moonraker_url)
        query = "&".join(urllib.parse.quote("temperature_sensor " + c) for c in self.cells) + "&heaters"
        st = moon.status("/printer/objects/query?%s" % query)
        if st is None:
            ui.warn("Moonraker не ответил: показания проверить нечем")
            return
        for cell in self.cells:
            obj = st.get("temperature_sensor %s" % cell)
            if obj is None:
                ui.warn("Klipper не видит [temperature_sensor %s]: смотрите klippy.log"
                        " (загрузился ли модуль load_cell_sensor?)" % cell)
            elif obj.get("temperature") is None or obj.get("temperature", 0.0) <= -273:
                ui.warn("ALPS %s: нет данных (во фронтах -273.2) — датчик не откалиброван/не тарирован:"
                        " ALPS_TARE (число из ответа — в printer.cfg) или LOAD_CELL_CALIBRATE LOAD_CELL=%s"
                        % (side_of(cell), cell))
            else:
                t = obj["temperature"]
                ui.ok("ALPS %s: %s g (во фронтах «Alps %s %s°C»)" % (side_of(cell), t, side_of(cell), t))
        avail = (st.get("heaters") or {}).get("available_sensors") or []
        missing = [c for c in self.cells if ("temperature_sensor " + c) not in avail]
        if missing:
            ui.warn("нет в heaters.available_sensors: %s — истории/графика во фронтах не будет;"
                    " проверьте, что Klipper загрузился без ошибок" % ", ".join(missing))

    def install(self) -> int:
        self.checks()
        self.rendered = self.render()
        conflicts = cfgfile.module_conflicts(self.cfg, ALPS_DISPLAY_FILE, self.rendered)
        if conflicts:
            ui.warn("подключение %s даст конфликты пинов:" % ALPS_DISPLAY_FILE)
            for r in conflicts:
                ui.info("  " + r.line())
            if not ui.ask_yn("Всё равно подключить %s (пины придётся поменять вручную)?" % ALPS_DISPLAY_FILE,
                             "n"):
                ui.warn("%s не подключён" % ALPS_DISPLAY_FILE)
                return 1
        rc = self.step_module()
        if rc:
            return rc
        rc = self.step_file()
        if rc:
            return rc
        rc = self.step_include()
        if rc:
            return rc
        self.step_ks_menu()
        rc = self.step_restart()
        if rc:
            return rc
        self.step_check()
        ui.step("Готово")
        ui.info("Показания - в секции датчиков фронтов: карточка датчиков Fluidd и панель температуры"
                " KlipperScreen («Alps T0 25.3°C» = 25.3 г: подпись «°C» зашита во фронтах)")
        ui.info("Пока нет калибровки/тары, во фронтах -273.2: ALPS_TARE обнуляет до перезапуска"
                " (число из ответа - в printer.cfg), LOAD_CELL_CALIBRATE LOAD_CELL=%s сохранит сам"
                % self.cells[0])
        ui.info("min_temp/max_temp этим сенсорам не задавайте (игнорируются). Удалить: %s --uninstall"
                % self.prog)
        return 0

    # -- удаление

    def _strip_ks_menu(self) -> bool:
        """Убрать пункт «ALPS» из меню KlipperScreen (наш marker-блок); чужие секции не трогаются.
        True - блок был и убран (нужен перезапуск KlipperScreen)."""
        conf = os.path.join(self.o.printer_data, "config", "KlipperScreen.conf")
        text = _read_file(conf)
        if text is None or KS_MENU_START not in text:
            return False
        new = strip_marker_block(text, KS_MENU_START, KS_MENU_END)
        if new is None:
            ui.warn("в %s есть начало блока alps-menu, но нет конца: правьте файл вручную" % conf)
            return False
        if self.o.dry_run:
            ui.info("[dry-run] убрать пункт «ALPS» из меню KlipperScreen (%s)" % conf)
            return True
        new = re.sub(r"\n{3,}", "\n\n", new)
        cfgfile.atomic_write(conf, new, backup=True)
        ui.ok("пункт «ALPS» убран из меню KlipperScreen (%s)" % conf)
        return True

    def _our_autosave_names(self) -> List[str]:
        """Секции нашего файла (пока он существует), которые SAVE_CONFIG мог сохранить в
        printer.cfg: [load_cell …] и [temperature_sensor …]. Файл чужой или его нет - пусто
        (чужие записи SAVE_CONFIG не трогаем)."""
        if not os.path.isfile(self.path) or not _first_line_is_ours(self.path):
            return []
        text = _read_file(self.path) or ""
        return [s.name for s in cfgfile.sections(text)
                if s.name.split(" ", 1)[0] in ("load_cell", "temperature_sensor")]

    def _strip_autosave(self, names: List[str]) -> None:
        """Убрать из SAVE_CONFIG printer.cfg записи секций нашего файла: LOAD_CELL_CALIBRATE
        сохраняет в printer.cfg (не в наш файл), а запись без секции в конфиге («Option
        'sensor_type' must be specified») не даст Klipper стартовать после удаления."""
        if not names:
            return
        if self.o.dry_run:
            pend = autosave_headers(self.cfg, names)
            if pend:
                ui.info("[dry-run] убрать из SAVE_CONFIG %s: %s"
                        % (self.cfg, ", ".join("[%s]" % n for n in pend)))
            return
        removed = cfgfile.remove_autosave_sections(self.cfg, names)
        if removed:
            ui.ok("из SAVE_CONFIG printer.cfg убраны: %s" % ", ".join("[%s]" % n for n in removed))

    def _warn_orphan_autosave(self) -> None:
        """Наш файл не читается (удалён/чужой): записи [load_cell …] в SAVE_CONFIG без секции в
        конфиге не дадут Klipper стартовать - предупреждение с ручным рецептом."""
        if not self.cells:
            self.mcus = self._sensors()
            self.cells = [cell_of(m) for m in self.mcus]
        live = set(load_cell_sections(self.cfg))
        orphan = [c for c in self.cells
                  if ("load_cell %s" % c) not in live
                  and autosave_headers(self.cfg, ["load_cell %s" % c])]
        if orphan:
            ui.warn("в SAVE_CONFIG %s остались записи без секций в конфиге: %s - Klipper может не"
                    " стартовать («Option 'sensor_type' must be specified»): уберите эти строки из"
                    " блока SAVE_CONFIG или верните секции [load_cell …]" % (self.cfg, orphan))

    def _strip_module(self) -> None:
        """Убрать симлинк модуля (только наш - ведущий в файл установщика)."""
        p = Path(self.extras_path)
        if not p.is_symlink():
            if p.exists():
                ui.warn("%s — не симлинк, не удаляю (удалите сами)" % p)
            else:
                ui.info("симлинк %s отсутствует" % p)
            return
        target = os.path.realpath(str(p))
        want = os.path.realpath(str(self.module_file))
        if target != want:
            ui.warn("симлинк %s ведёт в %s, а не в %s: не трогаю (удалите сами, если это чужая копия)"
                    % (p, target, want))
            return
        if self.o.dry_run:
            ui.info("[dry-run] rm %s" % p)
            return
        os.unlink(str(p))
        ui.ok("удалён %s" % p)

    def uninstall(self) -> int:
        o = self.o
        ui.step("Удаление показаний ALPS")
        state = cfgfile.module_state(self.cfg, ALPS_DISPLAY_FILE)
        if state == "active":
            if o.dry_run:
                ui.info("[dry-run] закомментировать [include %s] в %s" % (ALPS_DISPLAY_FILE, self.cfg))
            else:
                cfgfile.module_remove_include(self.cfg, ALPS_DISPLAY_FILE)
                ui.ok("[include %s] закомментирован" % ALPS_DISPLAY_FILE)
        elif state == "commented":
            ui.info("[include %s] уже закомментирован" % ALPS_DISPLAY_FILE)
        else:
            ui.info("[include %s] не подключён" % ALPS_DISPLAY_FILE)
        names = self._our_autosave_names()      # до удаления файла
        if names:
            self._strip_autosave(names)
        elif state != "active":
            self._warn_orphan_autosave()
        p = Path(self.path)
        if p.is_file():
            if _first_line_is_ours(str(p)):
                if o.dry_run:
                    ui.info("[dry-run] rm %s" % p)
                else:
                    os.unlink(str(p))
                    ui.ok("удалён %s" % p)
            else:
                ui.warn("%s создан не нами, не удаляю" % p)
        ks_touched = self._strip_ks_menu()
        if ks_touched and not o.dry_run:
            self._restart_ks()
        self._strip_module()
        if state == "active" and not o.dry_run:
            ui.step("Перезапуск Klipper")
            rc = _restart_klipper(self.runner, o.moonraker_url)
            if rc == 2:
                ui.warn("идёт печать — перезапустите Klipper после печати: sudo systemctl restart klipper")
            elif rc == 1:
                ui.warn("Klipper не запустился после удаления: смотрите klippy.log")
            else:
                ui.ok("Klipper перезапущен")
        return 0

    def run(self) -> int:
        _check_not_root()
        return self.uninstall() if self.o.uninstall else self.install()


def _first_line_is_ours(path: str) -> bool:
    """Маркер ALPS_DISPLAY_MARK в первой строке файла (наш ли это alps_display.cfg)."""
    return _first_line_has(Path(path), ALPS_DISPLAY_MARK)


def main_alps_display(argv: List[str]) -> int:
    """Точка входа install_alps_display.sh."""
    res, rc = _parse(argv, {"--printer-data": "printer_data", "--moonraker-url": "moonraker_url",
                            "--klipper-dir": "klipper_dir"},
                     {"--force": "force", "--uninstall": "uninstall", "--dry-run": "dry_run"},
                     USAGE_ALPS_DISPLAY, INSTALL_DIR)
    if rc is not None:
        return rc
    o = AlpsDisplayOptions(
        printer_data=str(res["printer_data"]) if "printer_data" in res
        else _env("PRINTER_DATA", _home() + "/printer_data"),
        klipper_dir=str(res["klipper_dir"]) if "klipper_dir" in res
        else _env("KLIPPER_DIR", _home() + "/klipper"),
        moonraker_url=str(res["moonraker_url"]) if "moonraker_url" in res
        else _env("MOONRAKER_URL", "http://localhost:7125"),
        force=bool(res.get("force")), uninstall=bool(res.get("uninstall")),
        dry_run=bool(res.get("dry_run")), yes=bool(res.get("yes")))
    ui.set_options(yes=o.yes, dry_run=o.dry_run)
    return AlpsDisplay(o).run()
