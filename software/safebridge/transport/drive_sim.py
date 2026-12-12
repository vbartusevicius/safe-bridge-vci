"""Physically coupled 10 Hz OBD-II / UDS / OEM sensor telemetry generator (SRP)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

from safebridge.oem.plugin import ManufacturerPlugin, infer_ecu_roles


class DriveScenario(str, Enum):
    IDLE_BAY = "IDLE_BAY"
    CITY_SPIN = "CITY_SPIN"
    SPIRITED_PULL = "SPIRITED_PULL"
    DPF_REGEN_HEAT = "DPF_REGEN_HEAT"
    ALTERNATOR_SAG_FAULT = "ALTERNATOR_SAG_FAULT"


@dataclass(frozen=True)
class ChannelMeta:
    key: str
    name: str
    unit: str
    group: str
    min_scale: float
    max_scale: float
    color: str
    default_plotted: bool = False
    warn_low: float | None = None
    warn_high: float | None = None


@dataclass(frozen=True)
class TelemetrySample:
    seq: int
    t_s: float
    scenario: str
    values: dict[str, float]


CORE_CHANNELS: tuple[ChannelMeta, ...] = (
    # Power & Anti-Brick Guard (SAE J1979 01 42 + SafeBridge VCI ADC)
    ChannelMeta("vbat_v", "[01 42] Battery Voltage (VBAT)", "V", "Power & Guard", 10.0, 15.5, "#DC2626", True, 12.4, 15.2),
    ChannelMeta("vbat_ripple_mv", "[VCI] Alternator AC Ripple", "mVpp", "Power & Guard", 0.0, 600.0, "#D97706", False, None, 400.0),
    ChannelMeta("board_temp_c", "[VCI] SafeBridge PCB Temp", "°C", "Power & Guard", 15.0, 85.0, "#475569", False, None, 75.0),
    # Powertrain (SAE J1979 01 0C, 01 0D, 01 04, 01 11, 01 0E)
    ChannelMeta("rpm", "[01 0C] Engine RPM", "rpm", "Powertrain", 0.0, 7000.0, "#2563EB", True, None, 6500.0),
    ChannelMeta("speed_kmh", "[01 0D] Vehicle Speed", "km/h", "Powertrain", 0.0, 180.0, "#059669", True, None, None),
    ChannelMeta("calc_load_pct", "[01 04] Calculated Engine Load", "%", "Powertrain", 0.0, 100.0, "#0284C7", False, None, None),
    ChannelMeta("throttle_pct", "[01 11] Absolute Throttle Pos", "%", "Powertrain", 0.0, 100.0, "#7C3AED", True, None, None),
    ChannelMeta("timing_deg", "[01 0E] Ignition Timing Advance", "°BTDC", "Powertrain", -5.0, 45.0, "#9333EA", False, None, None),
    # Air, Boost & Fuel (SAE J1979 01 0B, 01 10, 01 06, 01 07, 01 22, 01 2C, 01 2F, 01 33, 01 5E)
    ChannelMeta("boost_bar", "[01 0B] Intake MAP / Boost", "bar", "Air & Fuel", 0.2, 2.6, "#0891B2", False, None, 2.3),
    ChannelMeta("maf_gps", "[01 10] Mass Air Flow (MAF)", "g/s", "Air & Fuel", 0.0, 220.0, "#0D9488", False, None, None),
    ChannelMeta("rail_bar", "[01 22] Fuel Rail Pressure", "bar", "Air & Fuel", 20.0, 1800.0, "#0369A1", False, None, 1650.0),
    ChannelMeta("stft_pct", "[01 06] Short-Term Fuel Trim B1", "%", "Air & Fuel", -20.0, 20.0, "#DB2777", False, -12.0, 12.0),
    ChannelMeta("ltft_pct", "[01 07] Long-Term Fuel Trim B1", "%", "Air & Fuel", -20.0, 20.0, "#BE185D", False, -10.0, 10.0),
    ChannelMeta("lambda", "[01 24] Wideband O2 Lambda", "λ", "Air & Fuel", 0.70, 1.30, "#4F46E5", False, 0.78, 1.15),
    ChannelMeta("egr_pct", "[01 2C] Commanded EGR Valve", "%", "Air & Fuel", 0.0, 100.0, "#6D28D9", False, None, None),
    ChannelMeta("fuel_rate_lh", "[01 5E] Engine Fuel Rate", "L/h", "Air & Fuel", 0.0, 35.0, "#15803D", False, None, None),
    ChannelMeta("fuel_level_pct", "[01 2F] Fuel Tank Level", "%", "Air & Fuel", 0.0, 100.0, "#0F766E", False, 10.0, None),
    ChannelMeta("baro_kpa", "[01 33] Barometric Pressure", "kPa", "Air & Fuel", 85.0, 108.0, "#64748B", False, None, None),
    # Thermal (SAE J1979 01 05, 01 0F, 01 3C, 01 46, 01 5C)
    ChannelMeta("coolant_c", "[01 05] Engine Coolant Temp", "°C", "Thermal", 20.0, 120.0, "#EA580C", False, None, 105.0),
    ChannelMeta("oil_temp_c", "[01 5C] Engine Oil Temp", "°C", "Thermal", 20.0, 140.0, "#C2410C", False, None, 125.0),
    ChannelMeta("iat_c", "[01 0F] Intake Air Temp (IAT)", "°C", "Thermal", 10.0, 80.0, "#64748B", False, None, 65.0),
    ChannelMeta("ambient_c", "[01 46] Ambient Air Temp", "°C", "Thermal", -20.0, 50.0, "#0284C7", False, None, None),
    ChannelMeta("egt_c", "[01 3C] Catalyst / DPF EGT", "°C", "Thermal", 150.0, 750.0, "#B45309", False, None, 680.0),
)

_OEM_COLORS = ("#0284C7", "#16A34A", "#C026D3", "#CA8A04", "#E11D48", "#0F766E")


class VehicleDriveSimulator:
    """Deterministic physics-inspired multi-sensor vehicle telemetry synthesizer."""

    def __init__(self, initial_scenario: DriveScenario = DriveScenario.IDLE_BAY) -> None:
        self._scenario = initial_scenario
        self._t_s = 0.0
        self._seq = 0
        self._dpf_soot_g = 24.6

    @property
    def scenario(self) -> DriveScenario:
        return self._scenario

    def set_scenario(self, scenario: DriveScenario) -> None:
        self._scenario = scenario

    def channels_for_plugin(self, plugin: ManufacturerPlugin) -> tuple[ChannelMeta, ...]:
        extra: list[ChannelMeta] = []
        color_idx = 0
        has_hv_bms = any("HV_BMS" in infer_ecu_roles(e) for e in plugin.ecu_topology())
        if has_hv_bms:
            extra.extend([
                ChannelMeta("hv_cell_delta_mv", "[ZEV] HV Cell Voltage Delta", "mV", "EV · HV Battery", 0.0, 200.0, "#E11D48", True, None, 50.0),
                ChannelMeta("hv_isolation_kohm", "[ZEV] HV Isolation Resistance", "kOhm", "EV · HV Battery", 0.0, 3500.0, "#059669", False, 500.0, None),
                ChannelMeta("hv_pack_current_a", "[ZEV] HV Pack Load Current", "A", "EV · HV Battery", -120.0, 260.0, "#0284C7", False, None, 220.0),
            ])
        for ecu in plugin.ecu_topology():
            for pid in ecu.sample_pids:
                key = f"oem_{ecu.short_code.lower()}_{pid.pid.lower()}"
                base = pid.value
                lo = 0.0 if base >= 0 else base * 1.5
                hi = max(10.0, abs(base) * 1.5)
                extra.append(
                    ChannelMeta(
                        key=key,
                        name=f"[{ecu.short_code}] {pid.name}",
                        unit=pid.unit,
                        group=f"OEM · {plugin.metadata.id.upper()}",
                        min_scale=round(lo, 2),
                        max_scale=round(hi, 2),
                        color=_OEM_COLORS[color_idx % len(_OEM_COLORS)],
                        default_plotted=(color_idx == 0),
                    )
                )
                color_idx += 1
        return CORE_CHANNELS + tuple(extra)

    def step(
        self,
        dt_s: float,
        plugin: ManufacturerPlugin,
        *,
        manual_vbat_mv: int | None = None,
        manual_speed_kmh: int | None = None,
        manual_rpm: float | None = None,
        manual_coolant_c: float | None = None,
        ignition_on: bool = True,
        hv_isolation_kohm: float | None = None,
        hv_base_delta_mv: float | None = None,
    ) -> TelemetrySample:
        self._t_s += dt_s
        self._seq += 1
        t = self._t_s
        sc = self._scenario

        if not ignition_on:
            rpm, speed, thr, boost, vbat, rip, egt = 0.0, 0.0, 0.0, 1.0, 12.62, 12.0, 42.0
        elif sc == DriveScenario.IDLE_BAY:
            rpm = 780.0 + 18.0 * math.sin(t * 3.1) + 9.0 * math.sin(t * 7.3)
            speed = 0.0
            thr = 4.2 + 0.3 * math.sin(t * 2.0)
            boost = 0.34 + 0.015 * math.sin(t * 3.1)
            vbat = 12.76 + 0.03 * math.sin(t * 1.4)
            rip = 44.0 + 8.0 * abs(math.sin(t * 5.0))
            egt = 235.0 + 6.0 * math.sin(t * 0.4)
        elif sc == DriveScenario.CITY_SPIN:
            cycle = t % 20.0
            if cycle < 6.5:
                accel = cycle / 6.5
                speed = 58.0 * (accel**1.2)
                thr = 28.0 + 26.0 * math.sin(accel * math.pi)
                gear_saw = ((cycle * 1.45) % 2.2) / 2.2
                rpm = 1400.0 + 2100.0 * gear_saw + 80.0 * math.sin(t * 6.0)
            elif cycle < 12.0:
                speed = 56.0 + 4.0 * math.sin(t * 0.9)
                thr = 16.0 + 3.0 * math.sin(t * 1.3)
                rpm = 1850.0 + 120.0 * math.sin(t * 0.9)
            elif cycle < 16.5:
                frac = 1.0 - (cycle - 12.0) / 4.5
                speed = max(0.0, 56.0 * frac)
                thr = 2.5
                rpm = max(780.0, 780.0 + 1100.0 * frac)
            else:
                speed, thr, rpm = 0.0, 4.0, 780.0 + 15.0 * math.sin(t * 3.0)
            boost = 0.36 + (thr / 100.0) * 1.15
            vbat = 14.18 + 0.08 * math.sin(t * 2.2)
            rip = 62.0 + 18.0 * (rpm / 4000.0)
            egt = 290.0 + thr * 3.2
        elif sc == DriveScenario.SPIRITED_PULL:
            cycle = t % 14.0
            if cycle < 8.5:
                prog = cycle / 8.5
                gear_idx = 0 if cycle < 3.2 else (1 if cycle < 6.0 else 2)
                g_frac = (cycle / 3.2) if gear_idx == 0 else ((cycle - 3.2) / 2.8 if gear_idx == 1 else (cycle - 6.0) / 2.5)
                rpm = 2300.0 + 4100.0 * min(1.0, g_frac)
                speed = 32.0 + 118.0 * prog
                thr = 96.0 if g_frac < 0.94 else 15.0
                boost = 1.0 + 1.38 * (thr / 100.0) * min(1.0, (rpm - 1800.0) / 2200.0)
            else:
                decel = 1.0 - (cycle - 8.5) / 5.5
                speed = 32.0 + 118.0 * max(0.0, decel)
                rpm = 1800.0 + 2600.0 * max(0.0, decel)
                thr = 3.0
                boost = 0.32
            vbat = 14.32 - 0.14 * (thr / 100.0)
            rip = 85.0 + 35.0 * (rpm / 6500.0)
            egt = 380.0 + thr * 3.1
        elif sc == DriveScenario.DPF_REGEN_HEAT:
            speed = 94.0 + 2.5 * math.sin(t * 0.5)
            rpm = 2280.0 + 60.0 * math.sin(t * 0.5)
            thr = 34.0 + 4.0 * math.sin(t * 0.8)
            boost = 1.48 + 0.08 * math.sin(t * 0.8)
            vbat = 14.22 + 0.04 * math.sin(t * 1.1)
            rip = 58.0 + 10.0 * abs(math.sin(t * 4.0))
            egt = min(645.0, 560.0 + 80.0 * (0.5 + 0.5 * math.sin(t * 0.18)))
            self._dpf_soot_g = max(2.0, self._dpf_soot_g - 0.04 * dt_s)
        else:  # ALTERNATOR_SAG_FAULT
            rpm = 1150.0 + 220.0 * math.sin(t * 1.6)
            speed = 22.0 + 12.0 * math.sin(t * 0.6)
            thr = 14.0 + 8.0 * abs(math.sin(t * 0.9))
            boost = 0.58 + 0.2 * math.sin(t * 0.9)
            dip = 0.5 + 0.5 * math.sin(t * 0.7)
            vbat = 13.75 - 2.15 * dip + 0.09 * math.sin(t * 13.0)
            rip = 140.0 + 340.0 * dip
            egt = 280.0 + 20.0 * dip

        if manual_vbat_mv is not None and sc == DriveScenario.IDLE_BAY:
            vbat = manual_vbat_mv / 1000.0
        if manual_speed_kmh is not None and sc == DriveScenario.IDLE_BAY:
            speed = float(manual_speed_kmh)
        if manual_rpm is not None and sc == DriveScenario.IDLE_BAY and ignition_on:
            rpm = float(manual_rpm)
            thr = max(thr, min(92.0, (rpm - 780.0) / 45.0))

        maf = max(2.2, (rpm / 1000.0) * boost * 13.5) if rpm > 0 else 0.0
        stft = -2.5 * (thr / 100.0) + 1.8 * math.sin(t * 1.9)
        lam = 1.00 - 0.16 * max(0.0, (thr - 65.0) / 35.0) + (0.04 if thr < 4.0 and speed > 10.0 else 0.0)
        coolant = 86.0 + 6.0 * (thr / 100.0) + 1.2 * math.sin(t * 0.12)
        if manual_coolant_c is not None and sc == DriveScenario.IDLE_BAY:
            coolant = float(manual_coolant_c)
        iat = 28.0 + 14.0 * max(0.0, boost - 1.0)
        timing = 12.0 + (rpm / 260.0) - 9.0 * max(0.0, boost - 1.2)
        board_t = 34.0 + 3.5 * (0.5 + 0.5 * math.sin(t * 0.1))

        calc_load = min(100.0, 14.0 + thr * 0.85 + max(0.0, boost - 1.0) * 18.0) if rpm > 0 else 0.0
        rail_bar = (280.0 + (rpm / 4500.0) * 1150.0 * (0.3 + 0.7 * thr / 100.0)) if rpm > 0 else 45.0
        ltft = 1.4 + 0.25 * math.sin(t * 0.08)
        egr = max(0.0, 38.0 * (1.0 - thr / 65.0)) if 900.0 < rpm < 3200.0 else 0.0
        fuel_rate = (0.75 + maf * 0.145) if rpm > 0 else 0.0
        oil_t = coolant + 6.5 + 4.0 * (thr / 100.0)

        vals: dict[str, float] = {
            "vbat_v": round(vbat, 3),
            "vbat_ripple_mv": round(rip, 1),
            "board_temp_c": round(board_t, 1),
            "rpm": round(rpm, 0),
            "speed_kmh": round(speed, 1),
            "calc_load_pct": round(calc_load, 1),
            "throttle_pct": round(thr, 1),
            "timing_deg": round(timing, 1),
            "boost_bar": round(boost, 3),
            "maf_gps": round(maf, 1),
            "rail_bar": round(rail_bar, 1),
            "stft_pct": round(stft, 2),
            "ltft_pct": round(ltft, 2),
            "lambda": round(lam, 3),
            "egr_pct": round(egr, 1),
            "fuel_rate_lh": round(fuel_rate, 2),
            "fuel_level_pct": 64.5,
            "baro_kpa": 101.2,
            "coolant_c": round(coolant, 1),
            "oil_temp_c": round(oil_t, 1),
            "iat_c": round(iat, 1),
            "ambient_c": 19.5,
            "egt_c": round(egt, 1),
        }

        for ecu in plugin.ecu_topology():
            for pid in ecu.sample_pids:
                key = f"oem_{ecu.short_code.lower()}_{pid.pid.lower()}"
                if "soot" in pid.name.lower():
                    vals[key] = round(self._dpf_soot_g, 2)
                elif "voltage" in pid.name.lower() and pid.value > 100.0:
                    vals[key] = round(pid.value - 18.0 * (thr / 100.0), 1)
                elif "voltage" in pid.name.lower():
                    vals[key] = round(vbat, 2)
                else:
                    vals[key] = round(pid.value * (1.0 + 0.015 * math.sin(t * 1.2)), 2)

        if any("HV_BMS" in infer_ecu_roles(e) for e in plugin.ecu_topology()):
            load_frac = max(0.0, min(1.0, thr / 100.0))
            pack_a = (12.0 + 185.0 * load_frac) if ignition_on else 0.0
            base_d = 12.0 if hv_base_delta_mv is None else float(hv_base_delta_mv)
            dyn_d = base_d + (load_frac * max(18.0, base_d * 0.85)) + 1.5 * math.sin(t * 1.7)
            iso_k = 2850.0 if hv_isolation_kohm is None else float(hv_isolation_kohm)
            vals["hv_cell_delta_mv"] = round(max(2.0, dyn_d), 1)
            vals["hv_isolation_kohm"] = round(max(0.0, iso_k + 8.0 * math.sin(t * 0.5)), 1)
            vals["hv_pack_current_a"] = round(pack_a, 1)

        return TelemetrySample(seq=self._seq, t_s=round(t, 2), scenario=sc.value, values=vals)
