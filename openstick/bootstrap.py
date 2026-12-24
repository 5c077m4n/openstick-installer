"""Bootstrap and dependency manager for openstick-installer (uv-based)."""

import os
import sys
import subprocess
import shutil
from pathlib import Path
from typing import List, Optional

REQUIRED_MODULES = ["serial", "usb", "rich", "colorama", "Crypto", "docopt", "requests"]
if sys.platform == "win32":
    REQUIRED_MODULES.append("libusb")

EDL_REPO_URL = "https://github.com/bkerler/edl.git"
# Pinned known-good commit (before 2ce7cf2 broke seriallib.py at import time)
EDL_COMMIT = "1cda1a616748d608667b2d13b73a28d3197ceb45"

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


def download_and_extract_zip(url: str, dest_dir: Path) -> bool:
    """Download a zip archive from GitHub and extract into dest_dir using Python standard library."""
    import io
    import urllib.request
    import zipfile

    print(f"[*] Downloading {url}...")
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; OpenStickInstaller/1.0)"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            zip_bytes = resp.read()

        print("[*] Extracting archive...")
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
            namelist = z.namelist()
            if not namelist:
                return False
            root_prefix = namelist[0].split("/")[0]

            temp_extract = dest_dir.parent / f"_temp_{dest_dir.name}"
            if temp_extract.exists():
                shutil.rmtree(temp_extract, ignore_errors=True)
            z.extractall(temp_extract)

            extracted_root = temp_extract / root_prefix
            if extracted_root.exists():
                if dest_dir.exists():
                    shutil.rmtree(dest_dir, ignore_errors=True)
                shutil.move(str(extracted_root), str(dest_dir))
            shutil.rmtree(temp_extract, ignore_errors=True)

        return True
    except Exception as e:
        print(f"[-] Failed to download/extract zip: {e}", file=sys.stderr)
        return False


def _clone_edl_at_commit(edl_dir: Path, repo_url: str, commit: str) -> None:
    """Shallow-clone a specific commit of bkerler/edl and its submodules."""
    subprocess.run(["git", "init", str(edl_dir)], check=True)
    subprocess.run(["git", "-C", str(edl_dir), "fetch", "--depth", "1", repo_url, commit], check=True)
    subprocess.run(["git", "-C", str(edl_dir), "checkout", "FETCH_HEAD"], check=True)
    subprocess.run(
        ["git", "-C", str(edl_dir), "submodule", "update", "--init", "--recursive", "--depth", "1"],
        check=True,
    )


def _get_pip_cmd(pip_bin: Path) -> List[str]:
    """Return a pip command list using 'python -m pip' to survive folder renames."""
    python_candidate = pip_bin.parent / ("python.exe" if sys.platform == "win32" else "python")
    if python_candidate.exists():
        return [str(python_candidate), "-m", "pip"]
    return [str(pip_bin)]


def _get_uv_pip_cmd(uv_bin: str) -> List[str]:
    """Return a uv pip command list targeting the current environment's interpreter."""
    return [uv_bin, "pip", "--python", sys.executable]


def ensure_edl_tool(project_root: Path, pip_bin: Path) -> bool:
    """Ensure Qualcomm EDL tool (bkerler/edl) is available (with or without git)."""
    from openstick.edl import find_edl_runner
    if find_edl_runner():
        return True

    edl_dir = project_root / "edl"
    zip_url = f"https://github.com/bkerler/edl/archive/{EDL_COMMIT}.zip"

    if not edl_dir.exists():
        if shutil.which("git"):
            print(f"\n[*] Setting up Qualcomm EDL tool (bkerler/edl @ {EDL_COMMIT[:7]}) via git...")
            try:
                _clone_edl_at_commit(edl_dir, EDL_REPO_URL, EDL_COMMIT)
            except subprocess.CalledProcessError as e:
                shutil.rmtree(edl_dir, ignore_errors=True)
                print(f"[!] Git clone failed ({e}). Falling back to direct HTTPS download...")
                if not download_and_extract_zip(zip_url, edl_dir):
                    return False
        else:
            print(f"\n[*] 'git' not detected. Downloading Qualcomm EDL tool (@ {EDL_COMMIT[:7]}) directly via HTTPS...")
            if not download_and_extract_zip(zip_url, edl_dir):
                return False

    if edl_dir.exists():
        print("[*] Configuring local edl package and dependencies...")
        # Prefer uv pip (uv-managed environments have no pip module installed)
        uv_bin = get_uv_executable()
        if uv_bin:
            pip_cmd = _get_uv_pip_cmd(uv_bin)
        else:
            pip_cmd = _get_pip_cmd(pip_bin)

        edl_req = edl_dir / "requirements.txt"
        if edl_req.exists():
            subprocess.run(
                pip_cmd + ["install", "-r", str(edl_req)],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        try:
            subprocess.run(
                pip_cmd + ["install", "--no-deps", "-e", str(edl_dir)],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass
        return (edl_dir / "edl.py").exists()

    return False


def re_exec_with_uv(uv_bin: str, script_path: Path):
    """Re-execute the current script via 'uv run' so dependencies sync automatically."""
    print("[*] Switching execution into the uv-managed environment...\n")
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
        print("\n" + "=" * 60)
        print("       OpenStick Installer - Missing dependency manager (uv)")
        print("=" * 60)
        if missing:
            print(f"[-] Missing dependencies: {', '.join(missing)}")
        print("[!] uv is required to set up the environment automatically.")
        print("Install uv with:")
        print(UV_INSTALL_HINTS, end="")
        print("Then re-run the installer (or launch it via run.sh / run.bat / run.command).")
        sys.exit(1)

    try:
        script_path = Path(sys.argv[0]).resolve()
    except Exception:
        script_path = project_root / "main.py"

    # Case 2: Active venv but dependencies missing — uv run will sync them
    if in_venv and missing:
        print(f"[*] Missing dependencies: {', '.join(missing)}. Syncing via uv...")

    # Case 3: Running from system Python — re-exec through uv (syncs .venv, provisions Python)
    re_exec_with_uv(uv_bin, script_path)
    return True
