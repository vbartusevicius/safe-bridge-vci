#!/usr/bin/env python3
"""Thin HTTP composition root serving SafeBridge VCI REST API, 10 Hz Live Telemetry, Recorder/Replayer & Pro Web-UI."""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

SOFTWARE_ROOT = Path(__file__).resolve().parents[2]
if str(SOFTWARE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOFTWARE_ROOT))

from safebridge.domain.hv_battery import hv_snapshot_to_dict, render_hv_certificate_html  # noqa: E402
from safebridge.domain.models import RelayMuxMode  # noqa: E402
from safebridge.oem.community import CommunityMatrix  # noqa: E402
from safebridge.oem.plugin import ManufacturerRegistry  # noqa: E402
from safebridge.transport.drive_sim import DriveScenario, VehicleDriveSimulator  # noqa: E402
from safebridge.transport.emulator import Obd2VehicleEmulator  # noqa: E402
from safebridge.transport.recorder import DriveSessionRecorder  # noqa: E402

WEBUI_DIR = SOFTWARE_ROOT / "webui"
SIMUI_DIR = SOFTWARE_ROOT / "simulator-ui"
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
}


class SafeBridgeAppState:
    """Dependency container & 10 Hz background telemetry ticker (zero module-level mutable globals)."""

    def __init__(
        self,
        registry: ManufacturerRegistry,
        emulator: Obd2VehicleEmulator,
        drive_sim: VehicleDriveSimulator,
        recorder: DriveSessionRecorder,
        community: CommunityMatrix | None = None,
    ) -> None:
        self.registry = registry
        self.emulator = emulator
        self.drive_sim = drive_sim
        self.recorder = recorder
        self.community = community or CommunityMatrix.load_default(registry)
        self._stop_evt = threading.Event()
        self._manual_vbat_override: int | None = None
        self._manual_speed_override: int | None = None
        self._manual_rpm_override: float | None = None
        self._manual_coolant_override: float | None = None
        self._last_live_values: dict[str, float] = {}
        # Pure User UI starts with 0 recorded drives (no fake "Sample Road Spin"!).
        # Seed 3 seconds of live stream buffer so live waveforms draw cleanly immediately.
        for _ in range(30):
            self.tick_once(0.1)
        self._ticker = threading.Thread(target=self._run_loop, daemon=True)
        self._ticker.start()

    def stop(self) -> None:
        self._stop_evt.set()

    def _run_loop(self) -> None:
        while not self._stop_evt.is_set():
            self.tick_once(0.1)
            time.sleep(0.1)

    def tick_once(self, dt_s: float) -> None:
        tel = self.emulator.read_telemetry()
        hv_st = self.emulator.hv_fault_state()
        base_d = 12.0 + float(hv_st["weak_cell_sag_mv"]) * 0.62
        sample = self.drive_sim.step(
            dt_s,
            self.emulator.active_plugin(),
            manual_vbat_mv=self._manual_vbat_override,
            manual_speed_kmh=self._manual_speed_override,
            manual_rpm=self._manual_rpm_override,
            manual_coolant_c=self._manual_coolant_override,
            ignition_on=tel.ignition_on,
            hv_isolation_kohm=float(hv_st["isolation_kohm"]),
            hv_base_delta_mv=base_d,
        )
        # Sync simulated VBAT/Ripple/Speed into emulator silently (avoid flooding bus trace at 10 Hz)
        self.emulator.update_fault_controls(
            vbat_mv=int(round(sample.values["vbat_v"] * 1000.0)),
            ripple_mv_pp=int(round(sample.values["vbat_ripple_mv"])),
            speed_kmh=int(round(sample.values["speed_kmh"])),
            silent=True,
        )
        self._last_live_values = dict(sample.values)
        self.emulator.tick_procedure(dt_s, self._last_live_values)
        self.recorder.push_sample(sample)

    def live_payload(self, since_seq: int = 0) -> dict[str, Any]:
        plugin = self.emulator.active_plugin()
        proc = self.emulator.active_procedure()
        return {
            "scenario": self.drive_sim.scenario.value,
            "channels": [asdict(c) for c in self.drive_sim.channels_for_plugin(plugin)],
            "samples": self.recorder.live_samples(since_seq=since_seq),
            "recording": self.recorder.active_recording_summary(),
            "telemetry": asdict(self.emulator.read_telemetry()),
            "procedure": asdict(proc) if proc is not None else None,
        }

    def state_payload(self) -> dict[str, Any]:
        scan = self.emulator.scan_vehicle()
        tel = self.emulator.read_telemetry()
        plugin = self.emulator.active_plugin()
        proc = self.emulator.active_procedure()
        wfs = []
        for wf in plugin.workflows():
            ev = self.emulator.evaluate_workflow(wf.id, previous_odometer_km=142500, target_odometer_km=142500)
            wfs.append({
                "definition": asdict(wf),
                "evaluation": asdict(ev),
                "community": self.community.summary_dict_for(wf.id),
            })
        compiled_comm = self.community.to_compiled_dict(self.registry)
        dyn_load_a = (
            self._last_live_values.get("hv_pack_current_a")
            if self.drive_sim.scenario != DriveScenario.IDLE_BAY
            else None
        )
        hv_snap = self.emulator.read_hv_battery_snapshot(load_current_a=dyn_load_a)
        hv_payload: dict[str, Any] = (
            {
                "supported": True,
                "report": hv_snapshot_to_dict(hv_snap),
                "faults": self.emulator.hv_fault_state(),
            }
            if hv_snap is not None
            else {"supported": False, "report": None, "faults": self.emulator.hv_fault_state()}
        )
        pf = self.emulator.passthrough_preflight()
        return {
            "transport": self.emulator.transport_name(),
            "manual_pack_override": self.emulator.manual_pack_override(),
            "passthrough": self.emulator.passthrough_status(),
            "passthrough_preflight": {
                **asdict(pf),
                "protocol": pf.protocol.value,
                "recommended_mux": pf.recommended_mux.value,
            },
            "hv_battery": hv_payload,
            "settings": self.emulator.get_settings(),
            "scenario": self.drive_sim.scenario.value,
            "scenarios": [s.value for s in DriveScenario],
            "telemetry": asdict(tel),
            "scan": asdict(scan),
            "channels": [asdict(c) for c in self.drive_sim.channels_for_plugin(plugin)],
            "recording": self.recorder.active_recording_summary(),
            "recordings": self.recorder.list_recordings(),
            "workflows": wfs,
            "community_summary": {
                "repo_url": self.community.repo_url,
                "totals": compiled_comm["totals"],
            },
            "procedure": asdict(proc) if proc is not None else None,
            "snapshots": [asdict(s) for s in self.emulator.list_snapshots()],
            "bus_log": list(self.emulator.bus_log()),
            "manufacturers": self.pack_index_payload(),
        }

    def pack_index_payload(self) -> list[dict[str, Any]]:
        return [
            {
                "metadata": asdict(p.metadata),
                "ecu_count": len(p.ecu_topology()),
                "workflow_count": len(p.workflows()),
                "community": self.community.platform_counts(p.workflows()),
            }
            for p in self.registry.list_all()
        ]

    def pack_detail_payload(self, pack_id: str) -> dict[str, Any] | None:
        try:
            p = self.registry.get(pack_id)
        except KeyError:
            return None
        return {
            "metadata": asdict(p.metadata),
            "ecu_count": len(p.ecu_topology()),
            "workflow_count": len(p.workflows()),
            "community": self.community.platform_counts(p.workflows()),
            "ecus": [asdict(e) for e in p.ecu_topology()],
            "workflows": [asdict(w) for w in p.workflows()],
        }


def make_handler(app_state: SafeBridgeAppState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: object) -> None:  # noqa: ARG002
            return

        def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            raw = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict[str, Any]:
            n = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            if path == "/api/v1/state":
                self._send_json(app_state.state_payload())
                return
            if path == "/api/v1/telemetry":
                tel = app_state.emulator.read_telemetry()
                cfg = app_state.emulator.get_settings()
                min_v_mv = int(round(float(cfg.get("write_guard_min_v", 12.4)) * 1000))
                write_ok = (
                    tel.vbat_mv >= min_v_mv
                    and tel.vbat_sag_mv_per_100ms <= 300
                    and tel.ripple_mv_pp <= 500
                    and tel.speed_kmh == 0
                    and tel.ignition_on
                    and tel.board_temp_c <= 75
                )
                self._send_json({
                    "vbat_mv": tel.vbat_mv,
                    "ripple_mv": tel.ripple_mv_pp,
                    "speed_kmh": tel.speed_kmh,
                    "temp_c": tel.board_temp_c,
                    "write_allowed": write_ok,
                    "relay_mux": tel.relay_mux.value,
                })
                return
            if path == "/api/v1/workflows":
                plugin = app_state.emulator.active_plugin()
                items = []
                for wf in plugin.workflows():
                    ev = app_state.emulator.evaluate_workflow(wf.id)
                    comm = app_state.community.summary_dict_for(wf.id)
                    items.append({
                        "id": wf.id,
                        "title": wf.title,
                        "summary": wf.summary,
                        "category": wf.category,
                        "ecu_address": wf.ecu_address,
                        "allowed": ev.allowed,
                        "deny_code": ev.deny_code,
                        "checks": [asdict(c) for c in ev.checks],
                        "community_status": comm["status"],
                        "community_verified_count": comm["verified_count"],
                        "community_total_reports": comm["total_reports"],
                        "community": comm,
                    })
                self._send_json({"workflows": items})
                return
            if path == "/api/v1/community/summary":
                self._send_json(app_state.community.to_compiled_dict(app_state.registry))
                return
            if path == "/api/v1/vault":
                self._send_json({"snapshots": [asdict(s) for s in app_state.emulator.list_snapshots()]})
                return
            if path == "/api/v1/coverage":
                q = qs.get("q", [""])[0]
                self._send_json(app_state.registry.resolve_coverage(q))
                return
            if path == "/api/v1/packs":
                self._send_json({"packs": app_state.pack_index_payload()})
                return
            if path.startswith("/api/v1/packs/"):
                pack_id = path.removeprefix("/api/v1/packs/").strip("/")
                detail = app_state.pack_detail_payload(pack_id) if pack_id else None
                if detail is None:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                self._send_json(detail)
                return
            if path == "/api/v1/telemetry/live":
                since = int(qs.get("since", ["0"])[0])
                self._send_json(app_state.live_payload(since_seq=since))
                return
            if path == "/api/v1/procedure/status":
                proc = app_state.emulator.active_procedure()
                self._send_json({"procedure": asdict(proc) if proc is not None else None})
                return
            if path == "/api/v1/recordings":
                self._send_json({"recordings": app_state.recorder.list_recordings()})
                return
            if path == "/api/v1/wifi/scan":
                self._send_json({"networks": app_state.emulator.scan_wifi_networks()})
                return
            if path == "/api/v1/hv/report":
                snap = app_state.emulator.read_hv_battery_snapshot()
                self._send_json(
                    {"supported": True, "report": hv_snapshot_to_dict(snap)}
                    if snap is not None
                    else {"supported": False, "report": None}
                )
                return
            if path == "/api/v1/hv/report.json":
                snap = app_state.emulator.read_hv_battery_snapshot()
                if snap is None:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                raw = json.dumps(hv_snapshot_to_dict(snap), indent=2).encode("utf-8")
                fname = f"safebridge_hv_report_{snap.vin}.json"
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/api/v1/hv/report.html":
                snap = app_state.emulator.read_hv_battery_snapshot()
                if snap is None:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                raw = render_hv_certificate_html(snap).encode("utf-8")
                fname = f"safebridge_hv_certificate_{snap.vin}.html"
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Disposition", f'inline; filename="{fname}"')
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/api/v1/passthrough/preflight":
                proto = qs.get("protocol", [None])[0]
                pf = app_state.emulator.passthrough_preflight(proto)
                self._send_json({
                    **asdict(pf),
                    "protocol": pf.protocol.value,
                    "recommended_mux": pf.recommended_mux.value,
                })
                return
            if path.startswith("/api/v1/vault/") and (path.endswith(".sbbak.json") or path.endswith(".json")):
                slot_str = (
                    path.removeprefix("/api/v1/vault/")
                    .removesuffix(".sbbak.json")
                    .removesuffix(".json")
                )
                rec = app_state.emulator.get_snapshot(int(slot_str)) if slot_str.isdigit() else None
                if rec is None:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                raw = json.dumps(asdict(rec), indent=2).encode("utf-8")
                fname = f"safebridge_{rec.vin}_{rec.ecu_address}_slot{rec.slot}.sbbak.json"
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path.startswith("/api/v1/recordings/") and path.endswith(".csv"):
                rec_id = path.removeprefix("/api/v1/recordings/").removesuffix(".csv")
                csv_text = app_state.recorder.export_csv(rec_id)
                if csv_text is None:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                raw = csv_text.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{rec_id}.csv"')
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path.startswith("/api/v1/recordings/"):
                rec_id = path.removeprefix("/api/v1/recordings/")
                rec = app_state.recorder.get_recording(rec_id)
                if rec is None:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                self._send_json(rec)
                return

            if path == "/simulator" or path.startswith("/simulator/"):
                sub = path.removeprefix("/simulator").lstrip("/")
                rel = "index.html" if sub == "" else sub
                base_dir = SIMUI_DIR
            else:
                rel = "index.html" if path in ("/", "") else path.lstrip("/")
                base_dir = WEBUI_DIR
            target = (base_dir / rel).resolve()
            if not str(target).startswith(str(base_dir.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", CONTENT_TYPES.get(target.suffix, "application/octet-stream"))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:  # noqa: N802
            body = self._read_json()
            emu = app_state.emulator
            try:
                if self.path == "/api/v1/vehicle/select":
                    emu.load_vehicle_profile(
                        str(body.get("plugin_id", "vag")),
                        custom_vin=body.get("vin") or None,
                        explicit_platform=bool(body.get("explicit_platform", False)),
                        manual_override=bool(body.get("manual_override", False)),
                    )
                elif self.path == "/api/v1/vehicle/autodetect":
                    emu.autodetect_vehicle()
                elif self.path == "/api/v1/drive/scenario":
                    sc = DriveScenario(str(body["scenario"]))
                    app_state.drive_sim.set_scenario(sc)
                    app_state._manual_vbat_override = None
                    app_state._manual_speed_override = None
                    app_state._manual_rpm_override = None
                    app_state._manual_coolant_override = None
                elif self.path == "/api/v1/recorder/start":
                    plugin = emu.active_plugin()
                    ch = app_state.drive_sim.channels_for_plugin(plugin)
                    rec = app_state.recorder.start_recording(str(body.get("name", "")), emu.scan_vehicle().vin, plugin, ch)
                    self._send_json({"ok": True, "recording": rec, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/recorder/stop":
                    saved = app_state.recorder.stop_recording()
                    self._send_json({"ok": True, "saved": saved, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/recorder/bookmark":
                    bm = app_state.recorder.add_bookmark(str(body.get("label", "Driver Event")), str(body.get("severity", "INFO")))
                    self._send_json({"ok": bm is not None, "bookmark": bm, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/recordings/delete":
                    ok = app_state.recorder.delete_recording(str(body["recording_id"]))
                    self._send_json({"ok": ok, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/telemetry/clear":
                    app_state.recorder.clear_live_buffer()
                    self._send_json({"ok": True, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/emulator/faults":
                    if "vbat_mv" in body and body["vbat_mv"] is not None:
                        app_state.drive_sim.set_scenario(DriveScenario.IDLE_BAY)
                        app_state._manual_vbat_override = int(body["vbat_mv"])
                    if "speed_kmh" in body and body["speed_kmh"] is not None:
                        app_state.drive_sim.set_scenario(DriveScenario.IDLE_BAY)
                        app_state._manual_speed_override = int(body["speed_kmh"])
                    if "rpm" in body:
                        app_state.drive_sim.set_scenario(DriveScenario.IDLE_BAY)
                        app_state._manual_rpm_override = None if body["rpm"] is None else float(body["rpm"])
                    if "coolant_c" in body:
                        app_state.drive_sim.set_scenario(DriveScenario.IDLE_BAY)
                        app_state._manual_coolant_override = None if body["coolant_c"] is None else float(body["coolant_c"])
                    if body.get("reset_overrides"):
                        app_state.drive_sim.set_scenario(DriveScenario.IDLE_BAY)
                        app_state._manual_vbat_override = None
                        app_state._manual_speed_override = None
                        app_state._manual_rpm_override = None
                        app_state._manual_coolant_override = None
                    emu.update_fault_controls(
                        vbat_mv=body.get("vbat_mv"),
                        vbat_sag_mv_per_100ms=body.get("vbat_sag_mv_per_100ms"),
                        ripple_mv_pp=body.get("ripple_mv_pp"),
                        speed_kmh=body.get("speed_kmh"),
                        board_temp_c=body.get("board_temp_c"),
                        ignition_on=body.get("ignition_on"),
                        hood_open=body.get("hood_open"),
                    )
                elif self.path == "/api/v1/emulator/ecu_online":
                    emu.set_ecu_online(str(body["ecu_address"]), bool(body["online"]))
                elif self.path == "/api/v1/emulator/inject_dtc":
                    emu.inject_dtc(
                        str(body["ecu_address"]),
                        str(body["code"]),
                        str(body.get("description", "Injected Bench Test Fault")),
                        bool(body.get("mil_on", True)),
                    )
                elif self.path == "/api/v1/scan":
                    scan = emu.scan_vehicle()
                    flat_dtcs = [
                        {
                            "ecu": ecu.descriptor.short_code,
                            "code": d.code,
                            "ftb": d.failure_type,
                            "status": d.severity.value,
                            "desc": d.description,
                        }
                        for ecu in scan.ecus
                        for d in ecu.dtcs
                    ]
                    self._send_json({"ok": True, "vin": scan.vin, "model": scan.model_name, "dtcs": flat_dtcs})
                    return
                elif self.path == "/api/v1/dtcs/clear":
                    emu.clear_dtcs(body.get("ecu_address"))
                elif self.path == "/api/v1/mux":
                    raw_mode = body["mode"]
                    mux_by_idx = list(RelayMuxMode)
                    mode = mux_by_idx[int(raw_mode)] if isinstance(raw_mode, int) else RelayMuxMode(str(raw_mode))
                    emu.set_relay_mux(mode)
                elif self.path == "/api/v1/simulator/seed_spin":
                    rec_id = app_state.recorder.seed_sample_road_spin(emu.active_plugin(), emu.scan_vehicle().vin)
                    self._send_json({"ok": True, "recording_id": rec_id, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/workflow/execute":
                    res = emu.execute_workflow(
                        str(body["workflow_id"]),
                        previous_odometer_km=int(body.get("previous_odometer_km", 168450)),
                        target_odometer_km=int(body.get("target_odometer_km", 168450)),
                        params=body.get("params") or None,
                    )
                    self._send_json({"result": asdict(res), "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/procedure/start":
                    snap = emu.start_procedure(
                        str(body["workflow_id"]),
                        previous_odometer_km=int(body.get("previous_odometer_km", 168450)),
                        target_odometer_km=int(body.get("target_odometer_km", 168450)),
                        params=body.get("params") or None,
                        live_values=app_state._last_live_values,
                    )
                    self._send_json({"procedure": asdict(snap), "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/procedure/confirm":
                    snap = emu.confirm_procedure(app_state._last_live_values)
                    self._send_json({"procedure": asdict(snap), "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/procedure/abort":
                    snap = emu.abort_procedure(str(body.get("reason", "Aborted by technician")))
                    self._send_json(
                        {"procedure": asdict(snap) if snap is not None else None, "state": app_state.state_payload()}
                    )
                    return
                elif self.path == "/api/v1/procedure/clear":
                    emu.clear_procedure()
                    self._send_json({"ok": True, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/vault/rollback":
                    res = emu.rollback_snapshot(int(body["slot"]))
                    self._send_json({"result": asdict(res), "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/vault/delete":
                    ok = emu.delete_snapshot(int(body["slot"]))
                    self._send_json({"ok": ok, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/vault/inspect_upload":
                    info = emu.inspect_uploaded_backup(body.get("backup", body))
                    self._send_json({"inspection": info})
                    return
                elif self.path == "/api/v1/vault/upload_restore":
                    res = emu.upload_and_restore_backup(
                        body.get("backup", {}),
                        restore_to_ecu=bool(body.get("restore_to_ecu", False)),
                        allow_vin_mismatch=bool(body.get("allow_vin_mismatch", False)),
                    )
                    self._send_json({"result": asdict(res), "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/settings":
                    cfg = emu.update_settings(body)
                    self._send_json({"ok": True, "settings": cfg, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/passthrough/mode":
                    pt = emu.set_passthrough_mode(bool(body.get("enabled", False)), str(body.get("protocol", "J2534_DOIP")))
                    self._send_json({"ok": True, "passthrough": pt, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/passthrough/backup_rom":
                    summary = emu.backup_ecu_rom(str(body["ecu_address"]))
                    self._send_json({"ok": True, "backup": asdict(summary), "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/hv/bench_mode":
                    st = emu.set_hv_bench_mode(
                        bool(body.get("enabled", False)),
                        bool(body.get("terminated_120r", True)),
                    )
                    self._send_json({"ok": True, "hv_faults": st, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/hv/load_test":
                    snap, slot = emu.run_hv_load_sag_test()
                    self._send_json({
                        "ok": True,
                        "vault_slot": slot,
                        "report": hv_snapshot_to_dict(snap),
                        "state": app_state.state_payload(),
                    })
                    return
                elif self.path == "/api/v1/simulator/hv_faults":
                    st = emu.update_hv_fault_controls(
                        weak_cell_index=body.get("weak_cell_index"),
                        clear_weak_cell=bool(body.get("clear_weak_cell", False)),
                        weak_cell_sag_mv=body.get("weak_cell_sag_mv"),
                        isolation_kohm=body.get("isolation_kohm"),
                        crash_lock=body.get("crash_lock"),
                        pyrofuse_intact=body.get("pyrofuse_intact"),
                        hvil_closed=body.get("hvil_closed"),
                        bench_mode=body.get("bench_mode"),
                        bench_terminated_120r=body.get("bench_terminated_120r"),
                    )
                    self._send_json({"ok": True, "hv_faults": st, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/passthrough/challenge":
                    ch = emu.request_ecu_challenge(str(body["ecu_address"]))
                    self._send_json({"ok": True, "challenge": ch, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/passthrough/token":
                    ok, msg = emu.submit_unlock_token(str(body["ecu_address"]), str(body.get("token", "")))
                    self._send_json({"ok": ok, "message": msg, "state": app_state.state_payload()})
                    return
                elif self.path == "/api/v1/simulator/sign_token":
                    tok = emu.expected_demo_token(str(body["ecu_address"]))
                    self._send_json({"ok": True, "token": tok, "state": app_state.state_payload()})
                    return
                elif self.path in ("/api/v1/ota/install", "/api/v1/ota/simulate"):
                    fname = str(body.get("filename", "")).strip()
                    size_b = int(body.get("size_bytes", 0))
                    if self.path == "/api/v1/ota/install":
                        if not fname or size_b <= 0:
                            self._send_json(
                                {"ok": False, "error": "Select a non-empty .sbfw or .bin firmware bundle first."},
                                status=HTTPStatus.BAD_REQUEST,
                            )
                            return
                    else:
                        fname = fname or "safebridge-bundle-v1.1.0.sbfw"
                        size_b = size_b or 524288
                    trace = emu.simulate_stm32_an2606_ota(size_b)
                    steps = [
                        {"pct": 25, "label": f"Verified bundle ({fname}, {size_b} B)"},
                        {"pct": 55, "label": "Updated Wi-Fi/USB Host (ESP32-S3) & unpacked core"},
                        {"pct": 85, "label": f"Flashed Diagnostic Core (STM32H723/733 AN2606 · {len(trace)} steps)"},
                        {"pct": 100, "label": "Readback verified & rebooted (backups intact)"},
                    ]
                    emu._settings["esp32_fw_version"] = "1.1.0-bundle"
                    emu._settings["stm32_fw_version"] = "1.1.0-bundle"
                    self._send_json({
                        "ok": True,
                        "filename": fname,
                        "steps": steps,
                        "trace": trace,
                        "state": app_state.state_payload(),
                    })
                    return
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                self._send_json({"ok": True, "state": app_state.state_payload()})
            except (KeyError, ValueError) as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

    return Handler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    community: CommunityMatrix | None = None,
) -> tuple[ThreadingHTTPServer, SafeBridgeAppState]:
    reg = ManufacturerRegistry.default_registry()
    emu = Obd2VehicleEmulator(reg, initial_plugin_id="volvo")
    sim = VehicleDriveSimulator(DriveScenario.IDLE_BAY)
    rec = DriveSessionRecorder(ring_capacity=600)
    state = SafeBridgeAppState(reg, emu, sim, rec, community=community)
    server = ThreadingHTTPServer((host, port), make_handler(state))
    return server, state


def main() -> int:
    parser = argparse.ArgumentParser(description="SafeBridge VCI Pro Telemetry & Diagnostic Workbench")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server, state = create_server(args.host, args.port)
    print(f"SafeBridge VCI Workbench running at http://{args.host}:{args.port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        state.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
