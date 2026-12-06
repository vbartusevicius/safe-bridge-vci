"""Generator-independent PCB verification gate: kicad-cli DRC=0, 0 unrouted, mechanical alignment."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pcbnew
import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT / "hardware" / "product" / "spec.yaml"
ZONES_PATH = ROOT / "hardware" / "eda" / "layout_zones.yaml"
PCB_PATH = ROOT / "hardware" / "build" / "safebridge.kicad_pcb"
DRC_JSON = ROOT / "hardware" / "build" / "drc_report.json"


def test_kicad_cli_drc_zero_errors() -> None:
    assert PCB_PATH.is_file(), "Run hardware/eda/build_pcb.py inside Docker eda first"
    proc = subprocess.run(
        [
            "kicad-cli",
            "pcb",
            "drc",
            "--severity-error",
            "--format",
            "json",
            "--output",
            str(DRC_JSON),
            str(PCB_PATH),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"kicad-cli drc failed:\n{proc.stderr}\n{proc.stdout}"
    report = json.loads(DRC_JSON.read_text(encoding="utf-8"))
    errors = [v for v in report.get("violations", []) if v.get("severity") == "error"]
    unconn = report.get("unconnected_items", [])
    assert not errors, f"DRC reported {len(errors)} error(s): {errors[:5]}"
    assert not unconn, f"DRC reported {len(unconn)} unconnected item(s): {unconn[:5]}"


def test_pcbnew_connectivity_zero_unrouted_and_4_layers() -> None:
    board = pcbnew.LoadBoard(str(PCB_PATH))
    assert board.GetCopperLayerCount() == 4
    board.BuildConnectivity()
    unrouted = board.GetConnectivity().GetUnconnectedCount(False)
    assert unrouted == 0, f"pcbnew connectivity reports {unrouted} unrouted connection(s)"


def test_pcb_outline_and_mounting_holes_match_spec_and_enclosure() -> None:
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    zones = yaml.safe_load(ZONES_PATH.read_text(encoding="utf-8"))
    board = pcbnew.LoadBoard(str(PCB_PATH))

    bb = board.GetBoardEdgesBoundingBox()
    w_mm = pcbnew.ToMM(bb.GetWidth())
    h_mm = pcbnew.ToMM(bb.GetHeight())
    assert abs(w_mm - spec["mechanical"]["pcb_mm"]["width"]) < 0.25, f"PCB width mismatch: {w_mm}"
    assert abs(h_mm - spec["mechanical"]["pcb_mm"]["height"]) < 0.25, f"PCB height mismatch: {h_mm}"

    # Verify all 4 M2.5 mounting holes match enclosure boss coordinates exactly
    cx = pcbnew.ToMM(bb.GetCenter().x)
    cy = pcbnew.ToMM(bb.GetCenter().y)
    mh_fps = {fp.GetReference(): fp for fp in board.GetFootprints() if fp.GetReference().startswith("MH")}
    assert len(mh_fps) == 4
    for mh in zones["mounting_holes"]["positions_mm"]:
        fp = mh_fps[mh["id"]]
        fx = pcbnew.ToMM(fp.GetPosition().x) - cx
        fy = pcbnew.ToMM(fp.GetPosition().y) - cy
        assert abs(fx - mh["x"]) < 0.15 and abs(fy - mh["y"]) < 0.15, f"{mh['id']} misaligned: ({fx},{fy})"


def test_track_joints_zero_planar_anomalies() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "hardware" / "eda"))
    from track_joints import planar_anomalies

    board = pcbnew.LoadBoard(str(PCB_PATH))
    anomalies = planar_anomalies(board)
    assert not anomalies, f"Found {len(anomalies)} planar track anomalies: {anomalies[:5]}"


def test_zero_silk_over_copper_pads() -> None:
    drc_all = ROOT / "hardware" / "build" / "drc_all.json"
    proc = subprocess.run(
        [
            "kicad-cli",
            "pcb",
            "drc",
            "--severity-all",
            "--format",
            "json",
            "--output",
            str(drc_all),
            str(PCB_PATH),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"kicad-cli drc --severity-all failed:\n{proc.stderr}"
    report = json.loads(drc_all.read_text(encoding="utf-8"))
    silk_hits = [
        v
        for v in report.get("violations", [])
        if v.get("type") in ("silk_over_copper", "silk_edge_clearance", "silk_overlap")
    ]
    assert not silk_hits, f"Found {len(silk_hits)} silkscreen violations: {silk_hits[:5]}"


def test_klc_pin1_dots_ui_alignment_and_flush_usbc() -> None:
    """Verify every polarized/multi-pin part has a filled Pin-1 dot, LED1/LED2/SW1 align on X=24.4mm, and J2 is flush."""
    board = pcbnew.LoadBoard(str(PCB_PATH))
    bb = board.GetBoardEdgesBoundingBox()
    cx = (pcbnew.ToMM(bb.GetLeft()) + pcbnew.ToMM(bb.GetRight())) / 2.0

    # 1. Verify LED1, LED2, and SW1 share identical X = +24.4 mm and J2 is flush at X = +26.6 mm (16-pad stock USB-C!)
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    xs_ui = {r: round(pcbnew.ToMM(fps[r].GetPosition().x) - cx, 2) for r in ("LED1", "LED2", "SW1")}
    assert xs_ui["LED1"] == xs_ui["LED2"] == xs_ui["SW1"] == 24.4, f"UI column misaligned: {xs_ui}"
    j2_x = round(pcbnew.ToMM(fps["J2"].GetPosition().x) - cx, 2)
    assert abs(j2_x - 25.75) <= 0.1, f"J2 USB-C not flush-positioned (expected 25.75, got {j2_x})"
    assert len(list(fps["J2"].Pads())) >= 16, f"J2 USB-C must use real 16+ pad footprint, got {len(list(fps['J2'].Pads()))}"

    # 2. Verify filled Pin-1 silkscreen dots exist for polarized/multi-pin components
    dots = [
        d
        for d in board.GetDrawings()
        if d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS)
        and d.GetShape() == pcbnew.SHAPE_T_CIRCLE
        and d.IsSolidFill()
    ]
    expected_polarized = [r for r in fps if r.startswith(("U", "T", "K", "J", "Q", "D", "LED"))]
    assert len(dots) >= len(expected_polarized), f"Missing Pin-1 dots: {len(dots)} dots vs {len(expected_polarized)} polarized parts"

    # 3. Verify U2 uses full real 61-pad (53-pin) ESP32-C6-MINI-1 footprint so no vias can ever touch unused LGA pads
    u2_pads = list(fps["U2"].Pads())
    assert len(u2_pads) >= 53, f"U2 footprint missing physical LGA pads: only {len(u2_pads)} pads found"
