"""Тесты связки меню с командами (vostok/menu/actions.py): argv, run_stage, статусы, VOSTOK_PROG."""
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
sys.path.insert(0, INSTALLER)

from tests.fakes import FakeRunner, Sandbox  # noqa: E402
from vostok import VostokError, ui  # noqa: E402
from vostok.boards import Registry  # noqa: E402
from vostok.menu import actions, i18n  # noqa: E402
from vostok.menu.actions import (ButtonArgs, CALLS, ConfigureArgs, ExtraArgs, Facts, InstallArgs,  # noqa: E402
                                 ThemeArgs, UpdateArgs, flash_only_args, run_stage, vostok_prog)
from vostok.menu.menu import MenuApp  # noqa: E402
from vostok.menu.whiptail import FakeBackend  # noqa: E402


class FakeTerm:
    def __init__(self):
        self.events = []

    def size(self):
        return (24, 80)

    def suspend(self):
        self.events.append("suspend")

    def resume(self):
        self.events.append("resume")

    def restore_termios(self):
        self.events.append("termios")


class TestArgvBuilders(unittest.TestCase):
    def test_install_empty(self):
        self.assertEqual(InstallArgs().argv(), [])

    def test_install_full(self):
        args = InstallArgs(main="octopus-pro-h723", heads="none", alps="2", heads_flash="dfu",
                           main_flash="dfu", alps_flash="katapult", config_source="generate", dry_run=True,
                           reflash=True, upgrade=True,
                           stages={"software": False, "flash": True, "config": False,
                                   "button": False, "theme": False})
        self.assertEqual(args.argv(), ["--main", "octopus-pro-h723", "--heads", "none", "--alps", "2",
                                       "--alps-flash", "katapult", "--heads-flash", "dfu", "--main-flash", "dfu",
                                       "--config-source", "generate",
                                       "--skip-software", "--skip-config", "--skip-button",
                                       "--skip-theme", "--reflash", "--upgrade", "--dry-run"])

    def test_install_klipperscreen_flag(self):
        """KlipperScreen ставится по умолчанию (флага нет); снятый флажок мастера - --skip-klipperscreen."""
        self.assertNotIn("--skip-klipperscreen", InstallArgs().argv())
        self.assertNotIn("--skip-klipperscreen", InstallArgs(stages={"ks": True}).argv())
        self.assertEqual(InstallArgs(stages={"ks": False, "software": False}).argv(),
                         ["--skip-software", "--skip-klipperscreen"])
        self.assertEqual(InstallArgs(stages={"ks": False, "flash": False}).argv(),
                         ["--skip-klipperscreen", "--skip-flash"])

    def test_flash_only_variants(self):
        base = InstallArgs(main="octopus-pro-h723", heads="v2", alps="1", heads_flash="dfu", alps_flash="dfu")
        main = flash_only_args("main", base).argv()
        for flag in ("--skip-software", "--skip-config", "--skip-button", "--skip-theme",
                     "--skip-klipperscreen",                                  # перепрошивка KlipperScreen не ставит
                     "--skip-board", "alps", "heads", "--reflash", "--main"):
            self.assertIn(flag, main)
        self.assertNotIn("--skip-flash", main)
        heads = flash_only_args("heads", base).argv()
        self.assertIn("--heads-flash", heads)
        self.assertIn("--skip-board", heads)
        self.assertIn("main", heads)
        alps = flash_only_args("alps", base).argv()
        self.assertIn("heads", alps)
        self.assertIn("main", alps)
        self.assertIn("--alps-flash", alps)
        everything = flash_only_args("all", base).argv()
        self.assertIn("--reflash", everything)
        self.assertIn("--alps-flash", everything)
        self.assertNotIn("--skip-flash", everything)

    def test_update_configure_theme_button(self):
        self.assertEqual(UpdateArgs(force_flash=True, git_update=True).argv(),
                         ["--force-flash", "--git-update"])
        self.assertEqual(ConfigureArgs(main="h723", dry_run=True).argv(),
                         ["--main", "h723", "--dry-run"])
        self.assertEqual(ThemeArgs(kind="fluidd").argv(), [])
        self.assertEqual(ThemeArgs(kind="ks", uninstall=True).argv(), ["--uninstall"])
        self.assertEqual(ButtonArgs(with_macro=True).argv(), ["--with-macro"])
        self.assertEqual(ButtonArgs(uninstall=True).argv(), ["--uninstall"])
        self.assertEqual(ExtraArgs().argv(), [])
        self.assertEqual(ExtraArgs(uninstall=True).argv(), ["--uninstall"])

    def test_install_alps_extras_flags(self):
        """AutoPA и показания ALPS - правило «ключ present»: ключа нет (ALPS=0) - ни флага,
        включён - позитивный флаг, выключен - --no-* (решение мастера доходит до install)."""
        self.assertNotIn("--autopa", InstallArgs().argv())
        self.assertNotIn("--no-autopa", InstallArgs().argv())
        self.assertNotIn("--alps-display", InstallArgs().argv())
        self.assertNotIn("--no-alps-display", InstallArgs().argv())
        self.assertEqual(InstallArgs(stages={"autopa": True}).argv(), ["--autopa"])
        self.assertEqual(InstallArgs(stages={"autopa": False}).argv(), ["--no-autopa"])
        self.assertEqual(InstallArgs(stages={"alps_display": True}).argv(), ["--alps-display"])
        self.assertEqual(InstallArgs(stages={"alps_display": False}).argv(), ["--no-alps-display"])
        both = InstallArgs(stages={"autopa": True, "alps_display": True}).argv()
        self.assertEqual(both, ["--autopa", "--alps-display"])

    def test_alps_flags_position(self):
        """Флаги ALPS-компонентов стоят после --skip-theme и до --skip-board (одинаковый порядок в golden)."""
        argv = InstallArgs(stages={"theme": False, "autopa": True, "alps_display": False},
                           skip_boards=["heads"]).argv()
        self.assertEqual(argv[argv.index("--skip-theme") + 1], "--autopa")
        self.assertEqual(argv[argv.index("--skip-theme") + 2], "--no-alps-display")
        self.assertEqual(argv[argv.index("--skip-theme") + 3], "--skip-board")

    def test_flash_only_disables_alps_extras(self):
        """«Прошить плату заново» явно выключает оба компонента - иначе унаследовал бы их включёнными."""
        argv = flash_only_args("alps", InstallArgs(main="octopus-pro-h723", alps="2")).argv()
        self.assertIn("--no-autopa", argv)
        self.assertIn("--no-alps-display", argv)


class TestRunStage(Sandbox):
    def setUp(self):
        super().setUp()
        i18n.set_lang("ru")
        self.app = MenuApp(FakeBackend())
        self.term = FakeTerm()
        self.backend = FakeBackend()

    def test_ok_capture(self):
        rec = []

        def flow(argv):
            rec.append(argv)
            ui.info("строка вывода для окна")
            return 0
        with mock.patch.dict(CALLS, {"install": flow}):
            res = run_stage(self.app, self.backend, self.term, "menu.inst.detect",
                            lambda: CALLS["install"](["--only-detect"]), capture=True)
        self.assertEqual(res.rc, 0)
        self.assertEqual(rec, [["--only-detect"]])
        self.assertEqual(self.term.events, ["suspend", "termios", "resume"])
        self.assertEqual(self.app.backend.calls[0][0], "msgbox")    # вывод в окно, не на экран
        self.assertIn("строка вывода для окна", self.app.backend.calls[0][1][1])
        self.assertNotIn("===", self.out.getvalue())                # заголовка на экране нет

    def test_vostok_error(self):
        def boom(argv):
            raise VostokError("нет диска")
        with mock.patch.dict(CALLS, {"install": boom}):
            res = run_stage(self.app, self.backend, self.term, "x", lambda: CALLS["install"]([]))
        self.assertEqual(res.rc, 1)
        self.assertIn("ОШИБКА: нет диска", res.text)

    def test_interrupted(self):
        def stop(argv):
            raise KeyboardInterrupt()
        with mock.patch.dict(CALLS, {"install": stop}):
            res = run_stage(self.app, self.backend, self.term, "x", lambda: CALLS["install"]([]))
        self.assertEqual(res.rc, 130)
        self.assertTrue(res.interrupted)
        self.assertEqual(self.app.backend.calls[0][1][0], "Прервано (Ctrl-C)")

    def test_unexpected_exception_traceback_in_window(self):
        def boom(argv):
            raise RuntimeError("падение")
        with mock.patch.dict(CALLS, {"install": boom}):
            res = run_stage(self.app, self.backend, self.term, "x", lambda: CALLS["install"]([]))
        self.assertEqual(res.rc, 1)
        self.assertIn("RuntimeError: падение", res.text)
        self.assertEqual(self.app.backend.calls[0][0], "msgbox")

    def test_ui_options_restored(self):
        saved = (ui.opts.yes, ui.opts.dry_run, ui.opts.log_file)
        with mock.patch.dict(CALLS, {"install": lambda argv: 0}):
            run_stage(self.app, self.backend, self.term, "x", lambda: CALLS["install"]([]))
        self.assertEqual((ui.opts.yes, ui.opts.dry_run, ui.opts.log_file), saved)

    def test_screen_output_captured_too(self):
        def flow(argv):
            ui.info("строка ui")
            from vostok.install import _echo
            _echo("строка _echo")
            return 0
        with mock.patch.dict(CALLS, {"install": flow}):
            res = run_stage(self.app, self.backend, self.term, "x", lambda: CALLS["install"]([]))
        self.assertIn("строка ui", res.text)
        self.assertIn("строка _echo", res.text)
        self.assertIn("строка ui", self.out.getvalue())     # живой вывод остался на экране

    def test_question_gets_stage_tail_and_title(self):
        """Критичный вопрос («Продолжить с этим планом?»): сначала прокручиваемое окно всего вывода
        этапа, затем окно да/нет с заголовком этапа и последними 5 строками вывода под вопросом."""
        def flow(argv):
            for i in range(8):
                ui.info("план %d" % i)
            self.assertTrue(ui.ask_yn("Продолжить с этим планом?", "y"))
            return 0
        backend = FakeBackend(answers=[True])
        shown = []
        real_textbox = self.app.backend.textbox

        def spy(title, path):
            with open(path, encoding="utf-8") as f:
                shown.append((title, f.read()))
            real_textbox(title, path)
        self.app.backend.textbox = spy
        with mock.patch.dict(CALLS, {"install": flow}):
            run_stage(self.app, backend, self.term, "menu.inst.wizard", lambda: CALLS["install"]([]))
        kinds = [c[0] for c in self.app.backend.calls]
        self.assertEqual(kinds, ["textbox", "msgbox"])       # вывод перед вопросом, затем итог этапа
        self.assertEqual(shown[0][0], "Вывод этапа перед вопросом")
        for i in range(8):                                    # весь план, не только хвост
            self.assertIn("план %d" % i, shown[0][1])
        self.assertEqual([c[0] for c in backend.calls], ["yesno"])
        title, text = backend.calls[0][1]
        self.assertEqual(title, "Установка VOSTOK (мастер)")
        self.assertEqual(text, "Продолжить с этим планом?\n\n··· последние строки вывода этапа ···\n"
                              "план 3\nплан 4\nплан 5\nплан 6\nплан 7")

    def test_plain_question_tail_only(self):
        """Обычный вопрос: заголовок этапа + последние строки вывода (stdout и stderr) под вопросом."""
        def flow(argv):
            ui.info("строка вывода 1")
            ui.warn("текст предупреждения")
            self.assertFalse(ui.ask_yn("Обычный вопрос?", "n"))
            return 0
        backend = FakeBackend(answers=[False])
        with mock.patch.dict(CALLS, {"install": flow}):
            run_stage(self.app, backend, self.term, "menu.fw.update", lambda: CALLS["install"]([]))
        self.assertEqual(backend.calls[0][0], "yesno")
        self.assertEqual(backend.calls[0][1][:2], (
            i18n.tr("menu.fw.update"),
            "Обычный вопрос?\n\n··· последние строки вывода этапа ···\nстрока вывода 1\nВНИМАНИЕ: текст предупреждения"))

    def test_pause_window_has_stage_title_only(self):
        """Пауза DFU: инструкции самодостаточны - окно получает только заголовок этапа."""
        def flow(argv):
            ui.info("шум")
            ui.pause_hw("Переведите плату в DFU и нажмите Enter.")
            return 0
        backend = FakeBackend()
        with mock.patch.dict(CALLS, {"install": flow}):
            run_stage(self.app, backend, self.term, "menu.inst.wizard", lambda: CALLS["install"]([]))
        self.assertEqual(backend.calls[0][:2], ("msgbox", ("Установка VOSTOK (мастер)",
                                                           "Переведите плату в DFU и нажмите Enter.")))

    def test_tee_output_captured(self):
        def flow(argv):
            sys.stdout.write("поток dfu-util\n")
            sys.stdout.flush()
            return 0
        with mock.patch.dict(CALLS, {"install": flow}):
            res = run_stage(self.app, self.backend, self.term, "x", lambda: CALLS["install"]([]))
        self.assertIn("поток dfu-util", res.text)

    def test_long_result_tail_first(self):
        """Длинный итог: последние строки показываются сверху, весь вывод - ниже под разделителем."""
        def flow(argv):
            for i in range(40):
                ui.info("строка %d" % i)
            return 0
        shown = []
        real_textbox = self.app.backend.textbox

        def spy(title, path):
            with open(path, encoding="utf-8") as f:
                shown.append(f.read())
            real_textbox(title, path)
        self.app.backend.textbox = spy
        with mock.patch.dict(CALLS, {"install": flow}):
            run_stage(self.app, self.backend, self.term, "x", lambda: CALLS["install"]([]))
        self.assertEqual(self.app.backend.calls[0][0], "textbox")
        text = shown[0]
        self.assertEqual(text.split("\n")[0], "строка 15")   # хвост (последние 25 строк) - сверху
        self.assertIn("начало вывода", text)                 # разделитель
        self.assertIn("\nстрока 0\n", text)                  # после разделителя - весь вывод с начала

    def test_ui_lang_env(self):
        """Язык меню - в VOSTOK_UI_LANG на время этапа (тема KlipperScreen пишет его в language);
        после этапа переменная снимается или возвращается прежней, в том числе при сбое этапа."""
        i18n.set_lang("en")
        self.addCleanup(i18n.set_lang, "ru")
        seen = []

        def flow(argv):
            seen.append(os.environ.get("VOSTOK_UI_LANG"))
            return 0

        def boom():
            raise RuntimeError("сбой этапа")

        with mock.patch.dict(os.environ):
            os.environ.pop("VOSTOK_UI_LANG", None)
            with mock.patch.dict(CALLS, {"install": flow}):
                run_stage(self.app, self.backend, self.term, "x", lambda: CALLS["install"]([]))
            self.assertEqual(seen, ["en"])
            self.assertNotIn("VOSTOK_UI_LANG", os.environ)
            os.environ["VOSTOK_UI_LANG"] = "ru"                      # чужое значение: вернуть на место
            with mock.patch.dict(CALLS, {"install": boom}):
                res = run_stage(self.app, self.backend, self.term, "x", lambda: CALLS["install"]([]))
            self.assertEqual((res.rc, os.environ["VOSTOK_UI_LANG"]), (1, "ru"))

    def test_ks_theme_gets_menu_lang(self):
        """Пункт «Тема KlipperScreen» (настоящая команда, песочница): язык меню попадает в KlipperScreen.conf."""
        ks = self.home / "KlipperScreen"
        (ks / "styles" / "material-dark" / "images").mkdir(parents=True)
        (ks / "styles" / "material-dark" / "images" / "a.svg").write_text("<svg/>", encoding="utf-8")
        for lang in ("en", "ru"):
            (ks / "ks_includes" / "locales" / lang).mkdir(parents=True)
        conf = self.pd / "config" / "KlipperScreen.conf"
        conf.write_text("[main]\ntheme = material-dark\n", encoding="utf-8")
        self.addCleanup(i18n.set_lang, "ru")
        with mock.patch.dict(os.environ, {"HOME": str(self.home), "PRINTER_DATA": str(self.pd), "KS_DIR": str(ks),
                                          "FONT_DIR": str(self.tmp / "fonts")}), \
                mock.patch("shutil.which", return_value=None):       # без настоящего fc-cache
            os.environ.pop("VOSTOK_UI_LANG", None)
            for lang in ("en", "ru"):
                i18n.set_lang(lang)
                res = run_stage(self.app, self.backend, self.term, "x", lambda: CALLS["ks-theme"](["-y"]))
                self.assertEqual(res.rc, 0)
                text = conf.read_text(encoding="utf-8")
                self.assertIn("\nlanguage = %s\n" % lang, text)
                self.assertIn("font_size = small", text)
        self.assertNotIn("VOSTOK_UI_LANG", os.environ)


class TestVostokProg(Sandbox):
    def test_set_and_restore(self):
        facts = Facts.from_environ({"HOME": str(self.home)})
        saved = os.environ.get("VOSTOK_PROG")
        try:
            with vostok_prog(facts, "install_fluidd_button.sh"):
                self.assertEqual(os.environ["VOSTOK_PROG"],
                                 os.path.join(facts.install_dir, "install_fluidd_button.sh"))
            self.assertEqual(os.environ.get("VOSTOK_PROG"), saved)
        finally:
            if saved is None:
                os.environ.pop("VOSTOK_PROG", None)


class TestStatuses(Sandbox):
    def make_facts(self):
        return Facts.from_environ({"HOME": str(self.home), "PRINTER_DATA": str(self.pd),
                                   "DEVICES_FILE": str(self.tmp / "devices.tsv"),
                                   "STATE_FILE": str(self.tmp / "flashed.tsv")})

    def test_diag_mcus_ignores_moonraker(self):
        """«Подключённые MCU» передаёт --ignore-moonraker: экран должен работать без Moonraker."""
        from vostok.menu import diag
        from tests.fakes import REG
        app = MenuApp(FakeBackend())
        captured = []
        with mock.patch.dict(CALLS, {"update": captured.append}):
            diag.Diagnostics(app, REG, self.make_facts(), FakeTerm(), app.backend).mcus()
        self.assertEqual(captured[0], ["--list", "--ignore-moonraker"])

    def test_restart_klipper_failure_is_friendly(self):
        """Сбой restart даёт sv.restart.fail (код 1), а не CommandError с техническим текстом."""
        import subprocess as sp
        from vostok.menu import app as app_mod
        rn = FakeRunner()

        def run(cmd, **kw):
            return sp.CompletedProcess(list(cmd), kw.get("_rc", 1), "", "")
        rn.run = run
        rn.sudo = lambda cmd, **kw: rn.run(cmd, **kw)
        with mock.patch.object(app_mod, "Runner", return_value=rn):
            self.assertEqual(app_mod._restart_klipper(), 1)
        self.assertIn("не удалось перезапустить", self.text())
        rn2 = FakeRunner()

        def run_ok(cmd, **kw):
            return sp.CompletedProcess(list(cmd), 0, "", "")
        rn2.run = run_ok
        rn2.sudo = lambda cmd, **kw: rn2.run(cmd, **kw)
        with mock.patch.object(app_mod, "Runner", return_value=rn2):
            self.assertEqual(app_mod._restart_klipper(), 0)
        self.assertIn("klipper перезапущен", self.text())

    def test_install_status(self):
        f = self.make_facts()
        self.assertEqual(actions.status_install(f), i18n.tr("st.none"))
        os.makedirs(os.path.join(self.home, "klipper", ".git"))
        (self.pd / "config" / "printer.cfg").write_text("[include printer_base.cfg]\n")
        self.assertEqual(actions.status_install(f), i18n.tr("st.partial"))
        os.makedirs(os.path.join(self.home, "fluidd"))
        (self.home / "fluidd" / "config.json").write_text("{}")
        with open(f.devices_file, "w", encoding="utf-8") as fh:
            fh.write("serial\tcfg\tusb\n")
        self.assertEqual(actions.status_install(f), i18n.tr("st.installed"))

    def test_devices_and_themes(self):
        f = self.make_facts()
        self.assertEqual(actions.status_devices(f), i18n.tr("st.nofile"))
        with open(f.devices_file, "w", encoding="utf-8") as fh:
            fh.write("a\tb\tusb\nc\td\tcan\n")
        self.assertEqual(actions.status_devices(f), i18n.tr("st.entries", n=2))
        # статус темы - «установлена/не установлена», а не «printer.cfg есть/нет»
        self.assertEqual(actions.status_fluidd_theme(f), i18n.tr("st.theme_no"))
        self.assertEqual(actions.status_ks_theme(f), i18n.tr("st.theme_no"))
        os.makedirs(self.pd / "config" / ".fluidd-theme")
        (self.pd / "config" / ".fluidd-theme" / "custom.css").write_text("/* x */")
        self.assertEqual(actions.status_fluidd_theme(f), i18n.tr("st.theme_yes"))
        os.makedirs(self.home / "KlipperScreen" / "styles" / "vostok")
        self.assertEqual(actions.status_ks_theme(f), i18n.tr("st.theme_yes"))
        with mock.patch.object(actions, "BUTTON_UNIT", str(self.tmp / "mcu-update.service")):
            self.assertEqual(actions.status_button(f), i18n.tr("st.theme_no"))
            (self.tmp / "mcu-update.service").write_text("[Unit]\n")
            self.assertEqual(actions.status_button(f), i18n.tr("st.theme_yes"))

    def test_klipper_version_and_printing(self):
        f = self.make_facts()
        self.assertEqual(actions.klipper_version(f, FakeRunner()), "")   # нет ~/klipper/.git
        os.makedirs(os.path.join(self.home, "klipper", ".git"))
        rn = FakeRunner().on(("git", "-C", mock.ANY, "describe", "--tags", "--always"),
                             out="v0.12.0-9\n")
        self.assertEqual(actions.klipper_version(f, rn), "v0.12.0-9")
        with mock.patch.object(actions.urllib.request, "urlopen", side_effect=OSError("нет")):
            self.assertFalse(actions.printing_now(f))

    def test_mcu_update_active(self):
        f = self.make_facts()
        rn = FakeRunner(default_rc=0)
        with mock.patch.object(actions, "Runner", return_value=rn):
            self.assertTrue(actions.mcu_update_active())
        rn = FakeRunner(default_rc=1)
        with mock.patch.object(actions, "Runner", return_value=rn):
            self.assertFalse(actions.mcu_update_active())

    def test_alps_present(self):
        f = self.make_facts()
        cfg = self.pd / "config" / "printer.cfg"
        self.assertFalse(actions.alps_present(f))                       # printer.cfg нет
        cfg.write_text("[mcu]\nserial: /dev/ttyUSB0\n", encoding="utf-8")
        self.assertFalse(actions.alps_present(f))                       # только главная плата
        cfg.write_text("[mcu]\nserial: /dev/ttyUSB0\n[mcu alps]\nserial: /dev/ttyUSB1\n",
                       encoding="utf-8")
        self.assertTrue(actions.alps_present(f))                        # [mcu alps]
        cfg.write_text("[mcu]\nserial: /dev/ttyUSB0\n[mcu alps_t1]\nserial: /dev/ttyUSB1\n",
                       encoding="utf-8")
        self.assertTrue(actions.alps_present(f))                        # второй датчик - тоже ALPS
        with mock.patch.object(actions.cfgfile, "list_mcus", side_effect=OSError("битый файл")):
            self.assertFalse(actions.alps_present(f))                   # ошибка чтения - False

    def test_status_autopa(self):
        f = self.make_facts()
        cfg = self.pd / "config" / "printer.cfg"
        cfg.write_text("[mcu]\nserial: /dev/ttyUSB0\n", encoding="utf-8")
        self.assertEqual(actions.status_autopa(f), i18n.tr("st.none"))   # нет ни симлинка, ни секции
        extras = self.home / "klipper" / "klippy" / "extras"
        extras.mkdir(parents=True)
        os.symlink(str(self.tmp / "autopa"), str(extras / "autopa"))     # симлинк (даже битый) - уже частично
        self.assertEqual(actions.status_autopa(f), i18n.tr("st.partial"))
        with open(cfg, "a", encoding="utf-8") as fh:
            fh.write("[autopa]\n")
        self.assertEqual(actions.status_autopa(f), i18n.tr("st.installed"))
        os.unlink(str(extras / "autopa"))
        self.assertEqual(actions.status_autopa(f), i18n.tr("st.partial"))   # секция без модуля

    def test_status_alps_display(self):
        f = self.make_facts()
        cfg = self.pd / "config" / "printer.cfg"
        cfg.write_text("[mcu alps]\nserial: /dev/ttyUSB1\n", encoding="utf-8")
        self.assertEqual(actions.status_alps_display(f), i18n.tr("st.disabled"))
        cfg.write_text("[mcu alps]\nserial: /dev/ttyUSB1\n[include alps_display.cfg]\n", encoding="utf-8")
        self.assertEqual(actions.status_alps_display(f), i18n.tr("st.enabled"))
        cfg.write_text("[mcu alps]\nserial: /dev/ttyUSB1\n#[include alps_display.cfg]\n", encoding="utf-8")
        self.assertEqual(actions.status_alps_display(f), i18n.tr("st.disabled"))  # закомментирован
        # настроено вручную: обёртка с sensor_type load_cell_sensor (в printer.cfg или include)
        cfg.write_text("[mcu alps]\nserial: /dev/ttyUSB1\n"
                       "[temperature_sensor alps_t0]\nsensor_type: load_cell_sensor\nload_cell: alps_t0\n",
                       encoding="utf-8")
        self.assertEqual(actions.status_alps_display(f), i18n.tr("st.enabled"))
        # обычная temperature_sensor - не показания
        cfg.write_text("[mcu alps]\nserial: /dev/ttyUSB1\n"
                       "[temperature_sensor alps_t0]\nsensor_type: temperature_mcu\n", encoding="utf-8")
        self.assertEqual(actions.status_alps_display(f), i18n.tr("st.disabled"))

    def test_status_alps_calibration(self):
        """Статус калибровки из статусов load_cell (Moonraker - заглушка)."""
        import urllib.parse

        class FakeCalMoon:
            def __init__(self, statuses, alive=True):
                self.statuses = statuses
                self.alive = alive

            def status(self, path):
                if not self.alive:
                    return None
                if path.startswith("/printer/objects/query?"):
                    keys = [urllib.parse.unquote(k) for k in path.split("?", 1)[1].split("&") if k]
                    return {k: self.statuses.get(k, {}) for k in keys}
                return {}

        def cell(calibrated):
            return {"is_calibrated": calibrated, "counts_per_gram": 138.0,
                    "reference_tare_counts": -316445}

        f = self.make_facts()
        cfg = self.pd / "config" / "printer.cfg"
        cfg.write_text("[mcu alps]\nserial: /dev/ttyUSB1\n[include alps_display.cfg]\n", encoding="utf-8")
        (self.pd / "config" / "alps_display.cfg").write_text(
            "[load_cell alps_t0]\nsensor_type: ads131m02\n"
            "[load_cell alps_t1]\nsensor_type: ads131m02\n", encoding="utf-8")
        both = {"load_cell alps_t0": cell(True), "load_cell alps_t1": cell(True)}
        one = {"load_cell alps_t0": cell(True), "load_cell alps_t1": cell(False)}
        none = {"load_cell alps_t0": cell(False), "load_cell alps_t1": cell(False)}
        for statuses, expected in ((both, "st.alpscal.ok"), (one, "st.alpscal.ok"),
                                   (none, "st.alpscal.none")):
            with mock.patch.object(actions.update, "Moonraker",
                                   lambda url, timeout=1, s=statuses: FakeCalMoon(s)):
                got = actions.status_alps_calibration(f)
            if expected == "st.alpscal.ok":
                n = 2 if statuses is both else 1
                self.assertEqual(got, i18n.tr(expected, n=n, m=2))
            else:
                self.assertEqual(got, i18n.tr(expected))
        # Moonraker не отвечает - неизвестно; секций датчиков нет - тоже
        with mock.patch.object(actions.update, "Moonraker",
                               lambda url, timeout=1: FakeCalMoon({}, alive=False)):
            self.assertEqual(actions.status_alps_calibration(f), i18n.tr("c.unknown"))
        cfg.write_text("[mcu alps]\nserial: /dev/ttyUSB1\n", encoding="utf-8")
        self.assertEqual(actions.status_alps_calibration(f), i18n.tr("c.unknown"))


if __name__ == "__main__":
    unittest.main()
