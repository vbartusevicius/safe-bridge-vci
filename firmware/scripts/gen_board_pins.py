#!/usr/bin/env python3
"""Generate firmware/generated/BoardPins.hpp directly from hardware/product/spec.yaml.

Single source of truth per firmware-guardrails.md: zero hand-copied GPIO pinouts or safety limits.
"""

from __future__ import annotations

from pathlib import Path
import re

import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT / "hardware" / "product" / "spec.yaml"
OUT_PATH = ROOT / "firmware" / "generated" / "BoardPins.hpp"

_PORT_RE = re.compile(r"^P([A-K])(\d+)")


def _sanitize_ident(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


def main() -> int:
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    pins: dict[int, dict] = spec["derived"]["mcu_pins"]
    safety: dict = spec["safety_contracts"]
    product_name = spec["product"]["name"]
    revision = spec["product"]["revision"]

    lines = [
        "// AUTO-GENERATED from hardware/product/spec.yaml — DO NOT EDIT BY HAND.",
        "// Regenerate with: python3 firmware/scripts/gen_board_pins.py",
        "#pragma once",
        "",
        "#include <cstdint>",
        "",
        "namespace safebridge::board {",
        "",
        f'inline constexpr const char* kProductName = "{product_name}";',
        f'inline constexpr const char* kBoardRevision = "{revision}";',
        f'inline constexpr const char* kMcuPart = "{spec["derived"]["mcu_part"]}";',
        "",
        "enum class GpioPort : uint8_t { A = 0, B, C, D, E, F, G, H, I, J, K };",
        "",
        "struct PinDef {",
        "  uint8_t lqfp_pin;",
        "  GpioPort port;",
        "  uint8_t pin_num;",
        "};",
        "",
        "// Safety & electrical contracts synced 1:1 with hardware/product/spec.yaml",
        f"inline constexpr uint32_t kVbatOperatingMinMv = {int(round(float(safety['vbat_operating_min_v']) * 1000))};",
        f"inline constexpr uint32_t kVbatOperatingMaxMv = {int(round(float(safety['vbat_operating_max_v']) * 1000))};",
        f"inline constexpr uint32_t kVbatWriteMinMv = {int(round(float(safety['vbat_write_interlock_min_v']) * 1000))};",
        f"inline constexpr uint32_t kVbatSagMaxMvPer100Ms = {int(round(float(safety['vbat_sag_interlock_v_per_100ms']) * 1000))};",
        f"inline constexpr uint32_t kStationaryMaxSpeedKmh = {int(round(float(safety['stationary_write_max_speed_kmh'])))};",
        f"inline constexpr uint32_t kEvSleepMaxUa = {int(round(float(safety['ev_sleep_max_ma']) * 1000))};",
        "",
        "// Generated STM32H723VGT6 / STM32H735VGT6 LQFP-100 GPIO map",
    ]

    emitted: set[str] = set()
    for lqfp_num in sorted(int(k) for k in pins):
        info = pins[lqfp_num]
        port_str = str(info["port"])
        net_str = str(info["net"])
        m = _PORT_RE.match(port_str)
        if not m:
            continue
        port_letter, bit_num = m.group(1), int(m.group(2))
        ident = f"kPin_{_sanitize_ident(net_str)}"
        if ident in emitted:
            ident = f"{ident}_{lqfp_num}"
        emitted.add(ident)
        lines.append(
            f"inline constexpr PinDef {ident}{{{lqfp_num}U, GpioPort::{port_letter}, {bit_num}U}};  // {port_str}"
        )

    lines.extend(["", "}  // namespace safebridge::board", ""])
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Generated {OUT_PATH.relative_to(ROOT)} ({len(emitted)} GPIO pins) from hardware/product/spec.yaml")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
