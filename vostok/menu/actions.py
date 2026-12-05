"""Связка меню с существующими командами: окружение (Facts), запуск этапа, сборка argv, статусы.

Этап = вызов готовой точки входа (install.main / update.main / ...) на обычном экране: вывод идёт
на терминал и в буфер для окна-итога, вопросы потоков показываются окнами (prompts.routed) с
контекстом этапа - заголовок и последние строки вывода, чтобы вопрос не оставался «вслепую».
Никакого sudo/Runner вне run_stage: пароль sudo и интерактивный KIAUH всегда видят настоящий
терминал. Статусы меню - только чтение файлов и readonly-команды.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterator, List, Optional, Tuple

from .. import VostokError, alps_calibrate, alps_extras, cfgfile, integrations, install, ui, update
from .. import configurator as cf
from ..system import Runner
from . import i18n, prompts
from .menu import MenuApp
from .term import TerminalState, Tee, strip_ansi
from .whiptail import Backend


BUTTON_UNIT = "/etc/systemd/system/mcu-update.service"
FULL_TAIL = 40      # строк вывода этапа сверху прокручиваемого окна перед критичным вопросом


@dataclass
class Facts:
    """Пути и адреса из окружения (те же переменные, что читают команды установщика).

    env хранится: свойства читают переменные (FLUIDD_DIR, KS_DIR, HOME) из того же окружения,
    что было передано при создании (в тестах - песочница, не os.environ).
    """
    cfg: update.Config
    env: Dict[str, str]

    @classmethod
    def from_environ(cls, environ: Optional[Dict[str, str]] = None) -> "Facts":
        env = dict(os.environ) if environ is None else dict(environ)
        return cls(cfg=update.Config.from_env(env if environ is not None else None), env=env)

    # --- короткие имена
    @property
    def install_dir(self) -> str:
        return self.cfg.install_dir

    @property
    def home(self) -> str:
        return self.env.get("HOME") or os.path.expanduser("~")

    @property
    def klipper_dir(self) -> str:
        return self.cfg.klipper_dir

    @property
    def printer_data(self) -> str:
        return self.cfg.printer_data

    @property
    def printer_cfg(self) -> str:
        return os.path.join(self.cfg.printer_data, "config", "printer.cfg")

    @property
    def devices_file(self) -> str:
        return self.cfg.devices_file

    @property
    def fluidd_config(self) -> str:
        return os.path.join(self.env.get("FLUIDD_DIR") or self.home + "/fluidd", "config.json")

    @property
    def ks_theme_dir(self) -> str:
        return os.path.join(self.env.get("KS_DIR") or self.home + "/KlipperScreen", "styles", "vostok")

    @property
    def can_iface(self) -> str:
        return self.cfg.can_iface

    @property
    def moonraker_url(self) -> str:
        return self.cfg.moonraker_url

    def log_of(self, name: str) -> str:
        return os.path.join(self.cfg.printer_data, "logs", name)

    def wrapper(self, name: str) -> str:
        """Путь к обёртке в каталоге установки (для VOSTOK_PROG)."""
        return os.path.join(self.install_dir, name)


@dataclass
class StageResult:
    """Итог этапа: код возврата, хвост вывода, время, прерван ли по Ctrl-C."""
    rc: int
    text: str
    seconds: float
    interrupted: bool = False


def run_stage(app: MenuApp, backend: Backend, term: TerminalState, title: str, fn: Callable[[], int],
              *, capture: bool = False, dry_run: bool = False, log_file: str = "") -> StageResult:
    """Выполнить fn() как этап: обычный экран, вывод - на экран и в буфер, вопросы - окнами.

    Вопросы потоков идут с контекстом этапа (prompts.StageContext): заголовок этапа в окне,
    последние строки вывода под вопросом, перед критичными вопросами - прокручиваемое окно
    всего вывода (окна рисуются в альтернативном экране и скрывают сам вывод).
    capture=True: вывод не на экран, а сразу в прокручиваемое окно (режимы «только чтение»).
    Восстанавливает stdio, ui.* и termios даже при исключении; после - окно с итогом.
    """
    buf = io.StringIO()
    real_out, real_err = sys.stdout, sys.stderr
    saved = (ui.opts.yes, ui.opts.dry_run, ui.opts.log_file)
    t0 = time.monotonic()
    rc, interrupted = 1, False
    ui.set_options(False, dry_run, log_file or None)
    term.suspend()
    if not capture:
        real_out.write(i18n.tr("stage.header", title=i18n.tr(title)) + "\n")
        real_out.flush()

    # контекст окон-вопросов: окна рисуются в альтернативном экране и скрывают вывод этапа,
    # поэтому вопросы получают заголовок этапа и последние строки вывода (см. prompts.StageContext)
    def stage_lines() -> List[str]:
        return [ln for ln in strip_ansi(buf.getvalue()).split("\n") if ln.strip()]

    def stage_full() -> str:
        return app.tail_first(strip_ansi(buf.getvalue()).strip("\n"), FULL_TAIL)

    stage_ctx = prompts.StageContext(title=i18n.tr(title), lines=stage_lines, full=stage_full,
                                     size=app.term_size, show_full=app.show_scrollable)
    try:
        with contextlib.redirect_stdout(Tee(real_out, buf) if not capture else buf), \
                contextlib.redirect_stderr(Tee(real_err, buf) if not capture else buf), \
                ui_lang_env(), prompts.routed(backend, prompts.translate_en, ctx=stage_ctx):
            try:
                rc = fn() or 0
            except VostokError as e:
                rc = 1
                ui.error(str(e))          # update/configurator/integrations отдают ошибку наверх
            except KeyboardInterrupt:
                rc, interrupted = 130, True
            except Exception as e:        # ошибка в потоке не должна ронять меню
                import traceback
                rc = 1
                ui.error("%s: %s" % (type(e).__name__, e))
                ui.log(traceback.format_exc().rstrip("\n"))
    finally:
        ui.set_options(*saved)
        term.restore_termios()
        term.resume()
    text = strip_ansi(buf.getvalue()).strip("\n")
    seconds = time.monotonic() - t0
    if capture:
        app.show_text(i18n.tr(title), text or i18n.tr("stage.no_output"))
        return StageResult(rc, text, seconds, interrupted)
    if interrupted:
        result_title = i18n.tr("stage.aborted")
    elif rc == 0:
        result_title = i18n.tr("stage.done")
    else:
        result_title = i18n.tr("stage.rc", rc=rc)
    # хвост сверху: «отменено»/подсказки «Klipper остановлен» в конце длинного вывода
    # иначе остаются под прокруткой
    app.show_text(result_title, app.tail_first(text) or i18n.tr("stage.no_output"))
    if log_file and os.path.isfile(log_file) and app.confirm(i18n.tr("stage.open_log"), default_yes=False):
        app.view_file(i18n.tr("menu.info.logs"), log_file)
    return StageResult(rc, text, seconds, interrupted)


@contextmanager
def ui_lang_env() -> Iterator[None]:
    """VOSTOK_UI_LANG = язык меню на время этапа.

    Команды установщика и обёртки тем читают язык из окружения (сами они по-русски): тема KlipperScreen
    пишет в language язык меню, каким бы способом он ни был выбран - флажок, переменная, сохранённый
    или экран выбора. Восстанавливает прежнее значение переменной, даже если этап упал."""
    saved = os.environ.get("VOSTOK_UI_LANG")
    os.environ["VOSTOK_UI_LANG"] = i18n.lang()
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop("VOSTOK_UI_LANG", None)
        else:
            os.environ["VOSTOK_UI_LANG"] = saved


@contextmanager
def vostok_prog(facts: Facts, wrapper: str) -> Iterator[None]:
    """VOSTOK_PROG на время этапа integrations (подсказки «Удалить: ... --uninstall»)."""
    saved = os.environ.get("VOSTOK_PROG")
    os.environ["VOSTOK_PROG"] = facts.wrapper(wrapper)
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop("VOSTOK_PROG", None)
        else:
            os.environ["VOSTOK_PROG"] = saved


# ------------------------------------------------------------------ сборка argv (чистые данные)

@dataclass
class InstallArgs:
    """Параметры мастера установки -> argv install.main (без -y: он меняет поведение при сбоях)."""
    main: str = ""
    heads: str = ""
    alps: str = ""
    heads_flash: str = ""       # dfu|can
    main_flash: str = ""        # dfu|katapult
    alps_flash: str = ""        # dfu|katapult
    config_source: str = ""     # standard|user|generate|skip
    dry_run: bool = False
    reflash: bool = False
    upgrade: bool = False
    skip_boards: List[str] = field(default_factory=list)   # alps|alps0|alps1|main|heads
    # ks = установка KlipperScreen (отдельный этап: ставится и при снятом этапе ПО);
    # autopa/alps_display по умолчанию ключей не имеют - «ключ present»: решение (в т.ч. вопрос)
    # принимает сам поток install, мастер передаёт флаг только при ALPS, выбранных числом
    stages: Dict[str, bool] = field(default_factory=lambda: {"software": True, "ks": True, "flash": True,
                                                             "config": True, "button": True, "theme": True})

    def argv(self) -> List[str]:
        out: List[str] = []
        if self.main:
            out += ["--main", self.main]
        if self.heads:
            out += ["--heads", self.heads]
        if self.alps:
            out += ["--alps", self.alps]
        if self.alps_flash:
            out += ["--alps-flash", self.alps_flash]
        if self.heads_flash:
            out += ["--heads-flash", self.heads_flash]
        if self.main_flash:
            out += ["--main-flash", self.main_flash]
        if self.config_source:
            out += ["--config-source", self.config_source]
        if not self.stages.get("software", True):
            out.append("--skip-software")
        if not self.stages.get("ks", True):
            out.append("--skip-klipperscreen")
        if not self.stages.get("flash", True):
            out.append("--skip-flash")
        if not self.stages.get("config", True):
            out.append("--skip-config")
        if not self.stages.get("button", True):
            out.append("--skip-button")
        if not self.stages.get("theme", True):
            out.append("--skip-theme")
        # компоненты ALPS: правило «ключ present» - ключа нет (мастер с ALPS=0) - ни флага,
        # вопрос решит сам поток install; включён - позитивный флаг, выключен - --no-*
        if self.stages.get("autopa"):
            out.append("--autopa")
        elif "autopa" in self.stages:
            out.append("--no-autopa")
        if self.stages.get("alps_display"):
            out.append("--alps-display")
        elif "alps_display" in self.stages:
            out.append("--no-alps-display")
        for board in self.skip_boards:
            out += ["--skip-board", board]
        if self.reflash:
            out.append("--reflash")
        if self.upgrade:
            out.append("--upgrade")
        if self.dry_run:
            out.append("--dry-run")
        return out


def flash_only_args(which: str, base: InstallArgs) -> InstallArgs:
    """«Прошить плату заново»: только прошивка, остальное пропущено (существующие флаги install).

    Способ прошивки голов по умолчанию (dfu) подставляется, только если плата голов выбрана по
    имени: при «ask» поток спросит сам, при «none» прошивать нечего и флаг не нужен.
    """
    skips = {"main": ["alps", "heads"], "heads": ["alps", "main"], "alps": ["heads", "main"],
             "all": ["alps", "heads", "main"]}[which]
    real_heads = bool(base.heads) and base.heads != "none"
    return InstallArgs(main=base.main, heads=base.heads, alps=base.alps,
                       alps_flash=base.alps_flash,
                       heads_flash=base.heads_flash or ("dfu" if which in ("heads", "all") and real_heads else ""),
                       main_flash=base.main_flash,
                       dry_run=base.dry_run, reflash=True, skip_boards=skips,
                       stages={"software": False, "ks": False, "flash": True, "config": False, "button": False,
                               "theme": False, "autopa": False, "alps_display": False})


@dataclass
class UpdateArgs:
    force_flash: bool = False
    git_update: bool = False
    ignore_moonraker: bool = False

    def argv(self) -> List[str]:
        out: List[str] = []
        if self.force_flash:
            out.append("--force-flash")
        if self.git_update:
            out.append("--git-update")
        if self.ignore_moonraker:
            out.append("--ignore-moonraker")
        return out


@dataclass
class ConfigureArgs:
    main: str = ""
    heads: str = ""
    alps: str = ""
    config_source: str = ""
    dry_run: bool = False

    def argv(self) -> List[str]:
        out: List[str] = []
        if self.main:
            out += ["--main", self.main]
        if self.heads:
            out += ["--heads", self.heads]
        if self.alps:
            out += ["--alps", self.alps]
        if self.config_source:
            out += ["--config-source", self.config_source]
        if self.dry_run:
            out.append("--dry-run")
        return out


@dataclass
class ThemeArgs:
    kind: str = "fluidd"          # fluidd|ks
    uninstall: bool = False

    def argv(self) -> List[str]:
        return ["--uninstall"] if self.uninstall else []


@dataclass
class ButtonArgs:
    uninstall: bool = False
    with_macro: bool = False

    def argv(self) -> List[str]:
        out: List[str] = []
        if self.with_macro:
            out.append("--with-macro")
        if self.uninstall:
            out.append("--uninstall")
        return out


@dataclass
class ExtraArgs:
    """Параметры AutoPA и показаний ALPS -> argv alps_extras.main_* (единственная опция - удаление)."""
    uninstall: bool = False

    def argv(self) -> List[str]:
        return ["--uninstall"] if self.uninstall else []


# точки входа - через словарь, чтобы тесты подменяли (mock.patch.dict или patch.object)
def _install(argv: List[str]) -> int:
    return install.main(argv)


def _update(argv: List[str]) -> int:
    return update.main(argv)


def _configure(argv: List[str]) -> int:
    return cf.main(argv)


def _button(argv: List[str]) -> int:
    return integrations.main_button(argv)


def _theme(argv: List[str]) -> int:
    return integrations.main_theme(argv)


def _ks_theme(argv: List[str]) -> int:
    return integrations.main_ks_theme(argv)


def _autopa(argv: List[str]) -> int:
    return alps_extras.main_autopa(argv)


def _alps_display(argv: List[str]) -> int:
    return alps_extras.main_alps_display(argv)


def _alps_calibrate(argv: List[str]) -> int:
    return alps_calibrate.main_alps_calibrate(argv)


CALLS: Dict[str, Callable[[List[str]], int]] = {
    "install": _install, "update": _update, "configure": _configure,
    "button": _button, "theme": _theme, "ks-theme": _ks_theme,
    "autopa": _autopa, "alps-display": _alps_display, "alps-calibrate": _alps_calibrate,
}


# ------------------------------------------------------------------ статусы (только чтение)

def status_install(f: Facts) -> str:
    """установлен / частично / нет - по файлам ~/klipper, ~/fluidd, printer.cfg, devices.tsv."""
    checks = (
        os.path.isdir(os.path.join(f.klipper_dir, ".git")),
        os.path.isfile(f.fluidd_config),
        os.path.isfile(f.printer_cfg),
        os.path.isfile(f.devices_file) and os.path.getsize(f.devices_file) > 0,
    )
    n = sum(1 for c in checks if c)
    if n == len(checks):
        return i18n.tr("st.installed")
    return i18n.tr("st.none") if n == 0 else i18n.tr("st.partial")


def status_config(f: Facts) -> str:
    return i18n.tr("st.cfg_yes") if os.path.isfile(f.printer_cfg) else i18n.tr("st.cfg_no")


def status_devices(f: Facts) -> str:
    try:
        with open(f.devices_file, encoding="utf-8") as fh:
            lines = [ln for ln in fh.read().split("\n") if ln.strip()]
    except OSError:
        return i18n.tr("st.nofile")
    return i18n.tr("st.entries", n=len(lines)) if lines else i18n.tr("st.nofile")


def status_fluidd_theme(f: Facts) -> str:
    css = os.path.join(f.printer_data, "config", ".fluidd-theme", "custom.css")
    return i18n.tr("st.theme_yes") if os.path.isfile(css) else i18n.tr("st.theme_no")


def status_ks_theme(f: Facts) -> str:
    return i18n.tr("st.theme_yes") if os.path.isdir(f.ks_theme_dir) else i18n.tr("st.theme_no")


def status_button(f: Facts) -> str:
    return i18n.tr("st.theme_yes") if os.path.isfile(BUTTON_UNIT) else i18n.tr("st.theme_no")


def alps_present(f: Facts) -> bool:
    """ALPS прописаны в printer.cfg: есть секция [mcu alps…] (работает при любом cfg_state;
    нет файла, битый файл, любая ошибка чтения - False, пункты меню просто не показываются)."""
    try:
        return any(name.startswith("mcu alps") for name, _, _ in cfgfile.list_mcus(f.printer_cfg))
    except Exception:
        return False


def status_autopa(f: Facts) -> str:
    """установлен / частично / нет: симлинк extra (klippy/extras/autopa) + активная секция [autopa]."""
    link = os.path.join(f.klipper_dir, "klippy", "extras", "autopa")
    has_link = os.path.islink(link) or os.path.isdir(link)
    has_section = cfgfile.section_state(f.printer_cfg, "autopa") == "active"
    if has_link and has_section:
        return i18n.tr("st.installed")
    return i18n.tr("st.partial") if (has_link or has_section) else i18n.tr("st.none")


def status_alps_display(f: Facts) -> str:
    """включены / выключены: активный [include alps_display.cfg] или обёртки [temperature_sensor …]
    с sensor_type: load_cell_sensor (показания, настроенные вручную)."""
    if cfgfile.module_state(f.printer_cfg, alps_extras.ALPS_DISPLAY_FILE) == "active" \
            or alps_extras.sensor_sections(f.printer_cfg):
        return i18n.tr("st.enabled")
    return i18n.tr("st.disabled")


def status_alps_calibration(f: Facts) -> str:
    """откалибровано: n из m / не откалиброваны; Moonraker недоступен - «неизвестно».

    Датчики - из printer.cfg (с include); запрос статусов один, таймаут короткий:
    статус рисуется при каждой отрисовке меню (как printing_now). Имя объекта -
    «load_cell <адрес>» (alps_calibrate.cell_obj)."""
    try:
        cells = [name.split(" ", 1)[1] if " " in name else name
                 for name in alps_extras.load_cell_sections(f.printer_cfg)]
        if not cells:
            return i18n.tr("c.unknown")
        objs = [alps_calibrate.cell_obj(c) for c in cells]
        query = "&".join(urllib.parse.quote(o, safe="") for o in objs)
        st = update.Moonraker(f.moonraker_url, timeout=1).status(
            "/printer/objects/query?" + query)
        if st is None:
            return i18n.tr("c.unknown")
        n = sum(1 for o in objs if ((st.get(o) or {}).get("is_calibrated")))
        return i18n.tr("st.alpscal.ok", n=n, m=len(cells)) if n \
            else i18n.tr("st.alpscal.none")
    except Exception:
        return i18n.tr("c.unknown")


def klipper_version(f: Facts, runner: Optional[Runner] = None) -> str:
    """git describe ~/klipper (readonly); нет репозитория - пустая строка."""
    if not os.path.isdir(os.path.join(f.klipper_dir, ".git")):
        return ""
    rn = runner or Runner()
    return rn.capture(["git", "-C", f.klipper_dir, "describe", "--tags", "--always"],
                      readonly=True, quiet=True)


def printing_now(f: Facts) -> bool:
    """Moonraker: идёт печать? (короткий таймаут, любые ошибки - нет)."""
    url = f.moonraker_url.rstrip("/") + "/printer/objects/query?print_stats"
    try:
        with urllib.request.urlopen(url, timeout=0.5) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        state = data.get("result", {}).get("status", {}).get("print_stats", {}).get("state", "")
        return state == "printing"
    except Exception:
        return False


def mcu_update_active() -> bool:
    """Сервис кнопки (mcu-update) сейчас работает - обновление запущено из Fluidd."""
    try:
        cp = Runner().run(["systemctl", "is-active", "--quiet", "mcu-update.service"],
                          check=False, quiet=True, readonly=True)
        return cp.returncode == 0
    except Exception:
        return False


def can_present(f: Facts, runner: Optional[Runner] = None) -> bool:
    from .. import hardware
    return hardware.can_iface_exists(f.can_iface, runner or Runner())
