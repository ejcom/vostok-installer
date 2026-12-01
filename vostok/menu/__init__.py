"""Полноэкранное меню установщика (whiptail/dialog): python3 -m vostok menu, обёртка vostok_menu.sh."""
from .cli_menu import main  # noqa: F401  - cli.py делает COMMANDS["menu"] = menu.main

__all__ = ["main"]
