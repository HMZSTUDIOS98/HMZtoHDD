"""CrystalDiskInfo-style low-level Windows DeviceIoControl S.M.A.R.T. & Identify reader (NVMe + ATA + SAT USB)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from dataclasses import dataclass, field

# --- Win32 File / Handle constants ---
_GENERIC_READ = 0x80000000
_GENERIC_WRITE = 0x40000000
_FILE_SHARE_READ = 0x00000001
_FILE_SHARE_WRITE = 0x00000002
_OPEN_EXISTING = 3
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

# --- Exact Windows SDK IOCTL control codes ---
# CTL_CODE(dev, func, method, access) = (dev << 16) | (access << 14) | (func << 2) | method
IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400
IOCTL_ATA_PASS_THROUGH = 0x0004D02C
IOCTL_SCSI_PASS_THROUGH = 0x0004D004
SMART_RCV_DRIVE_DATA = 0x0007C088

# Storage query constants (ntddstor.h)
_STORAGE_ADAPTER_PROTOCOL_SPECIFIC_PROPERTY = 48
_STORAGE_DEVICE_PROTOCOL_SPECIFIC_PROPERTY = 49
_PROPERTY_STANDARD_QUERY = 0
_PROTOCOL_TYPE_NVME = 3
_NVME_DATA_TYPE_IDENTIFY = 1
_NVME_DATA_TYPE_LOG_PAGE = 2
_NVME_LOG_PAGE_HEALTH_INFO = 0x02

# ATA / SMART constants
_ATA_FLAGS_DRDY_REQUIRED = 0x01
_ATA_FLAGS_DATA_IN = 0x02
_ATA_CMD_IDENTIFY_DEVICE = 0xEC
_ATA_CMD_SMART = 0xB0
_SMART_READ_DATA = 0xD0
_SMART_READ_THRESHOLDS = 0xD1
_SMART_CYL_LOW = 0x4F
_SMART_CYL_HI = 0xC2

# SCSI / SAT constants
_SCSI_IOCTL_DATA_IN = 1


# --- Exact Windows SDK C Structures ---
class STORAGE_PROPERTY_QUERY(ctypes.Structure):
    _fields_ = [
        ("PropertyId", wintypes.DWORD),
        ("QueryType", wintypes.DWORD),
        ("AdditionalParameters", wintypes.BYTE * 1),
    ]


class STORAGE_PROTOCOL_SPECIFIC_DATA(ctypes.Structure):
    """Exact 40-byte ntddstor.h STORAGE_PROTOCOL_SPECIFIC_DATA (10 DWORDs)."""

    _fields_ = [
        ("ProtocolType", wintypes.DWORD),
        ("DataType", wintypes.DWORD),
        ("ProtocolDataRequestValue", wintypes.DWORD),
        ("ProtocolDataRequestSubValue", wintypes.DWORD),
        ("ProtocolDataOffset", wintypes.DWORD),
        ("ProtocolDataLength", wintypes.DWORD),
        ("FixedProtocolReturnData", wintypes.DWORD),
        ("ProtocolDataRequestSubValue2", wintypes.DWORD),
        ("ProtocolDataRequestSubValue3", wintypes.DWORD),
        ("ProtocolDataRequestSubValue4", wintypes.DWORD),
    ]


class ATA_PASS_THROUGH_EX(ctypes.Structure):
    """Exact ntddscsi.h ATA_PASS_THROUGH_EX (48 bytes on x64, 40 bytes on x86)."""

    _fields_ = [
        ("Length", wintypes.USHORT),
        ("AtaFlags", wintypes.USHORT),
        ("PathId", wintypes.BYTE),
        ("TargetId", wintypes.BYTE),
        ("Lun", wintypes.BYTE),
        ("ReservedAsUchar", wintypes.BYTE),
        ("DataTransferLength", wintypes.DWORD),
        ("TimeOutValue", wintypes.DWORD),
        ("ReservedAsUlong", wintypes.DWORD),
        ("DataBufferOffset", ctypes.c_size_t),
        ("PreviousTaskFile", wintypes.BYTE * 8),
        ("CurrentTaskFile", wintypes.BYTE * 8),
    ]


class SCSI_PASS_THROUGH(ctypes.Structure):
    """Exact ntddscsi.h SCSI_PASS_THROUGH (56 bytes on x64, 44 bytes on x86)."""

    _fields_ = [
        ("Length", wintypes.USHORT),
        ("ScsiStatus", wintypes.BYTE),
        ("PathId", wintypes.BYTE),
        ("TargetId", wintypes.BYTE),
        ("Lun", wintypes.BYTE),
        ("CdbLength", wintypes.BYTE),
        ("SenseInfoLength", wintypes.BYTE),
        ("DataIn", wintypes.BYTE),
        ("DataTransferLength", wintypes.DWORD),
        ("TimeOutValue", wintypes.DWORD),
        ("DataBufferOffset", ctypes.c_size_t),
        ("SenseInfoOffset", wintypes.DWORD),
        ("Cdb", wintypes.BYTE * 16),
    ]


class IDEREGS(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("bFeaturesReg", wintypes.BYTE),
        ("bSectorCountReg", wintypes.BYTE),
        ("bSectorNumberReg", wintypes.BYTE),
        ("bCylLowReg", wintypes.BYTE),
        ("bCylHighReg", wintypes.BYTE),
        ("bDriveHeadReg", wintypes.BYTE),
        ("bCommandReg", wintypes.BYTE),
        ("bReserved", wintypes.BYTE),
    ]


class SENDCMDINPARAMS(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("cBufferSize", wintypes.DWORD),
        ("irDriveRegs", IDEREGS),
        ("bDriveNumber", wintypes.BYTE),
        ("bReserved", wintypes.BYTE * 3),
        ("dwReserved", wintypes.DWORD * 4),
        ("bBuffer", wintypes.BYTE * 1),
    ]


class DRIVERSTATUS(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("bDriverError", wintypes.BYTE),
        ("bIDEStatus", wintypes.BYTE),
        ("bReserved", wintypes.BYTE * 2),
        ("dwReserved", wintypes.DWORD * 2),
    ]


class SENDCMDOUTPARAMS(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("cBufferSize", wintypes.DWORD),
        ("driverStatus", DRIVERSTATUS),
        ("bBuffer", wintypes.BYTE * 512),
    ]


@dataclass
class AtaIdentifyInfo:
    """Decoded ATA IDENTIFY DEVICE (512-byte) fields matching CrystalDiskInfo."""

    model: str = ""
    firmware: str = ""
    serial: str = ""
    rotation_rate: str = ""  # "---- (SSD)" or e.g. "7200 RPM"
    is_ssd: bool = False
    transfer_mode: str = ""  # e.g. "SATA/600 | SATA/600"
    standard: str = ""  # e.g. "ACS-3"
    features: list[str] = field(default_factory=list)


@dataclass
class NvmeIdentifyInfo:
    """Decoded NVMe Identify Controller (4096-byte) fields matching CrystalDiskInfo."""

    model: str = ""
    firmware: str = ""
    serial: str = ""
    standard: str = "NVM Express"
    features: list[str] = field(default_factory=list)


@dataclass
class NvmeSmartLog:
    """Decoded 512-byte NVMe SMART / Health Information Log (Log Page 0x02)."""

    critical_warning: int
    temperature_k: int
    temperature_c: int
    available_spare: int
    available_spare_threshold: int
    percentage_used: int
    data_units_read: int
    data_units_written: int
    host_read_commands: int
    host_write_commands: int
    controller_busy_time: int
    power_cycles: int
    power_on_hours: int
    unsafe_shutdowns: int
    media_errors: int
    error_log_entries: int
    temp_sensor_1_c: int | None = None
    temp_sensor_2_c: int | None = None

    @property
    def remaining_life_percent(self) -> int:
        return max(0, min(100, 100 - self.percentage_used))

    @property
    def total_host_reads_gb(self) -> int:
        # 1 data unit = 1000 * 512 bytes = 512,000 bytes; CrystalDiskInfo uses GB = units * 512000 / 10^9 (or GiB / 1024^3)
        return int((self.data_units_read * 512_000) // (1024**3))

    @property
    def total_host_writes_gb(self) -> int:
        return int((self.data_units_written * 512_000) // (1024**3))


@dataclass
class HardwareProbeResult:
    """Unified hardware S.M.A.R.T. probe result for a physical drive."""

    probe_method: str = ""  # "NVMe IOCTL", "ATA Pass-Through", "SMART IOCTL", "SAT (USB)", ""
    ata_identify: AtaIdentifyInfo | None = None
    ata_smart_data: bytes | None = None
    ata_thresholds_data: bytes | None = None
    nvme_identify: NvmeIdentifyInfo | None = None
    nvme_smart_log: NvmeSmartLog | None = None


def _swap_ata_string(raw: bytes) -> str:
    """ATA IDENTIFY strings are big-endian 16-bit word-swapped ASCII."""
    swapped = bytearray(len(raw))
    for i in range(0, len(raw) - 1, 2):
        swapped[i] = raw[i + 1]
        swapped[i + 1] = raw[i]
    return bytes(swapped).decode("ascii", errors="ignore").strip("\x00 ").strip()


def parse_ata_identify(data: bytes) -> AtaIdentifyInfo:
    """Parse 512-byte ATA IDENTIFY DEVICE response just like CrystalDiskInfo."""
    if len(data) < 512:
        return AtaIdentifyInfo()

    def _word(idx: int) -> int:
        return int.from_bytes(data[idx * 2 : idx * 2 + 2], "little")

    serial = _swap_ata_string(data[20:40])
    firmware = _swap_ata_string(data[46:54])
    model = _swap_ata_string(data[54:94])

    # Word 217: Nominal Media Rotation Rate (1 = SSD, 0x0401..0xFFFE = RPM)
    rpm_word = _word(217)
    is_ssd = rpm_word == 1
    if is_ssd:
        rotation_rate = "---- (SSD)"
    elif 0x0401 <= rpm_word <= 0xFFFE:
        rotation_rate = f"{rpm_word} RPM"
    else:
        rotation_rate = "—"

    # Word 76 (SATA capabilities) & Word 77 (current negotiated SATA speed)
    w76 = _word(76)
    w77 = _word(77)
    max_sata = ""
    if w76 not in (0, 0xFFFF):
        if w76 & (1 << 3):
            max_sata = "SATA/600"
        elif w76 & (1 << 2):
            max_sata = "SATA/300"
        elif w76 & (1 << 1):
            max_sata = "SATA/150"
    cur_code = (w77 >> 1) & 0x07 if w77 not in (0, 0xFFFF) else 0
    cur_sata = {1: "SATA/150", 2: "SATA/300", 3: "SATA/600"}.get(cur_code, "")
    if cur_sata and max_sata:
        transfer_mode = f"{cur_sata} | {max_sata}"
    elif max_sata:
        transfer_mode = f"---- | {max_sata}"
    else:
        transfer_mode = ""

    # Word 80: Major ATA/ACS version
    w80 = _word(80)
    standard = ""
    if w80 not in (0, 0xFFFF):
        for bit, label in (
            (12, "ACS-5"),
            (11, "ACS-4"),
            (10, "ACS-3"),
            (9, "ACS-2"),
            (8, "ATA8-ACS"),
            (7, "ATA/ATAPI-7"),
            (6, "ATA/ATAPI-6"),
        ):
            if w80 & (1 << bit):
                standard = label
                break

    features: list[str] = []
    w82, w83, w78, w169 = _word(82), _word(83), _word(78), _word(169)
    if w82 & (1 << 0):
        features.append("S.M.A.R.T.")
    if w83 & (1 << 3):
        features.append("APM")
    if w83 & (1 << 10):
        features.append("48bit LBA")
    if w76 not in (0, 0xFFFF) and (w76 & (1 << 8)):
        features.append("NCQ")
    if w169 & (1 << 0):
        features.append("TRIM")
        is_ssd = True
        if rotation_rate == "—":
            rotation_rate = "---- (SSD)"
    if w78 not in (0, 0xFFFF) and (w78 & (1 << 8)):
        features.append("DevSleep")

    return AtaIdentifyInfo(
        model=model,
        firmware=firmware,
        serial=serial,
        rotation_rate=rotation_rate,
        is_ssd=is_ssd,
        transfer_mode=transfer_mode,
        standard=standard,
        features=features,
    )


def parse_nvme_identify_controller(data: bytes) -> NvmeIdentifyInfo:
    """Parse 4096-byte NVMe Identify Controller structure (NVMe Base Spec)."""
    if len(data) < 528:
        return NvmeIdentifyInfo()
    serial = data[4:24].decode("ascii", errors="ignore").strip("\x00 ").strip()
    model = data[24:64].decode("ascii", errors="ignore").strip("\x00 ").strip()
    firmware = data[64:72].decode("ascii", errors="ignore").strip("\x00 ").strip()

    ver_raw = int.from_bytes(data[80:84], "little")
    major = (ver_raw >> 16) & 0xFFFF
    minor = (ver_raw >> 8) & 0xFF
    tertiary = ver_raw & 0xFF
    if major > 0:
        standard = f"NVM Express {major}.{minor}" + (f".{tertiary}" if tertiary else "")
    else:
        standard = "NVM Express"

    features = ["S.M.A.R.T.", "TRIM"]
    vwc = data[525] if len(data) > 525 else 0
    if vwc & 0x01:
        features.append("VolatileWriteCache")

    return NvmeIdentifyInfo(
        model=model,
        firmware=firmware,
        serial=serial,
        standard=standard,
        features=features,
    )


def parse_nvme_smart_log(log: bytes) -> NvmeSmartLog | None:
    """Parse official 512-byte NVMe SMART / Health Information Log Page (0x02)."""
    if len(log) < 192:
        return None
    critical_warning = log[0]
    temp_k = int.from_bytes(log[1:3], "little")
    temp_c = (temp_k - 273) if 200 <= temp_k <= 450 else 0
    avail_spare = log[3]
    avail_spare_thresh = log[4]
    pct_used = log[5]
    data_units_read = int.from_bytes(log[32:48], "little")
    data_units_written = int.from_bytes(log[48:64], "little")
    host_read_cmds = int.from_bytes(log[64:80], "little")
    host_write_cmds = int.from_bytes(log[80:96], "little")
    busy_time = int.from_bytes(log[96:112], "little")
    power_cycles = int.from_bytes(log[112:128], "little")
    power_on_hours = int.from_bytes(log[128:144], "little")
    unsafe_shutdowns = int.from_bytes(log[144:160], "little")
    media_errors = int.from_bytes(log[160:176], "little")
    error_log_entries = int.from_bytes(log[176:192], "little")

    ts1: int | None = None
    ts2: int | None = None
    if len(log) >= 204:
        k1 = int.from_bytes(log[200:202], "little")
        k2 = int.from_bytes(log[202:204], "little")
        if 200 <= k1 <= 450:
            ts1 = k1 - 273
        if 200 <= k2 <= 450:
            ts2 = k2 - 273

    return NvmeSmartLog(
        critical_warning=critical_warning,
        temperature_k=temp_k,
        temperature_c=temp_c,
        available_spare=avail_spare,
        available_spare_threshold=avail_spare_thresh,
        percentage_used=pct_used,
        data_units_read=data_units_read,
        data_units_written=data_units_written,
        host_read_commands=host_read_cmds,
        host_write_commands=host_write_cmds,
        controller_busy_time=busy_time,
        power_cycles=power_cycles,
        power_on_hours=power_on_hours,
        unsafe_shutdowns=unsafe_shutdowns,
        media_errors=media_errors,
        error_log_entries=error_log_entries,
        temp_sensor_1_c=ts1,
        temp_sensor_2_c=ts2,
    )


def _get_kernel32():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.DeviceIoControl.argtypes = (
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    )
    k32.DeviceIoControl.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = (ctypes.c_void_p,)
    k32.CloseHandle.restype = wintypes.BOOL
    return k32


def _open_physical_drive(disk_number: int) -> int | None:
    if os.name != "nt":
        return None
    kernel32 = _get_kernel32()
    device_path = f"\\\\.\\PhysicalDrive{disk_number}"
    for access in (_GENERIC_READ | _GENERIC_WRITE, _GENERIC_READ, 0):
        h = kernel32.CreateFileW(
            device_path,
            access,
            _FILE_SHARE_READ | _FILE_SHARE_WRITE,
            None,
            _OPEN_EXISTING,
            0,
            None,
        )
        if h is not None and h != 0 and h != _INVALID_HANDLE_VALUE and h != -1:
            return int(h)
    return None


def _close_handle(handle: int) -> None:
    try:
        _get_kernel32().CloseHandle(handle)
    except Exception:
        pass


def _ioctl_nvme_query(handle: int, data_type: int, req_val: int, req_sub: int, data_len: int) -> bytes | None:
    kernel32 = _get_kernel32()
    header_prefix = STORAGE_PROPERTY_QUERY.AdditionalParameters.offset  # 8 bytes
    proto_size = ctypes.sizeof(STORAGE_PROTOCOL_SPECIFIC_DATA)  # 40 bytes
    total_size = header_prefix + proto_size + data_len

    for prop_id in (_STORAGE_DEVICE_PROTOCOL_SPECIFIC_PROPERTY, _STORAGE_ADAPTER_PROTOCOL_SPECIFIC_PROPERTY):
        buf = bytearray(total_size)
        q = STORAGE_PROPERTY_QUERY.from_buffer(buf)
        q.PropertyId = prop_id
        q.QueryType = _PROPERTY_STANDARD_QUERY

        p = STORAGE_PROTOCOL_SPECIFIC_DATA.from_buffer(buf, header_prefix)
        p.ProtocolType = _PROTOCOL_TYPE_NVME
        p.DataType = data_type
        p.ProtocolDataRequestValue = req_val
        p.ProtocolDataRequestSubValue = req_sub
        p.ProtocolDataOffset = proto_size
        p.ProtocolDataLength = data_len

        c_buf = (ctypes.c_ubyte * total_size).from_buffer(buf)
        returned = wintypes.DWORD(0)
        ok = kernel32.DeviceIoControl(
            handle,
            IOCTL_STORAGE_QUERY_PROPERTY,
            ctypes.byref(c_buf),
            total_size,
            ctypes.byref(c_buf),
            total_size,
            ctypes.byref(returned),
            None,
        )
        if not ok:
            continue
        out_p = STORAGE_PROTOCOL_SPECIFIC_DATA.from_buffer(buf, header_prefix)
        if out_p.ProtocolDataOffset < proto_size or out_p.ProtocolDataLength < min(data_len, 192):
            continue
        payload_start = header_prefix + out_p.ProtocolDataOffset
        payload_end = payload_start + min(data_len, out_p.ProtocolDataLength)
        if payload_end <= total_size:
            payload = bytes(buf[payload_start:payload_end])
            if any(payload):
                return payload
    return None


def _ioctl_ata_pass_through(handle: int, command: int, feature: int = 0) -> bytes | None:
    kernel32 = _get_kernel32()
    hdr_size = ctypes.sizeof(ATA_PASS_THROUGH_EX)
    total_size = hdr_size + 512
    buf = bytearray(total_size)

    apt = ATA_PASS_THROUGH_EX.from_buffer(buf)
    apt.Length = hdr_size
    apt.AtaFlags = _ATA_FLAGS_DATA_IN | _ATA_FLAGS_DRDY_REQUIRED
    apt.DataTransferLength = 512
    apt.TimeOutValue = 5
    apt.DataBufferOffset = hdr_size
    apt.CurrentTaskFile[0] = feature
    apt.CurrentTaskFile[1] = 1  # sector count
    if command == _ATA_CMD_SMART:
        apt.CurrentTaskFile[3] = _SMART_CYL_LOW
        apt.CurrentTaskFile[4] = _SMART_CYL_HI
    apt.CurrentTaskFile[6] = command

    c_buf = (ctypes.c_ubyte * total_size).from_buffer(buf)
    returned = wintypes.DWORD(0)
    ok = kernel32.DeviceIoControl(
        handle,
        IOCTL_ATA_PASS_THROUGH,
        ctypes.byref(c_buf),
        total_size,
        ctypes.byref(c_buf),
        total_size,
        ctypes.byref(returned),
        None,
    )
    if not ok or returned.value < hdr_size + 512:
        return None
    payload = bytes(buf[hdr_size : hdr_size + 512])
    return payload if any(payload) else None


def _ioctl_smart_rcv(handle: int, disk_number: int, command: int, feature: int = 0) -> bytes | None:
    kernel32 = _get_kernel32()
    in_params = SENDCMDINPARAMS()
    in_params.cBufferSize = 512
    in_params.bDriveNumber = disk_number & 0xFF
    in_params.irDriveRegs.bFeaturesReg = feature
    in_params.irDriveRegs.bSectorCountReg = 1
    in_params.irDriveRegs.bSectorNumberReg = 1
    if command == _ATA_CMD_SMART:
        in_params.irDriveRegs.bCylLowReg = _SMART_CYL_LOW
        in_params.irDriveRegs.bCylHighReg = _SMART_CYL_HI
    in_params.irDriveRegs.bDriveHeadReg = 0xA0
    in_params.irDriveRegs.bCommandReg = command

    out_params = SENDCMDOUTPARAMS()
    returned = wintypes.DWORD(0)
    ok = kernel32.DeviceIoControl(
        handle,
        SMART_RCV_DRIVE_DATA,
        ctypes.byref(in_params),
        ctypes.sizeof(SENDCMDINPARAMS) - 1,
        ctypes.byref(out_params),
        ctypes.sizeof(SENDCMDOUTPARAMS),
        ctypes.byref(returned),
        None,
    )
    if not ok:
        return None
    payload = bytes(out_params.bBuffer)
    return payload if any(payload) else None


def _ioctl_sat_16(handle: int, command: int, feature: int = 0) -> bytes | None:
    """SAT ATA PASS-THROUGH (16) (opcode 0x85) via IOCTL_SCSI_PASS_THROUGH — reads USB-to-SATA bridges."""
    kernel32 = _get_kernel32()
    hdr_size = ctypes.sizeof(SCSI_PASS_THROUGH)
    sense_len = 32
    sense_offset = hdr_size
    data_offset = ((sense_offset + sense_len + 7) // 8) * 8
    total_size = data_offset + 512
    buf = bytearray(total_size)

    spt = SCSI_PASS_THROUGH.from_buffer(buf)
    spt.Length = hdr_size
    spt.CdbLength = 16
    spt.SenseInfoLength = sense_len
    spt.DataIn = _SCSI_IOCTL_DATA_IN
    spt.DataTransferLength = 512
    spt.TimeOutValue = 5
    spt.SenseInfoOffset = sense_offset
    spt.DataBufferOffset = data_offset

    # SAT-16 CDB: opcode=0x85, protocol=PIO Data-In (4 << 1 = 0x08), t_dir=1, byte_block=1, t_length=2 (0x0E)
    spt.Cdb[0] = 0x85
    spt.Cdb[1] = 0x08
    spt.Cdb[2] = 0x0E
    spt.Cdb[4] = feature
    spt.Cdb[6] = 1  # sector count
    if command == _ATA_CMD_SMART:
        spt.Cdb[10] = _SMART_CYL_LOW
        spt.Cdb[12] = _SMART_CYL_HI
    spt.Cdb[14] = command

    c_buf = (ctypes.c_ubyte * total_size).from_buffer(buf)
    returned = wintypes.DWORD(0)
    ok = kernel32.DeviceIoControl(
        handle,
        IOCTL_SCSI_PASS_THROUGH,
        ctypes.byref(c_buf),
        total_size,
        ctypes.byref(c_buf),
        total_size,
        ctypes.byref(returned),
        None,
    )
    if not ok or spt.ScsiStatus not in (0, 2):
        return None
    payload = bytes(buf[data_offset : data_offset + 512])
    return payload if any(payload) else None


def probe_disk_hardware(disk_number: int, bus_type: str = "") -> HardwareProbeResult:
    """Probe physical disk directly via CrystalDiskInfo-style Windows IOCTLs (NVMe → ATA → SMART → SAT USB)."""
    result = HardwareProbeResult()
    handle = _open_physical_drive(disk_number)
    if handle is None:
        return result

    bus = bus_type.strip().upper()
    try:
        # 1. Try NVMe first when bus is NVMe (or unknown)
        if bus in {"NVME", "", "RAID", "SCSI"}:
            nvme_raw = (
                _ioctl_nvme_query(handle, _NVME_DATA_TYPE_LOG_PAGE, _NVME_LOG_PAGE_HEALTH_INFO, 0xFFFFFFFF, 512)
                or _ioctl_nvme_query(handle, _NVME_DATA_TYPE_LOG_PAGE, _NVME_LOG_PAGE_HEALTH_INFO, 0, 512)
            )
            if nvme_raw:
                parsed_log = parse_nvme_smart_log(nvme_raw)
                if parsed_log is not None:
                    result.probe_method = "NVMe IOCTL"
                    result.nvme_smart_log = parsed_log
                    ident_raw = _ioctl_nvme_query(handle, _NVME_DATA_TYPE_IDENTIFY, 1, 0, 4096)
                    if ident_raw:
                        result.nvme_identify = parse_nvme_identify_controller(ident_raw)
                    return result

        # 2. Try modern ATA Pass-Through (SATA AHCI / Intel RST)
        if bus != "USB":
            smart_raw = _ioctl_ata_pass_through(handle, _ATA_CMD_SMART, _SMART_READ_DATA)
            if smart_raw:
                result.probe_method = "ATA Pass-Through"
                result.ata_smart_data = smart_raw
                result.ata_thresholds_data = _ioctl_ata_pass_through(handle, _ATA_CMD_SMART, _SMART_READ_THRESHOLDS)
                ident_raw = _ioctl_ata_pass_through(handle, _ATA_CMD_IDENTIFY_DEVICE)
                if ident_raw:
                    result.ata_identify = parse_ata_identify(ident_raw)
                return result

            # 3. Fallback: Legacy SMART_RCV_DRIVE_DATA
            smart_raw = _ioctl_smart_rcv(handle, disk_number, _ATA_CMD_SMART, _SMART_READ_DATA)
            if smart_raw:
                result.probe_method = "SMART IOCTL"
                result.ata_smart_data = smart_raw
                result.ata_thresholds_data = _ioctl_smart_rcv(handle, disk_number, _ATA_CMD_SMART, _SMART_READ_THRESHOLDS)
                ident_raw = _ioctl_smart_rcv(handle, disk_number, _ATA_CMD_IDENTIFY_DEVICE)
                if ident_raw:
                    result.ata_identify = parse_ata_identify(ident_raw)
                return result

        # 4. Fallback: SAT-16 over SCSI Pass-Through (USB-to-SATA bridges & some SCSI/AHCI adapters)
        smart_raw = _ioctl_sat_16(handle, _ATA_CMD_SMART, _SMART_READ_DATA)
        if smart_raw:
            result.probe_method = "SAT (USB/SCSI)"
            result.ata_smart_data = smart_raw
            result.ata_thresholds_data = _ioctl_sat_16(handle, _ATA_CMD_SMART, _SMART_READ_THRESHOLDS)
            ident_raw = _ioctl_sat_16(handle, _ATA_CMD_IDENTIFY_DEVICE)
            if ident_raw:
                result.ata_identify = parse_ata_identify(ident_raw)
            return result
    finally:
        _close_handle(handle)

    return result
