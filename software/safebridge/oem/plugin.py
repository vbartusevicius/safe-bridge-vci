"""Extensible Platform-Aware Manufacturer Plugin System (OCP + Strategy + Template Composition + Registry)."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

from safebridge.domain.models import (
    BusType,
    DataConfidence,
    DataLicense,
    DtcRecord,
    DtcSeverity,
    EcuDescriptor,
    FreezeFrame,
    LiveCriterion,
    PidReading,
    PreconditionSpec,
    ProcedureStepKind,
    ProcedureStepSpec,
    Provenance,
    RelayMuxMode,
    SecurityGate,
    WorkflowDefinition,
    WorkflowParamSpec,
    WriteOperationClass,
)

_ISO3779_YEAR_MAP: dict[str, int] = {
    "Y": 2000,
    "1": 2001,
    "2": 2002,
    "3": 2003,
    "4": 2004,
    "5": 2005,
    "6": 2006,
    "7": 2007,
    "8": 2008,
    "9": 2009,
    "A": 2010,
    "B": 2011,
    "C": 2012,
    "D": 2013,
    "E": 2014,
    "F": 2015,
    "G": 2016,
    "H": 2017,
    "J": 2018,
    "K": 2019,
    "L": 2020,
    "M": 2021,
    "N": 2022,
    "P": 2023,
    "R": 2024,
    "S": 2025,
    "T": 2026,
    "V": 2027,
    "W": 2028,
    "X": 2029,
}

_GATE_STRICTNESS: dict[SecurityGate, int] = {
    SecurityGate.OPEN: 0,
    SecurityGate.UDS_SEED_KEY: 1,
    SecurityGate.SGW_SFD1: 2,
    SecurityGate.OEM_SFD2_SERMI: 3,
}


def decode_vin_model_year(vin: str) -> int | None:
    """Decode ISO 3779 10th-character VIN model year (returns None if VIN < 10 chars or filler)."""
    clean = vin.strip().upper()
    if len(clean) < 10:
        return None
    return _ISO3779_YEAR_MAP.get(clean[9])


def infer_ecu_roles(ecu: EcuDescriptor) -> tuple[str, ...]:
    """Deterministically infer canonical diagnostic roles for template binding."""
    roles: list[str] = list(ecu.roles)
    sc = ecu.short_code.upper()
    nm = ecu.name.upper()

    def _add(role: str) -> None:
        if role not in roles:
            roles.append(role)

    if any(k in sc for k in ("ECM", "PCM", "DME", "MED", "CRD")) or "ENGINE" in nm:
        _add("ECM")
    if any(k in sc for k in ("EDU", "EATS", "MCU", "VCU", "HCP", "DRIVE")) or "INVERTER" in nm or "ELECTRIC DRIVE" in nm:
        _add("EV_DRIVE")
    if any(k in sc for k in ("TCM", "DSG", "EGS", "VGS", "PDK", "GSM")) or "TRANSMISSION" in nm or "GEARBOX" in nm:
        _add("TCM")
    if "EPB" in sc or sc in ("PBM", "EMF") or "PARKING BRAKE" in nm:
        _add("EPB")
    if any(k in sc for k in ("ABS", "ESP", "DSC", "VSA", "IEB", "EBCM", "IPB", "PSM", "ESC")) or "BRAKE" in nm:
        _add("ABS")
    if any(k in sc for k in ("GW", "CEM", "VGM", "IGPM", "EZS", "ICAS1", "CGM", "SGW", "BSP")) or "GATEWAY" in nm:
        _add("GATEWAY")
    if (
        any(k in sc for k in ("BCM", "BDYCM", "UCH", "BSI", "ETACS", "MAIN_BODY", "FEM_BODY", "BDC", "FRM"))
        or "BODY CONTROL" in nm
        or "CENTRAL ELECTRICS" in nm
    ):
        if "BRAKE" not in nm:
            _add("BCM")
    if any(k in sc for k in ("EPS", "PSCM", "MDPS", "EPAS")) or "POWER STEERING" in nm or "STEERING ASSIST" in nm:
        _add("EPS")
    if "SAS" in sc or "SWCM" in sc or "ANGLE SENSOR" in nm or "STEERING COLUMN" in nm:
        _add("SAS")
    if (
        any(k in sc for k in ("DIM", "IC17", "IC213", "IPC", "KOMBI", "CLU", "METER", "TDB", "CLUSTER", "IPK"))
        or sc == "IC"
        or "INSTRUMENT" in nm
        or "COCKPIT" in nm
    ):
        _add("CLUSTER")
    if any(k in sc for k in ("HVAC", "CCM", "IHKA", "ATC", "CLIM")) and "RADAR" not in nm and "CRUISE" not in nm:
        _add("HVAC")
    if any(k in sc for k in ("DEM", "AWD", "VTG", "4WD", "AWC", "DTCM")) or "TRANSFER CASE" in nm or "HALDEX" in nm:
        _add("AWD")
    if any(k in sc for k in ("AIR", "SUM", "VDM", "PASM")) or "AIR SUSPENSION" in nm or "RIDE" in nm:
        _add("AIR_SUSP")
    if any(k in sc for k in ("HCM", "FLM", "LHM")) or "HEADLAMP" in nm or "HEADLIGHT" in nm:
        _add("HEADLAMP")
    if any(k in sc for k in ("DDM", "DOOR42")) or "DRIVER DOOR" in nm:
        _add("DOOR_DRV")
    if any(k in sc for k in ("PSM", "SEAT")) and "STABILITY" not in nm:
        _add("SEAT")
    if any(k in sc for k in ("PAM", "PDC", "UPA", "PARK")) or "PARK ASSIST" in nm or "PARKING" in nm:
        if "BRAKE" not in nm:
            _add("PARK")
    if (
        any(k in sc for k in ("FSM", "IPMA", "KAFAS", "ADAS_A5", "ADAS_CAM", "ADAS_DRV", "EYESIGHT", "MPC", "DAS"))
        or "CAMERA" in nm
    ):
        _add("ADAS_CAM")
    if (
        any(k in sc for k in ("ACC", "MRCC", "RADAR", "FMRR"))
        or (sc == "CCM" and "CRUISE" in nm)
        or "RADAR" in nm
    ):
        _add("ADAS_RADAR")
    if (
        any(k in sc for k in ("BMS_HV", "BMS_HEV", "BECM", "BMS8C", "SME", "HV_BATT", "HV_IPU", "LBC_BMS", "BMU", "ZEV_BMS"))
        or "HIGH-VOLTAGE BATTERY" in nm
        or "HV BATTERY" in nm
        or "BLADE" in nm
    ):
        _add("HV_BMS")
    if any(k in sc for k in ("ICCU", "OBC", "SOBDM", "VCMS", "EME", "CCU", "DCDC")) or "CHARGER" in nm:
        _add("OBC_ICCU")
    if "SCR" in sc or "UREA" in sc or "ADBLUE" in nm:
        _add("SCR")
    if any(k in sc for k in ("SRS", "RCM", "ORC", "ACSM", "SDM", "POSIP")) or "AIRBAG" in nm or "RESTRAINT" in nm:
        _add("SRS")
    if "TPMS" in sc or "RDK" in sc or "TPMS" in nm or "TIRE PRESSURE" in nm:
        _add("TPMS")
    return tuple(roles)


@dataclass(frozen=True)
class DataSourceRef:
    name: str
    url: str
    scope: str
    license: str = "CLEAN_ROOM"


def _parse_procedure_steps(raw_steps: Any) -> tuple[ProcedureStepSpec, ...]:
    if not raw_steps:
        return ()
    out: list[ProcedureStepSpec] = []
    for st in raw_steps:
        criteria = tuple(
            LiveCriterion(
                channel=str(c["channel"]),
                label=str(c["label"]),
                unit=str(c.get("unit", "")),
                min_val=None if c.get("min_val") is None else float(c["min_val"]),
                max_val=None if c.get("max_val") is None else float(c["max_val"]),
                guidance_low=str(c.get("guidance_low", "")),
                guidance_high=str(c.get("guidance_high", "")),
                abort_on_violation=bool(c.get("abort_on_violation", False)),
            )
            for c in st.get("criteria", [])
        )
        out.append(
            ProcedureStepSpec(
                id=str(st["id"]),
                kind=ProcedureStepKind(str(st["kind"])),
                title=str(st["title"]),
                instruction=str(st["instruction"]),
                action_label=str(st.get("action_label", "Continue")),
                safety_warning=str(st.get("safety_warning", "")),
                routine_sub_id=str(st.get("routine_sub_id", "")),
                duration_s=float(st.get("duration_s", 0.0)),
                real_world_duration=str(st.get("real_world_duration", "")),
                allow_while_moving=bool(st.get("allow_while_moving", False)),
                require_tester_present=bool(st.get("require_tester_present", False)),
                criteria=criteria,
                trigger_mode=str(st.get("trigger_mode", "HOLD")),
            )
        )
    return tuple(out)


@dataclass(frozen=True)
class WorkflowTemplate:
    template_id: str
    title: str
    category: str
    ecu_roles: tuple[str, ...]
    powertrains: tuple[str, ...]
    uds_service: int
    operation_class: WriteOperationClass
    security_gate: SecurityGate
    coding_block_id: str
    new_coding_hex: str
    summary: str
    preconditions: PreconditionSpec
    params: tuple[WorkflowParamSpec, ...]
    steps: tuple[str, ...]
    routine_id: str
    provenance: Provenance
    procedure_steps: tuple[ProcedureStepSpec, ...] = ()


class WorkflowTemplateCatalog:
    """Reusable catalog of canonical maintenance & part-replacement workflows bound cleanly to platform ECUs."""

    def __init__(self, templates: dict[str, WorkflowTemplate] | None = None) -> None:
        self._templates: dict[str, WorkflowTemplate] = templates or {}

    @classmethod
    def from_yaml_file(cls, path: Path) -> WorkflowTemplateCatalog:
        if not path.is_file():
            return cls({})
        raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        templates: dict[str, WorkflowTemplate] = {}
        for item in raw.get("templates", []):
            pre = item.get("preconditions", {})
            params = tuple(
                WorkflowParamSpec(
                    key=str(p["key"]),
                    label=str(p["label"]),
                    default_value=str(p.get("default_value", "")),
                    placeholder=str(p.get("placeholder", "")),
                    input_type=str(p.get("input_type", "text")),
                )
                for p in item.get("params", [])
            )
            pv = item["provenance"]
            tpl = WorkflowTemplate(
                template_id=str(item["template_id"]),
                title=str(item["title"]),
                category=str(item["category"]),
                ecu_roles=tuple(str(r).upper() for r in item["ecu_roles"]),
                powertrains=tuple(str(pt).upper() for pt in item.get("powertrains", ["ALL"])),
                uds_service=int(item.get("uds_service", 0x31)),
                operation_class=WriteOperationClass(item.get("operation_class", "STANDARD_REPAIR")),
                security_gate=SecurityGate(item.get("security_gate", "OPEN")),
                coding_block_id=str(item.get("coding_block_id", "0x0600")),
                new_coding_hex=str(item.get("new_coding_hex", "01020304")),
                summary=str(item["summary"]),
                preconditions=PreconditionSpec(
                    min_vbat_mv=int(pre.get("min_vbat_mv", 12400)),
                    max_speed_kmh=int(pre.get("max_speed_kmh", 0)),
                    require_ignition_on=bool(pre.get("require_ignition_on", True)),
                    require_hood_open=bool(pre.get("require_hood_open", False)),
                ),
                params=params,
                steps=tuple(str(s) for s in item.get("steps", [])),
                routine_id=str(item.get("routine_id", "0x31_REQUIRES_BENCH_VERIFY")),
                provenance=Provenance(
                    source_url=str(pv["source_url"]),
                    confidence=DataConfidence(str(pv["confidence"])),
                    license=DataLicense(str(pv["license"])),
                    notes=str(pv.get("notes", "")),
                ),
                procedure_steps=_parse_procedure_steps(item.get("procedure_steps")),
            )
            templates[tpl.template_id] = tpl
        return cls(templates)

    def all_template_ids(self) -> tuple[str, ...]:
        return tuple(self._templates.keys())

    def get(self, template_id: str) -> WorkflowTemplate | None:
        return self._templates.get(template_id)

    @staticmethod
    def _infer_explicit_template_id(wf: WorkflowDefinition) -> str:
        """Map an explicit platform workflow to its canonical template ID to avoid duplicate procedures."""
        wid = wf.id.lower()
        rules: tuple[tuple[tuple[str, ...], str], ...] = (
            (("injector_ima", "injector_coding", "injector_learn"), "injector_ima_coding"),
            (("bms_reset", "bms_battery", "bms_coding", "bms_reg", "battery_reg"), "bms_12v_battery_reg"),
            (("epb", "pad_service", "ieb_pad"), "epb_pad_service_mode"),
            (("sas_zero", "sas_cal", "mdps_zero", "mdps_asp"), "sas_zero_point_cal"),
            (("dpf_replace", "dpf_ash", "dpf_eolys"), "dpf_replacement_ash_reset"),
            (("scr_", "adblue"), "scr_adblue_replace_init"),
            (("haldex", "vtg_"), "haldex_awd_pump_cal"),
            (("dsg_", "dct_", "dps6", "pdk_"), "dsg_dct_clutch_kiss_adapt"),
            (("cvt_",), "cvt_pulley_clutch_learn"),
            (("aisin", "7gtronic", "9gtronic", "zf8hp", "tcm_adapt", "fast_learn"), "at_fluid_shift_adapt_reset"),
            (("air_suspension", "ride_height"), "air_suspension_ride_height_cal"),
            (("headlight", "lhm_", "hcm_"), "headlamp_level_stepper_cal"),
            (("camera", "adas_cal", "ipma_"), "adas_front_camera_cal"),
            (("cluster_sync", "mileage_sync"), "cluster_upward_mileage_sync"),
            (("crank_", "misfire_relearn"), "crank_variation_learn"),
            (("throttle_",), "throttle_body_relearn"),
            (("valvetronic",), "cam_vvt_valvetronic_relearn"),
            (("iccu_",), "iccu_obc_ldc_calibration"),
            (("coolant_bleed",), "hv_coolant_circuit_bleed"),
            (("lbc_vcm_pairing", "hv_pack_pairing"), "hv_battery_pack_pairing_soh_reset"),
            (("window_",), "power_window_pinch_init"),
            (("ccm_damper",), "hvac_blend_flap_endstop_cal"),
            (("tpms_", "swcan_bcm"), "tpms_sensor_register"),
            (("linear_solenoid",), "brake_by_wire_pedal_learn"),
            (("eps_torque",), "eps_rack_endstop_torque_cal"),
            (("passthrough", "sermi", "sfd2", "zenzefi", "secure_coding", "pats_", "autoauth", "xentry"), "oem_immo_srs_commissioning"),
        )
        for keys, tid in rules:
            if any(k in wid for k in keys):
                return tid
        return ""

    def instantiate_for_platform(
        self,
        pack_id: str,
        ecus: tuple[EcuDescriptor, ...],
        powertrains: tuple[str, ...],
        requested_templates: tuple[str, ...],
        *,
        existing_workflows: tuple[WorkflowDefinition, ...] = (),
        require_hood_open: bool = False,
    ) -> tuple[WorkflowDefinition, ...]:
        """Bind requested workflow templates to matching ECUs, preserving existing explicit workflows."""
        role_map: dict[str, EcuDescriptor] = {}
        for ecu in ecus:
            for role in infer_ecu_roles(ecu):
                role_map.setdefault(role, ecu)

        enriched_existing: list[WorkflowDefinition] = []
        for w in existing_workflows:
            if not w.procedure_steps:
                tid = w.template_id or self._infer_explicit_template_id(w)
                tpl_match = self._templates.get(tid) if tid else None
                if tpl_match is not None and tpl_match.procedure_steps:
                    w = replace(w, procedure_steps=tpl_match.procedure_steps)
            enriched_existing.append(w)

        pt_set = {p.upper() for p in powertrains}
        used_tpl_ids = {
            tid
            for w in enriched_existing
            for tid in (w.template_id or self._infer_explicit_template_id(w),)
            if tid
        }
        existing_ids = {w.id for w in enriched_existing}
        generated: list[WorkflowDefinition] = []

        for tid in requested_templates:
            if tid in used_tpl_ids:
                continue
            tpl = self._templates.get(tid)
            if tpl is None:
                continue
            if "ALL" not in tpl.powertrains and not (pt_set & set(tpl.powertrains)):
                continue
            target_ecu = next((role_map[r] for r in tpl.ecu_roles if r in role_map), None)
            if target_ecu is None:
                continue
            wf_id = f"{pack_id}__{tpl.template_id}"
            if wf_id in existing_ids:
                continue
            gate = (
                target_ecu.security_gate
                if _GATE_STRICTNESS[target_ecu.security_gate] >= _GATE_STRICTNESS[tpl.security_gate]
                else tpl.security_gate
            )
            pre = PreconditionSpec(
                min_vbat_mv=tpl.preconditions.min_vbat_mv,
                max_speed_kmh=tpl.preconditions.max_speed_kmh,
                require_ignition_on=tpl.preconditions.require_ignition_on,
                require_hood_open=tpl.preconditions.require_hood_open or require_hood_open,
            )
            generated.append(
                WorkflowDefinition(
                    id=wf_id,
                    title=f"{target_ecu.short_code} — {tpl.title}",
                    category=tpl.category,
                    ecu_address=target_ecu.address,
                    uds_service=tpl.uds_service,
                    operation_class=tpl.operation_class,
                    security_gate=gate,
                    coding_block_id=tpl.coding_block_id,
                    new_coding_hex=tpl.new_coding_hex,
                    summary=tpl.summary,
                    preconditions=pre,
                    params=tpl.params,
                    steps=tpl.steps,
                    routine_id=tpl.routine_id,
                    template_id=tpl.template_id,
                    provenance=tpl.provenance,
                    procedure_steps=tpl.procedure_steps,
                )
            )
        return tuple(enriched_existing) + tuple(generated)


@dataclass(frozen=True)
class BrandDefaults:
    brand_id: str
    brand_name: str
    region: str
    wmi_prefixes: tuple[str, ...]
    default_platform_id: str
    oem_portal_name: str = "Official OEM J2534 Portal"
    oem_portal_url: str = "https://www.sae.org/standards/content/j2534/"
    sources: tuple[DataSourceRef, ...] = ()
    workflow_templates: tuple[str, ...] = ()
    default_powertrains: tuple[str, ...] = ("ICE", "DIESEL", "HEV")
    supported_makes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ManufacturerMetadata:
    id: str
    name: str
    region: str
    platform_notes: str
    sample_vin: str
    sample_model: str
    wmi_prefixes: tuple[str, ...]
    default_mux_mode: RelayMuxMode
    sources: tuple[DataSourceRef, ...] = ()
    brand_id: str = ""
    brand_name: str = ""
    platform_code: str = ""
    generation: str = ""
    model_years: tuple[int, int] = (1996, 2030)
    vin_vds_patterns: tuple[str, ...] = ()
    vin_vds_required: bool = False
    is_brand_default: bool = False
    oem_portal_name: str = "Official OEM J2534 Portal"
    oem_portal_url: str = "https://www.sae.org/standards/content/j2534/"
    powertrains: tuple[str, ...] = ("ICE",)
    supported_makes: tuple[str, ...] = ()


class ManufacturerPlugin(ABC):
    """Polymorphic extension point for vehicle manufacturer & platform diagnostic packs."""

    @property
    @abstractmethod
    def metadata(self) -> ManufacturerMetadata:
        """Return static platform/brand identity, WMI prefixes, year range, and verified sources."""

    @abstractmethod
    def ecu_topology(self) -> tuple[EcuDescriptor, ...]:
        """Return the platform's ECU network topology."""

    @abstractmethod
    def workflows(self) -> tuple[WorkflowDefinition, ...]:
        """Return supported guided part-replacement and calibration workflows."""

    def matches_vin(self, vin: str) -> bool:
        clean = vin.strip().upper()
        if len(clean) < 3:
            return False
        wmi = clean[:3]
        if not any(wmi.startswith(prefix.upper()) for prefix in self.metadata.wmi_prefixes):
            return False
        year = decode_vin_model_year(clean)
        lo_yr, hi_yr = self.metadata.model_years
        if year is not None and not (lo_yr <= year <= hi_yr):
            return False
        if self.metadata.vin_vds_required and self.metadata.vin_vds_patterns:
            vds = clean[3:9] if len(clean) >= 9 else clean[3:]
            if not any(re.search(pat, vds) for pat in self.metadata.vin_vds_patterns):
                return False
        return True

    def vin_match_score(self, vin: str) -> int:
        """Return specificity score for VIN routing (-1 if non-matching)."""
        if not self.matches_vin(vin):
            return -1
        clean = vin.strip().upper()
        score = 100
        vds = clean[3:9] if len(clean) >= 9 else clean[3:]
        if self.metadata.vin_vds_patterns and any(re.search(pat, vds) for pat in self.metadata.vin_vds_patterns):
            score += 60
        year = decode_vin_model_year(clean)
        lo_yr, hi_yr = self.metadata.model_years
        if year is not None:
            span = max(0, hi_yr - lo_yr)
            score += max(10, 35 - span)
        if self.metadata.is_brand_default:
            score += 5
        return score


class DeclarativeYamlPlugin(ManufacturerPlugin):
    """Zero-code data-driven ManufacturerPlugin loaded from a validated YAML platform pack."""

    def __init__(
        self,
        meta: ManufacturerMetadata,
        ecus: tuple[EcuDescriptor, ...],
        workflows: tuple[WorkflowDefinition, ...],
    ) -> None:
        self._meta = meta
        self._ecus = ecus
        self._workflows = workflows

    @property
    def metadata(self) -> ManufacturerMetadata:
        return self._meta

    def ecu_topology(self) -> tuple[EcuDescriptor, ...]:
        return self._ecus

    def workflows(self) -> tuple[WorkflowDefinition, ...]:
        return self._workflows

    @classmethod
    def from_yaml_file(
        cls,
        path: Path,
        brand_defaults: BrandDefaults | None = None,
        template_catalog: WorkflowTemplateCatalog | None = None,
    ) -> DeclarativeYamlPlugin:
        raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
        meta = cls._parse_metadata(raw, brand_defaults)
        ecus = tuple(cls._parse_ecu(e) for e in raw.get("ecus", []))
        explicit_wfs = tuple(cls._parse_workflow(w) for w in raw.get("workflows", []))
        wfs = explicit_wfs
        if template_catalog is not None:
            requested = cls._resolve_template_list(raw, brand_defaults, template_catalog)
            if requested:
                wfs = template_catalog.instantiate_for_platform(
                    meta.id,
                    ecus,
                    meta.powertrains,
                    requested,
                    existing_workflows=explicit_wfs,
                    require_hood_open=bool(raw.get("require_hood_open", False)),
                )
        return cls(meta, ecus, wfs)

    @staticmethod
    def _resolve_template_list(
        raw: dict[str, Any],
        bd: BrandDefaults | None,
        catalog: WorkflowTemplateCatalog,
    ) -> tuple[str, ...]:
        if raw.get("include_all_applicable_templates", False):
            excluded = set(raw.get("exclude_templates", []))
            return tuple(tid for tid in catalog.all_template_ids() if tid not in excluded)
        raw_tpls = raw.get("workflow_templates")
        base = tuple(str(t) for t in raw_tpls) if raw_tpls is not None else (bd.workflow_templates if bd else ())
        if base == ("ALL",):
            base = catalog.all_template_ids()
        excluded = set(raw.get("exclude_templates", []))
        return tuple(tid for tid in base if tid not in excluded)

    @staticmethod
    def _parse_sources(items: list[dict[str, Any]]) -> tuple[DataSourceRef, ...]:
        return tuple(
            DataSourceRef(
                name=str(s["name"]),
                url=str(s["url"]),
                scope=str(s.get("scope", "")),
                license=str(s.get("license", "CLEAN_ROOM")),
            )
            for s in items
        )

    @classmethod
    def _parse_metadata(
        cls,
        raw: dict[str, Any],
        bd: BrandDefaults | None,
    ) -> ManufacturerMetadata:
        local_sources = cls._parse_sources(raw.get("sources", []))
        seen_urls = {s.url for s in local_sources}
        merged_sources = local_sources + tuple(
            s for s in (bd.sources if bd else ()) if s.url not in seen_urls
        )
        raw_wmi = raw.get("wmi_prefixes")
        wmi = tuple(str(p).upper() for p in (raw_wmi if raw_wmi is not None else (bd.wmi_prefixes if bd else ())))
        yr_raw = raw.get("model_years", [1996, 2030])
        model_years = (int(yr_raw[0]), int(yr_raw[1]))
        pack_id = str(raw["id"])
        brand_id = str(raw.get("brand_id", bd.brand_id if bd else pack_id))
        brand_name = str(raw.get("brand_name", bd.brand_name if bd else raw["name"]))
        is_default = bool(raw.get("is_brand_default", bd is not None and bd.default_platform_id == pack_id))
        raw_pts = raw.get("powertrains")
        powertrains = tuple(
            str(p).upper()
            for p in (raw_pts if raw_pts is not None else (bd.default_powertrains if bd else ("ICE", "DIESEL", "HEV")))
        )
        raw_makes = raw.get("supported_makes")
        supported_makes = tuple(
            str(m)
            for m in (raw_makes if raw_makes is not None else (bd.supported_makes if bd else ()))
        )
        return ManufacturerMetadata(
            id=pack_id,
            name=str(raw["name"]),
            region=str(raw.get("region", bd.region if bd else "Global")),
            platform_notes=str(raw["platform_notes"]),
            sample_vin=str(raw["sample_vin"]),
            sample_model=str(raw["sample_model"]),
            wmi_prefixes=wmi,
            default_mux_mode=RelayMuxMode(raw.get("default_mux_mode", "DEFAULT_TRIPLE_CAN_FD")),
            sources=merged_sources,
            brand_id=brand_id,
            brand_name=brand_name,
            platform_code=str(raw.get("platform_code", pack_id.upper())),
            generation=str(raw.get("generation", "")),
            model_years=model_years,
            vin_vds_patterns=tuple(str(p) for p in raw.get("vin_vds_patterns", [])),
            vin_vds_required=bool(raw.get("vin_vds_required", False)),
            is_brand_default=is_default,
            oem_portal_name=str(raw.get("oem_portal_name", bd.oem_portal_name if bd else "Official OEM J2534 Portal")),
            oem_portal_url=str(
                raw.get("oem_portal_url", bd.oem_portal_url if bd else "https://www.sae.org/standards/content/j2534/")
            ),
            powertrains=powertrains,
            supported_makes=supported_makes,
        )

    @staticmethod
    def _parse_provenance(raw: dict[str, Any] | None) -> Provenance | None:
        if not raw:
            return None
        return Provenance(
            source_url=str(raw["source_url"]),
            confidence=DataConfidence(str(raw["confidence"])),
            license=DataLicense(str(raw["license"])),
            notes=str(raw.get("notes", "")),
        )

    @classmethod
    def _parse_ecu(cls, raw: dict[str, Any]) -> EcuDescriptor:
        addr = str(raw["address"])
        bus = BusType(raw["bus"])
        default_speed = (
            "100BASE-TX DoIP"
            if "DOIP" in bus.value
            else ("33.3 kbps SW-CAN" if bus == BusType.GM_SW_CAN else "500k / 2M CAN-FD")
        )
        pids = tuple(
            PidReading(
                pid=str(p["pid"]),
                name=str(p["name"]),
                value=float(p["value"]),
                unit=str(p["unit"]),
                formula=str(p.get("formula", "")),
                provenance=cls._parse_provenance(p.get("provenance")),
            )
            for p in raw.get("sample_pids", [])
        )
        dtcs = tuple(cls._parse_dtc(addr, d) for d in raw.get("sample_dtcs", []))
        return EcuDescriptor(
            address=addr,
            response_address=str(raw.get("response_address", "0x7E8")),
            short_code=str(raw["short_code"]),
            name=str(raw["name"]),
            bus=bus,
            bus_speed=str(raw.get("bus_speed", default_speed)),
            required_mux=RelayMuxMode(raw.get("required_mux", "DEFAULT_TRIPLE_CAN_FD")),
            security_gate=SecurityGate(raw.get("security_gate", "OPEN")),
            hw_part=str(raw.get("hw_part", "OEM-HW-REV1")),
            sw_version=str(raw.get("sw_version", "SW-01.04")),
            cal_id=str(raw.get("cal_id", "CAL-2024A")),
            ping_ms=float(raw.get("ping_ms", 1.8 if "DOIP" in bus.value else 4.2)),
            default_coding_hex=str(raw.get("default_coding_hex", "01020304")),
            sample_pids=pids,
            sample_dtcs=dtcs,
            module_number=str(raw.get("module_number", "")),
            protocol=str(raw.get("protocol", "UDS_ISO15765")),
            safety_critical=bool(raw.get("safety_critical", False)),
            roles=tuple(str(r).upper() for r in raw.get("roles", [])),
            provenance=cls._parse_provenance(raw.get("provenance")),
        )

    @staticmethod
    def _parse_dtc(addr: str, d: dict[str, Any]) -> DtcRecord:
        ff = d.get("freeze_frame", {})
        return DtcRecord(
            ecu_address=addr,
            code=str(d["code"]),
            failure_type=str(d.get("failure_type", "00")),
            severity=DtcSeverity(d.get("severity", "CONFIRMED")),
            mil_on=bool(d.get("mil_on", False)),
            description=str(d["description"]),
            freeze_frame=FreezeFrame(
                rpm=int(ff.get("rpm", 1840)),
                speed_kmh=int(ff.get("speed_kmh", 48)),
                vbat_v=float(ff.get("vbat_v", 13.9)),
                coolant_c=int(ff.get("coolant_c", 88)),
                odometer_km=int(ff.get("odometer_km", 142310)),
                occurrences=int(ff.get("occurrences", 2)),
            ),
            possible_causes=tuple(str(c) for c in d.get("possible_causes", [])),
        )

    @classmethod
    def _parse_workflow(cls, raw: dict[str, Any]) -> WorkflowDefinition:
        pre = raw.get("preconditions", {})
        params = tuple(
            WorkflowParamSpec(
                key=str(p["key"]),
                label=str(p["label"]),
                default_value=str(p.get("default_value", "")),
                placeholder=str(p.get("placeholder", "")),
                input_type=str(p.get("input_type", "text")),
            )
            for p in raw.get("params", [])
        )
        return WorkflowDefinition(
            id=str(raw["id"]),
            title=str(raw["title"]),
            category=str(raw["category"]),
            ecu_address=str(raw["ecu_address"]),
            uds_service=int(raw.get("uds_service", 0x31)),
            operation_class=WriteOperationClass(raw.get("operation_class", "STANDARD_REPAIR")),
            security_gate=SecurityGate(raw.get("security_gate", "OPEN")),
            coding_block_id=str(raw.get("coding_block_id", "0x0600")),
            new_coding_hex=str(raw.get("new_coding_hex", "A1B2C3D4")),
            summary=str(raw["summary"]),
            preconditions=PreconditionSpec(
                min_vbat_mv=int(pre.get("min_vbat_mv", 12400)),
                max_speed_kmh=int(pre.get("max_speed_kmh", 0)),
                require_ignition_on=bool(pre.get("require_ignition_on", True)),
                require_hood_open=bool(pre.get("require_hood_open", False)),
            ),
            params=params,
            steps=tuple(str(s) for s in raw.get("steps", [])),
            routine_id=str(raw.get("routine_id", "")),
            template_id=str(raw.get("template_id", "")),
            provenance=cls._parse_provenance(raw.get("provenance")),
            procedure_steps=_parse_procedure_steps(raw.get("procedure_steps")),
        )


class ManufacturerRegistry:
    """Auto-discovers flat & hierarchical brand/platform YAML packs, binds shared workflows, and routes VINs."""

    def __init__(self) -> None:
        self._plugins: dict[str, ManufacturerPlugin] = {}
        self._brand_aliases: dict[str, str] = {}
        self._template_catalog = WorkflowTemplateCatalog()

    @property
    def template_catalog(self) -> WorkflowTemplateCatalog:
        return self._template_catalog

    def register(self, plugin: ManufacturerPlugin) -> None:
        self._plugins[plugin.metadata.id] = plugin
        if plugin.metadata.is_brand_default and plugin.metadata.brand_id:
            self._brand_aliases[plugin.metadata.brand_id] = plugin.metadata.id

    def register_alias(self, alias_id: str, target_plugin_id: str) -> None:
        self._brand_aliases[alias_id] = target_plugin_id

    def load_directory(self, packs_dir: Path) -> int:
        loaded = 0
        shared_tpl_path = packs_dir / "_shared" / "workflow_templates.yaml"
        self._template_catalog = WorkflowTemplateCatalog.from_yaml_file(shared_tpl_path)

        for path in sorted(packs_dir.glob("*.yaml")):
            if path.name.startswith("_"):
                continue
            self.register(DeclarativeYamlPlugin.from_yaml_file(path, template_catalog=self._template_catalog))
            loaded += 1

        for sub in sorted(p for p in packs_dir.iterdir() if p.is_dir() and not p.name.startswith("_")):
            bd = self._load_brand_defaults(sub / "_brand.yaml")
            for path in sorted(sub.glob("*.yaml")):
                if path.name.startswith("_"):
                    continue
                self.register(
                    DeclarativeYamlPlugin.from_yaml_file(
                        path,
                        brand_defaults=bd,
                        template_catalog=self._template_catalog,
                    )
                )
                loaded += 1
            if bd and bd.default_platform_id in self._plugins:
                self.register_alias(bd.brand_id, bd.default_platform_id)
        return loaded

    @staticmethod
    def _load_brand_defaults(path: Path) -> BrandDefaults | None:
        if not path.is_file():
            return None
        raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
        sources = DeclarativeYamlPlugin._parse_sources(raw.get("sources", []))
        return BrandDefaults(
            brand_id=str(raw["brand_id"]),
            brand_name=str(raw["brand_name"]),
            region=str(raw.get("region", "Global")),
            wmi_prefixes=tuple(str(p).upper() for p in raw.get("wmi_prefixes", [])),
            default_platform_id=str(raw["default_platform_id"]),
            oem_portal_name=str(raw.get("oem_portal_name", "Official OEM J2534 Portal")),
            oem_portal_url=str(raw.get("oem_portal_url", "https://www.sae.org/standards/content/j2534/")),
            sources=sources,
            workflow_templates=tuple(str(t) for t in raw.get("workflow_templates", ["ALL"])),
            default_powertrains=tuple(str(p).upper() for p in raw.get("default_powertrains", ["ICE", "DIESEL", "HEV"])),
            supported_makes=tuple(str(m) for m in raw.get("supported_makes", [])),
        )

    def get(self, plugin_id: str) -> ManufacturerPlugin:
        resolved = self._brand_aliases.get(plugin_id, plugin_id)
        if resolved not in self._plugins:
            raise KeyError(f"Unknown manufacturer plugin: {plugin_id}")
        return self._plugins[resolved]

    def list_all(self) -> tuple[ManufacturerPlugin, ...]:
        return tuple(self._plugins[k] for k in sorted(self._plugins))

    def list_by_brand(self, brand_id: str) -> tuple[ManufacturerPlugin, ...]:
        return tuple(p for p in self.list_all() if p.metadata.brand_id == brand_id)

    def resolve_coverage(self, query: str) -> dict[str, Any]:
        """Resolve a vehicle make name or 17-char VIN to exact or universal fallback coverage."""
        clean = query.strip()
        if not clean:
            return {"query": "", "coverage_tier": "NONE", "matches": []}
        upper = clean.upper()
        if len(upper) >= 10 and upper.isalnum():
            matched = self.resolve_by_vin(upper)
            tier = "UNIVERSAL_OBD2_FALLBACK" if matched.metadata.id == "generic_obd2" else "PLATFORM_PACK"
            return {
                "query": upper,
                "match_type": "VIN",
                "coverage_tier": tier,
                "decoded_year": decode_vin_model_year(upper),
                "matches": [
                    {
                        "id": matched.metadata.id,
                        "name": matched.metadata.name,
                        "brand_name": matched.metadata.brand_name,
                        "supported_makes": list(matched.metadata.supported_makes),
                        "ecu_count": len(matched.ecu_topology()),
                        "workflow_count": len(matched.workflows()),
                        "default_mux_mode": matched.metadata.default_mux_mode.value,
                    }
                ],
            }

        ql = clean.lower()
        found: list[ManufacturerPlugin] = []
        for p in self.list_all():
            if p.metadata.id == "generic_obd2":
                continue
            hay = " ".join(
                (p.metadata.name, p.metadata.brand_name, p.metadata.sample_model, " ".join(p.metadata.supported_makes))
            ).lower()
            if ql in hay:
                found.append(p)
        if found:
            return {
                "query": clean,
                "match_type": "MAKE",
                "coverage_tier": "PLATFORM_PACK",
                "matches": [
                    {
                        "id": p.metadata.id,
                        "name": p.metadata.name,
                        "brand_name": p.metadata.brand_name,
                        "supported_makes": list(p.metadata.supported_makes),
                        "ecu_count": len(p.ecu_topology()),
                        "workflow_count": len(p.workflows()),
                        "default_mux_mode": p.metadata.default_mux_mode.value,
                    }
                    for p in found
                ],
            }
        fb = self.get("generic_obd2")
        return {
            "query": clean,
            "match_type": "MAKE_FALLBACK",
            "coverage_tier": "UNIVERSAL_OBD2_FALLBACK",
            "matches": [
                {
                    "id": fb.metadata.id,
                    "name": fb.metadata.name,
                    "brand_name": fb.metadata.brand_name,
                    "supported_makes": ["All 1996-2030+ OBD-II / OBDonUDS / ZEVonUDS Vehicles"],
                    "ecu_count": len(fb.ecu_topology()),
                    "workflow_count": len(fb.workflows()),
                    "default_mux_mode": fb.metadata.default_mux_mode.value,
                }
            ],
        }

    def resolve_by_vin(self, vin: str) -> ManufacturerPlugin:
        best_plugin: ManufacturerPlugin | None = None
        best_score = -1
        for plugin in self._plugins.values():
            if plugin.metadata.id == "generic_obd2":
                continue
            score = plugin.vin_match_score(vin)
            if score < 0:
                continue
            if not isinstance(plugin, DeclarativeYamlPlugin):
                score += 100
            if score > best_score:
                best_score = score
                best_plugin = plugin
        return best_plugin if best_plugin is not None else self.get("generic_obd2")

    @classmethod
    def default_registry(cls) -> ManufacturerRegistry:
        reg = cls()
        reg.load_directory(Path(__file__).resolve().parent / "packs")
        return reg
