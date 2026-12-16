"""End-to-end tests for SafeBridge VCI Platform-Aware Plugin DB, Provenance, Emulator, WriteGuard & HTTP API."""

from __future__ import annotations

import json
import sys
import threading
import urllib.request
from pathlib import Path

SOFTWARE_ROOT = Path(__file__).resolve().parents[1]
if str(SOFTWARE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOFTWARE_ROOT))

from safebridge.domain.models import (  # noqa: E402
    BusType,
    DataLicense,
    EcuDescriptor,
    RelayMuxMode,
    SecurityGate,
    WorkflowDefinition,
    WriteOperationClass,
)
from safebridge.oem.plugin import (  # noqa: E402
    ManufacturerMetadata,
    ManufacturerPlugin,
    ManufacturerRegistry,
    decode_vin_model_year,
)
from safebridge.server.app import create_server  # noqa: E402
from safebridge.transport.emulator import Obd2VehicleEmulator  # noqa: E402


def test_registry_discovers_all_37_platform_packs_aliases_and_vin_routing() -> None:
    reg = ManufacturerRegistry.default_registry()
    packs = reg.list_all()
    ids = {p.metadata.id for p in packs}

    expected_ids = {
        "generic_obd2",
        "volvo_p2", "volvo_p3", "volvo_spa_cma",
        "vag_pq35_pq46", "vag_mqb", "vag_mqb_evo_sfd", "vag_mlb_evo", "vag_meb_ev",
        "porsche_991_981_970_958", "porsche_992_9y0_taycan_doip",
        "bmw_e_series", "bmw_f_series_enet", "bmw_g_u_series_doip",
        "mercedes_w204_w212", "mercedes_w205_w213_doip", "mercedes_eva2_eq",
        "ford_c1_cd4_mscan", "ford_fnv2_canfd",
        "gm_global_a_swcan", "gm_global_b_ultium_doip",
        "hyundai_kia_ice_hev_dct", "hyundai_kia_egmp_800v_ev",
        "toyota_tnga_hybrid_canfd",
        "stellantis_fca_sgw", "stellantis_alfa_giorgio", "stellantis_psa_emp2",
        "jlr_d7_doip", "tesla_model_3_y_s_x", "byd_e_platform_3", "mg_saic_msp_ev",
        "honda_can_uds", "subaru_global_can", "mazda_skyactiv_can", "renault_nissan_cmf",
        "suzuki_can_uds", "mitsubishi_can_uds",
    }
    assert ids == expected_ids
    assert len(reg.template_catalog.all_template_ids()) >= 50

    # Backward-compatible brand alias resolution
    assert reg.get("volvo").metadata.id == "volvo_p3"
    assert reg.get("vag").metadata.id == "vag_mqb_evo_sfd"
    assert reg.get("porsche").metadata.id == "porsche_991_981_970_958"
    assert reg.get("bmw").metadata.id == "bmw_g_u_series_doip"
    assert reg.get("mercedes").metadata.id == "mercedes_w205_w213_doip"
    assert reg.get("ford").metadata.id == "ford_fnv2_canfd"
    assert reg.get("gm").metadata.id == "gm_global_b_ultium_doip"
    assert reg.get("hyundai_kia").metadata.id == "hyundai_kia_egmp_800v_ev"
    assert reg.get("toyota").metadata.id == "toyota_tnga_hybrid_canfd"
    assert reg.get("stellantis").metadata.id == "stellantis_fca_sgw"
    assert reg.get("jlr").metadata.id == "jlr_d7_doip"
    assert reg.get("tesla").metadata.id == "tesla_model_3_y_s_x"
    assert reg.get("byd").metadata.id == "byd_e_platform_3"
    assert reg.get("mg_saic").metadata.id == "mg_saic_msp_ev"

    # ISO 3779 10th-digit VIN model-year decoding
    assert decode_vin_model_year("YV1SZ592451198420") == 2005
    assert decode_vin_model_year("YV1DZ8256F2714920") == 2015
    assert decode_vin_model_year("WVWZZZCDZRW104821") == 2024
    assert decode_vin_model_year("JT2BG22K8Y0123456") == 2000

    # Platform-and-generation VIN routing (WMI + Model Year + VDS)
    vin_cases = {
        "YV1SZ592451198420": "volvo_p2",
        "YV1DZ8256F2714920": "volvo_p3",
        "YV4A22PKXR1048210": "volvo_spa_cma",
        "WVWZZZ1KZCW182940": "vag_pq35_pq46",
        "WVWZZZAUZJW118240": "vag_mqb",
        "WVWZZZCDZRW104821": "vag_mqb_evo_sfd",
        "WAUZZZF42RA041822": "vag_mlb_evo",
        "WVWZZZE1ZRP024810": "vag_meb_ev",
        "WP0AB2A99HS124810": "porsche_991_981_970_958",
        "WP0ZZZ99ZRS218420": "porsche_992_9y0_taycan_doip",
        "WBAPH5G57ANM48210": "bmw_e_series",
        "WBA8E9G51GNT42819": "bmw_f_series_enet",
        "WBA53BJ01RWW44210": "bmw_g_u_series_doip",
        "WDDHF5KB4CA612480": "mercedes_w204_w212",
        "W1KZF8DB2RA108420": "mercedes_w205_w213_doip",
        "W1KCG2DB8RA041290": "mercedes_eva2_eq",
        "1FA6P8CF5H5219402": "ford_c1_cd4_mscan",
        "1FTFW1E84RFA22091": "ford_fnv2_canfd",
        "1G1FB1RX6J0148920": "gm_global_a_swcan",
        "1G1YC2D40R5109842": "gm_global_b_ultium_doip",
        "KM8J3CA46MU314820": "hyundai_kia_ice_hev_dct",
        "KNAC381AFRA198302": "hyundai_kia_egmp_800v_ev",
        "JTMB6RFV2RD148920": "toyota_tnga_hybrid_canfd",
        "1C4HJXDG8RW192840": "stellantis_fca_sgw",
        "ZARFANAN8R7684120": "stellantis_alfa_giorgio",
        "VF3MJAHXWRS041280": "stellantis_psa_emp2",
        "SALEA7RU2R2248190": "jlr_d7_doip",
        "SAJAA01A4RM148210": "jlr_d7_doip",
        "5YJ3E1EB4RF482910": "tesla_model_3_y_s_x",
        "LGXCE4CB4R0148920": "byd_e_platform_3",
        "LSJWH409XRN148210": "mg_saic_msp_ev",
        "2HGFE2F54RH512840": "honda_can_uds",
        "4S4BTANC5R3184210": "subaru_global_can",
        "JM3KFBCM8R0418920": "mazda_skyactiv_can",
        "VF1RJA008R1482910": "renault_nissan_cmf",
        "JNKCV51E8RM148210": "renault_nissan_cmf",
        "TSMLYDA1S00841920": "suzuki_can_uds",
        "JMBXDGG3WRZ014820": "mitsubishi_can_uds",
        "JT2BG22K8Y0123456": "generic_obd2",
    }
    for vin, expected_id in vin_cases.items():
        assert reg.resolve_by_vin(vin).metadata.id == expected_id, f"VIN {vin} routed to wrong platform!"

    # Make & fallback coverage lookup for owners of sister brands (Jaguar, Infiniti, Lexus, MINI, unlisted)
    assert reg.resolve_coverage("Jaguar")["matches"][0]["id"] == "jlr_d7_doip"
    assert reg.resolve_coverage("Infiniti")["matches"][0]["id"] == "renault_nissan_cmf"
    assert reg.resolve_coverage("Lexus")["matches"][0]["id"] == "toyota_tnga_hybrid_canfd"
    assert reg.resolve_coverage("Saab")["coverage_tier"] == "UNIVERSAL_OBD2_FALLBACK"

    # Every pack's own sample_vin must route back to itself
    for p in packs:
        assert reg.resolve_by_vin(p.metadata.sample_vin).metadata.id == p.metadata.id

    # Powertrain accuracy: pure EVs must NOT receive ICE oil/DPF/injector workflows
    for ev_id in ("vag_meb_ev", "hyundai_kia_egmp_800v_ev", "mercedes_eva2_eq", "tesla_model_3_y_s_x"):
        wf_tpls = {w.template_id for w in reg.get(ev_id).workflows()}
        assert "oil_service_reset" not in wf_tpls, f"Pure EV {ev_id} should not have oil_service_reset!"
        assert "dpf_replacement_ash_reset" not in wf_tpls, f"Pure EV {ev_id} should not have DPF workflow!"
        assert "injector_ima_coding" not in wf_tpls, f"Pure EV {ev_id} should not have injector IMA!"

    # SecurityGate inheritance: MQB Evo ABS/EPB inherits OEM_SFD2_SERMI, while MQB 2018 stays UDS_SEED_KEY
    mqb_epb = next(w for w in reg.get("vag_mqb").workflows() if "epb" in w.id)
    mqb_evo_epb = next(w for w in reg.get("vag_mqb_evo_sfd").workflows() if "epb" in w.id)
    assert mqb_epb.security_gate == SecurityGate.UDS_SEED_KEY
    assert mqb_evo_epb.security_gate == SecurityGate.OEM_SFD2_SERMI
    assert mqb_evo_epb.preconditions.require_hood_open is True


def test_all_packs_enforce_strict_provenance_license_and_legal_invariants() -> None:
    reg = ManufacturerRegistry.default_registry()
    for p in reg.list_all():
        pid = p.metadata.id
        assert len(p.metadata.sources) >= 2, f"Pack '{pid}' has fewer than 2 cited sources"
        ecus = p.ecu_topology()
        assert len(ecus) >= 3, f"Pack '{pid}' has too few ECUs"
        ecu_addrs = {e.address for e in ecus}
        assert len(ecu_addrs) == len(ecus), f"Duplicate ECU address in pack '{pid}'"

        for ecu in ecus:
            assert ecu.provenance is not None, f"{pid}:{ecu.short_code} missing provenance"
            assert ecu.provenance.source_url.startswith(("http://", "https://"))
            if "OBDb" in ecu.provenance.source_url:
                assert ecu.provenance.license == DataLicense.CC_BY_SA_4_0, f"{pid}:{ecu.short_code} OBDb must be CC_BY_SA_4_0"
            for sp in ecu.sample_pids:
                assert sp.provenance is not None, f"{pid}:{ecu.short_code}:{sp.pid} missing provenance"
                assert sp.provenance.source_url.startswith(("http://", "https://"))
                if "OBDb" in sp.provenance.source_url:
                    assert sp.provenance.license == DataLicense.CC_BY_SA_4_0, f"{pid}:{ecu.short_code}:{sp.pid} OBDb must be CC_BY_SA_4_0"

        for wf in p.workflows():
            assert wf.ecu_address in ecu_addrs, f"{pid}:{wf.id} targets missing ECU {wf.ecu_address}"
            assert wf.operation_class != WriteOperationClass.EMISSIONS_DISABLE, f"LEG-2 violation in {pid}:{wf.id}"
            assert wf.provenance is not None, f"{pid}:{wf.id} missing provenance"
            assert wf.provenance.source_url.startswith(("http://", "https://"))

    # LEG-4 honest cryptographic gate assertions
    assert reg.get("vag_mqb_evo_sfd").ecu_topology()[3].security_gate == SecurityGate.OEM_SFD2_SERMI
    assert any(e.short_code == "HU_MGU" and e.security_gate == SecurityGate.OEM_SFD2_SERMI for e in reg.get("bmw_g_u_series_doip").ecu_topology())
    assert any(e.short_code == "EZS213" and e.security_gate == SecurityGate.OEM_SFD2_SERMI for e in reg.get("mercedes_w205_w213_doip").ecu_topology())
    assert any(e.short_code == "CEM" and e.security_gate == SecurityGate.OEM_SFD2_SERMI for e in reg.get("volvo_spa_cma").ecu_topology())
    assert any(e.short_code == "SGW" and e.security_gate == SecurityGate.OEM_SFD2_SERMI for e in reg.get("stellantis_fca_sgw").ecu_topology())
    assert any(e.short_code == "CGM_K56" and e.security_gate == SecurityGate.OEM_SFD2_SERMI for e in reg.get("gm_global_b_ultium_doip").ecu_topology())


def test_ocp_custom_manufacturer_plugin_plugs_in_without_core_edits() -> None:
    """Proves Open/Closed Principle: a Tier-2 programmatic plugin overrides cleanly with zero core edits."""

    class MercedesDemoPlugin(ManufacturerPlugin):
        @property
        def metadata(self) -> ManufacturerMetadata:
            return ManufacturerMetadata(
                id="mercedes_custom_override",
                name="Mercedes-Benz (Custom Plugin)",
                region="EU",
                platform_notes="DoIP Option 1 + ZenZefi pass-through",
                sample_vin="W1KZF8DB2RA000001",
                sample_model="2024 E-Class W214",
                wmi_prefixes=("W1K", "WDD"),
                default_mux_mode=RelayMuxMode.DOIP_OPTION_1,
            )

        def ecu_topology(self) -> tuple[EcuDescriptor, ...]:
            return (
                EcuDescriptor(
                    address="0x7E0",
                    response_address="0x7E8",
                    short_code="MED41",
                    name="Engine Control Unit",
                    bus=BusType.DOIP_OPT1,
                    bus_speed="100BASE-TX DoIP",
                    required_mux=RelayMuxMode.DOIP_OPTION_1,
                    security_gate=SecurityGate.OPEN,
                    hw_part="A2549001100",
                    sw_version="SW24.2",
                    cal_id="MB-MED41",
                    ping_ms=1.4,
                    default_coding_hex="AABBCCDD",
                ),
            )

        def workflows(self) -> tuple[WorkflowDefinition, ...]:
            return ()

    reg = ManufacturerRegistry.default_registry()
    reg.register(MercedesDemoPlugin())
    emu = Obd2VehicleEmulator(reg)
    scan = emu.load_vehicle_profile("generic_obd2", custom_vin="W1KZF8DB2RA000001")
    assert scan.manufacturer_id == "mercedes_custom_override"
    assert scan.ecus[0].descriptor.short_code == "MED41"


def test_emulator_write_guard_snapshot_vault_and_atomic_rollback() -> None:
    reg = ManufacturerRegistry.default_registry()
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="vag")

    # 1. VAG BMS requires hood open + VBAT >= 12.4 V -> block when VBAT drops to 11.8 V
    emu.update_fault_controls(vbat_mv=11800)
    blocked = emu.execute_workflow("vag_bms_battery_reg")
    assert not blocked.ok and blocked.deny_code == "BATTERY_VOLTAGE_OUT_OF_RANGE"

    # 2. Restore VBAT to 12.8 V, close hood -> blocked by HOOD_CLOSED
    emu.update_fault_controls(vbat_mv=12800, hood_open=False)
    blocked_hood = emu.execute_workflow("vag_bms_battery_reg")
    assert not blocked_hood.ok and blocked_hood.deny_code == "HOOD_CLOSED"

    # 3. Open hood -> succeeds, commits Snapshot Vault slot #0, mutates 0x710 coding
    emu.update_fault_controls(hood_open=True)
    ok_res = emu.execute_workflow("vag_bms_battery_reg")
    assert ok_res.ok and ok_res.vault_slot == 0
    assert len(emu.list_snapshots()) == 1
    gw_after = next(e for e in emu.scan_vehicle().ecus if e.descriptor.address == "0x710")
    assert gw_after.active_coding_hex == ok_res.new_coding_hex

    # 4. Atomic Rollback restores exact original hex coding!
    rb = emu.rollback_snapshot(0)
    assert rb.ok
    gw_restored = next(e for e in emu.scan_vehicle().ecus if e.descriptor.address == "0x710")
    assert gw_restored.active_coding_hex == ok_res.previous_coding_hex

    # 5. Legal cluster upward mileage sync allowed; downward rollback strictly blocked!
    assert emu.execute_workflow("vag_cluster_mileage_sync", previous_odometer_km=142500, target_odometer_km=42500).deny_code == "ODOMETER_ROLLBACK_BLOCKED"
    assert emu.execute_workflow("vag_cluster_mileage_sync", previous_odometer_km=142500, target_odometer_km=142500).ok

    # 6. SFD2-protected ABS 03 honestly blocked as OEM_SERMI_REQUIRED (zero fake bypass!)
    assert emu.execute_workflow("vag_abs_sfd2_coding").deny_code == "OEM_SERMI_REQUIRED"

    # 7. Explicit platform override loads Mercedes W205/W213 with data-driven OEM portal metadata
    scan_mb = emu.load_vehicle_profile("mercedes_w205_w213_doip", explicit_platform=True)
    assert scan_mb.manufacturer_id == "mercedes_w205_w213_doip"
    assert "XENTRY" in str(emu.passthrough_status()["portal_name"])


def test_http_server_serves_separated_user_and_simulator_uis_plus_recorder_replay() -> None:
    server, state = create_server("127.0.0.1", 0)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        # 1. Pure User UI (/) must have ZERO simulator controls & ZERO pre-seeded fake recordings
        user_html = urllib.request.urlopen(f"{base}/").read().decode("utf-8")
        assert "Live Telemetry" in user_html and "telemetryCanvas" in user_html
        assert "Pause" in user_html and "Record" in user_html
        assert "Play Replay" not in user_html
        assert "FAULT INJECTION" not in user_html.upper()
        assert "SIMULATE BUS DISCONNECT" not in user_html.upper()
        init_state_raw = urllib.request.urlopen(f"{base}/api/v1/state").read()
        assert len(init_state_raw) < 256 * 1024, f"/api/v1/state bloated to {len(init_state_raw)} B (must stay ESP32-C6 SRAM safe!)"
        init_state = json.loads(init_state_raw.decode("utf-8"))
        assert init_state["recordings"] == [], "Pure User UI must NOT pre-seed fake Sample Road Spin!"
        assert init_state["scan"]["manufacturer_id"] == "volvo_p3"
        assert len(init_state["manufacturers"]) == 37
        assert "ecus" not in init_state["manufacturers"][0] and "workflows" not in init_state["manufacturers"][0]
        assert len(init_state["workflows"]) >= 45
        assert len(init_state["channels"]) >= 30

        # 1b. Lazy per-platform OEM pack index & detail endpoints (matches ESP32-C6 Flash static pack contract)
        packs_idx = json.loads(urllib.request.urlopen(f"{base}/api/v1/packs").read().decode("utf-8"))
        assert len(packs_idx["packs"]) == 37
        pack_detail = json.loads(urllib.request.urlopen(f"{base}/api/v1/packs/volvo_spa_cma").read().decode("utf-8"))
        assert pack_detail["metadata"]["id"] == "volvo_spa_cma"
        assert len(pack_detail["ecus"]) == pack_detail["ecu_count"] and len(pack_detail["workflows"]) == pack_detail["workflow_count"]

        # 2. Dedicated Simulator UI (/simulator) serves separate HIL Bench Simulator
        sim_html = urllib.request.urlopen(f"{base}/simulator").read().decode("utf-8")
        assert "HIL BENCH" in sim_html and "Generate 25 s Road-Spin Log" in sim_html

        # 3. Live 10 Hz telemetry + Start/Bookmark/Stop Drive Recording + Replay + CSV Export
        live = json.loads(urllib.request.urlopen(f"{base}/api/v1/telemetry/live?since=0").read().decode("utf-8"))
        assert len(live["channels"]) >= 30 and len(live["samples"]) >= 20

        def _post(path: str, payload: dict) -> dict:
            req = urllib.request.Request(
                f"{base}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            return json.loads(urllib.request.urlopen(req).read().decode("utf-8"))

        _post("/api/v1/drive/scenario", {"scenario": "SPIRITED_PULL"})
        started = _post("/api/v1/recorder/start", {"name": "Pytest WOT Pull"})
        assert started["ok"]
        for _ in range(8):
            state.tick_once(0.1)
        bm = _post("/api/v1/recorder/bookmark", {"label": "Peak Boost"})
        assert bm["ok"]
        stopped = _post("/api/v1/recorder/stop", {})
        rec_id = stopped["saved"]["id"]
        assert stopped["saved"]["sample_count"] >= 8

        rec = json.loads(urllib.request.urlopen(f"{base}/api/v1/recordings/{rec_id}").read().decode("utf-8"))
        assert rec["name"] == "Pytest WOT Pull" and len(rec["bookmarks"]) == 1
        csv_body = urllib.request.urlopen(f"{base}/api/v1/recordings/{rec_id}.csv").read().decode("utf-8")
        assert csv_body.startswith("t_s,scenario,vbat_v,")

        # 4. Park vehicle back in bay (0 km/h) -> execute Volvo workflow -> download .sbbak.json -> inspect & upload-restore -> delete!
        _post("/api/v1/drive/scenario", {"scenario": "IDLE_BAY"})
        state.tick_once(0.1)
        ex = _post("/api/v1/workflow/execute", {"workflow_id": "volvo_injector_ima", "params": {"cylinder": "1", "ima_code": "7K2AF9C"}})
        assert ex["result"]["ok"] and ex["result"]["vault_slot"] == 0
        bk_json = json.loads(urllib.request.urlopen(f"{base}/api/v1/vault/0.sbbak.json").read().decode("utf-8"))
        assert bk_json["slot"] == 0 and bk_json["ecu_address"] == "0x7E0" and len(bk_json["sha256"]) == 64

        tampered = dict(bk_json, payload_hex="DEADBEEF")
        bad_ins = _post("/api/v1/vault/inspect_upload", {"backup": tampered})
        assert bad_ins["inspection"]["valid"] is False
        ok_ins = _post("/api/v1/vault/inspect_upload", {"backup": bk_json})
        assert ok_ins["inspection"]["valid"] and ok_ins["inspection"]["vin_match"]
        rest = _post("/api/v1/vault/upload_restore", {"backup": bk_json, "restore_to_ecu": True})
        assert rest["result"]["ok"] and rest["result"]["new_coding_hex"] == bk_json["payload_hex"]

        dl = _post("/api/v1/vault/delete", {"slot": 0})
        assert dl["ok"]

        # 4b. Test OEM Pass-Through mode & Signed Challenge/Token Unlock flow on Volvo SRS (0x737)
        pt_on = _post("/api/v1/passthrough/mode", {"enabled": True, "protocol": "J2534_DOIP"})
        assert pt_on["passthrough"]["enabled"] is True
        ch = _post("/api/v1/passthrough/challenge", {"ecu_address": "0x737"})
        assert len(ch["challenge"]) == 32
        bad_tok = _post("/api/v1/passthrough/token", {"ecu_address": "0x737", "token": "FAKE-TOKEN"})
        assert bad_tok["ok"] is False
        signed = _post("/api/v1/simulator/sign_token", {"ecu_address": "0x737"})
        good_tok = _post("/api/v1/passthrough/token", {"ecu_address": "0x737", "token": signed["token"]})
        assert good_tok["ok"] is True and "0x737" in good_tok["state"]["passthrough"]["unlocked_ecus"]
        srs_run = _post("/api/v1/workflow/execute", {"workflow_id": "volvo_srs_vida_passthrough"})
        assert srs_run["result"]["ok"] is True

        # 4c. Test Settings persistence + Wi-Fi scan + Recording delete
        cfg = _post("/api/v1/settings", {"wifi_mode": "STA", "wifi_client_ssid": "Workshop-Bay-5G", "wifi_client_password": "secret123", "ble_enabled": False, "bus_auto_detect": True})
        assert cfg["ok"] and cfg["settings"]["wifi_mode"] == "STA" and cfg["settings"]["wifi_client_ssid"] == "Workshop-Bay-5G"
        scan_wifi = json.loads(urllib.request.urlopen(f"{base}/api/v1/wifi/scan").read().decode("utf-8"))
        assert len(scan_wifi["networks"]) >= 3
        del_rec = _post("/api/v1/recordings/delete", {"recording_id": rec_id})
        assert del_rec["ok"] and del_rec["state"]["recordings"] == []

        # 5. Switch to Kia EV6 E-GMP via VIN POST, then explicitly switch to VW MEB EV platform
        resp = _post("/api/v1/vehicle/select", {"vin": "KNAC381AFRA198302"})
        assert resp["state"]["scan"]["manufacturer_id"] == "hyundai_kia_egmp_800v_ev"
        assert any(e["descriptor"]["short_code"] == "ICCU" for e in resp["state"]["scan"]["ecus"])

        resp_meb = _post("/api/v1/vehicle/select", {"plugin_id": "vag_meb_ev", "explicit_platform": True})
        assert resp_meb["state"]["scan"]["manufacturer_id"] == "vag_meb_ev"
        assert any(e["descriptor"]["address"] == "0x17FC007B" for e in resp_meb["state"]["scan"]["ecus"])

        # 6. Verify /api/v1/coverage Make & VIN lookup for Jaguar, Infiniti, and Universal OBD-II fallback
        cov_jag = json.loads(urllib.request.urlopen(f"{base}/api/v1/coverage?q=Jaguar").read().decode("utf-8"))
        assert cov_jag["coverage_tier"] == "PLATFORM_PACK" and cov_jag["matches"][0]["id"] == "jlr_d7_doip"
        cov_inf = json.loads(urllib.request.urlopen(f"{base}/api/v1/coverage?q=Infiniti").read().decode("utf-8"))
        assert cov_inf["coverage_tier"] == "PLATFORM_PACK" and cov_inf["matches"][0]["id"] == "renault_nissan_cmf"
        cov_fb = json.loads(urllib.request.urlopen(f"{base}/api/v1/coverage?q=Saab").read().decode("utf-8"))
        assert cov_fb["coverage_tier"] == "UNIVERSAL_OBD2_FALLBACK" and cov_fb["matches"][0]["id"] == "generic_obd2"
    finally:
        state.stop()
        server.shutdown()
        server.server_close()


def test_emissions_disable_operation_class_always_blocked() -> None:
    from safebridge.domain.write_guard import WriteGuard

    reg = ManufacturerRegistry.default_registry()
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="vag")
    bad_wf = WorkflowDefinition(
        id="illegal_dpf_delete",
        title="DPF Delete",
        category="Illegal",
        ecu_address="0x7E0",
        uds_service=0x31,
        operation_class=WriteOperationClass.EMISSIONS_DISABLE,
        security_gate=SecurityGate.OPEN,
        coding_block_id="0x9999",
        new_coding_hex="0000",
        summary="Blocked",
    )
    ev = WriteGuard().evaluate_workflow(bad_wf, emu.read_telemetry())
    assert not ev.allowed and ev.deny_code == "EMISSIONS_DEFEAT_BLOCKED"


def test_embedded_console_api_endpoints_and_strict_ota_install_validation() -> None:
    """Verify embedded console endpoints (/telemetry, /workflows, /vault, /scan) and strict /ota/install."""
    server, state = create_server("127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    def _get(path: str) -> dict:
        with urllib.request.urlopen(f"{base}{path}") as r:
            return json.loads(r.read().decode("utf-8"))

    def _post(path: str, payload: dict) -> tuple[int, dict]:
        req = urllib.request.Request(
            f"{base}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    try:
        tel = _get("/api/v1/telemetry")
        assert tel["vbat_mv"] >= 12400 and isinstance(tel["write_allowed"], bool)

        wfs = _get("/api/v1/workflows")["workflows"]
        assert len(wfs) >= 10 and all("checks" in w and "allowed" in w for w in wfs)

        st_scan, scan = _post("/api/v1/scan", {})
        assert st_scan == 200 and scan["ok"] and isinstance(scan["dtcs"], list)

        vault = _get("/api/v1/vault")
        assert isinstance(vault["snapshots"], list)

        # /api/v1/ota/install must reject empty/missing firmware bundle (no fabricated mock filename!)
        st_bad, bad = _post("/api/v1/ota/install", {"filename": "", "size_bytes": 0})
        assert st_bad == 400 and not bad["ok"]

        st_ok, ok = _post("/api/v1/ota/install", {"filename": "safebridge-v1.1.0.sbfw", "size_bytes": 262144})
        assert st_ok == 200 and ok["ok"] and len(ok["steps"]) == 4 and ok["steps"][-1]["pct"] == 100

        # Auto-detect first vs manual pack override (must preserve connected VIN & restore on /vehicle/autodetect)
        st0 = _get("/api/v1/state")
        orig_vin = st0["scan"]["vin"]
        orig_pack = st0["scan"]["manufacturer_id"]
        assert st0["manual_pack_override"] is False
        alt_pack = next(m["metadata"]["id"] for m in st0["manufacturers"] if m["metadata"]["id"] != orig_pack)

        st_ov, ov = _post(
            "/api/v1/vehicle/select",
            {"plugin_id": alt_pack, "explicit_platform": True, "manual_override": True},
        )
        assert st_ov == 200 and ov["state"]["manual_pack_override"] is True
        assert ov["state"]["scan"]["manufacturer_id"] == alt_pack
        assert ov["state"]["scan"]["vin"] == orig_vin

        st_auto, auto = _post("/api/v1/vehicle/autodetect", {})
        assert st_auto == 200 and auto["state"]["manual_pack_override"] is False
        assert auto["state"]["scan"]["manufacturer_id"] == orig_pack
        assert auto["state"]["scan"]["vin"] == orig_vin
    finally:
        state.stop()
        server.shutdown()
        server.server_close()


def test_frontends_contain_zero_hardcoded_mocks() -> None:
    """Guard against hardcoded workflow arrays, DEMO fallback banners, or client-side fake OTA loops."""
    repo_root = Path(__file__).resolve().parents[2]
    emb_js = (repo_root / "webui" / "src" / "app.js").read_text(encoding="utf-8")
    assert "const WORKFLOWS" not in emb_js, "webui/src/app.js must fetch workflows from /api/v1/workflows"
    assert "OFFLINE / DEMO" not in emb_js, "webui/src/app.js must not show fake DEMO label"
    assert "/api/v1/workflows" in emb_js and "/api/v1/vault" in emb_js

    comp_js = (repo_root / "software" / "webui" / "app.js").read_text(encoding="utf-8")
    assert "/api/v1/ota/simulate" not in comp_js, "Companion UI must call /api/v1/ota/install, not simulate"
    assert "/api/v1/ota/install" in comp_js
    assert "/api/v1/coverage" in comp_js
