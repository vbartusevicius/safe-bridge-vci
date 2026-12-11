#!/usr/bin/env python3
"""Parse a newcomer's VIN-first GitHub Issue Form report, append to community/verifications/, and rebuild artifacts."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "software"))
sys.path.insert(0, str(ROOT / "scripts"))

import build_community_matrix  # noqa: E402
from safebridge.oem.community import (  # noqa: E402
    DEFAULT_VERIFICATIONS_DIR,
    CommunityValidationError,
    extract_webui_meta,
    parse_verdict_label,
    resolve_issue_target,
    scrub_full_vins,
)
from safebridge.oem.plugin import ManufacturerRegistry  # noqa: E402

_HEADING_RE = re.compile(r"^###\s+(.+?)\s*$")


def parse_issue_markdown(body: str) -> dict[str, str]:
    """Parse standard GitHub Issue Form markdown (`### Heading\\n\\nValue`) into normalized keys."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in body.splitlines():
        m = _HEADING_RE.match(line)
        if m:
            current = m.group(1).strip().lower()
            sections[current] = []
        elif current is not None:
            sections[current].append(line)

    out: dict[str, str] = {}
    for heading, lines in sections.items():
        val = "\n".join(lines).strip()
        if val == "_No response_":
            val = ""
        if "confirm" in heading or "real" in heading or "check" in heading:
            out["confirmations"] = val
        elif "vin" in heading or "vehicle" in heading:
            out["vin"] = val
        elif "procedure" in heading:
            out["procedure"] = val
        elif "result" in heading or "verdict" in heading:
            out["result"] = val
        elif "note" in heading:
            out["notes"] = val
    return out


def _is_real_vehicle_confirmed(raw: Any) -> bool:
    if isinstance(raw, list):
        return any("real" in str(item).lower() for item in raw)
    text = str(raw or "")
    return bool(re.search(r"-\s*\[[xX]\].*real", text, re.IGNORECASE))


def apply_report(
    fields: dict[str, Any],
    *,
    author: str,
    issue_number: int | None,
    report_date: str | None = None,
    verifications_dir: Path = DEFAULT_VERIFICATIONS_DIR,
    rebuild: bool = True,
) -> dict[str, Any]:
    confirmations = fields.get("confirmations") or fields.get("real_vehicle") or ""
    if not _is_real_vehicle_confirmed(confirmations):
        raise CommunityValidationError(
            "The 'Tested on a real physical vehicle (not simulator)' checkbox must be checked."
        )

    vin_or_car = str(fields.get("vin", "")).strip()
    procedure_in = str(fields.get("procedure", "")).strip()
    result_in = str(fields.get("result", "")).strip()
    notes_in = str(fields.get("notes", "")).strip()

    registry = ManufacturerRegistry.default_registry()
    platform_id, workflow_id, vin_prefix, vehicle_hint = resolve_issue_target(registry, vin_or_car, procedure_in)
    verdict = parse_verdict_label(result_in)
    clean_notes, ecu_hw, ecu_sw = extract_webui_meta(scrub_full_vins(notes_in))

    date_str = report_date or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    clean_author = author.strip().lstrip("@") or "community"
    contributor = f"@{clean_author}"
    slug_author = re.sub(r"[^a-zA-Z0-9_-]", "", clean_author)[:24] or "user"

    target_path = verifications_dir / platform_id / f"{workflow_id}.yaml"
    if target_path.is_file():
        doc = yaml.safe_load(target_path.read_text(encoding="utf-8")) or {}
        existing_reports: list[dict[str, Any]] = list(doc.get("reports", []))
    else:
        existing_reports = []

    if issue_number is not None and any(r.get("source_issue") == issue_number for r in existing_reports):
        raise CommunityValidationError(f"Issue #{issue_number} is already recorded in {target_path.relative_to(ROOT)}.")

    seq = 1
    existing_ids = {str(r.get("id", "")) for r in existing_reports}
    while True:
        rid = f"{date_str}-{slug_author}-{seq:02d}"
        if rid not in existing_ids:
            break
        seq += 1

    entry: dict[str, Any] = {
        "id": rid,
        "date": date_str,
        "contributor": contributor,
        "verdict": verdict.value,
    }
    if vin_prefix:
        entry["vin_prefix"] = vin_prefix
    if vehicle_hint:
        entry["vehicle"] = vehicle_hint[:140]
    if clean_notes:
        entry["notes"] = clean_notes[:600]
    if issue_number is not None:
        entry["source_issue"] = issue_number
    if ecu_hw:
        entry["ecu_hw"] = ecu_hw[:64]
    if ecu_sw:
        entry["ecu_sw"] = ecu_sw[:64]

    existing_reports.append(entry)
    existing_reports.sort(key=lambda r: (str(r.get("date", "")), str(r.get("id", ""))), reverse=True)

    payload = {
        "platform_id": platform_id,
        "workflow_id": workflow_id,
        "reports": existing_reports,
    }
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    if rebuild:
        rc = build_community_matrix.build_all(verifications_dir=verifications_dir)
        if rc != 0:
            raise CommunityValidationError("Failed to rebuild community matrix after applying report.")

    return {
        "platform_id": platform_id,
        "workflow_id": workflow_id,
        "verdict": verdict.value,
        "vin_prefix": vin_prefix,
        "report_id": rid,
        "file": str(target_path.relative_to(ROOT)) if target_path.is_relative_to(ROOT) else str(target_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply a GitHub Issue Form community report to community/verifications/.")
    parser.add_argument("--issue-body-file", type=Path, help="Path to raw GitHub issue markdown body")
    parser.add_argument("--issue-json", type=str, help="JSON string of parsed issue fields")
    parser.add_argument("--author", required=True, help="GitHub username of reporter")
    parser.add_argument("--issue-number", type=int, default=None, help="GitHub issue number")
    parser.add_argument("--date", type=str, default=None, help="Override report date (YYYY-MM-DD)")
    parser.add_argument("--no-rebuild", action="store_true", help="Skip rebuilding COMPATIBILITY.md & JSON")
    args = parser.parse_args()

    if args.issue_json:
        fields = json.loads(args.issue_json)
    elif args.issue_body_file:
        fields = parse_issue_markdown(args.issue_body_file.read_text(encoding="utf-8"))
    else:
        body_env = os.environ.get("ISSUE_BODY", "")
        if not body_env:
            print("Provide --issue-json, --issue-body-file, or ISSUE_BODY env var.", file=sys.stderr)
            return 2
        fields = parse_issue_markdown(body_env)

    result = apply_report(
        fields,
        author=args.author,
        issue_number=args.issue_number,
        report_date=args.date,
        rebuild=not args.no_rebuild,
    )
    print(json.dumps(result, indent=2))

    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with Path(gh_out).open("a", encoding="utf-8") as fh:
            for k, v in result.items():
                fh.write(f"{k}={v}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
