"""Экраны вопросов перед запуском команд: мастер установки, обновление, перепрошивка, темы.

Мастер собирает argv существующих команд (никакой новой логики установки) и показывает сводку;
пункт «спросить по ходу работы» не передаёт флаг - тогда поток спросит окном сам. Значения по
умолчанию читаются из системы только запросами «только чтение»; ничего не сохраняется.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from ..boards import Registry
from ..system import Runner
from . import i18n
from .actions import (ButtonArgs, ConfigureArgs, ExtraArgs, Facts, InstallArgs, ThemeArgs, UpdateArgs,
                      flash_only_args, klipper_version, mcu_update_active, printing_now)
from .menu import MenuApp

ASK = "ask"


class Wizard:
    """Экраны вопросов; каждый метод возвращает argv или None (отмена в любом экране)."""

    def __init__(self, app: MenuApp, reg: Registry, facts: Facts) -> None:
        self.app = app
        self.reg = reg
        self.facts = facts

    # --- примитивы

    def _ask(self, title: str, items: List[Tuple[str, str]], default: Optional[str] = None,
             with_ask: bool = False) -> Optional[str]:
        variants = ([(ASK, i18n.tr("wz.ask"))] if with_ask else []) + items
        return self.app.choose(title, variants, default=default)

    def pick_main(self, default: Optional[str] = None) -> Optional[str]:
        """Главная плата: реестр в порядке rank (0 - плата гайда, 1 - проверенные)."""
        items: List[Tuple[str, str]] = []
        for bid in sorted(self.reg.list("main"), key=lambda b: (self.reg.rank(b), b)):
            b = self.reg.get(bid)
            flags = []
            if self.reg.has_bridge(bid):
                flags.append(i18n.tr("st.bridge"))
            flags.append(i18n.tr("st.verified") if b.verified == "yes" else i18n.tr("st.unverified"))
            items.append((bid, "%s (%s) - %s" % (b.label, b.chip, ", ".join(flags))))
        return self._ask("wz.main_board", items, default=default, with_ask=True)

    def pick_heads(self, default: Optional[str] = None) -> Optional[str]:
        """Платы голов: none + головы реестра с шаблоном электроники (значения --heads)."""
        items = [("none", i18n.tr("wz.heads.none"))]
        labels = {self.reg.head_value_of(i): self.reg.get(i).label for i in self.reg.list("head")}
        for hv in self.reg.head_choices(True):
            items.append((hv, "%s (%s)" % (labels.get(hv, hv), hv)))
        return self._ask("wz.heads", items, default=default, with_ask=True)

    def pick_alps(self, default: Optional[str] = None) -> Optional[str]:
        items = [("0", i18n.tr("wz.alps.0")), ("1", i18n.tr("wz.alps.1")), ("2", i18n.tr("wz.alps.2"))]
        return self._ask("wz.alps", items, default=default, with_ask=True)

    # --- мастера

    def install(self) -> Optional[List[str]]:
        """Мастер установки: 7-8 экранов (способ ALPS - при датчиках), сводка, argv install.main."""
        args = InstallArgs()
        dflt = self._guess_main()
        ans = self.pick_main(default=dflt or ASK)
        if ans is None:
            return None
        if ans != ASK:
            args.main = ans
        ans = self.pick_heads(default="none")
        if ans is None:
            return None
        if ans != ASK:
            args.heads = ans
        alps_guess = self._guess_alps()
        ans = self.pick_alps(default=alps_guess if alps_guess else ASK)
        if ans is None:
            return None
        if ans != ASK:
            args.alps = ans
        if args.alps in ("1", "2"):
            ans = self._ask("wz.alps_flash",
                            [("dfu", i18n.tr("wz.alps.dfu")), ("katapult", i18n.tr("wz.alps.kat"))],
                            default="dfu", with_ask=True)
            if ans is None:
                return None
            if ans != ASK:
                args.alps_flash = ans
        if args.heads and args.heads != "none":
            ans = self._ask("wz.heads_flash",
                            [("dfu", i18n.tr("wz.heads.dfu")), ("can", i18n.tr("wz.heads.can"))],
                            default="dfu", with_ask=True)
            if ans is None:
                return None
            if ans != ASK:
                args.heads_flash = ans
            ans = self._ask("wz.main_flash",
                            [("dfu", i18n.tr("wz.main.dfu")), ("katapult", i18n.tr("wz.main.kat"))],
                            default="dfu", with_ask=True)
            if ans is None:
                return None
            if ans != ASK:
                args.main_flash = ans
        ans = self._ask("wz.cfg_source",
                        [("standard", i18n.tr("wz.cfg.standard")), ("user", i18n.tr("wz.cfg.user")),
                         ("generate", i18n.tr("wz.cfg.generate")), ("skip", i18n.tr("wz.cfg.skip"))],
                        default=ASK, with_ask=True)
        if ans is None:
            return None
        if ans != ASK:
            args.config_source = ans
        stages = [("software", "wz.stage.soft", True), ("ks", "wz.stage.ks", True),
                  ("flash", "wz.stage.flash", True), ("config", "wz.stage.config", True),
                  ("button", "wz.stage.button", True), ("theme", "wz.stage.theme", True)]
        if args.alps in ("1", "2"):
            # компоненты ALPS: флажки без галочки (по умолчанию выключены), снятый = --no-*;
            # при ALPS=0 их в чек-листе нет и в argv флагов нет - решает сам поток install
            args.stages["autopa"] = args.stages["alps_display"] = False
            stages += [("autopa", "wz.stage.autopa", False), ("alpsdisp", "wz.stage.alpsdisp", False)]
        ans = self.app.checklist("wz.stages", stages)
        if ans is None:
            return None
        for key in args.stages:
            tag = "alpsdisp" if key == "alps_display" else key
            args.stages[key] = tag in ans
        # KlipperScreen - отдельный этап: флажок действует и при снятом этапе ПО (готовый принтер)
        ans = self.app.checklist("wz.opts", [
            ("dry", "wz.opt.dry", False), ("reflash", "wz.opt.reflash", False),
            ("upgrade", "wz.opt.upgrade", False)])
        if ans is None:
            return None
        args.dry_run = "dry" in ans
        args.reflash = "reflash" in ans
        args.upgrade = "upgrade" in ans
        if not self._summary_install(args):
            return None
        return args.argv()

    def _summary_install(self, args: InstallArgs) -> bool:
        """Сводка мастера: параметры + эквивалентная команда; True - запустить."""
        lines = [self._pair(i18n.tr("wz.main_board"), args.main or i18n.tr("wz.ask")),
                 self._pair(i18n.tr("wz.heads"), args.heads or i18n.tr("wz.ask")),
                 self._pair(i18n.tr("wz.alps"), args.alps or i18n.tr("wz.ask"))]
        if args.alps in ("1", "2"):
            lines.append(self._pair(i18n.tr("wz.alps_flash"), args.alps_flash or i18n.tr("wz.ask")))
        if args.heads and args.heads != "none":
            lines.append(self._pair(i18n.tr("wz.heads_flash"), args.heads_flash or i18n.tr("wz.ask")))
            lines.append(self._pair(i18n.tr("wz.main_flash"), args.main_flash or i18n.tr("wz.ask")))
        lines.append(self._pair(i18n.tr("wz.cfg_source"), args.config_source or i18n.tr("wz.ask")))
        # ключи словаря - wz.stage.soft/ks/flash/config/button/theme/autopa/alpsdisp, а не имена полей InstallArgs
        on = [i18n.tr("wz.stage." + k) for k, f in (("soft", "software"), ("ks", "ks"), ("flash", "flash"),
                                                    ("config", "config"), ("button", "button"),
                                                    ("theme", "theme"), ("autopa", "autopa"),
                                                    ("alpsdisp", "alps_display")) if args.stages.get(f)]
        lines.append(self._pair(i18n.tr("wz.stages"), ", ".join(on)))
        if args.dry_run:
            lines.append(i18n.tr("wz.opt.dry"))
        if args.reflash:
            lines.append(i18n.tr("wz.opt.reflash"))
        if args.upgrade:
            lines.append(i18n.tr("wz.opt.upgrade"))
        lines.append("")
        lines.append(i18n.tr("wz.summary.sudo"))
        if args.stages.get("flash") and not args.dry_run:
            lines.append(i18n.tr("wz.summary.stop"))
        lines.append("")
        lines.append(i18n.tr("wz.summary.cmd"))
        lines.append("./install_vostok.sh " + " ".join(args.argv()))
        self.app.show_text(i18n.tr("wz.summary"), "\n".join(lines))
        return bool(self.app.confirm(i18n.tr("wz.run"), default_yes=True))

    @staticmethod
    def _pair(name: str, value: str) -> str:
        return "%s: %s" % (name, value)

    def _guess_main(self) -> str:
        """Кандидат по железу (только чтение): платы найденных чипов в порядке rank."""
        try:
            from .. import boards as boards_mod
            from ..configurator import Env as CfEnv, HardwareDetector, Options as CfOptions
            env = CfEnv.from_environ()
            det = HardwareDetector(CfOptions(), env, self.reg, Runner())
            cands = det.main_candidates()
            prev = det.prev_main_board()
            if prev in cands:
                return prev
            return cands[0] if cands else ""
        except Exception:
            return ""

    def _guess_alps(self) -> str:
        try:
            from .. import hardware
            from ..configurator import Env as CfEnv
            env = CfEnv.from_environ()
            n = min(len(hardware.byid_find(env.byid_dir, "usb-*stm32f072xb_*")), 2)
            return str(n) if n else ""
        except Exception:
            return ""

    # --- остальные команды

    def update(self) -> Optional[List[str]]:
        """Обновление Klipper и прошивка MCU: флажки -> update.main."""
        if mcu_update_active():
            self.app.show_text(i18n.tr("wz.upd.title"), i18n.tr("st.mcuupd"))
            return None
        if printing_now(self.facts):
            self.app.show_text(i18n.tr("wz.upd.title"), i18n.tr("st.printing"))
            return None
        ans = self.app.checklist("wz.upd.title", [
            ("force", "wz.upd.force", False), ("git", "wz.upd.git", False),
            ("ignore", "wz.upd.ignore", False)])
        if ans is None:
            return None
        opts = UpdateArgs(force_flash="force" in ans, git_update="git" in ans,
                          ignore_moonraker="ignore" in ans)
        ver = klipper_version(self.facts)
        lines = [self._pair("Klipper", ver or i18n.tr("c.unknown")), "",
                 i18n.tr("wz.summary.sudo"), ""]
        self.app.show_text(i18n.tr("wz.upd.title"), "\n".join(lines))
        if not self.app.confirm(i18n.tr("wz.run"), default_yes=True):
            return None
        return opts.argv()

    def flash_board(self) -> Optional[List[str]]:
        """Перепрошивка выбранных плат: что прошить, какие платы, способ."""
        ans = self._ask("wz.flash.which",
                        [("main", i18n.tr("wz.flash.main")), ("heads", i18n.tr("wz.flash.heads")),
                         ("alps", i18n.tr("wz.flash.alps")), ("all", i18n.tr("wz.flash.all"))],
                        default=None)
        if ans is None:
            return None
        base = InstallArgs()
        if ans in ("main", "all"):
            dflt = self._guess_main()
            m = self.pick_main(default=(dflt or ASK))
            if m is None:
                return None
            base.main = m if m != ASK else ""
        if ans in ("heads", "all"):
            h = self.pick_heads(default="none")
            if h is None:
                return None
            base.heads = h if h != ASK else ""
            a = self.pick_alps(default=self._guess_alps() or "0")   # как в мастере установки: по железу
            if a is None:
                return None
            base.alps = a if a != ASK else ""
            if not base.heads or base.heads == "none":
                # «Только платы голов» без плат: пустой прогон всё равно перезапустит Klipper
                if not self.app.confirm(i18n.tr("wz.flash.noheads"), default_yes=False):
                    return None
            if base.heads and base.heads != "none":
                hf = self._ask("wz.heads_flash",
                               [("dfu", i18n.tr("wz.heads.dfu")), ("can", i18n.tr("wz.heads.can"))],
                               default="dfu")
                if hf is None:
                    return None
                base.heads_flash = hf
                mf = self._ask("wz.main_flash",
                               [("dfu", i18n.tr("wz.main.dfu")), ("katapult", i18n.tr("wz.main.kat"))],
                               default="dfu")
                if mf is None:
                    return None
                base.main_flash = mf
        if ans == "alps":
            a = self.pick_alps(default=self._guess_alps() or "0")
            if a is None:
                return None
            base.alps = a if a != ASK else ""
        if ans in ("alps", "all") and base.alps not in ("", ASK, "0"):
            af = self._ask("wz.alps_flash",
                           [("dfu", i18n.tr("wz.alps.dfu")), ("katapult", i18n.tr("wz.alps.kat"))],
                           default="dfu")
            if af is None:
                return None
            base.alps_flash = af
        args = flash_only_args(ans, base)
        lines = [self._pair(i18n.tr("wz.flash.which"), i18n.tr("wz.flash." + ans)), "",
                 i18n.tr("wz.summary.stop"), i18n.tr("wz.summary.sudo"), "",
                 i18n.tr("wz.summary.cmd"), "./install_vostok.sh " + " ".join(args.argv())]
        self.app.show_text(i18n.tr("wz.summary"), "\n".join(lines))
        if not self.app.confirm(i18n.tr("wz.run"), default_yes=True):
            return None
        return args.argv()

    def check_can(self) -> Optional[List[str]]:
        """Проверка canbus_uuid на шине (24 В и CAN-кабели уже подключены)."""
        if not self.app.confirm(i18n.tr("wz.confirm"), title="menu.fw.checkcan", default_yes=True):
            return None
        return ["--check-can"]

    def configure(self) -> Optional[List[str]]:
        """Настройка конфига отдельно от установки."""
        args = ConfigureArgs()
        ans = self.pick_main(default=ASK)
        if ans is None:
            return None
        if ans != ASK:
            args.main = ans
        ans = self.pick_heads(default=ASK)
        if ans is None:
            return None
        if ans != ASK:
            args.heads = ans
        ans = self.pick_alps(default=ASK)
        if ans is None:
            return None
        if ans != ASK:
            args.alps = ans
        ans = self._ask("wz.cfg_source",
                        [("standard", i18n.tr("wz.cfg.standard")), ("user", i18n.tr("wz.cfg.user")),
                         ("generate", i18n.tr("wz.cfg.generate")), ("skip", i18n.tr("wz.cfg.skip"))],
                        default=ASK, with_ask=True)
        if ans is None:
            return None
        if ans != ASK:
            args.config_source = ans
        dry = self.app.confirm(i18n.tr("wz.opt.dry"), default_yes=False)
        if dry is None:
            return None
        args.dry_run = bool(dry)
        return args.argv()

    # --- темы и кнопка

    def fluidd_theme(self) -> Optional[List[str]]:
        return self._integration("menu.sv.fluidd", ThemeArgs)

    def ks_theme(self) -> Optional[List[str]]:
        return self._integration("menu.sv.ks", ThemeArgs)

    def autopa(self) -> Optional[List[str]]:
        return self._integration("menu.sv.autopa", ExtraArgs)

    def alps_display(self) -> Optional[List[str]]:
        return self._integration("menu.sv.alpsdisp", ExtraArgs)

    def alps_calibrate(self) -> Optional[List[str]]:
        """Калибровка ALPS: пояснение и подтверждение; вопросы по шагам задаёт сам поток
        (они становятся окнами через prompts.routed)."""
        self.app.show_text("menu.sv.alpscal", i18n.tr("wz.alpscal.text"))
        if not self.app.confirm(i18n.tr("wz.run"), title=i18n.tr("menu.sv.alpscal"),
                                default_yes=False):
            return None
        return []

    def button(self) -> Optional[List[str]]:
        ans = self._ask("menu.sv.button",
                        [("install", i18n.tr("wz.act.install")),
                         ("macro", i18n.tr("wz.act.macro")),
                         ("uninstall", i18n.tr("wz.act.uninstall"))], default="install")
        if ans is None:
            return None
        if not self.app.confirm(i18n.tr("wz.run"), title=i18n.tr("wz.run.title"), default_yes=False):
            return None
        return ButtonArgs(uninstall=(ans == "uninstall"), with_macro=(ans == "macro")).argv()

    def _integration(self, title: str, cls) -> Optional[List[str]]:
        ans = self._ask(title, [("install", i18n.tr("wz.act.install")),
                                ("uninstall", i18n.tr("wz.act.uninstall"))], default="install")
        if ans is None:
            return None
        if not self.app.confirm(i18n.tr("wz.run"), title=i18n.tr("wz.run.title"), default_yes=False):
            return None
        return cls(uninstall=(ans == "uninstall")).argv()
