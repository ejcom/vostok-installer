"""Тесты vostok.system.Runner: dry-run, журнал, capture/tee, systemctl и sudo через заглушки в PATH."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from vostok import VostokError, system, ui  # noqa: E402


class SystemTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.log = self.dir / "run.log"
        ui.set_options(log_file=self.log)
        self.addCleanup(ui.set_options)
        self.bin = self.dir / "bin"
        self.bin.mkdir()

    def stub(self, name, body):
        p = self.bin / name
        p.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        p.chmod(0o755)

    @contextlib.contextmanager
    def path(self):
        with mock.patch.dict(os.environ, {"PATH": "%s:%s" % (self.bin, os.environ["PATH"])}):
            yield

    def out(self, fn, *a, **kw):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            res = fn(*a, **kw)
        return res, buf.getvalue()

    def log_lines(self):
        return [ln[20:] for ln in self.log.read_text(encoding="utf-8").splitlines()]

    def test_dry_run_prints_and_does_not_run(self):
        marker = self.dir / "marker"
        r = system.Runner(dry_run=True)
        cp, out = self.out(r.run, ["touch", str(marker)])
        self.assertEqual((cp.returncode, cp.stdout), (0, ""))
        self.assertEqual(out, "[dry-run] touch %s\n" % marker)
        self.assertFalse(marker.exists())
        cp, out = self.out(r.sudo, ["systemctl", "restart", "klipper"])
        self.assertEqual(out, "[dry-run] sudo systemctl restart klipper\n")
        self.assertEqual(self.out(r.capture, ["echo", "x"])[0], "")
        self.assertNotIn("$ touch", "\n".join(self.log_lines()))  # в dry-run строка журнала - обычный info

    def test_dry_run_from_ui_options(self):
        r = system.Runner()
        ui.set_options(dry_run=True, log_file=self.log)
        self.assertEqual(self.out(r.run, ["echo", "a b"])[1], "[dry-run] echo a b\n")
        ui.set_options(dry_run=False, log_file=self.log)
        self.assertEqual(r.run(["true"]).returncode, 0)

    def test_run_logs_command(self):
        r = system.Runner(dry_run=False)
        r.run(["true"])
        r.run("echo hi", capture=True)
        self.assertEqual(self.log_lines(), ["$ true", "$ echo hi"])

    def test_capture(self):
        r = system.Runner(dry_run=False)
        self.assertEqual(r.capture(["printf", "a\nb\n\n"]), "a\nb")
        cp = r.run(["echo", "x"], capture=True)
        self.assertEqual(cp.stdout, "x\n")

    def test_check_raises(self):
        r = system.Runner(dry_run=False)
        with self.assertRaises(system.CommandError) as cm:
            r.run(["sh", "-c", "echo out; exit 3"], capture=True)
        self.assertEqual(cm.exception.returncode, 3)
        self.assertEqual(cm.exception.stdout, "out\n")
        self.assertIn("кодом 3", str(cm.exception))
        self.assertIsInstance(cm.exception, VostokError)
        self.assertEqual(r.run(["false"], check=False).returncode, 1)

    def test_missing_command(self):
        r = system.Runner(dry_run=False)
        self.assertEqual(r.run(["definitely-not-a-command-xyz"], check=False).returncode, 127)
        with self.assertRaises(system.CommandError):
            r.run(["definitely-not-a-command-xyz"])

    def test_env_and_cwd(self):
        r = system.Runner(dry_run=False)
        self.assertEqual(r.capture(["sh", "-c", "echo $VOSTOK_T"], env={"VOSTOK_T": "42"}), "42")
        self.assertEqual(r.capture(["pwd"], cwd=str(self.dir)), os.path.realpath(str(self.dir)))
        self.assertNotIn("VOSTOK_T", os.environ)

    def test_tee(self):
        r = system.Runner(dry_run=False)
        cp, out = self.out(r.run, ["sh", "-c", "echo одна; echo две >&2"], tee=True, capture=True)
        self.assertEqual(out, "одна\nдве\n")
        self.assertEqual(cp.stdout, "одна\nдве\n")
        self.assertEqual(self.log_lines(), ["$ sh -c echo одна; echo две >&2", "одна", "две"])
        with self.assertRaises(system.CommandError):
            self.out(r.run, ["sh", "-c", "echo x; exit 2"], tee=True)

    def test_tee_log_without_ansi(self):
        """Сторонние скрипты красят вывод безусловно (KlipperScreen-install.sh): на экране цвет остаётся,
        в журнале - чистый текст (живой прогон 2026-12-02: «[0;32mInstalled X[0m» в vostok_install.log)."""
        r = system.Runner(dry_run=False)
        cp, out = self.out(r.run, ["sh", "-c", r"printf '\033[0;32mInstalled X\033[0m\n'"], tee=True, capture=True)
        self.assertEqual(out, "\x1b[0;32mInstalled X\x1b[0m\n")
        self.assertEqual(cp.stdout, "\x1b[0;32mInstalled X\x1b[0m\n")
        self.assertEqual(self.log_lines()[-1], "Installed X")

    def test_with_timeout_helper(self):
        self.assertEqual(system.with_timeout(["dfu-util", "-l"], 30),
                         ["timeout", "-k", str(system.KILL_AFTER), "30", "dfu-util", "-l"])
        self.assertEqual(system.TIMEOUT_RC, 124)

    def test_tee_returns_even_if_grandchild_holds_pipe(self):
        # потомок завершается, а его фоновый внук держит stdout: возврат не должен ждать EOF
        pidfile = self.dir / "pid"
        self.stub("holder", 'sleep 4 & echo $! > "%s"; exit 0' % pidfile)
        r = system.Runner(dry_run=False)
        t0 = time.monotonic()
        with self.path():
            cp, _ = self.out(r.run, ["holder"], tee=True, check=False)
        elapsed = time.monotonic() - t0
        self.assertEqual(cp.returncode, 0)
        self.assertLess(elapsed, 3)
        pid = int(pidfile.read_text().strip())
        self.addCleanup(self._kill, pid)

    def test_tee_timeout_backstop(self):
        # нет обёртки timeout: предел в Runner всё равно возвращает управление и гасит потомка
        r = system.Runner(dry_run=False)
        t0 = time.monotonic()
        cp, _ = self.out(r.run, ["sleep", "60"], tee=True, check=False, timeout=1)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertEqual(cp.returncode, system.TIMEOUT_RC)
        self.assertIn("превышено время ожидания (1 с)", "\n".join(self.log_lines()))

    def test_with_timeout_kills_group_despite_trap(self):
        # обёртка timeout: TERM пойман потомком, но фоновый внук его не ловит и умирает от того же TERM
        pidfile = self.dir / "pid"
        self.stub("stubborn", 'trap "" TERM; sleep 60 & echo $! > "%s"; wait' % pidfile)
        r = system.Runner(dry_run=False)
        t0 = time.monotonic()
        with self.path(), mock.patch.object(system, "KILL_AFTER", 1):
            cp, _ = self.out(r.run, system.with_timeout(["stubborn"], 2), tee=True, check=False)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertIn(cp.returncode, (124, 137, 143, -9))    # -9: timeout сам в группе и получает SIGKILL
        pid = int(pidfile.read_text().strip())
        self.addCleanup(self._kill, pid)
        time.sleep(1.5)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)                      # внук убит вместе с группой

    def test_tee_interrupt_terminates_child(self):
        # исключение в главном потоке (Ctrl+C): потомок получает TERM, вызов не виснет
        pidfile = self.dir / "pid"
        self.stub("sleeper", 'sleep 60 & echo $! > "%s"; wait' % pidfile)
        r = system.Runner(dry_run=False)
        procs = []

        def boom(self_, timeout=None):
            time.sleep(0.3)                          # дать потомку запуститься и записать pid
            procs.append(self_)
            raise KeyboardInterrupt

        t0 = time.monotonic()
        with self.path(), mock.patch.object(system.subprocess.Popen, "wait", boom):
            with self.assertRaises(KeyboardInterrupt):
                self.out(r.run, ["sleeper"], tee=True)
        self.assertLess(time.monotonic() - t0, 5)
        for _ in range(40):                          # pidfile мог ещё не быть записан
            if pidfile.exists():
                break
            time.sleep(0.05)
        pid = int(pidfile.read_text().strip())
        self.addCleanup(self._kill, pid)
        self.assertEqual(procs[0].wait(), -15)       # потомку отправлен TERM из обработчика

    def _kill(self, pid):
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            pass

    def test_sudo_prefix(self):
        self.stub("sudo", 'echo "sudo $*" >> "%s"' % (self.dir / "calls"))
        r = system.Runner(dry_run=False)
        with self.path():
            r.sudo(["apt-get", "update"])
        self.assertEqual((self.dir / "calls").read_text(encoding="utf-8"), "sudo apt-get update\n")

    def test_systemctl(self):
        calls = self.dir / "calls"
        self.stub("systemctl", 'echo "systemctl $*" >> "%s"; [ -n "$SYSTEMCTL_OK" ]' % calls)
        self.stub("sudo", 'echo "sudo $*" >> "%s"; [ "$1" = "-n" ] && shift; shift; exit 0' % calls)
        r = system.Runner(dry_run=False)
        with self.path():
            with mock.patch.dict(os.environ, {"SYSTEMCTL_OK": "1"}):
                self.assertTrue(r.systemctl("stop", "klipper.service"))
            lines = calls.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines, ["systemctl --no-ask-password stop klipper.service"])
            calls.unlink()
            with mock.patch.dict(os.environ, {"SYSTEMCTL_OK": ""}):
                with mock.patch.object(sys.stdin, "isatty", return_value=False, create=True):
                    self.assertTrue(r.systemctl("start", "klipper.service"))
            lines = calls.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], "systemctl --no-ask-password start klipper.service")
            self.assertEqual(lines[1], "sudo -n systemctl start klipper.service")

    def test_systemctl_dry_run(self):
        r = system.Runner(dry_run=True)
        res, out = self.out(r.systemctl, "stop", "klipper")
        self.assertTrue(res)
        self.assertEqual(out, "[dry-run] systemctl stop klipper\n")

    def test_can_manage_services(self):
        self.stub("pkcheck", "exit 1")
        self.stub("sudo", "exit 1")
        with self.path():
            self.assertFalse(system.can_manage_services())
            self.stub("sudo", "exit 0")
            self.assertTrue(system.can_manage_services())
            self.assertFalse(system.can_manage_services(allow_sudo=False))
            self.stub("pkcheck", "exit 0")
            self.assertTrue(system.can_manage_services(allow_sudo=False))

    def test_sudo_keepalive(self):
        calls = self.dir / "calls"
        self.stub("sudo", 'echo "sudo $*" >> "%s"' % calls)
        r = system.Runner(dry_run=False)
        with self.path():
            with contextlib.redirect_stdout(io.StringIO()) as out:
                with r.sudo_keepalive():
                    pass
            self.assertIn("Потребуется пароль sudo", out.getvalue())
            self.assertEqual(calls.read_text(encoding="utf-8"), "sudo -v\n")
            calls.unlink()
            with r.sudo_keepalive(enabled=False):
                pass
            self.assertFalse(calls.exists())
            self.stub("sudo", "exit 1")
            with self.assertRaises(VostokError) as cm:
                with contextlib.redirect_stdout(io.StringIO()):
                    with r.sudo_keepalive():
                        pass
            self.assertEqual(str(cm.exception), "нет прав sudo")

    def test_sudo_keepalive_dry_run_and_missing(self):
        self.stub("sudo", "exit 1")
        with self.path():
            with system.Runner(dry_run=True).sudo_keepalive():
                pass
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            for r in (system.Runner(dry_run=False), system.Runner(dry_run=True)):   # L1: проверка и в dry-run
                (self.bin / "sudo").rename(self.bin / "sudo.off")
                self.addCleanup(lambda: (self.bin / "sudo.off").rename(self.bin / "sudo")
                                if (self.bin / "sudo.off").exists() else None)
                with self.assertRaises(VostokError) as cm:
                    with r.sudo_keepalive():
                        pass
                self.assertEqual(str(cm.exception), "нет sudo")
                (self.bin / "sudo.off").rename(self.bin / "sudo")

    def test_run_quiet_stdout_file_readonly(self):
        self.stub("noisy", 'echo out; echo err >&2; exit 3')
        r = system.Runner(dry_run=False)
        with self.path():
            cp, = [r.run(["noisy"], quiet=True, capture=True, check=False)]
            self.assertEqual((cp.returncode, cp.stdout), (3, "out\n"))
            f = self.dir / "o.log"
            self.assertEqual(r.run(["noisy"], check=False, stdout_file=f).returncode, 3)
            self.assertEqual(f.read_text(), "out\nerr\n")
            r.run(["noisy"], check=False, stdout_file=f, append=True)
            self.assertEqual(f.read_text(), "out\nerr\nout\nerr\n")
            self.assertEqual(r.run(["no-such-cmd-xyz"], check=False, stdout_file=f).returncode, 127)
            self.assertIn("no-such-cmd-xyz", f.read_text())
            # dry-run: обычная команда только печатается, readonly выполняется
            d = system.Runner(dry_run=True)
            cp, out = self.out(d.run, ["noisy"], capture=True, check=False)
            self.assertEqual((cp.returncode, out), (0, "[dry-run] noisy\n"))
            cp, out = self.out(d.run, ["noisy"], capture=True, check=False, quiet=True, readonly=True)
            self.assertEqual((cp.returncode, cp.stdout, out), (3, "out\n", ""))
            marker = self.dir / "m"
            self.out(d.run, ["touch", str(marker)], stdout_file=self.dir / "x.log")
            self.assertFalse(marker.exists() or (self.dir / "x.log").exists())

    def test_stdin_devnull(self):
        """stdin_devnull: stdin потомка в /dev/null во всех трёх ветках запуска (внешний install.sh
        autopa при tty-stdin задаёт свои вопросы read -p)."""
        r = system.Runner(dry_run=False)
        with mock.patch.object(system.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as m:
            r.run(["true"])
            self.assertIsNone(m.call_args.kwargs.get("stdin"))
            r.run(["true"], stdin_devnull=True)
            self.assertEqual(m.call_args.kwargs.get("stdin"), subprocess.DEVNULL)
            r.run(["true"], stdin_devnull=True, stdout_file=self.dir / "o.log")
            self.assertEqual(m.call_args.kwargs.get("stdin"), subprocess.DEVNULL)
        with mock.patch.object(system.subprocess, "Popen", return_value=self._fake_proc()) as mp:
            r.run(["true"], tee=True)
            self.assertIsNone(mp.call_args.kwargs.get("stdin"))
            r.run(["true"], tee=True, stdin_devnull=True)
            self.assertEqual(mp.call_args.kwargs.get("stdin"), subprocess.DEVNULL)

    @staticmethod
    def _fake_proc():
        proc = mock.Mock()
        proc.stdout = io.StringIO()
        proc.wait.return_value = 0
        return proc


if __name__ == "__main__":
    unittest.main()
