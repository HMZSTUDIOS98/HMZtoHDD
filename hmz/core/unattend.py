"""Windows autounattend.xml generator for unattended & bypassed installs."""

from __future__ import annotations

import base64
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

_INVALID_USER_CHARS = set('\\/:*?"<>|[];=,+@')
_COMPUTER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,14}$")
_PRODUCT_KEY_RE = re.compile(r"^[A-Za-z0-9]{5}(?:-[A-Za-z0-9]{5}){4}$")


@dataclass
class UnattendConfig:
    """Configuration options for generating autounattend.xml."""

    locale: str = "tr-TR"
    timezone: str = "Turkey Standard Time"
    username: str = "Admin"
    password: str = ""
    computer_name: str = ""
    bypass_win11_checks: bool = True
    bypass_msa: bool = True
    skip_oobe: bool = True
    disable_bitlocker: bool = False
    cleanup_unattend: bool = True
    arch: str = "amd64"
    product_key: str = ""
    first_logon_commands: tuple[str, ...] | list[str] = ()


_UNATTEND_NS = "urn:schemas-microsoft-com:unattend"
_WCM_NS = "http://schemas.microsoft.com/WMIConfig/2002/State"
_XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"


def validate_unattend_config(cfg: UnattendConfig) -> None:
    """Validate usernames, computer names, and product keys in core before XML generation."""
    username = cfg.username.strip()
    if username:
        if len(username) > 20 or any(ch in _INVALID_USER_CHARS or ord(ch) < 32 for ch in username):
            raise ValueError(
                "Geçersiz Windows kullanıcı adı: en fazla 20 karakter olmalı ve yasaklı karakter içermemelidir."
            )
    pc_name = cfg.computer_name.strip()
    if pc_name:
        if not _COMPUTER_NAME_RE.fullmatch(pc_name) or pc_name.isdigit():
            raise ValueError(
                "Geçersiz bilgisayar adı: 1-15 karakter, harf/rakam/tire içermeli ve yalnızca rakamlardan oluşmamalıdır."
            )
    key = cfg.product_key.strip()
    if key and not _PRODUCT_KEY_RE.fullmatch(key):
        raise ValueError("Ürün anahtarı XXXXX-XXXXX-XXXXX-XXXXX-XXXXX biçiminde olmalıdır.")


def _sub(parent: ET.Element, tag: str, text: str | None = None, **attrs: str) -> ET.Element:
    el = ET.SubElement(parent, tag, attrs)
    if text is not None:
        el.text = text
    return el


def _component(settings: ET.Element, name: str, arch: str) -> ET.Element:
    return _sub(
        settings,
        "component",
        name=name,
        processorArchitecture=arch,
        publicKeyToken="31bf3856ad364e35",
        language="neutral",
        versionScope="nonSxS",
        **{
            "xmlns:wcm": _WCM_NS,
            "xmlns:xsi": _XSI_NS,
        },
    )


def _add_sync_command(run_sync: ET.Element, order: int, path: str, desc: str) -> None:
    cmd = _sub(run_sync, "RunSynchronousCommand", **{"wcm:action": "add"})
    _sub(cmd, "Order", str(order))
    _sub(cmd, "Path", path)
    _sub(cmd, "Description", desc)


def generate_unattend_xml(cfg: UnattendConfig) -> str:
    """Build a complete `autounattend.xml` string from `UnattendConfig`."""
    validate_unattend_config(cfg)
    root = ET.Element("unattend", xmlns=_UNATTEND_NS)

    pe = _sub(root, "settings", **{"pass": "windowsPE"})
    intl_pe = _component(pe, "Microsoft-Windows-International-Core-WinPE", cfg.arch)
    setup_ui = _sub(intl_pe, "SetupUILanguage")
    _sub(setup_ui, "UILanguage", cfg.locale)
    _sub(intl_pe, "InputLocale", cfg.locale)
    _sub(intl_pe, "SystemLocale", cfg.locale)
    _sub(intl_pe, "UILanguage", cfg.locale)
    _sub(intl_pe, "UserLocale", cfg.locale)

    setup_pe = _component(pe, "Microsoft-Windows-Setup", cfg.arch)
    user_data = _sub(setup_pe, "UserData")
    _sub(user_data, "AcceptEula", "true")
    if cfg.product_key.strip():
        pk = _sub(user_data, "ProductKey")
        _sub(pk, "Key", cfg.product_key.strip().upper())
        _sub(pk, "WillShowUI", "OnError")
    if cfg.bypass_win11_checks:
        run_sync = _sub(setup_pe, "RunSynchronous")
        checks = [
            "BypassTPMCheck",
            "BypassSecureBootCheck",
            "BypassRAMCheck",
            "BypassCPUCheck",
            "BypassStorageCheck",
        ]
        for idx, key in enumerate(checks, start=1):
            _add_sync_command(
                run_sync,
                idx,
                f"reg add HKLM\\SYSTEM\\Setup\\LabConfig /v {key} /t REG_DWORD /d 1 /f",
                f"Enable {key}",
            )

    spec = _sub(root, "settings", **{"pass": "specialize"})
    shell_spec = _component(spec, "Microsoft-Windows-Shell-Setup", cfg.arch)
    _sub(shell_spec, "TimeZone", cfg.timezone)
    if cfg.computer_name.strip():
        _sub(shell_spec, "ComputerName", cfg.computer_name.strip())

    spec_cmds: list[tuple[str, str]] = []
    if cfg.bypass_msa:
        spec_cmds.append((
            "reg add HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\OOBE /v BypassNRO /t REG_DWORD /d 1 /f",
            "Bypass Microsoft Account requirement",
        ))
    if cfg.disable_bitlocker:
        spec_cmds.append((
            "reg add HKLM\\SYSTEM\\CurrentControlSet\\Control\\BitLocker /v PreventDeviceEncryption /t REG_DWORD /d 1 /f",
            "Disable automatic BitLocker device encryption",
        ))
    if spec_cmds:
        dep_spec = _component(spec, "Microsoft-Windows-Deployment", cfg.arch)
        run_sync_spec = _sub(dep_spec, "RunSynchronous")
        for idx, (cmd_path, desc) in enumerate(spec_cmds, start=1):
            _add_sync_command(run_sync_spec, idx, cmd_path, desc)

    oobe = _sub(root, "settings", **{"pass": "oobeSystem"})
    intl_oobe = _component(oobe, "Microsoft-Windows-International-Core", cfg.arch)
    _sub(intl_oobe, "InputLocale", cfg.locale)
    _sub(intl_oobe, "SystemLocale", cfg.locale)
    _sub(intl_oobe, "UILanguage", cfg.locale)
    _sub(intl_oobe, "UserLocale", cfg.locale)

    shell_oobe = _component(oobe, "Microsoft-Windows-Shell-Setup", cfg.arch)
    if cfg.skip_oobe:
        oobe_el = _sub(shell_oobe, "OOBE")
        _sub(oobe_el, "HideEULAPage", "true")
        _sub(oobe_el, "HideOEMRegistrationScreen", "true")
        _sub(oobe_el, "HideOnlineAccountScreens", "true")
        _sub(oobe_el, "HideWirelessSetupInOOBE", "true")
        _sub(oobe_el, "ProtectYourPC", "3")

    if cfg.username.strip():
        accounts = _sub(shell_oobe, "UserAccounts")
        local_accts = _sub(accounts, "LocalAccounts")
        acct = _sub(local_accts, "LocalAccount", **{"wcm:action": "add"})
        _sub(acct, "Name", cfg.username.strip())
        _sub(acct, "Group", "Administrators")
        pwd = _sub(acct, "Password")
        if cfg.password:
            encoded_password = base64.b64encode(cfg.password.encode("utf-16-le")).decode("ascii")
            _sub(pwd, "Value", encoded_password)
            _sub(pwd, "PlainText", "false")
        else:
            _sub(pwd, "Value", "")
            _sub(pwd, "PlainText", "true")

    commands = [cmd.strip() for cmd in cfg.first_logon_commands if cmd and cmd.strip()]
    if cfg.cleanup_unattend and cfg.password:
        commands.append(
            r'cmd /c del /f /q "%SystemRoot%\Panther\unattend.xml" "%SystemRoot%\Panther\Unattend\unattend.xml" 2>nul'
        )
    if commands:
        first_logon = _sub(shell_oobe, "FirstLogonCommands")
        for order, command in enumerate(commands, start=1):
            sync = _sub(first_logon, "SynchronousCommand", **{"wcm:action": "add"})
            _sub(sync, "Order", str(order))
            _sub(sync, "CommandLine", command)
            _sub(sync, "Description", f"HMZ FirstLogon Command {order}")
            _sub(sync, "RequiresUserInput", "false")

    ET.indent(root, space="  ")
    xml_body = ET.tostring(root, encoding="unicode")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + xml_body + "\n"


def save_unattend_xml(cfg: UnattendConfig, output_path: str | Path) -> Path:
    """Write generated `autounattend.xml` to `output_path`."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(generate_unattend_xml(cfg), encoding="utf-8")
    return out
