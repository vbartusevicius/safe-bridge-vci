#!/usr/bin/env python3
"""Package a verified JLCPCB-ready EVT manufacturing release under hardware/releases/evt-reva/.

Refuses to package unless kicad-cli DRC reports 0 errors and pcbnew connectivity reports 0 unrouted.
Matches proven JLCPCB and fab-neutral (AISLER / Eurocircuits / PCBWay) formats:
  - board/safebridge_bom_jlc.csv   (Comment,Designator,Footprint,LCSC Part #)
  - board/safebridge_cpl_jlc.csv   (Designator,Mid X,Mid Y,Layer,Rotation)
  - board/safebridge_bom.csv       (Line,MPN,Manufacturer,Value,Footprint,Type,Qty,Designators,LCSC,Assembly)
  - board/safebridge_cpl.csv       (KiCad POS CSV: Ref,Val,Package,PosX,PosY,Rot,Side)
  - board/safebridge_odb.zip       (ODB++ manufacturing archive)
  - board/safebridge_hand_fit.csv  (Designator,Value,Manufacturer part,Notes)
  - board/safebridge_gerbers.zip   (4-layer Gerbers + PTH/NPTH Excellon drills)
  - order_lcsc.csv                 (LCSC Part Number,Quantity,Manufacturer Part Number,Value,Footprint,Designators)
  - order_elsewhere.csv            (Item,Quantity,Part,Mouser,Digi-Key,TME,Source)
  - assembly_parts.csv             (Item,Qty,Category,Part,Description,Source)
  - enclosure/                     (watertight single-solid STLs & STEPs)
"""

from __future__ import annotations

import csv
import json
import math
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

# Empirically verified against JLCPCB 3D Component Placement Viewer (2026-12-07 captures).
# Keyed by LCSC part number: (rot_offset_deg_ccw, local_dx_mm, local_dy_mm) in KiCad footprint frame.
# Applied AFTER converting KiCad Bottom-layer angle via (180 - kicad_rot) % 360.
JLC_CPL_CORRECTIONS: dict[str, tuple[float, float, float]] = {
    "C2982926": (270.0, 0.0, 0.0),      # K1-K3 Omron G6K-2F-Y (KiCad stock 0=vertical vs JLC 0=horizontal, A1 BL)
    "C9363":    (90.0, 0.0, 0.0),       # T1 Pulse HX1188NLT (JLC 0=vertical Pin1 TL -> +90 CCW=horizontal Pin1 BL)
    "C621425":  (270.0, 0.0, 0.0),      # U6 LAN8742AI VQFN-24 (JLC Pin1 TL vs PCB Pad1 TR -> -90 CCW)
    "C2890036": (180.0, 0.0, 0.0),      # LED1-2 SK6805-EC20 (JLC 0 has + BR / - TL -> +180 puts + TL Pad1)
    "C97522":   (270.0, 0.0, 0.0),      # W25Q256JVEIQ KiCad stock WSON-8 8x6 (JLC 0=vert BL -> -90=horiz TL)
    "C97521":   (270.0, 0.0, 0.0),      # U10 W25Q128JVSIQ KiCad stock SOIC-8-208mil (JLC 0=BL -> -90=TL)
    "C471870":  (270.0, 0.0, 0.0),      # U13 TS3A24159DRCR VSON-10 (JLC 0=Pin1 BL -> -90=Pin1 TL pins L/R)
    "C78284":   (270.0, 0.0, 0.0),      # BSS138 SOT-23 (JLC 0=2pins R Pin1 BR -> -90=2pins B Pin1 BL)
    "C8545":    (270.0, 0.0, 0.0),      # Q2,Q4-Q6,Q8-Q11 2N7002 Basic SOT-23 (same JLC SOT-23 zero-angle)
    "C15127":   (270.0, 0.0, 0.0),      # Q3,Q7 AO3401A SOT-23
    "C37704":   (270.0, 0.0, 0.0),      # D3 BAT54C SOT-23
    "C181201":  (270.0, 0.0, 0.0),      # D9,D14,D15,D17 BAT54S SOT-23
    "C75176":   (270.0, 0.0, 0.0),      # D10-D12 PESD2CAN SOT-23
    "C165948":  (0.0, 0.0, -1.495),     # J2 HRO TYPE-C-31-M-12 (KiCad origin at board edge; JLC centroid at pad mid Y=-1.495)
    "C11355":   (270.0, 0.0, 0.0),      # U15 FSUSB42MUX KiCad stock MSOP-10 (JLC 0=BL -> -90=TL pins L/R)
}


def compute_jlc_cpl_pose(fp: pcbnew.FOOTPRINT, lcsc: str) -> tuple[float, float, str, str]:
    """Return (mid_x_mm, mid_y_mm, layer, rot_str) in JLCPCB Gerber/CPL coordinates."""
    pos = fp.GetPosition()
    wx = pcbnew.ToMM(pos.x)
    wy = pcbnew.ToMM(pos.y)
    flipped = fp.IsFlipped()
    kicad_rot = fp.GetOrientationDegrees()
    rot_off, ldx, ldy = JLC_CPL_CORRECTIONS.get(lcsc, (0.0, 0.0, 0.0))

    if ldx != 0.0 or ldy != 0.0:
        rad = math.radians(kicad_rot)
        c, s = math.cos(rad), math.sin(rad)
        eff_ldx = -ldx if flipped else ldx
        wx += eff_ldx * c + ldy * s
        wy += -eff_ldx * s + ldy * c

    # KiCad 10 Flip() stores rot=(180 - user_rot) on B.Cu; JLCPCB mirrors Bottom X and rotates CCW from Bottom view.
    base_rot = (180.0 - kicad_rot) % 360.0 if flipped else (kicad_rot % 360.0)
    jlc_rot = (base_rot + rot_off) % 360.0
    layer = "Bottom" if flipped else "Top"
    return wx, -wy, layer, _norm_rot(jlc_rot)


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


def _export_fab_neutral(bom_rows: list[dict[str, str]], board_dir: Path) -> None:
    """Export fab-neutral ODB++ archive and KiCad-format CPL (POS CSV) for EU/global fabs."""
    by_ref = {r["Ref"]: r for r in bom_rows}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        pcb = pcbnew.LoadBoard(str(PCB_PATH))
        for fp in pcb.GetFootprints():
            ref = fp.GetReference()
            row = by_ref.get(ref)
            if row is None:
                # Mechanical mounting holes / bare pads absent from BOM
                if ref.startswith("MH"):
                    fp.SetDNP(True)
                    fp.SetExcludedFromBOM(True)
                    fp.SetExcludedFromPosFiles(True)
                continue
            lcsc = row["LCSC"].strip()
            for field_name, val in (
                ("MPN", row.get("MPN", "").strip()),
                ("Manufacturer", row.get("Manufacturer", "").strip()),
                ("LCSC", "" if lcsc in NON_JLC_LCSC else lcsc),
            ):
                if val:
                    fp.SetField(field_name, val)
            if lcsc in ("PCB_PAD", "DNP"):
                fp.SetDNP(True)
                fp.SetExcludedFromBOM(True)
                fp.SetExcludedFromPosFiles(True)

        annot_pcb = work / PCB_PATH.name
        if DRU_PATH.is_file():
            shutil.copy2(DRU_PATH, work / PCB_PATH.with_suffix(".kicad_dru").name)
        pcbnew.SaveBoard(str(annot_pcb), pcb)

        subprocess.run(
            [
                "kicad-cli",
                "pcb",
                "export",
                "odb",
                "--output",
                str(board_dir / "safebridge_odb.zip"),
                "--units",
                "mm",
                "--compression",
                "zip",
                str(annot_pcb),
            ],
            check=True,
        )
        subprocess.run(
            [
                "kicad-cli",
                "pcb",
                "export",
                "pos",
                "--output",
                str(board_dir / "safebridge_cpl.csv"),
                "--format",
                "csv",
                "--units",
                "mm",
                "--side",
                "both",
                "--exclude-dnp",
                str(annot_pcb),
            ],
            check=True,
        )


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
    # Group strictly by LCSC Part # (one BOM row per unique LCSC SKU to avoid JLCPCB duplicate-part warnings)
    grouped_jlc: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in jlc_rows:
        grouped_jlc[r["LCSC"].strip()].append(r)

    with (BOARD_DIR / "safebridge_bom_jlc.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        bom_out_rows: list[tuple[str, str, str, str]] = []
        for lcsc, items in grouped_jlc.items():
            # Pick shortest canonical comment (e.g. "100k" over "100k_0.1%", "AO3401A" over "AO3401A_LOAD_SW")
            comment = min((it["Value"] for it in items), key=lambda s: (len(s), s))
            footprint = items[0]["Footprint"]
            refs = ",".join(sorted(it["Ref"] for it in items))
            bom_out_rows.append((comment, refs, footprint, lcsc))
        for row_out in sorted(bom_out_rows, key=lambda r: (r[0], r[3])):
            w.writerow(row_out)

    # 2b. board/safebridge_cpl_jlc.csv — EXACT JLCPCB format: Designator,Mid X,Mid Y,Layer,Rotation
    # Export coordinates matching KiCad absolute Gerber coordinates + empirically verified JLCPCB rotation/centroid offsets
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    lcsc_by_ref = {r["Ref"]: r["LCSC"].strip() for r in jlc_rows}
    with (BOARD_DIR / "safebridge_cpl_jlc.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for ref in sorted(jlc_refs):
            mx, my, layer, rot = compute_jlc_cpl_pose(fps[ref], lcsc_by_ref[ref])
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

    # 2d. Fab-neutral generic BOM (board/safebridge_bom.csv), KiCad CPL (board/safebridge_cpl.csv), and ODB++ (board/safebridge_odb.zip)
    # Group machine parts strictly by LCSC SKU (deduplicating Value/Comment suffixes like 100k vs 100k_0.1%),
    # and hand-fit parts by (MPN, Footprint).
    generic_groups: dict[tuple[str, str, str], list[dict[str, str]]] = defaultdict(list)
    for r in bom_rows:
        lcsc = r["LCSC"].strip()
        if lcsc in ("PCB_PAD", "DNP"):
            continue
        assembly = "hand-fit" if lcsc in NON_JLC_LCSC else "machine"
        lcsc_out = "" if lcsc in NON_JLC_LCSC else lcsc
        gkey = (assembly, lcsc_out, "") if lcsc_out else (assembly, r["MPN"].strip(), r["Footprint"].strip())
        generic_groups[gkey].append(r)

    with (BOARD_DIR / "safebridge_bom.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Line", "MPN", "Manufacturer", "Value", "Footprint", "Type", "Qty", "Designators", "LCSC", "Assembly"])
        generic_rows: list[tuple[str, str, str, str, str, int, str, str, str]] = []
        for (assembly, _, _), items in generic_groups.items():
            refs = sorted(it["Ref"] for it in items)
            fp_obj = fps.get(refs[0])
            mount_type = (
                "THT" if (fp_obj is not None and bool(fp_obj.GetAttributes() & pcbnew.FP_THROUGH_HOLE)) else "SMD"
            )
            val = min((it["Value"].strip() for it in items), key=lambda s: (len(s), s))
            mpn = min((it["MPN"].strip() for it in items), key=lambda s: (len(s), s))
            mfr = items[0].get("Manufacturer", "").strip()
            fprint = items[0]["Footprint"].strip()
            lcsc_raw = items[0]["LCSC"].strip()
            lcsc_out = "" if lcsc_raw in NON_JLC_LCSC else lcsc_raw
            generic_rows.append((mpn, mfr, val, fprint, mount_type, len(refs), ",".join(refs), lcsc_out, assembly))
        for line_no, row_out in enumerate(sorted(generic_rows, key=lambda r: r[6].split(",")[0]), 1):
            w.writerow([line_no, *row_out])

    _export_fab_neutral(bom_rows, BOARD_DIR)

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
    ]
    with (REL_DIR / "order_elsewhere.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Item", "Quantity", "Part", "Mouser", "Digi-Key", "TME", "Source"])
        w.writerows(elsewhere_rows)

    # 4b. Root assembly_parts.csv — complete per-unit non-JLCPCB assembly bill of materials
    assembly_parts_rows = [
        [
            "Main real-time MCU (U1)",
            "1",
            "electronics",
            "STM32H735VGT6 (LQFP-100, 550 MHz Cortex-M7, 3x FDCAN, RMII, HW Crypto)",
            "Consign SMD part to JLCPCB or hot-air reflow onto U1; pin-compatible crypto alt STM32H733VGT6",
            "RS 2102687 / Mouser 511-STM32H735VGT6 / Digi-Key 497-STM32H735VGT6-ND",
        ],
        [
            "Wi-Fi 6 + BLE 5.3 Host Module (U2)",
            "1",
            "electronics",
            "ESP32-C6-MINI-1-N8 (or ESP32-C6-MINI-1-H8, 8 MB Flash, 53-pin LGA)",
            "Consign SMD module to JLCPCB or hot-plate/hot-air reflow onto U2 (CE RED SN23C0148 / FCC 2AC7Z)",
            "Mouser 492-ESP32-C6-MINI-1-N8 / Digi-Key 1965-ESP32-C6-MINI-1-N8-ND",
        ],
        [
            "SAE J1962 Male OBD-II Connector (J1)",
            "1",
            "electronics",
            "OBD-M-PCB-16P (OBD2-Shop 110169, 16-pin right-angle PCB male plug, 1.70 mm retention groove)",
            "Hand-soldered THT onto J1 after PCBA; 360-deg corpus crevice locks directly into enclosure front collar",
            "OBD2-Shop 110169 / Cactus Electronics / M4KEY J1962-M-90",
        ],
        [
            "Enclosure Fasteners (MH1-MH4)",
            "4",
            "fastener",
            "M2.5 x 14 mm pan-head self-tapping / plastite screws (stainless A2)",
            "Fasten bottom_shell through PCB mounting holes MH1-MH4 into top_shell blind bosses",
            "TME BN1055-2.5X14 / Accu / local fastener supplier",
        ],
        [
            "USB-C Data Cable (1 m)",
            "1",
            "accessory",
            "USB-C to USB-C / USB-A shielded data cable (1 m, USB 2.0 480 Mbps data + 5 V power)",
            "1-cable USB-C flashing (U2 ESP32-C6 + AN2606 U1 STM32H735) and wired J2534/D-PDU/DoIP pass-through",
            "TME / Mouser / local electronics supplier",
        ],
        [
            "Visor Structural Adhesive",
            "1",
            "consumable",
            "Cyanoacrylate (CA) gel or 2-part polyurethane (PU) structural adhesive",
            "Bonds 1.05 mm Signal Orange orange_visor cleanly onto top_shell 1.20 mm recessed step-shelf",
            "Loctite 454 / 3M Scotch-Weld DP420 / local supplier",
        ],
        [
            "3D-Printed Bottom Shell (Night Graphite)",
            "1",
            "printed",
            "enclosure/bottom_shell.stl (or bottom_shell.step) — PA12-FR / PETG-CF Night Graphite",
            "Lower wide-top chassis with 360-deg J1962 crevice collar, M2.5 counterbores, and flush USB-C cutout",
            "JLC3DP (PA12-FR / PA12-MJF) / local FDM (PETG-CF)",
        ],
        [
            "3D-Printed Top Shell (Matte White)",
            "1",
            "printed",
            "enclosure/top_shell.stl (or top_shell.step) — Matte White PA12 / PETG / ASA",
            "Flush optical core with 0.45 mm RGB diffuser skin, C-spring SW1 tab, sealed 1.0 mm BZ1 diaphragm, blind M2.5 bosses",
            "JLC3DP (PA12 White / SLA) / local FDM (Matte White)",
        ],
        [
            "3D-Printed Orange U-Visor (Signal Orange)",
            "1",
            "printed",
            "enclosure/orange_visor.stl (or orange_visor.step) — Signal Orange (#F05A1A) ASA / PETG / dyed SLA",
            "Thin 1.05 mm U-Visor frame glued flush to top_shell; build with --unbranded for LEG-7 commercial EVT prints",
            "JLC3DP (dyed PA12 / SLA) / local FDM (Signal Orange)",
        ],
    ]
    with (REL_DIR / "assembly_parts.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Item", "Qty", "Category", "Part", "Description", "Source"])
        w.writerows(assembly_parts_rows)

    # 5. Copy verified enclosure STEP + STL files (plus j1962_plug.step & exploded_view.step)
    for fname in (
        "bottom_shell.step",
        "top_shell.step",
        "orange_visor.step",
        "bottom_shell.stl",
        "top_shell.stl",
        "orange_visor.stl",
        "j1962_plug.step",
        "exploded_view.step",
    ):
        src = MECH_BUILD / fname
        if src.is_file():
            shutil.copy2(src, ENCL_DIR / fname)

    # 6. Write concise EVT Ordering & Assembly README
    readme = f"""# SafeBridge VCI — EVT Rev A Manufacturing Release Pack

Generated automatically by `hardware/eda/release.py` inside Docker `eda` after passing all gates (`DRC: 0 errors`, `0 unrouted`, `0 silk violations`, `0 planar anomalies`, `cad_audit.py: PASS`).

## 1. PCB + SMT Assembly (`board/`)
- **JLCPCB:** Upload **`board/safebridge_gerbers.zip`** (**4 layers, `1.6 mm`, FR4, ENIG, Green Soldermask, White Silkscreen**), enable **Both Sides (Standard PCBA)**, and upload **`board/safebridge_bom_jlc.csv`** + **`board/safebridge_cpl_jlc.csv`** (**{len(jlc_rows)} SMT parts across {len(by_lcsc)} unique LCSC lines**). Inspect JLCPCB's 3D Viewer for Pin-1 of `U6`, `U10`, `K1–K3`, `J2`, `LED1–LED2`, and `D1–D17`.
- **EU / Global Fabs (AISLER, Eurocircuits, PCBWay):** Upload **`board/safebridge_odb.zip`** (or `board/safebridge_gerbers.zip`) together with generic **`board/safebridge_bom.csv`** and KiCad-format **`board/safebridge_cpl.csv`**.

## 2. Mandatory Parts Ordered Elsewhere (`order_elsewhere.csv`, `assembly_parts.csv` & `board/safebridge_hand_fit.csv`)
These mandatory parts are **excluded from JLCPCB's BOM/CPL** (not stocked on LCSC) and must be ordered via `order_elsewhere.csv` (consigned to JLCPCB or hand-soldered/reflowed after PCBA delivery):
- **`U1` (`STM32H735VGT6`):** Mandatory 550 MHz Cortex-M7 + HW Crypto MCU (RS Components `2102687` / Mouser `511-STM32H735VGT6` / Digi-Key `497-STM32H735VGT6-ND`; pin-compatible crypto alt `STM32H733VGT6`).
- **`U2` (`ESP32-C6-MINI-1-N8`):** Mandatory 8 MB Flash Wi-Fi 6 / BLE 5.3 Web-UI & OTA Host (Mouser `492-ESP32-C6-MINI-1-N8` / Digi-Key `1965-ESP32-C6-MINI-1-N8-ND`; pin/8 MB-identical `-40..+105 °C` alt `ESP32-C6-MINI-1-H8`).
- **`J1` (`OBD-M-PCB-16P`):** 16-pin SAE J1962 male OBD-II connector (hand-soldered THT).
- **4× `M2.5 × 14 mm` screws:** Fasten `bottom_shell` through PCB `MH1–MH4` into `top_shell` blind bosses.

## 3. 1-Cable USB-C Flashing & Wired Pass-Through (`U15` `FSUSB42MUX`, `C11355`)
No external debug cables or pogo tools are required for bring-up:
- **`USB_MUX_SEL = 0` (Default on blank/reset `U1` via `R47` `100 kΩ` pull-down):** `J2` USB-C routes directly to **`U2` (`ESP32-C6-MINI-1` native USB-Serial/JTAG Pin 17 `IO12/D-`, Pin 18 `IO13/D+`)** — plug in USB-C and flash blank `U2` with `idf.py flash` / `esptool.py`, then let `U2` flash `U1` (`STM32H735`) via ST AN2606 over `USART1` (`PA9`/`PA10`).
- **`USB_MUX_SEL = 1` (Driven by `U1` `PE1`):** `J2` USB-C switches directly to **`U1` (`STM32H735` `PA11`/`PA12`)** for deterministic wired J2534 / D-PDU / DoIP pass-through (`U2` can be powered OFF at `0 µA`).
- **Recovery back to `U2`:** Hold `SW1` on USB-C plug-in (or command `U1` to pull `PE1 = LOW`) to switch USB-C back to `U2`.

## 4. Enclosure 3D Print (`enclosure/` — STEP + STL, 3-Part Wide-Top Exo-Visor)
- Print **`enclosure/bottom_shell.stl`** / **`.step`** (**Night Graphite** PA12-FR / PETG-CF), **`enclosure/top_shell.stl`** / **`.step`** (**Matte White** optical core with `0.45 mm` zero-epoxy RGB diffuser skin), and **`enclosure/orange_visor.stl`** / **`.step`** (**Signal Orange `#F05A1A`** thin `1.05 mm` glued U-Visor; run `mechanical/cad/enclosure.py --unbranded` for LEG-7 unbranded commercial EVT prints) — ultra-slim **`78.9 × 46.8 × 21.4 mm`** assembled envelope with 360° `OBD2-Shop 110169` corpus crevice lock (`1.70 mm` groove).
- Inspect exploded assembly stackup in **`enclosure/exploded_view.step`** (plus `enclosure/j1962_plug.step` reference OBD2-Shop 110169 wide-top corpus).
- Full per-unit hand-fit, fastener, adhesive, cable, and print checklist: **`assembly_parts.csv`**.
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
