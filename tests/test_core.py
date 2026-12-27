"""Comprehensive unit tests for HMZtoHDD NT 6.0 core modules, bug fixes, and security hardening."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import xml.etree.ElementTree as ET

import hmz
from hmz.core.catalog import (
    CatalogFile,
    _CatalogTableParser,
    is_trusted_catalog_download_url,
    parse_download_dialog_html,
)
from hmz.core.disk_health import (
    DiskHealthInfo,
    evaluate_disk_health,
    format_crystaldiskinfo_report,
    nvme_log_to_cdi_attributes,
    parse_ata_smart_buffers,
)
from hmz.core.smart_ioctl import (
    ATA_PASS_THROUGH_EX,
    SCSI_PASS_THROUGH,
    STORAGE_PROTOCOL_SPECIFIC_DATA,
    parse_ata_identify,
    parse_nvme_identify_controller,
    parse_nvme_smart_log,
)
from hmz.core.disk_manager import (
    DiskInfo,
    build_diskpart_script,
    build_winpe_setup_diskpart_script,
    prepare_disk_for_install,
)
from hmz.core.installer import parse_dism_progress
from hmz.core.iso_manager import (
    WimEdition,
    build_oscdimg_bootdata,
    classify_iso_structure,
    parse_dism_wim_info,
)
from hmz.core.media_writer import validate_usb_target
from hmz.core.offline_editor import (
    AppxPackageInfo,
    _dism_target_arg,
    _image_argument,
    classify_appx_package,
    is_online_target,
)
from hmz.core.privileges import format_elevation_params
from hmz.core.system_helpers import check_free_space, compute_file_sha256, require_free_space
from hmz.core.unattend import UnattendConfig, generate_unattend_xml
from hmz.core.updater import (
    _is_trusted_repo_asset_url,
    format_github_releases_markdown,
    is_newer_version,
    parse_version,
    verify_setup_file,
)


class TestDiskManager(unittest.TestCase):
    def test_uefi_diskpart_script(self) -> None:
        script = build_diskpart_script(2, boot_mode="UEFI", efi_letter="S", windows_letter="W")
        self.assertIn("select disk 2", script)
        self.assertIn("convert gpt", script)
        self.assertIn("create partition efi size=260", script)
        self.assertIn("assign letter=S", script)
        self.assertIn("assign letter=W", script)

    def test_legacy_diskpart_script(self) -> None:
        script = build_diskpart_script(1, boot_mode="LEGACY", efi_letter="B", windows_letter="Z")
        self.assertIn("convert mbr", script)
        self.assertIn("active", script)
        self.assertIn("assign letter=B", script)
        self.assertIn("assign letter=Z", script)

    def test_diskpart_script_injection_blocked(self) -> None:
        with self.assertRaises(ValueError):
            build_diskpart_script(1, label='Win"\nselect disk 0\nclean')
        with self.assertRaises(ValueError):
            build_diskpart_script(1, windows_letter="C")  # System drive C blocked
        with self.assertRaises(ValueError):
            build_diskpart_script(1, efi_letter="S\nclean")
        with self.assertRaises(ValueError):
            build_diskpart_script(-1)

    def test_winpe_setup_diskpart_script(self) -> None:
        script = build_winpe_setup_diskpart_script(2, boot_mode="UEFI", setup_letter="W", setup_size_mb=10240)
        self.assertIn("convert gpt", script)
        self.assertIn("create partition primary size=10240", script)
        self.assertIn('format quick fs=fat32 label="HMZ_SETUP"', script)
        self.assertIn("assign letter=W", script)

    def test_system_disk_protection(self) -> None:
        sys_disk = DiskInfo(
            number=0,
            friendly_name="NVMe SSD",
            serial_number="123",
            bus_type="NVMe",
            partition_style="GPT",
            size_bytes=500 * 1024**3,
            is_system=True,
            is_boot=True,
            is_offline=False,
        )
        with self.assertRaises(PermissionError):
            prepare_disk_for_install(sys_disk)
        with self.assertRaises(PermissionError):
            validate_usb_target(sys_disk)

    def test_usb_writer_blocks_non_usb_by_default(self) -> None:
        sata_disk = DiskInfo(1, "Internal HDD", "456", "SATA", "GPT", 500 * 1024**3, False, False, False)
        with self.assertRaises(PermissionError):
            validate_usb_target(sata_disk, allow_non_usb=False)
        validate_usb_target(sata_disk, allow_non_usb=True)


class TestCrystalDiskInfoSmart(unittest.TestCase):
    def test_parse_ata_smart_buffers_and_caution_detection(self) -> None:
        # Build a realistic 512-byte ATA SMART buffer with:
        # 0x05 Reallocated Sectors = raw 4 (Caution!), 0x09 Power-On Hours = 1234, 0xC2 Temp = 41C
        buf = bytearray(512)
        thresh = bytearray(512)

        def _put_attr(slot: int, aid: int, cur: int, worst: int, raw_val: int, thr: int) -> None:
            off = 2 + slot * 12
            buf[off] = aid
            buf[off + 3] = cur
            buf[off + 4] = worst
            buf[off + 5 : off + 11] = raw_val.to_bytes(6, "little")
            thresh[off] = aid
            thresh[off + 1] = thr

        _put_attr(0, 0x05, 98, 98, 4, 10)
        _put_attr(1, 0x09, 99, 99, 1234, 0)
        _put_attr(2, 0xC2, 59, 50, 41, 0)

        attrs = parse_ata_smart_buffers(bytes(buf), bytes(thresh))
        self.assertEqual(len(attrs), 3)
        self.assertEqual(attrs[0].hex_id, "05")
        self.assertEqual(attrs[0].raw_value, 4)
        self.assertEqual(attrs[0].status, "Dikkat")
        self.assertEqual(attrs[1].raw_value, 1234)
        self.assertEqual(attrs[2].status, "İyi")

        status, _pct, warnings = evaluate_disk_health(
            windows_health="Healthy",
            predict_failure=False,
            attributes=attrs,
            temperature_c=41,
        )
        self.assertEqual(status, "Dikkat")
        self.assertTrue(any("05" in w for w in warnings))

        bad_status, _, bad_warnings = evaluate_disk_health(
            windows_health="Healthy",
            predict_failure=True,
            attributes=attrs,
            temperature_c=41,
        )
        self.assertEqual(bad_status, "Kötü")
        self.assertTrue(any("PredictFailure" in w for w in bad_warnings))

    def test_sata_ssd_e7_life_beats_dummy_windows_wear_zero(self) -> None:
        buf = bytearray(512)
        thresh = bytearray(512)

        def _put_attr(slot: int, aid: int, cur: int, worst: int, raw_val: int, thr: int) -> None:
            off = 2 + slot * 12
            buf[off] = aid
            buf[off + 3] = cur
            buf[off + 4] = worst
            buf[off + 5 : off + 11] = raw_val.to_bytes(6, "little")
            thresh[off] = aid
            thresh[off + 1] = thr

        # Mimics HS-SSD-E100 512G: A9=100, E9=100, E7=93 (real life!), while Windows reports Wear=0
        _put_attr(0, 0xA9, 100, 100, 0, 10)
        _put_attr(1, 0xE7, 93, 93, 7, 5)
        _put_attr(2, 0xE9, 100, 100, 11450, 0)
        attrs = parse_ata_smart_buffers(bytes(buf), bytes(thresh))

        status, pct, _ = evaluate_disk_health(
            windows_health="Healthy",
            predict_failure=False,
            attributes=attrs,
            is_ssd=True,
            wear_percent=0,  # Dummy Windows AHCI wear=0 must NOT override E7=93!
            temperature_c=48,
        )
        self.assertEqual(status, "İyi")
        self.assertEqual(pct, 93)

    def test_win32_ioctl_struct_sizes(self) -> None:
        import ctypes
        self.assertEqual(ctypes.sizeof(STORAGE_PROTOCOL_SPECIFIC_DATA), 40)
        ptr_size = ctypes.sizeof(ctypes.c_void_p)
        self.assertEqual(ctypes.sizeof(ATA_PASS_THROUGH_EX), 48 if ptr_size == 8 else 40)
        self.assertEqual(ctypes.sizeof(SCSI_PASS_THROUGH), 56 if ptr_size == 8 else 44)

    def test_parse_nvme_smart_log_and_cdi_health(self) -> None:
        log = bytearray(512)
        log[0] = 0x00  # critical warning
        log[1:3] = (311).to_bytes(2, "little")  # 38 C (311 K)
        log[3] = 100  # available spare
        log[4] = 10   # available spare threshold
        log[5] = 4    # percentage used -> 96% remaining life
        log[32:48] = (2000000).to_bytes(16, "little")  # Data Units Read
        log[48:64] = (4000000).to_bytes(16, "little")  # Data Units Written
        log[96:112] = (500).to_bytes(16, "little")     # Controller Busy Time
        log[112:128] = (350).to_bytes(16, "little")    # Power Cycles
        log[128:144] = (1820).to_bytes(16, "little")   # Power On Hours
        log[144:160] = (12).to_bytes(16, "little")     # Unsafe Shutdowns
        log[160:176] = (0).to_bytes(16, "little")      # Media Errors
        log[176:192] = (0).to_bytes(16, "little")      # Error Info Log Entries

        parsed = parse_nvme_smart_log(bytes(log))
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed.temperature_c, 38)
        self.assertEqual(parsed.remaining_life_percent, 96)
        self.assertEqual(parsed.power_cycles, 350)
        self.assertEqual(parsed.power_on_hours, 1820)
        self.assertGreater(parsed.total_host_writes_gb, 1500)

        attrs = nvme_log_to_cdi_attributes(parsed)
        self.assertEqual(len(attrs), 15)
        self.assertEqual(attrs[0].hex_id, "01")
        self.assertEqual(attrs[14].hex_id, "0F")

        st, pct, warns = evaluate_disk_health(
            windows_health="Healthy",
            predict_failure=False,
            attributes=attrs,
            is_ssd=True,
            nvme_log=parsed,
            temperature_c=38,
        )
        self.assertEqual(st, "İyi")
        self.assertEqual(pct, 96)
        self.assertEqual(warns, [])

        # Critical warning bit -> Bad (Kötü)
        log[0] = 0x04
        bad_log = parse_nvme_smart_log(bytes(log))
        assert bad_log is not None
        bad_st, _, bad_warns = evaluate_disk_health(
            windows_health="Healthy",
            predict_failure=False,
            attributes=nvme_log_to_cdi_attributes(bad_log),
            is_ssd=True,
            nvme_log=bad_log,
            temperature_c=38,
        )
        self.assertEqual(bad_st, "Kötü")
        self.assertTrue(any("Kritik Uyarı" in w for w in bad_warns))

    def test_parse_ata_identify_and_nvme_identify_and_report(self) -> None:
        def _ata_str(text: str, length: int) -> bytes:
            padded = text.ljust(length).encode("ascii")[:length]
            out = bytearray(length)
            for i in range(0, length, 2):
                out[i] = padded[i + 1]
                out[i + 1] = padded[i]
            return bytes(out)

        ident = bytearray(512)
        ident[20:40] = _ata_str("SN123456", 20)
        ident[46:54] = _ata_str("FW01", 8)
        ident[54:94] = _ata_str("HS-SSD-E100 512G", 40)
        ident[76 * 2 : 76 * 2 + 2] = ((1 << 3) | (1 << 8)).to_bytes(2, "little")  # SATA/600 + NCQ
        ident[77 * 2 : 77 * 2 + 2] = (3 << 1).to_bytes(2, "little")               # Current SATA/600
        ident[80 * 2 : 80 * 2 + 2] = (1 << 10).to_bytes(2, "little")              # ACS-3
        ident[82 * 2 : 82 * 2 + 2] = (1 << 0).to_bytes(2, "little")               # SMART
        ident[169 * 2 : 169 * 2 + 2] = (1 << 0).to_bytes(2, "little")             # TRIM
        ident[217 * 2 : 217 * 2 + 2] = (1).to_bytes(2, "little")                  # SSD

        ata_info = parse_ata_identify(bytes(ident))
        self.assertEqual(ata_info.model, "HS-SSD-E100 512G")
        self.assertEqual(ata_info.firmware, "FW01")
        self.assertEqual(ata_info.rotation_rate, "---- (SSD)")
        self.assertEqual(ata_info.transfer_mode, "SATA/600 | SATA/600")
        self.assertEqual(ata_info.standard, "ACS-3")
        self.assertIn("TRIM", ata_info.features)
        self.assertIn("NCQ", ata_info.features)

        nv_ident = bytearray(4096)
        nv_ident[4:24] = b"S64N000001".ljust(20)
        nv_ident[24:64] = b"SAMSUNG MZVL4512HBLU".ljust(40)
        nv_ident[64:72] = b"HXC7002Q"
        nv_ident[80:84] = ((1 << 16) | (4 << 8)).to_bytes(4, "little")  # NVMe 1.4
        nv_ident[525] = 0x01
        nv_info = parse_nvme_identify_controller(bytes(nv_ident))
        self.assertEqual(nv_info.standard, "NVM Express 1.4")
        self.assertIn("VolatileWriteCache", nv_info.features)

        report = format_crystaldiskinfo_report(
            DiskHealthInfo(0, "HS-SSD-E100 512G", "FW01", "SN123456", "Serial ATA", "SSD", 512 * 1024**3, "İyi", 98, 37)
        )
        self.assertIn("HS-SSD-E100 512G", report)
        self.assertIn("İyi (98 %)", report)


class TestIsoAndDismParsers(unittest.TestCase):
    def test_parse_dism_wim_info(self) -> None:
        sample = """
Deployment Image Servicing and Management tool
Version: 10.0.22621.1

Index : 1
Name : Windows 11 Home
Description : Windows 11 Home
Size : 16,543,210,123 bytes

Index : 6
Name : Windows 11 Pro
Description : Windows 11 Pro Edition
Size : 17,123,456,789 bytes
"""
        editions = parse_dism_wim_info(sample)
        self.assertEqual(len(editions), 2)
        self.assertEqual(editions[0].index, 1)
        self.assertEqual(editions[1].name, "Windows 11 Pro")

    def test_parse_dism_progress(self) -> None:
        self.assertEqual(parse_dism_progress("[========================== 45.0%                         ]"), 45.0)
        self.assertEqual(parse_dism_progress("100.0%"), 100.0)
        self.assertIsNone(parse_dism_progress("Applying image"))

    def test_smart_iso_classification_win11_and_linux(self) -> None:
        win11 = classify_iso_structure(
            Path("Win11_24H2_Turkish_x64.iso"),
            6 * 1024**3,
            entries_lower={"setup.exe", "sources", "boot", "efi"},
            has_boot_wim=True,
            has_efi_boot=True,
            has_bios_boot=True,
            install_image_name="install.wim",
            install_image_size_bytes=5 * 1024**3,
            editions=[WimEdition(1, "Windows 11 Pro", "Windows 11 Pro", 16 * 1024**3)],
        )
        self.assertTrue(win11.is_windows_11)
        self.assertTrue(win11.needs_wim_split_for_fat32)
        self.assertTrue(any("TPM" in r for r in win11.recommendations))

        ubuntu = classify_iso_structure(
            Path("ubuntu-24.04-desktop-amd64.iso"),
            5 * 1024**3,
            entries_lower={"casper", "boot/grub", ".disk"},
            has_boot_wim=False,
            has_efi_boot=True,
            has_bios_boot=True,
            install_image_name="",
            install_image_size_bytes=0,
            editions=[],
        )
        self.assertEqual(ubuntu.os_kind, "Linux")
        self.assertFalse(ubuntu.is_windows)
        self.assertTrue(any("DD" in r for r in ubuntu.recommendations))

    def test_oscdimg_bootdata_uses_relative_paths(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hmz space dir ") as tmp:
            root = Path(tmp)
            (root / "efi" / "microsoft" / "boot").mkdir(parents=True)
            (root / "efi" / "microsoft" / "boot" / "efisys.bin").write_bytes(b"efi")
            (root / "boot").mkdir()
            (root / "boot" / "etfsboot.com").write_bytes(b"bios")
            bootdata = build_oscdimg_bootdata(root)
            self.assertNotIn(" ", bootdata)
            self.assertIn(r"boot\etfsboot.com", bootdata)


class TestUnattendXml(unittest.TestCase):
    def test_generate_valid_xml_with_bypasses_and_bitlocker(self) -> None:
        cfg = UnattendConfig(
            locale="tr-TR",
            username="Hamza",
            password="TempPassword123",
            computer_name="HMZ-PC",
            bypass_win11_checks=True,
            bypass_msa=True,
            skip_oobe=True,
            disable_bitlocker=True,
            cleanup_unattend=True,
            product_key="VK7JG-NPHTM-C97JM-9MPGT-3V66T",
            first_logon_commands=("cmd /c echo hello",),
        )
        xml_str = generate_unattend_xml(cfg)
        root = ET.fromstring(xml_str)
        self.assertTrue(root.tag.endswith("unattend"))
        self.assertIn("BypassTPMCheck", xml_str)
        self.assertIn("BypassNRO", xml_str)
        self.assertIn("PreventDeviceEncryption", xml_str)
        self.assertIn("VK7JG-NPHTM-C97JM-9MPGT-3V66T", xml_str)
        self.assertIn("<Name>Hamza</Name>", xml_str)
        self.assertIn("Panther\\unattend.xml", xml_str)

    def test_unattend_validation_rejects_bad_inputs(self) -> None:
        with self.assertRaises(ValueError):
            generate_unattend_xml(UnattendConfig(username="bad/user"))
        with self.assertRaises(ValueError):
            generate_unattend_xml(UnattendConfig(computer_name="123456"))
        with self.assertRaises(ValueError):
            generate_unattend_xml(UnattendConfig(product_key="INVALID-KEY"))


class TestOnlineOfflineAndSecurity(unittest.TestCase):
    def test_online_target_detection_prevents_error_87(self) -> None:
        self.assertTrue(is_online_target("online"))
        self.assertTrue(is_online_target(None))
        self.assertTrue(is_online_target("C:\\"))
        self.assertEqual(_dism_target_arg("C:\\"), (True, "/Online"))
        self.assertEqual(_dism_target_arg("W:\\"), (False, "/Image:W:\\"))
        self.assertEqual(_image_argument("W"), "W:\\")

    def test_catalog_trusted_hosts_and_download_dialog_parser(self) -> None:
        self.assertTrue(is_trusted_catalog_download_url("https://catalog.s.download.windowsupdate.com/c/msdownload/test.cab"))
        self.assertTrue(is_trusted_catalog_download_url("https://catalog.sf.dl.delivery.mp.microsoft.com/filestreamingservice/a.msu"))
        self.assertTrue(is_trusted_catalog_download_url("http://download.windowsupdate.com/d/msdownload/a.cab"))
        self.assertFalse(is_trusted_catalog_download_url("https://evil.example.com/a.msu"))
        self.assertFalse(is_trusted_catalog_download_url("file:///C:/Windows/win.ini"))

        html = (
            "downloadInformation[0].files[0] = new Object();"
            "downloadInformation[0].files[0].url = 'https://catalog.s.download.windowsupdate.com/a.cab';"
            "downloadInformation[0].files[0].fileName = 'test.cab';"
            "downloadInformation[0].files[0].sha256 = 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=';"
            "downloadInformation[0].allFilesExist = true;"
        )
        files = parse_download_dialog_html(html)
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].file_name, "test.cab")
        self.assertEqual(len(files[0].sha256), 64)

    def test_updater_repo_lock_and_toctou_verify(self) -> None:
        self.assertTrue(_is_trusted_repo_asset_url("https://github.com/HMZSTUDIOS98/HMZtoHDD/releases/download/v6.0.2763-alpha/HMZtoHDD-v6.0.2763-alpha-Setup.exe"))
        self.assertFalse(_is_trusted_repo_asset_url("https://github.com/attacker/fake/releases/download/v9/setup.exe"))

        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "fake_setup.exe"
            payload = b"MZ" + b"\x00" * 1024
            exe.write_bytes(payload)
            good_hash = hashlib.sha256(payload).hexdigest()
            self.assertEqual(verify_setup_file(exe, good_hash), good_hash)
            # Simulate TOCTOU tampering after download
            exe.write_bytes(b"MZ" + b"\xff" * 1024)
            with self.assertRaises(RuntimeError):
                verify_setup_file(exe, good_hash)

    def test_privileges_safe_quoting(self) -> None:
        quoted = format_elevation_params([r'C:\Users\Test\My "Quoted" ISO\win.iso'], frozen=True)
        self.assertIn(r'\"Quoted\"', quoted)

    def test_sha256_and_free_space(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "sample.bin"
            f.write_bytes(b"hmztohdd-nt6")
            self.assertEqual(compute_file_sha256(f), hashlib.sha256(b"hmztohdd-nt6").hexdigest())
        enough, free_b, _ = check_free_space(Path("."), 1024)
        self.assertTrue(enough)
        self.assertGreater(free_b, 0)
        with self.assertRaises(RuntimeError):
            require_free_space(Path("."), 10**18, "Test")


class TestExtendedFeatures(unittest.TestCase):
    def test_diskpart_split_and_winre(self) -> None:
        script = build_diskpart_script(
            1, boot_mode="UEFI", efi_letter="S", windows_letter="W", windows_size_mb=61440, create_winre=True
        )
        self.assertIn("create partition primary size=61440", script)
        self.assertIn('label="Recovery"', script)
        self.assertIn('label="Data"', script)

    def test_appx_classification(self) -> None:
        store = classify_appx_package(AppxPackageInfo("Microsoft Store", "Microsoft.WindowsStore_1.0", "1.0"))
        self.assertFalse(store.recommend_remove)
        bing = classify_appx_package(AppxPackageInfo("Bing News", "Microsoft.BingNews_1.0", "1.0"))
        self.assertTrue(bing.recommend_remove)
        clipchamp = classify_appx_package(AppxPackageInfo("Clipchamp", "Microsoft.Clipchamp_1.0", "1.0"))
        self.assertTrue(clipchamp.comprehensive_candidate)

    def test_catalog_table_parser(self) -> None:
        html = """
        <table>
          <tr id="12345678-1234-1234-1234-1234567890ab_R0">
            <td><input type="checkbox"/></td>
            <td>2026-12 Cumulative Update for Windows 11 (KB5000001)</td>
            <td>Windows 11</td>
            <td>Security Updates</td>
            <td>12/10/2026</td>
            <td>n/a</td>
            <td>650 MB</td>
          </tr>
        </table>
        """
        parser = _CatalogTableParser()
        parser.feed(html)
        self.assertEqual(len(parser.items), 1)
        self.assertIn("KB5000001", parser.items[0].title)

    def test_repair_source_validation(self) -> None:
        from hmz.core.catalog import OfflineWindowsInfo
        from hmz.core.repair_manager import RepairImage, validate_repair_source

        target = OfflineWindowsInfo("online", "Windows 11 Pro", "24H2", "26100", "Professional", "x64", frozenset())
        ok_img = RepairImage(1, "Windows 11 Pro", "x64", "10.0.26100.1", "Professional", "install.wim", "wim")
        validate_repair_source(target, ok_img)
        bad_arch = RepairImage(1, "Windows 11 Pro", "ARM64", "10.0.26100.1", "Professional", "install.wim", "wim")
        with self.assertRaises(ValueError):
            validate_repair_source(target, bad_arch)

    def test_version_and_nt6_identity(self) -> None:
        self.assertEqual(hmz.__version__, "6.0.2763-alpha")
        self.assertEqual(hmz.__nt_version__, "NT 6.0")
        self.assertEqual(hmz.__build__, 2763)
        self.assertEqual(parse_version("v6.0.2763-alpha"), (6, 0, 2763))
        self.assertTrue(is_newer_version("v6.0.2763-alpha", "5.0.7000-alpha"))
        self.assertFalse(is_newer_version("5.0.7000-alpha", "6.0.2763-alpha"))

        md = format_github_releases_markdown(
            [
                {
                    "tag_name": "v6.0.2763-alpha",
                    "name": "HMZtoHDD v6.0.2763-alpha",
                    "published_at": "2026-12-25T10:00:00Z",
                    "body": "### Yenilikler\n- Test maddesi",
                    "html_url": "https://github.com/HMZSTUDIOS98/HMZtoHDD/releases/tag/v6.0.2763-alpha",
                    "draft": False,
                }
            ],
            current_version="6.0.2763-alpha",
        )
        self.assertIn("`Mevcut Sürüm`", md)
        self.assertIn("### Yenilikler", md)

    def test_import_all_ui_modules(self) -> None:
        import hmz.ui.main_window  # noqa: F401
        import hmz.ui.widgets.about_tab  # noqa: F401
        import hmz.ui.widgets.disk_health_tab  # noqa: F401
        import hmz.ui.widgets.feedback_tab  # noqa: F401
        import hmz.ui.widgets.install_tab  # noqa: F401
        import hmz.ui.widgets.iso_tab  # noqa: F401
        import hmz.ui.widgets.media_tab  # noqa: F401
        import hmz.ui.widgets.offline_tab  # noqa: F401
        import hmz.ui.widgets.repair_tab  # noqa: F401
        import hmz.ui.widgets.update_tab  # noqa: F401


if __name__ == "__main__":
    unittest.main()
