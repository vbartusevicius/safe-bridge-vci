"""Tier 3: Anti-Brick J2534 / D-PDU / DoIP Pass-Through Preflight & Pre-Flash ROM Vault Policy (SRP, zero I/O)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum

from safebridge.domain.models import (
    BusType,
    EcuDescriptor,
    PreconditionCheckResult,
    RelayMuxMode,
    VehicleTelemetry,
)
from safebridge.domain.write_guard import WriteGuardPolicy


class PassThroughProtocol(str, Enum):
    J2534_CAN_500K = "J2534_CAN_500K"
    J2534_CANFD = "J2534_CANFD"
    DOIP_ISO13400 = "DOIP_ISO13400"
    KWP2000_KLINE = "KWP2000_KLINE"


@dataclass(frozen=True)
class PassThroughPreflight:
    ready: bool
    deny_code: str
    protocol: PassThroughProtocol
    recommended_mux: RelayMuxMode
    esp32_off_for_flashing: bool
    portal_name: str
    portal_url: str
    checks: tuple[PreconditionCheckResult, ...]
    notes: str


@dataclass(frozen=True)
class RomBackupSummary:
    slot: int
    vin: str
    ecu_address: str
    ecu_short_code: str
    read_protocol: str
    size_bytes: int
    crc32_hex: str
    sha256: str
    checksum_scheme: str
    checksum_verified: bool
    mcu_hint: str
    notes: str


def recommended_protocol_for_bus(bus: BusType) -> PassThroughProtocol:
    """Map an ECU physical bus to its standard J2534 / DoIP / K-Line pass-through profile."""
    if bus in (BusType.DOIP_OPT1, BusType.DOIP_OPT2):
        return PassThroughProtocol.DOIP_ISO13400
    if bus == BusType.K_LINE:
        return PassThroughProtocol.KWP2000_KLINE
    return PassThroughProtocol.J2534_CAN_500K


def recommended_mux_for_protocol(protocol: PassThroughProtocol, default_mux: RelayMuxMode) -> RelayMuxMode:
    if protocol == PassThroughProtocol.DOIP_ISO13400:
        if default_mux in (RelayMuxMode.DOIP_OPTION_1, RelayMuxMode.DOIP_OPTION_2):
            return default_mux
        return RelayMuxMode.DOIP_OPTION_1
    return RelayMuxMode.DEFAULT_TRIPLE_CAN_FD


def evaluate_passthrough_preflight(
    telemetry: VehicleTelemetry,
    protocol: PassThroughProtocol,
    portal_name: str,
    portal_url: str,
    *,
    default_mux: RelayMuxMode = RelayMuxMode.DEFAULT_TRIPLE_CAN_FD,
    min_vbat_mv: int = 12400,
    policy: WriteGuardPolicy | None = None,
) -> PassThroughPreflight:
    """Verify wired USB-C link, electrical stability, stationary state, and thermal margin before J2534/DoIP flashing."""
    pol = policy or WriteGuardPolicy()
    checks: list[PreconditionCheckResult] = []
    deny = "ALLOWED"

    def _rec(label: str, ok: bool, measured: str, fix: str, code: str) -> None:
        nonlocal deny
        checks.append(PreconditionCheckResult(label, ok, measured, "" if ok else fix))
        if not ok and deny == "ALLOWED":
            deny = code

    _rec(
        "Wired USB-C Link (U15 -> STM32H735)",
        telemetry.usb_vbus_present,
        "USB-C Connected (ESP32-C6 powered OFF)" if telemetry.usb_vbus_present else "Wireless Only",
        "Connect flush USB-C cable before J2534/DoIP flashing — wireless flashing is blocked for safety.",
        "USB_C_REQUIRED",
    )
    eff_min = max(pol.min_vbat_mv, min_vbat_mv)
    _rec(
        f"Battery Voltage (>= {eff_min / 1000:.1f} V)",
        eff_min <= telemetry.vbat_mv <= pol.max_vbat_mv,
        f"{telemetry.vbat_mv / 1000:.2f} V",
        "Attach a clean regulated 13.5 V battery maintainer before flashing.",
        "BATTERY_VOLTAGE_OUT_OF_RANGE",
    )
    _rec(
        f"Voltage Stability (<= {pol.max_sag_mv_per_100ms} mV/100ms)",
        telemetry.vbat_sag_mv_per_100ms <= pol.max_sag_mv_per_100ms,
        f"{telemetry.vbat_sag_mv_per_100ms} mV/100ms",
        "Turn off HVAC, lights, and high-draw loads to eliminate voltage sag.",
        "BATTERY_SAG_TOO_FAST",
    )
    _rec(
        f"Charger Ripple (<= {pol.max_ripple_mv_pp} mVpp)",
        telemetry.ripple_mv_pp <= pol.max_ripple_mv_pp,
        f"{telemetry.ripple_mv_pp} mVpp",
        "Use a clean programming power supply rather than a noisy jump-starter.",
        "RIPPLE_TOO_HIGH",
    )
    _rec(
        "Vehicle Stationary (0 km/h)",
        telemetry.speed_kmh == 0,
        f"{telemetry.speed_kmh} km/h",
        "Vehicle must be parked at 0 km/h before enabling J2534/DoIP flashing.",
        "VEHICLE_MOVING",
    )
    _rec(
        "Ignition KL15 ON",
        telemetry.ignition_on,
        "ON (KOEO)" if telemetry.ignition_on else "OFF",
        "Switch ignition ON (KOEO) before starting OEM pass-through session.",
        "IGNITION_OFF",
    )
    _rec(
        f"VCI Thermal Margin (<= {pol.max_board_temp_c} C)",
        telemetry.board_temp_c <= pol.max_board_temp_c,
        f"{telemetry.board_temp_c} C",
        "Allow SafeBridge VCI to cool below 75 C before long flash sessions.",
        "BOARD_OVERTEMP",
    )

    rec_mux = recommended_mux_for_protocol(protocol, default_mux)
    notes = (
        "SafeBridge VCI acts strictly as an anti-brick J2534/D-PDU/DoIP physical bridge (LEG-1/LEG-3). "
        "Always save a verified pre-flash ROM/coding backup to the 16 MB Snapshot Vault first; "
        "user supplies official OEM portal credentials or external specialist flashing software."
    )
    return PassThroughPreflight(
        ready=(deny == "ALLOWED"),
        deny_code=deny,
        protocol=protocol,
        recommended_mux=rec_mux,
        esp32_off_for_flashing=telemetry.usb_vbus_present,
        portal_name=portal_name,
        portal_url=portal_url,
        checks=tuple(checks),
        notes=notes,
    )


def synthesize_cleanroom_rom_backup_spec(
    vin: str,
    ecu: EcuDescriptor,
    platform_id: str,
) -> tuple[str, int, str, str, str, str]:
    """Return clean-room read-only ROM backup metadata (zero proprietary OEM binaries — LEG-1).

    Returns: (read_protocol, size_bytes, mcu_hint, checksum_scheme, header_digest_hex, notes)
    """
    addr = ecu.address.upper()
    if platform_id == "mitsubishi_can_uds" and addr == "0X761":
        read_proto = "KWP2000 0x23 ReadMemoryByAddress (500 kbps HS-CAN, 0x761/0x762)"
        size_b = 1048576
        mcu = "MH8106F (Renesas M32186F8 / M32R · 1024 KB Flash)"
        chk = "32-bit additive target 0x5AA55AA5 (top-of-ROM marker 0xA55A)"
        notes = (
            "Read-only ROM archive stored in 16 MB Snapshot Vault. "
            "No OEM SWIL loader or patched BMS firmware is bundled (LEG-1/LEG-3). "
            "Note: unbricking a corrupted MH8106F BMU requires external bench 17 V VPP boot-pin supply."
        )
    elif ecu.bus in (BusType.DOIP_OPT1, BusType.DOIP_OPT2):
        read_proto = f"UDS 0x35 RequestUpload / 0x22 Calibration Archive (DoIP {ecu.bus.value})"
        size_b = 2097152
        mcu = f"{ecu.short_code} DoIP Automotive Controller (2048 KB Cal/Flash Archive)"
        chk = "CRC-32 + SHA-256 Vault Integrity Verification"
        notes = "Pre-flash Snapshot Vault archive captured before OEM DoIP / J2534 pass-through session."
    else:
        read_proto = f"UDS 0x23/0x35 Clean-Room Readback ({ecu.bus_speed})"
        size_b = 1048576
        mcu = f"{ecu.short_code} ({ecu.hw_part} · 1024 KB Flash Archive)"
        chk = "CRC-32 + SHA-256 Vault Integrity Verification"
        notes = "Pre-flash Snapshot Vault archive captured before external J2534 / OEM pass-through flashing."

    seed = f"SB-ROM-CLEANROOM:{vin}:{platform_id}:{ecu.address}:{ecu.hw_part}:{ecu.sw_version}:{ecu.cal_id}".encode()
    digest_hex = hashlib.sha256(seed).hexdigest().upper()
    return read_proto, size_b, mcu, chk, digest_hex, notes
