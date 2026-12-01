"""Экраны информации: MCU, платы реестра, карта устройств, журналы, распиновки, система, о программе.

Списки MCU и план - готовые режимы команд (--list, --only-detect) в режиме capture (вывод не на
экран, а в окно); статусы - файлы и readonly-команды. Команды при этом пишут свой обычный журнал
в ~/printer_data/logs (как и в консоли) - «только чтение» здесь означает «не меняет конфиг и
железо», а не «не пишет журнал». Для «Подключённых MCU» передаётся --ignore-moonraker: экран
диагностики должен работать и без Moonraker.
"""
from __future__ import annotations

import contextlib
import io
import os
import platform
from typing import List, Optional, Tuple

from .. import INSTALL_DIR, boards as boards_mod, install, ui
from ..boards import Registry
from ..state import DevicesFile
from ..system import Runner
from . import i18n
from .actions import CALLS, Facts, klipper_version, run_stage
from .menu import MenuApp
from .term import TerminalState

LOG_FILES = ("vostok_install.log", "vostok_configure.log", "klipper_mcu_update.log",
             "klippy.log", "moonraker.log")


def _capture_text(fn) -> str:
    """Вывод функции (ui/_echo/прямые write) в строку, без экрана."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        fn()
    return buf.getvalue().rstrip("\n")


class Diagnostics:
    """Пункты раздела «Информация и диагностика»."""

    def __init__(self, app: MenuApp, reg: Registry, facts: Facts, term: TerminalState,
                 backend) -> None:
        self.app = app
        self.reg = reg
        self.facts = facts
        self.term = term
        self.backend = backend

    # --- команды в окнах

    def mcus(self) -> None:
        run_stage(self.app, self.backend, self.term, "menu.info.mcus",
                  lambda: CALLS["update"](["--list", "--ignore-moonraker"]), capture=True)

    def detect_and_plan(self) -> None:
        run_stage(self.app, self.backend, self.term, "menu.inst.detect",
                  lambda: CALLS["install"](["--only-detect"]), capture=True)

    def boards(self) -> None:
        self.app.show_text(i18n.tr("menu.info.boards"),
                           _capture_text(lambda: install.print_boards(self.reg)))

    def state_files(self) -> None:
        self.app.show_text(i18n.tr("menu.info.state"), self._state_text())

    def logs(self) -> None:
        items: List[Tuple[str, str]] = []
        for name in LOG_FILES:
            path = self.facts.log_of(name)
            if os.path.isfile(path):
                items.append((path, name))
        if not items:
            self.app.show_text(i18n.tr("menu.info.logs"), i18n.tr("diag.log.missing"))
            return
        chosen = self.app.choose("menu.info.logs", items)
        if chosen:
            self.app.view_file(os.path.basename(chosen), chosen)

    def pinouts(self) -> None:
        items: List[Tuple[str, str]] = []
        for bid in self.reg.ids():
            try:
                b = self.reg.get(bid)
            except Exception:
                continue
            n = len(self.reg.pinout_paths(bid))
            if n:
                status = i18n.tr("st.sheets", n=n)
            elif b.doc:
                status = i18n.tr("pin.doc_only")
            else:
                continue
            items.append((bid, "%s [%s]" % (b.label, status)))
        if not items:
            self.app.show_text(i18n.tr("menu.info.pinouts"), i18n.tr("pin.none", doc="-"))
            return
        chosen = self.app.choose("menu.info.pinouts", items)
        if chosen:
            self.app.show_text(i18n.tr("pin.title", label=self.reg.get(chosen).label),
                               self._pinout_text(chosen))

    def system_info(self) -> None:
        self.app.show_text(i18n.tr("menu.info.sys"), self._system_text())

    def about(self) -> None:
        from ..configurator import installer_version
        rows, cols = self.term.size()
        text = i18n.tr(
            "about.text", version=installer_version(), repo="https://github.com/ejcom/vostok-installer",
            guide="https://k3d.tech/vostok/manual/electronics/firmware/",
            backend="%s (%s)" % (self.backend.name, self.backend.exe if hasattr(self.backend, "exe") else "-"),
            term=os.environ.get("TERM") or "-", size="%dx%d" % (cols, rows),
            lang=i18n.lang(), state=str(i18n.state_path()))
        self.app.show_text(i18n.tr("about.title"), text)

    # --- тексты

    def _pinout_text(self, bid: str) -> str:
        b = self.reg.get(bid)
        if i18n.lang() == "ru":
            lines = ui.pinout_lines(self.reg, bid, "")
        else:
            lines: List[str] = []
            root = boards_mod.pinouts_dir()
            found = [rel for rel in b.pinout_list if (root / rel).is_file()]
            for rel in found:
                name = "Schematic" if os.path.basename(rel).startswith("schematic") else "Pinout"
                lines.append("%s %s: %s" % (name, b.label, root / rel))
                lines.append("  online: %s" % boards_mod.pinout_url(rel))
            if found and b.pinout_note:
                lines.append("%s: %s" % (b.label, b.pinout_note))
            if not lines and b.doc:
                lines.append("%s: no pinout sheet, documentation: %s" % (b.label, b.doc))
        lines.append("")
        lines.append(i18n.tr("pin.note"))
        return "\n".join(lines)

    def _state_text(self) -> str:
        out: List[str] = []
        try:
            devices = DevicesFile(self.facts.devices_file).load()
        except Exception:
            devices = []
        out.append("%s (%s)" % (os.path.basename(self.facts.devices_file), self.facts.devices_file))
        if not devices:
            out.append("  " + i18n.tr("diag.state.empty"))
        for d in devices:
            hit = self.reg.by_cfg(d.cfg)
            board = "%s" % hit[0] if hit else "-"
            # пробелы вместо табуляции: newt в окнах табуляцию не разворачивает, колонки слипаются
            out.append("  %-22s %-32s %-5s (%s)" % (d.key, os.path.basename(d.cfg), d.role, board))
        out.append("")
        out.append("%s (%s)" % (os.path.basename(self.facts.cfg.state_file), self.facts.cfg.state_file))
        flashed: List[str] = []
        try:
            with open(self.facts.cfg.state_file, encoding="utf-8") as fh:
                flashed = [ln for ln in fh.read().split("\n") if ln.strip()]
        except OSError:
            flashed = []
        if not flashed:
            out.append("  " + i18n.tr("diag.state.empty"))
        for line in flashed:
            out.append("  " + line)
        return "\n".join(out)

    def _system_text(self) -> str:
        rn = Runner()
        pretty = ""
        try:
            with open("/etc/os-release", encoding="utf-8", errors="replace") as f:
                for ln in f:
                    if ln.startswith("PRETTY_NAME="):
                        pretty = ln.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
        lines = [
            "%s: %s" % (i18n.tr("sys.os"), pretty or "-"),
            "python: %s" % platform.python_version(),
            "%s: %s" % (i18n.tr("sys.installer"), INSTALL_DIR),
            "Klipper: %s" % (klipper_version(self.facts, rn) or "-"),
        ]
        for unit in ("klipper", "moonraker"):
            try:
                cp = rn.run(["systemctl", "is-active", unit], check=False, capture=True, quiet=True,
                            readonly=True)
                state = (cp.stdout or "").strip() or "?"
            except Exception:
                state = "?"
            lines.append("%s: %s" % (unit, state))
        from .. import hardware
        try:
            lines.append("%s: %s" % (self.facts.can_iface,
                                     i18n.tr("sys.present")
                                     if hardware.can_iface_exists(self.facts.can_iface, rn)
                                     else i18n.tr("sys.absent")))
        except Exception:
            pass
        return "\n".join(lines)
