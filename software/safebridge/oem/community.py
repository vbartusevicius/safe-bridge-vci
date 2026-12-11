"""Community-verified vehicle procedure ledger, validator, VIN-first issue resolver & matrix loader."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import yaml

from safebridge.domain.models import (
    CommunityReport,
    CommunityStatus,
    CommunityVerdict,
    ProcedureCommunitySummary,
    WriteOperationClass,
)
from safebridge.oem.plugin import ManufacturerRegistry, decode_vin_model_year

REPO_URL = "https://github.com/vbartusevicius/safe-bridge-vci"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_VERIFICATIONS_DIR = REPO_ROOT / "community" / "verifications"
DEFAULT_MATRIX_JSON = Path(__file__).resolve().parent / "generated" / "community_matrix.json"

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_VIN_TOKEN_RE = re.compile(r"\b([A-HJ-NPR-Z0-9]{10}[A-HJ-NPR-Z0-9X*]{0,7})\b", re.IGNORECASE)
_RAW_FULL_VIN_RE = re.compile(r"\b[A-HJ-NPR-Z0-9]{11}\d{6}\b", re.IGNORECASE)
_META_TAG_RE = re.compile(r"\[sb-meta:\s*([^\]]+)\]", re.IGNORECASE)

_VERDICT_ALIASES: dict[str, CommunityVerdict] = {
    "verified": CommunityVerdict.VERIFIED,
    "works": CommunityVerdict.VERIFIED,
    "works on vehicle": CommunityVerdict.VERIFIED,
    "confirmed": CommunityVerdict.VERIFIED,
    "partial": CommunityVerdict.PARTIAL,
    "works with caveats": CommunityVerdict.PARTIAL,
    "caveats": CommunityVerdict.PARTIAL,
    "failed": CommunityVerdict.FAILED,
    "failed (ecu rejected)": CommunityVerdict.FAILED,
    "failed / ecu rejected": CommunityVerdict.FAILED,
    "errored": CommunityVerdict.FAILED,
    "issue": CommunityVerdict.FAILED,
    "oem_locked": CommunityVerdict.OEM_LOCKED,
    "oem locked": CommunityVerdict.OEM_LOCKED,
    "blocked by oem gate": CommunityVerdict.OEM_LOCKED,
    "oem gate": CommunityVerdict.OEM_LOCKED,
}

VERDICT_FORM_LABELS: dict[CommunityVerdict, str] = {
    CommunityVerdict.VERIFIED: "Works on Vehicle",
    CommunityVerdict.PARTIAL: "Works with Caveats",
    CommunityVerdict.FAILED: "Failed (ECU Rejected)",
    CommunityVerdict.OEM_LOCKED: "Blocked by OEM Gate",
}


class CommunityValidationError(ValueError):
    """Raised when a community verification report violates schema, registry, or privacy rules."""


def sanitize_vin_prefix(raw: str) -> str:
    """Extract at most the first 10 VIN chars (WMI+VDS+MY), stripping serial digits for privacy."""
    cleaned = raw.strip().upper()
    if not cleaned:
        return ""
    for m in _VIN_TOKEN_RE.finditer(cleaned):
        tok = m.group(1).upper()
        prefix = tok[:10]
        if re.fullmatch(r"[A-HJ-NPR-Z0-9]{10}", prefix) and any(ch.isalpha() for ch in prefix[:3]):
            return prefix
    compact = re.sub(r"[^A-HJ-NPR-Z0-9]", "", cleaned)
    if len(compact) >= 10 and any(ch.isalpha() for ch in compact[:3]):
        return compact[:10]
    return ""


def scrub_full_vins(text: str) -> str:
    """Replace any unmasked 17-character VINs inside free text with 10-char prefix + XXXXXXX."""
    return _RAW_FULL_VIN_RE.sub(lambda m: m.group(0)[:10].upper() + "XXXXXXX", text)


def contains_raw_full_vin(text: str) -> bool:
    """Return True if text appears to contain an unmasked 17-character VIN with serial digits."""
    return bool(_RAW_FULL_VIN_RE.search(text))


def parse_verdict_label(raw: str) -> CommunityVerdict:
    key = raw.strip().lower()
    if key in _VERDICT_ALIASES:
        return _VERDICT_ALIASES[key]
    for alias, verdict in _VERDICT_ALIASES.items():
        if key.startswith(alias):
            return verdict
    raise CommunityValidationError(f"Unknown verdict '{raw}'. Expected one of: Works on Vehicle, Works with Caveats, Failed (ECU Rejected), Blocked by OEM Gate.")


def extract_webui_meta(notes: str) -> tuple[str, str, str]:
    """Extract optional `[sb-meta: hw=...; sw=...]` tag from notes, returning (clean_notes, ecu_hw, ecu_sw)."""
    m = _META_TAG_RE.search(notes)
    if not m:
        return notes.strip(), "", ""
    ecu_hw = ""
    ecu_sw = ""
    for part in m.group(1).split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k_norm = k.strip().lower()
        v_norm = v.strip()
        if k_norm in ("hw", "ecu_hw"):
            ecu_hw = v_norm
        elif k_norm in ("sw", "ecu_sw"):
            ecu_sw = v_norm
    clean = _META_TAG_RE.sub("", notes).strip()
    return clean, ecu_hw, ecu_sw


def summarize_reports(reports: tuple[CommunityReport, ...]) -> ProcedureCommunitySummary:
    """Compute procedure verification status using the 1-report fast-start rule."""
    active = tuple(r for r in reports if not r.superseded)
    if not active:
        return ProcedureCommunitySummary(status=CommunityStatus.UNTESTED, reports=reports)

    v_cnt = sum(1 for r in active if r.verdict == CommunityVerdict.VERIFIED)
    p_cnt = sum(1 for r in active if r.verdict == CommunityVerdict.PARTIAL)
    f_cnt = sum(1 for r in active if r.verdict == CommunityVerdict.FAILED)
    o_cnt = sum(1 for r in active if r.verdict == CommunityVerdict.OEM_LOCKED)
    last_date = max(r.date for r in active)

    if o_cnt > 0 and v_cnt == 0 and p_cnt == 0 and f_cnt == 0:
        status = CommunityStatus.OEM_GATE
    elif v_cnt >= 1 and p_cnt == 0 and f_cnt == 0 and o_cnt == 0:
        status = CommunityStatus.VERIFIED
    elif f_cnt >= 1 and v_cnt == 0 and p_cnt == 0:
        status = CommunityStatus.ISSUE
    else:
        status = CommunityStatus.CAVEATS

    return ProcedureCommunitySummary(
        status=status,
        verified_count=v_cnt,
        partial_count=p_cnt,
        failed_count=f_cnt,
        oem_locked_count=o_cnt,
        total_reports=len(active),
        last_reported_date=last_date,
        reports=reports,
    )


def build_issue_report_url(
    workflow_id: str,
    *,
    vin: str = "",
    verdict: CommunityVerdict | None = None,
    notes: str = "",
    repo_url: str = REPO_URL,
) -> str:
    """Build a pre-filled 1-click GitHub Issue Form URL with VIN masked to 10 characters."""
    params: dict[str, str] = {
        "template": "procedure-report.yml",
        "procedure": workflow_id,
    }
    vin_prefix = sanitize_vin_prefix(vin)
    if vin_prefix:
        params["vin"] = vin_prefix
    if verdict is not None:
        params["result"] = VERDICT_FORM_LABELS[verdict]
    if notes.strip():
        params["notes"] = scrub_full_vins(notes.strip())
    return f"{repo_url.rstrip('/')}/issues/new?{urlencode(params)}"


def resolve_issue_target(
    registry: ManufacturerRegistry,
    vin_or_car: str,
    procedure_input: str,
) -> tuple[str, str, str, str]:
    """Resolve a human-entered VIN/car + procedure text to (platform_id, workflow_id, vin_prefix, vehicle_hint)."""
    proc_raw = procedure_input.strip()
    if not proc_raw:
        raise CommunityValidationError("Procedure field is empty.")

    vin_prefix = sanitize_vin_prefix(vin_or_car)
    vehicle_hint = scrub_full_vins(vin_or_car.strip())
    if vin_prefix and vehicle_hint.upper() == vin_prefix:
        yr = decode_vin_model_year(vin_prefix)
        vehicle_hint = f"MY{yr}" if yr else ""
    elif vin_prefix:
        stripped = re.sub(r"\b[A-HJ-NPR-Z0-9]{10}[A-HJ-NPR-Z0-9X*]{0,7}\b", "", vehicle_hint, flags=re.IGNORECASE)
        stripped = stripped.strip(" -()/,:")
        if stripped:
            vehicle_hint = stripped
        else:
            yr = decode_vin_model_year(vin_prefix)
            vehicle_hint = f"MY{yr}" if yr else ""

    # 1. Exact workflow_id match anywhere in registry (covers all pre-filled links & exact IDs)
    proc_lower = proc_raw.lower()
    for pack in registry.list_all():
        for wf in pack.workflows():
            if wf.id.lower() == proc_lower:
                return pack.metadata.id, wf.id, vin_prefix, vehicle_hint

    # 2. Resolve platform from VIN first (preferred), then make/model query
    candidate_packs = []
    if vin_prefix:
        resolved = registry.resolve_by_vin(vin_prefix)
        candidate_packs.append(resolved)
    else:
        cov = registry.resolve_coverage(vin_or_car)
        for m in cov.get("matches", []):
            candidate_packs.append(registry.get(m["id"]))

    if not candidate_packs:
        raise CommunityValidationError(
            f"Could not identify a vehicle platform from '{vin_or_car}'. "
            "Provide the first 10 characters of the VIN (e.g. WVWZZZAUZJ) or make/platform."
        )

    # 3. Match procedure inside the resolved platform(s)
    proc_tokens = {t for t in re.findall(r"[a-z0-9]+", proc_lower) if len(t) >= 2}
    scored: list[tuple[int, str, str, str]] = []
    for pack in candidate_packs:
        pid = pack.metadata.id
        for wf in pack.workflows():
            wid_l = wf.id.lower()
            tid_l = wf.template_id.lower()
            title_l = wf.title.lower()
            if proc_lower in (wid_l, tid_l):
                return pid, wf.id, vin_prefix, vehicle_hint
            score = 0
            if proc_lower in title_l or proc_lower in wid_l:
                score += 100
            wf_tokens = set(re.findall(r"[a-z0-9]+", f"{wid_l} {tid_l} {title_l} {wf.category.lower()}"))
            overlap = len(proc_tokens & wf_tokens)
            if overlap:
                score += overlap * 20
            if score > 0:
                scored.append((score, pid, wf.id, wf.title))

    scored.sort(key=lambda item: (-item[0], item[2]))
    if not scored:
        raise CommunityValidationError(
            f"Could not match procedure '{proc_raw}' inside platform '{candidate_packs[0].metadata.id}'."
        )
    if len(scored) > 1 and scored[0][0] == scored[1][0] and scored[0][0] < 100:
        suggestions = ", ".join(f"{s[2]} ({s[3]})" for s in scored[:4])
        raise CommunityValidationError(
            f"Procedure '{proc_raw}' is ambiguous on '{candidate_packs[0].metadata.id}'. Matches: {suggestions}"
        )
    _, best_pid, best_wid, _ = scored[0]
    return best_pid, best_wid, vin_prefix, vehicle_hint


class CommunityMatrix:
    """In-memory index of community-verified vehicle procedure reports."""

    def __init__(
        self,
        summaries: dict[str, ProcedureCommunitySummary] | None = None,
        *,
        repo_url: str = REPO_URL,
    ) -> None:
        self._summaries: dict[str, ProcedureCommunitySummary] = dict(summaries or {})
        self.repo_url = repo_url

    @classmethod
    def empty(cls) -> CommunityMatrix:
        return cls({})

    @classmethod
    def load_default(cls, registry: ManufacturerRegistry | None = None) -> CommunityMatrix:
        if DEFAULT_MATRIX_JSON.is_file():
            return cls.from_compiled_json(DEFAULT_MATRIX_JSON)
        if DEFAULT_VERIFICATIONS_DIR.is_dir():
            reg = registry or ManufacturerRegistry.default_registry()
            return cls.from_verifications_dir(DEFAULT_VERIFICATIONS_DIR, reg)
        return cls.empty()

    @classmethod
    def from_verifications_dir(
        cls,
        verifications_dir: Path,
        registry: ManufacturerRegistry,
    ) -> CommunityMatrix:
        if not verifications_dir.is_dir():
            return cls.empty()

        # Build fast lookup of valid (platform_id -> {workflow_id -> WorkflowDefinition})
        valid_workflows: dict[str, dict[str, Any]] = {}
        for pack in registry.list_all():
            valid_workflows[pack.metadata.id] = {wf.id: wf for wf in pack.workflows()}

        summaries: dict[str, ProcedureCommunitySummary] = {}
        for yml_path in sorted(verifications_dir.rglob("*.yaml")):
            raw = yaml.safe_load(yml_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise CommunityValidationError(f"{yml_path}: root YAML must be a mapping.")

            platform_id = str(raw.get("platform_id", "")).strip()
            workflow_id = str(raw.get("workflow_id", "")).strip()
            if platform_id not in valid_workflows:
                raise CommunityValidationError(f"{yml_path}: unknown platform_id '{platform_id}'.")
            if workflow_id not in valid_workflows[platform_id]:
                raise CommunityValidationError(
                    f"{yml_path}: unknown workflow_id '{workflow_id}' for platform '{platform_id}'."
                )
            wf_def = valid_workflows[platform_id][workflow_id]
            if wf_def.operation_class == WriteOperationClass.EMISSIONS_DISABLE:
                raise CommunityValidationError(f"{yml_path}: blocked workflow '{workflow_id}' cannot be verified (LEG-2).")

            raw_reports = raw.get("reports", [])
            if not isinstance(raw_reports, list):
                raise CommunityValidationError(f"{yml_path}: 'reports' must be a list.")

            seen_ids: set[str] = set()
            parsed: list[CommunityReport] = []
            for idx, item in enumerate(raw_reports):
                if not isinstance(item, dict):
                    raise CommunityValidationError(f"{yml_path}: reports[{idx}] must be a mapping.")
                rid = str(item.get("id", "")).strip()
                if not rid or rid in seen_ids:
                    raise CommunityValidationError(f"{yml_path}: reports[{idx}] missing or duplicate id '{rid}'.")
                seen_ids.add(rid)

                dt = str(item.get("date", "")).strip()
                if not _DATE_RE.match(dt):
                    raise CommunityValidationError(f"{yml_path}: reports[{idx}] invalid date '{dt}' (expected YYYY-MM-DD).")

                contrib = str(item.get("contributor", "")).strip()
                if not contrib:
                    raise CommunityValidationError(f"{yml_path}: reports[{idx}] missing contributor.")

                verdict = parse_verdict_label(str(item.get("verdict", "")))
                vin_prefix = str(item.get("vin_prefix", "")).strip().upper()
                if vin_prefix and (len(vin_prefix) > 10 or not re.fullmatch(r"[A-HJ-NPR-Z0-9]{3,10}", vin_prefix)):
                    raise CommunityValidationError(
                        f"{yml_path}: reports[{idx}] vin_prefix '{vin_prefix}' must be 3–10 uppercase VIN characters (never full 17-char VIN)."
                    )

                vehicle = str(item.get("vehicle", "")).strip()
                notes = str(item.get("notes", "")).strip()
                if contains_raw_full_vin(vehicle) or contains_raw_full_vin(notes):
                    raise CommunityValidationError(
                        f"{yml_path}: reports[{idx}] contains an unmasked 17-character VIN; mask last 7 digits for privacy."
                    )

                src_issue_raw = item.get("source_issue")
                src_issue = None if src_issue_raw in (None, "") else int(src_issue_raw)

                parsed.append(
                    CommunityReport(
                        id=rid,
                        date=dt,
                        contributor=contrib,
                        verdict=verdict,
                        vin_prefix=vin_prefix,
                        vehicle=vehicle,
                        notes=notes,
                        source_issue=src_issue,
                        ecu_hw=str(item.get("ecu_hw", "")).strip(),
                        ecu_sw=str(item.get("ecu_sw", "")).strip(),
                        superseded=bool(item.get("superseded", False)),
                    )
                )

            parsed.sort(key=lambda r: (r.date, r.id), reverse=True)
            if workflow_id in summaries:
                raise CommunityValidationError(f"{yml_path}: duplicate verification file for workflow_id '{workflow_id}'.")
            summaries[workflow_id] = summarize_reports(tuple(parsed))

        return cls(summaries)

    @classmethod
    def from_compiled_json(cls, path: Path) -> CommunityMatrix:
        raw = json.loads(path.read_text(encoding="utf-8"))
        summaries: dict[str, ProcedureCommunitySummary] = {}
        for wid, item in (raw.get("procedures") or {}).items():
            reports = tuple(
                CommunityReport(
                    id=str(r["id"]),
                    date=str(r["date"]),
                    contributor=str(r["contributor"]),
                    verdict=CommunityVerdict(str(r["verdict"])),
                    vin_prefix=str(r.get("vin_prefix", "")),
                    vehicle=str(r.get("vehicle", "")),
                    notes=str(r.get("notes", "")),
                    source_issue=r.get("source_issue"),
                    ecu_hw=str(r.get("ecu_hw", "")),
                    ecu_sw=str(r.get("ecu_sw", "")),
                    superseded=bool(r.get("superseded", False)),
                )
                for r in item.get("reports", [])
            )
            summaries[wid] = ProcedureCommunitySummary(
                status=CommunityStatus(str(item["status"])),
                verified_count=int(item.get("verified_count", 0)),
                partial_count=int(item.get("partial_count", 0)),
                failed_count=int(item.get("failed_count", 0)),
                oem_locked_count=int(item.get("oem_locked_count", 0)),
                total_reports=int(item.get("total_reports", 0)),
                last_reported_date=str(item.get("last_reported_date", "")),
                reports=reports,
            )
        return cls(summaries, repo_url=str(raw.get("repo_url", REPO_URL)))

    def summary_for(self, workflow_id: str) -> ProcedureCommunitySummary:
        return self._summaries.get(workflow_id, ProcedureCommunitySummary())

    def summary_dict_for(self, workflow_id: str) -> dict[str, Any]:
        s = self.summary_for(workflow_id)
        return {
            "status": s.status.value,
            "verified_count": s.verified_count,
            "partial_count": s.partial_count,
            "failed_count": s.failed_count,
            "oem_locked_count": s.oem_locked_count,
            "total_reports": s.total_reports,
            "last_reported_date": s.last_reported_date,
            "reports": [
                {
                    **asdict(r),
                    "verdict": r.verdict.value,
                }
                for r in s.reports
            ],
        }

    def platform_counts(self, pack_workflows: tuple[Any, ...]) -> dict[str, int]:
        counts = {
            "total": len(pack_workflows),
            "verified": 0,
            "caveats": 0,
            "issue": 0,
            "oem_gate": 0,
            "untested": 0,
            "reports": 0,
        }
        for wf in pack_workflows:
            s = self.summary_for(wf.id)
            counts["reports"] += s.total_reports
            if s.status == CommunityStatus.VERIFIED:
                counts["verified"] += 1
            elif s.status == CommunityStatus.CAVEATS:
                counts["caveats"] += 1
            elif s.status == CommunityStatus.ISSUE:
                counts["issue"] += 1
            elif s.status == CommunityStatus.OEM_GATE:
                counts["oem_gate"] += 1
            else:
                counts["untested"] += 1
        return counts

    def to_compiled_dict(self, registry: ManufacturerRegistry) -> dict[str, Any]:
        packs = registry.list_all()
        totals = {
            "platforms": len(packs),
            "procedures": 0,
            "verified": 0,
            "caveats": 0,
            "issue": 0,
            "oem_gate": 0,
            "untested": 0,
            "reports": 0,
        }
        platforms_out: dict[str, dict[str, int]] = {}
        procedures_out: dict[str, dict[str, Any]] = {}

        for pack in sorted(packs, key=lambda p: p.metadata.id):
            wfs = pack.workflows()
            p_counts = self.platform_counts(wfs)
            platforms_out[pack.metadata.id] = p_counts
            totals["procedures"] += p_counts["total"]
            totals["verified"] += p_counts["verified"]
            totals["caveats"] += p_counts["caveats"]
            totals["issue"] += p_counts["issue"]
            totals["oem_gate"] += p_counts["oem_gate"]
            totals["untested"] += p_counts["untested"]
            totals["reports"] += p_counts["reports"]
            for wf in sorted(wfs, key=lambda w: w.id):
                s = self.summary_for(wf.id)
                if s.status != CommunityStatus.UNTESTED or s.reports:
                    procedures_out[wf.id] = self.summary_dict_for(wf.id)

        return {
            "schema_version": "1.0",
            "repo_url": self.repo_url,
            "totals": totals,
            "platforms": platforms_out,
            "procedures": procedures_out,
        }
