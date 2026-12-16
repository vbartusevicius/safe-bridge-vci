#!/usr/bin/env python3
"""Render realistic green-soldermask PCB layer SVGs (200% zoom) with pad-free silkscreen & DRC status."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parents[2]
PCB_PATH = ROOT / "hardware" / "build" / "safebridge.kicad_pcb"
OUT_DIR = ROOT / "hardware" / "build" / "render"

SVG_ZOOM = 4.0
MARGIN = 3.0
HEADER = 4.2

CANVAS_BG = "#121614"
MASK = "#1d5c33"
MASK_COPPER = "#319450"
INNER_BG = "#0f1712"
INNER_COPPER = "#c9833a"
PAD = "#dfb84c"
VIA_RING = "#c7a343"
HOLE = "#0a0a0a"
SILK = "#f2f4f2"
OK_TEXT = "#3ddc84"
ERR_TEXT = "#ff4444"


def _mm(v: int) -> float:
    return pcbnew.ToMM(v)


def _outlines(polyset: pcbnew.SHAPE_POLY_SET) -> list[list[list[tuple[float, float]]]]:
    shapes = []
    for i in range(polyset.OutlineCount()):
        rings = [polyset.Outline(i)] + [polyset.Hole(i, h) for h in range(polyset.HoleCount(i))]
        shapes.append([[(_mm(r.CPoint(k).x), _mm(r.CPoint(k).y)) for k in range(r.PointCount())] for r in rings])
    return shapes


def _item_shapes(item, layer: int) -> list[list[list[tuple[float, float]]]]:
    ps = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(ps, layer, 0, pcbnew.FromMM(0.008), pcbnew.ERROR_INSIDE)
    return _outlines(ps)


class BoardCanvas:
    def __init__(self, bounds: tuple[float, float, float, float], mirror: bool, background: str = CANVAS_BG):
        self.x0, self.y0, self.x1, self.y1 = bounds
        self.mirror = mirror
        self.background = background
        self.w = (self.x1 - self.x0) + 2 * MARGIN
        self.h = (self.y1 - self.y0) + 2 * MARGIN + HEADER
        self.svg: list[str] = []

    def pt(self, x: float, y: float) -> tuple[float, float]:
        sx = (self.x1 - x) if self.mirror else (x - self.x0)
        return sx + MARGIN, (y - self.y0) + MARGIN + HEADER

    def shape(self, rings: list[list[tuple[float, float]]], fill: str, opacity: float = 1.0) -> None:
        valid = [r for r in rings if len(r) > 2]
        if not valid:
            return
        d = " ".join("M " + " L ".join(f"{self.pt(*p)[0]:.3f} {self.pt(*p)[1]:.3f}" for p in r) + " Z" for r in valid)
        self.svg.append(f'<path d="{d}" fill="{fill}" fill-opacity="{opacity:.2f}" fill-rule="evenodd"/>')

    def circle(self, x: float, y: float, r: float, fill: str | None = None, stroke: str | None = None, width: float = 0.14) -> None:
        cx, cy = self.pt(x, y)
        self.svg.append(
            f'<circle cx="{cx:.3f}" cy="{cy:.3f}" r="{r:.3f}" '
            f'fill="{fill or "none"}" stroke="{stroke or "none"}" stroke-width="{width:.3f}"/>'
        )

    def text(self, x: float, y: float, label: str, fill: str, size: float, *, absolute: bool = False, anchor: str = "middle") -> None:
        tx, ty = (x, y) if absolute else self.pt(x, y)
        self.svg.append(
            f'<text x="{tx:.3f}" y="{ty:.3f}" text-anchor="{anchor}" dominant-baseline="central" '
            f'font-family="DejaVu Sans, Helvetica, Arial, sans-serif" font-weight="600" '
            f'font-size="{size:.2f}" fill="{fill}">{label}</text>'
        )

    def save(self, stem: Path) -> None:
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{self.w * SVG_ZOOM:.2f}mm" height="{self.h * SVG_ZOOM:.2f}mm" '
            f'viewBox="0 0 {self.w:.3f} {self.h:.3f}">'
            f'<rect width="100%" height="100%" fill="{self.background}"/>'
            f'{"".join(self.svg)}</svg>'
        )
        stem.with_suffix(".svg").write_text(svg, encoding="utf-8")


def _draw_board_outline(c: BoardCanvas, board: pcbnew.BOARD, fill: str) -> None:
    ps = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(ps, False)
    for rings in _outlines(ps):
        c.shape(rings, fill)


def _draw_copper(c: BoardCanvas, board: pcbnew.BOARD, layer: int, color: str, opacity: float = 1.0) -> None:
    for z in board.Zones():
        if z.GetIsRuleArea() or not z.IsOnLayer(layer):
            continue
        for rings in _outlines(z.GetFilledPolysList(layer)):
            c.shape(rings, color, opacity)
    for tr in board.GetTracks():
        if tr.Type() == pcbnew.PCB_TRACE_T and tr.IsOnLayer(layer):
            for rings in _item_shapes(tr, layer):
                c.shape(rings, color, opacity)


def _draw_vias(c: BoardCanvas, board: pcbnew.BOARD, layer: int, ring_color: str) -> None:
    for v in board.GetTracks():
        if v.Type() == pcbnew.PCB_VIA_T and v.IsOnLayer(layer):
            p = v.GetPosition()
            c.circle(_mm(p.x), _mm(p.y), _mm(v.GetWidth(layer)) / 2.0, fill=ring_color)
            c.circle(_mm(p.x), _mm(p.y), _mm(v.GetDrillValue()) / 2.0, fill=HOLE)


def _draw_pads_and_holes(c: BoardCanvas, board: pcbnew.BOARD, layer: int) -> None:
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            is_npth = pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
            if not is_npth and pad.IsOnLayer(layer):
                for rings in _item_shapes(pad, layer):
                    c.shape(rings, PAD)
            if pad.GetDrillSize().x > 0:
                p = pad.GetPosition()
                c.circle(_mm(p.x), _mm(p.y), _mm(pad.GetDrillSize().x) / 2.0, fill=HOLE)


def _draw_fab_bodies(c: BoardCanvas, board: pcbnew.BOARD, fab_layer: int) -> None:
    """Draw faint assembly-layer component outlines so outside-body silkscreen & Pin-1 dots are visually obvious."""
    for fp in board.GetFootprints():
        if fp.GetReference().startswith("MH"):
            continue
        for gi in fp.GraphicalItems():
            if gi.GetLayer() == fab_layer:
                for rings in _item_shapes(gi, fab_layer):
                    c.shape(rings, "#a8c7b2", opacity=0.18)


def _draw_silk(c: BoardCanvas, board: pcbnew.BOARD, silk_layer: int, cu_layer: int, flipped_side: bool) -> None:
    """Render exact 1:1 KiCad silkscreen (clipped outlines, filled Pin-1 dots, and real visible fp.Reference() text)."""
    del cu_layer, flipped_side
    # 1. Board-level silkscreen drawings (filled Pin-1 orientation dots)
    for item in board.GetDrawings():
        if item.GetLayer() == silk_layer:
            for rings in _item_shapes(item, silk_layer):
                c.shape(rings, SILK)

    # 2. Per-footprint silkscreen outlines + real visible KiCad reference designators
    for fp in board.GetFootprints():
        for gi in fp.GraphicalItems():
            if gi.GetLayer() == silk_layer:
                for rings in _item_shapes(gi, silk_layer):
                    c.shape(rings, SILK)
        ref_txt = fp.Reference()
        if ref_txt.GetLayer() == silk_layer and ref_txt.IsVisible():
            ps = pcbnew.SHAPE_POLY_SET()
            ref_txt.TransformTextToPolySet(ps, 0, pcbnew.FromMM(0.008), pcbnew.ERROR_INSIDE)
            for rings in _outlines(ps):
                c.shape(rings, SILK)


def _drc_summary() -> tuple[int, int]:
    drc_json = OUT_DIR / "drc_render.json"
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--severity-error", "--format", "json", "--output", str(drc_json), str(PCB_PATH)],
        capture_output=True,
        check=False,
    )
    report = json.loads(drc_json.read_text(encoding="utf-8"))
    drc_json.unlink(missing_ok=True)
    errs = len([v for v in report.get("violations", []) if v.get("severity") == "error"])
    unconn = len(report.get("unconnected_items", []))
    return errs, unconn


def main() -> int:
    assert PCB_PATH.is_file(), f"Missing {PCB_PATH}; run hardware/eda/build_pcb.py inside Docker eda first"
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    board = pcbnew.LoadBoard(str(PCB_PATH))
    bb = board.GetBoardEdgesBoundingBox()
    bounds = (_mm(bb.GetLeft()), _mm(bb.GetTop()), _mm(bb.GetRight()), _mm(bb.GetBottom()))
    drc_errs, unconn = _drc_summary()
    badge_color = OK_TEXT if (drc_errs == 0 and unconn == 0) else ERR_TEXT
    status = f"DRC: {drc_errs} err / {unconn} open"

    # 1. Realistic Green PCB — Top (F.Cu + F.Fab faint + real KLC F5.1 F.SilkS + ENIG Gold Pads)
    c_top = BoardCanvas(bounds, mirror=False)
    _draw_board_outline(c_top, board, MASK)
    _draw_copper(c_top, board, pcbnew.F_Cu, MASK_COPPER, opacity=0.92)
    _draw_vias(c_top, board, pcbnew.F_Cu, VIA_RING)
    _draw_pads_and_holes(c_top, board, pcbnew.F_Cu)
    _draw_fab_bodies(c_top, board, pcbnew.F_Fab)
    _draw_silk(c_top, board, pcbnew.F_SilkS, pcbnew.F_Cu, flipped_side=False)
    bw_mm = bounds[2] - bounds[0]
    bh_mm = bounds[3] - bounds[1]
    c_top.text(MARGIN, HEADER * 0.55, f"SafeBridge VCI TOP (F.Cu + KLC Silk)  |  {bw_mm:.0f} x {bh_mm:.0f} mm 4L", SILK, 1.25, absolute=True, anchor="start")
    c_top.text(c_top.w - MARGIN, HEADER * 0.55, status, badge_color, 1.25, absolute=True, anchor="end")
    c_top.save(OUT_DIR / "pcb_top")

    # 2. Realistic Green PCB — Bottom (B.Cu mirrored as seen from below + B.Fab faint + real B.SilkS)
    c_bot = BoardCanvas(bounds, mirror=True)
    _draw_board_outline(c_bot, board, MASK)
    _draw_copper(c_bot, board, pcbnew.B_Cu, MASK_COPPER, opacity=0.92)
    _draw_vias(c_bot, board, pcbnew.B_Cu, VIA_RING)
    _draw_pads_and_holes(c_bot, board, pcbnew.B_Cu)
    _draw_fab_bodies(c_bot, board, pcbnew.B_Fab)
    _draw_silk(c_bot, board, pcbnew.B_SilkS, pcbnew.B_Cu, flipped_side=True)
    c_bot.text(MARGIN, HEADER * 0.55, "SafeBridge VCI BOTTOM (B.Cu Mirrored + Silk)", SILK, 1.25, absolute=True, anchor="start")
    c_bot.text(c_bot.w - MARGIN, HEADER * 0.55, status, badge_color, 1.25, absolute=True, anchor="end")
    c_bot.save(OUT_DIR / "pcb_bottom")

    # 3. Inner Layer 1 (In1.Cu GND Plane)
    c_in1 = BoardCanvas(bounds, mirror=False)
    _draw_board_outline(c_in1, board, INNER_BG)
    _draw_copper(c_in1, board, pcbnew.In1_Cu, INNER_COPPER, opacity=0.92)
    _draw_vias(c_in1, board, pcbnew.In1_Cu, PAD)
    _draw_pads_and_holes(c_in1, board, pcbnew.In1_Cu)
    c_in1.text(MARGIN, HEADER * 0.55, "SafeBridge VCI INNER 1 (In1.Cu GND Pour)", SILK, 1.25, absolute=True, anchor="start")
    c_in1.save(OUT_DIR / "pcb_in1_gnd")

    # 4. Inner Layer 2 (In2.Cu Routing)
    c_in2 = BoardCanvas(bounds, mirror=False)
    _draw_board_outline(c_in2, board, INNER_BG)
    _draw_copper(c_in2, board, pcbnew.In2_Cu, "#4fa3d9", opacity=0.92)
    _draw_vias(c_in2, board, pcbnew.In2_Cu, PAD)
    _draw_pads_and_holes(c_in2, board, pcbnew.In2_Cu)
    c_in2.text(MARGIN, HEADER * 0.55, "SafeBridge VCI INNER 2 (In2.Cu Routing)", SILK, 1.25, absolute=True, anchor="start")
    c_in2.save(OUT_DIR / "pcb_in2")

    # 5. Composite 4-Layer Overlay
    c_all = BoardCanvas(bounds, mirror=False)
    _draw_board_outline(c_all, board, MASK)
    _draw_copper(c_all, board, pcbnew.In1_Cu, "#c9833a", opacity=0.35)
    _draw_copper(c_all, board, pcbnew.In2_Cu, "#4fa3d9", opacity=0.55)
    _draw_copper(c_all, board, pcbnew.B_Cu, "#3673c9", opacity=0.65)
    _draw_copper(c_all, board, pcbnew.F_Cu, "#e05252", opacity=0.85)
    _draw_vias(c_all, board, pcbnew.F_Cu, VIA_RING)
    _draw_pads_and_holes(c_all, board, pcbnew.F_Cu)
    _draw_silk(c_all, board, pcbnew.F_SilkS, pcbnew.F_Cu, flipped_side=False)
    c_all.text(MARGIN, HEADER * 0.55, "SafeBridge VCI ALL 4 LAYERS (F/B/In1/In2)", SILK, 1.25, absolute=True, anchor="start")
    c_all.text(c_all.w - MARGIN, HEADER * 0.55, status, badge_color, 1.25, absolute=True, anchor="end")
    c_all.save(OUT_DIR / "pcb_all_layers")

    print(f"Rendered 5 realistic green PCB SVGs ({int(SVG_ZOOM * 100)}% zoom) -> hardware/build/render/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
