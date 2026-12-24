"""Smoke tests for the interactive TUI (dry-run flow, flat ranger-style console)."""

import asyncio
import unittest
from types import SimpleNamespace

from main import _installer_flow
from openstick.tui import InstallerApp


def _make_args(**overrides):
    args = SimpleNamespace(
        dry_run=True,
        board=None,
        model=None,
        custom_image=None,
        create_release=False,
        find=False,
        sanitize_image=None,
        no_tui=False,
        tui=True,
        skip_bootstrap=True,
    )
    for k, v in overrides.items():
        setattr(args, k, v)
    return args


class TestTuiSmoke(unittest.TestCase):
    def test_full_dry_run_flow_via_tui(self):
        app = InstallerApp(controller=lambda: _installer_flow(_make_args()), dry_run=True)
        self.addCleanup(app.teardown)

        async def go():
            async with app.run_test(size=(100, 40)) as pilot:
                async def settle(delay=0.3):
                    await asyncio.sleep(delay)

                async def answer(text="", delay=0.5):
                    """Wait for a pending prompt, then submit an answer."""
                    for _ in range(int(120 / 0.1)):
                        if app._pending is not None:
                            break
                        await asyncio.sleep(0.1)
                    await asyncio.sleep(delay)
                    if text:
                        for ch in text:
                            await pilot.press(ch)
                    await pilot.press("enter")
                    await settle()

                # Welcome banner is printed to the log; the first prompt is
                # the disclaimer acknowledgement. Empty answer accepts it.
                await settle(1.0)
                await answer()

                # Board selection: accept the default (first device, UZ801)
                await answer()

                # Device info panel: acknowledge
                await answer()

                # Backup confirm: yes (default)
                await answer()

                # Backup runs; then summary panel
                await answer(delay=2.0)

                # Action menu: Install Linux (default)
                await answer()

                # Flashing risk warning: explicitly confirm with 'y'
                await answer("y")

                # Post-install instructions: acknowledge
                await answer(delay=2.0)

                # Wait for the controller to report completion
                for _ in range(150):
                    if getattr(app, "finished", False):
                        break
                    await asyncio.sleep(0.1)
                self.assertTrue(getattr(app, "finished", False))

        asyncio.run(go())
        self.assertEqual(app.get_exit_code(), 0)


if __name__ == "__main__":
    unittest.main()
