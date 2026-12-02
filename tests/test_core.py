"""Unit tests for HMZtoWindows core modules."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET

from hmz.core.disk_manager import DiskInfo, build_diskpart_script, prepare_disk_for_install
from hmz.core.installer import parse_dism_progress
from hmz.core.iso_manager import parse_dism_wim_info
from hmz.core.unattend import UnattendConfig, generate_unattend_xml
from hmz.core.updater import is_newer_version, parse_version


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


class TestIsoAndDismParsers(unittest.TestCase):
    def test_parse_dism_wim_info(self) -> None:
        sample = """
Deployment Image Servicing and Management tool
Version: 10.0.22621.1

Details for image : E:\\sources\\install.wim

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
        self.assertEqual(editions[0].name, "Windows 11 Home")
        self.assertEqual(editions[1].index, 6)
        self.assertEqual(editions[1].name, "Windows 11 Pro")
        self.assertEqual(editions[1].size_bytes, 17123456789)

    def test_parse_dism_progress(self) -> None:
        self.assertEqual(parse_dism_progress("[========================== 45.0%                         ]"), 45.0)
        self.assertEqual(parse_dism_progress("100.0%"), 100.0)
        self.assertIsNone(parse_dism_progress("Applying image"))


class TestUnattendXml(unittest.TestCase):
    def test_generate_valid_xml_with_bypasses(self) -> None:
        cfg = UnattendConfig(
            locale="tr-TR",
            username="Hamza",
            computer_name="HMZ-PC",
            bypass_win11_checks=True,
            bypass_msa=True,
            skip_oobe=True,
        )
        xml_str = generate_unattend_xml(cfg)
        root = ET.fromstring(xml_str)
        self.assertTrue(root.tag.endswith("unattend"))
        self.assertIn("BypassTPMCheck", xml_str)
        self.assertIn("BypassNRO", xml_str)
        self.assertIn("<Name>Hamza</Name>", xml_str)
        self.assertIn("<ComputerName>HMZ-PC</ComputerName>", xml_str)


class TestUpdaterAndUiImports(unittest.TestCase):
    def test_version_comparison(self) -> None:
        self.assertEqual(parse_version("v0.2.1"), (0, 2, 1))
        self.assertTrue(is_newer_version("v0.2.0", "0.1.0"))
        self.assertFalse(is_newer_version("0.1.0", "0.1.0"))

    def test_import_main_window(self) -> None:
        import hmz.ui.main_window  # noqa: F401
        import hmz.ui.widgets.about_tab  # noqa: F401
        import hmz.ui.widgets.update_tab  # noqa: F401


if __name__ == "__main__":
    unittest.main()
