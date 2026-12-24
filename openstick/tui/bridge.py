"""
Bridge between the blocking, linear install logic (main.py / openstick.ui)
and the async Textual app.

Worker threads block on futures resolved by the UI thread, keeping the
existing synchronous call graph intact while the TUI renders interactive
widgets.
"""

import concurrent.futures
from pathlib import Path
from typing import Any, Dict, Optional

from openstick.devices import DeviceModel

# Sentinel returned by the board menu when the user picks "Create Release Image".
CREATE_RELEASE_SENTINEL = "__create_release__"


class UIBridge:
    """
    Called from worker threads. Each method posts a prompt to the Textual app
    (via call_from_thread) and blocks until the user answers.
    """

    def __init__(self, app: Any):
        self._app = app
        self.cancelled = False

    # -- plumbing ----------------------------------------------------------

    def _ask(self, kind: str, payload: Dict[str, Any]) -> Any:
        fut: concurrent.futures.Future = concurrent.futures.Future()
        self._app.call_from_thread(self._app.request_prompt, kind, payload, fut)
        result = fut.result()
        if result is None and kind not in ("message", "guidance", "post_install", "summary"):
            self.cancelled = True
        return result

    # -- informational panels (block until Continue) ------------------------

    def show_message(self, title: str, body: str, danger: bool = False) -> None:
        self._ask(
            "message",
            {"title": title, "body": body, "danger": danger},
        )

    # -- interactive prompts -------------------------------------------------

    def show_board_menu(self, include_release: bool = True) -> Optional[DeviceModel]:
        """Return selected DeviceModel, CREATE_RELEASE sentinel string, or None."""
        from openstick.devices import get_supported_devices

        devices = list(get_supported_devices().values())
        choice = self._ask(
            "board",
            {
                "devices": devices,
                "include_release": include_release,
            },
        )
        if choice is None:
            return None
        if choice == CREATE_RELEASE_SENTINEL:
            return choice
        return choice

    def confirm_backup(self) -> bool:
        """Ask whether to back up stock partitions before flashing."""
        return bool(self._ask("backup_confirm", {}))

    def show_action_menu(self, device: DeviceModel) -> str:
        """Return 'linux', 'stock', or 'exit'."""
        return str(self._ask("action", {"device": device}))

    def prompt_custom_image_path(self, dry_run: bool = False) -> Optional[Path]:
        """Return validated custom image path or None if cancelled."""
        return self._ask("custom_image", {"dry_run": dry_run})

    def confirm_flashing(self, target: str) -> bool:
        """Show the flashing risk warning and ask to continue."""
        return bool(self._ask("warning", {"target": target}))

    def show_guidance_and_retry(self, device: DeviceModel) -> bool:
        """Show EDL entry guidance; return True if the user wants to rescan."""
        return bool(self._ask("guidance", {"device": device}))
