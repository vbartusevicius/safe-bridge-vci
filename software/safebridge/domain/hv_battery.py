"""Tier 1: Offline EV/PHEV HV Battery Cell-Level Health, Load-Sag & Crash-Lock Domain Analyzer (SRP, zero I/O)."""

from __future__ import annotations

import hashlib
import html
import json
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any


class HvHealthVerdict(str, Enum):
    HEALTHY = "HEALTHY"
    MONITOR_IMBALANCE = "MONITOR_IMBALANCE"
    WEAK_CELL_DETECTED = "WEAK_CELL_DETECTED"
    SAFETY_LOCKOUT = "SAFETY_LOCKOUT"


class CrashUnlockPath(str, Enum):
    NONE = "NONE"
    CLEAN_ROOM_UDS = "CLEAN_ROOM_UDS"
    OEM_PASSTHROUGH_REQUIRED = "OEM_PASSTHROUGH_REQUIRED"


@dataclass(frozen=True)
class CellVoltageSample:
    cell_index: int
    module_index: int
    rest_mv: int
    load_mv: int
    internal_resistance_mohm: float
    temp_c: float

    @property
    def sag_mv(self) -> int:
        return max(0, self.rest_mv - self.load_mv)


@dataclass(frozen=True)
class HvCrashLockStatus:
    crash_flag_set: bool
    pyrofuse_intact: bool
    hvil_closed: bool
    isolation_kohm: float
    airbag_dtcs_present: bool
    unlock_path: CrashUnlockPath
    summary: str


@dataclass(frozen=True)
class HvBatterySnapshot:
    vin: str
    platform_id: str
    model_name: str
    chemistry: str
    cell_count: int
    bms_address: str
    bms_sw_version: str
    pack_voltage_v: float
    pack_current_a: float
    soc_pct: float
    soh_pct: float
    nominal_capacity_ah: float
    usable_capacity_ah: float
    min_cell_mv: int
    max_cell_mv: int
    rest_delta_mv: int
    load_min_cell_mv: int
    load_max_cell_mv: int
    load_delta_mv: int
    worst_cell_index: int
    worst_cell_module: int
    worst_cell_sag_mv: int
    min_temp_c: float
    max_temp_c: float
    isolation_kohm: float
    hvil_closed: bool
    ac_charge_count: int
    dc_fast_charge_count: int
    bench_mode: bool
    bench_bus_terminated_120r: bool
    hidden_weak_cell_alert: bool
    cells: tuple[CellVoltageSample, ...]
    crash_status: HvCrashLockStatus
    health_verdict: HvHealthVerdict
    findings: tuple[str, ...]
    timestamp_iso: str
    report_sha256: str


def evaluate_hv_battery_health(
    *,
    vin: str,
    platform_id: str,
    model_name: str,
    chemistry: str,
    bms_address: str,
    bms_sw_version: str,
    pack_current_a: float,
    soc_pct: float,
    soh_pct: float,
    nominal_capacity_ah: float,
    ac_charge_count: int,
    dc_fast_charge_count: int,
    bench_mode: bool,
    bench_bus_terminated_120r: bool,
    cells: tuple[CellVoltageSample, ...],
    crash_status: HvCrashLockStatus,
    timestamp_iso: str,
) -> HvBatterySnapshot:
    """Analyze individual cell rest/load voltages, isolation, and crash-lock state into a signed snapshot."""
    if not cells:
        raise ValueError("HV battery snapshot requires at least one cell voltage sample.")

    rest_vals = [c.rest_mv for c in cells]
    load_vals = [c.load_mv for c in cells]
    temps = [c.temp_c for c in cells]
    min_rest, max_rest = min(rest_vals), max(rest_vals)
    min_load, max_load = min(load_vals), max(load_vals)
    rest_delta = max_rest - min_rest
    load_delta = max_load - min_load
    worst_cell = max(cells, key=lambda c: (c.sag_mv, max_rest - c.rest_mv))
    min_t, max_t = min(temps), max(temps)
    pack_v = round(sum(rest_vals) / 1000.0, 1)
    usable_ah = round(nominal_capacity_ah * (soh_pct / 100.0), 1)
    iso = crash_status.isolation_kohm

    findings: list[str] = []
    hidden_alert = (
        soh_pct >= 90.0
        and (rest_delta >= 50 or load_delta >= 75 or worst_cell.sag_mv >= 60)
    )
    if hidden_alert:
        findings.append(
            f"Hidden weak cell masked by high headline SOH ({soh_pct:.1f}%): "
            f"Cell #{worst_cell.cell_index} (Mod {worst_cell.module_index}) shows "
            f"{rest_delta} mV rest delta / {load_delta} mV under-load delta ({worst_cell.sag_mv} mV sag)."
        )

    if crash_status.crash_flag_set:
        findings.append(f"BMS crash lockout active ({crash_status.unlock_path.value}): {crash_status.summary}")
    if not crash_status.pyrofuse_intact:
        findings.append("HV pyrofuse open / fired — physical replacement required before re-enabling contactors.")
    if not crash_status.hvil_closed:
        findings.append("High-Voltage Interlock Loop (HVIL) open — verify service plug & orange HV connectors.")
    if iso < 100.0:
        findings.append(
            f"CRITICAL HV isolation fault ({iso:.0f} kOhm < 100 kOhm): active high-voltage leakage between "
            "the traction battery and chassis ground (shock hazard). HV contactors are locked open — wear Class-0 "
            "HV gloves and isolate each HV branch (pack, PTC heater, A/C compressor, inverter) with a megohmmeter."
        )
    elif iso < 500.0:
        findings.append(
            f"Degraded HV isolation resistance ({iso:.0f} kOhm; healthy packs read >= 500 kOhm): electrical "
            "insulation between the 300–800 V pack and chassis ground is weakened (typically moisture ingress, "
            "coolant leak in pack/heater, or chafed orange HV cabling). BMS service writes & AC charging are gated until repaired."
        )
    if (max_t - min_t) > 8.0:
        findings.append(f"Thermal spread elevated: {max_t - min_t:.1f} C across pack modules.")
    if bench_mode and not bench_bus_terminated_120r:
        findings.append("Bench Pack Mode active without confirmed 120 Ohm CAN bus termination.")

    if (
        crash_status.crash_flag_set
        or not crash_status.pyrofuse_intact
        or not crash_status.hvil_closed
        or iso < 100.0
    ):
        verdict = HvHealthVerdict.SAFETY_LOCKOUT
    elif rest_delta >= 100 or load_delta >= 120 or worst_cell.sag_mv >= 80:
        verdict = HvHealthVerdict.WEAK_CELL_DETECTED
    elif rest_delta >= 50 or load_delta >= 75 or iso < 500.0 or (max_t - min_t) > 8.0:
        verdict = HvHealthVerdict.MONITOR_IMBALANCE
    else:
        verdict = HvHealthVerdict.HEALTHY
        findings.append(
            f"All {len(cells)} cells balanced within {rest_delta} mV rest / {load_delta} mV load; "
            f"isolation healthy at {iso:.0f} kOhm."
        )

    digest_input = json.dumps(
        {
            "vin": vin,
            "platform_id": platform_id,
            "bms_address": bms_address,
            "soh_pct": round(soh_pct, 2),
            "soc_pct": round(soc_pct, 2),
            "rest_delta_mv": rest_delta,
            "load_delta_mv": load_delta,
            "worst_cell_index": worst_cell.cell_index,
            "isolation_kohm": round(iso, 1),
            "verdict": verdict.value,
            "timestamp_iso": timestamp_iso,
        },
        sort_keys=True,
    ).encode("utf-8")
    report_sha = hashlib.sha256(digest_input).hexdigest()

    return HvBatterySnapshot(
        vin=vin,
        platform_id=platform_id,
        model_name=model_name,
        chemistry=chemistry,
        cell_count=len(cells),
        bms_address=bms_address,
        bms_sw_version=bms_sw_version,
        pack_voltage_v=pack_v,
        pack_current_a=round(pack_current_a, 1),
        soc_pct=round(soc_pct, 1),
        soh_pct=round(soh_pct, 1),
        nominal_capacity_ah=round(nominal_capacity_ah, 1),
        usable_capacity_ah=usable_ah,
        min_cell_mv=min_rest,
        max_cell_mv=max_rest,
        rest_delta_mv=rest_delta,
        load_min_cell_mv=min_load,
        load_max_cell_mv=max_load,
        load_delta_mv=load_delta,
        worst_cell_index=worst_cell.cell_index,
        worst_cell_module=worst_cell.module_index,
        worst_cell_sag_mv=worst_cell.sag_mv,
        min_temp_c=round(min_t, 1),
        max_temp_c=round(max_t, 1),
        isolation_kohm=round(iso, 1),
        hvil_closed=crash_status.hvil_closed,
        ac_charge_count=ac_charge_count,
        dc_fast_charge_count=dc_fast_charge_count,
        bench_mode=bench_mode,
        bench_bus_terminated_120r=bench_bus_terminated_120r,
        hidden_weak_cell_alert=hidden_alert,
        cells=cells,
        crash_status=crash_status,
        health_verdict=verdict,
        findings=tuple(findings),
        timestamp_iso=timestamp_iso,
        report_sha256=report_sha,
    )


def hv_snapshot_to_dict(snap: HvBatterySnapshot) -> dict[str, Any]:
    """Serialize snapshot into a plain JSON-safe dictionary including computed cell sag_mv."""
    raw = asdict(snap)
    raw["health_verdict"] = snap.health_verdict.value
    raw["crash_status"]["unlock_path"] = snap.crash_status.unlock_path.value
    raw["cells"] = [
        {**asdict(c), "sag_mv": c.sag_mv}
        for c in snap.cells
    ]
    return raw


def _render_cell_bars_svg(snap: HvBatterySnapshot) -> str:
    w, h, pad_l, pad_b = 760, 170, 44, 24
    plot_w = w - pad_l - 12
    plot_h = h - pad_b - 14
    lo_mv = max(2500, min(snap.load_min_cell_mv, snap.min_cell_mv) - 60)
    hi_mv = min(4350, snap.max_cell_mv + 40)
    span = max(120, hi_mv - lo_mv)
    bar_w = max(2.0, (plot_w / max(1, len(snap.cells))) - 1.5)
    step = plot_w / max(1, len(snap.cells))

    rects: list[str] = []
    for idx, cell in enumerate(snap.cells):
        x = pad_l + idx * step
        rest_y = 10 + plot_h * (1.0 - (cell.rest_mv - lo_mv) / span)
        load_y = 10 + plot_h * (1.0 - (cell.load_mv - lo_mv) / span)
        is_bad = cell.cell_index == snap.worst_cell_index and (
            snap.load_delta_mv >= 75 or snap.rest_delta_mv >= 50 or cell.sag_mv >= 60
        )
        fill = "#C81E3A" if is_bad else "#1E50D8"
        rects.append(
            f'<rect x="{x:.1f}" y="{rest_y:.1f}" width="{bar_w:.1f}" '
            f'height="{max(2.0, (10 + plot_h) - rest_y):.1f}" fill="{fill}" opacity="0.28"/>'
        )
        rects.append(
            f'<rect x="{x:.1f}" y="{load_y:.1f}" width="{bar_w:.1f}" '
            f'height="{max(2.0, (10 + plot_h) - load_y):.1f}" fill="{fill}"/>'
        )
    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" style="background:#EFECE5;border:1px solid #D2CEC4;border-radius:4px;">'
        f'<text x="4" y="20" font-size="10" font-family="monospace" fill="#4E5157">{hi_mv}mV</text>'
        f'<text x="4" y="{10 + plot_h}" font-size="10" font-family="monospace" fill="#4E5157">{lo_mv}mV</text>'
        + "".join(rects)
        + f'<text x="{pad_l}" y="{h - 6}" font-size="10" font-family="monospace" fill="#4E5157">'
        f'Cell #1 .. #{snap.cell_count} (light = rest mV, solid = under-load mV; worst Cell #{snap.worst_cell_index})</text></svg>'
    )


def render_hv_certificate_html(snap: HvBatterySnapshot) -> str:
    """Render a 100% offline, printable Braun-bench HV Battery Health Certificate (zero external CDNs)."""
    verdict_colors = {
        HvHealthVerdict.HEALTHY: ("#057A55", "HEALTHY"),
        HvHealthVerdict.MONITOR_IMBALANCE: ("#A87600", "MONITOR IMBALANCE"),
        HvHealthVerdict.WEAK_CELL_DETECTED: ("#C81E3A", "WEAK CELL DETECTED"),
        HvHealthVerdict.SAFETY_LOCKOUT: ("#C81E3A", "HV SAFETY LOCKOUT"),
    }
    v_color, v_label = verdict_colors[snap.health_verdict]
    findings_html = "".join(f"<li>{html.escape(f)}</li>" for f in snap.findings)
    svg = _render_cell_bars_svg(snap)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8" />
<title>SafeBridge VCI — HV Battery Health Report ({html.escape(snap.vin)})</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif; background:#E9E6DF; color:#161719; margin:0; padding:24px; }}
  .sheet {{ max-width:860px; margin:0 auto; background:#F7F5F0; border:1px solid #D2CEC4; border-radius:6px; padding:24px; }}
  .top {{ display:flex; justify-content:space-between; align-items:flex-start; border-bottom:1px solid #D2CEC4; padding-bottom:14px; margin-bottom:16px; }}
  .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-variant-numeric: tabular-nums; }}
  .pill {{ display:inline-block; padding:5px 10px; border-radius:4px; color:#fff; font-weight:600; font-size:12px; background:{v_color}; }}
  .grid {{ display:grid; grid-template-columns:repeat(4, 1fr); gap:10px; margin-bottom:16px; }}
  .kpi {{ background:#EFECE5; border:1px solid #D2CEC4; border-radius:4px; padding:10px; }}
  .kpi label {{ display:block; font-size:10px; text-transform:uppercase; color:#4E5157; letter-spacing:0.06em; }}
  .kpi strong {{ font-size:17px; }}
  h2 {{ font-size:13px; text-transform:uppercase; letter-spacing:0.06em; color:#4E5157; margin:16px 0 8px; }}
  ul {{ margin:0; padding-left:18px; line-height:1.55; font-size:13px; }}
  .foot {{ margin-top:18px; padding-top:12px; border-top:1px solid #D2CEC4; font-size:11px; color:#4E5157; }}
  @media print {{ body {{ background:#fff; padding:0; }} .sheet {{ border:none; }} }}
</style></head><body><div class="sheet">
  <div class="top">
    <div>
      <div class="mono" style="font-size:11px;color:#4E5157;">SAFEBRIDGE VCI · OFFLINE HV BATTERY HEALTH REPORT (SAE J1979-3 / ZEVonUDS)</div>
      <h1 style="margin:4px 0;font-size:20px;">{html.escape(snap.model_name)}</h1>
      <div class="mono" style="font-size:12px;">VIN: <strong>{html.escape(snap.vin)}</strong> · BMS {html.escape(snap.bms_address)} ({html.escape(snap.bms_sw_version)}) · {html.escape(snap.chemistry)}</div>
    </div>
    <div style="text-align:right;">
      <span class="pill mono">{v_label}</span>
      <div class="mono" style="font-size:11px;color:#4E5157;margin-top:6px;">{html.escape(snap.timestamp_iso)}</div>
    </div>
  </div>
  <div class="grid mono">
    <div class="kpi"><label>Headline SOH / Usable</label><strong>{snap.soh_pct:.1f}%</strong><div style="font-size:11px;color:#4E5157;">{snap.usable_capacity_ah:.1f} / {snap.nominal_capacity_ah:.1f} Ah</div></div>
    <div class="kpi"><label>Cell Delta (Rest / Load)</label><strong>{snap.rest_delta_mv} / {snap.load_delta_mv} mV</strong><div style="font-size:11px;color:#4E5157;">Worst Cell #{snap.worst_cell_index} ({snap.worst_cell_sag_mv} mV sag)</div></div>
    <div class="kpi"><label>HV Isolation / HVIL</label><strong>{snap.isolation_kohm:.0f} k&Omega;</strong><div style="font-size:11px;color:#4E5157;">HVIL: {"CLOSED" if snap.hvil_closed else "OPEN"} · Pyro: {"OK" if snap.crash_status.pyrofuse_intact else "FIRED"}</div></div>
    <div class="kpi"><label>Pack V / Temp / Cycles</label><strong>{snap.pack_voltage_v:.1f} V</strong><div style="font-size:11px;color:#4E5157;">{snap.min_temp_c:.1f}–{snap.max_temp_c:.1f} &deg;C · AC {snap.ac_charge_count} / DC {snap.dc_fast_charge_count}</div></div>
  </div>
  <h2>Per-Cell Rest vs. Under-Load Voltage Profile ({snap.cell_count}S)</h2>
  {svg}
  <h2>Diagnostic Findings &amp; Safety Triage</h2>
  <ul>{findings_html}</ul>
  <div class="foot mono">
    Report SHA-256: {html.escape(snap.report_sha256)}<br/>
    <strong>Experimental Disclaimer:</strong> Generated offline by SafeBridge VCI experimental software. Snapshot reflects measurements at capture time only and is not a warranty or guarantee; author is not responsible for bricked ECUs, damaged batteries, or vehicle faults.
  </div>
</div></body></html>"""
