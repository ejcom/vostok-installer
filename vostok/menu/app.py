"""Дерево меню и точка входа приложения: разделы, статусы, запуск команд через run_stage."""
from __future__ import annotations

from typing import List

from ..boards import Registry, registry as default_registry
from ..system import Runner
from . import i18n
from .actions import (CALLS, Facts, alps_present, can_present, klipper_version, mcu_update_active,
                      printing_now, run_stage, status_alps_calibration, status_alps_display,
                      status_autopa, status_button, status_config, status_devices,
                      status_fluidd_theme, status_install, status_ks_theme, vostok_prog)
from .diag import Diagnostics
from .menu import Item, MenuApp, Screen
from .term import TerminalState
from .whiptail import Backend


def _fmt_ver(ver: str) -> str:
    return ver if ver else i18n.tr("c.unknown")


def build_tree(app: MenuApp, backend: Backend, term: TerminalState, reg: Registry, facts: Facts,
               wizard, diag: Diagnostics) -> Screen:
    """Корневой экран и подменю; действия - замыкания, которые собирают argv у мастера и зовут run_stage."""
    def stage(kind: str, argv: List[str], title: str, log: str = "", prog: str = "", dry: bool = False):
        def go() -> None:
            log_file = facts.log_of(log) if log else ""
            if prog:
                with vostok_prog(facts, prog):
                    run_stage(app, backend, term, title, lambda: CALLS[kind](argv),
                              dry_run=dry, log_file=log_file)
            else:
                run_stage(app, backend, term, title, lambda: CALLS[kind](argv),
                          dry_run=dry, log_file=log_file)
        return go

    def install_go() -> None:
        argv = wizard.install()
        if argv is not None:
            stage("install", argv, "menu.inst.wizard", log="vostok_install.log",
                  dry="--dry-run" in argv)()

    def configure_go() -> None:
        argv = wizard.configure()
        if argv is not None:
            stage("configure", argv, "menu.inst.configure",
                  log="vostok_configure.log", dry="--dry-run" in argv)()

    def update_go() -> None:
        argv = wizard.update()
        if argv is not None:
            stage("update", argv, "menu.fw.update", log="klipper_mcu_update.log")()

    def flash_go() -> None:
        argv = wizard.flash_board()
        if argv is not None:
            stage("install", argv, "menu.fw.reflash", log="vostok_install.log",
                  dry="--dry-run" in argv)()

    def checkcan_go() -> None:
        argv = wizard.check_can()
        if argv is not None:
            stage("install", argv, "menu.fw.checkcan", log="vostok_install.log")()

    def button_go() -> None:
        argv = wizard.button()
        if argv is not None:
            stage("button", argv, "menu.sv.button", prog="install_fluidd_button.sh")()

    def fluidd_theme_go() -> None:
        argv = wizard.fluidd_theme()
        if argv is not None:
            stage("theme", argv, "menu.sv.fluidd", prog="install_fluidd_theme.sh")()

    def ks_theme_go() -> None:
        argv = wizard.ks_theme()
        if argv is not None:
            stage("ks-theme", argv, "menu.sv.ks", prog="install_klipperscreen_theme.sh")()

    def autopa_go() -> None:
        argv = wizard.autopa()
        if argv is not None:
            stage("autopa", argv, "menu.sv.autopa", prog="install_autopa.sh")()

    def alpsdisp_go() -> None:
        argv = wizard.alps_display()
        if argv is not None:
            stage("alps-display", argv, "menu.sv.alpsdisp", prog="install_alps_display.sh")()

    def alpscal_go() -> None:
        argv = wizard.alps_calibrate()
        if argv is not None:
            stage("alps-calibrate", argv, "menu.sv.alpscal", log="vostok_calibrate.log")()

    def restart_go() -> None:
        if not app.confirm(i18n.tr("sv.restart.text"), title=i18n.tr("sv.restart.title"), default_yes=False):
            return
        run_stage(app, backend, term, "menu.sv.restart",
                  lambda: _restart_klipper(), log_file="")

    def settings_go() -> None:
        current = i18n.lang()
        ans = app.choose("set.lang", [("ru", "lang.ru"), ("en", "lang.en")], default=current)
        if ans:
            i18n.set_lang(ans)
            i18n.save_lang(ans)

    # статусы раздела «Прошивка и обновление» вычисляются при входе в него (дорогие - не в корне)
    def fw_update_status() -> str:
        if mcu_update_active():
            return i18n.tr("st.mcuupd")
        if printing_now(facts):
            return i18n.tr("st.printing")
        return klipper_version(facts) or i18n.tr("c.unknown")

    install_items = [
        Item("wizard", "menu.inst.wizard", run=install_go),
        Item("configure", "menu.inst.configure", status=lambda: status_config(facts), run=configure_go),
        Item("detect", "menu.inst.detect", run=diag.detect_and_plan),
    ]
    firmware_items = [
        Item("update", "menu.fw.update", status=fw_update_status, run=update_go),
        Item("reflash", "menu.fw.reflash", status=lambda: status_devices(facts), run=flash_go),
        Item("checkcan", "menu.fw.checkcan",
             status=lambda: i18n.tr("sys.present") if _can_ok(facts) else i18n.tr("sys.absent"),
             run=checkcan_go),
    ]
    # пункты AutoPA и показаний ALPS - только когда в printer.cfg есть [mcu alps…]: ALPS появились
    # позже - пункты будут при следующем запуске меню (дерево строится один раз)
    services_items = [
        Item("fluidd", "menu.sv.fluidd", status=lambda: status_fluidd_theme(facts), run=fluidd_theme_go),
        Item("ks", "menu.sv.ks", status=lambda: status_ks_theme(facts), run=ks_theme_go),
        Item("button", "menu.sv.button", status=lambda: status_button(facts), run=button_go),
    ]
    if alps_present(facts):
        services_items += [
            Item("autopa", "menu.sv.autopa", status=lambda: status_autopa(facts), run=autopa_go),
            Item("alpsdisp", "menu.sv.alpsdisp", status=lambda: status_alps_display(facts), run=alpsdisp_go),
            Item("alpscal", "menu.sv.alpscal", status=lambda: status_alps_calibration(facts), run=alpscal_go),
        ]
    services_items.append(Item("restart", "menu.sv.restart", run=restart_go))
    info_items = [
        Item("mcus", "menu.info.mcus", run=diag.mcus),
        Item("boards", "menu.info.boards", run=diag.boards),
        Item("state", "menu.info.state", status=lambda: status_devices(facts), run=diag.state_files),
        Item("logs", "menu.info.logs", run=diag.logs),
        Item("pinouts", "menu.info.pinouts",
             status=lambda: i18n.tr("st.sheets", n=_sheets_count(reg)), run=diag.pinouts),
        Item("sys", "menu.info.sys", run=diag.system_info),
        Item("about2", "menu.about", run=diag.about),
    ]
    root = Screen(title="menu.root.title", text="menu.root.text", cancel="btn.exit", items=[
        Item("sec_install", "menu.install", status=lambda: status_install(facts),
             items=install_items),
        Item("sec_firmware", "menu.firmware", items=firmware_items),
        Item("sec_services", "menu.services", items=services_items),
        Item("sec_info", "menu.info", items=info_items),
        Item("settings", "menu.settings", status=lambda: i18n.lang(), run=settings_go),
        Item("about", "menu.about", run=diag.about),
    ])
    return root


def _can_ok(facts: Facts) -> bool:
    try:
        return can_present(facts)
    except Exception:
        return False


def _sheets_count(reg: Registry) -> int:
    n = 0
    for bid in reg.ids():
        try:
            if reg.pinout_paths(bid):
                n += 1
        except Exception:
            continue
    return n


def _restart_klipper() -> int:
    from .. import ui
    # check=False: сбой (нет прав и т.п.) обрабатываем сами - иначе CommandError уходит
    # в общий обработчик с техническим текстом, а sv.restart.fail остаётся недостижимым
    cp = Runner().sudo(["systemctl", "restart", "klipper"], check=False)
    if cp.returncode == 0:
        ui.ok(i18n.tr("sv.restart.done"))
        return 0
    ui.error(i18n.tr("sv.restart.fail"))
    return 1


def run(backend: Backend, term: TerminalState) -> int:
    """Собрать дерево и запустить цикл меню (вызывается из cli_menu.main)."""
    facts = Facts.from_environ()
    reg = default_registry()
    app = MenuApp(backend)
    from .wizard import Wizard
    wizard = Wizard(app, reg, facts)
    diag = Diagnostics(app, reg, facts, term, backend)
    root = build_tree(app, backend, term, reg, facts, wizard, diag)
    return app.run(root)
