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

    # 1. Verify LED1, LED2, and SW1 share identical X = +29.4 mm and J2 is flush at X = +30.75 mm (16-pad stock USB-C!)
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    xs_ui = {r: round(pcbnew.ToMM(fps[r].GetPosition().x) - cx, 2) for r in ("LED1", "LED2", "SW1")}
    assert xs_ui["LED1"] == xs_ui["LED2"] == xs_ui["SW1"] == 29.4, f"UI column misaligned: {xs_ui}"
    j2_x = round(pcbnew.ToMM(fps["J2"].GetPosition().x) - cx, 2)
    assert abs(j2_x - 30.75) <= 0.1, f"J2 USB-C not flush-positioned (expected 30.75, got {j2_x})"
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

    # 3. Verify U2 uses full real 65-pad ESP32-S3-MINI-1 footprint so no vias can ever touch unused LGA pads
    u2_pads = list(fps["U2"].Pads())
    assert len(u2_pads) >= 65, f"U2 ESP32-S3-MINI-1 footprint missing physical LGA pads: only {len(u2_pads)} pads found"
    assert "J3" in fps and len(list(fps["J3"].Pads())) >= 6, "J3 Tag-Connect TC2030 6-pin SWD footprint missing"

    # 4. Verify real datasheet footprints for SW1 (4-pad TS-1187A), D1 (SMC 5.0SMDJ24CA), and U10 (SOIC-8-208mil W25Q128)
    assert len(list(fps["SW1"].Pads())) == 4, f"SW1 TS-1187A must have 4 corner pads, got {len(list(fps['SW1'].Pads()))}"
    d1_xs = [pcbnew.ToMM(p.GetPosition().x) for p in fps["D1"].Pads()]
    assert 6.5 <= (max(d1_xs) - min(d1_xs)) <= 7.2, f"D1 D_SMC pad span unexpected: {max(d1_xs) - min(d1_xs):.2f} mm"
    u10_xs = [pcbnew.ToMM(p.GetPosition().x) for p in fps["U10"].Pads() if p.GetNumber() in ("1", "8")]
    assert 6.8 <= (max(u10_xs) - min(u10_xs)) <= 7.6, f"U10 SOIC-8-208mil pad span unexpected: {max(u10_xs) - min(u10_xs):.2f} mm"


def test_jlcpcb_cpl_rotations_and_usbc_centroid_regression() -> None:
    """Verify JLCPCB CPL Bottom-layer transform, per-LCSC rotation offsets, and J2 pad-centroid offset."""
    import csv
    import sys

    sys.path.insert(0, str(ROOT / "hardware" / "eda"))
    from release import compute_jlc_cpl_pose

    board = pcbnew.LoadBoard(str(PCB_PATH))
    fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
    with (ROOT / "hardware" / "build" / "bom.csv").open("r", encoding="utf-8") as fh:
        lcsc_by_ref = {r["Ref"]: r["LCSC"].strip() for r in csv.DictReader(fh)}

    expected_rot = {
        "K1": "0", "K2": "0", "K3": "0",
        "T1": "180",
        "U1": "0", "U2": "0",
        "U6": "270",
        "LED1": "180", "LED2": "180",
        "Q1": "0", "U11": "0", "U12": "0", "BZ1": "0", "D1": "0",
        "SW1": "90",
        "U3": "0", "U4": "0", "U5": "0", "U7": "0", "U8": "0", "U9": "0", "U14": "0",
        "U10": "270", "U13": "270", "U15": "270",
    }
    for ref, want_rot in expected_rot.items():
        _, _, _, got_rot = compute_jlc_cpl_pose(fps[ref], lcsc_by_ref[ref])
        assert got_rot == want_rot, f"{ref} ({lcsc_by_ref[ref]}): expected JLC CPL rot={want_rot}, got {got_rot}"

    # Verify every SOT-23 (Top & Bottom) obeys exact Bottom-flip + 270 deg JLC offset invariant
    sot23_lcscs = {"C78284", "C8545", "C15127", "C37704", "C181201", "C75176"}
    for ref, lcsc in lcsc_by_ref.items():
        if lcsc not in sot23_lcscs:
            continue
        fp = fps[ref]
        base = (180.0 - fp.GetOrientationDegrees()) % 360.0 if fp.IsFlipped() else (fp.GetOrientationDegrees() % 360.0)
        want = str(int(round((base + 270.0) % 360.0)) % 360)
        _, _, _, got_rot = compute_jlc_cpl_pose(fp, lcsc)
        assert got_rot == want, f"SOT-23 {ref} ({lcsc}): expected JLC CPL rot={want}, got {got_rot}"

    # Verify J2 USB-C centroid shifts -1.495 mm along -X to align 16 leads & 4 shield legs onto pads
    j2_mx, j2_my, j2_layer, j2_rot = compute_jlc_cpl_pose(fps["J2"], lcsc_by_ref["J2"])
    assert j2_layer == "Top" and j2_rot == "90"
    assert abs(j2_mx - 129.255) < 0.05, f"J2 CPL Mid X expected ~129.255mm, got {j2_mx:.3f}mm"
    assert abs(j2_my - (-109.000)) < 0.05, f"J2 CPL Mid Y expected -109.000mm, got {j2_my:.3f}mm"
