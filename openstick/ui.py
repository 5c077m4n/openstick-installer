"""User Interface helpers and menu presentation for OpenStick Installer."""

import sys
from pathlib import Path
from typing import Any, Optional
from openstick.terminal import out
from openstick import __version__
from openstick.devices import (
    CUSTOM_DEVICE,
    DeviceModel,
    get_device_by_id,
    get_device_by_index,
    get_supported_devices,
)

# When the Textual app is running, this routes prompts/panels to the TUI.
# None => legacy stdin/stdout interactive flow (also used by the test suite).
_bridge: Optional[Any] = None


def set_bridge(bridge: Optional[Any]) -> None:
    """Register the TUI bridge (or clear with None for legacy mode)."""
    global _bridge
    _bridge = bridge


def get_bridge() -> Optional[Any]:
    return _bridge


def print_disclaimer():
    """Display safety disclaimer and liability waiver."""
    out(_disclaimer_text())


def _disclaimer_text() -> str:
    """Safety disclaimer and liability waiver as plain text."""
    lines = [
        "=" * 65,
        "                    WARNING & DISCLAIMER",
        "=" * 65,
        "  Flashing Linux or third-party firmware onto your device is a",
        "  risky process that carries inherent risks of device bricking,",
        "  hardware damage, or permanent data loss.",
        "",
        "  The script authors and contributors are NOT responsible for any",
        "  bricked devices, lost cellular functionality, data loss, or any",
        "  other outcomes resulting from the use of this tool.",
        "  PROCEED ENTIRELY AT YOUR OWN RISK.",
        "=" * 65,
    ]
    return "\n".join(lines)


def show_flashing_warning(mode: str = "linux") -> bool:
    """
    Display prominent risk warning before flashing firmware.
    Returns True when the user elects to continue.
    """
    if _bridge is not None:
        return _bridge.confirm_flashing(mode)
    target = "Linux" if mode == "linux" else "firmware"
    out("\n" + "!" * 65)
    out(f" [!] WARNING: Flashing {target} is a risky process that directly")
    out("     modifies low-level eMMC partitions.")
    out("     The script authors are NOT responsible for any bricked devices,")
    out("     loss of IMEI / calibration data, or other adverse outcomes.")
    out("     Proceed entirely at your own risk.")
    out("!" * 65 + "\n")
    return True


def print_banner():
    """Print welcoming ASCII banner and safety disclaimer."""
    banner = rf"""
   ___                   ____  _   _      _    
  / _ \ _ __   ___ _ __ / ___|| |_(_) ___| | __
 | | | | '_ \ / _ \ '_ \\___ \| __| |/ __| |/ /
 | |_| | |_) |  __/ | | |___) | |_| | (__|   < 
  \___/| .__/ \___|_| |_|____/ \__|_|\___|_|\_\
       |_|  MSM8916 Linux Installer v{__version__}
=====================================================
"""
    out(banner)
    print_disclaimer()


CREATE_RELEASE_SENTINEL = DeviceModel(
    id="__create_release__",
    name="Create Sanitized Release Image",
    description="Dump and sanitize raw eMMC image from a connected stick.",
)


def show_board_menu(include_release: bool = True) -> DeviceModel:
    """
    Display initial board selection menu for all supported devices plus 'Custom image'
    and (optionally) 'Create Sanitized Release Image'.
    Returns selected DeviceModel (or CREATE_RELEASE_SENTINEL).
    """
    if _bridge is not None:
        return _bridge.show_board_menu(include_release)
    devices = list(get_supported_devices().values())
    custom_idx = len(devices) + 1
    release_idx = custom_idx + 1 if include_release else None
    max_idx = release_idx if release_idx is not None else custom_idx

    out("\n[+] Step 1: Select your target board")
    out("-" * 55)
    for idx, dev in enumerate(devices, start=1):
        out(f"  [{idx}] {dev.name} - Qualcomm MSM8916")
    out(f"  [{custom_idx}] Custom image")
    if include_release:
        out(f"  [{release_idx}] Create Sanitized Release Image (Dump from Stick & Clean)")
    out("-" * 55)

    while True:
        try:
            choice = input(f"Please select board [1-{max_idx}] or 'q' to quit: ").strip().lower()
            if choice in ("q", "quit", "exit"):
                out("Exiting.")
                sys.exit(0)

            if choice.isdigit():
                num = int(choice)
                if num == custom_idx:
                    return CUSTOM_DEVICE
                if release_idx is not None and num == release_idx:
                    return CREATE_RELEASE_SENTINEL
                dev = get_device_by_index(num)
                if dev is not None:
                    return dev
            elif include_release and choice in ("release", "create-release", "create_release", "dump"):
                return CREATE_RELEASE_SENTINEL
            elif choice in ("custom", "custom-image", "custom_image", "other"):
                return CUSTOM_DEVICE
            else:
                dev = get_device_by_id(choice)
                if dev is not None:
                    return dev

            board_hints = ", ".join(f"{i} for {d.id.upper()}" for i, d in enumerate(devices, start=1))
            if include_release:
                out(
                    f"[-] Invalid selection. Enter {board_hints}, {custom_idx} for Custom image, "
                    f"or {release_idx} to Create Release Image."
                )
            else:
                out(f"[-] Invalid selection. Enter {board_hints}, or {custom_idx} for Custom image.")
        except (KeyboardInterrupt, EOFError):
            out("\nAborted.")
            sys.exit(1)


def show_other_board_message():
    """Display GitHub issue guidance when user chooses 'Other board'."""
    board_names = [d.id.upper() for d in get_supported_devices().values()]
    if len(board_names) > 1:
        supported_str = ", ".join(board_names[:-1]) + f" and {board_names[-1]} boards"
    elif board_names:
        supported_str = f"{board_names[0]} board"
    else:
        supported_str = "MSM8916 boards"

    out("\n" + "=" * 68)
    out("                     BOARD SUPPORT REQUEST")
    out("=" * 68)
    out(f"Currently, OpenStick Installer officially supports the {supported_str}.")
    out("We are actively expanding support for additional MSM8916 boards!\n")
    out("Please open a GitHub issue to request support for your board:")
    out("  -> https://github.com/Basistiy/openstick-installer/issues\n")
    out("Helpful details to include in your issue:")
    out("  - Board name / model printed on the casing")
    out("  - PCB silk markings / revision (e.g. UZ801-V3, HMUF02-V05, SP970, MF70, etc.)")
    out("  - High-resolution photos of both sides of the board")
    out("=" * 68 + "\n")


def show_device_info(device: DeviceModel):
    """Display summary and notes for the selected device."""
    if _bridge is not None:
        _bridge.show_message(f"Selected Device: {device.name}", _device_info_text(device))
        return
    out(_device_info_text(device))


def _device_info_text(device: DeviceModel) -> str:
    notes = "\n".join(f"  - {note}" for note in device.notes)
    bar = "=" * 60
    return (
        f"\n{bar}\n"
        f" Selected Device: {device.name}\n"
        f"{bar}\n"
        f"  - SoC:              {device.soc}\n"
        f"  - RAM / Storage:    {device.ram} / {device.storage}\n"
        f"  - Default Web UI:   {device.adb_enable_url}\n"
        f"  - Firehose Loader:  {device.recommended_loader}\n\n"
        f"Important Notes:\n{notes}"
    )


def prompt_backup_partitions() -> bool:
    """Ask user if they want to copy all original partitions."""
    if _bridge is not None:
        return _bridge.confirm_backup()
    out("\n[+] Step 2: Stock Partition Backup")
    out("=" * 60)
    out("Backing up your stock eMMC partitions is STRONGLY RECOMMENDED.")
    out("Partitions like 'modemst1', 'modemst2', 'fsg', and 'fsc' contain your")
    out("stick's unique IMEI and cellular calibration data.")
    out("=" * 60)

    try:
        choice = input("\nDo you want to backup original partitions now? [Y/n]: ").strip().lower()
        if not choice:
            return True
        return choice in ("y", "yes")
    except (KeyboardInterrupt, EOFError):
        out("\nAborted.")
        sys.exit(1)


def show_adb_guidance(device: DeviceModel) -> bool:
    """
    Show guidance when device is not in EDL mode and no software interface was
    found. Returns True if the user wants to scan again.
    """
    if _bridge is not None:
        return _bridge.show_guidance_and_retry(device)
    out("\n" + "!" * 65)
    out("       Device not detected in EDL, Fastboot, or ADB Mode")
    out("!" * 65)
    out("To enter Emergency Download (EDL / 9008) mode:")
    out("\nHardware Option (Recommended / Most Reliable):")
    out("  1. Unplug the stick from USB.")
    out("  2. Hold down the physical recovery/reset button on the board,")
    out("     or short the two EDL test pins/pads with tweezers.")
    out("  3. While holding the button or shorting pins, plug into USB.")
    out("  4. Release the button / pins after 3 seconds (lands directly in 9008).")
    out("\nSoftware Options:")
    out("  - If stick is running Android:")
    out("    1. Plug stick into USB and verify if 'adb devices' detects it.")
    out("       (Many factory sticks have ADB enabled by default out of the box!)")
    out("    2. If not detected, connect PC to stick's Wi-Fi network and check web panel")
    out(f"       ({device.adb_enable_url} or /usbdebug.html) to enable USB debugging.")
    out("    3. Plug stick into USB - installer will reboot it automatically.")
    out("  - If stick is running Linux (Debian):")
    out("    1. SSH to the stick:  ssh user@192.168.5.1  (Password: 1)")
    out("    2. Run command:       sudo systemctl reboot bootloader")
    out("    3. The installer will catch it in Fastboot and reboot into EDL mode.")
    out("  - If stick is in Fastboot mode:")
    out("    Run command:         fastboot oem reboot-edl")
    out("!" * 65 + "\n")

    try:
        retry = input("Press [Enter] to scan again, or 'q' to cancel: ").strip().lower()
        return retry not in ("q", "quit", "cancel")
    except (KeyboardInterrupt, EOFError):
        out("\nAborted.")
        return False


def format_size(bytes_val: int) -> str:
    """Format bytes into a human-readable string."""
    if bytes_val >= 1024 * 1024 * 1024:
        return f"{bytes_val / (1024 * 1024 * 1024):.2f} GB"
    elif bytes_val >= 1024 * 1024:
        return f"{bytes_val / (1024 * 1024):.2f} MB"
    elif bytes_val >= 1024:
        return f"{bytes_val / 1024:.2f} KB"
    return f"{bytes_val} B"


def show_backup_summary(report: dict, calibration_dir: Optional[Path] = None):
    """Display clean summary after partition backup."""
    if _bridge is not None:
        _bridge.show_message("Backup Verification Summary", _backup_summary_text(report, calibration_dir))
        return
    out(_backup_summary_text(report, calibration_dir))


def _backup_summary_text(report: dict, calibration_dir: Optional[Path] = None) -> str:
    lines = [
        "\n" + "*" * 65,
        "                    BACKUP VERIFICATION SUMMARY",
        "*" * 65,
        f"  - Backup Directory:   {report.get('directory')}",
    ]
    if report.get("imei"):
        lines.append(f"  - Modem IMEI:         {report.get('imei')}")
    actual_gb = report.get('image_size_gb', 0.0)
    gpt_total = report.get('gpt_total_bytes', 0)
    gpt_str = f" / {format_size(gpt_total)} eMMC" if gpt_total > 0 else ""
    lines.append(f"  - Full eMMC Clone:    {report.get('image_file')} ({actual_gb} GB{gpt_str})")
    lines.append(f"  - Total Partitions:   {report.get('gpt_partitions_count')}")
    if calibration_dir:
        lines.append(f"  - Active Calibration: {calibration_dir.resolve()}")

    verified = report.get("verified_partitions", [])
    if verified:
        lines.append("\n  Extracted Calibration Sidecars:")
        for part in verified:
            label = part.get("label", "")
            actual = format_size(part.get("actual_bytes", 0))
            lines.append(f"    [+] {label:<16} : {actual:>9}")

    missing = report.get("missing_critical", [])
    if missing:
        lines.append(f"\n  [!] WARNING: Missing calibration partitions: {', '.join(missing)}")
    else:
        lines.append("\n  [+] All unique cellular calibration partitions successfully backed up!")
    lines.append("*" * 65 + "\n")
    return "\n".join(lines)


def show_action_menu(device: DeviceModel) -> str:
    """Display interactive action menu."""
    if _bridge is not None:
        return _bridge.show_action_menu(device)
    out("\n[+] Step 3: Choose Next Action")
    out("-" * 65)
    out("  [1] Install Linux (Debian) [Recommended]")
    if device.id == "custom":
        out("      Flashes a custom raw eMMC Linux image (.bin or .zip),")
        out("      injects your unique calibration partitions, and flashes via EDL.")
    else:
        out(f"      Downloads universal Linux image for {device.name.split()[0]},")
        out("      injects your unique calibration partitions, and flashes via EDL.")
    out("  [2] Restore Stock Backup")
    out("      Flashes your original raw eMMC backup from backups/ to restore Android.")
    out("  [3] Exit")
    out("-" * 65)

    while True:
        try:
            choice = input("Please select action [1-3] or 'q' to quit: ").strip().lower()
            if choice in ("1", "debian", "linux", "install"):
                return "linux"
            elif choice in ("2", "stock", "restore"):
                return "stock"
            elif choice in ("3", "q", "quit", "exit"):
                return "exit"
            out("[-] Invalid selection. Enter 1, 2, or 3.")
        except (KeyboardInterrupt, EOFError):
            out("\nAborted.")
            sys.exit(1)


def prompt_custom_image_path(dry_run: bool = False) -> Path:
    """
    Prompt user to provide the file path to their custom Linux raw eMMC image or zip package.
    Strips surrounding quotes and expands user paths (~).
    Returns None when the user cancels under the TUI bridge.
    """
    if _bridge is not None:
        return _bridge.prompt_custom_image_path(dry_run)
    out("\n" + "=" * 65)
    out("                CUSTOM LINUX IMAGE SPECIFICATION")
    out("=" * 65)
    out("Please specify the path to your custom raw eMMC image or firmware package.")
    out("Supported formats:")
    out("  - Raw disk image (.bin, .img) containing a valid GPT partition table")
    out("  - Firmware package (.zip) containing full_emmc.bin")
    out("=" * 65)

    while True:
        try:
            raw_input_path = input("\nEnter custom image path (or 'q' to cancel): ").strip()
            if raw_input_path.lower() in ("q", "quit", "cancel"):
                out("Aborted.")
                sys.exit(0)

            if not raw_input_path:
                out("[-] Path cannot be empty.")
                continue

            # Strip quotes (common when dragging and dropping files in terminal)
            cleaned = raw_input_path.strip("\"'")
            candidate = Path(cleaned).expanduser().resolve()

            if dry_run:
                out(f"[DRY-RUN] Selected custom image path: {candidate}")
                return candidate

            if not candidate.exists():
                out(f"[-] File not found: {candidate}")
                continue

            if candidate.is_file():
                return candidate
            elif candidate.is_dir():
                from openstick.releases import find_raw_image_in_dir
                raw_in_dir = find_raw_image_in_dir(candidate)
                if raw_in_dir:
                    out(f"[+] Found raw eMMC image: {raw_in_dir.name}")
                    return raw_in_dir
                out(f"[-] Path is a directory: {candidate}. Please specify a .bin, .img, or .zip file.")
                continue
            else:
                out(f"[-] Invalid file path: {candidate}")
        except (KeyboardInterrupt, EOFError):
            out("\nAborted.")
            sys.exit(1)


def show_post_install_info(
    mode: str,
    detected_ip: Optional[str] = None,
    detected_imei: Optional[str] = None,
    device_id: Optional[str] = None,
):
    """Display connection instructions after flashing completes."""
    if _bridge is not None:
        _bridge.show_message(
            "Post-Install Instructions",
            _post_install_text(mode, detected_ip, detected_imei, device_id),
        )
        return
    out(_post_install_text(mode, detected_ip, detected_imei, device_id))


def _post_install_text(
    mode: str,
    detected_ip: Optional[str] = None,
    detected_imei: Optional[str] = None,
    device_id: Optional[str] = None,
) -> str:
    lines = ["\n" + "=" * 65]
    if mode == "linux":
        if detected_ip:
            lines.append("          CONGRATULATIONS! DEBIAN LINUX IS READY")
            lines.append(f"The stick is online and responding at: {detected_ip}")
            if detected_imei:
                lines.append(f"Modem IMEI: {detected_imei}")
            lines.append("")
            lines.append("How to connect:")
            lines.append("  1. USB Network Adapter (Active & Verified):")
            lines.append(f"     - Stick IP: {detected_ip}")
            lines.append(f"     - SSH:      ssh user@{detected_ip}")
            lines.append("     - Password: 1")
            lines.append("     - Root:     sudo su (passwordless)")
            lines.append("\n  2. Wi-Fi Access Point (Fallback / Standalone):")
            lines.append("     - SSID:     Openstick")
            lines.append("     - Password: openstick")
            lines.append("     - Stick IP: 192.168.4.1 (or 192.168.5.1)")
            lines.append("     - SSH:      ssh user@192.168.4.1 (Password: 1)")
        else:
            lines.append("          CONGRATULATIONS! DEBIAN LINUX IS NOW INSTALLED")
            lines.append("The stick is rebooting into Debian Linux. Please allow 30-45 seconds")
            lines.append("for the first boot to initialize system services.\n")
            lines.append("How to connect:")
            lines.append("  1. USB Network Adapter (CDC-ECM / RNDIS) [Recommended]:")
            lines.append("     - Stick IP: 192.168.5.1 (or 192.168.68.1)")
            lines.append("     - SSH:      ssh user@192.168.5.1")
            lines.append("     - Password: 1")
            lines.append("     - Root:     sudo su (passwordless)")
            lines.append("\n  2. Wi-Fi Access Point (if enabled):")
            lines.append("     - SSID:     Openstick")
            lines.append("     - Password: openstick")
            lines.append("     - Stick IP: 192.168.4.1 (or 192.168.5.1)")
            lines.append("     - SSH:      ssh user@192.168.4.1 (Password: 1)")

        lines.append("\n  3. Test Hardware LEDs:")
        lines.append("     - Command:  led-test (or 'led-test --help' for options)")

        if device_id and device_id.lower() in (
            "hmmifib", "hm-mifib", "mifib", "mf800", "jz08v51", "jz08", "jz08-v51", "jz08_v51",
        ):
            label = (
                "JZ08V51"
                if device_id.lower() in ("jz08v51", "jz08", "jz08-v51", "jz08_v51")
                else "HM-MIFIB"
            )
            lines.append(f"\n  4. {label} Battery & LCD Utilities:")
            lines.append("     - Battery:  battery (capacity %, voltage & charging status)")
            lines.append("     - LCD Mode: lcd-show <status|glosos|wave|on|off> (or lcd_ctl)")
            lines.append("     - Cellular: lte (SIM status, signal strength & IP)")
            lines.append("     - USB Role: usb-mode <status|gadget|host>")
    else:
        lines.append("          STOCK FACTORY FIRMWARE RESTORED")
        lines.append("The stick has been restored from your full eMMC backup and is rebooting.")
        lines.append("  - Default Wi-Fi SSID is printed on the stick casing.")
        lines.append("  - Web GUI: http://192.168.100.1 (Login: admin)")
    lines.append("=" * 65 + "\n")
    return "\n".join(lines)
