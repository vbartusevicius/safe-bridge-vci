"""Pure immutable domain value objects for SafeBridge VCI (strict types, zero I/O)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class BusType(str, Enum):
    HS_CAN_FD = "HS_CAN_FD"
    MS_CAN = "MS_CAN"
    DOIP_OPT1 = "DOIP_OPT1"
    DOIP_OPT2 = "DOIP_OPT2"
    GM_SW_CAN = "GM_SW_CAN"
    K_LINE = "K_LINE"


class RelayMuxMode(str, Enum):
    DEFAULT_TRIPLE_CAN_FD = "DEFAULT_TRIPLE_CAN_FD"
    GM_SW_CAN = "GM_SW_CAN"
    DOIP_OPTION_1 = "DOIP_OPTION_1"
    DOIP_OPTION_2 = "DOIP_OPTION_2"


class SecurityGate(str, Enum):
    OPEN = "OPEN"
    UDS_SEED_KEY = "UDS_SEED_KEY"
    SGW_SFD1 = "SGW_SFD1"
    OEM_SFD2_SERMI = "OEM_SFD2_SERMI"


class WriteOperationClass(str, Enum):
    STANDARD_REPAIR = "STANDARD_REPAIR"
    CLUSTER_UPWARD_SYNC = "CLUSTER_UPWARD_SYNC"
    EMISSIONS_DISABLE = "EMISSIONS_DISABLE"


class ProcedureStepKind(str, Enum):
    PRECONDITION_CHECK = "PRECONDITION_CHECK"
    SNAPSHOT_BACKUP = "SNAPSHOT_BACKUP"
    UDS_ROUTINE_START = "UDS_ROUTINE_START"
    USER_ACTION = "USER_ACTION"
    LIVE_POLL = "LIVE_POLL"
    UDS_ROUTINE_STOP = "UDS_ROUTINE_STOP"
    VERIFY_DTCS = "VERIFY_DTCS"


class ProcedurePhase(str, Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    WAITING_USER = "WAITING_USER"
    POLLING_ECU = "POLLING_ECU"
    PAUSED_CRITERIA = "PAUSED_CRITERIA"
    COMPLETED = "COMPLETED"
    ABORTED = "ABORTED"
    FAILED = "FAILED"


class DtcSeverity(str, Enum):
    CONFIRMED = "CONFIRMED"
    PENDING = "PENDING"
    PERMANENT = "PERMANENT"


class DataConfidence(str, Enum):
    VERIFIED_STANDARD = "VERIFIED_STANDARD"
    COMMUNITY_VERIFIED = "COMMUNITY_VERIFIED"
    OEM_DOC_REF = "OEM_DOC_REF"
    REQUIRES_BENCH_VERIFY = "REQUIRES_BENCH_VERIFY"


class DataLicense(str, Enum):
    PUBLIC_STANDARD = "PUBLIC_STANDARD"
    CLEAN_ROOM = "CLEAN_ROOM"
    CC_BY_SA_4_0 = "CC_BY_SA_4_0"


class CommunityVerdict(str, Enum):
    VERIFIED = "VERIFIED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    OEM_LOCKED = "OEM_LOCKED"


class CommunityStatus(str, Enum):
    UNTESTED = "UNTESTED"
    VERIFIED = "VERIFIED"
    CAVEATS = "CAVEATS"
    ISSUE = "ISSUE"
    OEM_GATE = "OEM_GATE"


@dataclass(frozen=True)
class CommunityReport:
    id: str
    date: str
    contributor: str
    verdict: CommunityVerdict
    vin_prefix: str = ""
    vehicle: str = ""
    notes: str = ""
    source_issue: int | None = None
    ecu_hw: str = ""
    ecu_sw: str = ""
    superseded: bool = False


@dataclass(frozen=True)
class ProcedureCommunitySummary:
    status: CommunityStatus = CommunityStatus.UNTESTED
    verified_count: int = 0
    partial_count: int = 0
    failed_count: int = 0
    oem_locked_count: int = 0
    total_reports: int = 0
    last_reported_date: str = ""
    reports: tuple[CommunityReport, ...] = ()


@dataclass(frozen=True)
class Provenance:
    source_url: str
    confidence: DataConfidence
    license: DataLicense
    notes: str = ""


@dataclass(frozen=True)
class FreezeFrame:
    rpm: int = 0
    speed_kmh: int = 0
    vbat_v: float = 12.6
    coolant_c: int = 85
    odometer_km: int = 142500
    occurrences: int = 1


@dataclass(frozen=True)
class DtcRecord:
    ecu_address: str
    code: str
    failure_type: str
    severity: DtcSeverity
    mil_on: bool
    description: str
    freeze_frame: FreezeFrame = field(default_factory=FreezeFrame)
    possible_causes: tuple[str, ...] = ()


@dataclass(frozen=True)
class PidReading:
    pid: str
    name: str
    value: float
    unit: str
    formula: str = ""
    provenance: Provenance | None = None


@dataclass(frozen=True)
class EcuDescriptor:
    address: str
    response_address: str
    short_code: str
    name: str
    bus: BusType
    bus_speed: str
    required_mux: RelayMuxMode
    security_gate: SecurityGate
    hw_part: str
    sw_version: str
    cal_id: str
    ping_ms: float
    default_coding_hex: str
    sample_pids: tuple[PidReading, ...] = ()
    sample_dtcs: tuple[DtcRecord, ...] = ()
    module_number: str = ""
    protocol: str = "UDS_ISO15765"
    safety_critical: bool = False
    roles: tuple[str, ...] = ()
    provenance: Provenance | None = None


@dataclass(frozen=True)
class PreconditionSpec:
    min_vbat_mv: int = 12400
    max_speed_kmh: int = 0
    require_ignition_on: bool = True
    require_hood_open: bool = False


@dataclass(frozen=True)
class WorkflowParamSpec:
    key: str
    label: str
    default_value: str
    placeholder: str = ""
    input_type: str = "text"


@dataclass(frozen=True)
class LiveCriterion:
    channel: str
    label: str
    unit: str
    min_val: float | None = None
    max_val: float | None = None
    guidance_low: str = ""
    guidance_high: str = ""
    abort_on_violation: bool = False


@dataclass(frozen=True)
class ProcedureStepSpec:
    id: str
    kind: ProcedureStepKind
    title: str
    instruction: str
    action_label: str = "Continue"
    safety_warning: str = ""
    routine_sub_id: str = ""
    duration_s: float = 0.0
    real_world_duration: str = ""
    allow_while_moving: bool = False
    require_tester_present: bool = False
    criteria: tuple[LiveCriterion, ...] = ()
    trigger_mode: str = "HOLD"


@dataclass(frozen=True)
class WorkflowDefinition:
    id: str
    title: str
    category: str
    ecu_address: str
    uds_service: int
    operation_class: WriteOperationClass
    security_gate: SecurityGate
    coding_block_id: str
    new_coding_hex: str
    summary: str
    preconditions: PreconditionSpec = field(default_factory=PreconditionSpec)
    params: tuple[WorkflowParamSpec, ...] = ()
    steps: tuple[str, ...] = ()
    routine_id: str = ""
    template_id: str = ""
    provenance: Provenance | None = None
    procedure_steps: tuple[ProcedureStepSpec, ...] = ()


@dataclass(frozen=True)
class VehicleTelemetry:
    vbat_mv: int
    vbat_sag_mv_per_100ms: int
    ripple_mv_pp: int
    speed_kmh: int
    board_temp_c: int
    ignition_on: bool
    hood_open: bool
    relay_mux: RelayMuxMode
    usb_vbus_present: bool


@dataclass(frozen=True)
class SnapshotRecord:
    slot: int
    vin: str
    ecu_address: str
    block_id: str
    payload_hex: str
    timestamp_iso: str
    crc32_hex: str
    reason: str
    manufacturer_id: str = ""
    hw_part: str = ""
    sw_version: str = ""
    cal_id: str = ""
    sha256: str = ""
    schema_version: str = "1.0"
    backup_type: str = "ECU_CODING_BLOCK"


@dataclass(frozen=True)
class PreconditionCheckResult:
    label: str
    passed: bool
    measured: str
    remediation: str
