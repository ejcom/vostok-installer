"""AutoPA (сторонняя калибровка Pressure Advance по тензодатчику) и показания датчиков ALPS.

Новые команды cli: ``autopa`` (install_autopa.sh) и ``alps-display`` (install_alps_display.sh).
AutoPA не вендорится: репозиторий https://github.com/G0BL1N/autopa (AGPL-3.0, experimental)
клонируется, его install.sh запускается с отключённым stdin (сам задаёт вопросы при tty) и с env
KLIPPER/KLIPPER_ENV/CONFIG_DIR; секцию [autopa] и рестарты добавляем сами. Показания ALPS - файл
alps_display.cfg (шаблон templates/alps_display.cfg, плейсхолдеры @T1_*@ подставляются только
str.replace: в макросах фигурные скобки Jinja) + [include] в printer.cfg. Запросы к Moonraker -
через update.Moonraker; правки конфигов - cfgfile (атомарно, .bak-<дата>).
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
# (до машинного блока #~#). enable - Jinja2 самого KlipperScreen: пункт прячется, когда показаний нет.
KS_MENU_BLOCK = KS_MENU_START + """
[menu __main alps]
name: ALPS
icon: filament
enable: {{ 'load_cell alps_t0' in printer.config_sections }}

[menu __main alps show]
name: Показывать вес
method: printer.gcode.script
params: {"script":"ALPS_WATCH_START"}

[menu __main alps hide]
name: Скрыть вес
method: printer.gcode.script
params: {"script":"ALPS_WATCH_STOP"}

[menu __main alps tare]
name: Обнулить датчики
confirm: Обнулить (тарировать) оба датчика ALPS?
method: printer.gcode.script
params: {"script":"ALPS_TARE"}
""" + KS_MENU_END
AUTOPA_COMMENT = "# AutoPA — автоматическая калибровка Pressure Advance по тензодатчику" \
                 " (https://github.com/G0BL1N/autopa)"
# блок второго датчика в alps_display.cfg (плейсхолдеры @T1_SECTIONS@ подставляются кодом;
# ведущий \n - пустая строка перед блоком, замена съедает перевод строки плейсхолдера)
T1_SECTIONS_TMPL = """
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
counts_per_gram: 138 # из блока [load_cell_probe] (electronics_*.cfg); если там другое значение — возьмите своё
#reference_tare_counts: <число из ответа LOAD_CELL_TARE>  # или LOAD_CELL_CALIBRATE LOAD_CELL=%(cell)s — сохранит сам
"""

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

Показания датчиков ALPS (вес в граммах) в строке статуса Fluidd и KlipperScreen:
файл alps_display.cfg (шаблон установщика, [load_cell alps_t0/alps_t1] и макросы
ALPS_TARE/ALPS_READ/ALPS_WATCH_*) записывается в config и подключается в printer.cfg.
Датчики определяются по printer.cfg: [mcu alps], [mcu alps_t1] (serial ...stm32f072xb...).
Несовместимо с зондом [load_cell_probe] на тех же датчиках (проверяется перед записью).

  --printer-data DIR  каталог printer_data (по умолчанию ~/printer_data)
  --moonraker-url URL адрес Moonraker (по умолчанию http://localhost:7125)
  --force             перезаписать чужой alps_display.cfg
  --uninstall         закомментировать [include alps_display.cfg] и удалить наш файл
  --dry-run           ничего не менять, только показать план
  -y, --yes           не задавать вопросов
  -V, --version       показать версию установщика
  -h, --help          эта справка

Переменные окружения: PRINTER_DATA, MOONRAKER_URL.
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
class AlpsDisplayOptions:
    printer_data: str = ""
    moonraker_url: str = ""
    force: bool = False
    uninstall: bool = False
    dry_run: bool = False
    yes: bool = False


class AlpsDisplay:
    """install_alps_display.sh: alps_display.cfg ([load_cell …] + макросы ALPS_*) в config и printer.cfg."""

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
        self.mcus: List[str] = []      # имена секций [mcu …] с serial …stm32f072xb…, в порядке файла
        self.cells: List[str] = []     # имена датчиков ([load_cell …])
        self.rendered = ""

    # -- датчики и «что уже есть»

    def _sensors(self) -> List[str]:
        """Платы ALPS: секции [mcu …] с serial …stm32f072xb… (printer.cfg с include), в порядке файла."""
        return [name[4:].strip() for name, key, val in cfgfile.list_mcus(self.cfg)
                if name.startswith("mcu ") and "stm32f072xb" in val.lower()]

    def _cell_file_sections(self) -> List[Tuple[str, str]]:
        """[(базовое имя файла, имя секции)] активных [load_cell …]/[load_cell_probe …] по цепочке include."""
        text = _read_file(self.cfg)
        if text is None:
            return []
        res = []
        for path, t in cfgfile.include_chain(text, self.cfg):
            for s in cfgfile.sections(t):
                if s.name.split(" ", 1)[0] in ("load_cell", "load_cell_probe"):
                    res.append((os.path.basename(path), s.name))
        return res

    def _manual(self) -> Optional[Tuple[str, str]]:
        """(файл, имя) активной [load_cell …] на датчике ALPS вне нашего файла, если [include] ещё
        не подключён - показания уже настроены вручную, наш файл не нужен."""
        if cfgfile.module_state(self.cfg, ALPS_DISPLAY_FILE) != "none":
            return None
        for f, s in self._cell_file_sections():
            if s in ("load_cell %s" % c for c in self.cells):
                return f, s
        return None

    def render(self) -> str:
        """Шаблон под число датчиков. Только str.replace: в макросах фигурные скобки Jinja,
        str.format недопустим. Один датчик - плейсхолдеры @T1_*@ убираются (упоминаний T1 не остаётся)."""
        try:
            text = self.template.read_text(encoding="utf-8")
        except OSError as e:
            raise VostokError("не удалось прочитать %s: %s" % (self.template, e))
        if len(self.cells) < 2:
            for ph in ("@T1_SECTIONS@\n", "@T1_TARE@", "@T1_READ@", "@T1_STATUS@"):
                text = text.replace(ph, "")
            return text
        mcu, cell = self.mcus[1], self.cells[1]
        text = text.replace("@T1_SECTIONS@\n", T1_SECTIONS_TMPL % {"mcu": mcu, "cell": cell,
                                                                   "clk": clock_of(cell)})
        text = text.replace("@T1_TARE@", "\n    LOAD_CELL_TARE LOAD_CELL=%s" % cell)
        text = text.replace("@T1_READ@", "\n    LOAD_CELL_READ LOAD_CELL=%s" % cell)
        text = text.replace("@T1_STATUS@", " | %s: { printer['load_cell %s'].force_g |default('—') } g"
                            % (side_of(cell), cell))
        return text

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
        probe = [(f, s) for f, s in self._cell_file_sections() if s.split(" ", 1)[0] == "load_cell_probe"]
        if probe:
            raise VostokError("зонд ALPS уже включён ([%s] в %s): показания ([load_cell]) на том же датчике"
                              " не работают — закомментируйте блок зонда или откажитесь от показаний"
                              % (probe[0][1], probe[0][0]))
        ui.info("датчики: %s" % ", ".join("mcu %s → [load_cell %s] (%s)" % (m, c, side_of(c))
                                          for m, c in zip(self.mcus, self.cells)))
        ui.ok("проверки пройдены")

    def step_file(self) -> int:
        ui.step("Файл %s" % self.path)
        ours = os.path.isfile(self.path) and _first_line_is_ours(self.path)
        if os.path.isfile(self.path) and not ours and not self.o.force:
            ui.warn("%s уже есть и создан не нами, не перезаписываю (запустите с --force)" % self.path)
            return 1
        if self.o.dry_run:
            ui.info("[dry-run] записать %s (шаблон на %d датчик(а))" % (self.path, len(self.cells)))
            return 0
        bak = cfgfile.atomic_write(self.path, self.rendered, backup=True)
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
        """Пункт «ALPS» в главном меню KlipperScreen (показать/скрыть вес, обнулить датчики): блок
        в пользовательской части KlipperScreen.conf, до машинного блока #~#. enable - Jinja2 самого
        KlipperScreen: пункт прячет себя, когда показания в конфиге не настроены."""
        conf = os.path.join(self.o.printer_data, "config", "KlipperScreen.conf")
        try:
            with open(conf, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            ui.info("KlipperScreen.conf нет (%s): пункт меню «ALPS» не добавляю -"
                    " макросы ALPS_* доступны и без него" % conf)
            return
        if KS_MENU_START in text:
            ui.info("пункт «ALPS» в меню KlipperScreen уже есть")
            return
        if self.o.dry_run:
            ui.info("[dry-run] добавить пункт «ALPS» в меню KlipperScreen (%s)" % conf)
            return
        block = "\n" + KS_MENU_BLOCK + "\n"
        new = text.replace(KS_SAVED_MARK, block + "\n" + KS_SAVED_MARK, 1) \
            if KS_SAVED_MARK in text else text.rstrip("\n") + "\n" + block + "\n"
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
        query = "&".join(urllib.parse.quote("load_cell " + c) for c in self.cells)
        st = moon.status("/printer/objects/query?%s" % query)
        if st is None:
            ui.warn("Moonraker не ответил: показания проверить нечем")
            return
        for cell in self.cells:
            obj = st.get("load_cell %s" % cell)
            if obj is None:
                ui.warn("Klipper не видит [load_cell %s]: смотрите klippy.log" % cell)
            elif obj.get("force_g") is not None:
                ui.ok("ALPS %s: %s g" % (side_of(cell), obj["force_g"]))
            elif obj.get("is_calibrated") is False:
                ui.warn("показания пусты, пока нет reference_tare_counts: ALPS_TARE обнуляет до перезапуска"
                        " (число из ответа LOAD_CELL_TARE впишите в reference_tare_counts в %s) или"
                        " LOAD_CELL_CALIBRATE LOAD_CELL=%s — сохранит сам" % (ALPS_DISPLAY_FILE, cell))
            else:
                ui.warn("показаний пока нет ([load_cell %s] откалиброван, но не тарирован):"
                        " выполните ALPS_TARE" % cell)

    def install(self) -> int:
        self.checks()
        manual = self._manual()
        if manual is not None:
            ui.info("Показания ALPS уже настроены вручную ([%s] в %s): ничего не меняю"
                    % (manual[1], manual[0]))
            ui.info("Перенести их в alps_display.cfg: уберите блок из printer.cfg и запустите %s ещё раз"
                    % self.prog)
            return 0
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
        ui.info("Включите вывод: ALPS_WATCH_START (стоп: ALPS_WATCH_STOP), разовое чтение: ALPS_READ,"
                " обнуление: ALPS_TARE")
        ui.info("Удалить: %s --uninstall" % self.prog)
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
    res, rc = _parse(argv, {"--printer-data": "printer_data", "--moonraker-url": "moonraker_url"},
                     {"--force": "force", "--uninstall": "uninstall", "--dry-run": "dry_run"},
                     USAGE_ALPS_DISPLAY, INSTALL_DIR)
    if rc is not None:
        return rc
    o = AlpsDisplayOptions(
        printer_data=str(res["printer_data"]) if "printer_data" in res
        else _env("PRINTER_DATA", _home() + "/printer_data"),
        moonraker_url=str(res["moonraker_url"]) if "moonraker_url" in res
        else _env("MOONRAKER_URL", "http://localhost:7125"),
        force=bool(res.get("force")), uninstall=bool(res.get("uninstall")),
        dry_run=bool(res.get("dry_run")), yes=bool(res.get("yes")))
    ui.set_options(yes=o.yes, dry_run=o.dry_run)
    return AlpsDisplay(o).run()
