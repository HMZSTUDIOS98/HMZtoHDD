"""CrystalDiskInfo-parity S.M.A.R.T. health evaluation engine, reporting, and disk repair helpers."""

from __future__ import annotations

import json
import re
import shutil
import threading
from dataclasses import dataclass, field
from typing import Callable

from hmz.core.runner import run_command, run_powershell
from hmz.core.smart_ioctl import NvmeSmartLog, probe_disk_hardware

ATA_SMART_NAMES: dict[int, str] = {
    0x01: "Okuma Hata Oranı (Read Error Rate)",
    0x02: "Aktarım Performansı (Throughput Performance)",
    0x03: "Dönüş Hızı Başlatma Süresi (Spin-Up Time)",
    0x04: "Başlatma / Durdurma Sayısı (Start/Stop Count)",
    0x05: "Yeniden Atanan Sektör Sayısı (Reallocated Sectors Count)",
    0x07: "Arama Hata Oranı (Seek Error Rate)",
    0x08: "Arama Süresi Performansı (Seek Time Performance)",
    0x09: "Çalışma Saati (Power-On Hours)",
    0x0A: "Motor Yeniden Deneme Sayısı (Spin Retry Count)",
    0x0C: "Açılma Sayısı (Power Cycle Count)",
    0xA0: "Düzeltilemeyen Sektör Sayısı (Uncorrectable Sector Count)",
    0xA1: "Geçerli Yedek Bloklar (Valid Spare Blocks)",
    0xA3: "İlk Geçersiz Bloklar (Initial Invalid Blocks)",
    0xA4: "Toplam Silme Sayısı (Total Erase Count)",
    0xA5: "Maksimum Silme Sayısı (Maximum Erase Count)",
    0xA6: "Minimum Silme Sayısı (Minimum Erase Count)",
    0xA7: "Ortalama Silme Sayısı (Average Erase Count)",
    0xA9: "Kalan Ömür Yüzdesi (Remaining Lifetime %)",
    0xAA: "Kullanılabilir Yedek Bloklar (Available Reserved Space)",
    0xAB: "Program Başarısızlık Sayısı (SSD Program Fail Count)",
    0xAC: "Silme Başarısızlık Sayısı (SSD Erase Fail Count)",
    0xAD: "Ortalama Yıpranma Sayısı (SSD Wear Leveling Count)",
    0xAE: "Beklenmedik Güç Kesintisi (Unexpected Power Loss)",
    0xB1: "Yıpranma Aralığı Farkı (Wear Range Delta)",
    0xB5: "Program Hata Sayısı (Program Fail Count Total)",
    0xB6: "Silme Hata Sayısı (Erase Fail Count Total)",
    0xB7: "SATA Aşağı Çekme Sayısı (SATA Downshift Error Count)",
    0xB8: "Uçtan Uca Hata (End-to-End Error)",
    0xBB: "Bildirilen Düzeltilemeyen Hatalar (Reported Uncorrectable)",
    0xBC: "Komut Zaman Aşımı (Command Timeout)",
    0xBD: "Yüksek Uçuş Yazmaları (High Fly Writes)",
    0xBE: "Hava Akışı Sıcaklığı (Airflow Temperature)",
    0xBF: "G-Sense Darbe Hata Oranı (G-Sense Error Rate)",
    0xC0: "Güç Kesintisi Geri Çekme (Power-Off Retract Count)",
    0xC1: "Yükleme / Boşaltma Döngüsü (Load/Unload Cycle Count)",
    0xC2: "Sıcaklık (Temperature)",
    0xC3: "Donanım ECC Kurtarılan (Hardware ECC Recovered)",
    0xC4: "Yeniden Atama Olay Sayısı (Reallocation Event Count)",
    0xC5: "Bekleyen Bozuk Sektör Sayısı (Current Pending Sector Count)",
    0xC6: "Düzeltilemeyen Sektör Sayısı (Uncorrectable Sector Count)",
    0xC7: "UltraDMA CRC Hata Sayısı (UltraDMA CRC Error Count)",
    0xC8: "Yazma Hata Oranı (Multi-Zone Error Rate)",
    0xCA: "Kullanılan Ömür Yüzdesi (Percent Lifetime Used)",
    0xE6: "Medya Yıpranma Göstergesi (Drive Life Protection Status)",
    0xE7: "Kalan SSD Ömrü (SSD Life Left)",
    0xE8: "Kullanılabilir Yedek Alan (Available Reserved Space)",
    0xE9: "Medya Yıpranma Göstergesi (Media Wearout Indicator)",
    0xF1: "Toplam Host Yazma (Total Host Writes)",
    0xF2: "Toplam Host Okuma (Total Host Reads)",
    0xF5: "Kalan Ömür (Remaining Life / Flash Writes)",
    0xF9: "Toplam NAND Yazma (NAND Writes 1GiB)",
}

# Exact CrystalDiskInfo default Caution sector IDs (AtaSmart.cpp CheckDiskStatus: 05, C5, C6 >= 1)
_CDI_CAUTION_SECTOR_IDS = {0x05, 0xC5, 0xC6}
# SSD remaining life attributes (Current normalized 0..100 representing remaining %)
_SSD_LIFE_REMAINING_IDS = (0xE7, 0xE9, 0xA9, 0xAD, 0xF5)
_CDI_DEFAULT_LIFE_CAUTION = 10


@dataclass(frozen=True)
class SmartAttribute:
    """Single S.M.A.R.T. attribute row modeled directly after CrystalDiskInfo."""

    attr_id: int
    hex_id: str
    name: str
    current: int | None
    worst: int | None
    threshold: int | None
    raw_value: int
    raw_hex: str
    status: str  # "İyi", "Dikkat", "Kötü"


@dataclass
class DiskHealthInfo:
    """Complete CrystalDiskInfo-parity health snapshot for one physical disk."""

    disk_number: int
    model: str
    firmware: str
    serial_number: str
    interface: str
    media_type: str
    size_bytes: int
    health_status: str  # "İyi", "Dikkat", "Kötü", "Bilinmiyor"
    health_percent: int | None = None
    temperature_c: int | None = None
    power_on_hours: int | None = None
    power_on_count: int | None = None
    total_host_reads_gb: int | None = None
    total_host_writes_gb: int | None = None
    rotation_rate: str = "—"
    transfer_mode: str = "—"
    standard: str = "—"
    probe_method: str = "WMI / Depolama"
    read_errors: int | None = None
    write_errors: int | None = None
    wear_percent: int | None = None
    predict_failure: bool = False
    features: list[str] = field(default_factory=list)
    attributes: list[SmartAttribute] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    volumes: list[str] = field(default_factory=list)

    @property
    def size_gb(self) -> float:
        return round(self.size_bytes / (1024**3), 1)

    @property
    def is_risky(self) -> bool:
        return self.health_status in {"Dikkat", "Kötü"} or self.predict_failure


def parse_ata_smart_buffers(
    vendor_data: bytes | list[int],
    thresholds_data: bytes | list[int] | None = None,
) -> list[SmartAttribute]:
    """Parse 512-byte ATA S.M.A.R.T. vendor data and threshold table using CrystalDiskInfo rules."""
    raw = bytes(vendor_data)
    thresh_map: dict[int, int] = {}
    if thresholds_data:
        tb = bytes(thresholds_data)
        for offset in range(2, min(len(tb), 362), 12):
            if offset + 12 > len(tb):
                break
            tid = tb[offset]
            if tid != 0:
                thresh_map[tid] = tb[offset + 1]

    attrs: list[SmartAttribute] = []
    for offset in range(2, min(len(raw), 362), 12):
        if offset + 12 > len(raw):
            break
        entry = raw[offset : offset + 12]
        attr_id = entry[0]
        if attr_id == 0:
            continue
        current = entry[3]
        worst = entry[4]
        raw_bytes = entry[5:11]
        raw_val = int.from_bytes(raw_bytes, "little")
        raw_hex = f"{raw_val:012X}"
        threshold = thresh_map.get(attr_id, 0)

        # CrystalDiskInfo per-attribute status rules
        status = "İyi"
        if threshold > 0 and current <= threshold:
            status = "Kötü"
        elif attr_id in _CDI_CAUTION_SECTOR_IDS and (raw_val & 0xFFFFFFFF) >= 1:
            status = "Dikkat"
        elif attr_id == 0xC4 and (raw_val & 0xFFFF) >= 1:
            status = "Dikkat"
        elif attr_id in (0xC2, 0xBE):
            temp = raw_bytes[0]
            if 60 <= temp <= 120:
                status = "Kötü"
            elif 50 <= temp < 60:
                status = "Dikkat"
        elif attr_id in _SSD_LIFE_REMAINING_IDS and 0 <= current <= 100:
            if current == 0:
                status = "Kötü"
            elif current <= _CDI_DEFAULT_LIFE_CAUTION:
                status = "Dikkat"

        attrs.append(
            SmartAttribute(
                attr_id=attr_id,
                hex_id=f"{attr_id:02X}",
                name=ATA_SMART_NAMES.get(attr_id, f"Üreticiye Özel Öznitelik (0x{attr_id:02X})"),
                current=current,
                worst=worst,
                threshold=threshold,
                raw_value=raw_val,
                raw_hex=raw_hex,
                status=status,
            )
        )
    return attrs


def nvme_log_to_cdi_attributes(log: NvmeSmartLog) -> list[SmartAttribute]:
    """Convert NVMe SMART Log Page 0x02 into CrystalDiskInfo's exact 01..0F attribute table."""
    crit_status = "Kötü" if log.critical_warning != 0 else "İyi"
    temp_status = "Kötü" if log.temperature_c >= 60 else ("Dikkat" if log.temperature_c >= 50 else "İyi")
    spare_status = (
        "Kötü"
        if (log.available_spare_threshold > 0 and log.available_spare <= log.available_spare_threshold)
        else "İyi"
    )
    life_left = log.remaining_life_percent
    used_status = "Kötü" if life_left <= 0 else ("Dikkat" if life_left <= _CDI_DEFAULT_LIFE_CAUTION else "İyi")
    media_status = "Dikkat" if log.media_errors > 0 else "İyi"

    raw_rows: list[tuple[int, str, int, str]] = [
        (0x01, "Kritik Uyarı (Critical Warning)", log.critical_warning, crit_status),
        (0x02, "Bileşik Sıcaklık (Composite Temperature)", log.temperature_k, temp_status),
        (0x03, "Kullanılabilir Yedek (Available Spare)", log.available_spare, spare_status),
        (0x04, "Kullanılabilir Yedek Eşiği (Available Spare Threshold)", log.available_spare_threshold, "İyi"),
        (0x05, "Kullanılan Ömür Yüzdesi (Percentage Used)", log.percentage_used, used_status),
        (0x06, "Okunan Veri Birimi (Data Units Read)", log.data_units_read, "İyi"),
        (0x07, "Yazılan Veri Birimi (Data Units Written)", log.data_units_written, "İyi"),
        (0x08, "Host Okuma Komutları (Host Read Commands)", log.host_read_commands, "İyi"),
        (0x09, "Host Yazma Komutları (Host Write Commands)", log.host_write_commands, "İyi"),
        (0x0A, "Denetleyici Meşgul Süresi (Controller Busy Time)", log.controller_busy_time, "İyi"),
        (0x0B, "Açılma Sayısı (Power Cycles)", log.power_cycles, "İyi"),
        (0x0C, "Çalışma Saati (Power On Hours)", log.power_on_hours, "İyi"),
        (0x0D, "Güvenli Olmayan Kapanmalar (Unsafe Shutdowns)", log.unsafe_shutdowns, "İyi"),
        (0x0E, "Medya ve Veri Bütünlüğü Hataları (Media and Data Integrity Errors)", log.media_errors, media_status),
        (0x0F, "Hata Günlüğü Giriş Sayısı (Number of Error Information Log Entries)", log.error_log_entries, "İyi"),
    ]
    if log.temp_sensor_1_c is not None:
        raw_rows.append((0x10, "Sıcaklık Sensörü 1 (Temperature Sensor 1)", log.temp_sensor_1_c + 273, "İyi"))
    if log.temp_sensor_2_c is not None:
        raw_rows.append((0x11, "Sıcaklık Sensörü 2 (Temperature Sensor 2)", log.temp_sensor_2_c + 273, "İyi"))

    return [
        SmartAttribute(
            attr_id=aid,
            hex_id=f"{aid:02X}",
            name=name,
            current=None,
            worst=None,
            threshold=None,
            raw_value=val,
            raw_hex=f"{val:012X}",
            status=st,
        )
        for aid, name, val, st in raw_rows
    ]


def evaluate_disk_health(
    *,
    windows_health: str,
    predict_failure: bool,
    attributes: list[SmartAttribute],
    is_ssd: bool = False,
    nvme_log: NvmeSmartLog | None = None,
    temperature_c: int | None = None,
    wear_percent: int | None = None,
    read_errors: int | None = None,
    write_errors: int | None = None,
) -> tuple[str, int | None, list[str]]:
    """CrystalDiskInfo CheckDiskStatus parity evaluator: returns (status, health_percent, warnings)."""
    warnings: list[str] = []
    status = "İyi"
    health_pct: int | None = None

    if nvme_log is not None:
        health_pct = nvme_log.remaining_life_percent
        if nvme_log.critical_warning != 0:
            status = "Kötü"
            warnings.append(f"NVMe Kritik Uyarı bayrağı aktif (0x{nvme_log.critical_warning:02X})! Verilerinizi derhal yedekleyin.")
        if nvme_log.available_spare_threshold > 0 and nvme_log.available_spare <= nvme_log.available_spare_threshold:
            status = "Kötü"
            warnings.append(
                f"NVMe Kullanılabilir Yedek (%{nvme_log.available_spare}) eşiğin (%{nvme_log.available_spare_threshold}) altına düştü."
            )
        if health_pct <= 0:
            status = "Kötü"
            warnings.append("NVMe SSD kalan ömrü %0'a ulaştı (Percentage Used >= 100%).")
        elif health_pct <= _CDI_DEFAULT_LIFE_CAUTION:
            if status != "Kötü":
                status = "Dikkat"
            warnings.append(f"NVMe SSD kalan ömrü düşük: %{health_pct} (CrystalDiskInfo eşiği: %{_CDI_DEFAULT_LIFE_CAUTION}).")
        if nvme_log.media_errors > 0:
            if status != "Kötü":
                status = "Dikkat"
            warnings.append(f"NVMe Medya ve Veri Bütünlüğü Hataları: {nvme_log.media_errors}.")
    else:
        # ATA/SATA CrystalDiskInfo CheckDiskStatus
        if predict_failure:
            status = "Kötü"
            warnings.append("S.M.A.R.T. kritik arıza tahmini (PredictFailure) aktif! Verilerinizi derhal yedekleyin.")

        for attr in attributes:
            if attr.threshold and attr.threshold > 0 and attr.current is not None and attr.current <= attr.threshold:
                status = "Kötü"
                warnings.append(
                    f"[{attr.hex_id}] {attr.name}: üretici eşiğinin altında (Güncel={attr.current}, Eşik={attr.threshold})."
                )
            elif attr.attr_id in _CDI_CAUTION_SECTOR_IDS and (attr.raw_value & 0xFFFFFFFF) >= 1:
                if status != "Kötü":
                    status = "Dikkat"
                warnings.append(f"[{attr.hex_id}] {attr.name}: {attr.raw_value & 0xFFFFFFFF} bozuk/bekleyen sektör tespit edildi.")
            elif attr.attr_id == 0xC4 and (attr.raw_value & 0xFFFF) >= 1:
                if status != "Kötü":
                    status = "Dikkat"
                warnings.append(f"[{attr.hex_id}] {attr.name}: {attr.raw_value & 0xFFFF} yeniden atama olayı.")

        # Extract SSD Remaining Life % just like CrystalDiskInfo GetLife():
        # Always prioritize real hardware ATA S.M.A.R.T. life attributes over Windows
        # Get-StorageReliabilityCounter.Wear (which frequently reports dummy 0 on SATA AHCI).
        if is_ssd or any(a.attr_id in _SSD_LIFE_REMAINING_IDS or a.attr_id == 0xCA for a in attributes):
            # 1. Prefer an attribute actively reporting wear (< 100), e.g. E7=93 when A9/E9 are fixed at 100
            for life_id in _SSD_LIFE_REMAINING_IDS:
                match = next(
                    (a for a in attributes if a.attr_id == life_id and a.current is not None and 0 <= a.current < 100),
                    None,
                )
                if match is not None and match.current is not None:
                    health_pct = match.current
                    break
            # 2. Check 0xCA (Percent Lifetime Used: 100 - raw)
            if health_pct is None:
                ca_attr = next((a for a in attributes if a.attr_id == 0xCA), None)
                if ca_attr is not None:
                    used = ca_attr.raw_value & 0xFF
                    if 0 <= used <= 100:
                        health_pct = 100 - used
            # 3. Otherwise take any valid 0..100 remaining life attribute (brand new SSD at 100%)
            if health_pct is None:
                for life_id in _SSD_LIFE_REMAINING_IDS:
                    match = next(
                        (a for a in attributes if a.attr_id == life_id and a.current is not None and 0 <= a.current <= 100),
                        None,
                    )
                    if match is not None and match.current is not None:
                        health_pct = match.current
                        break

        # 4. Fallback to Windows StorageReliabilityCounter.Wear only when ATA SMART has no life attribute
        if health_pct is None and wear_percent is not None and 0 <= wear_percent <= 100:
            health_pct = max(0, min(100, 100 - wear_percent))

        if health_pct is not None:
            if health_pct <= 0:
                status = "Kötü"
                warnings.append("SSD kalan ömrü %0'a ulaştı.")
            elif health_pct <= _CDI_DEFAULT_LIFE_CAUTION:
                if status != "Kötü":
                    status = "Dikkat"
                warnings.append(f"SSD kalan ömrü düşük: %{health_pct} (eşik: %{_CDI_DEFAULT_LIFE_CAUTION}).")

    win_h = windows_health.strip().casefold()
    if win_h == "unhealthy":
        status = "Kötü"
        warnings.append("Windows Depolama servisi bu diski 'Sağlıksız (Unhealthy)' olarak bildiriyor.")
    elif win_h == "warning":
        if status != "Kötü":
            status = "Dikkat"
        warnings.append("Windows Depolama servisi bu disk için 'Uyarı (Warning)' bildiriyor.")

    if temperature_c is not None:
        if temperature_c >= 60:
            warnings.append(f"Disk sıcaklığı kritik seviyede yüksek: {temperature_c} °C (>= 60 °C).")
            if temperature_c >= 65:
                status = "Kötü"
            elif status != "Kötü":
                status = "Dikkat"
        elif temperature_c >= 50:
            warnings.append(f"Disk sıcaklığı yüksek: {temperature_c} °C (50-59 °C).")

    if (read_errors or 0) > 0 or (write_errors or 0) > 0:
        if status != "Kötü":
            status = "Dikkat"
        warnings.append(
            f"Depolama güvenilirlik sayacı okuma/yazma hatası bildirdi (Okuma: {read_errors or 0}, Yazma: {write_errors or 0})."
        )

    if not attributes and not win_h and temperature_c is None and wear_percent is None and not predict_failure:
        status = "Bilinmiyor"

    return status, health_pct, warnings


def format_crystaldiskinfo_report(disk: DiskHealthInfo) -> str:
    """Format a CrystalDiskInfo-style plain-text inspection report for clipboard/sharing."""
    pct_s = f" ({disk.health_percent} %)" if disk.health_percent is not None else ""
    temp_s = f"{disk.temperature_c} C" if disk.temperature_c is not None else "—"
    lines = [
        "----------------------------------------------------------------------------",
        f"HMZtoHDD Disk Sağlığı Raporu — {disk.model} ({disk.size_gb} GB)",
        "----------------------------------------------------------------------------",
        f"           Model : {disk.model}",
        f"        Firmware : {disk.firmware}",
        f"   Seri Numarası : {disk.serial_number}",
        f"         Arayüz  : {disk.interface}",
        f"   Aktarım Modu  : {disk.transfer_mode}",
        f"  Sürücü Harfi   : {', '.join(disk.volumes) if disk.volumes else '—'}",
        f"        Standart : {disk.standard}",
        f"     Özellikler  : {', '.join(disk.features) if disk.features else '—'}",
        f"   Toplam Okuma  : {f'{disk.total_host_reads_gb} GB' if disk.total_host_reads_gb is not None else '—'}",
        f"   Toplam Yazma  : {f'{disk.total_host_writes_gb} GB' if disk.total_host_writes_gb is not None else '—'}",
        f"     Dönüş Hızı  : {disk.rotation_rate}",
        f"  Açılma Sayısı  : {f'{disk.power_on_count} kez' if disk.power_on_count is not None else '—'}",
        f"   Çalışma Saati : {f'{disk.power_on_hours} saat' if disk.power_on_hours is not None else '—'}",
        f"   Sağlık Durumu : {disk.health_status}{pct_s}",
        f"        Sıcaklık : {temp_s}",
        f"  Okuma Yöntemi  : {disk.probe_method}",
        "",
        "-- S.M.A.R.T. --------------------------------------------------------------",
        "ID  Gnc EnK Eşk Ham Değer     Öznitelik Adı",
    ]
    for a in disk.attributes:
        cur = f"{a.current:3d}" if a.current is not None else " --"
        wst = f"{a.worst:3d}" if a.worst is not None else " --"
        thr = f"{a.threshold:3d}" if a.threshold is not None else " --"
        lines.append(f"{a.hex_id}  {cur} {wst} {thr} {a.raw_hex}  {a.name}")
    if disk.warnings:
        lines.append("")
        lines.append("-- UYARILAR ----------------------------------------------------------------")
        for w in disk.warnings:
            lines.append(f"* {w}")
    return "\n".join(lines) + "\n"


def _query_smartctl_attributes(disk_number: int) -> dict | None:
    smartctl = shutil.which("smartctl")
    if not smartctl:
        return None
    res = run_command([smartctl, "-j", "-a", f"/dev/pd{disk_number}"])
    if not res.stdout.strip():
        return None
    try:
        return json.loads(res.stdout)
    except json.JSONDecodeError:
        return None


def scan_disks_health() -> list[DiskHealthInfo]:
    """Query all physical disks via direct CrystalDiskInfo IOCTLs (NVMe/ATA/SAT) + Windows Storage/WMI fallbacks."""
    ps_script = r"""
    $failMap = @{}
    $smartMap = @{}
    $threshMap = @{}
    try {
        Get-CimInstance -Namespace root\wmi -ClassName MSStorageDriver_FailurePredictStatus -ErrorAction SilentlyContinue | ForEach-Object {
            $failMap[$_.InstanceName] = [bool]$_.PredictFailure
        }
        Get-CimInstance -Namespace root\wmi -ClassName MSStorageDriver_ATAPISmartData -ErrorAction SilentlyContinue | ForEach-Object {
            $smartMap[$_.InstanceName] = @($_.VendorSpecific)
        }
        Get-CimInstance -Namespace root\wmi -ClassName MSStorageDriver_FailurePredictThresholds -ErrorAction SilentlyContinue | ForEach-Object {
            $threshMap[$_.InstanceName] = @($_.VendorSpecific)
        }
    } catch {}

    $wmiDisks = @{}
    try {
        Get-CimInstance Win32_DiskDrive -ErrorAction SilentlyContinue | ForEach-Object {
            $wmiDisks[[int]$_.Index] = [string]$_.PNPDeviceID
        }
    } catch {}

    $physMap = @{}
    try {
        Get-PhysicalDisk -ErrorAction SilentlyContinue | ForEach-Object {
            $pd = $_
            $rel = $null
            try { $rel = $pd | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue } catch {}
            $physMap[[int]$pd.DeviceId] = [PSCustomObject]@{
                firmware = [string]$pd.FirmwareVersion
                media_type = [string]$pd.MediaType
                health_status = [string]$pd.HealthStatus
                bus_type = [string]$pd.BusType
                spindle = if ($null -ne $pd.SpindleSpeed) { [int]$pd.SpindleSpeed } else { $null }
                temp = if ($rel -and $null -ne $rel.Temperature -and $rel.Temperature -gt 0) { [int]$rel.Temperature } else { $null }
                poh = if ($rel -and $null -ne $rel.PowerOnHours -and $rel.PowerOnHours -gt 0) { [int64]$rel.PowerOnHours } else { $null }
                cycles = if ($rel -and $null -ne $rel.StartStopCycleCount -and $rel.StartStopCycleCount -gt 0) { [int64]$rel.StartStopCycleCount } else { $null }
                wear = if ($rel -and $null -ne $rel.Wear) { [int]$rel.Wear } else { $null }
                read_err = if ($rel -and $null -ne $rel.ReadErrorsUncorrected) { [int64]$rel.ReadErrorsUncorrected } else { $null }
                write_err = if ($rel -and $null -ne $rel.WriteErrorsUncorrected) { [int64]$rel.WriteErrorsUncorrected } else { $null }
            }
        }
    } catch {}

    $out = Get-Disk | Sort-Object Number | ForEach-Object {
        $d = $_
        $num = [int]$d.Number
        $pd = $physMap[$num]
        $pnp = $wmiDisks[$num]
        $matchedInstance = $null
        if ($pnp) {
            foreach ($k in $smartMap.Keys) {
                if ($k.ToLowerInvariant().StartsWith($pnp.ToLowerInvariant())) { $matchedInstance = $k; break }
            }
            if (-not $matchedInstance) {
                foreach ($k in $failMap.Keys) {
                    if ($k.ToLowerInvariant().StartsWith($pnp.ToLowerInvariant())) { $matchedInstance = $k; break }
                }
            }
        }
        $vols = @(Get-Partition -DiskNumber $num -ErrorAction SilentlyContinue | Where-Object { $_.DriveLetter -and [int][char]$_.DriveLetter -gt 0 } | ForEach-Object { ([string]$_.DriveLetter) + ":\" })
        [PSCustomObject]@{
            disk_number = $num
            model = [string]$d.FriendlyName
            serial_number = [string]$d.SerialNumber
            interface = if ($pd -and $pd.bus_type) { [string]$pd.bus_type } else { [string]$d.BusType }
            firmware = if ($pd) { [string]$pd.firmware } else { "" }
            media_type = if ($pd -and $pd.media_type) { [string]$pd.media_type } else { "Unspecified" }
            spindle = if ($pd) { $pd.spindle } else { $null }
            size_bytes = [int64]$d.Size
            win_health = if ($pd) { [string]$pd.health_status } else { [string]$d.HealthStatus }
            temperature = if ($pd) { $pd.temp } else { $null }
            power_on_hours = if ($pd) { $pd.poh } else { $null }
            power_on_count = if ($pd) { $pd.cycles } else { $null }
            wear = if ($pd) { $pd.wear } else { $null }
            read_errors = if ($pd) { $pd.read_err } else { $null }
            write_errors = if ($pd) { $pd.write_err } else { $null }
            predict_failure = if ($matchedInstance -and $failMap.ContainsKey($matchedInstance)) { [bool]$failMap[$matchedInstance] } else { $false }
            smart_data = if ($matchedInstance -and $smartMap.ContainsKey($matchedInstance)) { $smartMap[$matchedInstance] } else { $null }
            thresh_data = if ($matchedInstance -and $threshMap.ContainsKey($matchedInstance)) { $threshMap[$matchedInstance] } else { $null }
            volumes = $vols
        }
    }
    @($out) | ConvertTo-Json -Depth 5
    """
    res = run_powershell(ps_script)
    if res.returncode != 0:
        raise RuntimeError(f"Disk sağlık verileri okunamadı:\n{res.stdout}")

    raw = res.stdout.strip()
    if not raw:
        return []
    data = json.loads(raw)
    if isinstance(data, dict):
        data = [data]

    results: list[DiskHealthInfo] = []
    for item in data:
        disk_num = int(item["disk_number"])
        iface_raw = str(item.get("interface", "") or "")
        media = str(item.get("media_type", "") or "Bilinmiyor")
        model = str(item.get("model", f"Disk {disk_num}")).strip()
        firmware = str(item.get("firmware", "")).strip() or "—"
        serial = str(item.get("serial_number", "")).strip() or "—"
        temp_c = item.get("temperature")
        poh = item.get("power_on_hours")
        p_count = item.get("power_on_count")
        wear = item.get("wear")
        read_err = item.get("read_errors")
        write_err = item.get("write_errors")
        predict_fail = bool(item.get("predict_failure", False))

        is_ssd = ("ssd" in media.casefold()) or ("nvme" in iface_raw.casefold()) or (item.get("spindle") == 0)
        rotation_rate = "---- (SSD)" if is_ssd else (f"{item['spindle']} RPM" if item.get("spindle") else "—")
        transfer_mode = "PCIe (NVMe)" if "nvme" in iface_raw.casefold() else ("SATA" if "sata" in iface_raw.casefold() else "—")
        standard = "NVM Express" if "nvme" in iface_raw.casefold() else ("ATA/ACS" if "sata" in iface_raw.casefold() else "—")
        interface_label = {"NVME": "NVM Express", "SATA": "Serial ATA", "USB": "USB (SAT)"}.get(
            iface_raw.upper(), iface_raw or "Bilinmiyor"
        )
        features: list[str] = ["S.M.A.R.T."]
        if is_ssd:
            features.append("TRIM")
        total_reads_gb: int | None = None
        total_writes_gb: int | None = None
        probe_method = "Windows Depolama"
        attrs: list[SmartAttribute] = []
        nvme_log: NvmeSmartLog | None = None

        # 1. CrystalDiskInfo-style direct Windows DeviceIoControl hardware probe (NVMe / ATA / SMART / SAT USB)
        hw = probe_disk_hardware(disk_num, iface_raw)
        if hw.nvme_smart_log is not None:
            nvme_log = hw.nvme_smart_log
            probe_method = hw.probe_method
            attrs = nvme_log_to_cdi_attributes(nvme_log)
            if nvme_log.temperature_c > 0:
                temp_c = nvme_log.temperature_c
            poh = nvme_log.power_on_hours
            p_count = nvme_log.power_cycles
            wear = nvme_log.percentage_used
            total_reads_gb = nvme_log.total_host_reads_gb
            total_writes_gb = nvme_log.total_host_writes_gb
            is_ssd = True
            rotation_rate = "---- (SSD)"
            interface_label = "NVM Express"
            if hw.nvme_identify:
                if hw.nvme_identify.model:
                    model = hw.nvme_identify.model
                if hw.nvme_identify.firmware:
                    firmware = hw.nvme_identify.firmware
                if hw.nvme_identify.serial:
                    serial = hw.nvme_identify.serial
                standard = hw.nvme_identify.standard
                features = hw.nvme_identify.features
        elif hw.ata_smart_data is not None:
            probe_method = hw.probe_method
            attrs = parse_ata_smart_buffers(hw.ata_smart_data, hw.ata_thresholds_data)
            if hw.ata_identify:
                if hw.ata_identify.model:
                    model = hw.ata_identify.model
                if hw.ata_identify.firmware:
                    firmware = hw.ata_identify.firmware
                if hw.ata_identify.serial:
                    serial = hw.ata_identify.serial
                if hw.ata_identify.rotation_rate and hw.ata_identify.rotation_rate != "—":
                    rotation_rate = hw.ata_identify.rotation_rate
                if hw.ata_identify.is_ssd:
                    is_ssd = True
                if hw.ata_identify.transfer_mode:
                    transfer_mode = hw.ata_identify.transfer_mode
                if hw.ata_identify.standard:
                    standard = hw.ata_identify.standard
                if hw.ata_identify.features:
                    features = hw.ata_identify.features

        # 2. Fallback to WMI ATA SMART if direct IOCTL unavailable
        if not attrs and item.get("smart_data"):
            probe_method = "WMI ATA S.M.A.R.T."
            attrs = parse_ata_smart_buffers(item["smart_data"], item.get("thresh_data"))

        # Extract ATA telemetry (Temp, POH, Cycles, Host Reads/Writes) when parsed from ATA SMART
        if nvme_log is None and attrs:
            for a in attrs:
                if a.attr_id in (0xC2, 0xBE) and temp_c is None:
                    cand = a.raw_value & 0xFF
                    if 5 <= cand <= 115:
                        temp_c = cand
                elif a.attr_id == 0x09 and poh is None:
                    poh = a.raw_value & 0xFFFFFF
                elif a.attr_id == 0x0C and p_count is None:
                    p_count = a.raw_value & 0xFFFFFFFF
                elif a.attr_id == 0xF1 and total_writes_gb is None and a.raw_value > 0:
                    # Common SATA SSD convention: 32 MiB units or GiB depending on magnitude
                    total_writes_gb = (a.raw_value * 32) // 1024 if a.raw_value > 100_000 else a.raw_value
                elif a.attr_id == 0xF2 and total_reads_gb is None and a.raw_value > 0:
                    total_reads_gb = (a.raw_value * 32) // 1024 if a.raw_value > 100_000 else a.raw_value

        # 3. Optional smartctl fallback
        if not attrs:
            sc = _query_smartctl_attributes(disk_num)
            if isinstance(sc, dict):
                nvme_dict = sc.get("nvme_smart_health_information_log")
                if isinstance(nvme_dict, dict):
                    probe_method = "smartctl (NVMe)"
                    nvme_log = NvmeSmartLog(
                        critical_warning=int(nvme_dict.get("critical_warning", 0)),
                        temperature_k=int(nvme_dict.get("temperature", 0)) + 273,
                        temperature_c=int(nvme_dict.get("temperature", 0)),
                        available_spare=int(nvme_dict.get("available_spare", 100)),
                        available_spare_threshold=int(nvme_dict.get("available_spare_threshold", 10)),
                        percentage_used=int(nvme_dict.get("percentage_used", 0)),
                        data_units_read=int(nvme_dict.get("data_units_read", 0)),
                        data_units_written=int(nvme_dict.get("data_units_written", 0)),
                        host_read_commands=int(nvme_dict.get("host_reads", 0)),
                        host_write_commands=int(nvme_dict.get("host_writes", 0)),
                        controller_busy_time=int(nvme_dict.get("controller_busy_time", 0)),
                        power_cycles=int(nvme_dict.get("power_cycles", 0)),
                        power_on_hours=int(nvme_dict.get("power_on_hours", 0)),
                        unsafe_shutdowns=int(nvme_dict.get("unsafe_shutdowns", 0)),
                        media_errors=int(nvme_dict.get("media_errors", 0)),
                        error_log_entries=int(nvme_dict.get("num_err_log_entries", 0)),
                    )
                    attrs = nvme_log_to_cdi_attributes(nvme_log)
                    temp_c = nvme_log.temperature_c
                    poh = nvme_log.power_on_hours
                    p_count = nvme_log.power_cycles
                    total_reads_gb = nvme_log.total_host_reads_gb
                    total_writes_gb = nvme_log.total_host_writes_gb

        # 4. Last fallback: synthesize rows from Windows Storage Reliability counters
        if not attrs:
            attrs = _reliability_to_attributes(
                temp_c=temp_c,
                poh=poh,
                wear=wear,
                read_err=read_err,
                write_err=write_err,
                predict_fail=predict_fail,
            )

        status, health_pct, warnings = evaluate_disk_health(
            windows_health=str(item.get("win_health", "")),
            predict_failure=predict_fail,
            attributes=attrs,
            is_ssd=is_ssd,
            nvme_log=nvme_log,
            temperature_c=temp_c,
            wear_percent=wear,
            read_errors=read_err,
            write_errors=write_err,
        )

        results.append(
            DiskHealthInfo(
                disk_number=disk_num,
                model=model,
                firmware=firmware,
                serial_number=serial,
                interface=interface_label,
                media_type="SSD" if is_ssd else media,
                size_bytes=int(item.get("size_bytes", 0)),
                health_status=status,
                health_percent=health_pct,
                temperature_c=temp_c,
                power_on_hours=poh,
                power_on_count=p_count,
                total_host_reads_gb=total_reads_gb,
                total_host_writes_gb=total_writes_gb,
                rotation_rate=rotation_rate,
                transfer_mode=transfer_mode,
                standard=standard,
                probe_method=probe_method,
                read_errors=read_err,
                write_errors=write_err,
                wear_percent=wear,
                predict_failure=predict_fail,
                features=features,
                attributes=attrs,
                warnings=warnings,
                volumes=list(item.get("volumes") or []),
            )
        )
    return results


def _reliability_to_attributes(
    *,
    temp_c: int | None,
    poh: int | None,
    wear: int | None,
    read_err: int | None,
    write_err: int | None,
    predict_fail: bool,
) -> list[SmartAttribute]:
    rows: list[SmartAttribute] = []
    if predict_fail:
        rows.append(SmartAttribute(0x01, "01", "S.M.A.R.T. Arıza Tahmini (PredictFailure)", 1, 1, 10, 1, f"{1:012X}", "Kötü"))
    if temp_c is not None:
        st = "Kötü" if temp_c >= 60 else ("Dikkat" if temp_c >= 50 else "İyi")
        rows.append(SmartAttribute(0xC2, "C2", "Sıcaklık (Temperature °C)", temp_c, temp_c, 0, temp_c, f"{temp_c:012X}", st))
    if poh is not None:
        rows.append(SmartAttribute(0x09, "09", "Çalışma Saati (Power-On Hours)", 100, 100, 0, poh, f"{poh:012X}", "İyi"))
    if wear is not None:
        left = max(0, min(100, 100 - wear))
        st = "Kötü" if left <= 0 else ("Dikkat" if left <= _CDI_DEFAULT_LIFE_CAUTION else "İyi")
        rows.append(SmartAttribute(0xE7, "E7", "Kalan SSD Ömrü (SSD Life Left %)", left, left, 10, wear, f"{wear:012X}", st))
    if read_err is not None:
        st = "Dikkat" if read_err > 0 else "İyi"
        rows.append(SmartAttribute(0xBB, "BB", "Düzeltilemeyen Okuma Hataları", 100, 100, 0, read_err, f"{read_err:012X}", st))
    if write_err is not None:
        st = "Dikkat" if write_err > 0 else "İyi"
        rows.append(SmartAttribute(0xC8, "C8", "Düzeltilemeyen Yazma Hataları", 100, 100, 0, write_err, f"{write_err:012X}", st))
    return rows


def get_disk_health_by_number(disk_number: int) -> DiskHealthInfo | None:
    """Return health snapshot for a single disk (used by Pre-Flight Health Shield)."""
    try:
        for info in scan_disks_health():
            if info.disk_number == disk_number:
                return info
    except Exception:
        return None
    return None


def _clean_volume_letter(drive_letter: str) -> str:
    clean = drive_letter.strip().upper().rstrip("\\/:")
    if not re.fullmatch(r"[A-Z]", clean):
        raise ValueError(f"Geçerli bir sürücü harfi seçin (ör. C veya D): '{drive_letter}'")
    return clean


def run_chkdsk(
    drive_letter: str,
    *,
    mode: str = "scan",
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> int:
    """Run CHKDSK on a volume. mode: 'scan' (online read-only), 'fix' (/f), or 'recover' (/f /r)."""
    letter = _clean_volume_letter(drive_letter)
    m = mode.strip().lower()
    if m == "scan":
        cmd = ["chkdsk", f"{letter}:", "/scan"]
    elif m == "fix":
        cmd = ["chkdsk", f"{letter}:", "/f"]
    elif m == "recover":
        cmd = ["chkdsk", f"{letter}:", "/f", "/r"]
    else:
        raise ValueError(f"Desteklenmeyen CHKDSK modu: {mode}")

    if on_output:
        on_output(f"[Disk Onarım] Çalıştırılıyor: {' '.join(cmd)}")
    res = run_command(cmd, on_output=on_output, cancel_event=cancel_event)
    if res.cancelled:
        raise RuntimeError("CHKDSK işlemi kullanıcı tarafından iptal edildi.")
    if res.returncode not in (0, 1, 2):
        raise RuntimeError(
            f"CHKDSK tamamlanamadı (kod {res.returncode}). Birim kullanımda ise yeniden başlatmada tarama gerekebilir:\n{res.stdout}"
        )
    return res.returncode


def run_ssd_trim(
    drive_letter: str,
    *,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Run Optimize-Volume -ReTrim on a volume."""
    letter = _clean_volume_letter(drive_letter)
    if on_output:
        on_output(f"[Disk Onarım] {letter}:\\ üzerinde SSD TRIM (Optimize-Volume -ReTrim) çalıştırılıyor...")
    res = run_powershell(
        "Optimize-Volume -DriveLetter $env:HMZ_VOL_LETTER -ReTrim -Verbose",
        on_output=on_output,
        cancel_event=cancel_event,
        env={"HMZ_VOL_LETTER": letter},
    )
    if res.cancelled:
        raise RuntimeError("TRIM işlemi iptal edildi.")
    if res.returncode != 0:
        raise RuntimeError(f"SSD TRIM başarısız oldu:\n{res.stdout}")
    if on_output:
        on_output(f"[Disk Onarım] {letter}:\\ TRIM tamamlandı.")
