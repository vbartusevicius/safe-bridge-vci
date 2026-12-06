"""Hardware Abstraction Layer (DIP): VciTransport interface shared by Emulator and real VCI hardware."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from safebridge.domain.models import (
    DtcRecord,
    EcuDescriptor,
    RelayMuxMode,
    SnapshotRecord,
    VehicleTelemetry,
)


@dataclass(frozen=True)
class EcuScanState:
    descriptor: EcuDescriptor
    responsive: bool
    active_coding_hex: str
    dtcs: tuple[DtcRecord, ...]


@dataclass(frozen=True)
class ScanSnapshot:
    vin: str
    manufacturer_id: str
    manufacturer_name: str
    model_name: str
    ecus: tuple[EcuScanState, ...]


@dataclass(frozen=True)
class WorkflowRunResult:
    ok: bool
    deny_code: str
    message: str
    vault_slot: int | None
    previous_coding_hex: str | None
    new_coding_hex: str | None


class VciTransport(ABC):
    """Abstract VCI communication contract — interchangeable between Emulator, USB-C, and Wi-Fi SPI2."""

    @abstractmethod
    def transport_name(self) -> str:
        """Human-readable transport identifier."""

    @abstractmethod
    def read_telemetry(self) -> VehicleTelemetry:
        """Return live VBAT, ripple, speed, temperature, ignition, hood, and relay-mux state."""

    @abstractmethod
    def scan_vehicle(self) -> ScanSnapshot:
        """Query VIN, resolve manufacturer plugin, and scan every ECU on the vehicle network."""

    @abstractmethod
    def clear_dtcs(self, ecu_address: str | None = None) -> int:
        """Clear DTCs (UDS 0x14) globally or for a specific ECU; return count cleared."""

    @abstractmethod
    def set_relay_mux(self, mode: RelayMuxMode) -> RelayMuxMode:
        """Switch physical OBD-II K1-K3 / U13 relay mux mode safely."""

    @abstractmethod
    def list_snapshots(self) -> tuple[SnapshotRecord, ...]:
        """List all verified snapshots stored in the 32 MB W25Q256 Snapshot Vault."""

    @abstractmethod
    def execute_workflow(
        self,
        workflow_id: str,
        *,
        previous_odometer_km: int = 0,
        target_odometer_km: int = 0,
    ) -> WorkflowRunResult:
        """Evaluate WriteGuard, snapshot pre-write coding, and run guided workflow."""

    @abstractmethod
    def rollback_snapshot(self, slot: int) -> WorkflowRunResult:
        """Atomically restore an ECU's original coding block from a verified Vault slot."""
