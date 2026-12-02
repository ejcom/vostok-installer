#!/usr/bin/env bash
# Полноэкранное меню установщика (whiptail): установка и конфигуратор, обновление Klipper
# и прошивка плат, темы, диагностика. Тонкая обёртка: вся логика в Python-пакете vostok (vostok/menu).
# Запускать от обычного пользователя в терминале (ssh или консоль); нужен whiptail или dialog.
# Подробности: docs/menu.md и ./vostok_menu.sh --help
INSTALL_DIR=$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")
command -v python3 >/dev/null 2>&1 || { echo "ОШИБКА: нужен python3 (установите: sudo apt install python3)" >&2; exit 1; }
PYTHONPATH="$INSTALL_DIR${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1 exec python3 -m vostok menu "$@"
