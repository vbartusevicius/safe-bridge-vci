"""End-to-end tests for Tier 1 (HV Battery Health), Tier 2 (Guided HV BMS), Tier 3 (J2534/ROM Vault) & Disclaimer."""

from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SOFTWARE_ROOT = REPO_ROOT / "software"
if str(SOFTWARE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOFTWARE_ROOT))

from safebridge.domain.hv_battery import (  # noqa: E402
    CrashUnlockPath,
    HvHealthVerdict,
    render_hv_certificate_html,
)
from safebridge.domain.models import ProcedurePhase  # noqa: E402
from safebridge.domain.passthrough import PassThroughProtocol  # noqa: E402
from safebridge.oem.plugin import ManufacturerRegistry  # noqa: E402
from safebridge.server.app import create_server  # noqa: E402
from safebridge.transport.emulator import Obd2VehicleEmulator  # noqa: E402


def test_readme_contains_experimental_no_liability_disclaimer() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8").lower()
    assert "experimental" in readme
    assert "not responsible" in readme
    assert "bricked" in readme
    assert "batteries" in readme
    assert "vehicles" in readme


def test_tier1_hv_battery_hidden_weak_cell_isolation_crash_and_bench_mode() -> None:
    reg = ManufacturerRegistry.default_registry()
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="mitsubishi_can_uds")

    # Healthy Outlander PHEV 80S pack
    snap_ok = emu.read_hv_battery_snapshot()
    assert snap_ok is not None
    assert snap_ok.cell_count == 80
    assert snap_ok.bms_address == "0x761"
    assert snap_ok.health_verdict == HvHealthVerdict.HEALTHY
    assert snap_ok.hidden_weak_cell_alert is False
    assert len(snap_ok.report_sha256) == 64

    # Hidden weak cell despite high headline SOH (>= 90%) -> catches Generational 2026 failure mode!
    emu.update_hv_fault_controls(weak_cell_index=37, weak_cell_sag_mv=95)
    snap_weak = emu.read_hv_battery_snapshot(load_current_a=140.0)
    assert snap_weak is not None
    assert snap_weak.soh_pct >= 90.0
    assert snap_weak.hidden_weak_cell_alert is True
    assert snap_weak.health_verdict == HvHealthVerdict.WEAK_CELL_DETECTED
    assert snap_weak.worst_cell_index == 37
    assert snap_weak.worst_cell_sag_mv >= 95

    # Offline printable HTML certificate has zero external CDN links and embeds SHA-256 + disclaimer
    cert_html = render_hv_certificate_html(snap_weak)
    assert snap_weak.report_sha256 in cert_html
    assert "Experimental Disclaimer" in cert_html
    assert "https://" not in cert_html and "http://" not in cert_html
    assert "<svg" in cert_html

    # Under-load sag test archives verified HV_BATTERY_HEALTH_CERT into Snapshot Vault
    snap_logged, slot = emu.run_hv_load_sag_test()
    assert snap_logged.health_verdict == HvHealthVerdict.WEAK_CELL_DETECTED
    rec = emu.get_snapshot(slot)
    assert rec is not None and rec.backup_type == "HV_BATTERY_HEALTH_CERT"

    # Low isolation (< 500 kOhm -> monitor, < 100 kOhm -> safety lockout)
    emu.update_hv_fault_controls(clear_weak_cell=True, isolation_kohm=240.0)
    assert emu.read_hv_battery_snapshot().health_verdict == HvHealthVerdict.MONITOR_IMBALANCE  # type: ignore[union-attr]
    emu.update_hv_fault_controls(isolation_kohm=65.0)
    assert emu.read_hv_battery_snapshot().health_verdict == HvHealthVerdict.SAFETY_LOCKOUT  # type: ignore[union-attr]

    # Crash-lock unlock path: clean-room on Mitsubishi BMU vs OEM Pass-Through on locked BMW G-Series
    emu.update_hv_fault_controls(isolation_kohm=2800.0, crash_lock=True, pyrofuse_intact=False)
    snap_crash = emu.read_hv_battery_snapshot()
    assert snap_crash is not None
    assert snap_crash.health_verdict == HvHealthVerdict.SAFETY_LOCKOUT
    assert snap_crash.crash_status.unlock_path == CrashUnlockPath.CLEAN_ROOM_UDS

    emu.load_vehicle_profile("bmw_g_u_series_doip", explicit_platform=True)
    emu.update_hv_fault_controls(crash_lock=True, pyrofuse_intact=False)
    bmw_crash = emu.read_hv_battery_snapshot()
    assert bmw_crash is not None
    assert bmw_crash.crash_status.unlock_path == CrashUnlockPath.OEM_PASSTHROUGH_REQUIRED

    # Bench Pack Mode toggles cleanly
    emu.set_hv_bench_mode(True, terminated_120r=False)
    bmw_bench = emu.read_hv_battery_snapshot()
    assert bmw_bench is not None and bmw_bench.bench_mode is True
    assert any("120 Ohm" in f for f in bmw_bench.findings)

    # Pure ICE vehicle reports HV battery unsupported cleanly
    emu.load_vehicle_profile("volvo_p2", explicit_platform=True)
    assert emu.read_hv_battery_snapshot() is None


def test_tier2_guided_hv_bms_workflows_enforce_live_isolation_and_complete() -> None:
    reg = ManufacturerRegistry.default_registry()

    # 1. Mitsubishi Outlander PHEV DBCAM blocks when isolation < 500 kOhm and completes when healthy
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="mitsubishi_can_uds")
    wf_ids = {w.id for w in emu.active_plugin().workflows()}
    assert "mitsubishi_outlander_bmu_dbcam" in wf_ids
    assert "mitsubishi_can_uds__hv_crash_lock_pyrofuse_triage" in wf_ids
    assert "mitsubishi_can_uds__hv_bench_pack_wakeup_test" in wf_ids

    emu.update_hv_fault_controls(isolation_kohm=180.0)
    snap = emu.start_procedure("mitsubishi_outlander_bmu_dbcam")
    assert snap.phase == ProcedurePhase.WAITING_USER
    # Attempting to confirm while isolation < 500 kOhm stays safely blocked in WAITING_USER!
    still_wait = emu.confirm_procedure()
    assert still_wait.phase == ProcedurePhase.WAITING_USER
    assert "500 kOhm" in still_wait.guidance

    # Restore healthy isolation -> confirms, runs LIVE_POLL, and completes cleanly
    emu.update_hv_fault_controls(isolation_kohm=2850.0)
    running = emu.confirm_procedure()
    assert running.phase == ProcedurePhase.POLLING_ECU
    for _ in range(35):
        running = emu.tick_procedure(0.1)  # type: ignore[assignment]
    assert running.phase == ProcedurePhase.COMPLETED

    # 2. Nissan Leaf LBC-to-VCM pairing (P3102 clear) exists & deduplicates against generic pairing template
    leaf_wfs = {w.id: w for w in reg.get("renault_nissan_cmf").workflows()}
    assert "nissan_leaf_lbc_vcm_pairing" in leaf_wfs
    assert "renault_nissan_cmf__hv_battery_pack_pairing_soh_reset" not in leaf_wfs
    assert len(leaf_wfs["nissan_leaf_lbc_vcm_pairing"].procedure_steps) == 6

    # 3. GM Global A Volt / Ampera / Bolt BECM SHVCS isolation triage exists & runs cleanly
    gm_wfs = {w.id: w for w in reg.get("gm_global_a_swcan").workflows()}
    assert "gm_volt_shvcs_isolation_triage" in gm_wfs
    assert any(e.address == "0x7E4" and e.short_code == "BECM" for e in reg.get("gm_global_a_swcan").ecu_topology())

    # 4. Guided On-Road HV Battery Load-Sag & Isolation Drive Test (allow_while_moving, zero clicks while driving)
    road_emu = Obd2VehicleEmulator(reg, initial_plugin_id="mitsubishi_can_uds")
    road_wf_id = "mitsubishi_can_uds__hv_onroad_load_sag_test"
    assert road_wf_id in {w.id for w in road_emu.active_plugin().workflows()}
    snap = road_emu.start_procedure(road_wf_id)
    assert snap.phase == ProcedurePhase.PAUSED_CRITERIA
    assert snap.current_step_id == "cruise_check"
    assert snap.allow_while_moving is True

    # Cruise >= 40 km/h with healthy isolation -> advances automatically into peak_pull
    road_emu.update_fault_controls(speed_kmh=65)
    for _ in range(32):
        snap = road_emu.tick_procedure(0.1, {"speed_kmh": 65.0, "hv_isolation_kohm": 2850.0, "hv_pack_current_a": 45.0})  # type: ignore[assignment]
    assert snap.current_step_id == "peak_pull"
    assert snap.phase == ProcedurePhase.PAUSED_CRITERIA

    # Peak load pull >= 120 A -> PEAK_EVENT completes immediately and transitions to safe_stop
    snap = road_emu.tick_procedure(0.1, {"speed_kmh": 85.0, "hv_isolation_kohm": 2850.0, "hv_pack_current_a": 145.0})  # type: ignore[assignment]
    assert snap.current_step_id == "safe_stop"
    assert snap.phase == ProcedurePhase.WAITING_USER

    # Stop cleanly at 0 km/h -> confirm completes road test!
    road_emu.update_fault_controls(speed_kmh=0)
    snap = road_emu.confirm_procedure({"speed_kmh": 0.0})
    assert snap.phase == ProcedurePhase.COMPLETED


def test_tier3_passthrough_preflight_and_preflash_rom_vault_backup() -> None:
    reg = ManufacturerRegistry.default_registry()
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="mitsubishi_can_uds")

    # Healthy bay -> preflight READY
    pf = emu.passthrough_preflight()
    assert pf.ready is True
    assert pf.protocol == PassThroughProtocol.J2534_CAN_500K
    assert pf.esp32_off_for_flashing is True

    # Pre-flash full ROM backup of Outlander PHEV BMU 0x761 (MH8106F 1024 KB)
    rom = emu.backup_ecu_rom("0x761")
    assert rom.size_bytes == 1048576
    assert "MH8106F" in rom.mcu_hint
    assert "0x5AA55AA5" in rom.checksum_scheme
    assert rom.checksum_verified is True
    rec = emu.get_snapshot(rom.slot)
    assert rec is not None and rec.backup_type == "ECU_FULL_ROM_IMAGE"

    # Low VBAT blocks both preflight and pre-flash ROM backup!
    emu.update_fault_controls(vbat_mv=11700)
    pf_bad = emu.passthrough_preflight()
    assert pf_bad.ready is False
    assert pf_bad.deny_code == "BATTERY_VOLTAGE_OUT_OF_RANGE"
    try:
        emu.backup_ecu_rom("0x761")
        raise AssertionError("Expected low VBAT to block pre-flash ROM backup")
    except ValueError as exc:
        assert "BATTERY_VOLTAGE_OUT_OF_RANGE" in str(exc)


def test_http_api_tier1_tier2_tier3_endpoints_end_to_end() -> None:
    server, state = create_server("127.0.0.1", 0)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"

    def _get_json(path: str) -> dict:
        with urllib.request.urlopen(f"{base}{path}") as r:
            return json.loads(r.read().decode("utf-8"))

    def _post(path: str, payload: dict) -> dict:
        req = urllib.request.Request(
            f"{base}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read().decode("utf-8"))

    try:
        # Select Mitsubishi Outlander PHEV
        sel = _post("/api/v1/vehicle/select", {"plugin_id": "mitsubishi_can_uds", "explicit_platform": True})
        assert sel["state"]["hv_battery"]["supported"] is True

        # Inject hidden weak cell via simulator API & verify /api/v1/hv/report + HTML/JSON downloads
        _post("/api/v1/simulator/hv_faults", {"weak_cell_index": 42, "weak_cell_sag_mv": 95})
        rep = _get_json("/api/v1/hv/report")
        assert rep["supported"] is True and rep["report"]["hidden_weak_cell_alert"] is True
        html_doc = urllib.request.urlopen(f"{base}/api/v1/hv/report.html").read().decode("utf-8")
        assert "OFFLINE HV BATTERY HEALTH REPORT" in html_doc
        json_doc = _get_json("/api/v1/hv/report.json")
        assert json_doc["worst_cell_index"] == 42

        # Run Load-Sag Test & Bench Pack Mode
        lt = _post("/api/v1/hv/load_test", {})
        assert lt["ok"] is True and lt["vault_slot"] == 0
        bm = _post("/api/v1/hv/bench_mode", {"enabled": True, "terminated_120r": True})
        assert bm["ok"] is True and bm["hv_faults"]["bench_mode"] is True

        # Tier 3 Preflight + Pre-Flash Full ROM Backup + Download .sbbak.json
        pf = _get_json("/api/v1/passthrough/preflight")
        assert pf["ready"] is True
        rom = _post("/api/v1/passthrough/backup_rom", {"ecu_address": "0x761"})
        assert rom["ok"] is True and rom["backup"]["size_bytes"] == 1048576
        slot = rom["backup"]["slot"]
        dl = _get_json(f"/api/v1/vault/{slot}.sbbak.json")
        assert dl["backup_type"] == "ECU_FULL_ROM_IMAGE" and dl["ecu_address"] == "0x761"

        # Pure User UI must contain HV Battery view and still ZERO simulator controls
        user_html = urllib.request.urlopen(f"{base}/").read().decode("utf-8")
        assert "view-hv" in user_html and "HV Battery" in user_html
        assert "FAULT INJECTION" not in user_html.upper()
    finally:
        state.stop()
        server.shutdown()
        server.server_close()
