#!/usr/bin/env python3
"""Generate firmware/generated/OemCatalog.hpp directly from software/safebridge/oem/packs/.

Single source of truth per firmware-guardrails.md: zero hand-copied WMI/bus-mux routing tables in C++17.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "software"))

from safebridge.domain.models import RelayMuxMode  # noqa: E402
from safebridge.oem.plugin import ManufacturerRegistry  # noqa: E402

OUT_PATH = ROOT / "firmware" / "generated" / "OemCatalog.hpp"

_MUX_CPP: dict[RelayMuxMode, str] = {
    RelayMuxMode.DEFAULT_TRIPLE_CAN_FD: "BusMuxMode::DefaultTripleCanFd",
    RelayMuxMode.GM_SW_CAN: "BusMuxMode::GmSwCan",
    RelayMuxMode.DOIP_OPTION_1: "BusMuxMode::DoipOption1",
    RelayMuxMode.DOIP_OPTION_2: "BusMuxMode::DoipOption2",
}


def main() -> int:
    reg = ManufacturerRegistry.default_registry()
    packs = reg.list_all()

    total_ecus = sum(len(p.ecu_topology()) for p in packs)
    total_wfs = sum(len(p.workflows()) for p in packs)
    brands = sorted({p.metadata.brand_id for p in packs if p.metadata.id != "generic_obd2"})

    rules: list[tuple[str, int, int, str, str, str, bool]] = []
    seen: set[tuple[str, str]] = set()
    for p in packs:
        md = p.metadata
        if md.id == "generic_obd2" or md.vin_vds_required:
            continue
        for wmi in md.wmi_prefixes:
            key = (wmi, md.id)
            if key in seen:
                continue
            seen.add(key)
            rules.append(
                (
                    wmi,
                    md.model_years[0],
                    md.model_years[1],
                    _MUX_CPP[md.default_mux_mode],
                    md.brand_id,
                    md.id,
                    md.is_brand_default,
                )
            )
    rules.sort(key=lambda r: (r[0], r[1], r[2], r[5]))

    lines = [
        "// AUTO-GENERATED from software/safebridge/oem/packs/ — DO NOT EDIT BY HAND.",
        "// Regenerate with: python3 firmware/scripts/gen_oem_catalog.py",
        "#pragma once",
        "",
        "#include <cstddef>",
        "#include <cstdint>",
        "",
        '#include "safebridge/RelayPinMux.hpp"',
        "",
        "namespace safebridge::oem {",
        "",
        f"inline constexpr size_t kBrandGroupCount = {len(brands)}U;",
        f"inline constexpr size_t kPlatformPackCount = {len(packs)}U;",
        f"inline constexpr size_t kTotalEcuCount = {total_ecus}U;",
        f"inline constexpr size_t kTotalWorkflowCount = {total_wfs}U;",
        "",
        "struct WmiBusRule {",
        "  char wmi[4];",
        "  uint16_t min_year;",
        "  uint16_t max_year;",
        "  BusMuxMode default_mux;",
        "  const char* brand_id;",
        "  const char* platform_id;",
        "  bool is_brand_default;",
        "};",
        "",
        f"inline constexpr WmiBusRule kWmiBusRules[{len(rules)}] = {{",
    ]
    for wmi, lo, hi, mux_cpp, bid, pid, is_def in rules:
        def_lit = "true" if is_def else "false"
        lines.append(f'  {{"{wmi}", {lo}U, {hi}U, {mux_cpp}, "{bid}", "{pid}", {def_lit}}},')

    lines.extend(
        [
            "};",
            "",
            "inline constexpr uint16_t decodeVinYear(const char* vin) {",
            "  if (vin == nullptr) return 0U;",
            "  for (size_t i = 0U; i < 10U; ++i) {",
            "    if (vin[i] == '\\0') return 0U;",
            "  }",
            "  const char c = vin[9];",
            "  if (c >= '1' && c <= '9') return static_cast<uint16_t>(2000U + static_cast<uint16_t>(c - '0'));",
            "  switch (c) {",
            "    case 'Y': return 2000U;",
            "    case 'A': return 2010U;",
            "    case 'B': return 2011U;",
            "    case 'C': return 2012U;",
            "    case 'D': return 2013U;",
            "    case 'E': return 2014U;",
            "    case 'F': return 2015U;",
            "    case 'G': return 2016U;",
            "    case 'H': return 2017U;",
            "    case 'J': return 2018U;",
            "    case 'K': return 2019U;",
            "    case 'L': return 2020U;",
            "    case 'M': return 2021U;",
            "    case 'N': return 2022U;",
            "    case 'P': return 2023U;",
            "    case 'R': return 2024U;",
            "    case 'S': return 2025U;",
            "    case 'T': return 2026U;",
            "    case 'V': return 2027U;",
            "    case 'W': return 2028U;",
            "    case 'X': return 2029U;",
            "    default: return 0U;",
            "  }",
            "}",
            "",
            "inline constexpr const WmiBusRule* resolveVinBusRule(const char* vin) {",
            "  if (vin == nullptr || vin[0] == '\\0' || vin[1] == '\\0' || vin[2] == '\\0') return nullptr;",
            "  const uint16_t yr = decodeVinYear(vin);",
            "  const WmiBusRule* best = nullptr;",
            "  int best_score = -1;",
            "  for (const auto& r : kWmiBusRules) {",
            "    if (vin[0] != r.wmi[0] || vin[1] != r.wmi[1] || vin[2] != r.wmi[2]) continue;",
            "    if (yr != 0U && (yr < r.min_year || yr > r.max_year)) continue;",
            "    int score = 100;",
            "    if (yr != 0U) {",
            "      const int span = static_cast<int>(r.max_year - r.min_year);",
            "      score += (span < 25) ? (35 - span) : 10;",
            "    }",
            "    if (r.is_brand_default) score += 5;",
            "    if (score > best_score) {",
            "      best_score = score;",
            "      best = &r;",
            "    }",
            "  }",
            "  return best;",
            "}",
            "",
            "inline constexpr BusMuxMode resolveDefaultMuxForVin(const char* vin) {",
            "  const WmiBusRule* r = resolveVinBusRule(vin);",
            "  return (r != nullptr) ? r->default_mux : BusMuxMode::DefaultTripleCanFd;",
            "}",
            "",
            "}  // namespace safebridge::oem",
            "",
        ]
    )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(
        f"Generated {OUT_PATH.relative_to(ROOT)} "
        f"({len(rules)} WMI rules, {len(packs)} packs, {total_ecus} ECUs, {total_wfs} workflows)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
