#!/usr/bin/env python3
"""Automated 4-layer KiCad 10 PCB builder, OR-Tools CP-SAT placer, and fastroute router for SafeBridge VCI Rev A.

Reads:
  - hardware/product/spec.yaml
  - hardware/eda/layout_zones.yaml
  - hardware/build/bom.csv
  - hardware/build/net_summary.json

Emits:
  - hardware/build/safebridge.kicad_pcb
  - hardware/build/safebridge.kicad_dru
  - hardware/build/safebridge.dsn / .ses
"""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pcbnew
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hardware" / "eda"))

from place_cpsat import GLOBAL_NETS, PassiveSpec, solve_passive_placement_cpsat  # noqa: E402
from track_joints import clean_planar_tracks, remove_dead_ends, seat_track_ends  # noqa: E402
from track_smoother import smooth_tracks  # noqa: E402

ZONES_PATH = ROOT / "hardware" / "eda" / "layout_zones.yaml"
DRU_SRC = ROOT / "hardware" / "eda" / "safebridge.kicad_dru"
BUILD_DIR = ROOT / "hardware" / "build"

ORIGIN_X = 100.0
ORIGIN_Y = 100.0
_DETACHED: list = []  # KiCad 10 SWIG safety: removed PCB_TRACK proxies must outlive the process


def _mm(v: float) -> int:
    return pcbnew.FromMM(float(v))


def _pt(x_rel: float, y_rel: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(_mm(ORIGIN_X + x_rel), _mm(ORIGIN_Y + y_rel))


def _add_smd_pad(
    fp: pcbnew.FOOTPRINT,
    num: str,
    x: float,
    y: float,
    sx: float,
    sy: float,
    layer: int = pcbnew.F_Cu,
) -> pcbnew.PAD:
    pad = pcbnew.PAD(fp)
    pad.SetNumber(str(num))
    pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
    pad.SetShape(pcbnew.PAD_SHAPE_RECT)
    pad.SetPosition(pcbnew.VECTOR2I(_mm(x), _mm(y)))
    pad.SetSize(pcbnew.VECTOR2I(_mm(sx), _mm(sy)))
    lset = pcbnew.LSET()
    lset.AddLayer(layer)
    if layer == pcbnew.F_Cu:
        lset.AddLayer(pcbnew.F_Mask)
        lset.AddLayer(pcbnew.F_Paste)
    else:
        lset.AddLayer(pcbnew.B_Mask)
        lset.AddLayer(pcbnew.B_Paste)
    pad.SetLayerSet(lset)
    fp.Add(pad)
    return pad


def _add_tht_pad(
    fp: pcbnew.FOOTPRINT,
    num: str,
    x: float,
    y: float,
    dia: float,
    drill: float,
    *,
    npth: bool = False,
) -> pcbnew.PAD:
    pad = pcbnew.PAD(fp)
    pad.SetNumber(str(num))
    pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH if npth else pcbnew.PAD_ATTRIB_PTH)
    pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
    pad.SetPosition(pcbnew.VECTOR2I(_mm(x), _mm(y)))
    pad.SetSize(pcbnew.VECTOR2I(_mm(dia), _mm(dia)))
    pad.SetDrillSize(pcbnew.VECTOR2I(_mm(drill), _mm(drill)))
    pad.SetLayerSet(pcbnew.LSET.AllCuMask() if not npth else pcbnew.LSET.AllNonCuMask())
    if not npth:
        lset = pad.GetLayerSet()
        lset.AddLayer(pcbnew.F_Mask)
        lset.AddLayer(pcbnew.B_Mask)
        pad.SetLayerSet(lset)
    fp.Add(pad)
    return pad


def _clip_segment_from_boxes(
    p0: tuple[float, float],
    p1: tuple[float, float],
    boxes: list[tuple[float, float, float, float]],
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Clip an axis-aligned silkscreen segment so ZERO silkscreen touches any pad+mask keepout box."""
    x0, y0 = p0
    x1, y1 = p1
    if abs(y0 - y1) < 1e-6:
        # Horizontal segment along y = y0
        lo, hi = min(x0, x1), max(x0, x1)
        spans = [(lo, hi)]
        for bx0, bx1, by0, by1 in boxes:
            if by0 <= y0 <= by1:
                nxt: list[tuple[float, float]] = []
                for s0, s1 in spans:
                    if s1 <= bx0 or s0 >= bx1:
                        nxt.append((s0, s1))
                    else:
                        if s0 < bx0:
                            nxt.append((s0, bx0))
                        if s1 > bx1:
                            nxt.append((bx1, s1))
                spans = nxt
        return [((s0, y0), (s1, y0)) for s0, s1 in spans if s1 - s0 >= 0.25]
    if abs(x0 - x1) < 1e-6:
        # Vertical segment along x = x0
        lo, hi = min(y0, y1), max(y0, y1)
        spans = [(lo, hi)]
        for bx0, bx1, by0, by1 in boxes:
            if bx0 <= x0 <= bx1:
                nxt = []
                for s0, s1 in spans:
                    if s1 <= by0 or s0 >= by1:
                        nxt.append((s0, s1))
                    else:
                        if s0 < by0:
                            nxt.append((s0, by0))
                        if s1 > by1:
                            nxt.append((by1, s1))
                spans = nxt
        return [((x0, s0), (x0, s1)) for s0, s1 in spans if s1 - s0 >= 0.25]
    return [(p0, p1)]


def _add_courtyard_and_silk(fp: pcbnew.FOOTPRINT, w: float, h: float) -> None:
    # 1. Courtyard rectangle (F.CrtYd) + exact nominal SMD body outline on Fabrication layer (F.Fab, KLC F5.2)
    for layer, margin in ((pcbnew.F_CrtYd, 0.12), (pcbnew.F_Fab, 0.0)):
        hw, hh = w / 2.0 + margin, h / 2.0 + margin
        pts = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
        for i in range(4):
            seg = pcbnew.PCB_SHAPE(fp)
            seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
            seg.SetLayer(layer)
            seg.SetStart(pcbnew.VECTOR2I(_mm(pts[i][0]), _mm(pts[i][1])))
            seg.SetEnd(pcbnew.VECTOR2I(_mm(pts[(i + 1) % 4][0]), _mm(pts[(i + 1) % 4][1])))
            seg.SetWidth(_mm(0.10))
            fp.Add(seg)

    # 2. Clean outside-body silkscreen outline (0.12 mm stroke, 0.15 mm outside body, clipped >= 0.34 mm off pads;
    #    drop short cluttered fragments < 0.55 mm so outlines look like crisp pro corner ticks/side bars).
    pad_boxes: list[tuple[float, float, float, float]] = []
    pad_clr = 0.34
    for pad in fp.Pads():
        pos = pad.GetPosition()
        sz = pad.GetSize()
        px, py = pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y)
        sx, sy = pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y)
        pad_boxes.append((px - sx / 2.0 - pad_clr, px + sx / 2.0 + pad_clr, py - sy / 2.0 - pad_clr, py + sy / 2.0 + pad_clr))

    shw, shh = w / 2.0 + 0.15, h / 2.0 + 0.15
    spts = [(-shw, -shh), (shw, -shh), (shw, shh), (-shw, shh)]
    for i in range(4):
        p0, p1 = spts[i], spts[(i + 1) % 4]
        for c0, c1 in _clip_segment_from_boxes(p0, p1, pad_boxes):
            if abs(c1[0] - c0[0]) + abs(c1[1] - c0[1]) < 0.55:
                continue
            seg = pcbnew.PCB_SHAPE(fp)
            seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
            seg.SetLayer(pcbnew.F_SilkS)
            seg.SetStart(pcbnew.VECTOR2I(_mm(c0[0]), _mm(c0[1])))
            seg.SetEnd(pcbnew.VECTOR2I(_mm(c1[0]), _mm(c1[1])))
            seg.SetWidth(_mm(0.12))
            fp.Add(seg)


def _boxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return not (a[1] <= b[0] or a[0] >= b[1] or a[3] <= b[2] or a[2] >= b[3])


_DETACHED_SILK: list[object] = []


def _finalize_silkscreen_klc(board: pcbnew.BOARD, footprints: dict[str, pcbnew.FOOTPRINT], bw: float, bh: float) -> None:
    """Dense-board KLC F5.1 / Colorlight-style silkscreen DFM:
      1. Clip/remove silkscreen lines within 0.55 mm of PCB edge or touching any neighbor pad.
      2. Add compact filled Pin-1 dot (dia 0.30 mm, stroke 0.08 mm) hugging tightly (<= 0.90 mm) to Pad 1
         on polarized/indexed parts ONLY (U*, T*, K*, J*, Q*, D*, DZ*, LED* — never symmetric crystals/passives).
      3. Place compact 0.65 mm x 0.12 mm real KiCad fp.Reference() text using IPC-7351 2-direction orientation
         (0 deg bottom-reading + 90 deg right-reading) tightly hugging (<= 0.70 mm) its own component outline;
         never let labels drift away into unrelated board areas.
    """
    edge_min_x, edge_max_x = ORIGIN_X - bw / 2.0 + 0.58, ORIGIN_X + bw / 2.0 - 0.58
    edge_min_y, edge_max_y = ORIGIN_Y - bh / 2.0 + 0.58, ORIGIN_Y + bh / 2.0 - 0.58

    face_pads: dict[str, list[tuple[float, float, float, float]]] = {"top": [], "bottom": []}
    face_bodies: dict[str, list[tuple[float, float, float, float]]] = {"top": [], "bottom": []}
    fp_body_world: dict[str, tuple[float, float, float, float]] = {}

    for fp in board.GetFootprints():
        ref = fp.GetReference()
        for pad in fp.Pads():
            bb = pad.GetBoundingBox()
            pbox = (
                pcbnew.ToMM(bb.GetLeft()),
                pcbnew.ToMM(bb.GetRight()),
                pcbnew.ToMM(bb.GetTop()),
                pcbnew.ToMM(bb.GetBottom()),
            )
            if pad.IsOnLayer(pcbnew.F_Cu) or pad.GetDrillSize().x > 0:
                face_pads["top"].append(pbox)
            if pad.IsOnLayer(pcbnew.B_Cu) or pad.GetDrillSize().x > 0:
                face_pads["bottom"].append(pbox)

        if ref.startswith("MH"):
            continue
        side = "bottom" if fp.IsFlipped() else "top"
        fab_layer = pcbnew.B_Fab if fp.IsFlipped() else pcbnew.F_Fab
        xs: list[float] = []
        ys: list[float] = []
        for gi in fp.GraphicalItems():
            if gi.GetLayer() == fab_layer:
                s, e = gi.GetStart(), gi.GetEnd()
                xs.extend([pcbnew.ToMM(s.x), pcbnew.ToMM(e.x)])
                ys.extend([pcbnew.ToMM(s.y), pcbnew.ToMM(e.y)])
        if xs and ys:
            bbox = (min(xs), max(xs), min(ys), max(ys))
            fp_body_world[ref] = bbox
            face_bodies[side].append(bbox)

    # Clear any prior board-level silkscreen drawings so re-running silkscreen finalization is 100% idempotent
    for item in list(board.GetDrawings()):
        if item.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            _DETACHED_SILK.append(item)
            board.RemoveNative(item)

    # 1. Clean board-edge, pad-touching, and inter-footprint overlapping silkscreen segments
    face_silk_boxes: dict[str, list[tuple[float, float, float, float]]] = {"top": [], "bottom": []}
    for fp in board.GetFootprints():
        side = "bottom" if fp.IsFlipped() else "top"
        silk_layer = pcbnew.B_SilkS if fp.IsFlipped() else pcbnew.F_SilkS
        pad_infl = [(b[0] - 0.28, b[1] + 0.28, b[2] - 0.28, b[3] + 0.28) for b in face_pads[side]]
        other_silk_infl = [(b[0] - 0.16, b[1] + 0.16, b[2] - 0.16, b[3] + 0.16) for b in face_silk_boxes[side]]
        fp_kept_boxes: list[tuple[float, float, float, float]] = []
        to_remove = []
        for gi in list(fp.GraphicalItems()):
            if gi.GetLayer() != silk_layer:
                continue
            s, e = gi.GetStart(), gi.GetEnd()
            sx0, sy0, sx1, sy1 = pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)
            sb = (min(sx0, sx1) - 0.06, max(sx0, sx1) + 0.06, min(sy0, sy1) - 0.06, max(sy0, sy1) + 0.06)
            out_of_board = sb[0] < edge_min_x or sb[1] > edge_max_x or sb[2] < edge_min_y or sb[3] > edge_max_y
            hits_pad = any(_boxes_overlap(sb, pb) for pb in pad_infl)
            hits_other_silk = any(_boxes_overlap(sb, osb) for osb in other_silk_infl)
            if out_of_board or hits_pad or hits_other_silk:
                to_remove.append(gi)
            else:
                fp_kept_boxes.append(sb)
        for gi in to_remove:
            fp.Remove(gi)
        face_silk_boxes[side].extend(fp_kept_boxes)

    # 2. Compact, tight orientation dots (dia 0.30 mm, r = 0.15 mm) strictly hugging the physical package index mark
    #    (Pad 1 / A1 by default; Pad 3 GND chamfer for SK6805/WS2812 RGB LEDs so silkscreen matches physical notch 1:1!)
    polarized_prefixes = ("U", "T", "K", "J", "Q", "D", "LED")
    for ref, fp in sorted(footprints.items()):
        if not ref.startswith(polarized_prefixes):
            continue
        val_u = fp.GetValue().upper()
        index_pads = ("3",) if ("SK6805" in val_u or "WS2812" in val_u) else ("1", "A1")
        pad1 = next((p for p in fp.Pads() if p.GetNumber() in index_pads), None)
        if pad1 is None:
            continue
        side = "bottom" if fp.IsFlipped() else "top"
        silk_layer = pcbnew.B_SilkS if fp.IsFlipped() else pcbnew.F_SilkS
        bb1 = pad1.GetBoundingBox()
        p1x0, p1x1 = pcbnew.ToMM(bb1.GetLeft()), pcbnew.ToMM(bb1.GetRight())
        p1y0, p1y1 = pcbnew.ToMM(bb1.GetTop()), pcbnew.ToMM(bb1.GetBottom())
        p1x, p1y = (p1x0 + p1x1) / 2.0, (p1y0 + p1y1) / 2.0
        cx, cy = pcbnew.ToMM(fp.GetPosition().x), pcbnew.ToMM(fp.GetPosition().y)
        dx_out = 1.0 if p1x >= cx else -1.0
        dy_out = 1.0 if p1y >= cy else -1.0
        dot_r = 0.15  # 0.30 mm crisp dot
        pad_infl = [(b[0] - 0.26, b[1] + 0.26, b[2] - 0.26, b[3] + 0.26) for b in face_pads[side]]
        body_self = fp_body_world.get(ref)

        # Hug Pad 1's exact outer corner/edge tightly (fallback to 1.25 mm if dense cluster)
        dot_cands: list[tuple[float, float]] = []
        for gap in (0.45, 0.62, 0.80, 1.05, 1.25):
            ex = (p1x1 + gap) if dx_out > 0 else (p1x0 - gap)
            ey = (p1y1 + gap) if dy_out > 0 else (p1y0 - gap)
            dot_cands.extend(
                [
                    (ex, ey),
                    (ex, p1y),
                    (p1x, ey),
                    (p1x, (p1y0 - gap) if dy_out > 0 else (p1y1 + gap)),
                    ((p1x0 - gap) if dx_out > 0 else (p1x1 + gap), p1y),
                ]
            )
        chosen_dot = None
        for allow_inside_body in (False, True):
            for dx_c, dy_c in dot_cands:
                db = (dx_c - dot_r, dx_c + dot_r, dy_c - dot_r, dy_c + dot_r)
                if db[0] < edge_min_x + 0.05 or db[1] > edge_max_x - 0.05 or db[2] < edge_min_y + 0.05 or db[3] > edge_max_y - 0.05:
                    continue
                if any(_boxes_overlap(db, pb) for pb in pad_infl):
                    continue
                if any(_boxes_overlap(db, (sb[0] - 0.12, sb[1] + 0.12, sb[2] - 0.12, sb[3] + 0.12)) for sb in face_silk_boxes[side]):
                    continue
                if not allow_inside_body and body_self is not None and _boxes_overlap(db, body_self):
                    continue
                chosen_dot = (dx_c, dy_c)
                break
            if chosen_dot is not None:
                break

        if chosen_dot is not None:
            dot = pcbnew.PCB_SHAPE(board)
            dot.SetShape(pcbnew.SHAPE_T_CIRCLE)
            dot.SetLayer(silk_layer)
            dot.SetCenter(pcbnew.VECTOR2I(_mm(chosen_dot[0]), _mm(chosen_dot[1])))
            dot.SetEnd(pcbnew.VECTOR2I(_mm(chosen_dot[0] + dot_r), _mm(chosen_dot[1])))
            dot.SetWidth(_mm(0.08))
            dot.SetFilled(True)
            board.Add(dot)
            face_silk_boxes[side].append(
                (chosen_dot[0] - dot_r, chosen_dot[0] + dot_r, chosen_dot[1] - dot_r, chosen_dot[1] + dot_r)
            )

    # 2b. Crisp white pad-connecting silkscreen bars for 2-pad passives/diodes & 3-pad SOT-23s
    #     (0.12 mm stroke, >= 0.24 mm clear of every pad, >= 0.58 mm clear of board edge, zero silk overlap).
    def _add_silk_seg_clipped(
        p0: tuple[float, float],
        p1: tuple[float, float],
        side: str,
        silk_layer: int,
        min_len: float = 0.35,
    ) -> int:
        pad_obs = [(b[0] - 0.24, b[1] + 0.24, b[2] - 0.24, b[3] + 0.24) for b in face_pads[side]]
        silk_obs = [(b[0] - 0.14, b[1] + 0.14, b[2] - 0.14, b[3] + 0.14) for b in face_silk_boxes[side]]
        x0, y0 = p0
        x1, y1 = p1
        if abs(y0 - y1) < 1e-6:
            if y0 < edge_min_y or y0 > edge_max_y:
                return 0
            x0, x1 = max(edge_min_x, min(x0, x1)), min(edge_max_x, max(x0, x1))
            if x1 - x0 < min_len:
                return 0
            p0, p1 = (x0, y0), (x1, y0)
        elif abs(x0 - x1) < 1e-6:
            if x0 < edge_min_x or x0 > edge_max_x:
                return 0
            y0, y1 = max(edge_min_y, min(y0, y1)), min(edge_max_y, max(y0, y1))
            if y1 - y0 < min_len:
                return 0
            p0, p1 = (x0, y0), (x0, y1)
        else:
            return 0

        added = 0
        for c0, c1 in _clip_segment_from_boxes(p0, p1, pad_obs + silk_obs):
            if abs(c1[0] - c0[0]) + abs(c1[1] - c0[1]) < min_len:
                continue
            seg = pcbnew.PCB_SHAPE(board)
            seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
            seg.SetLayer(silk_layer)
            seg.SetStart(pcbnew.VECTOR2I(_mm(c0[0]), _mm(c0[1])))
            seg.SetEnd(pcbnew.VECTOR2I(_mm(c1[0]), _mm(c1[1])))
            seg.SetWidth(_mm(0.12))
            board.Add(seg)
            face_silk_boxes[side].append(
                (min(c0[0], c1[0]) - 0.06, max(c0[0], c1[0]) + 0.06, min(c0[1], c1[1]) - 0.06, max(c0[1], c1[1]) + 0.06)
            )
            added += 1
        return added

    passive_drawn = 0
    passive_total = 0
    for ref, fp in sorted(footprints.items()):
        if ref.startswith(("MH", "U", "J", "K", "T", "SW", "BZ", "LED", "Y")):
            continue
        smd_pads = [p for p in fp.Pads() if p.GetDrillSize().x == 0]
        side = "bottom" if fp.IsFlipped() else "top"
        silk_layer = pcbnew.B_SilkS if fp.IsFlipped() else pcbnew.F_SilkS

        if len(smd_pads) == 2:
            passive_total += 1
            p1, p2 = smd_pads[0], smd_pads[1]
            if p2.GetNumber() == "1":
                p1, p2 = p2, p1
            b1, b2 = p1.GetBoundingBox(), p2.GetBoundingBox()
            p1x0, p1x1, p1y0, p1y1 = pcbnew.ToMM(b1.GetLeft()), pcbnew.ToMM(b1.GetRight()), pcbnew.ToMM(b1.GetTop()), pcbnew.ToMM(b1.GetBottom())
            p2x0, p2x1, p2y0, p2y1 = pcbnew.ToMM(b2.GetLeft()), pcbnew.ToMM(b2.GetRight()), pcbnew.ToMM(b2.GetTop()), pcbnew.ToMM(b2.GetBottom())
            x1, y1 = (p1x0 + p1x1) / 2.0, (p1y0 + p1y1) / 2.0
            x2, y2 = (p2x0 + p2x1) / 2.0, (p2y0 + p2y1) / 2.0
            outer_count = 0
            center_count = 0
            if abs(x2 - x1) >= abs(y2 - y1):
                y_top = min(p1y0, p2y0) - 0.25
                y_bot = max(p1y1, p2y1) + 0.25
                # Inset rail endpoints slightly inside pad centers so adjacent end-to-end passives never visually merge
                inset = min(0.18, abs(x2 - x1) * 0.12)
                x_lo, x_hi = min(x1, x2) + inset, max(x1, x2) - inset
                outer_count += _add_silk_seg_clipped((x_lo, y_top), (x_hi, y_top), side, silk_layer, min_len=0.45)
                outer_count += _add_silk_seg_clipped((x_lo, y_bot), (x_hi, y_bot), side, silk_layer, min_len=0.45)
                if outer_count < 2:
                    y_mid = (min(p1y0, p2y0) + max(p1y1, p2y1)) / 2.0
                    gap_lo = min(p1x1, p2x1) + 0.23
                    gap_hi = max(p1x0, p2x0) - 0.23
                    if gap_hi - gap_lo >= 0.30:
                        center_count += _add_silk_seg_clipped((gap_lo, y_mid), (gap_hi, y_mid), side, silk_layer, min_len=0.30)
                if ref.startswith("D"):
                    xk = (p1x0 - 0.26) if x1 < x2 else (p1x1 + 0.26)
                    _add_silk_seg_clipped((xk, y_top), (xk, y_bot), side, silk_layer, min_len=0.45)
            else:
                x_l = min(p1x0, p2x0) - 0.25
                x_r = max(p1x1, p2x1) + 0.25
                inset = min(0.18, abs(y2 - y1) * 0.12)
                y_lo, y_hi = min(y1, y2) + inset, max(y1, y2) - inset
                outer_count += _add_silk_seg_clipped((x_l, y_lo), (x_l, y_hi), side, silk_layer, min_len=0.45)
                outer_count += _add_silk_seg_clipped((x_r, y_lo), (x_r, y_hi), side, silk_layer, min_len=0.45)
                if outer_count < 2:
                    x_mid = (min(p1x0, p2x0) + max(p1x1, p2x1)) / 2.0
                    gap_lo = min(p1y1, p2y1) + 0.23
                    gap_hi = max(p1y0, p2y0) - 0.23
                    if gap_hi - gap_lo >= 0.30:
                        center_count += _add_silk_seg_clipped((x_mid, gap_lo), (x_mid, gap_hi), side, silk_layer, min_len=0.30)
                if ref.startswith("D"):
                    yk = (p1y0 - 0.26) if y1 < y2 else (p1y1 + 0.26)
                    _add_silk_seg_clipped((x_l, yk), (x_r, yk), side, silk_layer, min_len=0.45)
            if outer_count + center_count > 0:
                passive_drawn += 1

        elif len(smd_pads) == 3:
            # Compact KLC SOT-23 side-rails strictly hugging the 2 body edges (no oversized loose outer boxes)
            bbs = [p.GetBoundingBox() for p in smd_pads]
            xs0 = [pcbnew.ToMM(b.GetLeft()) for b in bbs]
            xs1 = [pcbnew.ToMM(b.GetRight()) for b in bbs]
            ys0 = [pcbnew.ToMM(b.GetTop()) for b in bbs]
            ys1 = [pcbnew.ToMM(b.GetBottom()) for b in bbs]
            cx_s = (min(xs0) + max(xs1)) / 2.0
            cy_s = (min(ys0) + max(ys1)) / 2.0
            span_x = max(xs1) - min(xs0)
            span_y = max(ys1) - min(ys0)
            if span_x >= span_y:
                # Pads on left & right; draw crisp top & bottom horizontal body bars between the pad columns
                hx0, hx1 = cx_s - span_x * 0.26, cx_s + span_x * 0.26
                _add_silk_seg_clipped((hx0, min(ys0) - 0.16), (hx1, min(ys0) - 0.16), side, silk_layer, min_len=0.40)
                _add_silk_seg_clipped((hx0, max(ys1) + 0.16), (hx1, max(ys1) + 0.16), side, silk_layer, min_len=0.40)
            else:
                # Pads on top & bottom; draw crisp left & right vertical body bars between the pad rows
                hy0, hy1 = cy_s - span_y * 0.26, cy_s + span_y * 0.26
                _add_silk_seg_clipped((min(xs0) - 0.16, hy0), (min(xs0) - 0.16, hy1), side, silk_layer, min_len=0.40)
                _add_silk_seg_clipped((max(xs1) + 0.16, hy0), (max(xs1) + 0.16, hy1), side, silk_layer, min_len=0.40)

    print(f"Silkscreen passives connected: {passive_drawn}/{passive_total} 2-pad passives/diodes")

    # Collect via bounding boxes so RefDes labels strongly prefer clean dark-green solder mask over via rings
    via_boxes: list[tuple[float, float, float, float]] = []
    for trk in board.GetTracks():
        if trk.Type() == pcbnew.PCB_VIA_T:
            vp = trk.GetPosition()
            vr = pcbnew.ToMM(trk.GetWidth(pcbnew.F_Cu)) / 2.0 + 0.10
            vx, vy = pcbnew.ToMM(vp.x), pcbnew.ToMM(vp.y)
            via_boxes.append((vx - vr, vx + vr, vy - vr, vy + vr))

    # 3. Colorlight-style compact 2-direction (0 deg & 90 deg) tight RefDes placement (0.65 mm x 0.12 mm)
    #    Every label hugs strictly within 0.24..0.88 mm of its own component body and avoids via rings where possible.
    def _ref_priority(r: str) -> tuple[int, str]:
        if r.startswith(("U", "J", "K", "T", "LED", "SW", "BZ", "D", "Q", "F", "L", "Y")):
            return (0, r)
        return (1, r)

    for ref in sorted(footprints.keys(), key=_ref_priority):
        fp = footprints[ref]
        ref_txt = fp.Reference()
        side = "bottom" if fp.IsFlipped() else "top"
        silk_layer = pcbnew.B_SilkS if fp.IsFlipped() else pcbnew.F_SilkS
        ref_txt.SetLayer(silk_layer)
        txt_h = 0.65
        ref_txt.SetTextSize(pcbnew.VECTOR2I(_mm(txt_h), _mm(txt_h)))
        ref_txt.SetTextThickness(_mm(0.12))
        ref_txt.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
        ref_txt.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
        ref_txt.SetMirrored(fp.IsFlipped())

        b = fp_body_world.get(ref)
        if b is None:
            ref_txt.SetVisible(False)
            continue
        bx0, bx1, by0, by1 = b
        cx, cy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
        pad_infl = [(p[0] - 0.25, p[1] + 0.25, p[2] - 0.25, p[3] + 0.25) for p in face_pads[side]]
        silk_infl = [(s[0] - 0.13, s[1] + 0.13, s[2] - 0.13, s[3] + 0.13) for s in face_silk_boxes[side]]

        long_dim = max(0.95, len(ref) * txt_h * 0.88 + 0.22)
        short_dim = txt_h + 0.26

        # Try tight offsets (0.24, 0.44, 0.66, 0.88 mm) in BOTH 0 deg (horizontal) and 90 deg (vertical right-reading)
        cands: list[tuple[float, float, float, float, float]] = []
        for off in (0.24, 0.44, 0.66, 0.88):
            tw0, th0 = long_dim, short_dim
            cands.extend(
                [
                    (cx, by0 - th0 / 2.0 - off, 0.0, tw0, th0),
                    (cx, by1 + th0 / 2.0 + off, 0.0, tw0, th0),
                    (bx1 + tw0 / 2.0 + off, cy, 0.0, tw0, th0),
                    (bx0 - tw0 / 2.0 - off, cy, 0.0, tw0, th0),
                    (bx0 + tw0 / 2.0, by0 - th0 / 2.0 - off, 0.0, tw0, th0),
                    (bx1 - tw0 / 2.0, by0 - th0 / 2.0 - off, 0.0, tw0, th0),
                    (bx0 + tw0 / 2.0, by1 + th0 / 2.0 + off, 0.0, tw0, th0),
                    (bx1 - tw0 / 2.0, by1 + th0 / 2.0 + off, 0.0, tw0, th0),
                ]
            )
            tw9, th9 = short_dim, long_dim
            cands.extend(
                [
                    (bx1 + tw9 / 2.0 + off, cy, 90.0, tw9, th9),
                    (bx0 - tw9 / 2.0 - off, cy, 90.0, tw9, th9),
                    (bx1 + tw9 / 2.0 + off, by0 + th9 / 2.0, 90.0, tw9, th9),
                    (bx1 + tw9 / 2.0 + off, by1 - th9 / 2.0, 90.0, tw9, th9),
                    (bx0 - tw9 / 2.0 - off, by0 + th9 / 2.0, 90.0, tw9, th9),
                    (bx0 - tw9 / 2.0 - off, by1 - th9 / 2.0, 90.0, tw9, th9),
                ]
            )

        chosen_lbl = None
        for avoid_vias in (True, False):
            for lx, ly, ang, tw, th in cands:
                tb = (lx - tw / 2.0, lx + tw / 2.0, ly - th / 2.0, ly + th / 2.0)
                if tb[0] < edge_min_x or tb[1] > edge_max_x or tb[2] < edge_min_y or tb[3] > edge_max_y:
                    continue
                if any(_boxes_overlap(tb, pb) for pb in pad_infl):
                    continue
                if any(_boxes_overlap(tb, sb) for sb in silk_infl):
                    continue
                if any(_boxes_overlap(tb, ob) for ob in face_bodies[side]):
                    continue
                if avoid_vias and any(_boxes_overlap(tb, vb) for vb in via_boxes):
                    continue
                chosen_lbl = (lx, ly, ang, tb)
                break
            if chosen_lbl is not None:
                break

        if chosen_lbl is not None:
            ref_txt.SetPosition(pcbnew.VECTOR2I(_mm(chosen_lbl[0]), _mm(chosen_lbl[1])))
            ref_txt.SetTextAngleDegrees(chosen_lbl[2])
            ref_txt.SetVisible(True)
            face_silk_boxes[side].append(chosen_lbl[3])
        else:
            ref_txt.SetVisible(False)


def build_footprint(board: pcbnew.BOARD, ref: str, value: str, fp_name: str, pin_nums: list[str]) -> tuple[pcbnew.FOOTPRINT, float, float]:
    """Create datasheet-accurate footprint and return (footprint, courtyard_w_mm, courtyard_h_mm)."""
    fp = pcbnew.FOOTPRINT(board)
    safe_fp = "".join(c if c.isalnum() or c in "_-" else "_" for c in f"{fp_name}_{ref}")
    fp.SetFPID(pcbnew.LIB_ID("safebridge", safe_fp))
    fp.SetReference(ref)
    fp.SetValue(value)
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)

    w, h = 2.0, 1.4

    if "ESP32-S3-MINI-1" in fp_name:
        # Load the REAL official KiCad 10 73-pad (65-pin) ESP32-S2-MINI-1 footprint — mechanically identical 15.4x20.5mm
        # LGA land pattern to ESP32-S3-MINI-1 (Espressif Datasheet v1.7 & KiCad footprints MR !2851) so EVERY physical
        # LGA pad (unused GPIOs + 9-pad central thermal GND array) is enforced in DRC & fastroute!
        stock_fp = pcbnew.FootprintLoad("/usr/share/kicad/footprints/RF_Module.pretty", "ESP32-S2-MINI-1")
        assert stock_fp is not None, "Missing official KiCad 10 RF_Module.pretty/ESP32-S2-MINI-1.kicad_mod"
        stock_fp.SetReference(ref)
        stock_fp.SetValue(value)
        stock_fp.Reference().SetVisible(False)
        stock_fp.Value().SetVisible(False)
        for z in list(stock_fp.Zones()):
            stock_fp.Remove(z)
        for gi in list(stock_fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_CrtYd, pcbnew.F_Fab):
                stock_fp.Remove(gi)
        # Module body spans X: -7.7..+7.7, Y: -9.75..+10.25 (antenna at -9.75..-5.25, LGA pins at -4.45..+9.55)
        for layer, pad_m in ((pcbnew.F_Fab, 0.0), (pcbnew.F_CrtYd, 0.20)):
            x0, x1 = -7.7 - pad_m, 7.7 + pad_m
            y0, y1 = -9.75 - pad_m, 10.25 + pad_m
            pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            for i in range(4):
                seg = pcbnew.PCB_SHAPE(stock_fp)
                seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
                seg.SetLayer(layer)
                seg.SetStart(pcbnew.VECTOR2I(_mm(pts[i][0]), _mm(pts[i][1])))
                seg.SetEnd(pcbnew.VECTOR2I(_mm(pts[(i + 1) % 4][0]), _mm(pts[(i + 1) % 4][1])))
                seg.SetWidth(_mm(0.10))
                stock_fp.Add(seg)
        for (sx0, sy0), (sx1, sy1) in (
            ((-7.85, -9.90), (7.85, -9.90)),
            ((-7.85, -9.90), (-7.85, -5.20)),
            ((7.85, -9.90), (7.85, -5.20)),
        ):
            seg = pcbnew.PCB_SHAPE(stock_fp)
            seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
            seg.SetLayer(pcbnew.F_SilkS)
            seg.SetStart(pcbnew.VECTOR2I(_mm(sx0), _mm(sy0)))
            seg.SetEnd(pcbnew.VECTOR2I(_mm(sx1), _mm(sy1)))
            seg.SetWidth(_mm(0.12))
            stock_fp.Add(seg)
        board.Add(stock_fp)
        return stock_fp, 15.8, 20.4

    if "Tag-Connect_TC2030" in fp_name:
        stock_fp = pcbnew.FootprintLoad(
            "/usr/share/kicad/footprints/Connector.pretty",
            "Tag-Connect_TC2030-IDC-NL_2x03_P1.27mm_Vertical",
        )
        assert stock_fp is not None, "Missing KiCad 10 Connector.pretty/Tag-Connect_TC2030-IDC-NL_2x03_P1.27mm_Vertical"
        stock_fp.SetReference(ref)
        stock_fp.SetValue(value)
        stock_fp.Reference().SetVisible(False)
        stock_fp.Value().SetVisible(False)
        for gi in list(stock_fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_CrtYd, pcbnew.F_Fab):
                stock_fp.Remove(gi)
        _add_courtyard_and_silk(stock_fp, 6.2, 3.2)
        board.Add(stock_fp)
        return stock_fp, 6.6, 3.6

    if "ESP32-C6-MINI-1" in fp_name:
        # Load the REAL official KiCad 10 61-pad (53-pin) ESP32-C6-MINI-1 footprint so EVERY physical LGA pad
        # (including unused GPIOs, NC pins, and 9-pad central thermal GND array) is enforced in DRC & fastroute!
        stock_fp = pcbnew.FootprintLoad("/usr/share/kicad/footprints/RF_Module.pretty", "ESP32-C6-MINI-1")
        assert stock_fp is not None, "Missing official KiCad 10 RF_Module.pretty/ESP32-C6-MINI-1.kicad_mod"
        stock_fp.SetReference(ref)
        stock_fp.SetValue(value)
        stock_fp.Reference().SetVisible(False)
        stock_fp.Value().SetVisible(False)
        # Remove stock courtyard/zone overhangs outside the 13.2x16.6mm module envelope so DRC stays strictly scoped
        for z in list(stock_fp.Zones()):
            stock_fp.Remove(z)
        # Replace stock silkscreen/fab/courtyard with clean module-body F.Fab + F.CrtYd + pad-free F.SilkS
        for gi in list(stock_fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_CrtYd, pcbnew.F_Fab):
                stock_fp.Remove(gi)
        # Module body spans X: -6.6..+6.6, Y: -11.3..+5.3 (antenna at -11.3..-5.6, LGA pins at -4.9..+4.9)
        for layer, pad_m in ((pcbnew.F_Fab, 0.0), (pcbnew.F_CrtYd, 0.20)):
            x0, x1 = -6.6 - pad_m, 6.6 + pad_m
            y0, y1 = -11.3 - pad_m, 5.3 + pad_m
            pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            for i in range(4):
                seg = pcbnew.PCB_SHAPE(stock_fp)
                seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
                seg.SetLayer(layer)
                seg.SetStart(pcbnew.VECTOR2I(_mm(pts[i][0]), _mm(pts[i][1])))
                seg.SetEnd(pcbnew.VECTOR2I(_mm(pts[(i + 1) % 4][0]), _mm(pts[(i + 1) % 4][1])))
                seg.SetWidth(_mm(0.10))
                stock_fp.Add(seg)
        # Clean outside-body silkscreen around antenna/top edges strictly clear of LGA pads (y <= -5.5)
        for (sx0, sy0), (sx1, sy1) in (
            ((-6.75, -11.45), (6.75, -11.45)),
            ((-6.75, -11.45), (-6.75, -5.60)),
            ((6.75, -11.45), (6.75, -5.60)),
        ):
            seg = pcbnew.PCB_SHAPE(stock_fp)
            seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
            seg.SetLayer(pcbnew.F_SilkS)
            seg.SetStart(pcbnew.VECTOR2I(_mm(sx0), _mm(sy0)))
            seg.SetEnd(pcbnew.VECTOR2I(_mm(sx1), _mm(sy1)))
            seg.SetWidth(_mm(0.12))
            stock_fp.Add(seg)
        board.Add(stock_fp)
        return stock_fp, 13.6, 17.0

    if "G6K-2F-Y" in fp_name:
        # Load REAL official KiCad 10 Omron G6K-2F-Y datasheet land pattern (A1/A2, 11/12/14, 21/22/24)
        stock_fp = pcbnew.FootprintLoad("/usr/share/kicad/footprints/Relay_SMD.pretty", "Relay_DPDT_Omron_G6K-2F-Y")
        assert stock_fp is not None, "Missing KiCad 10 Relay_DPDT_Omron_G6K-2F-Y"
        stock_fp.SetReference(ref)
        stock_fp.SetValue(value)
        stock_fp.Reference().SetVisible(False)
        stock_fp.Value().SetVisible(False)
        for gi in list(stock_fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_CrtYd, pcbnew.F_Fab):
                stock_fp.Remove(gi)
        _add_courtyard_and_silk(stock_fp, 8.8, 10.0)
        board.Add(stock_fp)
        return stock_fp, 9.2, 10.4

    if "USB_C" in fp_name:
        # Load REAL official KiCad 10 16-pad + 4-shell-anchor HRO TYPE-C-31-M-12 footprint!
        stock_fp = pcbnew.FootprintLoad(
            "/usr/share/kicad/footprints/Connector_USB.pretty",
            "USB_C_Receptacle_HRO_TYPE-C-31-M-12",
        )
        assert stock_fp is not None, "Missing KiCad 10 USB_C_Receptacle_HRO_TYPE-C-31-M-12"
        stock_fp.SetReference(ref)
        stock_fp.SetValue(value)
        stock_fp.Reference().SetVisible(False)
        stock_fp.Value().SetVisible(False)
        for gi in list(stock_fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_CrtYd, pcbnew.F_Fab):
                stock_fp.Remove(gi)
        _add_courtyard_and_silk(stock_fp, 9.04, 8.2)
        board.Add(stock_fp)
        return stock_fp, 9.44, 8.6

    if "D_SMC" in fp_name:
        stock_fp = pcbnew.FootprintLoad("/usr/share/kicad/footprints/Diode_SMD.pretty", "D_SMC")
        assert stock_fp is not None, "Missing KiCad 10 Diode_SMD.pretty/D_SMC"
        stock_fp.SetReference(ref)
        stock_fp.SetValue(value)
        stock_fp.Reference().SetVisible(False)
        stock_fp.Value().SetVisible(False)
        for gi in list(stock_fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_CrtYd, pcbnew.F_Fab):
                stock_fp.Remove(gi)
        _add_courtyard_and_silk(stock_fp, 7.2, 6.2)
        board.Add(stock_fp)
        return stock_fp, 10.6, 6.6

    if "TS-1187A" in fp_name:
        stock_fp = pcbnew.FootprintLoad(
            "/usr/share/kicad/footprints/Button_Switch_SMD.pretty",
            "SW_Push_1P1T_XKB_TS-1187A",
        )
        assert stock_fp is not None, "Missing KiCad 10 Button_Switch_SMD.pretty/SW_Push_1P1T_XKB_TS-1187A"
        stock_fp.SetReference(ref)
        stock_fp.SetValue(value)
        stock_fp.Reference().SetVisible(False)
        stock_fp.Value().SetVisible(False)
        for gi in list(stock_fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_CrtYd, pcbnew.F_Fab):
                stock_fp.Remove(gi)
        _add_courtyard_and_silk(stock_fp, 6.9, 5.1)
        board.Add(stock_fp)
        return stock_fp, 7.3, 5.5

    if "MSOP-10" in fp_name:
        stock_fp = pcbnew.FootprintLoad(
            "/usr/share/kicad/footprints/Package_SO.pretty",
            "MSOP-10_3x3mm_P0.5mm",
        )
        assert stock_fp is not None, "Missing KiCad 10 Package_SO.pretty/MSOP-10_3x3mm_P0.5mm"
        stock_fp.SetReference(ref)
        stock_fp.SetValue(value)
        stock_fp.Reference().SetVisible(False)
        stock_fp.Value().SetVisible(False)
        for gi in list(stock_fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_CrtYd, pcbnew.F_Fab):
                stock_fp.Remove(gi)
        _add_courtyard_and_silk(stock_fp, 5.8, 3.4)
        board.Add(stock_fp)
        return stock_fp, 6.2, 3.8

    if "JST_SH_SM06B" in fp_name:
        stock_fp = pcbnew.FootprintLoad(
            "/usr/share/kicad/footprints/Connector_JST.pretty",
            "JST_SH_SM06B-SRSS-TB_1x06-1MP_P1.00mm_Horizontal",
        )
        assert stock_fp is not None, "Missing KiCad 10 Connector_JST.pretty/JST_SH_SM06B-SRSS-TB_1x06-1MP_P1.00mm_Horizontal"
        stock_fp.SetReference(ref)
        stock_fp.SetValue(value)
        stock_fp.Reference().SetVisible(False)
        stock_fp.Value().SetVisible(False)
        for gi in list(stock_fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_CrtYd, pcbnew.F_Fab):
                stock_fp.Remove(gi)
        _add_courtyard_and_silk(stock_fp, 8.6, 5.2)
        board.Add(stock_fp)
        return stock_fp, 9.0, 5.6

    if "SOIC-8_5.3x5.3mm" in fp_name:
        stock_fp = pcbnew.FootprintLoad(
            "/usr/share/kicad/footprints/Package_SO.pretty",
            "SOIC-8_5.3x5.3mm_P1.27mm",
        )
        assert stock_fp is not None, "Missing KiCad 10 Package_SO.pretty/SOIC-8_5.3x5.3mm_P1.27mm"
        stock_fp.SetReference(ref)
        stock_fp.SetValue(value)
        stock_fp.Reference().SetVisible(False)
        stock_fp.Value().SetVisible(False)
        for gi in list(stock_fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_CrtYd, pcbnew.F_Fab):
                stock_fp.Remove(gi)
        _add_courtyard_and_silk(stock_fp, 8.6, 5.6)
        board.Add(stock_fp)
        return stock_fp, 9.0, 6.0

    if "WSON-8" in fp_name:
        stock_fp = pcbnew.FootprintLoad(
            "/usr/share/kicad/footprints/Package_SON.pretty",
            "WSON-8-1EP_8x6mm_P1.27mm_EP3.4x4.3mm",
        )
        assert stock_fp is not None, "Missing KiCad 10 Package_SON.pretty/WSON-8-1EP_8x6mm_P1.27mm_EP3.4x4.3mm"
        stock_fp.SetReference(ref)
        stock_fp.SetValue(value)
        stock_fp.Reference().SetVisible(False)
        stock_fp.Value().SetVisible(False)
        for gi in list(stock_fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_CrtYd, pcbnew.F_Fab):
                stock_fp.Remove(gi)
        _add_courtyard_and_silk(stock_fp, 8.4, 6.4)
        board.Add(stock_fp)
        return stock_fp, 8.8, 6.8

    if "LQFP-100" in fp_name:
        w, h = 16.4, 16.4
        pitch, offset = 0.5, 7.75
        for i in range(25):
            d = (i - 12) * pitch
            _add_smd_pad(fp, str(1 + i), -offset, d, 1.10, 0.25)
            _add_smd_pad(fp, str(26 + i), d, offset, 0.25, 1.10)
            _add_smd_pad(fp, str(51 + i), offset, -d, 1.10, 0.25)
            _add_smd_pad(fp, str(76 + i), -d, -offset, 0.25, 1.10)

    # Keep VQFN-24 (U6 LAN8742AI) intact above SOIC-16W
    elif "VQFN-24" in fp_name:
        w, h = 4.6, 4.6
        pitch, off = 0.5, 2.0
        for i in range(6):
            d = (i - 2.5) * pitch
            _add_smd_pad(fp, str(1 + i), -off, d, 0.68, 0.24)
            _add_smd_pad(fp, str(7 + i), d, off, 0.24, 0.68)
            _add_smd_pad(fp, str(13 + i), off, -d, 0.68, 0.24)
            _add_smd_pad(fp, str(19 + i), -d, -off, 0.24, 0.68)
        _add_smd_pad(fp, "25", 0.0, 0.0, 1.8, 1.8)

    elif "SOIC-16W" in fp_name:
        # Emit ALL 16 physical pads (never omit NC pads!)
        w, h = 12.7, 9.4
        for i in range(8):
            px = (i - 3.5) * 1.27
            _add_smd_pad(fp, str(1 + i), px, 4.4, 0.65, 1.5)
            _add_smd_pad(fp, str(16 - i), px, -4.4, 0.65, 1.5)

    elif "VSON-10" in fp_name:
        w, h = 3.4, 3.4
        for i in range(5):
            py = (i - 2) * 0.5
            _add_smd_pad(fp, str(1 + i), -1.45, py, 0.68, 0.24)
            _add_smd_pad(fp, str(10 - i), 1.45, py, 0.68, 0.24)

    elif "WSON-8" in fp_name:
        # Winbond W25Q256JVEIQ WSON-8 (8.0 x 6.0 mm, P=1.27 mm, central exposed thermal pad 4.3 x 3.4 mm)
        w, h = 8.4, 6.4
        for i in range(4):
            px = (i - 1.5) * 1.27
            _add_smd_pad(fp, str(1 + i), px, 2.85, 0.55, 0.90)
            _add_smd_pad(fp, str(8 - i), px, -2.85, 0.55, 0.90)
        if "9" in pin_nums:
            _add_smd_pad(fp, "9", 0.0, 0.0, 3.6, 2.8)

    elif "SOIC-8" in fp_name or "HSOIC-8" in fp_name or "MSOP-8" in fp_name:
        # Emit ALL 8 physical pads on every SOIC-8 / HSOIC-8 / MSOP-8 package!
        pitch = 0.65 if "MSOP" in fp_name else 1.27
        row_y = 2.4 if "MSOP" in fp_name else 2.7
        pad_w = 0.32 if "MSOP" in fp_name else 0.65
        w, h = (4.0, 5.4) if "MSOP" in fp_name else (5.4, 6.2)
        for i in range(4):
            px = (i - 1.5) * pitch
            _add_smd_pad(fp, str(1 + i), px, row_y, pad_w, 1.3)
            _add_smd_pad(fp, str(8 - i), px, -row_y, pad_w, 1.3)
        if "9" in pin_nums:
            _add_smd_pad(fp, "9", 0.0, 0.0, 2.0, 2.0)

    elif "J1962_Male_16P" in fp_name:
        w, h = 29.2, 5.0
        for i in range(8):
            px = (i - 3.5) * 4.0
            _add_tht_pad(fp, str(1 + i), px, -1.6, 1.45, 0.9)
            _add_tht_pad(fp, str(9 + i), px, 1.6, 1.45, 0.9)

    elif "DO-218AB" in fp_name:
        w, h = 10.2, 5.6
        _add_smd_pad(fp, "1", -4.0, 0.0, 2.0, 3.8)
        _add_smd_pad(fp, "2", 3.4, 0.0, 3.0, 4.4)

    elif "SOT-23-6" in fp_name:
        w, h = 3.2, 3.0
        for i, pnum in enumerate(["1", "2", "3"]):
            _add_smd_pad(fp, pnum, (i - 1) * 0.95, 1.2, 0.55, 0.85)
        for i, pnum in enumerate(["6", "5", "4"]):
            _add_smd_pad(fp, pnum, (i - 1) * 0.95, -1.2, 0.55, 0.85)

    elif "SOT-23-5" in fp_name:
        w, h = 3.2, 3.0
        for i, pnum in enumerate(["1", "2", "3"]):
            _add_smd_pad(fp, pnum, (i - 1) * 0.95, 1.2, 0.55, 0.85)
        _add_smd_pad(fp, "4", 0.95, -1.2, 0.55, 0.85)
        _add_smd_pad(fp, "5", -0.95, -1.2, 0.55, 0.85)

    elif "SOT-23" in fp_name:
        w, h = 3.1, 2.95
        _add_smd_pad(fp, "1", -0.95, 1.0, 0.6, 0.85)
        _add_smd_pad(fp, "2", 0.95, 1.0, 0.6, 0.85)
        _add_smd_pad(fp, "3", 0.0, -1.0, 0.6, 0.85)

    elif "TestPoint_Strip_5P" in fp_name:
        w, h = 6.8, 1.8
        for i in range(5):
            _add_smd_pad(fp, str(1 + i), (i - 2) * 1.27, 0.0, 0.85, 0.85)

    elif "Tag-Connect" in fp_name:
        w, h = 5.0, 3.0
        for i in range(3):
            _add_smd_pad(fp, str(1 + i), (i - 1) * 1.27, -0.635, 0.76, 0.76)
            _add_smd_pad(fp, str(6 - i), (i - 1) * 1.27, 0.635, 0.76, 0.76)

    elif "Crystal_SMD_3225" in fp_name:
        w, h = 3.4, 2.7
        _add_smd_pad(fp, "1", -1.1, 0.8, 0.95, 0.75)
        _add_smd_pad(fp, "2", 1.1, 0.8, 0.95, 0.75)
        _add_smd_pad(fp, "3", 1.1, -0.8, 0.95, 0.75)
        _add_smd_pad(fp, "4", -1.1, -0.8, 0.95, 0.75)

    elif "CP_SMD_8x10mm" in fp_name:
        w, h = 8.4, 8.4
        _add_smd_pad(fp, "1", -3.1, 0.0, 2.2, 1.8)
        _add_smd_pad(fp, "2", 3.1, 0.0, 2.2, 1.8)

    elif "Inductor_7x7" in fp_name:
        w, h = 7.0, 7.0
        _add_smd_pad(fp, "1", -2.7, 0.0, 1.5, 3.2)
        _add_smd_pad(fp, "2", 2.7, 0.0, 1.5, 3.2)

    elif "Inductor_4x4" in fp_name:
        w, h = 4.2, 4.2
        _add_smd_pad(fp, "1", -1.55, 0.0, 1.2, 3.4)
        _add_smd_pad(fp, "2", 1.55, 0.0, 1.2, 3.4)

    elif "SK6805" in fp_name:
        w, h = 2.4, 2.4
        _add_smd_pad(fp, "1", -0.85, -0.55, 0.70, 0.65)
        _add_smd_pad(fp, "2", -0.85, 0.55, 0.70, 0.65)
        _add_smd_pad(fp, "3", 0.85, 0.55, 0.70, 0.65)
        _add_smd_pad(fp, "4", 0.85, -0.55, 0.70, 0.65)

    elif "Fuse_1812" in fp_name or "SMA" in fp_name or "Buzzer_5x5" in fp_name or "SW_SMD" in fp_name:
        w, h = (5.0, 5.0) if ("Buzzer" in fp_name or "SW" in fp_name) else (4.8, 3.0)
        dx = 1.9 if w >= 5.0 else 1.75
        _add_smd_pad(fp, "1", -dx, 0.0, 1.15, 1.9)
        _add_smd_pad(fp, "2", dx, 0.0, 1.15, 1.9)

    else:
        if "SOD-123" in fp_name:
            w, h, dx, sx, sy = 3.75, 1.45, 1.45, 0.85, 1.05
        elif "1210" in fp_name:
            w, h, dx, sx, sy = 3.75, 2.75, 1.45, 1.10, 2.50
        elif "1206" in fp_name:
            w, h, dx, sx, sy = 3.95, 1.80, 1.45, 1.05, 1.60
        elif "0805" in fp_name:
            w, h, dx, sx, sy = 2.85, 1.50, 0.95, 0.95, 1.30
        elif "0603" in fp_name:
            w, h, dx, sx, sy = 2.30, 1.05, 0.8, 0.68, 0.85
        else:
            w, h, dx, sx, sy = 1.65, 0.85, 0.50, 0.52, 0.58
        _add_smd_pad(fp, "1", -dx, 0.0, sx, sy)
        _add_smd_pad(fp, "2", dx, 0.0, sx, sy)

    _add_courtyard_and_silk(fp, w, h)
    board.Add(fp)
    return fp, w + 0.28, h + 0.28


def add_rounded_outline(board: pcbnew.BOARD, w: float, h: float, r: float) -> None:
    hw, hh = w / 2.0, h / 2.0
    edges = [
        ((-hw + r, -hh), (hw - r, -hh)),
        ((hw, -hh + r), (hw, hh - r)),
        ((hw - r, hh), (-hw + r, hh)),
        ((-hw, hh - r), (-hw, -hh + r)),
    ]
    for (x0, y0), (x1, y1) in edges:
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetStart(_pt(x0, y0))
        seg.SetEnd(_pt(x1, y1))
        seg.SetWidth(_mm(0.15))
        board.Add(seg)

    arcs = [
        ((hw - r, -hh), (hw - r + r * 0.70710678, -hh + r - r * 0.70710678), (hw, -hh + r)),
        ((hw, hh - r), (hw - r + r * 0.70710678, hh - r + r * 0.70710678), (hw - r, hh)),
        ((-hw + r, hh), (-hw + r - r * 0.70710678, hh - r + r * 0.70710678), (-hw, hh - r)),
        ((-hw, -hh + r), (-hw + r - r * 0.70710678, -hh + r - r * 0.70710678), (-hw + r, -hh)),
    ]
    for (x0, y0), (xm, ym), (x1, y1) in arcs:
        arc = pcbnew.PCB_SHAPE(board)
        arc.SetShape(pcbnew.SHAPE_T_ARC)
        arc.SetLayer(pcbnew.Edge_Cuts)
        arc.SetArcGeometry(_pt(x0, y0), _pt(xm, ym), _pt(x1, y1))
        arc.SetWidth(_mm(0.15))
        board.Add(arc)


def add_zone(
    board: pcbnew.BOARD,
    layer: int,
    net: pcbnew.NETINFO_ITEM | None,
    poly_rel: list[tuple[float, float]],
    *,
    is_keepout: bool = False,
    clearance_mm: float = 0.25,
) -> pcbnew.ZONE:
    z = pcbnew.ZONE(board)
    if is_keepout:
        lset = pcbnew.LSET()
        for lyr in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
            lset.AddLayer(lyr)
        z.SetLayerSet(lset)
        z.SetIsRuleArea(True)
        z.SetDoNotAllowZoneFills(True)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowPads(False)
    else:
        z.SetLayer(layer)
        assert net is not None
        z.SetNet(net)
        z.SetLocalClearance(_mm(clearance_mm))
        z.SetMinThickness(_mm(0.15))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    outline = z.Outline()
    outline.NewOutline()
    for x, y in poly_rel:
        outline.Append(_mm(ORIGIN_X + x), _mm(ORIGIN_Y + y))
    board.Add(z)
    return z


def main() -> int:
    zones = yaml.safe_load(ZONES_PATH.read_text(encoding="utf-8"))
    net_summary = json.loads((BUILD_DIR / "net_summary.json").read_text(encoding="utf-8"))

    bw = float(zones["board"]["width_mm"])
    bh = float(zones["board"]["height_mm"])
    br = float(zones["board"]["corner_radius_mm"])

    pcb_path = BUILD_DIR / "safebridge.kicad_pcb"
    if "--silk-only" in sys.argv:
        assert pcb_path.is_file(), f"Missing {pcb_path}; run full build_pcb.py first"
        board = pcbnew.LoadBoard(str(pcb_path))
        fps = {fp.GetReference(): fp for fp in board.GetFootprints()}
        _finalize_silkscreen_klc(board, fps, bw, bh)
        board.Save(str(pcb_path))
        print(f"Refreshed silkscreen in-place on {pcb_path} (0 copper/placement changes)")
        return 0

    dru_dst = BUILD_DIR / "safebridge.kicad_dru"
    dsn_path = BUILD_DIR / "safebridge.dsn"
    ses_path = BUILD_DIR / "safebridge.ses"

    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)

    # Set strict JLCPCB 4-layer + automotive 60 V NetClass rules so Specctra DSN exports them directly to FreeRouting
    ds = board.GetDesignSettings()
    ds.SetCopperLayerCount(4)
    ds.m_TrackMinWidth = _mm(0.127)
    ds.m_ViasMinSize = _mm(0.45)
    ds.m_ViasMinDrill = _mm(0.25)
    ds.m_HoleClearance = _mm(0.22)  # JLCPCB 4-layer hole-to-copper capability is 0.20mm; 0.22mm matches 0.45/0.25 via + 0.13mm clearance
    ds.m_CopperEdgeClearance = _mm(0.45)

    default_nc = ds.m_NetSettings.GetDefaultNetclass()
    default_nc.SetTrackWidth(_mm(0.132))
    default_nc.SetClearance(_mm(0.13))
    default_nc.SetViaDiameter(_mm(0.45))
    default_nc.SetViaDrill(_mm(0.25))

    add_rounded_outline(board, bw, bh, br)
    mh_pts: list[tuple[float, float, float]] = []
    for mh in zones["mounting_holes"]["positions_mm"]:
        fp_mh = pcbnew.FOOTPRINT(board)
        fp_mh.SetFPID(pcbnew.LIB_ID("safebridge", "M2_5_Mount"))
        fp_mh.SetReference(mh["id"])
        fp_mh.SetValue("M2.5_Mount")
        fp_mh.Reference().SetVisible(False)
        fp_mh.Value().SetVisible(False)
        hole_d = float(zones["mounting_holes"]["hole_dia_mm"])
        _add_tht_pad(fp_mh, "1", 0.0, 0.0, hole_d, hole_d, npth=True)
        fp_mh.SetPosition(_pt(mh["x"], mh["y"]))
        board.Add(fp_mh)
        mh_pts.append((float(mh["x"]), float(mh["y"]), float(zones["mounting_holes"]["keepout_dia_mm"]) / 2.0))

    net_objs: dict[str, pcbnew.NETINFO_ITEM] = {}
    for net_name in sorted(net_summary["nets"].keys()):
        ni = pcbnew.NETINFO_ITEM(board, net_name)
        board.Add(ni)
        net_objs[net_name] = ni

    ref_pins: dict[str, set[str]] = {}
    pin_to_net: dict[tuple[str, str], str] = {}
    for net_name, pin_list in net_summary["nets"].items():
        for entry in pin_list:
            r, p = entry.split(".", 1)
            ref_pins.setdefault(r, set()).add(p)
            pin_to_net[(r, p)] = net_name

    bom_rows: dict[str, dict[str, str]] = {}
    with (BUILD_DIR / "bom.csv").open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            bom_rows[row["Ref"]] = row

    anchors: dict[str, dict] = {}
    anchors.update(zones["mechanical_anchors"])
    anchors.update(zones["functional_zones"])

    keepout_rects = [(k["xmin_mm"], k["xmax_mm"], k["ymin_mm"], k["ymax_mm"]) for k in zones["keepouts"]]
    placed_boxes: dict[str, list[tuple[float, float, float, float]]] = {"top": [], "bottom": []}
    placed_pos: dict[str, tuple[float, float, str]] = {}
    footprints: dict[str, pcbnew.FOOTPRINT] = {}

    def _rect_ok(x: float, y: float, w: float, h: float, side: str) -> bool:
        hw, hh = w / 2.0 + 0.30, h / 2.0 + 0.30
        if abs(x) + hw > bw / 2.0 - 0.7 or abs(y) + hh > bh / 2.0 - 0.7:
            return False
        for kxmin, kxmax, kymin, kymax in keepout_rects:
            if not (x + hw < kxmin or x - hw > kxmax or y + hh < kymin or y - hh > kymax):
                return False
        for mx, my, mr in mh_pts:
            if abs(x - mx) < hw + mr and abs(y - my) < hh + mr:
                return False
        for bx0, bx1, by0, by1 in placed_boxes[side]:
            if not (x + hw < bx0 or x - hw > bx1 or y + hh < by0 or y - hh > by1):
                return False
        return True

    for ref, cfg in anchors.items():
        if ref not in bom_rows:
            continue
        row = bom_rows[ref]
        fp, fw, fh = build_footprint(board, ref, row["Value"], row["Footprint"], sorted(ref_pins.get(ref, [])))
        x, y, rot, side = float(cfg["x"]), float(cfg["y"]), float(cfg["rot_deg"]), cfg["side"]
        fp.SetPosition(_pt(x, y))
        if rot:
            fp.SetOrientationDegrees(rot)
        if side == "bottom":
            fp.Flip(fp.GetPosition(), False)
        eff_w, eff_h = (fh, fw) if int(abs(rot)) % 180 == 90 else (fw, fh)
        if ref == "U1":
            placed_boxes["top"].append((x - eff_w / 2.0 - 1.0, x + eff_w / 2.0 + 1.0, y - eff_h / 2.0 - 1.0, y + eff_h / 2.0 + 1.0))
            # Reserve 4 via-escape strips under U1's LQFP-100 leads on B.Cu (leaves 12.0x12.0mm center belly OPEN for 0402 decoupling caps!)
            placed_boxes["bottom"].extend(
                [
                    (x - 9.2, x - 6.0, y - 9.2, y + 9.2),
                    (x + 6.0, x + 9.2, y - 9.2, y + 9.2),
                    (x - 9.2, x + 9.2, y - 9.2, y - 6.0),
                    (x - 9.2, x + 9.2, y + 6.0, y + 9.2),
                ]
            )
        elif ref == "U6":
            placed_boxes["top"].append((x - eff_w / 2.0 - 0.9, x + eff_w / 2.0 + 0.9, y - eff_h / 2.0 - 0.9, y + eff_h / 2.0 + 0.9))
            # Reserve U6 VQFN-24 via-escape footprint on B.Cu so RMII/MDIO/RBIAS fan out freely
            placed_boxes["bottom"].append((x - 3.5, x + 3.5, y - 3.5, y + 3.5))
        elif ref == "J1":
            placed_boxes["top"].append((x - eff_w / 2.0, x + eff_w / 2.0, y - eff_h / 2.0, y + eff_h / 2.0))
            placed_boxes["bottom"].append((x - eff_w / 2.0, x + eff_w / 2.0, y - eff_h / 2.0, y + eff_h / 2.0))
        elif ref == "J2":
            # Real 16-pad TYPE-C-31-M-12 rotated 90 deg: SMD pads extend to x-4.5mm, shell tabs span y+/-5.0mm on BOTH faces!
            placed_boxes["top"].append((x - 5.4, x + 4.8, y - 5.4, y + 5.4))
            placed_boxes["bottom"].append((x - 5.4, x + 4.8, y - 5.4, y + 5.4))
        elif ref == "J3":
            # Tag-Connect TC2030-IDC-NL has 3 NPTH alignment holes penetrating all layers -> block both Top & Bottom!
            placed_boxes["top"].append((x - eff_w / 2.0, x + eff_w / 2.0, y - eff_h / 2.0, y + eff_h / 2.0))
            placed_boxes["bottom"].append((x - eff_w / 2.0, x + eff_w / 2.0, y - eff_h / 2.0, y + eff_h / 2.0))
        else:
            # Compute exact placed courtyard + pad bounding box (handles asymmetric stock footprints like U2/U5/U10/T1)
            xs_a, ys_a = [], []
            for it in fp.GraphicalItems():
                if it.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
                    bb = it.GetBoundingBox()
                    xs_a.extend((pcbnew.ToMM(bb.GetLeft()) - ORIGIN_X, pcbnew.ToMM(bb.GetRight()) - ORIGIN_X))
                    ys_a.extend((pcbnew.ToMM(bb.GetTop()) - ORIGIN_Y, pcbnew.ToMM(bb.GetBottom()) - ORIGIN_Y))
            for p_a in fp.Pads():
                bb = p_a.GetBoundingBox()
                xs_a.extend((pcbnew.ToMM(bb.GetLeft()) - ORIGIN_X, pcbnew.ToMM(bb.GetRight()) - ORIGIN_X))
                ys_a.extend((pcbnew.ToMM(bb.GetTop()) - ORIGIN_Y, pcbnew.ToMM(bb.GetBottom()) - ORIGIN_Y))
            if xs_a and ys_a:
                pad_m = 0.65 if ref == "U2" else 0.15
                placed_boxes[side].append((min(xs_a) - pad_m, max(xs_a) + pad_m, min(ys_a) - pad_m, max(ys_a) + pad_m))
            else:
                placed_boxes[side].append((x - eff_w / 2.0, x + eff_w / 2.0, y - eff_h / 2.0, y + eff_h / 2.0))
            # Cross-face F<->B thermal-via shadows for QFN/PowerPAD/WSON/LGA exposed pads
            if ref in ("U6", "U10", "U11", "U12"):
                opp = "bottom" if side == "top" else "top"
                placed_boxes[opp].append((x - 1.5, x + 1.5, y - 1.5, y + 1.5))
            elif ref == "U2":
                # Official ESP32-S3-MINI-1 (ESP32-S2-MINI-1 land pattern) Pin 61 central 3x3 thermal GND array sits at X+/-2.2, Y+0.4..+4.8
                placed_boxes["bottom"].append((x - 2.4, x + 2.4, y + 0.2, y + 5.0))
        placed_pos[ref] = (x, y, side)
        footprints[ref] = fp

    # Precompute exact placed pad coordinates of every Stage-1 IC/connector so CP-SAT hugs exact target IC pins!
    fixed_pad_xy: dict[tuple[str, str], tuple[float, float, str]] = {}
    for fref, ffp in footprints.items():
        fside = placed_pos[fref][2]
        for pad in ffp.Pads():
            ppos = pad.GetPosition()
            fixed_pad_xy[(fref, pad.GetNumber())] = (
                pcbnew.ToMM(ppos.x) - ORIGIN_X,
                pcbnew.ToMM(ppos.y) - ORIGIN_Y,
                fside,
            )

    # Stage 2 placement: deterministic Google OR-Tools CP-SAT (AddNoOverlap2D + multi-hop exact-pin L1 HPWL)
    remaining = [r for r in sorted(bom_rows.keys()) if r not in placed_pos]
    passive_fps: dict[str, tuple[pcbnew.FOOTPRINT, float, float]] = {}
    passive_specs: list[PassiveSpec] = []
    # Map non-global nets to member (ref, pin) for 2-3 hop BFS so discrete subcircuits (e.g. R44->Q13->Q8->U7) cluster tightly
    for ref in remaining:
        row = bom_rows[ref]
        fp, fw, fh = build_footprint(board, ref, row["Value"], row["Footprint"], sorted(ref_pins.get(ref, [])))
        passive_fps[ref] = (fp, fw, fh)
        targets: list[tuple[float, float, int]] = []
        pref_sides: list[str] = []
        # BFS up to 3 hops along non-global nets to find real fixed IC/connector anchor pins (never let 120 GND pads outvote 1 signal pin!)
        visited_refs = {ref}
        frontier = [(ref, 0)]
        while frontier:
            cur_ref, depth = frontier.pop(0)
            if depth >= 3:
                continue
            hop_wt = {0: 16, 1: 8, 2: 4}[depth]
            for p in ref_pins.get(cur_ref, []):
                nname = pin_to_net.get((cur_ref, p), "")
                if not nname or nname in GLOBAL_NETS:
                    continue
                for entry in net_summary["nets"].get(nname, []):
                    or_ref, or_pin = entry.split(".", 1)
                    if or_ref == cur_ref:
                        continue
                    if (or_ref, or_pin) in fixed_pad_xy:
                        ox, oy, oside = fixed_pad_xy[(or_ref, or_pin)]
                        targets.append((ox, oy, hop_wt))
                        if depth == 0:
                            pref_sides.append(oside)
                    elif or_ref not in visited_refs:
                        visited_refs.add(or_ref)
                        frontier.append((or_ref, depth + 1))
        # Pure decoupling caps (both pins on GLOBAL_NETS, e.g. P3V3_MCU <-> GND): pull ONLY to non-GND power rail IC pins (never GND!)
        if not targets:
            for p in ref_pins.get(ref, []):
                nname = pin_to_net.get((ref, p), "")
                if nname and nname != "GND":
                    pwr_pins = []
                    for entry in net_summary["nets"].get(nname, []):
                        or_ref, or_pin = entry.split(".", 1)
                        if or_ref != ref and (or_ref, or_pin) in fixed_pad_xy:
                            pwr_pins.append(fixed_pad_xy[(or_ref, or_pin)])
                    # Cap at 6 evenly-spread power pins so solver stays fast and decoupling caps distribute around their IC
                    step = max(1, len(pwr_pins) // 6)
                    for ox, oy, oside in pwr_pins[::step][:6]:
                        targets.append((ox, oy, 4))
                        pref_sides.append(oside)
        pref_side = "bottom" if ref in ("C11", "C12") else (pref_sides[0] if pref_sides else "bottom")
        # Functional front-end cluster gravity: place discrete J1850 VPW/PWM & K-Line islands on wide-open B.Cu under F.Cu relays K1/K2/K3 right next to J1/F1/U7!
        if ref in ("Q9", "Q10", "Q18", "Q19", "Q20", "Q21", "D19", "D20", "DZ4", "DZ5", "D17", "R17", "R18", "R19", "R71", "R74", "R75", "R76", "R77", "R78", "R79", "R80", "R81"):
            pref_side = "bottom"
            targets = [(11.0, 21.0, 24)]
        elif ref in ("Q8", "Q13", "DZ2", "D16", "R44A", "R44B", "R59", "R60", "R61"):
            pref_side = "bottom"
            targets = [(13.0, 31.0, 24)]
        elif ref in ("Q2", "Q17", "DZ3", "R6", "R7", "R68", "R69", "R70"):
            pref_side = "bottom"
            targets = [(20.0, 31.0, 20)]
        # Enforce extra 60 V clearance halo for VBAT_60V nets
        if any(pin_to_net.get((ref, p)) in ("VBAT_RAW", "VBAT_FUSED", "VBAT_PROT") for p in ref_pins.get(ref, [])):
            fw, fh = fw + 0.55, fh + 0.55
        passive_specs.append(PassiveSpec(ref=ref, w_mm=fw, h_mm=fh, side=pref_side, targets=targets))

    # Pack largest passives/diodes/FETs first so 1812/SMA/1206/SOT-23 parts never get fragmented out by 0603s
    passive_specs.sort(key=lambda p: (-(p.w_mm * p.h_mm), p.ref))

    cpsat_solution = solve_passive_placement_cpsat(
        board_w_mm=bw,
        board_h_mm=bh,
        edge_margin_mm=0.9,
        fixed_boxes=placed_boxes,
        keepouts=keepout_rects,
        mounting_holes=mh_pts,
        passives=passive_specs,
        max_time_s=15.0,
    )
    for ref, (cx, cy, rot, side) in cpsat_solution.items():
        fp, _, _ = passive_fps[ref]
        fp.SetPosition(_pt(cx, cy))
        if rot:
            fp.SetOrientationDegrees(rot)
        if side == "bottom":
            fp.Flip(fp.GetPosition(), False)
        placed_pos[ref] = (cx, cy, side)
        footprints[ref] = fp

    for ref, fp in footprints.items():
        for pad in fp.Pads():
            nname = pin_to_net.get((ref, pad.GetNumber()))
            if nname and nname in net_objs:
                pad.SetNet(net_objs[nname])

    # Apply KiCad KLC F5.1 + JLCPCB silkscreen DFM (clip edge/pad silk, add filled Pin-1 dots, tidy outside-body RefDes)
    _finalize_silkscreen_klc(board, footprints, bw, bh)

    # Reserve inner/bottom clearance around exposed-pad thermal GND vias during FastRoute (avoids KiCad DSN netless-via phantom violations!),
    # then drop the real thermal GND vias into In1.Cu GND immediately after ImportSpecctraSES.
    thermal_via_pts: list[tuple[float, float]] = []
    for ep_ref, ep_pin in (("U6", "25"), ("U10", "9"), ("U11", "9"), ("U12", "9"), ("U2", "61")):
        if ep_ref in footprints:
            for pad in footprints[ep_ref].Pads():
                if pad.GetNumber() == ep_pin:
                    px = pcbnew.ToMM(pad.GetPosition().x) - ORIGIN_X
                    py = pcbnew.ToMM(pad.GetPosition().y) - ORIGIN_Y
                    thermal_via_pts.append((px, py))
                    # Block non-GND tracks from passing through thermal via locations on In1/In2/B.Cu during FastRoute
                    r_ko = 0.45
                    z_ko = pcbnew.ZONE(board)
                    lset_ko = pcbnew.LSET()
                    for lyr in (pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
                        lset_ko.AddLayer(lyr)
                    z_ko.SetLayerSet(lset_ko)
                    z_ko.SetIsRuleArea(True)
                    z_ko.SetZoneName("THERMAL_VIA_RESERVE")
                    z_ko.SetDoNotAllowZoneFills(False)
                    z_ko.SetDoNotAllowTracks(True)
                    z_ko.SetDoNotAllowVias(True)
                    z_ko.SetDoNotAllowPads(False)
                    ol = z_ko.Outline()
                    ol.NewOutline()
                    for vx, vy in ((px - r_ko, py - r_ko), (px + r_ko, py - r_ko), (px + r_ko, py + r_ko), (px - r_ko, py + r_ko)):
                        ol.Append(_mm(ORIGIN_X + vx), _mm(ORIGIN_Y + vy))
                    board.Add(z_ko)

    # Pre-stitch ESP32-S3-MINI-1 contiguous top GND rail (62, 60..46, 65), left (62-1-2), right (42-43), and central Pin 61 3x3 array
    # so fastroute doesn't waste routing channels bridging 23 redundant module GND pads (never crossing Pin 44 IO46 or Pin 45 EN!).
    if "U2" in footprints:
        u2_gnd_pads = {p.GetNumber(): p.GetPosition() for p in footprints["U2"].Pads() if p.GetNetname() == "GND"}
        u2_61 = [p.GetPosition() for p in footprints["U2"].Pads() if p.GetNumber() == "61"]
        gnd_ni = net_objs["GND"]
        def _link_gnd(p_a, p_b) -> None:
            tr = pcbnew.PCB_TRACK(board)
            tr.SetStart(p_a)
            tr.SetEnd(p_b)
            tr.SetWidth(_mm(0.25))
            tr.SetLayer(pcbnew.F_Cu)
            tr.SetNet(gnd_ni)
            board.Add(tr)
        for p_a, p_b in zip(u2_61, u2_61[1:]):
            _link_gnd(p_a, p_b)
        top_gnds = [u2_gnd_pads[str(k)] for k in (62, *range(60, 45, -1), 65) if str(k) in u2_gnd_pads]
        for p_a, p_b in zip(top_gnds, top_gnds[1:]):
            _link_gnd(p_a, p_b)
        if "53" in u2_gnd_pads and u2_61:
            _link_gnd(u2_gnd_pads["53"], u2_61[0])
        if "62" in u2_gnd_pads and "1" in u2_gnd_pads:
            _link_gnd(u2_gnd_pads["62"], u2_gnd_pads["1"])
        if "1" in u2_gnd_pads and "2" in u2_gnd_pads:
            _link_gnd(u2_gnd_pads["1"], u2_gnd_pads["2"])
        if "42" in u2_gnd_pads and "43" in u2_gnd_pads:
            _link_gnd(u2_gnd_pads["42"], u2_gnd_pads["43"])

    for k in zones["keepouts"]:
        add_zone(
            board,
            pcbnew.F_Cu,
            None,
            [
                (k["xmin_mm"], k["ymin_mm"]),
                (k["xmax_mm"], k["ymin_mm"]),
                (k["xmax_mm"], k["ymax_mm"]),
                (k["xmin_mm"], k["ymax_mm"]),
            ],
            is_keepout=True,
        )

    # Add 4-edge 0.45 mm copper keepout strips so FreeRouting strictly respects 0.30 mm board_edge_clearance rule
    em = 0.45
    edge_keepouts = [
        [(-bw / 2.0, -bh / 2.0), (bw / 2.0, -bh / 2.0), (bw / 2.0, -bh / 2.0 + em), (-bw / 2.0, -bh / 2.0 + em)],
        [(-bw / 2.0, bh / 2.0 - em), (bw / 2.0, bh / 2.0 - em), (bw / 2.0, bh / 2.0), (-bw / 2.0, bh / 2.0)],
        [(-bw / 2.0, -bh / 2.0), (-bw / 2.0 + em, -bh / 2.0), (-bw / 2.0 + em, bh / 2.0), (-bw / 2.0, bh / 2.0)],
        [(bw / 2.0 - em, -bh / 2.0), (bw / 2.0, -bh / 2.0), (bw / 2.0, bh / 2.0), (bw / 2.0 - em, bh / 2.0)],
    ]
    for poly in edge_keepouts:
        add_zone(board, pcbnew.F_Cu, None, poly, is_keepout=True)

    shutil.copy2(DRU_SRC, dru_dst)
    board.Save(str(pcb_path))

    # Reload via KiCad loader, export Specctra DSN across all 4 copper layers, route with native fastroute
    board = pcbnew.LoadBoard(str(pcb_path))
    assert pcbnew.ExportSpecctraDSN(board, str(dsn_path)), "ExportSpecctraDSN failed"

    # Enforce 0.31 mm clearance + 0.28 mm width strictly for 60 V battery nets (NOT 3.3V GPIO VBAT_DIV_EN!)
    dsn_text = dsn_path.read_text(encoding="utf-8")
    vbat_nets = [n for n in ("VBAT_RAW", "VBAT_FUSED", "VBAT_PROT") if n in net_objs]
    marker = "(class kicad_default"
    idx = dsn_text.find(marker)
    assert idx != -1, "Could not locate (class kicad_default in DSN"
    end_cls = dsn_text.find("(circuit", idx)
    assert end_cls != -1, "Could not locate (circuit inside kicad_default class"
    hdr = dsn_text[idx:end_cls]
    for vn in vbat_nets:
        hdr = hdr.replace(f" {vn}", "").replace(f' "{vn}"', "")
    vbat_class = (
        f"(class VBAT_60V {' '.join(vbat_nets)}\n"
        "      (circuit\n        (use_via Via[0-3]_450:250_um)\n      )\n"
        "      (rule\n        (width 250)\n        (clearance 308)\n      )\n"
        "    )\n    "
    )
    dsn_text = dsn_text[:idx] + vbat_class + hdr + dsn_text[end_cls:]
    assert "(class VBAT_60V" in dsn_text
    dsn_path.write_text(dsn_text, encoding="utf-8")

    # Multi-attempt native fastroute (keeps board with fewest DRC errors + open connections; stops at 0/0)
    unrouted_pcb = BUILD_DIR / "safebridge.unrouted.kicad_pcb"
    shutil.copy2(pcb_path, unrouted_pcb)
    best: tuple[tuple[int, int], Path] | None = None
    best_ses: Path | None = None
    attempts = 2
    for attempt in range(1, attempts + 1):
        cand_ses = BUILD_DIR / f"safebridge.attempt{attempt}.ses"
        cand_ses.unlink(missing_ok=True)
        fr_rep = BUILD_DIR / f"fr_attempt{attempt}.json"
        fr_cmd = [
            "fastroute",
            f"--max-time={420 if attempt == 1 else 240}",
            f"--multi-start={8 if attempt == 1 else 1}",
            f"--router.autorouter.min_passes={60 if attempt == 1 else 120}",
            "--router.fanout.enabled=false",
            "--router.min_trace_width_um=127",
            "--router.neck_width_um=127",
            f"--report={fr_rep}",
        ]
        if attempt > 1 and best_ses is not None and best_ses.is_file():
            fr_cmd.append(f"--initial-session={best_ses}")
        fr_cmd.extend(["-de", str(dsn_path), "-do", str(cand_ses)])
        subprocess.run(fr_cmd, capture_output=True, text=True, check=False)
        if not cand_ses.is_file():
            print(f"fastroute attempt {attempt}: no SES produced", flush=True)
            continue
        shutil.copy2(cand_ses, ses_path)

        cand_pcb = BUILD_DIR / f"safebridge.attempt{attempt}.kicad_pcb"
        shutil.copy2(unrouted_pcb, cand_pcb)
        shutil.copy2(DRU_SRC, cand_pcb.with_suffix(".kicad_dru"))
        cand_board = pcbnew.LoadBoard(str(cand_pcb))
        if not pcbnew.ImportSpecctraSES(cand_board, str(ses_path)):
            print(f"fastroute attempt {attempt}: ImportSpecctraSES failed", flush=True)
            continue

        edge_m = 0.50
        gnd_net_loaded = cand_board.FindNet("GND")
        # Remove temporary thermal-via reserve keepouts and drop real thermal GND vias into In1.Cu GND
        for z_old in list(cand_board.Zones()):
            if z_old.GetIsRuleArea() and z_old.GetZoneName() == "THERMAL_VIA_RESERVE":
                cand_board.Remove(z_old)
        for px, py in thermal_via_pts:
            via = pcbnew.PCB_VIA(cand_board)
            via.SetPosition(_pt(px, py))
            via.SetWidth(_mm(0.55))
            via.SetDrill(_mm(0.30))
            via.SetViaType(pcbnew.VIATYPE_THROUGH)
            via.SetNet(gnd_net_loaded)
            cand_board.Add(via)
        add_zone(
            cand_board,
            pcbnew.In1_Cu,
            gnd_net_loaded,
            [
                (-bw / 2.0 + edge_m, -bh / 2.0 + edge_m),
                (bw / 2.0 - edge_m, -bh / 2.0 + edge_m),
                (bw / 2.0 - edge_m, bh / 2.0 - edge_m),
                (-bw / 2.0 + edge_m, bh / 2.0 - edge_m),
            ],
            clearance_mm=0.31,
        )
        cand_board.BuildConnectivity()
        pcbnew.ZONE_FILLER(cand_board).Fill(cand_board.Zones())

        # Post-route copper hygiene: clean joints & smooth octilinearly first, then prune redundant GND tracks
        clean_planar_tracks(cand_board)
        seat_track_ends(cand_board)
        remove_dead_ends(cand_board)
        smoother_ns = {
            "classes": [{"name": "VBAT_60V", "clearance": 0.33}],
            "netclass_patterns": [{"pattern": vn, "netclass": "VBAT_60V"} for vn in vbat_nets],
        }
        chains, b_segs, a_segs, saved_mm = smooth_tracks(cand_board, net_settings=smoother_ns)
        clean_planar_tracks(cand_board)
        seat_track_ends(cand_board)
        remove_dead_ends(cand_board)
        pcbnew.ZONE_FILLER(cand_board).Fill(cand_board.Zones())

        gnd_tracks = [t for t in cand_board.GetTracks() if t.GetNetname() == "GND" and t.Type() == pcbnew.PCB_TRACE_T]
        _DETACHED.extend(gnd_tracks)
        cand_board.BuildConnectivity()
        base_unr = cand_board.GetConnectivity().GetUnconnectedCount(False)
        pruned = 0
        for tr in list(gnd_tracks):
            cand_board.Remove(tr)
            cand_board.BuildConnectivity()
            if cand_board.GetConnectivity().GetUnconnectedCount(False) > base_unr:
                cand_board.Add(tr)
            else:
                pruned += 1
        seat_track_ends(cand_board)
        clean_planar_tracks(cand_board)
        remove_dead_ends(cand_board)
        clean_planar_tracks(cand_board)
        # Drop any orphaned floating GND stub whose removal strictly decreases unconnected count
        cand_board.BuildConnectivity()
        cur_unr = cand_board.GetConnectivity().GetUnconnectedCount(False)
        if cur_unr > 0:
            for tr in [t for t in cand_board.GetTracks() if t.GetNetname() == "GND" and t.Type() == pcbnew.PCB_TRACE_T]:
                _DETACHED.append(tr)
                cand_board.Remove(tr)
                cand_board.BuildConnectivity()
                nxt_unr = cand_board.GetConnectivity().GetUnconnectedCount(False)
                if nxt_unr < cur_unr:
                    cur_unr = nxt_unr
                else:
                    cand_board.Add(tr)
        pcbnew.ZONE_FILLER(cand_board).Fill(cand_board.Zones())
        cand_board.Save(str(cand_pcb))

        # Stitch any remaining isolated SMD GND pad straight to the In1.Cu GND plane with a DRC-verified 0.45/0.20mm via
        cand_board = pcbnew.LoadBoard(str(cand_pcb))
        cand_board.BuildConnectivity()
        if cand_board.GetConnectivity().GetUnconnectedCount(False) > 0:
            drc_stitch = BUILD_DIR / f"drc_stitch_a{attempt}.json"
            subprocess.run(
                ["kicad-cli", "pcb", "drc", "--severity-error", "--format", "json", "--output", str(drc_stitch), str(cand_pcb)],
                capture_output=True, text=True, check=False,
            )
            rep_s = json.loads(drc_stitch.read_text()) if drc_stitch.is_file() else {}
            base_errs_s = len([v for v in rep_s.get("violations", []) if v.get("severity") == "error"])
            gnd_net_s = cand_board.FindNet("GND")
            fp_map_s = {fp.GetReference(): fp for fp in cand_board.GetFootprints()}
            for uc in rep_s.get("unconnected_items", []):
                for it in uc.get("items", []):
                    desc = it.get("description", "")
                    if "[GND]" not in desc or "Pad " not in desc or " of " not in desc:
                        continue
                    try:
                        pnum = desc.split("Pad ")[1].split(" ")[0]
                        ref = desc.split(" of ")[1].split(" ")[0]
                    except IndexError:
                        continue
                    fp_t = fp_map_s.get(ref)
                    if fp_t is None:
                        continue
                    pad_t = next((p for p in fp_t.Pads() if p.GetNumber() == pnum), None)
                    if pad_t is None or pad_t.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                        continue
                    px = pcbnew.ToMM(pad_t.GetPosition().x)
                    py = pcbnew.ToMM(pad_t.GetPosition().y)
                    layer_id = pcbnew.B_Cu if fp_t.IsFlipped() else pcbnew.F_Cu
                    cur_u = cand_board.GetConnectivity().GetUnconnectedCount(False)
                    placed_ok = False
                    for r_mm in (0.75, 0.95, 1.15, 1.35, 1.60):
                        if placed_ok:
                            break
                        for deg in range(0, 360, 30):
                            vx = px + r_mm * math.cos(math.radians(deg))
                            vy = py + r_mm * math.sin(math.radians(deg))
                            if abs(vx - CX) > bw / 2.0 - 0.6 or abs(vy - CY) > bh / 2.0 - 0.6:
                                continue
                            via = pcbnew.PCB_VIA(cand_board)
                            via.SetPosition(pcbnew.VECTOR2I(_mm(vx), _mm(vy)))
                            via.SetWidth(_mm(0.45))
                            via.SetDrill(_mm(0.20))
                            via.SetNet(gnd_net_s)
                            tr = pcbnew.PCB_TRACK(cand_board)
                            tr.SetStart(pad_t.GetPosition())
                            tr.SetEnd(pcbnew.VECTOR2I(_mm(vx), _mm(vy)))
                            tr.SetWidth(_mm(0.25))
                            tr.SetLayer(layer_id)
                            tr.SetNet(gnd_net_s)
                            cand_board.Add(via)
                            cand_board.Add(tr)
                            pcbnew.ZONE_FILLER(cand_board).Fill(cand_board.Zones())
                            cand_board.BuildConnectivity()
                            nxt_u = cand_board.GetConnectivity().GetUnconnectedCount(False)
                            if nxt_u < cur_u:
                                cand_board.Save(str(cand_pcb))
                                subprocess.run(
                                    ["kicad-cli", "pcb", "drc", "--severity-error", "--format", "json", "--output", str(drc_stitch), str(cand_pcb)],
                                    capture_output=True, text=True, check=False,
                                )
                                rep_chk = json.loads(drc_stitch.read_text()) if drc_stitch.is_file() else {}
                                nxt_e = len([v for v in rep_chk.get("violations", []) if v.get("severity") == "error"])
                                if nxt_e <= base_errs_s:
                                    placed_ok = True
                                    base_errs_s = nxt_e
                                    break
                            _DETACHED.extend([via, tr])
                            cand_board.Remove(via)
                            cand_board.Remove(tr)
            drc_stitch.unlink(missing_ok=True)
            pcbnew.ZONE_FILLER(cand_board).Fill(cand_board.Zones())
            cand_board.Save(str(cand_pcb))

        # Ignore fastroute's exit code — kicad-cli DRC + pcbnew connectivity are the sole pass/fail!
        cand_board = pcbnew.LoadBoard(str(cand_pcb))
        cand_board.BuildConnectivity()
        unr = cand_board.GetConnectivity().GetUnconnectedCount(False)
        drc_tmp = BUILD_DIR / f"drc_attempt{attempt}.json"
        subprocess.run(
            ["kicad-cli", "pcb", "drc", "--severity-error", "--format", "json", "--output", str(drc_tmp), str(cand_pcb)],
            capture_output=True,
            text=True,
            check=False,
        )
        drc_errs = len([v for v in json.loads(drc_tmp.read_text()).get("violations", []) if v.get("severity") == "error"])
        score = (drc_errs + unr, drc_errs)
        print(
            f"fastroute attempt {attempt}: drc_errors={drc_errs}, unrouted={unr}, "
            f"pruned_gnd={pruned}, smoothed={chains} ({b_segs}->{a_segs} segs, -{saved_mm:.1f}mm)",
            flush=True,
        )
        if best is None or score < best[0]:
            best = (score, cand_pcb)
            best_ses = cand_ses
        if score[0] == 0:
            break

    assert best is not None, "fastroute produced no valid routed session"
    shutil.copy2(best[1], pcb_path)

    # Clean up temporary attempt/intermediate routing files on success
    for tmp in (
        list(BUILD_DIR.glob("safebridge.attempt*"))
        + list(BUILD_DIR.glob("drc_attempt*.json"))
        + list(BUILD_DIR.glob("fr_attempt*.json"))
        + [unrouted_pcb, dsn_path, ses_path]
    ):
        tmp.unlink(missing_ok=True)

    board = pcbnew.LoadBoard(str(pcb_path))
    board.BuildConnectivity()
    unrouted = board.GetConnectivity().GetUnconnectedCount(False)
    print(
        f"Built & fastroute-routed SafeBridge VCI 4-layer PCB {bw}x{bh} mm: {len(footprints)} footprints, "
        f"{len(net_objs)} nets, tracks={len(board.GetTracks())}, unrouted={unrouted}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
