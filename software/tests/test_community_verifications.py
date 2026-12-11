"""End-to-end tests for SafeBridge VCI community verification schema, VIN-first issue parser, matrix build & API."""

from __future__ import annotations

import json
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SOFTWARE_ROOT = REPO_ROOT / "software"
SCRIPTS_ROOT = REPO_ROOT / "scripts"
for p in (SOFTWARE_ROOT, SCRIPTS_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import apply_community_report  # noqa: E402
import build_community_matrix  # noqa: E402
from safebridge.domain.models import CommunityReport, CommunityStatus, CommunityVerdict  # noqa: E402
from safebridge.oem.community import (  # noqa: E402
    CommunityMatrix,
    CommunityValidationError,
    build_issue_report_url,
    contains_raw_full_vin,
    extract_webui_meta,
    resolve_issue_target,
    sanitize_vin_prefix,
    scrub_full_vins,
    summarize_reports,
)
from safebridge.oem.plugin import ManufacturerRegistry  # noqa: E402
from safebridge.server.app import create_server  # noqa: E402


def test_vin_privacy_sanitization_and_detection() -> None:
    # Full 17-char VIN gets strictly truncated to first 10 chars (WMI+VDS+MY)
    assert sanitize_vin_prefix("WVWZZZAUZJW118240") == "WVWZZZAUZJ"
    assert sanitize_vin_prefix("WVWZZZAUZJ (2018 VW Golf 7.5)") == "WVWZZZAUZJ"
    assert sanitize_vin_prefix("WVWZZZAUZJXXXXXXX") == "WVWZZZAUZJ"
    assert contains_raw_full_vin("Tested on WVWZZZAUZJW118240 works!") is True
    assert contains_raw_full_vin("Tested on WVWZZZAUZJXXXXXXX works!") is False
    assert contains_raw_full_vin("Tested on WVWZZZAUZJ works!") is False
    assert scrub_full_vins("VIN WVWZZZAUZJW118240 ok") == "VIN WVWZZZAUZJXXXXXXX ok"


def test_status_aggregation_all_five_states_and_superseded() -> None:
    def _rep(idx: int, verdict: CommunityVerdict, *, superseded: bool = False) -> CommunityReport:
        return CommunityReport(
            id=f"2026-12-18-u{idx}-01",
            date=f"2026-12-{10 + idx:02d}",
            contributor=f"@user{idx}",
            verdict=verdict,
            vin_prefix="WVWZZZAUZJ",
            superseded=superseded,
        )

    assert summarize_reports(()).status == CommunityStatus.UNTESTED

    # 1-report fast-start rule
    s_ver = summarize_reports((_rep(1, CommunityVerdict.VERIFIED),))
    assert s_ver.status == CommunityStatus.VERIFIED
    assert s_ver.verified_count == 1

    # Failed only -> ISSUE
    s_iss = summarize_reports((_rep(1, CommunityVerdict.FAILED),))
    assert s_iss.status == CommunityStatus.ISSUE
    assert s_iss.failed_count == 1

    # Mixed VERIFIED + FAILED -> CAVEATS
    s_mix = summarize_reports((_rep(1, CommunityVerdict.VERIFIED), _rep(2, CommunityVerdict.FAILED)))
    assert s_mix.status == CommunityStatus.CAVEATS
    assert s_mix.verified_count == 1 and s_mix.failed_count == 1

    # Partial -> CAVEATS
    assert summarize_reports((_rep(1, CommunityVerdict.PARTIAL),)).status == CommunityStatus.CAVEATS

    # OEM_LOCKED only -> OEM_GATE
    assert summarize_reports((_rep(1, CommunityVerdict.OEM_LOCKED),)).status == CommunityStatus.OEM_GATE

    # Superseded old failure + fresh verified -> VERIFIED
    s_sup = summarize_reports((
        _rep(1, CommunityVerdict.FAILED, superseded=True),
        _rep(2, CommunityVerdict.VERIFIED),
    ))
    assert s_sup.status == CommunityStatus.VERIFIED
    assert s_sup.failed_count == 0 and s_sup.total_reports == 1


def test_vin_first_issue_resolver_handles_handwritten_and_exact_ids() -> None:
    reg = ManufacturerRegistry.default_registry()

    # Exact workflow ID (1-click from WebUI or COMPATIBILITY.md)
    pid, wid, vp, veh = resolve_issue_target(reg, "WVWZZZAUZJ (2018 VW Golf 7.5)", "vag_mqb_epb_service")
    assert pid == "vag_mqb"
    assert wid == "vag_mqb_epb_service"
    assert vp == "WVWZZZAUZJ"
    assert "Golf" in veh

    # Plain human text + 10-char VIN auto-routes to exact platform & procedure
    pid2, wid2, vp2, _ = resolve_issue_target(reg, "WVWZZZAUZJ", "EPB rear brake pad")
    assert pid2 == "vag_mqb"
    assert wid2 == "vag_mqb_epb_service"
    assert vp2 == "WVWZZZAUZJ"

    # Full 17-char VIN pasted by newcomer gets safely truncated to 10 chars
    pid3, wid3, vp3, _ = resolve_issue_target(reg, "YV1DZ8256F2714920", "volvo_fsm_adas_cal")
    assert pid3 == "volvo_p3"
    assert wid3 == "volvo_fsm_adas_cal"
    assert vp3 == "YV1DZ8256F"


def test_end_to_end_issue_form_apply_matrix_build_and_api(tmp_path: Path) -> None:
    verif_dir = tmp_path / "verifications"
    verif_dir.mkdir()

    issue_body = """
### VIN (first 10 characters)

WVWZZZAUZJW118240 (2018 VW Golf 7.5 2.0 TDI)

### Procedure

EPB rear brake pad

### Result

Works on Vehicle

### Notes (optional)

Retracted calipers cleanly, swapped pads, 0 DTCs. [sb-meta: hw=5Q0 614 517 CG; sw=0643]

### Real-Vehicle Confirmation

- [X] Tested on a real physical vehicle (not the built-in simulator)
"""
    fields = apply_community_report.parse_issue_markdown(issue_body)
    res = apply_community_report.apply_report(
        fields,
        author="mechanic_alex",
        issue_number=77,
        report_date="2026-12-18",
        verifications_dir=verif_dir,
        rebuild=False,
    )
    assert res["platform_id"] == "vag_mqb"
    assert res["workflow_id"] == "vag_mqb_epb_service"
    assert res["verdict"] == "VERIFIED"
    assert res["vin_prefix"] == "WVWZZZAUZJ"

    # Rejects unchecked real-vehicle confirmation
    bad_fields = dict(fields)
    bad_fields["confirmations"] = "- [ ] Tested on a real physical vehicle (not the built-in simulator)"
    with pytest.raises(CommunityValidationError, match="real physical vehicle"):
        apply_community_report.apply_report(
            bad_fields,
            author="sim_user",
            issue_number=78,
            verifications_dir=verif_dir,
            rebuild=False,
        )

    # Compile into isolated outputs & verify --check succeeds
    matrix_json = tmp_path / "community_matrix.json"
    compat_md = tmp_path / "COMPATIBILITY.md"
    readme_md = tmp_path / "README.md"
    readme_md.write_text("# Test\n<!-- COMMUNITY_STATS:START -->\nold\n<!-- COMMUNITY_STATS:END -->\n", encoding="utf-8")

    rc = build_community_matrix.build_all(
        verifications_dir=verif_dir,
        matrix_json_path=matrix_json,
        compat_md_path=compat_md,
        readme_md_path=readme_md,
        check=False,
    )
    assert rc == 0
    assert build_community_matrix.build_all(
        verifications_dir=verif_dir,
        matrix_json_path=matrix_json,
        compat_md_path=compat_md,
        readme_md_path=readme_md,
        check=True,
    ) == 0

    compiled = json.loads(matrix_json.read_text(encoding="utf-8"))
    assert compiled["totals"]["verified"] == 1
    assert compiled["totals"]["reports"] == 1
    epb_info = compiled["procedures"]["vag_mqb_epb_service"]
    assert epb_info["status"] == "VERIFIED"
    assert epb_info["reports"][0]["ecu_hw"] == "5Q0 614 517 CG"
    assert epb_info["reports"][0]["ecu_sw"] == "0643"
    assert "WVWZZZAUZJW118240" not in matrix_json.read_text(encoding="utf-8")
    assert "`VERIFIED`" in compat_md.read_text(encoding="utf-8")
    assert "`1` /" in readme_md.read_text(encoding="utf-8")

    # Verify HTTP API propagates community status cleanly to both Companion & ESP32 WebUI endpoints
    loaded_matrix = CommunityMatrix.from_compiled_json(matrix_json)
    server, state = create_server("127.0.0.1", 0, community=loaded_matrix)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        state.emulator.load_vehicle_profile("vag_mqb", explicit_platform=True)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/workflows") as r:
            wf_data = json.loads(r.read().decode("utf-8"))
        epb_wf = next(w for w in wf_data["workflows"] if w["id"] == "vag_mqb_epb_service")
        assert epb_wf["community_status"] == "VERIFIED"
        assert epb_wf["community_verified_count"] == 1

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/community/summary") as r:
            comm_sum = json.loads(r.read().decode("utf-8"))
        assert comm_sum["totals"]["verified"] == 1
    finally:
        state.stop()
        server.shutdown()
        server.server_close()


def test_webui_meta_and_prefilled_url_helpers() -> None:
    clean, hw, sw = extract_webui_meta("Worked great [sb-meta: hw=3Q0 907 530 L; sw=4326]")
    assert clean == "Worked great"
    assert hw == "3Q0 907 530 L"
    assert sw == "4326"

    url = build_issue_report_url("vag_mqb_epb_service", vin="WVWZZZAUZJW118240", verdict=CommunityVerdict.VERIFIED)
    assert "template=procedure-report.yml" in url
    assert "procedure=vag_mqb_epb_service" in url
    assert "vin=WVWZZZAUZJ" in url
    assert "W118240" not in url
