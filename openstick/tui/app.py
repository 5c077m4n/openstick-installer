"""
Minimal ranger-style TUI for OpenStick Installer.

The whole UI is one flat console, like ranger: a single scrollable log that
keeps every line of output on screen for later review, plus a one-line
command input at the bottom used to answer prompts. There are no modal
windows, buttons or boxed panels; every prompt is printed into the log so
the full transcript (including per-stage runtimes) stays reviewable.

The existing linear install flow (main.py) runs in a controller thread and
blocks on futures; the command input resolves them, so all openstick.ui /
main.py logic is reused unchanged.
"""

import concurrent.futures
import threading
import traceback
from collections import deque
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from textual.app import App, ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Input, Label, RichLog

from openstick import terminal
from openstick.devices import CUSTOM_DEVICE
from openstick.terminal import out
from openstick.ui import CREATE_RELEASE_SENTINEL
from openstick.tui.bridge import UIBridge

BANNER_ART = r"""\
   ___                   ____  _   _      _
  / _ \ _ __   ___ _ __ / ___|| |_(_) ___| | __
 | | | | '_ \ / _ \ '_ \___ \| __| |/ __| |/ /
 | |_| | |_) |  __/ | | |___) | |_| | (__|   <
  \___/| .__/ \___|_| |_|____/ \__|_|_|\___|_|\_\
       |_|  MSM8916 Linux Installer
"""

DISCLAIMER = (
    "Flashing Linux or third-party firmware onto your device is a risky process\n"
    "that carries inherent risks of device bricking, hardware damage, or\n"
    "permanent data loss.\n\n"
    "The script authors and contributors are NOT responsible for any bricked\n"
    "devices, lost cellular functionality, data loss, or any other outcomes\n"
    "resulting from the use of this tool.\n\n"
    "PROCEED ENTIRELY AT YOUR OWN RISK."
)


class ConsoleScreen(Screen):
    """Single flat console: full log on top, one-line command input below."""

    def __init__(self, controller: Callable[[], int], on_finished: Callable[[int], None],
                 **kwargs) -> None:
        super().__init__(**kwargs)
        self._controller = controller
        self._on_finished_cb = on_finished

    def compose(self) -> ComposeResult:
        with Vertical():
            yield RichLog(id="op-log", markup=False, highlight=False, wrap=True, max_lines=10000)
            yield Label(id="op-status")
            yield Input(id="op-cmd", placeholder="Type an answer and press Enter ('q' cancels)")

    def on_mount(self) -> None:
        self._status = self.query_one("#op-status", Label)
        self._log = self.query_one("#op-log", RichLog)
        # Route all output through this screen and start the controller.
        self.app._sink.attach(self._log)  # ty: ignore[missing-attribute]
        self.app.wire_terminal_callbacks()  # ty: ignore[missing-attribute]
        self.query_one("#op-cmd", Input).focus()
        t = threading.Thread(target=self._run_controller, name="installer-controller", daemon=True)
        t.start()

    def write_line(self, line: str) -> None:
        self._log.write(line)

    def set_status(self, text: str) -> None:
        self._status.update(text)

    def set_progress(self, fraction: Optional[float]) -> None:
        if fraction is None:
            return
        pct = int(max(0.0, min(1.0, fraction)) * 100)
        self._status.update(f"Progress: {pct}%")

    def _run_controller(self) -> None:
        code = 0
        try:
            code = self._controller()
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 0
        except KeyboardInterrupt:
            code = 130
        except Exception:
            out("[-] Internal controller error:")
            for frame_line in traceback.format_exc().splitlines():
                out(f"    {frame_line}")
            code = 1
        finally:
            self.app.call_from_thread(self._on_finished_cb, code if isinstance(code, int) else 0)


class TuiLogSink:
    """Routes openstick.terminal.out() lines into the active log widget."""

    def __init__(self, app: "InstallerApp") -> None:
        self._app = app
        self._widget: Optional[RichLog] = None
        self._buffer: list = []

    def attach(self, widget: RichLog) -> None:
        self._widget = widget
        for line in self._buffer:
            widget.write(line)
        self._buffer.clear()

    def __call__(self, line: str) -> None:
        widget = self._widget
        if widget is None:
            self._buffer.append(line)
            return
        self._app.call_from_thread(widget.write, line)


class InstallerApp(App):
    """OpenStick Installer TUI application (flat, ranger-style console)."""

    TITLE = "OpenStick Installer"
    CSS = """
    #console {
        height: 1fr;
    }
    #op-log {
        height: 1fr;
        padding: 0 1;
    }
    #op-status {
        margin: 0 1;
        color: $accent;
    }
    #op-cmd {
        border-top: solid $panel;
    }
    """

    BINDINGS = [
        ("ctrl+c", "quit", "Quit"),
        ("ctrl+q", "quit", "Quit"),
    ]

    def __init__(self, controller: Callable[[], int], dry_run: bool = False, **kwargs) -> None:
        super().__init__(**kwargs)
        self._controller = controller
        self._dry_run = dry_run
        self._bridge = UIBridge(self)
        self._exit_code = 0
        self.finished = False
        self._console: Optional[ConsoleScreen] = None
        self._sink = TuiLogSink(self)
        self._pending: Optional[Dict[str, Any]] = None
        self._prompt_queue: deque = deque()

    @property
    def bridge(self) -> UIBridge:
        return self._bridge

    # -- lifecycle ---------------------------------------------------------

    def on_mount(self) -> None:
        from openstick import __version__

        for line in BANNER_ART.rstrip().split("\n"):
            out(line)
        out(f"OpenStick Installer v{__version__}")
        out(DISCLAIMER)
        terminal.set_sink(self._sink)
        from openstick import ui

        ui.set_bridge(self._bridge)
        self._console = ConsoleScreen(self._controller, self._on_finished)
        self.push_screen(self._console)
        self.call_after_refresh(self._show_disclaimer_prompt)

    def _show_disclaimer_prompt(self) -> None:
        fut: concurrent.futures.Future = concurrent.futures.Future()
        self.request_prompt(
            "message",
            {"title": "DISCLAIMER & LIABILITY WAIVER", "body": DISCLAIMER, "danger": True},
            fut,
        )

    def _on_finished(self, code: int) -> None:
        from openstick import ui

        ui.set_bridge(None)
        self._exit_code = code
        self.finished = True
        if self._console is not None:
            try:
                status = self._console.query_one("#op-status", Label)
                status.update(
                    "Completed successfully." if code == 0
                    else f"Finished with exit code {code}."
                )
            except Exception:
                pass
        # Keep the full transcript on screen so it can be reviewed.
        self._pending = None

    def teardown(self) -> None:
        """Detach all global callbacks so legacy behaviour is restored."""
        terminal.set_sink(None)
        terminal.set_status_callback(None)
        terminal.set_progress_callback(None)
        from openstick import ui

        ui.set_bridge(None)

    # -- prompt rendering (called from controller thread) -------------------

    def _print_prompt(self, text: str) -> None:
        # request_prompt runs on the UI thread, so write directly into the log.
        if self._console is not None:
            for line in text.split("\n"):
                self._console.write_line(line)

    def request_prompt(self, kind: str, payload: Dict[str, Any],
                       fut: concurrent.futures.Future) -> None:
        """Print the prompt into the log and wait for an answer on the command line."""
        handlers = {
            "message": self._render_message,
            "board": self._render_board,
            "backup_confirm": self._render_backup_confirm,
            "action": self._render_action,
            "custom_image": self._render_custom_image,
            "warning": self._render_warning,
            "guidance": self._render_guidance,
        }
        render = handlers.get(kind)
        if render is None:
            fut.set_result(None)
            return
        entry = {
            "kind": kind,
            "future": fut,
            "render": render,
            "payload": payload,
        }
        if self._pending is not None:
            # A prompt is already active; queue this one behind it.
            self._prompt_queue.append(entry)
            return
        self._display_prompt(entry)

    def _display_prompt(self, entry: Dict[str, Any]) -> None:
        prompt_text, parser, default = entry["render"](entry["payload"])
        self._print_prompt(prompt_text)
        self._pending = {
            "kind": entry["kind"],
            "future": entry["future"],
            "parser": parser,
            "default": default,
        }

    # -- prompt renderers: return (prompt_text, answer_parser, default) -----

    def _render_message(self, payload: Dict[str, Any]):
        danger = payload.get("danger", False)
        body = payload["body"]
        text = f"\n{payload['title']}\n{body}\n\n[Enter] {'Acknowledge' if danger else 'Continue'}"
        return text, lambda ans: True, ""

    def _render_board(self, payload: Dict[str, Any]):
        devices = payload["devices"]
        include_release = payload["include_release"]
        lines = ["\nStep 1: Select your target board"]
        for idx, dev in enumerate(devices, start=1):
            lines.append(f"  [{idx}] {dev.name}  -  Qualcomm MSM8916 ({dev.id})")
        custom_idx = len(devices) + 1
        lines.append(f"  [{custom_idx}] {CUSTOM_DEVICE.name}")
        release_idx = custom_idx + 1 if include_release else None
        if include_release:
            lines.append(f"  [{release_idx}] Create Sanitized Release Image (Dump from Stick & Clean)")
        lines.append("\n[number] select board - [Enter] first option - [q] quit")

        def parser(ans: str) -> Any:
            if not ans:
                return devices[0]
            if ans in ("q", "quit", "exit"):
                return None
            num = int(ans) if ans.isdigit() else None
            if num is not None:
                if include_release and num == release_idx:
                    return CREATE_RELEASE_SENTINEL
                if num == custom_idx:
                    return CUSTOM_DEVICE
                if 1 <= num <= len(devices):
                    return devices[num - 1]
            raise ValueError(f"Invalid selection: {ans}")

        return "\n".join(lines), parser, ""

    def _render_backup_confirm(self, payload: Dict[str, Any]):
        text = (
            "\nStep 2: Stock Partition Backup\n"
            "Backing up your stock eMMC partitions is STRONGLY RECOMMENDED.\n"
            "Partitions like 'modemst1', 'modemst2', 'fsg', and 'fsc' contain your\n"
            "stick's unique IMEI and cellular calibration data.\n\n"
            "Do you want to backup original partitions now? [Y/n]"
        )
        return text, self._parse_yes_no, "y"

    def _render_action(self, payload: Dict[str, Any]):
        device = payload["device"]
        text = (
            f"\nStep 3: Choose next action for {device.name}\n"
            "  [1] Install Linux (Debian)  -  [Recommended]\n"
            "  [2] Restore Stock Backup  -  flash original eMMC backup from backups/\n"
            "  [3] Exit\n"
            "\n[number] select action - [Enter] first option - [q] quit"
        )

        def parser(ans: str) -> Any:
            if not ans or ans == "1":
                return "linux"
            if ans == "2":
                return "stock"
            if ans in ("3", "q", "quit", "exit"):
                return "exit"
            raise ValueError(f"Invalid selection: {ans}")

        return text, parser, ""

    def _render_custom_image(self, payload: Dict[str, Any]):
        dry_run = payload["dry_run"]
        text = (
            "\nCustom Linux Image Specification\n"
            "Enter the path to your custom raw eMMC image or firmware package.\n"
            "Supported formats:\n"
            "  - Raw disk image (.bin, .img) with a valid GPT partition table\n"
            "  - Firmware package (.zip) containing full_emmc.bin\n"
            "\n[path] enter path - [q] cancel"
        )

        def parser(ans: str) -> Any:
            raw = ans.strip().strip("\"'")
            if raw.lower() in ("q", "quit", "cancel"):
                return None
            if not raw:
                raise ValueError("Path cannot be empty.")
            candidate = Path(raw).expanduser().resolve()
            if dry_run:
                return candidate
            if not candidate.exists():
                raise ValueError(f"File not found: {candidate}")
            if candidate.is_file():
                return candidate
            if candidate.is_dir():
                from openstick.releases import find_raw_image_in_dir

                raw_in_dir = find_raw_image_in_dir(candidate)
                if raw_in_dir:
                    return raw_in_dir
                raise ValueError("Directory given. Specify a .bin, .img, or .zip file.")
            raise ValueError(f"Invalid file path: {candidate}")

        return text, parser, None

    def _render_warning(self, payload: Dict[str, Any]):
        text = (
            f"\nFlashing {payload['target']} — Risk Warning\n"
            "Flashing directly modifies low-level eMMC partitions.\n\n"
            "The script authors are NOT responsible for any bricked devices,\n"
            "loss of IMEI / calibration data, or other adverse outcomes.\n\n"
            "Proceed entirely at your own risk. Continue? [y/N]"
        )
        return text, self._parse_yes_no, "n"

    def _render_guidance(self, payload: Dict[str, Any]):
        device = payload["device"]
        text = (
            "\nDevice not detected in EDL, Fastboot, or ADB Mode\n"
            "To enter Emergency Download (EDL / 9008) mode:\n\n"
            "Hardware Option (Recommended / Most Reliable):\n"
            "  1. Unplug the stick from USB.\n"
            "  2. Hold down the physical recovery/reset button on the board,\n"
            "     or short the two EDL test pins/pads with tweezers.\n"
            "  3. While holding the button or shorting pins, plug into USB.\n"
            "  4. Release the button / pins after 3 seconds (lands directly in 9008).\n\n"
            "Software Options:\n"
            f"  - Android:  plug in USB, check 'adb devices'; if not detected, enable USB\n"
            f"    debugging from the web panel ({device.adb_enable_url} or /usbdebug.html).\n"
            "  - Linux:    ssh user@192.168.5.1 (Password: 1), then:\n"
            "              sudo systemctl reboot bootloader\n"
            "  - Fastboot: fastboot oem reboot-edl\n"
            "\n[Enter] Rescan now - [q] Cancel"
        )

        def parser(ans: str) -> Any:
            return ans.lower() not in ("q", "quit", "cancel")

        return text, parser, ""

    @staticmethod
    def _parse_yes_no(ans: str) -> bool:
        if not ans:
            return True
        return ans.lower() in ("y", "yes")

    # -- command input handling ---------------------------------------------

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "op-cmd":
            return
        event.input.value = ""
        self._handle_answer(event.value)

    def _handle_answer(self, raw: str) -> None:
        if self._pending is None:
            return
        entry = self._pending
        parser = entry["parser"]
        default = entry["default"]
        value = raw.strip()
        if not value and default is not None:
            value = default
        try:
            result = parser(value)
        except ValueError as exc:
            if self._console is not None:
                self._console.write_line(f"[-] {exc}")
            return
        self._pending = None
        fut: concurrent.futures.Future = entry["future"]
        if not fut.done():
            fut.set_result(result)
        if self._prompt_queue:
            self._display_prompt(self._prompt_queue.popleft())

    # -- status/progress wiring ---------------------------------------------

    def wire_terminal_callbacks(self) -> None:
        """Register status and progress callbacks for long EDL operations."""

        def on_status(text: str) -> None:
            if self._console is not None:
                clean = text.lstrip("\r").rstrip()
                self.call_from_thread(self._console.set_status, clean)

        def on_progress(fraction: Optional[float], status: str) -> None:
            if self._console is not None:
                if fraction is not None:
                    self.call_from_thread(self._console.set_progress, fraction)
                if status:
                    clean = status.lstrip("\r").rstrip()
                    self.call_from_thread(self._console.set_status, clean)

        terminal.set_status_callback(on_status)
        terminal.set_progress_callback(on_progress)

    def get_exit_code(self) -> int:
        return self._exit_code
