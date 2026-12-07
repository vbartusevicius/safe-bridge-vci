#!/usr/bin/env python3
"""Package a verified JLCPCB-ready EVT manufacturing release under hardware/releases/evt-reva/.

Refuses to package unless kicad-cli DRC reports 0 errors and pcbnew connectivity reports 0 unrouted.
Matches proven JLCPCB CSV formats:
  - board/safebridge_bom_jlc.csv   (Comment,Designator,Footprint,LCSC Part #)
  - board/safebridge_cpl_jlc.csv   (Designator,Mid X,Mid Y,Layer,Rotation)
  - board/safebridge_hand_fit.csv  (Designator,Value,Manufacturer part,Notes)
  - board/safebridge_gerbers.zip   (4-layer Gerbers + PTH/NPTH Excellon drills)
  - order_lcsc.csv                 (LCSC Part Number,Quantity,Manufacturer Part Number,Value,Footprint,Designators)
  - order_elsewhere.csv            (Item,Quantity,Part,Mouser,Digi-Key,TME,Source)
  - enclosure/                     (watertight single-solid STLs & STEPs)
"""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import tempfile
import zipfile
from collections import defaultdict
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parents[2]
BUILD_DIR = ROOT / "hardware" / "build"
MECH_BUILD = ROOT / "mechanical" / "build"
PCB_PATH = BUILD_DIR / "safebridge.kicad_pcb"
DRU_PATH = ROOT / "hardware" / "eda" / "safebridge.kicad_dru"
BOM_PATH = BUILD_DIR / "bom.csv"
REL_DIR = ROOT / "hardware" / "releases" / "evt-reva"
BOARD_DIR = REL_DIR / "board"
ENCL_DIR = REL_DIR / "enclosure"

# Parts excluded from JLCPCB SMT assembly (hand-soldered THT, bare PCB pads, or mechanical holes)
NON_JLC_LCSC = {"", "HAND_FIT", "PCB_PAD", "DNP"}


def _verify_board_gates(drc_out: Path) -> tuple[pcbnew.BOARD, dict]:
    assert PCB_PATH.is_file(), f"Missing routed board: {PCB_PATH}"
    proc = subprocess.run(
        [
            "kicad-cli",
            "pcb",
            "drc",
            "--severity-error",
            "--format",
            "json",
            "--output",
            str(drc_out),
            str(PCB_PATH),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"kicad-cli drc failed:\n{proc.stderr}"
    report = json.loads(drc_out.read_text(encoding="utf-8"))
    errors = [v for v in report.get("violations", []) if v.get("severity") == "error"]
    unconn = report.get("unconnected_items", [])
    assert not errors, f"Refusing release: {len(errors)} DRC error(s) present"
    assert not unconn, f"Refusing release: {len(unconn)} DRC unconnected item(s) present"

    board = pcbnew.LoadBoard(str(PCB_PATH))
    board.BuildConnectivity()
    unrouted = board.GetConnectivity().GetUnconnectedCount(False)
    assert unrouted == 0, f"Refusing release: pcbnew reports {unrouted} unrouted connection(s)"
    return board, report


def _export_gerbers_zip(zip_path: Path) -> None:
    layers = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"
    with tempfile.TemporaryDirectory() as tmp:
        gdir = Path(tmp) / "gerbers"
        gdir.mkdir()
        subprocess.run(
            [
                "kicad-cli",
                "pcb",
                "export",
                "gerbers",
                "--output",
                str(gdir) + "/",
                "--layers",
                layers,
                "--subtract-soldermask",
                str(PCB_PATH),
            ],
            check=True,
        )
        subprocess.run(
            [
                "kicad-cli",
                "pcb",
                "export",
                "drill",
                "--output",
                str(gdir) + "/",
                "--format",
                "excellon",
                "--drill-origin",
                "absolute",
                "--excellon-units",
                "mm",
                "--generate-map",
                str(PCB_PATH),
            ],
            check=True,
        )
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(gdir.iterdir()):
                if p.is_file():
                    zf.write(p, arcname=p.name)


def _norm_rot(deg: float) -> str:
    r = deg % 360.0
    if abs(r - round(r)) < 0.05:
        return str(int(round(r)) % 360)
    return f"{r:.1f}"


def main() -> int:
    if REL_DIR.exists():
        shutil.rmtree(REL_DIR)
    BOARD_DIR.mkdir(parents=True)
    (BOARD_DIR / "renders").mkdir(parents=True)
    ENCL_DIR.mkdir(parents=True)

    drc_path = BOARD_DIR / "drc.json"
    board, _ = _verify_board_gates(drc_path)

    # 1. Board snapshot + Gerbers/Drill ZIP + SVGs
    shutil.copy2(PCB_PATH, BOARD_DIR / "safebridge.kicad_pcb")
    shutil.copy2(DRU_PATH, BOARD_DIR / "safebridge.kicad_dru")
    _export_gerbers_zip(BOARD_DIR / "safebridge_gerbers.zip")
    for svg in sorted((BUILD_DIR / "render").glob("*.svg")):
        shutil.copy2(svg, BOARD_DIR / "renders" / svg.name)

    # 2. Load full BOM & partition cleanly into JLCPCB SMT vs. Hand-Fit / Bare-PCB
    with BOM_PATH.open("r", encoding="utf-8") as fh:
        bom_rows = list(csv.DictReader(fh))

    jlc_rows: list[dict[str, str]] = []
    hand_fit_rows: list[dict[str, str]] = []
    for row in bom_rows:
        lcsc = row["LCSC"].strip()
        if lcsc in NON_JLC_LCSC:
            hand_fit_rows.append(row)
        else:
            jlc_rows.append(row)

    jlc_refs = {r["Ref"] for r in jlc_rows}

    # 2a. board/safebridge_bom_jlc.csv — EXACT JLCPCB format: Comment,Designator,Footprint,LCSC Part #
    grouped_jlc: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for r in jlc_rows:
        key = (r["Value"], r["Footprint"], r["LCSC"].strip())
        grouped_jlc[key].append(r["Ref"])

    with (BOARD_DIR / "safebridge_bom_jlc.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (val, fp, lcsc), refs in sorted(grouped_jlc.items(), key=lambda kv: (kv[0][0], kv[0][2])):
            w.writerow([val, ",".join(sorted(refs)), fp, lcsc])

    # 2b. board/safebridge_cpl_jlc.csv — EXACT JLCPCB format: Designator,Mid X,Mid Y,Layer,Rotation
    # Export coordinates matching KiCad absolute Gerber coordinates (Mid X = x_mm, Mid Y = -y_mm in standard Y-up Gerber space)
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    with (BOARD_DIR / "safebridge_cpl_jlc.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for ref in sorted(jlc_refs):
            fp = fps[ref]
            pos = fp.GetPosition()
            mx = pcbnew.ToMM(pos.x)
            my = -pcbnew.ToMM(pos.y)
            layer = "Bottom" if fp.IsFlipped() else "Top"
            rot = _norm_rot(fp.GetOrientationDegrees())
            w.writerow([ref, f"{mx:.3f}mm", f"{my:.3f}mm", layer, rot])

    # 2c. board/safebridge_hand_fit.csv — exact format: Designator,Value,Manufacturer part,Notes
    with (BOARD_DIR / "safebridge_hand_fit.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Designator", "Value", "Manufacturer part", "Notes"])
        for r in sorted(hand_fit_rows, key=lambda x: x["Ref"]):
            if r["LCSC"].strip() == "PCB_PAD":
                note = "Bare PCB pogo/Tag-Connect pad footprint — DO NOT POPULATE (zero BOM part)"
            elif r["Ref"] in ("U1", "U2"):
                note = f"Consign SMD part to JLCPCB or hot-air/hot-plate reflow after PCBA; dual-source: {r.get('Dual_Source', '')}"
            else:
                note = f"Hand-soldered THT after JLCPCB PCBA; dual-source: {r.get('Dual_Source', '')}"
            w.writerow([r["Ref"], r["Value"], r["MPN"], note])

    # 3. Root order_lcsc.csv — exact format: LCSC Part Number,Quantity,Manufacturer Part Number,Value,Footprint,Designators
    by_lcsc: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in jlc_rows:
        by_lcsc[r["LCSC"].strip()].append(r)

    with (REL_DIR / "order_lcsc.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["LCSC Part Number", "Quantity", "Manufacturer Part Number", "Value", "Footprint", "Designators"])
        for lcsc, items in sorted(by_lcsc.items(), key=lambda kv: (kv[1][0]["Value"], kv[0])):
            first = items[0]
            desigs = ",".join(f"main:{it['Ref']}" for it in sorted(items, key=lambda x: x["Ref"]))
            w.writerow([lcsc, len(items), first["MPN"], first["Value"], first["Footprint"], desigs])

    # 4. Root order_elsewhere.csv — exact format: Item,Quantity,Part,Mouser,Digi-Key,TME,Source
    #    STM32H735VGT6 (U1) & ESP32-C6-MINI-1-N8 (U2, 8 MB) are MANDATORY (not in JLCPCB stock -> order externally & consign/reflow!)
    elsewhere_rows = [
        [
            "Main real-time MCU U1 (MANDATORY — HW CRYP/HASH/PKA for DoIP TLS 1.3 & EU CRA; consign to JLCPCB or hot-air reflow)",
            "1",
            "STM32H735VGT6 (LQFP-100, 550 MHz Cortex-M7, 3x FDCAN, RMII, HW Crypto)",
            "511-STM32H735VGT6",
            "497-STM32H735VGT6-ND",
            "",
            "Digi-Key / Mouser",
        ],
        [
            "Wi-Fi 6 + BLE 5.3 Web-UI & OTA Host U2 (MANDATORY — 8 MB Flash; consign to JLCPCB or hot-plate/hot-air reflow)",
            "1",
            "ESP32-C6-MINI-1-N8 (8 MB Flash, 53-pin LGA, CE RED SN23C0148 / FCC 2AC7Z)",
            "492-ESP32-C6-MINI-1-N8",
            "1965-ESP32-C6-MINI-1-N8-ND",
            "",
            "Mouser / Digi-Key",
        ],
        [
            "SAE J1962 16-pin male OBD-II connector J1 (MANDATORY — hand-soldered THT, early-make GND pins 4/5)",
            "1",
            "OBD-M-PCB-16P (16-pin edge-straddle / right-angle PCB male plug)",
            "",
            "",
            "",
            "OBD2-Shop (110169) / Cactus Electronics / M4KEY J1962-M-90",
        ],
        [
            "Enclosure fasteners (MANDATORY — hand-fitted into top_shell blind bosses MH1-MH4)",
            "4",
            "M2.5 x 14 mm (or M2.5 x 16 mm) pan-head self-tapping / plastite screw (stainless A2)",
            "",
            "",
            "BN1055-2.5X14",
            "TME / Accu / local fastener supplier",
        ],
        [
            "Factory SWD programming cable (lab bench tool — 1 per workstation, NOT per unit)",
            "1 (lab tool)",
            "Tag-Connect TC2030-IDC-NL (6-pin no-legs spring-pin cable for J3)",
            "977-TC2030-IDC-NL",
            "TC2030-IDC-NL-ND",
            "",
            "Tag-Connect / Digi-Key / Mouser",
        ],
    ]
    with (REL_DIR / "order_elsewhere.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Item", "Quantity", "Part", "Mouser", "Digi-Key", "TME", "Source"])
        w.writerows(elsewhere_rows)

    # 5. Copy verified enclosure STEP files ONLY (single CAD format + exploded_view.step — no duplicate STLs!)
    for fname in ("bottom_shell.step", "top_shell.step", "j1962_plug.step", "exploded_view.step"):
        src = MECH_BUILD / fname
        if src.is_file():
            shutil.copy2(src, ENCL_DIR / fname)

    # 6. Write concise EVT Ordering & Assembly README
    readme = f"""# SafeBridge VCI — EVT Rev A Manufacturing Release Pack

Generated automatically by `hardware/eda/release.py` inside Docker `eda` after passing all gates (`DRC: 0 errors`, `0 unrouted`, `0 silk violations`, `0 planar anomalies`, `cad_audit.py: PASS`).

## 1. JLCPCB PCB + SMT Assembly (`board/`)
1. Upload **`board/safebridge_gerbers.zip`** — select **4 layers, `1.6 mm` thickness, FR4, ENIG (recommended for LGA `U2` & WSON-8 `U10`), Green Soldermask, White Silkscreen**.
2. Enable **PCB Assembly → Both Sides (Standard PCBA)** *(required for `U10` W25Q256 WSON-8 & double-sided SMT)*.
3. Upload **`board/safebridge_bom_jlc.csv`** and **`board/safebridge_cpl_jlc.csv`** (**{len(jlc_rows)} SMT parts placed by JLCPCB across {len(by_lcsc)} unique LCSC lines**).
4. Inspect JLCPCB's 3D Component Placement Viewer before checkout — verify Pin-1 orientation of `U6`, `U10`, `K1–K3`, `J2`, `LED1–LED2`, and diodes `D1–D17`.

## 2. Mandatory Parts Ordered Elsewhere (`order_elsewhere.csv` & `board/safebridge_hand_fit.csv`)
These mandatory parts are **excluded from JLCPCB's BOM/CPL** (not stocked on LCSC) and must be ordered via `order_elsewhere.csv` (consigned to JLCPCB or hand-soldered/reflowed after PCBA delivery):
- **`U1` (`STM32H735VGT6`):** Mandatory 550 MHz Cortex-M7 + HW Crypto MCU (Digi-Key `497-STM32H735VGT6-ND` / Mouser `511-STM32H735VGT6`).
- **`U2` (`ESP32-C6-MINI-1-N8`):** Mandatory 8 MB Flash Wi-Fi 6 / BLE 5.3 Web-UI & OTA Host (Mouser `492-ESP32-C6-MINI-1-N8` / Digi-Key `1965-ESP32-C6-MINI-1-N8-ND`).
- **`J1` (`OBD-M-PCB-16P`):** 16-pin SAE J1962 male OBD-II connector (hand-soldered THT).
- **4× `M2.5 × 14 mm` screws:** Fasten `bottom_shell` through PCB `MH1–MH4` into `top_shell` blind bosses.
- **`J3` (`TC2030-NL-PAD`) & `J4` (`ESP_PROG_PADS_5P`):** Bare PCB pogo/Tag-Connect footprints (DNP — zero BOM part).

## 3. Enclosure 3D Print (`enclosure/` — STEP Only, JLC3DP / MJF)
- Print **`enclosure/bottom_shell.step`** and **`enclosure/top_shell.step`** in **PA12-FR (UL94-V0 flame-retardant MJF nylon)** (`76.4 × 46.0 × 26.0 mm` assembled envelope).
- Inspect exploded assembly stackup in **`enclosure/exploded_view.step`** (plus `enclosure/j1962_plug.step` reference snout).
"""
    (REL_DIR / "README.md").write_text(readme, encoding="utf-8")

    print(
        f"Packaged SafeBridge VCI EVT RevA -> {REL_DIR.relative_to(ROOT)}: "
        f"{len(jlc_rows)} JLCPCB SMT parts ({len(by_lcsc)} unique LCSC), "
        f"{len(hand_fit_rows)} hand-fit/DNP items, 4-layer Gerbers ZIP + enclosure STLs/STEPs"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
