"""Запуск внешних команд: единственное место с subprocess. Dry-run реализован один раз."""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
import threading
from contextlib import contextmanager
from typing import Iterator, List, Mapping, Optional, Sequence, Union

from . import VostokError, ui

Cmd = Union[str, Sequence[str]]

TIMEOUT_RC = 124     # код возврата timeout(1) при истечении времени; наш признак «не дождались»
KILL_AFTER = 15      # сколько секунд timeout ждёт после TERM перед SIGKILL (timeout -k)


def with_timeout(argv: Sequence[str], seconds: float) -> List[str]:
    """Обернуть команду в ``timeout -k KILL_AFTER N``: по истечении N секунд группа процессов
    получает TERM, затем SIGKILL. Оборачивать внешние прошивщики (dfu-util, flashtool), чтобы
    зависание платы/порта превращалось в код TIMEOUT_RC, а не в вечное ожидание."""
    return ["timeout", "-k", str(KILL_AFTER), str(int(seconds))] + [str(a) for a in argv]


class CommandError(VostokError):
    """Команда завершилась с ненулевым кодом (check=True)."""

    def __init__(self, cmd: str, returncode: int, stdout: str = "") -> None:
        super().__init__("команда завершилась с кодом %d: %s" % (returncode, cmd))
        self.cmd = cmd
        self.returncode = returncode
        self.stdout = stdout


class Runner:
    """Запуск команд с учётом --dry-run и журнала.

    dry_run=None - брать значение из ui.opts.dry_run в момент вызова.
    """

    def __init__(self, dry_run: Optional[bool] = None) -> None:
        self._dry_run = dry_run

    @property
    def dry_run(self) -> bool:
        return ui.opts.dry_run if self._dry_run is None else self._dry_run

    def run(self, cmd: Cmd, *, sudo: bool = False, check: bool = True, capture: bool = False,
            tee: bool = False, env: Optional[Mapping[str, str]] = None, cwd: Optional[str] = None,
            timeout: Optional[float] = None, quiet: bool = False, stdout_file=None, append: bool = False,
            readonly: bool = False, stdin_devnull: bool = False) -> "subprocess.CompletedProcess[str]":
        """Выполнить команду. Dry-run: печатает ``[dry-run] <команда>`` и возвращает код 0 (stdout пустой);
        иначе пишет в журнал ``$ <команда>``. sudo - добавить ``sudo`` в начало. capture - собрать stdout
        в результат (text; stderr остаётся на экране, как у ``$(...)``). tee - выводить на экран (stdout+stderr)
        и дописывать вывод в журнал; вместе с capture вывод попадает и в результат. check - при коде != 0
        CommandError. env дополняет окружение процесса. stdin_devnull - stdin потомка в /dev/null
        (внешние скрипты, которые при tty-stdin задают свои вопросы: install.sh autopa).

        quiet - stderr в /dev/null (``2>/dev/null``), в журнал строка команды не пишется.
        stdout_file - stdout и stderr команды в файл (``>файл 2>&1``; append - дописывать); нет программы -
        код 127 и текст ошибки в файле. readonly - запрос состояния: команда выполняется и в dry-run, без
        строки ``[dry-run]`` (для ``git rev-parse``, ``ip link show``, ``lsusb`` и т. п.).
        timeout - предел ожидания в секундах; истёк - код TIMEOUT_RC (124). Долгие команды (dfu-util,
        flashtool) оборачивать в with_timeout() - он убивает группу процессов; timeout здесь лишь
        гарантия возврата Runner'а."""
        argv: List[str] = shlex.split(cmd) if isinstance(cmd, str) else [str(a) for a in cmd]
        if sudo:
            argv = ["sudo"] + argv
        text = " ".join(argv)
        if self.dry_run and not readonly:
            ui.info("[dry-run] " + text)
            return subprocess.CompletedProcess(argv, 0, "", "")
        if not quiet:
            ui.log("$ " + text)
        penv = None
        if env is not None:
            penv = dict(os.environ)
            penv.update(env)
        try:
            if tee:
                cp = self._run_tee(argv, penv, cwd, timeout, stdin_devnull)
            elif stdout_file is not None:
                os.makedirs(os.path.dirname(os.path.abspath(str(stdout_file))), exist_ok=True)
                with open(stdout_file, "ab" if append else "wb") as f:
                    try:
                        rc = subprocess.run(argv, env=penv, cwd=cwd, timeout=timeout, stdout=f,
                                            stderr=subprocess.STDOUT,
                                            stdin=subprocess.DEVNULL if stdin_devnull else None).returncode
                    except subprocess.TimeoutExpired:
                        rc = TIMEOUT_RC
                    except OSError as e:
                        f.write(("%s: %s\n" % (argv[0], e)).encode("utf-8"))
                        rc = 127
                cp = subprocess.CompletedProcess(argv, rc, "", "")
            else:
                try:
                    cp = subprocess.run(argv, env=penv, cwd=cwd, timeout=timeout, universal_newlines=True,
                                        stdout=subprocess.PIPE if capture else None,
                                        stderr=subprocess.DEVNULL if quiet else None,
                                        stdin=subprocess.DEVNULL if stdin_devnull else None)
                except subprocess.TimeoutExpired:
                    ui.log("превышено время ожидания (%s с): %s" % (timeout, text))
                    cp = subprocess.CompletedProcess(argv, TIMEOUT_RC, "", "")
        except FileNotFoundError:
            cp = subprocess.CompletedProcess(argv, 127, "", "")
        if check and cp.returncode != 0:
            raise CommandError(text, cp.returncode, cp.stdout or "")
        return cp

    @staticmethod
    def _run_tee(argv, penv, cwd, timeout, stdin_devnull: bool = False) -> "subprocess.CompletedProcess[str]":
        """Вывод команды на экран и в журнал. Чтение - в отдельном потоке, ожидание - с пределом
        timeout: сейчас цикл чтения кончается только по EOF, и потомок, чей внук держит stdout
        (сирота после сбоя группы), вечно оставал бы возврат. Долгие команды оборачивать в
        with_timeout() - он посылает TERM/SIGKILL всей группе; ``timeout`` здесь лишь backstop.
        Исключение в главном потоке (например Ctrl+C): TERM потомку (sudo релеит его в группу,
        python не может послать сигнал root-процессам напрямую) и проброс."""
        proc = subprocess.Popen(argv, env=penv, cwd=cwd, universal_newlines=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL if stdin_devnull else None)
        lines: List[str] = []

        def pump() -> None:
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    lines.append(line)
                    sys.stdout.write(line)
                    sys.stdout.flush()
                    ui.log(line.rstrip("\n"))
            except (OSError, ValueError):
                pass                          # stdout закрыт в finally, пока поток дочитывает

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            ui.log("превышено время ожидания (%s с): %s" % (timeout, " ".join(argv)))
            try:
                proc.terminate()
            except (OSError, PermissionError):
                pass
            rc = TIMEOUT_RC
        except BaseException:
            try:
                proc.terminate()
            except (OSError, PermissionError):
                pass
            raise
        finally:
            reader.join(2)
            # close() берёт тот же lock, что и read() в pump: пока читатель висит в read
            # (внук-сирота держит пайп), закрытие блокирует - тогда fd закроется при GC
            if proc.stdout and not reader.is_alive():
                proc.stdout.close()
        return subprocess.CompletedProcess(argv, rc, "".join(lines), "")

    def sudo(self, cmd: Cmd, **kw) -> "subprocess.CompletedProcess[str]":
        """run(cmd, sudo=True, ...)."""
        return self.run(cmd, sudo=True, **kw)

    def capture(self, cmd: Cmd, **kw) -> str:
        """stdout команды без завершающего перевода строки; код возврата не проверяется (check=False по умолчанию).
        В dry-run команда не выполняется (пустая строка)."""
        kw.setdefault("check", False)
        cp = self.run(cmd, capture=True, **kw)
        return (cp.stdout or "").rstrip("\n")

    def systemctl(self, action: str, unit: str) -> bool:
        """``systemctl --no-ask-password <action> <unit>`` (polkit), при неудаче sudo (``sudo -n`` без терминала).
        True - успех. Как sctl из update_klipper_mcu.sh; в dry-run только печатает."""
        if self.dry_run:
            ui.info("[dry-run] systemctl %s %s" % (action, unit))
            return True
        try:
            cp = subprocess.run(["systemctl", "--no-ask-password", action, unit],
                                stderr=subprocess.DEVNULL)
            if cp.returncode == 0:
                return True
        except FileNotFoundError:
            pass
        sudo = ["sudo"] if sys.stdin.isatty() else ["sudo", "-n"]
        return self.run(sudo + ["systemctl", action, unit], check=False).returncode == 0

    @contextmanager
    def sudo_keepalive(self, enabled: bool = True) -> Iterator[None]:
        """Проверить наличие sudo (всегда, как ``command -v sudo || die`` в bash), затем один раз запросить пароль
        (``sudo -v``) и поддерживать его фоновым потоком (каждые 50 с). В dry-run или enabled=False пароль не
        запрашивается. Нет sudo/прав - VostokError."""
        if not any(os.access(os.path.join(d, "sudo"), os.X_OK) for d in os.environ.get("PATH", "").split(":")):
            raise VostokError("нет sudo")
        if not enabled or self.dry_run:
            yield
            return
        ui.info("Потребуется пароль sudo (запрашивается один раз).")
        if subprocess.run(["sudo", "-v"]).returncode != 0:
            raise VostokError("нет прав sudo")
        stop = threading.Event()

        def loop() -> None:
            while not stop.wait(50):
                if subprocess.run(["sudo", "-n", "true"], stderr=subprocess.DEVNULL).returncode != 0:
                    return

        t = threading.Thread(target=loop, daemon=True)
        t.start()
        try:
            yield
        finally:
            stop.set()


def can_manage_services(allow_sudo: bool = True) -> bool:
    """Можно ли управлять службами без терминала: pkcheck org.freedesktop.systemd1.manage-units,
    а при allow_sudo - ещё и ``sudo -n true`` (update_klipper_mcu.sh; кнопка Fluidd использует allow_sudo=False)."""
    def ok(argv) -> bool:
        try:
            return subprocess.run(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        except OSError:
            return False

    if ok(["pkcheck", "--action-id", "org.freedesktop.systemd1.manage-units", "--process", str(os.getpid())]):
        return True
    return allow_sudo and ok(["sudo", "-n", "true"])
