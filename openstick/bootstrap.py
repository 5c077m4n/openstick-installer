"""Bootstrap and dependency manager for openstick-installer (uv-based)."""

import os
import sys
import subprocess
import shutil
from pathlib import Path
from typing import List, Optional
from openstick.terminal import out

REQUIRED_MODULES = ["serial", "usb", "rich", "colorama", "Crypto", "docopt", "requests"]
if sys.platform == "win32":
    REQUIRED_MODULES.append("libusb")

UV_INSTALL_HINTS = """\
  Linux/macOS:  curl -LsSf https://astral.sh/uv/install.sh | sh
  Windows:      powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
"""


def _init_windows_libusb():
    """Ensure bundled libusb-1.0 DLL is discoverable by PyUSB/ctypes on Windows."""
    if sys.platform == "win32":
        try:
            import libusb

            base = Path(libusb.__file__).resolve().parent
            arch = "x86_64" if sys.maxsize > 2**32 else "x86"
            dll_dir = base / "_platform" / "windows" / arch
            if dll_dir.is_dir():
                os.environ["PATH"] = str(dll_dir) + os.pathsep + os.environ.get("PATH", "")
                if hasattr(os, "add_dll_directory"):
                    try:
                        os.add_dll_directory(str(dll_dir))
                    except OSError:
                        pass
        except Exception:
            pass


_init_windows_libusb()


def is_in_venv() -> bool:
    """Check if the script is currently running inside a virtual environment."""
    return (
        sys.prefix != getattr(sys, "base_prefix", sys.prefix)
        or hasattr(sys, "real_prefix")
    )


def check_missing_modules(modules: Optional[List[str]] = None) -> List[str]:
    """Check which required modules are not currently importable."""
    if modules is None:
        modules = REQUIRED_MODULES
    missing = []
    for mod in modules:
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    return missing


def get_venv_executables(venv_dir: Path):
    """Return paths to python and pip binaries inside the virtual environment."""
    if sys.platform == "win32":
        python_bin = venv_dir / "Scripts" / "python.exe"
        pip_bin = venv_dir / "Scripts" / "pip.exe"
    else:
        python_bin = venv_dir / "bin" / "python"
        pip_bin = venv_dir / "bin" / "pip"
    return python_bin, pip_bin


def get_uv_executable() -> Optional[str]:
    """Return the path to the uv binary, or None if not installed."""
    return shutil.which("uv")


def re_exec_with_uv(uv_bin: str, script_path: Path):
    """Re-execute the current script via 'uv run' so dependencies sync automatically."""
    out("[*] Switching execution into the uv-managed environment...\n")
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    args = [uv_bin, "run", str(script_path)] + sys.argv[1:]
    if sys.platform == "win32":
        code = subprocess.call(args)
        sys.exit(code)
    else:
        os.execv(uv_bin, args)


def ensure_environment(project_root: Optional[Path] = None, dry_run: bool = False) -> bool:
    """
    Ensure the script is running in the uv-managed environment with all
    required dependencies installed automatically without manual intervention.
    """
    if dry_run or "--dry-run" in sys.argv:
        return True

    if project_root is None:
        project_root = Path(__file__).resolve().parent.parent

    in_venv = is_in_venv()
    missing = check_missing_modules()

    # Case 1: Already inside a virtual environment with all dependencies satisfied
    if in_venv and not missing:
        return True

    uv_bin = get_uv_executable()
    if not uv_bin:
        out("\n" + "=" * 60)
        out("       OpenStick Installer - Missing dependency manager (uv)")
        out("=" * 60)
        if missing:
            out(f"[-] Missing dependencies: {', '.join(missing)}")
        out("[!] uv is required to set up the environment automatically.")
        out("Install uv with:")
        out(UV_INSTALL_HINTS, end="")
        out("Then re-run the installer (or launch it via `uv run openstick-installer`).")
        sys.exit(1)

    try:
        script_path = Path(sys.argv[0]).resolve()
    except Exception:
        script_path = project_root / "main.py"

    # Case 2: Active venv but dependencies missing — uv run will sync them
    if in_venv and missing:
        out(f"[*] Missing dependencies: {', '.join(missing)}. Syncing via uv...")

    # Case 3: Running from system Python — re-exec through uv (syncs .venv, provisions Python)
    re_exec_with_uv(uv_bin, script_path)
    return True
